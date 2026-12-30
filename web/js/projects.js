// Projects: shared instructions and reference files for a set of chats.
import { h, put, api, q, ib, menu, dialog, toast, guard, size, base, ago, touch } from './util.js';
import { S, on } from './store.js';
import * as L from './layout.js';
import { openFile } from './chat.js';
import { newChat, chooseFolder, setFolder } from './explorer.js';

export const openProjects = () => L.open({ kind: 'projects', key: 'projects', title: 'Projects' }, 'here');
on('openprojects', openProjects);
const openProject = p => { setFolder(p.path); return L.open({ kind: 'project', key: p.path, title: p.name }, 'here'); };

L.register('projects', { icon: 'folder', open(tab, el) {
  const b = h('div.page'); el.append(b);
  const load = guard(async () => { const list = await api('projects'); put(b, h('div.row', h('h1', 'Projects'), h('span.grow'), h('button.primary', { onclick: create }, 'New project')), h('p.muted', 'Give a set of chats the same instructions and reference files.'),
    h('section', list.map(p => { const n = [...S.sessions.values()].filter(s => s.cwd.toLowerCase() === p.path.toLowerCase()); return h('div.srow', h('button.pname', { onclick: () => openProject(p) }, h('b', p.name), h('p.muted', n.length ? `${n.length} chat${n.length > 1 ? 's' : ''}, last ${ago(Math.max(...n.map(s => s.updated)))}` : 'No chats yet')), h('button', { onclick: () => newChat({ cwd: p.path }) }, 'New chat')); }), !list.length && h('p.muted', 'None yet. They are kept in Documents, Parachute Projects.'))); });
  const create = guard(async () => { const r = await dialog({ title: 'New project', fields: [{ name: 'n', label: 'Name' }], ok: 'Create' }); if (r?.n.trim()) openProject(await api('projects', { op: 'create', name: r.n })); });
  load(); return { show: load };
} });

L.register('project', { icon: 'folder', open(tab, el) {
  const path = tab.key, b = h('div.page'), ins = h('textarea', { rows: 9, 'aria-label': 'Instructions', placeholder: 'What should Claude always know or do in this project?' }), saved = h('small.muted'); let p, t; el.append(b);
  const up = async o => { p = await api('projects', { op: 'update', path, ...o }); };
  ins.oninput = () => { saved.textContent = ''; clearTimeout(t); t = setTimeout(guard(async () => { await up({ instructions: ins.value }); saved.textContent = 'Saved'; }), 600); };
  const read = f => new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result.split(',')[1] || ''); r.onerror = () => rej(new Error('Could not read ' + f.name)); r.readAsDataURL(f); });
  const add = guard(async files => { for (const f of files) { if (f.size > 40e6) { toast(f.name + ' is over 40 MB. Link its folder instead.', true); continue; } p = await api('projects', { op: 'add', path, name: f.name, data: await read(f) }); } draw(); });
  const pickFiles = () => { const i = h('input', { type: 'file', multiple: true }); i.onchange = () => add([...i.files]); i.click(); };
  function draw() {
    const chats = [...S.sessions.values()].filter(s => s.cwd.toLowerCase() === path.toLowerCase()).sort((x, y) => y.updated - x.updated);
    put(b, h('div.row', h('h1', p.name), ib('edit', 'Rename', guard(async () => { const r = await dialog({ title: 'Rename project', fields: [{ name: 'n', label: 'Name', value: p.name }], ok: 'Rename' }); if (r) { await up({ name: r.n }); L.retitle(tab.id, p.name); draw(); } })), h('span.grow'), h('button.primary', { onclick: () => newChat({ cwd: path }) }, 'New chat')),
      h('section', h('div.row', h('h2', 'Instructions'), saved), ins), h('section', h('div.row', h('h2', 'Reference files'), h('span.grow'), h('button', { onclick: pickFiles }, 'Add files')), h('p.muted', 'Claude knows what is here and opens a file when it needs it, so files cost nothing until they are read. Changes apply to new chats.'),
        p.files.map(f => h('div.srow', h('button.pname', { onclick: () => openFile(f.path) }, f.name), h('small.muted', size(f.size)), ib('trash', 'Move to the Recycle Bin', guard(async () => { if (await dialog({ title: `Move ${f.name} to the Recycle Bin?`, ok: 'Move', bad: true })) { await api('fs', { op: 'trash', path: f.path }); await load(); } })))), !p.files.length && h('p.drop', touch.matches ? 'None yet.' : 'Drop files here.')),
      h('section', h('div.row', h('h2', 'Linked folders'), h('span.grow'), h('button', { onclick: guard(async () => { const f = await chooseFolder(); if (f) { await up({ folders: [...new Set([...p.folders, f])] }); draw(); } }) }, 'Link a folder')), h('p.muted', 'Code or documents that stay where they are. Claude can read and edit them from this project.'), p.folders.map(f => h('div.srow', h('div', h('b', base(f)), h('p.muted', f)), h('button', { onclick: guard(async () => { await up({ folders: p.folders.filter(x => x !== f) }); draw(); }) }, 'Unlink')))),
      h('section', h('h2', 'Chats'), chats.map(s => h('button.lrow', { onclick: () => L.open({ kind: 'chat', key: s.id, title: s.title }) }, h('span', s.title), h('small.muted', ago(s.updated)))), !chats.length && h('p.muted', 'None yet.')));
  }
  el.ondragover = e => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); el.classList.add('dropping'); } }; el.ondragleave = () => el.classList.remove('dropping'); el.ondrop = e => { el.classList.remove('dropping'); if (e.dataTransfer.files.length) { e.preventDefault(); add([...e.dataTransfer.files]); } };
  const load = guard(async () => { p = await api('projects?' + q({ path })); if (document.activeElement !== ins) ins.value = p.instructions; draw(); }), off = on('rows', () => { if (p && !el.hidden && !b.contains(document.activeElement)) draw(); });
  load(); return { show: () => { if (p) load(); }, close: off };
} });
