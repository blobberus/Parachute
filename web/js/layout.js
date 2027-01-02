// Tiling panes with tabs, like Neovim windows.
// Views are absolutely placed over their pane and never re-parented, so a frame, terminal or
// editor keeps its state when the layout changes.
import { $, h, icon, ib, menu, mobile, tablet } from './util.js';
import { S, emit, on, askUnsaved } from './store.js';
import { shape } from './theme.js';

const kinds = {};
/** register('file', {title(tab), icon, open(tab, el) -> {focus, close, canClose, show}}) */
export const register = (k, d) => { kinds[k] = d; };
let root = null, active = null, seq = 1;
let space = '';                     // whose tabs are on show: this computer's (main) or another's (main~id)
let okay = () => true;               // whether a tab can be shown: its chat may be gone
const away = new Map();             // the tabs of the others: space -> {root, active}. Their views stay alive, hidden
const views = new Map();            // tab id -> {el, api}
const area = () => $('#panes');
const gap = () => tablet.matches ? Math.max(14, S.settings.style?.gap || 0) : shape().gap, bar = () => tablet.matches ? 44 : 33;      // a finger needs 14 pixels to take hold

const leaf = tabs => ({ id: 'p' + seq++, tabs, cur: tabs[0]?.id });
const leaves = (n = root) => !n ? [] : n.kids ? n.kids.flatMap(leaves) : [n];
const parentOf = (n, at = root) => { if (!at?.kids) return null; if (at.kids.includes(n)) return at; for (const k of at.kids) { const p = parentOf(n, k); if (p) return p; } return null; };
export const paneOf = tid => leaves().find(l => l.tabs.some(t => t.id === tid));
export const activeTab = () => active?.tabs.find(t => t.id === active.cur);
export const allTabs = () => leaves().flatMap(l => l.tabs);
export const dirtyTabs = () => [root, ...[...away.values()].map(a => a.root)].flatMap(r => leaves(r).flatMap(l => l.tabs)).filter(t => t.dirty).length;
/** The tabs on screen now. */
export const seen = () => allTabs().filter(t => views.get(t.id) && !views.get(t.id).el.hidden);
export const iconOf = t => kinds[t.kind].icon;
export const viewOf = tid => views.get(tid)?.api;
const same = (a, b) => a.kind === b.kind && a.key && String(a.key).toLowerCase() === String(b.key).toLowerCase();

/** Opens a tab, or shows it if it is already open. where: 'here' | 'side' | 'right' | 'down' */
export function open(tab, where = 'here') {
  if (space.includes('~') && !kinds[tab.kind].far) emit('gohome');       // only another computer's chats fit among its tabs
  if (document.body.classList.contains('side-open')) { document.body.classList.remove('side-open'); emit('side'); }      // the drawer would cover it
  const old = allTabs().find(t => same(t, tab));
  // An empty tab makes way for whatever is opened from it.
  const empty = tab.kind !== 'blank' && activeTab()?.kind === 'blank' ? activeTab() : null; if (empty && (where === 'side' || where === 'down')) where = 'here';
  if (old) { Object.assign(old, { ...tab, id: old.id }); show(old.id); viewOf(old.id)?.update?.(old); if (empty) close(empty.id); return old; }
  tab.id = 't' + seq++;
  let p = active || leaves()[0];
  if (!p) { root = p = leaf([]); }
  if (mobile.matches || !p.tabs.length) where = 'here';
  if (where === 'side') {             // reuse the pane beside this one, else split
    const others = leaves().filter(l => l !== p);
    if (others.length) p = others.find(l => l.tabs.some(t => t.kind === tab.kind)) || others[0]; else p = split('row', p);
  } else if (where === 'right') p = split('row', p); else if (where === 'down') p = split('col', p);
  if (empty && p.tabs.includes(empty)) { p.tabs.splice(p.tabs.indexOf(empty), 1, tab); views.get(empty.id)?.el.remove(); views.delete(empty.id); } else p.tabs.push(tab);
  p.cur = tab.id; active = p; render();
  viewOf(tab.id)?.focus?.(); emit('opened', tab);
  return tab;
}
function split(dir, p) {
  const n = leaf([]), up = parentOf(p);
  if (up?.dir === dir) { const i = up.kids.indexOf(p); up.kids.splice(i + 1, 0, n); up.sizes.splice(i, 1, up.sizes[i] / 2, up.sizes[i] / 2); }
  else { const s = { dir, kids: [p, n], sizes: [.5, .5] }; if (up) up.kids[up.kids.indexOf(p)] = s; else root = s; }
  return n;
}
export function show(tid) { const p = paneOf(tid); if (!p) return; p.cur = tid; active = p; render(); viewOf(tid)?.focus?.(); emit('opened', activeTab()); }
export async function close(tid) {
  const p = paneOf(tid), v = views.get(tid); if (!p) return;
  if (v?.api?.canClose && !await v.api.canClose()) return;
  const i = p.tabs.findIndex(t => t.id === tid), [t] = p.tabs.splice(i, 1); remember([t]); drop(t);
  if (p.cur === tid) p.cur = (p.tabs[i] || p.tabs[i - 1])?.id;
  if (!p.tabs.length) prune(p);
  render(); viewOf(active?.cur)?.focus?.();
}
const drop = t => { const v = views.get(t.id); v?.api?.close?.(); v?.el.remove(); views.delete(t.id); };
/** The tabs of one pane, or of the one in use. */
export const tabsOf = id => (leaves().find(l => l.id === id) || active)?.tabs || [];
/** Closes a pane and everything in it. A file with unsaved changes asks first, and keeping it keeps the pane. */
export async function closePane(id) {
  const p = leaves().find(l => l.id === id) || active; if (!p) return;
  for (const t of [...p.tabs]) { const c = viewOf(t.id)?.canClose; if (c && t.dirty) { show(t.id); if (!await c()) return; } }
  if (!leaves().includes(p)) return;
  remember(p.tabs, leaves().length > 1); p.tabs.forEach(drop); p.tabs = []; prune(p); render(); viewOf(active?.cur)?.focus?.();
}
const closed = [];
function remember(tabs, pane) { const keep = tabs.filter(t => !['blank', 'term'].includes(t.kind)).map(({ kind, key, title, path }) => ({ kind, key, title, path })); if (keep.length) closed.push({ space, tabs: keep, pane }); }
/** Brings back what was closed last on this computer: a tab, or a pane with all its tabs. Terminals are gone for good. */
export function reopen() { for (let i = closed.length - 1; i >= 0; i--) if (closed[i].space === space) { const [{ tabs, pane }] = closed.splice(i, 1), back = tabs.filter(okay); if (!back.length) continue; back.forEach((t, n) => open(t, pane && !n ? 'right' : 'here')); return; } }
/** Shows the nth tab of this pane, or the last one. */
export const nth = n => { const t = active && (n === 9 ? active.tabs.at(-1) : active.tabs[n - 1]); if (t) show(t.id); };
function prune(p) {
  const up = parentOf(p);
  if (!up) { root = active = null; return; }
  const i = up.kids.indexOf(p), s = up.sizes[i]; up.kids.splice(i, 1); up.sizes.splice(i, 1);
  up.sizes = up.sizes.map(x => x / (1 - s));
  if (up.kids.length === 1) { const g = parentOf(up); if (g) g.kids[g.kids.indexOf(up)] = up.kids[0]; else root = up.kids[0]; }
  if (active === p) active = leaves()[Math.max(0, i - 1)] || leaves()[0];
}
/** Moves a tab to a place among the tabs of a pane (the end, if none is given), or to a new split of that pane. */
function move(tid, to, edge, at) {
  const from = paneOf(tid);
  if (from === to && (edge ? from.tabs.length === 1 : at == null)) return;
  shift(tid, to, edge, at); render();
}
function shift(tid, to, edge, at) {
  const from = paneOf(tid), i = from.tabs.findIndex(x => x.id === tid), t = from.tabs[i];
  let dst = to;
  if (edge) {
    dst = split(edge === 'left' || edge === 'right' ? 'row' : 'col', to);
    if (edge === 'left' || edge === 'top') { const u = parentOf(dst), i = u.kids.indexOf(dst); [u.kids[i - 1], u.kids[i]] = [u.kids[i], u.kids[i - 1]]; }
  }
  from.tabs = from.tabs.filter(x => x !== t); if (from.cur === tid) from.cur = (from.tabs[i] || from.tabs[i - 1])?.id;
  dst.tabs.splice(at ?? dst.tabs.length, 0, t); dst.cur = tid; if (!from.tabs.length) prune(from); active = dst;
  return dst;
}
export function beside(tid) { const from = paneOf(tid), o = leaves().find(l => l !== from); move(tid, o || from, o ? '' : 'right'); }
export function splitActive(dir) {
  const t = activeTab(); if (!t) return;
  if (active.tabs.length > 1) { const n = split(dir, active); active.tabs = active.tabs.filter(x => x !== t); active.cur = active.tabs.at(-1).id; n.tabs = [t]; n.cur = t.id; active = n; render(); }
  else emit('newin', dir);
}
export function focusDir(d) {
  const me = active?.rect; if (!me) return;
  const c = r => [r.x + r.w / 2, r.y + r.h / 2], [mx, my] = c(me);
  const best = leaves().filter(l => l !== active).map(l => { const [x, y] = c(l.rect); return { l, dx: x - mx, dy: y - my }; })
    .filter(o => d === 'h' ? o.dx < -9 : d === 'l' ? o.dx > 9 : d === 'k' ? o.dy < -9 : o.dy > 9)
    .sort((a, b) => Math.hypot(a.dx, a.dy) - Math.hypot(b.dx, b.dy))[0];
  if (best) show(best.l.cur);
}
/** On a phone each tab fills the screen. Moves to the next or the one before, sliding in from that side. */
export function slide(n) {
  const all = allTabs(), i = all.findIndex(t => t.id === active?.cur), t = all[i + n]; if (!t) return false;
  show(t.id); const el = views.get(t.id).el; el.animate?.([{ transform: `translateX(${n * 40}%)`, opacity: .4 }, { transform: 'none', opacity: 1 }], { duration: matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 170, easing: 'ease-out' }); return true;
}
export const cycle = n => { if (!active) return; const i = active.tabs.findIndex(t => t.id === active.cur), l = active.tabs.length; show(active.tabs[(i + n + l) % l].id); };
askUnsaved(() => dirtyTabs() > 0);
export function retitle(tid, title, dirty) {
  const p = paneOf(tid), t = (p ? p.tabs : [...away.values()].flatMap(a => leaves(a.root).flatMap(l => l.tabs))).find(x => x.id === tid);
  if (!t || (t.title === title && !!t.dirty === !!dirty)) return; t.title = title; t.dirty = !!dirty; if (p) render();
}

// ---- drawing ---------------------------------------------------------------
function place(n, x, y, w, hh, out) {
  if (!n.kids) { n.rect = { x, y, w, h: hh }; out.push(n); return; }
  const row = n.dir === 'row', total = (row ? w : hh) - gap() * (n.kids.length - 1); let at = row ? x : y;
  n.kids.forEach((k, i) => {
    const s = Math.round(total * n.sizes[i]);
    row ? place(k, at, y, s, hh, out) : place(k, x, at, w, s, out);
    at += s;
    if (i < n.kids.length - 1) out.push({ grip: n, i, row, rect: row ? { x: at, y, w: gap(), h: hh } : { x, y: at, w, h: gap() } });
    at += gap();
  });
}
export function render() {
  const a = area(), W = a.clientWidth, H = a.clientHeight, out = [];
  if (root) { if (mobile.matches) { if (!active) active = leaves()[0]; active.rect = { x: 0, y: 0, w: W, h: H }; out.push(active); } else place(root, 0, 0, W, H, out); }
  const along = new Map([...a.querySelectorAll('.tabrow')].map(r => [r.closest('.pane').dataset.id, r.scrollLeft]));
  a.querySelectorAll(':scope > .pane, :scope > .grip').forEach(e => e.remove());
  const visible = new Set();
  for (const o of out) {
    const { x, y, w, h: hh } = o.rect, st = { left: x + 'px', top: y + 'px', width: w + 'px', height: hh + 'px' };
    if (o.grip) { a.append(h('div.grip', { class: o.row ? 'v' : 'h', style: st, onpointerdown: e => drag(e, o) })); continue; }
    const many = mobile.matches ? [] : o.tabs, alone = leaves().length < 2;
    a.prepend(h('section.pane', { class: o === active ? 'on' : '', style: st, onpointerdown: () => activate(o), data: { id: o.id } },
      h('div.tabs', { role: 'tablist' }, !x && !y && ib('side', 'Show the sidebar (Ctrl+B)', () => emit('sidebar'), 'showside'), h('div.tabrow', many.map(t => tabEl(t, o))),
        h('div.tabacts', !mobile.matches && ib('splitr', 'Split right (Space v)', () => { active = o; splitActive('row'); }),
          !mobile.matches && ib('splitd', 'Split down (Space s)', () => { active = o; splitActive('col'); }),
          ib('plus', 'New (Space n)', e => { active = o; emit('newmenu', e.currentTarget); }),
          !mobile.matches && !alone && ib('x', 'Close this window and its tabs (Ctrl+Shift+W)', () => emit('closepane', o.id), 'shut')))));
    const t = o.tabs.find(t => t.id === o.cur); if (!t) continue;
    let v = views.get(t.id);
    if (!v) {
      const el = h('div.view', { class: 'k-' + t.kind, data: { tab: t.id } });
      a.append(el); views.set(t.id, v = { el });
      el.addEventListener('pointerdown', () => activate(paneOf(t.id)), true);
      setBox(v.el, o.rect); v.api = kinds[t.kind].open(t, el) || {};
    }
    setBox(v.el, o.rect); v.el.hidden = false; visible.add(t.id); v.api.show?.();
  }
  for (const [id, v] of views) if (!visible.has(id)) v.el.hidden = true;
  $('#empty').hidden = !!root;
  for (const r of a.querySelectorAll('.tabrow')) r.scrollLeft = along.get(r.closest('.pane').dataset.id) || 0;
  a.querySelectorAll('.tab.on').forEach(e => e.scrollIntoView({ block: 'nearest', inline: 'nearest' }));
  if (held?.ghost) { held.fits.clear(); follow(true); }
  save(); emit('active', activeTab());
}
/** The tab's own page took the keyboard. */
export const touch = tid => activate(paneOf(tid));
/** Focus without redrawing: rebuilding the tabs mid-press would swallow the click. */
function activate(p) {
  if (!p || p === active) return;
  active = p;
  for (const e of area().querySelectorAll(':scope > .pane')) e.classList.toggle('on', e.dataset.id === p.id);
  save(); emit('active', activeTab());
}
const setBox = (el, r) => { const [x, top] = mobile.matches ? [0, 1] : [shape().edge, bar() + shape().edge]; Object.assign(el.style, { left: r.x + x + 'px', top: r.y + top + 'px', width: r.w - 2 * x + 'px', height: r.h - top - x + 'px' }); };
/** In front of a tab's name: its icon, or what its chat is doing. */
const face = t => { const s = kinds[t.kind].status?.(t) || 'idle'; return s === 'idle' ? icon(iconOf(t)) : s === 'waiting' ? h('span.ask', { title: 'Needs your answer' }, '!') : h('span.spin', { title: 'Working' }); };
const faces = () => { for (const el of document.querySelectorAll('.tab')) { const n = face(el.tab); if (n.getAttribute('class') !== el.firstChild.getAttribute('class')) el.firstChild.replaceWith(n); } };
for (const c of ['status', 'rows', 'far']) on(c, faces);
function tabEl(t, pane) {
  const k = kinds[t.kind], onNow = paneOf(t.id)?.cur === t.id && (!mobile.matches || t.id === active.cur);
  const el = h('div.tab', { class: onNow ? 'on' : '', role: 'tab', 'aria-selected': String(onNow), tabIndex: 0, title: t.path || t.title,
    onclick: () => show(t.id), onkeydown: e => { if (e.key === 'Enter') show(t.id); }, onauxclick: e => { if (e.button === 1) close(t.id); },
    onpointerdown: e => take(e, t),
    oncontextmenu: e => { e.preventDefault(); menu(e, [...(k.menu?.(t).slice(0, 5) || []), { label: 'Close', run: () => close(t.id) },
      { label: 'Close others here', run: async () => { for (const o of pane.tabs.filter(o => o !== t)) await close(o.id); } }, leaves().length > 1 && { label: 'Close this window', hint: 'Ctrl+Shift+W', run: () => emit('closepane', pane.id) }, null,
      { label: 'Move to a new pane on the right', run: () => move(t.id, paneOf(t.id), 'right') }, { label: 'Move to a new pane below', run: () => move(t.id, paneOf(t.id), 'bottom') }].filter(x => x !== false)); } },
  face(t), h('span', t.title), h('button.x', { 'aria-label': 'Close ' + t.title, onclick: e => { e.stopPropagation(); close(t.id); } }, t.dirty ? '●' : icon('x')));
  el.tab = t; return el;
}

// ---- dragging a tab ---------------------------------------------------------
// The tab hangs on the mouse as a copy (ghost). Its own element, unseen, takes the place it would get in a bar, so the
// others make room. The purple box (guide) is that place, or the pane the tab would get. No box: letting go changes nothing.
let held = null;
const calm = matchMedia('(prefers-reduced-motion: reduce)'), ROOM = [240, 150];       // the least a new pane may be, in pixels
const room = r => Math.min(r.w / ROOM[0], r.h / ROOM[1]);
/** The order of panes and tabs without their sizes, to tell whether a move changes anything. */
const order = (n, dir) => { if (!n.kids) return `[${n.tabs.map(t => t.id)}]`; const s = n.kids.map(k => order(k, n.dir)).join(); return n.dir === dir ? s : `${n.dir}(${s})`; };
const twin = n => n.kids ? { dir: n.dir, sizes: [...n.sizes], kids: n.kids.map(twin) } : { ...n, tabs: [...n.tabs] };
/** The place a tab would get at an edge of a pane, tried on a copy. Null when nothing would change or a pane would be too small. */
function landing(tid, to, edge) {
  const was = [root, active], least = Math.min(1, ...leaves().map(l => room(l.rect)));
  try {
    root = twin(root); to = leaves().find(l => l.id === to.id);
    const dst = shift(tid, to, edge); if (order(root) === order(was[0])) return null;
    place(root, 0, 0, area().clientWidth, area().clientHeight, []);
    return Math.min(room(dst.rect), room(to.rect)) < least ? null : dst.rect;
  } finally { [root, active] = was; }
}
function take(e, t) {
  if (e.button || e.pointerType === 'touch' || mobile.matches || held || e.target.closest('.x')) return;      // a finger scrolls the bar and opens the menu
  const el = e.currentTarget, b = el.getBoundingClientRect(), stop = new AbortController(), o = { signal: stop.signal };
  held = { t, el, stop, x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY, dx: e.clientX - b.left, dy: e.clientY - b.top, fits: new Map() };
  el.setPointerCapture(e.pointerId);
  const at = ev => { held.x = ev.clientX; held.y = ev.clientY; };
  addEventListener('pointermove', ev => {
    if (ev.pointerId !== e.pointerId) return; if (!(ev.buttons & 1)) return letGo(false); at(ev);
    if (!held.ghost) { if (Math.hypot(held.x - held.x0, held.y - held.y0) < 5) return; lift(b); area().setPointerCapture(e.pointerId); }
    held.f ||= requestAnimationFrame(() => follow());
  }, o);
  addEventListener('pointerup', ev => { if (ev.pointerId !== e.pointerId) return; at(ev); follow(); if (held) letGo(true); }, o);
  addEventListener('pointercancel', () => letGo(false), o);
  addEventListener('keydown', ev => { if (ev.key === 'Escape' && held.ghost) { ev.preventDefault(); ev.stopImmediatePropagation(); letGo(false); } }, { ...o, capture: true });
}
function lift(b) {
  const ghost = held.ghost = held.el.cloneNode(true); ghost.tab = held.t; ghost.classList.add('ghost'); Object.assign(ghost.style, { width: b.width + 'px', height: b.height + 'px' });
  held.guide = h('div.guide'); held.cover = h('div.zone'); document.body.append(ghost); area().append(held.cover, held.guide); document.body.classList.add('dragging', 'moving');
}
/** The bar or edge under the mouse: {l, row} for a bar, {l, edge, box} for an edge that can take the tab, else null. */
function spot(x, y) {
  const a = area(), W = a.clientWidth, H = a.clientHeight, g = gap() / 2 + 1, was = held.to;
  if (x < -24 || x > W + 24 || y > H + 24) return null;
  x = Math.max(0, Math.min(W, x)); y = Math.max(0, Math.min(H, y));
  const l = leaves().find(({ rect: r }) => x >= r.x - g && x <= r.x + r.w + g && y >= r.y - g && y <= r.y + r.h + g); if (!l) return null;
  const r = l.rect, top = r.y + bar();
  if (y < top + (was?.row && was.l === l ? 12 : 0)) return { l, row: a.querySelector(`.pane[data-id="${l.id}"] .tabrow`) };
  const fx = (x - r.x) / r.w, fy = (y - top) / (r.h - bar());
  for (const [edge] of [['left', fx], ['right', 1 - fx], ['top', fy], ['bottom', 1 - fy]].map(([e, d]) => [e, was?.l === l && was.edge === e ? d - .04 : d]).filter(e => e[1] < .33).sort((a, b) => a[1] - b[1])) {
    const k = l.id + edge; if (!held.fits.has(k)) held.fits.set(k, landing(held.t.id, l, edge));
    const box = held.fits.get(k); if (box) return { l, edge, box };
  }
  return null;
}
/** Tabs glide to where a change puts them. */
function glide(change) {
  const tabs = () => [...area().querySelectorAll('.tab')].filter(e => e.tab !== held?.t), was = new Map(calm.matches ? [] : tabs().map(e => [e.tab.id, e.getBoundingClientRect().left]));
  change();
  for (const e of tabs()) {
    e.getAnimations().forEach(a => a.cancel()); const d = was.has(e.tab.id) ? was.get(e.tab.id) - e.getBoundingClientRect().left : 0;
    if (Math.abs(d) > 1) e.animate([{ transform: `translateX(${d}px)` }, { transform: 'none' }], { duration: 160, easing: 'cubic-bezier(.2, 0, 0, 1)' });
  }
}
function follow(still) {
  const d = held; if (!d) return; cancelAnimationFrame(d.f); d.f = 0; if (!d.ghost) return; if (!paneOf(d.t.id)) return letGo(false);
  const a = area().getBoundingClientRect(), to = d.to = spot(d.x - a.left, d.y - a.top); let x = d.x - d.dx, y = d.y - d.dy, box = to?.box;
  const el = d.el = [...area().querySelectorAll('.tab')].find(e => e.tab === d.t) || d.el; el.classList.add('held');      // redrawn in the meantime: a new element
  const seat = (row, next) => { if (el.parentNode === row && (!row || el.nextSibling === next)) return; const go = () => row ? row.insertBefore(el, next) : el.remove(); still ? go() : glide(go); };
  if (to?.row) {
    const { row, l } = to, r = row.getBoundingClientRect(); if (el.parentNode !== row) seat(row, null);
    const w = el.offsetWidth, far = r.width - w, want = x - r.left, was = row.scrollLeft;
    if (want < 0 || want > far) { row.scrollLeft += Math.max(-12, Math.min(12, want < 0 ? want : want - far)); if (row.scrollLeft !== was) d.f = requestAnimationFrame(() => follow()); }
    const left = Math.max(0, Math.min(far, want)) + row.scrollLeft, others = [...row.children].filter(e => e !== el), after = el.offsetLeft;
    to.at = others.filter(e => left > e.offsetLeft - row.offsetLeft - (e.offsetLeft > after ? w : 0) + e.offsetWidth / 2).length;
    seat(row, others[to.at] || null);
    x = r.left + left - row.scrollLeft; y = r.top;
    if (others.length) box = { x: r.left - a.left + el.offsetLeft - row.offsetLeft - row.scrollLeft, y: r.top - a.top, w, h: r.height };
  } else seat(null);
  d.ghost.style.transform = `translate(${x}px, ${y}px)`; document.body.classList.toggle('snapping', !to?.row);
  const g = d.guide, on = g.classList.contains('show'); if (!box) return g.classList.remove('show');
  if (!on) g.style.transition = 'none';
  Object.assign(g.style, { left: box.x + 'px', top: box.y + 'px', width: box.w + 'px', height: box.h + 'px' }); if (!on) { g.offsetWidth; g.style.transition = ''; }
  g.classList.add('show');
}
function letGo(ok) {
  const d = held, { ghost, t, to } = d; held = null; d.stop.abort(); cancelAnimationFrame(d.f); if (!ghost) return;
  document.body.classList.remove('dragging', 'moving', 'snapping'); d.guide.remove(); d.cover.remove();
  const eat = e => { e.stopPropagation(); e.preventDefault(); }; addEventListener('click', eat, true); setTimeout(() => removeEventListener('click', eat, true));
  if (ok && to && paneOf(t.id)) { move(t.id, to.l, to.edge, to.at); viewOf(t.id)?.focus?.(); } else glide(render);
  const el = [...area().querySelectorAll('.tab')].find(e => e.tab === t); if (!el || calm.matches) return ghost.remove();
  el.getAnimations().forEach(a => a.cancel()); const b = el.getBoundingClientRect(); el.classList.add('held');
  ghost.animate([{ transform: ghost.style.transform }, { transform: `translate(${b.left}px, ${b.top}px)` }], { duration: 150, easing: 'cubic-bezier(.2, 0, 0, 1)', fill: 'forwards' }).onfinish = () => { ghost.remove(); el.classList.remove('held'); };
}
// ---- dragging the line between panes ----------------------------------------
function drag(e, o) {
  e.preventDefault(); const n = o.grip, i = o.i, start = o.row ? e.clientX : e.clientY, sum = n.sizes[i] + n.sizes[i + 1], s0 = n.sizes[i];
  const span = (o.row ? area().clientWidth : area().clientHeight); document.body.classList.add('dragging'); let f = 0;
  const mv = ev => { n.sizes[i] = Math.min(sum - .08, Math.max(.08, s0 + ((o.row ? ev.clientX : ev.clientY) - start) / span)); n.sizes[i + 1] = sum - n.sizes[i]; f ||= requestAnimationFrame(() => { f = 0; render(); }); };
  const up = () => { removeEventListener('pointermove', mv); removeEventListener('pointerup', up); document.body.classList.remove('dragging'); };
  addEventListener('pointermove', mv); addEventListener('pointerup', up);
}

// ---- remembering ------------------------------------------------------------
const key = () => 'parachute-layout' + (space === 'main' ? '' : '@' + space);
const slim = n => n.kids ? { dir: n.dir, sizes: n.sizes, kids: n.kids.map(slim) } : { cur: n.tabs.findIndex(t => t.id === n.cur), on: n === active, tabs: n.tabs.map(({ kind, key, title, path }) => ({ kind, key, title, path })) };
let ready = false;      // the first redraw comes before restore() and must not save an empty layout
export function save() { if (!ready) return; try { localStorage.setItem(key(), root ? JSON.stringify(slim(root)) : ''); } catch { /* storage full or blocked */ } }
/** Shows a computer's own tabs. The ones it had before are kept as they were, unsaved text and all. */
export function use(account, ok) {
  okay = ok; if (account === space) return;
  const start = !space; if (!start) { save(); away.set(space, { root, active }); }
  space = account; const was = away.get(account); away.delete(account);
  if (was) { ({ root, active } = was); sweep(ok); render(); } else { root = active = null; restore(ok); }
  if (!start) viewOf(active?.cur)?.focus?.();              // else what is typed next goes nowhere, or to the single-key shortcuts
}
/** Forgets the tabs of a computer that was disconnected. */
export function forget(s) { const a = away.get(s); away.delete(s); for (const t of a?.root ? leaves(a.root).flatMap(l => l.tabs) : []) { const v = views.get(t.id); v?.api?.close?.(); v?.el.remove(); views.delete(t.id); } localStorage.removeItem('parachute-layout@' + s); }
/** Drops tabs whose chat was deleted or archived. */
export function sweep(ok) {
  const gone = allTabs().filter(t => !ok(t)); if (!gone.length) return;
  for (const t of gone) { const p = paneOf(t.id), v = views.get(t.id); p.tabs = p.tabs.filter(x => x !== t); if (p.cur === t.id) p.cur = p.tabs[0]?.id; v?.api?.close?.(); v?.el.remove(); views.delete(t.id); if (!p.tabs.length) prune(p); }
  render();
}
function restore(ok) {
  const grow = n => {
    if (n.kids) { const kids = n.kids.map(grow), keep = kids.map((k, i) => [k, n.sizes[i]]).filter(k => k[0]); if (!keep.length) return null; if (keep.length === 1) return keep[0][0]; const s = keep.reduce((a, k) => a + k[1], 0); return { dir: n.dir, kids: keep.map(k => k[0]), sizes: keep.map(k => k[1] / s) }; }
    const tabs = n.tabs.filter(t => kinds[t.kind] && ok(t)).map(t => ({ ...t, id: 't' + seq++ })); if (!tabs.length) return null;
    const l = leaf(tabs); l.cur = (tabs[n.cur] || tabs[0]).id; if (n.on) active = l; return l;
  };
  try { const s = localStorage.getItem(key()); if (s) root = grow(JSON.parse(s)); } catch { root = null; }
  ready = true; active ||= leaves()[0]; render();
}
new ResizeObserver(() => render()).observe(area()); on('shape', () => ready && render());
