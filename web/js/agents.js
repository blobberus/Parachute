// The agent map: who sent whom, what passes between them, what each one is doing, and what came back. Also sends and stops them.
import { h, api, put, ib, icon, md, toast, guard, num, touch, every, clearBox } from './util.js';
import { S, on, emit } from './store.js';
import * as L from './layout.js';

let W = 218, GAPX = 92; const H = 74, GAPY = 12;
const STATE = { running: 'working', completed: 'done', failed: 'failed', stopped: 'stopped', killed: 'stopped' };
const secs = s => s < 60 ? Math.max(0, Math.round(s)) + 's' : Math.floor(s / 60) + 'm ' + Math.round(s % 60) + 's';
const ns = (t, a) => { const e = document.createElementNS('http://www.w3.org/2000/svg', t); for (const k in a) e.setAttribute(k, a[k]); return e; };

// What a link carries, as `kind` in server/agents.py names it: name, shape, what is in it. Shape and colour both differ, so either is enough.
export const KINDS = { plan: ['Task or plan', 'M1.5 1.5h9v9h-9z', 'what to do, and how'], build: ['Built work', 'M6 1a5 5 0 1 1 0 10a5 5 0 1 1 0-10z', 'work so far, to go on with'],
  final: ['Finished result', 'M6 1l5.4 9.8H.6z', 'finished work, or the report on it'], review: ['Review', 'M6 .4L11.6 6 6 11.6.4 6z', 'what a check of the work found'],
  note: ['Message', 'M6 2a4 4 0 1 1 0 8a4 4 0 1 1 0-8z', 'a question, an answer or other news'], fail: ['Failure', 'M2 2l8 8M10 2l-8 8', 'why it could not finish'] };
export const shape = k => { const s = ns('svg', { viewBox: '0 0 12 12', class: 'shape s-' + k, 'aria-hidden': 'true' }); s.append(ns('path', { d: KINDS[k][1] })); return s; };
const FLY = 1400, calm = matchMedia('(prefers-reduced-motion: reduce)');
const CHECKER_RE = /^(check|review|verif|test|audit|validat)|\b(checker|reviewer|verifier|tester|auditor|validator|critic|judge|qa)\b/i;
const PLANNER_RE = /^(plan|design|architect)|\b(planner|architect|designer|coordinator)\b/i;

/** A short single-line summary of a prompt, message or report, stripped of wrappers and headings. */
export function shortText(text, max = 120) {
  let s = String(text || '').replace(/<([\w-]+)>[\s\S]*?<\/\1>/g, '').replace(/^\s*\[Subagent hand-back\][^\n]*\n+/, '').replace(/\n+agentId: [\s\S]*$/, '');
  s = s.replace(/```(?:json)?\s*\n?([\s\S]*?)```/g, (_, b) => {
    try { const d = JSON.parse(b); return d.summary || d.note || d.answer || d.why || ''; } catch { return ' ' + b + ' '; }
  });
  s = s.split('\n').map(l => l.replace(/^[#*>\s-]+/, '').trim()).filter(l => l && !/^(summary|report|findings|result|overview|notes?):?$/i.test(l)).join(' ');
  s = s.replace(/^\W*(plan|task|build|built|prototype|final|finished|review|verdict|question|answer)\W{0,3}:\s*/i, '').replace(/\s+/g, ' ').trim();
  return s.length > max ? s.slice(0, max - 1).trimEnd() + '…' : s;
}

/** Inline panel opened on request to ask the orchestrator what is happening across the agents. */
export function orchestratorAsk(getCtx) {
  const el = h('div.aform.aask', { hidden: true }), log = h('div.asklog', { hidden: true }), history = [];
  let busy = false;
  const input = h('textarea.grow', { rows: 1, 'aria-label': 'Question for the orchestrator', placeholder: 'What is happening right now?',
    oninput: () => { input.style.height = 'auto'; input.style.height = input.scrollHeight + 'px'; },
    onkeydown: e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(input.value || 'What is happening right now?'); } if (e.key === 'Escape') { e.stopPropagation(); toggle(false); } } });
  const btn = h('button.primary', { onclick: () => send(input.value || 'What is happening right now?') }, 'Ask');
  const send = guard(async q => {
    q = (q || '').trim(); if (!q || busy) return;
    busy = true; btn.disabled = true; clearBox(input); input.style.height = 'auto';
    const out = h('div.md.live', h('span.spin')); log.hidden = false; log.append(h('p.q', q), out); log.scrollTop = 1e9;
    try {
      const { stream } = await import('./ask.js');
      const { text } = await stream({ kind: 'explain', orchestrator: true, ...getCtx(), question: q, history }, t => { md(out, t, { live: true, paths: true }); log.scrollTop = 1e9; });
      if (!el.isConnected) return;
      out.classList.remove('live'); history.push({ q, a: text }); md(out, text || 'No answer came back.', { paths: true }); log.scrollTop = 1e9;
    } catch (e) { out.classList.remove('live'); out.textContent = e.message; out.classList.add('err'); }
    finally { busy = false; btn.disabled = false; }
  });
  el.append(h('div.row', h('b', 'Ask the orchestrator'), h('small.muted.grow', 'Reads live agent state without interrupting their work'), ib('x', 'Close', () => toggle(false))),
    log, h('div.askin', input, btn));
  function toggle(open = el.hidden) { el.hidden = !open; if (open && !touch.matches) input.focus({ preventScroll: true }); }
  return { el, toggle, isOpen: () => !el.hidden, focus: () => input.focus({ preventScroll: true }) };
}

export const openAgents = sid => L.open({ kind: 'agents', key: sid, title: 'Agents' }, 'side');

L.register('agents', { icon: 'agents', open(tab, el) {
  const sid = tab.key, map = h('div.amap', { tabIndex: 0, 'aria-label': 'Agent map. Arrow keys move between agents.' }), side = h('div.adetail', { hidden: true }), form = h('div.aform'), note = h('span.grow.muted');
  let turns = [], live = {}, asking4 = new Set(), sel = null, dead = false, jobs = [{ task: '', type: '', model: '' }], asking = false, auto = false, last = '', team = false;
  const legend = h('div.alegend', { hidden: true, 'aria-label': 'What the shapes on the links mean' }), fly = new Map(); let known = null, playing = null, down = 0, again;      // fly: what is under way -> when it set off
  const all = () => turns.flatMap(t => t.agents), byId = id => all().find(a => a.id === id);
  const now = a => live[a.task] || {}, asks = a => a.status === 'running' && asking4.has(a.task);
  const chatRow = () => S.sessions.get(sid) || {}, chatModel = () => chatRow().model || chatRow().provider || '';
  const modelOf = a => a.model || chatModel() || 'same model as chat';
  const roleOf = (a, turn) => a.role || (turn?.agents.some(b => b.parent === a.id) ? 'Coordinator'
    : PLANNER_RE.test(`${a.name} ${a.type}`) ? 'Planner' : CHECKER_RE.test(`${a.name} ${a.type}`) ? 'Reviewer'
    : a.type?.toLowerCase() === 'explore' ? 'Explorer' : a.steps?.some(s => /^(Write|Edit|MultiEdit|NotebookEdit)$/.test(s.name)) ? 'Builder'
    : a.type && a.type !== 'general-purpose' ? a.type : 'Worker');
  const jobOf = a => a.job || shortText((a.prompt || '').replace(/^\s*you are (?:a|an|the) [^.\n]+[.!]\s*/i, ''), 140) || a.name;
  const funcOf = (a, turn) => {
    const role = roleOf(a, turn), job = jobOf(a), cat = S.catalog.agents?.find(x => x.name === a.type)?.description;
    return job && job.toLowerCase() !== a.name.toLowerCase() && job.toLowerCase() !== role.toLowerCase() ? `${role} — ${job}` : cat ? `${role} — ${cat}` : role;
  };
  const workingOn = a => {
    const v = now(a), s = a.steps.at(-1), step = s ? `${s.name}${s.arg ? ' ' + s.arg : ''}` : '';
    if (asks(a)) return 'Waiting for your answer in the chat';
    if (a.status === 'running') return v.now || step || 'Starting…';
    if (a.status === 'completed') return shortText(a.report, 120) || (step ? `Finished (${step})` : 'Finished');
    if (a.status === 'failed') return shortText(a.report, 120) || (step ? `Failed at ${step}` : 'Failed');
    return step ? `Stopped at ${step}` : 'Stopped';
  };
  const summaryOf = x => x.summary || (x.text ? shortText(x.text) : x.kind === 'plan' ? (byId(x.to) ? jobOf(byId(x.to)) : '')
    : ['final', 'review', 'fail'].includes(x.kind) ? shortText(byId(x.from)?.report || '')
    : x.kind === 'note' ? shortText(byId(x.from)?.report || '') || 'Ready / waiting for reply' : '');
  const snapshot = () => {
    const r = chatRow(), shown = turns.filter(t => t.agents.length);
    if (!shown.length) return `Chat "${r.title || 'This chat'}" (${chatModel() || 'default'}, ${r.status || 'idle'}): no subagents have started yet.`;
    return shown.slice(-3).map((turn, ti) => [
      `Turn ${ti + 1}: ${shortText(turn.prompt, 200)}`,
      `Orchestrator ("${r.title || 'This chat'}", ${chatModel() || 'default'}): ${r.status || 'idle'}`,
      ...turn.agents.map(a => `- ${a.name} [${modelOf(a)}] | Function: ${funcOf(a, turn)} | Status: ${asks(a) ? 'needs user answer' : STATE[a.status] || a.status} | Working on: ${workingOn(a)} | Steps: ${now(a).tools || a.tools || a.steps.length}${a.steps.length ? ' (recent: ' + a.steps.slice(-4).map(s => `${s.name} ${s.arg}`.trim()).join('; ') + ')' : ''}`),
      ...sentIn(turn).slice(-12).map(x => `  ${called(x.from)} -> ${called(x.to)} (${KINDS[x.kind][0]}): ${summaryOf(x)}`),
    ].join('\n')).join('\n\n');
  };
  const askOrch = orchestratorAsk(() => ({ side: sid, sid, account: chatRow().account, source: 'Agent map: ' + (chatRow().title || 'This chat'), text: snapshot() }));
  el.append(h('div.vbar', note, h('button', { onclick: () => { const open = !askOrch.isOpen(); if (open && asking) { asking = false; drawForm(); } askOrch.toggle(open); } }, 'Ask orchestrator'),
    h('button', { onclick: () => { asking = !asking; if (asking) askOrch.toggle(false); drawForm(); } }, 'Send agents')), legend, askOrch.el, form, h('div.abody', map, side));

  const load = async () => {
    const d = await api(`sessions/${sid}/agents`); if (dead) return;
    turns = d.turns; live = Object.fromEntries(d.live.map(a => [a.task, a])); asking4 = new Set(d.asking); depart(); draw(); detail();
    if (auto && all().length && !jobs.some(j => j.task.trim())) { auto = asking = false; drawForm(); }
  };
  let t; const soon = () => { clearTimeout(t); t = setTimeout(() => load().catch(() => {}), 120); };

  // ---- the map: the chat on the left, its agents to the right of it, their own agents further right
  function lay(turn) {
    const kids = id => turn.agents.filter(a => (a.parent || null) === id || (id === null && a.parent && !turn.agents.some(b => b.id === a.parent)));
    const pos = new Map(); let y = 0, deep = 0;
    const walk = (id, d) => { const k = kids(id), top = y; deep = Math.max(deep, d); for (const a of k) { const from = y; walk(a.id, d + 1); if (y === from) y += H + GAPY; pos.set(a.id, { x: d * (W + GAPX), y: (from + y - H - GAPY) / 2 }); } return (top + y - H - GAPY) / 2; };
    const mid = walk(null, 1); pos.set(null, { x: 0, y: Math.max(0, mid) });
    return { pos, w: Math.max(...[...pos.values()].map(p => p.x)) + W, h: Math.max(H, y - GAPY) };
  }
  const keyOf = (turn, i) => turn.agents[0].id + ':' + i, sentIn = turn => (turn.sent || []).map((x, i) => ({ ...x, id: keyOf(turn, i) })).filter(x => KINDS[x.kind]);
  /** What each link of a turn is for, whether or not it has passed yet: [{from, to, kind, n, items}]. A task goes out, a result or a review comes back; the rest is known once it is sent. */
  function flows(turn) {
    const has = id => turn.agents.some(a => a.id === id) ? id : null, out = new Map();
    const add = (from, to, kind, n, sum = '') => {
      from = has(from); to = has(to); if (from === to) return;
      const k = [from, to, kind].join('>'), cur = out.get(k) || { from, to, kind, n: 0, items: [] };
      cur.n += n; if (sum) cur.items.push(sum); out.set(k, cur);
    };
    for (const a of turn.agents) { add(a.parent, a.id, 'plan', 0); add(a.id, a.parent, a.gives || 'final', 0); }
    for (const x of sentIn(turn)) { add(x.from, x.to, x.kind, 1, summaryOf(x)); if (x.kind === 'final' && byId(x.to)?.gives === 'review') add(x.to, x.from, 'review', 0); }
    return [...out.values()];
  }
  // What is selected is an agent's id, '~turn' for the chat in that turn, or '~turn|one|other' for the link between two
  const pair = (me, a, b) => `~${me}|${[a || '', b || ''].sort().join('|')}`, called = id => id && byId(id)?.name || 'the chat';
  /** Whatever is new since the last look sets off along its link. What was there before is only counted. */
  function depart() {
    const ids = turns.filter(t => t.agents.length).flatMap(sentIn).map(x => x.id), t = performance.now();
    if (known && !calm.matches) ids.filter(i => !known.has(i)).forEach((i, n) => fly.set(i, t + n * 180));
    known = new Set(ids);
  }
  /** Everything a turn sent, once more in order. Long ones go faster. */
  function replay(turn) {
    const all = sentIn(turn), was = playing; fly.clear(); playing = null; down = 0;
    if (was !== turn.agents[0].id) { const step = Math.min(500, 20000 / all.length); let t = performance.now() + 100; playing = turn.agents[0].id; all.forEach((x, i) => { if (i) t += x.ts - all[i - 1].ts < .3 ? step / 4 : step; fly.set(x.id, t); }); }
    draw();
  }
  /** How far a link between two agents of one column bows out. The way up runs outside the way down. */
  const bow = (a, b) => 42 + 66 * (Math.min(4, Math.max(1, Math.round(Math.abs(b.y - a.y) / (H + GAPY)))) - 1) + (b.y < a.y ? 33 : 0);
  /** Cards narrow until the widest turn fits beside the chat, as far as their names stay readable. */
  function fit(list) {
    [W, GAPX] = map.clientWidth < 620 ? [218, 64] : [218, 92]; const room = map.clientWidth - 34; if (room < 100) return; let w = 218;
    for (const t of list) {
      const { pos, w: wide } = lay(t), cols = Math.round((wide - W) / (W + GAPX)) + 1; let need = wide;
      for (const x of sentIn(t)) { const a = pos.get(x.from), b = pos.get(x.to); if (a && b && a !== b && a.x === b.x) need = Math.max(need, a.x + W + bow(a, b) + 8); }
      w = Math.min(w, W - (need - room) / cols);
    }
    W = Math.max(124, Math.floor(w));
  }
  /** The links of a turn: one arrow each way. Between a sender and its agent they run side by side, between two agents of one column they bow out to the right. */
  function wire(turn, pos) {
    const links = new Map(), has = id => pos.has(id) ? id : null; let far = 0;
    const link = (from, to, state) => {
      from = has(from); to = has(to); const k = from + '>' + to; if (from === to) return null; if (links.has(k)) return links.get(k);
      const a = pos.get(from), b = pos.get(to), ya = a.y + H / 2, yb = b.y + H / 2, dy = Math.sign(yb - ya); let l;
      if (a.x === b.x) {
        const out = bow(a, b), x = a.x + W, o = dy < 0 ? 8 : 20, c = x + out / .75; far = Math.max(far, x + out + 8);
        l = { d: `M${x} ${ya + dy * o}C${c} ${ya + dy * o} ${c} ${yb - dy * o} ${x} ${yb - dy * o}`, tip: [x, yb - dy * o, -1] };
      } else {
        const on = b.x > a.x ? 1 : -1, x1 = on > 0 ? a.x + W : a.x, x2 = on > 0 ? b.x : b.x + W, m = (x1 + x2) / 2 + dy * 7, y1 = ya - on * 9, y2 = yb - on * 9;
        l = { d: `M${x1} ${y1}C${m} ${y1} ${m} ${y2} ${x2} ${y2}`, tip: [x2, y2, on] };
      }
      links.set(k, Object.assign(l, { state, from, to })); return l;
    };
    for (const a of turn.agents) { link(a.parent, a.id, a.status); if (!turn.sent && /completed|failed/.test(a.status)) link(a.id, a.parent, a.status); }
    const t = performance.now(), moving = [];
    for (const x of sentIn(turn)) {
      const l = link(x.from, x.to, x.kind === 'fail' ? 'failed' : 'back'); if (l && fly.has(x.id)) moving.push(h('div.fly', { style: { 'offset-path': `path("${l.d}")`, 'animation-delay': fly.get(x.id) - t + 'ms', 'animation-duration': FLY + 'ms' } }, shape(x.kind)));
    }
    const both = new Map(), me = turn.agents[0].id, allSent = sentIn(turn);      // the two ways between a pair are pressed as one
    for (const l of links.values()) {
      const k = pair(me, l.from, l.to), [x, y, on] = l.tip; let g = both.get(k);
      if (!g) {
        const passed = allSent.filter(m => (has(m.from) === l.from && has(m.to) === l.to) || (has(m.from) === l.to && has(m.to) === l.from)).map(summaryOf).filter(Boolean);
        both.set(k, g = ns('g', { class: 'wire' + (k === sel ? ' on' : '') }));
        const t = ns('title', {}); t.textContent = `Between ${called(l.from)} and ${called(l.to)}` + (passed.length ? ': ' + passed.at(-1) : ''); g.append(t); g.onclick = () => pick(k);
      }
      g.append(ns('path', { d: l.d, class: 'hit' }), ns('path', { d: l.d, class: 'edge ' + l.state }), ns('path', { d: `M${x - on * 8} ${y - 4}L${x - on * 2} ${y}L${x - on * 8} ${y + 4}`, class: 'tip ' + l.state }));
    }
    return { lines: [...both.values()], over: moving, far };
  }
  function draw() {
    clearTimeout(again); const t = performance.now(), held = 260 - (t - down);
    if (down && held > 0) { again = setTimeout(draw, held); return; }      // a redraw in the middle of a press would swallow the click
    for (const [k, at] of fly) if (at + FLY <= t) fly.delete(k); if (!fly.size) playing = null; else again = setTimeout(draw, Math.max(16, Math.min(...fly.values()) + FLY - t));
    const shown = turns.filter(x => x.agents.length); fit(shown);
    const kinds = new Set(turns.flatMap(x => x.agents.length ? sentIn(x).map(y => y.kind) : [])); legend.hidden = !kinds.size; if (legend.dataset.has !== [...kinds].join()) { legend.dataset.has = [...kinds].join(); put(legend, Object.keys(KINDS).filter(k => kinds.has(k)).map(k => h('span', shape(k), KINDS[k][0]))); }
    const run = all().filter(a => a.status === 'running').length, n = all().length;
    note.textContent = !n ? '' : `${n} agent${n > 1 ? 's' : ''}${run ? `, ${run} working` : ''}, ${num(all().reduce((s, a) => s + (now(a).tokens || a.tokens), 0))} tokens`;
    if (!n) { put(map, h('div.none', h('p', 'No agents in this chat yet.'), h('p.muted', 'Agents work on separate jobs at the same time, each with its own context, and report back to the chat. They appear here as they start.'))); return; }
    const focus = map.contains(document.activeElement) && document.activeElement.dataset.id, end = map.scrollHeight - map.scrollTop - map.clientHeight < 40;
    put(map, ...shown.map(turn => {
      const { pos, w: wide, h: hh } = lay(turn), { lines, over, far } = wire(turn, pos), w = Math.max(wide, far), svg = ns('svg', { width: w, height: hh, 'aria-hidden': 'true' }), t0 = Math.min(...turn.agents.map(a => a.start)), t1 = Math.max(t0 + 1, ...turn.agents.map(a => a.end || Date.now() / 1000));
      svg.append(...lines);
      const at = id => { const p = pos.get(id); return { left: p.x + 'px', top: p.y + 'px', width: W + 'px', height: H + 'px' }; };
      const card = a => { const v = now(a), span = t1 - t0, e = a.end || t1, role = roleOf(a, turn), func = funcOf(a, turn);
        return h('button.agent', { class: a.status + (asks(a) ? ' asks' : '') + (a.id === sel ? ' on' : ''), style: at(a.id), data: { id: a.id }, onclick: () => pick(a.id), 'aria-pressed': String(a.id === sel), title: `${a.name} (${modelOf(a)})\nFunction: ${func}\nWorking on: ${workingOn(a)}` },
          h('span.an', h('span.dot', asks(a) ? '?' : a.status === 'running' ? h('span.spin') : { completed: '✓', failed: '✗' }[a.status] || '–'), h('b', a.name)),
          h('small', asks(a) ? `${role}: needs your answer` : a.status === 'running' ? `${role}: ${v.now || a.steps.at(-1)?.name || 'starting'}` : func),
          h('small', [a.model || chatModel(), secs((a.end || Date.now() / 1000) - a.start), `${v.tools || a.tools || a.steps.length} steps`, `${num(v.tokens || a.tokens)} tokens`].filter(Boolean).join('  ')),
          h('i.span', { title: 'When it ran, against the others in this turn' }, h('b', { style: { left: 100 * (a.start - t0) / span + '%', width: Math.max(2, 100 * (e - a.start) / span) + '%' } }))); };
      const me = turn.agents[0].id, busyKids = turn.agents.filter(a => a.status === 'running');
      return h('section.aturn', h('div.row', h('p.muted.grow', { title: turn.prompt }, turn.prompt.startsWith('Use the Agent tool to send') ? 'Agents you sent' : turn.prompt.slice(0, 160)), !calm.matches && turn.sent?.length && h('button', { title: 'Show again what passed between them', data: { id: 'replay:' + me }, onclick: () => replay(turn) }, playing === me ? 'Stop' : 'Replay')), h('div.aflow', { style: { width: w + 'px', height: hh + 'px' } }, svg,
        h('button.agent.lead', { class: sel === '~' + me ? 'on' : '', style: at(null), data: { id: '~' + me }, onclick: () => pick('~' + me), 'aria-pressed': String(sel === '~' + me), title: 'Orchestrator: coordinates the agents and gathers their reports' },
          h('span.an', icon('chat'), h('b', S.sessions.get(sid)?.title || 'This chat')),
          h('small', 'Orchestrator' + (chatModel() ? ', ' + chatModel() : '')),
          h('small', busyKids.length ? `waiting for ${busyKids.length} agent${busyKids.length > 1 ? 's' : ''}` : 'has the reports')), turn.agents.map(card), over));
    }));
    if (focus) map.querySelector(`[data-id="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
    if (end || last !== all().at(-1).id) map.scrollTop = map.scrollHeight; last = all().at(-1).id;
  }
  map.onpointerdown = () => { down = performance.now(); };
  const pick = id => { down = 0; sel = sel === id ? null : id; draw(); detail(); (map.querySelector('.agent.on') || map).focus({ preventScroll: true }); };
  map.onkeydown = e => {
    const list = all(), i = list.findIndex(a => a.id === (document.activeElement.dataset.id || sel)), d = { ArrowDown: 1, j: 1, ArrowRight: 1, l: 1, ArrowUp: -1, k: -1, ArrowLeft: -1, h: -1 }[e.key];
    if (d && list.length) { e.preventDefault(); e.stopPropagation(); const a = list[Math.max(0, Math.min(list.length - 1, i + d))]; const b = map.querySelector(`[data-id="${CSS.escape(a.id)}"]`); b?.focus(); b?.scrollIntoView({ block: 'nearest', inline: 'nearest' }); }
    else if (e.key === 'Escape' && sel) { e.stopPropagation(); pick(sel); }
  };

  // ---- one agent, the chat, or a link
  /** One line for each kind of thing: its shape, name, short summary of what was sent, with whom, and how often so far. */
  const kindsOf = (list, end) => h('div.flows', Object.keys(KINDS).filter(k => list.some(f => f.kind === k)).map(k => {
    const at = list.filter(f => f.kind === k), n = at.reduce((s, f) => s + f.n, 0), who = [...new Set(at.map(f => called(f[end])))];
    const sums = [...new Set(at.flatMap(f => f.items || []).filter(Boolean))];
    const what = sums.length ? sums.slice(-3).join(' · ') : n ? 'sent' : 'not sent yet';
    return h('div', shape(k), h('span', h('b', KINDS[k][0]), ` ${end === 'from' ? 'from' : 'to'} ${who.length > 3 ? who.length + ' agents' : who.join(', ')}: ${what}`), h('small.muted', n ? n > 1 ? n + ' times' : 'once' : 'none so far'));
  }));
  const inOut = (list, id) => [['Comes in', 'to', 'from'], ['Goes out', 'from', 'to']].flatMap(([name, mine, end]) => { const l = list.filter(f => f[mine] === id); return l.length ? [h('h3', name), kindsOf(l, end)] : []; });
  const fact = (name, val) => val && h('div', h('dt', name), h('dd', val));
  function between() {
    const [me, ...ends] = sel.slice(1).split('|'), turn = turns.find(t => t.agents[0]?.id === me); side.hidden = !turn; if (!turn) return;
    const list = flows(turn), [a, b] = ends.map(e => e || null), has = id => turn.agents.some(x => x.id === id) ? id : null;      // the chat sorts first
    const running = turn.agents.filter(x => x.status === 'running');
    const orchStatus = running.length ? `Waiting for ${running.map(x => x.name).join(', ')}` : chatRow().status === 'working' ? 'Combining reports in the chat' : 'Has the reports';
    const pairMsgs = ends.length ? sentIn(turn).filter(m => m.text && ((has(m.from) === a && has(m.to) === b) || (has(m.from) === b && has(m.to) === a))) : [];
    put(side, h('div.row', h('h2', ends.length ? `Between ${called(a)} and ${called(b)}` : S.sessions.get(sid)?.title || 'This chat'), h('span.grow'),
      !ends.length && h('button', { onclick: () => askOrch.toggle(true) }, 'Ask orchestrator'), ib('x', 'Close', () => pick(sel))),
      !ends.length && h('dl.rfacts', fact('Function', 'Orchestrator — coordinates the subagents and gathers their reports'), fact('Working on', orchStatus), fact('Model', chatModel() || 'default')),
      ends.length ? [kindsOf(list.filter(f => f.from === a && f.to === b), 'to'), kindsOf(list.filter(f => f.from === b && f.to === a), 'to'),
        ...pairMsgs.map(m => h('details.passed', h('summary', shape(m.kind), h('span', `${KINDS[m.kind]?.[0] || 'Message'} from ${called(m.from)}`), h('small.muted', summaryOf(m))), h('p.brief', m.text)))]
        : inOut(list, null));
  }
  function detail() {
    const link = sel?.[0] === '~'; side.classList.toggle('short', !!link); if (link) return between();
    const a = byId(sel); side.hidden = !a; if (!a) return;
    const turn = turns.find(t => t.agents.includes(a));
    const y = side.scrollTop, msgs = turns.flatMap(t => t.sent ? t.sent.filter(m => m.text) : t.messages).filter(m => m.to === a.id || m.from === a.id), task = a.status === 'running' && a.task && live[a.task];
    put(side, h('div.row', h('h2', a.name), h('span.grow'), asks(a) && h('button.primary', { onclick: () => L.open({ kind: 'chat', key: sid, title: S.sessions.get(sid)?.title || 'Chat' }) }, 'Answer it'), task && h('button', { onclick: guard(async () => { await api(`sessions/${sid}/agents`, { stop: a.task }); toast('Stopping ' + a.name); }) }, 'Stop'),
      a.report && h('button', { onclick: () => { emit('quote', { ref: { label: 'agent ' + a.name, text: a.report } }); } }, 'Refer to this'), ib('x', 'Close', () => pick(a.id))),
      h('dl.rfacts', fact('Function', funcOf(a, turn)), fact('Working on', workingOn(a)),
        fact('Model', [modelOf(a), a.type, STATE[a.status] || a.status, a.background && 'in the background'].filter(Boolean).join(', '))),
      ...inOut(flows(turn), a.id),
      h('h3', 'What it was asked'), h('p.brief', a.prompt),
      ...msgs.map(m => h('details.passed', h('summary', m.kind && shape(m.kind), h('span', `${m.kind ? KINDS[m.kind]?.[0] : 'Message'} ${m.to === a.id ? 'from' : 'to'} ${byId(m.to === a.id ? m.from : m.to)?.name || 'the chat'}`), h('small.muted', summaryOf(m))), h('p.brief', m.text))),
      h('h3', `Steps ${a.steps.length || ''}`), a.steps.length ? h('div.steps', a.steps.slice(-60).map(s => h('div', h('span.st', { class: s.ok === false ? 'bad' : s.ok ? 'ok' : '' }, s.ok === false ? '✗' : s.ok ? '✓' : '·'), h('b', s.name), h('span.arg', s.arg)))) : h('p.muted', 'None yet.'),
      a.report && h('h3', a.status === 'failed' ? 'What went wrong' : 'What it reported'), a.report && md(h('div.md', { data: { ask: 'the report from ' + a.name, sid } }), a.report, { paths: true })); side.scrollTop = y;
  }

  // ---- sending
  function drawForm() {
    form.hidden = !asking; if (!asking) return;
    const types = S.catalog.agents?.length ? S.catalog.agents : [{ name: 'general-purpose', description: '' }, { name: 'Explore', description: 'Read only' }];
    const sendAll = guard(async () => { const j = jobs.filter(x => x.task.trim()); if (!j.length) return toast('Say what the agent should do.'); await api(`sessions/${sid}/agents`, { jobs: j, team: team && j.length > 1 }); jobs = [{ task: '', type: '', model: '' }]; asking = false; drawForm(); toast(j.length > 1 ? `Sending ${j.length} agents` : 'Sending the agent'); });
    const sel = (j, k, name, opts) => h('select', { 'aria-label': name, onchange: e => { j[k] = e.target.value; } }, opts.map(([v, n, t]) => h('option', { value: v, selected: j[k] === v, title: t || '' }, n)));
    put(form, ...jobs.map((j, i) => h('div.ajob', h('textarea', { rows: 2, value: j.task, 'aria-label': `Job for agent ${i + 1}`, placeholder: i ? 'Another job, done at the same time' : 'What should this agent do? Say what to report back.', oninput: e => { j.task = e.target.value; }, onkeydown: e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); sendAll(); } if (e.key === 'Escape') { asking = false; drawForm(); map.focus(); } } }),
      h('div.row', sel(j, 'type', 'Kind of agent', [['', 'Claude picks the kind'], ...types.map(a => [a.name, a.name, a.description])]), sel(j, 'model', 'Model', [['', 'Same model as the chat'], ['haiku', 'Haiku'], ['sonnet', 'Sonnet'], ['opus', 'Opus']]), h('span.grow'), jobs.length > 1 && ib('x', 'Remove', () => { jobs.splice(i, 1); drawForm(); })))),
      jobs.length > 1 && h('label.check', h('input', { type: 'checkbox', checked: team, onchange: e => { team = e.target.checked; } }), 'They work together and message each other'),
      h('div.row', jobs.length < 10 && h('button', { onclick: () => { jobs.push({ ...jobs.at(-1), task: '' }); drawForm(); form.querySelectorAll('textarea')[jobs.length - 1].focus(); } }, 'Add another'), h('small.muted.grow', 'Each agent reads its own context, so more agents use more tokens. Haiku costs least.'), h('button.primary', { onclick: sendAll }, jobs.length > 1 ? `Send ${jobs.length} agents` : 'Send agent')));
    if (!touch.matches) form.querySelector('textarea').focus();
  }

  const rest = every(1000, () => { if (!el.hidden && all().some(a => a.status === 'running')) draw(); });
  const offs = [on('session', m => { if (m.sid === sid && ['agent', 'tool', 'done', 'user'].includes(m.ev.t)) soon(); }), on('agent', m => { if (m.sid === sid) { live[m.agent.task] = m.agent; draw(); if (sel && getSelection().isCollapsed) detail(); } }), on('rows', () => { if (all().some(a => a.status === 'running') && !S.sessions.get(sid)?.agents) soon(); }), on('resync', soon), on('perm', m => { if (m.sid === sid) soon(); }), on('perm_done', m => { if (m.sid === sid) soon(); }), on('gone', m => { if (m.sid === sid) L.close(tab.id); }), on('sendagents', s => { if (s === sid) { asking = true; askOrch.toggle(false); drawForm(); } })];
  drawForm(); load().then(() => { if (!all().length) { asking = auto = true; drawForm(); } }).catch(e => put(map, h('p.err', e.message)));
  return { focus: () => { if (askOrch.isOpen()) askOrch.focus(); else if (asking) form.querySelector('textarea')?.focus(); else map.focus({ preventScroll: true }); }, show: soon, close() { dead = true; clearTimeout(again); rest(); offs.forEach(f => f()); } };
} });
