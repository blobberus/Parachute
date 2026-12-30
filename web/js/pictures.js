// Taking, shrinking and marking up pictures.
import { h, put, ib, icon, toast, menu, guard, touch } from './util.js';
import { T } from './theme.js';

const MAX = 1568;                 // Claude scales anything larger down to this, so sending more is waste
const load = src => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => rej(new Error('That picture could not be read.')); i.src = src; });
const paint = (src, w, hh) => { const c = h('canvas', { width: Math.round(w), height: Math.round(hh) }); c.getContext('2d').drawImage(src, 0, 0, c.width, c.height); return c; };
/** Screenshots stay PNG so text is sharp; photographs become JPEG. */
function encode(c, photo) {
  let url = c.toDataURL(photo ? 'image/jpeg' : 'image/png', .88); if (!photo && url.length > 3e6) url = c.toDataURL('image/jpeg', .9);
  return { type: url.slice(5, url.indexOf(';')), data: url.split(',')[1], url };
}
export async function fromBlob(blob) {
  if (!blob.type.startsWith('image/')) throw new Error('That is not a picture.');
  const u = URL.createObjectURL(blob);
  try { const i = await load(u), k = Math.min(1, MAX / Math.max(i.naturalWidth, i.naturalHeight)); return encode(paint(i, i.naturalWidth * k, i.naturalHeight * k), /jpe?g|heic/.test(blob.type)); }
  finally { URL.revokeObjectURL(u); }
}
const pickFile = o => new Promise(res => { const i = h('input', { type: 'file', multiple: !o.capture }); i.accept = o.accept || 'image/*'; if (o.capture) i.setAttribute('capture', 'environment'); i.onchange = () => res([...i.files]); i.oncancel = () => res([]); i.click(); });

/** The attach menu. add(picture) is called for each one. */
export function attach(at, add, extra = []) {
  const files = o => async () => { for (const f of await pickFile(o)) add(await fromBlob(f)); };
  menu(at, [touch.matches ? { label: 'Take a photo', run: files({ capture: true }) } : { label: 'Take a photo', hint: 'webcam', run: () => live('user', add) },
    { label: touch.matches ? 'Photo library' : 'Picture from a file', run: files({}) }, !touch.matches && navigator.mediaDevices?.getDisplayMedia && { label: 'Capture the screen or a window', run: () => live('screen', add) }, ...extra].filter(Boolean));
}
async function live(what, add) {
  let s;
  try { s = what === 'screen' ? await navigator.mediaDevices.getDisplayMedia({ video: true }) : await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1920 } } }); }
  catch (e) { if (e.name === 'NotAllowedError') return; throw new Error(e.name === 'NotFoundError' ? 'No camera found.' : 'The camera could not start: ' + e.message); }
  const v = h('video', { autoplay: true, muted: true, playsInline: true, srcObject: s }), stop = () => s.getTracks().forEach(t => t.stop());
  const snap = () => { const k = Math.min(1, MAX / Math.max(v.videoWidth, v.videoHeight)); return encode(paint(v, v.videoWidth * k, v.videoHeight * k), what !== 'screen'); };
  if (what === 'screen') { await v.play(); await new Promise(r => setTimeout(r, 250)); add(snap()); stop(); return; }
  const d = h('dialog.wide', h('h2', 'Take a photo'), v, h('div.row.end', h('button', { onclick: () => d.close() }, 'Cancel'), h('button.primary', { onclick: () => { add(snap()); d.close(); } }, 'Take it')));
  d.onclose = () => { stop(); d.remove(); }; document.body.append(d); d.showModal();
}

/** Full-window mark-up: circle, arrow, box or pen. done(pictures, note) gets the marked picture, plus a
    full-resolution crop of the marked area when the original holds more detail than was sent. */
export async function markup(src, done) {
  const img = await load(src), W = img.naturalWidth || 1200, H = img.naturalHeight || 800, k = Math.min(1, MAX / Math.max(W, H));
  const cv = h('canvas', { width: Math.round(W * k), height: Math.round(H * k) }), g = cv.getContext('2d'), marks = []; let tool = 'circle', cur = null, color = '#ff3b30';
  const note = h('input', { type: 'text', placeholder: 'What should Claude look at? (optional)', 'aria-label': 'Note' });
  const draw = () => {
    g.drawImage(img, 0, 0, cv.width, cv.height); g.lineCap = g.lineJoin = 'round';
    for (const m of [...marks, cur].filter(Boolean)) {
      const [a, b] = [m.p[0], m.p.at(-1)], w = Math.max(3, cv.width / 260);
      for (const [c, l] of [['rgba(0,0,0,.55)', w * 2], [m.c, w]]) {                    // a dark edge keeps the mark visible on anything
        g.strokeStyle = c; g.lineWidth = l; g.beginPath();
        if (m.t === 'circle') g.ellipse((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, Math.abs(b[0] - a[0]) / 2, Math.abs(b[1] - a[1]) / 2, 0, 0, 7);
        else if (m.t === 'box') g.rect(a[0], a[1], b[0] - a[0], b[1] - a[1]);
        else if (m.t === 'arrow') { const an = Math.atan2(b[1] - a[1], b[0] - a[0]), s = w * 5; g.moveTo(...a); g.lineTo(...b); for (const d of [-.5, .5]) { g.moveTo(...b); g.lineTo(b[0] - s * Math.cos(an + d), b[1] - s * Math.sin(an + d)); } }
        else m.p.forEach((p, i) => g[i ? 'lineTo' : 'moveTo'](...p));
        g.stroke();
      }
    }
  };
  const at = e => { const r = cv.getBoundingClientRect(); return [(e.clientX - r.left) * cv.width / r.width, (e.clientY - r.top) * cv.height / r.height]; };
  cv.onpointerdown = e => { e.preventDefault(); cv.setPointerCapture(e.pointerId); cur = { t: tool, c: color, p: [at(e)] }; };
  cv.onpointermove = e => { if (!cur) return; for (const x of e.getCoalescedEvents?.() || [e]) cur.p.push(at(x)); draw(); };
  cv.onpointerup = cv.onpointercancel = () => { if (cur && cur.p.length > 1) marks.push(cur); cur = null; draw(); };
  const tools = h('div.seg'), drawTools = () => put(tools, [['circle', 'Circle'], ['arrow', 'Arrow'], ['box', 'Box'], ['pen', 'Pen']].map(([t, n]) => h('button', { class: t === tool ? 'on' : '', onclick: () => { tool = t; drawTools(); } }, n)));
  const finish = () => {
    if (!marks.length) return toast('Mark something first.');
    const out = [encode(cv, /\.jpe?g|image\/jpeg/.test(src))], P = marks.flatMap(m => m.p), xs = P.map(p => p[0] / k), ys = P.map(p => p[1] / k), pad = Math.max(W, H) * .03;
    const x = Math.max(0, Math.min(...xs) - pad), y = Math.max(0, Math.min(...ys) - pad), w = Math.min(W, Math.max(...xs) + pad) - x, hh = Math.min(H, Math.max(...ys) + pad) - y;
    if (k < .8 && w * hh < W * H * .4) { const z = Math.min(1, MAX / Math.max(w, hh)), c = h('canvas', { width: Math.round(w * z), height: Math.round(hh * z) }); c.getContext('2d').drawImage(img, x, y, w, hh, 0, 0, c.width, c.height); out.push(encode(c, true)); }
    d.close(); done(out, `Focus on the part${marks.length > 1 ? 's' : ''} I marked in ${['', 'orange-red', 'yellow', 'blue'][['#ff3b30', '#ffd60a', '#0a84ff'].indexOf(color) + 1]}.${out.length > 1 ? ' The second picture is a close-up of that area.' : ''}${note.value.trim() ? ' ' + note.value.trim() : ''}`);
  };
  const d = h('dialog.markup', h('div.row', tools, h('span.dots', ['#ff3b30', '#ffd60a', '#0a84ff'].map(c => h('button', { 'aria-label': 'Colour', style: { background: c }, class: c === color ? 'on' : '', onclick: e => { color = c; [...e.target.parentElement.children].forEach(x => x.classList.toggle('on', x === e.target)); } }))), h('span.grow'), h('button', { onclick: () => { marks.pop(); draw(); } }, 'Undo'), ib('x', 'Close', () => d.close())),
    h('div.mstage', cv), h('div.row', note, h('button.primary', { onclick: finish }, 'Add to message')));
  d.onclose = () => d.remove(); document.body.append(d); drawTools(); draw(); d.showModal();
}
