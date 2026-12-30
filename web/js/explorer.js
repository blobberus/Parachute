// The sidebar: chats grouped by folder, and the file tree of the folder in view.
import { $, h, api, q, icon, ib, menu, dialog, toast, guard, base, join, ago, num, usd, samePath, isAbs, mobile, size, put, every, drawer, logo, remote } from './util.js';
import { S, on, emit, myChats, saveSetting, loadLimits, todayOf } from './store.js';
import * as L from './layout.js';
import { openFile, currentSession, chatMenu, useAccount } from './chat.js';
import { openGit } from './git.js';
import { openPage, meter } from './panels.js';
import { newTerm } from './term.js';
import { newWeb } from './web.js';
import { farList } from './devices.js';
import { openProject, projectMenu, createProject, pinnedProject } from './projects.js';

const kept = k => remote ? `${k}@${remote}` : k;                       // each computer has its own folders
export let folder = localStorage.getItem(kept('folder')) || '';
const openDirs = new Set(JSON.parse(localStorage.getItem(kept('open-dirs')) || '[]'));
export function setFolder(p) { if (!p || (folder && samePath(folder, p))) return; folder = p; localStorage.setItem(kept('folder'), p); drawTree(); emit('folderchange', p); }
on('folder', p => { setFolder(p); });

export async function newChat(o = {}) {
  if (o.account && o.account !== S.settings.account) { await useAccount(o.account); if (o.account !== S.settings.account) return; }
  const cwd = o.cwd || folder || S.settings.recent_folders[0] || await chooseFolder(); if (!cwd) return;
  const s = await api('sessions', { cwd, ...o }); S.sessions.set(s.id, s); emit('rows'); closeSide();
  return L.open({ kind: 'chat', key: s.id, title: s.title }, o.where || 'here');
}
export const sideOpen = () => drawer() ? document.body.classList.contains('side-open') : !document.body.classList.contains('side-off');
/** Shows or hides the sidebar, whether it stands beside the page or lies over it. */
export function toggleSide(on = !sideOpen()) { document.body.classList.toggle(drawer() ? 'side-open' : 'side-off', drawer() ? on : !on); if (!drawer()) localStorage.setItem('side-off', on ? '' : '1'); emit('side'); }
document.body.classList.toggle('side-off', localStorage.getItem('side-off') === '1');
export const closeSide = () => { if (document.body.classList.contains('side-open')) { document.body.classList.remove('side-open'); emit('side'); } };

/** A folder browser that works the same on the desktop and the phone. With `files`, it picks a file instead. */
export const chooseFile = start => chooseFolder(start, true);
export function chooseFolder(start, files = false) {
  return new Promise(res => {
    let at = start || folder || S.home, picked = null;
    const list = h('div.flist'), path = h('input', { type: 'text', 'aria-label': 'Folder', onkeydown: e => { if (e.key === 'Enter') { e.preventDefault(); files ? go(path.value) : use(path.value); } } });
    let busy;
    // Typing filters the folders here at once, then adds matching folders further down.
    let ents = [], parent = '', deep = [], asked = 0, looking = false, wait;
    const find = h('input', { type: 'search', placeholder: files ? 'Search files and folders here and below' : 'Search folders here and below', 'aria-label': 'Search',
      oninput: () => { deep = []; clearTimeout(wait); const w = find.value.trim(), n = ++asked; looking = w.length > 1; draw(); if (looking) wait = setTimeout(guard(async () => { const r = await api('names?' + q({ root: at, q: w, dirs: files ? 0 : 1 })).finally(() => { if (n === asked) looking = false; }); if (n === asked) { deep = r.items.filter(x => x.path.includes('/')); draw(); } }), 150); },
      onkeydown: e => { if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); list.querySelector('[data-hit]')?.click(); } else if (e.key === 'Escape' && find.value) { e.preventDefault(); find.value = ''; find.oninput(); } } });
    const row = (p, label, sub, dir = true) => h('button', { type: 'button', 'data-hit': '', onclick: () => dir ? go(p) : (picked = p, d.close()) }, icon(dir ? 'folder' : 'file'), label, sub && h('small.muted', sub));
    const draw = () => {
      const w = find.value.trim().toLowerCase(), near = ents.filter(e => e.name.toLowerCase().includes(w));
      put(list, !w && parent ? h('button', { type: 'button', onclick: () => go(parent) }, icon('up'), 'Up') : '', near.map(e => row(join(at, e.name), e.name, '', e.dir)),
        deep.map(x => row(join(at, x.path), base(x.path), x.path.slice(0, x.path.lastIndexOf('/')), x.dir)), w && !near.length && !deep.length ? h('p.muted', looking ? 'Looking…' : 'Nothing matches.') : '');
    };
    const load = async p => { const t = await api('tree?' + q({ path: p })); at = t.path; path.value = at; parent = t.parent; ents = t.entries.filter(e => (e.dir || files) && !e.dim); find.value = ''; deep = []; asked++; looking = false; draw(); list.scrollTop = 0; };
    // Enter always means "Use this folder": the button keeps the focus while you browse, and a typed path is checked first.
    const go = guard(p => { (files ? find : ok).focus(); return busy = load(p); });
    const use = guard(async p => { await busy?.catch(() => {}); if (p && p !== at) await load(p); picked = at; d.close(); });
    const ok = h('button.primary', { onclick: () => use() }, 'Use this folder');
    const d = h('dialog.wide', h('h2', files ? 'Choose a file' : 'Choose a folder'), S.settings.recent_folders.length ? h('div.row.wrap', S.settings.recent_folders.slice(0, 6).map(f => h('button.chip', { title: f, onclick: () => { if (files) return go(f); picked = f; d.close(); } }, base(f)))) : null, path, find, list,
      h('div.row', files ? '' : h('button', { onclick: guard(async () => { const r = await dialog({ title: 'New folder', fields: [{ name: 'n', label: 'Name' }], ok: 'Create' }); if (r?.n) { const x = await api('fs', { op: 'mkdir', path: join(at, r.n) }); go(x.path); } }) }, 'New folder'), h('span.grow'), h('button', { onclick: () => d.close() }, 'Cancel'), files ? '' : ok));
    d.onkeydown = e => { if (e.key.length === 1 && !e.ctrlKey && !e.altKey && !e.metaKey && !/INPUT|TEXTAREA/.test(e.target.tagName)) find.focus(); };   // type anywhere to search
    d.onclose = () => { d.remove(); res(picked); }; document.body.append(d); d.showModal(); go(at);
  });
}

export function newMenu(at) {
  const cwd = folder || S.home;
  menu(at, [{ label: 'New chat', hint: 'n', run: () => newChat() }, { label: 'New chat in another folder', run: async () => { const c = await chooseFolder(); if (c) { setFolder(c); await newChat({ cwd: c }); } } }, S.settings.accounts.length > 1 && { head: 'New chat as' }, ...(S.settings.accounts.length > 1 ? S.settings.accounts.map(a => ({ label: a.name, run: () => newChat({ account: a.id }) })) : []), null,
    { label: 'Terminal', hint: 't', run: () => newTerm(cwd, 'here') }, { label: 'Claude Code in a terminal', run: () => newTerm(cwd, 'here', 'claude') }, { label: 'Git and GitHub', hint: 'g', run: () => openGit(cwd, 'here') }, { label: 'Web page', hint: 'w', run: () => newWeb() }, { label: 'New project', run: () => createProject() }, null, { label: 'Continue an earlier conversation', hint: 'from the terminal', run: past }].filter(x => x !== false));
}
export async function past() {
  toast('Looking for conversations'); const all = await api('history'), list = h('div.flist'), f = h('input', { type: 'search', placeholder: 'Filter', 'aria-label': 'Filter', oninput: () => draw() });
  const d = h('dialog.wide', h('h2', 'Earlier conversations'), f, list, h('div.row.end', h('button', { onclick: () => d.close() }, 'Close')));
  const draw = () => { const w = f.value.toLowerCase(); const m = all.filter(c => (c.title + c.cwd).toLowerCase().includes(w)); put(list, ...(m.length ? m.map(c => h('button.two', { onclick: guard(async () => { const s = await api('history/open', c); S.sessions.set(s.id, s); d.close(); closeSide(); L.open({ kind: 'chat', key: s.id, title: s.title }); }) }, h('span', c.title), h('small.muted', `${base(c.cwd)}, ${ago(c.updated)}`))) : [h('p.muted', 'None found.')])); };
  d.onclose = () => d.remove(); document.body.append(d); draw(); d.showModal();
}

// ---- drawing ---------------------------------------------------------------
const use = h('button.usebox', { title: 'Usage (Space u)', onclick: () => { closeSide(); openPage('usage'); } });
let useQ = 0;
/** Plan limits of the account in view, always on screen. */
function drawUse() { cancelAnimationFrame(useQ); useQ = requestAnimationFrame(() => {
  const id = currentSession()?.account || S.settings.account, x = S.limits[id], t = todayOf(id);
  put(use, h('b', S.settings.accounts.find(a => a.id === id)?.name), ...(x?.limits || []).map(meter), h('small.muted', !x ? 'Checking plan limits' : t ? `Today ${num(t.output)} tokens out, ${usd(t.cost)}` : ''));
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
  $('#side').append(h('header', logo(), h('b', 'parachute'), h('span.grow'), ib('search', 'Search everything (Ctrl+K)', () => emit('palette')), ib('plus', 'New', e => newMenu(e.currentTarget)), ib('side', 'Hide this menu and give the chat its room (Ctrl+B)', () => toggleSide(false))),
    h('div', { id: 'who' }), views(), h('div.half', chats), h('div.half.files', fhead, tfind, tree), use, h('footer', ib('folder', 'Projects (Space P)', () => { closeSide(); emit('openprojects'); }), ib('git', 'Git and GitHub (Space g)', () => { closeSide(); openGit(folder || S.home); }), ib('term', 'Terminal (Space t)', () => { closeSide(); guard(newTerm)(folder || S.home); }), ib('usage', 'Usage (Space u)', () => { closeSide(); openPage('usage'); }), ib('skill', 'Skills', () => { closeSide(); openPage('skills'); }), h('span.grow'), ib('phone', 'Devices (Space d)', () => { closeSide(); openPage('devices'); }), ib('gear', 'Settings', () => { closeSide(); openPage('settings'); })));
  for (const c of ['rows', 'status', 'projects', 'settings', 'far', 'peers']) on(c, drawChats); on('active', t => { drawChats(); if (t?.kind === 'chat') setFolder(S.sessions.get(t.key)?.cwd); });
  on('session', m => { if (m.ev.t === 'done' || m.ev.t === 'result') { clearTimeout(tm); tm = setTimeout(() => { late = true; catchUp(); }, 600); } }); on('newmenu', newMenu); on('newin', dir => newChat({ where: dir === 'row' ? 'right' : 'down' }));
  for (const c of ['limits', 'active', 'settings', 'account']) on(c, drawUse); on('session', m => { if (m.ev.t === 'result') askUse(); });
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
function drawChats() { cancelAnimationFrame(cq); cq = requestAnimationFrame(() => {
  if (S.device) return put(chats, farList(closeSide));
  const act = L.activeTab(), by = new Map(), all = myChats().sort((a, b) => b.updated - a.updated), pins = all.filter(s => s.pinned);
  for (const s of all) { if (s.pinned) continue; const k = s.cwd.toLowerCase(); if (!by.has(k)) by.set(k, []); by.get(k).push(s); }
  const row = s => h('div.sess', { class: (act?.key === s.id ? 'on ' : '') + s.status, draggable: false, oncontextmenu: e => { e.preventDefault(); menu(e, chatMenu(s)); } },
    h('button', { title: s.title, onclick: () => { closeSide(); L.open({ kind: 'chat', key: s.id, title: s.title }); }, onauxclick: e => { if (e.button === 1) L.open({ kind: 'chat', key: s.id, title: s.title }, 'side'); } }, h('span.st', s.status === 'waiting' ? '!' : s.status === 'idle' ? '' : h('span.spin')), h('span.t', s.title)),
    h('small', s.status === 'waiting' ? 'needs you' : ago(s.updated)), ib('more', 'More', e => menu(e.currentTarget, chatMenu(s))));
  const proj = p => h('div.sess', { class: act?.kind === 'project' && samePath(act.key, p.path) ? 'on' : '', oncontextmenu: e => { e.preventDefault(); menu(e, projectMenu(p)); } },
    h('button', { title: p.path, onclick: () => { closeSide(); openProject(p); } }, icon('folder'), h('span.t', p.name)), ib('plus', 'New chat in ' + p.name, () => newChat({ cwd: p.path })), ib('more', 'More', e => menu(e.currentTarget, projectMenu(p))));
  const top = S.projects.filter(p => pinnedProject(p.path)), rest = S.projects.filter(p => !pinnedProject(p.path));
  put(chats, top.length || pins.length ? h('section', h('div.dir', 'Pinned'), top.map(proj), pins.map(row)) : null,
    h('section', h('div.dirrow', h('button.dir', { title: 'All projects (Space P)', onclick: () => { closeSide(); emit('openprojects'); } }, 'Projects'), ib('plus', 'New project', () => { closeSide(); createProject(); })), rest.slice(0, 8).map(proj), rest.length > 8 ? h('button.link', { onclick: () => emit('openprojects') }, `All ${S.projects.length} projects`) : null),
    ...(all.length ? [...by.values()].map(list => { const cwd = list[0].cwd, p = S.projects.find(p => samePath(p.path, cwd));
      return h('section', h('button.dir', { title: cwd, onclick: () => p ? openProject(p) : setFolder(cwd), oncontextmenu: e => { e.preventDefault(); menu(e, p ? projectMenu(p) : [{ label: 'New chat here', run: () => newChat({ cwd }) }, { label: 'Make a project with this folder', run: () => createProject([cwd]) }]); } }, p?.name || base(cwd)), list.slice(0, 12).map(row)); }) : [h('p.muted', 'No chats yet.')]));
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
  menu(at, [!e.dir && { label: 'Open here', run: () => openFile(p, { where: 'here' }) }, !e.dir && { label: 'Open beside', run: () => openFile(p, { where: 'right' }) }, { label: 'Mention in chat', run: () => { const c = currentSession()?.cwd; emit('mention', c && p.toLowerCase().startsWith(c.toLowerCase() + '\\') ? p.slice(c.length + 1).replace(/\\/g, '/') : p); } }, e.dir && { label: 'New chat here', run: () => newChat({ cwd: p }) }, e.dir && { label: 'Make a project with this folder', run: () => createProject([p]) }, e.dir && { label: 'New file or folder', run: () => create(at, p) }, null,
    S.vscode && { label: 'Open in VS Code', run: () => api('open', { path: p, how: 'vscode' }) }, !remote && !e.dir && { label: 'Open in browser', run: () => api('open', { path: p, how: 'browser' }) }, !remote && { label: 'Show in File Explorer', run: () => api('open', { path: p, how: 'reveal' }) }, null,
    { label: 'Rename', run: async () => { const r = await dialog({ title: 'Rename', fields: [{ name: 'n', label: 'Name', value: e.name }], ok: 'Rename' }); if (r?.n && r.n !== e.name) { await api('fs', { op: 'rename', path: p, name: r.n }); drawTree(); } } }, { label: 'Move to Recycle Bin', bad: true, run: async () => { if (await dialog({ title: `Move ${e.name} to the Recycle Bin?`, ok: 'Move', bad: true })) { await api('fs', { op: 'trash', path: p }); drawTree(); } } }].filter(x => x !== false && x !== undefined));
}
