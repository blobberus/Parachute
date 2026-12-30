// Claude's questions, one at a time: pick with the number keys, the arrows, or a tap. The last choice is always your own words.
import { h, put, touch } from './util.js';

/** done(answers) with {question: answer}; skip() when the user would rather not. */
export function questionCard(questions, done, skip) {
  const qs = questions.map(q => ({ ...q, picks: new Set(), other: '', at: 0 })); let at = 0;
  const card = h('div.perm.asking', { tabIndex: -1, role: 'group', 'aria-label': 'Claude has a question' });
  const answer = q => [...[...q.picks].map(i => q.options[i].label), ...(q.other.trim() ? [q.other.trim()] : [])].join(', ');
  const all = () => qs.every(answer);
  const next = () => { const i = qs.findIndex((q, n) => n > at && !answer(q)), j = i < 0 ? qs.findIndex(q => !answer(q)) : i; if (j >= 0) { at = j; draw(); } else done(Object.fromEntries(qs.map(q => [q.question, answer(q)]))); };
  const pick = i => { const q = qs[at]; q.at = i; if (q.multiSelect) q.picks.has(i) ? q.picks.delete(i) : q.picks.add(i); else { q.picks = new Set([i]); q.other = ''; } draw(); if (!q.multiSelect && qs.length > 1 && !all()) setTimeout(next, 140); };
  function draw(keep) {
    const q = qs[at], opts = q.options || [], look = opts[q.at]?.preview, last = qs.filter((x, n) => n !== at).every(answer);
    const other = h('input', { type: 'text', value: q.other, placeholder: 'Something else', 'aria-label': 'Answer in your own words', oninput: e => { q.other = e.target.value; if (!q.multiSelect && q.other) { q.picks.clear(); card.querySelectorAll('.choice').forEach(c => { c.classList.remove('on'); c.setAttribute('aria-checked', 'false'); }); } send.disabled = !answer(q); } });
    const send = h('button.primary', { disabled: !answer(q), onclick: next }, last ? 'Answer' : 'Next');
    put(card, qs.length > 1 ? h('div.seg.qtabs', qs.map((x, n) => h('button', { class: n === at ? 'on' : '', onclick: () => { at = n; draw(); } }, (answer(x) ? '✓ ' : '') + (x.header || `Question ${n + 1}`)))) : q.header ? h('small.muted', q.header) : null,
      h('strong', q.question), h('div.qbody', { class: look ? 'two' : '' }, h('div.choices', { role: q.multiSelect ? 'group' : 'radiogroup' }, opts.map((o, i) => h('button.choice', { class: (q.picks.has(i) ? 'on ' : '') + (i === q.at ? 'at' : ''), role: q.multiSelect ? 'checkbox' : 'radio', 'aria-checked': String(q.picks.has(i)), onclick: () => pick(i) }, h('kbd', String(i + 1)), h('span', h('b', o.label), o.description && h('small.muted', o.description)), h('i', q.picks.has(i) ? '✓' : ''))),
        h('label.choice.own', h('kbd', String(opts.length + 1)), other)), look ? h('pre.preview', look) : null),
      h('div.row', h('small.muted.grow', touch.matches ? q.multiSelect ? 'Choose any that fit.' : '' : `${q.multiSelect ? 'Any that fit. ' : ''}Number keys or arrows, then Enter.`), h('button', { onclick: skip }, 'Skip'), send));
    if (keep === 'other') other.focus(); else if (card.contains(document.activeElement) || keep) card.focus({ preventScroll: true });
  }
  card.onkeydown = e => {
    const q = qs[at], n = (q.options || []).length, own = e.target.matches('input');
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === 'Enter' && !e.target.matches('.row button, .seg button')) { e.preventDefault(); e.stopPropagation(); if (!own && !answer(q)) pick(q.at); else if (answer(q)) next(); return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); const to = own ? (e.key === 'ArrowUp' ? n - 1 : 0) : q.at + (e.key === 'ArrowDown' ? 1 : -1); if (to >= n) return draw('other'); q.at = Math.max(0, to); draw('card'); return; }
    if (own) { if (e.key === 'Escape') { e.stopPropagation(); draw('card'); card.focus(); } return; }
    if (/^[1-9]$/.test(e.key)) { e.preventDefault(); e.stopPropagation(); const i = +e.key - 1; if (i < n) pick(i); else if (i === n) draw('other'); }
    else if (e.key === ' ') { e.preventDefault(); e.stopPropagation(); pick(q.at); }
    else if ((e.key === 'ArrowRight' || e.key === 'ArrowLeft') && qs.length > 1) { e.preventDefault(); at = (at + (e.key === 'ArrowRight' ? 1 : -1) + qs.length) % qs.length; draw('card'); }
  };
  draw(); return card;
}
