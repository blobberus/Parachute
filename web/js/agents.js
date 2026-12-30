// The agent map: who sent whom, what each one is doing, and what came back. Also sends and stops them.
import { h, api, put, ib, icon, md, toast, guard, num, touch, mobile } from './util.js';
import { S, on, emit } from './store.js';
import * as L from './layout.js';

let W = 218, GAPX = 54; const H = 74, GAPY = 12;
const STATE = { running: 'working', completed: 'done', failed: 'failed', stopped: 'stopped', killed: 'stopped' };
const secs = s => s < 60 ? Math.max(0, Math.round(s)) + 's' : Math.floor(s / 60) + 'm ' + Math.round(s % 60) + 's';
const ns = (t, a) => { const e = document.createElementNS('http://www.w3.org/2000/svg', t); for (const k in a) e.setAttribute(k, a[k]); return e; };

export const openAgents = sid => L.open({ kind: 'agents', key: sid, title: 'Agents' }, 'side');

L.register('agents', { icon: 'agents', open(tab, el) {
  const sid = tab.key, map = h('div.amap', { tabIndex: 0, 'aria-label': 'Agent map. Arrow keys move between agents.' }), side = h('div.adetail', { hidden: true }), form = h('div.aform'), note = h('span.grow.muted');
  let turns = [], live = {}, asking4 = new Set(), sel = null, dead = false, jobs = [{ task: '', type: '', model: '' }], asking = false, auto = false, last = '';
  el.append(h('div.vbar', note, h('button', { onclick: () => { asking = !asking; drawForm(); } }, 'Send agents')), form, h('div.abody', map, side));
  const all = () => turns.flatMap(t => t.agents), byId = id => all().find(a => a.id === id);
  const now = a => live[a.task] || {}, asks = a => a.status === 'running' && asking4.has(a.task);

  const load = async () => {
    const d = await api(`sessions/${sid}/agents`); if (dead) return;
    turns = d.turns; live = Object.fromEntries(d.live.map(a => [a.task, a])); asking4 = new Set(d.asking); draw(); detail();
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
  function draw() {
    [W, GAPX] = mobile.matches ? [148, 34] : [218, 54];
    const run = all().filter(a => a.status === 'running').length, n = all().length;
    note.textContent = !n ? '' : `${n} agent${n > 1 ? 's' : ''}${run ? `, ${run} working` : ''}, ${num(all().reduce((s, a) => s + (now(a).tokens || a.tokens), 0))} tokens`;
    if (!n) { put(map, h('div.none', h('p', 'No agents in this chat yet.'), h('p.muted', 'Agents work on separate jobs at the same time, each with its own context, and report back to the chat. They appear here as they start.'))); return; }
    const end = map.scrollHeight - map.scrollTop - map.clientHeight < 40;
    put(map, ...turns.map(turn => {
      const { pos, w, h: hh } = lay(turn), svg = ns('svg', { width: w, height: hh, 'aria-hidden': 'true' }), t0 = Math.min(...turn.agents.map(a => a.start)), t1 = Math.max(t0 + 1, ...turn.agents.map(a => a.end || Date.now() / 1000));
      for (const a of turn.agents) {
        const p = pos.get(turn.agents.some(b => b.id === a.parent) ? a.parent : null), c = pos.get(a.id), x1 = p.x + W, y1 = p.y + H / 2, x2 = c.x, y2 = c.y + H / 2, m = (x1 + x2) / 2;
        svg.append(ns('path', { d: `M${x1} ${y1}C${m} ${y1} ${m} ${y2} ${x2} ${y2}`, class: 'edge ' + a.status }));
        svg.append(a.status === 'completed' ? ns('path', { d: `M${x1 + 8} ${y1 - 4}L${x1 + 2} ${y1}L${x1 + 8} ${y1 + 4}`, class: 'tip completed' }) : ns('path', { d: `M${x2 - 8} ${y2 - 4}L${x2 - 2} ${y2}L${x2 - 8} ${y2 + 4}`, class: 'tip ' + a.status }));
        const said = turn.messages.filter(x => x.to === a.id).length;
        if (said) { const tx = ns('text', { x: m, y: (y1 + y2) / 2 - 5, class: 'said' }); tx.textContent = `+${said}`; svg.append(tx); }
      }
      const at = id => { const p = pos.get(id); return { left: p.x + 'px', top: p.y + 'px', width: W + 'px', height: H + 'px' }; };
      const card = a => { const v = now(a), span = t1 - t0, e = a.end || t1;
        return h('button.agent', { class: a.status + (asks(a) ? ' asks' : '') + (a.id === sel ? ' on' : ''), style: at(a.id), data: { id: a.id }, onclick: () => pick(a.id), 'aria-pressed': String(a.id === sel), title: a.name },
          h('span.an', h('span.dot', asks(a) ? '?' : a.status === 'running' ? h('span.spin') : { completed: '✓', failed: '✗' }[a.status] || '–'), h('b', a.name)),
          h('small', asks(a) ? 'needs your answer' : a.status === 'running' ? v.now || a.steps.at(-1)?.name || 'starting' : `${a.type}${a.model ? ', ' + a.model : ''}`),
          h('small', [secs((a.end || Date.now() / 1000) - a.start), `${v.tools || a.tools || a.steps.length} steps`, `${num(v.tokens || a.tokens)} tokens`].join('  ')),
          h('i.span', { title: 'When it ran, against the others in this turn' }, h('b', { style: { left: 100 * (a.start - t0) / span + '%', width: Math.max(2, 100 * (e - a.start) / span) + '%' } }))); };
      return h('section.aturn', h('p.muted', { title: turn.prompt }, turn.prompt.startsWith('Use the Agent tool to send') ? 'Agents you sent' : turn.prompt.slice(0, 160)), h('div.aflow', { style: { width: w + 'px', height: hh + 'px' } }, svg,
        h('div.agent.lead', { style: at(null) }, h('span.an', icon('chat'), h('b', S.sessions.get(sid)?.title || 'This chat')), h('small', turn.agents.some(a => a.status === 'running') ? 'waiting for reports' : 'has the reports')), turn.agents.map(card)));
    }));
    if (end || last !== all().at(-1).id) map.scrollTop = map.scrollHeight; last = all().at(-1).id;
  }
  const pick = id => { sel = sel === id ? null : id; draw(); detail(); map.querySelector('.agent.on')?.focus({ preventScroll: true }); };
  map.onkeydown = e => {
    const list = all(), i = list.findIndex(a => a.id === (document.activeElement.dataset.id || sel)), d = { ArrowDown: 1, j: 1, ArrowRight: 1, l: 1, ArrowUp: -1, k: -1, ArrowLeft: -1, h: -1 }[e.key];
    if (d && list.length) { e.preventDefault(); e.stopPropagation(); const a = list[Math.max(0, Math.min(list.length - 1, i + d))]; const b = map.querySelector(`[data-id="${CSS.escape(a.id)}"]`); b?.focus(); b?.scrollIntoView({ block: 'nearest', inline: 'nearest' }); }
    else if (e.key === 'Escape' && sel) { e.stopPropagation(); pick(sel); }
  };

  // ---- one agent
  function detail() {
    const a = byId(sel); side.hidden = !a; if (!a) return;
    const y = side.scrollTop, msgs = turns.flatMap(t => t.messages).filter(m => m.to === a.id), task = a.status === 'running' && a.task && live[a.task];
    put(side, h('div.row', h('h2', a.name), h('span.grow'), asks(a) && h('button.primary', { onclick: () => L.open({ kind: 'chat', key: sid, title: S.sessions.get(sid)?.title || 'Chat' }) }, 'Answer it'), task && h('button', { onclick: guard(async () => { await api(`sessions/${sid}/agents`, { stop: a.task }); toast('Stopping ' + a.name); }) }, 'Stop'),
      a.report && h('button', { onclick: () => { emit('quote', { ref: { label: 'agent ' + a.name, text: a.report } }); } }, 'Refer to this'), ib('x', 'Close', () => pick(a.id))),
      h('p.muted', [a.type, a.model, STATE[a.status] || a.status, a.background && 'in the background'].filter(Boolean).join(', ')),
      h('h3', 'What it was asked'), h('p.brief', a.prompt), ...msgs.flatMap(m => [h('h3', 'Follow-up'), h('p.brief', m.text)]),
      h('h3', `Steps ${a.steps.length || ''}`), a.steps.length ? h('div.steps', a.steps.slice(-60).map(s => h('div', h('span.st', { class: s.ok === false ? 'bad' : s.ok ? 'ok' : '' }, s.ok === false ? '✗' : s.ok ? '✓' : '·'), h('b', s.name), h('span.arg', s.arg)))) : h('p.muted', 'None yet.'),
      a.report && h('h3', a.status === 'failed' ? 'What went wrong' : 'What it reported'), a.report && md(h('div.md', { data: { ask: 'the report from ' + a.name, sid } }), a.report, { paths: true })); side.scrollTop = y;
  }

  // ---- sending
  function drawForm() {
    form.hidden = !asking; if (!asking) return;
    const types = S.catalog.agents?.length ? S.catalog.agents : [{ name: 'general-purpose', description: '' }, { name: 'Explore', description: 'Read only' }];
    const sendAll = guard(async () => { const j = jobs.filter(x => x.task.trim()); if (!j.length) return toast('Say what the agent should do.'); await api(`sessions/${sid}/agents`, { jobs: j }); jobs = [{ task: '', type: '', model: '' }]; asking = false; drawForm(); toast(j.length > 1 ? `Sending ${j.length} agents` : 'Sending the agent'); });
    const sel = (j, k, name, opts) => h('select', { 'aria-label': name, onchange: e => { j[k] = e.target.value; } }, opts.map(([v, n, t]) => h('option', { value: v, selected: j[k] === v, title: t || '' }, n)));
    put(form, ...jobs.map((j, i) => h('div.ajob', h('textarea', { rows: 2, value: j.task, 'aria-label': `Job for agent ${i + 1}`, placeholder: i ? 'Another job, done at the same time' : 'What should this agent do? Say what to report back.', oninput: e => { j.task = e.target.value; }, onkeydown: e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); sendAll(); } if (e.key === 'Escape') { asking = false; drawForm(); map.focus(); } } }),
      h('div.row', sel(j, 'type', 'Kind of agent', [['', 'Claude picks the kind'], ...types.map(a => [a.name, a.name, a.description])]), sel(j, 'model', 'Model', [['', 'Same model as the chat'], ['haiku', 'Haiku'], ['sonnet', 'Sonnet'], ['opus', 'Opus']]), h('span.grow'), jobs.length > 1 && ib('x', 'Remove', () => { jobs.splice(i, 1); drawForm(); })))),
      h('div.row', jobs.length < 10 && h('button', { onclick: () => { jobs.push({ ...jobs.at(-1), task: '' }); drawForm(); form.querySelectorAll('textarea')[jobs.length - 1].focus(); } }, 'Add another'), h('small.muted.grow', 'Each agent reads its own context, so more agents use more tokens. Haiku costs least.'), h('button.primary', { onclick: sendAll }, jobs.length > 1 ? `Send ${jobs.length} agents` : 'Send agent')));
    if (!touch.matches) form.querySelector('textarea').focus();
  }

  const tick = setInterval(() => { if (!el.hidden && !document.hidden && all().some(a => a.status === 'running')) draw(); }, 1000);
  const offs = [on('session', m => { if (m.sid === sid && ['agent', 'tool', 'done', 'user'].includes(m.ev.t)) soon(); }), on('agent', m => { if (m.sid === sid) { live[m.agent.task] = m.agent; draw(); } }), on('rows', () => { if (all().some(a => a.status === 'running') && !S.sessions.get(sid)?.agents) soon(); }), on('resync', soon), on('perm', m => { if (m.sid === sid) soon(); }), on('perm_done', m => { if (m.sid === sid) soon(); }), on('gone', m => { if (m.sid === sid) L.close(tab.id); }), on('sendagents', s => { if (s === sid) { asking = true; drawForm(); } })];
  drawForm(); load().then(() => { if (!all().length) { asking = auto = true; drawForm(); } }).catch(e => put(map, h('p.err', e.message)));
  return { focus: () => { if (asking) form.querySelector('textarea')?.focus(); else map.focus({ preventScroll: true }); }, show: soon, close() { dead = true; clearInterval(tick); offs.forEach(f => f()); } };
} });
