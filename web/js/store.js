// App state and the live connection. Modules subscribe with on(channel, fn).
import { api, home, toast, remote, via, touch, every } from './util.js';

export const S = { settings: {}, sessions: new Map(), themes: [], projects: [], catalog: { models: [], commands: [] }, limits: {}, today: null, terms: [], peers: [], device: '', home: '', online: false };
const subs = {};
export const on = (ch, fn) => { (subs[ch] ||= new Set()).add(fn); return () => subs[ch].delete(fn); };
export const emit = (ch, m) => subs[ch]?.forEach(f => f(m));

/** The chats the sidebar lists, whichever account answers in them. */
export const myChats = () => [...S.sessions.values()].filter(s => !s.run);      // the agents of a run are shown there

let ws, tries = 0, queue = [], want = [], told = '', heard = 0, timer;
const sent = new Map();                                 // messages the server has not confirmed: they show as sending, and go again on a new link
let win = null;                                         // what the window last said of itself: {on, idle}, see `viewed` in desktop.py
/** Whether the page can be seen, in front or beside another program. A browser says so itself (`hidden`), the window has to be asked. */
export const looking = () => !document.hidden && (touch.matches || !window.pywebview || (win ? win.on : document.hasFocus()));
/** The same, asked anew. An answer that never comes is not waited for. */
export async function look() { win = await Promise.race([window.pywebview?.api?.viewed?.(), new Promise(r => setTimeout(r, 1000))]).catch(() => null) || null; return looking(); }
/** Whether the server (with `home`, the one on this computer while another is on screen) was told that this page is being looked at. */
export const toldLooking = home => home ? !!toldHome : told.endsWith('true');
let homeWs, toldHome;
// A window left in front on an empty chair must not keep the phone silent: after two minutes without a hand on it, nobody is looking.
let moved = Date.now(), resting = false;
const stir = () => { moved = Date.now(); if (resting) { resting = false; tell(); } };
for (const e of ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchmove']) addEventListener(e, stir, { passive: true, capture: true });
for (const e of ['focus', 'blur']) addEventListener(e, () => { if (e === 'focus') stir(); setTimeout(() => look().then(tell), 200); });
addEventListener('visibilitychange', () => document.hidden || stir());
every(15000, async () => { await look(); resting = (win ? win.idle * 1000 : Date.now() - moved) > 120000; tell(); });
/** Tells the server which chats are on screen. Only those stream word by word, and none while the page is hidden. */
export function watch(sids) { want = sids; tell(); }
function tell() {
  const focus = looking() && !resting; if (homeWs?.readyState === 1 && focus !== toldHome) { toldHome = focus; homeWs.send(JSON.stringify({ do: 'watch', sids: [], focus })); }
  if (S.stale !== false) return; const s = document.hidden ? [] : want, k = s.join() + focus; if (ws?.readyState !== 1 || k === told) return; told = k; ws.send(JSON.stringify({ do: 'watch', sids: s, focus }));
}
export const unsent = sid => [...sent.values()].filter(x => x.late && x.o.sid === sid).map(x => x.o);
export function wsSend(o) {
  const open = ws?.readyState === 1;
  if (o.do === 'send' && (!open || S.stale === false)) {
    o.cid = Math.random().toString(36).slice(2) + Date.now().toString(36); const x = { o, late: !open }; sent.set(o.cid, x);
    if (!open) return emit('rows');
    ws.send(JSON.stringify(o)); check(); setTimeout(() => { if (sent.has(o.cid)) { x.late = true; emit('rows'); } }, 700);
  } else if (open) ws.send(JSON.stringify(o));
  else { queue.push(o); toast('Reconnecting. This will send when the link is back.'); }
}

/** Whether a file has changes that were not saved: layout.js knows. */
let unsaved = () => false; export const askUnsaved = f => { unsaved = f; };
export async function load() {
  const peers = remote && home('peers'); if (peers) peers.catch(() => {}); const b = await api('boot'); if (S.stale && b.stale === false) { location.reload(); return; }
  // A phone that slept through an update still runs the old page. Typed words are kept as drafts; what a reload would lose is waited for.
  if (!remote && S.page && b.page && b.page !== S.page) { if (!sent.size && !queue.length && !document.querySelector('.thumb, .refs .ref, dialog[open], .askcard') && !unsaved()) { location.reload(); return; } b.page = S.page; }
  if (remote) { b.peers = await peers; b.vscode = false; }
  take(b);
}
function take(b) {
  Object.assign(S, b, { sessions: new Map(b.sessions.map(s => [s.id, s])) });
  emit('settings', {}); emit('rows'); emit('themes', {});
  emit('catalog', {}); emit('terms', {});
}

// Changing computers loads the page again (`remote` in util.js). Each one's last look waits in this tab and is drawn at once;
// then the page asks for what is true now. A look is used once, so a plain reload never starts from one.
const seen = id => 'seen-' + id;
let looks = {};
const store = (id, b) => { try { sessionStorage[seen(id)] = JSON.stringify(b); return true; } catch { delete sessionStorage[seen(id)]; return false; } };
export const seenOf = id => seen(id) in sessionStorage;
export const forgetSeen = id => { delete sessionStorage[seen(id)]; };
/** Keeps what is on screen for the next time this computer is shown. Open chats add their messages. */
export function keepSeen() {
  const { online, device, page, ...b } = S, chats = {}; b.sessions = [...S.sessions.values()]; emit('leave', chats);
  store(remote, { ...b, chats }) || store(remote, b);                    // very long chats do not fit: then without messages
}
/** Asks another computer for its first screen before going there, while this one stays in view. */
export async function fetchSeen(id) {
  const r = await fetch(`/api/peers/${id}/to/api/boot`, { signal: AbortSignal.timeout(8000) }); if (!r.ok) return r.status;
  const { page, ...b } = await r.json(); return store(id, { ...b, peers: S.peers, vscode: false }) && r.status;
}
/** Draws the look kept for this computer. False when there is none. */
export function useSeen() {
  let b; try { b = JSON.parse(sessionStorage[seen(remote)] || ''); } catch { return false; } finally { forgetSeen(remote); }
  looks = b.chats || {}; delete b.chats; S.online = true; take(b); setTimeout(() => { looks = {}; }, 5000); return true;
}
/** The messages kept for a chat, once. */
export const seenChat = sid => { const d = looks[sid]; delete looks[sid]; return d; };
/** Waits for messages on their way to the server, so that leaving the page loses none. */
export async function settled(ms = 2000) { for (const end = Date.now() + ms; sent.size + queue.length && Date.now() < end;) await new Promise(r => setTimeout(r, 30)); }

/** The other computers this account can look at. */
export const loadPeers = async () => { const b = await home('peers').catch(() => []); S.peers = b; emit('peers'); };

/** Asks for a sign of life. A phone's link can die in its sleep and still call itself open; then a new one is made. */
function check() {
  if (document.hidden || !ws) return; const me = ws, at = performance.now(); let size = 0; for (const x of sent.values()) size += JSON.stringify(x.o).length;
  if (ws.readyState > 1) { tries ||= 1; return connect(); }
  if (ws.readyState === 1) ws.send('{"do":"ping"}');
  setTimeout(() => { if (ws === me && heard < at && !document.hidden) { tries ||= 1; S.online = false; emit('online'); connect(); } }, 3000 + size / 30);      // pictures take a while on a slow link
}
export function connect() {
  clearTimeout(timer); if (ws) { ws.onopen = ws.onclose = ws.onmessage = null; ws.close(); }
  ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + via + '/ws');
  ws.onopen = async () => {
    const again = tries > 0; tries = 0; S.online = true; told = ''; tell(); emit('online');
    for (const m of [...[...sent.values()].map(x => x.o), ...queue.splice(0)]) ws.send(JSON.stringify(m));
    if (S.stale !== false) sent.clear();                 // an older server confirms nothing
    if (again) { const busy = [...S.sessions.values()].filter(s => s.status !== 'idle').map(s => s.id); await load().catch(() => {}); emit('resync'); emit('ended', busy.filter(id => S.sessions.get(id)?.status === 'idle')); }
  };
  ws.onclose = () => { S.online = false; emit('online'); if (remote) emit('lost'); timer = setTimeout(connect, Math.min(8000, 400 * 2 ** tries++)); };
  ws.onmessage = e => {
    heard = performance.now(); const m = JSON.parse(e.data); if (m.ch === 'pong') return;
    if (m.ch === 'got') { const x = sent.get(m.cid); sent.delete(m.cid); if (x?.late) emit('rows'); return; }
    if (m.ch === 'row') { if (m.row.archived) S.sessions.delete(m.row.id); else S.sessions.set(m.row.id, m.row); emit('rows'); }
    else if (m.ch === 'gone') { S.sessions.delete(m.sid); emit('rows'); }
    else if (m.ch === 'status') { const s = S.sessions.get(m.sid); if (s) { s.status = m.status; s.live = m.output; } }
    else if (m.ch === 'context') { const s = S.sessions.get(m.sid); if (s) { const { ch, sid, ...now } = m; Object.assign(s, now, 'called' in m ? { summary_at: 0 } : {}); } }
    else if (m.ch === 'settings') S.settings = m.settings;
    else if (m.ch === 'projects') S.projects = m.projects;
    else if (m.ch === 'themes') S.themes = m.themes;
    else if (m.ch === 'catalog') S.catalog = m.catalog;
    else if (m.ch === 'providers') { const n = o => Object.values(o || {}).filter(p => p.ready).length, more = n(m.providers) > n(S.providers); S.providers = m.providers; emit('catalog', {}); if (more) loadLimits().catch(() => {}); }
    else if (m.ch === 'terms') S.terms = m.terms;
    else if (m.ch === 'limits') S.limits = { ...S.limits, ...tidy(m.accounts) };
    else if (m.ch === 'error') S.stale !== false && /^'\w+'$/.test(m.text) || toast(m.text, true);
    emit(m.ch, m);
  };
}
/** While the page works on another computer, news of the chats here still has to reach the user. */
export function listenHome(n = 0) {
  const w = homeWs = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws');
  w.onopen = () => { n = 0; toldHome = undefined; tell(); }; w.onclose = () => setTimeout(listenHome, Math.min(30000, 1000 * 2 ** n), n + 1);
  w.onmessage = e => { if (e.data.startsWith('{"ch": "notify"')) emit('notify', { ...JSON.parse(e.data), home: true }); };
}
// iOS drops the socket in the background, often without saying so: test it as soon as the app is looked at again.
addEventListener('visibilitychange', () => { tell(); check(); }); addEventListener('online', check); addEventListener('pageshow', e => { if (e.persisted) check(); });

/** Sort plan limits from shortest interval to longest; unscoped limits before model-scoped ones of the same window. */
const spanOf = name => {
  const s = name.split(', ')[0].toLowerCase(), m = s.match(/^(\d+)[-\s]*(min|minute|hour|h|day|d|week|w|month)/);
  if (m) return +m[1] * ({ min: 1, minute: 1, hour: 60, h: 60, day: 1440, d: 1440, week: 10080, w: 10080, month: 43200 }[m[2]]);
  return s === 'hourly' ? 60 : s === 'daily' ? 1440 : s === 'weekly' ? 10080 : s === 'monthly' ? 43200 : Infinity;
};
const sortLimits = list => list ? [...list].sort((a, b) => { const sa = spanOf(a.name), sb = spanOf(b.name); return sa !== sb ? sa - sb : a.name.includes(', ') - b.name.includes(', '); }) : list;
/** A window that has ended starts again from nothing, also before the next reading says so. */
const lapse = all => { let n = 0; for (const x of Object.values(all || {})) for (const l of x?.limits || []) if (l.resets && l.resets * 1000 <= Date.now()) { l.used = 0; l.resets = null; n++; } return n; };
const tidy = all => { lapse(all); for (const x of Object.values(all || {})) if (x?.limits) x.limits = sortLimits(x.limits); return all; };
/** What an account has used today in Parachute. */
export const todayOf = id => S.today && (S.today[id] || { output: 0, cost: 0 });
let readAt = 0;
/** Plan limits and today's totals for every account. Reading them spends no tokens. The answer is what the server knows; what it
    reads meanwhile follows as `limits` messages. With `fresh` it waits for every plan. */
export async function loadLimits(fresh) {
  readAt = Date.now(); const r = await api('limits' + (fresh ? '?fresh=1' : ''));
  S.limits = tidy(r.accounts); S.today = r.today; emit('limits');
}

every(15000, () => {
  const ended = lapse(S.limits), rest = Date.now() - readAt; if (ended) emit('limits');
  if (readAt && (ended || rest > ([...S.sessions.values()].some(s => s.status !== 'idle') ? 30000 : 120000))) loadLimits().catch(() => {});
});

export const saveSetting = (k, v) => { S.settings[k] = v; return api('settings', { [k]: v }, 'PATCH'); };
