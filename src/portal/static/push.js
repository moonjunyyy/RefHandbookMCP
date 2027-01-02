// The site's notifications in this browser (portal/notices.py, docs/notices.md): what comes while no page is open is shown, and
// opens what it is about. This is the whole of the service worker. It keeps nothing and answers no page: it is registered for its
// own folder alone, so the pages are fetched as they were.
//
// A browser that knows Declarative Web Push shows the same message by itself; the shape is that one's.

self.addEventListener('install', () => self.skipWaiting());

self.addEventListener('push', (ev) => {
  let n = {};
  try { n = ev.data.json().notification; } catch { /* not ours: something is shown all the same, or the browser takes the permission back */ }
  const { title, navigate, ...more } = n ?? {};
  ev.waitUntil(self.registration.showNotification(title || self.location.hostname, { ...more, data: { ...more.data, navigate } }));
});

self.addEventListener('notificationclick', (ev) => {
  ev.notification.close();
  const to = new URL(ev.notification.data?.navigate || '/', self.location.origin);
  if (to.origin !== self.location.origin) return;
  ev.waitUntil((async () => {
    const open = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const there = open.find((w) => w.url === to.href);
    return there ? there.focus() : self.clients.openWindow(to.href);
  })());
});
