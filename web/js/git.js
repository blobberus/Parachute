// Source control and GitHub for one folder.
import { h, api, q, ib, md, menu, dialog, toast, guard, diffView, base, join, ago, usd } from './util.js';
import { S, on, emit } from './store.js';
import * as L from './layout.js';
import { stream } from './ask.js';
import { openFile } from './chat.js';

L.register('git', { icon: 'git', open(tab, el) {
  const cwd = tab.key, side = h('div.gside'), main = h('div.gmain', { data: { ask: 'this diff' } }), msg = h('textarea', { rows: 3, 'aria-label': 'Commit message', placeholder: 'Commit message' });
  let st, page = 'changes', cur = '', dead = false; el.append(h('div.split', side, main));
  const act = guard(async (action, o = {}) => { st = await api('git/act', { cwd, action, ...o }); draw(); return true; });
  const load = guard(async () => { st = await api('git/status?' + q({ cwd })); if (!dead) draw(); });
  const showDiff = guard(async (f, staged) => { cur = f.path + staged; const d = await api('git/diff?' + q({ cwd: st.root, path: f.path, staged: staged ? 1 : 0, untracked: f.y === '?' ? 1 : 0 })); main.replaceChildren(h('div.vbar', h('span.path', f.path), h('span.grow'), h('button', { onclick: () => openFile(join(st.root, f.path)) }, 'Open file')), diffView(d.diff || 'No text changes.')); draw(); });
  const row = (f, staged) => h('div.frow', { class: cur === f.path + staged ? 'on' : '' }, h('button.name', { title: f.path, onclick: () => showDiff(f, staged) }, h('b', { class: 's' + (staged ? f.x : f.y === '?' ? 'A' : f.y) }, staged ? f.x : f.y === '?' ? '+' : f.y), h('span', base(f.path)), h('small.muted', f.path.split('/').slice(0, -1).join('/'))), ib(staged ? 'x' : 'plus', staged ? 'Unstage' : 'Stage', () => act(staged ? 'unstage' : 'stage', { paths: [f.path] })));

  const write = (what, text) => stream({ kind: 'write', text, question: what }).then(r => r.text.trim());
  const suggest = guard(async () => { const staged = st.files.some(f => f.x !== '.' && f.x !== 'U'), d = await api('git/diff?' + q({ cwd: st.root, staged: staged ? 1 : 0 })); if (!d.diff) return toast('Stage something first.'); msg.value = 'Writing…'; msg.disabled = true; try { msg.value = await write('Write a commit message: a subject of at most 65 characters in the imperative, then a blank line and a short body only if the reason is not obvious.', d.diff.slice(0, 60000)); } catch (e) { msg.value = ''; throw e; } finally { msg.disabled = false; } });

  function draw() {
    if (!st.repo) { side.replaceChildren(h('p.muted', 'This folder is not a git repository.')); return; }
    const staged = st.files.filter(f => f.x !== '.' && f.x !== 'U'), open = st.files.filter(f => f.y !== '.');
    side.replaceChildren(h('div.row', h('button.chip', { onclick: e => menu(e.currentTarget, [...st.branches.map(b => ({ label: b, on: b === st.branch, run: () => act('switch', { branch: b }) })), null, { label: 'New branch', run: async () => { const r = await dialog({ title: 'New branch', fields: [{ name: 'b', label: 'Name' }], ok: 'Create' }); if (r?.b) await act('create', { branch: r.b }); } }]) }, st.branch), h('span.grow'), st.behind ? h('button', { onclick: () => act('pull') }, `Pull ${st.behind}`) : null, h('button', { disabled: !!st.upstream && !st.ahead, onclick: async () => { if (await act('push')) toast('Pushed'); } }, st.upstream ? `Push ${st.ahead || ''}` : 'Publish'), ib('reload', 'Refresh', load)),
      h('div.seg', [['changes', `Changes ${st.files.length || ''}`], ['log', 'History'], ['github', 'GitHub']].map(([k, n]) => h('button', { class: page === k ? 'on' : '', onclick: () => { page = k; draw(); } }, n))));
    if (page === 'changes') side.append(...[staged.length && h('div.head', `Staged ${staged.length}`), ...staged.map(f => row(f, true)), open.length && h('div.head', h('span', `Not staged ${open.length}`), h('button.link', { onclick: () => act('stage', { paths: open.map(f => f.path) }) }, 'Stage all')), ...open.map(f => row(f, false)), !st.files.length && h('p.muted', 'Nothing has changed.'),
      st.files.length && h('div.commit', msg, h('div.row', h('button', { onclick: suggest }, 'Write it for me'), h('span.grow'), h('button.primary', { disabled: !staged.length, onclick: async () => { if (await act('commit', { message: msg.value })) { msg.value = ''; toast('Committed'); main.replaceChildren(); } } }, 'Commit')))].filter(Boolean));
    if (page === 'log') side.append(...st.log.map(c => h('button.lrow', { onclick: guard(async () => { const d = await api('git/diff?' + q({ cwd: st.root, commit: c.hash })); main.replaceChildren(diffView(d.diff)); }) }, h('span', c.subject), h('small.muted', `${c.hash}  ${c.who}, ${c.when}`))));
    if (page === 'github') gh();
  }
  const gh = guard(async () => {
    const box = h('div', h('p.muted', h('span.spin'), ' Loading')); side.append(box); let d;
    try { d = await api('git/github?' + q({ cwd })); } catch (e) { box.replaceChildren(h('p.muted', /none of the git remotes|no git remotes/i.test(e.message) ? 'This repository has no GitHub remote.' : e.message)); return; }
    const line = (x, kind) => h('button.lrow', { onclick: () => item(kind, x.number) }, h('span', `#${x.number} ${x.title}`), h('small.muted', `${x.author.login}, ${ago(Date.parse(x.updatedAt) / 1000)}${x.isDraft ? ', draft' : ''}${x.reviewDecision ? ', ' + x.reviewDecision.toLowerCase().replace(/_/g, ' ') : ''}`));
    box.replaceChildren(h('div.head', h('span', `Pull requests ${d.prs.length}`), h('button.link', { onclick: create }, 'New')), ...d.prs.map(p => line(p, 'pr')), !d.prs.length ? h('p.muted', 'None open.') : '', h('div.head', `Issues ${d.issues.length}`), ...d.issues.map(i => line(i, 'issue')), !d.issues.length ? h('p.muted', 'None open.') : '');
  });
  const item = guard(async (kind, n) => {
    main.replaceChildren(h('p.muted', h('span.spin'), ' Loading')); const d = await api(`git/${kind}?` + q({ cwd, n })), checks = d.statusCheckRollup || [], bad = checks.filter(c => /FAIL|ERROR|TIMED|CANCEL/i.test(c.conclusion || c.state || '')), wait = checks.filter(c => !(c.conclusion || c.state) || /PENDING|PROGRESS|QUEUED/i.test(c.status || c.state || ''));
    const reply = h('textarea', { rows: 3, placeholder: 'Comment', 'aria-label': 'Comment' });
    main.replaceChildren(h('div.prhead', h('h2', `#${d.number} ${d.title}`), h('p.muted', kind === 'pr' ? `${d.author.login}: ${d.headRefName} into ${d.baseRefName}, +${d.additions} -${d.deletions} in ${d.changedFiles} files` : `${d.author.login}, ${d.state.toLowerCase()}`), checks.length ? h('p', { class: bad.length ? 'err' : 'muted' }, bad.length ? `Failing: ${bad.map(c => c.name || c.context).join(', ')}` : wait.length ? `${wait.length} checks running` : `All ${checks.length} checks pass`) : null,
      h('div.row', h('button.primary', { onclick: () => emit('quote', { text: kind === 'pr' ? `Review pull request #${d.number} (${d.url}). Use \`gh pr diff ${d.number}\` to read it. ` : `Work on issue #${d.number}: ${d.title} (${d.url}). Read it with \`gh issue view ${d.number} --comments\` first. ` }) }, kind === 'pr' ? 'Review with Claude' : 'Work on it with Claude'), h('a.btn', { href: d.url, target: '_blank', rel: 'noopener' }, 'Open on GitHub'))),
      md(h('article.md'), d.body || '*No description.*'), ...(d.comments || []).map(c => h('section.comment', h('small.muted', c.author.login), md(h('div.md'), c.body))),
      h('div.commit', reply, h('div.row.end', h('button', { onclick: guard(async () => { if (!reply.value.trim()) return; const ok = await dialog({ title: `Post this comment on #${n}?`, text: 'It is posted from your GitHub account and people watching are notified.', ok: 'Post' }); if (ok) { await api('git/comment', { cwd, kind, n, body: reply.value }); toast('Posted'); item(kind, n); } }) }, 'Comment'))), kind === 'pr' ? diffView(d.diff) : '');
  });
  const create = guard(async () => {
    const d = await api('git/diff?' + q({ cwd: st.root })); if (st.files.length) toast('Uncommitted changes will not be part of the pull request.');
    const f = await dialog({ title: `Pull request from ${st.branch}`, text: 'Publishes this branch and opens the pull request on GitHub.', fields: [{ name: 'title', label: 'Title', value: st.log[0]?.subject || '' }, { name: 'body', label: 'Description', type: 'area', rows: 8, value: st.log.slice(0, 8).map(c => '- ' + c.subject).join('\n') }], ok: 'Create' });
    if (!f) return; const r = await api('git/pr', { cwd, title: f.title, body: f.body }); toast('Created'); window.open(r.url, '_blank', 'noopener'); draw();
  });
  const offs = [on('session', m => { if (m.ev.t === 'result') setTimeout(load, 200); }), on('file', load)]; load();
  return { show: () => { if (st) load(); }, close() { dead = true; offs.forEach(f => f()); } };
} });
export const openGit = (cwd, where = 'side') => L.open({ kind: 'git', key: cwd, title: base(cwd) + ' git' }, where);
