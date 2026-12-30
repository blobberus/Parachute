// Themes are kitty .conf files. A few colours in, the whole interface out.
import { S, on, saveSetting } from './store.js';
import { mobile } from './util.js';

const HEX = /^#[0-9a-f]{6}$/i;
/** Reads kitty's `key value` lines. Unknown keys are ignored, so any kitty theme can be pasted in. */
export function parse(text) {
  const t = { name: (text.match(/^##\s*name:\s*(.+)$/m) || [])[1], blurb: (text.match(/^##\s*blurb:\s*(.+)$/m) || [])[1] };
  for (const l of text.split('\n')) {
    const m = l.match(/^\s*([a-z_0-9]+)\s+(#[0-9a-f]{3,6})\b/i);
    if (m) t[m[1]] = m[2].length === 4 ? '#' + [...m[2].slice(1)].map(c => c + c).join('') : m[2].toLowerCase();
  }
  t.background ||= '#101413'; t.foreground ||= '#dfe7e4';
  const dflt = ['#1a201e', '#e8919c', '#a9cf8f', '#e3c983', '#86c3e4', '#e6a3c8', '#8ad3bb', '#c3cdc9'];
  for (let i = 0; i < 16; i++) t['color' + i] ||= t['color' + (i - 8)] || dflt[i % 8];
  t.accent = HEX.test(S.settings.accent) ? S.settings.accent : t.active_border_color || t.cursor || t.color6;
  if (HEX.test(S.settings.accent)) t.cursor = t.accent;
  t.cursor = HEX.test(t.cursor || '') ? t.cursor : t.accent;
  t.selection_background = HEX.test(t.selection_background || '') ? t.selection_background : mix(t.background, t.accent, .3);
  t.dark = lum(t.background) < .4;
  return t;
}
const rgb = c => [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16));
export const mix = (a, b, k) => { const x = rgb(a), y = rgb(b); return '#' + x.map((v, i) => Math.round(v + (y[i] - v) * k).toString(16).padStart(2, '0')).join(''); };
const lum = c => { const [r, g, b] = rgb(c).map(v => (v /= 255) <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; };
export const contrast = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
/** Moves a colour toward the text colour until it reads on the background. */
function readable(c, bg, fg, want = 4.5) { for (let k = 0; k <= 1; k += .1) { const x = mix(c, fg, k); if (contrast(x, bg) >= want) return x; } return fg; }

export let T = {};
const hooks = new Set();
export const onTheme = f => { hooks.add(f); if (T.background) f(T); return () => hooks.delete(f); };

export function apply(text) {
  const t = T = parse(text), r = document.documentElement.style, bg = t.background, fg = t.foreground;
  const v = {
    bg, fg, accent: t.accent, 'accent-ink': contrast(t.accent, '#0c0f0e') > contrast(t.accent, '#ffffff') ? '#0c0f0e' : '#ffffff',
    'accent-text': readable(t.accent, bg, fg),
    // Iridium's idea: the frame around the panes is the ground stained with the accent.
    frame: mix(t.dark ? mix(bg, '#000000', .35) : bg, t.accent, t.dark ? .1 : .16),
    edge: mix(bg, mix(fg, t.accent, .5), t.dark ? .17 : .2), rule: mix(bg, fg, .09), control: mix(bg, fg, .24),
    raised: mix(bg, fg, .045), hover: mix(bg, fg, .075), active: mix(bg, mix(fg, t.accent, .5), .14),
    muted: readable(mix(bg, fg, .66), mix(bg, fg, .075), fg), sel: t.selection_background,
    'sel-ink': contrast(fg, t.selection_background) >= 4.5 ? fg : t.selection_foreground || fg, cursor: t.cursor,
    'add-bg': mix(bg, t.color2, .13), 'del-bg': mix(bg, t.color1, .15), 'warn-bg': mix(bg, t.color3, .1),
  };
  ['red', 'green', 'yellow', 'blue', 'pink', 'teal'].forEach((n, i) => { v[n] = readable(t['color' + (i + 1)], bg, fg); });
  for (const [k, c] of Object.entries(v)) r.setProperty('--' + k, c);
  t.v = v; pattern();
  document.documentElement.style.colorScheme = t.dark ? 'dark' : 'light';
  document.querySelector('meta[name=theme-color]').content = v.frame;
  titleBar(); hooks.forEach(f => f(t));
}
/** The desktop window's title bar takes the frame's colour (desktop.py).
 *  It waits a moment: pywebview may set up its bridge twice at the start, and a call in between loses its reply. */
let barTimer;
function titleBar() {
  if (!window.pywebview) return;
  clearTimeout(barTimer); barTimer = setTimeout(() => { const api = window.pywebview.api; if (!api?.frame || !T.v) return; document.body.classList.add('desk'); api.frame(T.v.frame, T.v.edge, T.dark); }, 100);
}
addEventListener('pywebviewready', titleBar);
export const current = () => S.themes.find(t => t.id === S.settings.theme) || S.themes[0];
export function refresh() {
  if (current()) apply(current().text);
  document.documentElement.style.setProperty('--fs', (mobile.matches ? Math.max(14, S.settings.font_size) : S.settings.font_size || 13) + 'px');
  effects(S.settings.effects || {});
}
on('settings', refresh); on('themes', refresh);
export const pick = id => { S.settings.theme = id; refresh(); return saveSetting('theme', id); };

// ---- background pattern -------------------------------------------------------
// One small SVG tile repeated behind the panes. s is its size, w the line width.
const line = (d, w) => `<path d="${d}" fill="none" stroke-width="${w}"/>`;
export const PATTERNS = {
  none: ['Plain', null],
  ripstop: ['Ripstop', (s, w) => line(`M-1 -1L${s + 1} ${s + 1}M${s + 1} -1L-1 ${s + 1}`, w)],
  twill: ['Twill', (s, w) => line(`M-1 ${s + 1}L${s + 1} -1M-1 1L1 -1M${s - 1} ${s + 1}L${s + 1} ${s - 1}`, w)],
  grid: ['Grid', (s, w) => line(`M0 ${s / 2}H${s}M${s / 2} 0V${s}`, w)],
  pinstripe: ['Pinstripe', (s, w) => line(`M${s / 2} 0V${s}`, w)],
  scanline: ['Lines', (s, w) => line(`M0 ${s / 2}H${s}`, w)],
  dots: ['Dots', (s, w) => `<circle cx="${s / 2}" cy="${s / 2}" r="${w}" class="f"/>`],
  plus: ['Plus', (s, w) => line(`M${s / 2} ${s * .3}V${s * .7}M${s * .3} ${s / 2}H${s * .7}`, w)],
  chevron: ['Chevron', (s, w) => line(`M-1 ${s * .75 + 1}L${s / 2} ${s * .25}L${s + 1} ${s * .75 + 1}`, w)],
  waves: ['Waves', (s, w) => line(`M0 ${s / 2}Q${s / 4} ${s * .15} ${s / 2} ${s / 2}T${s} ${s / 2}`, w)],
  scales: ['Scales', (s, w) => line(`M0 ${s / 2}A${s / 2} ${s / 2} 0 0 0 ${s} ${s / 2}M${-s / 2} 0A${s / 2} ${s / 2} 0 0 0 ${s / 2} 0A${s / 2} ${s / 2} 0 0 0 ${s * 1.5} 0M${-s / 2} ${s}A${s / 2} ${s / 2} 0 0 0 ${s / 2} ${s}A${s / 2} ${s / 2} 0 0 0 ${s * 1.5} ${s}`, w)],
  canopies: ['Canopies', (s, w) => line(`M${s * .2} ${s * .45}A${s * .3} ${s * .3} 0 0 1 ${s * .8} ${s * .45}ZM${s * .2} ${s * .45}L${s / 2} ${s * .85}L${s * .8} ${s * .45}M${s / 2} ${s * .45}V${s * .85}`, w)],
};
const num = (v, lo, hi, d) => Math.min(hi, Math.max(lo, Number.isFinite(+v) ? +v : d));
/** CSS for a pattern: {image, size}. p: {kind, size, strength, line, color} */
export function tile(p) {
  const f = Object.hasOwn(PATTERNS, p.kind) && PATTERNS[p.kind][1]; if (!f) return { image: 'none', size: 'auto' };
  const s = num(p.size, 4, 80, 10), w = num(p.line, .5, 8, 1), k = num(p.strength, 0, 100, 20) / 100 * (T.dark ? 1 : 1.5);
  const c = mix(T.v?.frame || T.background, HEX.test(p.color) ? p.color : T.accent, Math.min(1, k));
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${s}" height="${s}" stroke="${c}"><style>.f{fill:${c};stroke:none}</style>${f(s, w)}</svg>`;
  return { image: `url("data:image/svg+xml,${encodeURIComponent(svg)}")`, size: `${s}px ${s}px` };
}
export function pattern(p = S.settings.pattern || {}) { const t = tile(p), r = document.documentElement.style; r.setProperty('--pattern', t.image); r.setProperty('--pattern-size', t.size); }

// ---- effects ------------------------------------------------------------------
// Each is off unless chosen, sits above the app without taking clicks, and stops drawing when idle.
export const FX = [
  ['trail', 'Cursor trail', 'The caret glides and leaves a tail, like kitty'],
  ['scan', 'Scanlines', 'A tube screen'],
  ['grain', 'Film grain', 'A still, fine noise'],
  ['vignette', 'Vignette', 'Darker corners'],
  ['glow', 'Phosphor glow', 'Text bleeds a little light'],
  ['drift', 'Drifting canopies', 'Slow parachutes behind the panes'],
  ['clear', 'Clear panes', 'Panes let the ground show through'],
];
function effects(f) {
  const c = document.documentElement.classList;
  for (const [k] of FX) c.toggle('fx-' + k, !!f[k]);
  trail(!!f.trail); drift(!!f.drift);
}
const calm = matchMedia('(prefers-reduced-motion: reduce)');

// Caret trail: a quad stretched between where the caret was and where it is.
let trailOn = false, tc, raf = 0, cur = null, corners = null;
function caretRect() {
  const a = document.activeElement;
  if (a?.closest?.('.monaco-editor')) return a.closest('.monaco-editor').querySelector('.cursor')?.getBoundingClientRect();
  if (a?.closest?.('.xterm')) return a.closest('.xterm').querySelector('.xterm-cursor')?.getBoundingClientRect();
  if (a?.tagName === 'TEXTAREA' && a._mirror) return a._mirror();
}
function trail(want) {
  want = want && !calm.matches;
  if (want === trailOn) return;
  trailOn = want;
  if (!want) { tc?.remove(); tc = null; return; }
  tc = document.createElement('canvas'); tc.className = 'fxc'; document.body.append(tc);
}
function kick() { if (trailOn && !raf) raf = requestAnimationFrame(step); }
for (const e of ['keydown', 'input', 'pointerup', 'focusin']) addEventListener(e, () => setTimeout(kick, 0), true);
function step() {
  raf = 0; if (!tc) return;
  const r = caretRect(), g = tc.getContext('2d'), d = devicePixelRatio;
  if (tc.width !== innerWidth * d) { tc.width = innerWidth * d; tc.height = innerHeight * d; }
  g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, innerWidth, innerHeight);
  if (!r || !r.height) { corners = null; return; }
  const w = Math.max(2, Math.min(r.width, 10)), goal = [[r.left, r.top], [r.left + w, r.top], [r.left + w, r.bottom], [r.left, r.bottom]];
  if (!corners) { corners = goal; return; }
  const cx = r.left + w / 2, cy = r.top + r.height / 2;
  const mx = corners.reduce((s, c) => s + c[0], 0) / 4, my = corners.reduce((s, c) => s + c[1], 0) / 4;
  let far = 0;
  corners = corners.map((c, i) => {                         // leading corners arrive first
    const lead = (goal[i][0] - cx) * (cx - mx) + (goal[i][1] - cy) * (cy - my) > 0 ? .55 : .24;
    const n = [c[0] + (goal[i][0] - c[0]) * lead, c[1] + (goal[i][1] - c[1]) * lead];
    far = Math.max(far, Math.hypot(goal[i][0] - n[0], goal[i][1] - n[1])); return n;
  });
  if (far > .6) {
    g.fillStyle = T.cursor; g.globalAlpha = .75; g.beginPath(); corners.forEach((c, i) => g[i ? 'lineTo' : 'moveTo'](...c)); g.fill(); g.globalAlpha = 1;
    raf = requestAnimationFrame(step);
  } else corners = goal;
}

// Drifting canopies at 20 frames a second, paused when the window is hidden.
let dc, dt;
function drift(want) {
  want = want && !calm.matches;
  if (want === !!dc) return;
  if (!want) { clearInterval(dt); dc.remove(); dc = null; return; }
  dc = document.createElement('canvas'); dc.className = 'driftc'; document.body.prepend(dc);
  const items = Array.from({ length: 9 }, () => ({ x: Math.random(), y: Math.random(), s: 12 + Math.random() * 26, p: Math.random() * 6 }));
  dt = setInterval(() => {
    if (document.hidden) return;
    if (dc.width !== innerWidth || dc.height !== innerHeight) { dc.width = innerWidth; dc.height = innerHeight; }
    const g = dc.getContext('2d'); g.clearRect(0, 0, dc.width, dc.height); g.strokeStyle = T.accent; g.lineWidth = 1; g.globalAlpha = .35;
    for (const o of items) {
      o.y += .0004 * (o.s / 20); o.p += .03; if (o.y > 1.1) { o.y = -.1; o.x = Math.random(); }
      const x = o.x * dc.width + Math.sin(o.p) * 14, y = o.y * dc.height, s = o.s;
      g.beginPath(); g.arc(x, y, s, Math.PI, 0);
      for (let i = 0; i < 4; i++) g.arc(x + s - s / 4 - i * s / 2, y, s / 4, 0, Math.PI, true);
      for (const k of [-1, -.5, 0, .5, 1]) { g.moveTo(x + k * s, y); g.lineTo(x, y + s * 1.3); }
      g.stroke();
    }
  }, 50);
}
