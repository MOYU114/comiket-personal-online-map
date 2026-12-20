"""M20 phases 1 and 2: fictional stops, disposable databases and local HTTP only."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib import error, request

from backend import auth, db, exporter, pdf_exporter, route_plan, router, server

ROOT = Path(__file__).resolve().parents[1]


def sample(day=1, count=19):
    return [dict(id=f"stop{day}{number:02}", artist="样例 <甲> & 乙" if number == 1 else f"示例 {number}",
                 booth=f"東1 ア-{number:02}a", day=day, priority="BCSA"[(number - 1) % 4], route_order=number)
            for number in range(1, count + 1)]


def ids(route):
    return [step["booth_id"] for step in route["steps"]]


def payload(route, **changes):
    body = dict(day=route["day"], ticket=route["ticket_type"],
                version=route["edit"]["version"], ordered_ids=ids(route), locks=route["edit"]["locks"])
    return {**body, **changes}


def booth_edit(record, **changes):
    return dict(id=record["id"], event_code=record["event_code"], expected_updated_at=record["updated_at"], **changes)


class RouteEditorTests(unittest.TestCase):
    uid = "demoacct"

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "editor.db"
        path_patch = patch.object(db, "DB_PATH", self.path)
        path_patch.start()
        self.addCleanup(path_patch.stop)
        db.init_db()
        with db.get_conn() as conn:
            conn.executemany("INSERT INTO users(id,email,created_at) VALUES (?,?,?)",
                             [(key, key, "now") for key in (self.uid, "other")])
        db.replace_user_booths(self.uid, sample() + sample(2, 2))
        db.replace_user_booths("other", sample(1, 3))
        self.route = route_plan.read_route(self.uid)
        self.ids = ids(self.route)

    def edit(self, body, confirm=False):
        return route_plan.edit_route(self.uid, body, confirm=confirm)

    def saved(self, day=1):
        with db.get_conn() as conn:
            row = conn.execute("SELECT plan FROM route_plans WHERE user_id=? AND event=? AND day=?",
                               (self.uid, db.load_event_config()["event_code"], day)).fetchone()
        return json.loads(row[0]) if row else {}

    def stored(self):
        with db.get_conn() as conn:
            return {row["id"]: dict(row) for row in conn.execute("SELECT * FROM booths")}

    def test_t1_t2_t17_suggestion_side_only_and_mixed_atomic_rollback(self):
        db.batch_update_user_booths(self.uid, "reset_order", 1)
        original = route_plan.read_route(self.uid)
        self.assertFalse(original["edit"]["fixed"])
        self.assertFalse(original["edit"]["legacy"])
        self.assertEqual(original["preferred_side"], "left")
        snapshot = self.saved()
        self.assertTrue(snapshot['implicit'])
        self.assertEqual(snapshot['ordered_ids'], ids(original))
        self.assertEqual(snapshot['revision'], 0)
        side = dict(day=1, preferred_side="right", side_version=original["edit"]["side_version"])
        right = self.edit(side, True)["route"]
        self.assertFalse(right["edit"]["fixed"])
        self.assertEqual(right["edit"]["version"], original["edit"]["version"])
        self.assertEqual(right["steps"], original["steps"])
        self.assertEqual(route_plan.read_route(self.uid, 2)["preferred_side"], "right")
        self.assertEqual(route_plan.read_route("other")["preferred_side"], "left")
        self.assertEqual(self.saved(), snapshot)
        with self.assertRaises(route_plan.RouteConflict):
            self.edit({**payload(right), **side}, True)
        with db.get_conn() as conn:
            conn.execute("CREATE TRIGGER reject_side BEFORE UPDATE ON route_preferences BEGIN SELECT RAISE(ABORT, 'test'); END")
        mixed = payload(right, preferred_side="left", side_version=right["edit"]["side_version"])
        with self.assertRaises(sqlite3.IntegrityError):
            self.edit(mixed, True)
        self.assertEqual(self.saved(), snapshot)
        self.assertEqual(route_plan.read_route(self.uid), right)
        with db.get_conn() as conn:
            conn.execute("DROP TRIGGER reject_side")
        fixed = self.edit(mixed, True)["route"]
        self.assertTrue(fixed["edit"]["fixed"])
        self.assertFalse(fixed["edit"]["legacy"])
        self.assertEqual(ids(fixed), ids(original))
        self.assertEqual(fixed["preferred_side"], "left")
        self.assertEqual(route_plan.read_route(self.uid), fixed)

    def test_t2_same_version_concurrent_confirmation_only_one_writer(self):
        body = payload(self.route, preferred_side="right", side_version=self.route["edit"]["side_version"])

        def commit():
            try:
                return self.edit(body, True)["route"]["edit"]["revision"]
            except route_plan.RouteConflict:
                return "conflict"

        with ThreadPoolExecutor(2) as pool:
            results = [pool.submit(commit) for _ in range(2)]
        self.assertCountEqual([job.result() for job in results], [1, "conflict"])
        self.assertEqual(self.saved()["revision"], 1)

    def test_t3_local_strict_and_boundary_costs(self):
        result = self.edit(payload(self.route, strategy="strict", selected_ids=self.ids[4:8]))
        planned = result["route"]
        expected = self.ids[:4] + self.ids[6:8] + self.ids[4:6] + self.ids[8:]
        self.assertEqual(ids(planned), expected)
        self.assertEqual(result["groups"][0]["boundaries"], ["前段衔接", "后段衔接"])
        self.assertNotEqual(planned["steps"][8]["corridor_pts"], self.route["steps"][8]["corridor_pts"])
        expected[6:8] = reversed(expected[6:8])
        changed = self.edit(payload(planned, ordered_ids=expected), True)["route"]
        self.assertEqual(ids(changed), expected)
        self.assertEqual(changed["steps"], route_plan.read_route(self.uid)["steps"])

    def test_t4_t19_multi_selection_de_duplicates_and_preserves_gaps(self):
        selection = [self.ids[number - 1] for number in (18, 3, 4, 12, 5, 11, 10, 17, 4)]
        for strategy in ("strict", "smart", "shortest"):
            result = self.edit(payload(self.route, strategy=strategy, selected_ids=selection, request_id=9))
            self.assertEqual(result["request_id"], 9)
            self.assertEqual([(group["first"], group["last"]) for group in result["groups"]], [(3, 5), (10, 12), (17, 18)])
            steps = result["route"]["steps"]
            slots = [i for i, key in enumerate(self.ids) if key in selection]
            planned = ids(result['route'])
            self.assertCountEqual([planned[i] for i in slots], set(selection))
            if strategy == 'strict':
                ranks = ['SABC'.index(steps[i]['booth']['priority']) for i in slots]
                self.assertEqual(ranks, sorted(ranks))
                self.assertNotEqual(set(planned[2:5]), set(self.ids[2:5]))
            for start, end in ((0, 2), (5, 9), (12, 16), (18, 19)):
                self.assertEqual(ids(result["route"])[start:end], self.ids[start:end])
                for index in range(start + 1, end):
                    self.assertEqual(steps[index]["corridor_pts"], self.route["steps"][index]["corridor_pts"])
            for chosen in ([], self.ids[:1], self.ids[:5], self.ids[-4:], self.ids):
                current = self.edit(payload(self.route, strategy=strategy, selected_ids=chosen))["route"]
                self.assertCountEqual(ids(current), self.ids)
        selection.remove(self.ids[10])
        split = self.edit(payload(self.route, strategy="strict", selected_ids=selection))
        self.assertFalse(any('没有相邻' in item['reason'] for item in split['groups']))
        self.assertEqual(ids(split['route'])[10], self.ids[10])
        sparse_ranks = ['SABC'.index(step['booth']['priority']) for step in split['route']['steps']
                        if step['booth_id'] in selection]
        self.assertEqual(sparse_ranks, sorted(sparse_ranks))
        self.assertFalse(self.saved())
        self.assertEqual(self.route, route_plan.read_route(self.uid))

    def test_t7_t20_directed_walk_chain_and_explicit_release(self):
        pairs = [self.ids[4:6], self.ids[5:7]]
        route = self.edit(payload(self.route, locks=pairs), True)["route"]
        legs = self.saved()["locked_legs"]
        self.assertTrue(all(leg["edges"] and len(leg["path"]) >= 3 for leg in legs))
        moved = self.ids[4:7] + self.ids[:4] + self.ids[7:]
        moved_route = self.edit(payload(route, ordered_ids=moved), True)["route"]
        self.assertEqual(self.saved()["locked_legs"], legs)
        self.assertEqual(moved_route["steps"][1]["corridor_pts"], route["steps"][5]["corridor_pts"])
        for bad in (moved[::-1], moved[:1] + moved[3:] + moved[1:3]):
            with self.assertRaises(ValueError):
                self.edit(payload(moved_route, ordered_ids=bad), True)
        with self.assertRaises(ValueError):
            self.edit(payload(moved_route, locks=[]), True)
        strict = self.edit(payload(moved_route, strategy="strict"))
        self.assertIn("冲突", strict["groups"][0]["reason"])
        self.assertEqual(ids(strict["route"]), moved)
        partial = self.edit(payload(moved_route, selected_ids=moved[1:6], strategy="shortest"))
        self.assertEqual(ids(partial["route"])[:3], moved[:3])
        self.assertIn("选区外", partial["groups"][0]["reason"])
        for strategy in ("smart", "shortest"):
            planned = self.edit(payload(moved_route, strategy=strategy))["route"]
            start = ids(planned).index(moved[0])
            self.assertEqual(ids(planned)[start:start + 3], moved[:3])
        released = self.edit(payload(moved_route, locks=pairs[:1], unlocked=pairs[1:]), True)["route"]
        self.assertEqual(self.saved()["locked_legs"], legs[:1])
        self.assertEqual(released["steps"][2]["corridor_pts"], moved_route["steps"][2]["corridor_pts"])

    def test_t10_t20_crud_and_external_replacement(self):
        route = self.edit(payload(self.route, locks=[self.ids[:2]]), True)["route"]
        first = self.ids[0]
        before = self.stored()
        for change in ({"day": 2}, {"booth": "東1 ア-19a"}, {"priority": "NONE"}, {"x": 0}):
            with self.assertRaisesRegex(ValueError, "解锁"):
                db.patch_user_booth(self.uid, first, change)
        for step in route["steps"][:2]:
            for change in ({"day": 3}, {"booth": "東1 ア-28a"}, {"priority": " none "}, {"ax": 0}):
                with self.assertRaisesRegex(ValueError, "解锁"):
                    db.upsert_user_booth(self.uid, booth_edit(step["booth"], **change), force_new=True)
        with self.assertRaisesRegex(ValueError, "确认动线"):
            db.patch_user_booth(self.uid, self.ids[2], {"route_order": 10})
        with self.assertRaisesRegex(ValueError, "解锁"):
            db.upsert_user_booth(self.uid, {"id": first, "day": 2})
        with self.assertRaisesRegex(ValueError, "解锁"):
            db.delete_user_booth(self.uid, first)
        for action in ("reset_order", "remove_from_route", "clear_day", "set_priority"):
            with self.assertRaises(ValueError):
                db.batch_update_user_booths(self.uid, action, 1, booth_ids=[first], priority="NONE")
        self.assertEqual(self.stored(), before)
        self.assertEqual(route_plan.read_route(self.uid), route)
        db.patch_user_booth(self.uid, first, {"bought": True})
        with self.assertRaises(route_plan.RouteConflict):
            self.edit(payload(route), True)
        db.save_planner_weights(self.uid, {"double_bonus": 12})
        bought = route_plan.read_route(self.uid)
        self.assertEqual(ids(bought), self.ids)
        self.assertEqual(bought["steps"][0]["queue_mins"], 0)
        self.assertEqual(bought["steps"][0]["leg_meters"], 0)
        with self.assertRaisesRegex(ValueError, "已买"):
            self.edit(payload(bought, ordered_ids=self.ids[2:] + self.ids[:2]))
        self.assertEqual(ids(self.edit(payload(bought, strategy="shortest"))["route"])[:2], self.ids[:2])
        db.replace_user_booths(self.uid, sample()[1:])
        stale = route_plan.read_route(self.uid)
        self.assertEqual(stale["edit"]["invalid_locks"], [self.ids[:2]])
        with self.assertRaisesRegex(ValueError, "失效"):
            exporter.generate_markdown(user_id=self.uid)
        repaired = self.edit(payload(stale, locks=[], unlocked=[self.ids[:2]]), True)["route"]
        self.assertEqual(repaired["edit"]["locks"], [])
        self.assertEqual(ids(repaired), self.ids[1:])

    def test_t10_legacy_replacement_append_and_export(self):
        route = self.edit(payload(self.route, ordered_ids=self.ids[::-1], locks=[self.ids[-2:][::-1]],
                                  preferred_side="right", side_version=self.route["edit"]["side_version"]), True)["route"]
        db.replace_user_booths(self.uid, sample(1, 20))
        latest = route_plan.read_route(self.uid)
        self.assertEqual(ids(latest)[:-1], ids(route))
        exported = sorted(db.list_user_booths(self.uid), key=lambda booth: booth["route_order"])
        self.assertEqual([booth["id"] for booth in exported], ids(latest))
        self.assertEqual(latest["edit"]["locks"], route["edit"]["locks"])
        markdown = exporter.generate_markdown(user_id=self.uid)
        self.assertIn("右行优先", markdown)
        self.assertLess(markdown.index("示例 19"), markdown.index("示例 18"))

    def test_t12_scoped_ids_and_untrusted_geometry(self):
        other = ids(route_plan.read_route("other"))[0]
        day_two = ids(route_plan.read_route(self.uid, 2))[0]
        for invalid in (self.ids[:-1], self.ids[1:] + [other], self.ids[1:] + [day_two], self.ids[1:] + [self.ids[1]]):
            with self.assertRaises(ValueError):
                self.edit(payload(self.route, ordered_ids=invalid), True)
        for extra in (dict(day=0), dict(day=True), dict(locks=[[1, 2]]), dict(locks=[self.ids[:2]] * 2),
                      dict(ticket="invalid"), dict(locks=[{"pair": self.ids[:2], "path": []}]),
                      dict(corridor_pts=[[-2, 100]]), dict(preferred_side="unknown"), dict(strategy="smart")):
            with self.assertRaises(ValueError):
                self.edit(payload(self.route, **extra), True)
        with self.assertRaises(route_plan.RouteConflict):
            route_plan.edit_route("other", payload(self.route), confirm=True)
        self.assertFalse(self.saved())

    def test_t2_entry_and_ticket_are_day_scoped(self):
        route = route_plan.read_route(self.uid, 1, "e1_wall", "pm")
        self.assertTrue(route["edit"]["fixed"])
        self.assertTrue(route["edit"]["legacy"])
        self.assertTrue(self.edit(payload(route))["route"]["edit"]["legacy"])
        self.assertFalse(self.saved())
        with self.assertRaises(route_plan.RouteConflict):
            self.edit(payload(route, ticket="early"), True)
        saved = self.edit(payload(route), True)["route"]
        self.assertFalse(saved["edit"]["legacy"])
        self.assertEqual(ids(saved), self.ids)
        self.assertEqual(saved, route_plan.read_route(self.uid))
        self.assertEqual(saved["start_clock"], "12:30")
        self.assertEqual(route_plan.read_route(self.uid, 2)["start_clock"], "10:30")
        self.assertEqual(saved["entry"]["id"], ids(saved)[0])
        self.assertIn(saved["ticket_label"], exporter.generate_markdown(user_id=self.uid))
        self.assertTrue(route_plan.read_route(self.uid, 1, "e1_galleria", "early")["edit"]["context_changed"])

    def test_t20_changed_walk_and_empty_external_list_require_release(self):
        pair = self.ids[:2]
        self.edit(payload(self.route, locks=[pair]), True)
        original_leg = self.saved()["locked_legs"][0]
        changed = sample()
        changed[0]["booth"] = "東1 ア-29a"
        db.replace_user_booths(self.uid, changed)
        route = route_plan.read_route(self.uid)
        self.assertEqual(route["edit"]["invalid_locks"], [pair])
        self.assertIsNone(route["steps"][1]["corridor_pts"])
        self.assertEqual(self.saved()["locked_legs"][0], original_leg)
        with self.assertRaisesRegex(ValueError, "解锁"):
            self.edit(payload(route, strategy="smart"))
        db.replace_user_booths(self.uid, [])
        empty = route_plan.read_route(self.uid)
        self.assertEqual(empty["edit"]["invalid_locks"], [pair])
        repaired = self.edit(payload(empty, locks=[], unlocked=[pair]), True)["route"]
        self.assertFalse(repaired["edit"]["fixed"])
        self.assertFalse(self.saved())

    def test_t12_bad_coordinates_and_cross_map_lock(self):
        rows = sample(1, 2)
        rows[0].update(booth="", x=101, y=30, map_id="e123")
        db.replace_user_booths(self.uid, rows)
        with self.assertRaisesRegex(ValueError, "坐标"):
            self.edit(payload(route_plan.read_route(self.uid)), True)
        rows[0] = dict(artist="示例", day=1, booth="西1 あ-01a", map_id="w12", route_order=1)
        db.replace_user_booths(self.uid, rows)
        route = route_plan.read_route(self.uid)
        self.assertTrue(route["steps"][1]["cross_hall"])
        with self.assertRaisesRegex(ValueError, "同图"):
            self.edit(payload(route, locks=[ids(route)]), True)

    def start_http(self):
        token = auth.create_session(self.uid)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.ComiketRequestHandler)
        self.addCleanup(httpd.server_close)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.shutdown)

        def call(path, body=None, method="POST", status=200):
            req = request.Request(f"http://127.0.0.1:{httpd.server_port}/api/{path}", method=method,
                                  headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                                  data=json.dumps(body).encode() if body else None)
            try:
                response = request.urlopen(req, timeout=10)
            except error.HTTPError as exc:
                response = exc
            with response:
                result = json.load(response)
                self.assertEqual(response.status, status, result)
                return result

        return call

    def test_t1_t2_http_legacy_guard_conflict_and_sync(self):
        call = self.start_http()
        with patch.object(server, "_schedule_user_sync") as sync:
            body = payload(call("route", method="GET"), locks=[self.ids[:2]])
            call("route/preview", body)
            call("route/preview", {**body, "strategy": "smart"})
            sync.assert_not_called()
            locked = call("route/confirm", body)["route"]
            call("route/confirm", body, status=409)
            stale = booth_edit(self.route["steps"][0]["booth"], day=3, force_new=True)
            self.assertEqual(call("booths", stale, status=409)["code"], "BOOTH_STALE")
            blocked = booth_edit(locked["steps"][0]["booth"], day=3, force_new=True)
            self.assertIn("解锁", call("booths", blocked, status=400)["error"])
            self.assertIn("解锁", call("booths/" + self.ids[0], blocked, method="PATCH", status=400)["error"])
            call("route/order", {"day": 1, "ordered_ids": self.ids[::-1]}, status=400)
            call("booths/" + self.ids[0], method="DELETE", status=400)
            sync.assert_called_once_with(self.uid)

    def test_m21_move_between_confirmed_days_keeps_locks_and_invalidates_both_drafts(self):
        first = self.edit(payload(self.route, locks=[self.ids[:2]]), True)["route"]
        next_day = route_plan.read_route(self.uid, 2)
        second_ids = ids(next_day)[::-1]
        second = self.edit(payload(next_day, ordered_ids=second_ids, locks=[second_ids]), True)["route"]
        third = route_plan.read_route(self.uid, 3)
        legs = [self.saved(day)["locked_legs"] for day in (1, 2)]
        before = self.stored()
        moving = first["steps"][5]["booth"]
        with self.assertRaises(db.BoothConflict) as conflict:
            db.upsert_user_booth(self.uid, booth_edit(moving, day=2, booth="東1 ア-01ab", force_new=True))
        self.assertEqual(conflict.exception.code, "BOOTH_CONFLICT")
        self.assertEqual(self.stored(), before)
        moved = db.patch_user_booth(self.uid, moving["id"], booth_edit(moving, day=2, route_order=99))
        self.assertEqual((moved["id"], moved["day"], moved["route_order"]), (moving["id"], 2, 0))
        self.assertNotEqual(moving["updated_at"], moved["updated_at"])
        after = self.stored()
        before.pop(moved["id"])
        self.assertEqual(after.pop(moved["id"])["route_order"], 0)
        self.assertEqual(after, before)
        for original in (first, second):
            with self.assertRaises(route_plan.RouteConflict):
                self.edit(payload(original), True)
        self.assertEqual(route_plan.read_route(self.uid, 3), third)
        self.assertEqual(ids(route_plan.read_route(self.uid)), self.ids[:5] + self.ids[6:])
        self.assertEqual(ids(route_plan.read_route(self.uid, 2)), second_ids + [moved["id"]])
        another = first["steps"][3]["booth"]
        db.upsert_user_booth(self.uid, booth_edit(another, day=2))
        expected = [self.ids[:3] + self.ids[4:5] + self.ids[6:], second_ids + [moved["id"], another["id"]]]
        for day, order in enumerate(expected, 1):
            latest = route_plan.read_route(self.uid, day)
            self.assertEqual(ids(latest), order)
            self.assertEqual(self.saved(day)["locked_legs"], legs[day - 1])
            self.assertFalse(latest["edit"]["invalid_locks"])
            scoped = [booth for booth in db.list_user_booths(self.uid) if booth["day"] == day]
            self.assertEqual(sorted(scoped, key=lambda booth: booth["route_order"]),
                             [step["booth"] for step in latest["steps"]])

    def test_m21_concurrent_lock_and_move_have_one_winner(self):
        barrier = threading.Barrier(2)
        original = self.route["steps"][0]["booth"]

        def lock():
            barrier.wait(timeout=10)
            try:
                self.edit(payload(self.route, locks=[self.ids[:2]]), True)
                return "locked"
            except route_plan.RouteConflict:
                return "ROUTE_CONFLICT"

        def move():
            barrier.wait(timeout=10)
            try:
                db.upsert_user_booth(self.uid, booth_edit(original, day=3))
                return "moved"
            except db.BoothConflict as conflict:
                return conflict.code

        with ThreadPoolExecutor(2) as pool:
            results = [pool.submit(action) for action in (lock, move)]
        outcomes = [result.result() for result in results]
        current = route_plan.read_route(self.uid)
        if outcomes[0] == "locked":
            self.assertEqual(outcomes, ["locked", "BOOTH_STALE"])
            self.assertEqual(current["edit"]["locks"], [self.ids[:2]])
            self.assertEqual(ids(current), self.ids)
        else:
            self.assertEqual(outcomes, ["ROUTE_CONFLICT", "moved"])
            self.assertFalse(self.saved())
            self.assertEqual(ids(current), self.ids[1:])
            self.assertEqual(ids(route_plan.read_route(self.uid, 3)), [original["id"]])

    def test_m21_event_scoped_read_confirm_legacy_order_and_exports(self):
        with db.get_conn() as conn:
            conn.executemany(
                "INSERT INTO booths(id,user_id,event_code,artist,booth,route_order,followers,budget,updated_at) "
                "VALUES (?,?,?,?,'東1 ア-03a',42,9999999,9999999,'legacy')",
                [("unassigned", self.uid, "", "未核对样例"), ("past", self.uid, "C108", "别届样例")],
            )
        before = self.stored()
        self.assertEqual(route_plan.read_route(self.uid), self.route)
        call = self.start_http()
        with patch.object(server, "_schedule_user_sync") as sync:
            for invalid in ("unassigned", "past"):
                call("route/order", {"day": 1, "ordered_ids": [invalid]}, status=400)
                call("route/confirm", payload(self.route, ordered_ids=[invalid, *self.ids[1:]]), status=400)
            call("route/order", {"day": 1, "ordered_ids": self.ids[::-1], "ticket": "invalid"}, status=400)
            sync.assert_not_called()
            self.assertEqual(self.stored(), before)
            expected = self.ids + ids(route_plan.read_route(self.uid, 2))
            legacy = call("route/order", {"day": 1, "ordered_ids": self.ids[::-1]})
            self.assertCountEqual([item["id"] for item in legacy["booths"]], expected)
            current = call("route", method="GET")
            self.assertEqual(legacy["route"], current)
            self.assertEqual(ids(current), self.ids[::-1])
            self.assertTrue(current["edit"]["legacy"])
            confirmed = call("route/confirm", payload(current, locks=[self.ids[-2:][::-1]]))
            self.assertCountEqual([item["id"] for item in confirmed["booths"]], expected)
            self.assertEqual(confirmed["booths"], call("booths", method="GET")["booths"])
            self.assertFalse(confirmed["route"]["edit"]["legacy"])
            self.assertEqual(sync.call_count, 2)
        pending, = call("booths?scope=unassigned", method="GET")["booths"]
        self.assertEqual((pending["id"], pending["route_order"], pending["updated_at"]), ("unassigned", 42, "legacy"))
        after = self.stored()
        for key in ("unassigned", "past"):
            self.assertEqual(after[key], before[key])
        markdown = call("export/markdown", method="GET")["markdown"]
        self.assertNotIn("未核对样例", markdown)
        self.assertNotIn("别届样例", markdown)
        self.assertIn("budget_jpy: 0\n", markdown)
        supplied = db.list_user_booths(self.uid)
        self.assertNotIn("未核对样例", exporter.generate_markdown(booths=supplied))
        self.assertEqual(ids(router.plan_route(supplied, mode="custom")), self.ids[::-1])
        db.replace_user_booths(self.uid, [])
        with patch.object(pdf_exporter, "_require_fitz"):
            for path in ("export/markdown", "export/pdf?day=1"):
                self.assertIn("失效", call(path, method="GET", status=400)["error"])

    def test_m16_preview_without_ticket_and_weight_change_preserve_locked_plan(self):
        call = self.start_http()
        weights = {"tier_base": {tier: 100 for tier in server.DEFAULT_PLANNER_WEIGHTS["tier_base"]},
                   "component_weights": {"tier": 1, "followers": 0, "engagement": 0, "risk": 0}}
        with patch.object(server, "schedule_gcs_backup") as backup:
            historical = call("route?day=1&entry=e1_wall&ticket=pm", method="GET")
            self.assertTrue(historical["edit"]["legacy"])
            locked = call("route/confirm", payload(historical, locks=[self.ids[:2], self.ids[1:3]]))["route"]
            before = self.stored()
            plan = self.saved()
            preview = call("settings/planner", {"preview": True, "day": 1, "weights": weights})["route"]
            self.assertEqual(call("route", method="GET"), locked)
            self.assertNotEqual(locked["edit"]["version"], preview["edit"]["version"])
            self.assertNotEqual(locked["steps"][0]["heat_score"], preview["steps"][0]["heat_score"])
            backup.assert_called_once_with()
            call("settings/planner", {"weights": weights})
            current = call("route", method="GET")
            self.assertEqual(current, preview)
            stale = call("route/confirm", payload(locked), status=409)
            self.assertEqual(stale["code"], "ROUTE_CONFLICT")
            body = payload(current)
            del body["ticket"]
            draft = call("route/preview", body)["route"]
            for route in (current, draft):
                self.assertEqual(ids(route), self.ids)
                self.assertEqual((route["entry"]["id"], route["ticket_type"], route["start_clock"]), (ids(route)[0], "pm", "12:30"))
                self.assertEqual(route["edit"]["locks"], locked["edit"]["locks"])
                self.assertEqual(route["steps"][1]["corridor_pts"], locked["steps"][1]["corridor_pts"])
            self.assertEqual(backup.call_count, 2)
        self.assertEqual(self.saved(), plan)
        self.assertEqual(self.stored(), before)
        self.assertIn(locked["ticket_label"], call("export/markdown", method="GET")["markdown"])

    def test_m16_day_fallback_heat_change_invalidates_draft_but_not_unrelated_notes(self):
        locked = self.edit(payload(self.route, locks=[self.ids[:2]]), True)["route"]
        other_day = route_plan.read_route(self.uid, 2)["steps"][0]["booth"]
        changed = db.patch_user_booth(self.uid, other_day["id"], booth_edit(other_day, notes="仅另一天"))
        self.assertEqual(route_plan.read_route(self.uid), locked)
        db.patch_user_booth(self.uid, other_day["id"], booth_edit(changed, followers=1000000))
        current = route_plan.read_route(self.uid)
        self.assertNotEqual(current["steps"][0]["heat_score"], locked["steps"][0]["heat_score"])
        self.assertEqual(current["edit"]["locks"], locked["edit"]["locks"])
        self.assertEqual(ids(current), ids(locked))
        with self.assertRaises(route_plan.RouteConflict):
            self.edit(payload(locked), True)

    def test_m21_confirm_versions_advance_and_failed_move_rolls_back_both_days(self):
        with db.get_conn() as conn:
            conn.execute("UPDATE booths SET updated_at='2099-01-01T00:00:00.000000+00:00' WHERE user_id=?", (self.uid,))
        second = route_plan.read_route(self.uid, 2)
        first = route_plan.read_route(self.uid)
        for attempt in range(2):
            confirmed = self.edit(payload(first), True)["route"]
            for original, saved in zip(first["steps"], confirmed["steps"]):
                self.assertGreater(saved["booth"]["updated_at"], original["booth"]["updated_at"])
            self.assertEqual(confirmed["edit"]["revision"], attempt + 1)
            first = confirmed
        self.assertEqual(route_plan.read_route(self.uid, 2), second)
        second = self.edit(payload(second), True)["route"]
        before = self.stored()
        with db.get_conn() as conn:
            conn.execute("CREATE TRIGGER reject_move BEFORE UPDATE ON route_plans WHEN OLD.day=2 "
                         "BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            db.upsert_user_booth(self.uid, booth_edit(first["steps"][2]["booth"], day=2))
        self.assertEqual(self.stored(), before)
        self.assertEqual(route_plan.read_route(self.uid), first)
        self.assertEqual(route_plan.read_route(self.uid, 2), second)

    def test_t1_t2_t17_t19_offline_editor_and_router_equivalence(self):
        result = subprocess.run(["node", "tests/test_m20_route_editor.js"], cwd=ROOT, check=True,
                                capture_output=True, text=True, input=json.dumps(sample()))
        data = json.loads(result.stdout)
        for strategy in ("strict", "shortest", "smart"):
            planned = self.edit(payload(self.route, locks=[self.ids[4:6]], strategy=strategy))["route"]
            expected = [[step["booth"]["booth"], step["leg_meters"], step["eta_str"], step["corridor_pts"]]
                        for step in planned["steps"]]
            self.assertEqual(data[strategy], expected)
