// Ctrl shortcuts, as in a browser or an editor. Alt and Space keys are in palette.js.
// In an ordinary browser Ctrl+N, T and W belong to the browser, so there only the Alt keys do these jobs.
import { dialog, guard, toast } from './util.js';
import { S, on } from './store.js';
import * as L from './layout.js';
import { palette, KEYS } from './palette.js';
import { newChat, elsewhere, chooseFolder, setFolder, folder, toggleSide } from './explorer.js';
import { openPage } from './panels.js';
import { newTerm } from './term.js';
import { nextAccount, currentSession } from './chat.js';
import { toggleLocal } from './local.js';
import { nextProvider } from './providers.js';
import { help } from './help.js';
import { nextDevice } from './devices.js';
import { onHighlight, highlighted } from './ask.js';

export const newTab = () => L.open({ kind: 'blank', key: 'blank' + Math.random(), title: 'New tab' });
async function closeTab() {
  const t = L.activeTab(); if (!t) return;
  // Ctrl+W deletes a word in a shell, so a habit must not end what runs there.
  if (t.kind === 'term' && L.viewOf(t.id)?.running?.() && !await dialog({ title: `Close ${t.title}?`, text: 'Whatever runs in this terminal stops.', ok: 'Close', bad: true, enter: true })) return L.viewOf(t.id)?.focus?.();
  return L.close(t.id);
}
/** Closes a whole pane with all its tabs. Its chats stay in the sidebar and go on working. */
export async function closePane(id) {
  const busy = L.tabsOf(id).filter(t => t.kind === 'term' && L.viewOf(t.id)?.running?.());
  if (busy.length && !await dialog({ title: 'Close this window?', text: `${busy.length > 1 ? busy.length + ' terminals stop' : 'The terminal in it stops'}, with whatever runs there.`, ok: 'Close', bad: true, enter: true })) return;
  return L.closePane(id);
}
on('sidebar', () => toggleSide(true));
on('closepane', id => guard(closePane)(id));
const seek = () => L.viewOf(L.activeTab()?.id)?.find, findHere = () => seek() ? seek()() : toast('Open a chat first.');
const toChat = () => onHighlight('chat') || toast('Highlight some text first.');
/** Ctrl+S goes to the next account, but on a file it keeps its old meaning: unsaved changes are saved, a picture or document is downloaded. */
const turn = () => { const t = L.activeTab(), v = t && L.viewOf(t.id); if (t?.dirty && v?.save) return v.save(); if (!v?.grab?.()) return nextAccount(); };
const DO = {
  f: findHere, e: () => onHighlight('explain'), 'shift+b': toChat,
  n: () => newChat(), 'shift+n': elsewhere, t: newTab, 'shift+t': () => L.reopen(), w: closeTab, 'shift+w': () => closePane(),
  tab: () => L.cycle(1), 'shift+tab': () => L.cycle(-1), pagedown: () => L.cycle(1), pageup: () => L.cycle(-1),
  p: () => palette(), 'shift+f': () => palette('>'), o: async () => setFolder(await chooseFolder()), b: () => onHighlight('ask') || toggleSide(),
  ',': () => openPage('settings'), h: help, d: nextDevice, s: turn, m: () => nextProvider(currentSession()), 'shift+m': () => toggleLocal(currentSession()), '\\': () => L.splitActive('row'), '`': () => newTerm(folder || S.home),
};
for (let i = 1; i < 10; i++) DO[i] = () => L.nth(i);
const IF = { f: seek, e: highlighted, s: e => !e.target.closest?.('.v-code') };                                       // else the key keeps what it does there
const SHELL = new Set(['d', 's', 'm', 'p', 'o', 'b', 'e', '\\', 'pagedown', 'pageup']);          // a terminal needs these itself
KEYS.push(['Ctrl+H', 'All shortcuts', help], ['Ctrl+K', 'Search everything', () => palette()], ['Ctrl+N', 'New chat', DO.n], ['Ctrl+Shift+N', 'New chat in another folder', elsewhere], ['Ctrl+T', 'Empty tab', newTab], ['Ctrl+W', 'Close tab', closeTab], ['Ctrl+Shift+W', 'Close the whole window (pane)', () => closePane()], ['Ctrl+Shift+T', 'Reopen what was closed', DO['shift+t']],
  ['Ctrl+Tab', 'Next tab', DO.tab], ['Ctrl+Shift+Tab', 'Previous tab', DO['shift+tab']], ['Ctrl+1 to 9', 'Go to a tab'], ['Ctrl+P', 'Find a file', DO.p], ['Ctrl+F', 'Find in this chat', findHere], ['Ctrl+Shift+F', 'Search text in files', DO['shift+f']], ['Ctrl+O', 'Open a folder', DO.o], ['Ctrl+B', 'Show or hide the sidebar', () => toggleSide()], ['Ctrl+B on a highlight', 'Branch: ask about it'], ['Ctrl+Shift+B on a highlight', 'Branch into a chat beside this one'], ['Ctrl+E on a highlight', 'Explain it'], ['Ctrl+D', 'Next device', nextDevice], ['Ctrl+M', 'Next provider for this chat: Claude, ChatGPT, Gemini', DO.m], ['Ctrl+Shift+M', 'Switch between local and subscription models', DO['shift+m']], ['Ctrl+S', 'Next account, of the provider the chat is with. In the file editor: save. On a picture or document: download', turn], ['Ctrl+`', 'Terminal', DO['`']], ['Ctrl+,', 'Settings', DO[',']], ['Ctrl+\\', 'Split', DO['\\']]);

const run = k => { if (!document.querySelector('dialog[open]')) guard(async () => DO[k]())(); };
addEventListener('keydown', e => {
  if (!(e.ctrlKey || e.metaKey) || e.altKey || document.querySelector('dialog[open]')) return;
  const k = (e.shiftKey ? 'shift+' : '') + (e.code === 'Backquote' ? '`' : e.key.toLowerCase());
  if (!Object.hasOwn(DO, k) || (SHELL.has(k) && e.target.closest?.('.xterm')) || (/^[dm]$/.test(k) && e.target.closest?.('.monaco-editor')) || (IF[k] && !IF[k](e))) return;
  e.preventDefault(); e.stopImmediatePropagation();
  if (!e.repeat || k.endsWith('tab')) run(k);
}, true);
on('shortcut', k => { if (Object.hasOwn(DO, k)) run(k); });                 // pressed inside a web page (webpane.py)
