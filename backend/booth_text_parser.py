"""Local booth recognition, mirrored by static/core/booth_text_parser.js."""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from .config import load_event_config
from .coords import cells_for_config, format_booth, normalize_booth_text, split_booth, to_half_width, valid_booth_number


BOOTH = re.compile(
    r"西\s*[34]\s*(?:企業(?:ブ-ス)?)?\s*No\.?\s*\d+(?![a-z0-9_]|\.\d)|"
    r"(?:[東西]\s*\d*\s*-?\s*)?[ア-ンあ-んA-Z]\s*-?\s*\d+(?:\s*(?:a\s*b|a|b))?(?![a-z0-9_]|\.\d)",
    re.I | re.ASCII,
)
URL = re.compile(r"https?://[^\s<>\"'。、，！？「」【】()]+", re.I)
X_LINK = re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/([a-z0-9_]{1,15})(/status/\d+)?/?(?:[?#].*)?", re.I)
HANDLE = re.compile(r"(?:^|[^a-z0-9_@.])@([a-z0-9_]{1,15})(?![a-z0-9_])", re.I)
EVENT = re.compile(r"C\d{3}|冬コミ|夏コミ|コミケ|[123一二三]日目|DAY\s*[123]|[東西]\s*[1-7]", re.I)


def _day(line: str, days: list[dict[str, Any]]) -> int | None:
    explicit = re.search(r"(?:^|[^0-9])([123一二三])日目|(?:^|[^a-z0-9])DAY\s*([1-3])(?!\d)", line, re.I)
    if explicit:
        value = explicit[1] or explicit[2]
        number = "一二三".index(value) + 1 if value in "一二三" else int(value)
        return number if any(int(item["day"]) == number for item in days) else None
    for item in days:
        if not item.get("date"):
            continue
        when = date.fromisoformat(item["date"])
        weekday = "月火水木金土日"[when.weekday()]
        if re.search(rf"(?:^|\D)0?{when.month}[/月]0?{when.day}(?!\d)|{weekday}曜日|\({weekday}\)", line):
            return int(item["day"])
    return None


def _booth(line: str, config: dict[str, Any], for_selector: bool) -> tuple[int, str | None, str | None, str | None]:
    clean = re.sub(r"[【】「」『』\[\]()]", " ", line)
    clean = re.sub(r"[東西]\s*地区", " ", clean)
    clean = re.sub(r"([0-9])\s*(?:ホ-ル|館)", r"\1 ", clean)
    clean = " ".join(clean.split())
    cells = cells_for_config(config)
    best = (-1, None, None, None)
    for match in BOOTH.finditer(clean):
        raw = match[0].strip()
        draft = split_booth(raw)
        hall, block, number, seat = draft["hall"], draft["block"], draft["number"], draft["seat"]
        explicit = len(hall) > 1
        if not valid_booth_number(number, not block) and not (for_selector and explicit):
            continue
        if not hall:
            if match.start() and re.match(r"[A-Za-z0-9_@ァ-ンぁ-ん]", clean[match.start() - 1]):
                continue
            if block.isascii() and not seat and ("-" not in raw or raw.upper() == "R-18"):
                continue
        score = 2 * int(explicit) + int(bool(seat))
        if score <= best[0]:
            continue
        if explicit:
            group = next((entry for entry in config.get("booth_halls", ()) if hall in entry["halls"]), {})
            best = (score, format_booth(draft), hall, group.get("map_id"))
            continue
        key = f":{block}:{number.lstrip('0')}"
        matches = [cells[map_id + key] for map_id in config.get("maps", ("e123", "e7", "w12"))
                   if map_id + key in cells and cells[map_id + key]["hall"].startswith(hall)]
        if len(matches) > 1:
            best = (score, None, None, None)
        elif matches:
            cell = matches[0]
            best = (score, format_booth({**draft, "hall": cell["hall"]}), cell["hall"], cell["map_id"])
    return best


def _names(line: str) -> tuple[str | None, str | None]:
    circle = (re.search(r"サークル[名：:\s]*[「『【]([^」』】]{1,60})[」』】]", line)
              or re.search(r"サークル名\s*[:：]\s*([^\s、。@＠]{1,60})", line)
              or re.search(r"[「『]([^」』]{1,60})[」』]\s*(?:は|で|の)?(?:参加|当選|配置|スペース|お品書き)", line))
    artist = re.match(r"(?:画师|画師|作者|作家|ペンネーム)\s*[:：]\s*([^@＠]+)", line)
    name = artist[1].strip() if artist else None
    if not name and not circle and not re.search(r"[。、！!「」]|曜日|お品書き|配置|https?://", line, re.I):
        marker = EVENT.search(to_half_width(line)) or HANDLE.search(to_half_width(line))
        if marker:
            head = line[:marker.start()].rstrip(" 　@＠✦★☆｜|/／＿_（(【[#＃")
            if head and not re.search(r"[/月]\d|日目|参加|告知|コミケ|地区|ホール|^\W+$", head):
                name = head
    return (circle[1].strip() if circle else None), name


def parse_booth_text(text: str, config: dict[str, Any] | None = None, *, for_selector: bool = False) -> dict[str, Any]:
    cfg = config or load_event_config()
    result = dict.fromkeys(("day", "hall", "map_id", "booth", "circle", "artist", "handle"))
    result.update(links=[], sources={}, warnings=[])
    scores = {}
    for line_no, original in enumerate(re.split(r"\r\n?|\n", text or ""), 1):
        line = normalize_booth_text(original.strip())
        if not line:
            continue
        for url in URL.findall(line):
            link = X_LINK.fullmatch(url)
            if not link or link[1].lower() in {"home", "search", "explore", "i", "settings", "messages", "notifications"}:
                continue
            canonical = f"https://x.com/{link[1]}{link[2] or ''}"
            if canonical not in result["links"]:
                result["links"].append(canonical)
                result["sources"].setdefault("links", line_no)
        line = URL.sub(" ", line)
        handle = HANDLE.search(line)
        score, booth, hall, map_id = _booth(line, cfg, for_selector)
        circle, artist = _names(original.strip())
        fields = {"day": _day(line, cfg["days"]), "circle": circle, "artist": artist,
                  "handle": f"@{handle[1]}" if handle and not EVENT.fullmatch(handle[1]) else None}
        for field, value in fields.items():
            if value and score > scores.get(field, -2):
                result[field] = value
                result["sources"][field] = line_no
                scores[field] = score
        if score > scores.get("booth", -1):
            scores["booth"] = score
            result.update(booth=booth, hall=hall, map_id=map_id, warnings=[] if booth else ["请确认展馆"])
            if booth:
                result["sources"].update(booth=line_no, hall=line_no, map_id=line_no)
            else:
                for key in ("booth", "hall", "map_id"):
                    result["sources"].pop(key, None)
    if result["links"] and not result["handle"]:
        result["handle"] = "@" + result["links"][0].split("/")[3]
        result["sources"]["handle"] = result["sources"]["links"]
    return result
