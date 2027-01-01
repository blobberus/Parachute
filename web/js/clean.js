// Picking many chats and deleting them at once.
import { h, put, base, ago, dialog, toast, guard } from './util.js';
import { S, on, emit, myChats, load } from './store.js';
import { gone } from './chat.js';

/** Deleting one of these would stop work, so it cannot be picked here. */
const busy = s => s.status === 'waiting' ? 'needs you' : s.status !== 'idle' || s.agents > 0 ? 'working' : '';
/** Left out of "Select all". A tick by hand still takes it. */
const kept = s => s.pinned ? 'pinned' : s.queue?.length ? 'messages waiting' : s.autocontinue && s.limit_until > Date.now() / 1000 ? 'goes on by itself' : '';
const chats = n => n === 1 ? '1 chat' : n + ' chats';

/** `first`: the chat this was opened from, already picked. */
export function pickChats(first) {
  const picked = new Set(first ? [first] : []), full = myChats().length >= 200;                 // the server sends the newest 200: older ones come once these are gone
  let shown = [], last = -1, going = false, q = 0;
  const find = h('input', { type: 'search', placeholder: 'Filter by name or folder', 'aria-label': 'Filter', oninput: () => draw() });
  const age = h('select', { 'aria-label': 'Last used', onchange: () => draw() }, [[0, 'Any age'], [1, 'Not used for a day'], [7, 'Not used for a week'], [30, 'Not used for a month']].map(([v, n]) => h('option', { value: v }, n)));
  const list = h('div.flist.picks'), all = h('button', { onclick: () => { const on = !every(); for (const s of free()) picked[on ? 'add' : 'delete'](s.id); draw(); } });
  const count = h('small.muted.grow', { role: 'status' }), del = h('button.primary.bad', { onclick: () => remove() });
  const d = h('dialog.wide', h('h2', 'Delete chats'), h('div.row.pickby', find, age), list, h('div.row', all, count), h('div.row.end', h('button', { onclick: () => d.close() }, 'Close'), del));
  const free = () => shown.filter(s => !busy(s) && !kept(s)), every = () => free().length > 0 && free().every(s => picked.has(s.id));
  function foot() {
    const out = [...picked].filter(id => !shown.some(s => s.id === id)).length;
    all.textContent = every() ? 'Select none' : 'Select all'; all.disabled = going || !free().length;
    count.textContent = going ? `Deleting, ${picked.size} left` : picked.size ? `${picked.size} selected${out ? `, ${out} of them not in view` : ''}` : '';
    del.textContent = picked.size ? `Delete ${chats(picked.size)}` : 'Delete'; del.disabled = going || !picked.size;
  }
  /** Shift takes everything between this row and the one pressed before, but for what has to be ticked by itself. */
  const tick = (e, i) => {
    const on = e.target.checked, from = e.shiftKey && last >= 0 ? last : i; last = i;
    for (const s of shown.slice(Math.min(from, i), Math.max(from, i) + 1)) if (!busy(s) && (s === shown[i] || !kept(s))) picked[on ? 'add' : 'delete'](s.id);
    for (const b of list.querySelectorAll('input')) b.checked = picked.has(b.dataset.id);
    foot();
  };
  function draw() {
    const w = find.value.trim().toLowerCase(), old = Date.now() / 1000 - age.value * 86400, y = list.scrollTop, at = list.contains(document.activeElement) && document.activeElement.dataset.id, was = shown.map(s => s.id).join();
    for (const id of picked) { const s = S.sessions.get(id); if (!s || busy(s)) picked.delete(id); }          // deleted elsewhere, or at work again
    shown = myChats().filter(s => (!+age.value || s.updated < old) && (s.title + ' ' + s.cwd).toLowerCase().includes(w)).sort((a, b) => b.updated - a.updated);
    if (shown.map(s => s.id).join() !== was) last = -1;
    put(list, shown.length ? shown.map((s, i) => { const b = busy(s), k = kept(s); return h('label', { class: b ? 'off' : '', title: s.cwd }, h('input', { type: 'checkbox', checked: picked.has(s.id), disabled: !!b || going, data: { id: s.id }, onclick: e => tick(e, i) }),
      h('span', h('span', s.title), h('small.muted', `${base(s.cwd)}, ${ago(s.updated)}`)), b || k ? h('small', { class: b ? 'low' : 'muted' }, b || k) : null); }) : h('p.muted', 'No chats match.'));
    list.scrollTop = y; if (at) list.querySelector(`[data-id="${at}"]`)?.focus({ preventScroll: true });
    foot();
  }
  const remove = guard(async () => {
    const ids = [...picked], n = ids.length;
    if (!await dialog({ title: `Delete ${chats(n)}?`, text: 'Removes Parachute’s record of them. This cannot be undone. The transcripts their programs keep stay until they expire.', ok: `Delete ${chats(n)}`, bad: true })) return;
    let done = 0, left = 0, why = ''; going = true; draw();
    const next = async () => {
      for (let id; (id = ids.pop());) {
        const s = S.sessions.get(id); picked.delete(id); if (!s) continue;
        if (busy(s)) { left++; continue; }                       // it began to work after it was picked
        try { await gone(s); S.sessions.delete(id); localStorage.removeItem('draft-' + id); done++; } catch (e) { left++; why = e.message; }
        foot();
      }
    };
    await Promise.all([next(), next(), next(), next()]); going = false; emit('rows');
    toast(left ? `Deleted ${chats(done)}. ${chats(left)} kept: ${why || 'at work again'}` : `Deleted ${chats(done)}`, !!why);
    if (full) await load(); if (left || myChats().length) draw(); else d.close();
  });
  const soon = () => { cancelAnimationFrame(q); q = requestAnimationFrame(draw); }, offs = [on('rows', soon), on('status', soon)];
  d.onclose = () => { offs.forEach(f => f()); cancelAnimationFrame(q); d.remove(); }; document.body.append(d); draw(); d.showModal();
}
on('pickchats', pickChats);
