// Settings, Updates: asks GitHub when told to, and brings this copy up to date, by itself or through an agent (server/update.py).
// Only the buttons here update or restart Parachute, and both say first what a restart ends. Nothing else in the app offers it.
import { h, api, dialog, guard, remote, toast } from './util.js';
import { S, wsSend } from './store.js';
import { newChat } from './explorer.js';

let got = null, doing = '', failed = '', waits = '';          // kept while the page is closed
const many = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`;
const WHY = { zip: 'This copy came from the ZIP, so an agent updates it. It makes a backup first.', branch: 'This copy is on another Git branch, so an agent has to look at it.',
  changed: 'Files of this copy were changed, so an agent has to look at it. It asks before anything of yours is replaced.', commits: 'This copy has commits that are not on GitHub, so an agent has to look at it.' };
const agent = guard(async () => {
  const s = await newChat({ cwd: got.agent.cwd }); if (!s) return;
  wsSend({ do: 'send', sid: s.id, images: [], refs: [], text: got.agent.text + (failed ? `\n\nThe Update button was tried first and said: ${failed}` : '') });
});
/** Says what a restart ends. Always asked: terminals and background work do not show as a busy chat. */
const warn = update => {
  const busy = [...S.sessions.values()].filter(s => s.status !== 'idle').length;
  return dialog({ title: update ? 'Update and restart Parachute?' : 'Restart Parachute?', ok: update ? 'Update and restart' : 'Restart', bad: busy > 0,
    text: `${busy ? `${many(busy, 'chat')} ${busy === 1 ? 'is' : 'are'} working right now and would be interrupted.` : 'No chat is working right now.'} `
      + (update ? 'Parachute restarts by itself once the update is in, unless only its pages changed. ' : '') + 'A restart stops replies being written, background work and open terminals, also those started from other devices. Red teams and swarms pause. Your chats and settings are kept.' });
};
const restart = async () => { await api('restart', {}); waits = 'now'; toast('Restarting'); };
/** What the page shows. `draw` shows it again once something is known. */
export function updates(draw) {
  const act = (name, run) => async () => { if (doing) return; doing = name; failed = ''; draw(); try { await run(); } catch (e) { failed = e.message; } finally { doing = ''; draw(); } };
  const check = act('check', async () => { got = null; got = await api('update'); waits = got.waits; });
  const install = act('install', async () => { const r = await api('update', { to: got.to }); waits = r.waits; got = { ...got, behind: 0, new: [], done: true }; if (waits === 'server') { S.stale = true; await restart(); } });
  const ask = (update, run) => guard(async () => { if (!doing && await warn(update)) await run(); });
  const need = waits || (S.stale === true ? 'server' : '');          // the code on disk can be newer without this button: an agent or a pull
  const where = remote ? 'on that computer' : 'on your computer', n = got?.new.length, asks = got?.behind && (got.why || failed), mine = got?.version || `number ${got?.have}`;
  const say = doing === 'check' ? 'Asking GitHub' : doing === 'install' ? 'Updating. This can take a few minutes when packages changed. Chats carry on until it restarts.' : waits === 'now' ? 'Restarting to use the new version.' : !got ? 'Compares this copy with the newest version on GitHub. Nothing changes until you press Update.'
    : got.done ? 'Updated.' : !got.behind ? `You have the newest version (${mine}).` : n ? `${many(n, 'new feature')} since yours (${mine}).` : `${many(got.behind, 'small change')} since yours, no new features.`;
  return [h('div.field', h('div', h('b', 'Parachute ', S.version), h('p.muted', { role: 'status' }, doing ? h('span.spin') : null, doing ? ' ' : '', say)),
    got?.behind && !doing ? h('button', { onclick: check }, 'Check again') : h('button', { disabled: !!doing, onclick: check }, 'Check for updates'),
    got?.behind ? asks ? h('button.primary', { disabled: !!doing, onclick: agent }, 'Update with an agent') : h('button.primary', { disabled: !!doing, onclick: ask(true, install) }, 'Update') : null),
  failed && h('p.err', { role: 'alert' }, failed), got?.behind && got.why && h('p.muted', WHY[got.why]),
  !doing && need !== 'now' && (need === 'window' ? h('p', `Close Parachute ${where} and open it again to use the new version. Wait for chats that are working.`)
    : need === 'server' ? h('div.field', h('div', h('b', 'Restart to use the new version'), h('p.muted', 'It asks first, and says what would be interrupted.')), h('button.primary', { onclick: ask(false, act('restart', restart)) }, 'Restart'))
      : got?.done && h('div.field', h('div', h('b', 'Reload to use the new version')), h('button.primary', { onclick: () => location.reload() }, 'Reload'))),
  ...(got?.new || []).map(e => h('section.newin', h('b', e.version ? `${e.version}: ${e.title}` : e.title), ' ', h('small.muted', e.date), h('p.muted', e.about)))];
}
