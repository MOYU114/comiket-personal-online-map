"""scripts/review_screenshots.py: throwaway local demo account for review screenshots (jing 2026-12-19)."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import review_screenshots as rs  # noqa: E402


class ReviewScreenshotsTests(unittest.TestCase):
    def test_env_strips_production_settings(self) -> None:
        fake = {"GCS_BUCKET": "prod", "GOOGLE_OAUTH_CLIENT_ID": "x", "K_SERVICE": "svc", "PORT": "8080",
                "ALLOW_REGISTRATION": "false", "PATH": os.environ.get("PATH", "")}
        with mock.patch.dict(os.environ, fake, clear=True):
            env = rs._safe_env(Path("/tmp/x.db"))
        for key in ("GCS_BUCKET", "GOOGLE_OAUTH_CLIENT_ID", "K_SERVICE", "PORT"):
            self.assertNotIn(key, env)
        self.assertEqual(env["DB_PATH"], "/tmp/x.db")
        self.assertEqual(env["ALLOW_REGISTRATION"], "true")

    def test_local_app_seeds_logged_in_demo_account_in_temp_db(self) -> None:
        app = rs.LocalApp()
        try:
            app.start()
            notes = app.seed()
            me = app.api("GET", "/api/auth/me")
            self.assertTrue(me.get("authenticated"), me)
            booths = app.api("GET", "/api/booths").get("booths") or []
            self.assertGreaterEqual(len([b for b in booths if str(b.get("day")) == "1"]), 4, notes)
            self.assertTrue(app.cookies())
            self.assertTrue((app.tmp / "comiket.db").is_file())
            self.assertFalse(str(app.tmp).startswith(str(rs.ROOT)))
        finally:
            app.stop()
        self.assertFalse(app.tmp.exists())

    def test_page_specs(self) -> None:
        pages = rs._parse_pages(["home=/", "route=#route", "bad name=/x"])
        self.assertEqual([p["name"] for p in pages], ["home", "route", "bad-name"])
        self.assertEqual(pages[1]["path"], "#route")


if __name__ == "__main__":
    unittest.main()
