// What a phone or tablet needs beyond the layout in app.css: swiping the drawer, and the room left by the keyboard.
import { $, mobile, tablet, touch, iPad } from './util.js';
import { sideOpen, toggleSide, closeSide } from './explorer.js';
import * as L from './layout.js';

// ---- swipes: the left edge brings the sidebar, a swipe back closes it; the title or the right edge changes window ----
const EDGE = 28; let from = null;
const alone = navigator.standalone || matchMedia('(display-mode: standalone)').matches;
addEventListener('touchstart', e => {
  from = null; if (!touch.matches || e.touches.length !== 1 || document.querySelector('dialog[open], .menu')) return;
  const { clientX: x, clientY: y } = e.touches[0], over = document.body.classList.contains('side-open');
  const job = over ? 'close' : mobile.matches && e.target.closest('.htitle') ? 'turn' : x <= EDGE && !sideOpen() ? 'open' : mobile.matches && x >= innerWidth - EDGE ? 'next' : '';
  if (!job) return; from = { x, y, job, t: performance.now() };
  // In a Safari tab the edges also mean "back" and "forward". Taking the touch here keeps that from leaving the app.
  if (!alone && (job === 'open' && x < 16 || job === 'next' && x > innerWidth - 16) && !e.target.closest('button, a, input, textarea')) e.preventDefault();
}, { passive: false });
addEventListener('touchmove', e => {
  if (!from) return; const { clientX: x, clientY: y } = e.touches[0], dx = x - from.x, dy = Math.abs(y - from.y), { job } = from;
  if (performance.now() - from.t > 500 || dy > 40) { from = null; return; }
  if (Math.abs(dx) < 44 || dy > Math.abs(dx) * .6) return;
  from = null; if (job === (dx > 0 ? 'close' : 'open') || (job === 'next' && dx > 0)) return;
  document.activeElement?.blur?.();
  if (job === 'open' || job === 'close') toggleSide(job === 'open'); else L.slide(dx < 0 ? 1 : -1);
}, { passive: true });
// On a tablet the page beside the open drawer closes it.
addEventListener('pointerdown', e => { if (tablet.matches && document.body.classList.contains('side-open') && !e.target.closest('#side, #status, .menu, dialog')) closeSide(); }, true);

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
const vv = window.visualViewport;
function fit() {
  const up = touch.matches && vv.scale < 1.01 && innerHeight - vv.height > 120, app = $('#app');
  document.body.classList.toggle('typing', up); app.style.height = up ? vv.height + 'px' : ''; app.style.bottom = up ? 'auto' : ''; app.style.top = up ? vv.offsetTop + 'px' : '';
  if (up) scrollTo(0, 0);
}
if (vv) for (const e of ['resize', 'scroll']) vv.addEventListener(e, fit);
