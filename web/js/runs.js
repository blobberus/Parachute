// Red teams and swarms: setting one up, its plan before it starts, the map of its agents, and what came out. The server's half is server/runs.py.
import { h, api, put, ib, icon, md, menu, toast, guard, num, ago, base, dialog, diffView, every, q } from './util.js';
import { S, on, emit } from './store.js';
import * as L from './layout.js';
import { KINDS, shape } from './agents.js';
import { nameOf, modelsOf, ready, providerOf } from './providers.js';

export const NAMES = { redteam: 'Red team', swarm: 'Swarm' };
const ABOUT = { redteam: 'Two agents argue it from opposite sides, with evidence. A jury that took no part rules on each claim.', swarm: 'Several agents build it separately, each in a private copy. Checks and judges find the best version, and you decide whether to use it.' };
const STATE = { working: 'working', review: 'waiting for you to start it', paused: 'paused', stopped: 'stopped', done: 'finished' };
const RULED = { proven: ['✓', 'ok'], refuted: ['✗', 'bad'], open: ['?', ''] };
const calm = matchMedia('(prefers-reduced-motion: reduce)'), FLY = 1400;
const ns = (t, a) => { const e = document.createElementNS('http://www.w3.org/2000/svg', t); for (const k in a) e.setAttribute(k, a[k]); return e; };
const secs = s => s < 60 ? Math.max(0, Math.round(s)) + 's' : s < 3600 ? Math.floor(s / 60) + 'm ' + Math.round(s % 60) + 's' : Math.floor(s / 3600) + 'h ' + Math.round(s % 3600 / 60) + 'm';
const many = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`;

export const openRun = (id, title, where = 'side') => L.open({ kind: 'run', key: id, title: title || 'Run' }, where);
export const openForm = (sid, kind, where = 'side') => L.open({ kind: 'runform', key: sid + ':' + kind, title: NAMES[kind] }, where);
/** Sets one up at once: /redteam or /swarm with a task behind it. */
export async function startRun(sid, kind, task, more = {}) { const r = await api(`sessions/${sid}/runs`, { kind, task, ...more }); openRun(r.id, NAMES[kind]); return r; }
/** /redteam or /swarm alone: back to the one under way, or the form for a new one. */
export async function showRun(sid, kind) { const x = (await api(`sessions/${sid}/runs`)).runs.find(x => x.kind === kind && ['working', 'review', 'paused'].includes(x.state)); return x ? openRun(x.id, x.title) : openForm(sid, kind); }

/** Everyone in a run, those still to come included: these are `planned`. */
function seats(r) {
  const have = Object.values(r.agents), c = r.cast || {}, o = r.options, p = r.plan || {}; if (r.state === 'done') return have;
  const soon = (name, role, col, who, job = '') => ({ name, role, col, job, provider: (who || r.base).provider, model: (who || r.base).model, status: 'waiting', tokens: 0, planned: true });
  const built = p.builders || Array.from({ length: o.builders || 0 }, (_, n) => ({ name: `Builder ${n + 1}` }));
  const all = r.kind === 'redteam' ? [...(p.sides || [{ name: 'One side' }, { name: 'The other side' }]).map((s, n) => soon(s.name, 'side', 1, c['AB'[n]], s.goal)), ...(o.jury === 'fresh' ? c.Jury || [] : []).map((w, n) => soon(`Juror ${n + 1}`, 'jury', 2, w, 'Rules on each claim'))]
    : [...built.map(b => soon(b.name, 'builder', 1, c[b.name], b.approach)), ...(o.checker ? built : []).map(b => soon('Checker of ' + b.name, 'checker', 2, c.Checker)), ...(c.Judges || []).map((w, n) => soon(`Judge ${n + 1}`, 'jury', 3, w))];
  return [...have, ...all.filter(x => !have.some(a => a.name === x.name))];
}
const tally = r => ['proven', 'refuted', 'open'].map(k => [r.claims.filter(c => c.ruling === k).length, k]).filter(x => x[0]).map(x => x.join(' ')).join(', ');
/** Where it stands, in a few words. */
function stands(r) {
  if (r.state !== 'working') return STATE[r.state]; if (!r.plan) return 'the overseer is writing the plan'; if (r.kind !== 'redteam') return STATE.working;
  const busy = role => Object.values(r.agents).some(a => a.role === role && a.status === 'working');
  return busy('jury') ? 'the jury is ruling' : r.verdicts?.length ? 'the overseer is writing the result' : r.round ? `round ${r.round} of ${r.options.rounds}` : STATE.working;
}
const DOT = { done: '✓', failed: '✗', stopped: '–', limit: '◷', waiting: '·' };

/** A run in its chat: a small live map, and the way to its window. Another computer's run has only its line. */
export function runCard(ev, away) {
  const el = h('div.msg.runcard'), open = () => openRun(ev.id, r?.title || NAMES[ev.kind]); let r = null, gone = false, seen = false;
  function draw() {
    const cols = r ? [...new Set(seats(r).map(a => a.col))].sort() : [], end = !!ev.text || r?.state === 'done', said = ev.text || (gone ? 'It was deleted.' : r ? [stands(r), r.claims?.length && (tally(r) || many(r.claims.length, 'claim'))].filter(Boolean).join(', ') : '');
    put(el, icon(ev.kind === 'swarm' ? 'swarm' : 'scales'), h('div', h('b', NAMES[ev.kind] + (ev.text ? ' finished' : '')), h('span', ' ' + (r?.title || ev.title)), said && h('p.muted', said)),
      !gone && h('button', { class: r?.state === 'review' ? 'primary' : '', onclick: open }, end ? 'See the result' : r?.state === 'review' ? 'See the plan' : r?.state === 'working' ? 'Watch it' : 'Open'),
      r && h('button.rmini', { onclick: open, 'aria-label': 'Open the map' }, cols.map(c => h('span', seats(r).filter(a => a.col === c).map(a => h('span', { class: a.status, title: a.job || a.name }, h('span.dot', a.status === 'working' ? h('span.spin') : DOT[a.status]), h('span', a.name)))))));
  }
  draw(); if (ev.text || away) return el;
  api('runs/' + ev.id).then(x => { r ||= x; draw(); }).catch(e => { if (e.status === 404) { gone = true; draw(); } });
  const mine = (id, go) => { if (id !== ev.id) return; seen ||= el.isConnected; if (seen && !el.isConnected) return offs.forEach(f => f()); go(); draw(); };      // its chat was closed
  const offs = [on('run', m => mine(m.run.id, () => { r = m.run; })), on('run_gone', m => mine(m.id, () => { r = null; gone = true; }))];
  return el;
}

const label = (name, ctl, hint) => h('label.rfield', h('span', name), ctl, hint && h('small.muted', hint));
const number = (o, k, [min, max], name) => h('input.short', { type: 'number', min, max, value: o[k], 'aria-label': name, onchange: e => { o[k] = e.target.value = Math.min(max, Math.max(min, Math.round(+e.target.value) || min)); } });
const pickOne = (value, opts, set, name) => h('select', { 'aria-label': name, onchange: e => set(e.target.value) }, opts.map(([v, n]) => h('option', { value: v, selected: v === value }, n)));
const BUDGETS = [[300000, '300k'], [600000, '600k'], [1000000, '1M'], [1500000, '1.5M'], [3000000, '3M'], [6000000, '6M']];
const budget = o => pickOne(String(o.budget), [...new Map([...BUDGETS, [o.budget, num(o.budget)]])].sort((a, b) => a[0] - b[0]).map(([v, n]) => [String(v), n + ' tokens']), v => { o.budget = +v; }, 'Token budget');
/** The switches both the form and the plan have. */
const controls = (kind, o, d) => [
  kind === 'redteam' ? label('Rounds', number(o, 'rounds', d.bounds.rounds, 'Rounds'), 'after the first, each side answers the other') : label('Rounds of fixes', number(o, 'fixes', d.bounds.fixes, 'Rounds of fixes'), 'when a check or the checker finds something'),
  label('Budget', budget(o), 'it pauses there. Cached tokens do not count'),
  kind === 'redteam' ? label('Who judges', pickOne(o.jury, [['fresh', 'A fresh jury'], ['overseer', 'The overseer']], v => { o.jury = v; }, 'Who judges'), 'the overseer wrote the goals, so a fresh jury is fairer')
    : label('Checker', h('label.switch', h('input', { type: 'checkbox', checked: o.checker, 'aria-label': 'Checker', onchange: e => { o.checker = e.target.checked; } })), 'reviews each version and can send it back'),
  label('Monitor', h('label.switch', h('input', { type: 'checkbox', checked: o.monitor, 'aria-label': 'Monitor', onchange: e => { o.monitor = e.target.checked; } })), 'nudges or stops an agent that is stuck'),
  label('Watch for', h('input', { value: o.watch, placeholder: 'optional, such as: new dependencies', 'aria-label': 'What the monitor watches for', onchange: e => { o.watch = e.target.value; } }), 'the monitor then also looks every few minutes'),
  label('Commands', pickOne(o.mode, [['', 'As in this chat'], ['acceptEdits', 'Ask for commands'], ['auto', 'Auto: a classifier blocks risky ones']], v => { o.mode = v; }, 'Permissions of the agents'), 'editing its own copy never asks')];

// ---- setting one up
L.register('runform', { icon: 'swarm', open(tab, el) {
  const [sid, kind] = tab.key.split(':'), page = h('div.page.runform'), draft = `run-${kind}-${sid}`; el.append(page); let d, o, folder = '', task;
  const go = guard(async e => {
    if (!task.value.trim()) { task.focus(); return toast('Say what it is about.'); }
    e.target.disabled = true; try { await startRun(sid, kind, task.value, { options: o, folder }); localStorage.removeItem(draft); L.close(tab.id); } finally { e.target.disabled = false; }
  });
  async function load() {
    d = await api(`sessions/${sid}/runs`); o ||= { ...d.defaults[kind] }; folder ||= d.folders[0].path;
    const val = task ? task.value : localStorage.getItem(draft) || '';
    task = h('textarea', { rows: 5, value: val, 'aria-label': 'Task', placeholder: kind === 'swarm' ? 'What should be built? Say when it is done.' : 'What should be examined? A plan, a design, a claim, some code.', oninput: () => localStorage.setItem(draft, task.value), onkeydown: e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) page.querySelector('.primary').click(); } });
    const repo = d.folders.find(f => f.path === folder)?.repo;
    put(page, h('h1', NAMES[kind]), h('p.muted', ABOUT[kind]), task,
      h('div.rgrid', kind === 'swarm' && label('Builders', number(o, 'builders', d.bounds.builders, 'Builders'), 'the cost grows with each'), d.folders.length > 1 && label('Folder', pickOne(folder, d.folders.map(f => [f.path, base(f.path)]), v => { folder = v; load(); }, 'Folder'), folder), ...controls(kind, o, d)),
      h('p.muted', kind === 'swarm' ? repo ? 'Your files and branches are not touched. What is not committed yet is part of the copies.' : 'This folder has no Git repository. It is copied as it is, and your files are not touched.' : repo ? 'Each side works in a copy, so it can try things out.' : 'This folder has no Git repository, so the agents only read.'),
      h('div.row', h('button.primary', { onclick: go }, 'Make the plan'), h('small.muted', 'You see the plan before anything else runs.')),
      d.runs.length ? h('section', h('h2', 'Runs of this chat'), d.runs.map(r => h('div.srow', h('div', h('b', r.title), h('p.muted', `${NAMES[r.kind]}, ${STATE[r.state]}, ${ago(r.created)}`)), h('button', { onclick: () => openRun(r.id, NAMES[r.kind], 'here') }, 'Open')))) : null);
  }
  load().then(() => task.focus()).catch(e => put(page, h('p.err', e.message)));
  return { focus: () => task?.focus() };
} });

// ---- one run
L.register('run', { icon: 'swarm', open(tab, el) {
  const id = tab.key, bar = h('div.vbar'), body = h('div.rbody'), side = h('div.adetail', { hidden: true }); el.append(bar, body, side); el.classList.add('k-agents');
  let r, sel = null, show = 'map', dead = false, plan = null, d = null, known = null, again = 0, tick = 0, diffs = {}, resketch = null; const fly = new Map();
  const act = (what, more) => guard(async () => { r = await api('runs/' + id, { do: what, ...more }); draw(); })();
  const asks = a => S.sessions.get(a.sid)?.status === 'waiting', tokens = a => r.live[a.name]?.tokens ?? a.tokens, total = () => Object.values(r.agents).reduce((s, a) => s + tokens(a), 0);
  const chatOf = a => L.open({ kind: 'chat', key: a.sid, title: a.name }, 'side'), red = () => r.kind === 'redteam';

  async function load() { r = await api('runs/' + id); if (r.state === 'done') show = 'result'; draw(); }
  function draw() { if (dead || !r) return; L.retitle(tab.id, r.title); depart(); drawBar(); drawBody(); detail(); }
  function drawBar() {
    const n = total(), most = r.options.budget, views = [['map', 'Map'], ...(red() ? r.claims?.length ? [['claims', 'Claims']] : [] : Object.keys(r.versions || {}).length ? [['versions', 'Compare']] : []), ['log', 'Timeline'], ...(r.report ? [['result', 'Result']] : [])];
    put(bar, h('div.seg', { role: 'tablist' }, r.state !== 'review' && views.map(([k, t]) => h('button', { role: 'tab', 'aria-selected': String(show === k), class: show === k ? 'on' : '', onclick: () => { show = k; draw(); } }, t))), h('span.grow'),
      h('span.meterline', { title: `${n.toLocaleString()} of ${most.toLocaleString()} tokens. Tokens read from a cache are left out.` }, h('span.rmeter', h('i', { class: n > most * .8 ? 'high' : '', style: { width: Math.min(100, 100 * n / most) + '%' } })), `${num(n)} of ${num(most)}`),
      r.state === 'working' && h('button', { onclick: () => act('pause') }, 'Pause'), ['paused', 'stopped'].includes(r.state) && h('button', { class: 'primary', onclick: () => act('resume') }, 'Resume'),
      ib('more', 'More', e => menu(e.currentTarget, [{ label: `New ${NAMES[r.kind].toLowerCase()}`, run: () => openForm(r.chat, r.kind) }, { label: 'Open its chat', run: () => L.open({ kind: 'chat', key: r.chat, title: S.sessions.get(r.chat)?.title || 'Chat' }) },
        ['working', 'paused', 'review'].includes(r.state) && { label: 'Stop it', run: () => act('stop') },
        { label: 'Delete this run', hint: 'its chats and copies', bad: true, run: guard(async () => { if (await dialog({ title: `Delete “${r.title}”?`, text: 'Removes the chats of its agents and their copies of the folder. Branches, and changes you put in your folder, stay.', ok: 'Delete', bad: true })) { await api('runs/' + id, undefined, 'DELETE'); L.close(tab.id); } }) }].filter(Boolean))));
  }
  function drawBody() {
    const top = body.scrollTop, line = h('p.rstate', { class: r.state }, r.state === 'working' && h('span.spin'), h('b', r.title), ' ' + stands(r));
    if (r.state === 'review') { if (!body.querySelector('.gate')) gate(line); return; }
    plan = resketch = null; const held = body.contains(document.activeElement) && document.activeElement.dataset.id;
    put(body, line, r.state !== 'done' && r.why && h('p.rwhy', r.why), { map: () => red() ? [legend(), drawRed(r)] : [legend(), drawMap(r)], claims, versions, log, result }[show]?.()); body.scrollTop = top;
    if (held) [...body.querySelectorAll('[data-id]')].find(x => x.dataset.id === held)?.focus({ preventScroll: true });
  }

  // ---- the plan, before the start
  const models = () => ready().flatMap(p => [[p + '|', nameOf(p) + ', its usual model'], ...modelsOf(p).map(m => [`${p}|${m.value}`, `${nameOf(p)}: ${m.displayName}`])]);
  const who = (c, set, name) => { const now = `${c.provider}|${c.model || ''}`, all = models(); return pickOne(now, all.some(x => x[0] === now) ? all : [[now, `${nameOf(c.provider)}: ${c.model}`], ...all], v => { const [provider, ...m] = v.split('|'); set({ provider, model: m.join('|'), effort: provider === c.provider && m.join('|') === c.model ? c.effort : '' }); }, name); };
  async function gate(line) {
    d ||= await api(`sessions/${r.chat}/runs`).catch(() => null); if (!d || r.state !== 'review' || body.querySelector('.gate')) return;
    plan = structuredClone(r.plan); const o = { ...r.options }, cast = structuredClone(r.cast), own = { provider: r.base.provider, model: r.base.model, effort: r.base.effort };
    const area = (x, k, name, rows = 3) => h('textarea', { rows, value: x[k], 'aria-label': name, oninput: e => { x[k] = e.target.value; } });
    const list = (key, name) => { const box = h('div.row.wrap'), fill = () => put(box, cast[key].map((c, i) => h('span.seat', who(c, v => { cast[key][i] = v; fill(); }, `${name} ${i + 1}`), cast[key].length > 1 && ib('x', 'Remove', () => { cast[key].splice(i, 1); fill(); }))), cast[key].length < 3 && h('button', { onclick: () => { cast[key].push({ ...own }); fill(); } }, 'Add one')); fill(); return box; };
    const checks = h('div.checks'), fill = () => put(checks, plan.checks.map((c, i) => h('div.row', h('input.name', { value: c.name, 'aria-label': 'Name of the check', oninput: e => { c.name = e.target.value; } }), h('input.grow', { value: c.command, spellcheck: false, 'aria-label': 'Command', oninput: e => { c.command = e.target.value; } }), ib('x', 'Remove this check', () => { plan.checks.splice(i, 1); fill(); }))), h('button', { onclick: () => { plan.checks.push({ name: 'Check', command: '' }); fill(); } }, 'Add a check'));
    const part = (x, k, key, name) => h('section.side', { data: { seat: x.name } }, h('div.row', h('h3', x.name), h('span.grow'), who(cast[key] || own, v => { cast[key] = v; }, 'Who is ' + x.name)), area(x, k, name + ' of ' + x.name, 4));
    const others = [...new Set([cast.A, cast.B, cast.Checker, ...(cast.Jury || []), ...(cast.Judges || [])].filter(Boolean).map(c => c.provider))].filter(p => p !== r.base.provider);
    if (!red()) fill();
    const sketch = h('div'), cost = h('small.muted'), count = () => many(red() ? 2 + (o.jury === 'fresh' ? cast.Jury.length : 0) : plan.builders.length * (o.checker ? 2 : 1) + cast.Judges.length, 'more agent');
    const go = a => { if (!a.planned) return chatOf(a); const to = [...page.querySelectorAll('[data-seat]')].find(x => x.dataset.seat === a.name) || page.querySelector('[data-seat=jury]'); to.scrollIntoView({ block: 'center', behavior: calm.matches ? 'auto' : 'smooth' }); to.querySelector('textarea, select')?.focus({ preventScroll: true }); };
    resketch = () => { if (!plan) return; const v = { ...r, plan, cast, options: o }; put(sketch, red() ? drawRed(v, go) : drawMap(v, go)); cost.textContent = `${count()}, up to ${num(o.budget)} tokens`; };
    const page = h('div.page.gate', h('div.row', h('button.primary', { onclick: guard(async e => { const b = e.target; b.disabled = true; try { r = await api('runs/' + id, { do: 'start', plan, cast, options: o }); show = 'map'; draw(); } finally { b.disabled = false; } }) }, 'Start'), h('button', { onclick: () => act('stop') }, 'Do not run it'), cost),
      plan.worth_it === false && h('p.rwhy', `The overseer thinks one agent would do here. ${plan.why}`), plan.worth_it !== false && plan.why && h('p.muted', plan.why),
      red() ? [label('The question the jury answers', area(plan, 'question', 'Question', 2)), h('div.sides', part(plan.sides[0], 'goal', 'A', 'Goal'), part(plan.sides[1], 'goal', 'B', 'Goal')), label('What counts as evidence', area(plan, 'evidence', 'Evidence', 2)),
        h('section', { data: { seat: 'jury' } }, h('h2', 'Jury'), list('Jury', 'Juror'), h('p.muted', 'Scores: ' + plan.scores.map(s => s.name).join(', ')))]
        : [label('The brief every builder gets', area(plan, 'brief', 'Brief', 9)), h('div.sides', plan.builders.map(b => part(b, 'approach', b.name, 'Approach'))),
          h('section', h('h2', 'Checks'), h('p.muted', 'Parachute runs these commands on this computer, in each copy, without asking again. They run the code the agents wrote.'), checks, label('Setup, run first in each copy', h('input', { value: plan.setup, spellcheck: false, placeholder: 'none', 'aria-label': 'Setup command', oninput: e => { plan.setup = e.target.value; } }))),
          h('section', { data: { seat: 'jury' } }, h('h2', 'Who checks and judges'), h('div.row.wrap', h('span', 'Checker'), who(cast.Checker, v => { cast.Checker = v; }, 'Checker')), h('div.row.wrap', h('span', 'Judges'), list('Judges', 'Judge')))],
      h('section', h('h2', 'Settings'), h('div.rgrid', controls(r.kind, o, d))),
      others.length ? h('p.muted', `As chosen above, what this is about also goes to ${others.map(nameOf).join(' and ')}.`) : null);
    for (const k of ['input', 'change', 'click']) page.addEventListener(k, () => resketch?.());
    put(body, line, sketch, page); resketch();
  }

  const says = k => k === 'build' && red() ? 'Argument' : KINDS[k][0];
  // ---- the maps
  const sent = () => r.sent.map((x, i) => ({ ...x, i })).filter(x => KINDS[x.kind]);
  function depart() { const t = performance.now(), all = sent(); if (known !== null && !calm.matches) all.filter(x => x.i >= known).forEach((x, n) => fly.set(x.i, t + n * 180)); known = r.sent.length; }
  function flying() { clearTimeout(again); const t = performance.now(); for (const [k, at] of fly) if (at + FLY <= t) fly.delete(k); if (fly.size) again = setTimeout(draw, Math.max(40, Math.min(...fly.values()) + FLY - t)); return t; }
  const flier = (x, path, t) => h('div.fly', { style: { 'offset-path': `path("${path}")`, 'animation-delay': fly.get(x.i) - t + 'ms', 'animation-duration': FLY + 'ms' } }, shape(x.kind));
  const legend = () => { const kinds = Object.keys(KINDS).filter(k => r.sent.some(x => x.kind === k)); return kinds.length ? h('div.alegend', kinds.map(k => h('span', shape(k), says(k)))) : null; };
  const choose = id => { sel = sel === id ? null : id; draw(); if (sel) [...body.querySelectorAll('[data-id]')].find(x => x.dataset.id === sel)?.scrollIntoView({ block: 'nearest' }); };      // its details may cover it

  /** A red team from the top down: the overseer, the two sides facing each other with their claims below them, the jury, the verdict. Two columns fit a phone too. */
  function drawRed(v, pick) {
    const t = flying(), all = seats(v), of = role => all.filter(a => a.role === role), sides = of('side'), jury = of('jury'), boss = of('overseer')[0];
    const w = Math.max(300, Math.min(860, body.clientWidth - 34)), slim = w < 560, H = 74, CH = slim ? 94 : 76, GY = 10, DROP = 44, IN = 16, cw = (w - Math.max(34, Math.min(120, w * .15))) / 2, bw = Math.min(240, w);
    const y1 = H + DROP, x = [0, w - cw], mids = [cw / 2, w - cw / 2], mine = [0, 1].map(n => (v.claims || []).filter(c => c.side === 'AB'[n])), foot = mine.map(m => y1 + H + (m.length ? 16 + m.length * (CH + GY) - GY : 0));
    const y2 = Math.max(...foot) + DROP, jw = Math.min(200, (w - 12 * (jury.length - 1)) / (jury.length || 1)), jx = jury.map((_, n) => (w - jury.length * (jw + 12) + 12) / 2 + n * (jw + 12)), y3 = jury.length ? y2 + H + DROP : y2, VH = 62;
    const svg = ns('svg', { width: w, height: y3 + VH, 'aria-hidden': 'true' }), links = new Map(), over = [], nodes = [], sentAll = sent();
    const fall = (x1, a, x2, b) => `M${x1} ${a}C${x1} ${(a + b) / 2} ${x2} ${(a + b) / 2} ${x2} ${b}`, busy = a => a?.status === 'working';
    const link = (key, d, on, running) => { links.set(key, d); svg.append(ns('path', { d, class: 'edge ' + (on ? running ? 'running' : 'completed' : '') })); }, went = (a, b) => sentAll.some(x => x.from === a && x.to === b);
    sides.forEach((a, n) => {
      const other = sides[1 - n], y = y1 + H / 2 + (n ? 10 : -10), m = mine[n], edge = n ? w - 1 : 1, side = n ? w - IN : IN;
      link('Overseer>' + a.name, fall(w / 2, H, mids[n], y1), went('Overseer', a.name), busy(a) && !v.claims?.length);
      link(`${a.name}>${other.name}`, n ? `M${x[1]} ${y}L${cw} ${y}` : `M${cw} ${y}L${x[1]} ${y}`, went(a.name, other.name), busy(other));
      if (m.length) svg.append(ns('path', { class: 'edge', d: `M${edge} ${y1 + H}V${y1 + H + 16 + (m.length - 1) * (CH + GY) + CH / 2}` + m.map((_, i) => `M${edge} ${y1 + H + 16 + i * (CH + GY) + CH / 2}H${side}`).join('') }));
      if (jury.length) jury.forEach((j, i) => link(`${a.name}>Jury${i || ''}`, fall(mids[n], foot[n], jx[i] + jw / 2, y2), went(a.name, 'Jury'), busy(j))); else link(a.name + '>Jury', fall(mids[n], foot[n], w / 2, y3), went(a.name, 'Jury'), busy(boss));
      nodes.push(card(a, { x: x[n], y: y1 }, cw, H, pick), ...m.map((c, i) => claimCard(c, n ? x[1] : IN, y1 + H + 16 + i * (CH + GY), cw - IN, CH)));
    });
    jury.forEach((j, i) => { link(j.name + '>Overseer', fall(jx[i] + jw / 2, y2 + H, w / 2, y3), went(j.name, 'Overseer'), busy(boss)); nodes.push(card(j, { x: jx[i], y: y2 }, jw, H, pick)); });
    const at = name => { const n = sides.findIndex(a => a.name === name), i = jury.findIndex(a => a.name === name); return n >= 0 ? [mids[n], y1] : i >= 0 ? [jx[i] + jw / 2, y2] : name === 'Overseer' ? [w / 2, 0] : null; };
    for (const m of sentAll) if (fly.has(m.i)) { const to = at(m.to), d = links.get(m.from + '>' + m.to) || to && `M${to[0]} ${to[1] - 14}L${to[0]} ${to[1]}`; if (d) over.push(flier(m, d, t)); }      // you and the monitor have no card: theirs drops in from above
    const ruled = !!v.verdicts?.length;
    return h('div.amap', h('div.aflow.red', { class: slim ? 'slim' : '', style: { width: w + 'px', height: y3 + VH + 'px' } }, svg, over, card(boss, { x: (w - bw) / 2, y: 0 }, bw, H, pick), nodes,
      h('button.agent.verdict', { class: v.report ? 'best' : '', disabled: !v.report, style: { left: (w - bw) / 2 + 'px', top: y3 + 'px', width: bw + 'px', height: VH + 'px' }, data: { id: '#verdict' }, onclick: () => { show = 'result'; draw(); } }, h('span.an', h('span.dot', v.report ? '✓' : ruled ? h('span.spin') : '·'), h('b', 'Verdict')), h('small', ruled ? tally(v) : 'after the jury has ruled'))));
  }
  function claimCard(c, x, y, W, H) {
    const last = c.replies.at(-1), id = '#' + c.id;
    return h('button.agent.rclaim', { class: [c.ruling, sel === id && 'on'].filter(Boolean).join(' '), style: { left: x + 'px', top: y + 'px', width: W + 'px', height: H + 'px' }, data: { id }, title: c.claim, 'aria-pressed': String(sel === id), onclick: () => choose(id) },
      h('span.an', h('span.st', { class: RULED[c.ruling]?.[1] || '' }, RULED[c.ruling]?.[0] || '·'), h('b', c.id), h('small', c.ruling ? c.ruling + votes(c) : last ? last.stance === 'concede' ? 'conceded' : 'disputed' : 'not answered yet')), h('span.ct', c.claim));
  }

  /** A swarm from left to right: one column for each stage. */
  function drawMap(v, pick) {
    const t = flying(), agents = seats(v), cols = [...new Set(agents.map(a => a.col))].sort((a, b) => a - b), H = 74, GY = 14, room = body.clientWidth - 34, GX = Math.max(40, Math.min(92, room / cols.length * .28)), W = Math.max(138, Math.min(230, (room - GX * (cols.length - 1)) / cols.length));
    const most = Math.max(...cols.map(c => agents.filter(a => a.col === c).length)), tall = most * (H + GY) - GY, pos = new Map();
    // What belongs to a builder stands beside it, so a checker is never across from someone else's work.
    for (const [ci, c] of cols.entries()) { const all = agents.filter(a => a.col === c), y0 = (tall - all.length * (H + GY) + GY) / 2; all.forEach((a, i) => { const of = a.role === 'checker' && pos.get(a.name.replace('Checker of ', '')); pos.set(a.name, { x: ci * (W + GX), y: of ? of.y : y0 + i * (H + GY) }); }); }
    const svg = ns('svg', { width: cols.length * (W + GX), height: tall, 'aria-hidden': 'true' }), over = [], links = new Map();
    const path = (a, b) => {
      if (!a) return `M${b.x + W / 2} ${b.y - 12}L${b.x + W / 2} ${b.y}`;                                                    // from you or the monitor, who have no card
      const back = b.x < a.x, oy = back ? 9 : -9;
      if (a.x === b.x) { const down = b.y > a.y ? 1 : -1, x1 = a.x + W, out = 26 + (down > 0 ? 12 : 0); return `M${x1} ${a.y + H / 2 + down * 12}C${x1 + out} ${a.y + H / 2 + down * 12} ${x1 + out} ${b.y + H / 2 - down * 12} ${x1} ${b.y + H / 2 - down * 12}`; }
      const x1 = back ? a.x : a.x + W, x2 = back ? b.x + W : b.x, m = (x1 + x2) / 2; return `M${x1} ${a.y + H / 2 + oy}C${m} ${a.y + H / 2 + oy} ${m} ${b.y + H / 2 + oy} ${x2} ${b.y + H / 2 + oy}`;
    };
    for (const x of sent()) {
      const b = pos.get(x.to); if (!b) continue; const k = x.from + '>' + x.to; let l = links.get(k);
      if (!l) { links.set(k, l = path(pos.get(x.from), b)); svg.append(ns('path', { d: l, class: 'edge ' + (x.kind === 'fail' ? 'failed' : r.agents[x.to]?.status === 'working' ? 'running' : 'completed') })); }
      if (fly.has(x.i)) over.push(flier(x, l, t));
    }
    for (const a of agents.filter(a => a.planned)) for (const b of agents.filter(b => a.role === 'builder' ? b.role === 'overseer' : a.role === 'checker' ? a.name === 'Checker of ' + b.name : b.role === (v.options.checker ? 'checker' : 'builder')))
      if (!links.has(b.name + '>' + a.name)) svg.prepend(ns('path', { d: path(pos.get(b.name), pos.get(a.name)), class: 'edge' }));             // what is still to come
    return h('div.amap', h('div.aflow', { style: { width: cols.length * (W + GX) - GX + 'px', height: tall + 'px' } }, svg, over, agents.map(a => card(a, pos.get(a.name), W, H, pick))));
  }
  function card(a, p, W, H, pick) {
    const v = r.versions?.[a.name], busy = a.status === 'working', best = r.winner === a.name;
    return h('button.agent', { class: [{ failed: 'failed', stopped: 'failed' }[a.status], a.planned && 'planned', asks(a) && 'asks', a.name === sel && 'on', best && 'best'].filter(Boolean).join(' '), style: { left: p.x + 'px', top: p.y + 'px', width: W + 'px', height: H + 'px' }, data: { id: a.name }, 'aria-pressed': String(a.name === sel), title: a.job || a.name, disabled: !!a.planned && !pick, onclick: () => pick ? pick(a) : choose(a.name) },
      h('span.an', h('span.dot', asks(a) ? '?' : busy ? h('span.spin') : DOT[a.status]), h('b', a.name), best && h('small.won', 'best')),
      h('small', asks(a) ? 'needs your answer' : busy ? r.live[a.name]?.now || 'thinking' : a.status === 'limit' ? 'waits for a usage limit' : a.error || a.planned && a.job || (v && v.state !== 'building' ? VSTATE[v.state] || v.state : a.status)),
      h('small', [nameOf(a.provider), a.start && secs((a.end || Date.now() / 1000) - a.start), a.planned ? a.model : `${num(tokens(a))} tokens`].filter(Boolean).join('  ')));
  }

  // ---- one agent
  function detail() {
    const c = sel?.[0] === '#' && r.claims?.find(c => '#' + c.id === sel);
    if (c) {
      side.hidden = show !== 'map'; const now = JSON.stringify(c); if (side.dataset.who === now) return; side.dataset.who = now;
      return put(side, h('div.row', h('h2', `${c.id}, ${r.plan.sides['AB'.indexOf(c.side)].name}`), h('span.grow'), ib('x', 'Close', () => choose(sel))), h('p', c.claim), h('p.muted', `${c.weight} weight${c.ruling ? `, ${c.ruling}${votes(c)}` : ''}`), argued(c));
    }
    const a = r.agents[sel]; side.hidden = !a || show !== 'map' || r.state === 'review'; if (side.hidden) return;
    const typed = side.querySelector('input'), had = side.dataset.who === sel && typed ? [typed.value, document.activeElement === typed] : ['', false], y = side.dataset.who === sel ? side.scrollTop : 0; side.dataset.who = sel;
    const say = h('input', { placeholder: a.status === 'working' ? 'Message it while it works' : 'Message it', 'aria-label': 'Message ' + a.name, value: had[0], onkeydown: e => { if (e.key === 'Enter' && e.target.value.trim()) { const text = e.target.value; e.target.value = ''; act('say', { who: a.name, text }); } } });
    put(side, h('div.row', h('h2', a.name), h('span.grow'), asks(a) && h('button.primary', { onclick: () => chatOf(a) }, 'Answer it'), h('button', { onclick: () => chatOf(a) }, 'Open its chat'), ['working', 'limit'].includes(a.status) && h('button', { onclick: () => act('drop', { who: a.name }) }, 'Stop'), ib('x', 'Close', () => { sel = null; draw(); })),
      h('p.muted', [a.role, nameOf(a.provider), a.model, a.status].filter(Boolean).join(', ')), a.error && h('p.err', a.error), a.job && h('p.brief', a.job), h('div.row.sayrow', say),
      r.sent.filter(x => x.from === a.name || x.to === a.name).slice(-30).map(x => h('details.passed', h('summary', shape(x.kind), h('span', `${says(x.kind)} ${x.to === a.name ? 'from ' + x.from : 'to ' + x.to}`), h('small.muted', x.text.slice(0, 120))), md(h('div.md'), x.text, {}))));
    side.scrollTop = y; if (had[1]) say.focus();
  }

  // ---- what came out
  const votes = c => c.votes?.length > 1 ? ` ${c.votes.filter(v => v === c.ruling).length} of ${c.votes.length}` : '';
  const argued = c => [h('h3', 'Evidence'), md(h('div.md'), c.evidence, { cwd: r.folder, paths: true }),
    c.replies.map(x => [h('h3', `The other side ${x.stance === 'concede' ? 'concedes' : 'disputes'}`), md(h('div.md'), x.why + (x.evidence ? '\n\n' + x.evidence : ''), {})]), c.whys?.length ? [h('h3', 'The jury'), h('ul', c.whys.map(w => h('li', w)))] : null];
  const claims = () => h('div.page', h('p', h('b', r.plan.question)), h('div.sides', ['A', 'B'].map((k, n) => h('section.side', h('h2', r.plan.sides[n].name), h('p.muted', r.plan.sides[n].goal), r.verdicts?.length ? h('p', `Score ${(r.verdicts.reduce((s, v) => s + v.scores[k], 0) / r.verdicts.length).toFixed(1)} of 10`) : null,
    r.claims.filter(c => c.side === k).map(c => h('details.claim', { class: c.ruling }, h('summary', h('span.st', { class: RULED[c.ruling]?.[1] || '' }, RULED[c.ruling]?.[0] || '·'), h('span', h('b', c.id), ' ' + c.claim), h('small.muted', c.ruling ? c.ruling + votes(c) : c.weight)), argued(c)))))));
  const VSTATE = { ready: 'ready', broken: 'breaks a check', empty: 'changed nothing', lost: 'not finished' };
  const see = guard(async n => { if (n in diffs) delete diffs[n]; else { diffs[n] = ''; draw(); diffs[n] = (await api(`runs/${id}/diff?` + q({ who: n }))).diff || 'No changes.'; } draw(); });
  const use = guard(async (n, what) => { if (what === 'apply' && !await dialog({ title: `Put the version of ${n} in your folder?`, text: `Changes ${many(r.versions[n].files.length, 'file')} in ${r.folder}. They stay uncommitted, so you can look at them in Git. If they do not fit, nothing is changed.`, ok: 'Use it' })) return; r = await api('runs/' + id, { do: what, who: n }); toast(what === 'apply' ? 'It is in your folder, not committed.' : `Kept as ${r.versions[n].branch}`); draw(); });
  function versions() {
    const all = Object.entries(r.versions || {}).sort((a, b) => (b[0] === r.winner) - (a[0] === r.winner) || (b[1].wins ?? -1) - (a[1].wins ?? -1)), idle = r.state !== 'working';
    return h('div.page.versions', all.map(([n, v]) => h('section.side', { class: n === r.winner ? 'best' : '' }, h('div.row.wrap', h('h2', n), n === r.winner && h('small.won', 'best'), h('span.muted', VSTATE[v.state] || v.state), h('span.grow'), v.files.length ? h('button', { 'aria-expanded': String(n in diffs), onclick: () => see(n) }, n in diffs ? 'Hide changes' : 'See changes') : null,
      v.files.length && idle && !r.private ? v.branch ? h('small.muted', v.branch) : h('button', { onclick: () => use(n, 'branch') }, 'Keep as a branch') : null, v.files.length && idle ? r.used ? r.used === n && h('small.won', 'in your folder') : h('button', { class: n === r.winner ? 'primary' : '', onclick: () => use(n, 'apply') }, 'Use this one') : null),
      h('p.muted', [many(v.files.length, 'file'), `+${v.files.reduce((s, f) => s + f.add, 0)} -${v.files.reduce((s, f) => s + f.del, 0)}`, v.wins != null && many(v.wins, 'point') + ' from the judges'].filter(Boolean).join(', ')),
      v.checks.map(c => h('details.claim', h('summary', h('span.st', { class: c.ok ? 'ok' : 'bad' }, c.ok ? '✓' : '✗'), h('span', c.name), h('small.muted', c.before === c.ok ? 'as before' : c.ok ? 'failed before' : 'passed before')), h('pre', c.out || 'No output.'))),
      v.review?.problems.length ? h('details.claim', h('summary', h('span.st', '!'), h('span', `${many(v.review.problems.length, 'remark')} from the checker`)), h('ul', v.review.problems.map(x => h('li', h('b', x.level === 'must' ? 'Must: ' : ''), x.what, x.where && h('small.muted', ' ' + x.where))))) : null,
      v.whys.length ? h('details.claim', h('summary', h('span.st', '·'), h('span', 'What the judges said')), h('ul', v.whys.map(w => h('li', w)))) : null,
      v.report && h('details.claim', h('summary', h('span.st', '·'), h('span', 'What its builder says')), md(h('div.md'), v.report, {})),
      n in diffs && (diffs[n] ? diffView(diffs[n]) : h('p.muted', 'Loading')))));
  }
  const log = () => h('div.page', h('div.rlog', [...r.log.map(x => ({ ...x, kind: '' })), ...r.sent].sort((a, b) => a.ts - b.ts).map(x => h('div', { class: x.level || '' }, h('small.muted', new Date(x.ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })), x.kind ? shape(x.kind) : h('span'), h('span', x.kind ? [h('b', `${x.from} → ${x.to}`), ' ' + (x.text.split('\n')[0].slice(0, 200) || says(x.kind))] : [x.who && h('b', x.who + ' '), x.text])))));
  const result = () => h('div.page', md(h('div.md', { data: { ask: 'the result of ' + r.title, sid: r.chat } }), r.report || '', { cwd: r.folder, paths: true }), h('div.row.wrap', !red() && !r.used && h('button.primary', { onclick: () => use(r.winner, 'apply') }, `Use the version of ${r.winner}`), h('button', { onclick: () => { show = red() ? 'claims' : 'versions'; draw(); } }, red() ? 'See the claims' : 'Compare the versions'),
    r.asked_by === 'user' && h('button', { onclick: guard(async () => { L.open({ kind: 'chat', key: r.chat, title: S.sessions.get(r.chat)?.title || 'Chat' }); await new Promise(f => setTimeout(f, 120)); emit('quote', { ref: { label: `${NAMES[r.kind]}: ${r.title}`, text: r.report } }); }) }, 'Refer to it in the chat')));

  const rest = every(1000, () => { if (r?.state === 'working' && show === 'map' && !el.hidden && !body.querySelector('.fly')) { tick++; draw(); } });
  const offs = [on('run', m => { if (m.run.id === id) { const was = r?.state; r = m.run; if (was === 'working' && r.state === 'done') show = 'result'; draw(); } }), on('run_live', m => { if (m.id === id && r) { r.live = m.live; drawBar(); if (show === 'map' && !fly.size) draw(); } }), on('run_gone', m => { if (m.id === id) L.close(tab.id); }), on('status', m => { if (r && Object.values(r.agents).some(a => a.sid === m.sid)) draw(); }), on('resync', () => load().catch(() => {}))];
  const ro = new ResizeObserver(() => { if (r?.state === 'review') resketch?.(); else if (show === 'map') draw(); }); ro.observe(body);
  load().catch(e => put(body, h('p.err', e.message)));
  return { show: () => draw(), focus: () => {}, close() { dead = true; clearTimeout(again); rest(); ro.disconnect(); offs.forEach(f => f()); } };
} });
