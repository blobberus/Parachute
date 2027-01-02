// Starts the app and draws the status line.
import { $, h, api, icon, ib, menu, num, usd, base, folderOf, toast, guard, mobile, tablet, iPad, q, put, logo, remote } from './util.js';
import { S, on, emit, mine, myChats, load, useSeen, forgetSeen, connect, watch, loadPeers, loadLimits } from './store.js';
import * as L from './layout.js';
import { refresh } from './theme.js';
import { currentSession, contextView, useAccount, nextAccount, compact, compacting, COMPACT } from './chat.js';
import './viewer.js';
import './term.js';
import './voice.js';
import './remote.js';
import './web.js';
import './links.js';
import './asks.js';
import { accounts, isClaude, laneOf, laneName, left, loginItems, who } from './providers.js';
import { measure, measuring } from './touch.js';
import { openFromLink, offerPush } from './notify.js';
import './clean.js';
import './keys.js';
import { far, deviceSwitch, deviceMenu, useDevice, deviceName, arrive, refused } from './devices.js';
import { openAgents } from './agents.js';
import './runs.js';
import { openProjects } from './projects.js';
import { openGit } from './git.js';
import { openPage, signIn } from './panels.js';
import { mount, newChat, plainChat, newMenu, folder, chooseFolder, setFolder, past, closeSide, toggleSide } from './explorer.js';
import { palette, leader } from './palette.js';

// ---- the canopy: ten panels that empty as the context fills -------------------
function canopy(used) {
  const N = 10, ns = 'http://www.w3.org/2000/svg', s = document.createElementNS(ns, 'svg'), left = Math.round(N * (1 - used)); s.setAttribute('viewBox', '0 0 40 16'); s.setAttribute('class', 'canopy' + (used > .8 ? ' low' : '')); s.setAttribute('aria-hidden', 'true');
  const pt = (k, r) => { const a = Math.PI * (1 - k / N); return `${(20 + 19 * r * Math.cos(a)).toFixed(2)} ${(15 - 14 * r * Math.sin(a)).toFixed(2)}`; };
  for (let i = 0; i < N; i++) { const p = document.createElementNS(ns, 'path'); p.setAttribute('d', `M${pt(i + .12, 1)}L${pt(i + .88, 1)}L${pt(i + .88, .42)}L${pt(i + .12, .42)}z`); if (i < left) p.setAttribute('class', 'full'); s.append(p); }
  return s;
}
// ---- one click shows the other account, with its own chats and tabs; three or more open a list ----
function accountMenu(at) {
  menu(at, [{ head: 'Switch account' }, ...accounts().map(a => ({ label: a.name, hint: left(a.id), on: a.id === S.settings.account, run: () => useAccount(a.id) })), null, { label: 'Add an account', run: () => emit('addaccount') }, { label: 'Manage accounts', run: () => openPage('settings', 'accounts') }]);
}
function accountSwitch() {
  const s = currentSession();
  if (s && !isClaude(s) && s.provider !== 'local') {                                      // the chat is with another provider: its account, and Ctrl+S goes through those
    const more = e => menu(e.currentTarget, [{ head: `${who(s)} account for this chat` }, ...loginItems(s), null, { label: 'Manage accounts', run: () => openPage('settings', 'accounts') }]), name = laneName(laneOf(s));
    return h('button.acct', { title: `This chat is with ${name}. Click for its other accounts, or press Ctrl+S for the next one.`, 'aria-label': `Account: ${name}. Switch`, 'aria-haspopup': 'menu', onclick: more, oncontextmenu: e => { e.preventDefault(); more(e); } }, icon('swap'), h('span', name));
  }
  const all = accounts(), now = all.find(a => a.id === S.settings.account) || all[0], other = all.length === 2 && all.find(a => a !== now);
  return h('button.acct', { title: other ? `On ${now.name}. Click for ${other.name}, with its own chats and tabs (Ctrl+S). Right-click for more.` : `On ${now.name}. Click to switch or add an account, or press Ctrl+S for the next one.`, 'aria-label': `Account: ${now.name}. Switch`, 'aria-haspopup': other ? null : 'menu',
    onclick: e => other ? nextAccount() : accountMenu(e.currentTarget), oncontextmenu: e => { e.preventDefault(); accountMenu(e.currentTarget); } }, icon('swap'), h('span', now.name));
}
let branch = {}, q0 = 0;
async function getBranch() { const f = folder; if (!f) return; const g = await api('git/status?' + q({ cwd: f })).catch(() => ({})); if (f === folder) { branch = g; drawStatus(); } }
function drawStatus() { cancelAnimationFrame(q0); q0 = requestAnimationFrame(() => {
  const s = currentSession(), st = $('#status'), busy = s && s.status !== 'idle', win = s?.window || 0, used = win ? Math.min(1, s.context / win) : 0, lim = s?.provider !== 'local' && S.limits[laneOf(s)]?.limits?.[0];
  const out = (s?.totals.output || 0) + (busy ? s.live || 0 : 0), mode = !S.online ? 'OFFLINE' : S.device ? 'VIEW ONLY' : !s ? 'READY' : s.status === 'waiting' ? 'NEEDS YOU' : busy ? 'WORKING' : { manual: 'ASK FIRST', acceptEdits: 'EDITS OK', plan: 'PLAN', auto: 'AUTO' }[s.mode];
  put(st, ...[h('button.sidebtn', { 'aria-label': 'Show or hide the sidebar', title: 'Show or hide the sidebar (Ctrl+B)', onclick: () => toggleSide() }, icon(tablet.matches ? 'menu' : 'side')), h('span.mode', { class: !S.online ? 'bad' : s?.status === 'waiting' ? 'warn' : busy ? 'busy' : '' }, mode), folder && !S.device && h('button', { title: folder, onclick: e => menu(e.currentTarget, [...S.settings.recent_folders.map(f => ({ label: base(f), hint: f, run: () => setFolder(f) })), null, { label: 'Open another folder', run: async () => setFolder(await chooseFolder()) }]) }, base(folder)),
    accountSwitch(), deviceSwitch(),
    branch.repo && !S.device && h('button.branch', { title: 'Git and GitHub', onclick: () => openGit(folder) }, icon('git'), branch.branch, branch.files?.length ? ` +${branch.files.length}` : ''), h('span.grow'),
    h('button.keys', { title: 'Leader keys', onclick: leader }, 'Space keys'),
    s && s.provider !== 'local' && h('button', { title: `${num(s.context)} tokens of context used${win ? ' of ' + num(win) : ''}. Click for the breakdown.`, onclick: guard(() => contextView(s.id)) }, canopy(used), h('span.num', win ? `${num(win - s.context)} left` : s.context ? `${num(s.context)} used` : 'context')),
    s && !S.device && !['local', 'gemini'].includes(s.provider) && h('button.compact', { title: COMPACT, disabled: !s.context || compacting(s), onclick: () => compact(currentSession()) }, '/COMPACT'),
    s?.agents && h('button', { title: 'Agents working. Click for the map.', onclick: () => openAgents(s.id) }, h('span.spin'), `${s.agents} agent${s.agents > 1 ? 's' : ''}`),
    s && h('button.num', { title: 'Tokens written in this chat', onclick: () => openPage('usage') }, `${num(out)} out`), s && (isClaude(s) || s.totals.cost > 0) && h('button.num', { title: isClaude(s) ? 'This chat at API list price' : 'What Claude wrote in this chat, at API list price', onclick: () => openPage('usage') }, usd(s.totals.cost)),
    lim && h('button.num', { title: `${lim.name} plan limit used. Click for usage.`, onclick: () => openPage('usage'), class: lim.used >= 75 ? 'low' : '' }, `${lim.name} ${Math.round(lim.used)}%`)].filter(Boolean));
  const waiting = [...S.sessions.values()].filter(x => x.status === 'waiting').length; document.title = (waiting ? `(${waiting}) ` : '') + 'Parachute'; drawBar(myChats().filter(x => x.status === 'waiting').length);
}); }
/** Everything open on the phone. Parallel chats and files side by side on the desktop are one behind the other here. */
let sheet;
function windows() {
  sheet?.close(); const list = h('div.wlist'), d = sheet = h('dialog.wins', { 'aria-label': 'Open windows' }, h('div.row', h('h2.grow', 'Open windows'), h('button', { onclick: () => d.close() }, 'Done')), list, h('p.muted', 'Swipe the title, or from the right edge, to move between them.'));
  const draw = () => {
    const all = L.allTabs(), now = L.activeTab(); if (!all.length) return d.close();
    put(list, all.map(t => { const s = t.kind === 'chat' ? S.sessions.get(t.key) : null;
      return h('div.wrow', { class: t === now ? 'on' : '' }, h('button.wopen', { 'aria-current': t === now ? 'true' : null, onclick: () => { d.close(); L.show(t.id); } }, icon(L.iconOf(t)), h('span', h('b', t.title), h('small', { class: s?.status === 'waiting' ? 'low' : 'muted' }, s && s.status !== 'idle' && s.status !== 'waiting' ? h('span.spin') : null, s ? s.status === 'waiting' ? 'needs your answer' : s.status !== 'idle' ? ' working' : folderOf(s) : t.path || ''))),
        ib('x', 'Close ' + t.title, async () => { await L.close(t.id); draw(); })); }),
      all.length > 2 ? h('button.wopen.muted', { onclick: async () => { for (const t of all) if (t !== now) await L.close(t.id); d.close(); } }, icon('x'), h('span', 'Close all but this one')) : null);
  };
  const offs = [on('status', draw), on('rows', draw)];
  d.onclick = e => { if (e.target === d) d.close(); }; d.onclose = () => { offs.forEach(f => f()); d.remove(); sheet = null; }; document.body.append(d); draw(); d.showModal();
}
/** The phone's header: chats on the left, what is open in the middle, a new chat on the right. */
function drawBar(waiting) {
  if (!mobile.matches) return;
  const t = L.activeTab(), s = currentSession(), chat = ['chat', 'far', undefined, 'blank'].includes(t?.kind), tabs = L.allTabs(), at = tabs.indexOf(t);
  const about = !S.online ? 'offline, reconnecting' : S.device ? `view only, ${deviceName()}` : s && chat ? [s.status === 'waiting' ? 'needs your answer' : s.status !== 'idle' ? 'working' : folderOf(s), `${num((s.totals.output || 0) + (s.status !== 'idle' ? s.live || 0 : 0))} out`, usd(s.totals.cost), remote && deviceName()].filter(Boolean).join(', ') : [folder && base(folder), remote && deviceName()].filter(Boolean).join(', ');
  $('#tabbar').classList.toggle('many', tabs.length > 1);
  put($('#tabbar'), h('button.hb', { 'aria-label': 'Chats and files', onclick: () => toggleSide(true) }, icon('menu'), waiting ? h('i', String(waiting)) : null),
    h('button.htitle', { 'aria-label': 'This window', 'aria-haspopup': 'menu', onclick: e => menu(e.currentTarget, [s && chat && !S.device && { label: 'Make a parallel chat', hint: 'same history, opens as another window', run: () => parallel(s.id) }, t && { label: 'Close this', run: () => L.close(t.id) }, s && chat && !S.device && { label: 'What fills the context', hint: s.window ? `${num(s.window - s.context)} left` : '', run: () => contextView(s.id) }, { label: 'Search', run: () => palette() }, { label: 'Screen measurements', hint: 'for layout gaps', on: measuring(), run: () => measure() }].filter(x => x !== false && x !== undefined)) },
      h('b', t?.title || 'Parachute'), h('small', { class: s?.status === 'waiting' ? 'low' : '' }, s && s.status !== 'idle' && s.status !== 'waiting' && chat ? h('span.spin') : null, about)),
    tabs.length > 1 && h('button.hb.wins', { 'aria-label': `Window ${at + 1} of ${tabs.length}. Show all`, onclick: windows }, h('span', String(tabs.length))),
    h('button.hb', { 'aria-label': 'New', onclick: guard(async e => { if (S.device) useDevice(); await newChat(); }), oncontextmenu: e => { e.preventDefault(); newMenu(e.currentTarget); } }, icon('edit')));
  if (!$('#who .has-menu')) put($('#who'), deviceSwitch(), accounts().length > 1 || !isClaude(currentSession()) ? accountSwitch() : h('span.muted', S.settings.accounts[0]?.name));
}
// Someone new: nothing works until Claude is signed in, so the start screen offers that first.
let unsigned = false;
async function checkSignIn() {
  if (!unsigned && S.sessions.size) return;
  const was = unsigned, a = await api('accounts').catch(() => []); unsigned = a.length > 0 && !a.some(x => x.signed_in);
  if (was !== unsigned) { drawEmpty(); if (was) { toast('Claude is connected'); S.limits = {}; loadLimits(); } }
}
const blanks = new Set();                              // empty tabs show the start screen too
L.register('blank', { icon: 'plus', open(tab, el) { const box = h('div.startpage', { tabIndex: -1 }); el.append(box); blanks.add(box); drawStart(box); return { focus: () => box.focus({ preventScroll: true }), close: () => blanks.delete(box) }; } });
function drawEmpty() { drawStart($('#empty')); for (const b of blanks) b.isConnected ? drawStart(b) : blanks.delete(b); }
function drawStart(el) {
  const b = (l, k, r) => h('button', { onclick: guard(async () => r()) }, h('kbd', k), l);
  put(el, logo(), h('h1', 'Parachute'), unsigned ? h('div.connect', h('p', 'Connect your Claude account to begin. A Pro, Max, Team or API account works.'), h('button.primary', { onclick: () => signIn() }, 'Connect your Claude')) : h('p.muted', folder || 'No folder open'), h('div.start', b('New chat', 'n', () => newChat()), b('Chat without a folder', 'N', () => plainChat()), b('Projects', 'P', openProjects), b('Open a folder', 'o', async () => setFolder(await chooseFolder())), b('Continue an earlier conversation', 'p', past), b('Find anything', 'f', () => palette()), b('Usage', 'u', () => openPage('usage')), b('Add skills', 'x', () => openPage('skills'))));
}

(async () => {
  const quick = useSeen();                               // nothing is waited for then: the first frame has the whole page
  if (!quick) try { await load(); } catch (e) {
    if (remote) return refused(e); document.body.append(h('p.fatal', 'Parachute could not start: ' + e.message)); return; }
  refresh(); mount(); connect(); if (S.providers && !remote) setTimeout(() => Object.values(S.providers).some(p => p.installed && !p.ready) && api('logins').catch(() => {}), 4000);      // someone may have signed in outside of Parachute
  if (!folder && S.settings.recent_folders[0]) setFolder(S.settings.recent_folders[0]);
  const ok = t => ['chat', 'agents'].includes(t.kind) ? mine(S.sessions.get(t.key)) : t.kind === 'term' ? S.terms.some(x => x.id === t.key) : true, chatOk = t => t.kind === 'term' || ok(t);
  // Every account, and every other computer looked at from it, has its own set of tabs.
  let acct = S.settings.account; const place = () => L.use(S.settings.account + (remote ? '+' + remote : S.device ? '~' + S.device : ''), ok);
  drawEmpty(); place(); on('settings', () => { if (S.settings.account !== acct) { acct = S.settings.account; if (S.device) useDevice(); loadPeers(); } place(); }); on('device', place); on('rows', () => L.sweep(chatOk));
  on('peers', () => { for (const p of had) if (!S.peers.some(x => x.id === p)) { L.forget(acct + '~' + p); forgetSeen(p); } had = S.peers.map(p => p.id); drawStatus(); }); let had = S.peers.map(p => p.id);
  const onScreen = () => watch(L.seen().filter(t => t.kind === 'chat').map(t => t.key)); on('active', onScreen); onScreen();
  on('opened', t => { if (t?.kind === 'chat' && S.sessions.get(t.key)?.unseen) api('sessions/' + t.key, { unread: false }, 'PATCH').catch(() => {}); });
  for (const c of ['rows', 'status', 'context', 'online', 'limits', 'settings', 'active', 'far', 'device']) on(c, drawStatus);
  on('folderchange', () => { branch = {}; getBranch(); drawEmpty(); drawStatus(); }); on('session', m => { if (m.ev.t === 'result' && !document.hidden) getBranch(); }); getBranch(); drawStatus(); checkSignIn(); addEventListener('focus', () => unsigned && checkSignIn()); on('active', () => unsigned && checkSignIn());
  // The window's own right-click menu is for text: pasting into a box, copying a selection.
  addEventListener('contextmenu', e => { if (window.pywebview && !e.target.closest?.('input, textarea, [contenteditable]') && getSelection().isCollapsed) e.preventDefault(); });
  openFromLink(); arrive(); setTimeout(() => offerPush(() => openPage('devices')).catch(() => {}), 4000); if (quick) load().catch(e => remote && refused(e)); if (iPad && !remote && !localStorage.named) api('me', { name: 'iPad' }).then(() => { localStorage.named = 1; }).catch(() => {});
  for (const m of [mobile, tablet]) m.addEventListener('change', () => { document.body.classList.remove('side-open'); refresh(); L.render(); drawStatus(); }); on('side', drawStatus);
  // A page loaded in a tab the app opened (a chat link): nothing else to do. Ask before losing work.
  on('active', () => window.pywebview?.api?.dirty?.(L.dirtyTabs()));
  addEventListener('beforeunload', e => { if (L.dirtyTabs()) e.preventDefault(); });
})();
