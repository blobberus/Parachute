// Starts the app and draws the status line.
import { $, h, api, icon, ib, menu, num, usd, base, toast, guard, mobile, q, put } from './util.js';
import { S, on, emit, load, connect, loadLimits } from './store.js';
import * as L from './layout.js';
import { refresh } from './theme.js';
import { currentSession, contextView, switchAccount } from './chat.js';
import './viewer.js';
import './term.js';
import './voice.js';
import './remote.js';
import { openAgents } from './agents.js';
import { openProjects } from './projects.js';
import { openGit } from './git.js';
import { openPage, signIn } from './panels.js';
import { mount, newChat, newMenu, folder, chooseFolder, setFolder, past, closeSide } from './explorer.js';
import { palette, leader } from './palette.js';

// ---- the canopy: ten panels that empty as the context fills -------------------
function canopy(used) {
  const N = 10, ns = 'http://www.w3.org/2000/svg', s = document.createElementNS(ns, 'svg'), left = Math.round(N * (1 - used)); s.setAttribute('viewBox', '0 0 40 16'); s.setAttribute('class', 'canopy' + (used > .8 ? ' low' : '')); s.setAttribute('aria-hidden', 'true');
  const pt = (k, r) => { const a = Math.PI * (1 - k / N); return `${(20 + 19 * r * Math.cos(a)).toFixed(2)} ${(15 - 14 * r * Math.sin(a)).toFixed(2)}`; };
  for (let i = 0; i < N; i++) { const p = document.createElementNS(ns, 'path'); p.setAttribute('d', `M${pt(i + .12, 1)}L${pt(i + .88, 1)}L${pt(i + .88, .42)}L${pt(i + .12, .42)}z`); if (i < left) p.setAttribute('class', 'full'); s.append(p); }
  return s;
}
let branch = {}, q0 = 0;
async function getBranch() { const f = folder; if (!f) return; const g = await api('git/status?' + q({ cwd: f })).catch(() => ({})); if (f === folder) { branch = g; drawStatus(); } }
function drawStatus() { cancelAnimationFrame(q0); q0 = requestAnimationFrame(() => {
  const s = currentSession(), st = $('#status'), busy = s && s.status !== 'idle', win = s?.window || 0, used = win ? Math.min(1, s.context / win) : 0, lim = S.limits[s?.account || 'main']?.limits?.[0];
  const out = (s?.totals.output || 0) + (busy ? s.live || 0 : 0), mode = !S.online ? 'OFFLINE' : !s ? 'READY' : s.status === 'waiting' ? 'NEEDS YOU' : busy ? 'WORKING' : { manual: 'ASK FIRST', acceptEdits: 'EDITS OK', plan: 'PLAN', auto: 'AUTO' }[s.mode];
  put(st, ...[h('span.mode', { class: !S.online ? 'bad' : s?.status === 'waiting' ? 'warn' : busy ? 'busy' : '' }, mode), folder && h('button', { title: folder, onclick: e => menu(e.currentTarget, [...S.settings.recent_folders.map(f => ({ label: base(f), hint: f, run: () => setFolder(f) })), null, { label: 'Open another folder', run: async () => setFolder(await chooseFolder()) }]) }, base(folder)),
    branch.repo && h('button', { title: 'Git and GitHub', onclick: () => openGit(folder) }, icon('git'), branch.branch, branch.files?.length ? ` +${branch.files.length}` : ''), h('span.grow'),
    h('button.keys', { title: 'Leader keys', onclick: leader }, 'Space keys'),
    s && h('button', { title: `${num(s.context)} tokens of context used${win ? ' of ' + num(win) : ''}. Click for the breakdown.`, onclick: guard(() => contextView(s.id)) }, canopy(used), h('span.num', win ? `${num(win - s.context)} left` : 'context')),
    s?.agents && h('button', { title: 'Agents working. Click for the map.', onclick: () => openAgents(s.id) }, h('span.spin'), `${s.agents} agent${s.agents > 1 ? 's' : ''}`),
    s && h('button.num', { title: 'Tokens Claude has written in this chat', onclick: () => openPage('usage') }, `${num(out)} out`), s && h('button.num', { title: 'This chat at API list price', onclick: () => openPage('usage') }, usd(s.totals.cost)),
    lim && h('button.num', { title: `${lim.name} plan limit used. Click for usage.`, onclick: () => openPage('usage'), class: lim.used >= 75 ? 'low' : '' }, `${lim.name} ${Math.round(lim.used)}%`),
    h('button', { title: 'Account', onclick: e => menu(e.currentTarget, [...S.settings.accounts.map(a => ({ label: a.name, on: a.id === (s?.account || 'main'), hint: s ? 'use for this chat' : 'new chat', run: () => s ? switchAccount(s.id, a) : newChat({ account: a.id }) })), null, { label: 'Manage accounts', run: () => openPage('settings', 'accounts') }]) }, S.settings.accounts.find(a => a.id === (s?.account || 'main'))?.name || 'Main')].filter(Boolean));
  const waiting = [...S.sessions.values()].filter(x => x.status === 'waiting').length; document.title = (waiting ? `(${waiting}) ` : '') + 'Parachute'; drawBar(waiting);
}); }
function drawBar(waiting) {
  const t = L.activeTab(), side = document.body.classList.contains('side-open'), b = (ic, label, run, on, n) => h('button', { class: on ? 'on' : '', onclick: guard(async e => run(e)) }, icon(ic), h('span', label), n ? h('i', String(n)) : null);
  put($('#tabbar'), b('menu', 'Browse', () => { document.body.classList.toggle('side-open'); drawBar(waiting); }, side, waiting), b('chat', 'Chat', async () => { closeSide(); const c = currentSession(); if (c) L.open({ kind: 'chat', key: c.id, title: c.title }); else await newChat(); }, !side && t?.kind === 'chat'),
    b('plus', 'New', e => newMenu(e.currentTarget)), b('git', 'Git', () => { closeSide(); openGit(folder || S.home); }, !side && t?.kind === 'git'), b('more', 'More', e => menu(e.currentTarget, [{ label: 'Projects', run: () => { closeSide(); openProjects(); } }, { label: 'Search', run: () => palette() }, { label: 'Usage', run: () => { closeSide(); openPage('usage'); } }, { label: 'Skills', run: () => { closeSide(); openPage('skills'); } }, { label: 'Settings', run: () => { closeSide(); openPage('settings'); } }])));
}
// Someone new: nothing works until Claude is signed in, so the start screen offers that first.
let unsigned = false;
async function checkSignIn() {
  if (!unsigned && S.sessions.size) return;
  const was = unsigned, a = await api('accounts').catch(() => []); unsigned = a.length > 0 && !a.some(x => x.signed_in);
  if (was !== unsigned) { drawEmpty(); if (was) { toast('Claude is connected'); S.limits = {}; loadLimits(); } }
}
function drawEmpty() {
  const b = (l, k, r) => h('button', { onclick: guard(async () => r()) }, h('kbd', k), l);
  put($('#empty'), h('img', { src: '/icon.svg', alt: '' }), h('h1', 'Parachute'), unsigned ? h('div.connect', h('p', 'Connect your Claude account to begin. A Pro, Max, Team or API account works.'), h('button.primary', { onclick: () => signIn() }, 'Connect your Claude')) : h('p.muted', folder || 'No folder open'), h('div.start', b('New chat', 'n', () => newChat()), b('Projects', 'P', openProjects), b('Open a folder', 'o', async () => setFolder(await chooseFolder())), b('Continue an earlier conversation', 'p', past), b('Find anything', 'f', () => palette()), b('Usage', 'u', () => openPage('usage')), b('Add skills', 'x', () => openPage('skills'))));
}

(async () => {
  try { await load(); } catch (e) { document.body.append(h('p.fatal', 'Parachute could not start: ' + e.message)); return; }
  refresh(); mount(); connect(); if (!folder && S.settings.recent_folders[0]) setFolder(S.settings.recent_folders[0]);
  drawEmpty(); L.restore(t => t.kind === 'chat' ? S.sessions.has(t.key) : t.kind === 'term' ? S.terms.some(x => x.id === t.key) : true);
  for (const c of ['rows', 'status', 'context', 'online', 'limits', 'settings', 'active']) on(c, drawStatus);
  on('folderchange', () => { branch = {}; getBranch(); drawEmpty(); drawStatus(); }); on('session', m => { if (m.ev.t === 'result') getBranch(); }); getBranch(); drawStatus(); checkSignIn(); addEventListener('focus', () => unsigned && checkSignIn()); on('active', () => unsigned && checkSignIn());
  mobile.addEventListener('change', () => { refresh(); L.render(); });
  // A page loaded in a tab the app opened (a chat link): nothing else to do. Ask before losing work.
  on('active', () => window.pywebview?.api?.dirty?.(L.allTabs().filter(t => t.dirty).length));
  addEventListener('beforeunload', e => { if (L.allTabs().some(t => t.dirty)) e.preventDefault(); });
})();
