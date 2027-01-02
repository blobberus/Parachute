// A red team or swarm inside the chat that asked for it: a panel among the messages with its state, its plan to approve, its progress and
// its result, and a line above the message box while the panel is out of sight. What is in a panel is the monitor of runs.js.
import { h, icon, ib, put, menu, guard, toast, api, every, dialog, num } from './util.js';
import { S, on, emit } from './store.js';
import { NAMES, STARTS, confirmUsage, known, fetchRun, wanted, unfinished, phase, track, clock, ticking, meter, presses, modelName, asking, monitor, setup, openRun, openForm, showRun } from './runs.js';
import { nameOf } from './providers.js';

const many = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`;
const BUSY = ['working', 'limit'], LOUD = ['review', 'asks', 'stalled', 'failed'];
const sign = now => h('span.st', { class: now }, now === 'working' ? h('span.spin') : { done: '✓', failed: '✗', stopped: '–', paused: '‖', limit: '◷' }[now] || '!');
const NEXT = { failed: 'What is done so far is kept. Retry goes on at the step that failed.', stalled: 'It may be in a long step. Restarting it keeps what is done. Its chat shows what it was doing.', budget: 'What is done so far is kept.' };
const slot = (e, sig, make) => { if (e._sig !== sig) { e._sig = sig; put(e, make()); } };

/** A text that may be long: some lines of it, and all at a press. */
function clip(text, lines = 4) {
  const b = h('button.rclip', { 'aria-expanded': 'false', title: 'Show all of it', style: { '--lines': lines }, onclick: () => { if (getSelection().isCollapsed) b.setAttribute('aria-expanded', String(b.getAttribute('aria-expanded') !== 'true')); } }, h('span', text)); return b;
}
/** The plan to be approved. Everything that will run, who sees it and what it may cost is here, as Start takes it as it stands. */
function plan(r) {
  const p = r.plan, c = r.cast, o = r.options, red = r.kind === 'redteam', own = r.base, fact = (name, ...v) => v.some(Boolean) && h('div', h('dt', name), h('dd', v));
  const side = (x, text, who) => h('section.side', h('h3', x.name), h('small.muted', modelName(who || own)), clip(text, 5));
  const cast = red ? [c.A, c.B, ...(o.jury === 'fresh' ? c.Jury : [])] : [...p.builders.map(b => c[b.name]), o.checker && c.Checker, ...c.Judges], others = [...new Set(cast.filter(Boolean).map(x => x.provider))].filter(x => x !== own.provider);
  const names = list => [...list.reduce((m, x) => m.set(modelName(x), (m.get(modelName(x)) || 0) + 1), new Map())].map(([n, k]) => k > 1 ? `${k} × ${n}` : n).join('; ');
  return [h('p.rq', red ? p.question : ''), !red && clip(p.brief, 6), p.why && h('p.muted', p.worth_it === false ? `The overseer thinks one agent would do here. ${p.why}` : p.why),
    h('div.sides', red ? [side(p.sides[0], p.sides[0].goal, c.A), side(p.sides[1], p.sides[1].goal, c.B)] : p.builders.map(b => side(b, b.approach, c[b.name]))),
    h('dl.rfacts', red ? [fact('Evidence', clip(p.evidence, 3)), fact('Jury', o.jury === 'fresh' ? `${many(c.Jury.length, 'juror')}: ${names(c.Jury)}` : 'The overseer'), fact('Scored on', h('span', p.scores.map((s, i) => h('span', { title: s.what }, (i ? ', ' : '') + s.name)))), fact('Rounds', `${o.rounds}, the first for arguments, the rest for rebuttals`)]
      : [p.checks.length > 0 && fact('Checks', h('span.rcmds', p.checks.map(x => h('code', { title: x.name }, x.command)), h('small.muted', 'Parachute runs these on this computer, in each copy, without asking again.'))), p.setup && fact('Setup', h('span.rcmds', h('code', p.setup))), fact('Better is', p.criteria.join('; ')), fact('Judges', `${o.checker ? `a checker for each version, then ` : ''}${many(c.Judges.length, 'judge')}: ${names(c.Judges)}`)],
      fact('Token budget', `at most ${num(o.budget)}, then it pauses. ${many(cast.filter(Boolean).length + (red ? 0 : p.builders.filter(b => !c[b.name]).length + (o.checker ? p.builders.length - 1 : 0)), 'more agent')}`),
      others.length > 0 && fact('Also goes to', others.map(nameOf).join(' and ')))];
}

/** One panel. `ev` is the event in the chat: one when a run was set up, another with its outcome in `text` when it finished. */
function runBox(ev, hold) {
  const id = ev.id, end = !!ev.text, kind = ev.kind, key = `runbox-${id}${end ? '-end' : ''}`, el = h('section.msg.runbox', { 'aria-label': NAMES[kind], data: { run: id } });
  const title = h('span.rtitle'), state = h('span.rwords'), nums = h('span.rnums'), acts = h('div.row.wrap.racts'), steps = h('div'), why = h('div'), inner = h('div.rin');
  const head = h('button.rhead', { onclick: () => { hold(); flip(); } }, icon(kind === 'swarm' ? 'swarm' : 'scales'), h('span.rname', h('b', NAMES[kind]), ' ', title), h('span.rarrow')), body = h('div.rbox', steps, why, inner);
  if (ev.prompt) el.append(h('article.user', h('span.prompt', '\u276f'), h('div', h('span.ut', '/redteam ' + ev.prompt))));
  el.append(head, h('div.rline', state, nums, acts), body); let gone = false, err = '', mon = null, editing = false, brief = null;
  const act = async what => { try { const x = await api('runs/' + id, { do: what }); known.set(id, x); emit('runnow', x); return x; } catch (e) { toast(e.message, true); } };
  // Whether it is open is kept for as long as its state stays the same: a plan that has just become ready opens, whatever was folded before.
  const isOpen = () => { const r = known.get(id), s = r?.state || brief?.state || '', [was, v] = (localStorage[key] || '').split(' '); return was === s && v ? v === '1' : end ? true : ['working', 'review', 'paused'].includes(s); };
  function flip(open = !isOpen()) { localStorage[key] = `${known.get(id)?.state || brief?.state || ''} ${+open}`; draw(); if (open && !known.get(id)) get(); }
  const get = () => fetchRun(id).catch(e => { if (e.status === 404) gone = true; else err = e.message; draw(); });
  function unmount() { mon?.close(); mon = null; put(inner); inner._sig = ''; }
  function draw() {
    const r = known.get(id), [now, words] = r ? phase(r) : gone ? ['stopped', 'It was deleted'] : err ? ['failed', err] : brief && !unfinished(brief) ? [brief.state, brief.state === 'done' ? 'Completed' : 'Cancelled'] : ['', 'Loading'], open = !gone && isOpen();
    el.dataset.state = now; el.classList.toggle('open', open); head.setAttribute('aria-expanded', String(open)); head.disabled = gone; body.hidden = !open; title.textContent = r?.title || brief?.title || ev.title;
    slot(state, now + words + ev.text, () => [sign(now), h('b', words), ev.text && h('span.muted', ' ' + ev.text)]);
    slot(nums, r ? JSON.stringify([r.state, r.updated, r.live]) : '', () => r ? [now !== 'review' && clock(r), meter(r)] : []);
    slot(acts, [now, !!r, err, r?.approved].join(), () => r ? [now === 'review' && h('button', { onclick: () => { hold(); flip(true); el.scrollIntoView({ block: 'nearest' }); } }, 'Review the plan'), ...presses(r, act), ib('more', 'More', e => menu(e.currentTarget, more(r)))] : err ? [h('button', { onclick: () => { err = ''; draw(); get(); } }, 'Try again')] : []);
    if (!open || !r) return;
    slot(steps, JSON.stringify(Object.values(track(r).children).map(x => x.className)), () => track(r));
    slot(why, now + r.why, () => r.state !== 'done' && (r.why || NEXT[now]) ? h('p.rwhy', r.why, r.why && NEXT[now] && ' ', NEXT[now]) : []);
    if (r.state !== 'review') editing = false;
    const want = editing ? 'edit' : r.state === 'review' ? 'plan' + JSON.stringify([r.plan, r.cast, r.options]) : 'monitor'; if (inner._sig === want) return; unmount(); inner._sig = want;
    if (want === 'monitor') { mon = monitor(id, inner, { inline: true }); mon.show(); }
    else if (editing) { mon = monitor(id, inner, { inline: true, edit: true, back: () => { editing = false; draw(); } }); mon.show(); }
    else put(inner, h('div.rplan', plan(r), h('div.row.wrap.rgo', h('button.primary', { onclick: async e => { const b = e.currentTarget; b.disabled = true; if (!await confirmUsage(r, () => { hold(); editing = true; draw(); }) || !await act('start')) b.disabled = false; } }, STARTS[kind]), h('button', { onclick: () => { hold(); editing = true; draw(); } }, 'Edit plan'), h('button', { onclick: () => act('stop') }, 'Cancel'), h('small.muted', 'Nothing runs until you start it.'))));
  }
  const more = r => [{ label: 'Open full size', hint: 'in a tab of its own', run: () => openRun(id, r.title) }, { label: `New ${NAMES[kind].toLowerCase()}`, run: () => openForm(r.chat, kind) },
    { label: 'Delete this run', hint: 'its chats and copies', bad: true, run: guard(async () => { if (await dialog({ title: `Delete “${r.title}”?`, text: 'Removes the chats of its agents and their copies of the folder. Branches, and changes you put in your folder, stay.', ok: 'Delete', bad: true })) await api('runs/' + id, undefined, 'DELETE'); }) }];
  const offs = [on('runnow', r => { if (r.id === id) draw(); }), on('run_gone', m => { if (m.id === id) { gone = true; unmount(); draw(); } }), on('status', m => { const r = known.get(id); if (r && Object.values(r.agents).some(a => a.sid === m.sid)) draw(); })];
  draw();
  return { id, end, el, draw, tick: () => { if (known.get(id)?.state === 'working') { draw(); ticking(el); } }, open: () => flip(true), told(b) { brief = b; draw(); if (!known.get(id) && (unfinished(b) || isOpen())) get(); }, load: () => { if (!known.get(id)) get(); },
    close() { mon?.close(); offs.forEach(f => f()); } };
}

/** The line that stands for a run on a computer that is only looked at. */
export const runLine = ev => h('p.msg.notice', `${NAMES[ev.kind]}: ${ev.title}. ${ev.text || 'Its panel is on that computer.'}`);

/** All the runs of one chat. o: {sid, row, list, scroller, more (brings in older messages), hold (stops following the end), card (shows a request of an agent)} */
export function chatRuns(o) {
  const boxes = new Map(), dock = h('div.rundock', { hidden: true }), inView = new Set(); let list = [], form = null, asked = new Set(), ready = false, dead = false;
  const at = id => boxes.get(id + '-end') || boxes.get(id), ours = () => list.filter(r => unfinished(known.get(r.id) || r));
  const eye = new IntersectionObserver(es => { for (const e of es) inView[e.isIntersecting ? 'add' : 'delete'](e.target); drawDock(); }, { root: o.scroller, rootMargin: '-30px 0px -10px' });
  function box(ev) {
    const k = ev.id + (ev.text ? '-end' : ''); let b = boxes.get(k); if (!b) { boxes.set(k, b = runBox(ev, o.hold)); eye.observe(b.el); const r = list.find(x => x.id === ev.id); if (r) b.told(r); else { b.load(); list.unshift({ id: ev.id, kind: ev.kind, title: ev.title, state: ev.text ? 'done' : 'working' }); } }
    return b.el;
  }
  /** Above the message box: what is under way or waits for the user while its panel is out of sight. In the chat of an agent, the way back. */
  function drawDock() {
    if (dead) return; const mine = o.row().run, rows = (mine ? [known.get(mine)].filter(Boolean) : ready ? ours().map(x => known.get(x.id)).filter(Boolean) : []).filter(r => mine || !inView.has(at(r.id)?.el));
    dock.hidden = !rows.length; const sig = JSON.stringify(rows.map(r => [r.id, r.title, ...phase(r)])); if (dock._sig === sig) return; dock._sig = sig;
    put(dock, rows.map(r => { const [now, words] = phase(r); return h('button', { class: LOUD.includes(now) ? 'loud' : '', onclick: () => mine ? showRun(r.chat, r.id) : reveal(r.id) }, sign(now), h('span', h('b', mine ? `Part of a ${NAMES[r.kind].toLowerCase()}` : NAMES[r.kind]), ` ${r.title}: ${words}`), h('b.rto', mine ? 'Back to it' : now === 'review' ? 'Review the plan' : 'Show')); }));
  }
  /** Brings a panel into view, from older messages if it has to. One whose message is gone (/clear) gets a place at the end. */
  async function reveal(id) {
    if (!at(id) || !inView.has(at(id).el)) o.hold(); while (!at(id)?.el.isConnected && await o.more());
    if (!at(id)?.el.isConnected) { const r = known.get(id) || await fetchRun(id); o.list.append(box({ id, kind: r.kind, title: r.title, text: '' })); }
    const b = at(id); b.open(); b.el.scrollIntoView({ block: b.el.offsetHeight < o.scroller.clientHeight ? 'nearest' : 'start' });
  }
  function seek() {
    const x = wanted.get(o.sid); if (!x || !ready) return; wanted.delete(o.sid); if (!NAMES[x]) return guard(reveal)(x);
    form?.el.remove(); const el = h('section.msg.runbox.open.runform'); form = { el }; setup(o.sid, x, el, () => { el.remove(); form = null; }); o.list.append(el); setTimeout(() => el.scrollIntoView({ block: 'nearest' }), 150); o.hold();
  }
  /** Requests of the agents, in this chat too: the user need not go looking for the one that asks. */
  const askers = guard(async () => { for (const x of ours()) { const r = known.get(x.id); for (const a of r ? asking(r) : []) if (!asked.has(a.sid)) { asked.add(a.sid); const d = await api(`sessions/${a.sid}/events`); if (!dead) d.perms.forEach(p => o.card(p, a)); } } });
  const offs = [on('runshow', sid => { if (sid === o.sid) seek(); }), on('runnow', r => { if (r.chat === o.sid || r.id === o.row().run) { drawDock(); if (r.chat === o.sid) askers(); } }), on('run_gone', m => { list = list.filter(x => x.id !== m.id); drawDock(); }), on('status', m => { if (S.sessions.get(m.sid)?.run) { if (m.status !== 'waiting') asked.delete(m.sid); drawDock(); } }),
    on('perm', m => { const run = S.sessions.get(m.sid)?.run, r = run && run !== o.row().run && known.get(run); if (r?.chat === o.sid) { asked.add(m.sid); o.card(m.perm, Object.values(r.agents).find(a => a.sid === m.sid)); } }),
    every(1000, () => { if (!o.list.getClientRects().length) return; for (const b of boxes.values()) b.tick(); drawDock(); })];
  return { box, dock, close() { dead = true; eye.disconnect(); boxes.forEach(b => b.close()); offs.forEach(f => f()); }, show() { boxes.forEach(b => b.draw()); drawDock(); },
    /** The chat was read, for the first time or again after the link was lost: `runs` are all it has, seen in its messages or not. */
    async loaded(runs, again) {
      if (form) o.list.append(form.el); const mine = o.row().run; if (mine) { ready = true; if (!known.get(mine) || again) await fetchRun(mine).catch(() => {}); return drawDock(); }
      if (!runs) runs = boxes.size ? (await api(`sessions/${o.sid}/runs`).catch(() => null))?.runs || [] : [];            // a server from before this
      if (dead) return; list = runs; ready = true; for (const r of runs) for (const b of [boxes.get(r.id), boxes.get(r.id + '-end')]) b?.told(r);
      await Promise.all(runs.filter(r => unfinished(r) && (again || !known.get(r.id)) || again && known.get(r.id)).map(r => fetchRun(r.id).catch(() => {}))); asked = new Set(); askers(); drawDock(); seek();
    } };
}
