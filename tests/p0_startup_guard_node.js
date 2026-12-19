"use strict";
/**
 * P0 2026-12-19 regression: startup_guard.js must turn a failed boot into an
 * automatic one-time cache repair (online) and then a visible recovery panel,
 * never touching IndexedDB and never looping.
 */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const SRC = fs.readFileSync(path.join(__dirname, "..", "static", "core", "startup_guard.js"), "utf8");

function makeEl(tag) {
  const el = {
    tagName: String(tag).toUpperCase(),
    children: [],
    style: {},
    attrs: {},
    listeners: {},
    textContent: "",
    disabled: false,
    id: "",
    setAttribute(k, v) { this.attrs[k] = v; },
    getAttribute(k) { return this.attrs[k]; },
    append(...kids) { for (const k of kids) { k.parent = this; this.children.push(k); } },
    addEventListener(type, fn) { this.listeners[type] = fn; },
    remove() { if (this.parent) this.parent.children = this.parent.children.filter((c) => c !== this); },
  };
  return el;
}

function findById(node, id) {
  if (node.id === id) return node;
  for (const c of node.children || []) {
    const hit = findById(c, id);
    if (hit) return hit;
  }
  return null;
}

function makeEnv({ online = true, session = {} } = {}) {
  const body = makeEl("body");
  const listeners = {};
  const calls = { unregister: 0, deleted: [], reload: 0, idbTouched: false };
  const doc = {
    body,
    querySelector(sel) {
      if (sel === 'meta[name="cmk-build"]') return { getAttribute: () => "abc123" };
      return null;
    },
    createElement: makeEl,
    getElementById(id) { return findById(body, id); },
  };
  const win = {
    document: doc,
    location: { href: "https://app.test/", origin: "https://app.test", reload() { calls.reload += 1; } },
    navigator: {
      onLine: online,
      serviceWorker: {
        async getRegistrations() {
          return [{ unregister: async () => { calls.unregister += 1; return true; } }];
        },
      },
    },
    caches: {
      async keys() { return ["cmk-static-v2026-12-19-2", "cmk-static-vold", "other-cache"]; },
      async delete(k) { calls.deleted.push(k); return true; },
    },
    get indexedDB() { calls.idbTouched = true; return {}; },
    sessionStorage: {
      getItem: (k) => (k in session ? session[k] : null),
      setItem: (k, v) => { session[k] = String(v); },
      removeItem: (k) => { delete session[k]; },
    },
    addEventListener(type, fn) { (listeners[type] ||= []).push(fn); },
    removeEventListener(type, fn) { listeners[type] = (listeners[type] || []).filter((f) => f !== fn); },
    setTimeout: (fn) => { fn(); return 0; },
  };
  vm.runInNewContext(SRC, { window: win, URL, setTimeout: win.setTimeout, String, Promise });
  return { win, doc, body, calls, listeners, session };
}

const tick = () => new Promise((r) => setImmediate(r));

(async () => {
  // 1. Online boot failure → one automatic repair: SW unregistered, only app caches dropped, reload.
  {
    const env = makeEnv();
    const guard = env.win.ComiketStartupGuard;
    assert.equal(guard.build, "abc123");
    guard.fail(new Error("Cannot convert undefined or null to object"));
    await tick(); await tick(); await tick();
    assert.equal(env.calls.unregister, 1);
    assert.deepEqual(env.calls.deleted.sort(), ["cmk-static-v2026-12-19-2", "cmk-static-vold"]);
    assert.equal(env.calls.reload, 1);
    assert.equal(env.calls.idbTouched, false, "IndexedDB (offline edits, cached list) must not be touched");
    assert.equal(env.session["cmk-startup-repair"], "abc123");
  }

  // 2. Fails again after the repair (same build, same tab) → panel instead of a reload loop.
  {
    const env = makeEnv({ session: { "cmk-startup-repair": "abc123" } });
    env.win.ComiketStartupGuard.fail(new Error("still broken"));
    await tick();
    assert.equal(env.calls.reload, 0);
    const panel = env.doc.getElementById("startupRecovery");
    assert.ok(panel, "recovery panel shown");
    const repair = env.doc.getElementById("startupRecoveryRepair");
    assert.equal(repair.disabled, false);
    // markBooted (e.g. user taps reload and it works) hides it and clears the marker.
    env.win.ComiketStartupGuard.markBooted();
    assert.equal(env.doc.getElementById("startupRecovery"), null);
    assert.equal(env.session["cmk-startup-repair"], undefined);
  }

  // 3. Offline failure → never drop the offline cache; show panel with repair disabled.
  {
    const env = makeEnv({ online: false });
    env.win.ComiketStartupGuard.fail(new Error("offline cache miss"));
    await tick();
    assert.equal(env.calls.unregister, 0);
    assert.deepEqual(env.calls.deleted, []);
    assert.equal(env.calls.reload, 0);
    assert.equal(env.doc.getElementById("startupRecoveryRepair").disabled, true);
  }

  // 4. A same-origin script error before boot (mixed-version cache: new app.js, old index.html)
  //    is caught by the load watchdog; a third-party script failure (Google GSI offline) is ignored.
  {
    const env = makeEnv({ session: { "cmk-startup-repair": "abc123" } });
    const onError = env.listeners.error[0];
    onError({ target: { tagName: "SCRIPT", src: "https://accounts.google.com/gsi/client" } });
    assert.equal(env.win.ComiketStartupGuard.state.errors.length, 0);
    onError({ target: env.win, message: "ComiketRouteEditorList is not defined", filename: "https://app.test/app.js" });
    for (const fn of env.listeners.load) fn();
    await tick();
    assert.ok(env.doc.getElementById("startupRecovery"), "watchdog shows panel for pre-boot error");
  }

  // 5. Successful boot → later errors are ignored, nothing is shown or cleared.
  {
    const env = makeEnv();
    env.win.ComiketStartupGuard.markBooted();
    env.win.ComiketStartupGuard.fail(new Error("late"));
    for (const fn of env.listeners.load || []) fn();
    await tick();
    assert.equal(env.calls.reload, 0);
    assert.equal(env.doc.getElementById("startupRecovery"), null);
  }

  console.log("p0 startup guard: 5 scenarios passed");
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
