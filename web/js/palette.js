// Ctrl+K finds files, chats, text and commands. Space, outside a text box, is the leader key.
import { $, h, api, q, base, folderOf, join, guard, toast, mobile, put } from './util.js';
import { S, on, emit, myChats, saveSetting } from './store.js';
import * as L from './layout.js';
import { openFile, currentSession, nextAccount, pickAccount, parallel } from './chat.js';
import { isClaude } from './providers.js';
import { folder, newChat, plainChat, newMenu, past, chooseFolder, setFolder, toggleSide, toggleFiles } from './explorer.js';
import { openGit } from './git.js';
import { openPage } from './panels.js';
import { newTerm } from './term.js';
import { newWeb } from './web.js';
import { openProjects } from './projects.js';
import { openAgents } from './agents.js';
import { far, openFar, useDevice, deviceMenu, HOME } from './devices.js';
import { help } from './help.js';
import { FX, PATTERNS, pick, parse } from './theme.js';

export const slashIn = t => currentSession() ? emit('slash', t) : toast('Open a chat first.');
const cwd = () => folder || S.home;
export const COMMANDS = [
  ['f', 'Find a file', () => palette()], ['/', 'Search text in files', () => palette('>')], ['n', 'New chat', () => newChat()], ['N', 'New chat without a folder', () => plainChat()], ['p', 'Continue an earlier conversation', past], ['t', 'Terminal', () => newTerm(cwd())], ['w', 'Web page beside this one', () => newWeb('side')], ['m', 'Model of this chat', () => slashIn('/model ')], ['r', 'Effort of this chat', () => slashIn('/effort ')], ['b', 'Parallel chat from this one', () => { const s = currentSession(); return s ? parallel(s.id) : toast('Open a chat first.'); }], ['A', 'Agents of this chat', () => { const s = currentSession(); s ? openAgents(s.id) : toast('Open a chat first.'); }], ['g', 'Git and GitHub', () => openGit(cwd())],
  ['v', 'Split right', () => L.splitActive('row')], ['S', 'Split down', () => L.splitActive('col')], ['q', 'Close tab', () => { const t = L.activeTab(); if (t) return L.close(t.id); }], ['Q', 'Close this window (pane)', () => emit('closepane')], ['e', 'Show or hide the sidebar', () => toggleSide()], ['E', 'Show or hide the files in it', () => toggleFiles()],
  ['h', 'Pane left', () => L.focusDir('h')], ['j', 'Pane below', () => L.focusDir('j')], ['k', 'Pane above', () => L.focusDir('k')], ['l', 'Pane right', () => L.focusDir('l')], [']', 'Next tab', () => L.cycle(1)], ['[', 'Previous tab', () => L.cycle(-1)],
  ['P', 'Projects', openProjects], ['X', 'Select and delete chats', () => emit('pickchats')], ['*', 'Pin or unpin this chat', () => { const s = currentSession(); return s ? api('sessions/' + s.id, { pinned: !s.pinned }, 'PATCH') : toast('Open a chat first.'); }], ['o', 'Open a folder', async () => setFolder(await chooseFolder())], ['u', 'Usage', () => openPage('usage')], ['x', 'Skills', () => openPage('skills')], ['s', 'Settings', () => openPage('settings')], ['a', 'Switch to the next account', () => nextAccount()], ['d', 'Devices', () => openPage('devices')], ['D', 'Switch device', () => deviceMenu($('.dev') || $('#side header'))], ['?', 'All shortcuts', help],
  ['T', 'Next theme', () => { const i = S.themes.findIndex(t => t.id === S.settings.theme), n = S.themes[(i + 1) % S.themes.length]; toast(parse(n.text).name || n.id); return pick(n.id); }],
];

let open;
export function palette(start = '') {
  open?.close(); let items = [], at = 0, my = 0;
  const input = h('input', { type: 'text', value: start, placeholder: 'File, chat or command.  > searches text', 'aria-label': 'Search', autocomplete: 'off', spellcheck: false }), list = h('div.plist', { role: 'listbox' });
  const d = open = h('dialog.palette', input, list);
  const draw = () => { put(list, ...items.map((x, i) => h('button', { class: i === at ? 'on' : '', role: 'option', 'aria-selected': String(i === at), tabIndex: -1, onclick: () => run(i), onpointermove: () => { if (at !== i) { at = i; [...list.children].forEach((c, j) => c.classList.toggle('on', j === i)); } } }, h('span', x.label), h('small', x.hint)))); list.children[at]?.scrollIntoView({ block: 'nearest' }); };
  const run = i => { const x = items[i]; if (!x) return; d.close(); guard(x.run)(); };
  const search = guard(async () => {
    const t = input.value, n = ++my, w = t.toLowerCase().trim(), root = cwd();
    if (t.startsWith('>')) { if (t.length < 3) { items = []; draw(); return; } const r = await api('grep?' + q({ root, q: t.slice(1).trim() })); if (n !== my) return; items = r.map(x => ({ label: x.text, hint: `${x.file}:${x.line}`, run: () => openFile(join(root, x.file), { line: x.line }) })); at = 0; draw(); return; }
    const has = s => !w || w.split(/\s+/).every(p => s.toLowerCase().includes(p));
    const cmds = [...COMMANDS.map(([k, l, r]) => ({ label: l, hint: 'Alt ' + k, run: r })), ...KEYS.filter(k => k[2]).map(([k, l, r]) => ({ label: l, hint: k, run: r })), ...S.themes.map(t => ({ label: 'Theme: ' + (parse(t.text).name || t.id), hint: '', run: () => pick(t.id) })), ...Object.entries(PATTERNS).map(([k, [n]]) => ({ label: 'Background: ' + n, hint: S.settings.pattern?.kind === k ? 'on' : '', run: () => saveSetting('pattern', { ...S.settings.pattern, kind: k }) })), ...FX.map(([k, l]) => ({ label: 'Effect: ' + l, hint: S.settings.effects[k] ? 'on' : 'off', run: () => saveSetting('effects', { ...S.settings.effects, [k]: !S.settings.effects[k] }) })), ...S.settings.accounts.map(a => ({ label: 'Account: ' + a.name, hint: 'its plan answers', run: () => { const c = currentSession(); return pickAccount(a.id, isClaude(c) ? c : null); } })), ...S.peers.map(p => ({ label: 'Device: ' + p.name, hint: S.device === p.id ? 'on show' : 'view only', run: () => useDevice(p.id) })), ...(S.device ? [{ label: 'Device: ' + HOME, hint: 'this computer', run: () => useDevice() }] : [])].filter(c => has(c.label));
    const chats = S.device ? [...far.rows.values()].filter(s => has(s.title + ' ' + s.cwd)).slice(0, 8).map(s => ({ label: s.title, hint: 'view only, ' + folderOf(s), run: () => openFar(s) })) : myChats().filter(s => has(s.title + ' ' + s.cwd)).slice(0, 8).map(s => ({ label: s.title, hint: 'chat, ' + folderOf(s), run: () => L.open({ kind: 'chat', key: s.id, title: s.title }) }));
    items = w ? [...chats, ...cmds] : [...chats, ...cmds.slice(0, COMMANDS.length)]; at = 0; draw();
    if (w) { const f = await api('find?' + q({ root, q: w })).catch(() => []); if (n !== my) return; const fi = f.slice(0, 40).map(p => ({ label: base(p), hint: p, run: () => openFile(join(root, p), { where: 'here' }) })); items = [...fi.slice(0, 6), ...chats, ...cmds, ...fi.slice(6)]; at = 0; draw(); }
  });
  let t; input.oninput = () => { clearTimeout(t); t = setTimeout(search, 60); };
  input.onkeydown = e => { const k = e.ctrlKey && { n: 1, j: 1, p: -1, k: -1 }[e.key] || { ArrowDown: 1, ArrowUp: -1 }[e.key]; if (k) { e.preventDefault(); e.stopPropagation(); at = (at + k + items.length) % (items.length || 1); draw(); } else if (e.key === 'Enter') { e.preventDefault(); run(at); } };
  d.onclick = e => { if (e.target === d) d.close(); }; d.onclose = () => { d.remove(); if (open === d) open = null; }; document.body.append(d); d.showModal(); input.focus(); search();
}
on('palette', () => palette());

let lead, leadT;
const find = k => COMMANDS.find(c => c[0] === k) || COMMANDS.find(c => c[0] === k.toLowerCase());     // Caps Lock still works
const endLead = () => { clearTimeout(leadT); lead?.remove(); lead = null; };
addEventListener('keydown', e => {
  const typing = e.target.closest?.('input,textarea,select,[contenteditable],.monaco-editor,.xterm,dialog');
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key === 'k') { e.preventDefault(); e.stopPropagation(); palette(); return; }
  // Alt with any leader key works everywhere, even while typing. A terminal keeps its own Alt keys, except h j k l.
  if (e.altKey && !e.ctrlKey && !e.metaKey && !e.target.closest?.('dialog') && (!e.target.closest?.('.xterm') || 'hjkl'.includes(e.key))) { const c = e.key.length === 1 && find(e.key); if (c) { e.preventDefault(); e.stopPropagation(); endLead(); if (!e.repeat) guard(async () => c[2]())(); } return; }
  if (lead) { if (e.key === 'Shift') return; e.preventDefault(); e.stopPropagation(); const c = find(e.key); endLead(); if (c) guard(async () => c[2]())(); return; }
  if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
  // On the start screen and in an empty tab the keys shown there work by themselves.
  if ((L.activeTab()?.kind ?? 'blank') === 'blank' && !e.repeat && e.key !== ' ' && find(e.key)) { e.preventDefault(); guard(async () => find(e.key)[2]())(); return; }
  if (e.key === ' ' && !e.target.closest?.('.asking,button:focus-visible,summary:focus-visible,a:focus-visible')) { e.preventDefault(); e.target.blur?.(); leader(); }
  else if (e.key === 'i' || e.key === 'a') { const t = L.activeTab(); if (t?.kind === 'chat') { e.preventDefault(); L.viewOf(t.id).focus(); } }
}, true);
/** Filled by keys.js: [what to press, what it does, run] */
export const KEYS = [];
export function leader() { endLead(); lead = h('div.which', { role: 'menu', 'aria-label': 'Leader keys' }, COMMANDS.map(([k, l, r]) => h('button', { onclick: () => { endLead(); guard(async () => r())(); } }, h('kbd', k), l)), h('small.muted.whole', 'Alt with any of these works while you are typing. Ctrl+H lists every shortcut.'), h('small.muted.whole', KEYS.map(([c, l]) => `${c} ${l.toLowerCase()}`).join(',  '))); document.body.append(lead); leadT = setTimeout(endLead, 6000); }
addEventListener('pointerdown', e => { if (lead && !lead.contains(e.target)) endLead(); }, true);
