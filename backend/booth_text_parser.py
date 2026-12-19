"""Local booth recognition, mirrored by static/core/booth_text_parser.js."""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from .config import load_event_config
from .coords import cells_for_config, format_booth, normalize_booth_text, split_booth, to_half_width, valid_booth_number


BOOTH = re.compile(
    r"西\s*[34]\s*(?:企業(?:ブ-ス)?)?\s*No\.?\s*\d+(?![a-z0-9_]|\.\d)|"
    r"(?:[東西南]\s*\d*\s*-?\s*)?[ア-ンあ-んA-Z]\s*-?\s*\d+(?:\s*(?:a\s*b|a|b))?(?![a-z0-9_]|\.\d)",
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


CATALOG_URL = re.compile(r"https?://(?:classic-webcatalog\.)?circle\.ms/[^\s<>\"'。、，！？「」【】()]+", re.I)
CATALOG_LABELS = {"登録状況", "お気に入り登録", "頒布物"}


def _is_catalog_page_item(line: str) -> bool:
    return line in CATALOG_LABELS or line.startswith("NEW") or line.startswith("頒布物") or line.startswith("*")


def _catalog_blocks(text: str) -> list[str]:
    lines = [line.strip() for line in re.split(r"\r\n?|\n", text or "")]
    blocks: list[list[str]] = []
    current: list[str] = []
    saw_config = False
    for line in lines:
        if not line:
            if current and saw_config:
                blocks.append(current)
                current = []
                saw_config = False
            continue
        if line in CATALOG_LABELS or line.startswith("*"):
            continue
        is_marker = "サークルの詳細へ" in line
        if current and is_marker and any("配置情報" in item for item in current):
            previous_name = current.pop() if current else ""
            blocks.append(current)
            current = [previous_name]
            saw_config = False
        current.append(line)
        if "配置情報" in line:
            saw_config = True
        if CATALOG_URL.search(line) and saw_config:
            blocks.append(current)
            current = []
            saw_config = False
    if current:
        blocks.append(current)
    return ["\n".join(block) for block in blocks if any("配置情報" in line for line in block)]


def _parse_catalog_block(lines: list[str], cfg: dict[str, Any], *, for_selector: bool) -> dict[str, Any]:
    nonempty = [line.strip() for line in lines if line.strip()]
    result = dict.fromkeys(("day", "hall", "map_id", "booth", "circle", "artist", "handle"))
    result.update(links=[], sources={}, warnings=[])
    if not nonempty:
        return result
    result["circle"] = nonempty[0]
    result["sources"]["circle"] = 1
    detail = next((i for i, line in enumerate(nonempty) if "サークルの詳細へ" in line), None)
    if detail is not None:
        for offset, line in enumerate(nonempty[detail + 1:], detail + 2):
            match = CATALOG_URL.search(line)
            if match:
                result["links"] = [match.group(0)]
                result["sources"]["links"] = offset
                break
    for i, line in enumerate(nonempty):
        if "配置情報" in line:
            for j in range(i + 1, len(nonempty)):
                candidate = normalize_booth_text(nonempty[j])
                if _is_catalog_page_item(candidate):
                    continue
                score, booth, hall, map_id = _booth(candidate, cfg, for_selector)
                result["day"] = _day(candidate, cfg.get("days", []))
                result["sources"]["day"] = j + 1 if result["day"] else None
                result.update(booth=booth, hall=hall, map_id=map_id)
                if booth:
                    result["sources"].update(booth=j + 1, hall=j + 1, map_id=j + 1)
                else:
                    result["warnings"] = ["请确认展馆或展位"]
                break
        if "執筆者名" in line:
            for j in range(i + 1, len(nonempty)):
                candidate = nonempty[j]
                if _is_catalog_page_item(candidate):
                    break
                result["artist"] = candidate
                result["sources"]["artist"] = j + 1
                break
    if not result["day"] and not result["booth"]:
        result["warnings"] = ["请确认日期和展位"]
    return result


def parse_booth_text_many(text: str, config: dict[str, Any] | None = None, *, for_selector: bool = False) -> list[dict[str, Any]]:
    cfg = config or load_event_config()
    blocks = _catalog_blocks(text)
    if blocks:
        return [_parse_catalog_block(block.splitlines(), cfg, for_selector=for_selector) for block in blocks]
    return [parse_booth_text(text, cfg, for_selector=for_selector)]


def parse_booth_text(text: str, config: dict[str, Any] | None = None, *, for_selector: bool = False) -> dict[str, Any]:
    cfg = config or load_event_config()
    catalog = _catalog_blocks(text)
    if catalog:
        return _parse_catalog_block(catalog[0].splitlines(), cfg, for_selector=for_selector)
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
