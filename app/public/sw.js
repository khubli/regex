// Pages: network first, falling back to the last copy read. Static files: from the cache, refreshed behind.
const CACHE = "regex-v2";
const STATIC = ["/styles.css", "/app.js", "/icon.svg", "/manifest.webmanifest", "/fonts/inter.woff2", "/fonts/jetbrains-mono.woff2"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(STATIC)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (STATIC.includes(url.pathname)) {
    const fresh = fetch(e.request).then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
      return res;
    });
    e.respondWith(caches.match(e.request).then((hit) => hit || fresh));
    return;
  }
  e.respondWith(fetch(e.request).then((res) => {
    if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
    return res;
  }).catch(() => caches.match(e.request).then((hit) => hit || new Response("You are offline, and this page has not been read before.",
    { status: 503, headers: { "content-type": "text/plain" } }))));
});
