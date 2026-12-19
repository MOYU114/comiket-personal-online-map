/**
 * Comiket Planner — M17 iOS PWA Service Worker.
 *
 * Cache policy:
 *   - CACHE_VERSION carries the server's content hash of every static/data file
 *     (`__CMK_BUILD__`, replaced when /sw.js is served). Each deploy therefore ships
 *     new sw.js bytes, which installs a fresh, coherent precache and drops the old one.
 *   - Navigations and app shell (HTML/CSS/JS/manifest): Network-First with a short
 *     timeout, falling back to the cache only when offline/slow. Online loads always
 *     match the deployed API (P0 2026-12-19: stale-while-revalidate served old
 *     index/app.js against a new API and left a blank screen).
 *   - Immutable map assets (/maps/*.svg, /data/booth_cells_*.json,
 *     /data/nav_graph_*.json, icons): Cache-First.
 *   - /api/*: NEVER cached here. `/api/auth/*` and `/api/cloud/*` are strictly
 *     Network-Only (credentials / cross-user data); `/api/booths` raw responses
 *     are stored only in IndexedDB by the app after verifying the logged-in user.
 *   - Old `cmk-static-v*` caches are deleted on activate.
 */
const BUILD_ID = "__CMK_BUILD__";
const CACHE_VERSION = `2026-12-19-3-${BUILD_ID}`;
const NETWORK_TIMEOUT_MS = 4000;
const CACHE_PREFIX = "cmk-static-v";
const CACHE_NAME = `${CACHE_PREFIX}${CACHE_VERSION}`;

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

function isImmutableAsset(pathname) {
  return (
    pathname.startsWith("/maps/") ||
    pathname.startsWith("/data/") ||
    pathname === "/icon.svg" ||
    /^\/icon-(180|192|512)\.png$/.test(pathname)
  );
}

function offlineFallback() {
  return new Response("Offline cache miss", {
    status: 503,
    statusText: "Offline",
    headers: { "Content-Type": "text/plain; charset=utf-8" },
  });
}

async function cacheFirst(request) {
  const cache = await caches.open(CACHE_NAME);
  const cached = await cache.match(request);
  if (cached) return cached;
  try {
    const response = await fetch(request);
    if (response && response.ok && canCacheUrl(new URL(request.url))) {
      await cache.put(request, response.clone());
    }
    return response;
  } catch (_) {
    return offlineFallback();
  }
}

async function networkFirst(event, cacheKey) {
  const cache = await caches.open(CACHE_NAME);
  const networkPromise = fetch(event.request).then(async (response) => {
    if (response && response.ok && canCacheUrl(new URL(event.request.url))) {
      await cache.put(cacheKey, response.clone());
    }
    return response;
  });
  try {
    const response = await Promise.race([
      networkPromise,
      new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), NETWORK_TIMEOUT_MS)),
    ]);
    // A 404/500 from the live server is still the truth for this deploy; only fall
    // back to the cache when the network is unreachable or too slow.
    return response;
  } catch (_) {
    // Keep refreshing the cache in the background if the slow request finishes later.
    event.waitUntil(networkPromise.catch(() => null));
    const cached = await cache.match(cacheKey);
    if (cached) return cached;
    try {
      return await networkPromise;
    } catch (__) {
      return offlineFallback();
    }
  }
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE_NAME);
      // Bypass the HTTP cache so the precache is exactly this deploy's files.
      await cache.addAll(PRECACHE_URLS.map((url) => new Request(url, { cache: "reload", credentials: "same-origin" })));
      await self.skipWaiting();
    })()
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(
        keys
          .filter((key) => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME)
          .map((key) => caches.delete(key))
      );
      await self.clients.claim();
    })()
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  if (request.headers.get("Range")) return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (isNeverCachedPath(url.pathname)) {
    // Network-only: never read from or write to Cache Storage.
    if (url.pathname.startsWith("/api/") || url.pathname === "/sw.js") {
      event.respondWith(fetch(request));
    }
    return;
  }

  if (request.mode === "navigate" || url.pathname === "/" || url.pathname === "/index.html") {
    event.respondWith(networkFirst(event, "/index.html"));
    return;
  }
  if (isImmutableAsset(url.pathname)) {
    event.respondWith(cacheFirst(request));
    return;
  }
  event.respondWith(networkFirst(event, request));
});

async function prewarmCache(extraUrls) {
  const cache = await caches.open(CACHE_NAME);
  const requested = Array.isArray(extraUrls) ? extraUrls.filter((item) => typeof item === "string" && item.startsWith("/") && !item.startsWith("//")) : [];
  const urls = Array.from(new Set([...PRECACHE_URLS, ...requested])).filter((item) => {
    try {
      return canCacheUrl(new URL(item, self.location.origin));
    } catch (_) {
      return false;
    }
  });
  let updated = 0;
  const failed = [];
  await Promise.all(
    urls.map(async (item) => {
      try {
        const response = await fetch(new Request(item, { cache: "reload", credentials: "same-origin" }));
        if (!response || !response.ok) throw new Error(`HTTP ${response ? response.status : 0}`);
        await cache.put(item, response.clone());
        updated += 1;
      } catch (_) {
        failed.push(item);
      }
    })
  );
  return { type: "PREWARM_DONE", ok: failed.length === 0, updated, failed, version: CACHE_VERSION };
}

self.addEventListener("message", (event) => {
  const data = event.data || {};
  if (data.type === "SKIP_WAITING") {
    self.skipWaiting();
    return;
  }
  if (data.type === "PREWARM") {
    event.waitUntil(
      (async () => {
        const result = await prewarmCache(data.urls);
        if (event.ports && event.ports[0]) event.ports[0].postMessage(result);
        else if (event.source && typeof event.source.postMessage === "function") event.source.postMessage(result);
      })()
    );
  }
});
