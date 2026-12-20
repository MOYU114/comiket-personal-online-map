"""User-owned map annotations. They never participate in booth or route writes."""
import json
import re
from datetime import datetime, timezone

from .coords import load_booth_cells
from .config import load_event_config
from .db import _DB_LOCK, get_conn


def _record(change, cells, event, map_id, day):
    if not isinstance(change, dict):
        raise ValueError("区域格式错误")
    key = change.get("id")
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", key):
        raise ValueError("区域编号错误")
    if change.get("deleted") is True:
        return key, None
    name, note = change.get("name"), change.get("note")
    color, opacity = change.get("color"), change.get("opacity")
    z, visible = change.get("z"), change.get("visible")
    keys = change.get("cell_keys")
    if (change.get("map_id") != map_id or change.get("event_code") != event or change.get("day", day) != day
            or not isinstance(name, str) or not name.strip() or len(name) > 80
            or not isinstance(note, str) or len(note) > 4000
            or not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color)
            or type(opacity) not in (float, int) or not 0.1 <= opacity <= 0.85
            or type(z) is not int or abs(z) > 2**53-1 or type(visible) is not bool):
        raise ValueError("无效区域属性")
    if (not isinstance(keys, list) or not keys or len(keys) > len(cells)
            or any(not isinstance(k, str) or cells.get(k, {}).get("map_id") != map_id for k in keys)):
        raise ValueError("请选择本图的真实摊位格")
    return key, dict(id=key, event_code=event, day=day, map_id=map_id, name=name.strip(), note=note,
                     color=color, opacity=opacity, z=z, visible=visible, cell_keys=sorted(set(keys)))


def sync_regions(uid, event, body, db_path=None):
    map_id = body.get("map_id")
    if body.get("user_id") != uid or body.get("event_code") != event:
        raise ValueError("账号或届次已切换，请刷新页面")
    cells = load_booth_cells(event)
    if not map_id or not any(c.get("map_id") == map_id for c in cells.values()):
        raise ValueError("无效地图")
    configured_days = {int(item["day"]) for item in load_event_config().get("days", []) if isinstance(item, dict) and str(item.get("day", "")).isdigit()}
    day = body.get("day", 1)
    if type(day) is not int or day <= 0 or day not in configured_days:
        raise ValueError("区域只能按具体参展日保存")
    changes = body.get("changes", [])
    if not isinstance(changes, list) or len(changes) > 16:
        raise ValueError("无效区域批次")
    updates = [_record(c, cells, event, map_id, day) for c in changes]
    scope = (uid, event, day, map_id)
    from contextlib import closing
    with _DB_LOCK, closing(get_conn(db_path)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        for key, item in updates:
            args = (*scope, key)
            where = "user_id=? AND event_code=? AND day=? AND map_id=? AND id=?"
            if item is None:
                conn.execute("DELETE FROM map_regions WHERE " + where, args)
                continue
            row = conn.execute("SELECT body FROM map_regions WHERE " + where, args).fetchone()
            previous = json.loads(row[0]) if row else {}
            if all(previous.get(k) == v for k, v in item.items()):
                continue
            item.update(version=previous.get("version", 0) + 1, updated_at=datetime.now(timezone.utc).isoformat())
            conn.execute("INSERT OR REPLACE INTO map_regions(user_id,event_code,day,map_id,id,body) VALUES(?,?,?,?,?,?)",
                         (*args, json.dumps(item, ensure_ascii=False)))
        rows = conn.execute("SELECT body FROM map_regions WHERE user_id=? AND event_code=? AND day=? AND map_id=?", scope)
        return {"regions": [json.loads(r[0]) for r in rows]}
