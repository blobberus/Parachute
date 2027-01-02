// Slash commands Parachute answers itself: a small menu over the message box, driven by the keyboard or the mouse.
// Everything else that starts with / goes to Claude Code.
import { h, api, guard, toast, num } from './util.js';
import { S, emit, loadLimits, saveSetting, todayOf } from './store.js';
import * as L from './layout.js';
import { openPage, meter } from './panels.js';
import { openAgents } from './agents.js';
import { resumeOrNew, startRun } from './runs.js';
import { parse, pick } from './theme.js';
import { contextView, parallel, handoff } from './chat.js';
import { localChoices, refreshLocal } from './local.js';
import { switchModel } from './cache.js';
import { isClaude, who, laneOf, modelsOf, providerOf, providerItems, loginItems, accounts, alongside, laneName, left } from './providers.js';

export const EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max'];
export const MODES = [['manual', 'Ask first', 'approve edits and commands'], ['acceptEdits', 'Accept edits', 'commands still ask'], ['plan', 'Plan', 'read only until you approve'], ['auto', 'Auto', 'a classifier blocks risky actions']];
const set = (r, k, v) => api('sessions/' + r.id, { [k]: v }, 'PATCH');
/** Empties a chat or brings it back. A server from before an update does not know how. */
export const clearing = (r, what) => 'cleared' in r ? api(`sessions/${r.id}/${what}`, {}) : toast('Restart Parachute first: it was updated.', true);
const modelOf = r => modelsOf(providerOf(r)).find(m => m.value === r.model);
/** Another provider's model may not know the effort the chat had. */
const otherModel = (r, m) => api('sessions/' + r.id, { model: m.value, ...(m.supportedEffortLevels?.length && !m.supportedEffortLevels.includes(r.effort) && { effort: m.supportedEffortLevels.includes('medium') ? 'medium' : m.supportedEffortLevels[0] }) }, 'PATCH');
/** Choices for one chat. Each: {label, hint, on, run} */
export const models = r => !isClaude(r) ? modelsOf(providerOf(r)).map(m => ({ label: m.displayName, hint: m.description, on: m.value === r.model, run: () => otherModel(r, m) })) : (S.catalog.models.length ? S.catalog.models.map(m => [m.value, m.displayName, m.description]) : [['claude-opus-5-5', 'Opus 5.5'], ['opus', 'Opus, newest'], ['sonnet', 'Sonnet'], ['haiku', 'Haiku']]).map(([v, label, hint]) => ({ label, hint, on: v === r.model, run: () => switchModel(r, v, handoff) }));
export const efforts = r => (modelOf(r)?.supportedEffortLevels || (isClaude(r) ? EFFORTS : [])).map(x => ({ label: x, on: x === r.effort, run: () => set(r, 'effort', x) }));
export const modes = r => MODES.filter(([v]) => !r.plain || !/Edits|plan/.test(v)).map(([v, label, hint]) => ({ label, hint, on: v === r.mode, run: () => set(r, 'mode', v) }));

const REACH = [['off', 'Off', 'the chat does not have the tool'], ['ask', 'Ask first', 'you allow each video'], ['auto', 'Auto-approve', 'reads captions without asking']];
/** Web reach in one chat. The setting rules over it, so with that off there is nothing to choose here. */
export const reaches = r => (S.settings.reach || 'off') === 'off' ? [{ label: 'Turn it on in Settings', hint: 'YouTube captions, off by default', run: () => openPage('settings', 'chats') }]
  : REACH.map(([v, label, hint]) => ({ label, hint: v !== 'off' && (r.reach || 'off') === 'off' && r.started && providerOf(r) === 'chatgpt' ? 'ChatGPT takes it only in a new chat' : hint, on: v === (r.reach || 'off'), run: () => set(r, 'reach', v) }));

const FOLDER = { when: r => !r.plain, none: 'A chat without a folder has only the web and what you attach.' };
/** In the order of the menu. A phone shows the first five without scrolling. */
export const COMMANDS = {
  model: { hint: 'switch this chat’s model', before: refreshLocal, items: r => [...(r.provider === 'local' ? [] : models(r)), ...localChoices(r)] },
  effort: { hint: 'how long it thinks', items: efforts },
  redteam: { ...FOLDER, hint: 'two agents argue it, a jury rules', arg: true, run: (r, text) => text ? startRun(r.id, 'redteam', text) : resumeOrNew(r.id, 'redteam') },
  swarm: { ...FOLDER, hint: 'several build it, the best is kept', arg: true, run: (r, text) => text ? startRun(r.id, 'swarm', text) : resumeOrNew(r.id, 'swarm') },
  commands: { hint: 'everything Parachute answers itself', run: () => emit('commands') },
  provider: { hint: 'who answers: Claude, ChatGPT or Gemini (Ctrl+M)', items: r => providerItems(r).filter(Boolean) },
  usage: { hint: 'plan limits and cost', head: r => { const x = S.limits[laneOf(r)], t = todayOf(laneOf(r)); return h('div.sughead', ...(x?.limits || []).map(meter), ...alongside(laneOf(r)).filter(left).map(k => h('small.muted', `${laneName(k)}: ${left(k)}`)), h('small.muted', `This chat ${num(r.totals?.output || 0)} tokens out${t ? `, today ${num(t.output)}` : ''}`)); }, before: () => loadLimits(true),
    items: r => [{ label: 'Open the usage page', run: () => openPage('usage') }, { label: 'What fills this chat’s context', run: () => contextView(r.id) }] },
  agents: { ...FOLDER, hint: 'see, send and stop subagents', run: r => openAgents(r.id) },
  agent: { ...FOLDER, hint: 'send one now: /agent then the job', arg: true, run: async (r, text) => { if (text) await api(`sessions/${r.id}/agents`, { jobs: [{ task: text }] }); openAgents(r.id); if (!text) emit('sendagents', r.id); } },
  parallel: { hint: 'branch this chat and carry on in both', run: r => parallel(r.id) },
  mode: { hint: 'what Claude may do without asking', items: modes },
  account: { hint: 'whose plan answers in this chat', items: r => [...loginItems(r), { label: 'Manage accounts', run: () => openPage('settings', 'accounts') }] },
  tools: { ...FOLDER, hint: 'lean or all tools', items: r => [{ label: 'Lean', hint: 'about 10,000 fewer tokens at the start', on: !!r.lean, run: () => set(r, 'lean', true) }, { label: 'All', hint: 'adds scheduling, worktrees, monitors and more', on: !r.lean, run: () => set(r, 'lean', false) }] },
  reach: { hint: 'read YouTube captions in this chat', items: reaches },
  theme: { hint: 'change the look', items: () => S.themes.map(t => ({ label: parse(t.text).name || t.id, on: t.id === S.settings.theme, run: () => pick(t.id) })) },
  context: { hint: 'what fills the context', run: r => contextView(r.id) },
  clear: { hint: 'empty this chat. /recover brings it back', run: r => clearing(r, 'clear') },
  recover: { hint: 'bring back what /clear took out, until the next message', when: r => r.cleared, none: 'There is nothing to recover: /recover works after /clear, until your next message.', run: r => clearing(r, 'recover') },
  skills: { hint: 'add or turn off skills', run: () => openPage('skills') },
  devices: { hint: 'your phone and other computers', run: () => openPage('devices') },
  settings: { hint: 'defaults, look, accounts', run: () => openPage('settings') },
};

/** Whether a command works in this chat. Without a chat, all of them count. */
export const can = (c, r) => !r || !c.when || !!c.when(r);

/** Suggestions for what is typed, or null when it is not one of ours. ctx: {row, set(text), done()} */
export function slash(text, ctx) {
  const m = text.match(/^\/([\w-]*)(?:\s([\s\S]*))?$/); if (!m) return null;
  const [, name, arg] = m, c = Object.hasOwn(COMMANDS, name) && COMMANDS[name], r = ctx.row();
  if (arg === undefined) return { items: Object.entries(COMMANDS).filter(([k, x]) => k.startsWith(name) && (name || can(x, r))).sort((a, b) => name ? a[0].length - b[0].length : 0).map(([k, x]) => ({ label: '/' + k, hint: can(x, r) ? x.hint : x.none, run: () => { if (!can(x, r)) toast(x.none); else if (x.items || x.arg) ctx.set(`/${k} `); else { ctx.done(); return x.run(r); } } })) };
  if (!c) return null;
  if (!can(c, r)) return { items: [], none: c.none };
  const go = f => () => { ctx.done(); return f(); };
  if (!c.items) return { items: c.arg && !arg.trim() ? [{ label: 'Type the job, then Enter', hint: 'or Enter now for the form', run: go(() => c.run(r, '')) }] : [{ label: `/${name}`, hint: c.hint, run: go(() => c.run(r, arg.trim())) }] };
  const w = arg.trim().toLowerCase(), items = c.items(r).filter(i => !w || (i.label + ' ' + (i.hint || '')).toLowerCase().includes(w)).sort((a, b) => w ? b.label.toLowerCase().startsWith(w) - a.label.toLowerCase().startsWith(w) : 0);
  return { head: c.head?.(r), before: c.before, items: items.length ? items.map(i => ({ ...i, run: go(i.run) })) : [{ label: 'No match', hint: 'Backspace to see all', run: () => ctx.set(`/${name} `) }] };
}
