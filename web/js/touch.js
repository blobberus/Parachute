// What a phone needs beyond the layout in app.css: swiping the drawer, and the room left by the keyboard.
import { $, mobile } from './util.js';
import { emit } from './store.js';

// ---- a quick swipe from the left edge opens the drawer, a swipe back closes it ----
const EDGE = 28; let from = null;
const alone = navigator.standalone || matchMedia('(display-mode: standalone)').matches;
const opened = () => document.body.classList.contains('side-open');
addEventListener('touchstart', e => {
  from = null; if (!mobile.matches || e.touches.length !== 1 || document.querySelector('dialog[open], .menu')) return;
  const { clientX: x, clientY: y } = e.touches[0]; if (!opened() && x > EDGE) return;
  from = { x, y, t: performance.now() };
  // In a Safari tab this edge also means "back". Taking the touch here keeps that from leaving the app.
  if (!alone && !opened() && x < 16 && !e.target.closest('button, a, input, textarea')) e.preventDefault();
}, { passive: false });
addEventListener('touchmove', e => {
  if (!from) return; const { clientX: x, clientY: y } = e.touches[0], dx = x - from.x, dy = Math.abs(y - from.y);
  if (performance.now() - from.t > 500 || dy > 40) { from = null; return; }
  if (opened() ? dx < -48 && dy < -dx * .6 : dx > 42 && dy < dx * .6) { const on = !opened(); from = null; document.activeElement?.blur?.(); document.body.classList.toggle('side-open', on); emit('side'); }
}, { passive: true });

// ---- iOS lays the keyboard over the page instead of shrinking it: fit the app into what is left ----
const vv = window.visualViewport;
function fit() {
  const up = mobile.matches && vv.scale < 1.01 && innerHeight - vv.height > 120, app = $('#app');
  document.body.classList.toggle('typing', up); app.style.height = up ? vv.height + 'px' : ''; app.style.bottom = up ? 'auto' : ''; app.style.top = up ? vv.offsetTop + 'px' : '';
  if (up) scrollTo(0, 0);
}
if (vv) for (const e of ['resize', 'scroll']) vv.addEventListener(e, fit);
