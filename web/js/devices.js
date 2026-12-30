// Other devices: which one is on show, the Devices page, and reading another computer's chats.
// Home Base is the computer this app runs on. Any other computer can be looked at, never written to (server/peers.py).
import { h, api, q, ib, icon, menu, dialog, toast, guard, ago, base, copy, put } from './util.js';
import { S, on, emit, saveSetting } from './store.js';
import * as L from './layout.js';
import { chooseFolder } from './explorer.js';
import { openPage } from './panels.js';
import { local, pushMissing, pushOn, setPush } from './notify.js';

export const HOME = 'Home Base';
/** The computer on show when it is not this one: its chats, and the tabs that follow them. */
export const far = { rows: new Map(), state: '', views: new Map() };
export const peer = () => S.peers.find(p => p.id === S.device);
export const deviceName = () => peer()?.name || HOME;
const path = p => `/api/peers/${S.device}/${p}`;
export const farImage = (sid, n) => path(`image/${sid}/${n}`);
export const farEvents = (sid, before) => api(path(`chats/${sid}/events?` + q({ before: before || 0 })).slice(5));

// ---- switching ---------------------------------------------------------------
export function useDevice(id = '') {
  if (id === S.device || (id && !S.peers.some(p => p.id === id))) return;
  S.device = id; far.rows = new Map(); far.state = id ? 'loading' : '';
  document.body.classList.toggle('away', !!id); emit('device', id); emit('rows'); follow();
}
on('gohome', () => useDevice());                                       // something that belongs to this computer was opened
on('settings', () => { if (S.device && !S.settings.accounts.some(a => a.id === S.settings.account)) useDevice(); });
export function deviceMenu(at) {
  if (!S.peers.length) return openPage('devices');
  menu(at, [{ head: 'Show the chats of' }, { label: HOME, hint: 'this computer', on: !S.device, run: () => useDevice() }, ...S.peers.map(p => ({ label: p.name, hint: 'view only', on: p.id === S.device, run: () => useDevice(p.id) })), null, { label: 'Manage devices', run: () => openPage('devices') }]);
}
export const deviceSwitch = () => h('button.dev', { class: S.device ? 'far' : '', title: S.device ? `Looking at ${deviceName()}. Click to switch.` : 'On this computer. Click to look at another device (Space d).', 'aria-label': `Device: ${deviceName()}. Switch`, 'aria-haspopup': 'menu', onclick: e => deviceMenu(e.currentTarget) }, icon('screen'), h('span', deviceName()));

// ---- following another computer ------------------------------------------------
// One question is kept open and is answered when something changes there. None while this window is hidden.
let run = 0, stop = null;
export function follow() {
  stop?.abort(); const my = ++run; if (!S.device || document.hidden) return;
  stop = new AbortController(); const at = S.device, { signal } = stop; let ver = 0, wait = 0;
  const pause = ms => new Promise(r => setTimeout(r, ms));
  (async () => {
    while (my === run) {
      try {
        const watch = [...far.views].map(([sid, v]) => `${sid}:${v.seq()}`).join(',');
        const r = await fetch(`/api/peers/${at}/news?` + q({ ver, watch }), { signal }), d = await r.json(); if (my !== run) return;
        if (!r.ok) throw new Error(d.error);
        if (d.all) far.rows = new Map(); ver = d.ver;
        for (const c of d.chats) far.rows.set(c.id, c); for (const id of d.gone) { far.rows.delete(id); far.views.get(id)?.gone(); }
        for (const [sid, evs] of Object.entries(d.events)) far.views.get(sid)?.add(evs);
        if (far.state) { far.state = ''; emit('far'); }
        if (d.all || d.chats.length || d.gone.length) emit('far');
        wait = 0; await pause(700);                                     // a busy chat changes many times a second: take that in steps
      } catch (e) {
        if (my !== run) return;
        far.state = e.message || 'That computer cannot be reached.'; emit('far'); wait = Math.min(30000, (wait || 2500) * 2); await pause(wait);
      }
    }
  })();
}
addEventListener('visibilitychange', follow);

// ---- the list in the sidebar -----------------------------------------------------
export const openFar = (s, where) => L.open({ kind: 'far', key: s.id, title: s.title }, where);
export const farMenu = s => [{ label: 'Copy to my chats', hint: 'carry on from it here', run: () => copyHere(s) }, null, { label: 'Open', run: () => openFar(s) }, { label: 'Open beside', run: () => openFar(s, 'side') }];
export function farList(close) {
  const act = L.activeTab(), by = new Map(), all = [...far.rows.values()].sort((a, b) => b.updated - a.updated);
  for (const s of all) { const k = s.pinned ? '' : s.cwd.toLowerCase(); if (!by.has(k)) by.set(k, []); by.get(k).push(s); }
  const row = s => h('div.sess', { class: (act?.key === s.id ? 'on ' : '') + s.status, oncontextmenu: e => { e.preventDefault(); menu(e, farMenu(s)); } },
    h('button', { title: s.title, onclick: () => { close(); openFar(s); } }, h('span.st', s.status === 'waiting' ? '!' : s.status === 'idle' ? '' : h('span.spin')), h('span.t', s.title)), h('small', s.status === 'waiting' ? 'asks there' : ago(s.updated)), ib('more', 'More', e => menu(e.currentTarget, farMenu(s))));
  return [h('div.farhead', h('b', deviceName()), h('small.muted', 'View only. Right-click a chat to copy it to yours.'), h('button.link', { onclick: () => useDevice() }, `Back to ${HOME}`)),
    far.state && far.state !== 'loading' ? h('p.err', far.state) : null, far.state === 'loading' ? h('p.muted', h('span.spin'), ' Connecting') : null,
    ...[...by].sort((a, b) => !b[0] - !a[0]).map(([k, list]) => h('section', h('div.dir', { title: list[0].cwd }, k ? base(list[0].cwd) : 'Pinned'), list.slice(0, 30).map(row))), !all.length && !far.state ? h('p.muted', 'No chats there on this account.') : null];
}
/** Brings a chat's whole history here as a new chat. The original stays as it is. */
export const copyHere = guard(async (s, cwd) => {
  const from = S.device, name = deviceName(); toast('Copying the chat');
  const r = await api(`peers/${from}/copy`, { sid: s.id, cwd });
  if (r.folder) { toast(`${r.folder} is not on this computer. Choose the folder to work in.`); const c = await chooseFolder(S.home); return c ? copyHere(s, c) : undefined; }
  S.sessions.set(r.row.id, r.row); useDevice(); L.open({ kind: 'chat', key: r.row.id, title: r.row.title }); toast(`Copied from ${name}. It is yours to continue.`);
});

// ---- the Devices tab of Settings ------------------------------------------------------
export function devicesPage(b) {
  let d = null, shown = null, link = null, push = false;
  const acct = id => S.settings.accounts.find(a => a.id === id)?.name || 'This computer', many = () => S.settings.accounts.length > 1;
  const load = async () => { [d, push] = await Promise.all([api('devices'), local ? false : pushOn().catch(() => false)]); draw(); }, act = async o => { const r = await api('devices', o); await load(); return r; };
  const name = async (was, run) => { const r = await dialog({ title: 'Rename', fields: [{ name: 'n', label: 'Name', value: was }], ok: 'Rename' }); if (r?.n) await run(r.n); };
  const row = (ic, title, about, ...end) => h('div.srow', h('div.drow', icon(ic), h('div', h('b', title), h('p.muted', about))), ...end);
  const more = items => ib('more', 'More', e => menu(e.currentTarget, items.filter(Boolean)));
  const device = x => row(x.role === 'view' ? 'screen' : 'phone', x.name + (x.hash === d.me ? ' (this one)' : ''), [x.role === 'view' ? 'only looks at chats' : 'full control', x.account !== S.settings.account && x.account && `on ${acct(x.account)}`, `last used ${ago(x.seen) === 'now' ? 'now' : ago(x.seen) + ' ago'}`].filter(Boolean).join(', '),
    more([{ label: 'Rename', run: () => name(x.name, n => act({ op: 'rename', hash: x.hash, name: n })) }, ...(x.account ? S.settings.accounts.filter(a => a.id !== x.account).map(a => ({ label: 'Move to ' + a.name, hint: 'shows that account’s chats', run: () => act({ op: 'move', hash: x.hash, account: a.id }) })) : []),
      { label: 'Unpair', bad: true, run: async () => { if (await dialog({ title: `Unpair ${x.name}?`, text: 'It loses access at once and has to be paired again to get back in.', ok: 'Unpair', bad: true })) await act({ op: 'revoke', hash: x.hash }); } }]));
  const pairPhone = guard(async () => { const r = await api('devices', { op: 'code' }); link = null; shown = r; draw(); });
  const pairPc = guard(async () => { const r = await api('devices', { op: 'code', role: 'view' }); shown = null; link = r.url; draw(); copy(r.url); });
  // A link that does not work brings the dialog back with the reason in it, so it can be put right there.
  const join = guard(async () => {
    let id, value = '', text = 'On the other computer, open Settings, Devices and press “Let a computer look at this one”. Paste its link here within 5 minutes.';
    while (!id) {
      const r = await dialog({ title: 'Connect a computer', text, fields: [{ name: 'l', label: 'Link', value, placeholder: 'http://name.tailnet.ts.net:8831/connect#…' }], ok: 'Connect' }); if (!r?.l) return;
      toast('Connecting'); try { ({ id } = await act({ op: 'connect', link: value = r.l })); } catch (e) { text = e.message; }
    } 
    toast('Connected'); S.peers = d.peers; emit('peers'); useDevice(id);
  });
  function draw() {
    const l = d?.link, on = l?.on, mine = (d?.devices || []).filter(x => x.account && x.account === S.settings.account), others = (d?.devices || []).filter(x => x.account && x.account !== S.settings.account), here = (d?.devices || []).filter(x => !x.account);
    put(b, h('p.muted', many() ? `These belong to ${acct(S.settings.account)}. Each account has its own devices, and a device sees only its account’s chats.` : 'Your phone works here as if you sat at this computer. Other computers can only be looked at.'),
      !d ? h('p.muted', h('span.spin'), ' Checking Tailscale') : [
        h('section', h('h2', HOME), row('screen', 'This computer', l.available ? on ? `Reachable from your own Tailscale network at ${l.host}` : 'Not reachable from other devices' : l.why || 'Tailscale is not running.',
          on ? h('button', { onclick: () => copy(l.url) }, 'Copy address') : null, l.available && local ? h('label.switch', h('input', { type: 'checkbox', checked: on, 'aria-label': 'Let paired devices connect', onchange: guard(async e => { try { await api('devices', { op: 'link', on: e.target.checked }); } finally { shown = link = null; await load(); } }) })) : null),
          !l.available ? h('p.muted', 'Install Tailscale on this computer and on your phone or iPad, and sign in to both with the same Tailscale account. Then reload this page.') : null,
          on && !l.https ? h('p.muted', l.certs ? 'Turn the switch off and on to allow the microphone button on phones.' : 'The site works now. For notifications and the microphone button on a phone, turn on HTTPS Certificates in the Tailscale admin console under DNS, then turn the switch off and on.') : null,
          on && local ? h('div.field', h('div', h('b', 'Keep running when this window closes'), h('p.muted', 'Otherwise the site stops with it. An idle server uses next to nothing.')), h('label.switch', h('input', { type: 'checkbox', checked: S.settings.keep_running, 'aria-label': 'Keep running when this window closes', onchange: e => saveSetting('keep_running', e.target.checked) }))) : null),
        !local ? h('section', h('h2', 'This device'), h('div.field', h('div', h('b', 'Notifications'), h('p.muted', pushMissing() || 'When Claude asks something or finishes, even while Parachute is closed here.')), h('label.switch', h('input', { type: 'checkbox', checked: push, disabled: !!pushMissing(), 'aria-label': 'Notifications on this device', onchange: guard(async e => { try { await setPush(e.target.checked); } finally { await load(); } }) })))) : null,
        h('section', h('h2', 'Phones and browsers'), mine.filter(x => x.role !== 'view').map(device), !mine.some(x => x.role !== 'view') ? h('p.muted', 'None yet. A paired phone or iPad can prompt Claude, approve requests and read files.') : null,
          h('button.primary', { disabled: !on, onclick: pairPhone }, 'Connect a phone or iPad'), !on && l.available ? h('p.muted', 'Turn on the switch above first.') : null,
          shown ? h('div.pairing', h('div.qr', h('img', { src: 'data:image/svg+xml,' + encodeURIComponent(shown.qr), alt: 'Pairing code' })), h('div', h('p', 'Scan it with the camera of the phone or iPad. Tailscale has to be on there.'), h('p.muted', 'It works once, for 5 minutes. In Safari, choose Share, then Add to Home Screen, and Parachute opens like an app.'), h('button', { onclick: () => copy(shown.url) }, 'Copy the link instead'))) : null),
        h('section', h('h2', 'Other computers'), S.peers.map(p => { const x = d.peers.find(y => y.id === p.id) || p; return row('screen', x.name, x.online ? 'online, view only' : 'offline or asleep', h('button', { onclick: () => useDevice(p.id) }, 'View chats'), more([{ label: 'Rename', run: () => name(x.name, async n => { await act({ op: 'peer_rename', id: x.id, name: n }); S.peers = d.peers; emit('peers'); }) },
            { label: 'Disconnect', bad: true, run: async () => { if (await dialog({ title: `Disconnect ${x.name}?`, text: 'Its chats are no longer shown here. Chats you copied stay.', ok: 'Disconnect', bad: true })) { if (S.device === x.id) useDevice(); await act({ op: 'peer_drop', id: x.id }); S.peers = d.peers; emit('peers'); } } }])); }),
          !S.peers.length ? h('p.muted', 'A computer that also runs Parachute can be added. You see its chats and can copy one here to continue it. Nothing can be changed there.') : null,
          h('div.row.wrap', h('button', { onclick: join }, 'Connect a computer'), h('button', { disabled: !on, onclick: pairPc }, 'Let a computer look at this one')),
          link ? h('div.linkbox', h('p', 'Paste this link in Parachute on the other computer: Settings, Devices, Connect a computer. A browser cannot open it. It works once, for 5 minutes.'), h('div.row', h('input', { type: 'text', readOnly: true, value: link, 'aria-label': 'Link', onfocus: e => e.target.select() }), h('button', { onclick: () => copy(link) }, 'Copy'))) : null,
          mine.some(x => x.role === 'view') ? h('div', h('p.muted', 'These can look at the chats here:'), mine.filter(x => x.role === 'view').map(device)) : null),
        others.length ? h('section', h('h2', 'On other accounts'), others.map(device)) : null,
        here.some(x => x.hash !== d.me) ? h('section', h('h2', 'Signed in on this computer'), here.filter(x => x.hash !== d.me).map(device)) : null]);
  }
  draw(); guard(load)();
  const offs = [on('settings', draw), on('account', () => { shown = link = null; guard(load)(); }), on('peers', draw)];
  return { show: () => d && guard(load)(), close: () => offs.forEach(f => f()) };
}
