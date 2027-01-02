// Usage, skills and settings.
import { $, h, api, q, ib, icon, menu, dialog, toast, guard, num, usd, ago, base, put, every, figures } from './util.js';
import { S, on, saveSetting, emit, loadLimits } from './store.js';
import { refreshLocal } from './local.js';
import { tuner } from './tune.js';
import { devicesPage } from './devices.js';
import * as L from './layout.js';
import { storing } from './cache.js';
import { FX, PATTERNS, COLORS, INKS, FONTS, BORDERS, tile, pattern, parse, pick, apply, refresh, current, tuned, changes, inkOf, hasFont, shape, contrast } from './theme.js';
import { openFile, pickAccount } from './chat.js';
import { ready, nameOf, modelsOf, logins, lanes, laneName, planOf, planName, usual, mayInstall } from './providers.js';
import { EFFORTS } from './slash.js';
import { updates } from './update.js';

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
/** What is left of a plan, as bars. Nothing for an account that is not signed in. */
const limitsOf = k => { const x = S.limits[k]; return x ? h('div.lacc', x.limits?.length ? x.limits.map(meter) : h('p.muted', x.error || 'This account reports no plan limits.')) : null; };
const CAUSES = { first: 'First message', idle: 'Paused too long', model: 'Switched model', compact: 'After compacting', other: 'Other' };
const sum = (r, k) => r.reduce((s, x) => s + (x[k] || 0), 0);

// ---- usage --------------------------------------------------------------------
L.register('usage', { icon: 'usage', open(tab, el) {
  const b = page(el), KINDS = ['output', 'cost', 'input', 'cache_read', 'cache_write'], picked = new Set(); let days = 30, by = 'output', at = '';
  const many = () => lanes().length > 1, shown = k => !picked.size || picked.has(k);
  const load = guard(async () => {
    const d = await api('usage?' + q({ days, account: [...picked].join() })), all = d.days, today = new Date(), rows = [];
    const key = x => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`, none = day => ({ day, ...Object.fromEntries(KINDS.map(k => [k, 0])) });
    const span = days || Math.max(7, Math.round((today - new Date((all[0]?.day || key(today)) + 'T00:00')) / 864e5) + 1), hourly = days === 1, monthly = span > 120, unit = hourly ? 'hour' : monthly ? 'month' : 'day';
    if (hourly) for (let i = 23; i >= 0; i--) { const x = new Date(today - i * 36e5), k = `${key(x)} ${String(x.getHours()).padStart(2, '0')}`; rows.push(all.find(r => r.day === k) || none(k)); }
    else if (monthly) {
      const by = new Map();
      for (const r of all) { const k = r.day.slice(0, 7), m = by.get(k) || none(k); for (const x of KINDS) m[x] += r[x]; by.set(k, m); }
      for (const x = new Date(all[0].day.slice(0, 7) + '-01T00:00'); x <= today; x.setMonth(x.getMonth() + 1)) { const k = key(x).slice(0, 7); rows.push(by.get(k) || none(k)); }
    } else for (let i = span - 1; i >= 0; i--) { const x = new Date(today); x.setDate(x.getDate() - i); const k = key(x); rows.push(all.find(r => r.day === k) || none(k)); }
    const named = r => { const [day, hour] = r.day.split(' '), x = new Date(`${day}${monthly ? '-01' : ''}T${hour || '00'}:00`), t = x => x.toLocaleTimeString([], { hour: 'numeric' }); return hourly ? `${x.toLocaleDateString([], { weekday: 'short' })} ${t(x)} to ${t(new Date(+x + 36e5))}` : x.toLocaleDateString([], monthly ? { month: 'long', year: 'numeric' } : { weekday: 'long', month: 'short', day: 'numeric' }); };
    const read = sum(all, 'cache_read'), fresh = sum(all, 'input') + sum(all, 'cache_write'), top = Math.max(...rows.map(r => r[by]), by === 'cost' ? .01 : 1), ask = d.kinds.find(k => k.kind === 'ask');
    const table = (title, list, name) => h('section', h('h2', title), figures(h('tr', h('th'), h('th.num', 'Tokens out'), h('th.num', 'Cost')), list.map(r => h('tr', h('td', name(r)), h('td.num', num(r.output)), h('td.num', usd(r.cost))))));
    put(b, h('div.row', h('h1', 'Usage'), h('span.grow'), h('div.seg', [1, 7, 30, 90, 0].map(n => h('button', { class: n === days ? 'on' : '', onclick: () => { days = n; at = ''; load(); } }, n === 1 ? '24 hours' : n ? n + ' days' : 'All time')))),
      filter, plan, h('h2', 'Used in Parachute'), h('p.muted', 'At API list prices, which is not what a subscription bills.' + (ready().length > 1 ? ` ChatGPT and Gemini are estimated from their tokens${d.priced ? ` and the prices of ${new Date(d.priced * 1000).toLocaleDateString()}` : ''}.` : '')),
      h('dl.kpis', [['Tokens out', num(sum(all, 'output'))], ['Cost at list price', usd(sum(all, 'cost'))], ['Input read from cache', read + fresh ? Math.round(100 * read / (read + fresh)) + '%' : '–'], ['Quick asks', ask ? `${ask.n} for ${usd(ask.cost)}` : '0']].map(([k, v]) => h('div', h('dt', k), h('dd', v)))),
      h('div.row', h('div.seg', [['output', 'Tokens out'], ['cost', 'Cost']].map(([k, n]) => h('button', { class: by === k ? 'on' : '', onclick: () => { by = k; load(); } }, n))), h('span.grow'), h('small.muted', `highest ${unit} ` + (by === 'cost' ? usd(top) : num(top)))),
      ...bars(rows, by, top, named), h('div.row', h('small.muted', named(rows[0])), h('span.grow'), h('small.muted', hourly ? 'this hour' : monthly ? 'this month' : 'today')),
      h('div.cols', table('Models', d.models, r => r.model.startsWith('local:') ? S.local?.models.find(m => m.id === r.model)?.name || 'Local model' : r.model.replace('claude-', '')), table('Chats', d.sessions, r => r.title), d.accounts.length > 1 ? table('Accounts', d.accounts, r => { const p = r.account.includes(':') ? r.account.split(':')[0] : 'claude'; return h('span.lname', { class: 'p-' + p }, icon(p), laneName(r.account)); }) : null),
      d.rebuilds && saved(d));
  });
  /** The chart. The bar under the pointer, or the one that was clicked, is told in full below it. The arrow keys go from bar to bar. */
  function bars(rows, by, top, named) {
    const tell = h('div.bartell', { 'aria-live': 'polite' }), box = h('div.bars', { role: 'group', 'aria-label': by === 'cost' ? 'Cost over time' : 'Tokens over time' });
    const show = r => { for (const x of box.children) x.classList.toggle('on', x.row === r); put(tell, r ? [h('b', named(r)), h('span', h('b', usd(r.cost)), ' at list price'), h('span', h('b', num(r.output)), ' tokens out'), h('span', h('b', num(r.input)), ' new in'), h('span', h('b', num(r.cache_read)), ' read from cache'), h('span', h('b', num(r.cache_write)), ' stored in cache')] : h('span.muted', 'Point at a bar for its cost and tokens. Click to keep it.')); };
    const kept = () => rows.find(r => r.day === at), last = rows.length - 1;
    put(box, rows.map((r, i) => { const x = h('button', { 'aria-label': `${named(r)}: ${usd(r.cost)}, ${num(r.output)} tokens out`, tabIndex: (at ? r.day === at : i === last) ? 0 : -1, onpointerenter: e => e.pointerType === 'mouse' && show(r), onfocus: () => show(r), onclick: () => { at = at === r.day ? '' : r.day; show(kept()); },
      onkeydown: e => { const to = { ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: last }[e.key]; if (to === undefined) return; e.preventDefault(); box.children[to]?.focus(); } }, h('i', { style: { height: 100 * r[by] / top + '%' } })); x.row = r; return x; }));
    box.onpointerleave = () => show(kept()); box.addEventListener('focusout', () => show(kept())); show(kept()); return [box, tell];
  }
  /** What was stored in the cache again, and how many model calls a turn took. Counted from the update that added them. */
  function saved(d) {
    const price = l => l.reduce((s, r) => s + (storing(r.model, r.tokens) || 0), 0), by = Object.keys(CAUSES).map(k => [k, d.rebuilds.filter(r => r.cause === k)]).filter(x => x[1].length), again = d.rebuilds.filter(r => r.cause !== 'first'), turns = sum(d.efforts, 'n');
    return h('div.cols', h('section', h('h2', 'Cache rebuilds'), h('p.muted', by.length ? `${num(sum(again, 'tokens'))} tokens were stored again after a chat’s first message, about ${usd(price(again))} at list price. Reading them from the cache would have cost a small part of that.` : 'None recorded yet.'),
        by.length ? figures(h('tr', h('th'), h('th.num', 'Times'), h('th.num', 'Tokens'), h('th.num', 'About')), by.map(([k, l]) => h('tr', h('td', CAUSES[k]), h('td.num', num(sum(l, 'n'))), h('td.num', num(sum(l, 'tokens'))), h('td.num', usd(price(l)))))) : null),
      h('section', h('h2', 'Model calls'), h('p.muted', turns ? `${(sum(d.efforts, 'calls') / turns).toFixed(1)} calls a turn, and ${(sum(d.efforts, 'agent_calls') / turns).toFixed(1)} by agents. Each call rereads its whole context.` : 'None recorded yet.'),
        turns ? figures(h('tr', h('th', 'Effort'), h('th.num', 'Turns'), h('th.num', 'Calls a turn'), h('th.num', 'By agents')), d.efforts.map(r => h('tr', h('td', r.effort || 'automatic'), h('td.num', num(r.n)), h('td.num', (r.calls / r.n).toFixed(1)), h('td.num', (r.agent_calls / r.n).toFixed(1))))) : null));
  }
  /** One plan's box: the mark and colour of its provider, its account, and what is left. */
  const lane = k => { const p = k.includes(':') ? k.split(':')[0] : 'claude', x = S.limits[k];
    return h('section.lane', { class: 'p-' + p }, h('div.lhead', icon(p), h('h3', nameOf(p)), h('small.muted', [planOf(k).split(': ')[1], planName(x?.plan)].filter(Boolean).join(', '))), limitsOf(k) || h('div.lacc', h('p.muted', h('span.spin'), ' Checking'))); };
  /** Which plans the page counts: all of them, or those picked. */
  const filter = h('div.seg.plans', { role: 'group', 'aria-label': 'Show usage of' }), drawFilter = () => { filter.hidden = !many(); const b = (n, on, run) => h('button', { class: on ? 'on' : '', 'aria-pressed': String(on), onclick: () => { run(); drawFilter(); limits(); load(); } }, n);
    put(filter, b('All plans', !picked.size, () => picked.clear()), lanes().map(k => b(planOf(k), picked.has(k), () => picked.delete(k) || picked.add(k)))); };
  const plan = h('section'), limits = () => put(plan,
    !picked.size && !!S.local?.models.length && h('section', h('h2', 'Local models'), h('p.muted', 'All time'),
      figures(h('tr', h('th', 'Model'), h('th.num', 'Parameters'), h('th.num', 'Output tokens')),
        S.local.models.map(m => h('tr', h('td', m.name), h('td.num', m.parameters || 'Unknown'), h('td.num', m.tokens.toLocaleString()))))), h('div.row', h('h2', 'Plan limits'), h('span.grow'), h('button', { onclick: guard(async e => { e.target.disabled = true; e.target.textContent = 'Checking'; try { await loadLimits(true); } finally { limits(); } }) }, 'Refresh')),
    ...lanes().filter(shown).map(lane),
    h('p.muted', 'Counts everything on the account, also what is used outside of Parachute. Checking costs no tokens.'));
  const off = on('session', m => { if (m.ev.t === 'result' && !el.hidden) load(); }), offLocal = on('local', limits), off2 = on('limits', () => { drawFilter(); limits(); }); drawFilter(); limits(); load(); refreshLocal().catch(() => {}); loadLimits().catch(() => {}); return { show: load, close() { off(); off2(); offLocal(); } };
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
  const swatch = t => { const p = parse(tuned(t)), mine = Object.keys(changes(t.id)).length; return h('button.theme', { class: S.settings.theme === t.id ? 'on' : '', style: { background: p.background, color: p.foreground, '--a': p.accent }, onclick: guard(() => pick(t.id)), onpointerenter: e => { if (e.pointerType === 'mouse') apply(tuned(t)); }, onpointerleave: refresh }, h('b', p.name || t.id), h('span.dots', [1, 2, 3, 4, 5, 6].map(i => h('i', { style: { background: p['color' + i] } }))), h('small', mine ? 'With your changes' : p.blurb || '')); };
  const edit = () => { const c = current(), name = h('input', { type: 'text', value: (c.mine ? '' : 'My ') + (parse(c.text).name || c.id), 'aria-label': 'Theme name' }), ta = h('textarea.code', { value: tuned(c), rows: 16, spellcheck: false, 'aria-label': 'Theme', oninput: () => apply(ta.value) });
    const box = h('section.themeedit', h('h2', 'Edit theme'), h('p.muted', 'This is a kitty theme file. Paste any kitty theme here, or change a colour and watch it apply.'), name, ta, h('div.row.end', h('button', { onclick: () => { box.remove(); refresh(); } }, 'Cancel'), h('button.primary', { onclick: guard(async () => { const n = name.value.trim(), text = `## name: ${n}\n` + ta.value.replace(/^##\s*name:.*\n?/m, ''); const r = await api('themes/' + encodeURIComponent(n), { text }, 'PUT'); await saveSetting('colors', without(r.id)); await saveSetting('theme', r.id); toast('Theme saved'); }) }, 'Save'))); b.append(box); box.scrollIntoView({ block: 'nearest' }); };

  const pat = () => S.settings.pattern || {}, savePat = guard(async o => { await saveSetting('pattern', { ...pat(), ...o }); pattern(); });
  const slide = (k, min, max, step) => h('input', { type: 'range', min, max, step, value: pat()[k], 'aria-label': 'Pattern ' + k, oninput: e => pattern({ ...pat(), [k]: +e.target.value }), onchange: e => savePat({ [k]: +e.target.value }) });
  // Colours: what is changed is kept for each theme by itself, so the theme's own are always there to go back to.
  let more = false; const without = id => Object.fromEntries(Object.entries(S.settings.colors || {}).filter(([k]) => k !== id));
  const paint = (k, c) => { const id = S.settings.theme, o = { ...changes(id), [k]: c }; if (!c) delete o[k]; S.settings.colors = Object.keys(o).length ? { ...S.settings.colors, [id]: o } : without(id); refresh(); };
  const keepColors = guard(() => saveSetting('colors', S.settings.colors));
  const color = ([k, name, about]) => h('div.color', h('label', h('input', { type: 'color', value: inkOf(k), oninput: e => { paint(k, e.target.value); warn(); }, onchange: keepColors }), h('span', name, about && h('small', about))),
    changes(S.settings.theme)[k] && ib('reload', `${name}: back to the theme’s`, () => { paint(k, ''); keepColors(); draw(); }));
  const faint = h('p.err', { 'aria-live': 'polite' }), warn = () => { const on = [['background', 'the background'], ['parachute_side', 'the sidebar'], ['parachute_raised', 'boxes'], ['parachute_user', 'your messages']].filter(([k]) => contrast(inkOf('foreground'), inkOf(k)) < 4.5).map(x => x[1]); faint.textContent = on.length ? `Text is hard to read on ${on.join(', ')}.` : ''; };
  const colors = () => { const name = parse(current().text).name || current().id, n = Object.keys(changes(S.settings.theme)).length; warn();
    return h('section', h('h2', 'Colours'), h('p.muted', `Changes to ${name}. Each theme keeps its own, and the original is never touched.`), h('div.colors', COLORS.map(color)), h('details.more', { open: more, ontoggle: e => { more = e.target.open; } }, h('summary', 'Highlight colours'), h('div.colors', INKS.map(color))), faint,
      n ? h('div.row.wrap', h('button', { onclick: () => { S.settings.colors = without(S.settings.theme); refresh(); keepColors(); draw(); } }, `Back to the original ${name}`), h('button', { onclick: edit }, 'Save as a new theme')) : null); };
  // Fonts, borders and spacing: the `style` setting. A value that is not there means Parachute's own.
  const restyle = o => { const s = { ...S.settings.style, ...o }; for (const k in s) if (s[k] === '' || s[k] == null) delete s[k]; S.settings.style = s; refresh(); }, keepStyle = guard(() => saveSetting('style', S.settings.style));
  const range = (k, min, max, step, unit, label) => { const show = v => (+v).toFixed(step < 1 ? 2 : 0) + unit, out = h('output', show(shape()[k])); const i = h('input', { type: 'range', min, max, step, 'aria-label': label, oninput: e => { out.textContent = show(e.target.value); restyle({ [k]: +e.target.value }); }, onchange: keepStyle }); i.value = shape()[k]; return h('div.range', i, out); };
  const font = (k, label) => { const now = shape()[k], names = FONTS[k].filter(hasFont); if (now && !names.includes(now)) names.unshift(now);
    return h('select', { 'aria-label': label, onchange: async e => { let v = e.target.value; if (v === '+') { v = (await dialog({ title: label, text: 'Type the name of a font installed on your computer. Devices without it use one close to it.', fields: [{ name: 'n', label: 'Font name', value: now }], ok: 'Use it' }))?.n.trim(); if (v == null) return draw(); if (v && !hasFont(v)) toast(`${v} is not installed on this device.`); } restyle({ [k]: v }); keepStyle(); draw(); } },
      h('option', { value: '', selected: !now }, 'Parachute’s own'), names.map(n => h('option', { value: n, selected: n === now, style: { 'font-family': `"${n}"` } }, (n === 'system-ui' ? 'System' : n) + (hasFont(n) ? '' : ' (not on this device)'))), h('option', { value: '+' }, 'Another font…')); };
  const choice = (opts, now, run, cls = 'div.seg') => h(cls, opts.map(([v, n, st]) => h('button', { class: v === now ? 'on' : '', 'aria-pressed': String(v === now), style: st, onclick: () => { run(v); keepStyle(); draw(); } }, n)));
  const styles = () => h('section', h('h2', 'Text and shape'), field('Text font', 'Menus and chats.', font('font', 'Text font')), field('Code font', 'Code, files and terminals. One with letters of equal width reads best.', font('code', 'Code font')),
    field('Text size', null, h('input', { type: 'range', min: 11, max: 20, value: S.settings.font_size, 'aria-label': 'Text size', onchange: e => saveSetting('font_size', +e.target.value) })), field('Line spacing', null, range('line', 1.2, 2.2, .05, '', 'Line spacing')),
    field('Chat width', null, choice([[72, 'Narrow'], [92, 'Normal'], [120, 'Wide'], [400, 'Full']], shape().column, v => restyle({ column: v === 92 ? null : v }))),
    field('Border', 'Around panes, menus and boxes.', choice(BORDERS.map(b => [b, b[0].toUpperCase() + b.slice(1), { '--b': b }]), shape().border, v => restyle({ border: v === 'solid' ? null : v }), 'div.seg.borders')),
    shape().border === 'none' ? null : field('Border thickness', shape().border === 'double' ? 'A double line is at least 3 pixels.' : null, range('width', 1, 6, 1, ' px', 'Border thickness')),
    field('Corners', 'From square to round.', range('radius', 0, 24, 1, ' px', 'Corners')), field('Space between panes', 'More of it shows more of the pattern.', range('gap', 2, 32, 1, ' px', 'Space between panes')),
    Object.keys(S.settings.style).length ? h('button', { onclick: () => { S.settings.style = {}; refresh(); keepStyle(); draw(); } }, 'Reset text and shape') : null);
  const fresh = () => 'style' in S.settings && 'colors' in S.settings;       // the page is newer than the server until Parachute restarts
  const look = () => [h('section', h('div.row', h('h2', 'Theme'), h('span.grow'), h('button', { onclick: edit }, 'Edit or paste a kitty theme')), h('div.themes', S.themes.map(swatch)), current()?.mine ? h('button.link', { onclick: guard(async () => { const id = S.settings.theme; await pick('iridium-night'); await api('themes/' + id, undefined, 'DELETE'); await saveSetting('colors', without(id)); }) }, 'Delete this theme') : null),
    field('Accent', 'The whole frame is tinted from this one colour.', h('div.row', h('input', { type: 'color', value: S.settings.accent || parse(current().text).accent, 'aria-label': 'Accent colour', oninput: e => { S.settings.accent = e.target.value; refresh(); }, onchange: e => saveSetting('accent', e.target.value) }), S.settings.accent ? h('button', { onclick: () => saveSetting('accent', '') }, 'Use the theme’s') : null)),
    ...(fresh() ? [colors(), styles()] : [h('p.muted', 'Restart Parachute to get the settings for colours, fonts and borders.')]),
    h('section', h('h2', 'Background'), h('p.muted', 'What shows between the panes.'), h('div.patterns', Object.entries(PATTERNS).map(([k, [n]]) => { const t = tile({ ...pat(), kind: k }); return h('button', { class: pat().kind === k ? 'on' : '', 'aria-pressed': String(pat().kind === k), style: { 'background-image': t.image, 'background-size': t.size }, onclick: () => savePat({ kind: k }) }, h('span', n)); })),
      ...(pat().kind === 'none' ? [] : [field('Size', null, slide('size', 4, 80, 1)), field('Strength', null, slide('strength', 0, 100, 1)), field('Line width', null, slide('line', .5, 8, .5)),
        field('Pattern colour', null, h('div.row', h('input', { type: 'color', value: pat().color || S.settings.accent || parse(current().text).accent, 'aria-label': 'Pattern colour', oninput: e => pattern({ ...pat(), color: e.target.value }), onchange: e => savePat({ color: e.target.value }) }), pat().color ? h('button', { onclick: () => savePat({ color: '' }) }, 'Follow the accent') : null)),
        h('button', { onclick: () => savePat({ size: 10, strength: 20, line: 1, color: '' }) }, 'Reset')])),
    h('section', h('h2', 'Effects'), FX.map(([k, n, a]) => field(n, a, h('label.switch', h('input', { type: 'checkbox', checked: !!S.settings.effects[k], 'aria-label': n, onchange: e => saveSetting('effects', { ...S.settings.effects, [k]: e.target.checked }) })))))];
  const models = () => S.catalog.models.length ? S.catalog.models.map(m => [m.value, m.displayName]) : [['claude-opus-5-5', 'Opus 5.5'], ['default', 'Claude Code’s default'], ['opus', 'Opus, newest'], ['sonnet', 'Sonnet'], ['haiku', 'Haiku']];
  const select = (k, o) => h('select', { 'aria-label': k, onchange: e => saveSetting(k, e.target.value) }, o.map(([v, n]) => h('option', { value: v, selected: S.settings[k] === v }, n)));
  /** What each of the other providers starts with. Ctrl+M in a chat goes through these. */
  const starts = p => { const ms = modelsOf(p), mine = S.settings.models[p] || {}, now = ms.find(m => m.value === usual(p).model), save = guard(o => saveSetting('models', { ...S.settings.models, [p]: { ...mine, ...o } })), pickOne = (label, opts, v, run) => h('select', { 'aria-label': label, onchange: e => run(e.target.value) }, opts.map(([k, n]) => h('option', { value: k, selected: k === v }, n)));
    return field(nameOf(p), null, h('div.row.wrap', ms.length ? pickOne(nameOf(p) + ' model', ms.map(m => [m.value, m.displayName]), now?.value, v => save({ model: v, effort: ms.find(m => m.value === v)?.supportedEffortLevels?.includes(mine.effort) ? mine.effort : '' })) : h('span.muted', p === 'local' ? 'No local models found' : 'Its own default'), now?.supportedEffortLevels?.length ? pickOne(nameOf(p) + ' effort', [['', 'Automatic effort'], ...now.supportedEffortLevels.map(x => [x, x + ' effort'])], mine.effort || '', v => save({ effort: v })) : null)); };
  /** Where Claude Code compacts the default model by itself, as it says when asked. An older server cannot ask it. */
  const compacts = {}, usualCompact = () => {
    const k = S.settings.model; if (!(k in compacts)) { compacts[k] = null; api('compact-at').then(r => { compacts[k] = r.at; if (tabn === 'chats') draw(); }).catch(() => {}); }
    return compacts[k] == null ? 'Default' : `Default (${compacts[k] ? num(compacts[k]) : 'off'})`;
  };
  const others = () => [...ready().filter(p => p !== 'claude'), ...(S.local?.models.length || S.settings.provider === 'local' ? ['local'] : [])];
  const chats = () => [...(others().length ? [field('New chats are with', 'You can change it in any chat, with Ctrl+M or under the message box. A project can have its own choice.', h('div.seg', ['claude', ...others()].map(p => h('button', { class: S.settings.provider === p ? 'on' : '', onclick: guard(async () => {
      if (p === 'local' && !S.local?.models.some(m => m.id === S.settings.models.local?.model)) await saveSetting('models', { ...S.settings.models, local: usual('local') });
      await saveSetting('provider', p);
    }) }, nameOf(p))))), h('h2', 'Default models'), h('p.muted', 'Ctrl+M cycles subscriptions. Ctrl+Shift+M switches between local and subscription models.')] : []),
    field(others().length ? 'Claude' : 'Default model', others().length ? null : 'Used for new chats. You can still change it in any chat.', h('div.row.wrap', select('model', models()), select('effort', [['', 'Automatic effort'], ...(S.catalog.models.find(m => m.value === S.settings.model)?.supportedEffortLevels || EFFORTS).map(x => [x, x + ' effort'])]))), ...others().map(starts), others().length && h('h2', 'All chats'), field('Permissions', 'What may be done before asking you.', select('mode', [['manual', 'Ask first'], ['acceptEdits', 'Accept edits'], ['plan', 'Plan first'], ['auto', 'Auto']])),
    field('Lean tools', 'Starts each chat about 10,000 tokens lighter by leaving out scheduling, worktrees and monitors.', h('label.switch', h('input', { type: 'checkbox', checked: S.settings.lean, 'aria-label': 'Lean tools', onchange: e => saveSetting('lean', e.target.checked) }))),
    'reach' in S.settings && field('Web reach', 'Lets chats read the captions of YouTube videos, without a sign-in. Off: no chat can. Otherwise this is what new chats start with, and each chat has its own switch (/reach). YouTube sometimes refuses. The first use downloads yt-dlp, 3 MB.', seg('reach', [['off', 'Off'], ['ask', 'Ask first'], ['auto', 'Auto-approve']])),
    'save_tokens' in S.settings && field('Token-saving rules', 'Tells Claude in each new chat to group its steps, read only what it needs and use subagents sparingly, without skipping checks. About 145 tokens a chat.', h('label.switch', h('input', { type: 'checkbox', checked: S.settings.save_tokens, 'aria-label': 'Token-saving rules', onchange: guard(e => saveSetting('save_tokens', e.target.checked)) }))),
    'summaries' in S.settings && field('Summary before the cache expires', 'When a chat over 100k tokens has been idle for 50 minutes, a summary is written while that is cheap. Come back later and you can start from it or continue in full. The chat itself is not changed.', h('label.switch', h('input', { type: 'checkbox', checked: S.settings.summaries, 'aria-label': 'Summary before the cache expires', onchange: guard(e => saveSetting('summaries', e.target.checked)) }))),
    'autocompact' in S.settings && field('Compact by itself at', 'Tokens of context at which Claude Code summarises a chat to free space. Lower costs less per message and forgets details sooner. A chat takes it over when its process next starts; one already past it compacts at its next message.', seg('autocompact', [[0, usualCompact()], [150000, '150k'], [200000, '200k'], [300000, '300k'], [500000, '500k']])),
    'offer_runs' in S.settings && field('Suggest red teams and swarms', 'Lets Claude ask whether a task should go to several agents, when that looks worth the cost. It never starts one by itself. /redteam and /swarm work either way.', h('label.switch', h('input', { type: 'checkbox', checked: S.settings.offer_runs, 'aria-label': 'Suggest red teams and swarms', onchange: e => saveSetting('offer_runs', e.target.checked) }))),
    'autocontinue' in S.settings && field('Autocontinue', 'New chats start with it on: when a usage limit stops one, it continues by itself once the limit resets. Each chat has its own switch under the message box.', h('label.switch', h('input', { type: 'checkbox', checked: S.settings.autocontinue, 'aria-label': 'Autocontinue in new chats', onchange: guard(e => saveSetting('autocontinue', e.target.checked)) }))),
    field('Quick asks use', 'Answers highlights and writes commit messages.', seg('ask_model', [['haiku', 'Haiku'], ['sonnet', 'Sonnet'], ['opus', 'Opus']])), field('Tidy dictation', 'Removes filler words and fixes punctuation with a quick ask. Speech itself is turned into text on this computer.', h('label.switch', h('input', { type: 'checkbox', checked: S.settings.voice_clean, 'aria-label': 'Tidy dictation', onchange: e => saveSetting('voice_clean', e.target.checked) }))), field('Close idle chats after', 'Frees memory. The next message picks up where it stopped.', seg('idle_minutes', [[10, '10 min'], [20, '20 min'], [60, '1 hour']])),
    field('Notify me about', 'Questions and finished tasks. You can also ask Claude in any chat to ping you. While Parachute is in view, the news shows inside it only. Phones are switched on under Devices, on the phone.', h('div.switches', [['ask', 'Questions'], ['done', 'Finished'], ['claude', 'When I ask Claude to']].map(([k, n]) => h('label.swl', h('span.switch', h('input', { type: 'checkbox', checked: S.settings.notify[k], onchange: e => saveSetting('notify', { ...S.settings.notify, [k]: e.target.checked }) })), n)))),
    field('Keep running when the window closes', 'So your phone can carry on.', h('label.switch', h('input', { type: 'checkbox', checked: S.settings.keep_running, 'aria-label': 'Keep running', onchange: e => saveSetting('keep_running', e.target.checked) })))];
  const accounts = () => { if (!acc) { api('accounts').then(a => { acc = a; draw(); }).catch(e => toast(e.message, true)); }
    const login = r => { acc = null; signInTab(r); };
    return [S.providers && h('h2', 'Claude'), h('p.muted', 'Each account is a plan with limits of its own. All of them share your chats, tabs, look and settings. Ctrl+S in a chat has the next account answer there, and new chats start on it. Switching never signs you out.'), ...S.settings.accounts.map(a => { const s = acc?.find(x => x.id === a.id); return h('section.lane.p-claude', h('div.srow', h('div', h('b', a.name), h('p.muted', S.settings.accounts.length > 1 && a.id === S.settings.account ? 'Used by new chats. ' : '', !s ? 'Checking' : s.signed_in ? [s.email, s.plan].filter(Boolean).join(', ') : 'Not signed in')), s && !s.signed_in ? h('button.primary', { onclick: guard(async () => login(await api('accounts/' + a.id, { login: true }, 'PATCH'))) }, 'Sign in') : s && a.id !== S.settings.account ? h('button', { onclick: () => pickAccount(a.id) }, 'Use for new chats') : null, ib('more', 'More', e => menu(e.currentTarget, [{ label: 'Rename', run: async () => { const r = await dialog({ title: 'Rename account', fields: [{ name: 'n', label: 'Name', value: a.name }], ok: 'Rename' }); if (r) await api('accounts/' + a.id, { name: r.n }, 'PATCH'); } }, { label: 'Sign in again', run: async () => login(await api('accounts/' + a.id, { login: true }, 'PATCH')) }, a.id !== 'main' && { label: 'Remove', bad: true, run: async () => { if (await dialog({ title: `Remove ${a.name}?`, text: 'Its sign-in goes to the Recycle Bin. Its chats stay and go on with Main.', ok: 'Remove', bad: true })) { await api('accounts/' + a.id, undefined, 'DELETE'); acc = null; draw(); } } }].filter(Boolean)))), limitsOf(a.id)); }),
      h('div.row', h('button', { onclick: async () => { await addAccount(); acc = null; draw(); } }, 'Add an account'), h('button', { onclick: () => { acc = null; draw(); } }, 'Check again')), ...(S.providers ? ['chatgpt', 'gemini'].map(group) : [])]; };
  // ChatGPT and Gemini: a list of sign-ins that every account here may use.
  let state = null, asking = false;
  const check = async fresh => { if (asking) return; asking = true; try { state = await api('logins' + (fresh ? '?fresh=1' : '')); } catch (e) { state = []; toast(e.message, true); } finally { asking = false; } if (tabn === 'accounts') draw(); };
  const ABOUT = { chatgpt: 'Runs OpenAI’s Codex program with your ChatGPT plan. Any chat can use any of these accounts.', gemini: 'Runs Google’s Antigravity program, unchanged, with your Google plan. Google’s terms allow other apps to run it, yet some people have reported restricted accounts after such use. Weigh that before you sign in with an account you depend on. Its sign-in is shared by all of Windows, so there is one.' };
  function group(p) {
    if (!state) check(); const info = S.providers[p], list = logins(p), have = state?.find(x => x.provider === p)?.installed ?? info.installed, own = S.settings.login?.[p] || list[0]?.id;
    const go = async id => { if (!have && !await mayInstall(p)) return; const r = await api(`logins/${p}/${id}`, { login: true }, 'PATCH'); state = null; signInTab(r); };
    return h('section', h('h2', info.name), h('p.muted', ABOUT[p]), list.map(a => { const s = state?.find(x => x.provider === p && x.id === a.id), many = list.length > 1;
      return h('section.lane', { class: 'p-' + p }, h('div.srow', h('div', h('b', a.name), h('p.muted', many && a.id === own ? 'Used by new chats. ' : '', !s ? 'Checking' : !s.installed ? 'Its program is not installed yet' : s.signed_in ? [s.email !== a.name && s.email, planName(s.plan)].filter(Boolean).join(', ') || 'Signed in' : s.error || 'Not signed in')),
        s && !s.signed_in ? h('button.primary', { onclick: guard(() => go(a.id)) }, s.installed ? 'Sign in' : 'Install') : many && a.id !== own ? h('button', { onclick: guard(() => saveSetting('login', { ...S.settings.login, [p]: a.id })) }, 'Use for new chats') : null,
        ib('more', 'More', e => menu(e.currentTarget, [{ label: 'Rename', run: async () => { const r = await dialog({ title: 'Rename account', fields: [{ name: 'n', label: 'Name', value: a.name }], ok: 'Rename' }); if (r?.n.trim()) await api(`logins/${p}/${a.id}`, { name: r.n }, 'PATCH'); } }, { label: 'Sign in again', run: () => go(a.id) },
          a.id !== 'main' && { label: 'Remove', bad: true, run: async () => { if (await dialog({ title: `Remove ${a.name}?`, text: `Its sign-in goes to the Recycle Bin. Chats that use it go on with ${list[0].name}.`, ok: 'Remove', bad: true })) { await api(`logins/${p}/${a.id}`, undefined, 'DELETE'); check(true); } } }].filter(Boolean)))), limitsOf(`${p}:${a.id}`)); }),
      h('div.row', info.single ? null : h('button', { disabled: !have, onclick: guard(async () => { await addLogin(p); state = null; draw(); }) }, 'Add an account'), h('button', { onclick: () => { state = null; draw(); check(true); } }, 'Check again')));
  }
  let installing = '', tuning = null;
  const localModels = () => {
    const d = S.local;
    if (!d) return [h('p.muted', 'Checking local models...'), h('button', { onclick: guard(refreshLocal) }, 'Retry')];
    if (tuning) return [tuning];
    const install = what => guard(async () => {
      installing = what; draw();
      try { await api('local-models/' + what, {}); await refreshLocal(); }
      finally { installing = ''; draw(); }
    });
    return [h('h2', 'Local models'),
      field('Engine', d.engine ? 'llama.cpp is installed on the host computer.' : !d.desktop ? 'Not installed. Open these settings on the host computer to install it.' : 'Download llama.cpp for Windows x64 from GitHub (27 MB). Models are separate.',
        !d.engine && d.desktop && h('button.primary', { disabled: !!installing, onclick: install('install') }, installing ? 'Installing...' : 'Install engine')),
      d.engine && 'gpu' in d && field('Graphics card', d.gpu ? 'Support for NVIDIA, AMD and Intel cards is installed. Each model uses as much of the card as fits, which Edit changes.' : !d.desktop ? 'Models run on the processor. Open these settings on the host computer to add graphics card support.' : 'Models run on the processor. Add support for NVIDIA, AMD and Intel cards (Vulkan, 31 MB from GitHub) for much faster replies.',
        !d.gpu && d.desktop && h('button', { disabled: !!installing, onclick: install('gpu') }, installing === 'gpu' ? 'Installing...' : 'Add graphics card support')),
      field('Model folder', d.desktop ? ['Place GGUF files or folders in ', h('a.link', { href: '#', title: 'Open folder', style: 'overflow-wrap: anywhere', onclick: e => { e.preventDefault(); guard(() => api('local-models/folder', {}))(); } }, d.folder || 'the model folder'), ', then refresh the list.'] : 'The folder opens only on the host computer, the one Parachute runs on. Open these settings there to add GGUF files.',
        h('button', { onclick: guard(refreshLocal) }, 'Refresh')),
      !d.models.length && h('p.muted', 'No GGUF models found.'),
      ...d.models.map(m => field(m.name, [m.reason || (m.id === d.loaded ? 'Loaded' : 'Loads on first message'), m.changed ? ` · ${m.changed} setting${m.changed > 1 ? 's' : ''} changed` : ''], h('div.row', h('span.num', m.parameters || 'Unknown size'), m.parameters && 'changed' in m && h('button', { 'aria-label': `Edit ${m.name}`, onclick: () => { tuning = tuner(m.id, () => { tuning = null; draw(); }); draw(); b.scrollTop = 0; } }, 'Edit')))),
      h('p.muted', 'Use Ctrl+Shift+M in a chat to switch between local and subscription models. Local chats support text only. Local turns are excluded from automatic handoffs to subscription providers.')];
  };
  const pages = { chats: ['Chats', chats], models: ['Local models', localModels], look: ['Look', look], accounts: ['Accounts', accounts], devices: ['Devices', () => { if (dev) dev.show(); else dev = devicesPage(devBox); return [devBox]; }], updates: ['Updates', () => updates(() => tabn === 'updates' && draw())] };
  function draw() { if (b.querySelector('.themeedit') && tabn === 'look' || tuning && tabn === 'models' && b.contains(tuning)) return; const y = b.scrollTop; put(b, h('h1', 'Settings'), h('div.seg.big', Object.entries(pages).map(([k, [n]]) => h('button', { class: k === tabn ? 'on' : '', onclick: () => { tabn = k; tuning = null; b.querySelector('.themeedit')?.remove(); draw(); b.scrollTop = 0; } }, n))), ...pages[tabn][1]().filter(Boolean)); b.scrollTop = y; }
  refreshLocal().catch(() => {});
  const offs = [on('local', () => ['chats', 'models'].includes(tabn) && draw()), on('settings', () => tabn !== 'devices' && draw()), on('limits', () => tabn === 'accounts' && draw()), on('themes', () => { b.querySelector('.themeedit')?.remove(); draw(); }), on('catalog', draw), on('settab', t => { if (tabn === t && t === 'devices') return; tabn = t; draw(); })]; draw(); return { show: () => tabn === 'devices' && dev?.show(), close: () => { dev?.close(); offs.forEach(f => f()); refresh(); } };          // a theme under the pointer was only a preview
} });
const signInTab = r => { S.terms.push({ id: r.term, title: 'Sign in' }); L.open({ kind: 'term', key: r.term, title: 'Sign in' }, 'side'); toast('Finish signing in in the terminal and your browser'); };
export const signIn = guard(async (id = 'main') => signInTab(await api('accounts/' + id, { login: true }, 'PATCH')));
on('signin', signIn);
const addAccount = guard(async () => { const r = await dialog({ title: 'Add an account', text: 'Claude’s own sign-in opens next. Then Ctrl+S in a chat switches to it. Your chats stay the same.', fields: [{ name: 'n', label: 'Name it', placeholder: 'Work' }], ok: 'Add' }); if (r?.n) signInTab(await api('accounts', { name: r.n })); });
on('addaccount', addAccount); on('openaccounts', () => openPage('settings', 'accounts'));
const addLogin = guard(async p => { const r = await dialog({ title: `Add a ${nameOf(p)} account`, text: `${nameOf(p)}’s own sign-in opens next. The accounts you have stay signed in.`, fields: [{ name: 'n', label: 'Name it', placeholder: 'Work' }], ok: 'Add' }); if (r?.n.trim()) signInTab(await api('logins', { provider: p, name: r.n })); });
on('addlogin', addLogin);
export const openPage = (k, sub) => {
  if (k === 'devices') [k, sub] = ['settings', 'devices'];
  L.open({ kind: k, key: k, title: { usage: 'Usage', skills: 'Skills', settings: 'Settings' }[k] }, 'here'); if (sub) emit('settab', sub); };
