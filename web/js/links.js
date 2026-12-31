// Opens the files that chats, reports and documents link to. util.js marks the links; one listener here serves them all.
import { api, q, menu, guard, base, toast } from './util.js';
import { S, emit } from './store.js';
import * as L from './layout.js';
import { openFile, currentSession } from './chat.js';
import { folder, toggleSide, toggleFiles } from './explorer.js';
import { farFile } from './files.js';

function open(f, where) {
  if (!f.dir) return openFile(f.path, { line: f.line, where });
  toggleFiles(true); emit('folder', f.path); toggleSide(true);
}
/** Opens what a link names. When several files fit, it asks which. */
export const openLink = guard(async (target, from, where, at) => {
  const r = await api('locate?' + q({ target, base: from }));
  if (r.choices) return menu(at, [{ head: 'Which one?' }, ...r.choices.map(c => ({ label: base(c.path), hint: c.name, run: () => open(c, where) }))]);
  return open(r, where);
});
const slug = s => s.toLowerCase().trim().replace(/[^\p{L}\p{N}\s_-]/gu, '').replace(/\s/g, '-');

function click(e) {
  const x = e.target.closest?.('[data-file], .md a[href^="#"]'); if (!x || e.button > 1) return;
  e.preventDefault();
  if (x.dataset.file && x.closest('[data-away]')) return farFile(x.closest('[data-far]').dataset.far, x.dataset.file, e.clientX ? { clientX: e.clientX, clientY: e.clientY } : x);
  if (!x.dataset.file) {                                  // a heading of the same page
    let to = x.getAttribute('href').slice(1); try { to = decodeURIComponent(to); } catch { /* as it is */ }
    return [...x.closest('.md').querySelectorAll('h1,h2,h3,h4,h5,h6')].find(t => slug(t.textContent) === to.toLowerCase())?.scrollIntoView({ block: 'start' });
  }
  const sid = x.closest('[data-sid]')?.dataset.sid, doc = !!x.closest('.doc');
  const from = x.closest('[data-cwd]')?.dataset.cwd || S.sessions.get(sid)?.cwd || currentSession()?.cwd || folder || S.home;
  const r = x.getBoundingClientRect();
  openLink(x.dataset.file, from, doc ? 'here' : 'side', e.clientX ? { clientX: e.clientX, clientY: e.clientY } : { clientX: r.left, clientY: r.bottom });
}
document.addEventListener('click', click); document.addEventListener('auxclick', click);
document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.matches?.('code[data-file]')) click(e); });
