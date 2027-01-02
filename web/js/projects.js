// Projects: shared instructions and reference files for a set of chats.
import { h, put, api, q, ib, dialog, toast, guard, size, base, ago, touch, samePath, remote } from './util.js';
import { S, on, emit, myChats, saveSetting } from './store.js';
import * as L from './layout.js';
import { openFile } from './chat.js';
import { pickFile } from './pictures.js';
import { ready, nameOf, modelsOf } from './providers.js';
import { newChat, chooseFolder, setFolder, folder } from './explorer.js';

export const openProjects = () => L.open({ kind: 'projects', key: 'projects', title: 'Projects' }, 'here');
on('openprojects', openProjects);
export const pinnedProject = p => S.settings.pinned_projects.some(x => samePath(x, p));
/** Makes a project, with these folders linked, and opens it. */
export const createProject = guard(async (folders = []) => {
  const r = await dialog({ title: 'New project', text: folders.length ? `Linked to ${folders.map(base).join(', ')}.` : 'Choose its folders on the next page.', fields: [{ name: 'n', label: 'Name', value: folders[0] ? base(folders[0]) : '' }], ok: 'Create' });
  if (r?.n.trim()) openProject(await api('projects', { op: 'create', name: r.n, folders }));
});
export const projectMenu = p => [{ label: 'Open', run: () => openProject(p) }, { label: 'New chat', run: () => newChat({ cwd: p.path }) },
  { label: pinnedProject(p.path) ? 'Unpin' : 'Pin to the top', run: () => saveSetting('pinned_projects', pinnedProject(p.path) ? S.settings.pinned_projects.filter(x => !samePath(x, p.path)) : [...S.settings.pinned_projects, p.path]) },
  { label: 'Link a folder', run: async () => { const f = await chooseFolder(); if (!f) return; const v = await api('projects?' + q({ path: p.path })); if (!v.folders.some(x => samePath(x.path, f))) await api('projects', { op: 'update', path: p.path, folders: [...v.folders, { path: f, access: 'edit' }] }); openProject(p); } },
  !remote && null, !remote && { label: 'Show in File Explorer', run: () => api('open', { path: p.path, how: 'reveal' }) }, null, { label: 'Delete project', bad: true, run: () => deleteProject(p) }].filter(x => x !== false);
const within = (c, root) => samePath(c, root) || c.toLowerCase().replace(/\//g, '\\').startsWith(root.toLowerCase().replace(/\//g, '\\').replace(/\\$/, '') + '\\');
/** The project's own folder goes to the Recycle Bin; linked folders stay, and its chats are archived, not deleted. */
export const deleteProject = guard(async p => {
  const n = [...S.sessions.values()].filter(s => !s.archived && within(s.cwd, p.path)).length;
  if (!await dialog({ title: `Delete the project ${p.name}?`, text: `Its instructions and reference files go to the Recycle Bin. Linked folders are not touched.${n ? ` Its ${n} chat${n > 1 ? 's are' : ' is'} archived: hidden, with the record kept.` : ''}`, ok: 'Delete', bad: true })) return;
  await api('projects', { op: 'delete', path: p.path });
  if (pinnedProject(p.path)) await saveSetting('pinned_projects', S.settings.pinned_projects.filter(x => !samePath(x, p.path)));
  for (const t of L.allTabs().filter(t => t.kind === 'project' && samePath(t.key, p.path))) await L.close(t.id);
  if (folder && within(folder, p.path)) setFolder(S.home);
  S.projects = S.projects.filter(x => !samePath(x.path, p.path)); emit('projectsgone'); toast(`Deleted ${p.name}`);
});
export const openProject = p => { setFolder(p.path); return L.open({ kind: 'project', key: p.path, title: p.name }, 'here'); };

L.register('projects', { icon: 'folder', open(tab, el) {
  const b = h('div.page'); el.append(b);
  const load = guard(async () => { const list = await api('projects'); put(b, h('div.row', h('h1', 'Projects'), h('span.grow'), h('button.primary', { onclick: () => createProject() }, 'New project')), h('p.muted', 'Give a set of chats the same instructions, reference files and folders.'),
    h('section', list.sort((x, y) => pinnedProject(y.path) - pinnedProject(x.path)).map(p => { const n = myChats().filter(s => s.cwd.toLowerCase() === p.path.toLowerCase()); return h('div.srow', h('button.pname', { onclick: () => openProject(p) }, h('b', p.name), h('p.muted', n.length ? `${n.length} chat${n.length > 1 ? 's' : ''}, last ${ago(Math.max(...n.map(s => s.updated)))}` : 'No chats yet')), ib('pin', pinnedProject(p.path) ? 'Unpin' : 'Pin to the top', () => projectMenu(p)[2].run(), pinnedProject(p.path) ? 'on' : ''), h('button', { onclick: () => newChat({ cwd: p.path }) }, 'New chat')); }), !list.length && h('p.muted', 'None yet. They are kept in Documents, Parachute Projects.'))); });
  const offs = ['settings', 'projectsgone'].map(k => on(k, () => { if (!el.hidden) load(); })); load(); return { show: load, close: () => offs.forEach(f => f()) };
} });

L.register('project', { icon: 'folder', open(tab, el) {
  const path = tab.key, b = h('div.page'), ins = h('textarea', { rows: 9, 'aria-label': 'Instructions', placeholder: 'What should Claude always know or do in this project?' }), saved = h('small.muted'); let p, t; el.append(b);
  const up = async o => { p = await api('projects', { op: 'update', path, ...o }); };
  ins.oninput = () => { saved.textContent = ''; clearTimeout(t); t = setTimeout(guard(async () => { await up({ instructions: ins.value }); saved.textContent = 'Saved'; }), 600); };
  const read = f => new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result.split(',')[1] || ''); r.onerror = () => rej(new Error('Could not read ' + f.name)); r.readAsDataURL(f); });
  const add = guard(async files => { for (const f of files) { if (f.size > 40e6) { toast(f.name + ' is over 40 MB. Link its folder instead.', true); continue; } p = await api('projects', { op: 'add', path, name: f.name, data: await read(f) }); } draw(); });
  /** The project's exception from the settings: a provider, and with it a model and an effort. */
  function start() {
    const s = p.start || {}, m = s.provider && modelsOf(s.provider).find(x => x.value === s.model), closed = p.only || p.folders.some(f => f.access === 'read'), set = guard(async o => { await up({ start: o }); draw(); });
    const pick = (label, opts, v, run) => h('select', { 'aria-label': label, onchange: e => run(e.target.value) }, opts.map(([k, n]) => h('option', { value: k, selected: k === (v || '') }, n)));
    return [h('div.row.wrap', h('div.seg', [['', 'As in Settings'], ...ready().filter(x => x !== 'gemini' || !closed).map(x => [x, nameOf(x)])].map(([k, n]) => h('button', { class: (s.provider || '') === k ? 'on' : '', 'aria-pressed': String((s.provider || '') === k), onclick: () => set(k ? { provider: k } : {}) }, n))),
      s.provider && pick('Model', [['', 'Its default model'], ...modelsOf(s.provider).map(x => [x.value, x.displayName])], s.model, v => set({ provider: s.provider, model: v })), s.provider && m?.supportedEffortLevels?.length ? pick('Effort', [['', 'Its default effort'], ...m.supportedEffortLevels.map(x => [x, x + ' effort'])], s.effort, v => set({ ...s, effort: v })) : null),
      closed && ready().length > 1 ? h('p.muted', 'Claude can use the permitted folders. ChatGPT can answer without project files. Gemini is unavailable.') : null];
  }
  const pickFiles = async () => add(await pickFile({ accept: '' }));
  function draw() {
    const chats = myChats().filter(s => s.cwd.toLowerCase() === path.toLowerCase()).sort((x, y) => y.updated - x.updated);
    put(b, h('div.row', h('h1', p.name), ib('edit', 'Rename', guard(async () => { const r = await dialog({ title: 'Rename project', fields: [{ name: 'n', label: 'Name', value: p.name }], ok: 'Rename' }); if (r) { await up({ name: r.n }); L.retitle(tab.id, p.name); draw(); } })), h('span.grow'), h('button.primary', { onclick: () => newChat({ cwd: path }) }, 'New chat')),
      h('section', h('div.row', h('h2', 'Instructions'), saved), ins), h('section', h('div.row', h('h2', 'Reference files'), h('span.grow'), h('button', { onclick: pickFiles }, 'Add files')), h('p.muted', 'Claude knows what is here and opens a file when it needs it, so files cost nothing until they are read. Changes apply to new chats.'),
        p.files.map(f => h('div.srow', h('button.pname', { onclick: () => openFile(f.path) }, f.name), h('small.muted', size(f.size)), ib('trash', 'Move to the Recycle Bin', guard(async () => { if (await dialog({ title: `Move ${f.name} to the Recycle Bin?`, ok: 'Move', bad: true })) { await api('fs', { op: 'trash', path: f.path }); await load(); } })))), !p.files.length && h('p.drop', touch.matches ? 'None yet.' : 'Drop files here.')),
      h('section', h('div.row', h('h2', 'Folder access'), h('span.grow'), h('button', { onclick: guard(async () => { const f = await chooseFolder(); if (f && !p.folders.some(x => samePath(x.path, f))) { await up({ folders: [...p.folders, { path: f, access: 'edit' }] }); draw(); } }) }, 'Link a folder')),
        h('p.muted', 'Code or documents that stay where they are. A newly linked folder reaches a chat when it next starts.'),
        h('div.srow', h('div', h('b', 'This project’s own folder'), h('p.muted', path)), h('small.muted', 'Can edit')),
        p.folders.map((f, i) => h('div.srow', h('div', h('b', base(f.path)), h('p.muted', f.path)),
          h('div.seg', [['edit', 'Can edit'], ['read', 'Read only']].map(([k, n]) => h('button', { class: f.access === k ? 'on' : '', 'aria-pressed': String(f.access === k), onclick: guard(async () => { await up({ folders: p.folders.map((x, j) => j === i ? { ...x, access: k } : x) }); draw(); }) }, n))),
          h('button', { onclick: guard(async () => { await up({ folders: p.folders.filter(x => x !== f) }); draw(); }) }, 'Unlink'))),
        h('div.srow', h('div', h('b', 'Only these folders'), h('p.muted', p.only ? 'Claude’s file tools are blocked everywhere else.' : 'Off: Claude may ask to use other folders.')), h('label.switch', h('input', { type: 'checkbox', checked: p.only, 'aria-label': 'Only these folders', onchange: guard(async e => { await up({ only: e.target.checked }); draw(); }) }))),
        p.only || p.folders.some(f => f.access === 'read') ? h('p.muted', 'Terminal commands can reach any folder, so in this project each one asks you first.') : null),
      S.providers && 'start' in p ? h('section', h('h2', 'Model'), h('p.muted', 'What new chats in this project start with. Settings decide otherwise.'), start()) : null,
      h('section', h('h2', 'Chats'), chats.map(s => h('button.lrow', { onclick: () => L.open({ kind: 'chat', key: s.id, title: s.title }) }, h('span', s.title), h('small.muted', ago(s.updated)))), !chats.length && h('p.muted', 'None yet.')), h('section', h('div.row', h('span.grow'), h('button.bad', { onclick: () => deleteProject(p) }, 'Delete project'))));
  }
  el.ondragover = e => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); el.classList.add('dropping'); } }; el.ondragleave = () => el.classList.remove('dropping'); el.ondrop = e => { el.classList.remove('dropping'); if (e.dataTransfer.files.length) { e.preventDefault(); add([...e.dataTransfer.files]); } };
  const load = guard(async () => { p = await api('projects?' + q({ path })); if (document.activeElement !== ins) ins.value = p.instructions; draw(); }), off = on('rows', () => { if (p && !el.hidden && !b.contains(document.activeElement)) draw(); });
  load(); return { show: () => { if (p) load(); }, close: off };
} });
