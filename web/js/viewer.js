// Opens any file in the form that suits it, beside whatever else is open.
import { h, api, q, ib, icon, md, roomy, menu, dialog, toast, guard, size, base, touch, put, fileLinks, every, rawUrl } from './util.js';
import { save as keep, afar } from './files.js';
import { S, on, emit } from './store.js';
import * as L from './layout.js';
import { offer, dismiss } from './ask.js';
import { codeView, monacoReady } from './editor.js';
import { slidesView } from './slides.js';

const up = p => p.replace(/[^\\/]+$/, '');
const RENDERED = { markdown: 1, html: 1, table: 1, notebook: 1 };
export async function openExternal(path, how, line) { await api('open', { path, how, line }); }

L.register('file', { icon: 'file', open(tab, el) {
  const bar = h('div.vbar'), body = h('div.vbody'); el.append(bar, body);
  let f, ed, sub, mode, dirty = false, saving = false, dead = false, stale = false;
  const setDirty = d => { dirty = d; L.retitle(tab.id, base(tab.path), d); };

  const load = guard(async () => {
    f = await api('file?' + q({ path: tab.path })); if (dead) return; f.raw = rawUrl(f.raw); f.save = rawUrl(f.save ?? f.raw);
    if (f.kind === 'folder') { emit('folder', f.path); L.close(tab.id); return; }
    mode ||= RENDERED[f.kind] && !tab.line ? 'view' : 'code'; await draw();
  });
  function tools() {
    const text = f.text != null, p = tab.path, away = afar;
    put(bar, h('span.path', { title: p }, p), h('span.grow'), stale && h('button.warn', { onclick: async () => { stale = false; setDirty(false); await load(); } }, 'Changed on disk. Reload'),
      f.kind === 'image' && h('button', { onclick: () => emit('picture', f.raw) }, 'Circle for Claude'),
      RENDERED[f.kind] && h('div.seg', ['view', 'code'].map(m => h('button', { class: mode === m ? 'on' : '', onclick: guard(async () => { if (mode === m) return; if (ed) f.text = ed.value(); mode = m; await draw(); }) }, m === 'view' ? 'Preview' : 'Code'))),
      text && mode === 'code' && touch.matches && h('button', { onclick: e => { e.target.textContent = ed.toggle() ? 'Done' : 'Edit'; } }, 'Edit'),
      text && mode === 'code' && h('button', { title: 'Ctrl+S', onclick: save }, 'Save'),
      !['slides'].includes(f.kind) ? null : ib('reload', 'Render again', guard(() => sub.reload())),
      f.save && ib('down', `Download (${size(f.size)})`, () => keep({ name: f.name, size: f.size, url: f.save })),
      ib('ext', 'Open elsewhere', e => menu(e.currentTarget, away ? [{ label: 'Open full page', run: () => { window.open(f.raw, '_blank'); } }] : [
        S.vscode && { label: 'VS Code', hint: 'at this line', run: () => openExternal(p, 'vscode', ed?.editor?.getPosition()?.lineNumber) }, { label: 'Browser', run: () => openExternal(p, 'browser') },
        { label: 'Default app', run: () => openExternal(p, 'app') }, { label: 'Show in File Explorer', run: () => openExternal(p, 'reveal') }].filter(Boolean))));
  }
  async function draw() {
    ed?.dispose(); ed = null; sub?.close?.(); sub = null; body.className = 'vbody v-' + (mode === 'code' && f.text != null ? 'code' : f.kind); put(body, ); body.dataset.ask = ''; delete body.dataset.ask; tools();
    const frame = src => h('iframe', { src, title: f.name, referrerPolicy: 'no-referrer', ...(f.kind === 'pdf' ? {} : { sandbox: 'allow-scripts allow-forms allow-popups allow-modals' }) });
    const doc = el => { el.dataset.ask = f.name; el.dataset.path = f.path; return el; };
    if (mode === 'code' && f.text != null) {
      ed = await codeView(body, { text: f.text, path: f.path, line: tab.line }); if (!ed || dead) return;
      ed.onChange(() => setDirty(true));
      if (!touch.matches) { const m = await monacoReady(); ed.key(m.KeyMod.CtrlCmd | m.KeyCode.KeyS, save); }
      ed.onSelect(s => { if (!s) return dismiss(); offer({ ...s, source: f.name, path: f.path, sticky: true, context: () => s.context, edit: async t => { ed.replace(s.sel, t, s.text); setTimeout(() => ed?.focus()); } }); });
    } else if (f.kind === 'markdown') { const dir = f.raw.slice(0, f.raw.lastIndexOf('/') + 1); body.append(doc(md(h('article.md.doc'), f.text, { fix: s => /^([a-z]+:|\/|#)/i.test(s) ? s : dir + s, cwd: up(f.path) }))); }
    else if (f.kind === 'html' || f.kind === 'pdf') body.append(frame(f.raw));
    else if (f.kind === 'image') { const i = h('img', { src: f.raw, alt: f.name, onclick: () => body.classList.toggle('full') }); i.onload = () => bar.querySelector('.path').append(`  ${i.naturalWidth}×${i.naturalHeight}`); body.append(i); }
    else if (f.kind === 'video' || f.kind === 'audio') body.append(h(f.kind, { src: f.raw, controls: true }));
    else if (f.kind === 'slides') sub = await slidesView(body, f, tab);
    else if (f.kind === 'doc') { const d = await api('office?' + q({ path: f.path })); const a = h('article.md.doc'); a.innerHTML = DOMPurify.sanitize(d.html); roomy(a); fileLinks(a, { cwd: up(f.path) }); body.append(doc(a)); }
    else if (f.kind === 'sheet') { const d = await api('office?' + q({ path: f.path })); sheets(doc(body), d.sheets); }
    else if (f.kind === 'table') sheets(doc(body), [{ name: f.name, rows: csv(f.text, f.name.endsWith('.tsv') ? '\t' : ',') }]);
    else if (f.kind === 'notebook') { doc(notebook(body, f.text)); body.dataset.cwd = up(f.path); }
    else body.append(h('div.none', h('p', f.kind === 'large' ? `${size(f.size)} is too large to edit here.` : `Parachute has no viewer for this file (${size(f.size)}).`), f.save && h('button', { onclick: () => keep({ name: f.name, size: f.size, url: f.save }) }, 'Download'), S.vscode && h('button', { onclick: guard(() => openExternal(f.path, 'vscode')) }, 'Open in VS Code')));
  }
  el.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key === 's' && !e.defaultPrevented) { e.preventDefault(); save(); } });
  const save = guard(async () => {
    if (!ed || saving) return; saving = true;
    try { const text = ed.value(), r = await api('file', { path: f.path, text, version: f.version, encoding: f.encoding }, 'PUT'); f.version = r.version; f.text = text; stale = false; setDirty(ed.value() !== text); tools(); toast('Saved'); }
    catch (e) { if (!e.conflict) throw e; const ok = await dialog({ title: 'This file changed on disk', text: 'Claude or another program edited it after you opened it. Overwrite it with your version?', ok: 'Overwrite', bad: true }); if (ok) { f.version = null; saving = false; await save(); } }
    finally { saving = false; }
  });
  // Follow edits made by Claude: reload quietly when there is nothing unsaved here.
  const check = async () => { if (dead || !f || el.hidden || document.hidden || saving) return; try { const r = await api('fs', { op: 'stat', path: tab.path }); if (r.version !== f.version) { if (dirty) { stale = true; tools(); } else if (sub?.reload) { f.version = r.version; await sub.reload(); } else { const g = await api('file?' + q({ path: tab.path })); f = g; if (ed && mode === 'code') { ed.set(g.text); setDirty(false); } else await draw(); } } } catch { /* deleted or moved: keep what is shown */ } };
  const rest = every(3000, check);
  const offs = [on('session', m => { if (m.ev.t === 'done') setTimeout(check, 100); })];
  load();
  /** Ctrl+S on what has no editor open, a picture above all, downloads it. Says whether it did. */
  const grab = () => { if (f && f.kind !== 'image' && f.text != null) return false; if (f) keep({ name: f.name, size: f.size, url: f.save }); return true; };
  return { save, grab, focus: () => (ed || sub)?.focus?.(), show: () => { ed?.layout(); check(); }, update: t => { if (t.line) { if (mode === 'code' && ed) ed.reveal(t.line); else if (f?.text != null) { mode = 'code'; draw(); } } },
    canClose: async () => !dirty || !!await dialog({ title: `Close ${base(tab.path)} without saving?`, text: 'Your changes will be lost.', ok: 'Close without saving', bad: true }),
    close() { dead = true; rest(); offs.forEach(x => x()); ed?.dispose(); sub?.close?.(); } };
} });

export function csv(t, sep) {
  const rows = [[]]; let c = '', quoted = false;
  for (let i = 0; i < t.length; i++) { const x = t[i]; if (quoted) { if (x === '"') { if (t[i + 1] === '"') { c += '"'; i++; } else quoted = false; } else c += x; } else if (x === '"' && !c) quoted = true; else if (x === sep) { rows.at(-1).push(c); c = ''; } else if (x === '\n') { rows.at(-1).push(c.replace(/\r$/, '')); c = ''; rows.push([]); } else c += x; }
  if (c || rows.at(-1).length) rows.at(-1).push(c.replace(/\r$/, '')); else rows.pop(); return rows;
}
function sheets(el, list) {
  let at = 0; const t = h('div.sheet'), tabs = h('div.seg');
  const draw = () => {
    const rows = list[at].rows, w = Math.max(1, ...rows.slice(0, 500).map(r => r.length)), numeric = Array.from({ length: w }, (_, c) => { const v = rows.slice(1, 40).map(r => r[c]).filter(Boolean); return v.length && v.every(x => /^[-+$€£]?[\d,]*\.?\d+%?$/.test(x)); });
    const col = i => (i >= 26 ? String.fromCharCode(64 + Math.floor(i / 26)) : '') + String.fromCharCode(65 + i % 26), tb = h('tbody'); let n = 0;
    const more = () => { tb.append(...rows.slice(n, n + 200).map((r, i) => h('tr', h('th', String(n + i + 1)), Array.from({ length: w }, (_, c) => h('td', { class: numeric[c] ? 'num' : '' }, r[c] ?? ''))))); n += 200; };
    more(); put(t, h('table', h('thead', h('tr', h('th'), Array.from({ length: w }, (_, i) => h('th', col(i))))), tb)); t.onscroll = () => { if (n < rows.length && t.scrollTop + t.clientHeight > t.scrollHeight - 400) more(); };
    put(tabs, ...(list.length > 1 ? list.map((s, i) => h('button', { class: i === at ? 'on' : '', onclick: () => { at = i; draw(); } }, s.name)) : []), h('small.muted', `${rows.length} rows${list[at].total > rows.length ? ` of ${list[at].total}` : ''}`));
  };
  el.append(t, tabs); draw();
}
function notebook(el, text) {
  let nb; try { nb = JSON.parse(text); } catch { el.append(h('p.none', 'This notebook is not valid JSON. Open the Code view.')); return el; }
  const s = x => Array.isArray(x) ? x.join('') : x || '', a = h('article.nb');
  for (const c of nb.cells || []) {
    if (c.cell_type === 'markdown') { a.append(md(h('section.md'), s(c.source))); continue; }
    const out = (c.outputs || []).map(o => { const d = o.data || {}; const im = ['image/png', 'image/jpeg'].find(k => d[k]); return im ? h('img', { src: `data:${im};base64,` + s(d[im]).trim(), alt: 'Output' }) : h('pre.out', { class: o.output_type === 'error' ? 'err' : '' }, o.output_type === 'error' ? (o.traceback || []).join('\n').replace(/\x1b\[[\d;]*m/g, '') : s(o.text || d['text/plain'])); });
    const code = md(h('div.md'), '````python\n' + s(c.source) + '\n````'); a.append(h('section.cell', h('small', `[${c.execution_count ?? ' '}]`), h('div', code, out)));
  }
  el.append(a); return el;
}
