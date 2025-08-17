self.addEventListener("install", e => {
  e.waitUntil(
    caches.open("docs-app-cache").then(cache => {
      return cache.addAll(["/", "/static/styles.css"]); // add your assets here
    })
  );
});

self.addEventListener("fetch", e => {
  e.respondWith(
    caches.match(e.request).then(response => {
      return response || fetch(e.request);
    })
  );
});
