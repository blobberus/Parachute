// Monaco, loaded the first time code is opened. Phones get a light reader with a plain editor.
import { h, highlight, touch, put } from './util.js';
import { onTheme, T, mix } from './theme.js';
import { S, on } from './store.js';

let ready;
export function monacoReady() {
  return ready ||= new Promise((res, rej) => {
    const s = h('script', { src: '/vendor/monaco/vs/loader.js' });
    s.onerror = () => rej(new Error('The editor did not load. Run install.ps1 again.'));
    s.onload = () => { window.require.config({ paths: { vs: '/vendor/monaco/vs' } }); window.require(['vs/editor/editor.main'], () => { onTheme(paint); res(window.monaco); }, rej); };
    document.head.append(s);
  });
}
function paint() {
  const v = T.v, c = x => x.slice(1), m = window.monaco; if (!m) return;
  m.editor.defineTheme('parachute', { base: T.dark ? 'vs-dark' : 'vs', inherit: true, rules: [
    { token: '', foreground: c(v.fg) }, { token: 'comment', foreground: c(v.muted), fontStyle: 'italic' }, { token: 'keyword', foreground: c(v.pink) }, { token: 'string', foreground: c(v.green) },
    { token: 'number', foreground: c(v.yellow) }, { token: 'type', foreground: c(v.blue) }, { token: 'function', foreground: c(v.blue) }, { token: 'tag', foreground: c(v.pink) }, { token: 'attribute.name', foreground: c(v.yellow) },
    { token: 'attribute.value', foreground: c(v.green) }, { token: 'regexp', foreground: c(v.red) }, { token: 'delimiter', foreground: c(v.muted) }, { token: 'variable', foreground: c(v.fg) }, { token: 'constant', foreground: c(v.yellow) }, { token: 'annotation', foreground: c(v.teal) } ],
  colors: { 'editor.background': v.bg, 'editor.foreground': v.fg, 'editorCursor.foreground': v.cursor, 'editor.selectionBackground': v.sel, 'editor.lineHighlightBackground': v.raised, 'editor.lineHighlightBorder': '#00000000', 'editorLineNumber.foreground': mix(v.bg, v.fg, .38),
    'editorLineNumber.activeForeground': v['accent-text'], 'editorIndentGuide.background1': v.rule, 'editorIndentGuide.activeBackground1': v.control, 'editorWidget.background': v.raised, 'editorWidget.border': v.edge, 'editorGutter.background': v.bg, 'minimap.background': v.bg,
    'scrollbarSlider.background': v.control + '66', 'scrollbarSlider.hoverBackground': v.control + '99', 'input.background': v.bg, 'input.border': v.control, focusBorder: v.accent, 'list.hoverBackground': v.hover, 'list.activeSelectionBackground': v.active, 'editorSuggestWidget.background': v.raised, 'editorSuggestWidget.selectedBackground': v.active } });
  m.editor.setTheme('parachute');
}

/** Returns {value(), set(text), reveal(line), onChange(fn), onSelect(fn), replace(sel, text), layout(), focus(), dispose()} */
export async function codeView(el, { text, path, line, readOnly }) {
  if (touch.matches) return lite(el, { text, path, line });
  const m = await monacoReady(); if (!el.isConnected) return null;
  const uri = m.Uri.file(path); m.editor.getModel(uri)?.dispose();
  const model = m.editor.createModel(text, undefined, uri);
  const ed = m.editor.create(el, { model, readOnly, theme: 'parachute', fontFamily: 'Consolas, "Cascadia Mono", ui-monospace, Menlo, monospace', fontSize: S.settings.font_size || 13, lineHeight: 1.5, minimap: { enabled: false }, automaticLayout: true, scrollBeyondLastLine: false,
    smoothScrolling: true, cursorSmoothCaretAnimation: 'off', cursorStyle: 'line', renderLineHighlight: 'all', padding: { top: 8, bottom: 8 }, lineNumbersMinChars: 4, folding: true, fixedOverflowWidgets: true, contextmenu: true, wordWrap: /\.(md|txt|markdown)$/i.test(path) ? 'on' : 'off', unicodeHighlight: { ambiguousCharacters: false } });
  const off = on('settings', () => ed.updateOptions({ fontSize: S.settings.font_size || 13 }));
  const api = {
    editor: ed, value: () => model.getValue(), set: t => { const p = ed.getPosition(); model.setValue(t); if (p) ed.setPosition(p); }, layout: () => ed.layout(), focus: () => ed.focus(),
    reveal: l => { if (l) { ed.revealLineInCenter(l); ed.setPosition({ lineNumber: l, column: 1 }); } }, onChange: f => model.onDidChangeContent(f), key: (k, f) => ed.addCommand(k, f),
    onSelect: f => {
      let t; const go = () => { let s = ed.getSelection(); if (!s) return; if (s.endColumn === 1 && s.endLineNumber > s.startLineNumber) s = new m.Selection(s.startLineNumber, s.startColumn, s.endLineNumber - 1, model.getLineMaxColumn(s.endLineNumber - 1)); const x = model.getValueInRange(s); if (!x.trim()) return f(null); const p = ed.getScrolledVisiblePosition(s.getStartPosition()), q = ed.getScrolledVisiblePosition(s.getEndPosition()), b = el.getBoundingClientRect(); if (!p && !q) return; const top = b.top + Math.max(0, (p || q).top); f({ text: x, sel: s, lines: s.startLineNumber === s.endLineNumber ? '' + s.startLineNumber : `${s.startLineNumber}-${s.endLineNumber}`, rect: { left: b.left + (p || q).left, top, bottom: Math.min(b.bottom, q ? b.top + q.top + q.height : top + 20) }, context: model.getValueInRange(new m.Range(Math.max(1, s.startLineNumber - 40), 1, s.endLineNumber + 40, 1)) }); };
      ed.onDidChangeCursorSelection(() => { clearTimeout(t); t = setTimeout(go, 220); });
    },
    replace: (s, t, was) => { if (model.getValueInRange(s) !== was) throw new Error('The highlighted text changed since you asked. Highlight it again.'); ed.pushUndoStop(); ed.executeEdits('parachute', [{ range: s, text: model.getEOL() === '\r\n' ? t.replace(/\r?\n/g, '\r\n') : t }]); ed.pushUndoStop(); },
    dispose: () => { off(); ed.dispose(); model.dispose(); },
  };
  api.reveal(line); return api;
}

const LANG = { js: 'javascript', mjs: 'javascript', ts: 'typescript', tsx: 'typescript', py: 'python', md: 'markdown', sh: 'bash', ps1: 'powershell', yml: 'yaml', html: 'xml', htm: 'xml', rs: 'rust', cs: 'csharp', rb: 'ruby', kt: 'kotlin', h: 'c', hpp: 'cpp' };
/** Phone: numbered lines to read and highlight, a textarea to edit. */
function lite(el, { text, path, line }) {
  let cur = text, sel, change = () => {}, editing = false;
  const code = h('div.lite', { data: { path } }), ta = h('textarea.litein', { hidden: true, spellcheck: false, autocapitalize: 'off', oninput: () => { cur = ta.value; change(); } });
  const draw = () => {
    const ext = path.split('.').pop().toLowerCase(), html = cur.length < 200000 ? highlight(cur, LANG[ext] || ext) : null;
    const pre = h('pre'), nums = h('pre.nums', { 'aria-hidden': 'true' }, cur.split('\n').map((_, i) => i + 1).join('\n'));
    if (html) pre.innerHTML = html; else pre.textContent = cur; put(code, nums, pre);
  };
  el.append(code, ta); draw();
  const lineAt = (n, o) => { const r = document.createRange(); r.selectNodeContents(code.lastChild); r.setEnd(n, o); return r.toString(); };
  document.addEventListener('selectionchange', watch); let t;
  function watch() { clearTimeout(t); t = setTimeout(() => { const s = getSelection(); if (!s.rangeCount || s.isCollapsed || !code.lastChild.contains(s.anchorNode) || !code.lastChild.contains(s.focusNode)) return; const r = s.getRangeAt(0), a = lineAt(r.startContainer, r.startOffset).length, x = r.toString(), l1 = cur.slice(0, a).split('\n').length, l2 = l1 + x.split('\n').length - 1; sel?.({ text: x, sel: [a, a + x.length], lines: l1 === l2 ? '' + l1 : `${l1}-${l2}`, rect: r.getBoundingClientRect(), range: r.cloneRange(), context: cur.slice(Math.max(0, a - 3000), a + x.length + 3000) }); }, 350); }
  const api = { value: () => cur, set: x => { cur = x; ta.value = x; draw(); }, layout() {}, focus() {}, key() {}, onChange: f => { change = f; }, onSelect: f => { sel = f; }, dispose: () => document.removeEventListener('selectionchange', watch),
    reveal: l => { if (l) setTimeout(() => { el.scrollTop = Math.max(0, (l - 4) * parseFloat(getComputedStyle(code).lineHeight)); }); },
    replace: ([a, b], x, was) => { if (cur.slice(a, b) !== was) throw new Error('The text changed since you asked.'); api.set(cur.slice(0, a) + x + cur.slice(b)); change(); },
    toggle: () => { editing = !editing; if (editing) ta.value = cur; else draw(); ta.hidden = !editing; code.hidden = editing; return editing; } };
  api.reveal(line); return api;
}
