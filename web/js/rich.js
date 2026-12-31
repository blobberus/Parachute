// What a reply can hold besides text: pictures and small pages from disk, graphs with sliders. LaTeX is in math.js. md() in util.js calls enrich().
import { h, ib, api, q, rawUrl, base, join, isAbs, guard } from './util.js';
import { draw } from './math.js';

const esc = s => s.replace(/[&<>"]/g, c => `&#${c.charCodeAt(0)};`);
/** Pictures whose address is a place on this computer keep it aside, or the sanitizer would drop "C:". */
const WEB = /^(https?:|data:|blob:|\/raw)/i;
marked.use({
  renderer: { image: t => WEB.test(t.href) ? false : `<img data-local="${esc(t.href)}" alt="${esc(t.text || '')}">` },
  extensions: [
    { name: 'localpic', level: 'inline', start: s => { const i = s.indexOf('!['); return i < 0 ? undefined : i; }, tokenizer(s) {   // Markdown ends an address at a space
      const m = s.match(/^!\[([^\]\n]*)\]\((?:<([^<>\n]+)>|((?:[^()\n<>"]|\([^()\n]*\))+))\)/), p = (m?.[2] || m?.[3] || '').trim();
      if (p && !WEB.test(p) && /[\s\\]/.test(p)) return { type: 'image', raw: m[0], href: p, title: null, text: m[1] };
    } },
  ],
});

/** Tells the page that something here took its height late, as a picture does when it loads. */
const grown = el => el.dispatchEvent(new Event('load'));

// ---- pictures and pages from disk
const chip = (p, why) => h('span.filechip', h('a', { href: '#', title: p, data: { file: p } }, '🖼 ' + base(p)), why && h('small.muted', ' ' + why));
/** Relative places start from `cwd`. A network place is never opened by itself: asking for one tells that computer who is signed in here. */
const place = (p, cwd) => { try { p = decodeURIComponent(p); } catch { /* a real % */ } p = p.replace(/^file:\/\/\/(?=[a-z]:)/i, ''); return /^([\\/]{2}|file:|[a-z][\w+.-]+:)/i.test(p) || !isAbs(p) && !cwd ? '' : isAbs(p) ? p : join(cwd, p); };
function local(img, { cwd, live, far }) {
  const p = img.dataset.local, path = place(p, cwd);
  if (live || far || !path) return img.replaceWith(chip(p, live ? '' : far ? 'on the other computer' : 'open it to see it'));
  // files.js comes with the click: it needs util.js, which is still loading when this file is read.
  const keep = guard(async e => { e?.preventDefault(); const [f, m] = await Promise.all([api('file?' + q({ path })), import('./files.js')]); return m.save({ name: f.name, size: f.size, url: rawUrl(f.save) }); });
  const find = async () => { const f = await api('file?' + q({ path })); return { kind: f.kind, src: f.raw && `${rawUrl(f.raw)}?v=${encodeURIComponent(f.version)}` }; };
  if (/\.html?$/i.test(p)) {                              // runs only when asked, in the same sandbox as a file preview
    const box = h('div.widget', h('button.link', { onclick: async () => {
      try { const f = await find(); box.replaceChildren(h('iframe', { title: img.alt || base(p), referrerPolicy: 'no-referrer', sandbox: 'allow-scripts allow-forms allow-popups allow-modals', src: f.src }), h('a', { href: '#', data: { file: path } }, 'Open in a tab')); grown(box); }
      catch (e) { box.replaceChildren(chip(p, e.message)); }
    } }, `▶ ${img.alt || base(p)}`), h('small.muted', ' interactive page'), ib('down', 'Download', keep, 'dl'));
    return img.replaceWith(box);
  }
  find().then(f => { if (f.kind !== 'image') throw new Error('is not a picture'); img.onerror = () => img.replaceWith(chip(p, 'could not be shown')); img.addEventListener('load', () => { if (img.naturalWidth < 90 || img.closest('.pic')) return; const w = h('span.pic'); img.replaceWith(w); w.append(img, ib('down', 'Download', keep, 'dl')); }, { once: true }); img.src = f.src; img.alt ||= base(p); img.title = path; }).catch(() => img.replaceWith(chip(p, 'not found')));
}

/** The parts of a rendered reply that Markdown alone cannot draw. */
export function enrich(el, { fix, live, cwd, far }) {
  for (const i of el.querySelectorAll('img')) {
    const s = i.getAttribute('src'); if (s && !WEB.test(s) && !fix) { i.dataset.local = s; i.removeAttribute('src'); }
    if (fix) i.src = fix(i.dataset.local || s || ''); else if (i.dataset.local) local(i, { cwd, live, far });
  }
  if (!live) for (const c of el.querySelectorAll('pre > code.language-graph')) {
    const src = c.textContent, pre = c.parentElement;
    import('./graph.js').then(m => { pre.replaceWith(m.graph(src)); grown(el); }).catch(() => {});             // the block itself stays if it cannot be drawn
  }
  draw(el, live);
}
