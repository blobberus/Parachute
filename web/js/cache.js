// The prompt cache of a chat: warm or expired, what the next message costs, and ways round paying for it.
import { h, api, dialog, num, usd } from './util.js';
import { S } from './store.js';
import * as L from './layout.js';

export const BIG = 1e5;                                  // tokens of context from which a warning pays: `BIG` in saving.py
// API list prices, December 2026: dollars per million tokens of input, and the part of that a read from the cache costs.
// Storing for an hour costs twice the input price. A model that is not here is shown without a price.
const PRICE = { 'claude-fable-5-2': [8, .025], 'claude-opus-5-6': [4, .05], 'claude-opus-5-5': [4, .05], 'claude-opus-5': [5, .1], 'claude-opus-4-8': [5, .1], 'claude-opus-4-7': [5, .1], 'claude-opus-4-6': [5, .1],
  'claude-sonnet-5-6': [2, .05], 'claude-sonnet-5-5': [2, .05], 'claude-sonnet-5': [2, .1], 'claude-sonnet-4-6': [3, .1], 'claude-haiku-5-5': [.1, .1], 'claude-haiku-4-5': [1, .1] };
const known = v => S.catalog.models.find(m => m.value === v);
const full = v => (known(v)?.resolvedModel || v || '').split('[')[0];
const nameOf = v => v === 'default' && known(v)?.description?.split(' · ')[0] || known(v)?.displayName || v;
function price(model, tokens) { const id = full(model), p = PRICE[id]; return p && (id === 'claude-haiku-5-5' && tokens > 1e5 ? [.5, p[1]] : p); }
/** Dollars for storing this much context again, or for reading it. Null for a model without a known price. */
export const storing = (model, tokens) => { const p = price(model, tokens); return p ? tokens * p[0] * 2 / 1e6 : null; };
const reading = (model, tokens) => { const p = price(model, tokens); return p ? tokens * p[0] * p[1] / 1e6 : null; };
const about = d => d === null ? '' : `, about ${usd(d)}`;

/** What is known of a chat's cache: {warm, left (minutes), text, tip}, or null before its first message or from an older server. */
export function cacheOf(r) {
  if (!r?.called || r.provider && r.provider !== 'claude' || !('cache_ttl' in r) || !r.context) return null;
  const left = r.cached ? Math.ceil((r.cached + r.cache_ttl - Date.now() / 1000) / 60) : 0, again = `${num(r.context)} tokens${about(storing(r.model, r.context))} at API list prices`;
  if (r.compacted) return { warm: false, small: true, left: 0, text: `compacted, ~${num(r.context)} next`, tip: `This chat was compacted. The next message stores what is left of it: ${again}.` };
  if (left > 0) return { warm: true, left, text: `cache ${left} min`, tip: `The cache of this chat is warm for ${left} more minute${left > 1 ? 's' : ''}, so the next message reads ${num(r.context)} tokens from it cheaply. Every message starts the time again.` };
  return { warm: false, left: 0, text: `expired, ~${num(r.context)} next`, tip: `The cache of this chat has expired. The next message stores the whole context again: ${again}.` };
}
const open = s => { S.sessions.set(s.id, s); return L.open({ kind: 'chat', key: s.id, title: s.title }, 'here'); };
/** A new chat that starts from the summary written while the cache was warm. `draft` goes along. */
export async function fromSummary(r, { model, draft } = {}) {
  const s = await api(`sessions/${r.id}/fresh`, model ? { model } : {}); if (draft) localStorage.setItem('draft-' + s.id, draft); return open(s);
}
/** Changes the model. In a big chat it first says what that costs and offers a new chat. `handoff` writes one with this chat's context. */
export async function switchModel(r, v, handoff) {
  const set = () => api('sessions/' + r.id, { model: v }, 'PATCH');
  if (r.provider && r.provider !== 'claude') return set();
  if (full(v) === full(r.model) || !r.started || !(r.context >= BIG) || r.compacted) return set();
  const c = cacheOf(r), warm = !c || c.warm, to = nameOf(v), size = num(r.context), read = reading(r.model, r.context), ready = r.summary_at > 0;
  const text = (warm ? `Each model has its own cache, so the next message stores this chat’s ${size} tokens again for ${to}${about(storing(v, r.context))} at API list prices. ${nameOf(r.model)} would read them from its cache${read === null ? '' : ` for about ${usd(read)}`}.`
    : `This chat’s cache has expired, so the next message stores its ${size} tokens again on any model${about(storing(v, r.context)).replace('about', `on ${to} about`)} at API list prices.`)
    + (ready ? ' A new chat can start from the summary of this one instead.' : warm ? ' A new chat can start from a handoff instead, which is written from the warm cache.' : ' A new chat starts empty, in the same folder.');
  const a = await dialog({ title: `Switch this chat to ${to}?`, text, ok: 'Switch here', also: `New chat with ${to}` });
  if (a === 'also') return ready ? fromSummary(r, { model: v }) : warm ? handoff(r.id, v) : open(await api('sessions', { cwd: r.cwd, account: r.account, model: v, effort: r.effort, mode: r.mode, lean: !!r.lean, reach: r.reach }));
  if (a) return set();
}
