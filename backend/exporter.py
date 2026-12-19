"""Export synced Obsidian Markdown checklist + planned routes from SQLite booths."""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from typing import Any

from .config import load_event_config
from .db import get_conn, get_planner_weights, init_db, list_user_booths
from .router import plan_route
from .route_plan import read_route


def generate_markdown(
    booths: list[dict[str, Any]] | None = None,
    entries_by_day: dict[int, str] | None = None,
    mode: str = "smart",
    ticket_type: str | None = None,
    config: dict[str, Any] | None = None,
    user_id: str | None = None,
    db_path: Path | None = None,
) -> str:
    cfg = config or load_event_config()
    weights = get_planner_weights(user_id, db_path=db_path) if user_id else None
    if booths is not None:
        items = booths
    elif user_id is not None:
        items = list_user_booths(user_id, db_path=db_path)
    else:
        items = []

    entries = entries_by_day or {int(k): v for k, v in cfg["default_entries"].items()}

    selected_all = [b for b in items if b["priority"] != "NONE"]
    total_budget = sum(b["budget"] for b in selected_all)
    cny_rate = float(cfg.get("jpy_to_cny", 0.048))
    today = date.today().isoformat()
    code = cfg["event_code"]

    lines = [
        "---",
        f"title: {code} 关注画师参展清单",
        f"account: \"{cfg.get('account', '')}\"",
        f"event: {cfg['event_name']}",
        f"updated: {today}",
        f"budget_jpy: {total_budget}",
        "tags:",
        "  - Comiket",
        f"  - {code}",
        "  - 画师清单",
        "---",
        "",
        f"# {cfg['event_name']} 关注画师参展清单 & 路线规划",
        "",
        f"> 已选 **{len(selected_all)}** 摊次 ｜ 预估总预算：**¥{total_budget:,}**（约 ¥{round(total_budget * cny_rate):,} RMB）",
        "> 数据源：Comiket Planner SQLite 个人清单（自动导出）",
        "",
    ]

    routes = {}
    for day_info in cfg["days"]:
        d = int(day_info["day"])
        if user_id and booths is None:
            r = read_route(user_id, d, (entries_by_day or {}).get(d), ticket_type, mode, db_path=db_path, export=True)
        else:
            r = plan_route(items, day=d, entry_id=entries.get(d), mode=mode, ticket_type=ticket_type or "early",
                           config=cfg, planner_weights=weights)
        routes[d] = r
        day_booths = [b for b in items if b["day"] == d]
        day_budget = sum(b["budget"] for b in day_booths if b["priority"] != "NONE")

        lines.append(f"## {day_info['full_label']}")
        lines.append("")
        lines.append(f"- **入口**：{r['entry']['label']} ｜ **入场票种**：{r.get('ticket_label', '早鸟票 (10:30)')}")
        lines.append("- **通行偏好**：" + ("右行优先" if r.get("preferred_side") == "right" else "左行优先"))
        lines.append(
            f"- **已选**：{len(r['steps'])} 摊 ｜ **预估步行**：约 {r['total_meters']}m（步行 {r.get('total_walk_mins', 0)}分 + 排队 {r.get('total_queue_mins', 0)}分，预计 {r.get('finish_clock', '')} 买完）｜ **当日预算**：¥{day_budget:,}"
        )
        for w in (r.get("warnings") or []):
            lines.append(f"- ⚠️ {w['message']}")
        lines.append("")

        if r["steps"]:
            lines.append("### 推荐逛展顺序（热度感知 + 时间轴路径规划）")
            for s in r["steps"]:
                b = s["booth"]
                if s["cross_hall"]:
                    lines.append(f"> 🚶 跨馆移动：{s['via']}（约 {s['leg_meters']}m / {s['leg_mins']}分）")
                    lines.append("")
                chk = "x" if b["bought"] else " "
                tier_tag = f"（{s.get('tier_icon', '')}{s.get('tier_label', '')}·热度{s.get('heat_score', 0)}）"
                eta_tag = f"`{s.get('eta_str', '')}` 排~{s.get('queue_mins', 0)}分"
                links_md = " · ".join(f"[{l['label']}]({l['url']})" for l in b["links"])
                memo_part = f" ｜ 个人备注：{b['memo']}" if b["memo"] else ""
                lines.append(
                    f"- [{chk}] **#{s['order']} [{b['priority']}] {b['booth']}**{tier_tag} {eta_tag} ｜ **{b['artist']}**（`{b['handle']}` / {b['circle']}）｜ {b['genre']}（{b['characters']}）｜ ¥{b['budget']:,} ｜ {b['notes']}{memo_part} ｜ {links_md}"
                )
            lines.append("")

        skipped = [b for b in day_booths if b["priority"] == "NONE"]
        if skipped:
            lines.append("### 暂不前往（未勾选）")
            for b in skipped:
                lines.append(f"- [ ] ~~{b['booth']} ｜ {b['artist']}（{b['circle']}）｜ {b['genre']}~~")
            lines.append("")

    lines.append("## 全量同步总表")
    lines.append("")
    lines.append("| 状态 | 优先级 | 路线顺 | 日期 | 展位号 | 画师（社团） | 领域 + 角色 | 预算(¥) | 备注 | 宣传推文 |")
    lines.append("| :---: | :---: | :---: | :--- | :--- | :--- | :--- | ---: | :--- | :--- |")
    for day_info in cfg["days"]:
        d = int(day_info["day"])
        r = routes[d]
        ord_map = {s["booth_id"]: s["order"] for s in r["steps"]}
        for b in [x for x in items if x["day"] == d]:
            status = "✅已买" if b["bought"] else ("☑️要去" if b["priority"] != "NONE" else "☐不去")
            pr = "-" if b["priority"] == "NONE" else b["priority"]
            ord_s = f"#{ord_map[b['id']]}" if b["id"] in ord_map else "-"
            wall = "(壁)" if b["is_wall"] else ""
            links_md = " / ".join(f"[{l['label']}]({l['url']})" for l in b["links"])
            note = f"{b['notes']}；{b['memo']}" if b["memo"] else b["notes"]
            lines.append(
                f"| {status} | {pr} | {ord_s} | {d}日目 | `{b['booth']}`{wall} | **{b['artist']}** ({b['circle']}) | {b['genre']}（{b['characters']}） | {b['budget']:,} | {note} | {links_md} |"
            )

    return "\n".join(lines) + "\n"


def _resolve_cli_user_id(user_query: str | None, db_path: Path | None = None) -> str | None:
    init_db(db_path)
    with get_conn(db_path) as conn:
        if user_query:
            row = conn.execute(
                "SELECT id FROM users WHERE id = ? OR lower(email) = lower(?) LIMIT 1",
                (user_query, user_query),
            ).fetchone()
            return row["id"] if row else None
        row = conn.execute("SELECT id FROM users ORDER BY created_at ASC LIMIT 1").fetchone()
        return row["id"] if row else None


def main() -> None:
    parser = argparse.ArgumentParser(description="Export Comiket SQLite checklist to synced Obsidian Markdown.")
    parser.add_argument("--user", help="User email or ID (defaults to first user in SQLite DB)")
    parser.add_argument("--db", type=Path, help="Optional SQLite DB path")
    parser.add_argument("--out", type=Path, help="Output Markdown file path (prints to stdout if omitted)")
    parser.add_argument("--mode", default="smart", choices=["smart", "strict", "shortest", "custom"])
    parser.add_argument("--ticket", choices=["early", "am", "pm"])
    args = parser.parse_args()

    uid = _resolve_cli_user_id(args.user, db_path=args.db)
    md = generate_markdown(user_id=uid, mode=args.mode, ticket_type=args.ticket, db_path=args.db)
    if args.out:
        args.out.write_text(md, encoding="utf-8")
        print(f"Exported Markdown to {args.out}")
    else:
        print(md)


if __name__ == "__main__":
    main()
