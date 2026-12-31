// Notifications. The server decides whether one is due (server/notify.py); this shows it and opens the chat it is about.
import { api, home, dialog, toast, guard, h, icon, $, remote } from './util.js';
import { S, on, mine, keepSeen, forgetSeen, settled } from './store.js';
import * as L from './layout.js';
import { useAccount } from './chat.js';

export const local = ['127.0.0.1', 'localhost'].includes(location.hostname);
// The page is read fresh from the folder, but the server keeps the code it started with. Say so instead of failing oddly.
let old;
on('stale', () => {
  if (old?.isConnected) return; const can = 'stale' in S && S.stale === true;
  $('#toasts').append(old = h('div.toast.ask', icon('reload'), h('span', can ? 'Parachute was updated. Restart it to use the new version.' : 'Parachute was updated. Close it on your computer and open it again.'),
    can ? h('button.link', { onclick: guard(async () => { if ([...S.sessions.values()].some(s => s.status !== 'idle') && !await dialog({ title: 'Restart now?', text: 'Replies being written stop. The chats themselves are kept.', ok: 'Restart' })) return; await api('restart', {}); old.remove(); toast('Restarting'); }) }, 'Restart') : null, h('button.ib', { 'aria-label': 'Hide', onclick: () => old.remove() }, icon('x'))));
});
/** Loads the page again on another computer, or on this one ('') and one of its chats. */
export async function goTo(id, chat, keep = true) {
  await settled(); if (keep) keepSeen(); else forgetSeen(remote); if (chat) { sessionStorage.chat = chat; forgetSeen(''); }          // the chat may be newer than the look
  if (id) sessionStorage.device = id; else delete sessionStorage.device; location.reload();
}
export const goHome = chat => goTo('', chat);
export const openChat = guard(async sid => {
  const s = S.sessions.get(sid); if (!s) return remote && goHome(sid);
  if (!mine(s)) await useAccount(s.account);
  if (mine(s)) { document.body.classList.remove('side-open'); L.open({ kind: 'chat', key: sid, title: s.title }); }
});
on('notify', m => {
  // In front of the app a line in the corner is enough. Requests have their own there already (asks.js).
  if (document.hasFocus()) {
    if (m.kind === 'ask' && !m.home) return; if (m.kind === 'claude') native(m);
    const t = h('button.toast.ask.said', { onclick: () => { t.remove(); openChat(m.sid); } }, icon('chat'), h('span', h('b', m.title), ' ', m.body), h('b', 'Show')); $('#toasts').append(t); setTimeout(() => t.remove(), 9000); return;
  }
  native(m);
});
function native(m) {
  if (!local || !window.Notification || Notification.permission !== 'granted') return;          // a phone gets it by push
  const n = new Notification(m.title, { body: m.body, tag: m.sid, icon: '/icon-512.png' });
  n.onclick = () => { window.pywebview?.api?.front?.(); window.focus(); openChat(m.sid); n.close(); };
}
if (local) addEventListener('pywebviewready', () => { if (window.Notification?.permission === 'default') Notification.requestPermission(); });      // the window itself says yes (desktop.py)
navigator.serviceWorker?.addEventListener('message', e => { if (e.data?.chat) openChat(e.data.chat); });
export const openFromLink = () => {
  const c = sessionStorage.chat; if (c && !remote) { delete sessionStorage.chat; return openChat(c); }
  const m = location.hash.match(/^#chat=([0-9a-f-]{36})$/); if (m) { history.replaceState(null, '', '/'); openChat(m[1]); } };

// ---- on a phone ---------------------------------------------------------------
/** '' when this device can turn push on, otherwise what is missing. */
export const pushMissing = () => !isSecureContext ? 'Notifications on a phone need HTTPS: turn on HTTPS Certificates in the Tailscale admin console under DNS, then turn the site off and on under Devices on the computer.'
  : !('serviceWorker' in navigator) || !window.PushManager ? 'On an iPhone, add Parachute to the Home Screen first (Share, Add to Home Screen) and open it from there.' : '';
export const pushOn = async () => !pushMissing() && !!await (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription();
export async function setPush(on) {
  if (!on) { const s = await (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription(); await s?.unsubscribe(); await home('push', { sub: null }); return; }
  if (await Notification.requestPermission() !== 'granted') throw new Error('Notifications are blocked for Parachute in this device’s settings.');
  const { key } = await home('push'), reg = await navigator.serviceWorker.register('/sw.js'); await navigator.serviceWorker.ready;
  const s = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0)) });
  await home('push', { sub: s.toJSON() }); toast('This device will be told');
}
