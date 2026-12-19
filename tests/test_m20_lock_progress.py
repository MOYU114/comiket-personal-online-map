"""M20 check-ins against a confirmed chain, using fictional stops and temporary SQLite."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from backend import db, route_plan


ROWS = [dict(id=f"stop{number}", artist=f"示例 {number}", booth=f"東1 ア-{number:02}a",
             day=1, priority="A", route_order=number) for number in range(1, 4)]


class LockProgressTests(unittest.TestCase):
    uid = "demo"

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "progress.db"
        db.init_db(self.path)
        with db.get_conn(self.path) as conn:
            conn.execute("INSERT INTO users(id,email,created_at) VALUES (?,?,?)", (self.uid, self.uid, "now"))
        db.replace_user_booths(self.uid, ROWS, self.path)
        original = route_plan.read_route(self.uid, db_path=self.path)
        self.ids = [step["booth_id"] for step in original["steps"]]
        self.locks = [self.ids[:2], self.ids[1:]]
        self.locked = self.edit(original, confirm=True, locks=self.locks)

    def edit(self, route, confirm=False, **changes):
        body = dict(day=1, version=route["edit"]["version"], ordered_ids=self.ids, locks=route["edit"]["locks"])
        return route_plan.edit_route(self.uid, {**body, **changes}, confirm=confirm, db_path=self.path)["route"]

    def check_in(self, index, bought=True):
        db.patch_user_booth(self.uid, self.ids[index], {"bought": bought}, self.path)
        return route_plan.read_route(self.uid, db_path=self.path)

    def saved(self):
        with db.get_conn(self.path) as conn:
            return conn.execute("SELECT plan FROM route_plans WHERE user_id=?", (self.uid,)).fetchone()[0]

    def test_skipped_middle_pauses_bypass_until_undo(self):
        original = self.saved()
        skipped = self.check_in(1)
        self.assertEqual(skipped["edit"]["locks"], self.locks)
        self.assertEqual(skipped["edit"]["invalid_locks"], self.locks)
        self.assertIn("invalid_lock", [warning["code"] for warning in skipped["warnings"]])
        self.assertIsNone(skipped["steps"][2]["corridor_pts"])
        with self.assertRaisesRegex(ValueError, "失效"):
            route_plan.read_route(self.uid, db_path=self.path, export=True)
        self.assertEqual(self.saved(), original)
        restored = self.check_in(1, False)
        self.assertEqual(restored["edit"]["invalid_locks"], [])
        self.assertEqual(restored["steps"][2]["corridor_pts"], self.locked["steps"][2]["corridor_pts"])
        self.assertEqual(self.saved(), original)

    def test_explicit_release_and_no_new_lock_to_bought_stop(self):
        skipped = self.check_in(1)
        release = dict(locks=[], unlocked=self.locks)
        for confirm in (False, True):
            for changes in ({}, {"locks": []}, dict(locks=self.locks[1:], unlocked=self.locks[:1])):
                with self.assertRaisesRegex(ValueError, "解锁"):
                    self.edit(skipped, confirm, **changes)
            with self.assertRaisesRegex(ValueError, "已买"):
                self.edit(skipped, confirm, ordered_ids=self.ids[::-1], locks=[self.ids[1:][::-1]], unlocked=self.locks)
        preview = self.edit(skipped, **release)
        self.assertTrue(preview["steps"][2]["corridor_pts"])
        self.assertEqual(route_plan.read_route(self.uid, db_path=self.path), skipped)
        repaired = self.edit(skipped, confirm=True, **release)
        self.assertEqual(repaired["edit"]["locks"], [])
        self.assertEqual(repaired["edit"]["invalid_locks"], [])
        both = self.check_in(0)
        with self.assertRaisesRegex(ValueError, "已买"):
            self.edit(both, locks=self.locks[:1])

    def test_ordered_prefix_and_completed_chain_keep_original_locks(self):
        original = self.saved()
        for index in range(3):
            route = self.check_in(index)
            self.assertEqual(route["edit"]["invalid_locks"], [])
            planned = self.edit(route, strategy="shortest")
            self.assertEqual([step["booth_id"] for step in planned["steps"]], self.ids)
            self.assertEqual(planned["edit"]["locks"], self.locks)
            self.assertEqual(self.saved(), original)

    def test_out_of_order_suffix_keeps_completed_leg(self):
        original = json.loads(self.saved())["locked_legs"]
        self.check_in(1)
        partial = self.check_in(2)
        self.assertEqual(partial["edit"]["invalid_locks"], self.locks[:1])
        repaired = self.edit(partial, confirm=True, locks=self.locks[1:], unlocked=self.locks[:1])
        self.assertEqual(repaired["edit"]["invalid_locks"], [])
        self.assertEqual(json.loads(self.saved())["locked_legs"], original[1:])

    def test_offline_lock_progress(self):
        subprocess.run(["node", "tests/test_m20_lock_progress.js"], cwd=Path(__file__).resolve().parents[1],
                       check=True, text=True, input=json.dumps(ROWS))
