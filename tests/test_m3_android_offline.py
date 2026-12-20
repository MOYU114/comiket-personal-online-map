"""Tests for M3: Android Offline App, Python/JS Coords+Router Parity, SQLite Offline-First Provider, and CI APK build."""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"
GOLDEN_PATH = ROOT / "tests" / "fixtures" / "golden_vectors.json"
CONFIG_PATH = ROOT / "data" / "event_config.json"
LEGACY_CONFIG_PATH = ROOT / "tests" / "fixtures" / "event_config_legacy.json"


def _load_sync_module():
    spec = importlib.util.spec_from_file_location("sync_mobile_assets", ROOT / "scripts" / "sync_mobile_assets.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestM3AndroidOfflineCore(unittest.TestCase):
    def test_t3_1_python_js_isomorphic_coords_and_router_exact_parity(self) -> None:
        self.assertTrue(GOLDEN_PATH.is_file(), f"Missing golden vectors: {GOLDEN_PATH}")
        for rel in ("core/coords.js", "core/router.js", "core/data_provider.js", "core/route_plan.js"):
            chk = subprocess.run(["node", "--check", str(STATIC_DIR / rel)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, f"node --check failed for {rel}: {chk.stderr}")

        node_script = f"""
const assert = require("assert");
const fs = require("fs");
const coords = require({json.dumps(str(STATIC_DIR / "core" / "coords.js"))});
const router = require({json.dumps(str(STATIC_DIR / "core" / "router.js"))});

const cfg = JSON.parse(fs.readFileSync({json.dumps(str(LEGACY_CONFIG_PATH))}, "utf8"));
const golden = JSON.parse(fs.readFileSync({json.dumps(str(GOLDEN_PATH))}, "utf8"));
const legacyConfig = {{ ...cfg }};
delete legacyConfig.hall_entrances;

// 1. Exact parity on all 24 booth coordinate resolution vectors
for (const tc of golden.coord_cases) {{
  const actual = coords.resolveBoothCoords(tc.input, cfg);
  assert.deepStrictEqual(actual, tc.expected, "Coord mismatch for input: " + JSON.stringify(tc.input));
}}

// 2. Exact parity on all 6 route planning scenarios (smart/strict/shortest/custom x early/am/pm)
for (const sc of golden.route_cases) {{
  const actual = router.planRoute(sc.booths, {{
    day: sc.day,
    entryId: sc.entry_id,
    mode: sc.mode,
    ticketType: sc.ticket_type,
    config: legacyConfig,
  }});
  assert.deepStrictEqual(actual, sc.expected, "Route mismatch for scenario: " + sc.name);
}}
console.log("PARITY_OK:" + golden.coord_cases.length + ":" + golden.route_cases.length);
"""
        res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"Python/JS parity test failed:\n{res.stderr}\n{res.stdout}")
        self.assertIn("PARITY_OK:24:6", res.stdout)

    def test_t3_2_and_t3_3_android_sqlite_persistence_and_offline_first_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sqlite_file = str(Path(tmp) / "comiket_offline.db")
            node_script = f"""
const assert = require("assert");
const fs = require("fs");
const {{ DatabaseSync }} = require("node:sqlite");
const dp = require({json.dumps(str(STATIC_DIR / "core" / "data_provider.js"))});

const cfg = JSON.parse(fs.readFileSync({json.dumps(str(CONFIG_PATH))}, "utf8"));
const dbFile = {json.dumps(sqlite_file)};

function createNodeSqliteDriver(filePath) {{
  let db = null;
  return {{
    async open() {{ db = new DatabaseSync(filePath); }},
    async close() {{ if (db) {{ db.close(); db = null; }} }},
    async execute(sql) {{ db.exec(sql); }},
    async run(sql, params = []) {{
      const stmt = db.prepare(sql);
      return stmt.run(...params);
    }},
    async query(sql, params = []) {{
      const stmt = db.prepare(sql);
      return stmt.all(...params);
    }},
  }};
}}

(async () => {{
  const pushedPayloads = [];
  const remoteStore = {{
    booths: [
      {{ id: "remote_1", day: 1, priority: "S", artist: "Cloud Only Artist", handle: "@cloud_only", booth: "東1 ア-04ab", budget: 5000 }},
    ],
  }};
  const cloudTransport = {{
    async pushSnapshot(snap) {{
      pushedPayloads.push(snap);
      return {{ ok: true, count: snap.booths.length }};
    }},
    async pullSnapshot() {{
      return remoteStore;
    }},
  }};

  // Session 1: offline CSV import, upsert, bought toggle, reorder, offline route, local-first cloud push
  const driver1 = createNodeSqliteDriver(dbFile);
  const p1 = dp.createAndroidSqliteProvider({{ driver: driver1, config: cfg, cloudTransport }});
  await p1.init();

  const csvIn = [
    "day,priority,artist,handle,booth,budget,notes",
    "1,S,Offline Alpha,@alpha,東1 ア-04ab,3000,=HYPERLINK(\\"http://evil\\",\\"x\\")",
    "1,A,Offline Beta,@beta,東2 ス-27ab,2000,Normal note",
  ].join("\\n");
  const imp = await p1.importCsvText(csvIn, {{ replace: true }});
  assert.strictEqual(imp.count, 2);
  assert.strictEqual(imp.sync_version, 1);

  const alpha = imp.booths.find((b) => b.artist === "Offline Alpha");
  const before = await p1.planRoute({{ day: 1 }});
  assert(before.total_meters > 0);
  await p1.patchBooth(alpha.id, {{ bought: true, memo: "Got set!" }});

  const route = await p1.planRoute({{ day: 1, entryId: "e1_galleria", mode: "smart", ticketType: "early" }});
  assert.strictEqual(route.steps.length, 2);
  assert.strictEqual(route.total_meters, 0);
  assert.strictEqual(route.entry.artist, 'Offline Beta');
  assert.strictEqual(route.exit.id, route.entry.id);

  // Formula escaping on CSV export + round-trip unescaping
  const exportedCsv = await p1.exportCsvText();
  assert(exportedCsv.includes("'=HYPERLINK"), "CSV export must neutralize formula injection");
  const md = await p1.exportMarkdown({{ mode: "smart" }});
  assert(md.includes("Offline Alpha"));

  // Local-first cloud push overwrites remote with policy=local_overrides_cloud
  const pushRes = await p1.pushLocalToCloud();
  assert.strictEqual(pushRes.direction, "local_to_cloud");
  assert.strictEqual(pushedPayloads.length, 1);
  assert.strictEqual(pushedPayloads[0].policy, "local_overrides_cloud");
  assert.strictEqual(pushedPayloads[0].booths.length, 2);

  // Pull from cloud WITHOUT explicit confirmation MUST reject (prevent silent overwrite!)
  let rejected = false;
  try {{
    await p1.pullCloudOverwriteLocal();
  }} catch (err) {{
    rejected = true;
  }}
  assert.strictEqual(rejected, true, "pullCloudOverwriteLocal must reject without confirmOverwrite: true");

  await driver1.close();

  // Session 2 (simulated App cold restart): reopen SQLite file and verify all local data & sync_version survived
  const driver2 = createNodeSqliteDriver(dbFile);
  const p2 = dp.createAndroidSqliteProvider({{ driver: driver2, config: cfg, cloudTransport }});
  const restored = await p2.listBooths();
  assert.strictEqual(restored.length, 2);
  const restoredAlpha = restored.find((b) => b.artist === "Offline Alpha");
  assert.strictEqual(restoredAlpha.bought, true);
  assert.strictEqual(restoredAlpha.memo, "Got set!");
  const meta2 = await p2.getSyncMeta();
  assert.strictEqual(meta2.source_of_truth, "local_sqlite");
  assert.strictEqual(meta2.sync_version, 2);
  assert.strictEqual(meta2.last_cloud_push_version, 2);

  // Explicit user-confirmed restore from cloud overwrites local cleanly
  const pullRes = await p2.pullCloudOverwriteLocal({{ confirmOverwrite: true }});
  assert.strictEqual(pullRes.direction, "cloud_to_local");
  assert.strictEqual(pullRes.count, 1);
  assert.strictEqual(pullRes.booths[0].artist, "Cloud Only Artist");

  await driver2.close();
  console.log("SQLITE_OFFLINE_OK");
}})().catch((err) => {{
  console.error(err);
  process.exit(1);
}});
"""
            res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"SQLite offline test failed:\n{res.stderr}\n{res.stdout}")
            self.assertIn("SQLITE_OFFLINE_OK", res.stdout)

    def test_t3_4_mobile_asset_sync_privacy_and_ci_apk_workflow(self) -> None:
        sync_mod = _load_sync_module()
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "www"
            res = sync_mod.sync_mobile_assets(dest_dir=out_dir)
            self.assertGreater(res["files_copied"], 10)
            self.assertTrue((out_dir / "index.html").is_file())
            self.assertTrue((out_dir / "maps" / "e123.svg").is_file())
            self.assertTrue((out_dir / "maps" / "e7.svg").is_file())
            self.assertTrue((out_dir / "maps" / "w12.svg").is_file())
            self.assertTrue((out_dir / "core" / "coords.js").is_file())
            self.assertTrue((out_dir / "core" / "router.js").is_file())
            self.assertTrue((out_dir / "core" / "data_provider.js").is_file())
            self.assertTrue((out_dir / "data" / "event_config.json").is_file())
            self.assertFalse((out_dir / "data" / "booths.csv").exists())
            self.assertFalse((out_dir / ".env").exists())

            html = (out_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn('src="./core/coords.js"', html)
            self.assertIn('src="./core/router.js"', html)
            self.assertIn('src="./core/data_provider.js"', html)
            self.assertIsNone(re.search(r"\bonclick\s*=", html, re.IGNORECASE))

        # Verify Capacitor config & CI android-apk Job
        cap_cfg = json.loads((ROOT / "mobile" / "capacitor.config.json").read_text(encoding="utf-8"))
        self.assertEqual(cap_cfg["webDir"], "www")
        pkg = json.loads((ROOT / "mobile" / "package.json").read_text(encoding="utf-8"))
        self.assertIn("@capacitor-community/sqlite", pkg["dependencies"])
        self.assertIn("@capacitor/android", pkg["dependencies"])

        ci_yaml = (ROOT / ".github" / "workflows" / "ci-release.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", ci_yaml)
        self.assertIn("android-apk:", ci_yaml)
        self.assertIn("mobile/scripts/setup-android.sh", ci_yaml)
        self.assertIn("comiket-planner-android-apk", ci_yaml)
        # R6: mobile/package-lock.json must exist to pin Capacitor dependencies for npm ci
        lock_path = ROOT / "mobile" / "package-lock.json"
        self.assertTrue(lock_path.is_file(), "mobile/package-lock.json must be committed for reproducible CI APK builds")
        lock_json = json.loads(lock_path.read_text(encoding="utf-8"))
        self.assertIn("packages", lock_json)

    def test_r3_offline_browser_branch_loads_m8_booth_cells_without_node_fs(self) -> None:
        """Regression R3: browser/Capacitor offline init() must fetch booth_cells_C109.json and yield exact:true coords."""
        cells_path = ROOT / "data" / "booth_cells_C109.json"
        node_script = f"""
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

const cfgText = fs.readFileSync({json.dumps(str(CONFIG_PATH))}, "utf8");
const cellsText = fs.readFileSync({json.dumps(str(cells_path))}, "utf8");
const coordsSrc = fs.readFileSync({json.dumps(str(STATIC_DIR / "core" / "coords.js"))}, "utf8");
const routerSrc = fs.readFileSync({json.dumps(str(STATIC_DIR / "core" / "router.js"))}, "utf8");
const dpSrc = fs.readFileSync({json.dumps(str(STATIC_DIR / "core" / "data_provider.js"))}, "utf8");

const fetchedUrls = [];
const sandbox = {{
  console,
  Math,
  Number,
  Date,
  URLSearchParams,
  fetch: async (url) => {{
    fetchedUrls.push(url);
    if (url === "./data/event_config.json") return {{ ok: true, async json() {{ return JSON.parse(cfgText); }} }};
    if (url === "./data/booth_cells_C109.json") return {{ ok: true, async json() {{ return JSON.parse(cellsText); }} }};
    return {{ ok: false, status: 404, async json() {{ return {{}}; }} }};
  }},
}};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;

// Run WITHOUT require / __dirname / module to strictly exercise the Browser/Capacitor branch
vm.runInNewContext(coordsSrc, sandbox);
vm.runInNewContext(routerSrc, sandbox);
vm.runInNewContext(dpSrc, sandbox);

(async () => {{
  // Before init(), browser sandbox has no cells -> degrades to estimated exact:false
  const beforeCfg = JSON.parse(cfgText);
  const before = sandbox.ComiketCoords.resolveBoothCoords("東2 ス-27ab", beforeCfg);
  assert.strictEqual(before.exact, false, "Before init(), browser branch should not have cells loaded");

  const mem = new Map();
  const fakeDriver = {{
    async open() {{}},
    async execute() {{}},
    async run(sql, params = []) {{
      if (sql.includes("INSERT INTO sync_meta")) mem.set(params[0], params[1]);
    }},
    async query(sql, params = []) {{
      if (sql.includes("FROM sync_meta")) {{
        return mem.has(params[0]) ? [{{ value: mem.get(params[0]) }}] : [];
      }}
      return [];
    }},
  }};

  const provider = sandbox.ComiketDataProvider.createAndroidSqliteProvider({{ driver: fakeDriver }});
  await provider.init();

  assert(fetchedUrls.includes("./data/booth_cells_C109.json"), "init() must fetch ./data/booth_cells_C109.json");
  const after = sandbox.ComiketCoords.resolveBoothCoords("東2 ス-27ab", beforeCfg);
  assert.strictEqual(after.exact, true, "After init(), offline browser branch must resolve exact:true");
  assert.strictEqual(after.x, 66.59);
  assert.strictEqual(after.y, 31.35);

  // Also verify WebApiProvider preserves Content-Type when custom headers are passed
  let webCall = null;
  sandbox.fetch = async (url, opts) => {{
    webCall = {{ url, opts }};
    return {{ ok: true, status: 200, async json() {{ return {{ ok: true }}; }} }};
  }};
  const webP = sandbox.ComiketDataProvider.createWebApiProvider();
  await webP.loadConfig();
  assert.strictEqual(webCall.opts.headers["Content-Type"], "application/json");
  console.log("R3_OFFLINE_CELLS_OK");
}})().catch((err) => {{
  console.error(err);
  process.exit(1);
}});
"""
        res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"R3 offline browser cells test failed:\n{res.stderr}\n{res.stdout}")
        self.assertIn("R3_OFFLINE_CELLS_OK", res.stdout)

    def test_t3_5_native_offline_gsheet_pull_and_csv_export(self) -> None:
        node_script = f"""
const assert = require("assert");
const nativeMod = require({json.dumps(str(STATIC_DIR / "core" / "route_native.js"))});

// 1. Google Sheets URL normalization & strict allowlist
const id = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789";
assert.strictEqual(
  nativeMod.googleSheetCsvUrl(id),
  "https://docs.google.com/spreadsheets/d/" + id + "/export?format=csv"
);
assert.strictEqual(
  nativeMod.googleSheetCsvUrl("https://docs.google.com/spreadsheets/d/" + id + "/edit#gid=42"),
  "https://docs.google.com/spreadsheets/d/" + id + "/export?format=csv&gid=42"
);
assert.strictEqual(
  nativeMod.googleSheetCsvUrl("https://docs.google.com/spreadsheets/d/" + id + "/export?format=csv&gid=7"),
  "https://docs.google.com/spreadsheets/d/" + id + "/export?format=csv&gid=7"
);
for (const bad of ["", "javascript:alert(1)", "http://docs.google.com/spreadsheets/d/" + id, "https://evil.example/spreadsheets/d/" + id]) {{
  assert.throws(() => nativeMod.googleSheetCsvUrl(bad));
}}

(async () => {{
  // 2. fetchGoogleSheetCsv via CapacitorHttp & HTML login-page guard
  const seen = [];
  const okCsv = "day,artist,booth,priority\\n1,DemoCircle,東1 ア-08ab,S\\n";
  const got = await nativeMod.fetchGoogleSheetCsv("https://docs.google.com/spreadsheets/d/" + id + "/edit#gid=0", {{
    capHttp: {{
      async get(req) {{
        seen.push(req.url);
        return {{ status: 200, data: okCsv }};
      }},
    }},
  }});
  assert.strictEqual(seen[0], "https://docs.google.com/spreadsheets/d/" + id + "/export?format=csv&gid=0");
  assert.strictEqual(got, okCsv);

  await assert.rejects(() => nativeMod.fetchGoogleSheetCsv(id, {{
    capHttp: {{ async get() {{ return {{ status: 200, data: "<!DOCTYPE html><html>accounts.google.com/ServiceLogin</html>" }}; }} }},
  }}), /共享/);

  // 3. exportNativeCsv via Capacitor Filesystem + Share
  const written = [];
  const shared = [];
  const toasts = [];
  const res = await nativeMod.exportNativeCsv(
    {{ async exportCsvText() {{ return "day,artist,booth\\n1,Demo,東1 ア-08ab\\n"; }} }},
    {{
      cap: {{
        Plugins: {{
          Filesystem: {{
            async writeFile(opts) {{ written.push(opts); }},
            async getUri(opts) {{ return {{ uri: "file:///cache/" + opts.path }}; }},
          }},
          Share: {{
            async share(opts) {{ shared.push(opts); }},
          }},
        }},
      }},
      toast: (m) => toasts.push(m),
    }}
  );
  assert.strictEqual(res.mode, "share");
  assert.strictEqual(written.length, 1);
  assert(written[0].data.startsWith("\\uFEFFday,artist,booth"));
  assert.strictEqual(shared.length, 1);
  assert(shared[0].url.startsWith("file:///cache/comiket-booths-"));
  assert.strictEqual(toasts.length, 1);

  // 4. connect() hides unavailable buttons & enables cloud sync button for login-free sheet import
  const mkEl = (id) => ({{ id, disabled: false, hidden: false, style: {{}}, textContent: "", onclick: null, listeners: {{}}, addEventListener(t, fn) {{ this.listeners[t] = fn; }} }});
  const els = {{
    btnLogout: mkEl("btnLogout"),
    btnPasswordModal: mkEl("btnPasswordModal"),
    btnExportPdf: mkEl("btnExportPdf"),
    btnRefreshHeat: mkEl("btnRefreshHeat"),
    btnCloudSync: mkEl("btnCloudSync"),
    mobileDrawerAccountActions: mkEl("mobileDrawerAccountActions"),
    exportLink: mkEl("mobileDrawerExportCsv"),
  }};
  const fakeDoc = {{
    getElementById(k) {{ return els[k] || null; }},
    querySelectorAll(sel) {{
      if (sel.includes("/api/export/csv")) return [els.exportLink];
      const m = /^#([A-Za-z0-9_]+)/.exec(sel);
      return m && els[m[1]] ? [els[m[1]]] : [];
    }},
  }};
  nativeMod.connect({{ async exportCsvText() {{ return ""; }} }}, {{ doc: fakeDoc, toast: () => {{}} }});
  assert.strictEqual(els.btnLogout.hidden, true);
  assert.strictEqual(els.btnExportPdf.hidden, true);
  assert.strictEqual(els.mobileDrawerAccountActions.hidden, true);
  assert.strictEqual(els.btnCloudSync.disabled, false);
  assert.strictEqual(typeof els.btnCloudSync.onclick, "function");
  assert.strictEqual(typeof els.exportLink.listeners.click, "function");
  console.log("NATIVE_SYNC_EXPORT_OK");
}})().catch((err) => {{
  console.error(err);
  process.exit(1);
}});
"""
        res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"Native offline sync/export test failed:\n{res.stderr}\n{res.stdout}")
        self.assertIn("NATIVE_SYNC_EXPORT_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
