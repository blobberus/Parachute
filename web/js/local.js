// Looking at the catalog only checks files and available memory. Sending starts inference.
import { api, guard, menu, toast } from './util.js';
import { S, on, emit } from './store.js';
import { openPage } from './panels.js';
import { ready, usual, providerOf } from './providers.js';

let pending;
on('account', () => {
  S.local = null;
  emit('local');
  refreshLocal().catch(() => {});
});
on('settings', () => {
  if (S.settings.provider === 'local' && !S.local) refreshLocal().catch(() => {});
});
on('resync', () => { progress.clear(); emit('local'); });
export function refreshLocal() {
  const account = S.settings.account;
  return pending ||= api('local-models').then(data => {
    if (account !== S.settings.account) { pending = null; return refreshLocal(); }
    const changed = JSON.stringify(S.local) !== JSON.stringify(data);
    S.local = data;
    if (changed) emit('local');
    return data;
  }).finally(() => { pending = null; });
}

const previous = new Map(), progress = new Map(), switching = new Set();
on('gone', ({ sid }) => { previous.delete(sid); progress.delete(sid); });
on('local_progress', m => {
  progress.set(m.sid, m);
  if (S.local) S.local.loaded = m.progress === 1 ? m.model : '';
});
on('status', m => {
  if (m.status === 'idle' && (progress.delete(m.sid) || S.sessions.get(m.sid)?.provider === 'local')) refreshLocal().catch(() => {});
});

const manage = () => openPage('settings', 'models');
async function change(r, to) {
  if (switching.has(r.id)) return;
  switching.add(r.id); emit('local');
  try {
    if (!to) {
      const { models } = await refreshLocal();
      const m = models.find(m => m.id === S.settings.models?.local?.model) || models[0];
      if (!m) return manage();
      to = { provider: 'local', model: m.id };
    }
    await api('sessions/' + r.id, to, 'PATCH');
    if (r.provider !== 'local') previous.set(r.id, { provider: providerOf(r), model: r.model, effort: r.effort, ...(r.login && { login: r.login }) });
  } finally { switching.delete(r.id); emit('local'); }
}
function subscription(r) {
  const list = ready().filter(p => !r.plain || p !== 'gemini'), last = previous.get(r.id);
  if (last && list.includes(last.provider)) return last;
  const provider = list.includes(S.settings.provider) ? S.settings.provider : list[0];
  return provider && { provider, ...usual(provider) };
}
export const toggleLocal = guard(async r => {
  if (!r) return toast('Open a chat first.');
  if (r.provider === 'local') {
    const to = subscription(r);
    return to ? change(r, to) : openPage('settings', 'accounts');
  }
  return change(r);
});

export const localChoices = r => (S.local?.models || []).map(m => ({
  label: m.name, hint: [m.parameters, m.reason].filter(Boolean).join(' · '), on: m.id === r.model,
  run: () => change(r, { provider: 'local', model: m.id })
}));
export async function modelMenu(chips, r, choices) {
  const data = await refreshLocal().catch(() => null);
  const button = chips.querySelector('.pickmodel');
  if (!button?.isConnected) return;
  const items = r.provider === 'local' ? [{ label: 'Return to subscription models', hint: 'Ctrl+Shift+M', run: () => toggleLocal(r) }] : choices(r);
  if (data) items.push(null, { head: 'Local models' }, ...localChoices(r), { label: 'Manage local models', run: manage });
  menu(button, items);
}

export function localReason(r) {
  if (switching.has(r.id)) return 'Switching models…';
  if (r.provider !== 'local') return '';
  if (!S.local) return 'Checking available memory…';
  return S.local.models.find(m => m.id === r.model)?.reason ?? 'Choose an available local model below.';
}

// A normalized SVG stroke tracks the actual perimeter even as the message box grows.
export function drawLoad(input, r) {
  const box = input.parentElement, event = progress.get(r.id);
  const value = r.provider === 'local' && (event?.model === r.model ? event.progress : S.local?.loaded === r.model && 1);
  let ring = box.querySelector('.loadring');
  if (!value) return ring?.remove();
  if (!ring) {
    const svg = tag => document.createElementNS('http://www.w3.org/2000/svg', tag);
    ring = svg('svg'); ring.setAttribute('class', 'loadring'); ring.setAttribute('role', 'progressbar');
    const rect = svg('rect'); rect.setAttribute('pathLength', '100'); ring.append(rect); box.append(ring);
  }
  const percent = Math.round(value * 100);
  ring.setAttribute('aria-label', value === 1 ? 'Local model loaded' : 'Loading local model');
  ring.setAttribute('aria-valuenow', percent);
  ring.firstChild.style.strokeDashoffset = 100 - percent;
}
