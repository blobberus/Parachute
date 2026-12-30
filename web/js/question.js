// Claude's questions, one at a time: pick with the number keys, the arrows, or a tap. The last choice is always your own words.
// With more than one question, the last page is a review: every answer, each a way back to its question.
import { h, put, touch } from './util.js';

/** done(answers) with {question: answer}; skip() when the user would rather not. */
export function questionCard(questions, done, skip) {
  // `at` is the page; the page after the last question is the review. A question's own `at` is the highlighted row, `options.length` being your own words.
  const qs = questions.map(q => ({ ...q, options: q.options || [], picks: new Set(), other: '', at: 0 })), many = qs.length > 1, end = qs.length; let at = 0, row = end, timer = 0;
  const card = h('div.perm.asking', { tabIndex: -1, role: 'group', 'aria-label': 'Claude has a question' });
  const answer = q => [...[...q.picks].map(i => q.options[i].label), ...(q.other.trim() ? [q.other.trim()] : [])].join(', ');
  const all = () => qs.every(answer), name = (q, n) => q.header || `Question ${n + 1}`;
  const go = (n, keep) => { clearTimeout(timer); timer = 0; at = n; row = end; draw(keep); };
  const send = () => done(Object.fromEntries(qs.map(q => [q.question, answer(q)])));
  /** On to the next question without an answer, then the review. A single question is sent. */
  const next = () => { const i = qs.findIndex((q, n) => n > at && !answer(q)), j = i < 0 ? qs.findIndex(q => !answer(q)) : i; if (j >= 0) go(j); else if (many && at < end) go(end); else send(); };
  const choose = i => { const q = qs[at]; q.at = i; if (q.multiSelect) q.picks.has(i) ? q.picks.delete(i) : q.picks.add(i); else { q.picks = new Set([i]); q.other = ''; } };
  const pick = i => { choose(i); draw(); if (many && !qs[at].multiSelect) { clearTimeout(timer); timer = setTimeout(next, 140); } };   // long enough to see what was picked
  const mark = i => { if (at === end) row = i; else qs[at].at = i; card.querySelectorAll('.choice, .sendall').forEach((c, n) => c.classList.toggle('at', n === i)); };
  const follow = i => e => { if ((at === end ? row : qs[at].at) !== i && (e.movementX || e.movementY)) mark(i); };
  const tabs = () => h('div.seg.qtabs', qs.map((x, n) => h('button', { class: n === at ? 'on' : '', onclick: () => go(n) }, (answer(x) ? '✓ ' : '') + name(x, n))), h('button', { class: at === end ? 'on' : '', onclick: () => go(end) }, 'Review'));
  const foot = (hint, main) => h('div.row', h('small.muted.grow', hint), h('button', { onclick: skip }, 'Skip'), main);

  function review() {
    put(card, tabs(), h('strong.asktext', all() ? 'Check your answers' : 'Some questions have no answer yet'),
      h('div.choices', qs.map((q, n) => h('button.choice', { class: n === row ? 'at' : '', onclick: () => go(n), onpointermove: follow(n) }, h('kbd', String(n + 1)), h('span', h('small.muted', q.question), answer(q) ? h('b', answer(q)) : h('b.unanswered', 'Not answered yet')), h('i', '›')))),
      foot(touch.matches ? 'Tap an answer to change it.' : all() ? 'Enter sends. Arrows or a number go back to a question.' : 'Enter goes to the first of them.', h('button.primary.sendall', { class: row === end ? 'at' : '', disabled: !all(), onclick: send }, 'Send answers')));
  }
  function ask(keep) {
    const q = qs[at], opts = q.options, look = opts[q.at]?.preview;
    const other = h('input', { type: 'text', value: q.other, placeholder: 'Something else', 'aria-label': 'Answer in your own words', onfocus: () => mark(opts.length), oninput: e => { q.other = e.target.value; if (!q.multiSelect && q.other) { q.picks.clear(); card.querySelectorAll('button.choice').forEach(c => { c.classList.remove('on'); c.setAttribute('aria-checked', 'false'); c.lastChild.textContent = ''; }); } other.parentNode.classList.toggle('on', !!q.other.trim()); main.disabled = !answer(q); } });
    const main = h('button.primary', { disabled: !answer(q), onclick: next }, !many ? 'Answer' : qs.every((x, n) => n === at || answer(x)) ? 'Review' : 'Next');
    put(card, many ? tabs() : q.header ? h('small.muted', q.header) : null,
      h('strong.asktext', q.question), h('div.qbody', { class: look ? 'two' : '' }, h('div.choices', { role: q.multiSelect ? 'group' : 'radiogroup' }, opts.map((o, i) => h('button.choice', { class: (q.picks.has(i) ? 'on ' : '') + (i === q.at ? 'at' : ''), role: q.multiSelect ? 'checkbox' : 'radio', 'aria-checked': String(q.picks.has(i)), onclick: () => pick(i), onpointermove: opts.some(x => x.preview) ? null : follow(i) }, h('kbd', String(i + 1)), h('span', h('b', o.label), o.description && h('small.muted', o.description)), h('i', q.picks.has(i) ? '✓' : ''))),
        h('label.choice.own', { class: (q.other.trim() ? 'on ' : '') + (q.at === opts.length ? 'at' : '') }, h('kbd', String(opts.length + 1)), other)), look ? h('pre.preview', look) : null),
      foot(touch.matches ? q.multiSelect ? 'Choose any that fit.' : '' : q.multiSelect ? `Any that fit: number keys or Space. Enter ${many ? 'goes on' : 'answers'}.` : many ? 'A number picks and goes on, or arrows and Enter.' : 'Number keys or arrows, then Enter.', main));
    if (keep === 'other') other.focus();
  }
  function draw(keep) {
    const held = card.contains(document.activeElement);
    if (at === end) review(); else ask(keep);
    if (keep !== 'other' && (held || keep)) card.focus({ preventScroll: true });
  }
  /** Enter takes the highlighted choice and goes on. A held key does it once, so it cannot run through every question. */
  function enter(own) {
    if (timer) return next();                                                 // a number has just picked: only go on
    if (at === end) return row < end ? go(row) : next();
    const q = qs[at], on = q.at < q.options.length, had = answer(q);
    if (own || !on) return had ? next() : draw('other');
    if (q.multiSelect ? !had : !q.picks.has(q.at)) { choose(q.at); if (!many) return draw(); }
    next();
  }
  card.onkeydown = e => {
    const own = e.target.matches('input'), button = e.target.matches('.row button, .seg button'), stop = () => { e.preventDefault(); e.stopPropagation(); };
    if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
    if (e.key === 'Enter' && (e.repeat || !button)) { stop(); if (!e.repeat) enter(own); return; }
    if (timer) next();                                                        // typed ahead: the key is for the next question
    const n = at === end ? end : qs[at].options.length, now = at === end ? row : qs[at].at, step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step) {
      stop(); const to = own && step > 0 ? 0 : Math.max(0, Math.min(n, now + step));
      if (at === end) mark(to); else { qs[at].at = to; draw(to === n ? 'other' : 'card'); }
      return;
    }
    if (own) { if (e.key === 'Escape') { e.stopPropagation(); draw('card'); } return; }
    if (/^[1-9]$/.test(e.key)) { stop(); const i = +e.key - 1; if (at === end) { if (i < n) go(i); } else if (i < n) pick(i); else if (i === n) draw('other'); }
    else if (e.key === ' ' && !button) { stop(); if (at === end) enter(); else if (now < n) pick(now); else draw('other'); }
    else if ((e.key === 'ArrowRight' || e.key === 'ArrowLeft') && many) { stop(); go((at + (e.key === 'ArrowRight' ? 1 : -1) + end + 1) % (end + 1), 'card'); }
  };
  draw(); return card;
}
