// Notifications. The server decides whether one is due (server/notify.py); this shows it and opens the chat it is about.
import { api, home, dialog, toast, guard, h, icon, $, remote, touch } from './util.js';
import { S, on, mine, keepSeen, forgetSeen, settled, look, toldLooking } from './store.js';
import * as L from './layout.js';
import { useAccount } from './chat.js';
import { inSight } from './asks.js';

export const local = ['127.0.0.1', 'localhost'].includes(location.hostname);
// The page is read fresh from the folder, but the server keeps the code it started with. Say so instead of failing oddly.
let old;
export async function restart() {
  if ([...S.sessions.values()].some(s => s.status !== 'idle') && !await dialog({ title: 'Restart now?', text: 'Replies being written stop. The chats themselves are kept.', ok: 'Restart' })) return;
  await api('restart', {}); old?.remove(); toast('Restarting');
}
on('stale', () => {
  if (old?.isConnected) return; const can = 'stale' in S && S.stale === true;
  $('#toasts').append(old = h('div.toast.ask', icon('reload'), h('span', can ? 'Parachute was updated. Restart it to use the new version.' : 'Parachute was updated. Close it on your computer and open it again.'),
    can ? h('button.link', { onclick: guard(restart) }, 'Restart') : null, h('button.ib', { 'aria-label': 'Hide', onclick: () => old.remove() }, icon('x'))));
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
const late = new Map();            // chat id -> news that came while this phone showed something else
on('notify', async m => {
  if (await look()) return say(m);
  if (touch.matches) late.set(m.sid, m);
  if (!m.seen || toldLooking(m.home)) native(m);             // `seen`: some Parachute is being looked at. When that was this one, it is so no longer
});
addEventListener('visibilitychange', () => { if (document.hidden) return; const l = [...late.values()]; late.clear(); l.slice(-3).forEach(say); });
// A phone's link sleeps with it. What ended meanwhile is known once it is back.
on('ended', ids => { if (touch.matches) for (const id of ids.slice(-3)) say({ kind: 'done', sid: id, title: S.sessions.get(id).title, body: 'ended while you were away.' }); });
/** In front of the app a line is enough. Requests for permission have their own there already (asks.js). A run that waits has not:
    its chat is idle. A chat on screen speaks for itself. */
function say(m) {
  if (!m.home && (inSight(m.sid) && m.kind !== 'claude' || m.kind === 'ask' && S.sessions.get(m.sid)?.status === 'waiting')) return;
  const t = h('button.toast.ask.said', { onclick: () => { t.remove(); openChat(m.sid); } }, icon('chat'), h('span', h('b', m.title), ' ', m.body), h('b', 'Show')); $('#toasts').append(t); setTimeout(() => t.remove(), 9000);
}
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
export const pushMissing = () => !isSecureContext ? 'Notifications on a phone need HTTPS: turn on HTTPS Certificates in the Tailscale admin console under DNS. Then, on the computer, open Settings, Devices, press “Connect a phone or iPad” and scan the new code: its address starts with https.'
  : !('serviceWorker' in navigator) || !window.PushManager ? 'On an iPhone, add Parachute to the Home Screen first (Share, Add to Home Screen) and open it from there.' : '';
export const pushOn = async () => !pushMissing() && !!await (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription();
export async function setPush(on) {
  if (!on) { const s = await (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription(); await s?.unsubscribe(); await home('push', { sub: null }); return; }
  if (await Notification.requestPermission() !== 'granted') throw new Error('Notifications are blocked for Parachute in this device’s settings.');
  const { key } = await home('push'), reg = await navigator.serviceWorker.register('/sw.js'); await navigator.serviceWorker.ready;
  const s = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0)) });
  await home('push', { sub: s.toJSON() }); toast('This device will be told');
}
/** Tells a phone once that it can be told things: the switch is under Devices, where nobody looks for it. Asks again when what was missing is there. */
export async function offerPush(devices) {
  if (local || !touch.matches) return; const why = pushMissing(), key = why ? 'missing' : 'ready';
  if (localStorage.pushAsked === key || (!why && (Notification.permission === 'denied' || await pushOn()))) return;
  const shut = () => { localStorage.pushAsked = key; t.remove(); };
  const t = h('div.toast.ask', icon('phone'), h('span', why ? 'This phone cannot be told yet when Claude asks or finishes while Parachute is closed.' : 'Get a notification when Claude asks something or finishes, even while Parachute is closed?'),
    h('button.link', { onclick: guard(async () => { shut(); why ? devices() : await setPush(true); }) }, why ? 'See why' : 'Turn on'), h('button.ib', { 'aria-label': 'Not now', onclick: shut }, icon('x')));
  $('#toasts').append(t);
}
