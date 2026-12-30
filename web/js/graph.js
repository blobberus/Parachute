// A small graphing calculator for ```graph blocks: curves, points and regions with sliders. rich.js loads it when a reply has one.
// The page may not run made-up code (see CSP in server/app.py), so formulas are parsed here into plain functions.
import { h, put, ib, icon, touch } from './util.js';
import { T, onTheme } from './theme.js';

// ---- formulas ----------------------------------------------------------------
const F = Object.fromEntries('sin cos tan asin acos atan sinh cosh tanh exp sqrt cbrt abs floor ceil round sign min max hypot atan2 log2'.split(' ').map(n => [n, Math[n]]));
Object.assign(F, { ln: Math.log, log: Math.log10, arcsin: Math.asin, arccos: Math.acos, arctan: Math.atan, sec: x => 1 / Math.cos(x), csc: x => 1 / Math.sin(x), cot: x => 1 / Math.tan(x), mod: (a, b) => a - b * Math.floor(a / b), if: (c, a, b = NaN) => c ? a : b });
const C = { pi: Math.PI, tau: 2 * Math.PI, e: Math.E }, AXES = ['x', 'y', 't', 'theta'];
const REL = { '<': (a, b) => a < b, '>': (a, b) => a > b, '<=': (a, b) => a <= b, '>=': (a, b) => a >= b, '==': (a, b) => a === b };
const plain = s => s.replace(/[−–]/g, '-').replace(/[×·]|\*(?=\*)\*?/g, m => m[0] === '*' ? '^' : '*').replace(/÷/g, '/').replace(/π/g, ' pi ').replace(/θ/g, ' theta ').replace(/≤/g, '<=').replace(/≥/g, '>=').replace(/²/g, '^2').replace(/³/g, '^3').replace(/√/g, ' sqrt ');
const fact = n => { if (n < 0 || n > 170 || n % 1) return NaN; let r = 1; for (let i = 2; i <= n; i++) r *= i; return r; };

/** Text to a function of the values `v`. `known` holds the names the block defines, `fns` its functions, `uses` collects what is read. */
function compile(text, known, fns, uses = new Set()) {
  const tk = plain(text).match(/\d+(?:\.(?!\.)\d*)?(?:e[+-]?\d+)?|\.\d+(?:e[+-]?\d+)?|[a-z]\w*|<=|>=|==|\S/gi) || []; let i = 0, bars = 0;
  const is = s => tk[i] === s && ++i, need = s => { if (!is(s)) throw new Error(tk[i] ? `Expected ${s} before "${tk[i]}"` : `Missing ${s} at the end`); };
  const word = s => s && /^[a-z]/i.test(s), starts = s => s && /^[\d.a-z(]/i.test(s);
  const expr = () => {
    let a = sum(); while (REL[tk[i]]) { const r = REL[tk[i++]], l = a, b = sum(); a = v => +r(l(v), b(v)); }
    if (is('?')) { const c = a, y = expr(); need(':'); const n = expr(); return v => c(v) ? y(v) : n(v); } return a;
  };
  const sum = () => { let a = term(); for (;;) { const l = a; if (is('+')) { const b = term(); a = v => l(v) + b(v); } else if (is('-')) { const b = term(); a = v => l(v) - b(v); } else return a; } };
  const term = () => { let a = unary(); for (;;) { const l = a; if (is('*')) { const b = unary(); a = v => l(v) * b(v); } else if (is('/')) { const b = unary(); a = v => l(v) / b(v); } else if (starts(tk[i]) || tk[i] === '|' && !bars) { const b = power(); a = v => l(v) * b(v); } else return a; } };
  const unary = () => { if (is('-')) { const a = unary(); return v => -a(v); } is('+'); return power(); };
  // A negative number to 1/3 has a real cube root, which ** does not give.
  const pow = (a, b) => { const r = a ** b; if (r === r || a >= 0) return r; const n = Math.round(1 / b); return n % 2 && Math.abs(1 / b - n) < 1e-9 ? -((-a) ** b) : r; };
  const power = () => { let a = atom(); while (is('!')) { const l = a; a = v => fact(l(v)); } if (is('^')) { const l = a, b = unary(); a = v => pow(l(v), b(v)); } return a; };
  const args = () => { need('('); const a = [expr()]; while (is(',')) a.push(expr()); need(')'); return a; };
  const atom = () => {
    const s = tk[i++]; if (s == null) throw new Error('The formula stops too early');
    if (/^[\d.]/.test(s) && s !== '.') { const n = +s; return () => n; }
    if (s === '(') { const a = expr(); need(')'); return a; }
    if (s === '|') { bars++; const a = expr(); bars--; need('|'); return v => Math.abs(a(v)); }
    if (!word(s)) throw new Error(`Unexpected "${s}"`);
    const own = fns[s], fn = own || Object.hasOwn(F, s) && F[s];
    if (fn && !(own && tk[i] !== '(')) {
      let p; if (!own && is('^')) p = atom();                                    // sin^2(x)
      const a = tk[i] === '(' ? args() : [power()];
      if (own && a.length !== own.params.length) throw new Error(`${s} takes ${own.params.length} value${own.params.length > 1 ? 's' : ''}`);
      const [a0, a1] = a, f = own ? v => own.call(v, a.map(g => g(v))) : a.length === 1 ? v => fn(a0(v)) : a.length === 2 ? v => fn(a0(v), a1(v)) : v => fn(...a.map(g => g(v)));
      if (own) own.uses.forEach(u => own.params.includes(u) || uses.add(u));
      return p ? v => f(v) ** p(v) : f;
    }
    if (known.has(s) || AXES.includes(s)) { uses.add(s); return v => { const r = v[s]; return typeof r === 'function' ? r(v) : r; }; }
    if (Object.hasOwn(C, s)) { const n = C[s]; return () => n; }
    if (s.length > 1 && [...s].every(c => known.has(c) || AXES.includes(c) || c === 'e' || /\d/.test(c)) && /^[a-z]+$/i.test(s)) { tk.splice(i, 0, ...[...s].slice(1)); i--; tk[i] = s[0]; return atom(); }      // "ax" is a times x
    throw new Error(`"${s}" is not defined`);
  };
  const f = expr(); if (i < tk.length) throw new Error(`Unexpected "${tk[i]}"`); f.uses = uses; return f;
}
/** Splits at commas outside brackets. */
function parts(s) { const out = ['']; let d = 0; for (const c of s) { if ('([{'.includes(c)) d++; if (')]}'.includes(c)) d--; if (c === ',' && !d) out.push(''); else out[out.length - 1] += c; } return out.map(x => x.trim()); }
const pair = s => { s = s.trim(); if (s[0] !== '(' || !s.endsWith(')')) return null; let d = 0; for (let i = 0; i < s.length; i++) { d += (s[i] === '(') - (s[i] === ')'); if (!d && i < s.length - 1) return null; } const p = parts(s.slice(1, -1)); return p.length === 2 ? p : null; };

/** Reads a block, one thing a line. Returns what to draw, the sliders and the window. */
export function read(src) {
  const g = { items: [], sliders: [], values: [], x: null, y: null, title: '', labels: {}, v: {} }, known = new Set(), fns = Object.create(null), rows = [];
  for (const [n, raw] of src.split('\n').entries()) {
    let s = raw.replace(/(^|\s)(#|\/\/).*$/, '').trim(), label = '', range = null, m; if (!s) continue;
    if (m = s.match(/^title\s*:\s*(.+)$/i)) { g.title = m[1].replace(/^"|"$/g, ''); continue; }
    if (m = s.match(/\s*"([^"]*)"$/)) { label = m[1]; s = s.slice(0, m.index); }
    if (m = s.match(/^(.*[^\s:])\s*\[([^\]]*)\]$/)) { s = m[1]; range = parts(m[2].replace(/\.\.+/g, ',')); }
    const r = { n: n + 1, s, label, range }; rows.push(r);
    if (m = s.match(/^([a-z]\w*)\s*\(\s*([a-z]\w*(?:\s*,\s*[a-z]\w*)*)\s*\)\s*=(?!=)\s*(.+)$/i)) { if (Object.hasOwn(F, m[1])) continue; r.fn = m[1]; r.params = m[2].split(/\s*,\s*/); r.body = m[3]; fns[r.fn] = { params: r.params, uses: new Set() }; }
    else if (m = s.match(/^([a-z]\w*)\s*=(?!=)\s*(.+)$/i)) { r.name = m[1]; r.body = m[2]; if (!AXES.includes(r.name) && !(r.name === 'r' && /theta|θ/.test(r.body))) known.add(r.name); }
  }
  const make = (t, u) => compile(t, known, fns, u), constant = t => { const f = make(t); if (f.uses.size) throw new Error(`"${t}" must be a number`); return f({}); };
  const span = r => { const a = r.map(constant); if (a.length < 2 || !(a[0] < a[1])) throw new Error('A range is [smallest, largest]'); return a; };
  const work = (r, f) => { try { f(); } catch (e) { throw new Error(`Line ${r.n}: ${e.message}`); } };
  for (const r of rows) if (r.fn) work(r, () => {           // functions first, so any line can use them
    const own = fns[r.fn], uses = new Set(); let depth = 0;
    r.params.forEach(p => known.has(p) || AXES.includes(p) || (known.add(p), r.extra = [...r.extra || [], p])); const f = make(r.body, uses); r.extra?.forEach(p => known.delete(p));
    own.uses = uses; own.call = (v, a) => { if (++depth > 60) { depth = 0; throw new Error(`${r.fn} calls itself without end`); } const old = r.params.map(p => v[p]); r.params.forEach((p, i) => { v[p] = a[i]; }); const y = f(v); r.params.forEach((p, i) => { v[p] = old[i]; }); depth--; return y; };
  });
  for (const r of rows) work(r, () => {
    const { s, label, range, name, body } = r, add = o => g.items.push({ text: label || s, label, range: range && span(range), ...o }); let m;
    if (m = s.match(/^([xy])\s*:\s*(.*)$/i)) { const k = m[1].toLowerCase(), v = m[2].trim(), b = range || (v ? parts(v.replace(/^\[|\]$/g, '').replace(/\.\.+/g, ',')) : null); if (b) g[k] = span(b).slice(0, 2); if (label) g.labels[k] = label; return; }
    if (m = s.match(/^(points?|line)\s*:\s*(.+)$/i)) {
      const list = m[2].replace(/^\[|\]$/g, '').match(/\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)/g)?.map(pair); if (!list || list.includes(null)) throw new Error('Points look like (1, 2) (3, 4)');
      return add({ kind: m[1][0] === 'l' ? 'line' : 'points', text: label || m[1], at: list.map(p => p.map(c => make(c))) });
    }
    if (r.fn) { const f = r.params.length === 1 && r.params[0] === 'x' && make(r.body); if (f) add({ kind: 'curve', f }); return; }
    if (name && !known.has(name)) { const f = make(body); if (!(f.uses.has('y') && name === 'y') && !(f.uses.has('x') && name === 'x')) return add(name === 'y' ? { kind: 'curve', f } : name === 'x' ? { kind: 'side', f } : name === 'r' ? { kind: 'polar', f } : { kind: 'curve', f }); }
    else if (name) {
      const f = make(body), n = f.uses.size ? NaN : f({});
      if (!f.uses.size && (range || /^-?[\d.]+$/.test(body))) {
        const big = Math.max(10, 2 * Math.abs(n)), [lo, hi, st] = range ? span(range) : [-big, big];
        g.sliders.push({ name, lo, hi, step: st > 0 ? st : 10 ** Math.floor(Math.log10((hi - lo) / 100)), at: n }); g.v[name] = n; return;
      }
      let busy = false; g.v[name] = v => { if (busy) { throw new Error(`${name} is defined by itself`); } busy = true; try { return f(v); } finally { busy = false; } };
      return f.uses.has('x') ? add({ kind: 'curve', f }) : g.values.push({ name, text: s, f });
    }
    const p = pair(s); if (p) { const u = new Set(), at = p.map(c => make(c, u)); return add(u.has('t') ? { kind: 'path', at } : { kind: 'points', at: [at], text: label || s }); }
    if (m = plain(s).match(/^(.+?)(<=|>=|<|>|=)(.+)$/) && !/\?/.test(s) && plain(s).match(/^([^<>=]+)(<=|>=|<|>|=)([^<>=]+)$/)) { const a = make(m[1]), b = make(m[3]), k = m[2]; return add({ kind: 'area', f: v => a(v) - b(v), fill: k === '=' ? 0 : k[0] === '<' ? -1 : 1, dash: k === '<' || k === '>' }); }
    const f = make(s); if (!f.uses.has('x')) throw new Error(`"${s}" is not something to draw`); add({ kind: 'curve', f });
  });
  if (!g.items.length) throw new Error('Nothing to draw. A line such as y = sin(x) makes a curve.');
  return g;
}

// ---- drawing -------------------------------------------------------------------
// One order of colours that people who see colours differently can tell apart, on light and on dark.
const INK = { dark: ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263'], light: ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'] };
const nice = r => { const p = 10 ** Math.floor(Math.log10(r)), m = r / p; return p * (m < 1.5 ? 1 : m < 3.5 ? 2 : m < 7.5 ? 5 : 10); };
const say = n => !Number.isFinite(n) ? 'undefined' : n && (Math.abs(n) >= 1e6 || Math.abs(n) < 1e-3) ? n.toExponential(2).replace('e+', 'e') : String(+n.toPrecision(5));
const all = new Set(); onTheme(() => { for (const r of all) { const e = r.deref(); if (e) e.redraw(); else all.delete(r); } });

/** An element that draws `src` and lets it be moved, zoomed, traced and changed. */
export function graph(src) {
  const cv = h('canvas', { tabIndex: 0, role: 'img' }), c = cv.getContext('2d'), stage = h('div.gstage', cv), info = h('div.gread'), keys = h('div.gkeys'), knobs = h('div.gknobs'), title = h('b.grow');
  const area = h('textarea', { value: src, rows: Math.min(12, src.split('\n').length + 1), spellcheck: false, autocapitalize: 'off', 'aria-label': 'Formulas' }), err = h('p.err', { hidden: true }), editor = h('div.gedit', { hidden: true }, area);
  const sizeB = ib('screen', 'Fill the window', () => big()), box = h('figure.graph', h('div.row', title, ib('edit', 'Change the formulas', () => { editor.hidden = !editor.hidden; if (!editor.hidden) area.focus(); }), ib('reload', 'Reset', () => { stop(); load(area.value); }), sizeB), stage, info, keys, knobs, editor, err);
  let g = null, X, Y, W = 0, H = 0, hover = null, queued = 0, playing = null, full = null; const off = new Set();
  const px = x => (x - X[0]) / (X[1] - X[0]) * W, py = y => H - (y - Y[0]) / (Y[1] - Y[0]) * H, ux = p => X[0] + p / W * (X[1] - X[0]), uy = p => Y[0] + (H - p) / H * (Y[1] - Y[0]);
  const ink = i => INK[T.dark ? 'dark' : 'light'][i % 8];
  const val = (f, k, x) => { g.v[k] = x; return f(g.v); };

  /** The first view: what the block says, else what holds the curves without letting an asymptote flatten them. */
  function fit() {
    const xs = [], ys = [], round = g.items.some(i => ['area', 'path', 'polar'].includes(i.kind));
    for (const i of g.items) {
      if (i.kind === 'points' || i.kind === 'line') for (const [a, b] of i.at) { xs.push(a(g.v)); ys.push(b(g.v)); }
      if (i.kind === 'path' || i.kind === 'polar') sweep(i, 200, (x, y) => { xs.push(x); ys.push(y); });
      if (i.kind === 'curve' && i.range) xs.push(...i.range);
    }
    const wide = (a, k) => { a = a.filter(Number.isFinite); if (!a.length) return null; const lo = Math.min(...a), hi = Math.max(...a), p = (hi - lo) * k || 1; return [lo - p, hi + p]; };
    X = g.x ? [...g.x] : wide(xs, .1) || [-10, 10];
    if (g.y) Y = [...g.y]; else {
      for (const i of g.items) if (i.kind === 'curve') { const s = []; for (let n = 0; n <= 300; n++) { const x = X[0] + (X[1] - X[0]) * n / 300, y = !i.range || x >= i.range[0] && x <= i.range[1] ? val(i.f, 'x', x) : NaN; if (Number.isFinite(y)) s.push(y); } s.sort((a, b) => a - b); const q = p => s[Math.round(p * (s.length - 1))]; if (s.length) { const wild = s.at(-1) - s[0] > 8 * (q(.9) - q(.1)); ys.push(wild ? q(.1) : s[0], wild ? q(.9) : s.at(-1)); } }
      Y = wide(ys, .12) || [-10, 10];
    }
    if (round && !(g.x && g.y) && W) {                    // a circle must look round
      const u = Math.max((X[1] - X[0]) / W, (Y[1] - Y[0]) / H), grow = (r, n) => { const m = (r[0] + r[1]) / 2; return [m - n / 2, m + n / 2]; };
      if (!g.x || (Y[1] - Y[0]) / H > (X[1] - X[0]) / W) X = grow(X, u * W); Y = grow(Y, (X[1] - X[0]) / W * H);
    }
  }
  function sweep(i, n, f) { const [a, b] = i.range || [0, 2 * Math.PI], k = i.kind === 'polar' ? 'theta' : 't'; for (let j = 0; j <= n; j++) { const t = a + (b - a) * j / n; if (k === 't') { g.v.t = t; f(i.at[0](g.v), i.at[1](g.v)); } else { const r = val(i.f, k, t); f(r * Math.cos(t), r * Math.sin(t)); } } }
  const far = p => Math.max(-1e4, Math.min(1e4, p));
  function curve(i) {
    const side = i.kind === 'side', k = side ? 'y' : 'x', n = Math.ceil(side ? H : W), at = side ? uy : ux, out = side ? px : py, size = side ? W : H; let on = false, last = 0, lastU = 0; c.beginPath();
    const dot = (p, q) => { const a = side ? [far(q), p] : [p, far(q)]; if (on) c.lineTo(...a); else c.moveTo(...a); on = true; };
    let [lo, hi] = i.range || [-Infinity, Infinity];
    for (let p = 0; p <= n; p++) {
      const u = at(p); if (u < lo || u > hi) { on = false; continue; } const y = val(i.f, k, u); if (!Number.isFinite(y)) { on = false; continue; }
      const q = out(y); if (on && Math.abs(q - last) > size) { const m = val(i.f, k, (u + lastU) / 2), a = out(m); if (!(a >= Math.min(q, last) && a <= Math.max(q, last))) on = false; }      // tan jumps, it has no line there
      dot(p, q); last = q; lastU = u;
    }
    c.stroke();
  }
  /** Where f changes sign, found on a grid: any equation in x and y, and the edge of a region. */
  function area2(i, color) {
    const s = touch.matches ? 5 : 4, nx = Math.ceil(W / s), ny = Math.ceil(H / s), v = new Float64Array((nx + 1) * (ny + 1));
    for (let b = 0; b <= ny; b++) { g.v.y = uy(b * s); for (let a = 0; a <= nx; a++) { g.v.x = ux(a * s); v[b * (nx + 1) + a] = i.f(g.v); } }
    if (i.fill) { c.fillStyle = color; c.globalAlpha = .18; for (let b = 0; b < ny; b++) { let from = -1; for (let a = 0; a <= nx; a++) { const w = b * (nx + 1) + a, on = a < nx && (v[w] + v[w + 1] + v[w + nx + 1] + v[w + nx + 2]) * i.fill > 0; if (on && from < 0) from = a; if (!on && from >= 0) { c.fillRect(from * s, b * s, (a - from) * s, s); from = -1; } } } c.globalAlpha = 1; }
    c.beginPath();
    for (let b = 0; b < ny; b++) for (let a = 0; a < nx; a++) {
      const w = b * (nx + 1) + a, q = [v[w], v[w + 1], v[w + nx + 2], v[w + nx + 1]]; if (!q.every(Number.isFinite)) continue; const hit = [];
      for (let e = 0; e < 4; e++) { const p = q[e], r = q[(e + 1) % 4]; if (p > 0 === r > 0) continue; const k = p / (p - r), [x0, y0] = [[0, 0], [1, 0], [1, 1], [0, 1]][e], [x1, y1] = [[1, 0], [1, 1], [0, 1], [0, 0]][e]; hit.push([(a + x0 + (x1 - x0) * k) * s, (b + y0 + (y1 - y0) * k) * s]); }
      const jump = Math.max(...q.map(Math.abs)) > 1e3 * Math.max(1e-9, Math.abs(q[0] + q[1] + q[2] + q[3])) && Math.max(...q) - Math.min(...q) > 1e6; if (jump) continue;
      for (let e = 0; e + 1 < hit.length; e += 2) { const p = hit[e], r = hit[e + 1]; if (i.dash && (Math.abs(p[0] - r[0]) > Math.abs(p[1] - r[1]) ? a : b) & 2) continue; c.moveTo(...hit[e]); c.lineTo(...hit[e + 1]); }
    }
    c.stroke();
  }
  function axes() {
    const { fg, bg, muted, rule, control } = T.v, tx = nice((X[1] - X[0]) / (W / 80)), ty = nice((Y[1] - Y[0]) / (H / 50)); c.font = `11px ${getComputedStyle(cv).fontFamily}`; c.lineWidth = 1;
    const lines = (r, s, f) => { for (let n = Math.ceil(r[0] / s); n * s <= r[1]; n++) f(n * s); }, half = p => Math.round(p) + .5;
    c.strokeStyle = rule; c.beginPath(); lines(X, tx, x => { c.moveTo(half(px(x)), 0); c.lineTo(half(px(x)), H); }); lines(Y, ty, y => { c.moveTo(0, half(py(y))); c.lineTo(W, half(py(y))); }); c.stroke();
    c.strokeStyle = control; c.beginPath(); if (X[0] < 0 && X[1] > 0) { c.moveTo(half(px(0)), 0); c.lineTo(half(px(0)), H); } if (Y[0] < 0 && Y[1] > 0) { c.moveTo(0, half(py(0))); c.lineTo(W, half(py(0))); } c.stroke();
    const word = (s, x, y) => { c.lineWidth = 3; c.strokeStyle = bg; c.strokeText(s, x, y); c.fillStyle = muted; c.fillText(s, x, y); };
    return () => {                                        // the numbers go over the curves
      const ay = Math.max(2, Math.min(H - 16, py(0) + 4)), ax = Math.max(4, Math.min(W - 40, px(0) + 5)); c.textBaseline = 'top'; c.textAlign = 'center';
      lines(X, tx, x => { const p = px(x); if (p > 14 && p < W - 14 && Math.abs(x) > tx / 2) word(say(x), p, ay); }); c.textAlign = 'left'; c.textBaseline = 'middle'; lines(Y, ty, y => { const p = py(y); if (p > 10 && p < H - 10 && Math.abs(y) > ty / 2) word(say(y), ax, p); });
      c.fillStyle = fg; if (g.labels.x) { c.textAlign = 'right'; c.textBaseline = 'bottom'; c.fillText(g.labels.x, W - 6, ay > H - 30 ? ay - 4 : H - 4); } if (g.labels.y) { c.textAlign = 'left'; c.textBaseline = 'top'; c.fillText(g.labels.y, Math.min(ax + 40, W / 2), 5); }
    };
  }
  function draw() {
    queued = 0; if (!g || !W || !T.v) return; const dpr = Math.min(3, devicePixelRatio || 1);
    if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); } c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, W, H);
    try {
      const numbers = axes(), spots = []; c.lineJoin = c.lineCap = 'round';
      g.items.forEach((i, n) => {
        keys.children[n]?.style.setProperty('--c', ink(n)); if (off.has(n)) return; const color = c.strokeStyle = ink(n); c.lineWidth = 2;
        if (i.kind === 'curve' || i.kind === 'side') curve(i); else if (i.kind === 'area') area2(i, color);
        else if (i.kind === 'path' || i.kind === 'polar') { let on = false; c.beginPath(); sweep(i, 720, (x, y) => { if (!Number.isFinite(x + y)) { on = false; return; } c[on ? 'lineTo' : 'moveTo'](far(px(x)), far(py(y))); on = true; }); c.stroke(); }
        else { const p = i.at.map(([a, b]) => [a(g.v), b(g.v)]); if (i.kind === 'line') { c.beginPath(); p.forEach(([x, y], j) => c[j ? 'lineTo' : 'moveTo'](far(px(x)), far(py(y)))); c.stroke(); } if (i.kind === 'points' || p.length < 40) p.forEach(([x, y]) => spots.push([x, y, color, i.kind === 'points' && p.length === 1 && i.label, i.kind === 'line' ? 3 : 4.5])); }
      });
      for (const [x, y, color, , r] of spots) { c.beginPath(); c.arc(px(x), py(y), r, 0, 7); c.lineWidth = 2; c.strokeStyle = T.v.bg; c.stroke(); c.fillStyle = color; c.fill(); }
      numbers(); for (const [x, y, , label] of spots) if (label) { const left = px(x) > W - 90; c.textAlign = left ? 'right' : 'left'; c.textBaseline = 'bottom'; c.lineWidth = 3; c.strokeStyle = T.v.bg; c.strokeText(label, px(x) + (left ? -8 : 8), py(y) - 5); c.fillStyle = T.v.fg; c.fillText(label, px(x) + (left ? -8 : 8), py(y) - 5); }
      trace(spots); g.values.forEach(d => { d.out.textContent = `${d.text} = ${say(d.f(g.v))}`; }); err.hidden = true;
    } catch (e) { fail(e); }
  }
  /** The value of every curve under the pointer, or the point it is on. */
  function trace(spots) {
    if (!hover) { info.textContent = touch.matches ? 'Tap for values, drag or pinch to move.' : 'Point for values. Drag to move, click then scroll to zoom.'; info.classList.add('muted'); return; }
    info.classList.remove('muted'); const near = spots.map(s => [Math.hypot(px(s[0]) - hover[0], py(s[1]) - hover[1]), s]).sort((a, b) => a[0] - b[0])[0], out = [];
    if (near && near[0] < 16) { const s = near[1]; put(info, h('span', { style: { '--c': s[2] } }, h('i'), `${s[3] ? s[3] + ' ' : ''}(${say(s[0])}, ${say(s[1])})`)); return; }
    const x = ux(hover[0]), d = 10 ** (Math.floor(Math.log10((X[1] - X[0]) / W)) - 1), sx = Math.round(x / d) * d; out.push(h('span', 'x = ' + say(sx)));
    g.items.forEach((i, n) => { if (i.kind !== 'curve' || off.has(n) || i.range && (x < i.range[0] || x > i.range[1])) return; const y = val(i.f, 'x', x); out.push(h('span', { style: { '--c': ink(n) } }, h('i'), say(y))); if (Number.isFinite(y)) { c.beginPath(); c.arc(px(x), py(y), 4, 0, 7); c.fillStyle = ink(n); c.lineWidth = 2; c.strokeStyle = T.v.bg; c.stroke(); c.fill(); } });
    c.strokeStyle = T.v.muted; c.globalAlpha = .5; c.lineWidth = 1; c.beginPath(); c.moveTo(hover[0], 0); c.lineTo(hover[0], H); c.stroke(); c.globalAlpha = 1; if (out.length < 2) out.push(h('span', 'y = ' + say(uy(hover[1])))); put(info, out);
  }
  const redraw = box.redraw = () => { queued ||= requestAnimationFrame(draw); };
  const fail = e => { err.hidden = false; err.textContent = e.message; };

  // ---- sliders
  const stop = () => { if (playing) { cancelAnimationFrame(playing.id); playing.b.textContent = '▶'; playing.b.setAttribute('aria-label', 'Play ' + playing.s.name); playing = null; } };
  function knob(s) {
    const digits = Math.max(0, Math.min(8, Math.ceil(-Math.log10(s.step) - 1e-9))), out = h('output'), tell = () => { out.textContent = (+g.v[s.name]).toFixed(digits); };
    const r = h('input', { type: 'range', min: s.lo, max: s.hi, step: s.step, 'aria-label': s.name, oninput: () => { stop(); g.v[s.name] = +r.value; tell(); redraw(); } }); r.value = s.at; tell();
    const play = b => { const was = playing?.s; stop(); if (was === s) return; let dir = 1, last = 0, at = g.v[s.name]; playing = { s, b, id: 0 }; b.textContent = '❚❚'; b.setAttribute('aria-label', 'Stop ' + s.name);
      const go = t => { if (!playing || !box.isConnected) return stop(); playing.id = requestAnimationFrame(go); if (!box.offsetWidth) { last = 0; return; } if (last) { at += dir * (s.hi - s.lo) * Math.min(100, t - last) / 5000; if (at >= s.hi) { at = s.hi; dir = -1; } if (at <= s.lo) { at = s.lo; dir = 1; } g.v[s.name] = Math.max(s.lo, Math.min(s.hi, s.lo + Math.round((at - s.lo) / s.step) * s.step)); r.value = g.v[s.name]; tell(); redraw(); } last = t; }; playing.id = requestAnimationFrame(go); };
    return h('div.knob', h('b', s.name), r, out, h('button.ib', { 'aria-label': 'Play ' + s.name, onclick: e => play(e.currentTarget) }, '▶'));
  }
  function load(text) {
    let n; try { n = read(text); } catch (e) { fail(e); if (!g) { editor.hidden = false; box.classList.add('empty'); } return; }
    g = n; box.classList.remove('empty'); off.clear(); hover = null; err.hidden = true; title.textContent = g.title; cv.setAttribute('aria-label', `Graph${g.title ? ` of ${g.title}` : ''}: ${g.items.map(i => i.text).join('; ')}`);
    put(keys, g.items.map((i, k) => h('button', { 'aria-pressed': 'true', title: 'Show or hide', onclick: e => { if (off.has(k)) off.delete(k); else off.add(k); e.currentTarget.setAttribute('aria-pressed', String(!off.has(k))); redraw(); } }, h('i'), i.text)), g.values.map(d => d.out = h('span.muted')));
    put(knobs, g.sliders.map(knob)); try { fit(); } catch (e) { fail(e); X ||= [-10, 10]; Y ||= [-10, 10]; } redraw();
  }
  let wait; area.oninput = () => { clearTimeout(wait); wait = setTimeout(() => { stop(); load(area.value); }, 300); };

  // ---- moving and zooming. On a page one finger up or down still scrolls the page: touch-action in app.css.
  const at = new Map(); let was = null, moved = false, active = false;
  const spot = e => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }, mid = () => { const p = [...at.values()], n = p.length; return { x: p.reduce((s, q) => s + q[0], 0) / n, y: p.reduce((s, q) => s + q[1], 0) / n, d: n > 1 ? Math.hypot(p[0][0] - p[1][0], p[0][1] - p[1][1]) : 0 }; };
  const pan = (dx, dy) => { const a = dx / W * (X[1] - X[0]), b = dy / H * (Y[1] - Y[0]); X = X.map(v => v - a); Y = Y.map(v => v + b); };
  const zoom = (k, x, y) => { const a = ux(x), b = uy(y), n = (X[1] - X[0]) * k; if (n < 1e-9 || n > 1e12) return; X = X.map(v => a + (v - a) * k); Y = Y.map(v => b + (v - b) * k); redraw(); };
  cv.onpointerdown = e => { if (!g) return; cv.setPointerCapture(e.pointerId); if (!at.size) moved = false; at.set(e.pointerId, spot(e)); was = mid(); active = true; };
  cv.onpointermove = e => {
    if (!g) return; if (!at.has(e.pointerId)) { if (e.pointerType === 'mouse') { hover = spot(e); redraw(); } return; } at.set(e.pointerId, spot(e)); const m = mid();
    if (!moved && at.size < 2 && Math.hypot(m.x - was.x, m.y - was.y) < 5) return; moved = true; hover = null; pan(m.x - was.x, m.y - was.y); if (was.d && m.d) zoom(was.d / m.d, m.x, m.y); was = m; redraw();
  };
  cv.onpointerup = e => { at.delete(e.pointerId); if (at.size) { was = mid(); return; } if (!moved) { hover = spot(e); redraw(); } }; cv.onpointercancel = e => { at.delete(e.pointerId); if (at.size) was = mid(); };
  cv.onpointerleave = e => { if (e.pointerType === 'mouse' && !at.size) { hover = null; active = false; redraw(); } };
  cv.addEventListener('wheel', e => { if (!g || !(active || full || e.ctrlKey)) return; e.preventDefault(); zoom(Math.exp(Math.max(-60, Math.min(60, e.deltaY)) / 300), ...spot(e)); }, { passive: false });
  cv.onkeydown = e => { const m = { ArrowLeft: [30, 0], ArrowRight: [-30, 0], ArrowUp: [0, 30], ArrowDown: [0, -30] }[e.key]; if (!g || e.ctrlKey || e.altKey) return; if (m) pan(...m); else if (e.key === '+' || e.key === '=') zoom(.8, W / 2, H / 2); else if (e.key === '-') zoom(1.25, W / 2, H / 2); else return; e.preventDefault(); redraw(); };
  function big() {                                        // the same graph, moved into a window-filling dialog and back
    if (full) return full.close(); const hole = h('div', { style: { height: box.offsetHeight + 'px' } }); box.replaceWith(hole); full = h('dialog.gfull', box); const name = (i, l) => { sizeB.replaceChildren(icon(i)); sizeB.title = l; sizeB.setAttribute('aria-label', l); }; name('x', 'Close');
    full.onclose = () => { hole.replaceWith(box); name('screen', 'Fill the window'); full.remove(); full = null; }; document.body.append(full); full.showModal();
  }
  new ResizeObserver(() => { const w = stage.clientWidth, t = stage.clientHeight; if (!w || !t || w === W && t === H) return; const first = !W; W = w; H = t; if (g && first) try { fit(); } catch (e) { fail(e); } draw(); }).observe(stage);
  all.add(new WeakRef(box)); load(src); return box;
}
