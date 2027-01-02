// Small helpers shared by every module.
import { enrich } from './rich.js';
import { lift, land } from './math.js';

export const $ = (s, r = document) => r.querySelector(s);
// The same three queries are in app.css. A phone on its side is still a phone.
export const mobile = matchMedia('(max-width: 700px), (pointer: coarse) and (max-width: 960px) and (max-height: 500px)');
export const tablet = matchMedia('(pointer: coarse) and (min-width: 701px) and (min-height: 501px), (pointer: coarse) and (min-width: 961px)');
const upright = matchMedia('(pointer: coarse) and (max-width: 1000px)');
/** Whether the sidebar lies over the page: on a phone, and on a tablet held upright. */
export const drawer = () => mobile.matches || (tablet.matches && upright.matches);
/** Safari on an iPad calls itself a Mac. */
export const iPad = /Macintosh|iPad/.test(navigator.userAgent) && navigator.maxTouchPoints > 1;
export const touch = matchMedia('(pointer: coarse)');

/** h('button.primary', {onclick}, 'Save') -> element. Strings are always text, never HTML. */
export function h(sel, props, ...kids) {
  const [tag, ...cls] = sel.split('.');
  const e = document.createElement(tag || 'div');
  if (cls.length) e.className = cls.join(' ');
  if (props && (props.nodeType || typeof props !== 'object' || Array.isArray(props))) { kids.unshift(props); props = null; }
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.classList.add(...v.split(' ').filter(Boolean));
    else if (k === 'style' && typeof v === 'object') for (const [a, b] of Object.entries(v)) e.style.setProperty(a, b);
    else if (k === 'data') Object.assign(e.dataset, v);
    else if (k in e && !k.startsWith('aria') && k !== 'list' && k !== 'form') e[k] = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kids.flat(3).filter(k => k != null && k !== false));
  return e;
}

/** Replaces an element's children, skipping null and false so optional parts can be written inline. */
export const put = (e, ...kids) => e.replaceChildren(...kids.flat(3).filter(k => k != null && k !== false));

/** The other computer this page works on, with full control there; '' for this one. Everything but devices then goes through
 *  server/peers.py to that computer. Changing it loads the page again, so nothing of the two can mix. */
export const remote = /^[0-9a-f]{8}$/.test(sessionStorage.device || '') ? sessionStorage.device : '';
export const via = remote && `/api/peers/${remote}/to`;
/** The address of a file preview, wherever the file is. */
export const rawUrl = u => u && remote ? u.replace(/^\/raw\//, `/raw-of/${remote}/`) : u;
export const api = (path, body, method) => call(via, path, body, method);
/** Like api, but always this computer: devices, other computers, notifications. */
export const home = (path, body, method) => call('', path, body, method);
async function call(at, path, body, method) {
  const r = await fetch(at + '/api/' + path, body === undefined && !method ? {} : {
    method: method || 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}),
  });
  if (r.status === 401) { location.reload(); throw new Error('Signed out'); }
  const d = await r.json().catch(() => ({ error: `Request failed (${r.status})` }));
  if (!r.ok) throw Object.assign(new Error(d.error || `Request failed (${r.status})`), { conflict: d.conflict, status: r.status });
  return d;
}
export const q = o => new URLSearchParams(o).toString();

export function toast(text, bad) {
  const t = h('div.toast', { role: bad ? 'alert' : 'status', class: bad ? 'bad' : '' }, text);
  $('#toasts').append(t);
  setTimeout(() => t.remove(), bad ? 7000 : 2600);
}
/** Runs an async handler and shows what went wrong instead of failing silently. */
export const guard = fn => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message, true); } };

/** setInterval that rests while the page is hidden, and runs at once when it is looked at again. */
export function every(ms, fn) {
  let t; const go = () => { clearInterval(t); t = document.hidden ? 0 : setInterval(fn, ms); }, seen = () => { go(); if (!document.hidden) fn(); };
  go(); addEventListener('visibilitychange', seen); return () => { clearInterval(t); removeEventListener('visibilitychange', seen); };
}

// ---- numbers ---------------------------------------------------------------
export const num = n => n >= 1e6 ? (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + 'M' : n >= 1e4 ? Math.round(n / 1e3) + 'k'
  : n >= 1e3 ? (n / 1e3).toFixed(1) + 'k' : String(Math.round(n || 0));
export const usd = n => n > 0 && n < 0.001 ? '<$0.001' : '$' + (n >= 100 ? n.toFixed(0) : n >= 0.1 || !n ? (n || 0).toFixed(2) : n.toFixed(3));
export const size = n => n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(1) + ' KB' : (n / 1048576).toFixed(1) + ' MB';
export function ago(ts) {
  const s = Date.now() / 1000 - ts;
  return s < 60 ? 'now' : s < 3600 ? Math.floor(s / 60) + 'm' : s < 86400 ? Math.floor(s / 3600) + 'h' : Math.floor(s / 86400) + 'd';
}
export const base = p => p.replace(/[\\/]+$/, '').split(/[\\/]/).pop() || p;
/** What the folder of a chat is called. */
export const folderOf = s => s.plain ? 'No folder' : base(s.cwd);
export const join = (d, f) => d.replace(/[\\/]+$/, '') + '\\' + f.replace(/\//g, '\\');
export const isAbs = p => /^([a-z]:[\\/]|\\\\|\/)/i.test(p);
export const samePath = (a, b) => a.replace(/\//g, '\\').toLowerCase() === b.replace(/\//g, '\\').toLowerCase();

// ---- icons (one outline set, 16px) ----------------------------------------
const P = {
  plus: 'M8 3v10M3 8h10', x: 'M4 4l8 8M12 4l-8 8', check: 'M3.500 8.500l3 3 6-7', circle: 'M8 13.500a5.500 5.500 0 100-11 5.500 5.500 0 000 11z', box: 'M2.500 3.500h11v9h-11z', arrow: 'M3 13L13 3M6.500 3H13v6.500', pen: 'M1.500 11C3.500 3.500 6 3.500 6.500 7.500s2.500 4.500 3.500.500 2.500-3.500 4.500-1.500', file: 'M4 2h5l3 3v9H4zM9 2v3h3', folder: 'M2 4h4l1.5 2H14v7H2z',
  swarm: 'M8 6.500a1.500 1.500 0 100-3 1.500 1.500 0 000 3zM3.500 13a1.500 1.500 0 100-3 1.500 1.500 0 000 3zM12.500 13a1.500 1.500 0 100-3 1.500 1.500 0 000 3zM7 6.500L4.500 10M9 6.500L11.500 10M5 11.500h6', scales: 'M8 2v12M4.500 14h7M3 4.500h10M3 4.500L1 9.500h4zM13 4.500l-2 5h4z',
  agents: 'M2 6h4v4H2zM10 2h4v4h-4zM10 10h4v4h-4zM6 8h2M8 4v8M8 4h2M8 12h2', term: 'M3 4l4 4-4 4M8 12h5', git: 'M5 5v6M5 5a1.5 1.5 0 100-3 1.5 1.5 0 000 3zM5 14a1.5 1.5 0 100-3 1.5 1.5 0 000 3zM11 7a1.5 1.5 0 100-3 1.5 1.5 0 000 3zM11 7c0 3-6 1.5-6 4',
  claude: 'M8 1.500v13M1.500 8h13M3.400 3.400l9.200 9.200M12.600 3.400l-9.200 9.200', chatgpt: 'M8 1.500l5.600 3.250v6.500L8 14.500l-5.600-3.250v-6.500z', gemini: 'M8 1.500C8.500 5.500 10.500 7.500 14.500 8 10.500 8.500 8.500 10.500 8 14.500 7.500 10.500 5.500 8.500 1.500 8 5.500 7.500 7.500 5.500 8 1.500z',
  usage: 'M3 13V8M8 13V3M13 13V6', skill: 'M8 2l1.8 4.2L14 8l-4.2 1.8L8 14l-1.8-4.2L2 8l4.2-1.8z',
  gear: 'M8 10.5a2.5 2.5 0 100-5 2.5 2.5 0 000 5zM8 1.5v2M8 12.5v2M1.5 8h2M12.5 8h2M3.4 3.4l1.4 1.4M11.2 11.2l1.4 1.4M12.6 3.4l-1.4 1.4M4.8 11.2l-1.4 1.4',
  phone: 'M5 1.5h6v13H5zM7 12.5h2', screen: 'M2 3h12v8H2zM5.500 13.500h5M8 11v2.500', side: 'M2 3h12v10H2zM6 3v10', splitr: 'M2 3h12v10H2zM8 3v10', splitd: 'M2 3h12v10H2zM2 8h12', chat: 'M2 3h12v8H7l-3 3v-3H2z',
  more: 'M3.5 8h.01M8 8h.01M12.5 8h.01', up: 'M8 13V3M4 7l4-4 4 4', stop: 'M4.5 4.5h7v7h-7z', ext: 'M9 3h4v4M13 3L7 9M11 9v4H3V5h4',
  search: 'M7 12A5 5 0 107 2a5 5 0 000 10zM11 11l3 3', right: 'M6 3l5 5-5 5', edit: 'M3 13l.500-3L11 2.5 13.5 5 6 12.5zM2 14.5h12', sun: 'M8 11a3 3 0 100-6 3 3 0 000 6zM8 1v1.5M8 13.5V15M1 8h1.5M13.5 8H15',
  down: 'M8 2.500v8M4.500 7L8 10.500 11.500 7M3 13.500h10', reload: 'M13 8a5 5 0 11-1.5-3.6M13 2v3h-3', menu: 'M2 4h12M2 8h12M2 12h12', mic: 'M8 10a2 2 0 002-2V4a2 2 0 10-4 0v4a2 2 0 002 2zM4 8a4 4 0 008 0M8 12v2.5',
  camera: 'M2 5h2.500L6 3h4l1.500 2H14v8H2zM8 11.200a2.300 2.300 0 100-4.600 2.300 2.300 0 000 4.600z', photo: 'M2 3h12v10H2zM5.500 7a1 1 0 100-2 1 1 0 000 2zM2 11l3.500-3 2.500 2 3-3.500 3 3',
  recent: 'M6 12H2V3h11v2.500M2 9.500l3-2.500 1.500 1.300M11 14.500a3.500 3.500 0 100-7 3.500 3.500 0 000 7zM11 9.300V11l1.200.800', at: 'M8 10.700a2.700 2.700 0 100-5.400 2.700 2.700 0 000 5.400zM10.700 5.300v3.900a1.650 1.650 0 003.300 0V8a6 6 0 10-2.400 4.800',
  swap: 'M3 5.5h9M9.500 3L12 5.500 9.500 8M13 10.500H4M6.500 8L4 10.500 6.500 13',
  globe: 'M8 14A6 6 0 108 2a6 6 0 000 12zM2 8h12M8 2c2.200 2 2.200 10 0 12M8 2C5.800 4 5.800 12 8 14', left: 'M10 3L5 8l5 5',
  pin: 'M5.5 2h5M6.500 2v4L4 9h8L9.500 6V2M8 9v5',
  reply: 'M6 4L2.5 7.5 6 11M3 7.5h6a4 4 0 014 4V13', trash: 'M3 4.5h10M6 4.5V3h4v1.5M4.5 4.5l.500 9h6l.500-9',
  trashopen: 'M4.500 6.500l.500 7.500h6l.500-7.500zM3 5l9.500-3M6.200 4L5.700 2.500l3.300-1.050.5 1.500',
};
export function icon(name) {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('viewBox', '0 0 16 16'); s.setAttribute('class', 'i'); s.setAttribute('aria-hidden', 'true');
  const p = document.createElementNS(s.namespaceURI, 'path'); p.setAttribute('d', P[name] || P.file); s.append(p);
  return s;
}
/** The logo in the theme's colours (.logo in app.css). Same drawing as icon.svg, which stays purple for the taskbar and Home Screen. */
export function logo() {
  const b = h('span.logo', { 'aria-hidden': 'true' });
  b.innerHTML = '<svg viewBox="0 0 64 64"><rect class="plate" width="64" height="64" rx="13"/><path class="fill" d="M6 31C6 15 17.500 6 32 6s26 9 26 25c-3.200-4.500-10-4.500-13 0-3.200-4.500-10-4.500-13 0-3.200-4.500-10-4.500-13 0C16 26.500 9.200 26.500 6 31z"/><path class="seam" d="M19 30C19.500 18 25 9 32 7.500 39 9 44.500 18 45 30"/><path class="cord" d="M8 32 30 52M56 32 34 52M19.500 31 31 50M44.500 31 33 50"/><rect class="fill" x="27.500" y="49" width="9" height="9" rx="2"/></svg>';
  return b;
}
export const ib = (name, label, onclick, cls = '') => h('button.ib', { title: label, 'aria-label': label, onclick, class: cls }, icon(name));

// ---- markdown ----------------------------------------------------------------
marked.use({ gfm: true, breaks: false });
// Links to files. "C:\notes.md" and "app.py:42" look like unknown web schemes, so the sanitizer would drop them,
// and Markdown ends a link at a space. They travel as "#file:..." and links.js opens them.
const FILE = /^(file:|[a-z]:[\\/]|[^\s:/\\]+\.\w+:\d)/i, asFile = p => '#file:' + encodeURIComponent(p);
marked.use({
  walkTokens(t) { if (t.type !== 'link') return; if (/^(localhost|127\.0\.0\.1):\d/i.test(t.href)) t.href = 'http://' + t.href; else if (FILE.test(t.href)) t.href = asFile(t.href); },
  extensions: [{ name: 'filelink', level: 'inline', start: s => { const i = s.indexOf('['); return i < 0 ? undefined : i; }, tokenizer(s) {
    const m = s.match(/^\[((?:\\.|`[^`\n]*`|[^[\]\\`\n])+)\]\((?:<([^<>\n]+)>|((?:[^()\n<>"]|\([^()\n]*\))+))\)/); if (!m) return;
    const p = (m[2] || m[3]).trim(); if (/^[a-z][\w+.-]+:\/\/(?!\/)|^(mailto|tel|#)/i.test(p) || !/[\s\\]/.test(p)) return;
    return { type: 'link', raw: m[0], href: asFile(p), title: null, text: m[1], tokens: this.lexer.inlineTokens(m[1]) };
  } }],
});
// Code that reads as a path: with a folder in it, or a bare file name. Names of documents may hold spaces and accents.
const PATHLIKE = /^(?:[a-z]:[\\/]|~[\\/]|%\w+%[\\/]|[^\s\\/:]*[\\/])?[^:*?"<>|\n]*\.[a-z]\w{0,9}(?::\d+(?:[:-]\d+)*|#L\d+(?:-L?\d+)?)?$/i, BARE = /^[\w.-]+\.[a-z]\w{0,7}(?::\d+(?:[:-]\d+)*)?$|^[^\\/:*?"<>|\n]{1,120}\.(?:docx?|xlsx?|pptx?|pdf|csv|zip|png|jpe?g|svg|html?|md|txt|mp[34]|wav)$/i;
/** Marks what links.js should open. Web links leave the app, `cwd` is what relative paths start from. */
export function fileLinks(el, { cwd, paths } = {}) {
  if (cwd) el.dataset.cwd = cwd;
  for (const a of el.querySelectorAll('a[href]')) {
    const u = a.getAttribute('href');
    if (u.startsWith('#file:')) a.dataset.file = decodeURIComponent(u.slice(6)); else if (!/^([a-z][\w+.-]*:|#|\/\/)/i.test(u)) a.dataset.file = u;
    if (a.dataset.file) { a.title = a.dataset.file; a.href = '#'; } else if (!u.startsWith('#')) { a.target = '_blank'; a.rel = 'noopener noreferrer'; }
  }
  if (paths != null) for (const c of el.querySelectorAll(':not(pre) > code')) {
    const t = c.textContent; if (c.closest('a') || t.length > 260 || !(/[\\/]/.test(t) ? PATHLIKE : BARE).test(t)) continue;
    c.classList.add('path'); c.dataset.file = t; c.title = paths ? 'Open file' : 'Download'; c.tabIndex = 0; c.setAttribute('role', 'link');
  }
}
export function highlight(code, lang) {
  try {
    return lang && hljs.getLanguage(lang) ? hljs.highlight(code, { language: lang, ignoreIllegals: true }).value
      : code.length < 20000 && !lang ? hljs.highlightAuto(code).value : null;
  } catch { return null; }
}
/** Puts each table in a box that scrolls sideways. `.long` marks the cells app.css lets wrap on a phone; a formula does not count as words. */
export function roomy(el) {
  for (const t of el.querySelectorAll('table')) {
    const w = h('div.tablewrap'); t.replaceWith(w); w.append(t);
    for (const c of t.querySelectorAll('th, td')) { let n = c.textContent.trim().length; for (const x of c.querySelectorAll('.tex')) n -= x.textContent.length; c.classList.toggle('long', n > 24); }
  }
}
/** A table of figures on a page, in a box of its own that is pulled sideways where it is too wide. */
export const figures = (...rows) => h('div.tablewrap', h('table.plain', rows));
/** Renders Markdown into `el`. All HTML passes through DOMPurify. `fix` maps relative image links. `paths` is given for Claude's words:
 *  true links the file names in them, false is a chat on another computer. */
export function md(el, text, { fix, live, cwd, paths } = {}) {
  if (live) text = text.replace(/<\/?(?:[a-z][^<>\n]{0,24})?$/i, '');          // a tag still being written
  const wide = '.tablewrap, .tex.block, pre', at = live ? [...el.querySelectorAll(wide)].map(e => e.scrollLeft) : [];    // a reply being written is drawn anew: keep how far each was pulled
  const math = lift(text, { loose: paths != null, live });
  el.innerHTML = DOMPurify.sanitize(marked.parse(math.text), { FORBID_TAGS: ['style', 'form', 'iframe'], FORBID_ATTR: ['style'] });
  land(el, math.list); fileLinks(el, { cwd, paths });
  enrich(el, { fix, live, cwd, far: paths === false });
  roomy(el); if (at.some(Boolean)) el.querySelectorAll(wide).forEach((e, i) => { if (at[i]) e.scrollLeft = at[i]; });
  if (!live) for (const c of el.querySelectorAll('pre > code')) {
    const lang = (c.className.match(/language-([\w+#-]+)/) || [])[1], src = c.textContent;
    const html = highlight(src, lang);
    if (html) c.innerHTML = html;
    c.parentElement.append(h('button.copy', { onclick: () => copy(src) }, 'copy'));
  }
  return el;
}
export async function copy(s) {
  try { await navigator.clipboard.writeText(s); } catch {           // clipboard API needs https on a phone
    const t = h('textarea', { value: s, style: { position: 'fixed', opacity: 0 } });
    document.body.append(t); t.select(); document.execCommand('copy'); t.remove();
  }
  toast('Copied');
}

/** Empties a text box after sending. A phone's keyboard leaves the word it was correcting floating over the box unless the box
    lets go of the focus first. Taking it back at once keeps the keyboard up. */
export function clearBox(box) {
  const held = touch.matches && document.activeElement === box;
  if (held) box.blur(); box.value = ''; if (held) box.focus({ preventScroll: true });
}

// ---- menus and dialogs -------------------------------------------------------
let openMenu, openAt, shut;                              // the menu, the button it hangs from, and a button that just closed its own
export function closeMenu() { openMenu?.remove(); openAt?.classList.remove('has-menu'); openMenu = openAt = null; }
/** items: {label, icon, hint, on, run, bad, ctrl} or null for a gap. `ctrl` runs instead when Ctrl is held. Hangs from an element, or opens at a mouse event; a held finger counts as its row. */
export function menu(at, items) {
  const row = touch.matches && at.currentTarget?.offsetHeight < 80 ? at.currentTarget : null, el = at.getBoundingClientRect ? at : row;
  closeMenu(); if (el && el === shut) { shut = null; return; }
  const m = openMenu = h('div.menu', { role: 'menu' }, items.map(i => !i ? h('div.gap') : i.head ? h('div.head', i.head)
    : h('button', { role: 'menuitem', class: (i.on ? 'on ' : '') + (i.bad ? 'bad' : ''), onclick: e => { closeMenu(); guard((e.ctrlKey || e.metaKey) && i.ctrl || i.run)(); } },
      h('span', i.icon && icon(i.icon), i.label), i.hint && h('small', i.hint))));
  document.body.append(m);
  if (el) { openAt = el; el.classList.add('has-menu'); hang(m, el); }
  else {
    m.style.left = Math.max(8, Math.min(at.clientX, innerWidth - m.offsetWidth - 8)) + 'px';
    m.style.top = (at.clientY + 4 + m.offsetHeight > innerHeight ? Math.max(8, at.clientY - m.offsetHeight - 4) : at.clientY + 4) + 'px';
  }
  // Taking the focus from a text box would put a phone's keyboard away and move everything.
  if (!touch.matches || !document.activeElement?.matches('input, textarea')) m.querySelector('button')?.focus({ preventScroll: true });
  m.onkeydown = e => {
    const b = [...m.querySelectorAll('button')], i = b.indexOf(document.activeElement);
    if (e.key === 'ArrowDown' || e.key === 'j') b[(i + 1) % b.length].focus();
    else if (e.key === 'ArrowUp' || e.key === 'k') b[(i - 1 + b.length) % b.length].focus();
    else if (e.key === 'Escape') closeMenu();
    else return;
    e.preventDefault(); e.stopPropagation();
  };
}
/** Keeps a menu on its button while it is open: the keyboard, a scroll or a turned phone moves the button. The side with room
    is used, and a longer menu scrolls rather than cover the button or leave the screen. */
function hang(m, el) {
  let was = ''; const full = m.offsetHeight;
  (function place() {
    if (m !== openMenu) return; requestAnimationFrame(place);
    const r = el.getBoundingClientRect(), v = window.visualViewport, zoomed = !v || v.scale > 1.01; if (!el.isConnected || !r.width) return;       // redrawn: stay put
    const app = $('#app'), top = (zoomed ? 0 : v.offsetTop) + (touch.matches && app ? parseFloat(getComputedStyle(app).paddingTop) : 0) + 4, end = (zoomed ? innerHeight : v.offsetTop + v.height) - 8;
    const now = [r.left, r.top, r.right, r.bottom, top, end, innerWidth].join(); if (now === was) return; was = now;
    const gap = touch.matches ? 2 : 4, under = end - r.bottom - gap, over = r.top - gap - top, down = full <= under || under >= over;
    m.style.maxHeight = Math.max(96, Math.min(full, down ? under : over)) + 'px';
    m.style.left = Math.max(8, Math.min(r.left + m.offsetWidth > innerWidth - 8 ? r.right - m.offsetWidth : r.left, innerWidth - m.offsetWidth - 8)) + 'px';
    m.style.top = (down ? r.bottom + gap : r.top - gap - m.offsetHeight) + 'px';
  })();
}
addEventListener('pointerdown', e => { shut = null; if (openMenu && !openMenu.contains(e.target)) { if (openAt?.contains(e.target)) shut = openAt; closeMenu(); } }, true);

/** In-page dialog. Resolves with the field values, null when dismissed, or 'also' for the second choice of that name. */
export function dialog({ title, text, fields = [], ok = 'OK', also, bad, enter }) {
  return new Promise(res => {
    const inputs = fields.map(f => f.type === 'area' ? h('textarea', { name: f.name, value: f.value || '', rows: f.rows || 6 })
      : h('input', { name: f.name, type: f.type || 'text', value: f.value || '', placeholder: f.placeholder || '' }));
    const d = h('dialog', h('form', { method: 'dialog' }, h('h2', title), text && h('p', text),
      fields.map((f, i) => h('label', f.label, inputs[i])),
      h('div.row.end', h('button', { type: 'button', onclick: () => d.close() }, 'Cancel'),
        also && h('button', { type: 'button', onclick: () => d.close('also') }, also), h('button.primary', { value: 'ok', class: bad ? 'bad' : '' }, ok))));
    d.onclose = () => { d.remove(); res(d.returnValue === 'also' ? 'also' : d.returnValue === 'ok' ? Object.fromEntries(inputs.map(i => [i.name, i.value])) : null); };
    document.body.append(d); d.showModal(); (inputs[0] || enter && d.querySelector('.primary'))?.focus();
  });
}

/** A unified diff, coloured. Long diffs are cut so the page stays quick. */
export function diffView(text, max = 3000) {
  const lines = text.split('\n'), pre = h('pre.diff');
  for (const l of lines.slice(0, max)) {
    const c = l.startsWith('+') && !l.startsWith('+++') ? 'add' : l.startsWith('-') && !l.startsWith('---') ? 'del'
      : l.startsWith('@@') ? 'hunk' : l.startsWith('diff ') ? 'fileh' : '';
    pre.append(h('span', { class: c }, l + '\n'));
  }
  if (lines.length > max) pre.append(h('span.hunk', `${lines.length - max} more lines not shown`));
  return pre;
}
/** Old and new text as a minimal line diff (common prefix and suffix trimmed). */
export function change(a, b) {
  const x = a.split('\n'), y = b.split('\n'); let s = 0, e = 0;
  while (s < x.length && s < y.length && x[s] === y[s]) s++;
  while (e < x.length - s && e < y.length - s && x[x.length - 1 - e] === y[y.length - 1 - e]) e++;
  return [...x.slice(Math.max(0, s - 2), s).map(l => ' ' + l), ...x.slice(s, x.length - e).map(l => '-' + l),
    ...y.slice(s, y.length - e).map(l => '+' + l), ...x.slice(x.length - e, x.length - e + 2).map(l => ' ' + l)].join('\n');
}
