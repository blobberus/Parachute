// What passes between Parachute and the agents of a run, for people to read. Prompts are folded away, and the JSON an agent ends its answer
// with (server/briefs.py), which the run goes by, is set out as text.
import { h, md, put } from './util.js';

const RESULT = /^<run-result kind="(\w+)" title="(.*)">\n([\s\S]*?)\n<\/run-result>/;
/** Whether a message hands the outcome of a run to the chat that suggested it. Its panel shows that already. */
export const told = text => RESULT.test(text);
/** A prompt written by Parachute or by another agent. `r` is the run it belongs to, if the chat is that of an agent. */
export function brief(ev, r) {
  const name = told(ev.text) ? 'The result was handed to this chat, to say what it means' : ev.by === 'you' ? 'What it was asked to do' : `From ${r?.agents[ev.by] ? ev.by : ev.by.replace(/^the /, 'the ')}`;
  const d = h('details.msg.orders', h('summary', name)); d.addEventListener('toggle', () => { if (d.open && d.children.length < 2) d.append(h('pre', ev.text)); }); return d;
}
const title = k => { const t = k.replace(/_/g, ' '); return t[0].toUpperCase() + t.slice(1); }, LEAD = ['name', 'id', 'to', 'claim', 'level', 'a'];
function show(v) {
  if (v === null || typeof v !== 'object') return h('span', typeof v === 'boolean' ? v ? 'yes' : 'no' : String(v));
  if (Array.isArray(v)) return h('ul', v.map(x => h('li', show(x))));
  const all = Object.entries(v).filter(([, x]) => x !== '' && x != null && !(Array.isArray(x) && !x.length)), lead = all.find(([k, x]) => LEAD.includes(k) && typeof x === 'string');
  return h('div', lead && h('b', lead[1]), h('dl', all.filter(x => x !== lead).map(([k, x]) => h('div', h('dt', title(k)), h('dd', show(x))))));
}
/** An agent's answer: its words, then what it decided. While it is being written only the words show. */
export function answer(el, text, o) {
  const at = text.search(/```(json)?\s*\n\s*\{/); if (at < 0) return md(el, text, o); let d;
  try { d = JSON.parse(text.slice(at).replace(/^```\w*\s*/, '').replace(/```\s*$/, '')); } catch { if (!o.live) return md(el, text, o); }
  const words = h('div'); md(words, text.slice(0, at), o); put(el, words, d ? h('div.rdecided', show(d)) : h('p.muted', h('span.spin'), ' writing down its answer'));
}
