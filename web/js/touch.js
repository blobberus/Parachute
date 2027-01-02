// What a phone or tablet needs beyond the layout in app.css: swiping the drawer, and the room left by the keyboard.
import { $, h, mobile, touch, iPad, drawer } from './util.js';
import { sideOpen, toggleSide, closeSide } from './explorer.js';
import * as L from './layout.js';

// ---- swipes: a pull to the right brings the sidebar, one back closes it, both under the finger; the title or the right edge changes window ----
const EDGE = 28, side = $('#side'), scrim = $('#scrim'); let from = null;
const alone = navigator.standalone || matchMedia('(display-mode: standalone)').matches;
const isOpen = () => document.body.classList.contains('side-open'), typing = () => document.body.classList.contains('typing');
/** Things that use a sideways finger themselves. */
const taken = el => { if (el.closest('.xterm, .monaco-editor, canvas, input, .grip, iframe, dialog')) return true; for (let e = el; e && e !== document.body; e = e.parentElement) if (e.scrollWidth > e.clientWidth + 1 && /auto|scroll/.test(getComputedStyle(e).overflowX)) return true; return false; };
addEventListener('touchstart', e => {
  if (from?.on) settle(false); from = null; if (!touch.matches || e.touches.length !== 1 || document.querySelector('dialog[open], .menu')) return;
  const { clientX: x, clientY: y } = e.touches[0], edge = x <= EDGE;
  const job = drawer() && isOpen() ? 'close' : mobile.matches && e.target.closest('.htitle') ? 'turn' : mobile.matches && x >= innerWidth - EDGE && !(e.target.closest('.md') && taken(e.target)) ? 'next' : !sideOpen() && (edge || drawer()) ? 'open' : '';
  from = { x, y, job, edge, el: e.target, t: performance.now(), at: x, v: 0 };
  // In a Safari tab the edges also mean "back" and "forward". Taking the touch here keeps that from leaving the app.
  if (!alone && (job === 'open' && x < 16 || job === 'next' && x > innerWidth - 16) && !e.target.closest('button, a, input, textarea')) e.preventDefault();
}, { passive: false });
addEventListener('touchmove', e => {
  if (!from || e.touches.length !== 1) return; const { clientX: x, clientY: y } = e.touches[0], dx = x - from.x, dy = y - from.y, { job } = from, now = performance.now();
  if (from.on) {                                                         // the drawer hangs on the finger
    e.preventDefault(); if (now > from.t) from.v = (x - from.at) / (now - from.t) * .6 + from.v * .4; from.at = x; from.t = now;
    const w = side.offsetWidth, p = Math.max(0, Math.min(1, (job === 'close' ? 1 : 0) + (x - from.x0) / w)); from.p = p;
    side.style.transform = `translate3d(${(p - 1) * w}px, 0, 0)`; scrim.style.opacity = p / 2; return;
  }
  // Pulling the chat down puts the keyboard away.
  if (typing() && dy > 56 && dy > Math.abs(dx) * 2 && from.el.closest('.scroll')) { from = null; document.activeElement?.blur?.(); return; }
  if (Math.abs(dy) > 10 && Math.abs(dy) > Math.abs(dx)) { if (typing() && dy > 0) from.job = ''; else from = null; return; }
  if (!job || Math.abs(dx) < 8 || Math.abs(dy) > Math.abs(dx) * .7) return;
  if (job === 'open' && dx < 0 || job === 'close' && dx > 0 || job === 'next' && dx > 0) { from = null; return; }
  if ((job === 'open' || job === 'close') && drawer()) {
    if (!from.edge && (taken(from.el) || !getSelection().isCollapsed)) { from = null; return; }
    e.preventDefault(); Object.assign(from, { on: true, x0: x, at: x, t: now, p: job === 'close' ? 1 : 0 }); document.body.classList.add('pulling'); if (job === 'open') document.activeElement?.blur?.(); return;
  }
  e.preventDefault(); if (Math.abs(dx) < 36) return; from = null; document.activeElement?.blur?.(); if (job === 'open') toggleSide(true); else L.slide(dx < 0 ? 1 : -1);
}, { passive: false });
/** Lets go of the drawer: a flick decides, else how far it came. */
function settle(done = true) {
  const { p, v, job, t } = from, flick = performance.now() - t < 80 && Math.abs(v) > .25; from = null;
  const open = !done ? job === 'close' : flick ? v > 0 : p > .45;
  document.body.classList.remove('pulling'); side.style.transform = scrim.style.opacity = ''; if (open !== isOpen()) toggleSide(open);
}
// A tap beside the open drawer closes it as the finger lifts. iOS does not always turn a tap on a plain layer into a click.
addEventListener('touchend', e => {
  if (from?.on) settle();
  else if (from?.job === 'close' && !side.contains(from.el) && e.changedTouches.length === 1) {
    const t = e.changedTouches[0]; if (Math.hypot(t.clientX - from.x, t.clientY - from.y) < 12) { e.preventDefault(); closeSide(); }   // no click on what lies under it
  }
  from = null;
}, { passive: false }); addEventListener('touchcancel', () => { if (from?.on) settle(false); from = null; });
scrim.onclick = closeSide;

// ---- iOS has no contextmenu event: holding a finger on a row, tab or header button opens its menu ----
if (/iPhone|iPad/.test(navigator.userAgent) || iPad) {
  let hold, ate = false; const stop = () => clearTimeout(hold);
  addEventListener('touchstart', e => {
    stop(); ate = false; const el = e.target.closest('.tab, .sess, .node, .hb, .acct, .dev, .chip'); if (!el || e.touches.length !== 1) return;
    const { clientX, clientY } = e.touches[0];
    hold = setTimeout(() => { const m = new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX, clientY }); e.target.dispatchEvent(m); if (m.defaultPrevented) { ate = true; from = null; } }, 480);
  }, { passive: true });
  addEventListener('touchmove', stop, { passive: true }); addEventListener('touchcancel', stop);
  addEventListener('touchend', e => { stop(); if (ate) { ate = false; e.preventDefault(); } }, { passive: false });
}

// ---- iOS lays the keyboard over the page instead of shrinking it: fit the app into what is left ----
// Some versions shrink innerHeight along with it, so the tallest height seen at this width is what counts as the whole screen.
const vv = window.visualViewport, tall = {};
function fit() {
  // Ignore transient keyboard measurements too small for the tab bar, composer and status row.
  // Collapsing the grid would leave the previous chat view drawn over the status row.
  if (!touch.matches || vv.scale > 1.01 || vv.height < 140 || !vv.width) return;
  const app = $('#app'), w = Math.round(vv.width), a = document.activeElement;
  const full = tall[w] = Math.max(tall[w] || 0, vv.height, innerHeight, document.documentElement.clientHeight), up = full - vv.height > 120 && !!a?.matches('input, textarea, select, [contenteditable]');
  document.body.classList.toggle('typing', up); app.style.height = up ? vv.height + 'px' : ''; app.style.bottom = up ? 'auto' : ''; app.style.top = up ? vv.offsetTop + 'px' : '';
  if (up && (scrollY || vv.offsetTop)) scrollTo(0, 0);
  shown();
}
if (vv) {
  for (const e of ['resize', 'scroll']) vv.addEventListener(e, fit);
  addEventListener('resize', fit);                    // iOS grows a home-screen app to the whole screen a moment after it starts
  // iOS moves the page while the keyboard slides in and does not always say so afterwards.
  for (const e of ['focusin', 'focusout']) addEventListener(e, () => { if (touch.matches) for (const t of [0, 120, 300, 600]) setTimeout(fit, t); });
}

// ---- Screen measurements, to find gaps on a real phone. Turned on and off from the title menu. ----
let readout = null; const probe = h('div.probe');
export const measuring = () => !!readout;
export function measure(on = !readout) { localStorage.setItem('measure', on ? '1' : ''); readout?.remove(); probe.remove(); readout = on ? h('div.measure') : null; if (on) document.body.append(probe, readout); shown(); }
function shown() {
  if (!readout) return; const p = getComputedStyle(probe), r = n => Math.round(n), a = $('#app').getBoundingClientRect();
  readout.textContent = `window ${innerWidth}×${innerHeight}  visible ${r(vv?.width)}×${r(vv?.height)} at ${r(vv?.offsetTop)}, zoom ${vv?.scale?.toFixed(2)}\nscreen ${screen.width}×${screen.height}  app ${r(a.top)} to ${r(a.bottom)}  safe ${parseInt(p.paddingTop)}/${parseInt(p.paddingBottom)}  ${navigator.standalone ? 'home screen' : 'browser'}${document.body.classList.contains('typing') ? ', keyboard' : ''}`;
}
if (localStorage.getItem('measure')) measure(true);
