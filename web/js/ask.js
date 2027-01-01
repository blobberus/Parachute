// Highlight anything, ask about it, or have it rewritten, without spending the main conversation.
import { $, h, api, toast, guard, md, via, ib, usd, num, copy, change, diffView, touch, clearBox } from './util.js';
import { S, emit, on } from './store.js';
import * as L from './layout.js';
import { parallel, currentSession } from './chat.js';

let bar, sel = null;
const cards = new Map();                                // tab id -> the card opened from a highlight in it
const front = () => cards.get(L.activeTab()?.id);
const mark = () => { const r = [...cards.values()].map(c => c._range).filter(Boolean); if (window.Highlight && CSS.highlights) r.length ? CSS.highlights.set('asked', new Highlight(...r)) : CSS.highlights.delete('asked'); };
/** A card belongs to its tab: it hides with it, is back where it was when the tab is, and goes when the tab is closed. */
on('active', () => { const seen = new Set(L.seen().map(t => t.id)); for (const [id, c] of cards) if (!L.viewOf(id)) c._shut(); else if (c.hidden === seen.has(id)) { c.hidden = !c.hidden; if (!c.hidden) c._fit(); } });

/** Streams a quick ask. onText gets the whole answer so far. */
export async function stream(body, onText) {
  const ctl = new AbortController();
  const r = await fetch(via + '/api/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: ctl.signal });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || 'The question failed.');
  const rd = r.body.pipeThrough(new TextDecoderStream()).getReader();
  let buf = '', text = '', cost = null;
  for (;;) {
    const { done, value } = await rd.read(); if (done) break;
    buf += value; const lines = buf.split('\n'); buf = lines.pop();
    for (const l of lines) { const m = JSON.parse(l); if (m.error) throw new Error(m.error); if (m.d) { text += m.d; onText?.(text); } if ('cost' in m) cost = m; }
  }
  return { text, cost };
}

/** Shows the small bar at a highlight. ctx: {text, rect, range, source, sid, context(), edit(newText), path, lines} */
export function offer(ctx) {
  sel = ctx; bar?.remove();
  bar = h('div.askbar', { role: 'toolbar', 'aria-label': 'Highlighted text', onpointerdown: e => e.preventDefault() },
    h('button', { title: 'Ask about it (Ctrl+B). In a chat of its own: Ctrl+Shift+B', onclick: () => openCard(ctx) }, 'Branch'), h('button', { title: 'Explain it (Ctrl+E)', onclick: () => openCard(ctx, 'Explain this.') }, 'Explain'),
    ctx.edit && h('button', { onclick: () => openCard(ctx, null, 'edit') }, 'Rewrite'), h('button', { onclick: () => quote(ctx) }, 'Send to chat'));
  document.body.append(bar);
  const r = ctx.rect;
  if (touch.matches) { bar.classList.add('dock'); return; }      // iOS puts its own menu at the selection
  const y = r.top - bar.offsetHeight - 6;
  bar.style.left = Math.max(8, Math.min(r.left, innerWidth - bar.offsetWidth - 8)) + 'px';
  bar.style.top = (y < 8 ? r.bottom + 6 : y) + 'px';
}
export const dismiss = () => { bar?.remove(); bar = null; };
export function quote(ctx) {
  dismiss();
  emit('quote', { ref: { label: (ctx.path || ctx.source || 'highlight') + (ctx.lines ? ':' + ctx.lines : ''), text: ctx.text } });
}

/** A chat of its own beside this one, about the passage. */
const branch = (ctx, o = {}) => { const sid = ctx.sid || currentSession()?.id || 'new'; return parallel(sid, { cwd: sid === 'new' ? localStorage.getItem('folder') || S.home : undefined, keep: false, passage: ctx.text, source: ctx.lines ? `${ctx.source}, lines ${ctx.lines}` : ctx.source || '', ...o }); };
/** What is highlighted now, if anything. */
export function highlighted() { if (!bar) check(); return bar && sel; }
/** Ctrl+B, Ctrl+E and Ctrl+Shift+B. False when there is nothing to work on. */
export function onHighlight(what) {
  const ctx = highlighted(), card = front();
  if (card && what !== 'explain' && (!ctx || ctx.text === card._text)) { dismiss(); what === 'chat' ? card._chat() : card.querySelector('textarea').focus(); return true; }   // its card is open already
  if (!ctx) return false;
  if (what === 'chat') { dismiss(); guard(branch)(ctx); } else openCard(ctx, what === 'explain' ? 'Explain this.' : null);
  return true;
}

export function openCard(ctx, first, kind = 'explain') {
  const home = ctx.range?.startContainer.parentElement?.closest('.view')?.dataset.tab || L.activeTab()?.id;
  dismiss(); cards.get(home)?._shut();
  const log = h('div.asklog'), history = [];
  let useChat = false, busy = false; const thread = [];
  const input = h('textarea', { rows: 1, 'aria-label': kind === 'edit' ? 'What to change' : 'Your question', placeholder: kind === 'edit' ? 'What should change?' : 'Ask about this passage',
    oninput: () => { input.style.height = 'auto'; input.style.height = input.scrollHeight + 'px'; },
    onkeydown: e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); go(input.value); } e.stopPropagation(); } });
  const foot = h('small.muted', kind === 'edit' ? 'You approve the change before it is applied.' : 'Answered outside the conversation by ' + S.settings.ask_model + '.');
  const deep = ctx.sid && kind !== 'edit' && h('label.check', h('input', { type: 'checkbox', onchange: e => { useChat = e.target.checked; foot.textContent = useChat ? 'Uses the conversation’s context and model. Nothing is added to it.' : 'Answered outside the conversation by ' + S.settings.ask_model + '.'; } }), 'Use this chat’s context');
  const shut = () => { const had = el.contains(document.activeElement); el.remove(); if (cards.get(home) === el) cards.delete(home); mark(); if (had && L.activeTab()?.id === home && !touch.matches) L.viewOf(home)?.focus?.(); };
  const el = h('div.askcard', { role: 'dialog', 'aria-label': kind === 'edit' ? 'Rewrite the highlight' : 'Branch from the highlight' },
    h('div.row', h('strong', kind === 'edit' ? 'Rewrite' : 'Branch'), h('span.grow.src', ctx.lines ? `${ctx.source}, line${/-/.test(ctx.lines) ? 's' : ''} ${ctx.lines}` : ctx.source || ''), ib('x', 'Close', shut)),
    h('blockquote', ctx.text.length > 280 ? ctx.text.slice(0, 280) + '…' : ctx.text), log, h('div.askin', input, ib('up', 'Send', () => go(input.value))), deep, h('div.row', foot, h('span.grow'), h('button', { title: 'Carry on in a full chat beside this one (Ctrl+Shift+B)', onclick: () => el._chat() }, 'Open as parallel chat')));
  cards.set(home, el); el._range = ctx.range; el._shut = shut; mark();
  el._text = ctx.text; el._chat = guard(async () => { if (busy) return toast('Wait for this answer first.'); const draft = input.value.trim(); shut(); await branch(ctx, { keep: useChat, thread, draft }); });
  document.body.append(el);
  el._fit = () => { if (touch.matches) return; const b = el.getBoundingClientRect(), x = Math.max(8, Math.min(b.left, innerWidth - b.width - 8)), y = Math.max(8, Math.min(b.top, innerHeight - b.height - 8)); if (x !== b.left) el.style.left = x + 'px'; if (y !== b.top) { el.style.top = y + 'px'; el.style.bottom = 'auto'; } };      // the window may be smaller by now
  if (!touch.matches) {
    const r = ctx.rect; el.style.left = Math.max(8, Math.min(r.left, innerWidth - el.offsetWidth - 8)) + 'px';
    const below = innerHeight - r.bottom; if (below > 340 || below > r.top) el.style.top = Math.min(r.bottom + 8, innerHeight - 260) + 'px'; else el.style.bottom = innerHeight - r.top + 8 + 'px';
  }
  const go = guard(async question => {
    question = question.trim(); if (!question || busy) return;
    busy = true; clearBox(input); const out = h('div.md.live', h('span.spin')); log.append(h('p.q', question), out);
    try {
      const body = { kind, text: ctx.text, question, source: ctx.source, sid: ctx.sid, account: S.sessions.get(ctx.sid)?.account, history: kind === 'edit' ? [] : history };
      if (kind === 'edit' || !useChat) body.context = ctx.context?.(); if (useChat) body.side = ctx.sid;
      const { text, cost } = await stream(body, t => { kind === 'edit' ? out.textContent = t : md(out, t, { live: true, paths: true }); log.scrollTop = 1e9; });
      if (!el.isConnected) return;
      out.classList.remove('live');
      if (cost) foot.textContent = `${num(cost.output)} tokens out, ${usd(cost.cost)}`;
      thread.push({ q: question, a: text });
      if (kind === 'edit') {
        const next = text.replace(/^```[\w-]*\n([\s\S]*?)\n?```\s*$/, '$1');
        out.replaceWith(h('div', diffView(change(ctx.text, next)), h('div.row.end', h('button', { onclick: () => input.focus() }, 'Try again'),
          h('button.primary', { onclick: guard(async () => { await ctx.edit(next); shut(); toast('Applied. Save to keep it.'); }) }, 'Apply'))));
      } else { history.push({ q: question, a: text }); md(out, text, { paths: true }); out.append(h('div.row', h('button.link', { onclick: () => copy(text) }, 'Copy'), h('button.link', { onclick: () => { shut(); emit('quote', { ref: { label: 'a quick ask', text: `About "${ctx.text.slice(0, 200)}":\n${text}` } }); } }, 'Send answer to chat'))); }
      log.scrollTop = 1e9;
    } catch (e) { out.textContent = e.message; out.classList.add('err'); } finally { busy = false; }
  });
  first ? go(first) : input.focus();
}

// Any element with data-ask is highlightable. data-ask holds the source name.
let timer;
function check() {
  const s = getSelection();
  if (!s.rangeCount || s.isCollapsed || s.anchorNode?.parentElement?.closest('.askcard')) { if (sel && !sel.sticky) dismiss(); return; }
  const n = s.anchorNode.nodeType === 1 ? s.anchorNode : s.anchorNode.parentElement, host = n?.closest('[data-ask]');
  const text = s.toString().trim(); if (!host || !text) return;
  const range = s.getRangeAt(0).cloneRange();
  offer({ text, range, rect: range.getBoundingClientRect(), source: host.dataset.ask, sid: host.dataset.sid, path: host.dataset.path,
    context: () => (n.closest('.msg, section, article') || host).textContent.slice(0, 6000) });
}
document.addEventListener('pointerup', e => { if (!touch.matches && !e.target.closest('.askbar,.askcard')) setTimeout(check, 10); });
document.addEventListener('selectionchange', () => { clearTimeout(timer); timer = setTimeout(() => { if (touch.matches || getSelection().isCollapsed) check(); }, 350); });
// Escape closes the card before the chat under it sees the key, where it would stop Claude. Menus, dialogs and dictation come first.
addEventListener('keydown', e => {
  if (e.key !== 'Escape' || e.isComposing || document.querySelector('dialog[open], .menu, .rec, .guide, .view:not([hidden]) .suggest:not([hidden])')) return;
  const c = [...cards.values()].find(x => x.contains(e.target)) || front(); if (!c || c.hidden) return;
  e.preventDefault(); e.stopImmediatePropagation(); dismiss(); c._shut();
}, true);
addEventListener('keydown', e => { if (e.key === 'Escape') dismiss(); if ((e.ctrlKey || e.metaKey) && e.key === 'i' && bar && sel) { e.preventDefault(); openCard(sel, null, sel.edit ? 'edit' : 'explain'); } });
