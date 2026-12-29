// Service worker: keeps the interface available offline (the shell; data comes from the engine) and shows
// web push notifications (approval cards, finished runs, reminders). tools/build_web.py fills VERSION and ASSETS.
const VERSION = 'dev';
const ASSETS = ['/', '/index.html'];
const CACHE = 'agent-hub-' + VERSION;

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(ASSETS)).then(() => self.skipWaiting()).catch(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k.startsWith('agent-hub-') && k !== CACHE)
    .map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/') || url.pathname.startsWith('/preview/')) return;
  // 0.25: the libraries (the CAD kernel is 23 MB) do not change within a version: kept, not downloaded again
  if (url.pathname.startsWith('/vendor/') && VERSION !== 'dev') {
    event.respondWith(caches.open(CACHE).then((c) => c.match(event.request).then((hit) => hit || fetch(event.request).then((resp) => {
      if (resp.ok) c.put(event.request, resp.clone());
      return resp;
    }))));
    return;
  }
  // 0.31.8: a network that does not answer at all (a train's hotspot without internet, Tailscale up but cut off)
  // made the page wait for ever: after a few seconds the kept copy opens; the network's answer still refreshes it
  const network = fetch(event.request).then((resp) => {
    if (resp.ok && VERSION !== 'dev') {
      const copy = resp.clone();
      caches.open(CACHE).then((c) => c.put(event.request, copy));
    }
    return resp;
  });
  const kept = () => caches.match(event.request).then((hit) => hit || (event.request.mode === 'navigate' ? caches.match('/index.html') : undefined));
  const late = new Promise((resolve) => setTimeout(() => kept().then((hit) => { if (hit) resolve(hit); }), event.request.mode === 'navigate' ? 3500 : 5000));
  event.respondWith(Promise.race([network, late]).catch(() => kept().then((hit) => hit || caches.match('/index.html'))));
});

self.addEventListener('push', (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch { data = { title: 'Mona', body: event.data ? event.data.text() : '' }; }
  const chat = data.data && data.data.chat;
  const meeting = data.kind === 'meeting';
  const join = meeting && data.data && data.data.join;
  event.waitUntil(self.registration.showNotification(data.title || 'Mona', {
    body: data.body || '', tag: (data.kind || 'hub') + (chat ? ':' + chat : '') + (meeting ? ':' + (data.data.event || '') : ''),
    renotify: data.kind === 'approval' || meeting, requireInteraction: meeting,
    icon: '/img/icon-192.png', badge: '/img/icon-192.png',
    actions: join ? [{ action: 'join', title: 'Join' }, { action: 'open', title: 'Open event' }] : [],
    data: { open: chat ? '#/chat/' + chat : (data.kind === 'reminder' || meeting) ? '#/calendar' : '#/', join: join || '' },
  }));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const info = event.notification.data || {};
  // A meeting: "Join" (or a tap, where the system shows no action buttons, as on iPhone) opens the meeting link.
  if (info.join && event.action !== 'open') {
    event.waitUntil(self.clients.openWindow(info.join));
    return;
  }
  const target = info.open || '#/';
  event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((wins) => {
    for (const w of wins) { w.postMessage({ open: target }); return w.focus(); }
    return self.clients.openWindow('/' + target);
  }));
});
