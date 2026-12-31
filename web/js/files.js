// Files of a chat on the device you hold: downloading one, and the list of what a chat made (server/made.py).
import { h, api, q, dialog, toast, guard, ago, size, home, rawUrl, remote, menu } from './util.js';
import { S } from './store.js';
import { openFile } from './chat.js';
import { deviceName } from './devices.js';

/** Whether files are on another machine than this page. On the computer itself there is nothing to download. */
export const afar = remote || !['127.0.0.1', 'localhost'].includes(location.hostname);
const link = (url, name) => { const a = h('a', { href: url, download: name }); document.body.append(a); a.click(); a.remove(); };
/** Saves one file here: {name, size, url}. The browser streams it to disk, so its size does not matter to the page. */
export const save = guard(async f => {
  if (!f.url) return toast(`${f.name} is ${size(f.size)}, too big to download here.`, true);
  if (window.pywebview && !window.pywebview.api?.saves) return toast('Close the Parachute window and open it again once. Downloads work after that.', true);
  if (!navigator.standalone) return link(f.url, f.name);
  // An iPhone app from the Home Screen has no download bar. Its share sheet can save to Files; it opens only from a fresh tap.
  if (!navigator.canShare || f.size > 1e8) return void window.open(f.url, '_blank');
  toast('Fetching ' + f.name); const r = await fetch(f.url); if (!r.ok) throw new Error('The file could not be fetched.');
  const file = new File([await r.blob()], f.name, { type: r.headers.get('Content-Type')?.split(';')[0] || 'application/octet-stream' });
  if (!navigator.canShare({ files: [file] })) return void window.open(f.url, '_blank');
  if (await dialog({ title: f.name, text: `${size(f.size)}, ready. Choose “Save to Files” on the next sheet to keep it.`, ok: 'Save or share' })) await navigator.share({ files: [file] }).catch(e => { if (e.name !== 'AbortError') throw e; });
});

const far = (sid, of) => home(`peers/${S.device}/chats/${sid}/files?` + q({ of })), near = sid => api(`sessions/${sid}/files`);
const farUrl = u => u && u.replace(/^\/raw\//, `/raw-of/${S.device}/`);
/** A file named in a chat of a computer that only shows its chats. */
export const farFile = guard(async (sid, target, at) => {
  const got = await far(sid, target);
  if (!got.length) return toast(`That file is on ${deviceName()}. Only files made in this chat can be downloaded from there.`);
  menu(at, got.map(f => ({ label: 'Download ' + f.name, hint: size(f.size), run: () => save({ ...f, url: farUrl(f.save) }) })));
});
/** Everything a chat made. `away`: a chat on a computer that only shows its chats. */
export const chatFiles = guard(async (sid, away) => {
  const got = away ? await far(sid, '') : await near(sid);
  const d = h('dialog.wide', h('h2', 'Files from this chat'), got.length ? h('div.made', got.map(f => h('div.srow', h('div', away ? h('b', f.name) : h('button.link', { title: f.path, onclick: () => { d.close(); openFile(f.path); } }, f.name), h('small.muted', `${size(f.size)}, ${ago(f.time)}`)),
    (away || afar) && h('button', { disabled: !f.save, title: f.save ? '' : 'Too big to download', onclick: () => save({ ...f, url: away ? farUrl(f.save) : rawUrl(f.save) }) }, f.save ? 'Download' : 'Too big')))) : h('p.muted', 'Claude has not made any files here yet.'),
    h('div.row', h('span.grow'), h('button', { onclick: () => d.close() }, 'Close')));
  d.onclick = e => { if (e.target === d) d.close(); }; d.onclose = () => d.remove(); document.body.append(d); d.showModal();
});
