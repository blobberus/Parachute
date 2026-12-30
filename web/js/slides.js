// PowerPoint decks: exact pictures of each slide, with the text boxes on top to edit in place.
import { h, api, q, ib, toast, guard, icon, put, rawUrl } from './util.js';
import { offer } from './ask.js';
import { emit } from './store.js';

export async function slidesView(el, f, tab) {
  const stage = h('div.stage'), strip = h('div.strip'), note = h('p.notes'), bar = h('div.vbar'); let d, at = 0, dead = false;
  const text = h('div.outline', { hidden: true });
  el.append(bar, h('div.deck', strip, h('div.main', stage, note, text)));
  const load = async () => {
    put(stage, h('p.muted.wait', h('span.spin'), ' Rendering with PowerPoint')); d = await api('slides?' + q({ path: f.path })); if (dead) return; for (const s of d.slides) s.img = rawUrl(s.img);
    at = Math.min(at, d.slides.length - 1); draw();
    if (d.warning) toast(d.warning + ' Showing the text instead.', true);
  };
  function draw() {
    if (!d.slides.length) { put(stage, h('p.muted', 'This deck has no slides.')); return; }
    put(bar, h('span.muted', `Slide ${at + 1} of ${d.slides.length}`), h('span.grow'), h('small.muted.hint', 'Click text to edit it'), d.slides[at].img && h('button', { onclick: () => emit('picture', d.slides[at].img) }, 'Circle for Claude'), ib('right', 'Present full screen', present));
    put(strip, ...d.slides.map((s, i) => h('button.sthumb', { class: i === at ? 'on' : '', 'aria-label': `Slide ${i + 1}`, onclick: () => { at = i; draw(); } }, h('small', String(i + 1)), s.img ? h('img', { src: s.img, alt: '', loading: 'lazy' }) : h('span', s.shapes.find(x => x.text)?.text || 'Empty'))));
    strip.children[at].scrollIntoView({ block: 'nearest', inline: 'nearest' });
    const s = d.slides[at]; note.textContent = s.notes ? 'Notes: ' + s.notes : '';
    const loose = s.shapes.filter(b => b.text && (b.x == null || !s.img));
    text.hidden = !loose.length; put(text, ...loose.map(b => h('button', { onclick: () => edit(b) }, b.text)));
    if (!s.img) { put(stage, ); return; }
    const fr = h('div.slide', { style: { 'aspect-ratio': d.ratio, '--ratio': d.ratio } }, h('img', { src: s.img, alt: `Slide ${at + 1}`, draggable: false }), s.shapes.filter(b => b.x != null).map(b => {
      const o = h('button.sbox', { 'aria-label': 'Edit: ' + (b.text || b.name), style: { left: b.x + '%', top: b.y + '%', width: b.w + '%', height: b.h + '%' }, onclick: () => edit(b, o) }); return o; }));
    put(stage, fr);
  }
  const save = guard(async (b, value) => { const r = await api('slides', { path: f.path, slide: d.slides[at].n, shape: b.id, text: value, version: d.version }, 'PUT'); d.version = r.version; toast('Slide saved'); await load(); });
  function edit(b, o) {
    el.querySelector('.sedit')?.remove();
    const ta = h('textarea', { value: b.text, 'aria-label': 'Text for ' + b.name, onkeydown: e => { if (e.key === 'Escape') box.remove(); if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) ok(); e.stopPropagation(); } });
    const ok = () => { box.remove(); if (ta.value !== b.text) save(b, ta.value); };
    const box = h('div.sedit', h('div.row', h('strong', b.name), h('span.grow'), h('button', { onclick: () => { const r = ta.getBoundingClientRect(); offer({ text: ta.value, rect: r, source: `${f.name}, slide ${at + 1}`, sticky: true, path: f.path, context: () => d.slides[at].shapes.map(x => x.text).join('\n'), edit: async t => { ta.value = t.trimEnd(); if (!box.isConnected) el.append(box); } }); } }, 'Ask Claude'), h('button', { onclick: () => box.remove() }, 'Cancel'), h('button.primary', { onclick: ok }, 'Save')), ta);
    el.append(box); ta.focus(); o?.classList.add('on');
  }
  function present() {
    const s = h('div.present', { tabIndex: 0 }), show = () => put(s, d.slides[at].img ? h('img', { src: d.slides[at].img, alt: `Slide ${at + 1}` }) : h('p', d.slides[at].shapes.map(x => x.text).join('\n')));
    const go = n => { at = Math.max(0, Math.min(d.slides.length - 1, at + n)); show(); };
    const end = () => { s.remove(); document.fullscreenElement && document.exitFullscreen(); draw(); };
    s.onclick = e => go(e.clientX < innerWidth / 3 ? -1 : 1); s.onkeydown = e => { e.stopPropagation(); if (['ArrowRight', ' ', 'PageDown', 'l', 'j'].includes(e.key)) go(1); else if (['ArrowLeft', 'PageUp', 'h', 'k'].includes(e.key)) go(-1); else if (e.key === 'Escape') end(); };
    document.body.append(s); show(); s.focus(); s.requestFullscreen?.().catch(() => {}); s.onfullscreenchange = () => { if (!document.fullscreenElement) end(); };
  }
  el.tabIndex = -1;
  el.addEventListener('keydown', e => { if (e.target.closest('textarea')) return; if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { at = Math.min(d.slides.length - 1, at + 1); draw(); e.preventDefault(); } if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { at = Math.max(0, at - 1); draw(); e.preventDefault(); } });
  await load();
  return { reload: load, focus: () => el.focus({ preventScroll: true }), close() { dead = true; } };
}
