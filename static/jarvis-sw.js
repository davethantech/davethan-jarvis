const CACHE = 'davethan-jarvis-shell-v3';
const STATIC = new Set(['/offline.html', '/style.css', '/personal.css', '/jarvis-192.png', '/jarvis-512.png']);

self.addEventListener('install', event => {
    event.waitUntil(caches.open(CACHE).then(cache => cache.addAll([...STATIC])));
});

self.addEventListener('activate', event => {
    event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(
        key => key.startsWith('davethan-jarvis-shell-') && key !== CACHE
    ).map(key => caches.delete(key)))).then(() => self.clients.claim()));
});

self.addEventListener('fetch', event => {
    const url = new URL(event.request.url);
    if (event.request.method !== 'GET' || url.origin !== self.location.origin || url.pathname.startsWith('/api/')) return;
    if (event.request.mode === 'navigate') {
        event.respondWith(fetch(event.request).catch(() => caches.open(CACHE).then(cache => cache.match('/offline.html'))));
    } else if (STATIC.has(url.pathname) && !url.search) {
        event.respondWith(fetch(event.request).catch(() => caches.open(CACHE).then(cache => cache.match(event.request))));
    }
});
