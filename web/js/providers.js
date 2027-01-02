// Who answers in a chat: Claude, ChatGPT or Gemini, each with its own accounts. The server's half is server/providers.py.
import { api, dialog, guard, menu, toast } from './util.js';
import { S, emit } from './store.js';
import * as L from './layout.js';
import { openPage } from './panels.js';
import { pickAccount } from './chat.js';

const ONLY = { claude: { name: 'Claude', models: [], ready: true } };                  // all that a server from before knows
const all = () => S.providers || ONLY;
export const ready = () => Object.keys(all()).filter(p => all()[p].ready);
export const providerOf = r => r?.provider || 'claude';
export const isClaude = r => providerOf(r) === 'claude';
export const nameOf = p => p === 'local' ? 'Local' : all()[p]?.name || 'Claude';
/** Who writes in this chat, for the words around it. */
export const who = r => nameOf(providerOf(r));
export const modelsOf = p => p === 'local' ? (S.local?.models || []).map(m => ({ value: m.id, displayName: m.name })) : p === 'claude' ? S.catalog.models : all()[p]?.models || [];
export const logins = p => S.settings.logins?.[p] || [];
export const accounts = () => S.settings.accounts;
/** Where a chat's limits and usage are kept: its Claude account, or "chatgpt:login". */
export const laneOf = r => isClaude(r) ? r?.account || S.settings.account : `${r.provider}:${r.login}`;
/** The name of such a place: "Work", or "ChatGPT: Work". */
export const laneName = k => { const [p, id] = k.split(':'); return p === 'local' ? 'Local' : id ? `${nameOf(p)}: ${logins(p).find(x => x.id === id)?.name || 'removed account'}` : S.settings.accounts.find(a => a.id === k)?.name || 'Removed account'; };
/** The same with its provider always named: "Claude: Work". */
export const planOf = k => k.includes(':') ? laneName(k) : 'Claude: ' + laneName(k);
/** Every such place: Claude's accounts, then those of the other providers. */
export const lanes = () => [...S.settings.accounts.map(a => a.id), ...Object.keys(S.limits).filter(k => k.includes(':'))];
/** The places besides `id` whose limits matter now: none, unless chats of two or more providers are at work at once. */
export function alongside(id) {
  const at = [...S.sessions.values()].filter(s => s.status !== 'idle' || s.agents > 0);
  return new Set(at.map(providerOf)).size < 2 ? [] : lanes().filter(k => k !== id && S.limits[k] && at.some(s => laneOf(s) === k));
}
/** A plan as its maker calls it, with a capital: "plus" is Plus. */
export const planName = s => s ? s[0].toUpperCase() + s.slice(1) : '';
export const limitedUntil = r => r?.limit_until * 1000 > Date.now() ? r.limit_until * 1000 : 0;

/** What a provider starts with, from Settings or else its own choice. */
export function usual(p) {
  if (p === 'claude') return { model: S.settings.model, effort: S.settings.effort };
  const ms = modelsOf(p), mine = S.settings.models?.[p] || {}, m = ms.find(x => x.value === mine.model) || ms.find(x => x.default) || ms[0];
  return { ...(m && { model: m.value }), ...(mine.effort && { effort: mine.effort }) };
}
const change = (r, to) => api('sessions/' + r.id, to, 'PATCH');
const setup = () => openPage('settings', 'accounts');
/** Has another provider answer from the next message on. While a reply is being written it waits for its end. */
export const turnTo = (r, p, to = {}) => all()[p]?.ready ? change(r, { provider: p, ...to }) : setup();

/** Gemini cannot be kept away from files, so it does not answer in a chat without a folder. */
const fits = (r, p) => !r.plain || p !== 'gemini';
export const providerItems = r => [...Object.keys(all()).filter(p => fits(r, p)).map(p => ({ label: nameOf(p), hint: all()[p].ready ? modelsOf(p).find(m => m.value === usual(p).model)?.displayName.replace(' (recommended)', '') : 'sign in first', on: p === providerOf(r), run: () => turnTo(r, p) })),
  S.providers && null, S.providers && { label: 'At a usage limit, go on with', hint: r.fallback ? wayName(r.fallback, r) : 'nothing set', run: () => pickWay(r) }].filter(x => x !== undefined);
/** Ctrl+M: the default model of the next provider, for this chat. */
export const nextProvider = guard(async r => {
  if (!r) return toast('Open a chat first.');
  if (!S.providers) return toast('Restart Parachute to use other providers.');
  const list = ready().filter(p => fits(r, p)), now = r.then?.provider || providerOf(r);
  if (!list.length || list.length < 2 && now !== 'local') return toast(r.plain && ready().length > 1 ? 'Of those signed in, only Claude can answer in a chat without a folder.' : 'Only Claude is signed in. Add ChatGPT or Gemini under Settings, Accounts.');
  const p = list[(list.indexOf(now) + 1) % list.length]; await change(r, { provider: p, ...usual(p) });
});
/** Ctrl+S in a chat of another provider: its next account. */
export const nextLogin = guard(async r => {
  const p = providerOf(r), list = logins(p), i = list.findIndex(x => x.id === (r.then?.login || r.login)), rest = [...list.slice(i + 1), ...list.slice(0, i)];
  if (!rest.length) return all()[p].single ? toast(`${nameOf(p)} has one account here: its sign-in is shared by all of Windows.`) : emit('addlogin', p);
  const state = await api('logins'), next = rest.find(x => state.some(y => y.provider === p && y.id === x.id && y.signed_in));
  if (!next) { toast(`No other ${nameOf(p)} account is signed in.`); return setup(); }
  await change(r, { login: next.id }); toast(`This chat is now on ${nameOf(p)}: ${next.name}`);
});
/** The accounts that can answer in a chat, as a menu. */
export const loginItems = r => isClaude(r) ? accounts().map(a => ({ label: a.name, hint: left(a.id), on: a.id === r.account, run: () => pickAccount(a.id, r) })) : logins(providerOf(r)).map(x => ({ label: x.name, hint: left(`${r.provider}:${x.id}`), on: x.id === r.login, run: () => change(r, { login: x.id }) }));
/** The limits of a place in short: "5-hour 12%, Weekly 40%". */
export const left = k => (S.limits[k]?.limits || []).slice(0, 2).map(l => `${l.name} ${Math.round(l.used)}%`).join(', ');
const words = s => s.toLowerCase().match(/[a-z0-9.+-]+/g) || [];
/** The one bar of the minimized usage box: the shortest window (Claude's 5-hour) among those that count for the chat's model. `limits` come shortest first (`sortLimits` in store.js); of several with that window, the highest used. */
export function topLimit(limits, r) {
  if (!limits?.length) return null;
  if (limits.length === 1) return limits[0];
  const m = r ? `${modelsOf(providerOf(r)).find(x => x.value === r.model)?.displayName || ''} ${r.model || ''}`.toLowerCase().trim() : '';
  const match = s => { const w = words(s); return !!w.length && w.every(x => m.includes(x)); };
  const fits = l => {
    const [, scope] = l.name.split(', ');
    if (scope) return !m || match(scope);
    return !m || /^(5-hour|weekly|\d+-day|\d+-hour|limit)$/i.test(l.name) || match(l.name);
  };
  const pool = limits.filter(fits), pick = pool.length ? pool : limits;
  const span = l => l.name.split(', ')[0];
  return pick.filter(l => span(l) === span(pick[0])).reduce((a, b) => b.used > a.used ? b : a);
}

// ---- going on elsewhere when a limit stops a chat
/** Every other place this chat could go on, the least used first: other providers before other Claude accounts. */
function ways(r) {
  const used = k => Math.max(0, ...(S.limits[k]?.limits || []).map(l => l.used)), out = [];
  for (const p of ready()) if (p !== 'claude' && fits(r, p)) for (const x of logins(p)) { const k = `${p}:${x.id}`; if (k !== laneOf(r) && (S.limits[k] || x === logins(p)[0])) out.push({ to: { ...(p !== r.provider && { provider: p }), login: x.id }, k }); }
  for (const a of S.settings.accounts) if (a.id !== laneOf(r)) out.push({ to: { ...(!isClaude(r) && { provider: 'claude' }), ...(a.id !== r.account && { account: a.id }) }, k: a.id });
  return out.filter(x => Object.keys(x.to).length).sort((a, b) => used(a.k) - used(b.k)).map(x => ({ ...x, name: x.k.includes(':') ? logins(x.k.split(':')[0]).length > 1 ? laneName(x.k) : nameOf(x.k.split(':')[0]) : S.settings.accounts.length > 1 ? 'Claude: ' + laneName(x.k) : 'Claude' }));
}
export const wayName = (to, r) => { const p = to.provider || providerOf(r); return p === 'claude' ? to.account ? 'Claude: ' + laneName(to.account) : 'Claude' : to.login ? laneName(`${p}:${to.login}`) : nameOf(p); };
const goOn = (r, to) => change(r, { ...to, go: true });
export const waysOn = r => ways(r).map(w => ({ label: w.name, hint: left(w.k), run: () => goOn(r, w.to) }));
const pickWay = async r => {
  const w = ways(r); if (!w.length) return setup();
  const names = ['Nothing: wait for the limit', ...w.map(x => x.name)], now = r.fallback ? wayName(r.fallback, r) : '';
  menu(document.querySelector(`[data-provider="${r.id}"]`) || document.body, names.map((n, i) => ({ label: n, on: i ? n === now : !now, hint: i ? left(w[i - 1].k) : '', run: () => change(r, { fallback: i ? w[i - 1].to : null }) })));
};
/** Asks before a maker's installer runs, and says which command that is. */
export const mayInstall = p => dialog({ title: `Install ${nameOf(p)}’s program?`, text: `Parachute talks to ${nameOf(p)} through its maker’s own program, which is not on this computer yet. A terminal opens and runs: ${all()[p].install}`, ok: 'Install' });
