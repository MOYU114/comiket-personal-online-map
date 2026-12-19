#!/usr/bin/env python3
"""Local HTTP fixture for tests/m17_pwa_browser.js (Chrome offline simulation)."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import auth, db, server  # noqa: E402


class QuietHandler(server.ComiketRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return


def main() -> int:
    tmp = tempfile.TemporaryDirectory()
    db_path = Path(tmp.name) / "m17_browser.db"
    with patch.object(db, "DB_PATH", db_path), patch.object(server, "DB_PATH", db_path), \
            patch.object(server, "schedule_gcs_backup", lambda: None):
        db.init_db(db_path)
        server.reset_rate_limits()
        user, token = auth.register_email_user("fixture.m17@example.test", "FixturePass123", "M17 Fixture")
        booths = db.replace_user_booths(user["id"], [
            {"id": "m17a", "day": 1, "priority": "S", "artist": "架空画师甲", "circle": "架空社团甲",
             "booth": "東1 ア-04ab", "budget": 3000, "memo": "原备注"},
            {"id": "m17b", "day": 1, "priority": "A", "artist": "架空画师乙", "circle": "架空社团乙",
             "booth": "東1 ア-06b", "budget": 1500, "memo": ""},
        ])
        with ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler) as httpd:
            port = httpd.server_address[1]
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            print(json.dumps({
                "port": port,
                "token": token,
                "uid": user["id"],
                "booths": [{"id": b["id"], "booth": b["booth"], "artist": b["artist"]} for b in booths],
            }), flush=True)
            sys.stdin.readline()
            httpd.shutdown()
    tmp.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
