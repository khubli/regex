// Pages, the stylesheet and the scripts: network first, falling back to the last copy read, so a deploy's new
// pages never meet the previous deploy's styles. Fonts and the icon, which do not change: from the cache.
const CACHE = "regex-v7";
const STATIC = ["/styles.css", "/app.js", "/theme.js", "/icon.svg", "/manifest.webmanifest", "/fonts/funnel-display.woff2", "/fonts/funnel-sans.woff2", "/fonts/dm-mono-400.woff2", "/fonts/dm-mono-500.woff2"];
const FIXED = ["/icon.svg", "/fonts/funnel-display.woff2", "/fonts/funnel-sans.woff2", "/fonts/dm-mono-400.woff2", "/fonts/dm-mono-500.woff2"];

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
  if (FIXED.includes(url.pathname)) {
    e.respondWith(caches.match(e.request).then((hit) => hit || fetch(e.request).then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
      return res;
    })));
    return;
  }
  e.respondWith(fetch(e.request).then((res) => {
    if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); }
    return res;
  }).catch(() => caches.match(e.request).then((hit) => hit || new Response("You are offline, and this page has not been read before.",
    { status: 503, headers: { "content-type": "text/plain" } }))));
});
