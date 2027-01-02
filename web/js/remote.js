// Carries out what Claude asked the window to open (server/window.py).
import { guard } from './util.js';
import { S, on } from './store.js';
import * as L from './layout.js';
import { openFile } from './chat.js';
import { openGit } from './git.js';
import { newTerm } from './term.js';
import { openAgents } from './agents.js';
import { openRun } from './runs.js';
import { openProjects, openProject } from './projects.js';
import { openPage } from './panels.js';
import { palette } from './palette.js';

const DO = {
  parallel_chat: m => { S.sessions.set(m.row.id, m.row); L.open({ kind: 'chat', key: m.row.id, title: m.row.title }, m.where); },
  git: m => openGit(m.path, m.where), file: m => openFile(m.path, { where: m.where, line: m.line }), terminal: m => newTerm(m.path, m.where),
  agents: m => openAgents(m.sid), run: m => openRun(m.id, m.title, m.where), projects: openProjects, project: m => openProject({ path: m.path, name: S.projects.find(p => p.path.toLowerCase() === m.path.toLowerCase())?.name || 'Project' }),
  usage: () => openPage('usage'), skills: () => openPage('skills'), settings: m => m.page === 'devices' ? openPage('devices') : openPage('settings', m.page), search: m => palette(m.query),
};
DO.new_chat = DO.parallel_chat;
// Only a window that shows the chat reacts, so asking on the phone does not rearrange the desktop.
on('ui', guard(async m => { const t = L.allTabs().find(t => t.kind === 'chat' && t.key === m.sid); if (!t) return; L.show(t.id); await DO[m.open]?.(m); }));
