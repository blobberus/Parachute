// Ctrl+H: every shortcut on one page, and /commands: what Parachute answers itself. The lists are the ones the keys themselves run from, so they cannot go out of date.
import { h, put, guard } from './util.js';
import { on } from './store.js';
import { currentSession } from './chat.js';
import { COMMANDS, KEYS, slashIn } from './palette.js';
import { COMMANDS as SLASH, can } from './slash.js';

const OTHER = [['Enter', 'Send. Shift+Enter starts a new line'], ['Enter while Claude works', 'Queue it: sent when the turn ends'], ['Ctrl+Enter', 'Send at once, without queueing. In an empty box: send what is queued'], ['Esc', 'Leave the message box, or close what is open. It never stops Claude: press the Stop button for that'], ['Up', 'Your earlier messages, in an empty box. A queued one comes back for editing first'], ['Hold Ctrl+Space', 'Dictate, then let go'], ['Tap Ctrl+Space', 'Dictate hands-free; tap again to finish'], ['@', 'Mention a file'], ['i', 'Back to the message box'], ['Ctrl+S', 'Save the file'], ['Middle click', 'Close a tab, or open a chat beside'], ['Right-click', 'What can be done with a chat, tab, file or link']];
/** The slash commands. One that does not work in the chat in front says why. Pressing one types it there. */
const typed = () => { const r = currentSession(); return Object.entries(SLASH).map(([k, x]) => can(x, r) ? ['/' + k, x.hint, () => slashIn(`/${k}${x.items || x.arg ? ' ' : ''}`)] : ['/' + k, x.none]); };
const SKILLS = 'Your skills and Claude Code’s own commands work there too.';
let open;
export function help() { sheet('Shortcuts', group => [group('Anywhere', null, KEYS), group('Space, then', 'Or Alt with the same key, which also works while you type.', COMMANDS), group('In a chat', null, OTHER), group('Type in the message box', SKILLS, typed())]); }
on('commands', () => sheet('Commands', group => [group('Type in the message box', SKILLS, typed())]));

function sheet(title, groups) {
  if (open) return open.close();
  const list = h('div.helps'), find = h('input', { type: 'search', placeholder: 'Filter', 'aria-label': 'Filter ' + title.toLowerCase(), oninput: () => draw() });
  const d = open = h('dialog.help', { 'aria-label': title }, h('div.row', h('h2.grow', title), h('button', { onclick: () => d.close() }, 'Close')), find, list);
  const draw = () => {
    const w = find.value.toLowerCase(), group = (title, about, rows) => { const hit = rows.filter(r => (r[0] + ' ' + r[1]).toLowerCase().includes(w)); return hit.length ? h('section', h('h3', title), about && h('p.muted', about), hit.map(([k, l, run]) => h(run ? 'button.hrow' : 'div.hrow', run ? { onclick: () => { d.close(); guard(async () => run())(); } } : null, h('kbd', k), h('span', l)))) : null; };
    const all = groups(group);
    put(list, all.some(Boolean) ? h('div', all) : h('p.muted', 'Nothing matches.'));
  };
  d.onkeydown = e => { if (e.ctrlKey && e.key.toLowerCase() === 'h') { e.preventDefault(); d.close(); } };
  d.onclick = e => { if (e.target === d) d.close(); }; d.onclose = () => { d.remove(); open = null; };
  document.body.append(d); draw(); d.showModal(); find.focus();
}
