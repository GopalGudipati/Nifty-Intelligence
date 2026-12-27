/* Offline support and web push. Registered in production builds only. */
const ASSETS = "stock-tracker-ui-assets-v1";
const DATA = "stock-tracker-ui-data"; // cleared by the app whenever the session changes
const PRIVATE = /^\/api\/(?:v1\/)?(auth|account|backups|broker-credentials|broker-quote|brokers|stream|push|export)(\/|$)/;

self.addEventListener("install", (e) => {
  e.waitUntil((async () => {
    const files = await (await fetch("/offline-assets.json", { cache: "no-store" })).json();
    await (await caches.open(ASSETS)).addAll(["/", "/icon.svg", "/theme.js", ...files]);
    await self.skipWaiting();
  })());
});
self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("stock-tracker-") && k !== ASSETS && k !== DATA).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

async function networkFirst(request, cacheName, key = request) {
  const cache = await caches.open(cacheName);
  try {
    const res = await fetch(request);
    if (res.ok) await cache.put(key, res.clone());
    return res;
  } catch (err) {
    const hit = await cache.match(key, { ignoreVary: true });
    if (hit) return hit;
    throw err;
  }
}

self.addEventListener("fetch", (e) => {
  const { request } = e;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.startsWith("/api/")) {
    if (!PRIVATE.test(url.pathname) && !url.search.includes("format=csv") && !url.pathname.endsWith(".csv")) e.respondWith(networkFirst(request, DATA));
  } else if (url.pathname.startsWith("/assets/")) {
    // Built files have content hashes, so a cached copy is never out of date.
    e.respondWith(caches.match(request, { ignoreVary: true }).then((hit) => hit || networkFirst(request, ASSETS)));
  } else if (request.mode === "navigate" && !/^\/(oauth|share)\//.test(url.pathname)) {
    e.respondWith(networkFirst(request, ASSETS, "/"));
  }
});

self.addEventListener("push", (e) => {
  let data = {};
  try { data = e.data ? e.data.json() : {}; } catch { data = { body: e.data && e.data.text() }; }
  e.waitUntil(self.registration.showNotification(data.title || "Stock Tracker", { body: data.body || "", icon: "/icon.svg", data: { link: data.link || data.url || "/notifications" } }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(self.clients.openWindow(e.notification.data.link));
});
