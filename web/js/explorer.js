// The sidebar: chats grouped by folder, and the file tree of the folder in view.
import { $, h, api, q, icon, ib, menu, dialog, toast, guard, base, folderOf, join, ago, num, usd, samePath, isAbs, mobile, size, put, every, drawer, logo, remote, touch } from './util.js';
import { S, on, emit, myChats, saveSetting, loadLimits, todayOf } from './store.js';
import * as L from './layout.js';
import { openFile, currentSession, chatMenu, useAccount } from './chat.js';
import { openGit } from './git.js';
import { openPage, meter } from './panels.js';
import { newTerm } from './term.js';
import { newWeb } from './web.js';
import { laneOf, laneName, planName, left, alongside, limitedUntil, topLimit } from './providers.js';
import { picking, pickBar, pickRow, pickGroup, pickChats, stopPicking, drawPicks } from './clean.js';
import { farList } from './devices.js';
import { openProject, projectMenu, createProject, pinnedProject } from './projects.js';

const kept = k => remote ? `${k}@${remote}` : k;                       // each computer has its own folders
export let folder = localStorage.getItem(kept('folder')) || '';
const openDirs = new Set(JSON.parse(localStorage.getItem(kept('open-dirs')) || '[]'));
export function setFolder(p) { if (!p || p === S.plain || (folder && samePath(folder, p))) return; folder = p; localStorage.setItem(kept('folder'), p); drawTree(); emit('folderchange', p); }
on('folder', p => { setFolder(p); });

export async function newChat(o = {}) {
  if (o.account && o.account !== S.settings.account) { await useAccount(o.account); if (o.account !== S.settings.account) return; }
  const cwd = o.cwd || folder || S.settings.recent_folders[0] || await chatFolder(); if (!cwd) return;
  const s = await api('sessions', { cwd, ...o }); S.sessions.set(s.id, s); folded.delete(s.cwd.toLowerCase()); keepFolds(); emit('rows'); closeSide();      // it must not start out of sight
  L.open({ kind: 'chat', key: s.id, title: s.title }, o.where || 'here'); return s;
}
/** An ordinary chat, which sees nothing of this computer. An older server does not know it yet. */
export const plainChat = o => S.plain ? newChat({ ...o, cwd: S.plain }) : toast('Parachute was updated. Restart it to use this.');
/** A new chat where the user says, which may be nowhere. */
export const elsewhere = async () => { const c = await chatFolder(); if (c) { setFolder(c); await newChat({ cwd: c }); } };
export const sideOpen = () => drawer() ? document.body.classList.contains('side-open') : !document.body.classList.contains('side-off');
/** Shows or hides the sidebar, whether it stands beside the page or lies over it. */
export function toggleSide(on = !sideOpen()) { document.body.classList.toggle(drawer() ? 'side-open' : 'side-off', drawer() ? on : !on); if (!drawer()) localStorage.setItem('side-off', on ? '' : '1'); emit('side'); }
document.body.classList.toggle('side-off', localStorage.getItem('side-off') === '1');
export const closeSide = () => { if (document.body.classList.contains('side-open')) { document.body.classList.remove('side-open'); emit('side'); } };

/** A folder browser that works the same on the desktop and the phone. With `files`, it picks a file instead; with `none`, going without a folder is a choice too. */
export const chooseFile = start => chooseFolder(start, true);
export const chatFolder = () => chooseFolder('', false, true);
export function chooseFolder(start, files = false, none = false) {
  return new Promise(res => {
    let at = start || folder || S.home, picked = null;
    const list = h('div.flist'), path = h('input', { type: 'text', 'aria-label': 'Folder', onkeydown: e => { if (e.key === 'Enter') { e.preventDefault(); files ? go(path.value) : use(path.value); } } });
    let busy;
    // Typing filters the folders here at once, then adds matching folders further down.
    let ents = [], parent = '', deep = [], asked = 0, looking = false, wait;
    const find = h('input', { type: 'search', placeholder: files ? 'Search files and folders here and below' : 'Search folders here and below', 'aria-label': 'Search',
      oninput: () => { deep = []; clearTimeout(wait); const w = find.value.trim(), n = ++asked; looking = w.length > 1; draw(); if (looking) wait = setTimeout(guard(async () => { const r = await api('names?' + q({ root: at, q: w, dirs: files ? 0 : 1 })).finally(() => { if (n === asked) looking = false; }); if (n === asked) { deep = r.items.filter(x => x.path.includes('/')); draw(); } }), 150); },
      onkeydown: e => { if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); list.querySelector('[data-hit]')?.click(); } else if (e.key === 'Escape' && find.value) { e.preventDefault(); find.value = ''; find.oninput(); } } });
    const row = (p, label, sub, dir = true) => h('button', { type: 'button', 'data-hit': '', data: { path: p, dir: dir ? '1' : '' }, onclick: () => dir ? go(p) : (picked = p, d.close()) }, icon(dir ? 'folder' : 'file'), label, sub && h('small.muted', sub));
    const draw = () => {
      const w = find.value.trim().toLowerCase(), near = ents.filter(e => e.name.toLowerCase().includes(w)), had = list.contains(document.activeElement) && document.activeElement.dataset.path;
      put(list, !w && parent ? h('button', { type: 'button', onclick: e => e.detail ? go(parent) : up() }, icon('up'), 'Up') : '', near.map(e => row(join(at, e.name), e.name, '', e.dir)),
        deep.map(x => row(join(at, x.path), base(x.path), x.path.slice(0, x.path.lastIndexOf('/')), x.dir)), w && !near.length && !deep.length ? h('p.muted', looking ? 'Looking…' : 'Nothing matches.') : '');
      if (files || w) list.querySelector('[data-hit]')?.classList.add('on');                  // what Enter in the search box takes
      if (had) select([...list.children].find(b => b.dataset.path === had) || rest());        // late results do not lose the chosen row
    };
    const load = async p => { const t = await api('tree?' + q({ path: p })); at = t.path; path.value = at; parent = t.parent; ents = t.entries.filter(e => (e.dir || files) && !e.dim); find.value = ''; deep = []; asked++; looking = false; draw(); list.scrollTop = 0; };
    // Enter always means "Use this folder": the button keeps the focus while you browse, and a typed path is checked first.
    // Only once the arrows have chosen a row does Enter open that row instead.
    const go = guard(p => { (files ? find : ok).focus(); return busy = load(p); });
    const rest = () => files || find.value ? find : ok, select = b => { b.focus({ preventScroll: true }); if (list.contains(b)) b.scrollIntoView({ block: 'nearest' }); };
    const up = guard(async () => { if (!parent) return; const from = base(at), r = go(parent); await r; if (rest() === document.activeElement && !find.value) select([...list.children].find(b => b.dataset.path && base(b.dataset.path) === from) || rest()); });
    // Up and Down walk the rows from anywhere in the dialog, Right opens a folder, Left and Backspace go up one. In a box with text in it those three edit the text.
    const arrows = e => {
      if (e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) return;
      const rows = [...list.querySelectorAll('button')], here = rows.indexOf(document.activeElement), k = e.key, stop = () => { e.preventDefault(); e.stopPropagation(); };
      const step = { ArrowDown: 1, ArrowUp: -1, PageDown: 10, PageUp: -10 }[k];
      if (step) {
        stop(); if (!rows.length) return;
        const from = here >= 0 ? here : e.target === find ? rows.findIndex(b => b.classList.contains('on')) : -1;
        if (from < 0) return select(step > 0 ? rows.find(b => 'hit' in b.dataset) || rows[0] : rows.at(-1));
        select(from + step < 0 && step === -1 ? rest() : rows[Math.max(0, Math.min(rows.length - 1, from + step))]);
      } else if (here >= 0 && (k === 'Home' || k === 'End')) { stop(); select(rows.at(k === 'Home' ? 0 : -1)); }
      else if (k === 'Enter' && e.repeat) stop();                                              // a held Enter opens one folder, it does not go on to use it
      else if (k === 'Backspace' && here >= 0 && find.value) find.focus();
      else if (here >= 0 || e.target === ok || (e.target === find && !find.value)) {
        if (k === 'ArrowRight') { stop(); if (here >= 0 && rows[here].dataset.dir) go(rows[here].dataset.path); }
        else if (k === 'ArrowLeft' || k === 'Backspace') { stop(); up(); }
      }
    };
    const use = guard(async p => { await busy?.catch(() => {}); if (p && p !== at) await load(p); picked = at; d.close(); });
    const ok = h('button.primary', { onclick: () => use() }, 'Use this folder');
    const d = h('dialog.wide', h('h2', files ? 'Choose a file' : 'Choose a folder'), (none && S.plain) || S.settings.recent_folders.length ? h('div.row.wrap', none && S.plain && h('button.chip', { title: 'An ordinary chat: it sees no files of this computer, only what you attach', onclick: () => { picked = S.plain; d.close(); } }, 'Continue without a folder'), S.settings.recent_folders.slice(0, 6).map(f => h('button.chip', { title: f, onclick: () => { if (files) return go(f); picked = f; d.close(); } }, base(f)))) : null, path, find, list,
      h('div.row', files ? '' : h('button', { onclick: guard(async () => { const r = await dialog({ title: 'New folder', fields: [{ name: 'n', label: 'Name' }], ok: 'Create' }); if (r?.n) { const x = await api('fs', { op: 'mkdir', path: join(at, r.n) }); go(x.path); } }) }, 'New folder'), h('small.muted.grow', touch.matches ? '' : '↑↓ choose, → open, ← back up'), h('button', { onclick: () => d.close() }, 'Cancel'), files ? '' : ok));
    d.addEventListener('keydown', arrows, true);
    d.onkeydown = e => { if (e.key.length === 1 && e.key !== ' ' && !e.ctrlKey && !e.altKey && !e.metaKey && !/INPUT|TEXTAREA/.test(e.target.tagName)) find.focus(); };   // type anywhere to search
    d.onclose = () => { d.remove(); res(picked); }; document.body.append(d); d.showModal(); go(at);
  });
}

export function newMenu(at) {
  const cwd = folder || S.home;
  menu(at, [{ label: 'New chat', hint: 'n', run: () => newChat() }, { label: 'New chat without a folder', hint: 'sees no files', run: () => plainChat() }, { label: 'New chat in another folder', run: elsewhere }, S.settings.accounts.length > 1 && { head: 'New chat as' }, ...(S.settings.accounts.length > 1 ? S.settings.accounts.map(a => ({ label: a.name, run: () => newChat({ account: a.id }) })) : []), null,
    { label: 'Terminal', hint: 't', run: () => newTerm(cwd, 'here') }, { label: 'Claude Code in a terminal', run: () => newTerm(cwd, 'here', 'claude') }, { label: 'Git and GitHub', hint: 'g', run: () => openGit(cwd, 'here') }, { label: 'Web page', hint: 'w', run: () => newWeb() }, { label: 'New project', run: () => createProject() }, null, { label: 'Continue an earlier conversation', hint: 'from the terminal', run: past }].filter(x => x !== false));
}
export async function past() {
  toast('Looking for conversations'); const all = await api('history'), list = h('div.flist'), f = h('input', { type: 'search', placeholder: 'Filter', 'aria-label': 'Filter', oninput: () => draw() });
  const d = h('dialog.wide', h('h2', 'Earlier conversations'), f, list, h('div.row.end', h('button', { onclick: () => d.close() }, 'Close')));
  const draw = () => { const w = f.value.toLowerCase(); const m = all.filter(c => (c.title + c.cwd).toLowerCase().includes(w)); put(list, ...(m.length ? m.map(c => h('button.two', { onclick: guard(async () => { const s = await api('history/open', c); S.sessions.set(s.id, s); d.close(); closeSide(); L.open({ kind: 'chat', key: s.id, title: s.title }); }) }, h('span', c.title), h('small.muted', `${base(c.cwd)}, ${ago(c.updated)}`))) : [h('p.muted', 'None found.')])); };
  d.onclose = () => d.remove(); document.body.append(d); draw(); d.showModal();
}

// ---- drawing ---------------------------------------------------------------
const uopen = h('button.uopen', { title: 'Usage (Space u)', onclick: () => { closeSide(); openPage('usage'); } });
const ufold = h('button.ufold', { onclick: () => toggleUse() });
const use = h('div.usebox', uopen, ufold);
let useQ = 0, useMini = localStorage.getItem('use-mini') === '1';
const toggleUse = () => { useMini = !useMini; localStorage.setItem('use-mini', useMini ? '1' : ''); drawUse(); };
/** Plan limits, always on screen: in full for the account in view, in a line for others only while several providers are at work.
    Minimized, it shows only the single most relevant bar. */
function drawUse() { cancelAnimationFrame(useQ); useQ = requestAnimationFrame(() => {
  const r = currentSession();
  if ((r?.provider || S.settings.provider) === 'local') {
    const model = S.local?.models.find(m => m.id === (r?.model || S.settings.models?.local?.model));
    use.classList.remove('mini'); ufold.hidden = true;
    return put(uopen, h('b', model?.name || 'Local model'), h('small.muted', [model?.parameters, model ? model.tokens.toLocaleString() + ' output tokens' : 'Check Settings'].filter(Boolean).join(' / ')));
  }
  const id = laneOf(r), x = S.limits[id], t = todayOf(id), top = topLimit(x?.limits, r);
  use.classList.toggle('mini', useMini); ufold.hidden = false;
  ufold.setAttribute('aria-expanded', String(!useMini));
  ufold.setAttribute('aria-label', useMini ? 'Expand usage' : 'Minimize usage');
  ufold.title = useMini ? 'Show all usage' : 'Show only the most relevant usage bar';
  ufold.textContent = useMini ? '▸' : '▾';
  if (useMini) return put(uopen, top ? meter(top) : h('small.muted', !x ? 'Checking plan limits' : laneName(id)));
  put(uopen, h('b', laneName(id)), x?.plan && h('small.muted', planName(x.plan)), ...(x?.limits || []).map(meter), h('small.muted', !x ? 'Checking plan limits' : t ? `Today ${num(t.output)} tokens out${id.includes(':') && !t.cost ? '' : ', ' + usd(t.cost)}` : ''),
    ...alongside(id).map(k => h('small.uother', { class: (S.limits[k].limits || []).some(l => l.used >= 90) ? 'full' : '' }, h('span', laneName(k)), h('span.muted', left(k) || 'no limits known'))));
}); }
let useT; const askUse = () => { clearTimeout(useT); useT = setTimeout(() => loadLimits().catch(() => {}), 1500); };
const chats = h('div.chats'), tree = h('div.tree', { role: 'tree', 'aria-label': 'Files' }), fhead = h('div.fhead');
// Finding a file or folder by name in the open folder: the tree gives way to a flat list while there is a query.
let finding = 0, findWait;
const tfind = h('input.tfind', { type: 'search', hidden: true, placeholder: 'Find a file or folder', 'aria-label': 'Find a file or folder',
  oninput: () => { clearTimeout(findWait); findWait = setTimeout(drawTree, 120); },
  onkeydown: e => { if (e.key === 'Enter') { e.preventDefault(); tree.querySelector('.node')?.click(); } else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); findFiles(false); } } });
export function findFiles(on = tfind.hidden) { tfind.hidden = !on; if (on) { if (!filesOpen()) toggleFiles(true); tfind.focus(); tfind.select(); } else if (tfind.value) { tfind.value = ''; drawTree(); } }
export function mount() {
  $('#side').append(h('header', logo(), h('b', 'parachute'), h('span.grow'), ib('search', 'Search everything (Ctrl+K)', () => emit('palette')), ib('plus', 'New', e => newMenu(e.currentTarget)), ib('trash', 'Delete chats: pick them in this list (Space X)', () => picking() ? stopPicking() : pickChats(), 'topick'), ib('side', 'Hide this menu and give the chat its room (Ctrl+B)', () => toggleSide(false))),
    h('div', { id: 'who' }), views(), h('div.half', chats), pickBar, h('div.half.files', fhead, tfind, tree), use, h('footer', ib('folder', 'Projects (Space P)', () => { closeSide(); emit('openprojects'); }), ib('git', 'Git and GitHub (Space g)', () => { closeSide(); openGit(folder || S.home); }), ib('term', 'Terminal (Space t)', () => { closeSide(); guard(newTerm)(folder || S.home); }), ib('usage', 'Usage (Space u)', () => { closeSide(); openPage('usage'); }), ib('skill', 'Skills', () => { closeSide(); openPage('skills'); }), h('span.grow'), ib('phone', 'Devices (Space d)', () => { closeSide(); openPage('devices'); }), ib('gear', 'Settings', () => { closeSide(); openPage('settings'); })));
  for (const c of ['rows', 'status', 'projects', 'settings', 'far', 'peers', 'picking']) on(c, drawChats);
  $('#side').addEventListener('keydown', e => { if (e.key === 'Escape' && picking()) { e.preventDefault(); e.stopPropagation(); stopPicking(); } });
  on('active', t => { drawChats(); if (t?.kind === 'chat') setFolder(S.sessions.get(t.key)?.cwd); });
  on('session', m => { if (m.ev.t === 'done' || m.ev.t === 'result') { clearTimeout(tm); tm = setTimeout(() => { late = true; catchUp(); }, 600); } }); on('newmenu', newMenu); on('newin', dir => newChat({ where: dir === 'row' ? 'right' : 'down' }));
  for (const c of ['local', 'limits', 'active', 'settings', 'account', 'rows', 'status']) on(c, drawUse); on('session', m => { if (m.ev.t === 'result') askUse(); });
  every(600000, askUse);
  // The file list is read again only while someone can see it.
  const catchUp = () => { if (late && !document.hidden && sideOpen()) { late = false; drawTree(); } };
  addEventListener('visibilitychange', catchUp); on('side', catchUp);
  drawUse(); loadLimits().catch(() => {});
  drawChats(); drawTree();
}
/** On a phone the drawer shows the chats or the files, not both. */
function views() { const b = (on, name) => h('button', { class: on ? '' : 'on', onclick: e => { document.body.classList.toggle('show-files', on); for (const x of e.currentTarget.parentElement.children) x.classList.toggle('on', x === e.currentTarget); } }, name); return h('div.seg.views', b(false, 'Chats'), b(true, 'Files')); }
let tm, late = false, cq = 0;
const folded = new Set(JSON.parse(localStorage.getItem(kept('folded')) || '[]')), keepFolds = () => localStorage.setItem(kept('folded'), JSON.stringify([...folded].slice(-300)));
let resetTimer, nextReset = Infinity;
function dot(kind, title) {
  return h('span.st.' + kind, { title, role: 'img', 'aria-label': title });
}
export const mark = s => {
  if (s.status === 'waiting') return dot('asks', 'Needs your answer');
  if (s.reviews) return dot('asks', 'A plan waits for your approval');
  if (s.status && s.status !== 'idle') return h('span.st', h('span.spin'));
  if (s.unseen === 2) return dot('new', 'Marked as unread');
  const until = limitedUntil(s);
  if (until) {
    if (until < nextReset) {
      clearTimeout(resetTimer);
      nextReset = until;
      resetTimer = setTimeout(drawChats, Math.min(2147483647, until - Date.now() + 1));
    }
    return s.autocontinue ? dot('limited.auto', 'Usage limit reached. Autocontinue is on') : dot('limited', 'Usage limit reached');
  }
  return s.unseen ? dot('new', 'Has replied') : h('span.st');
};
/** One group of the sidebar: an arrow that folds it, its name, and `add`, the button at the end. Folded, it still tells what its chats are doing.
    o: {title, open, menu, add}. Without `open` the name folds it too. */
export function group(key, name, list, rows, o = {}) {
  const pick = picking(), shut = folded.has(key) && !pick, flip = () => { folded[shut ? 'delete' : 'add'](key); keepFolds(); drawChats(); }, some = f => shut && list.some(s => f(s.status, s));
  const limited = shut && (list.find(s => !s.autocontinue && limitedUntil(s)) || list.find(limitedUntil));
  if (pick) return h('section', h('div.dirrow', h('button.dir', { title: 'Select or clear all of these', onclick: () => pickGroup(list) }, name)), rows());
  return h('section', h('div.dirrow', { oncontextmenu: o.menu && (e => { e.preventDefault(); menu(e, o.menu()); }) },
    h('button.gfold', { 'aria-expanded': String(!shut), 'aria-label': `${shut ? 'Show' : 'Fold'} ${name}`, title: shut ? 'Show' : 'Fold', data: { fold: key }, onclick: flip }, shut ? '▸' : '▾'),
    h('button.dir', { title: o.title || '', onclick: o.open || flip }, name),
    some((s, c) => s === 'waiting' || c.reviews) ? h('small.asks', 'needs you') : some(s => s && s !== 'idle') ? h('span.spin', { title: 'Working' }) : some((_, s) => s.unseen === 2) ? mark({ unseen: 2 }) : limited ? mark(limited) : some((_, s) => s.unseen) ? mark({ unseen: 1 }) : shut && list.length ? h('small.muted', String(list.length)) : null, o.add), shut ? null : rows());
}
function drawChats() { cancelAnimationFrame(cq); cq = requestAnimationFrame(() => {
  clearTimeout(resetTimer); nextReset = Infinity;
  const at = chats.contains(document.activeElement) && document.activeElement.dataset.fold, back = () => at && chats.querySelector(`[data-fold="${CSS.escape(at)}"]`)?.focus({ preventScroll: true });
  if (S.device) { drawPicks([]); put(chats, farList(closeSide)); return back(); }
  const act = L.activeTab(), by = new Map(), all = myChats().sort((a, b) => b.updated - a.updated), pins = all.filter(s => s.pinned);
  for (const s of all) { if (s.pinned) continue; const k = s.cwd.toLowerCase(); if (!by.has(k)) by.set(k, []); by.get(k).push(s); }
  drawPicks([pins, ...by.values()].flat());
  if (picking()) { put(chats, pins.length ? group('pinned', 'Pinned', pins, () => pins.map(pickRow)) : null, ...[...by.values()].map(l => group(l[0].cwd, S.projects.find(p => samePath(p.path, l[0].cwd))?.name || folderOf(l[0]), l, () => l.map(pickRow))), all.length ? null : h('p.muted', 'No chats yet.')); return back(); }
  const row = s => h('div.sess', { class: (act?.key === s.id ? 'on ' : '') + s.status, draggable: false, oncontextmenu: e => { e.preventDefault(); menu(e, chatMenu(s)); } },
    h('button', { title: s.title, onclick: () => { closeSide(); L.open({ kind: 'chat', key: s.id, title: s.title }); }, onauxclick: e => { if (e.button === 1) L.open({ kind: 'chat', key: s.id, title: s.title }, 'side'); } }, mark(s), h('span.t', s.title)),
    h('small', s.status === 'waiting' ? 'needs you' : ago(s.updated)), ib('more', 'More', e => menu(e.currentTarget, chatMenu(s))));
  const proj = p => h('div.sess', { class: act?.kind === 'project' && samePath(act.key, p.path) ? 'on' : '', oncontextmenu: e => { e.preventDefault(); menu(e, projectMenu(p)); } },
    h('button', { title: p.path, onclick: () => { closeSide(); openProject(p); } }, icon('folder'), h('span.t', p.name)), ib('plus', 'New chat in ' + p.name, () => newChat({ cwd: p.path })), ib('more', 'More', e => menu(e.currentTarget, projectMenu(p))));
  const top = S.projects.filter(p => pinnedProject(p.path)), rest = S.projects.filter(p => !pinnedProject(p.path));
  put(chats, top.length || pins.length ? group('pinned', 'Pinned', pins, () => [top.map(proj), pins.map(row)]) : null,
    group('projects', 'Projects', [], () => [rest.slice(0, 8).map(proj), rest.length > 8 ? h('button.link', { onclick: () => emit('openprojects') }, `All ${S.projects.length} projects`) : null],
      { title: 'All projects (Space P)', open: () => { closeSide(); emit('openprojects'); }, add: ib('plus', 'New project', () => { closeSide(); createProject(); }) }),
    ...(all.length ? [...by.values()].map(list => { const cwd = list[0].cwd, p = S.projects.find(p => samePath(p.path, cwd));
      const name = p?.name || folderOf(list[0]);
      if (list[0].plain) return group(cwd.toLowerCase(), name, list, () => list.slice(0, 12).map(row), { title: 'Chats that see no files of this computer', add: ib('plus', 'New chat without a folder', guard(() => plainChat())) });
      return group(cwd.toLowerCase(), name, list, () => list.slice(0, 12).map(row), { title: cwd, open: () => p ? openProject(p) : setFolder(cwd), add: ib('plus', 'New chat in ' + name, guard(() => newChat({ cwd }))),
        menu: () => p ? projectMenu(p) : [{ label: 'New chat here', run: () => newChat({ cwd }) }, { label: 'Make a project with this folder', run: () => createProject([cwd]) }] }); }) : [h('p.muted', 'No chats yet.')]));
  back();
}); }

// Folding the files away leaves the sidebar to the chats. Remembered on each device; a phone shows the two in turn anyway.
const filesOpen = () => !document.body.classList.contains('files-off');
document.body.classList.toggle('files-off', localStorage.getItem('files-off') === '1');
export function toggleFiles(on = !filesOpen()) { document.body.classList.toggle('files-off', !on); localStorage.setItem('files-off', on ? '' : '1'); drawTree(); }
mobile.addEventListener('change', () => drawTree());
async function drawTree() {
  if (!folder) { put(fhead, h('button.dir', { onclick: guard(async () => setFolder(await chooseFolder())) }, 'Open a folder')); put(tree, ); return; }
  put(fhead, h('button.fold', { 'aria-expanded': String(filesOpen()), 'aria-label': 'Show or hide the files', title: 'Show or hide the files (Space E)', onclick: () => toggleFiles() }, filesOpen() ? '▾' : '▸'), h('button.dir', { title: folder, onclick: e => menu(e.currentTarget, [...S.settings.recent_folders.map(f => ({ label: base(f), hint: f, on: samePath(f, folder), run: () => setFolder(f) })), null, { label: 'Open another folder', run: async () => setFolder(await chooseFolder()) }]) }, base(folder)), h('span.grow'), ib('search', 'Find a file or folder', () => findFiles()), ib('plus', 'New file or folder', e => create(e.currentTarget, folder)), ib('reload', 'Refresh', drawTree));
  if (!filesOpen() && !mobile.matches) return;
  const w = tfind.value.trim();
  if (w && !tfind.hidden) {
    const n = ++finding, at = folder, r = await api('names?' + q({ root: at, q: w })).catch(e => ({ error: e.message }));
    if (n !== finding) return;
    if (r.error) return put(tree, h('p.muted', r.error));
    return put(tree, r.items.length ? r.items.map(x => { const p = join(at, x.path), e = { name: base(x.path), dir: x.dir }, up = x.path.slice(0, x.path.lastIndexOf('/') + 1);
      return h('button.node', { class: x.dir ? 'd' : '', title: p, style: { '--d': 0 }, oncontextmenu: ev => { ev.preventDefault(); nodeMenu(ev, p, e); },
        onclick: () => { if (x.dir) { const parts = x.path.split('/'); parts.forEach((_, i) => openDirs.add(join(at, parts.slice(0, i + 1).join('/')).toLowerCase())); localStorage.setItem(kept('open-dirs'), JSON.stringify([...openDirs].slice(-300))); findFiles(false); } else { closeSide(); openFile(p, { where: L.activeTab()?.kind === 'file' ? 'here' : 'side' }); } } },
        h('i', x.dir ? '▸' : ''), e.name, up && h('small.muted', ' ' + up)); }) : [h('p.muted', r.done ? 'Nothing matches.' : 'Nothing found yet. Try a longer name.')]);
  }
  const y = tree.scrollTop, kids = await branch(folder, 0).catch(e => [h('p.muted', e.message)]); put(tree, ...kids); tree.scrollTop = y;
}
async function branch(dir, depth) {
  const t = await api('tree?' + q({ path: dir }));
  return (await Promise.all(t.entries.map(async e => {
    const p = join(dir, e.name), open = e.dir && openDirs.has(p.toLowerCase());
    const b = h('button.node', { class: (e.dir ? 'd ' : '') + (e.dim ? 'dim' : ''), role: 'treeitem', 'aria-expanded': e.dir ? String(open) : null, title: e.dir ? p : `${p}\n${size(e.size)}`, style: { '--d': depth }, onclick: guard(async () => { if (e.dir) { openDirs[open ? 'delete' : 'add'](p.toLowerCase()); localStorage.setItem(kept('open-dirs'), JSON.stringify([...openDirs].slice(-300))); await drawTree(); } else { closeSide(); openFile(p, { where: L.activeTab()?.kind === 'file' ? 'here' : 'side' }); } }),
      oncontextmenu: x => { x.preventDefault(); nodeMenu(x, p, e); } }, h('i', e.dir ? (open ? '▾' : '▸') : ''), e.name);
    return [b, ...(open ? await branch(p, depth + 1).catch(() => []) : [])];
  }))).flat();
}
const create = (at, dir) => menu(at, [['touch', 'New file'], ['mkdir', 'New folder']].map(([op, label]) => ({ label, run: async () => { const r = await dialog({ title: label, fields: [{ name: 'n', label: 'Name' }], ok: 'Create' }); if (!r?.n) return; const x = await api('fs', { op, path: join(dir, r.n) }); await drawTree(); if (op === 'touch') openFile(x.path); } })));
function nodeMenu(at, p, e) {
  menu(at, [!e.dir && { label: 'Open here', run: () => openFile(p, { where: 'here' }) }, !e.dir && { label: 'Open beside', run: () => openFile(p, { where: 'right' }) }, !currentSession()?.plain && { label: 'Mention in chat', run: () => { const c = currentSession()?.cwd; emit('mention', c && p.toLowerCase().startsWith(c.toLowerCase() + '\\') ? p.slice(c.length + 1).replace(/\\/g, '/') : p); } }, e.dir && { label: 'New chat here', run: () => newChat({ cwd: p }) }, e.dir && { label: 'Make a project with this folder', run: () => createProject([p]) }, e.dir && { label: 'New file or folder', run: () => create(at, p) }, null,
    S.vscode && { label: 'Open in VS Code', run: () => api('open', { path: p, how: 'vscode' }) }, !remote && !e.dir && { label: 'Open in browser', run: () => api('open', { path: p, how: 'browser' }) }, !remote && { label: 'Show in File Explorer', run: () => api('open', { path: p, how: 'reveal' }) }, null,
    { label: 'Rename', run: async () => { const r = await dialog({ title: 'Rename', fields: [{ name: 'n', label: 'Name', value: e.name }], ok: 'Rename' }); if (r?.n && r.n !== e.name) { await api('fs', { op: 'rename', path: p, name: r.n }); drawTree(); } } }, { label: 'Move to Recycle Bin', bad: true, run: async () => { if (await dialog({ title: `Move ${e.name} to the Recycle Bin?`, ok: 'Move', bad: true })) { await api('fs', { op: 'trash', path: p }); drawTree(); } } }].filter(x => x !== false && x !== undefined));
}
