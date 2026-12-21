const CACHE_NAME = "agroverse-shell-v8";
const MAX_STATIC_ENTRIES = 160;
const OFFLINE_URL = "/offline-shell.html";
const PRECACHE_ASSETS = [
  OFFLINE_URL,
  "/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-maskable.png",
  "/icons/icon.svg"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(PRECACHE_ASSETS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("message", (event) => {
  if (event.data?.type === "SKIP_WAITING") self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key.startsWith("agroverse-shell-") && key !== CACHE_NAME)
          .map((key) => caches.delete(key))
      )
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (request.headers.get("rsc")) return;
  // Never cache API calls, auth requests, or private downloads
  if (
    url.pathname.startsWith("/api/") ||
    url.port === "8000" ||
    request.headers.get("authorization")
  ) {
    return;
  }

  if (request.mode === "navigate") {
    // Let the browser navigate normally while online. In particular, local
    // preview proxies may support top-level navigation but reject worker fetches.
    if (self.navigator.onLine) return;
    event.respondWith(
      (async () => {
          const offlinePage = await caches.match(OFFLINE_URL);
          return (
            offlinePage ||
            new Response(
              "<!doctype html><html lang='en'><body style='background:#f7f6f1;color:#20291f;font-family:system-ui;padding:2rem'><h1>AGROVERSE AI is offline</h1><p>Reconnect to access live listings and your workspace.</p><a href='/'>Try again</a></body></html>",
              { headers: { "Content-Type": "text/html; charset=utf-8" } }
            )
          );
        })()
    );
    return;
  }

  if (!url.search && url.origin === self.location.origin &&
      (url.pathname.startsWith("/_next/static/") || url.pathname.startsWith("/icons/") ||
       /^\/thumbs\/commodity-[\w-]+\.webp$/.test(url.pathname) ||
       /^\/(?:commodity-|agroverse-)[\w.-]+\.(?:webp|png)$/.test(url.pathname))) {
    // These files are public build assets. Bump the cache version when changing
    // stable image filenames. Never cache API responses or authenticated content.
    event.respondWith((async () => {
      let cache;
      try { cache = await caches.open(CACHE_NAME); } catch { return fetch(request); }
      const cached = await cache.match(request).catch(() => undefined);
      if (cached) return cached;
      const response = await fetch(request);
      if (response.ok && response.type === "basic") {
        try {
          await cache.put(request, response.clone());
          const keys = await cache.keys();
          if (keys.length > MAX_STATIC_ENTRIES) {
            const removable = keys.find((key) => !PRECACHE_ASSETS.includes(new URL(key.url).pathname));
            if (removable) await cache.delete(removable);
          }
        } catch {
          // Storage pressure must not prevent the network response.
        }
      }
      return response;
    })());
  }
});
