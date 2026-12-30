// Finds LaTeX in text and draws it with KaTeX. Formulas are taken out before Markdown reads the text and put back after it, so that
// a table, bold, a list or an indent cannot break one. md() in util.js calls lift() and land().
import { h, toast } from './util.js';

// ---- finding -------------------------------------------------------------------
const A = '\uE000', B = '\uE001', MARK = /\uE000(\d+)\uE001/g, REACH = 8000;          // private characters stand in for a formula
const ENV = 'equation|align|alignat|gather|multline|eqnarray|aligned|gathered|alignedat|split|cases|rcases|array|[pbvBV]?matrix|smallmatrix|CD';
const NEXT = /`+|~{3,}|\$|\\|https?:\/\/[^\s<>)]*|<\/?[a-z][^<>\n]*>|\]\([^()\s]*\)/gi;       // where a formula can start, and what to step over
const TEXY = /\\[a-z]+|\\[{},;:!|]|[\^_]/i, GAP = /\n[ \t>]*\n/;
const BARE = /^[ \t]*(?=[^\n]*\\(?:[dt]?frac|sqrt|sum|int|prod|lim|begin|mathbb|binom)(?![a-z]))[^\n`$]+$/i;
/** Whether what stands between two single dollars is a formula rather than money, a variable of a shell, or code. */
function dollars(t, next) {
  if (!t.trim() || GAP.test(t)) return false;
  const cmd = /\\[a-z]{2}|\\[A-Z{}$%&,;]/.test(t), sure = cmd || /[\^_]/.test(t), l = /^\s/.test(t), r = /\s$/.test(t), op = /(?<![\^_])[=/:;,-]$/.test(t);
  if (/\d/.test(next) && !cmd || /\($/.test(t)) return false;                          // $5-$10, $('.a').b($(
  if (l !== r && !cmd || l && r && !sure && !/[=<>+]/.test(t) && t.trim().length > 3) return false;      // "$5 and $10"
  if (/[a-z]/i.test(next) && (op || !sure && !/[=+()]/.test(t) && t.length > 2)) return false;           // $n$th is one, $HOME/$USER is not
  return sure || !/[a-z]{3,}\s+[a-z]{2,}/i.test(t) && !/^\d[^=+<>]*\s[a-z]{2,}/i.test(t);
}
/** Takes the formulas out of `s`. `loose` is for Claude's words: \[x\] in a file may be an escaped bracket. `live` is a text still being written. */
export function lift(s, { loose, live } = {}) {
  s = s.replace(/[\uE000\uE001]/g, ''); if (live) s = s.replace(/\\$/, ''); if (!/[$\\]/.test(s)) return { text: s, list: [] };
  const list = []; let out = '', i = 0, m;
  const row = () => s.slice(s.lastIndexOf('\n', i - 1) + 1, i);
  const take = (raw, tex, block, open) => {
    if (/^[ \t]*>/.test(row())) tex = tex.replace(/\n[ \t]*>[ \t]?/g, '\n');           // the marks of a quote are not part of it
    list.push({ raw, tex: tex.trim(), block, open }); out += A + (list.length - 1) + B; i += raw.length; return true;
  };
  const slash = w => {
    let m = w.match(/^\\{1,2}\[([^]+?)\\{1,2}\]/);
    if (m) { const two = w[1] === '\\', t = two ? m[1].replace(/\\\\(?=[a-z{}])/gi, '\\') : m[1]; if (t.trim() && (TEXY.test(t) || loose && !two && w[m[0].length] !== '(' && !GAP.test(t) && !/^\s*\d+\s*$/.test(t))) return take(m[0], t, true); }
    m = w.match(/^\\{1,2}\(([^]+?)\\{1,2}\)/);
    if (m && !GAP.test(m[1])) { const two = w[1] === '\\', t = two ? m[1].replace(/\\\\(?=[a-z{}])/gi, '\\') : m[1]; if (TEXY.test(t) || loose && !two) return take(m[0], t, false); }
    m = w.match(new RegExp(`^\\\\begin\\{(${ENV})(\\*?)\\}[^]*?\\\\end\\{\\1\\2\\}`)); if (m) return take(m[0], m[0], true);
    if (live && loose && (m = w.match(new RegExp(`^(?:\\\\\\[|\\\\begin\\{(?:${ENV})\\*?\\})[^]*$`))) && !GAP.test(w)) return take(s.slice(i), m[0].replace(/^\\\[/, ''), true, true);
  };
  const dollar = w => {
    let m = w.match(/^\$\$((?:\\[^]|(?!\$\$)[^])+?)\$\$/); if (m && m[1].trim() && (!GAP.test(m[1]) || TEXY.test(m[1]))) return take(m[0], m[1], true);
    if (w[1] === '$') return live && !m && !GAP.test(w) && /^[\s>]*$/.test(row()) && take(s.slice(i), s.slice(i + 2), true, true);
    if (m = w.match(/^\$`([^`\n]+)`\$/)) return take(m[0], m[1], false);
    m = w.match(/^\$((?:\\[^]|[^\\$])+)\$/); if (m && dollars(m[1], w[m[0].length] || '')) return take(m[0], m[1], false);
  };
  while (NEXT.lastIndex = i, m = NEXT.exec(s)) {
    const c = m[0]; out += s.slice(i, m.index); i = m.index; let step = c.length;
    if (c[0] === '`' || c[0] === '~') {                                                 // code is left alone
      const n = c.length, eol = s.indexOf('\n', i), line = s.slice(i + n, eol < 0 ? s.length : eol);
      if (n > 2 && /^[ \t>]*(?:(?:[-*+]|\d+[.)])[ \t]+)*$/.test(row()) && (c[0] === '~' || !line.includes('`'))) { const e = new RegExp(`\\n[ \\t>]*${c[0]}{${n},}[ \\t]*(?=\\n|$)`, 'g'); e.lastIndex = i; const x = e.exec(s); step = (x ? e.lastIndex : s.length) - i; }
      else if (c[0] === '`') { const e = /`+/g; e.lastIndex = i + n; let x; while ((x = e.exec(s)) && x[0].length !== n); if (x && !GAP.test(s.slice(i, x.index))) step = e.lastIndex - i; }
    } else if (c === '$') { if (dollar(s.slice(i, i + REACH))) continue; if (s[i + 1] === '$') step = 2; }
    else if (c === '\\') { if (slash(s.slice(i, i + REACH))) continue; step = 2; }
    out += s.slice(i, i + step); i += step;
  }
  out += s.slice(i);
  if (loose && out.includes('\\')) out = bare(out, list);
  return { text: out, list };
}
/** A line that is nothing but LaTeX, without any marks around it. */
function bare(s, list) {
  let fence = ''; return s.split('\n').map((l, n, all) => {
    const f = l.match(/^[ \t>]*(`{3,}|~{3,})/); if (f && (!fence || f[1].startsWith(fence))) { fence = fence ? '' : f[1]; return l; }
    if (fence || l.includes(A) || !BARE.test(l) || /[a-z]:\\/i.test(l) || (all[n - 1] || '').trim() || (all[n + 1] || '').trim()) return l;
    const words = l.replace(/\\(?:text|mathrm|operatorname)\{[^}]*\}|\\[a-z]+/gi, ' '); if (/[a-z]{3,}/i.test(words)) return l;
    list.push({ raw: l, tex: l.trim(), block: true }); return A + (list.length - 1) + B;
  }).join('\n');
}

// ---- drawing -------------------------------------------------------------------
const span = f => h('span.tex', { class: (f.block ? 'block ' : '') + (f.open ? 'open' : '') }, f.tex);
const back = (s, list) => s.replace(MARK, (_, n) => list[n]?.raw ?? '');
/** The pieces of a text: words as they are, formulas as elements. */
const pieces = (s, list) => s.split(/(\uE000\d+\uE001)/).filter(Boolean).map(p => p[0] === A ? span(list[+p.slice(1, -1)]) : document.createTextNode(p));
/** Puts the formulas back into what Markdown made of the text. */
export function land(el, list) {
  if (!list.length) return;
  for (const p of el.querySelectorAll('pre')) if (p.textContent.includes(A)) {            // an indent made it look like code
    if (!p.textContent.replace(MARK, '').trim()) p.replaceWith(h('p', ...pieces(p.textContent.trim(), list))); else p.textContent = back(p.textContent, list);
  }
  for (const e of el.querySelectorAll('[alt], [title]')) for (const a of ['alt', 'title']) if (e.getAttribute(a)?.includes(A)) e.setAttribute(a, back(e.getAttribute(a), list));
  const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), found = []; while (w.nextNode()) if (w.currentNode.data.includes(A)) found.push(w.currentNode);
  for (const t of found) if (t.parentElement.closest('code')) t.data = back(t.data, list); else t.replaceWith(...pieces(t.data, list));
}
/** Words that are not Markdown, such as the user's own message, with their formulas drawn. */
export function words(el, text) { const { text: s, list } = lift(text, { loose: true }); el.replaceChildren(...pieces(s.replace(/\n?(\uE000(\d+)\uE001)\n?/g, (m, p, n) => list[n].block ? p : m), list)); draw(el); return el; }
/** Formulas in a ```latex block, or null when it is a document or anything else that is more than formulas. */
function fenced(src) {
  if (/\\(documentclass|usepackage|(?:sub)*section|item|newcommand|def|includegraphics|begin\{(document|itemize|enumerate|figure|table|tabular|tikzpicture))/.test(src)) return null;
  const s = src.replace(/(^|[^\\])%.*$/gm, '$1'), { text, list } = lift(s, { loose: true });
  if (list.length && !text.replace(MARK, '').trim()) return list.map(f => ({ ...f, block: true }));
  if (list.length) return null; const all = s.split(/\n\s*\n/).map(x => x.trim()).filter(Boolean); return all.length && all.every(x => TEXY.test(x) || /=/.test(x)) ? all.map(tex => ({ tex, block: true })) : null;
}

let engine = null, loading = null, tries = 0, last = 0;
const load = () => loading ||= new Promise((res, rej) => {
  last = Date.now(); if (!document.querySelector('link[href*="katex.css"]')) document.head.append(h('link', { rel: 'stylesheet', href: '/vendor/katex/katex.css' }));
  import('/vendor/katex/katex.js' + (tries++ ? '?again=' + tries : '')).then(m => res(engine = m.default), rej);        // a failed import is remembered by its address
}).catch(e => { loading = null; if (tries < 8) setTimeout(() => draw(document.body, true), 4000); if (tries === 3) toast('Formulas cannot be drawn: this Parachute lacks its LaTeX library. Update it and restart it to fetch the library.', true); throw e; });
const done = new Map();                                  // formula -> its HTML: a reply is drawn again and again while it is written
/** What KaTeX does not know but Claude writes, and no automatic numbers: they mean nothing in a chat. \tag still gives one. */
const tidy = s => s.replace(/\\label\{[^}]*\}/g, '').replace(/\\(eq)?ref\{([^}]*)\}/g, (_, q, n) => `\\text{${q ? `(${n})` : n}}`).replace(/\{multline(\*?)\}/g, '{gather$1}').replace(/\{eqnarray\*?\}/g, '{align*}').replace(/(\\(?:begin|end)\{(?:equation|align|alignat|gather))\}/g, '$1*}').replace(/&\s*(=|<|>|\\[lg]eq?|\\approx|\\equiv)\s*&/g, '&$1').replace(/^\s*\n/gm, '');
function html(src, block) {
  const s = tidy(src), run = (t, displayMode, throwOnError = true) => engine.renderToString(t, { displayMode, throwOnError, strict: 'ignore', maxSize: 60, errorColor: 'var(--red)' });
  const ways = [[s, block], ...(/\\begin/.test(s) && !block ? [[s, true]] : []), ...(/&|\\\\/.test(s) ? [[`\\begin{aligned}${s}\\end{aligned}`, block], [s.replace(/\\\\(?=[a-z{}])/gi, '\\'), block]] : []), [s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&'), block], [s.replace(/(^|[^\\])([%#])/g, '$1\\$2'), block]];
  for (const [t, d] of ways) try { return run(t, d); } catch { /* the next way */ }
  return run(s, block, false);
}
function set(e) {
  if (e.classList.contains('set') || e.classList.contains('open')) return; const block = e.classList.contains('block'), src = e.textContent, key = block + src; let s = done.get(key);
  if (!s) { s = html(src, block); if (done.size > 800) done.clear(); done.set(key, s); } e.innerHTML = s; e.classList.add('set');
}
/** Draws every formula in `el`. Without the library the source stays readable, and those on the page are drawn once it has come. */
export function draw(el, live) {
  if (!live) for (const c of el.querySelectorAll('pre > code:is(.language-math, .language-latex, .language-tex, .language-katex)')) {
    const src = c.textContent, pre = c.parentElement, math = c.classList.contains('language-math') ? [{ tex: src, block: true }] : fenced(src); if (!math) continue;
    const box = h('div.texbox', math.map(span)); pre.replaceWith(box); if (!c.classList.contains('language-math')) box.append(h('details', h('summary.muted', 'LaTeX source'), pre));
  }
  const all = [...el.querySelectorAll('.tex')]; if (!all.length) return;
  if (engine) return all.forEach(set); if (!loading && tries && Date.now() - last < 3500) return;
  load().then(() => { for (const e of new Set([...all, ...document.querySelectorAll('.tex:not(.set)')])) set(e); el.dispatchEvent(new Event('load')); }, () => {});
}
