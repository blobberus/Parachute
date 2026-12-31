// Ctrl+F in a chat: words anywhere in it, with their other forms (delete, deleted, deletion) unless the switch is off.
// Everything runs in the page, so it costs no tokens and works on a chat of another computer too.
import { h, icon, ib, toast } from './util.js';

// ---- which words count as alike
const C = '[^aeiou][^aeiouy]*', V = '[aeiouy][aeiou]*', M0 = RegExp(`^(${C})?${V}${C}`), M1 = RegExp(`^(${C})?${V}${C}(${V})?$`), M2 = RegExp(`^(${C})?${V}${C}${V}${C}`), VOWEL = RegExp(`^(${C})?[aeiouy]`), CVC = RegExp(`^${C}[aeiouy][^aeiouwxy]$`);
const S2 = { ational: 'ate', tional: 'tion', enci: 'ence', anci: 'ance', izer: 'ize', bli: 'ble', alli: 'al', entli: 'ent', eli: 'e', ousli: 'ous', ization: 'ize', ation: 'ate', ator: 'ate', alism: 'al', iveness: 'ive', fulness: 'ful', ousness: 'ous', aliti: 'al', iviti: 'ive', biliti: 'ble', logi: 'log' }, S3 = { icate: 'ic', ative: '', alize: 'al', iciti: 'ic', ical: 'ic', ful: '', ness: '' };
const R2 = /^(.+?)(ational|tional|enci|anci|izer|bli|alli|entli|eli|ousli|ization|ation|ator|alism|iveness|fulness|ousness|aliti|iviti|biliti|logi)$/, R3 = /^(.+?)(icate|ative|alize|iciti|ical|ful|ness)$/, R4 = /^(.+?)(al|ance|ence|er|ic|able|ible|ant|ement|ment|ent|ou|ism|ate|iti|ous|ive|ize)$/;
// Pairs the rules get wrong: forms that change inside the word, and words that only look related.
const ODD = Object.fromEntries(('ran run,running run,sent send,built build,wrote write,written write,writing write,found find,broke break,broken break,chose choose,chosen choose,made make,making make,took take,taken take,gave give,given give,got get,gotten get,went go,gone go,saw see,seen see,kept keep,left leave,lost lose,told tell,thought think,brought bring,bought buy,began begin,begun begin,drew draw,drawn draw,threw throw,thrown throw,knew know,known know,shown show,hid hide,hidden hide,froze freeze,frozen freeze,children child,indices index,indexes index,matrices matrix,vertices vertex,'
  + 'important important,importance important,general general,generally general,generic generic,university university,universities university,universal universal,news news').split(',').map(x => x.split(' ')));
const stems = new Map();
/** The root of an English word, by Porter's rules (1980). Words of other alphabets stay whole. */
export function stem(word) {
  let w = word.toLowerCase(); if (stems.has(w)) return stems.get(w);
  const said = w; if (Object.hasOwn(ODD, w)) w = ODD[w];
  if (w.length > 2 && /^[a-z]+$/.test(w) && ODD[w] !== w) {
    let m; w = w.replace(/^y/, 'Y');
    w = w.replace(/^([^aeiou]{2,})ie[sd]$/, '$1y').replace(/(ss|i)es$/, '$1').replace(/([^s])s$/, '$1');
    if ((m = /^(.+?)eed$/.exec(w))) { if (M0.test(m[1])) w = w.slice(0, -1); }
    else if ((m = /^(.+?)(ed|ing)$/.exec(w)) && VOWEL.test(m[1])) { w = m[1]; if (/(at|bl|iz)$/.test(w) || CVC.test(w)) w += 'e'; else if (/([^aeiouylsz])\1$/.test(w)) w = w.slice(0, -1); }
    if ((m = /^(.+?)y$/.exec(w)) && VOWEL.test(m[1])) w = m[1] + 'i';
    if ((m = R2.exec(w)) && M0.test(m[1])) w = m[1] + S2[m[2]];
    if ((m = R3.exec(w)) && M0.test(m[1])) w = m[1] + S3[m[2]];
    if ((m = R4.exec(w))) { if (M2.test(m[1])) w = m[1]; } else if ((m = /^(.+?)([st])ion$/.exec(w)) && M2.test(m[1] + m[2])) w = m[1] + m[2];
    if ((m = /^(.+?)e$/.exec(w)) && (M2.test(m[1]) || (M1.test(m[1]) && !CVC.test(m[1])))) w = m[1];
    if (/ll$/.test(w) && M2.test(w)) w = w.slice(0, -1);
    w = w.toLowerCase();
  }
  stems.set(said, w); return w;
}
const pairs = w => { const m = new Map(), s = `^${w}$`; for (let i = 0; i < s.length - 1; i++) { const p = s.slice(i, i + 2); m.set(p, (m.get(p) || 0) + 1); } return m; };
const size = m => Math.sqrt([...m.values()].reduce((n, x) => n + x * x, 0));
/** Cosine similarity of two words by their pairs of letters: 1 is the same word, "projct" and "project" are 0.8. */
export function cosine(a, b) { const x = pairs(a), y = pairs(b); let dot = 0; for (const [p, n] of x) dot += n * (y.get(p) || 0); return dot / (size(x) * size(y)); }

const WORD = /[\p{L}\p{N}]+/gu, SMALL = new Set('a an the of to in on for is are was were be and or it its this that how do does did what with i you we my your'.split(' '));
const exact = s => RegExp(s.trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, ' +'), 'giu');
/** What was typed, as terms. "Quoted words" and anything with a digit, a sign or a capital inside (sessions.py, newChat) are taken as they stand. */
export function terms(typed, similar) {
  const s = typed.replace(/[‘’]/g, "'").replace(/[“”]/g, '"'); if (!s.trim()) return [];
  if (!similar) return [{ re: exact(s) }];
  const out = [];
  for (const m of s.matchAll(/"([^"]+)"?|\S+/g)) {
    if (m[1]?.trim()) { out.push({ re: exact(m[1]) }); continue; }
    const t = m[0].replace(/^[("]+|[,;:!?.)"]+$/g, '') || m[0];
    out.push(/[^\p{L}]|\p{Ll}\p{Lu}/u.test(t) ? { re: exact(t) } : { word: t.toLowerCase() });
  }
  const main = out.filter(t => t.re || !SMALL.has(t.word)); return main.length ? main : out;
}
/** The words of `vocab` that count as `w`: containing it or of the same root; if there is none, the closest spelling and its forms. */
export function alike(w, vocab) {
  const root = stem(w), inside = w.length > 3 || /[^\u0000-\u024f]/.test(w), all = [...vocab];
  const hit = all.filter(v => v === w || (inside ? v.includes(w) : v.startsWith(w)) || stem(v) === root); if (hit.length || w.length < 4) return new Set(hit);
  const near = all.filter(v => v.length > 3 && v[0] === w[0] && Math.abs(v.length - w.length) < 4).map(v => [v, cosine(w, v)]).filter(x => x[1] >= .6), best = Math.max(...near.map(x => x[1]));
  const roots = new Set(near.filter(x => x[1] > best - .05).map(x => stem(x[0]))); return new Set(all.filter(v => roots.has(stem(v))));
}

// ---- the text of a chat
const BLOCK = 'p,li,td,th,pre,h1,h2,h3,h4,h5,h6,summary,blockquote,div,article,small';
const shut = n => n.matches?.('button, .katex, svg, [hidden], .run > summary, .think > summary') || (n.parentNode.localName === 'details' && !n.parentNode.open && n.localName !== 'summary');
/** One message as text, with the place of each text node in it. What is folded away is left out, as on the page. */
function read(el) {
  const at = [], walk = document.createTreeWalker(el, 5, n => n.nodeType === 1 ? (shut(n) ? 2 : 3) : 1); let text = '', was = null;
  while (walk.nextNode()) { const n = walk.currentNode, b = n.parentElement.closest(BLOCK); if (was && b !== was) text += '\n'; was = b; at.push([text.length, n]); text += n.data.replace(/\s/g, ' ').replace(/[‘’]/g, "'").replace(/[“”]/g, '"'); }
  return { el, at, text, words: [...text.matchAll(WORD)].map(m => [m.index, m.index + m[0].length, m[0].toLowerCase()]) };
}
function range({ at }, from, to) {
  const spot = i => { let a = 0, b = at.length - 1; while (a < b) { const c = (a + b + 1) >> 1; at[c][0] <= i ? a = c : b = c - 1; } return [at[a][1], Math.min(i - at[a][0], at[a][1].length)]; }, r = document.createRange(), [n, o] = spot(from), [m, p] = spot(to - 1);
  r.setStart(n, o); r.setEnd(m, Math.min(p + 1, m.length)); return r;
}
/** Every place in `texts` that has all terms: {t, marks: [[from, to]…]}. A message must have them all; one place is as short as it can be. */
export function search(texts, list) {
  const vocab = new Set(texts.flatMap(t => t.words.map(w => w[2]))), want = list.map(t => t.re ? t : { set: alike(t.word, vocab), word: t.word }), hits = [];
  for (const t of texts) {
    const marks = want.flatMap((q, k) => q.re ? [...t.text.matchAll(q.re)].map(m => [m.index, m.index + m[0].length, k]) : t.words.filter(w => q.set.has(w[2])).map(w => [w[0], w[1], k])).sort((a, b) => a[0] - b[0]);
    if (new Set(marks.map(m => m[2])).size < want.length) continue;
    let now = [], seen = new Set(), last = null;
    for (const m of marks) { now.push(m); seen.add(m[2]); if (seen.size === want.length) { hits.push(last = { t, marks: now }); now = []; seen = new Set(); } }
    if (now.length) last.marks.push(...now);
  }
  return { hits, also: [...new Set(want.flatMap(q => q.set ? [...q.set].filter(v => v !== q.word) : []))] };
}

// ---- the bar
const paint = (name, ranges) => { if (window.Highlight && CSS.highlights) ranges?.length ? CSS.highlights.set(name, new Highlight(...ranges)) : CSS.highlights.delete(name); };
let open = null;                                                                 // one at a time: the marks belong to the page
/** The search of one chat. `more()` puts the page of messages before the first one in place, false when there is none. */
export function finder({ el, scroller, list, more, back }) {
  let texts = [], hits = [], at = -1, timer, loading = false, failed = false, dead = false;
  const input = h('input', { type: 'search', placeholder: 'Find in this chat', 'aria-label': 'Find in this chat', autocomplete: 'off', spellcheck: false, enterKeyHint: 'search', oninput: () => { at = -1; failed = false; look(true); },
    onkeydown: e => {
      if (e.isComposing || e.altKey || e.ctrlKey || e.metaKey) return;
      const d = { Enter: e.shiftKey ? 1 : -1, ArrowUp: -1, ArrowDown: 1 }[e.key];
      if (d) { e.preventDefault(); e.stopPropagation(); go(d); } else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
    } });
  const count = h('small.muted.fcount', { role: 'status' }), also = h('small.muted.falso', { hidden: true });
  const similar = h('input', { type: 'checkbox', checked: localStorage.getItem('find-exact') !== '1', 'aria-label': 'Similar words', onchange: e => { localStorage.setItem('find-exact', e.target.checked ? '' : '1'); at = -1; look(true); input.focus(); } });
  const bar = h('div.find', { role: 'search' }, h('div.row', input, count, ib('up', 'Earlier (Enter)', () => go(-1)), h('button.ib.fdown', { title: 'Later (Shift+Enter)', 'aria-label': 'Later (Shift+Enter)', onclick: () => go(1) }, icon('up')), ib('x', 'Close (Esc)', () => close())),
    h('label.swl', { title: 'On: also finds other forms of a word, and the closest spelling of one that is not there. "Quoted words" and names such as sessions.py are always taken exactly. Off: exactly what you type.' }, h('span.switch', similar), h('span', 'Similar words'), also));

  const watch = new MutationObserver(() => again()), again = () => { clearTimeout(timer); timer = setTimeout(() => look(), 200); };
  /** Searches again. After typing it goes to the nearest place; after a change in the chat it stays where it was. */
  function look(typed) {
    clearTimeout(timer); if (open !== api) return;
    const was = hits[at], left = hits.length - at, q = terms(input.value, similar.checked);
    texts = [...list.children].filter(c => !c.matches('.hint, .fin')).map(read);
    const r = q.length ? search(texts, q) : { hits: [], also: [] }; hits = r.hits;
    also.hidden = !r.also.length; also.textContent = 'also ' + r.also.slice(0, 6).join(', ') + (r.also.length > 6 ? ` and ${r.also.length - 6} more` : ''); also.title = r.also.join(', ');
    if (was) { at = hits.findIndex(x => x.t.el === was.t.el && x.marks[0][0] === was.marks[0][0]); if (at < 0) at = Math.min(hits.length - 1, Math.max(0, hits.length - left)); }
    else if (hits.length) at = nearest();
    show(typed && at >= 0); if (q.length) fill();
  }
  const place = x => (x.range ||= range(x.t, x.marks[0][0], x.marks[0][1])).getBoundingClientRect();
  /** The last place above the end of what is in view, so a search from the end of a chat starts with the newest. */
  function nearest() { const end = scroller.getBoundingClientRect().bottom; let a = 0, b = hits.length; while (a < b) { const c = (a + b) >> 1; place(hits[c]).top < end ? a = c + 1 : b = c; } return Math.max(0, a - 1); }
  function show(move) {
    const x = hits[at]; count.textContent = !input.value.trim() ? '' : (x ? `${at + 1} of ${hits.length}` : loading ? '' : 'nothing found') + (loading ? ' …' : '');
    const of = y => y.all ||= y.marks.map(m => range(y.t, m[0], m[1])); paint('found', hits.slice(Math.max(0, at - 1000), at + 1000).flatMap(of)); paint('found-now', x && of(x));
    if (!x || !move) return;
    const r = place(x), s = scroller.getBoundingClientRect(), pre = x.range.startContainer.parentElement.closest('pre');
    if (r.top < bar.getBoundingClientRect().bottom + 8 || r.bottom > s.bottom - 30) scroller.scrollTop += r.top - s.top - s.height / 3;
    if (pre) { const p = pre.getBoundingClientRect(); if (r.left < p.left || r.right > p.right) pre.scrollLeft += r.left - p.left - p.width / 3; }
  }
  function go(d) { if (!hits.length) return; at = (at + d + hits.length) % hits.length; show(true); }
  /** A long chat starts with its last messages only. The rest is brought in while you search, so nothing is missed. */
  async function fill() {
    if (loading || failed) return; loading = true; let some = false;
    try { while (open === api && !dead && input.value.trim() && await more()) { some = true; show(); await new Promise(f => setTimeout(f, 30)); } } catch (e) { failed = true; toast('The start of this chat could not be searched. ' + e.message, true); }
    loading = false; if (open === api) some || failed ? look() : show();
  }
  function close() { if (open !== api) return; open = null; clearTimeout(timer); watch.disconnect(); list.removeEventListener('toggle', again, true); paint('found'); paint('found-now'); bar.remove(); hits = []; at = -1; back(); }
  const api = {
    open() {
      const s = getSelection(), t = list.contains(s.anchorNode) ? s.toString().trim() : '';
      if (open !== api) { open?.close(); open = api; el.append(bar); watch.observe(list, { childList: true, subtree: true, characterData: true }); list.addEventListener('toggle', again, true); }
      if (t && t.length < 80 && !t.includes('\n')) { input.value = t; at = -1; }
      input.focus({ preventScroll: true }); input.select(); look(!!input.value);
    }, close, gone() { dead = true; if (open === api) { back = () => {}; close(); } },
  };
  return api;
}
