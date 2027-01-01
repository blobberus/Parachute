// Picking chats in the sidebar and deleting them at once. explorer.js draws the list; here is what can be picked and what becomes of it.
import { $, h, icon, put, ago, dialog, toast, guard, menu, drawer } from './util.js';
import { S, on, emit, myChats, load } from './store.js';
import { gone } from './chat.js';
import { sideOpen, toggleSide } from './explorer.js';

/** Deleting one of these would stop work, so it cannot be picked here. */
const busy = s => s.status === 'waiting' ? 'needs you' : s.status !== 'idle' || s.agents > 0 ? 'working' : '';
/** Left out when several are picked at once. Picked by itself it still goes. */
const kept = s => s.pinned ? 'pinned' : s.queue?.length ? 'messages waiting' : s.autocontinue && s.limit_until > Date.now() / 1000 ? 'goes on by itself' : '';
const chats = n => n === 1 ? '1 chat' : n + ' chats';
const ids = new Set(), free = l => l.filter(s => !busy(s) && !kept(s));
let active = false, going = false, last = '', shown = [];

export const picking = () => active;
export const pickBar = h('div.pickbar', { hidden: true });
/** `first`: the chat this was opened from, already picked. */
export function pickChats(first) {
  if (S.device) return toast('This computer only looks at those chats. Go back to your own to delete some.');
  if (!active) ids.clear(); active = true; last = ''; if (first) ids.add(first);
  document.body.classList.remove('show-files'); if (!sideOpen()) toggleSide(true); emit('picking');
}
export function stopPicking() { if (!active || going) return; active = false; ids.clear(); emit('picking'); }
/** Shift takes everything between this chat and the one pressed before, but for what has to be picked by itself. */
function tick(e, s) {
  const add = !ids.has(s.id), i = shown.findIndex(x => x.id === s.id), j = e.shiftKey ? shown.findIndex(x => x.id === last) : -1, from = j < 0 ? i : j; last = s.id;
  for (const x of [s, ...free(shown.slice(Math.min(from, i), Math.max(from, i) + 1))]) ids[add ? 'add' : 'delete'](x.id);
  emit('picking');
}
/** All of a folder's chats, or none of them once all are picked. */
export function pickGroup(list) { const l = free(list), add = !l.every(s => ids.has(s.id)); for (const s of l) ids[add ? 'add' : 'delete'](s.id); emit('picking'); }
export function pickRow(s) {
  const b = busy(s), yes = ids.has(s.id);
  return h('div.sess.pick', { class: yes ? 'on' : '' }, h('button', { role: 'checkbox', 'aria-checked': String(yes), disabled: !!b || going, title: s.title, data: { fold: s.id }, onclick: e => tick(e, s) }, h('span.box', yes ? '✓' : ''), h('span.t', s.title)), h('small', b || kept(s) || ago(s.updated)));
}
/** Called with the chats in the order they are drawn, before they are. */
/** The bin at the top of the sidebar: open while chats are picked, closed and grey otherwise. */
function drawBin() { const b = $('.topick'); if (!b || b.ariaPressed === String(active)) return; b.ariaPressed = active; b.replaceChildren(icon(active ? 'trashopen' : 'trash')); }
export function drawPicks(list) {
  shown = list; pickBar.hidden = !active; drawBin(); if (!active) return;
  for (const id of ids) { const s = S.sessions.get(id); if (!s || (busy(s) && !going)) ids.delete(id); }          // deleted elsewhere, or at work again
  const since = days => () => { ids.clear(); for (const s of free(shown)) if (!days || s.updated < Date.now() / 1000 - days * 86400) ids.add(s.id); emit('picking'); };
  put(pickBar, h('small.muted', { role: 'status' }, going ? `Deleting, ${ids.size} left` : ids.size ? `${chats(ids.size)} selected` : 'Click the chats to delete'),
    h('div.row', h('button', { disabled: going, onclick: e => menu(e.currentTarget, [{ label: 'All chats', run: since(0) }, { label: 'Not used for a day', run: since(1) }, { label: 'Not used for a week', run: since(7) }, { label: 'Not used for a month', run: since(30) }, null, { label: 'None', run: () => { ids.clear(); emit('picking'); } }]) }, 'Select'),
      h('span.grow'), h('button', { disabled: going, onclick: stopPicking }, 'Cancel'), h('button.primary.bad', { disabled: going || !ids.size, onclick: remove }, 'Delete')));
}
const remove = guard(async () => {
  const todo = [...ids], n = todo.length, full = myChats().length >= 200;                 // the server sends the newest 200: older ones come once these are gone
  if (!n || !await dialog({ title: `Delete ${chats(n)}?`, text: 'Removes Parachute’s record of them. This cannot be undone. The transcripts their programs keep stay until they expire.', ok: `Delete ${chats(n)}`, bad: true })) return;
  let done = 0, left = 0, why = ''; going = true; emit('picking');
  const next = async () => {
    for (let id; (id = todo.pop());) {
      const s = S.sessions.get(id); ids.delete(id); if (!s) continue;
      if (busy(s)) { left++; continue; }                       // it began to work after it was picked
      try { await gone(s); S.sessions.delete(id); localStorage.removeItem('draft-' + id); done++; } catch (e) { left++; why = e.message; }
      emit('picking');
    }
  };
  try { await Promise.all([next(), next(), next(), next()]); } finally { going = false; stopPicking(); emit('rows'); }
  toast(left ? `Deleted ${chats(done)}. ${chats(left)} kept: ${why || 'at work again'}` : `Deleted ${chats(done)}`, !!why);
  if (full) await load();
});
on('pickchats', pickChats); on('account', stopPicking); on('device', stopPicking); on('side', () => { if (drawer() && !sideOpen()) stopPicking(); });
