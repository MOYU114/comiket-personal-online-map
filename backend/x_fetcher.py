"""Server-side X (Twitter) URL fetcher and Japanese Comiket metadata parser."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from .coords import resolve_booth_coords, to_half_width

USER_AGENT = "ComiketPlanner/1.0 (+https://github.com/comiket-planner)"


def parse_x_url(raw: str) -> dict[str, str] | None:
    s = (raw or "").strip()
    if not s:
        return None
    m = re.search(r"(?:x\.com|twitter\.com|fxtwitter\.com|vxtwitter\.com)/([A-Za-z0-9_]+)/status/(\d+)", s, re.I)
    if m:
        return {
            "type": "tweet",
            "screen_name": m.group(1),
            "status_id": m.group(2),
            "canonical_url": f"https://x.com/{m.group(1)}/status/{m.group(2)}",
        }
    m = re.search(r"(?:x\.com|twitter\.com)/([A-Za-z0-9_]{1,20})/?(?:\?.*)?$", s, re.I)
    if m and m.group(1).lower() not in {"home", "explore", "search", "notifications", "messages", "i", "settings"}:
        return {
            "type": "profile",
            "screen_name": m.group(1),
            "canonical_url": f"https://x.com/{m.group(1)}",
        }
    m = re.match(r"^@?([A-Za-z0-9_]{1,20})$", s)
    if m:
        return {
            "type": "profile",
            "screen_name": m.group(1),
            "canonical_url": f"https://x.com/{m.group(1)}",
        }
    return None


def clean_artist_name(raw_name: str) -> str:
    if not raw_name:
        return ""
    head = re.split(
        r"[＠@✦★☆｜|/／＿_（(【\[]\s*(?:C\d{3}|c\d{3}|冬コミ|夏コミ|コミケ|1日目|2日目|3日目|一日目|二日目|三日目|東|西|南|12/|8/)",
        raw_name,
    )[0]
    head = re.sub(r"\s*(?:C\d{3}|冬コミ|夏コミ|コミケ\d{3}).*$", "", head, flags=re.I)
    return head.strip() or raw_name.strip()


BOOTH_PATTERN = re.compile(
    r"西\s*[34]\s*No\.?\s*\d{3,4}|"
    r"(?:(東\s*[1237]?|西\s*[12]?)\s*-?\s*|(?<![A-Za-z0-9ァ-ンぁ-ん]))"
    r"([ア-ンあ-んA-Z])\s*-?\s*(\d{1,2})(?!\d)(?:\s*(ab|a|b)(?![a-z]))?", re.I
)


def extract_booth(source: str) -> str:
    clean = re.sub(r"[【】「」『』\[\]()]", " ", to_half_width(source))
    clean = re.sub(r"([東西]\s*\d?)\s*(?:ホ-ル|地区|館)", r"\1 ", clean)
    clean = " ".join(clean.split())
    candidates = []
    for match in BOOTH_PATTERN.finditer(clean):
        hall, block, number, half = match.groups()
        if not block:
            candidates.append((2, match.group().strip()))
            continue
        if not hall and not half and block.isascii() and "-" not in match.group():
            continue
        raw = match.group().strip()
        if not hall and not resolve_booth_coords(raw):
            continue
        score = 2 * bool(hall and hall[-1].isdigit()) + bool(half)
        candidates.append((score, raw))
    return max(candidates, key=lambda item: item[0], default=(0, ""))[1]


def parse_comiket_metadata(text: str, author_name: str = "", bio: str = "") -> dict[str, Any]:
    norm_text = to_half_width(text or "")
    original = f"{text or ''}\n{author_name or ''}\n{bio or ''}"
    full = to_half_width(original)

    # 1. Day
    day = 1
    if re.search(r"3日目|三日目|12/31|12月31日|木曜日|\(木\)", full):
        day = 3
    elif re.search(r"2日目|二日目|12/30|12月30日|水曜日|\(水\)", full):
        day = 2
    elif re.search(r"1日目|一日目|12/29|12月29日|火曜日|\(火\)", full):
        day = 1

    # 2. Booth code (check tweet text first, then author display name, then bio)
    booth_raw = ""
    for src in (text, author_name, bio):
        booth_raw = extract_booth(src)
        if booth_raw:
            break

    resolved = resolve_booth_coords(booth_raw) if booth_raw else None

    # 3. Circle name
    circle = ""
    cm = (re.search(r"サークル[名：:\s]*[「『【]([^」』】\n]{1,30})[」』】]", original)
          or re.search(r"サークル名[ \t]*[:：][ \t]*([^\r\n]{1,30})", original)
          or re.search(r"[「『]([^」』\n]{1,30})[」』]\s*(?:は|で|の)?(?:参加|当選|配置|スペース|お品書き)", original))
    if cm:
        circle = cm.group(1).strip()

    # 4. Genre
    genre_rules = [
        (r"ブルアカ|ブルーアーカイブ|Blue\s*Archive", "蔚蓝档案"),
        (r"原神|Genshin", "原神"),
        (r"崩壊|スターレイル|スタレ", "崩坏：星穹铁道"),
        (r"ゼンゼロ|ゼンレス|ZZZ", "绝区零"),
        (r"FGO|Fate", "Fate / FGO"),
        (r"アズレン|アズールレーン", "碧蓝航线"),
        (r"艦これ|艦隊これくしょん", "舰队Collection"),
        (r"ウマ娘", "赛马娘"),
        (r"東方", "东方Project"),
        (r"ホロライブ|VTuber|にじさんじ", "VTuber"),
        (r"NIKKE|ニケ", "胜利女神：NIKKE"),
        (r"活俠傳|活侠传", "活侠传"),
        (r"オリジナル|創作", "原创"),
    ]
    genres: list[str] = []
    for pat, label in genre_rules:
        if re.search(pat, full, re.I) and label not in genres:
            genres.append(label)

    # 5. Price / budget
    budget = 2000
    prices = []
    for pm in re.finditer(r"(?:¥|￥)\s*([0-9,]{3,6})|([0-9,]{3,6})\s*円", norm_text):
        val = int((pm.group(1) or pm.group(2)).replace(",", ""))
        if 200 <= val <= 30000:
            prices.append(val)
    if prices:
        budget = max(prices)

    is_r18 = bool(re.search(r"🔞|R-?18|成人向け|成年向け", full, re.I))
    menu_ready = bool(re.search(r"お品書き|頒布物一覧|メニュー", norm_text))
    venue_only = bool(re.search(r"会場限定|通販なし|通販予定なし|通販無し|イベント限定|先着限定|現地限定", full))
    if menu_ready:
        link_label = "お品書き"
    elif re.search(r"新刊|表紙|予約", norm_text):
        link_label = "新刊告知"
    elif re.search(r"当選|配置|スペース", norm_text):
        link_label = "当选告知"
    else:
        link_label = "宣传推文"

    clean_note = re.sub(r"\s+", " ", re.sub(r"https?://\S+", "", text or "")).strip()[:140]

    return {
        "artist": clean_artist_name(author_name),
        "circle": circle,
        "day": day,
        "booth": resolved["booth"] if resolved else booth_raw,
        "resolved": resolved,
        "hall": resolved["hall"] if resolved else "",
        "map_id": resolved["map_id"] if resolved else "",
        "genre": " / ".join(genres) if genres else "二次创作 / 待补充",
        "budget": budget,
        "is_r18": is_r18,
        "menu_ready": menu_ready,
        "venue_only": venue_only,
        "link_label": link_label,
        "notes": clean_note,
    }


def _safe_int(val: Any) -> int:
    try:
        return max(0, int(val or 0))
    except (ValueError, TypeError):
        return 0


class XFetchError(Exception):
    def __init__(self, code: str, user_message: str):
        super().__init__(user_message)
        self.code = code
        self.user_message = user_message


def _fetch_error(unavailable: bool) -> XFetchError:
    if unavailable:
        return XFetchError("X_NOT_VISIBLE", "抓取服务看不到这个账号（可能是锁推或被标记为敏感内容），请复制推文原文或画师昵称粘贴到下方，手动解析")
    return XFetchError("X_NETWORK", "抓取服务暂时连不上，请稍后重试或手动粘贴")


def _http_get_json(url: str, timeout: float = 10.0) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        with exc:
            raise _fetch_error(exc.code == 404 or b"user not found" in exc.read(4096).lower()) from exc
    except (OSError, ValueError) as exc:
        raise _fetch_error(False) from exc
    if not isinstance(data, dict):
        raise _fetch_error(False)
    if str(data.get("code")) == "404" or "user not found" in str(data.get("message", "")).lower():
        raise _fetch_error(True)
    return data


def fetch_and_parse_x_url(raw_url: str) -> dict[str, Any]:
    """Fetch public X tweet or profile metadata via fxtwitter/vxtwitter and parse Comiket fields."""
    parsed = parse_x_url(raw_url)
    if not parsed:
        raise ValueError("请输入有效的 X 推文链接（https://x.com/user/status/...）或画师主页链接 / @handle")

    screen_name = parsed["screen_name"]
    author_name, bio, text, photos, sensitive = screen_name, "", "", [], False
    followers, post_likes, post_retweets, post_bookmarks = 0, 0, 0, 0

    if parsed["type"] == "tweet":
        fetched = False
        try:
            data = _http_get_json(f"https://api.fxtwitter.com/{screen_name}/status/{parsed['status_id']}")
            tw = data.get("tweet")
            if tw:
                author = tw.get("author") or {}
                author_name = author.get("name") or screen_name
                bio = author.get("description") or ""
                followers = _safe_int(author.get("followers"))
                text = tw.get("text") or ""
                post_likes = _safe_int(tw.get("likes"))
                post_retweets = _safe_int(tw.get("retweets"))
                post_bookmarks = _safe_int(tw.get("bookmarks"))
                sensitive = bool(tw.get("possibly_sensitive"))
                media = tw.get("media") or {}
                photos = [p["url"] for p in (media.get("photos") or []) if p.get("url")]
                fetched = True
        except XFetchError as exc:
            if exc.code == "X_NOT_VISIBLE":
                raise

        if not fetched:
            d2 = _http_get_json(f"https://api.vxtwitter.com/{screen_name}/status/{parsed['status_id']}")
            author_name = d2.get("user_name") or screen_name
            text = d2.get("text") or ""
            post_likes = _safe_int(d2.get("likes"))
            post_retweets = _safe_int(d2.get("retweets"))
            sensitive = bool(d2.get("possibly_sensitive"))
            photos = list(d2.get("mediaURLs") or [])
    else:
        data = _http_get_json(f"https://api.fxtwitter.com/{screen_name}")
        user = data.get("user")
        if not user:
            raise _fetch_error(True)
        author_name = user.get("name") or screen_name
        bio = user.get("description") or ""
        followers = _safe_int(user.get("followers"))
        text = f"【画师主页简介】{bio}"

    meta = parse_comiket_metadata(text, author_name, bio)
    if sensitive:
        meta["is_r18"] = True
    meta["followers"] = followers
    meta["post_likes"] = post_likes
    meta["post_retweets"] = post_retweets
    meta["post_bookmarks"] = post_bookmarks

    return {
        "ok": True,
        "handle": f"@{screen_name}",
        "canonical_url": parsed["canonical_url"],
        "author_name": author_name,
        "bio": bio,
        "raw_text": f"{author_name}\n{text}".strip(),
        "photos": photos,
        "meta": meta,
    }


def fetch_artist_heat(handle: str = "", links: list[dict[str, str]] | None = None) -> dict[str, Any]:
    """Fetch followers and latest C109 post engagement via fxtwitter without needing an X API key."""
    followers, likes, retweets, bookmarks = 0, 0, 0, 0
    venue_only = False
    got_any = False

    # 1. Prefer a tweet link (returns author followers + tweet likes/retweets/bookmarks in 1 call)
    for lnk in (links or []):
        url = str((lnk or {}).get("url") or "").strip()
        p = parse_x_url(url)
        if not p or p["type"] != "tweet":
            continue
        try:
            data = _http_get_json(f"https://api.fxtwitter.com/{p['screen_name']}/status/{p['status_id']}", timeout=8.0)
            tw = data.get("tweet") or {}
            if tw:
                author = tw.get("author") or {}
                followers = max(followers, _safe_int(author.get("followers")))
                likes = max(likes, _safe_int(tw.get("likes")))
                retweets = max(retweets, _safe_int(tw.get("retweets")))
                bookmarks = max(bookmarks, _safe_int(tw.get("bookmarks")))
                txt = str(tw.get("text") or "")
                if re.search(r"会場限定|通販なし|通販予定なし|通販無し|イベント限定|先着限定|現地限定", txt):
                    venue_only = True
                got_any = True
                break
        except Exception:
            continue

    # 2. Fallback to profile endpoint if we still don't have followers
    if followers == 0 and handle:
        p = parse_x_url(handle)
        if p:
            try:
                data = _http_get_json(f"https://api.fxtwitter.com/{p['screen_name']}", timeout=8.0)
                user = data.get("user") or {}
                if user:
                    followers = max(followers, _safe_int(user.get("followers")))
                    got_any = True
            except Exception:
                pass

    return {
        "ok": got_any,
        "followers": followers,
        "post_likes": likes,
        "post_retweets": retweets,
        "post_bookmarks": bookmarks,
        "venue_only": venue_only,
    }
