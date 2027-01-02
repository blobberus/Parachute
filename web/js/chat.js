// A conversation, set like a terminal: prompt, prose, one quiet line per tool.
import { $, h, api, q, icon, ib, md, menu, dialog, toast, guard, num, usd, size, base, join, isAbs, ago, change, diffView, every, mobile, touch, put, via, remote, clearBox, figures } from './util.js';
import { S, on, emit, wsSend, unsent, load, seenChat } from './store.js';
import { words } from './math.js';
import * as L from './layout.js';
import { attach, fromBlob, markup, pickFile, typeOf } from './pictures.js';
import { start as dictate } from './voice.js';
import { drawLoad, localReason, modelMenu, refreshLocal } from './local.js';
import { slash, clearing, models, efforts, modes, reaches, COMMANDS as SLASH } from './slash.js';
import { openAgents } from './agents.js';
import { NAMES as RUNS, known } from './runs.js';
import { chatRuns, runLine } from './runpanel.js';
import { brief as orders, told, answer } from './told.js';
import { questionCard } from './question.js';
import { chooseFile } from './explorer.js';
import { finder } from './find.js';
import { chatFiles, maker, save as keep } from './files.js';
import { BIG, cacheOf, fromSummary } from './cache.js';
import { who, isClaude, modelsOf, providerOf, providerItems, loginItems, laneName, laneOf, nameOf, limitedUntil, waysOn, wayName, nextLogin, accounts } from './providers.js';
import { far, farEvents, farImage, farMenu, copyHere, copyHome, HOME, deviceName } from './devices.js';

export const openFile = (path, o = {}) => L.open({ kind: 'file', key: path, path, title: base(path), line: o.line }, o.where || 'side');
const abs = (cwd, p) => isAbs(p) ? p : join(cwd, p);
const SHORT = { Bash: i => i.command, PowerShell: i => i.command, Read: i => i.file_path, Edit: i => i.file_path, Write: i => i.file_path, NotebookEdit: i => i.notebook_path,
  Glob: i => i.pattern, Grep: i => i.pattern + (i.path ? ' in ' + i.path : ''), WebFetch: i => i.url, WebSearch: i => i.query, Skill: i => i.skill || i.command, Agent: i => i.description, Task: i => i.description, AskUserQuestion: i => (i.questions || []).map(q => q.question).join('  ') };
const brief = (t, cwd) => { let s = SHORT[t.name]?.(t.input) ?? Object.values(t.input || {}).find(v => typeof v === 'string') ?? ''; s = String(s).split('\n')[0]; const c = cwd + '\\'; return s.toLowerCase().startsWith(c.toLowerCase()) ? s.slice(c.length) : s; };

// Thinking and steps between Claude's messages fold into one line, opened by clicking it. Questions and plans keep their own.
const quiet = e => e?.classList.contains('quiet'), isRun = e => e?.classList.contains('run'), foldable = e => quiet(e) || isRun(e) || !!e?.matches('.think');
const EDITS = /^(Edit|Write|NotebookEdit)$/, AGENTS = /^(Agent|Task)$/;
const many = (n, one, more = one + 's') => n && `${n} ${n > 1 ? more : one}`;
function tally(run) {
  const all = [...run.querySelectorAll(':scope > .steps > .tool')], thought = run.querySelector(':scope > .steps > .think'), kind = k => all.filter(d => d.dataset.kind === k).length;
  const bad = all.filter(d => d.querySelector(':scope > summary .st.bad')).length, last = all.at(-1), busy = all.some(d => d.querySelector(':scope > summary .st .spin')), st = run.querySelector('.st');
  put(st, busy ? h('span.spin') : bad ? '✗' : all.length ? '✓' : ''); st.className = 'st ' + (busy ? '' : bad ? 'bad' : 'ok');
  run.querySelector('b').textContent = [thought && 'Thought', many(kind('cmd'), 'command'), many(kind('edit'), 'edit'), many(kind('agent'), 'agent'), many(kind(''), 'step')].filter(Boolean).join(', ');
  run.querySelector('.arg').textContent = (bad ? `${bad} failed, last: ` : '') + (last?.querySelector('.arg').textContent || '');
}
/** Adds a message to a list, folding it into the run of steps before it if it belongs there. */
function fold(list, n) {
  let at = list.lastElementChild;
  if (n.matches('.turned') && at?.matches('.turned')) return at.replaceWith(n);            // passed through on the way to another
  if (!foldable(n) || !foldable(at)) return list.append(n);
  if (!isRun(at)) { const run = h('details.msg.tool.run', h('summary', h('span.st'), h('b'), h('span.arg')), h('div.steps')); at.replaceWith(run); run.lastChild.append(at); at = run; }
  at.lastChild.append(n); tally(at);
}

function toolBody(t, done, cwd, away) {
  const i = t.input || {}, out = [];
  if (t.name === 'Edit' && i.old_string != null) out.push(diffView(change(i.old_string, i.new_string || '')));
  else if (t.name === 'Write') out.push(h('pre', (i.content || '').slice(0, 6000)));
  else if (i.command) out.push(h('pre', i.command));
  else if (Object.keys(i).length && !['Read', 'Glob', 'Grep'].includes(t.name)) out.push(h('pre', JSON.stringify(i, null, 2).slice(0, 6000)));
  if (i.file_path && !away) out.unshift(h('div.row', h('button.link', { onclick: () => openFile(abs(cwd, i.file_path)) }, 'Open file')));
  if (done?.text) out.push(h('pre.out', { class: done.error ? 'err' : '' }, done.text, done.cut ? h('span.muted', `\n${size(done.cut)} more not recorded`) : null));
  return out;
}

const kind = away => ({ icon: 'chat', status: t => (away ? far.rows : S.sessions).get(t.key)?.status, far: away, menu: t => away ? far.rows.has(t.key) ? farMenu(far.rows.get(t.key)) : [] : S.sessions.has(t.key) ? chatMenu(S.sessions.get(t.key)) : [], open(tab, el) {
  const sid = tab.key, row = () => (away ? far.rows : S.sessions).get(sid) || {};           // `away`: on another computer, to read only
  const list = h('div.msgs', { data: { ask: 'this conversation', ...(away ? { away: '1', far: sid } : { sid }) } }), perms = h('div.perms'), older = h('button.link.older', { hidden: true }, 'Show earlier messages');
  const input = h('textarea', { rows: 1, 'aria-label': 'Message Claude', placeholder: touch.matches ? 'Message Claude' : row().plain ? 'Message Claude   / commands' : 'Message Claude   / skills   @ files' });
  const thumbs = h('div.thumbs'), chips = h('div.chips'), sug = h('div.suggest', { hidden: true }), queued = h('div.queued', { hidden: true }), offer = h('div.perm.offer', { hidden: true }), sendB = h('button.send', { 'aria-label': 'Send' });
  const plusB = ib('plus', 'Add a picture or file', e => attach(e.currentTarget, addPic, [{ label: 'Attach a file', hint: 'any size, sent as its path', run: () => pickAny() },
    !touch.matches && !row().plain && { label: 'Attach a file by its path', hint: 'no copy', run: guard(async () => { const p = await chooseFile(row().cwd); if (p) addPath({ name: base(p), path: p }); }) }, !row().plain && { label: 'Mention a file', hint: '@', run: () => { input.value += (/(^|\s)$/.test(input.value) ? '' : ' ') + '@'; input.focus(); input.setSelectionRange(input.value.length, input.value.length); input.oninput(); } }]));
  const micB = ib('mic', 'Dictate (hold Ctrl+Space, or tap it for hands-free)', () => dictate(input, input._voice())), refbox = h('div.refs'), fbox = h('div.refs');
  const down = h('button.down', { hidden: true, 'aria-label': 'Jump to latest', onclick: () => { stick = true; jump(bottom); } }, '↓ latest');
  const blocked = h('span.modelblock', { hidden: true, role: 'status' });
  const box = h('div.composer', perms, offer, h('div.rundocks'), queued, sug, refbox, fbox, thumbs, h('div.inwrap', plusB, input, blocked, micB, sendB), chips);
  const scroller = h('div.scroll', older, list), note = h('div.viewonly'), pinned = h('button.pinned', { hidden: true, title: 'Your message. Click to go to it', onclick: () => { const to = above; stick = false; jump(() => to?.scrollIntoView({ block: 'start' })); } }, h('span.prompt', '❯'), h('span')); el.append(scroller, pinned, down, away ? note : box);
  let tools = new Map(), stick = true, first = 0, live = null, images = [], refs = [], paths = [], hist = -1, dead = false; const makes = maker(sid, away), runs = away ? null : chatRuns({ sid, row, list, scroller, more: () => more(), hold: () => { stick = false; down.hidden = false; }, card: (p, a) => permCard(p, a) });
  if (runs) box.querySelector('.rundocks').replaceWith(runs.dock);

  const bottom = () => { if (stick) scroller.scrollTop = scroller.scrollHeight; };
  /** Goes to a place at once. A flick still rolling would carry the chat on from there. It ends only when the box cannot scroll for a
      few frames, and what it moved meanwhile is undone. */
  const jump = go => {
    if (!touch.matches) return go(); let left = 4; scroller.style.overflow = 'hidden';
    (function hold() { go(); if (--left) requestAnimationFrame(hold); else scroller.style.overflow = ''; })();
  };
  list.addEventListener('load', bottom, true);             // a picture, a formula or a graph takes its height late
  let topWas = 0;                                          // only going up counts as leaving the end: late pictures also move it away
  scroller.addEventListener('scroll', () => { const y = scroller.scrollTop, up = y < topWas - 1; topWas = y; if (scroller.scrollHeight - y - scroller.clientHeight < 60) stick = true; else if (up) stick = false; down.hidden = stick; pin(); }, { passive: true });
  // The message being answered stays in sight: one line at the top once the message itself has scrolled away.
  let above = null, pq = 0;
  const pin = () => { pq ||= requestAnimationFrame(() => {
    pq = 0; const top = scroller.getBoundingClientRect().top, mine = list.querySelectorAll(':scope > .user'); let i = mine.length - 1;
    while (i >= 0 && mine[i].getBoundingClientRect().top >= top + 30) i--;
    above = mine[i]; const show = !!above && above.getBoundingClientRect().bottom < top + 30;
    pinned.hidden = !show; if (show) { const t = above.querySelector('.ut').textContent.trim().split('\n')[0]; if (pinned.lastChild.textContent !== t) pinned.lastChild.textContent = t; }
  }); };
  new ResizeObserver(() => { bottom(); pin(); }).observe(list);

  scroller.oncontextmenu = e => {
    if (touch.matches || e.target.closest('a, img, input, textarea')) return; e.preventDefault();
    const x = getSelection().toString().trim();
    menu(e, [...(x ? [{ label: 'Copy', run: () => navigator.clipboard.writeText(x) }, { label: 'Parallel chat about this passage', hint: 'knows only the passage, costs least', run: () => parallel(away ? 'new' : sid, { keep: false, passage: x, source: row().title, cwd: away ? S.settings.recent_folders[0] || S.home : undefined }) }, !away && { label: 'Parallel chat about it, with this history', run: () => parallel(sid, { passage: x, source: row().title }) }, null].filter(i => i !== false) : []), ...(away ? row().id ? farMenu(row()) : [] : chatMenu(row()))]);
  };
  // ---- messages
  /** Pictures as buttons. A click opens them: showPic in pictures.js. */
  const pics = (names, alt) => Array.isArray(names) && names.length ? h('div.pics', names.map(n => { const url = away ? farImage(sid, n) : `${via}/api/image/${sid}/${n}`; return h('span.pic', h('button', { title: 'Open' }, h('img', { src: url, alt })), ib('down', 'Download', () => keep({ name: 'picture-' + n.slice(0, 6) + n.slice(n.lastIndexOf('.')), url }), 'dl')); })) : null;
  const typed = new Map(), refused = new Set();            // your messages by number, and those a limit sent back: they wait above the box
  function node(ev) {
    const cwd = row().cwd || '';
    if (ev.t === 'unsent') { refused.add(ev.of); typed.get(ev.of)?.remove(); return null; }
    if (ev.t === 'user' && refused.has(ev.seq)) return null;
    if (ev.t === 'run') return away ? runLine(ev) : runs.box(ev);
    if (ev.t === 'user' && ev.by && (row().run || told(ev.text))) return orders(ev, known.get(row().run));
    if (ev.t === 'turned') return h('p.msg.notice.turned', ev.text);
    if (ev.t === 'user' && !ev.ahead) makes.forget();
    if (ev.t === 'user') { const n = h('article.msg.user', h('span.prompt', '❯'), h('div', ev.refs?.map(r => h('small.ref', { title: r.text }, '↩ ' + r.label)), words(h('span.ut'), ev.text), pics(ev.images, 'Picture you sent'), ev.ahead ? h('small.muted.ahead', 'sent during a reply') : null, ev.by ? h('small.muted.ahead', 'sent by ' + ev.by) : null), away ? null : replyB(ev.text, 'my message')); typed.set(ev.seq, n); return n; }
    if (ev.t === 'text') { makes.said(ev.text, p => abs(cwd, p)); const m = h('article.msg.md'); row().run ? answer(m, ev.text, { cwd, paths: !away }) : md(m, ev.text, { cwd, paths: !away }); if (!away) m.append(replyB(ev.text, who(row()) + '’s message')); return m; }
    if (ev.t === 'think') return h('details.msg.think', h('summary', 'Thought'), words(h('div'), ev.text));
    if (ev.t === 'tool') {
      const d = h('details.msg.tool', { class: (ev.parent ? 'sub' : '') + (/^(AskUserQuestion|ExitPlanMode)$/.test(ev.name) || ev.parent ? '' : ' quiet'), data: { kind: ev.input?.command ? 'cmd' : EDITS.test(ev.name) ? 'edit' : AGENTS.test(ev.name) ? 'agent' : '' } }, h('summary', h('span.st', h('span.spin')), h('b', ev.name.replace(/^mcp__(.+?)__/, '$1: ')), h('span.arg', brief(ev, cwd))));
      const t = { ev, d }; tools.set(ev.id, t);
      d.addEventListener('toggle', () => { if (d.open && !t.drawn) { t.drawn = true; d.append(h('div.tbody', toolBody(ev, t.done, cwd, away), pics(t.done?.images, 'Picture from this step'))); } });
      const up = ev.parent && tools.get(ev.parent);                       // an agent's steps go inside its own line
      if (up) { up.subs ||= up.d.appendChild(h('div.subs')); up.subs.append(d); up.d.querySelector('.count').textContent = `${up.subs.children.length} step${up.subs.children.length > 1 ? 's' : ''}`; return null; }
      if (['Agent', 'Task'].includes(ev.name)) d.firstChild.append(h('small.muted.count'), away ? '' : h('button.link', { onclick: e => { e.preventDefault(); openAgents(sid); } }, 'map'));
      return d;
    }
    if (ev.t === 'agent') { const t = tools.get(ev.id); if (t) { t.state = ev.status; const st = t.d.querySelector('.st'); if (ev.status === 'running') put(st, h('span.spin')); else { st.textContent = ev.status === 'completed' ? '✓' : ev.status === 'failed' ? '✗' : '–'; st.className = 'st ' + (ev.status === 'completed' ? 'ok' : ev.status === 'failed' ? 'bad' : ''); } const run = t.d.closest('.run'); if (run) tally(run); } return null; }
    if (ev.t === 'done') {
      const t = tools.get(ev.id); if (!t) return null; t.done = ev; if (t.ev.name === 'Write' && !ev.error && t.ev.input?.file_path) makes.wrote(abs(cwd, t.ev.input.file_path));
      if (t.state === 'running' && !ev.error) return null;                 // launched in the background: its own end marks it
      const st = t.d.querySelector('.st'); st.textContent = ev.error ? '✗' : '✓'; st.className = 'st ' + (ev.error ? 'bad' : 'ok'); const run = t.d.closest('.run'); if (run) tally(run);
      if (t.drawn) { put(t.d.querySelector('.tbody'), ...toolBody(t.ev, ev, cwd, away), pics(ev.images, 'Picture from this step')); }
      // What a tool made is shown in the chat. What Claude only looked at stays inside its step.
      return ev.parent || t.ev.name === 'Read' || !ev.images?.length ? null : h('div.msg', pics(ev.images, 'Picture from ' + t.ev.name.replace(/^mcp__(.+?)__/, '$1: ')));
    }
    if (ev.t === 'result') { settle(); return h('div.msg.fin', makes.row(), ev.error && ev.text ? h('p.err', ev.text) : null, !away && ev.error && /not logged in|run \/login/i.test(ev.text || '') ? h('button.primary', { onclick: () => emit('signin', row().account) }, 'Connect your Claude') : null, h('span', `${(ev.ms / 1000).toFixed(1)}s  ${num(ev.output)} tokens out${ev.cost == null ? '' : '  ' + usd(ev.cost)}`, ev.calls ? `, ${many(ev.calls + (ev.agent_calls || 0), 'call')}` : '', (ev.rebuilt || []).filter(x => x.cause !== 'first').map(x => `, cache rebuilt: ${num(x.tokens)}, ${WHY[x.cause] || x.cause}`))); }
    if (ev.t === 'notice') { if (ev.level === 'error') settle(); return h('p.msg.notice', { class: ev.level === 'error' ? 'err' : '' }, ev.text); }
    return null;
  }
  /** A tool with no result by the end of a turn was interrupted: its spinner must not run on. */
  const settle = () => tools.forEach(t => { if (!t.done || (t.state === 'running' && !row().agents)) { t.done = {}; const s = t.d.querySelector('.st'); s.textContent = '–'; s.className = 'st'; const run = t.d.closest('.run'); if (run) tally(run); } });
  // A line at the end whenever the model is at work and nothing else on screen says so: before its first word, after a step, and for
  // models that do not show their thoughts. It waits a moment after a message, which is mostly the last one of the turn.
  const waiting = h('div.msg.livebar', h('span.spin'), 'thinking'); let calm = 0, calmed = 0;
  function wait() {
    clearTimeout(calmed); const rest = calm - performance.now();
    if (away || !/^(starting|working)$/.test(row().status) || (live && (live.kind !== 'text' || live.el.hasChildNodes())) || [...tools.values()].some(t => !t.done && !t.ev.parent)) return waiting.remove();
    if (rest > 0) { calmed = setTimeout(wait, rest); return waiting.remove(); }
    if (list.lastElementChild !== waiting) { list.append(waiting); bottom(); }
  }
  function add(ev) {
    waiting.remove(); calm = ev.t === 'text' ? performance.now() + 600 : 0; place(ev); wait();
  }
  function place(ev) {
    const n = node(ev);
    if (ev.t === 'user' && live) { live.el.before(n); bottom(); return; }        // typed ahead: the reply being written goes on
    if (ev.t !== 'done' && ev.t !== 'agent' && !ev.parent) dropLive(); if (n) fold(list, n); bottom();
  }
  const laid = events => { const box = h('div'); for (const e of events) { const n = node(e); if (n) fold(box, n); } return [...box.children]; };
  const dropLive = () => { live?.el.remove(); live = null; };

  // Streaming text is re-rendered at most every 60ms, and only the message being written.
  function stream(m) { write(m); wait(); }
  function write(m) {
    if (m.start) { dropLive(); live = { kind: m.start, text: '', el: m.start === 'text' ? h('article.msg.md.live') : h('div.msg.livebar', h('span.spin'), m.start === 'thinking' ? 'thinking' : m.start === 'compacting' ? 'compacting the conversation' : 'preparing ' + (m.name || 'a tool')) }; list.append(live.el); bottom(); if (!m.d) return; }
    if (!live) return; live.text += m.d;
    if (live.kind === 'text' && !live.t) live.t = setTimeout(() => { if (!live) return; live.t = 0; (row().run ? answer : md)(live.el, live.text, { live: true, cwd: row().cwd, paths: true }); wait(); bottom(); }, 60);
  }


  // ---- pictures and references
  const addText = t => { input.value = (input.value ? input.value.trimEnd() + ' ' : '') + t; grow(); draw(); };
  const mark = src => markup(src, (pics, note) => { pics.forEach(addPic); addText(note); input.focus(); });
  function addPic(i) {
    if (images.length >= 20) { toast('A message takes at most 20 pictures.', true); return false; }
    images.push(i); const drop = () => { images = images.filter(x => x !== i); t.remove(); draw(); };
    const t = h('div.thumb', h('button', { title: 'Mark it up', onclick: guard(() => markup(i.url, (pics, note) => { drop(); pics.forEach(addPic); addText(note); })) }, h('img', { src: i.url, alt: 'Attached picture' })), ib('x', 'Remove picture', drop));
    thumbs.append(t); bottom(); draw();
  }
  const replyB = (text, who) => ib('reply', 'Refer to this in your next message', () => addRef({ text, label: who + ': ' + text.replace(/<\/?(font|big|small)\b[^>]*>|[#*`>\s]+/g, ' ').trim().slice(0, 40) }), 'replyb');
  // ---- files: Claude reads them from disk by path, so their size and type do not matter
  function addPath(f) { paths.push(f); drawPaths(); if (!touch.matches) input.focus(); return f; }
  function drawPaths() { put(fbox, paths.map(f => h('span.ref', { title: f.path || 'Uploading' }, h('span', '📎 ' + f.name + (f.path ? '' : ` ${f.pct || 0}%`)), h('button', { 'aria-label': 'Remove file', onclick: () => { f.xhr?.abort(); paths = paths.filter(x => x !== f); drawPaths(); } }, '×')))); draw(); }
  /** Copies a file from this device to the computer the chat runs on, showing how far it has got. */
  function upload(file) {
    if (row().plain && !isClaude(row())) return toast(`${nameOf(row().provider)} cannot open files in a chat without a folder. Paste the text, or switch this chat to Claude.`, true);
    const f = addPath({ name: file.name, path: '', pct: 0 }), x = f.xhr = new XMLHttpRequest();
    x.open('POST', `${via}/api/upload?` + q({ name: file.name }));
    x.upload.onprogress = e => { if (e.lengthComputable) { f.pct = Math.floor(e.loaded / e.total * 100); drawPaths(); } };
    const fail = m => { paths = paths.filter(y => y !== f); drawPaths(); if (m) toast(`${file.name}: ${m}`, true); };
    x.onload = () => { if (x.status === 401) return location.reload(); let d = {}; try { d = JSON.parse(x.responseText); } catch {} if (x.status !== 200 || !d.path) return fail(d.error || `upload failed (${x.status})`); f.path = d.path; f.xhr = null; drawPaths(); };
    x.onerror = () => fail('the upload failed'); x.onabort = () => fail('');
    x.send(file);
  }
  /** Pictures Claude can see go in as pictures, HEIC from an iPhone made into one; anything else, too big, or unreadable here goes as a file. */
  const takeFile = guard(async f => { if (row().provider === 'local') return toast('Local models accept text only.'); if (/^image\/(png|jpe?g|gif|webp|hei[cf]|avif)$/.test(typeOf(f)) && f.size < 30e6) { const p = await fromBlob(f).catch(() => null); if (p) return addPic(p); } upload(f); });
  /** Claude cannot open a HEIC file, which is what an iPhone's photo library gives here, so those go in as pictures. */
  const pickAny = async () => { for (const f of await pickFile({ accept: '' })) /hei[cf]$/.test(typeOf(f)) ? await takeFile(f) : upload(f); };
  function addRef(r) { refs.push(r); drawRefs(); if (!touch.matches) input.focus(); }
  function drawRefs() { put(refbox, refs.map(r => h('span.ref', { title: r.text.slice(0, 600) }, h('span', '↩ ' + r.label), h('button', { 'aria-label': 'Remove reference', onclick: () => { refs = refs.filter(x => x !== r); drawRefs(); } }, '×')))); draw(); }

  // ---- permission requests and questions
  let news = [];                                          // requests that arrive while the chat loads
  const answered = new Set();
  /** `a`: the agent of a run that asks. Its chat shows the request too. */
  function permCard(p, a) {
    if ([...perms.children].some(x => x.dataset.rid === p.rid)) return;
    const ans = (allow, o = {}) => { wsSend({ do: 'answer', sid: a?.sid || sid, rid: p.rid, allow, ...o }); c.remove(); input.focus(); };
    let c;
    if (p.tool === 'AskUserQuestion') {
      c = questionCard(p.input.questions || [], answers => ans(true, { updated: { ...p.input, answers } }), () => ans(false, { message: 'The user skipped the question. Use your judgment.' }));
    } else if (p.tool === 'mcp__parachute__team_run') {
      const i = p.input; c = h('div.perm', h('strong', `Run this as a ${RUNS[i.kind].toLowerCase()}?`), h('div.permbody', h('p', i.why), h('p.muted', i.kind === 'swarm' ? 'Several agents build it separately in private copies, and you get the best version. It costs several times one agent.' : 'Two agents argue it from opposite sides and a jury rules. It costs several times one answer.'), h('details', h('summary', 'What they would work on'), h('p.brief', i.task))),
        h('div.row.end', h('button', { onclick: () => ans(false) }, 'No, go on here'), h('button.primary', { onclick: () => ans(true) }, 'Make the plan')));
    } else if (p.tool === 'ExitPlanMode') {
      const m = h('div.md.plan', { data: { ask: 'the plan', sid } }); md(m, p.input.plan || 'The plan is ready.', { cwd: row().cwd, paths: true });
      c = h('div.perm', h('strong', 'Start building this plan?'), m, h('div.row.end', h('button', { onclick: guard(async () => { const r = await dialog({ title: 'Keep planning', fields: [{ name: 'why', label: 'What should change?', type: 'area', rows: 3 }], ok: 'Send' }); if (r) ans(false, { message: r.why || 'Keep planning.' }); }) }, 'Keep planning'), h('button.primary', { onclick: () => ans(true) }, 'Start')));
    } else {
      const always = p.suggestions.length && p.suggestions.map(s => s.type === 'reach' ? 'stop asking in this chat' : s.type === 'setMode' ? 'accept all edits this session' : s.rules ? 'always allow ' + s.rules.map(r => r.ruleContent ? `${r.toolName}(${r.ruleContent})` : r.toolName).join(', ') : s.type === 'addDirectories' ? 'allow this folder' : 'always allow this').join('; ');
      c = h('div.perm', h('div', h('strong', `Allow ${p.tool.replace(/^mcp__(.+?)__/, '$1: ')}?`), p.reason && h('small.muted', ' ' + p.reason)), h('div.permbody', toolBody({ name: p.tool, input: p.input }, null, row().cwd), p.input.file_path && h('small.muted', p.input.file_path)),
        h('div.row.end', h('button', { onclick: () => ans(false) }, 'Deny'), h('button', { onclick: guard(async () => { const r = await dialog({ title: 'Deny and explain', fields: [{ name: 'why', label: 'What to do instead', type: 'area', rows: 3 }], ok: 'Send' }); if (r) ans(false, { message: r.why }); }) }, 'Deny, and say why'),
          always && h('button', { title: always, onclick: () => ans(true, { always: true }) }, 'Allow, and ' + (always.length > 46 ? 'stop asking' : always)), h('button.primary', { onclick: () => ans(true) }, 'Allow')));
    }
    if (a) c.prepend(h('small.muted', `From “${a.name}”, an agent of the ${RUNS[known.get(S.sessions.get(a.sid)?.run)?.kind || 'redteam'].toLowerCase()}`));
    if (p.agent) c.prepend(h('small.muted', p.agent_name ? `From the agent “${p.agent_name}”` : 'From an agent'));
    c.dataset.rid = p.rid; perms.append(c); bottom();
    if (p.tool === 'AskUserQuestion' && !touch.matches && !input.value && L.activeTab()?.id === tab.id && !el.hidden && (el.contains(document.activeElement) || document.activeElement === document.body)) c.focus({ preventScroll: true });
  }

  // ---- in place of the composer, on another computer's chat
  const drawNote = () => { const s = row(), busy = s.status && s.status !== 'idle'; put(note, h('p', h('b', 'View only'), h('span.muted', s.status === 'waiting' ? ` It waits for an answer on ${deviceName()}.` : busy ? ` It is working on ${deviceName()}.` : ` This chat is on ${deviceName()}.`)), h('button', { onclick: () => chatFiles(sid, true) }, 'Files'), h('button.primary', { disabled: !s.id, onclick: () => copyHere(s) }, 'Copy to my chats')); };

  // ---- composer
  function grow() { if (el.hidden) return; input.style.height = 'auto'; input.style.height = Math.min(input.scrollHeight, innerHeight * .35) + 'px'; }
  // Messages waiting for this turn to end. After a stop or an error they rest until the user says so.
  let shown = '';
  const count = (n, one) => n && `${n} ${one}${n > 1 ? 's' : ''}`;
  /** What a waiting message holds: its text, attached files by name, then pictures and references. */
  const gist = (text, pics, refs) => { const more = [count(pics, 'picture'), count(refs, 'reference')].filter(Boolean).join(', '), t = text.replace(/^Attached file: .*[\\/](.+)$/gm, '📎 $1').replace(/\n{2,}/g, '\n'); return h('span', t, more && h('small.muted', (t ? '  ' : '') + more)); };
  function drawQueue() {
    const r = row(), w = r.queue || [], late = away ? [] : unsent(sid), rest = !r.status || r.status === 'idle', until = !away && rest && S.providers ? limitedUntil(r) : 0, now = JSON.stringify([w, rest, until, r.autocontinue, late.map(o => o.cid), S.online]); if (now === shown) return; shown = now; queued.hidden = !w.length && !late.length && !until;
    const at = until && new Date(until).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
    put(queued, until ? h('div.qhead.limit', h('span', `${who(r)} is at its usage limit until ${at}.${w.length ? ` ${w.length} waiting${r.autocontinue ? ', sent then' : ''}` : r.autocontinue ? ' It continues then' : ''}`), h('span.row', h('button.link', { title: 'Asks again now, in case the limit has lifted', onclick: guard(() => api('sessions/' + sid, { go: true }, 'PATCH')) }, 'Try now'), h('button.link', { 'aria-haspopup': 'menu', onclick: e => { const x = waysOn(row()); menu(e.currentTarget, [{ head: 'Pick up where this left off' }, ...(x.length ? x : [{ label: 'Sign in to another account', run: () => emit('openaccounts') }])]); } }, 'Continue with…'))) : w.length ? h('div.qhead', h('span', rest ? `${w.length} waiting. Paused` : `${w.length} waiting for this turn to end`), h('button.link', { title: rest ? 'Enter in the empty box does this too' : 'They are read at its next step (Ctrl+Enter)', onclick: () => pushOut() }, rest ? 'Carry on' : w.length > 1 ? 'Send all now' : 'Send now')) : null,
      w.map(x => h('div.qrow', h('button.qtext', { title: 'Edit', onclick: () => takeBack(x.id) }, gist(x.text, x.images, x.refs)),
        w.length > 1 && ib('up', 'Send this one now', () => pushOut(x.id)), ib('x', 'Remove', guard(() => api(`sessions/${sid}/queue/${x.id}`, undefined, 'DELETE'))))),
      late.map(o => h('div.qrow.late', h('div.qtext', gist(o.text, o.images.length, o.refs.length)), h('small.muted', S.online ? 'Sending' : 'Waiting for the link'), h('span.spin')))); bottom();
  }
  const pushOut = guard(id => api(`sessions/${sid}/queue`, id ? { id } : {}));
  const takeBack = guard(async id => { const x = await api(`sessions/${sid}/queue/${id}`, undefined, 'DELETE'); if (!x.id) return; input.value = [x.text, input.value].filter(Boolean).join('\n'); x.images.forEach(i => addPic({ ...i, url: `data:${i.type};base64,${i.data}` })); refs.push(...x.refs); drawRefs(); input.oninput(); sug.hidden = true; input.focus(); });
  // The cache: how long it lasts, and a way round paying for it again once it is gone.
  let clock = ''; const tick = () => { const c = cacheOf(row())?.text || ''; if (c !== clock) draw(); };
  function drawOffer() {
    const r = row(), c = cacheOf(r), key = sid + r.called, show = !!c && !c.warm && !c.small && r.context >= BIG && r.summary_at > 0 && (!r.status || r.status === 'idle') && !declined.has(key);
    if (show === !offer.hidden) return; offer.hidden = !show; if (!show) return put(offer);
    put(offer, h('strong', 'Carry on from the summary?'), h('p', `${c.tip} A summary was written at ${new Date(r.summary_at * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}, while the cache was warm. This chat stays as it is either way.`),
      h('div.row.end', h('button', { onclick: () => { declined.add(key); draw(); input.focus(); } }, 'Continue in full'), h('button.primary', { onclick: guard(async () => { const draft = input.value; await fromSummary(row(), { draft }); if (draft) ctx.done(); }) }, 'Start from the summary'))); bottom();
  }
  const cacheMenu = (e, c) => menu(e.currentTarget, [{ head: c.tip }, row().summary_at > 0 && { label: 'New chat from the summary', hint: 'this one stays as it is', run: () => fromSummary(row()) }, { label: 'Compact now', hint: 'summarise to free context', run: () => compact(row()) }, { label: 'What fills the context', run: () => contextView(sid) }].filter(Boolean));
  let checked;
  const checkLocal = () => refreshLocal().catch(() => { if (!dead) { checked = null; blocked.textContent = 'Cannot check local memory. Reconnect to try again.'; } });
  function draw() {
    drawQueue(); drawOffer(); const r = row(), cache = cacheOf(r); clock = cache?.text || ''; const busy = r.status && r.status !== 'idle', ai = who(r), mine = isClaude(r), model = modelsOf(providerOf(r)).find(m => m.value === r.model), levels = efforts(r);
    const local = r.provider === 'local', reason = localReason(r);
    if (local && checked !== r.model) { checked = r.model; checkLocal(); }
    if (!local) checked = null;
    if (reason) sug.hidden = true;
    const unblocked = input.readOnly && !reason;
    input.readOnly = !!reason;
    input.setAttribute('aria-description', reason);
    blocked.hidden = !reason; blocked.textContent = reason;
    if (unblocked) grow();
    plusB.hidden = local || !!reason; micB.hidden = !!reason;
    drawLoad(input, r);
    if (input.dataset.ai !== ai) { input.dataset.ai = ai; input.placeholder = local ? 'Message a local model' : `Message ${ai}` + (touch.matches ? '' : '   / skills   @ files'); input.setAttribute('aria-label', 'Message ' + ai); }
    const halt = busy && (reason || !input.value.trim() && !images.length && !refs.length && !paths.length); sendB.disabled = !!reason && !halt; put(sendB, icon(halt ? 'stop' : 'up')); sendB.setAttribute('aria-label', halt ? 'Stop' : 'Send'); el.classList.toggle('busy', !!busy);
    put(chips,
      S.providers && h('button.chip.ai', { data: { provider: sid }, title: `Who answers (/provider). Ctrl+M goes to the next one.${r.then ? ' The change is made when this reply ends.' : ''}${r.fallback ? ` At a usage limit it goes on with ${wayName(r.fallback, r)}.` : ''}`, 'aria-haspopup': 'menu', onclick: e => menu(e.currentTarget, providerItems(row())) }, ai, r.then && h('span', ` → ${r.then.provider ? nameOf(r.then.provider) : 'other account'}`)),
      h('button.chip.pickmodel', { title: 'Model (/model). Ctrl+Shift+M switches between local and subscription models.', 'aria-haspopup': 'menu', onclick: () => modelMenu(chips, r, models) }, model?.displayName.replace(' (recommended)', '') || (local ? 'Choose local model' : r.model || 'model')),
      h('button.chip', { title: 'Effort (/effort): how long it thinks', hidden: !levels.length, onclick: e => menu(e.currentTarget, levels) }, r.effort ? r.effort + ' effort' : 'auto effort'),
      cache && h('button.chip.cache', { class: cache.warm ? '' : 'cold', title: cache.tip, 'aria-haspopup': 'menu', onclick: e => cacheMenu(e, cache) }, cache.text),
      mobile.matches && r.context > 0 && !local && r.provider !== 'gemini' && h('button.chip', { title: COMPACT, disabled: compacting(r), onclick: () => compact(r) }, '/COMPACT'),
      !local && h('button.chip.auto', { class: r.autocontinue ? 'on' : '', 'aria-pressed': String(!!r.autocontinue), title: r.autocontinue ? 'On: when a usage limit stops this chat, it continues by itself once the limit resets. Parachute has to be running then.' : 'When a usage limit stops this chat, continue by itself once the limit resets.', onclick: guard(() => api('sessions/' + sid, { autocontinue: !r.autocontinue }, 'PATCH')) }, r.autocontinue && r.limit_until * 1000 > Date.now() ? 'continues ' + new Date(r.limit_until * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }) : (r.autocontinue ? '✓ ' : '') + 'autocontinue'),
      !local && h('button.chip', { title: 'What it may do without asking (/mode)', onclick: e => menu(e.currentTarget, modes(r)) }, { manual: 'ask first', acceptEdits: 'accept edits', plan: 'plan', auto: 'auto' }[r.mode] || r.mode),
      mine && !r.plain && h('button.chip', { title: 'Tools loaded at the start of the chat (/tools)', onclick: e => menu(e.currentTarget, SLASH.tools.items(r)) }, r.lean ? 'lean tools' : 'all tools'),
      !local && (S.settings.reach || 'off') !== 'off' && h('button.chip', { title: 'Web reach (/reach): reading YouTube captions in this chat', 'aria-haspopup': 'menu', onclick: e => menu(e.currentTarget, reaches(r)) }, { ask: 'reach asks', auto: 'reach auto' }[r.reach] || 'reach off'),
      !local && !r.plain && h('button.chip', { title: 'Subagents (/agents)', onclick: () => openAgents(sid) }, r.agents ? `${r.agents} agent${r.agents > 1 ? 's' : ''} working` : 'agents'),
      !mine && !local ? h('button.chip', { title: `The ${ai} account this chat uses (Ctrl+S for the next)`, onclick: e => menu(e.currentTarget, [...loginItems(r), null, { label: 'Manage accounts', run: () => emit('openaccounts') }]) }, laneName(laneOf(r)).split(': ')[1]) : S.settings.accounts.length > 1 && h('button.chip', { title: 'The account this chat belongs to. Click to move it.', onclick: e => menu(e.currentTarget, S.settings.accounts.map(a => ({ label: a.name, on: a.id === r.account, run: () => switchAccount(sid, a) }))) }, S.settings.accounts.find(a => a.id === r.account)?.name || 'account'),
      ib('more', 'More', e => menu(e.currentTarget, [{ label: 'Find in this chat', hint: touch.matches ? '' : 'Ctrl+F', run: () => finding.open() }, { label: 'Files from this chat', hint: 'open or download', run: () => chatFiles(sid) },
        !local && r.provider !== 'gemini' && { label: 'Compact now', hint: 'summarise to free context', run: () => compact(r) }, { label: 'What fills the context', run: () => contextView(sid) },
        { label: 'Make a parallel chat', hint: 'same history, carries on separately', run: () => parallel(sid) }, { label: 'Hand off to a fresh chat', hint: 'write a handoff, then start clean', run: () => handoff(sid) },
        mine && !r.plain && { label: 'Continue in a terminal', run: async () => { const t = await api('terms', { kind: 'claude', cwd: r.cwd, account: r.account, resume: r.started ? sid : '' }); L.open({ kind: 'term', key: t.id, title: 'Claude Code' }, 'side'); } }, null,
        { label: 'Rename', run: async () => { const x = await dialog({ title: 'Rename chat', fields: [{ name: 't', label: 'Name', value: r.title }], ok: 'Rename' }); if (x) await api('sessions/' + sid, { title: x.t }, 'PATCH'); } }].filter(x => x !== false))));
  }
  /** `now`: do not wait for the turn to end (Ctrl+Enter). */
  async function submit(now = false) {
    if (localReason(row())) {
      if (row().status && row().status !== 'idle') wsSend({ do: 'interrupt', sid });
      return;
    }
    const local = row().provider === 'local';
    if (local && (images.length || paths.length)) return toast('Local models accept text only. Remove attachments first.');
    if (paths.some(f => !f.path)) return toast('Wait for the file to finish uploading.');
    if (images.reduce((n, i) => n + i.data.length, 0) > 36e6) return toast('These pictures are too big to send together. Remove some.', true);   // the socket takes 40 MB
    if (!images.length && !refs.length && !paths.length) { const own = slash(input.value.trimEnd(), ctx); if (own?.none) return toast(own.none); if (own?.items.length && (own.items.length === 1 || Object.hasOwn(SLASH, input.value.trim().slice(1)))) return guard(own.items.find(i => i.label === input.value.trim())?.run || own.items[0].run)(); }
    const text = [input.value.trim(), paths.map(f => 'Attached file: ' + f.path).join('\n')].filter(Boolean).join('\n\n'), busy = row().status && row().status !== 'idle';
    if (!text && !images.length && !refs.length) { if (row().queue?.length && (now || !busy)) pushOut(); else if (busy && !now) wsSend({ do: 'interrupt', sid }); return; }
    if (local) {
      const model = row().model, draft = input.value;
      try { await refreshLocal(); } catch { return toast('Cannot check memory. Try again when connected.', true); }
      if (dead || localReason(row()) || model !== row().model || draft !== input.value) return;
    }
    wsSend({ do: 'send', sid, text, now, ...(local && { local_model: row().model }), images: images.map(({ type, data }) => ({ type, data })), refs }); images = []; refs = []; paths = []; put(thumbs); put(refbox); put(fbox); clearBox(input); hist = -1; localStorage.removeItem('draft-' + sid); grow(); stick = true; sug.hidden = true; draw();
  }
  sendB.onclick = () => submit();
  input.value = localStorage.getItem('draft-' + sid) || '';
  input.oninput = () => { grow(); suggest(); draw(); input.value ? localStorage.setItem('draft-' + sid, input.value) : localStorage.removeItem('draft-' + sid); };
  input.onkeydown = e => {
    if (input.readOnly && e.key !== 'Escape') return;
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !e.isComposing) { e.preventDefault(); sug.hidden = true; submit(true); return; }
    if (!sug.hidden) {
      const o = [...sug.querySelectorAll('button')], i = o.findIndex(x => x.classList.contains('on'));
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); o[i]?.classList.remove('on'); const n = o[(i + (e.key === 'ArrowDown' ? 1 : -1) + o.length) % o.length]; n.classList.add('on'); n.scrollIntoView({ block: 'nearest' }); return; }
      if (e.key === 'Tab' || e.key === 'Enter') { e.preventDefault(); (o[i] || o[0]).click(); return; }
      if (e.key === 'Escape') { sug.hidden = true; if (/^\/\w+ /.test(input.value) && slash(input.value, ctx)) ctx.done(); e.stopPropagation(); return; }
    }
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && !(touch.matches && mobile.matches)) { e.preventDefault(); submit(); }
    else if (e.key === 'Escape' && row().status !== 'idle') wsSend({ do: 'interrupt', sid });
    else if (e.key === 'ArrowUp' && !input.value && row().queue?.length) { e.preventDefault(); takeBack(row().queue.at(-1).id); }
    else if (e.key === 'ArrowUp' && (!input.value || hist >= 0)) { const u = [...list.querySelectorAll('.user .ut')].reverse(); if (u[hist + 1]) { e.preventDefault(); input.value = u[++hist].textContent; grow(); } }
    else if (e.key === 'ArrowDown' && hist >= 0) { const u = [...list.querySelectorAll('.user .ut')].reverse(); e.preventDefault(); input.value = --hist < 0 ? '' : u[hist].textContent; grow(); }
  };
  input._voice = () => ({ cwd: row().cwd, account: row().account });
  input.onpaste = e => { for (const f of e.clipboardData.files) { e.preventDefault(); takeFile(f); } };
  box.ondragover = e => { if (e.dataTransfer.types.includes('Files')) e.preventDefault(); };
  box.ondrop = e => { if (e.dataTransfer.files.length) { e.preventDefault(); [...e.dataTransfer.files].forEach(takeFile); } };
  // Where the caret is on screen, for the cursor trail.
  input._mirror = () => { const c = getComputedStyle(input), m = h('div', { style: { position: 'absolute', visibility: 'hidden', 'white-space': 'pre-wrap', 'overflow-wrap': 'break-word', width: input.clientWidth + 'px', font: c.font, 'line-height': c.lineHeight, padding: c.padding } }, input.value.slice(0, input.selectionEnd)), s = h('span', '\u200b'); m.append(s); document.body.append(m); const b = input.getBoundingClientRect(), r = { left: b.left + s.offsetLeft, top: b.top + s.offsetTop - input.scrollTop, width: 2, height: s.offsetHeight }; m.remove(); return { ...r, right: r.left + 2, bottom: r.top + r.height }; };

  let sq = 0;
  const ctx = { row: () => ({ ...row(), id: sid }), set: t => { input.value = t; input.focus(); grow(); suggest(); draw(); }, done: () => { clearBox(input); localStorage.removeItem('draft-' + sid); sug.hidden = true; input.focus(); grow(); draw(); } };
  async function suggest() {
    const at = input.selectionEnd, before = input.value.slice(0, at), c = before.match(/^\/([\w:-]*)$/), f = before.match(/(?:^|\s)@([\w./\\-]*)$/), my = ++sq;
    let items = [];
    const own = at === input.value.length ? slash(before, ctx) : null;
    if (own && !c) { showOwn(own); if (own.before) own.before().then(() => { if (my === sq && !sug.hidden) showOwn(slash(input.value, ctx)); }).catch(() => {}); return; }
    if (c) { const n = c[1].toLowerCase(); items = S.catalog.commands.filter(x => x.name.toLowerCase().includes(n) && !Object.hasOwn(SLASH, x.name)).sort((a, b) => a.name.toLowerCase().indexOf(n) - b.name.toLowerCase().indexOf(n) || a.name.length - b.name.length).slice(0, 40).map(x => ({ label: '/' + x.name, hint: x.description, put: '/' + x.name + ' ', from: 0 })); items = [...(own?.items || []), ...items]; }
    else if (f) { const r = await api('find?' + q({ root: row().cwd, q: f[1] })).catch(() => []); items = r.slice(0, 20).map(p => ({ label: p, put: '@' + p + ' ', from: at - f[1].length - 1 })); }
    if (my !== sq) return;
    sug.hidden = !items.length;
    put(sug, ...items.map((i, n) => h('button', { class: n ? '' : 'on', onclick: () => { if (i.run) { guard(i.run)(); return; } input.value = input.value.slice(0, i.from) + i.put + input.value.slice(at); sug.hidden = true; input.focus(); grow(); draw(); } }, h('span', i.label), i.hint && h('small', i.hint))));
  }

  function showOwn(o) {
    if (!o) { sug.hidden = true; return; }
    const first = Math.max(0, input.value.trim().includes(' ') ? 0 : o.items.findIndex(i => i.on)); sug.hidden = false;
    put(sug, o.head, ...o.items.map((i, n) => h('button', { class: n === first ? 'on' : '', onclick: guard(i.run) }, h('span', (i.on ? '✓ ' : '') + i.label), i.hint && h('small', i.hint)))); sug.querySelector('.on')?.scrollIntoView({ block: 'nearest' });
  }
  // ---- loading
  let paging = null;
  /** The number of the first message, 0 when nothing comes before it: a cleared chat does not start at 1. */
  const start = events => events[0]?.t === 'cleared' ? 0 : events[0]?.seq || 0, swapped = e => e.t === 'cleared' || e.t === 'recovered';
  /** Puts the page of messages before the first one in place, without moving what is in view. False when there is none. */
  const more = () => paging ||= (async () => {
    if (first <= 1) return false;
    const from = first, d = await (away ? farEvents(sid, from) : api(`sessions/${sid}/events?before=${from}`)); if (dead || first !== from) return false;
    const at = scroller.scrollHeight, y = scroller.scrollTop; first = start(d.events); older.hidden = first <= 1; list.prepend(...makes.apart(() => laid(d.events))); scroller.scrollTop = y + scroller.scrollHeight - at; return d.events.length > 0;
  })().finally(() => { paging = null; });
  older.onclick = guard(async () => { stick = false; await more(); });
  const finding = finder({ el, scroller, list, more, back: () => { if (!touch.matches && !away) input.focus({ preventScroll: true }); } });
  if (away) {
    let last = 0;
    const page = async () => {
      const d = await farEvents(sid); if (dead) return; tools = new Map(); first = start(d.events); last = d.events.at(-1)?.seq || 0; older.hidden = first <= 1;
      if (!far.rows.has(sid)) far.rows.set(sid, d.row);
      makes.forget(); put(list, ...laid(d.events), d.events.some(e => !swapped(e)) ? null : h('p.msg.hint', 'Nothing in this chat yet.')); if (d.row.status === 'idle') settle(); L.retitle(tab.id, d.row.title); drawNote(); bottom();
      far.views.set(sid, { seq: () => last, gone: () => L.close(tab.id), add: evs => { if (evs.some(e => e.seq > last && swapped(e))) return page().catch(() => {}); list.querySelector('.hint')?.remove(); for (const e of evs) if (e.seq > last) { last = e.seq; add(e); } } });
    };
    const off = on('far', () => { if (row().title) L.retitle(tab.id, row().title); drawNote(); }), load = () => page().catch(e => put(list, h('p.msg.notice.err', e.message), h('p', h('button.link', { onclick: load }, 'Try again'))));
    drawNote(); load();
    return { show: bottom, find: finding.open, close() { dead = true; finding.gone(); off(); far.views.delete(sid); } };
  }
  let loaded = false, msgs = [];                                          // the messages on screen, for the next look at this chat
  const lay = events => { msgs = events; tools = new Map(); live = null; first = start(events); older.hidden = first <= 1; makes.forget(); put(list, ...laid(events)); };
  async function reload(kept) {
    news = []; if (kept) { lay(kept); bottom(); }
    const was = S.sessions.get(sid), d = await api(`sessions/${sid}/events`); if (dead) return;
    // A row that came meanwhile is newer: this one may still say that the chat is unread.
    if (S.sessions.get(sid) === was) S.sessions.set(sid, d.row); const last = msgs.at(-1)?.seq;
    if (kept && d.events.some(e => e.seq === last)) { for (const e of d.events) if (e.seq > last) { msgs.push(e); add(e); } dropLive(); }     // only what is new since then
    else lay(d.events);
    put(perms, ); [...d.perms, ...news].filter(p => !answered.has(p.rid)).forEach(permCard);
    if (d.row.status === 'idle') settle(); runs.loaded(d.runs, !!loaded); loaded = true;
    if (d.live?.kind) { stream({ start: d.live.kind, name: d.live.name }); if (d.live.text) stream({ d: d.live.text }); }
    if (d.row.cleared && !d.events.some(e => e.t === 'user')) list.append(h('p.msg.hint.recover', 'Chat cleared. ', h('button.link', { onclick: guard(() => clearing(row(), 'recover')) }, 'Undo'), ' or /recover, until your next message.'));
    else if (!d.events.length) list.append(h('p.msg.hint', row().plain ? 'An ordinary chat. It sees what you attach and nothing else on this computer.' : row().cwd));
    L.retitle(tab.id, d.row.title); wait(); draw(); bottom();
  }
  const offs = [on('session', m => { if (m.sid === sid) { if (swapped(m.ev)) { stick = true; return guard(reload)(); } list.querySelector(m.ev.t === 'user' ? '.hint' : '.hint:not(.recover)')?.remove(); msgs.push(m.ev); add(m.ev); } }), on('leave', o => { if (el.getClientRects().length && msgs.length) o[sid] = msgs.slice(-400); }), on('live', m => { if (m.sid === sid) stream(m); }), on('perm', m => { if (m.sid === sid) { news.push(m.perm); permCard(m.perm); } }),
    on('perm_done', m => { answered.add(m.rid); [...perms.children].find(c => c.dataset.rid === m.rid)?.remove(); }), on('status', m => { if (m.sid === sid) { if (m.status === 'idle') dropLive(); wait(); draw(); } }), on('rows', () => { if (S.sessions.has(sid)) L.retitle(tab.id, row().title); wait(); draw(); }),
    on('local_progress', () => drawLoad(input, row())), on('local', draw), every(15000, () => { if (row().provider === 'local' && !el.hidden && !document.hidden) checkLocal(); }), on('catalog', draw), on('settings', draw), on('context', m => { if (m.sid === sid) tick(); }), every(20000, tick), on('resync', () => reload().catch(() => {})), on('gone', m => { if (m.sid === sid) L.close(tab.id); }),
    on('quote', m => { if (lastChat() !== tab.id) return; L.show(tab.id); if (m.ref) addRef(m.ref); else addText(m.text); }),
    on('slash', t => { if (lastChat() === tab.id) { L.show(tab.id); ctx.set(t); } }), on('mention', p => { if (lastChat() === tab.id) { L.show(tab.id); addText('@' + p + ' '); } }), on('picture', src => { if (lastChat() === tab.id) { L.show(tab.id); guard(mark)(src); } })];
  reload(seenChat(sid)).catch(e => { put(list, h('p.msg.notice.err', e.message)); }); setTimeout(grow);
  return { focus: () => { if (!touch.matches) input.focus({ preventScroll: true }); }, show: () => { grow(); runs.show(); bottom(); }, find: finding.open, close() { dead = true; clearTimeout(calmed); runs.close(); finding.gone(); offs.forEach(f => f()); } };
} });
L.register('chat', kind(false)); L.register('far', kind(true));

const declined = new Set();                             // offers of a summary that were turned down, until the chat goes on
const WHY = { idle: 'the pause was too long', model: 'the model changed', compact: 'after compacting', other: 'its start had changed' };
export const COMPACT = 'Compact this chat (/compact): Claude summarises it to free context. What is written here stays.';
const pressed = new Set();
/** Whether a compaction was asked for and has not ended, so that a second press does not ask again. */
export const compacting = s => pressed.has(s.id) || (s.queue || []).some(x => x.text === '/compact');
on('status', m => { if (m.status === 'idle') pressed.delete(m.sid); });
export function compact(s) {
  if (compacting(s)) return; pressed.add(s.id); setTimeout(() => { if (S.sessions.get(s.id)?.status === 'idle' && pressed.delete(s.id)) emit('rows'); }, 8000);      // it never started
  wsSend({ do: 'send', sid: s.id, text: '/compact' }); emit('rows');
}
let recent = null;
on('active', t => { if (t?.kind === 'chat') recent = t.id; });
/** The chat a quoted passage goes to: the last one used, else any open one. */
const lastChat = () => { const c = L.allTabs().filter(t => t.kind === 'chat'); return (c.find(t => t.id === recent) || c[0])?.id; };
export const currentSession = () => { const t = L.allTabs().find(t => t.id === lastChat()); return t && S.sessions.get(t.key); };

/** Shows another account: its own chats, tabs and settings. Work on this one carries on. */
export const useAccount = guard(async id => {
  const a = accounts().find(x => x.id === id); if (!a || id === S.settings.account) return;
  const r = await api(`accounts/${id}/use`, {});
  if (!r.signed_in) { if (await dialog({ title: `${a.name} is not signed in`, text: 'Sign in once, then switch. You stay on the current account until then.', ok: 'Sign in' })) emit('signin', id); return; }
  return arrived(a, r);
});
const arrived = async (a, r) => {
  if (S.visit?.length) { await load(); emit('account', {}); toast('Now on ' + a.name); return; }              // a device that belongs to one account sees only that one's chats
  S.settings = r.settings; emit('settings', {}); emit('account', {}); emit('rows'); toast('Now on ' + a.name); };
/** The next account that is signed in (Ctrl+S). With none, it offers to sign in to the next one. */
let turning = false;
export const nextAccount = guard(async () => {
  const cur = currentSession(); if (cur && !isClaude(cur) && cur.provider !== 'local') return nextLogin(cur);
  const all = accounts(), i = all.findIndex(x => x.id === S.settings.account), rest = [...all.slice(i + 1), ...all.slice(0, i)];
  if (!rest.length) return remote ? toast('The other computer ties this one to a single account. To change it, open Settings, Devices there and choose “Move to” in the menu beside this computer.') : emit('addaccount');
  if (turning) return; turning = true;
  try { for (const a of rest) { const r = await api(`accounts/${a.id}/use`, {}); if (r.signed_in) return arrived(a, r); } } finally { turning = false; }
  return useAccount(rest[0].id);
});
/** Gives one chat to another account, whose list it is in from then on. */
export async function switchAccount(sid, a) {
  const r = S.sessions.get(sid); if (!r || r.account === a.id) return;
  if (r.started) { const ok = await dialog({ title: `Move this chat to ${a.name}?`, text: 'The whole conversation, including files Claude has read, is sent to that account from now on. It leaves this list and its tab closes. The first message re-reads it, which costs more than usual.', ok: 'Move' }); if (!ok) return; }
  await api('sessions/' + sid, { account: a.id }, 'PATCH'); toast('Moved to ' + a.name);
}
/** Opens a new chat beside this one that knows what it knows, or only a highlighted passage (o.keep false). */
export async function parallel(sid, o = {}) {
  const s = await api(`sessions/${sid}/parallel`, o); S.sessions.set(s.id, s); if (o.draft) localStorage.setItem('draft-' + s.id, o.draft);
  return L.open({ kind: 'chat', key: s.id, title: s.title }, 'side');
}
export const gone = s => api('sessions/' + s.id, undefined, 'DELETE');
/** What can be done with a whole chat: the same list from the sidebar, a tab, or the chat itself. */
export function chatMenu(s) {
  const tab = () => L.allTabs().find(t => t.kind === 'chat' && t.key === s.id);
  return [remote && { label: `Copy to ${HOME}`, hint: 'carry on from it there', run: () => copyHome(s) }, { label: 'Make a parallel chat', hint: 'same history, carries on separately', run: () => parallel(s.id) },
    { label: s.pinned ? 'Unpin' : 'Pin to the top', run: () => api('sessions/' + s.id, { pinned: !s.pinned }, 'PATCH') },
    { label: s.unseen ? 'Mark as read' : 'Mark as unread', run: async () => { const unread = !s.unseen, r = await api('sessions/' + s.id, { unread }, 'PATCH'); if (!!r.unseen !== unread) toast('Restart Parachute to mark chats.'); } },
    { label: 'Open beside', run: async () => { const t = tab(); if (t) L.beside(t.id); else L.open({ kind: 'chat', key: s.id, title: s.title }, 'side'); } }, !s.plain && { label: 'See its agents', run: () => openAgents(s.id) }, null,
    { label: 'Rename', run: async () => { const x = await dialog({ title: 'Rename chat', fields: [{ name: 't', label: 'Name', value: s.title }], ok: 'Rename' }); if (x) await api('sessions/' + s.id, { title: x.t }, 'PATCH'); } },
    ...S.settings.accounts.filter(a => a.id !== s.account).slice(0, 4).map(a => ({ label: 'Move to ' + a.name, run: () => switchAccount(s.id, a) })),
    { label: 'Archive', hint: 'hide, keep the record', run: async () => { const t = tab(); if (t) await L.close(t.id); await api('sessions/' + s.id, { archived: true }, 'PATCH'); } },
    { label: 'Delete', hint: touch.matches ? '' : 'Ctrl: without asking', bad: true, ctrl: () => gone(s), run: async () => { if (await dialog({ title: `Delete "${s.title}"?`, text: 'Removes Parachute’s record of it. The transcript its program keeps stays until it expires.', ok: 'Delete', bad: true })) await gone(s); } }].filter(Boolean);
}
/** A fresh chat with a handoff written from this one, for `model` if it is not to be the same. */
export async function handoff(sid, model) {
  const r = S.sessions.get(sid); toast('Writing the handoff');
  const { stream } = await import('./ask.js');
  const { text } = await stream({ side: sid, question: 'Write a handoff so a fresh session can continue this work without this conversation. Cover: the goal, what is done, decisions and why, files that matter, what is left, and known problems. Be complete but brief.' });
  const s = await api('sessions', { cwd: r.cwd, account: r.account, model: model || r.model, effort: r.effort, mode: r.mode, lean: !!r.lean, reach: r.reach, provider: r.provider, login: r.login });
  localStorage.setItem('draft-' + s.id, text + '\n\nContinue from here.'); L.open({ kind: 'chat', key: s.id, title: 'New session' });
}
async function contextView(sid) {
  const d = await api(`sessions/${sid}/context`), used = d.categories.filter(c => c.kind === 'used'), total = used.reduce((s, c) => s + c.tokens, 0);
  const max = d.maxTokens || d.rawMaxTokens || S.sessions.get(sid).window || 0;
  const g = h('dialog', h('h2', 'What fills the context'), h('p.muted', `${num(total)}${max ? ' of ' + num(max) : ''} tokens`), figures(used.sort((a, b) => b.tokens - a.tokens).map(c => h('tr', h('td', c.name), h('td.bar', h('i', { style: { width: 100 * c.tokens / Math.max(1, used[0].tokens) + '%' } })), h('td.num', num(c.tokens))))), h('div.row.end', h('button', { onclick: () => g.close() }, 'Close')));
  g.onclose = () => g.remove(); document.body.append(g); g.showModal();
}
export { contextView };
