// M28: active workers serve only their own complete shell; versioned requests pin older tabs.
const BUILD_ID = "__CMK_BUILD__";
const CACHE_VERSION = `shell-${BUILD_ID}`;
const CACHE_PREFIX = "cmk-static-v";
const CACHE_NAME = CACHE_PREFIX + CACHE_VERSION;
const PRECACHE_URLS = [
  "/index.html",
  "/manifest.json",
  "/icon.svg",
  "/icon-180.png",
  "/icon-192.png",
  "/icon-512.png",
  "/styles.css",
  "/mobile.css",
  "/gps_nav.css",
  "/realtime_reroute.css",
  "/offline.css",
  "/hall_entrances.css",
  "/route_editor.css",
  "/panel_resizer.css",
  "/core/panel_resizer.js",
  "/maps/e123.svg",
  "/maps/e7.svg",
  "/maps/w12.svg",
  "/data/event_config.json",
  "/data/booth_cells_C109.json",
  "/data/nav_graph_C109.json",
  "/app.js",
  "/mobile.js",
  "/gps_nav.js",
  "/realtime_reroute_ui.js",
  "/core/startup_guard.js",
  "/core/pwa_startup.js",
  "/core/booth_form.js",
  "/core/booth_identity.js",
  "/core/booth_selector.js",
  "/core/booth_text_parser.js",
  "/core/catalog_csv.js",
  "/core/cell_geometry.js",
  "/core/coords.js",
  "/core/data_provider.js",
  "/core/geo_calibration.js",
  "/core/hall_entrances.js",
  "/core/idb_offline_ui.js",
  "/core/idb_store.js",
  "/core/map_editor.js",
  "/core/map_viewport.js",
  "/core/realtime_reroute.js",
  "/core/route_editor.js",
  "/core/manual_route_editor.js",
  "/region_editor.css",
  "/core/region_cells.js",
  "/core/region_store.js",
  "/core/region_editor.js",
  "/core/route_editor_map.js",
  "/core/route_editor_ui.js",
  "/core/route_editor_list.js",
  "/core/route_groups.js",
  "/core/route_native.js",
  "/core/route_plan.js",
  "/core/route_playback.js",
  "/core/router.js",
  "/core/x_parser.js",
];

// Strictly never stored in Cache Storage (centralized guard).
function isNeverCachedPath(pathname) {
  return (
    pathname.startsWith("/api/auth/") ||
    pathname.startsWith("/api/cloud/") ||
    pathname === "/api/booths" ||
    pathname.startsWith("/api/booths/") ||
    pathname.startsWith("/api/") ||
    pathname === "/sw.js"
  );
}

function canCacheUrl(url) {
  return (
    url.origin === self.location.origin &&
    !isNeverCachedPath(url.pathname) &&
    url.pathname.startsWith("/")
  );
}

async function limit(ms, work) {
  const controller = new AbortController();
  let timer;
  try {
    return await Promise.race([work(controller.signal), new Promise((_, reject) => {
      timer = setTimeout(() => { controller.abort(); reject(new Error("timeout")); }, ms);
    })]);
  } finally { clearTimeout(timer); }
}

async function readAsset(path, build, signal) {
  const url = new URL(path, self.location.origin);
  if (!canCacheUrl(url) || !PRECACHE_URLS.includes(path)) throw new Error("unexpected asset");
  url.searchParams.set("cmk", build);
  const response = await fetch(url, { cache: "reload", credentials: "omit", redirect: "error", signal });
  if (response.status !== 200 || response.headers.get("X-Cmk-Build") !== build) throw new Error("asset mismatch");
  await response.clone().arrayBuffer();
  return response;
}

async function populate(signal) {
  const cache = await caches.open(CACHE_NAME);
  const assets = await Promise.all(PRECACHE_URLS.map(path => readAsset(path, BUILD_ID, signal)));
  await Promise.all(assets.map((response, i) => cache.put(PRECACHE_URLS[i], response)));
  await cache.put("/.cmk-ready", new Response(BUILD_ID));
  return { type: "PREWARM_DONE", ok: true, updated: assets.length, failed: [], version: CACHE_VERSION };
}
self.addEventListener("install", event => {
  event.waitUntil(limit(15000, populate).then(() => self.skipWaiting()));
});
self.addEventListener("activate", event => {
  event.waitUntil(limit(3000, async () => {
    await self.clients.claim();
    if ((await self.clients.matchAll({includeUncontrolled:true})).length) return;
    const keys = (await caches.keys()).filter(key => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME);
    await Promise.all(keys.slice(0,-1).map(key => caches.delete(key)));
  }).catch(() => {}));
});

async function serve(path, build) {
  const name = CACHE_PREFIX + "shell-" + build;
  try {
    const cached = await limit(1100, async () => {
      if (!await caches.match("/.cmk-ready", {cacheName:name})) return null;
      return caches.match(path, {cacheName:name});
    });
    if (cached && cached.headers.get("X-Cmk-Build") === build) return cached;
  } catch (_) { /* storage unavailable */ }
  try { return await limit(4000, signal => readAsset(path, build, signal)); }
  catch (_) {
    return new Response("<!doctype html><meta charset=utf-8><title>连接中断</title>无法加载完整版本，请联网后<a href=/>重新连接</a>",
      { status:503, headers:{"Content-Type":"text/html; charset=utf-8","Cache-Control":"no-store","X-Content-Type-Options":"nosniff"} });
  }
}
self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || request.headers.has("Range") || !canCacheUrl(url)) return;
  const path = url.pathname === "/" ? "/index.html" : url.pathname;
  if (!PRECACHE_URLS.includes(path)) return;
  const pinned = url.searchParams.get("cmk");
  event.respondWith(serve(path, path !== "/index.html" && /^[a-zA-Z0-9._-]{1,40}$/.test(pinned || "") ? pinned : BUILD_ID));
});
self.addEventListener("message", event => {
  if (event.data?.type !== "PREWARM") return;
  event.waitUntil(limit(15000, populate).catch(() => ({type:"PREWARM_DONE",ok:false}))
    .then(result => (event.ports[0] || event.source)?.postMessage(result)));
});
