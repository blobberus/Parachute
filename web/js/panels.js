// Usage, skills and settings.
import { $, h, api, q, ib, icon, menu, dialog, toast, guard, num, usd, ago, base, put, every } from './util.js';
import { S, on, saveSetting, emit, loadLimits } from './store.js';
import { devicesPage } from './devices.js';
import * as L from './layout.js';
import { FX, PATTERNS, tile, pattern, parse, pick, apply, refresh, current } from './theme.js';
import { openFile, useAccount } from './chat.js';

const page = (el, title, sub) => { const b = h('div.page'); el.append(b); return b; };
/** How much of a limit's window has passed, 0-100: what would be used by now at an even pace. Null when unknown. */
const paceOf = l => { const len = l.name.startsWith('5-hour') ? 18000 : l.name.startsWith('Weekly') ? 604800 : 0, rest = l.resets - Date.now() / 1000; return len && l.resets && rest > 0 && rest <= len ? 100 * (1 - rest / len) : null; };
/** Puts the mark where the time is. It moves on by itself, also between two readings of the limit. */
function setPace(el) {
  const l = el.limit, p = paceOf(l), mark = el.querySelector('u'), n = Math.round(p), d = Math.round(l.used) - n; mark.hidden = p === null; if (p === null) { el.title = ''; el.querySelector('.pace')?.replaceChildren(); return; }
  mark.style.left = p + '%'; el.title = `${n}% of the time has passed. ${d > 0 ? `You are ${d}% ahead of an even pace.` : d < 0 ? `You are ${-d}% below an even pace.` : 'You are right at an even pace.'}`;
  el.querySelector('.pace').textContent = `, even pace ${n}%`;
}
every(60000, () => document.querySelectorAll('.meter').forEach(setPace));
/** One plan limit: how much is used and when it starts again. */
export const meter = l => { const el = h('div.meter', { class: l.used >= 90 ? 'bad' : l.used >= 75 ? 'warn' : '' }, h('span', l.name), h('span.num', `${Math.round(l.used)}%`),
  h('i', { role: 'meter', 'aria-label': l.name + ' limit used', 'aria-valuenow': Math.round(l.used), 'aria-valuemin': 0, 'aria-valuemax': 100 }, h('b', { style: { width: Math.min(100, l.used) + '%' } }), h('u')), l.resets && h('small.muted', 'resets ' + when(l.resets), h('span.pace')));
  el.limit = l; setPace(el); return el; };
const when = t => { const d = new Date(t * 1000), time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); return d.toDateString() === new Date().toDateString() ? time : d.toLocaleDateString([], { weekday: 'short' }) + ' ' + time; };
const sum = (r, k) => r.reduce((s, x) => s + (x[k] || 0), 0);

// ---- usage --------------------------------------------------------------------
L.register('usage', { icon: 'usage', open(tab, el) {
  const b = page(el), many = () => S.settings.accounts.length > 1, mine = () => S.settings.accounts.find(a => a.id === S.settings.account)?.name; let days = 30, by = 'output', every = false;
  const load = guard(async () => {
    const d = await api('usage?' + q({ days, account: every ? '' : S.settings.account })), all = d.days, today = new Date(), rows = [];
    const key = x => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`;
    const span = days || Math.max(7, Math.round((today - new Date((all[0]?.day || key(today)) + 'T00:00')) / 864e5) + 1), monthly = span > 120, unit = monthly ? 'month' : 'day';
    if (monthly) {
      const by = new Map();
      for (const r of all) { const k = r.day.slice(0, 7), m = by.get(k) || { day: k, output: 0, cost: 0 }; m.output += r.output; m.cost += r.cost; by.set(k, m); }
      for (const x = new Date(all[0].day.slice(0, 7) + '-01T00:00'); x <= today; x.setMonth(x.getMonth() + 1)) { const k = key(x).slice(0, 7); rows.push(by.get(k) || { day: k, output: 0, cost: 0 }); }
    } else for (let i = span - 1; i >= 0; i--) { const x = new Date(today); x.setDate(x.getDate() - i); const k = key(x); rows.push(all.find(r => r.day === k) || { day: k, output: 0, cost: 0 }); }
    const read = sum(all, 'cache_read'), fresh = sum(all, 'input') + sum(all, 'cache_write'), top = Math.max(...rows.map(r => r[by]), by === 'cost' ? .01 : 1), ask = d.kinds.find(k => k.kind === 'ask');
    const table = (title, list, name) => h('section', h('h2', title), h('table.plain', h('tr', h('th'), h('th.num', 'Tokens out'), h('th.num', 'Cost')), list.map(r => h('tr', h('td', name(r)), h('td.num', num(r.output)), h('td.num', usd(r.cost))))));
    put(b, h('div.row', h('h1', 'Usage'), h('span.grow'), h('div.seg', [7, 30, 90, 0].map(n => h('button', { class: n === days ? 'on' : '', onclick: () => { days = n; load(); } }, n ? n + ' days' : 'All time')))),
      many() && h('div.seg', [[false, mine()], [true, 'All accounts']].map(([k, n]) => h('button', { class: every === k ? 'on' : '', onclick: () => { every = k; limits(); load(); } }, n))), plan, h('h2', 'Used in Parachute'), h('p.muted', 'At API list prices, which is not what a subscription bills.'),
      h('dl.kpis', [['Tokens out', num(sum(all, 'output'))], ['Cost at list price', usd(sum(all, 'cost'))], ['Input read from cache', read + fresh ? Math.round(100 * read / (read + fresh)) + '%' : '–'], ['Quick asks', ask ? `${ask.n} for ${usd(ask.cost)}` : '0']].map(([k, v]) => h('div', h('dt', k), h('dd', v)))),
      h('div.row', h('div.seg', [['output', 'Tokens out'], ['cost', 'Cost']].map(([k, n]) => h('button', { class: by === k ? 'on' : '', onclick: () => { by = k; load(); } }, n))), h('span.grow'), h('small.muted', `highest ${unit} ` + (by === 'cost' ? usd(top) : num(top)))),
      h('div.bars', { role: 'img', 'aria-label': `${by} per ${unit}` }, rows.map(r => h('i', { title: `${r.day}: ${num(r.output)} tokens out, ${usd(r.cost)}`, style: { height: 100 * r[by] / top + '%' } }))), h('div.row', h('small.muted', rows[0].day), h('span.grow'), h('small.muted', monthly ? 'this month' : 'today')),
      h('div.cols', table('Models', d.models, r => r.model.replace('claude-', '')), table('Chats', d.sessions, r => r.title), d.accounts.length > 1 ? table('Accounts', d.accounts, r => S.settings.accounts.find(a => a.id === r.account)?.name || 'Removed account') : null),
      null);
  });
  const plan = h('section'), limits = () => put(plan, h('div.row', h('h2', 'Plan limits'), h('span.grow'), h('button', { onclick: guard(async e => { e.target.disabled = true; e.target.textContent = 'Checking'; try { await loadLimits(true); } finally { limits(); } }) }, 'Refresh')),
    ...S.settings.accounts.filter(a => every || a.id === S.settings.account).flatMap(a => { const x = S.limits[a.id], who = S.settings.accounts.length > 1 ? h('h3', a.name) : null; return [who, !x ? h('p.muted', h('span.spin'), ' Checking') : x.limits.length ? x.limits.map(meter) : h('p.muted', x.error || 'This account reports no plan limits.')].flat().filter(Boolean); }),
    h('p.muted', 'Counts everything on the account, including Claude Code in a terminal and claude.ai. Checking costs no tokens.'));
  const off = on('session', m => { if (m.ev.t === 'result' && !el.hidden) load(); }), off2 = on('limits', limits), off3 = on('account', () => { limits(); load(); }); limits(); load(); loadLimits().catch(() => {}); return { show: load, close() { off(); off2(); off3(); } };
} });

// ---- skills --------------------------------------------------------------------
L.register('skills', { icon: 'skill', open(tab, el) {
  const b = page(el), src = h('input', { type: 'text', placeholder: 'owner/repo, owner/repo@skill, or a GitHub link', 'aria-label': 'Skill source', onkeydown: e => { if (e.key === 'Enter') look(); } }), found = h('div'); let d, busy = new Set();
  const load = guard(async () => { d = await api('skills'); draw(); });
  const act = guard(async o => { d.installed = await api('skills', o); draw(); toast('Takes effect in chats started from now on'); });
  const install = guard(async (repo, path, name) => { busy.add(repo + path); draw(); try { d.installed = await api('skills', { op: 'install', repo, path }); toast(name + ' installed'); } finally { busy.delete(repo + path); draw(); } });
  const look = guard(async () => { if (!src.value.trim()) return; put(found, h('p.muted', h('span.spin'), ' Looking')); let r; try { r = await api('skills', { op: 'look', source: src.value }); } catch (e) { put(found, h('p.err', e.message)); return; } const repo = src.value.trim().replace(/^https?:\/\/github\.com\//, '').split(/[@]/)[0].split('/').slice(0, 2).join('/').replace(/\.git$/, ''); put(found, ...(r.length ? r.map(s => row(s.name || s.path, s.description, repo, s.path)) : [h('p.muted', 'No skills found there.')])); });
  const row = (name, about, repo, path) => { const have = d.installed.some(i => i.source.startsWith(`${repo}/${path} at `)); return h('div.srow', h('div', h('b', name), h('p.muted', about), h('small', h('a', { href: `https://github.com/${repo}/tree/HEAD/${path}`, target: '_blank', rel: 'noopener' }, repo))), have ? h('span.muted', 'Installed') : h('button', { disabled: busy.has(repo + path), onclick: () => install(repo, path, name) }, busy.has(repo + path) ? 'Installing' : 'Install')); };
  function draw() {
    const on = d.installed.filter(i => i.on), starters = d.catalog.filter(c => c.starter && !d.installed.some(i => i.source.startsWith(`${c.repo}/${c.path} at `)));
    put(b, h('h1', 'Skills'), h('p.muted', `${on.length} on, adding about ${num(on.reduce((s, i) => s + i.tokens, 0))} tokens to each new chat. They work in Parachute with every account and leave your Claude Code setup alone.`),
      h('section', h('h2', 'Installed'), d.installed.length ? d.installed.map(i => h('div.srow', h('div', h('b', i.name), h('p.muted.clamp', i.description), h('small.muted', i.source || 'added by hand', i.scripts ? `, includes ${i.scripts} script${i.scripts > 1 ? 's' : ''} Claude may run` : '')), h('label.switch', h('input', { type: 'checkbox', checked: i.on, 'aria-label': `Use ${i.name}`, onchange: e => act({ op: 'toggle', name: i.id, on: e.target.checked }) })), ib('more', 'More', e => menu(e.currentTarget, [{ label: 'Read it', run: () => openFile(i.path) }, { label: 'Remove', bad: true, run: async () => { if (await dialog({ title: `Remove ${i.name}?`, ok: 'Remove', bad: true })) await act({ op: 'remove', name: i.id }); } }])))) : h('p.muted', 'None yet.'),
        starters.length ? h('button.primary', { onclick: guard(async () => { for (const c of starters) await install(c.repo, c.path, c.name); }) }, `Install the ${starters.length} starter skills`) : null),
      h('section', h('h2', 'From GitHub'), h('p.muted', 'A skill is instructions Claude will follow, so install ones you trust.'), h('div.row', src, h('button', { onclick: look }, 'Look')), found), ...[...new Set(d.catalog.map(c => c.group))].map(g => h('section', h('h2', g), d.catalog.filter(c => c.group === g).map(c => row(c.name, c.about, c.repo, c.path)))));
  }
  load(); return {};
} });

// ---- settings --------------------------------------------------------------------
L.register('settings', { icon: 'gear', open(tab, el) {
  const b = page(el); let tabn = 'chats', acc = null, dev = null; const devBox = h('div');
  const seg = (k, opts) => h('div.seg', opts.map(([v, n]) => h('button', { class: S.settings[k] === v ? 'on' : '', onclick: guard(async () => { await saveSetting(k, v); }) }, n)));
  const field = (name, about, ctl) => h('div.field', h('div', h('b', name), about && h('p.muted', about)), ctl);
  const swatch = t => { const p = parse(t.text); return h('button.theme', { class: S.settings.theme === t.id ? 'on' : '', style: { background: p.background, color: p.foreground, '--a': p.accent }, onclick: guard(() => pick(t.id)), onpointerenter: e => { if (e.pointerType === 'mouse') apply(t.text); }, onpointerleave: refresh }, h('b', p.name || t.id), h('span.dots', [1, 2, 3, 4, 5, 6].map(i => h('i', { style: { background: p['color' + i] } }))), h('small', p.blurb || '')); };
  const edit = () => { const c = current(), name = h('input', { type: 'text', value: (c.mine ? '' : 'My ') + (parse(c.text).name || c.id), 'aria-label': 'Theme name' }), ta = h('textarea.code', { value: c.text, rows: 16, spellcheck: false, 'aria-label': 'Theme', oninput: () => apply(ta.value) });
    const box = h('section.themeedit', h('h2', 'Edit theme'), h('p.muted', 'This is a kitty theme file. Paste any kitty theme here, or change a colour and watch it apply.'), name, ta, h('div.row.end', h('button', { onclick: () => { box.remove(); refresh(); } }, 'Cancel'), h('button.primary', { onclick: guard(async () => { const n = name.value.trim(), text = `## name: ${n}\n` + ta.value.replace(/^##\s*name:.*\n?/m, ''); const r = await api('themes/' + encodeURIComponent(n), { text }, 'PUT'); await saveSetting('theme', r.id); toast('Theme saved'); }) }, 'Save'))); b.append(box); box.scrollIntoView({ block: 'nearest' }); };

  const pat = () => S.settings.pattern || {}, savePat = guard(async o => { await saveSetting('pattern', { ...pat(), ...o }); pattern(); });
  const slide = (k, min, max, step) => h('input', { type: 'range', min, max, step, value: pat()[k], 'aria-label': 'Pattern ' + k, oninput: e => pattern({ ...pat(), [k]: +e.target.value }), onchange: e => savePat({ [k]: +e.target.value }) });
  const look = () => [h('section', h('div.row', h('h2', 'Theme'), h('span.grow'), h('button', { onclick: edit }, 'Edit or paste a kitty theme')), h('div.themes', S.themes.map(swatch)), current()?.mine ? h('button.link', { onclick: guard(async () => { const id = S.settings.theme; await pick('iridium-night'); await api('themes/' + id, undefined, 'DELETE'); }) }, 'Delete this theme') : null),
    field('Accent', 'The whole frame is tinted from this one colour.', h('div.row', h('input', { type: 'color', value: S.settings.accent || parse(current().text).accent, 'aria-label': 'Accent colour', oninput: e => { S.settings.accent = e.target.value; refresh(); }, onchange: e => saveSetting('accent', e.target.value) }), S.settings.accent ? h('button', { onclick: () => saveSetting('accent', '') }, 'Use the theme’s') : null)),
    field('Text size', null, h('input', { type: 'range', min: 11, max: 20, value: S.settings.font_size, 'aria-label': 'Text size', onchange: e => saveSetting('font_size', +e.target.value) })),
    h('section', h('h2', 'Background'), h('p.muted', 'What shows between the panes.'), h('div.patterns', Object.entries(PATTERNS).map(([k, [n]]) => { const t = tile({ ...pat(), kind: k }); return h('button', { class: pat().kind === k ? 'on' : '', 'aria-pressed': String(pat().kind === k), style: { 'background-image': t.image, 'background-size': t.size }, onclick: () => savePat({ kind: k }) }, h('span', n)); })),
      ...(pat().kind === 'none' ? [] : [field('Size', null, slide('size', 4, 80, 1)), field('Strength', null, slide('strength', 0, 100, 1)), field('Line width', null, slide('line', .5, 8, .5)),
        field('Pattern colour', null, h('div.row', h('input', { type: 'color', value: pat().color || S.settings.accent || parse(current().text).accent, 'aria-label': 'Pattern colour', oninput: e => pattern({ ...pat(), color: e.target.value }), onchange: e => savePat({ color: e.target.value }) }), pat().color ? h('button', { onclick: () => savePat({ color: '' }) }, 'Follow the accent') : null)),
        h('button', { onclick: () => savePat({ size: 10, strength: 20, line: 1, color: '' }) }, 'Reset')])),
    h('section', h('h2', 'Effects'), FX.map(([k, n, a]) => field(n, a, h('label.switch', h('input', { type: 'checkbox', checked: !!S.settings.effects[k], 'aria-label': n, onchange: e => saveSetting('effects', { ...S.settings.effects, [k]: e.target.checked }) })))))];
  const models = () => S.catalog.models.length ? S.catalog.models.map(m => [m.value, m.displayName]) : [['claude-opus-5-5', 'Opus 5.5'], ['default', 'Claude Code’s default'], ['opus', 'Opus, newest'], ['sonnet', 'Sonnet'], ['haiku', 'Haiku']];
  const select = (k, o) => h('select', { 'aria-label': k, onchange: e => saveSetting(k, e.target.value) }, o.map(([v, n]) => h('option', { value: v, selected: S.settings[k] === v }, n)));
  const chats = () => [field('Default model', 'Used for new chats. You can still change it in any chat.', select('model', models())), field('Default effort', 'Higher thinks longer and costs more.', select('effort', [['', 'Automatic'], ...['low', 'medium', 'high', 'xhigh', 'max'].map(x => [x, x])])), field('Permissions', 'What Claude may do before asking you.', select('mode', [['manual', 'Ask first'], ['acceptEdits', 'Accept edits'], ['plan', 'Plan first'], ['auto', 'Auto']])),
    field('Lean tools', 'Starts each chat about 10,000 tokens lighter by leaving out scheduling, worktrees and monitors.', h('label.switch', h('input', { type: 'checkbox', checked: S.settings.lean, 'aria-label': 'Lean tools', onchange: e => saveSetting('lean', e.target.checked) }))),
    'autocontinue' in S.settings && field('Autocontinue', 'New chats start with it on: when a usage limit stops one, it continues by itself once the limit resets. Each chat has its own switch under the message box.', h('label.switch', h('input', { type: 'checkbox', checked: S.settings.autocontinue, 'aria-label': 'Autocontinue in new chats', onchange: guard(e => saveSetting('autocontinue', e.target.checked)) }))),
    field('Quick asks use', 'Answers highlights and writes commit messages.', seg('ask_model', [['haiku', 'Haiku'], ['sonnet', 'Sonnet'], ['opus', 'Opus']])), field('Tidy dictation', 'Removes filler words and fixes punctuation with a quick ask. Speech itself is turned into text on this computer.', h('label.switch', h('input', { type: 'checkbox', checked: S.settings.voice_clean, 'aria-label': 'Tidy dictation', onchange: e => saveSetting('voice_clean', e.target.checked) }))), field('Close idle chats after', 'Frees memory. The next message picks up where it stopped.', seg('idle_minutes', [[10, '10 min'], [20, '20 min'], [60, '1 hour']])),
    field('Notify me about', 'Questions and finished tasks, when you are not looking at the chat. You can also ask Claude in any chat to ping you. Phones are switched on under Devices, on the phone.', h('div.switches', [['ask', 'Questions'], ['done', 'Finished'], ['claude', 'When I ask Claude to']].map(([k, n]) => h('label.swl', h('span.switch', h('input', { type: 'checkbox', checked: S.settings.notify[k], onchange: e => saveSetting('notify', { ...S.settings.notify, [k]: e.target.checked }) })), n)))),
    field('Keep running when the window closes', 'So your phone can carry on.', h('label.switch', h('input', { type: 'checkbox', checked: S.settings.keep_running, 'aria-label': 'Keep running', onchange: e => saveSetting('keep_running', e.target.checked) })))];
  const accounts = () => { if (!acc) { api('accounts').then(a => { acc = a; draw(); }).catch(e => toast(e.message, true)); }
    const login = r => { acc = null; signInTab(r); };
    return [h('p.muted', 'Each account has its own chats, tabs, look and usage. Switching never signs you out, and work on the other account carries on. To move a chat, right-click it. Projects, folders and skills are shared.'), ...S.settings.accounts.map(a => { const s = acc?.find(x => x.id === a.id); return h('div.srow', h('div', h('b', a.name), h('p.muted', a.id === S.settings.account ? 'In use. ' : '', !s ? 'Checking' : s.signed_in ? [s.email, s.plan].filter(Boolean).join(', ') : 'Not signed in')), s && !s.signed_in ? h('button.primary', { onclick: guard(async () => login(await api('accounts/' + a.id, { login: true }, 'PATCH'))) }, 'Sign in') : s && a.id !== S.settings.account ? h('button', { onclick: () => useAccount(a.id) }, 'Use') : null, ib('more', 'More', e => menu(e.currentTarget, [{ label: 'Rename', run: async () => { const r = await dialog({ title: 'Rename account', fields: [{ name: 'n', label: 'Name', value: a.name }], ok: 'Rename' }); if (r) await api('accounts/' + a.id, { name: r.n }, 'PATCH'); } }, { label: 'Sign in again', run: async () => login(await api('accounts/' + a.id, { login: true }, 'PATCH')) }, a.id !== 'main' && { label: 'Remove', bad: true, run: async () => { if (await dialog({ title: `Remove ${a.name}?`, text: 'Its sign-in and history folder goes to the Recycle Bin. Its chats move to Main, and its devices are unpaired.', ok: 'Remove', bad: true })) { await api('accounts/' + a.id, undefined, 'DELETE'); acc = null; draw(); } } }].filter(Boolean)))); }),
      h('div.row', h('button', { onclick: async () => { await addAccount(); acc = null; draw(); } }, 'Add an account'), h('button', { onclick: () => { acc = null; draw(); } }, 'Check again'))]; };
  const pages = { chats: ['Chats', chats], look: ['Look', look], accounts: ['Accounts', accounts], devices: ['Devices', () => { if (dev) dev.show(); else dev = devicesPage(devBox); return [devBox]; }] };
  function draw() { if (b.querySelector('.themeedit') && tabn === 'look') return; const y = b.scrollTop; put(b, h('h1', 'Settings'), S.settings.accounts.length > 1 && ['look', 'chats'].includes(tabn) ? h('p.muted', `These are for ${S.settings.accounts.find(a => a.id === S.settings.account)?.name}. Each account keeps its own look and chat defaults.${tabn === "chats" ? " Closing idle chats, notifications and running in the background are shared." : ""}`) : null, h('div.seg.big', Object.entries(pages).map(([k, [n]]) => h('button', { class: k === tabn ? 'on' : '', onclick: () => { tabn = k; b.querySelector('.themeedit')?.remove(); draw(); b.scrollTop = 0; } }, n))), ...pages[tabn][1]().filter(Boolean)); b.scrollTop = y; }
  const offs = [on('settings', () => tabn !== 'devices' && draw()), on('themes', () => { b.querySelector('.themeedit')?.remove(); draw(); }), on('catalog', draw), on('settab', t => { if (tabn === t && t === 'devices') return; tabn = t; draw(); })]; draw(); return { show: () => tabn === 'devices' && dev?.show(), close: () => { dev?.close(); offs.forEach(f => f()); refresh(); } };          // a theme under the pointer was only a preview
} });
const signInTab = r => { S.terms.push({ id: r.term, title: 'Sign in' }); L.open({ kind: 'term', key: r.term, title: 'Sign in' }, 'side'); toast('Finish signing in in the terminal and your browser'); };
export const signIn = guard(async (id = 'main') => signInTab(await api('accounts/' + id, { login: true }, 'PATCH')));
on('signin', signIn);
const addAccount = guard(async () => { const r = await dialog({ title: 'Add an account', text: 'Claude’s own sign-in opens next. Then switch with the account button in the status line.', fields: [{ name: 'n', label: 'Name it', placeholder: 'Work' }], ok: 'Add' }); if (r?.n) signInTab(await api('accounts', { name: r.n })); });
on('addaccount', addAccount);
export const openPage = (k, sub) => {
  if (k === 'devices') [k, sub] = ['settings', 'devices'];
  L.open({ kind: k, key: k, title: { usage: 'Usage', skills: 'Skills', settings: 'Settings' }[k] }, 'here'); if (sub) emit('settab', sub); };
