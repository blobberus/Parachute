// Taking, shrinking and marking up pictures.
import { h, put, ib, icon, toast, menu, guard, touch, home, iPad } from './util.js';
import { emit } from './store.js';
import { T } from './theme.js';
import { save } from './files.js';

const MAX = 1568;                 // Claude scales anything larger down to this, so sending more is waste
const load = src => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => rej(new Error('That picture could not be read.')); i.src = src; });
const paint = (src, w, hh) => { const c = h('canvas', { width: Math.round(w), height: Math.round(hh) }); c.getContext('2d')?.drawImage(src, 0, 0, c.width, c.height); return c; };
/** Screenshots stay PNG so text is sharp; photographs become JPEG. */
function encode(c, photo) {
  let url = c.toDataURL(photo ? 'image/jpeg' : 'image/png', .88); if (!photo && url.length > 3e6) url = c.toDataURL('image/jpeg', .9);
  if (!url.startsWith('data:image/')) throw new Error('There was not enough memory for that picture.');      // a canvas the browser could not make gives "data:,"
  return { type: url.slice(5, url.indexOf(';')), data: url.split(',')[1], url };
}
/** A file's picture type. Some phones give none, or a vague one, so the name decides then. */
export const typeOf = f => /^image\//.test(f.type) ? f.type : (m => m ? 'image/' + m[1].toLowerCase().replace('jpg', 'jpeg') : '')(/\.(jpe?g|png|gif|webp|hei[cf]|avif)$/i.exec(f.name || ''));
/** Any picture the browser can read, iPhone HEIC included, as a PNG or JPEG of at most MAX pixels. */
export async function fromBlob(blob) {
  const t = typeOf(blob); if (!t) throw new Error('That is not a picture.');
  const u = URL.createObjectURL(blob);
  try {
    const i = await load(u), k = Math.min(1, MAX / Math.max(i.naturalWidth, i.naturalHeight)), c = paint(i, i.naturalWidth * k, i.naturalHeight * k);
    try { return encode(c, /jpe?g|hei[cf]|avif/.test(t)); } finally { c.width = c.height = 0; }      // iOS frees canvases late and refuses new ones past a limit
  } finally { URL.revokeObjectURL(u); }
}
/** iOS drops the files picked in an input that is not in the page (it can be collected while the picker is open), so it stays in until used. */
let picking;
export const pickFile = (o = {}) => new Promise(res => {
  picking?.remove(); const i = picking = h('input', { type: 'file', hidden: true, multiple: !o.capture, accept: o.accept ?? 'image/*' }), done = f => { i.remove(); res(f); };
  if (o.capture) i.setAttribute('capture', 'environment');
  i.onchange = () => done([...i.files]); i.oncancel = () => done([]); document.body.append(i); i.click();
});

/** A web page cannot look into the photo library, so an Apple Shortcut does: it takes the newest photo and posts it to an address that works
    once, and the page collects it from there. The Shortcut itself holds no address and no secret. */
const iOS = /iPhone|iPad|iPod/.test(navigator.userAgent) || iPad, SHORTCUT = 'Parachute photo'; let fetching = 0;
async function lastPhoto(add) {
  const me = ++fetching, { token } = await home('lastphoto', {}).catch(e => { throw [404, 405].includes(e.status) ? new Error('Restart Parachute on your computer first: this button is new.') : e; }), end = Date.now() + 120000;
  location.href = `shortcuts://run-shortcut?name=${encodeURIComponent(SHORTCUT)}&input=text&text=${encodeURIComponent(`${location.origin}/photo/${token}`)}`;
  while (me === fetching && Date.now() < end) {
    await new Promise(r => setTimeout(r, 700)); if (document.hidden) continue;
    const r = await fetch('/api/lastphoto/' + token).catch(() => null);              // always this computer, the one the Shortcut was sent to
    if (!r || r.status === 204) continue; if (!r.ok) throw new Error('The photo did not arrive. Try again.');
    add(await fromBlob(await r.blob())); localStorage.lastPhoto = 1; return;
  }
  if (me === fetching) throw new Error('No photo came from Shortcuts.');
}
function photoSetup(add) {
  const d = h('dialog', h('h2', 'Attach last photo taken'), h('p', 'Only Apple’s Shortcuts app may look up your newest photo. Make this shortcut once:'),
    h('ol.steps', h('li', 'In Shortcuts, press + and name the new shortcut ', h('b', SHORTCUT), '.'), h('li', 'Add the action ', h('b', 'Get Latest Photos'), ' and leave it at 1 photo.'),
      h('li', 'Add ', h('b', 'Get Contents of URL'), '. For the URL, choose the variable ', h('b', 'Shortcut Input'), '.'), h('li', 'Open that action’s options: Method ', h('b', 'POST'), ', Request Body ', h('b', 'File'), ', File ', h('b', 'Latest Photos'), '.')),
    h('p.muted', 'The first time, allow Shortcuts to use your photos and this address. Afterwards come back here, and the photo is in your message.'),
    h('div.row.end', h('button', { onclick: () => d.close() }, 'Cancel'), h('button', { onclick: () => { location.href = 'shortcuts://create-shortcut'; } }, 'Open Shortcuts'), h('button.primary', { onclick: guard(() => { d.close(); return lastPhoto(add); }) }, 'Attach the photo')));
  d.onclose = () => d.remove(); document.body.append(d); d.showModal();
}

/** The attach menu. add(picture) is called for each one, and returns false once the message has no room for more. */
export function attach(at, add, extra = []) {
  const files = o => async () => {
    const bad = []; let why;
    for (const f of await pickFile(o)) { let p; try { p = await fromBlob(f); } catch (e) { bad.push(f.name); why = e.message; continue; } if (add(p) === false) break; }
    if (bad.length) throw new Error(`${why} (${bad.join(', ')})`);           // one bad file does not lose the others
  };
  menu(at, [touch.matches ? { icon: 'camera', label: 'Take a photo', run: files({ capture: true }) } : { icon: 'camera', label: 'Take a photo', hint: 'webcam', run: () => live('user', add) },
    iOS && { icon: 'recent', label: 'Attach last photo taken', hint: localStorage.lastPhoto ? '' : 'set up once', run: () => localStorage.lastPhoto ? lastPhoto(add) : photoSetup(add) },
    { icon: 'photo', label: touch.matches ? 'Photo library' : 'Picture from a file', run: files({}) }, !touch.matches && navigator.mediaDevices?.getDisplayMedia && { icon: 'screen', label: 'Capture the screen or a window', run: () => live('screen', add) }, ...extra].filter(Boolean));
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

const TOOLS = [['circle', 'Circle'], ['arrow', 'Arrow'], ['box', 'Box'], ['pen', 'Pen']], COLOURS = [['#ff3b30', 'orange-red'], ['#ffd60a', 'yellow'], ['#0a84ff', 'blue']]; let tool = 'circle', color = COLOURS[0][0];      // kept for the next picture
/** Full-window mark-up: circle, arrow, box or pen. done(pictures, note) gets the marked picture, plus a
    full-resolution crop of the marked area when the original holds more detail than was sent. */
export async function markup(src, done) {
  const img = await load(src), W = img.naturalWidth || 1200, H = img.naturalHeight || 800, k = Math.min(1, MAX / Math.max(W, H));
  const cv = h('canvas', { width: Math.round(W * k), height: Math.round(H * k) }), g = cv.getContext('2d'), marks = []; let cur = null;
  const note = h('input', { type: 'text', placeholder: 'What should Claude look at? (optional)', 'aria-label': 'Note' });
  const undo = h('button', { onclick: () => { marks.pop(); draw(); } }, 'Undo');
  const draw = () => {
    undo.disabled = !marks.length; g.drawImage(img, 0, 0, cv.width, cv.height); g.lineCap = g.lineJoin = 'round';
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
  /** A row of buttons of which one is chosen. */
  const pick = (box, all, now, set, face) => { const bs = all.map(([v, n]) => h('button', { 'aria-label': n, title: n, onclick: () => { set(v); show(); } }, face(v, n))), show = () => bs.forEach((b, i) => { const on = all[i][0] === now(); b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); }); box.append(...bs); show(); return box; };
  const tools = pick(h('div.tools', { role: 'group', 'aria-label': 'Draw with' }), TOOLS, () => tool, v => { tool = v; }, (v, n) => [icon(v), n]);
  const dots = pick(h('div.dots', { role: 'group', 'aria-label': 'Colour' }), COLOURS, () => color, v => { color = v; }, () => icon('check')); [...dots.children].forEach((b, i) => { b.style.background = COLOURS[i][0]; });
  const finish = () => {
    if (!marks.length) return toast('Mark something first.');
    const out = [encode(cv, /\.jpe?g|image\/jpeg/.test(src))], P = marks.flatMap(m => m.p), xs = P.map(p => p[0] / k), ys = P.map(p => p[1] / k), pad = Math.max(W, H) * .03;
    const x = Math.max(0, Math.min(...xs) - pad), y = Math.max(0, Math.min(...ys) - pad), w = Math.min(W, Math.max(...xs) + pad) - x, hh = Math.min(H, Math.max(...ys) + pad) - y;
    if (k < .8 && w * hh < W * H * .4) { const z = Math.min(1, MAX / Math.max(w, hh)), c = h('canvas', { width: Math.round(w * z), height: Math.round(hh * z) }); c.getContext('2d').drawImage(img, x, y, w, hh, 0, 0, c.width, c.height); out.push(encode(c, true)); }
    d.close(); done(out, `Focus on the part${marks.length > 1 ? 's' : ''} I marked in ${COLOURS.filter(([c]) => marks.some(m => m.c === c)).map(([, n]) => n).join(' and ')}.${out.length > 1 ? ' The second picture is a close-up of that area.' : ''}${note.value.trim() ? ' ' + note.value.trim() : ''}`);
  };
  const d = h('dialog.markup', h('div.row', tools, dots, h('span.grow'), undo, ib('x', 'Close', () => d.close())),
    h('div.mstage', cv), h('div.row', note, h('button.primary', { onclick: finish }, 'Add to message')));
  d.onclose = () => d.remove(); document.body.append(d); draw(); d.showModal();
}

/** A picture over the whole window: pinch, wheel or double tap to zoom, drag to move, tap beside it to close. */
export function showPic(src, { name = 'picture', away } = {}) {
  let k = 1, x = 0, y = 0, was = null, moved = false, last = 0; const at = new Map();
  const img = h('img', { src, alt: name, draggable: false }), stage = h('div.stage', img);
  const place = () => { const w = img.offsetWidth * (k - 1) / 2, v = img.offsetHeight * (k - 1) / 2; x = Math.max(-w, Math.min(w, x)); y = Math.max(-v, Math.min(v, y)); img.style.transform = `translate(${x}px, ${y}px) scale(${k})`; stage.classList.toggle('in', k > 1); };
  /** Zooms so that the point under the finger or the mouse stays where it is. */
  const zoom = (to, cx, cy) => { const r = stage.getBoundingClientRect(), n = Math.max(1, Math.min(12, to)), px = cx - r.left - r.width / 2, py = cy - r.top - r.height / 2; x = px - (px - x) * n / k; y = py - (py - y) * n / k; k = n; place(); };
  const mid = () => { const p = [...at.values()], n = p.length; return { x: p.reduce((s, q) => s + q[0], 0) / n, y: p.reduce((s, q) => s + q[1], 0) / n, d: n > 1 ? Math.hypot(p[0][0] - p[1][0], p[0][1] - p[1][1]) : 0 }; };
  stage.onpointerdown = e => { stage.setPointerCapture(e.pointerId); if (!at.size) moved = false; at.set(e.pointerId, [e.clientX, e.clientY]); was = mid(); };
  stage.onpointermove = e => {
    if (!at.has(e.pointerId)) return; at.set(e.pointerId, [e.clientX, e.clientY]); const m = mid();
    if (!moved && at.size < 2 && Math.hypot(m.x - was.x, m.y - was.y) < 6) return;                 // a tap is never quite still
    moved = true; x += m.x - was.x; y += m.y - was.y; if (was.d && m.d) zoom(k * m.d / was.d, m.x, m.y); else place(); was = m;
  };
  stage.onpointercancel = e => { at.delete(e.pointerId); if (at.size) was = mid(); };
  stage.onpointerup = e => {
    at.delete(e.pointerId); if (at.size) { was = mid(); return; } if (moved) return;
    const r = img.getBoundingClientRect(), on = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
    if (!on) return d.close(); if (e.timeStamp - last < 350) { zoom(k > 1 ? 1 : 2.5, e.clientX, e.clientY); last = 0; } else last = e.timeStamp;
  };
  stage.addEventListener('wheel', e => { e.preventDefault(); zoom(k * Math.exp(-e.deltaY / 400), e.clientX, e.clientY); }, { passive: false });
  const keep = () => save({ name, url: src });
  const d = h('dialog.shot', { onkeydown: e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); if (!e.repeat) keep(); } } }, stage, h('div.row', away ? null : h('button', { onclick: () => { d.close(); emit('picture', src); } }, 'Circle for Claude'), h('button', { title: touch.matches ? '' : 'Ctrl+S', onclick: keep }, 'Download'), h('span.grow'), ib('x', 'Close', () => d.close())));
  d.onclose = () => d.remove(); document.body.append(d); d.showModal(); d.focus();
}
const named = src => { if (/^(data|blob):/i.test(src)) return 'picture.png'; const n = src.split(/[?#]/)[0].split('/').pop(); try { return decodeURIComponent(n).slice(-80); } catch { return n.slice(-80); } };
document.addEventListener('click', e => {                 // every picture in a chat, a report or a document opens
  const b = e.target.closest?.('.pics button, .md img'), i = b && (b.matches('img') ? b : b.querySelector('img')); if (!i || b.closest('a') || !i.naturalWidth) return;
  showPic(i.src, { name: i.alt && /\.\w+$/.test(i.alt) ? i.alt : named(i.src), away: !!b.closest('[data-away]') });
});
