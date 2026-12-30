// Terminals. The process lives on the server, so a reload or a sleeping phone does not end it.
import { h, api, menu, via } from './util.js';
import { linkMenu } from './web.js';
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

// xterm opens links through an empty window, which the desktop window cannot pass on. Give it the address at once.
let over = '';                                      // the link under the pointer, for the right-click menu
const hover = (e, url) => { over = url; }, leave = () => { over = ''; };
const visit = (e, url) => { if (/^https?:\/\//i.test(url)) window.open(url, '_blank', 'noopener'); };
/** Makes plain web addresses clickable, also when they run over several lines. */
const webLinks = t => ({ provideLinks(y, done) {
  const b = t.buffer.active, n = t.cols; let top = y - 1, text = ''; while (top > 0 && b.getLine(top)?.isWrapped) top--;
  for (let i = top; i === top || b.getLine(i)?.isWrapped; i++) text += (b.getLine(i)?.translateToString(false) || '').padEnd(n);
  const at = i => ({ x: i % n + 1, y: top + Math.floor(i / n) + 1 });
  done([...text.matchAll(/https?:\/\/[^\s"'<>`]+/gi)].map(m => { const url = m[0].replace(/[.,;:!?)\]}]+$/, ''); return { text: url, range: { start: at(m.index), end: at(m.index + url.length - 1) }, activate: visit, hover, leave }; })
    .filter(l => l.range.start.y <= y && l.range.end.y >= y));
} });

L.register('term', { icon: 'term', open(tab, el) {
  let t, fit, ws, dead = false, ended = false, tries = 0; const offs = [], box = h('div.xt', { data: { ask: 'the terminal' }, oncontextmenu: e => { if (/^https?:/i.test(over)) { e.preventDefault(); menu(e, linkMenu(over)); } } }); el.append(box);
  const send = o => { if (ws?.readyState === 1) ws.send(JSON.stringify(o)); };
  const size = () => { if (!t || el.hidden || !el.clientWidth) return; fit.fit(); send({ cols: t.cols, rows: t.rows }); };
  (async () => {
    await load(); if (dead) return;
    t = new window.Terminal({ fontFamily: 'Consolas, "Cascadia Mono", ui-monospace, Menlo, monospace', fontSize: S.settings.font_size || 13, theme: colors(), cursorBlink: true, scrollback: 8000, allowProposedApi: true, linkHandler: { activate: visit, hover, leave } });
    fit = new window.FitAddon.FitAddon(); t.loadAddon(fit); t.open(box); t.registerLinkProvider(webLinks(t)); offs.push(onTheme(() => { t.options.theme = colors(); }), on('settings', () => { t.options.fontSize = S.settings.font_size || 13; size(); }));
    t.onData(d => send({ d })); t.attachCustomKeyEventHandler(e => { if (e.type !== 'keydown' || !e.ctrlKey) return true; if (e.key === 'c' && t.hasSelection()) { navigator.clipboard.writeText(t.getSelection()); t.clearSelection(); return false; } if (e.key === 'v') return false; return !(e.key === 'k' && !e.shiftKey); });
    const dial = () => { ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + via + '/ws/term/' + tab.key); ws.onopen = () => { tries = 0; t.reset(); size(); }; ws.onmessage = e => t.write(e.data); ws.onclose = () => { if (dead) return; if (!S.terms.some(x => x.id === tab.key)) { ended = true; return; } setTimeout(() => !dead && dial(), Math.min(5000, 300 * 2 ** tries++)); }; };
    dial(); const ro = new ResizeObserver(() => requestAnimationFrame(size)); ro.observe(el); offs.push(() => ro.disconnect()); size(); t.focus();
  })();
  return { running: () => !ended, focus: () => t?.focus(), show: () => requestAnimationFrame(size), close() { dead = true; offs.forEach(f => f()); ws?.close(); t?.dispose(); if (!ended) api('terms/' + tab.key, undefined, 'DELETE').catch(() => {}); } };
} });
export async function newTerm(cwd, where = 'down', kind = 'shell', account) { const t = await api('terms', { cwd, kind, account }); S.terms.some(x => x.id === t.id) || S.terms.push(t); return L.open({ kind: 'term', key: t.id, title: t.title }, where); }
