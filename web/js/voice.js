// Dictation into whichever text box is in use. Press the microphone, hold Ctrl+Space and let go, or tap Ctrl+Space to talk
// hands-free and tap it again to finish.
import { h, icon, toast, touch, remote } from './util.js';
import { S } from './store.js';

let rec = null;
export const recording = () => !!rec;
/** Puts text at the caret and tells the box it changed. */
function insert(box, text) {
  const a = box.selectionStart ?? box.value.length, before = box.value.slice(0, a), gap = before && !/\s$/.test(before) ? ' ' : '';
  box.setRangeText(gap + text, a, box.selectionEnd ?? a, 'end'); box.dispatchEvent(new Event('input', { bubbles: true })); box.focus({ preventScroll: true });
}
export async function start(box, { cwd, account } = {}) {
  if (remote) cwd = account = '';                                          // speech is written down here, whose folders and accounts are others
  if (rec) return stop();
  if (!navigator.mediaDevices?.getUserMedia) {
    toast(touch.matches ? 'Use the microphone on the iPhone keyboard. To use this button instead, turn on HTTPS certificates in your Tailscale admin console, then pair again.' : 'The microphone is not available here.', true); box.focus(); return;
  }
  let stream; const me = rec = { box, t0: Date.now() };
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }); }
  catch (e) { rec = null; toast(e.name === 'NotFoundError' ? 'No microphone found.' : 'Allow the microphone to dictate.', true); return; }
  if (rec !== me) { stream.getTracks().forEach(t => t.stop()); return; }            // released before it opened
  const type = ['audio/webm;codecs=opus', 'audio/mp4'].find(t => MediaRecorder.isTypeSupported(t)), m = new MediaRecorder(stream, { mimeType: type, audioBitsPerSecond: 32000 }), parts = [];
  const bars = Array.from({ length: 9 }, () => h('i')), pill = h('div.rec', { role: 'status' }, icon('mic'), h('span.lev', bars), h('span.say', 'Listening'), h('button', { onclick: () => stop() }, 'Done'), h('button.link', { onclick: () => stop(true) }, 'Cancel'));
  document.body.append(pill); document.body.classList.add('recording');
  const ac = new AudioContext(), an = ac.createAnalyser(); an.fftSize = 64; ac.createMediaStreamSource(stream).connect(an); const buf = new Uint8Array(an.frequencyBinCount); let raf;
  const meter = () => { an.getByteFrequencyData(buf); bars.forEach((b, i) => { b.style.height = 3 + buf[i * 2 + 1] / 255 * 17 + 'px'; }); raf = requestAnimationFrame(meter); }; meter();
  m.ondataavailable = e => parts.push(e.data);
  m.onstop = async () => {
    stream.getTracks().forEach(t => t.stop()); cancelAnimationFrame(raf); ac.close(); document.body.classList.remove('recording'); rec = null;
    if (me.drop || (!me.free && Date.now() - me.t < 350)) { pill.remove(); return; }
    const say = pill.querySelector('.say'); say.textContent = 'Writing it down'; pill.querySelectorAll('button').forEach(b => b.remove());
    try {
      const { ready } = await (await fetch('/api/voice')).json(); if (!ready) say.textContent = 'Downloading the speech model (480 MB, once)';
      const r = await fetch('/api/voice?' + new URLSearchParams({ cwd: cwd || '', account: account || '' }), { method: 'POST', body: new Blob(parts, { type }) }), d = await r.json();
      if (!r.ok) throw new Error(d.error); if (d.text) insert(box, d.text); else toast('No speech heard.');
    } catch (e) { toast('Dictation failed: ' + e.message, true); } finally { pill.remove(); }
  };
  me.t = Date.now(); me.m = m; me.pill = pill; m.start(); if (me.free) handsFree(me);
}
/** A quick tap of Ctrl+Space keeps listening until the next tap, Done or Escape. */
function handsFree(r) { r.free = true; const s = r.pill?.querySelector('.say'); if (s) s.textContent = 'Listening, Ctrl+Space to finish'; }
export function stop(drop) { if (!rec) return; rec.drop = drop; if (rec.m) { if (rec.m.state !== 'inactive') rec.m.stop(); } else rec = null; }

const target = () => { const a = document.activeElement; return a?.matches?.('textarea:not(.xterm-helper-textarea):not(.inputarea), input[type=text]') ? a : [...document.querySelectorAll('.k-chat:not([hidden]) .inwrap textarea')].at(-1); };
let held = false;                                          // Ctrl+Space started this recording and is still down
addEventListener('keydown', e => {
  if (e.ctrlKey && e.code === 'Space') { e.preventDefault(); if (e.repeat) return; if (rec?.free) return stop(); if (!rec) { const b = target(); if (b) { held = true; start(b, b._voice?.()); } } }
  else if (e.key === 'Escape' && rec) { e.stopPropagation(); stop(true); }
}, true);
addEventListener('keyup', e => {
  if (!held || !(e.code === 'Space' || e.key === 'Control')) return; held = false;
  if (rec && !rec.free) Date.now() - rec.t0 < 400 ? handsFree(rec) : stop();   // a tap: carry on hands-free; a hold: done
}, true);
