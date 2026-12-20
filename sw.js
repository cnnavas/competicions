// Service worker: guarda la "carcassa" de l'app al mòbil perquè s'obri a l'instant,
// fins i tot sense cobertura. Les dades (dades/*.json) sempre es demanen a la xarxa.
const CACHE = 'cnn-comp-v21';
const SHELL = ['./', 'index.html', 'manifest.json', 'icones/logo-cap.png', 'icones/icon-192.png', 'icones/esp.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)));
  self.skipWaiting();
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (url.pathname.includes('/dades/')) return;
            // dades: sempre de la xarxa (la pàgina ja en guarda còpia)
  if (/\.(mp4|mp3)$/.test(url.pathname)) return;               // el vídeo va directe (el mòbil el demana a trossos)
  // carcassa: respon amb la còpia guardada i, mentrestant, la renova per a la propera vegada
  e.respondWith(caches.open(CACHE).then(async c => {
    const hit = await c.match(e.request);
    const net = fetch(e.request).then(r => { if (r.ok) c.put(e.request, r.clone()); return r; }).catch(() => hit);
    return hit || net;
  }));
});
