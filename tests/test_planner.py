"""Unit and integration tests for Comiket Planner multi-user SQLite backend."""
from __future__ import annotations

import csv
import hashlib
import http.client
import io
import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from backend import auth, cloud_sync, db, router, server as srv, x_fetcher
from backend.config import EXAMPLE_CSV_PATH, load_event_config
from backend.coords import resolve_booth_coords
from backend.exporter import generate_markdown
from backend.router import compute_booth_heat, plan_route
from backend.server import ComiketRequestHandler, parse_cookie_value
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
        self.assertEqual(corp["booth_tier"], "corporate")

    def test_resolve_booth_tiers_shutter_wall_corner_island(self) -> None:
        shutter = resolve_booth_coords("東1 ア-04ab")
        self.assertEqual(shutter["booth_tier"], "shutter")
        self.assertTrue(shutter["is_double_space"])
        self.assertTrue(shutter["is_wall"])

        wall = resolve_booth_coords("東1 ア-09a")
        self.assertEqual(wall["booth_tier"], "wall")
        self.assertFalse(wall["is_double_space"])

        corner_std = resolve_booth_coords("東1 カ-01a")
        self.assertEqual(corner_std["booth_tier"], "corner")
        self.assertFalse(corner_std["is_wall"])

        corner_short = resolve_booth_coords("東2 ス-24b")
        self.assertEqual(corner_short["booth_tier"], "corner")

        island = resolve_booth_coords("東2 ス-12a")
        self.assertEqual(island["booth_tier"], "island")

        e7_shutter = resolve_booth_coords("東7 A-22ab")
        self.assertEqual(e7_shutter["booth_tier"], "shutter")
        e7_corner = resolve_booth_coords("東7 G-48a")
        self.assertEqual(e7_corner["booth_tier"], "corner")


class TestAuthAndSessions(unittest.TestCase):
    def test_cookie_parser_with_google_g_state_json(self) -> None:
        raw = 'g_state={"i_l":0,"i_ll":1797587799}; cmk_session=MY_REAL_TOKEN; other=1'
        self.assertEqual(parse_cookie_value(raw, "cmk_session"), "MY_REAL_TOKEN")
        self.assertIsNone(parse_cookie_value('g_state={"i_l":0}', "cmk_session"))

    def test_gmail_matching_prehijack_mitigation_and_password_set_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "gmail.db"
            # 1) Pre-register unverified email account (simulating pre-registration hijack attempt)
            u1, old_tok = auth.register_email_user("sample.user@googlemail.com", "initpass1", db_path=db_path)
            self.assertTrue(u1["has_password"])
            self.assertFalse(u1["email_verified"])
            db.save_user_settings(u1["id"], {"google_sheet_id": "attacker_sheet_123456"}, db_path=db_path)

            # 2) Victim signs in via Google -> matches canonical Gmail, BUT revokes unverified password,
            # kills attacker's session, and clears unverified sheet binding!
            fake_g = {"sub": "sub-gmail-1", "email": "sampleuser@gmail.com", "name": "Sample", "picture": ""}
            with mock.patch.object(auth, "verify_google_id_token", return_value=fake_g):
                u2, g_tok = auth.login_or_register_google_user("fake-jwt", db_path=db_path)
            self.assertEqual(u2["id"], u1["id"])
            self.assertTrue(u2["email_verified"])
            self.assertFalse(u2["has_password"])
            self.assertTrue(u2.get("password_reset_for_security"))
            self.assertIsNone(auth.get_user_by_session(old_tok, db_path=db_path))
            self.assertIsNotNone(auth.get_user_by_session(g_tok, db_path=db_path))
            self.assertEqual(db.get_user_settings(u2["id"], db_path=db_path)["google_sheet_id"], "")
            with self.assertRaises(ValueError):
                auth.login_email_user("sampleuser@gmail.com", "initpass1", db_path=db_path)

            # 3) Verified Google user sets a new password -> both Google & email+password now work
            u2_pw = auth.set_or_change_password(u2["id"], "verifiedpass1", keep_session_token=g_tok, db_path=db_path)
            self.assertTrue(u2_pw["has_password"])
            # Subsequent Google login on an already-verified account MUST keep the user's password
            with mock.patch.object(auth, "verify_google_id_token", return_value=fake_g):
                u2_again, _ = auth.login_or_register_google_user("fake-jwt", db_path=db_path)
            self.assertTrue(u2_again["has_password"])
            self.assertFalse(u2_again.get("password_reset_for_security", False))

            # 4) Change password (wrong current rejected, right current succeeds & revokes other sessions)
            _, other_tok = auth.login_email_user("sampleuser@gmail.com", "verifiedpass1", db_path=db_path)
            with self.assertRaises(ValueError):
                auth.set_or_change_password(u1["id"], "newpass1234", current_password="wrong", db_path=db_path)
            auth.set_or_change_password(u1["id"], "newpass1234", current_password="verifiedpass1", keep_session_token=g_tok, db_path=db_path)
            self.assertIsNone(auth.get_user_by_session(other_tok, db_path=db_path))
            self.assertIsNotNone(auth.get_user_by_session(g_tok, db_path=db_path))
            with self.assertRaises(ValueError):
                auth.login_email_user("sampleuser@gmail.com", "verifiedpass1", db_path=db_path)
            u3, _ = auth.login_email_user("sampleuser@gmail.com", "newpass1234", db_path=db_path)
            self.assertEqual(u3["id"], u1["id"])

            # 5) Google-first user sets password -> can then log in via email+password into same account!
            fake_g2 = {"sub": "sub-gmail-2", "email": "googlefirst@gmail.com", "name": "GFirst", "picture": ""}
            with mock.patch.object(auth, "verify_google_id_token", return_value=fake_g2):
                gf, _ = auth.login_or_register_google_user("fake-jwt-2", db_path=db_path)
            self.assertFalse(gf["has_password"])
            gf_upd = auth.set_or_change_password(gf["id"], "brandnew99", db_path=db_path)
            self.assertTrue(gf_upd["has_password"])
            gf_email, _ = auth.login_email_user("google.first@gmail.com", "brandnew99", db_path=db_path)
            self.assertEqual(gf_email["id"], gf["id"])

    def test_session_tokens_are_hashed_and_no_user_enumeration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "hash_enum.db"
            u1, raw_tok = auth.register_email_user("u1@example.com", "strongpass1", db_path=db_path)
            # Verify raw token is NEVER stored in SQLite; only SHA-256 hash is stored
            with db.get_conn(db_path) as conn:
                stored_tokens = [r["token"] for r in conn.execute("SELECT token FROM sessions").fetchall()]
            self.assertNotIn(raw_tok, stored_tokens)
            self.assertIn(hashlib.sha256(raw_tok.encode("utf-8")).hexdigest(), stored_tokens)

            # Create a Google-only user
            fake_g = {"sub": "sub-enum-1", "email": "gonly@gmail.com", "name": "GOnly", "picture": ""}
            with mock.patch.object(auth, "verify_google_id_token", return_value=fake_g):
                auth.login_or_register_google_user("fake-jwt", db_path=db_path)

            # Login errors MUST be identical for unknown user, wrong password, and Google-only user
            errs = []
            for email, pw in [
                ("nonexistent@example.com", "strongpass1"),
                ("u1@example.com", "wrongpass123"),
                ("gonly@gmail.com", "anypass1234"),
            ]:
                with self.assertRaises(ValueError) as ctx:
                    auth.login_email_user(email, pw, db_path=db_path)
                errs.append(str(ctx.exception))
            self.assertEqual(len(set(errs)), 1)

            # Registration duplicate errors MUST be identical for email-registered vs Google-only
            reg_errs = []
            for email in ("u1@example.com", "gonly@gmail.com"):
                with self.assertRaises(ValueError) as ctx:
                    auth.register_email_user(email, "anotherpass1", db_path=db_path)
                reg_errs.append(str(ctx.exception))
            self.assertEqual(len(set(reg_errs)), 1)

    def test_password_hashing_and_verification(self) -> None:
        h1 = auth.hash_password("hunter2pass")
        h2 = auth.hash_password("hunter2pass")
        self.assertTrue(h1.startswith("pbkdf2_sha256$"))
        self.assertNotEqual(h1, h2)  # random salt per hash
        self.assertTrue(auth.verify_password("hunter2pass", h1))
        self.assertFalse(auth.verify_password("wrongpass", h1))
        self.assertFalse(auth.verify_password("hunter2pass", "invalid_hash"))
        self.assertFalse(auth.verify_password("hunter2pass", ""))

    def test_register_login_duplicate_wrong_password_and_logout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            with mock.patch.dict(os.environ, {"OWNER_EMAIL": "", "ALLOW_REGISTRATION": "true"}, clear=False):
                # Invalid email & short password
                with self.assertRaises(ValueError):
                    auth.register_email_user("not-an-email", "secret123", db_path=db_path)
                with self.assertRaises(ValueError):
                    auth.register_email_user("alice@example.com", "123", db_path=db_path)

                # Valid registration
                user, token = auth.register_email_user(
                    "Alice@Example.com",
                    "secret123",
                    display_name="Alice Tester",
                    db_path=db_path,
                )
                self.assertEqual(user["email"], "alice@example.com")
                self.assertEqual(user["display_name"], "Alice Tester")
                self.assertEqual(user["auth_provider"], "email")
                self.assertTrue(len(token) >= 32)

                # Duplicate email rejected (case-insensitive)
                with self.assertRaises(ValueError):
                    auth.register_email_user("ALICE@example.com", "anotherpass", db_path=db_path)

                # Session lookup works
                resolved = auth.get_user_by_session(token, db_path=db_path)
                self.assertIsNotNone(resolved)
                self.assertEqual(resolved["id"], user["id"])
                self.assertIsNone(auth.get_user_by_session("nonexistent_token", db_path=db_path))
                self.assertIsNone(auth.get_user_by_session(None, db_path=db_path))

                # Login with correct password works
                logged_in, token2 = auth.login_email_user("alice@example.com", "secret123", db_path=db_path)
                self.assertEqual(logged_in["id"], user["id"])
                self.assertNotEqual(token, token2)
                self.assertIsNotNone(auth.get_user_by_session(token2, db_path=db_path))

                # Wrong password and unknown email rejected
                with self.assertRaises(ValueError):
                    auth.login_email_user("alice@example.com", "wrong_password", db_path=db_path)
                with self.assertRaises(ValueError):
                    auth.login_email_user("nobody@example.com", "secret123", db_path=db_path)

                # Logout invalidates only that session token
                auth.delete_session(token, db_path=db_path)
                self.assertIsNone(auth.get_user_by_session(token, db_path=db_path))
                self.assertIsNotNone(auth.get_user_by_session(token2, db_path=db_path))

    def test_registration_toggle_and_mocked_google_signin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "google.db"
            with mock.patch.dict(os.environ, {"ALLOW_REGISTRATION": "false", "OWNER_EMAIL": ""}, clear=False):
                with self.assertRaises(ValueError):
                    auth.register_email_user("blocked@example.com", "secret123", db_path=db_path)

            fake_info = {
                "sub": "google-sub-12345",
                "email": "carol@example.com",
                "name": "Carol",
                "picture": "https://example.com/avatar.png",
            }
            with mock.patch.dict(os.environ, {"ALLOW_REGISTRATION": "true", "OWNER_EMAIL": ""}, clear=False):
                with mock.patch.object(auth, "verify_google_id_token", return_value=fake_info):
                    u1, tok1 = auth.login_or_register_google_user("fake_id_token", db_path=db_path)
                    self.assertEqual(u1["email"], "carol@example.com")
                    self.assertEqual(u1["auth_provider"], "google")
                    self.assertEqual(auth.get_user_by_session(tok1, db_path=db_path)["id"], u1["id"])

                    # Second Google sign-in reuses existing user
                    u2, _ = auth.login_or_register_google_user("fake_id_token", db_path=db_path)
                    self.assertEqual(u2["id"], u1["id"])


class TestMultiUserIsolationAndCSV(unittest.TestCase):
    def test_strict_multi_user_booth_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "isolation.db"
            with mock.patch.dict(os.environ, {"OWNER_EMAIL": "", "ALLOW_REGISTRATION": "true"}, clear=False):
                alice, _ = auth.register_email_user("alice@example.com", "alicepass1", db_path=db_path)
                bob, _ = auth.register_email_user("bob@example.com", "bobpass123", db_path=db_path)

            # Clear seeded examples for deterministic isolation assertions
            db.replace_user_booths(alice["id"], [], db_path=db_path)
            db.replace_user_booths(bob["id"], [], db_path=db_path)

            # Alice adds two booths and merges a duplicate handle+day
            a1, updated1 = db.upsert_user_booth(
                alice["id"],
                {
                    "day": 1,
                    "artist": "Alice Target One",
                    "handle": "sample_artist_one",
                    "circle": "Sample Circle A",
                    "booth": "東1 カ-15a",
                    "priority": "S",
                    "budget": 3000,
                    "links": [{"label": "告知", "url": "https://x.com/sample_artist_one/status/1"}],
                },
                db_path=db_path,
            )
            self.assertFalse(updated1)
            self.assertEqual(a1["handle"], "@sample_artist_one")
            self.assertEqual(a1["map_id"], "e123")

            a1_merged, updated_merge = db.upsert_user_booth(
                alice["id"],
                {
                    "day": 1,
                    "artist": "Alice Target One",
                    "handle": "@sample_artist_one",
                    "booth": "東1 カ-15a",
                    "priority": "A",
                    "links": [{"label": "お品書き", "url": "https://x.com/sample_artist_one/status/2"}],
                },
                db_path=db_path,
            )
            self.assertTrue(updated_merge)
            self.assertEqual(a1_merged["id"], a1["id"])
            self.assertEqual(len(a1_merged["links"]), 2)

            a2, _ = db.upsert_user_booth(
                alice["id"],
                {
                    "day": 1,
                    "artist": "Alice Target Two",
                    "handle": "@sample_artist_two",
                    "booth": "東2 ス-27ab",
                    "priority": "B",
                    "budget": 2000,
                },
                force_new=True,
                db_path=db_path,
            )

            # Alice patches and reorders her booths
            patched = db.patch_user_booth(alice["id"], a1["id"], {"bought": True, "memo": "Limited set"}, db_path=db_path)
            self.assertIsNotNone(patched)
            self.assertTrue(patched["bought"])
            self.assertEqual(patched["memo"], "Limited set")

            reordered = db.save_user_route_order(alice["id"], 1, [a2["id"], a1["id"]], db_path=db_path)
            order_map = {b["id"]: b["route_order"] for b in reordered}
            self.assertEqual(order_map[a2["id"]], 1)
            self.assertEqual(order_map[a1["id"]], 2)

            # Bob CANNOT see Alice's booths
            self.assertEqual(db.list_user_booths(bob["id"], db_path=db_path), [])

            # Bob CANNOT patch Alice's booth
            self.assertIsNone(db.patch_user_booth(bob["id"], a1["id"], {"memo": "Hacked"}, db_path=db_path))

            # Bob CANNOT delete Alice's booth
            self.assertFalse(db.delete_user_booth(bob["id"], a1["id"], db_path=db_path))

            # Bob's batch updates and route ordering CANNOT affect Alice's booths
            db.batch_update_user_booths(bob["id"], "clear_day", 1, db_path=db_path)
            db.save_user_route_order(bob["id"], 1, [a1["id"]], db_path=db_path)

            alice_booths = {b["id"]: b for b in db.list_user_booths(alice["id"], db_path=db_path)}
            self.assertEqual(len(alice_booths), 2)
            self.assertEqual(alice_booths[a1["id"]]["memo"], "Limited set")
            self.assertEqual(alice_booths[a1["id"]]["priority"], "A")
            self.assertEqual(alice_booths[a1["id"]]["route_order"], 2)

            # Alice can delete her own booth
            self.assertTrue(db.delete_user_booth(alice["id"], a1["id"], db_path=db_path))
            self.assertEqual(len(db.list_user_booths(alice["id"], db_path=db_path)), 1)

    def test_csv_import_export_per_user_without_id_collision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "csv_test.db"
            with mock.patch.dict(os.environ, {"OWNER_EMAIL": "", "ALLOW_REGISTRATION": "true"}, clear=False):
                alice, _ = auth.register_email_user("alice@example.com", "alicepass1", db_path=db_path)
                bob, _ = auth.register_email_user("bob@example.com", "bobpass123", db_path=db_path)

            csv_sample = (
                "id,day,priority,bought,route_order,artist,handle,circle,hall,map_id,booth,is_wall,is_r18,menu_ready,"
                "genre,characters,budget,budget_confirmed,notes,memo,links,x,y,ax,ay,is_custom\n"
                "row_1,1,S,false,0,Sample One,@sample_one,Circle One,東1,e123,東1 ア-04ab,true,false,true,"
                "Original,Char A,3000,true,Artbook,Buy early,告知|https://x.com/sample_one/status/10,95.8,20.0,95.8,20.0,false\n"
                "row_2,2,A,true,0,Sample Two,@sample_two,Circle Two,西1,w12,西1 ひ-04a,false,false,false,"
                "Fanart,Char B,1500,false,Goods,,告知|https://x.com/sample_two/status/20,40.0,50.0,40.0,50.0,false\n"
            )

            # Both Alice and Bob import the exact same CSV with identical row IDs -> no PK collision
            alice_rows = db.import_csv_text_for_user(alice["id"], csv_sample, replace=True, db_path=db_path)
            bob_rows = db.import_csv_text_for_user(bob["id"], csv_sample, replace=True, db_path=db_path)
            self.assertEqual(len(alice_rows), 2)
            self.assertEqual(len(bob_rows), 2)
            self.assertNotEqual(alice_rows[0]["id"], bob_rows[0]["id"])

            # Merge import adds a 3rd booth to Alice without touching Bob
            merge_csv = (
                "day,priority,artist,handle,booth,budget\n"
                "1,B,Sample Three,@sample_three,東2 ス-27ab,2500\n"
            )
            merged = db.import_csv_text_for_user(alice["id"], merge_csv, replace=False, db_path=db_path)
            self.assertEqual(len(merged), 3)
            self.assertEqual(len(db.list_user_booths(bob["id"], db_path=db_path)), 2)

            # Export CSV for Alice contains only Alice's 3 booths
            exported_bytes = db.export_user_booths_csv(alice["id"], db_path=db_path)
            parsed = list(csv.DictReader(io.StringIO(exported_bytes.decode("utf-8-sig"))))
            self.assertEqual(len(parsed), 3)
            self.assertEqual({r["artist"] for r in parsed}, {"Sample One", "Sample Two", "Sample Three"})


class TestRouterAndExporter(unittest.TestCase):
    def test_route_planning_strict_and_custom_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "route.db"
            with mock.patch.dict(os.environ, {"OWNER_EMAIL": "", "ALLOW_REGISTRATION": "true"}, clear=False):
                user, _ = auth.register_email_user("planner@example.com", "planner123", db_path=db_path)

            # Seeded from anonymous booths.example.csv
            booths = db.list_user_booths(user["id"], db_path=db_path)
            if not booths and EXAMPLE_CSV_PATH.exists():
                booths = db.seed_example_booths_for_user(user["id"], db_path=db_path)

            cfg = load_event_config()
            strict_route = plan_route(booths, day=1, entry_id="e1_galleria", mode="strict", config=cfg)
            self.assertGreater(len(strict_route["steps"]), 0)
            self.assertGreater(strict_route["total_meters"], 0)
            ranks = [cfg["prio_meta"][s["booth"]["priority"]]["rank"] for s in strict_route["steps"]]
            self.assertEqual(ranks, sorted(ranks))
            for step in strict_route["steps"]:
                if not step["cross_hall"]:
                    self.assertIsNotNone(step["corridor_pts"])
                    self.assertGreaterEqual(len(step["corridor_pts"]), 2)

            # Custom order test with fresh booths
            db.replace_user_booths(user["id"], [], db_path=db_path)
            a, _ = db.upsert_user_booth(
                user["id"], {"day": 1, "artist": "Artist A", "booth": "東1 ア-04ab", "priority": "S"}, force_new=True, db_path=db_path
            )
            b, _ = db.upsert_user_booth(
                user["id"], {"day": 1, "artist": "Artist B", "booth": "東1 ア-17ab", "priority": "B"}, force_new=True, db_path=db_path
            )
            c, _ = db.upsert_user_booth(
                user["id"], {"day": 1, "artist": "Artist C", "booth": "東2 ス-27ab", "priority": "A"}, force_new=True, db_path=db_path
            )

            ordered_booths = db.save_user_route_order(user["id"], 1, [c["id"], b["id"], a["id"]], db_path=db_path)
            custom_route = plan_route(ordered_booths, day=1, entry_id="e1_galleria", mode="custom", config=cfg)
            self.assertEqual([s["booth_id"] for s in custom_route["steps"]], [c["id"], b["id"], a["id"]])
            self.assertGreater(custom_route["total_meters"], 0)

    def test_markdown_export_from_booths_and_user_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "export.db"
            with mock.patch.dict(os.environ, {"OWNER_EMAIL": "", "ALLOW_REGISTRATION": "true"}, clear=False):
                user, _ = auth.register_email_user("exporter@example.com", "export123", db_path=db_path)

            db.replace_user_booths(user["id"], [], db_path=db_path)
            db.upsert_user_booth(
                user["id"],
                {
                    "day": 1,
                    "artist": "Export Artist",
                    "handle": "@export_artist",
                    "circle": "Export Circle",
                    "booth": "東1 ア-04ab",
                    "priority": "S",
                    "budget": 4000,
                },
                db_path=db_path,
            )

            md_by_uid = generate_markdown(user_id=user["id"], db_path=db_path)
            self.assertIn("# Comic Market 109", md_by_uid)
            self.assertIn("Export Artist", md_by_uid)
            self.assertIn("全量同步总表", md_by_uid)

            md_by_list = generate_markdown(booths=db.list_user_booths(user["id"], db_path=db_path))
            self.assertEqual(md_by_uid, md_by_list)

    def test_heat_aware_smart_vs_strict_and_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "heat_route.db"
            u, _ = auth.register_email_user("heat@example.com", "strongpass1", db_path=db_path)
            db.replace_user_booths(u["id"], [], db_path=db_path)

            # Island booth right next to e1_galleria entrance (x=84.0) with S priority but cold/low heat
            s_cold_island, _ = db.upsert_user_booth(
                u["id"],
                {"day": 1, "artist": "ColdIslandS", "booth": "東1 カ-12a", "priority": "S", "followers": 1500, "post_likes": 80},
                force_new=True,
                db_path=db_path,
            )
            # Shutter booth with A priority & high engagement (farther from entrance)
            a_hot_shutter, _ = db.upsert_user_booth(
                u["id"],
                {"day": 1, "artist": "HotShutterA", "booth": "東1 ア-04ab", "priority": "A", "followers": 180000, "post_likes": 9500, "post_retweets": 2100, "venue_only": True},
                force_new=True,
                db_path=db_path,
            )
            # Second shutter booth in S tier -> should be #1 AND trigger shutter_jail warning
            s_hot_shutter, _ = db.upsert_user_booth(
                u["id"],
                {"day": 1, "artist": "TopShutterS", "booth": "東1 ア-13ab", "priority": "S", "followers": 250000, "post_likes": 12000},
                force_new=True,
                db_path=db_path,
            )

            booths = db.list_user_booths(u["id"], db_path=db_path)

            # 1) Smart mode: A-tier hot shutter MUST precede S-tier cold island!
            smart = plan_route(booths, day=1, entry_id="e1_galleria", mode="smart", ticket_type="early")
            smart_order = [s["booth_id"] for s in smart["steps"]]
            self.assertEqual(smart_order[0], s_hot_shutter["id"])
            self.assertLess(smart_order.index(a_hot_shutter["id"]), smart_order.index(s_cold_island["id"]))
            self.assertTrue(any(w["code"] == "shutter_jail" for w in smart["warnings"]))
            self.assertGreater(smart["total_queue_mins"], 0)
            self.assertTrue(smart["steps"][0]["eta_str"].startswith("10:"))

            # 2) Strict mode: S tier strictly before A tier, and inside S tier shutter precedes closer cold island!
            strict = plan_route(booths, day=1, entry_id="e1_galleria", mode="strict", ticket_type="early")
            strict_order = [s["booth_id"] for s in strict["steps"]]
            self.assertEqual(strict_order, [s_hot_shutter["id"], s_cold_island["id"], a_hot_shutter["id"]])

            # 3) PM ticket triggers pm_hot_booth warning
            pm_route = plan_route(booths, day=1, entry_id="e1_galleria", mode="smart", ticket_type="pm")
            self.assertEqual(pm_route["start_clock"], "12:30")
            self.assertTrue(any(w["code"] == "pm_hot_booth" for w in pm_route["warnings"]))

            # 4) Missing social data re-normalization: shutter without followers still outscores island without followers
            h_shutter = compute_booth_heat({"booth": "東1 ア-05ab", "priority": "A", "followers": 0, "post_likes": 0})
            h_island = compute_booth_heat({"booth": "東1 カ-12a", "priority": "A", "followers": 0, "post_likes": 0})
            self.assertGreater(h_shutter["heat_score"], h_island["heat_score"] + 40)

    def test_peak_west_to_east_warning_and_anti_backtrack(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "cross_hall.db"
            u, _ = auth.register_email_user("cross@example.com", "strongpass1", db_path=db_path)
            db.replace_user_booths(u["id"], [], db_path=db_path)

            w_wall, _ = db.upsert_user_booth(
                u["id"], {"day": 3, "artist": "WestWall", "booth": "西2 あ-20ab", "priority": "S", "followers": 80000}, force_new=True, db_path=db_path
            )
            e_wall, _ = db.upsert_user_booth(
                u["id"], {"day": 3, "artist": "EastWall", "booth": "東7 A-22ab", "priority": "S", "followers": 90000}, force_new=True, db_path=db_path
            )
            booths = db.list_user_booths(u["id"], db_path=db_path)
            # Starting at West 1-2 with AM ticket (11:00) and going West -> East hits peak congestion warning
            r = plan_route(booths, day=3, entry_id="w12_atrium", mode="custom", ticket_type="am")
            db.save_user_route_order(u["id"], 3, [w_wall["id"], e_wall["id"]], db_path=db_path)
            booths = db.list_user_booths(u["id"], db_path=db_path)
            r = plan_route(booths, day=3, entry_id="w12_atrium", mode="custom", ticket_type="am")
            self.assertTrue(any(w["code"] == "peak_west_to_east" for w in r["warnings"]))
            self.assertGreaterEqual(r["steps"][1]["leg_mins"], 32.0)

    def test_x_heat_fetcher_and_legacy_db_migration(self) -> None:
        # 1) Mock fxtwitter tweet + profile responses
        fake_tweet = {
            "tweet": {
                "text": "C109 1日目 東1 ア-04ab 会場限定セット！",
                "likes": 4500,
                "retweets": 900,
                "bookmarks": 1200,
                "author": {"name": "MockArtist", "followers": 120000},
            }
        }
        with mock.patch.object(x_fetcher, "_http_get_json", return_value=fake_tweet):
            res = x_fetcher.fetch_artist_heat(
                handle="@mock_artist",
                links=[{"label": "お品書き", "url": "https://x.com/mock_artist/status/9999999"}],
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["followers"], 120000)
        self.assertEqual(res["post_likes"], 4500)
        self.assertEqual(res["post_retweets"], 900)
        self.assertEqual(res["post_bookmarks"], 1200)
        self.assertTrue(res["venue_only"])

        # 2) Legacy SQLite without new columns migrates cleanly
        with tempfile.TemporaryDirectory() as tmp:
            legacy_db = Path(tmp) / "legacy.db"
            import sqlite3
            conn = sqlite3.connect(str(legacy_db))
            conn.executescript(
                """
                CREATE TABLE users (id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, display_name TEXT DEFAULT '', password_hash TEXT DEFAULT '', auth_provider TEXT DEFAULT 'email', google_sub TEXT UNIQUE, avatar_url TEXT DEFAULT '', created_at TEXT NOT NULL);
                CREATE TABLE booths (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, day INTEGER DEFAULT 1, priority TEXT DEFAULT 'A', bought INTEGER DEFAULT 0, route_order INTEGER DEFAULT 0, artist TEXT DEFAULT '', handle TEXT DEFAULT '', circle TEXT DEFAULT '', hall TEXT DEFAULT '東1', map_id TEXT DEFAULT 'e123', booth TEXT DEFAULT '', is_wall INTEGER DEFAULT 0, is_r18 INTEGER DEFAULT 0, menu_ready INTEGER DEFAULT 0, genre TEXT DEFAULT '', characters TEXT DEFAULT '', budget INTEGER DEFAULT 0, budget_confirmed INTEGER DEFAULT 0, notes TEXT DEFAULT '', memo TEXT DEFAULT '', links_json TEXT DEFAULT '[]', x REAL DEFAULT 50, y REAL DEFAULT 50, ax REAL DEFAULT 50, ay REAL DEFAULT 50, is_custom INTEGER DEFAULT 0, updated_at TEXT NOT NULL);
                INSERT INTO users (id, email, created_at) VALUES ('u1', 'old@example.com', '2026-01-01T00:00:00');
                INSERT INTO booths (id, user_id, day, artist, booth, is_wall, updated_at) VALUES ('b1', 'u1', 1, 'LegacyArtist', '東1 ア-04ab', 1, '2026-01-01T00:00:00');
                """
            )
            conn.commit()
            conn.close()

            db.init_db(legacy_db)
            rows = db.list_user_booths("u1", db_path=legacy_db)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["effective_tier"], "shutter")
            self.assertEqual(rows[0]["followers"], 0)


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


class TestCloudSyncGCSAndPerUserSheets(unittest.TestCase):
    def test_gcs_sqlite_snapshot_push_and_pull_including_404(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src_db = Path(tmp) / "src.db"
            dst_db = Path(tmp) / "restored.db"

            with mock.patch.dict(os.environ, {"OWNER_EMAIL": "", "ALLOW_REGISTRATION": "true"}, clear=False):
                alice, _ = auth.register_email_user("gcs_alice@example.com", "secret123", db_path=src_db)
            db.replace_user_booths(alice["id"], [], db_path=src_db)
            db.upsert_user_booth(
                alice["id"],
                {"day": 1, "artist": "GCS Artist", "handle": "@gcs_artist", "booth": "東1 ア-04ab", "priority": "S", "budget": 3500},
                db_path=src_db,
            )

            gcs_store: dict[str, bytes] = {}

            def fake_gcs_api(url: str, method: str = "GET", body: bytes | None = None, content_type: str = "", token: str = "") -> bytes:
                if "upload/storage/v1/b/test-cmk-bucket/o" in url and method == "POST":
                    gcs_store["comiket.db"] = body or b""
                    return b'{"name":"comiket.db"}'
                if "storage/v1/b/test-cmk-bucket/o/comiket.db" in url and method == "GET":
                    if "comiket.db" not in gcs_store:
                        raise cloud_sync.CloudAPIError("Not Found", status_code=404)
                    return gcs_store["comiket.db"]
                return b"{}"

            env = {
                "GCS_BUCKET": "test-cmk-bucket",
                "GCS_DB_OBJECT": "comiket.db",
                "GOOGLE_ACCESS_TOKEN": "fake_gcs_token",
            }
            with mock.patch.dict(os.environ, env, clear=False):
                with mock.patch.object(cloud_sync, "_api_request", side_effect=fake_gcs_api):
                    # First boot 404 is ignored cleanly
                    first_pull = cloud_sync.pull_db_from_gcs(db_path=dst_db)
                    self.assertTrue(first_pull["ok"])
                    self.assertTrue(first_pull["skipped"])
                    self.assertEqual(first_pull["reason"], "not_found")
                    self.assertFalse(dst_db.exists())

                    # Push live SQLite snapshot to GCS
                    push_res = cloud_sync.push_db_to_gcs(db_path=src_db)
                    self.assertTrue(push_res["ok"])
                    self.assertFalse(push_res["skipped"])
                    self.assertGreater(push_res["bytes"], 0)
                    self.assertIn("comiket.db", gcs_store)

                    # Pull snapshot into a clean path and verify user + booth survived intact
                    pull_res = cloud_sync.pull_db_from_gcs(db_path=dst_db)
                    self.assertTrue(pull_res["ok"])
                    self.assertFalse(pull_res["skipped"])
                    self.assertTrue(dst_db.exists())

                    restored_booths = db.list_user_booths(alice["id"], db_path=dst_db)
                    self.assertEqual(len(restored_booths), 1)
                    self.assertEqual(restored_booths[0]["artist"], "GCS Artist")

    def test_per_user_google_sheets_sync_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "sheets.db"
            with mock.patch.dict(os.environ, {"OWNER_EMAIL": "", "ALLOW_REGISTRATION": "true"}, clear=False):
                alice, _ = auth.register_email_user("sheets_a@example.com", "secret123", db_path=db_path)
                bob, _ = auth.register_email_user("sheets_b@example.com", "secret123", db_path=db_path)

            db.replace_user_booths(alice["id"], [], db_path=db_path)
            db.replace_user_booths(bob["id"], [], db_path=db_path)
            db.upsert_user_booth(
                alice["id"],
                {"day": 1, "artist": "Alice Sheet Artist", "handle": "@alice_s", "booth": "東1 ア-04ab", "priority": "S", "budget": 3000},
                db_path=db_path,
            )
            db.upsert_user_booth(
                bob["id"],
                {"day": 2, "artist": "Bob Sheet Artist", "handle": "@bob_s", "booth": "西1 ひ-04a", "priority": "A", "budget": 1500},
                db_path=db_path,
            )

            db.save_user_settings(
                alice["id"],
                {"google_sheet_id": "sheet_alice_123", "google_sheet_tab": "booths", "auto_sync_sheet": True},
                db_path=db_path,
            )

            # N2: Bob tries to squat Alice's unverified Sheet ID BEFORE Alice verifies ->
            # allowed temporarily as unverified, MUST NOT block Alice, and Bob cannot read/write it!
            db.save_user_settings(bob["id"], {"google_sheet_id": "sheet_alice_123"}, db_path=db_path)
            # Alice can still bind her own Sheet ID despite Bob's unverified squatting attempt
            db.save_user_settings(
                alice["id"],
                {"google_sheet_id": "sheet_alice_123", "google_sheet_tab": "booths", "auto_sync_sheet": True},
                db_path=db_path,
            )

            sheets_store: dict[str, list[list[str]]] = {}
            sheet_titles: dict[str, str] = {"sheet_alice_123": "Alice C109 Sheet (Unverified)"}
            last_put_url: list[str] = []

            def fake_sheets_api(url: str, method: str = "GET", body: bytes | None = None, content_type: str = "", token: str = "") -> bytes:
                if "fields=properties.title" in url and method == "GET":
                    return json.dumps({"properties": {"title": sheet_titles["sheet_alice_123"]}, "sheets": [{"properties": {"title": "booths"}}]}).encode("utf-8")
                if ":clear" in url and method == "POST":
                    return b"{}"
                if "spreadsheets/sheet_alice_123/values/" in url and method == "PUT":
                    last_put_url.append(url)
                    payload = json.loads((body or b"{}").decode("utf-8"))
                    sheets_store["sheet_alice_123"] = payload["values"]
                    return b"{}"
                if "spreadsheets/sheet_alice_123/values/" in url and method == "GET":
                    return json.dumps({"values": sheets_store.get("sheet_alice_123", [])}).encode("utf-8")
                return b"{}"

            env = {"GOOGLE_ACCESS_TOKEN": "fake_sheets_tok", "GCS_BUCKET": ""}
            with mock.patch.dict(os.environ, env, clear=False):
                alice_status = cloud_sync.get_user_cloud_status(alice["id"], db_path=db_path)
                self.assertTrue(alice_status["sheets_configured"])
                self.assertTrue(alice_status["auto_sync_sheet"])
                self.assertFalse(alice_status["sheet_verified"])
                self.assertEqual(alice_status["google_sheet_id"], "sheet_alice_123")
                self.assertIn("sheet_alice_123", alice_status["sheet_url"])
                self.assertNotIn("gcs_last_error", alice_status)

                with mock.patch.object(cloud_sync, "_api_request", side_effect=fake_sheets_api):
                    # First push WITHOUT verification code in Sheet title MUST fail (for both Bob and Alice)!
                    with self.assertRaises(ValueError):
                        cloud_sync.push_user_sheet(bob["id"], db_path=db_path)
                    with self.assertRaises(ValueError):
                        cloud_sync.push_user_sheet(alice["id"], db_path=db_path)

                    # Once Alice adds her unique verify code to Sheet title, verification succeeds,
                    # Bob's unverified squatter binding is automatically evicted, and Bob can no longer bind it!
                    sheet_titles["sheet_alice_123"] = f"Alice C109 Sheet {alice_status['sheet_verify_code']}"
                    push_res = cloud_sync.push_user_sheet(alice["id"], db_path=db_path)
                    self.assertTrue(push_res["ok"])
                    self.assertEqual(push_res["rows"], 1)
                    # Bob's unverified squatting entry was cleared automatically
                    bob_status = cloud_sync.get_user_cloud_status(bob["id"], db_path=db_path)
                    self.assertFalse(bob_status["sheets_configured"])
                    self.assertNotIn("gcs_last_error", bob_status)
                    # Now that Alice is verified, Bob is blocked from binding Alice's Sheet ID
                    with self.assertRaises(ValueError):
                        db.save_user_settings(bob["id"], {"google_sheet_id": "sheet_alice_123"}, db_path=db_path)
                    with self.assertRaises(ValueError):
                        cloud_sync.push_user_sheet(bob["id"], db_path=db_path)
                    # Must use valueInputOption=RAW (prevents Sheets formula injection)
                    self.assertTrue(any("valueInputOption=RAW" in u for u in last_put_url))
                    # Only Alice's booth was exported (header + 1 row), never Bob's
                    self.assertEqual(len(sheets_store["sheet_alice_123"]), 2)
                    self.assertNotIn("Bob Sheet Artist", json.dumps(sheets_store["sheet_alice_123"]))

                    # Even after removing verify code from title, verified status persists
                    sheet_titles["sheet_alice_123"] = "Alice C109 Sheet"
                    self.assertTrue(cloud_sync.get_user_cloud_status(alice["id"], db_path=db_path)["sheet_verified"])

                    # Wipe Alice's local booths and pull back from Alice's sheet
                    db.replace_user_booths(alice["id"], [], db_path=db_path)
                    self.assertEqual(db.list_user_booths(alice["id"], db_path=db_path), [])

                    pull_res = cloud_sync.pull_user_sheet(alice["id"], db_path=db_path)
                    self.assertTrue(pull_res["ok"])
                    self.assertEqual(len(pull_res["booths"]), 1)
                    self.assertEqual(pull_res["booths"][0]["artist"], "Alice Sheet Artist")

                    # Bob's data remains untouched
                    bob_booths = db.list_user_booths(bob["id"], db_path=db_path)
                    self.assertEqual(len(bob_booths), 1)
                    self.assertEqual(bob_booths[0]["artist"], "Bob Sheet Artist")


class TestSecurityHardening(unittest.TestCase):
    def test_link_url_sanitization_and_csv_formula_escaping(self) -> None:
        links = db.parse_links([
            {"label": "XSS", "url": "javascript:alert(1)"},
            {"label": "Data", "url": "data:text/html,<script>alert(1)</script>"},
            {"label": "Valid", "url": "https://x.com/artist/status/123"},
        ])
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["url"], "https://x.com/artist/status/123")

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "formula.db"
            u, _ = auth.register_email_user("csvsec@example.com", "strongpass1", db_path=db_path)
            db.replace_user_booths(u["id"], [], db_path=db_path)
            db.upsert_user_booth(
                u["id"],
                {
                    "day": 1,
                    "artist": "=HYPERLINK(\"http://evil\",\"click\")",
                    "handle": "@formula_artist",
                    "booth": "東1 ア-04ab",
                    "notes": "+SUM(1,2)",
                },
                db_path=db_path,
            )
            exported = db.export_user_booths_csv(u["id"], db_path=db_path).decode("utf-8-sig")
            parsed = list(csv.DictReader(io.StringIO(exported)))
            self.assertEqual(len(parsed), 1)
            self.assertTrue(parsed[0]["artist"].startswith("'="))
            self.assertTrue(parsed[0]["notes"].startswith("'+"))
            # N3: Export -> Re-import -> Re-export MUST NOT accumulate extra apostrophes
            db.import_csv_text_for_user(u["id"], exported, replace=True, db_path=db_path)
            reimported = db.list_user_booths(u["id"], db_path=db_path)
            self.assertEqual(reimported[0]["artist"], '=HYPERLINK("http://evil","click")')
            self.assertEqual(reimported[0]["notes"], "+SUM(1,2)")
            self.assertEqual(reimported[0]["handle"], "@formula_artist")
            exported2 = db.export_user_booths_csv(u["id"], db_path=db_path).decode("utf-8-sig")
            parsed2 = list(csv.DictReader(io.StringIO(exported2)))
            self.assertEqual(parsed2[0]["artist"], "'=HYPERLINK(\"http://evil\",\"click\")")
            self.assertEqual(parsed2[0]["notes"], "'+SUM(1,2)")
            self.assertEqual(parsed2[0]["handle"], "'@formula_artist")

    def test_n4_legacy_plaintext_sessions_purged_on_init_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "legacy_sess.db"
            u, valid_tok = auth.register_email_user("legacy@example.com", "strongpass1", db_path=db_path)
            # Insert a fake legacy pre-hash plaintext session token (43-char urlsafe token)
            with db.get_conn(db_path) as conn:
                conn.execute(
                    "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
                    ("legacy_plaintext_urlsafe_token_1234567890", u["id"], "2099-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
                )
            # Re-running init_db() MUST purge legacy plaintext token while preserving valid SHA-256 session
            db.init_db(db_path)
            with db.get_conn(db_path) as conn:
                rows = [r["token"] for r in conn.execute("SELECT token FROM sessions").fetchall()]
            self.assertNotIn("legacy_plaintext_urlsafe_token_1234567890", rows)
            self.assertIsNotNone(auth.get_user_by_session(valid_tok, db_path=db_path))

    def test_n1_rate_limiter_lru_and_xff_rightmost_anti_spoofing(self) -> None:
        # 1. LRU eviction MUST NOT clear active buckets when max_keys is exceeded
        rl = srv.SlidingWindowRateLimiter(max_keys=4)
        for _ in range(3):
            ok, _ = rl.check("victim_ip", limit=3, window_sec=60.0)
            self.assertTrue(ok)
        # Touching victim_ip keeps it MRU; flooding 10 fake keys evicts only oldest fake keys, NOT victim_ip
        for i in range(10):
            rl.check(f"fake_ip_{i}", limit=3, window_sec=60.0)
            rl.check("victim_ip", limit=3, window_sec=60.0)
        ok_after, _ = rl.check("victim_ip", limit=3, window_sec=60.0)
        self.assertFalse(ok_after)

        # 2. Under Cloud Run (K_SERVICE set), spoofing leftmost X-Forwarded-For CANNOT bypass rate limit
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "xff_sec.db"
            srv.reset_rate_limits()
            with mock.patch.dict(os.environ, {"K_SERVICE": "cmk-test"}, clear=False), \
                 mock.patch.object(db, "DB_PATH", db_path), \
                 mock.patch.object(srv, "DB_PATH", db_path):
                db.init_db(db_path)
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), ComiketRequestHandler)
                port = httpd.server_address[1]
                t = threading.Thread(target=httpd.serve_forever, daemon=True)
                t.start()
                try:
                    statuses = []
                    for i in range(srv.AUTH_RATE_LIMIT[0] + 2):
                        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                        conn.request(
                            "POST",
                            "/api/auth/login",
                            body=json.dumps({"email": f"user{i}@example.com", "password": "wrongpassword"}).encode("utf-8"),
                            headers={
                                "Content-Type": "application/json",
                                # Client spoofs leftmost IP every request; GFE appends real rightmost IP 203.0.113.9
                                "X-Forwarded-For": f"198.51.100.{i}, 203.0.113.9",
                            },
                        )
                        resp = conn.getresponse()
                        resp.read()
                        statuses.append(resp.status)
                        conn.close()
                    self.assertIn(429, statuses)

                    # 3. Distributed multi-IP brute force against the SAME target email is ALSO blocked
                    srv.reset_rate_limits()
                    email_statuses = []
                    for i in range(srv.AUTH_RATE_LIMIT[0] + 2):
                        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                        conn.request(
                            "POST",
                            "/api/auth/login",
                            body=json.dumps({"email": "t.a.r.g.e.t@gmail.com", "password": "wrongpassword"}).encode("utf-8"),
                            headers={
                                "Content-Type": "application/json",
                                "X-Forwarded-For": f"203.0.113.{10 + i}",
                            },
                        )
                        resp = conn.getresponse()
                        resp.read()
                        email_statuses.append(resp.status)
                        conn.close()
                    self.assertIn(429, email_statuses)
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_http_security_headers_csrf_limits_and_get_password_404(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "http_sec.db"
            srv.reset_rate_limits()
            with mock.patch.object(db, "DB_PATH", db_path), mock.patch.object(srv, "DB_PATH", db_path):
                db.init_db(db_path)
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), ComiketRequestHandler)
                port = httpd.server_address[1]
                t = threading.Thread(target=httpd.serve_forever, daemon=True)
                t.start()
                try:
                    # 1. Security headers & strict CSP (no unsafe-inline in script-src)
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("GET", "/api/health")
                    resp = conn.getresponse()
                    resp.read()
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.getheader("X-Content-Type-Options"), "nosniff")
                    self.assertEqual(resp.getheader("X-Frame-Options"), "DENY")
                    csp = resp.getheader("Content-Security-Policy") or ""
                    self.assertIn("script-src 'self' https://accounts.google.com/gsi/client https://apis.google.com;", csp)
                    self.assertNotIn("script-src 'self' 'unsafe-inline'", csp)
                    self.assertNotIn("'unsafe-eval'", csp)
                    conn.close()

                    # 2. Cross-origin POST rejected with 403
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request(
                        "POST",
                        "/api/auth/login",
                        body=b'{"email":"a@b.com","password":"password123"}',
                        headers={
                            "Host": f"127.0.0.1:{port}",
                            "Origin": "https://evil.example",
                            "Content-Type": "application/json",
                        },
                    )
                    resp = conn.getresponse()
                    resp.read()
                    self.assertEqual(resp.status, 403)
                    conn.close()

                    # 3. Non-JSON Content-Type rejected with 415
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request(
                        "POST",
                        "/api/auth/login",
                        body=b"email=a@b.com",
                        headers={"Content-Type": "text/plain"},
                    )
                    resp = conn.getresponse()
                    resp.read()
                    self.assertEqual(resp.status, 415)
                    conn.close()

                    # 4. Oversized Content-Length rejected with 413 without OOM
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.putrequest("POST", "/api/auth/login")
                    conn.putheader("Host", f"127.0.0.1:{port}")
                    conn.putheader("Content-Type", "application/json")
                    conn.putheader("Content-Length", str(srv.MAX_AUTH_BODY_BYTES + 100))
                    conn.endheaders()
                    resp = conn.getresponse()
                    resp.read()
                    self.assertEqual(resp.status, 413)
                    conn.close()

                    # 5. GET /api/auth/password returns 404 (not 500) for authenticated user
                    _, tok = auth.register_email_user("httpuser@example.com", "strongpass1", db_path=db_path)
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("GET", "/api/auth/password", headers={"Cookie": f"cmk_session={tok}"})
                    resp = conn.getresponse()
                    resp.read()
                    self.assertEqual(resp.status, 404)
                    conn.close()

                    # 6. Rate limiting triggers 429 on rapid auth attempts
                    srv.reset_rate_limits()
                    statuses = []
                    for _ in range(srv.AUTH_RATE_LIMIT[0] + 2):
                        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                        conn.request(
                            "POST",
                            "/api/auth/login",
                            body=b'{"email":"no@example.com","password":"wrongpassword"}',
                            headers={"Content-Type": "application/json"},
                        )
                        resp = conn.getresponse()
                        resp.read()
                        statuses.append(resp.status)
                        conn.close()
                    self.assertIn(429, statuses)
                finally:
                    httpd.shutdown()
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
