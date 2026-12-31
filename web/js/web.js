// Web pages in a tab, and what a right-click on a link offers. The page itself is drawn by the desktop window
// (webpane.py) on top of the tab, so it is hidden while a menu or dialog needs the same place.
import { h, ib, menu, toast, copy, put } from './util.js';
import { emit, on } from './store.js';
import * as L from './layout.js';

const HOME = 'https://www.google.com/';
const desk = () => window.pywebview?.api?.web_open ? window.pywebview.api : null;
const bridge = new Promise(res => { if (desk()) return res(desk()); addEventListener('pywebviewready', () => res(desk())); setTimeout(() => res(desk()), 4000); });
bridge.then(b => b?.web_close());                    // pages left over from before a reload

/** What was typed becomes an address, or a Google search. */
export function address(t) {
  t = t.trim(); if (!t) return HOME;
  if (/^https?:\/\/\S+$/i.test(t)) return t;
  if (/^(localhost|\d{1,3}(\.\d{1,3}){3})(:\d+)?([/?#]\S*)?$/i.test(t)) return 'http://' + t;
  if (/^[\w-]+(\.[\w-]+)*\.[a-z]{2,}(:\d+)?([/?#]\S*)?$/i.test(t)) return 'https://' + t;
  return HOME + 'search?q=' + encodeURIComponent(t);
}
const host = u => { try { return new URL(u).host.replace(/^www\./, ''); } catch { return 'Web page'; } };
export const browse = u => window.open(u, '_blank', 'noopener');
export const openWeb = (url = HOME, where = 'side') => { L.open({ kind: 'web', key: crypto.randomUUID?.() || String(Math.random()), title: host(url), path: url }, where); };
export const linkMenu = url => [
  desk() && { label: 'Open beside in Parachute', run: () => openWeb(url) }, { label: 'Open in your browser', run: () => browse(url) }, { label: 'Copy the address', run: () => copy(url) }].filter(Boolean);
document.addEventListener('contextmenu', e => {
  const a = e.target.closest?.('a[href]'); if (!a || !desk() || !/^https?:/i.test(a.getAttribute('href'))) return;
  e.preventDefault(); e.stopPropagation(); menu(e, linkMenu(a.href));
}, true);

const live = new Map();                              // tab id -> {sync, on}
addEventListener('webpane', e => live.get(e.detail.id)?.on(e.detail));
let q = 0; const syncAll = () => { q ||= requestAnimationFrame(() => { q = 0; live.forEach(v => v.sync()); }); };
const OVER = '.menu, dialog[open], .zone, .which, .askbar, .askcard, .rec, .toast.ask, .side-open #side';
if (window.MutationObserver) { const m = new MutationObserver(syncAll); m.observe(document.body, { childList: true, attributes: true, attributeFilter: ['class'] }); m.observe(document.getElementById('panes'), { childList: true }); m.observe(document.getElementById('toasts'), { childList: true }); }
addEventListener('resize', syncAll); on('active', syncAll);

L.register('web', { icon: 'globe', menu: t => [{ label: 'Open in your browser', run: () => browse(t.path) }, { label: 'Copy the address', run: () => copy(t.path) }], open(tab, el) {
  let api, busy = false, last = '', s = { back: false, forward: false }, typing = false;
  const id = tab.id, box = h('div.webbox'), go = w => api?.web_go(id, w);
  const input = h('input', { type: 'text', value: tab.path, 'aria-label': 'Address or search', placeholder: 'Address, or search Google', spellcheck: false, autocomplete: 'off',
    onfocus: () => { typing = true; input.select(); }, onblur: () => { typing = false; input.value = tab.path; },
    onkeydown: e => { if (e.key === 'Enter') { const u = address(input.value); tab.path = u; api ? api.web_open(id, u) : browse(u); input.blur(); go('focus'); } else if (e.key === 'Escape') { input.blur(); go('focus'); } } });
  const back = ib('left', 'Back', () => go('back')), fwd = ib('right', 'Forward', () => go('forward')), load = ib('reload', 'Reload', () => go(busy ? 'stop' : 'reload'));
  const tools = () => { back.disabled = !s.back; fwd.disabled = !s.forward; el.classList.toggle('busy', busy); load.title = busy ? 'Stop' : 'Reload'; };
  el.append(h('div.vbar.web', back, fwd, load, input, ib('ext', 'Open in your browser', () => browse(tab.path))), box); tools();
  const sync = () => {
    if (!api) return; const r = box.getBoundingClientRect(), k = devicePixelRatio, gone = el.hidden || !r.width;
    const under = !gone && [...document.querySelectorAll(OVER)].some(o => { const b = o.getBoundingClientRect(); return b.width && b.left < r.right && b.right > r.left && b.top < r.bottom && b.bottom > r.top; });
    const now = [r.left * k, r.top * k, r.width * k, r.height * k].map(Math.round).concat(!gone && !under, gone); if (String(now) === last) return; last = String(now); api.web_place(id, ...now);
  };
  live.set(id, { sync, on(m) {
    if (m.focus) return L.touch(id);
    if (m.popup) return openWeb(m.popup, 'here');
    if (m.key === 'address') return input.focus(); if (m.key) return emit('shortcut', m.key);
    if (m.error) return toast(m.error, true);
    if ('busy' in m) busy = m.busy;
    if (m.url) { s = m; if (/^https?:/i.test(m.url)) tab.path = m.url; if (!typing) input.value = tab.path; L.retitle(id, m.title && !/^https?:|^about:/i.test(m.title) ? m.title : host(tab.path)); L.save(); }
    tools();
  } });
  const w = new MutationObserver(sync), ro = new ResizeObserver(sync); w.observe(el, { attributes: true, attributeFilter: ['hidden', 'style'] }); ro.observe(box);
  bridge.then(b => { if (!live.has(id)) return; if (!b) { put(box, h('div.none', h('p', 'Web pages open here only in the Parachute window on your computer.'), h('button.primary', { onclick: () => browse(tab.path) }, 'Open in the browser'))); return; } api = b; api.web_open(id, tab.path); sync(); });
  return { focus: () => {}, show: sync, address: () => input.focus(), close() { w.disconnect(); ro.disconnect(); live.delete(id); api?.web_close(id); } };
} });
/** An empty page with the cursor in its address bar. */
export function newWeb(where = 'here') { openWeb(HOME, where); const t = L.activeTab(); L.viewOf(t.id)?.address?.(); }
