// The settings of one local model. What there is to set, its limits and its explanation come from server/local_tuning.py.
import { api, dialog, guard, h, ib, put } from './util.js';
import { refreshLocal } from './local.js';

const gb = n => (n / 2 ** 30).toFixed(1);

/** A number: a slider to drag and a box to type in. `null` is the automatic value, where there is one. */
function number(i, save) {
  const big = i.log ? Math.log(i.max / i.min) : 0, whole = i.step >= 1;
  const at = v => i.log ? Math.log(Math.max(v, i.min) / i.min) / big * 1000 : v;
  const from = p => i.log ? Math.min(i.max, Math.max(i.min, Math.round(i.min * Math.exp(p / 1000 * big) / i.step) * i.step)) : +(+p).toFixed(2);
  const auto = i.auto ? (i.none ?? null) : undefined;
  const slide = i.plain ? null : h('input', { type: 'range', ...(i.log ? { min: 0, max: 1000, step: 1 } : { min: i.min, max: i.max, step: i.step }), 'aria-label': i.label,
    oninput: e => { box.value = from(e.target.value); if (tick) tick.checked = false; }, onchange: e => save(from(e.target.value)) });
  const box = h('input', { type: 'number', min: i.min, max: i.max, step: whole ? 1 : 'any', 'aria-label': `${i.label}, typed`, onchange: e => {
    if (e.target.value === '') return save(null);
    const v = Math.min(i.max, Math.max(i.min, +e.target.value)); save(whole ? Math.round(v) : v);
  } });
  const tick = i.auto && h('input', { type: 'checkbox', onchange: e => save(e.target.checked ? auto : now()) });
  // Leaving "Automatic" starts from a sensible place: what it came to, or the default.
  let hint; const now = () => hint ?? (i.default != null && i.default !== auto ? i.default : i.log ? from(500) : i.key === 'rope_scale' ? 1 : i.min);
  return { el: h('div.tnum', slide, h('span.tbox', box, i.unit && h('small', i.unit)), tick && h('label.tauto', tick, i.auto)),
    show(v, came) {
      const free = i.auto && (v === auto || v == null); hint = came;
      if (tick) tick.checked = free;
      box.value = free ? came ?? '' : v; box.placeholder = free ? '–' : '';
      if (slide) slide.value = at(free ? came ?? (i.none != null ? i.max : i.min) : v);
      slide?.classList.toggle('free', !!free);
    } };
}
function control(i, save) {
  if (i.type === 'number') return number(i, save);
  if (i.type === 'choice') { const el = h('select', { 'aria-label': i.label, onchange: e => save(e.target.value) }, i.options.map(o => h('option', { value: o.value }, o.label))); return { el, show: v => { el.value = v; } }; }
  if (i.type === 'switch') { const box = h('input', { type: 'checkbox', 'aria-label': i.label, onchange: e => save(e.target.checked) }); return { el: h('label.switch', box), show: v => { box.checked = v; } }; }
  const lines = i.type === 'lines', el = h('textarea', { rows: lines ? 2 : 3, 'aria-label': i.label, maxLength: lines ? 900 : 20000, placeholder: lines ? 'One on each line' : 'None',
    onchange: e => save(lines ? e.target.value.split('\n').map(x => x.trim()).filter(Boolean) : e.target.value) });
  return { el, wide: true, show: v => { el.value = lines ? v.join('\n') : v; } };
}
const named = (i, v) => i.type === 'choice' ? i.options.find(o => o.value === v)?.label : i.type === 'switch' ? (v ? 'on' : 'off') : i.auto && (v == null || v === i.none) ? i.auto
  : i.type === 'number' ? `${v.toLocaleString('en')}${i.unit ? ' ' + i.unit : ''}` : 'empty';

/** One setting: its name and control, and under the name a description that drops down. */
function row(i, set) {
  const c = control(i, v => set({ [i.key]: v })), back = ib('reload', `${i.label}: back to ${named(i, i.default)}`, () => set({ [i.key]: null }));
  const line = (mark, text) => text && h('p.tdir', h('span', { 'aria-hidden': 'true' }, mark), h('span', text));
  const help = h('div.thelp', { id: 'tune-' + i.key, hidden: true }, h('p', i.help), line('↑', i.less && i.more), line('↓', i.less), !i.less && i.more && h('p', i.more),
      i.options?.some(o => o.help) && h('dl', i.options.filter(o => o.help).map(o => h('div', h('dt', o.label), h('dd', o.help)))),
      h('p.muted', `${i.advised ? 'The model’s maker recommends' : 'Default'}: ${named(i, i.default)}.`, i.load && ' A change loads the model again at the next message.', i.aka && ` LM Studio calls it ${i.aka}.`));
  const about = h('button.tabout', { 'aria-expanded': 'false', 'aria-controls': help.id, onclick: () => { help.hidden = !help.hidden; about.setAttribute('aria-expanded', String(!help.hidden)); } }, h('b', i.label), h('span.muted', i.short));
  const el = h('div.tune', { class: c.wide ? 'wide' : '', data: { key: i.key } }, about, h('div.tctl', c.el, back), help, i.off && h('p.muted.toff', i.off));
  if (i.off) el.querySelectorAll('.tctl :is(input, select, textarea)').forEach(x => { x.disabled = true; });
  return { el, show(d) { const mine = i.key in d.values; c.show(mine ? d.values[i.key] : i.default, i.key === 'gpu_layers' ? d.plan.layers : i.key === 'cpu_experts' ? d.plan.experts : undefined); el.classList.toggle('mine', mine); back.style.visibility = mine ? '' : 'hidden'; } };
}

function room(d) {
  const p = d.plan, meter = (name, need, free) => { const part = need / Math.max(free, 1); return h('div.meter', { class: part > 1 ? 'bad' : part > .85 ? 'warn' : '' }, h('span', name), h('span.num', `${gb(need)} of ${gb(free)} GB free`), h('i', h('b', { style: { width: Math.min(100, part * 100) + '%' } }))); };
  return [meter('Memory', p.ram, p.ram_free), p.card && meter(p.card, p.gpu, p.gpu_free),
    p.card && h('p.muted', p.layers ? `${p.layers} of ${p.of} layers run on the graphics card${p.experts ? `, with the experts of ${p.experts} kept on the processor` : ''}.` : 'The whole model runs on the processor.'),
    h('p', { class: d.reason ? 'err' : 'muted' }, d.reason || (d.reload ? 'Saved. The model loads again at your next message.' : 'Fits. This is an estimate, and leaves room for your other programs.'))];
}

/** The page for one model. `back` leads to the list. */
export function tuner(id, back) {
  const body = h('div.tunebody', h('p.muted', 'Reading the model…')), el = h('div.tuner', h('button.link', { onclick: back }, '‹ Local models'), body);
  let rows = [], state, last = Promise.resolve();
  const memory = h('section.troom', { 'aria-live': 'polite' }), reset = h('button', { onclick: () => set(Object.fromEntries(Object.keys(state.values).map(k => [k, null]))) }, 'Reset all');
  const show = d => { state = d; rows.forEach(r => r.show(d)); put(memory, ...room(d)); put(sets, ...drawSets(d)); reset.hidden = !Object.keys(d.values).length; };
  // Named sets of settings, such as one for quick answers and one for hard problems.
  const sets = h('div.row.wrap.tsets'), sorted = o => JSON.stringify(Object.entries(o).sort());
  const keep = guard(async () => { const r = await dialog({ title: 'Save this setup', text: 'Keeps all settings of this model as they are now, so that one press brings them back. A name you already use is replaced.', fields: [{ name: 'n', label: 'Name', placeholder: 'Hard problems' }], ok: 'Save' }); if (r?.n.trim()) await set({ setup: ['save', r.n] }); });
  const drawSets = d => { const names = Object.keys(d.setups || {}), on = names.find(n => sorted(d.setups[n]) === sorted(d.values));
    return d.setups ? [h('b', 'Setups'), names.length ? h('div.seg', names.map(n => h('button', { class: n === on ? 'on' : '', 'aria-pressed': String(n === on), onclick: () => set({ setup: ['use', n] }) }, n))) : h('span.muted', 'Keep several sets of settings, say one for quick answers and one for hard problems.'),
      h('span.grow'), on && h('button', { onclick: () => set({ setup: ['remove', on] }) }, `Remove ${on}`), !on && h('button', { onclick: keep }, 'Save this setup')] : []; };
  // One after the other, so that an answer never shows an older state than the one before it.
  const set = o => last = last.then(async () => {
    try { show(await api('local-models/' + encodeURIComponent(id), o, 'PATCH')); } catch (e) { show(state); throw e; }
    refreshLocal().catch(() => {});
  }).catch(e => guard(() => { throw e; })());
  guard(async () => {
    const d = await api('local-models/' + encodeURIComponent(id)).catch(e => { put(body, h('p.err', e.message)); throw e; });
    const group = g => { const rs = g.items.map(i => row(i, set)); rows.push(...rs); return rs.map(r => r.el); }, [first, ...others] = d.groups;
    put(body, h('div.row', h('h2.grow', d.name), h('span.num.muted', d.parameters), reset),
      h('p.muted', 'Changes are saved as you make them and count for this model only. Press a name to read what it does.'), sets, memory,
      h('section', h('h2', first.name), ...group(first)),
      ...others.map(g => h('details.more.tgroup', { open: g.items.some(i => i.key in d.values) }, h('summary', g.name), g.about && h('p.muted', g.about), ...group(g))));
    show(d);
  })();
  return el;
}
