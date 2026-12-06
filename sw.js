const CACHE = "nearby-shell-v72";
const SHELL = ["./", "./terms.html", "./style.css?v=64", "./app.js?v=63", "./nearby-hero-discover.webp", "./nearby-hero-gifts.webp", "./nearby-hero-dreams.webp", "./nearby-hero-profile.webp", "./manifest.json", "./icon-192.png?v=3", "./icon-512.png?v=3", "./fredoka.ttf"];
self.addEventListener("install", event => event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(SHELL))));
self.addEventListener("activate", event => event.waitUntil(
  caches.keys().then(keys => Promise.all(keys.filter(key => key.startsWith("nearby-shell-") && key !== CACHE).map(key => caches.delete(key))))
));
self.addEventListener("fetch", event => {
  if (event.request.method !== "GET" || !SHELL.some(path => new URL(path, self.registration.scope).href === event.request.url)) return;
  event.respondWith(fetch(event.request).catch(() => caches.match(event.request)));
});
