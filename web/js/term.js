// Terminals. The process lives on the server, so a reload or a sleeping phone does not end it.
import { h, api } from './util.js';
import { onTheme, T } from './theme.js';
import { S, on } from './store.js';
import * as L from './layout.js';

let lib;
const load = () => lib ||= (async () => {
  document.head.append(h('link', { rel: 'stylesheet', href: '/vendor/xterm.css' }));
  for (const f of ['xterm', 'addon-fit']) await new Promise((res, rej) => { const s = h('script', { src: `/vendor/${f}.js` }); s.onload = res; s.onerror = rej; document.head.append(s); });
})();
const colors = () => ({ background: T.background, foreground: T.foreground, cursor: T.cursor, cursorAccent: T.background, selectionBackground: T.selection_background,
  ...Object.fromEntries(['black', 'red', 'green', 'yellow', 'blue', 'magenta', 'cyan', 'white'].flatMap((n, i) => [[n, T['color' + i]], ['bright' + n[0].toUpperCase() + n.slice(1), T['color' + (i + 8)]]])) });

L.register('term', { icon: 'term', open(tab, el) {
  let t, fit, ws, dead = false, ended = false, tries = 0; const offs = [], box = h('div.xt', { data: { ask: 'the terminal' } }); el.append(box);
  const send = o => { if (ws?.readyState === 1) ws.send(JSON.stringify(o)); };
  const size = () => { if (!t || el.hidden || !el.clientWidth) return; fit.fit(); send({ cols: t.cols, rows: t.rows }); };
  (async () => {
    await load(); if (dead) return;
    t = new window.Terminal({ fontFamily: 'Consolas, "Cascadia Mono", ui-monospace, Menlo, monospace', fontSize: S.settings.font_size || 13, theme: colors(), cursorBlink: true, scrollback: 8000, allowProposedApi: true });
    fit = new window.FitAddon.FitAddon(); t.loadAddon(fit); t.open(box); offs.push(onTheme(() => { t.options.theme = colors(); }), on('settings', () => { t.options.fontSize = S.settings.font_size || 13; size(); }));
    t.onData(d => send({ d })); t.attachCustomKeyEventHandler(e => { if (e.type !== 'keydown' || !e.ctrlKey) return true; if (e.key === 'c' && t.hasSelection()) { navigator.clipboard.writeText(t.getSelection()); t.clearSelection(); return false; } if (e.key === 'v') return false; return !(e.key === 'k' && !e.shiftKey); });
    const dial = () => { ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/term/' + tab.key); ws.onopen = () => { tries = 0; t.reset(); size(); }; ws.onmessage = e => t.write(e.data); ws.onclose = () => { if (dead) return; if (!S.terms.some(x => x.id === tab.key)) { ended = true; return; } setTimeout(() => !dead && dial(), Math.min(5000, 300 * 2 ** tries++)); }; };
    dial(); const ro = new ResizeObserver(() => requestAnimationFrame(size)); ro.observe(el); offs.push(() => ro.disconnect()); size(); t.focus();
  })();
  return { focus: () => t?.focus(), show: () => requestAnimationFrame(size), close() { dead = true; offs.forEach(f => f()); ws?.close(); t?.dispose(); if (!ended) api('terms/' + tab.key, undefined, 'DELETE').catch(() => {}); } };
} });
export async function newTerm(cwd, where = 'down', kind = 'shell', account) { const t = await api('terms', { cwd, kind, account }); S.terms.some(x => x.id === t.id) || S.terms.push(t); return L.open({ kind: 'term', key: t.id, title: t.title }, where); }
