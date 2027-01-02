// Other devices: which one is on show, the Devices page, and reading another computer's chats.
// Home Base is the computer this app runs on. Another computer can be looked at (S.device), or used in full if it allows that
// (`remote` in util.js): then the whole page works on it. server/peers.py is the way there.
import { h, api, q, ib, icon, menu, dialog, toast, guard, ago, folderOf, copy, put, home, remote } from './util.js';
import { S, on, emit, listenHome, seenOf, fetchSeen, forgetSeen } from './store.js';
import * as L from './layout.js';
import { chooseFolder, group, mark } from './explorer.js';
import { openPage } from './panels.js';
import { local, pushMissing, pushOn, setPush, goHome, goTo } from './notify.js';

export const HOME = 'Home Base';
/** The computer on show when it is not this one: its chats, and the tabs that follow them. */
export const far = { rows: new Map(), state: '', views: new Map() };
export const peer = () => S.peers.find(p => p.id === (remote || S.device));
export const deviceName = () => peer()?.name || HOME;
const path = p => `/api/peers/${S.device}/${p}`;
export const farImage = (sid, n) => path(`image/${sid}/${n}`);
export const farEvents = (sid, before) => api(path(`chats/${sid}/events?` + q({ before: before || 0 })).slice(5));

// ---- switching ---------------------------------------------------------------
const roles = JSON.parse(localStorage.roles || '{}');                     // what each allowed when last asked, for the menu
const unpaired = new Set(JSON.parse(localStorage.unpaired || '[]'));       // those that no longer let this one in: Ctrl+D leaves them out
const pairing = (id, ok) => { if (unpaired.has(id) !== ok) return; ok ? unpaired.delete(id) : unpaired.add(id); localStorage.unpaired = JSON.stringify([...unpaired]); };
const learn = (id, control) => { roles[id] = control; if (!control) forgetSeen(id); localStorage.roles = JSON.stringify(roles); };
export const roleOf = async id => { const r = await home(`peers/${id}/role`); if (!r.why) { learn(id, r.control); pairing(id, true); } else if (r.unpaired) pairing(id, false); return r; };      // `why`: it did not answer
/** Whether a computer can be used in full. Its first screen is the question, so a yes needs no second one. */
async function opens(id) {
  if (seenOf(id)) return true;
  const got = await fetchSeen(id).catch(() => 0); if (got === 200 || got === 403) { learn(id, got === 200); pairing(id, true); } else if (got === 410) pairing(id, false);
  return got === 200;
}
const rowsOf = new Map();                                              // the lists of computers that only show their chats, for the way back
/** Shows another computer, or this one (''). With `pass` one that has unpaired this one is not shown, and the answer is false. */
export async function useDevice(id = '', pass = false) {
  if (id === (remote || S.device) || (id && !S.peers.some(p => p.id === id))) return;
  const go = () => { if (going) sessionStorage.say = going; return goTo(id); };
  if (!id && remote || id && roles[id] !== false && await opens(id)) return go();
  if (pass && unpaired.has(id)) return false;
  if (remote) { sessionStorage.next = id; return goHome(); }
  if (S.device) rowsOf.set(S.device, far.rows);
  S.device = id; far.rows = rowsOf.get(id) || new Map(); far.state = id ? 'loading' : '';
  document.body.classList.toggle('away', !!id); emit('device', id); emit('rows'); follow();
  if (roles[id] === false) opens(id).then(yes => yes && S.device === id && goTo(id));        // it may allow full control by now
}
on('gohome', () => useDevice());                                       // something that belongs to this computer was opened
// The other computer may take full control back, or fall asleep. Then this page returns to its own.
const onlyLooks = async () => {
  const r = await roleOf(remote).catch(() => null); if (!r || r.control || r.why) return false;
  sessionStorage.say = `${deviceName()} now allows only looking.`; sessionStorage.next = remote; await goTo('', '', false); return true;
};
let asked = 0;
on('lost', () => { if (Date.now() - asked < 5000) return; asked = Date.now(); onlyLooks(); });
/** The other computer did not give its first screen. */
export async function refused(e) { if (e.status === 410) pairing(remote, false); if (e.status === 403 && await onlyLooks()) return; sessionStorage.say = e.message; await goTo('', '', false); }
/** After the page has loaded: what was left to do when it changed computers. */
export function arrive() {
  const { say, next } = sessionStorage; delete sessionStorage.say; delete sessionStorage.next;
  if (say) toast(say); if (remote) listenHome(); else if (next) useDevice(next);
}
/** Brings a chat of the computer being used to this one, and goes there. */
export const copyHome = guard(async s => {
  toast('Copying the chat'); let r = await home(`peers/${remote}/copy`, { sid: s.id });
  if (r.folder) r = await home(`peers/${remote}/copy`, { sid: s.id, cwd: localStorage.folder || (await home('boot')).home });
  goHome(r.row.id);
});
export function deviceMenu(at) {
  if (!S.peers.length) return openPage('devices');
  menu(at, [{ head: 'Show the chats of' }, { label: HOME, hint: 'this computer', on: !S.device && !remote, run: () => useDevice() }, ...S.peers.map(p => ({ label: p.name, hint: unpaired.has(p.id) ? 'unpaired' : p.id in roles ? roles[p.id] ? 'full control' : 'view only' : '', on: p.id === (remote || S.device), run: () => useDevice(p.id) })), null, { label: 'Manage devices', run: () => openPage('devices') }]);
}
/** The next computer in the list, then back to this one (Ctrl+D). Those that have unpaired this one are left out. */
let going = '';                                                         // said on arrival, as the page may load again
export async function nextDevice() {
  if (!S.peers.length) return openPage('devices'); if (going) return;
  const all = ['', ...S.peers.map(p => p.id)], at = all.indexOf(remote || S.device || ''), name = id => S.peers.find(p => p.id === id)?.name || HOME;
  try {
    for (const id of [...all.slice(at + 1), ...all.slice(0, Math.max(at, 0))].filter(id => !unpaired.has(id))) {
      toast(going = 'Now on ' + name(id)); if (await useDevice(id, true) !== false) return;
      toast(`${name(id)} has unpaired this computer. Connect it again in Settings, Devices.`);
    }
  } finally { going = ''; }
  openPage('devices');                                                   // none is left to go to
}
export const deviceSwitch = () => h('button.dev', { class: S.device || remote ? 'far' : '', title: remote ? `Working on ${deviceName()}, with full control. Click to switch.` : S.device ? `Looking at ${deviceName()}. Click to switch.` : 'On this computer. Click to look at another device (Space d), or press Ctrl+D for the next one.', 'aria-label': `Device: ${deviceName()}. Switch`, 'aria-haspopup': 'menu', onclick: e => deviceMenu(e.currentTarget) }, icon('screen'), h('span', deviceName()));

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
        if (r.ok || r.status === 410) pairing(at, r.ok); if (!r.ok) throw new Error(d.error);
        if (d.all) far.rows = new Map(); ver = d.ver; far.control = d.control;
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
    h('button', { title: s.title, onclick: () => { close(); openFar(s); } }, mark(s), h('span.t', s.title)), h('small', s.status === 'waiting' ? 'asks there' : ago(s.updated)), ib('more', 'More', e => menu(e.currentTarget, farMenu(s))));
  return [h('div.farhead', h('b', deviceName()), h('small.muted', 'View only. Right-click a chat to copy it to yours.'), far.control ? h('button.link', { onclick: () => { const id = S.device; useDevice(); delete roles[id]; useDevice(id); } }, 'It allows full control. Use it') : null, h('button.link', { onclick: () => useDevice() }, `Back to ${HOME}`)),
    far.state && far.state !== 'loading' ? h('p.err', far.state) : null, far.state && unpaired.has(S.device) ? h('button.link', { onclick: () => openPage('devices') }, 'Open Devices') : null, far.state === 'loading' && !all.length ? h('p.muted', h('span.spin'), ' Connecting') : null,
    ...[...by].sort((a, b) => !b[0] - !a[0]).map(([k, list]) => group(S.device + '/' + k, k ? folderOf(list[0]) : 'Pinned', list, () => list.slice(0, 30).map(row), { title: k && list[0].cwd })), !all.length && !far.state ? h('p.muted', 'No chats there.') : null];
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
  if (remote) {                                                          // it decides about its own devices, there
    put(b, h('p.muted', `You are working on ${deviceName()}. Its devices are managed there, yours on ${HOME}.`), h('button.primary', { onclick: () => useDevice() }, `Back to ${HOME}`)); return { show() {}, close() {} };
  }
  let their = {};
  let d = null, shown = null, link = null, push = false;
  const ask = () => Promise.all(d.peers.filter(p => p.online).map(async p => { their[p.id] = await roleOf(p.id).catch(() => null); })).then(draw);
  const control = guard(async on => {
    if (on && !await dialog({ title: 'Give full control?', text: 'Computers connected to this one can then send prompts, approve requests, change files and run commands here, as if you sat at it. Only turn this on for your own computers.', ok: 'Give full control' })) return;
    S.settings.peer_control = on; draw(); await home('settings', { peer_control: on }, 'PATCH');
  });
  const load = async () => { [d, push] = await Promise.all([api('devices'), local ? false : pushOn().catch(() => false)]); draw(); ask(); }, act = async o => { const r = await api('devices', o); await load(); return r; };
  const name = async (was, run) => { const r = await dialog({ title: 'Rename', fields: [{ name: 'n', label: 'Name', value: was }], ok: 'Rename' }); if (r?.n) await run(r.n); };
  const row = (ic, title, about, ...end) => h('div.srow', h('div.drow', icon(ic), h('div', h('b', title), h('p.muted', about))), ...end);
  const more = items => ib('more', 'More', e => menu(e.currentTarget, items.filter(Boolean)));
  const device = x => row(x.role === 'view' ? 'screen' : 'phone', x.name + (x.hash === d.me ? ' (this one)' : ''), [x.role === 'view' && !S.settings.peer_control ? 'only looks at chats' : 'full control', `last used ${ago(x.seen) === 'now' ? 'now' : ago(x.seen) + ' ago'}`].filter(Boolean).join(', '),
    h('button', { onclick: guard(async () => { if (await dialog({ title: `Remove ${x.name}?`, text: 'It loses access at once and has to be connected again to get back in.', ok: 'Remove', bad: true })) await act({ op: 'revoke', hash: x.hash }); }) }, 'Remove'),
    more([{ label: 'Rename', run: () => name(x.name, n => act({ op: 'rename', hash: x.hash, name: n })) }]));
  const pairPhone = guard(async () => { const r = await api('devices', { op: 'code' }); link = null; shown = r; draw(); });
  const pairPc = guard(async () => { const r = await api('devices', { op: 'code', role: 'view' }); shown = null; link = r.url; draw(); copy(r.url); });
  // A link that does not work brings the dialog back with the reason in it, so it can be put right there.
  const join = guard(async () => {
    let id, value = '', text = 'On the other computer, open Settings, Devices and press “Let a computer look at this one”. Paste its link here within 5 minutes.';
    while (!id) {
      const r = await dialog({ title: 'Connect a computer', text, fields: [{ name: 'l', label: 'Link', value, placeholder: 'https://name.tailnet.ts.net:8832/connect#…' }], ok: 'Connect' }); if (!r?.l) return;
      const wait = h('div.toast', { role: 'status' }, h('span.spin'), ' Connecting. This can take 20 seconds.'); document.getElementById('toasts').append(wait);
      try { ({ id } = await act({ op: 'connect', link: value = r.l })); } catch (e) { text = h('b.err', { role: 'alert' }, 'Not connected. ' + e.message); if (!/\/connect#/.test(value)) value = ''; } finally { wait.remove(); }
    } 
    toast('Connected'); pairing(id, true); S.peers = d.peers; emit('peers'); useDevice(id);
  });
  function draw() {
    const l = d?.link, on = l?.on, mine = (d?.devices || []).filter(x => x.account), here = (d?.devices || []).filter(x => !x.account);
    put(b, h('p.muted', 'Your phone works here as if you sat at this computer. You choose below what other computers may do.'),
      !d ? h('p.muted', h('span.spin'), ' Checking Tailscale') : [
        h('section', h('h2', HOME), row('screen', 'This computer', l.available ? on ? `Reachable from your own Tailscale network at ${l.host}` : 'Not reachable from other devices' : l.why || 'Tailscale is not running.',
          l.available && local ? h('label.switch', h('input', { type: 'checkbox', checked: on, 'aria-label': 'Let paired devices connect', onchange: guard(async e => { try { await api('devices', { op: 'link', on: e.target.checked }); } finally { shown = link = null; await load(); } }) })) : null),
          !l.available ? h('p.muted', 'Install Tailscale on this computer and on your phone or iPad, and sign in to both with the same Tailscale account. Then reload this page.') : null,
          on && !l.https ? h('p.muted', l.certs ? l.note || 'HTTPS certificates are on. Close and reopen Parachute to get the HTTPS address.' : ['This address has no HTTPS yet, so phones get no notifications or microphone button. Turn on HTTPS Certificates in the ', h('a', { href: 'https://login.tailscale.com/admin/dns', target: '_blank', rel: 'noreferrer' }, 'Tailscale admin console'), ' under DNS, then reopen this page. The links here change to HTTPS by themselves.']) : null,
          on && local ? h('div.field', h('div', h('b', 'Keep running when this window closes'), h('p.muted', 'Otherwise the site stops with it. An idle server uses next to nothing.')), h('label.switch', h('input', { type: 'checkbox', checked: S.settings.keep_running, 'aria-label': 'Keep running when this window closes', onchange: e => home('settings', { keep_running: e.target.checked }, 'PATCH') }))) : null),
        !local ? h('section', h('h2', 'This device'), h('div.field', h('div', h('b', 'Notifications'), h('p.muted', pushMissing() || 'When Claude asks something or finishes, even while Parachute is closed here.')), h('label.switch', h('input', { type: 'checkbox', checked: push, disabled: !!pushMissing(), 'aria-label': 'Notifications on this device', onchange: guard(async e => { try { await setPush(e.target.checked); } finally { await load(); } }) })))) : null,
        h('section', h('h2', 'Phones and browsers'), mine.filter(x => x.role !== 'view').map(device), !mine.some(x => x.role !== 'view') ? h('p.muted', 'None yet. A paired phone or iPad can prompt Claude, approve requests and read files.') : null,
          h('div.row.wrap', h('button.primary', { disabled: !on, onclick: pairPhone }, 'Connect a phone or iPad'), on ? h('button', { title: 'For a phone or browser that is already connected. It lets nobody new in.', onclick: () => copy(l.url) }, 'Copy address') : null), !on && l.available ? h('p.muted', 'Turn on the switch above first.') : null,
          shown ? h('div.pairing', h('div.qr', h('img', { src: 'data:image/svg+xml,' + encodeURIComponent(shown.qr), alt: 'Pairing code' })), h('div', h('p', 'Scan it with the camera of the phone or iPad. Tailscale has to be on there.'), h('p.muted', 'It works once, for 5 minutes. In Safari, choose Share, then Add to Home Screen, and Parachute opens like an app.'), /^http:/.test(shown.url) ? h('p.muted', 'This link has no HTTPS: no notifications or microphone on the phone.') : null, h('button', { onclick: () => copy(shown.url) }, 'Copy the link instead'))) : null),
        h('section', h('h2', 'Other computers'), S.peers.map(p => { const x = d.peers.find(y => y.id === p.id) || p; return row('screen', x.name, unpaired.has(p.id) ? 'it has unpaired this one. Connect it again' : x.online ? `online${their[p.id] ? their[p.id].control ? ', full control' : ', view only' : ''}` : 'offline or asleep', h('button', { onclick: () => useDevice(p.id) }, their[p.id]?.control ? 'Use it' : 'View chats'),
            h('button', { onclick: guard(async () => { if (await dialog({ title: `Remove ${x.name}?`, text: 'Its chats are no longer shown here. Chats you copied stay.', ok: 'Remove', bad: true })) { if (S.device === x.id) useDevice(); await act({ op: 'peer_drop', id: x.id }); S.peers = d.peers; emit('peers'); } }) }, 'Remove'), more([{ label: 'Rename', run: () => name(x.name, async n => { await act({ op: 'peer_rename', id: x.id, name: n }); S.peers = d.peers; emit('peers'); }) }])); }),
          !S.peers.length ? h('p.muted', 'A computer that also runs Parachute can be added. You see its chats and can copy one here to continue it. If it gives full control, you can also continue them there.') : null,
          h('div.field', h('div', h('b', 'What other computers may do here'), h('p.muted', 'View only: read chats and copy them. Full control: use this computer as if they were it. It takes effect at once.')), h('div.seg', [[false, 'View only'], [true, 'Full control']].map(([v, n]) => h('button', { class: !!S.settings.peer_control === v ? 'on' : '', 'aria-pressed': String(!!S.settings.peer_control === v), onclick: () => !!S.settings.peer_control !== v && control(v) }, n)))),
          h('div.row.wrap', h('button', { onclick: join }, 'Connect a computer'), h('button', { disabled: !on, onclick: pairPc }, 'Let a computer look at this one')),
          link ? h('div.linkbox', h('p', 'Paste this link in Parachute on the other computer: Settings, Devices, Connect a computer. A browser cannot open it. It works once, for 5 minutes.'), h('div.row', h('input', { type: 'text', readOnly: true, value: link, 'aria-label': 'Link', onfocus: e => e.target.select() }), h('button', { onclick: () => copy(link) }, 'Copy'))) : null,
          mine.some(x => x.role === 'view') ? h('div', h('p.muted', S.settings.peer_control ? 'These can use this computer:' : 'These can look at the chats here:'), mine.filter(x => x.role === 'view').map(device)) : null),
        here.some(x => x.hash !== d.me) ? h('section', h('h2', 'Signed in on this computer'), here.filter(x => x.hash !== d.me).map(device)) : null]);
  }
  draw(); guard(load)();
  const offs = [on('settings', draw), on('peers', draw)];
  return { show: () => d && guard(load)(), close: () => offs.forEach(f => f()) };
}
