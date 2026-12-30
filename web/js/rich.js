// What a reply can hold besides text: LaTeX, pictures and small pages from disk, graphs with sliders. md() in util.js calls enrich().
import { h, api, q, rawUrl, base, join, isAbs } from './util.js';

// ---- LaTeX: $x$ and $$x$$ anywhere, \(x\) and \[x\] only in Claude's words, since files use \[ for a plain bracket
let brackets = false;
export const claude = on => { brackets = on; };
const esc = s => s.replace(/[&<>"]/g, c => `&#${c.charCodeAt(0)};`);
const LINES = '(?:(?!\\n[ \\t]*\\n)[^])+?', BLOCK = `(?:\\$\\$${LINES}\\$\\$|\\\\\\[${LINES}\\\\\\])[ \\t]*(?=\\n|$)`;
const NEXT = new RegExp(`\\n {0,3}${BLOCK}`), HERE = new RegExp(`^ {0,3}(${BLOCK})\\n*`);
const span = t => `<span class="tex${t.block ? ' block' : ''}">${esc(t.text)}</span>`;
const inline = [[/^\$\$([^$]+)\$\$/, true], [/^\\\[([^]+?)\\\]/, true, true], [/^\\\(([^]+?)\\\)/, false, true], [/^\$((?:\\[^]|[^\\$])+)\$(?![\w$])/, false]];
/** Pictures whose address is a place on this computer keep it aside, or the sanitizer would drop "C:". */
const WEB = /^(https?:|data:|blob:|\/raw)/i;
marked.use({
  renderer: { image: t => WEB.test(t.href) ? false : `<img data-local="${esc(t.href)}" alt="${esc(t.text || '')}">` },
  extensions: [
    { name: 'texblock', level: 'block', start: s => s.match(NEXT)?.index, renderer: t => `<p>${span(t)}</p>\n`, tokenizer(s) {
      const m = s.match(HERE), t = m?.[1].trim(); if (t && (brackets || t[0] === '$')) return { type: 'texblock', raw: m[0], text: t.slice(2, -2), block: true };
    } },
    { name: 'tex', level: 'inline', start: s => { const i = s.search(/\$|\\[([]/); return i < 0 ? undefined : i; }, renderer: span, tokenizer(s) {
      for (const [r, block, slash] of inline) {
        const m = (!slash || brackets) && s.match(r); if (!m || /\n[ \t]*\n/.test(m[1])) continue;
        if (!block && !slash && /^\s|\s$/.test(m[1])) return;                                  // "$5 and $10" is money
        return { type: 'tex', raw: m[0], text: m[1], block };
      }
    } },
    { name: 'localpic', level: 'inline', start: s => { const i = s.indexOf('!['); return i < 0 ? undefined : i; }, tokenizer(s) {   // Markdown ends an address at a space
      const m = s.match(/^!\[([^\]\n]*)\]\((?:<([^<>\n]+)>|((?:[^()\n<>"]|\([^()\n]*\))+))\)/), p = (m?.[2] || m?.[3] || '').trim();
      if (p && !WEB.test(p) && /[\s\\]/.test(p)) return { type: 'image', raw: m[0], href: p, title: null, text: m[1] };
    } },
  ],
});

let engine; const done = new Map();                       // formula -> its HTML: a reply is drawn again and again while it is written
const loadTex = () => engine ||= new Promise((res, rej) => {
  document.head.append(h('link', { rel: 'stylesheet', href: '/vendor/katex/katex.css' }));
  import('/vendor/katex/katex.js').then(m => res(engine = m.default), rej);
});
function setTex(e) {
  const block = e.classList.contains('block'), src = e.textContent, key = block + src; let s = done.get(key);
  if (!s) { s = engine.renderToString(src, { displayMode: block, throwOnError: false, strict: 'ignore', maxSize: 60, errorColor: 'var(--red)' }); if (done.size > 800) done.clear(); done.set(key, s); }
  e.innerHTML = s; e.classList.add('set');
}
/** Tells the page that something here took its height late, as a picture does when it loads. */
const grown = el => el.dispatchEvent(new Event('load'));

// ---- pictures and pages from disk
const chip = (p, why) => h('span.filechip', h('a', { href: '#', title: p, data: { file: p } }, '🖼 ' + base(p)), why && h('small.muted', ' ' + why));
/** Relative places start from `cwd`. A network place is never opened by itself: asking for one tells that computer who is signed in here. */
const place = (p, cwd) => { try { p = decodeURIComponent(p); } catch { /* a real % */ } p = p.replace(/^file:\/\/\/(?=[a-z]:)/i, ''); return /^([\\/]{2}|file:|[a-z][\w+.-]+:)/i.test(p) || !isAbs(p) && !cwd ? '' : isAbs(p) ? p : join(cwd, p); };
function local(img, { cwd, live, far }) {
  const p = img.dataset.local, path = place(p, cwd);
  if (live || far || !path) return img.replaceWith(chip(p, live ? '' : far ? 'on the other computer' : 'open it to see it'));
  const find = async () => { const f = await api('file?' + q({ path })); return { kind: f.kind, src: f.raw && `${rawUrl(f.raw)}?v=${encodeURIComponent(f.version)}` }; };
  if (/\.html?$/i.test(p)) {                              // runs only when asked, in the same sandbox as a file preview
    const box = h('div.widget', h('button.link', { onclick: async () => {
      try { const f = await find(); box.replaceChildren(h('iframe', { title: img.alt || base(p), referrerPolicy: 'no-referrer', sandbox: 'allow-scripts allow-forms allow-popups allow-modals', src: f.src }), h('a', { href: '#', data: { file: path } }, 'Open in a tab')); grown(box); }
      catch (e) { box.replaceChildren(chip(p, e.message)); }
    } }, `▶ ${img.alt || base(p)}`), h('small.muted', ' interactive page'));
    return img.replaceWith(box);
  }
  find().then(f => { if (f.kind !== 'image') throw new Error('is not a picture'); img.onerror = () => img.replaceWith(chip(p, 'could not be shown')); img.src = f.src; img.alt ||= base(p); img.title = path; }).catch(() => img.replaceWith(chip(p, 'not found')));
}

/** The parts of a rendered reply that Markdown alone cannot draw. */
export function enrich(el, { fix, live, cwd, far }) {
  for (const i of el.querySelectorAll('img')) {
    const s = i.getAttribute('src'); if (s && !WEB.test(s) && !fix) { i.dataset.local = s; i.removeAttribute('src'); }
    if (fix) i.src = fix(i.dataset.local || s || ''); else if (i.dataset.local) local(i, { cwd, live, far });
  }
  for (const c of el.querySelectorAll('pre > code.language-math')) c.parentElement.replaceWith(h('p', h('span.tex.block', c.textContent)));
  if (!live) for (const c of el.querySelectorAll('pre > code.language-graph')) {
    const src = c.textContent, pre = c.parentElement;
    import('./graph.js').then(m => { pre.replaceWith(m.graph(src)); grown(el); }).catch(() => {});             // the block itself stays if it cannot be drawn
  }
  const tex = [...el.querySelectorAll('.tex')];
  if (tex.length) { if (engine?.renderToString) tex.forEach(setTex); else loadTex().then(() => { tex.forEach(setTex); grown(el); }, () => {}); }      // without the library the source stays readable
}
