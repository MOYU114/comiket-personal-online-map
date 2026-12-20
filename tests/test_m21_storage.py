from __future__ import annotations

import csv
import http.client
import io
import json
import multiprocessing
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from backend import auth, db, server
from backend.booth_identity import validate_location
from backend.config import load_event_config
from backend.coords import load_booth_cells, resolve_booth_coords
from backend.router import load_nav_graph, plan_route


OWNER = "fixture-alpha"
OTHER = "separate-beta"
EVENT = "C109"
ADDRESS = "東1 カ-04a"


def edit(record, **fields):
    return {"event_code": record["event_code"], "id": record["id"],
            "expected_updated_at": record["updated_at"], **fields}


def concurrent_write(database, payload, barrier, results):
    barrier.wait(timeout=15)
    try:
        saved, updated = db.upsert_user_booth(OWNER, payload, db_path=database)
        results.put(("updated" if updated else "created", saved["id"]))
    except db.BoothConflict as conflict:
        results.put((conflict.code, conflict.candidates[0]["id"]))


class TestBoothStorage(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "fixture.db"
        database_patch = patch.object(db, "DB_PATH", self.database)
        database_patch.start()
        self.addCleanup(database_patch.stop)
        db.init_db()
        with db.get_conn() as conn:
            for user_id in (OWNER, OTHER):
                conn.execute("INSERT INTO users (id, email, created_at) VALUES (?, ?, 'fixture')",
                             (user_id, f"{user_id}@example.test"))

    def create(self, booth=ADDRESS, day=1, user_id=OWNER, **fields):
        saved, updated = db.upsert_user_booth(user_id, {"event_code": EVENT, "day": day, "booth": booth, **fields})
        self.assertFalse(updated)
        self.assertEqual(saved["event_code"], EVENT)
        self.assertTrue(saved["updated_at"])
        return saved

    def conflict(self, payload, records, code="BOOTH_CONFLICT"):
        with self.assertRaises(db.BoothConflict) as raised:
            db.upsert_user_booth(OWNER, payload)
        self.assertEqual(raised.exception.code, code)
        self.assertCountEqual(raised.exception.candidates, records)

    def test_location_validation_and_current_cells(self):
        config = load_event_config()
        self.assertEqual(validate_location("東１【ｶ００４Ａ】", "", config).code, ADDRESS)
        with self.assertRaises(ValueError):
            validate_location("東1 ヒ-01", "", {**config, "booth_cells": {}})
        for cell in load_booth_cells(EVENT).values():
            code = f"{cell['hall']} {cell['block']}-{cell['number']:02d}b"
            self.assertEqual(validate_location(code, "", config).code, code)
        for code in ("東1 ア-46a", "東5 ア-04", "西1 ヒ-04a", "東7 Z-10b", "東1 カ00", "東1 カ--1",
                     "東1 カ-100", "東1 カ1.5", "東1 カ-04ba", "西4 No.000", "西3 No.12", "西3 No.12345"):
            with self.subTest(code=code), self.assertRaises(ValueError):
                self.create(code)
        for day in (0, 4, False, 1.5, "", None):
            with self.subTest(day=day), self.assertRaises(ValueError):
                self.create(day=day)
        estimate = self.create("東1 イ-58a")
        self.assertFalse(estimate["exact"])
        self.assertIsNone(estimate["cell_bbox"])

    def test_seats_normalization_identity_day_and_force_new(self):
        first = self.create("東１　ｶ―００４Ａ", artist="画师甲", handle="fixture_m21")
        self.assertEqual((first["booth"], first["space_half"]), (ADDRESS, "a"))
        second = self.create("東1 カ4B", artist="画师甲", handle="fixture_m21")
        tomorrow = self.create(day=2, handle="fixture_m21")
        elsewhere = self.create("東1 カ-05a", handle="fixture_m21")
        base = {"event_code": EVENT, "day": 1}
        for code, records in (("東１ カ４Ａ", [first]), ("東1 カ-04b", [second]),
                              ("東1 カ-04ab", [first, second]), ("東1 カ4", [first, second])):
            self.conflict({**base, "booth": code, "artist": "画师乙", "force_new": True}, records)
        self.conflict({**base, "booth": ADDRESS, "handle": first["handle"]}, [first])
        self.assertCountEqual(db.list_user_booths(OWNER), [first, second, tomorrow, elsewhere])

    def test_whole_table_unknown_and_corporate(self):
        unknown = self.create("東7 a10")
        self.assertEqual(unknown["space_half"], "")
        self.assertFalse(unknown["is_double_space"])
        whole = self.create("西1 ひ-04AB")
        for record, table in ((unknown, "東7 A-10"), (whole, "西1 ひ-04")):
            for seat in ("a", "b", "ab", ""):
                self.conflict({"event_code": EVENT, "day": 1, "booth": table + seat}, [record])
        for hall in ("西3", "西4"):
            company = self.create(f"{hall}ホール Ｎｏ．０１２３")
            self.assertEqual((company["hall"], company["map_id"], company["booth"]), (hall, "w3", f"{hall} No.0123"))
            self.conflict({"event_code": EVENT, "day": 1, "booth": f"{hall} No.123"}, [company])

    def test_force_new_never_overrides_imported_or_legacy_occupancy(self):
        original, = db.replace_user_booths(OWNER, [{"booth": ADDRESS, "day": 1, "circle": "架空堂"}])
        other, _updated = db.upsert_user_booth(OWNER, {"booth": "東1 カ-05b", "day": 1})
        for scope in ({}, {"event_code": EVENT}):
            for code, occupied in ((ADDRESS, original), ("東1 カ４AB", original), ("東1 カ-05", other)):
                payload = {**scope, "day": 1, "booth": code, "circle": "架空堂"}
                self.conflict({**payload, "force_new": True}, [occupied])
                with self.assertRaises(db.BoothConflict):
                    db.upsert_user_booth(OWNER, payload, force_new=True)
            with self.assertRaises(db.BoothConflict):
                db.patch_user_booth(OWNER, other["id"], {**scope, "booth": ADDRESS, "force_new": True})
        self.assertCountEqual(db.list_user_booths(OWNER), [original, other])

    def test_import_sync_duplicates_and_pending_location(self):
        duplicate = {"day": 1, "booth": ADDRESS, "artist": "画师甲"}
        imported = db.replace_user_booths(OWNER, [duplicate, {**duplicate, "artist": "画师乙"}])
        self.conflict({"event_code": EVENT, **duplicate}, imported)
        self.conflict(edit(imported[0], notes="拒绝覆盖"), [imported[1]])
        self.assertEqual(db.list_user_booths(OWNER), imported)
        synced = db.merge_user_booths(OWNER, [{"day": 2, "booth": ADDRESS, "artist": "社团丙"}])[-1]
        self.conflict({"event_code": EVENT, "day": 2, "booth": ADDRESS}, [synced])
        pending, = db.replace_user_booths(OWNER, [{"artist": "待定位", "map_id": "pending", "booth": "待核对原文"}])
        changed, _updated = db.upsert_user_booth(OWNER, edit(pending, notes="只更新备注"))
        self.assertEqual(changed["booth"], pending["booth"])
        located = db.patch_user_booth(OWNER, pending["id"], edit(changed, booth=ADDRESS, priority="B"))
        self.assertEqual((located["map_id"], located["priority"], located["exact"]), ("e123", "B", True))

    def test_append_links_preserves_configuration_labels_and_unknowns(self):
        links = [{"label": "原标签", "url": "https://example.test/menu"},
                 {"label": "新刊", "url": "http://example.test/books"}]
        original = self.create(artist="画师甲", circle="社团乙", links=links, priority="S", budget=5000,
                               budget_confirmed=True, queue_mins_override=35, heat_override=82, bought=True,
                               route_order=7, memo="个人备忘", notes="", venue_only=False, followers=None,
                               post_likes=0, post_bookmarks=None, popularity_preset=None, booth_tier="corner")
        addition = {"label": "追加", "url": "https://example.test/extra"}
        incoming = [{**links[0], "label": "不可改标签"}, addition, addition]
        saved, updated = db.upsert_user_booth(OWNER, edit(original, links=incoming))
        self.assertTrue(updated)
        self.assertNotEqual(original["updated_at"], saved["updated_at"])
        self.assertEqual(saved, {**original, "links": [*links, addition], "updated_at": saved["updated_at"]})
        saved = db.patch_user_booth(OWNER, saved["id"], edit(saved, new_link=addition))
        self.assertEqual(saved["links"], [*links, addition])
        with self.assertRaises(ValueError):
            db.upsert_user_booth(OWNER, edit(saved, links=[{"url": "javascript:alert(1)"}]))
        self.assertEqual(db.list_user_booths(OWNER), [saved])
        changed, _updated = db.upsert_user_booth(OWNER, edit(saved, budget=0, budget_confirmed=False,
                                                           artist="", heat_override=None, post_likes=None))
        self.assertEqual(changed, {**saved, "budget": 0, "budget_confirmed": False, "artist": "",
                                   "heat_override": None, "post_likes": None, "updated_at": changed["updated_at"]})

    def test_move_keeps_id_refreshes_geometry_and_resets_only_its_day_order(self):
        first = self.create("東1 ア-04a", route_order=2, priority="S", budget=5000)
        neighbor = self.create("東1 ア-04b", route_order=1)
        target = self.create("東7 A-10b", day=3, route_order=5)
        self.conflict(edit(first, day=3, booth=target["booth"], force_new=True), [target])
        self.assertCountEqual(db.list_user_booths(OWNER), [first, neighbor, target])
        moved, updated = db.upsert_user_booth(OWNER, edit(first, booth="西1 ひ-04ab", day=3, route_order=99,
                                                         map_id="pending", x=0, y=0, ax=0, ay=0))
        self.assertTrue(updated)
        self.assertEqual((moved["id"], moved["day"], moved["route_order"]), (first["id"], 3, 0))
        self.assertFalse(moved["is_wall"])
        resolved = resolve_booth_coords("西1 ひ-04ab")
        for field in ("hall", "map_id", "x", "y", "ax", "ay", "cell_bbox", "facing_aisle"):
            self.assertEqual(moved[field], resolved[field])
        self.assertEqual(moved["cell_dir"], resolved["dir"])
        self.assertEqual(moved["effective_tier"], resolved["booth_tier"])
        listed = db.list_user_booths(OWNER)
        self.assertCountEqual(listed, [moved, neighbor, target])
        for day, expected in ((1, [neighbor["id"]]), (3, [target["id"], moved["id"]])):
            route = plan_route(listed, day=day, mode="custom")
            self.assertEqual([step["booth_id"] for step in route["steps"]], expected)
        manual = db.patch_user_booth(OWNER, moved["id"], edit(moved, booth_tier="corner", route_order=3))
        same_day = db.patch_user_booth(OWNER, moved["id"], edit(manual, booth="東7 A-10a"))
        self.assertEqual((same_day["effective_tier"], same_day["route_order"]), ("corner", 3))

    def test_stale_versions_after_every_writer_and_deletion(self):
        original = self.create()
        self.conflict({"event_code": EVENT, "id": original["id"], "memo": "拒绝"}, [original], "BOOTH_STALE")
        with self.assertRaises(ValueError):
            self.create("東1 カ-05a", expected_updated_at=original["updated_at"])
        current = original
        for write in (lambda: db.patch_user_booth(OWNER, original["id"], {"memo": "另一端"}),
                      lambda: db.batch_update_user_booths(OWNER, "clear_day", 1),
                      lambda: db.save_user_route_order(OWNER, 1, [original["id"]]),
                      lambda: db.merge_user_booths(OWNER, [{"id": original["id"], "artist": "同步"}])):
            write()
            latest, = db.list_user_booths(OWNER)
            self.assertNotEqual(current["updated_at"], latest["updated_at"])
            self.conflict(edit(current, force_new=True), [latest], "BOOTH_STALE")
            current = latest
        self.assertTrue(db.delete_user_booth(OWNER, original["id"]))
        self.conflict(edit(current, booth=ADDRESS), [], "BOOTH_STALE")
        self.assertFalse(db.list_user_booths(OWNER))

    def test_event_switch_and_unknown_history_are_not_rebound(self):
        with db.get_conn() as conn:
            conn.execute("INSERT INTO booths(id,user_id,booth,updated_at) VALUES ('history',?,?, 'legacy')",
                         (OWNER, ADDRESS))
        unknown, = db.list_user_booths(OWNER)
        self.assertEqual(unknown["event_code"], "")
        self.conflict({**edit(unknown), "event_code": EVENT}, [], "BOOTH_STALE")
        current = self.create()
        self.create(user_id=OTHER)
        self.conflict({"event_code": EVENT, "day": 1, "booth": ADDRESS}, [current])
        next_event = {**load_event_config(), "event_code": "C110"}
        with patch.object(db, "load_event_config", return_value=next_event):
            future, _updated = db.upsert_user_booth(OWNER, {"event_code": "C110", "booth": ADDRESS, "day": 1})
            self.assertEqual(future["event_code"], "C110")
            self.conflict({**edit(current), "event_code": "C110"}, [], "BOOTH_STALE")
            self.assertFalse(db.delete_user_booth(OWNER, current["id"]))
            db.batch_update_user_booths(OWNER, "clear_day", 0)
            db.save_user_route_order(OWNER, 1, [current["id"]])
            db.replace_user_booths(OWNER, [{"id": current["id"], "artist": "新届", "day": 1, "booth": ADDRESS}])
            self.assertNotIn(current, db.list_user_booths(OWNER))
        self.assertCountEqual(db.list_user_booths(OWNER), [unknown, current])
        self.assertEqual(db.list_user_booths(OWNER, include_unassigned=False), [current])
        self.assertFalse(db.delete_user_booth(OWNER, unknown["id"]))
        db.replace_user_booths(OWNER, [])
        self.assertEqual(db.list_user_booths(OWNER), [unknown])
        self.assertNotIn("event_code", db.CSV_FIELDS)
        self.assertNotIn("updated_at", db.CSV_FIELDS)

    def test_independent_sqlite_processes_race_on_create_and_edit(self):
        context = multiprocessing.get_context("spawn")

        def race(*payloads):
            barrier = context.Barrier(len(payloads))
            results = context.Queue()
            processes = [context.Process(target=concurrent_write, args=(self.database, payload, barrier, results))
                         for payload in payloads]
            for process in processes:
                process.start()
            try:
                for process in processes:
                    process.join(timeout=20)
                    self.assertEqual(process.exitcode, 0)
                return [results.get(timeout=2) for process in processes]
            finally:
                for process in processes:
                    if process.is_alive():
                        process.terminate()
                        process.join()
                results.close()

        base = {"event_code": EVENT, "day": 1, "booth": ADDRESS, "budget": 5000}
        outcomes = race(base, {**base, "booth": "東１ カ４Ａ", "force_new": True})
        only, = db.list_user_booths(OWNER)
        self.assertCountEqual(outcomes, [("created", only["id"]), ("BOOTH_CONFLICT", only["id"])])
        outcomes = race(edit(only, notes="端甲"), edit(only, notes="端乙"))
        self.assertCountEqual(outcomes, [("updated", only["id"]), ("BOOTH_STALE", only["id"])])
        saved, = db.list_user_booths(OWNER)
        self.assertEqual(saved["budget"], 5000)
        self.assertIn(saved["notes"], ("端甲", "端乙"))

    def test_m32_south_route_api(self):
        self.start_http()
        south = [self.create(address, priority="A") for address in ("南2b1", "南2b20")]
        graph = load_nav_graph(EVENT)
        missing = {**graph, "maps": {k: v for k, v in graph["maps"].items() if k != "s12"}}
        for east in (False, True):
            expected = [self.create("東7 A-10b", priority="A")["id"]] if east else []
            target_ids = [b["id"] for b in south] + expected
            with patch("backend.router.load_nav_graph", return_value=missing):
                status, route = self.request("GET", path="/api/route?day=1")
                self.assertEqual(status, 200)
                json.dumps(route, allow_nan=False)
                self.assertEqual([s["booth_id"] for s in route["steps"]], expected)
                self.assertIn("南馆路线暂不可用", route["warnings"][0]["message"])
                self.assertCountEqual([b["id"] for b in db.list_user_booths(OWNER)], target_ids)
            status, route = self.request("GET", path="/api/route?day=1")
            self.assertEqual(status, 200)
            json.dumps(route, allow_nan=False)
            self.assertCountEqual([s["booth_id"] for s in route["steps"]], target_ids)
            self.assertNotIn("南馆路线暂不可用", str(route["warnings"]))
            if not east:
                self.assertTrue(route["steps"][1]["corridor_pts"])
                self.assertGreater(route["steps"][1]["leg_meters"], 0)

    def start_http(self):
        backup = patch.object(server, "schedule_gcs_backup")
        self.backup = backup.start()
        self.addCleanup(backup.stop)
        self.tokens = {user_id: auth.create_session(user_id) for user_id in (OWNER, OTHER)}
        httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.ComiketRequestHandler)
        self.port = httpd.server_port
        worker = threading.Thread(target=httpd.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(httpd.shutdown)

    def request(self, method, body=None, suffix="", user_id=OWNER, *, path="/api/booths"):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Content-Type": "application/json"}
        if user_id:
            headers["Authorization"] = "Bearer " + self.tokens[user_id]
        try:
            connection.request(method, path + suffix, json.dumps(body) if body else None, headers)
            response = connection.getresponse()
            if response.headers.get_content_type() == "text/csv":
                return response.status, response.read()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def stored_booths(self):
        with db.get_conn() as conn:
            return {row["id"]: dict(row) for row in conn.execute("SELECT * FROM booths")}

    def test_http_pre_event_database_upgrade_preserves_records_and_order(self):
        raw = "  東１　ｶ―００４Ａ  "
        with db.get_conn() as conn:
            conn.execute("ALTER TABLE booths DROP COLUMN event_code")
            conn.execute("ALTER TABLE booths DROP COLUMN is_example")
            conn.executemany(
                "INSERT INTO booths(id,user_id,artist,booth,updated_at,route_order,memo,heat_override,followers) "
                "VALUES (?,?,?,?,?,?,'  原备忘  ',83,-1)",
                [("first", OWNER, "虚构甲", raw, "legacy", 3),
                 ("second", OWNER, "虚构乙", raw, "legacy", 1),
                 ("third", OWNER, "虚构丙", "東1 カ-05b", "2025-01-01T00:00:00+00:00", 2),
                 ("private", OTHER, "虚构丁", raw, "legacy", 1)],
            )
        expected = {key: {**row, "event_code": EVENT, "is_example": 0} for key, row in self.stored_booths().items()}
        db.init_db()
        self.assertEqual(self.stored_booths(), expected)
        self.start_http()

        def check_views(route_ids):
            status, listing = self.request("GET")
            self.assertEqual((status, listing["unassigned_count"]), (200, 0))
            records = listing["booths"]
            self.assertEqual([record["id"] for record in records], sorted(route_ids))
            for record in records:
                stored = expected[record["id"]]
                for field in ("event_code", "updated_at", "booth", "route_order", "memo"):
                    self.assertEqual(record[field], stored[field])
            status, route = self.request("GET", path="/api/route?day=1&mode=custom")
            self.assertEqual((status, [step["booth_id"] for step in route["steps"]]), (200, route_ids))
            status, data = self.request("GET", path="/api/export/csv")
            self.assertEqual(status, 200)
            exported = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
            self.assertEqual([(row["id"], row["booth"], int(row["route_order"])) for row in exported],
                             [(row["id"], row["booth"], row["route_order"]) for row in records])
            status, result = self.request("GET", path="/api/export/markdown?mode=custom")
            self.assertEqual(status, 200)
            for artist in ("虚构甲", "虚构乙", "虚构丙", "虚构丁"):
                self.assertEqual(artist in result["markdown"], artist in [row["artist"] for row in records])
            return records

        records = check_views(["second", "third", "first"])
        self.assertEqual(self.request("GET", suffix="?scope=unassigned"), (200, {"booths": []}))
        status, saved = self.request("POST", edit(records[2], memo="新备忘"))
        self.assertEqual((status, saved["updated"], saved["booth"]["id"]), (200, True, "third"))
        self.assertNotEqual(saved["booth"]["updated_at"], expected["third"]["updated_at"])
        expected["third"].update(memo="新备忘", updated_at=saved["booth"]["updated_at"])
        status, deleted = self.request("DELETE", suffix="/second")
        self.assertEqual((status, deleted["deleted"]), (200, "second"))
        del expected["second"]
        db.init_db()
        self.assertEqual(self.stored_booths(), expected)
        self.assertEqual(check_views(["third", "first"]), [records[0], saved["booth"]])

    def test_failed_event_backfill_rolls_back_column_and_allows_retry(self):
        with db.get_conn() as conn:
            conn.execute("ALTER TABLE booths DROP COLUMN event_code")
            conn.execute("INSERT INTO booths(id,user_id,updated_at) VALUES ('first',?,'old')", (OWNER,))
            conn.execute("CREATE TRIGGER reject_upgrade BEFORE UPDATE ON booths "
                         "BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        before = self.stored_booths()
        with self.assertRaisesRegex(sqlite3.IntegrityError, "fixture"):
            db.init_db()
        self.assertEqual(self.stored_booths(), before)
        with db.get_conn() as conn:
            conn.execute("DROP TRIGGER reject_upgrade")
        db.init_db()
        self.assertEqual(self.stored_booths(), {"first": {**before["first"], "event_code": EVENT}})

    def test_http_unassigned_isolation_and_atomic_confirmation(self):
        raw = "  東１　ｶ―００４Ａ  "
        links = [{"label": "旧标签", "url": "https://example.test/old"}]
        with db.get_conn() as conn:
            conn.executemany(
                "INSERT INTO booths(id,user_id,booth,updated_at,route_order,memo,heat_override,followers,links_json) "
                "VALUES (?,?,?,?,7,'  原备忘  ',83,-1,?)",
                [(booth_id, user_id, address, version, json.dumps(links)) for booth_id, user_id, address, version in (
                    ("first", OWNER, raw, "2025-01-01T00:00:00+00:00"),
                    ("second", OWNER, raw, "legacy"),
                    ("third", OWNER, "  未能拆分的原串  ", "legacy"),
                    ("private", OTHER, raw, "legacy"),
                )],
            )
        db.init_db()
        with db.get_conn() as conn:
            conn.execute("INSERT INTO booths(id,user_id,event_code,updated_at) VALUES ('past',?,'C108','old')", (OWNER,))
        self.create(user_id=OTHER)
        before = self.stored_booths()
        self.start_http()
        scope = "?scope=unassigned"
        self.assertEqual(self.request("GET", suffix=scope, user_id=None)[0], 401)
        self.assertEqual(self.request("GET"), (200, {"booths": [], "unassigned_count": 3}))
        status, result = self.request("GET", suffix=scope)
        self.assertEqual((status, set(result)), (200, {"booths"}))
        records = result["booths"]
        self.assertEqual([record["id"] for record in records], ["first", "second", "third"])
        for record in records:
            stored = before[record["id"]]
            self.assertEqual((record["event_code"], record["booth"], record["updated_at"], record["links"]),
                             ("", stored["booth"], stored["updated_at"], links))
        private, = self.request("GET", suffix=scope, user_id=OTHER)[1]["booths"]
        self.assertEqual(private["id"], "private")
        versions = [[record["id"], record["updated_at"]] for record in reversed(records)]
        payload = {"event_code": EVENT, "versions": versions}
        self.assertEqual(self.request("POST", payload, "/confirm-event", user_id=None)[0], 401)
        self.assertEqual(self.stored_booths(), before)
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda body: self.request("POST", body, "/confirm-event"), [payload, payload]))
        self.assertCountEqual([status for status, result in responses], [200, 409])
        success = next(result for status, result in responses if status == 200)
        stale = next(result for status, result in responses if status == 409)
        self.assertEqual((stale["code"], stale["candidates"]), ("BOOTH_STALE", []))
        self.assertEqual(success["unassigned_count"], 0)
        self.assertEqual(self.request("GET"), (200, success))
        self.assertEqual(self.request("GET", suffix=scope), (200, {"booths": []}))
        self.assertEqual([record["id"] for record in success["booths"]], ["first", "second", "third"])
        for record in success["booths"]:
            stored = before[record["id"]]
            self.assertNotEqual(record["updated_at"], stored["updated_at"])
            stored.update(event_code=EVENT, updated_at=record["updated_at"])
        self.assertEqual(self.stored_booths(), before)
        self.backup.assert_called_once_with()

    def test_http_confirm_event_rejects_invalid_or_stale_snapshot(self):
        self.start_http()
        versions = [["first", "old"], ["second", "old"]]
        payload = {"event_code": EVENT, "versions": versions}

        def reject(body, user_id=OWNER):
            before = self.stored_booths()
            status, result = self.request("POST", body, "/confirm-event", user_id=user_id)
            self.assertEqual((status, result["code"], result["candidates"]), (409, "BOOTH_STALE", []))
            self.assertEqual(self.stored_booths(), before)
            self.backup.assert_not_called()

        reject(payload)
        with db.get_conn() as conn:
            conn.executemany("INSERT INTO booths(id,user_id,updated_at) VALUES (?,?,'old')",
                             [("first", OWNER), ("second", OWNER), ("private", OTHER)])
        reject({"versions": versions})
        reject({"event_code": EVENT})
        reject({**payload, "user_id": OWNER}, user_id=OTHER)
        for event_code in (None, "", "C108", 109, [EVENT]):
            with self.subTest(event_code=event_code):
                reject({**payload, "event_code": event_code})
        for invalid in (None, [], dict(versions), ["first", "old"], [versions[0]], [*versions, versions[0]],
                        [*versions, ["private", "old"]], [["first", "old", "extra"], versions[1]],
                        [["first", "wrong"], versions[1]], [[" ", "old"], versions[1]], [["first", ""], versions[1]],
                        [[1, "old"], versions[1]], [["first", False], versions[1]], [[[], "old"], versions[1]]):
            with self.subTest(versions=invalid):
                reject({**payload, "versions": invalid})
        with db.get_conn() as conn:
            conn.execute("UPDATE booths SET updated_at = 'new' WHERE id = 'second'")
        reject(payload)
        current = self.create(day=3)
        fresh = [versions[0], ["second", "new"]]
        reject({**payload, "force_new": True})
        reject({**payload, "versions": [*fresh, [current["id"], current["updated_at"]]], "force_new": True})
        self.assertEqual(len(self.request("GET", suffix="?scope=unassigned")[1]["booths"]), 2)
        confirmation = {**payload, "versions": fresh}
        status, result = self.request("POST", confirmation, "/confirm-event")
        self.assertEqual((status, result["unassigned_count"]), (200, 0))
        self.assertEqual([record["id"] for record in result["booths"]], ["first", "second", current["id"]])
        self.assertEqual(result["booths"][2], current)
        self.assertEqual(self.request("GET"), (200, result))
        status, stale = self.request("POST", confirmation, "/confirm-event")
        self.assertEqual((status, stale["code"]), (409, "BOOTH_STALE"))
        self.backup.assert_called_once_with()

    def test_http_session_isolation_create_edit_stale_and_patch_move(self):
        self.start_http()
        payload = {"event_code": EVENT, "day": 1, "booth": ADDRESS, "user_id": OTHER}
        self.assertEqual(self.request("POST", payload, user_id=None)[0], 401)
        status, result = self.request("POST", payload)
        first = result["booth"]
        self.assertEqual((status, result["updated"], result["booths"]), (201, False, [first]))
        self.assertEqual(self.request("GET")[1]["booths"], [first])
        self.assertNotIn("user_id", first)
        self.assertEqual(first["event_code"], EVENT)
        self.assertTrue(first["updated_at"])
        path = "/" + first["id"]
        for method, suffix in (("POST", ""), ("PATCH", path)):
            status, denied = self.request(method, edit(first, memo="越权"), suffix, OTHER)
            self.assertEqual((status, denied["code"], denied["candidates"]), (409, "BOOTH_STALE", []))
        self.assertFalse(self.request("GET", user_id=OTHER)[1]["booths"])
        self.assertEqual(self.request("POST", {"id": first["id"], "booth": ADDRESS}, user_id=OTHER)[0], 409)
        status, result = self.request("POST", edit(first, notes="已确认"))
        saved = result["booth"]
        self.assertEqual((status, result["updated"], saved["id"]), (200, True, first["id"]))
        status, stale = self.request("POST", edit(first, notes="过期"))
        self.assertEqual((status, stale["code"], stale["candidates"]), (409, "BOOTH_STALE", [saved]))
        target = self.create(day=2)
        status, conflict = self.request("PATCH", edit(saved, day=2, force_new=True), path)
        self.assertEqual((status, conflict["code"], conflict["candidates"]), (409, "BOOTH_CONFLICT", [target]))
        self.assertTrue(conflict["error"])
        self.assertEqual(self.request("PATCH", edit(target, memo="不能换对象"), path)[0], 400)
        for method, suffix in (("POST", ""), ("PATCH", path)):
            status, invalid = self.request(method, edit(saved, booth="東１ ア-４６a"), suffix)
            self.assertEqual((status, invalid["code"]), (400, "BOOTH_HALL_CONFLICT"))
            self.assertIn("東2", invalid["error"])
        self.assertEqual(self.backup.call_count, 2)
        status, moved = self.request("PATCH", edit(saved, day=2, booth="東7 A-10b"), path)
        self.assertEqual((status, moved["booth"]["id"], moved["booth"]["map_id"]), (200, first["id"], "e7"))
        self.assertCountEqual(moved["booths"], [moved["booth"], target])
        self.assertEqual(self.request("DELETE", suffix=path)[0], 200)
        status, deleted = self.request("POST", edit(moved["booth"], notes="不可复活"))
        self.assertEqual((status, deleted["code"], deleted["candidates"]), (409, "BOOTH_STALE", []))

    def test_http_retry_and_legacy_clients(self):
        self.start_http()
        with db.get_conn() as conn:
            conn.execute("INSERT INTO booths(id,user_id,booth,updated_at) VALUES ('older',?,?, 'legacy')",
                         (OWNER, ADDRESS))
        self.assertEqual(self.request("GET")[1], {"booths": [], "unassigned_count": 1})
        payload = {"day": 1, "booth": ADDRESS, "handle": "fixture_m21"}
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda body: self.request("POST", body), [payload, {**payload, "force_new": True}]))
        self.assertEqual(sorted(status for status, result in responses), [201, 409])
        only, = self.request("GET")[1]["booths"]
        created = next(result for status, result in responses if status == 201)
        self.assertEqual((created["booths"], created["unassigned_count"]), ([only], 1))
        self.assertEqual(self.request("POST", payload)[0], 409)
        self.assertEqual(self.request("POST", {**payload, "booth": "東1 カ-05a"})[0], 201)
        for scope in ({}, {"event_code": EVENT}):
            status, missing = self.request("POST", {**scope, "id": only["id"], "notes": "不可跳过版本", "force_new": True})
            self.assertEqual((status, missing["code"], missing["candidates"]), (409, "BOOTH_STALE", [only]))
        self.assertEqual(self.request("POST", edit(only, notes="已确认"))[0], 200)
        status, result = self.request("PATCH", {"bought": True}, "/" + only["id"])
        self.assertEqual((status, result["booth"]["bought"], result["booth"]["notes"]), (200, True, "已确认"))
        self.assertEqual(result["unassigned_count"], 1)
        self.assertEqual(len(result["booths"]), 2)
        self.assertTrue(all(record["event_code"] == EVENT for record in result["booths"]))
