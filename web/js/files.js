// Files of a chat on the device you hold: downloading one, and the list of what a chat made (server/made.py).
import { h, ib, api, q, base, dialog, toast, guard, ago, size, home, rawUrl, remote, menu } from './util.js';
import { S } from './store.js';
import { openFile } from './chat.js';
import { deviceName } from './devices.js';

/** Whether files are on another machine than this page. */
export const afar = remote || !['127.0.0.1', 'localhost'].includes(location.hostname);
const link = (url, name) => { const a = h('a', { href: url, download: name }); document.body.append(a); a.click(); a.remove(); };
/** Saves one file here: {name, size, url}. The browser streams it to disk, so its size does not matter to the page. */
export const save = guard(async f => {
  if (!f.url) return toast(`${f.name} is ${size(f.size)}, too big to download here.`, true);
  if (/^https?:/i.test(f.url) && new URL(f.url).origin !== location.origin) return void window.open(f.url, '_blank', 'noopener');      // a browser would leave the page for it
  if (window.pywebview && !window.pywebview.api?.saves) return toast('Close the Parachute window and open it again once. Downloads work after that.', true);
  if (!navigator.standalone) return link(f.url, f.name);
  // An iPhone app from the Home Screen has no download bar. Its share sheet can save to Files; it opens only from a fresh tap.
  if (!navigator.canShare || f.size > 1e8) return void window.open(f.url, '_blank');
  toast('Fetching ' + f.name); const r = await fetch(f.url); if (!r.ok) throw new Error('The file could not be fetched.');
  const file = new File([await r.blob()], f.name, { type: r.headers.get('Content-Type')?.split(';')[0] || 'application/octet-stream' });
  if (!navigator.canShare({ files: [file] })) return void window.open(f.url, '_blank');
  if (await dialog({ title: f.name, text: `${size(file.size)}, ready. Choose “Save to Files” on the next sheet to keep it.`, ok: 'Save or share' })) await navigator.share({ files: [file] }).catch(e => { if (e.name !== 'AbortError') throw e; });
});

const far = (sid, of) => home(`peers/${S.device}/chats/${sid}/files?` + q({ of })), near = sid => api(`sessions/${sid}/files`);
const farUrl = u => u && u.replace(/^\/raw\//, `/raw-of/${S.device}/`);
const made = (sid, away) => away ? far(sid, '') : near(sid), link1 = (f, away) => ({ ...f, url: away ? farUrl(f.save) : rawUrl(f.save) });
/** A file as a small box: its name opens it, the arrow downloads it. The address is asked for at the click, since one from before a restart is dead. */
const box = (f, sid, away) => h('span.gotfile', away ? h('span', { title: f.path }, f.name) : h('button.link', { title: f.path, onclick: () => openFile(f.path) }, f.name), h('small.muted', size(f.size)),
  ib('down', 'Download ' + f.name, guard(async () => { const now = (await made(sid, away)).find(x => x.path === f.path); return now ? save(link1(now, away)) : toast(`${f.name} is no longer there.`, true); })));
const NAMED = /`([^`\n]{3,260})`|(!?)\[[^\]\n]*\]\(<?([^()<>\n]{3,260}?)>?\)/g, DOC = /\.(docx?|xlsx?|pptx?|pdf|csv|tsv|zip|7z|t?gz|html?|png|jpe?g|gif|webp|svg|bmp|ico|mp4|webm|mov|mp3|wav|m4a|ogg|flac|epub|ttf|otf|stl|glb)$/i;
const plain = p => { try { p = decodeURIComponent(p); } catch { /* a real % */ } return p.replace(/^file:\/+/i, '').replace(/[\\/]+/g, '\\').toLowerCase(); };
/** What a turn may have made: files Claude wrote, and documents and pictures it names in a reply. A picture shown in the reply has its own button. */
export function maker(sid, away) {
  let got = new Set(), shown = new Set(), wants = [], t = 0;
  const fill = async () => {
    t = 0; const todo = wants.splice(0), all = await made(sid, away).catch(() => []);
    for (const [el, set] of todo) { const hit = all.filter(f => set.has(plain(f.path))); el.replaceChildren(...hit.slice(0, 6).map(f => box(f, sid, away)), ...(hit.length > 6 ? [h('button.link', { onclick: () => chatFiles(sid, away) }, `${hit.length - 6} more`)] : [])); }
  };
  return {
    wrote: p => got.add(plain(p)), forget() { got = new Set(); shown = new Set(); },
    said(text, abs) { for (const m of text.matchAll(NAMED)) { const p = (m[1] || m[3]).trim(); if (m[2]) shown.add(plain(abs(p))); else if (DOC.test(p)) got.add(plain(abs(p))); } },
    /** The files of the turn that ends here. They are looked up together, once for a whole chat being opened. */
    row() { const set = new Set([...got].filter(p => !shown.has(p))); this.forget(); if (!set.size) return null; const el = h('div.gotfiles'); wants.push([el, set]); t ||= setTimeout(fill, 60); return el; },
    /** Reads older messages without mixing them with the turn that is going on. */
    apart(f) { const was = [got, shown]; this.forget(); try { return f(); } finally { [got, shown] = was; } },
  };
}
/** A file named in a chat of a computer that only shows its chats. */
export const farFile = guard(async (sid, target, at) => {
  const got = await far(sid, target);
  if (!got.length) return toast(`That file is on ${deviceName()}. Only files made in this chat can be downloaded from there.`);
  menu(at, got.map(f => ({ label: 'Download ' + f.name, hint: size(f.size), run: () => save({ ...f, url: farUrl(f.save) }) })));
});
/** Everything a chat made. `away`: a chat on a computer that only shows its chats. */
export const chatFiles = guard(async (sid, away) => {
  const got = await made(sid, away);
  const d = h('dialog.wide', h('h2', 'Files from this chat'), got.length ? h('div.made', got.map(f => h('div.srow', h('div', away ? h('b', f.name) : h('button.link', { title: f.path, onclick: () => { d.close(); openFile(f.path); } }, f.name), h('small.muted', `${size(f.size)}, ${ago(f.time)}`)),
    h('button', { disabled: !f.save, title: f.save ? '' : 'Too big to download', onclick: () => save(link1(f, away)) }, f.save ? 'Download' : 'Too big')))) : h('p.muted', 'Claude has not made any files here yet.'),
    h('div.row', h('span.grow'), h('button', { onclick: () => d.close() }, 'Close')));
  d.onclick = e => { if (e.target === d) d.close(); }; d.onclose = () => d.remove(); document.body.append(d); d.showModal();
});
