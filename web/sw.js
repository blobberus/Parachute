// Runs on a phone even while the app is closed: shows a notification, and opens its chat when tapped.
addEventListener('install', () => skipWaiting());
addEventListener('activate', e => e.waitUntil(clients.claim()));
addEventListener('push', e => {
  const m = e.data?.json() || { title: 'Parachute', body: 'Something needs you.' };
  e.waitUntil(registration.showNotification(m.title, { body: m.body, tag: m.sid, renotify: !!m.sid, icon: '/icon-512.png', badge: '/icon-180.png', data: { sid: m.sid } }));
});
addEventListener('notificationclick', e => {
  e.notification.close(); const { sid } = e.notification.data || {};
  e.waitUntil(clients.matchAll({ type: 'window' }).then(async all => { const c = all[0]; if (!c) return clients.openWindow('/#chat=' + sid); await c.focus(); c.postMessage({ chat: sid }); }));
});
