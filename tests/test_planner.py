"""Unit tests for Comiket Planner backend modules."""
from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend import cloud_sync
from backend.config import DATA_DIR, load_event_config
from backend.coords import resolve_booth_coords
from backend.exporter import generate_markdown
from backend.router import plan_route
from backend.server import _check_basic_auth
from backend.storage import delete_booth, load_booths, patch_booth, save_booths, save_route_order, upsert_booth
from backend.x_fetcher import parse_comiket_metadata, parse_x_url


class TestCoords(unittest.TestCase):
    def test_resolve_east_wall_and_island(self) -> None:
        r1 = resolve_booth_coords("東1 ア-04ab")
        self.assertIsNotNone(r1)
        self.assertEqual(r1["map_id"], "e123")
        self.assertTrue(r1["is_wall"])
        self.assertAlmostEqual(r1["x"], 95.8, delta=0.5)

        r2 = resolve_booth_coords("東２ ス27ab")
        self.assertIsNotNone(r2)
        self.assertEqual(r2["booth"], "東2 ス-27ab")
        self.assertEqual(r2["map_id"], "e123")
        self.assertFalse(r2["is_wall"])

    def test_resolve_east7_and_west12(self) -> None:
        e7 = resolve_booth_coords("東7 I-13ab")
        self.assertIsNotNone(e7)
        self.assertEqual(e7["map_id"], "e7")

        w1 = resolve_booth_coords("西1 ひ-04a")
        self.assertIsNotNone(w1)
        self.assertEqual(w1["map_id"], "w12")
        self.assertEqual(w1["hall"], "西1")

        w2 = resolve_booth_coords("西2 あ-58ab")
        self.assertIsNotNone(w2)
        self.assertTrue(w2["is_wall"])

    def test_resolve_corporate(self) -> None:
        corp = resolve_booth_coords("西3ホール No.1111")
        self.assertIsNotNone(corp)
        self.assertEqual(corp["map_id"], "w3")


class TestStorageAndRouter(unittest.TestCase):
    def test_csv_roundtrip_and_auto_coords(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "booths.csv"
            saved, updated = upsert_booth(
                {
                    "day": 1,
                    "artist": "Test Artist",
                    "handle": "test_artist",
                    "circle": "Test Circle",
                    "booth": "東1 カ-15a",
                    "priority": "S",
                    "budget": 2500,
                    "links": [{"label": "告知", "url": "https://x.com/test_artist/status/1"}],
                },
                csv_path=csv_path,
            )
            self.assertFalse(updated)
            self.assertEqual(saved["handle"], "@test_artist")
            self.assertEqual(saved["map_id"], "e123")
            self.assertGreater(saved["x"], 80.0)

            # Merge update by same handle + day
            saved2, updated2 = upsert_booth(
                {
                    "day": 1,
                    "artist": "Test Artist",
                    "handle": "@test_artist",
                    "booth": "東1 カ-15a",
                    "priority": "A",
                    "links": [{"label": "お品書き", "url": "https://x.com/test_artist/status/2"}],
                },
                csv_path=csv_path,
            )
            self.assertTrue(updated2)
            self.assertEqual(saved2["id"], saved["id"])
            self.assertEqual(len(saved2["links"]), 2)

            # Patch bought status
            patched = patch_booth(saved["id"], {"bought": True, "memo": "优先买限定"}, csv_path=csv_path)
            self.assertIsNotNone(patched)
            self.assertTrue(patched["bought"])
            self.assertEqual(patched["memo"], "优先买限定")

            # Delete
            self.assertTrue(delete_booth(saved["id"], csv_path=csv_path))
            self.assertEqual(load_booths(csv_path=csv_path), [])

    def test_route_planning_strict_priority(self) -> None:
        booths = load_booths(csv_path=DATA_DIR / "booths.example.csv")
        cfg = load_event_config()
        route = plan_route(booths, day=1, entry_id="e1_galleria", mode="strict", config=cfg)
        self.assertGreater(len(route["steps"]), 0)
        self.assertGreater(route["total_meters"], 0)
        # Verify priorities are non-decreasing (S <= A <= B <= C)
        ranks = [cfg["prio_meta"][s["booth"]["priority"]]["rank"] for s in route["steps"]]
        self.assertEqual(ranks, sorted(ranks))
        # Same-map legs must have corridor polylines
        for s in route["steps"]:
            if not s["cross_hall"]:
                self.assertIsNotNone(s["corridor_pts"])
                self.assertGreaterEqual(len(s["corridor_pts"]), 2)

    def test_custom_route_order_persistence_and_planning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "booths.csv"
            a, _ = upsert_booth({"day": 1, "artist": "A", "booth": "東1 ア-04ab", "priority": "S"}, force_new=True, csv_path=csv_path)
            b, _ = upsert_booth({"day": 1, "artist": "B", "booth": "東1 ア-17ab", "priority": "B"}, force_new=True, csv_path=csv_path)
            c, _ = upsert_booth({"day": 1, "artist": "C", "booth": "東2 ス-27ab", "priority": "A"}, force_new=True, csv_path=csv_path)

            # Force custom order: C -> B -> A (ignoring priority)
            booths = save_route_order(1, [c["id"], b["id"], a["id"]], csv_path=csv_path)
            route = plan_route(booths, day=1, entry_id="e1_galleria", mode="custom")
            self.assertEqual([s["booth_id"] for s in route["steps"]], [c["id"], b["id"], a["id"]])
            self.assertGreater(route["total_meters"], 0)

    def test_markdown_export(self) -> None:
        booths = load_booths(csv_path=DATA_DIR / "booths.example.csv")
        md = generate_markdown(booths=booths)
        self.assertIn("# Comic Market 109", md)
        self.assertIn("全量同步总表", md)


class TestXParser(unittest.TestCase):
    def test_parse_urls_and_japanese_tweet(self) -> None:
        t = parse_x_url("https://x.com/sample_artist/status/1234567890123456789")
        self.assertEqual(t["type"], "tweet")
        self.assertEqual(t["screen_name"], "sample_artist")

        p = parse_x_url("@sample_circle")
        self.assertEqual(p["type"], "profile")
        self.assertEqual(p["screen_name"], "sample_circle")

        meta = parse_comiket_metadata(
            "✨✨ #C109 お品書き ✨✨\n12/29(火) 1日目 【東2 ス-27ab】\nブルアカ4点セット¥3,000！",
            author_name="SampleArtist_1日目東２ス27ab",
        )
        self.assertEqual(meta["day"], 1)
        self.assertEqual(meta["booth"], "東2 ス-27ab")
        self.assertEqual(meta["budget"], 3000)
        self.assertTrue(meta["menu_ready"])
        self.assertIn("蔚蓝档案", meta["genre"])


class TestCloudSyncAndAuth(unittest.TestCase):
    def test_basic_auth_toggle(self) -> None:
        with mock.patch.dict(os.environ, {"APP_PASSWORD": ""}, clear=False):
            self.assertTrue(_check_basic_auth(None))

        with mock.patch.dict(os.environ, {"APP_USERNAME": "demo_user", "APP_PASSWORD": "secret123"}, clear=False):
            self.assertFalse(_check_basic_auth(None))
            bad = "Basic " + base64.b64encode(b"demo_user:wrong").decode()
            good = "Basic " + base64.b64encode(b"demo_user:secret123").decode()
            self.assertFalse(_check_basic_auth(bad))
            self.assertTrue(_check_basic_auth(good))

    def test_cloud_sync_status_and_mocked_sheets_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "booths.csv"
            upsert_booth(
                {"day": 1, "artist": "CloudArtist", "handle": "@cloud_a", "booth": "東1 ア-04ab", "priority": "S", "budget": 3000},
                csv_path=csv_path,
            )

            env = {
                "GOOGLE_DRIVE_FILE_ID": "drive_file_123",
                "GOOGLE_SHEET_ID": "sheet_abc_456",
                "GOOGLE_SHEET_TAB": "booths",
                "AUTO_SYNC_CLOUD": "true",
                "GOOGLE_ACCESS_TOKEN": "fake_tok",
            }
            with mock.patch.dict(os.environ, env, clear=False):
                st = cloud_sync.get_sync_status()
                self.assertTrue(st["configured"])
                self.assertEqual(st["targets"], ["gdrive", "gsheets"])
                self.assertTrue(st["auto_sync"])

                captured = {}

                def fake_api(url: str, method: str = "GET", body: bytes | None = None, content_type: str = "", token: str = "") -> bytes:
                    if "upload/drive/v3" in url:
                        captured["drive_csv"] = body
                        return json.dumps({"id": "drive_file_123"}).encode("utf-8")
                    if ":clear" in url:
                        return b"{}"
                    if "spreadsheets/sheet_abc_456/values/" in url and method == "PUT":
                        captured["sheet_payload"] = json.loads(body.decode("utf-8"))
                        return b"{}"
                    if "spreadsheets/sheet_abc_456/values/" in url and method == "GET":
                        return json.dumps({"values": captured["sheet_payload"]["values"]}).encode("utf-8")
                    return b"{}"

                with mock.patch.object(cloud_sync, "_api_request", side_effect=fake_api):
                    push_res = cloud_sync.push_all(csv_path=csv_path)
                    self.assertTrue(push_res["ok"])
                    self.assertIn("drive_csv", captured)
                    self.assertEqual(len(captured["sheet_payload"]["values"]), 2)

                    # Wipe local file and pull back from mocked Google Sheets
                    csv_path.unlink()
                    pull_res = cloud_sync.pull_all(csv_path=csv_path)
                    self.assertTrue(pull_res["ok"])
                    self.assertEqual(len(pull_res["booths"]), 1)
                    self.assertEqual(pull_res["booths"][0]["artist"], "CloudArtist")


if __name__ == "__main__":
    unittest.main()
