// A chat that needs an answer while it is out of sight: a notice that stays until it is dealt with.
import { $, h, icon, guard } from './util.js';
import { S, on, mine } from './store.js';
import * as L from './layout.js';
import { useAccount } from './chat.js';
import { known } from './runs.js';

const shown = new Map(), from = new Map();            // chat id -> its notice, and the agent that asked
export const inSight = sid => { const t = L.allTabs().find(t => t.kind === 'chat' && t.key === sid); return !!t && !!document.querySelector(`.view[data-tab="${t.id}"]:not([hidden])`); };
const show = async s => { if (!mine(s)) await useAccount(s.account); if (mine(s)) L.open({ kind: 'chat', key: s.id, title: s.title }); };
/** An agent of a run asks in the chat of that run too (`asked` in runpanel.js). */
const seen = s => inSight(s.id) || !!s.run && inSight(known.get(s.run)?.chat);
const where = s => mine(s) ? '' : ` on ${S.settings.accounts.find(a => a.id === s.account)?.name}`;
function draw() {
  for (const [sid, el] of shown) if (S.sessions.get(sid)?.status !== 'waiting' || seen(S.sessions.get(sid))) { el.remove(); shown.delete(sid); }
  for (const s of S.sessions.values()) if (s.status === 'waiting' && !shown.has(s.id) && !seen(s)) {
    const el = h('button.toast.ask', { onclick: guard(() => show(S.sessions.get(s.id) || s)) }, icon('chat'), h('span', `${from.get(s.id) ? 'An agent in ' : ''}“${s.title.length > 44 ? s.title.slice(0, 42).trim() + '…' : s.title}”${where(s)} needs your answer`), h('b', 'Show'));
    shown.set(s.id, el); $('#toasts').append(el);
  }
}
on('perm', m => { from.set(m.sid, !!m.perm.agent); window.pywebview?.api?.attention?.(); draw(); });
for (const c of ['rows', 'status', 'active', 'runnow']) on(c, draw);
on('account', () => { shown.forEach(e => e.remove()); shown.clear(); draw(); });       // the account's name may be needed now, or no longer
