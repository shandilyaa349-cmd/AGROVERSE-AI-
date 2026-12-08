const CACHE_NAME = "agroverse-shell-v2";
const OFFLINE_URL = "/offline";
const PRECACHE_ASSETS = [
  "/",
  "/offline",
  "/categories",
  "/products",
  "/suppliers",
  "/buyers",
  "/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon.svg"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(PRECACHE_ASSETS).catch(() => undefined);
    })
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key.startsWith("agroverse-shell-") && key !== CACHE_NAME)
          .map((key) => caches.delete(key))
      )
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  // Local development bundles change at stable URLs. Never serve an old
  // component bundle against newly rendered HTML, or cache Next RSC responses.
  if (url.hostname === "localhost" || url.hostname === "127.0.0.1" || request.headers.get("rsc")) return;
  // Never cache API calls, auth requests, or private downloads
  if (
    url.pathname.startsWith("/api/") ||
    url.port === "8000" ||
    request.headers.get("authorization")
  ) {
    return;
  }

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok && url.origin === self.location.origin) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(async () => {
          const cached = await caches.match(request);
          if (cached) return cached;
          const offlinePage = await caches.match(OFFLINE_URL);
          return (
            offlinePage ||
            new Response(
              "<!doctype html><html><body style='background:#0a0f1e;color:#f8fafc;font-family:sans-serif;padding:2rem'><h1>AGROVERSE AI — Offline</h1><p>Reconnect to browse live agricultural listings and RFQs.</p></body></html>",
              { headers: { "Content-Type": "text/html; charset=utf-8" } }
            )
          );
        })
    );
    return;
  }

  if (url.origin === self.location.origin && /\.(?:js|css|png|jpg|jpeg|webp|svg|woff2|ico|webmanifest)$/.test(url.pathname)) {
    event.respondWith(
      caches.match(request).then((cached) => {
        const networkFetch = fetch(request)
          .then((response) => {
            if (response.ok) {
              const copy = response.clone();
              caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
            }
            return response;
          })
          .catch(() => cached);
        return cached || networkFetch;
      })
    );
  }
});
