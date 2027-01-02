# Parachute: guide for agents

Desktop harness around the `claude` CLI, and through bridges around OpenAI's Codex and Google's Antigravity. Python server, browser interface with no build step, WebView2 window.
Update **Status** and any table below in the same commit as the change that makes it wrong.
After adding or changing a feature, add it to [.update](.update), the log agents follow to update copies on other computers.

## Rules

- **The repository is public. Never commit personal information**: names, emails, account details, private paths, chats.
  `.githooks/pre-commit` blocks secrets and the patterns in `%LOCALAPPDATA%\Parachute\private-patterns.txt`. Turn it on in a new clone with `git config core.hooksPath .githooks`.
- Versions are Alpha 0.1, 0.2, 0.3 and so on (0.10 follows 0.9). Each new entry in `.update` is the next one and names it before its title:
  `### 136. Alpha 0.2: ...`. Nothing else holds a version number. When another chat took yours first, take the next.
- Small commits, one change each. The owner's goal is 75 on a day of work, made of real changes only.
- Priorities: speed, then token cost, then ease of use. Measure before claiming a saving.
- Runtime state belongs in `%LOCALAPPDATA%\Parachute` (`DATA`), never here: this folder may be synced to a cloud drive.
- No frameworks, no build step. Prefer the platform and what is already in `util.js`.

## Run and check

```powershell
$py = "$env:LOCALAPPDATA\Parachute\venv\Scripts\python.exe"
powershell -ExecutionPolicy Bypass -File install.ps1     # set up or update
& $py desktop.py                                         # the app
& $py -m server.app                                      # server only, http://127.0.0.1:8830
& $py -m pip install -r requirements-dev.txt; & $py -m pytest -q tests    # about a minute, no tokens spent
```

`python tools/package.py` makes a ZIP for other people. The owner does not want one kept: make it only when asked.
To try the installer without touching this one, set `PARACHUTE_HOME`, `PARACHUTE_DATA` and `PARACHUTE_START` and pass `-NoLaunch`.

For a separate copy while the real one runs, set `PARACHUTE_PORT`, `PARACHUTE_DATA` and `PARACHUTE_PROJECTS`, and copy `vendor/` into the new data folder.
To try a run without tokens, start that copy with `python tests/fake_app.py`: the agents are made up (`scripted` in `tests/fake_provider.py`). `tests/test_run_panel.py` drives it in Edge or Chrome and is skipped without one.
A browser needs a code first: POST `{"key": <contents of DATA/launch.key>}` to `/api/launch`, then open `/pair?code=...`.
Static files are served fresh, so reload after a client change. Restart the server after a Python change.

## Map

| Want to change | Look in |
| --- | --- |
| Window, start and stop | `desktop.py` |
| Title bar colours | `TitleBar` in `desktop.py`, `titleBar` in `theme.js` |
| Installer, the ZIP to share | `Install Parachute.cmd`, `install.ps1`, `tools/package.py` |
| Settings, Updates: the check on GitHub, updating this copy or sending an agent, the restart and its warning (offered nowhere else) | `server/update.py`, `web/js/update.js` |
| Update log for other copies, the version of each entry | `.update`, checked by `tests/test_update.py`; `newest` and `version` in `server/update.py` read the version from it |
| First sign-in | `checkSignIn` in `main.js`, `signIn` in `panels.js`, `find_claude` in `app.py` |
| HTTP routes, security checks | `server/app.py` (`guard`), `server/phone.py` (`Auth`) |
| Settings, Devices: pairing, links, the Tailscale switch | `devicesPage` in `web/js/devices.js`, `server/phone.py` |
| Chats of other computers, full control | `server/peers.py`, `far` and `useDevice` in `devices.js`, `receive` in `sessions.py`; several entries of one computer: `listing`, `spare`; one that has unpaired this one: `pairing` in `devices.js` |
| Steps folded into one line, the message kept at the top | `fold`, `tally`, `pin` in `chat.js` |
| Notifications, phone push | `server/notify.py`, `web/js/notify.js`, `web/sw.js`; whether someone is looking is `looking`, `look` and `stir` in `store.js` and `in_view` in `desktop.py`, the offer to turn push on is `offerPush` |
| The "thinking" line while nothing else shows that the model is at work | `wait` in `chat.js`; what a provider announces itself is drawn by `write` |
| Messages waiting for the turn to end | `next`, `push`, `send`, `enqueue` in `sessions.py`, `drawQueue` in `chat.js` |
| Questions to the user, the review before they are sent | `web/js/question.js`, `codex.py`, `choice_question` (Gemini and local text), `answer` in `sessions.py` |
| Who answers in a chat (Claude, ChatGPT, Gemini, local GGUF), its accounts, default models | `server/providers.py`, `web/js/providers.js`; `turn_to`, `move`, `configure` in `sessions.py` |
| Settings of a local model (Settings, Local models, Edit): what there is, limits, descriptions, how they reach llama.cpp, how a model is split between graphics card and memory | `server/local_tuning.py` (`sheet`, `plan`, `arguments`, `request`), `tune` and `_Setup` in `local_models.py`, `web/js/tune.js`; graphics card support is `install_gpu` in `local_setup.py` |
| Another provider's program made to look like `claude` | `server/bridge.py` (what both share), `server/codex.py` (ChatGPT), `server/acp.py` (Gemini) |
| A provider's colour and mark, its box on the Usage page | `.p-claude` and the lines beside it in `app.css`, the icons of the same names in `util.js`, `lane` in `panels.js` |
| What a provider is told of a chat it was not in | `server/recall.py`, `missed` in `sessions.py` |
| At a usage limit: messages sent back to wait, going on elsewhere | `hold`, `cut`, `go_on`, `wish` in `sessions.py`; `waysOn` in `providers.js`, `drawQueue` in `chat.js` |
| Switching accounts (Ctrl+S, `/account`, the button in the status line) | `pickAccount` and `nextAccount` in `chat.js`, `accountSwitch` in `main.js`, `accounts` in `providers.js`; `use` and `configure` in `sessions.py` |
| `/clear` and `/recover` | `Manager.clear`, `recover`, `forget_cleared` (deletes what was cleared at the next message) and `KEEP` in `sessions.py`; `clearing` in `slash.js`, `swapped` in `chat.js` |
| The marks left of a chat: a full circle for a new reply, a hollow one for a question | `mark` in `explorer.js`; `unseen` is set by `Manager.tell` and ended by `saw` in `sessions.py`. 2 is "Mark as unread" (`chatMenu`), ended by `opened` in `main.js` |
| Autocontinue | `carry_on` in `sessions.py`, `.auto` in `chat.js` |
| Drawer, swipes, holding a finger, the phone keyboard | `web/js/touch.js`, `#scrim` in `app.css` |
| Phone header and open windows | `drawBar`, `windows` in `main.js` |
| Phone and tablet layout | the media queries in `app.css`, the same ones in `util.js` (`mobile`, `tablet`, `drawer`) |
| Talking to `claude`, permissions, status, cost | `server/sessions.py` |
| Settings and defaults, lean tool list | `server/config.py` |
| Tables: sessions, events, turns, devices | `server/db.py` |
| Web reach: YouTube captions, its setting and the switch in each chat | `server/reach.py`, `server/captions_child.py`; `reach`, `consent` in `sessions.py`, `tools`, `later` in `window.py`; `reaches` in `slash.js` |
| Token-saving rules in every chat, what counts as a cache rebuild, when a summary is due | `server/saving.py`; `argv`, `called`, `compacted`, `summarise` in `sessions.py` |
| Estimated cost of ChatGPT and Gemini: the daily price list, turns without a price | `server/rates.py`; `spent` in `bridge.py` |
| Cache chip, the offer to start from the summary, the question before a model switch, list prices | `web/js/cache.js`, `drawOffer` in `chat.js` |
| `/COMPACT` beside the context dial | `drawStatus` in `main.js`, `compact` in `chat.js` |
| Cache rebuilds and model calls on the Usage page | `saved` in `panels.js`, tables `turn_info` and `rebuilds` |
| Highlight questions (Branch, Explain), commit messages, dictation tidying | `server/ask.py`, `web/js/ask.js` (`onHighlight` for the keys) |
| Dictation, pictures | `server/voice.py`, `server/images.py`, `web/js/voice.js`, `web/js/pictures.js` |
| Attach last photo taken (iPhone, iPad): an Apple Shortcut posts it to an address that works once | `lastPhoto`, `photoSetup` in `web/js/pictures.js`, `PHOTOS` in `server/app.py` |
| LaTeX: what counts as a formula, drawing it | `web/js/math.js`: `lift` takes formulas out before Markdown, `land` puts them back, `dollars` tells money from maths; KaTeX comes from `bootstrap.py` and loads with the first formula |
| Wide tables and formulas on a phone, pulled sideways | `roomy` in `util.js` and the media query below `.tablewrap` in `app.css`; swipes leave them alone by `taken` in `touch.js` |
| What may move sideways on a phone: only wide things, never the page or menu around them | the media query above `.measure` in `app.css`. Anything new that can be wider than the screen needs its own scrolling box (`roomy`, `figures` in `util.js`), or it is cut off |
| Pictures and HTML pages named in a reply | `web/js/rich.js` (`enrich`, called by `md` in `util.js`) |
| Text sizes in replies (`<font size=1>` to 7) | `.md font` in `app.css`; `flat` in `notify.py` takes the tags out |
| Graphs with sliders (```` ```graph ````) | `web/js/graph.js` (`read` parses, `graph` draws); Claude learns the format in `TOOL` in `server/window.py` |
| Opening a picture large, pictures a tool returned | `showPic` in `pictures.js`, `keep` in `server/images.py`, `pics` in `chat.js` |
| Files attached in the chat bar (sent as paths, copies in `DATA/uploads`) | `upload` in `server/app.py`, `upload` and `paths` in `chat.js`, `chooseFile` in `explorer.js` |
| File reading, search, previews; finding names in the folder picker and the file tree | `server/files.py` (`names`), `web/js/viewer.js`, `chooseFolder` and `findFiles` in `explorer.js` |
| Code editor (Monaco, light version on touch) | `web/js/editor.js` |
| Slides, Word, Excel | `server/slides.py`, `server/office.py`, `web/js/slides.js` |
| Git and GitHub | `server/gitops.py`, `web/js/git.js` |
| Terminals | `server/terminal.py`, `web/js/term.js` |
| File links in chats and documents | `fileLinks` and the marked setup in `util.js`, `web/js/links.js`, `locate` in `server/files.py` |
| Web pages in a tab, link menu | `webpane.py` (desktop window), `web/js/web.js` |
| Requests for permission, the notice when a chat is hidden | `request`, `settle`, `clear_perms` in `sessions.py`, `permCard` in `chat.js`, `web/js/asks.js` |
| Subagent map, each agent's function and live work, sending, stopping and asking the orchestrator | `server/agents.py` (graph, `role_of`, `job_of`, deploy text), `agent()` in `sessions.py`, `orchestrator` in `ask.py` and `app.py`, `orchestratorAsk` and `detail` in `web/js/agents.js` |
| What moves between agents on the map, its legend, short summaries on a pressed link or card | `kind`, `brief`, `sent` and `gives` in `server/agents.py`, `KINDS`, `shortText`, `wire`, `depart`, `replay`, `flows`, `between` in `agents.js` |
| Red teams and swarms (`/redteam`, `/swarm`): the steps, who takes part, the monitor, the budget, Claude's offer of one | `server/runs.py` (`red`, `swarm`, `Run.ask`, `Runs`, `suggest`), `web/js/runpanel.js` (`chatRuns`, the panel in the chat and the line above the message box), `web/js/runs.js` (`monitor`, which the panel and the tab share, `phase` what state it shows, `drawRed` and `drawMap` the maps, `seats` who is still to come, `gate` the plan); what each agent is told and how its answer is read: `server/briefs.py`; prompts folded and JSON shown as text in the agents' chats: `web/js/told.js` |
| The private copies a run works in, applying a version or keeping it as a branch | `server/copies.py` |
| What an agent that only reads may run | `TOOLS` and `fence` in `runs.py` for Claude, `looks` in `bridge.py` for ChatGPT, `asked` in `acp.py` for Gemini |
| `/model`, `/effort`, `/usage` and other menus, their order | `web/js/slash.js` |
| `/commands`, the list of them | `on('commands')` in `web/js/help.js` |
| Plan limits | `server/limits.py` (`soon` answers at once, `tell` sends what was read since), `providers.py` for the others, `tidy` in `store.js`, `usebox` in `explorer.js` (minimizes to `topLimit` in `providers.js`; other accounts show only while several providers are at work: `alongside` in `providers.js`), `meter`, `limitsOf` and `setPace` (the even-pace mark) in `panels.js` |
| App icon, Start Menu shortcut | `tools/icons.py`, `server/shortcut.py`; the logo inside the app is `logo` in `util.js` and follows the theme |
| Parallel chats | `Manager.parallel`, `snapshot`, `seed` in `sessions.py`; `parallel`, `chatMenu` in `chat.js`; the card in `ask.js` |
| Projects, their folder limits, deleting one | `server/projects.py` (`limit`), `delete_project` in `app.py`, `folders()` in `sessions.py`, `web/js/projects.js` |
| What Claude can open in the window | `server/window.py`, `web/js/remote.js` |
| Downloading files, what a chat made | `server/made.py`, `save_url` and `MAX_SAVE` in `server/files.py`, `web/js/files.js` |
| Download buttons in a chat: the row of files under a reply, the arrow on a picture | `maker` in `files.js`, `pics` in `chat.js`, `keep` in `rich.js`; Ctrl+S is `turn` in `keys.js` and `grab` in `viewer.js` |
| Picking chats in the sidebar to delete them: what can be picked, what picking several at once leaves out | `web/js/clean.js` (`busy`, `kept`), drawn by `drawChats` in `explorer.js` |
| Chats without a folder: what they are given, what they may read, where they are offered | `is_plain`, `plain_limit` and `PLAIN_RULES` in `server/projects.py`, `PLAIN_TOOLS` in `config.py`, `plain` in `codex.py`; `plainChat`, `elsewhere` and `chatFolder` in `explorer.js`, `tests/test_plain.py` |
| Pins | `pinned` in `sessions`, the `pinned_projects` setting, `drawChats` in `explorer.js` |
| Importing earlier conversations | `server/history.py` |
| Skills and the picked list | `server/skills.py`, `server/catalog.json`, `web/js/panels.js` |
| Usage, settings, accounts pages | `web/js/panels.js` (usage: the plan filter is `filter`, the histogram `bars`); `/api/usage` in `app.py` |
| Tabs and split panes | `web/js/layout.js` |
| Dragging a tab: its place in a bar, the box that shows where it lands | `take`, `follow`, `spot`, `landing`, `letGo` in `layout.js`; `.guide`, `.ghost` in `app.css` |
| Sidebar, new chats, folding the files away or a group of chats (`group`) | `web/js/explorer.js` |
| Find in a chat, similar words | `web/js/find.js` (`stem`, `cosine`, `alike`), `more` in `chat.js` brings in the older messages |
| Leader keys, search | `web/js/palette.js` |
| All shortcuts (Ctrl+H) | `web/js/help.js`, filled from the lists the keys run from |
| Ctrl shortcuts | `web/js/keys.js`; `KEYS` in `webpane.py` while a web page has the keyboard |
| Status bar, start screen | `web/js/main.js` |
| The user's own colours over a theme, fonts, borders, spacing | `COLORS`, `tuned`, `shape`, `FONTS` in `theme.js`; the `colors` and `style` settings; `colors()` and `styles()` in `panels.js` |
| Colours, effects | `web/js/theme.js`, `themes/*.conf`, `web/css/app.css` |
| Shared state and live updates | `web/js/store.js`, `server/hub.py` |
| DOM helpers, Markdown, menus, dialogs, icons | `web/js/util.js` |
| Browser library versions | `server/bootstrap.py` (pinned, integrity-checked) |

## How to add

- **A kind of tab:** `L.register('name', { icon, open(tab, el) { ...; return { show, focus, canClose, close } } })`, then `L.open({ kind: 'name', key, title })`. Import the file in `main.js`.
- **A file viewer:** give it a kind in `files.read`, then a branch in `draw()` in `viewer.js`.
- **A setting:** add it to `DEFAULTS`, then a control in `panels.js`. The API accepts only known keys of the right type.
- **A setting of local models:** an entry in `sheet` in `local_tuning.py`, with `load=True` if the model has to load again, then its use in `arguments` or `request`. The page draws it by itself.
- **A theme:** drop a kitty `.conf` in `themes/` with `## name:` and `## blurb:` lines.
- **A colour the user can change:** a line in `COLORS` in `theme.js`. Never write to a theme in `themes/`: changes are laid over it by `tuned`. Corners use `--r`, `--r1`, `--r2`, `--r3` and boxes `var(--bw) var(--bs)`, so that the Look settings reach them.
- **A background pattern:** a line in `PATTERNS` in `theme.js`: a name and an SVG tile. Size, strength, width and colour come from the `pattern` setting.
- **An effect:** a line in `FX` in `theme.js` and a `.fx-name` rule in `app.css`.
- **Something Claude can open:** a name in `OPENS` in `window.py`, any checks in `call`, and an entry in `DO` in `remote.js`.
- **A leader key:** the list in `palette.js`. It then works as Space then key, Alt with key, and alone on the start screen.
- **A slash menu:** an entry in `COMMANDS` in `slash.js`. `items` makes a menu, `run` acts at once, `when` and `none` say where it does not work and why. `/commands` and Ctrl+H list it by themselves. Names here hide the CLI's own.
- **A skill in the picked list:** `catalog.json`. `starter: true` puts it in the one-click set.
- **A kind of thing agents send:** a line in `KINDS` in `agents.js` (name, 12 by 12 shape, what is in it), a colour `.s-name` in `app.css`, and when it applies in `kind` in `agents.py`.
- **A kind of run:** a coroutine beside `red` and `swarm` in `runs.py`, in `KINDS` and `DEFAULTS`, made of `ask` (an agent, once for each key) and `once` (anything else, once), its texts in `briefs.py`, and its name in `NAMES` in `runs.js`.
- **A provider:** a `Bridge` that has `open`, `prompt`, `steer`, `interrupt`, `told`, `asked` and `answer`, then its name in `NAMES` (`config.py`) and its program in `find`, `argv`, `commands` and `_look` in `providers.py`. `tests/fake_provider.py` stands in for it.
- **A quick ask:** a prompt in `SYSTEM` in `ask.py`.

## How it works

- Each chat is one `claude -p` process speaking stream-json both ways. It starts on the first message, stops after 20 idle minutes, and resumes from its transcript.
- Server to client: one WebSocket (`/ws`) with a `ch` field. `store.js` turns messages into events.
- A chat has a provider and a login (`sessions.provider`, `login`). For Claude its process is the CLI; for the others `Session.proc` is a `Bridge`, an object with the same few members that translates stream-json. So the queue, permissions, limits and autocontinue have one implementation.
- `lane` is a provider and login as a chat sees it (`claude`, `chatgpt:main`). `sessions.lanes` keeps for each the last event it knows, its thread, model, effort and context numbers. A switch costs no model call: the next message starts with what the new one missed, built from the recorded events, at most 120,000 characters, with the whole record in `DATA/recall`. Coming back resumes the old thread and tells it only what happened since.
- The makers' own programs do the signing in and hold the tokens. Parachute never reads or passes on one: Google's terms allow another interface around its unmodified program, not the use of its sign-in elsewhere. ChatGPT accounts are separate `CODEX_HOME` folders. Google's sign-in is in the Windows keyring, so there is one.
- A change of provider or login during a reply waits in `Session.then` for its end. `sessions.fallback` is where a chat goes on by itself when a limit stops it.
- Antigravity (1.6.7) reports a used-up quota as the last line of an ordinary reply, with success: `SPENT` in `acp.py` takes that line out and ends the turn as a limit, with its reset time (`lifts`).
- A message that a limit refused before anything answered it gets an `unsent` event and goes to the front of the queue, where it can be edited. While `limit_until` lies ahead, new messages join it there. "Switch to ChatGPT and go on", typed then, is carried out by `wish`, as nobody can read it.
- Usage of another provider is booked to its lane in `turns.account`. Their programs report no cost, so `rates.py` estimates it at list prices, which it reads from models.dev once a day where one of them is used (kept in `DATA/rates.json`). A cost of 0 in `turns` means that no price was known; it is filled in when one is.
- A project with folder limits runs only with Claude: nothing else enforces them.
- A chat without a folder runs in `DATA/plain`, which stays empty; being there is all that marks it (`is_plain`, `plain` in its row). Claude gets `PLAIN_TOOLS`, and a hook lets `Read` open only uploads and the chat's own long results, and keeps MCP tools other than claude.ai connectors out. Codex starts with its shell, viewer, plugins and each MCP server off, in a read-only sandbox, and whatever it still asks for is declined. Gemini has no such switches, so it is refused there.
- A run is a row in `runs` and several ordinary chats with its id in `sessions.run`, which the sidebar and other computers do not list. The steps are plain Python, not a model: each result is kept under a key, so after a pause, a limit or a restart the coroutine runs again from the top and passes over what is done.
- A run is planned, approved, followed and read in the chat that asked for it: `runpanel.js` puts the same `monitor` there that the tab has. It asks for a run once and then follows `run` and `run_live`; nothing polls. `/events` names the runs of a chat, so the panel is back after a reload. A chat seen from another computer that may only look gets one line.
- A run that rests says why in `cause` (`user`, `budget`, `limit`, `restart`, `failed`), and the page words its state from that, never from `why`. `still` marks an agent that gave no sign for `STILL` seconds: it is shown as stalled and nothing is stopped for it.
- `reviews` in a chat's row counts plans that wait for the user. The sidebar mark and the notice come from it, because a waiting plan is not a permission request and `asks.js` does not show it.
- A run stops at its plan (`review`) until the user starts it, always: from then on Parachute itself runs the plan's setup and check commands.
- Each builder and side works in a Git worktree in `DATA/runs/<id>`, made from a commit of the folder as it is, with what is not committed yet, that no branch names. A folder without Git gets a repository there instead. The user's folder changes only by **Use this one**, which applies a patch and leaves it uncommitted.
- An agent that only reads is held to that by its tools (Claude) or its bridge. Codex without a Windows sandbox asks about every command; `looks` says yes to a short list of reading commands within the folder and no to the rest, and nobody is asked. Agents of a run are not held to a project's folder limits, so a run is refused there, as it is in a chat without a folder.
- Quick asks, summaries and dictation tidying always use Claude.
- Accounts are separate `CLAUDE_CONFIG_DIR` folders. Changing a chat's account resumes the same transcript with `--allow-account-switch`.
- An account only says whose plan answers. All chats, past conversations, tabs, look and settings are shared by every account. `kv.account` is the one new chats start on (`Manager.use`), `sessions.account` the one that answers in a chat. Changing it restarts that chat's process at its next message; during a reply the change waits in `s.then`. Usage is booked to `ran_as`, the account that really answered, and the usage page filters by `turns.account`.
- A web page tab is a second WebView2 control laid over its tab, in the window's own browser process with a separate profile (`web`), so sites never get Parachute's cookie. It covers anything HTML draws, so it hides while a menu or dialog overlaps it: add new overlays to `OVER` in `web.js`. Hidden tabs are suspended. Claude's window tool cannot open pages on purpose: an address can carry data out without a permission prompt.
- Until entry 131 of `.update` each account had its own settings, as `name@account` in `kv`. Those rows are still there and nothing reads them: the plain names, which were Main's, count for all.
- A device has a role (`devices` table); its `account` only tells this computer's windows (empty) from paired ones. `view` devices reach only `/api/peer/*`, and with the setting `peer_control` on also what `peers.may` allows.
- Another computer is reached through the local server (`/api/peers/...`), which waits on one long poll for news, so looking on costs almost nothing. Its tabs are of kind `far`, in a tab space named `main~computer`.
- Full control: `remote` in `util.js` holds the other computer's id for this tab (`sessionStorage.device`). `api()`, both WebSockets, pictures and previews then go through `/api/peers/<id>/to/...` and `/raw-of/<id>/...`; `home()` always means this computer. **A new request in the page must use `api`, `home`, `via` or `rawUrl`, never a bare `/api/...`**, or it reaches the wrong computer.
- Going to another computer loads the page again, but nothing is waited for. `goTo` (`notify.js`) keeps what is on screen in `sessionStorage` (`keepSeen` in `store.js`), and the next visit draws that in its first frame (`useSeen`), then asks for what is true now. For a computer without a look, `fetchSeen` gets its first screen while the old one stays in view. A look is used once and is dropped when that computer takes full control back. `blocking="render"` in `index.html` keeps the old screen until `main.js` has drawn, so work before its first `await` must stay short.
- A computer that only looks on can download what a chat there made, and nothing else. `made.py` decides what counts, and each file has a link signed for that file alone (`save_url`), which `/raw-of/` passes on. Never give such a computer a `raw_url`: it opens the whole folder.
- Words of a reply go only to pages that show the chat (`watch`). Hidden pages watch nothing.
- `Notifier.tell` decides whether to notify. While any Parachute is in view, nothing goes to Windows or a phone, not even a ping Claude was asked for: a line in the page says it. In view means in front, or at least half uncovered beside other programs. The window is asked (`viewed` in `desktop.py`), since a web tab or another program takes the focus from the page; a browser goes by `document.hidden`. After two minutes without mouse or keys the page tells the server that nobody looks, so a window left in front does not keep the phone silent.
- The phone link is HTTP on port 8831. Once the tailnet has certificates, `secure` in `phone.py` adds HTTPS on 8832 when the Devices page is opened, and new links use that. 8831 is never changed: devices connected earlier hold that address, and `connect` in `peers.py` falls back to it.
- Push is sent with Windows' own certificate check (`truststore`): Python's knows only the roots this PC has used, and Apple's is often not among them. A push that fails is a `push to` line in `server.log`.
- Push needs HTTPS. Without it a phone still shows pop-ups in the open page, and what came or ended while it was away when it is looked at again (`late`, `ended`).
- A message sent while Claude works waits in `Manager.queue` (table `queue`) and starts a turn of its own; `now=True` writes it to the CLI at once, which reads it after the running command. The queue rests after a stop, an error or a restart. Code that must not wait passes `now=True`.
- `/clear` keeps the chat and its number. Its events move to `cleared:<id>`, the rest of its state to `sessions.cleared`, and Claude goes on under a new transcript name (`claude_id`, empty for the chat's own id). `/recover` moves all of it back. The next message deletes what was set aside; Claude Code's own transcript stays. Event numbers go on, so a page or another computer that shows the chat sees the `cleared` or `recovered` event and reads it again.
- Use `every()` from `util.js` for a repeating job in the page, not `setInterval`: it rests while hidden.
- Phones and tablets use the same page as the window. A phone shows one tab at a time, whatever the panes are.
- Skills live in one private plugin folder passed with `--plugin-dir`, so every account has them.
- Every request needs a device cookie from a single-use code, a known Host, and a matching Origin. Previews run in a sandbox with an opaque origin.
- Plan limits come from the `get_usage` control request, answered by any running chat of that account, else by a short-lived `claude` process, so no message is sent and it costs no tokens. What is kept is read again after 10 seconds while a chat of the account runs, 30 seconds once a window has ended, 2 minutes for the account of new chats and 10 minutes for the others. A running chat can go on reporting a window that has ended: then a new process is asked, and until it answers the window counts as 0% (`current`).
- Subagents: `task_started`, `task_progress` and `task_notification` give state and tokens; `parent_tool_use_id` gives the edges. Stopping uses `stop_task`. Sending goes through the chat as an ordinary message, because the CLI has no direct request for it.
- Agents message each other with `SendMessage`, by agent ID only: the CLI gives them no names, so the chat has to pass the IDs on. The map takes what a message carries from its first word (`Plan:`, `Prototype:`, `Final:`, `Review:`, `Question:`), else guesses from the roles and from whether the sender changed files.
- The card of a highlight (Branch) belongs to a tab: `cards` in `ask.js`. It lies on the page, not in the tab, so it hides on `active`.
- The prompt cache lasts an hour (5 minutes for some sign-ins, which `cache_ttl` follows). `sessions.called` is the last model call of the chat itself, `cached` the last read of its cache: that call or a side question. Agents have caches of their own and count for neither.
- A rebuild is what a call stored although it was there before (`saving.rebuild`). Expiry wins over a model switch as the cause. The CLI does not show the call that compacts; `compacted` works it out from what is left of the turn's usage.
- Summary: `Manager.reap` looks every minute for chats over 100k tokens, idle for 50 to 57 minutes, with nothing open. It asks a side question and stops the process it started. One try for each `called`. The text is in `sessions.summary`; a chat started from it (`Manager.fresh`) gets it through `seed`.
- Everything said in the system prompt goes in one `--append-system-prompt` (`projects.session_args`), as the CLI takes only the last. It must be fixed text: whatever changes rebuilds caches.
- New chats use Opus 5.5 at medium effort, chosen by the owner. Change it in Settings, Chats.
- A parallel chat is `--resume <copy> --fork-session --session-id <new>`. The transcript is copied when it is made (`DATA/forks`), so later messages in the original do not leak in, and removed once the new chat has started. It reads its history from cache. A chat opened from a highlight has no history: its passage and answers wait in `sessions.seed` for the first message.
- Claude controls the window through one MCP tool of type `sdk`, answered in `Session.request`, so there is no extra process. It is always loaded: deferred, Claude never looked for it and said it could not open things. A chat Claude started with a prompt cannot open further chats until the user writes in it.
- Web reach is off by default. The setting `reach` rules over `sessions.reach`, and a chat without it is not given the tool at all. Turning it on or off in a chat restarts its idle process at the next message. "Ask first" is asked by Parachute (`consent`), not by the CLI, so it holds in every permission mode and with every provider. No sign-in or cookie ever goes to YouTube.
- In a project with folder limits, ChatGPT runs in the empty folder with the same restrictions as a chat without a folder. The chat keeps its project. Gemini stays blocked.
- Folder limits of a project are a `PreToolUse` hook callback, which runs in every permission mode and for subagents. Shell commands cannot be confined, so they ask first. The limits stop file tools and mistakes; they are not a sandbox.
- There is deliberately no way to skip permissions, and deleting goes to the Recycle Bin.

## Measured, CLI 2.1.358 (one run each)

- With many claude.ai connectors, after three short turns: lean tools 23k tokens of context, all tools 33k, lean without `ToolSearch` 48k. **Keep `ToolSearch` in `LEAN_TOOLS`.**
- `SendMessage` in the lean list: 23 tokens, since it is loaded on demand.
- The offer of a red team or swarm (`team_run`): 361 tokens in each chat. It can be turned off under Chats in the settings.
- One question about a file of three lines, small models: a red team with three jurors took 1 to 2 minutes and 54k to 70k tokens, a swarm of two builders about 1 minute and 49k to 67k. Tokens read from a cache are left out.
- A quick ask has about 700 to 1,000 tokens of input.
- Changing model in the middle of a chat reads the whole context again.
- `result.model_usage_since_last_result` is per turn. `modelUsage` is cumulative.

- The token-saving rules: 145 tokens on Opus 5.5 and on Haiku 5.5. What they save has not been measured.
- `side_question` on a chat of 105k tokens, in a process started for it: 104,684 tokens read from the cache, 163 stored. It adds no message to the transcript. Opening a chat adds lines about mode and cost to it, whatever is asked.
- The system prompt is recorded with the first message. Resuming or forking with another `--append-system-prompt` changes nothing and still reads the cache.
- `--autocompact N` works with stream-json and `--resume`, is not remembered, and compacts at N minus 33,000. A chat already past that compacts at its next message. Without the flag the window varied between runs (400k and 1M); `get_context_usage` tells the point as `autoCompactThreshold` (967,000 on Opus, Sonnet and Haiku with 2.1.358). Settings shows it (`compact_at` in `limits.py`), asked once a run: 0.5 to 1.5 s. In the middle of a turn it answers in 0.15 s. With `--autocompact N` its `maxTokens` is N, while a result still says the whole window.
- Agents do not get `--append-system-prompt`. A `SubagentStart` hook callback in `initialize` that returns `additionalContext` does reach them. Not used.
- Start of the server from the window, until it answers: 1.5 s before Alpha 0.1, 0.8 s since. The server itself takes 0.5 s.
- With 190 chats, one of them of 4,300 events: page drawn in 0.1 s, that chat opened in 0.14 s, 60 frames a second while a reply streams,
  1 to 2 ms of work a second at rest. `/api/boot` 33 ms, the agent map 54 ms, off the event loop, so that other requests take 1 instead of 52 ms meanwhile.
- Asking for plan limits with a process of its own: 0.8 s, 1.1 s of processor time, 190 MB for that moment. A running chat answers without any of it.
- Scripts and styles for a phone: 550 KB plain, 194 KB compressed, nothing on the next visit.
- Ctrl+D to a computer used in full, 67 ms of round trip away, until its chat is drawn: 330 to 430 ms before looks were kept, 40 to 125 of them blank, and 70 to 90 ms now, none blank. The first visit after the window opens still waits for the network: about 300 ms, with the old screen in view.

Codex app-server 0.167 and Antigravity 1.6.7, one run each:

- A switch takes 1 ms. First words after it: ChatGPT 3.5 s (GPT-5.6 Luna, its program starting), back to Claude 1.1 s (Haiku, resumed).
- Account, limits and models of Gemini: about 2 s, no tokens. Only `session/new` tells the plan, so `plan` in `acp.py` opens a chat once a run and deletes it: `session/close` alone leaves 0.5 MB behind.
- Account, limits and models of ChatGPT: about 1 s in a process of its own, no tokens. With plugins and apps off, a chat starts with 12.8k instead of 16.8k tokens.

## Traps

- Windows does not refuse a connection to a closed port on this computer at once: it tries until the timeout. Try the bare port with a short
  timeout first, as `alive` in `desktop.py` does; an open one answers in under a millisecond, even while the server is busy.
- "failed to delete .git/worktrees/..." at each fetch: a removed worktree left a folder with the read-only attribute. Take that off, then
  `git worktree prune`. Until then every fetch takes about a second longer.
- YouTube often answers yt-dlp with "confirm you're not a bot": 4 of 5 spaced requests on one PC. `reach.py` says so and stops. Do not add cookies or a sign-in to get past it.
- Codex ignores `-c mcp_servers={}`: a server stays off only when it is named (`mcp_servers.x.enabled=false`). Newer models get their tools inside one called `exec`, in the `additional_tools` of the request, so an empty `tools` there does not mean it has none.
- Codex takes `dynamicTools` only when a thread starts, so a ChatGPT chat begun without web reach does not get it later.
- `agy models` lists a model once for each effort (`x-high`), a chat takes `x` and the effort apart and ignores a name it does not know. `grouped` in `acp.py` makes one of them.
- With `workspace-write`, Codex still asked for every edit on a PC without its Windows sandbox set up. `codex.py` answers for edits in the chat's folders itself under "accept edits", but not for `.git`, `.claude` and the like, and not for deletions.
- `sessions.started` means that some provider answered, not that Claude has a transcript: a chat switched before its first answer has none. `lost` and `mend` in `sessions.py` check before Claude resumes, and it is told the record instead.
- When a chat switches with its old process alive, `stopping` must be set before anything is sent, or the old provider gets the message (`configure`).
- Pages are fresh, the server is not: after a Python change the page of a running copy says it was updated (`stale`).
- A text box emptied after sending goes through `clearBox` in `util.js`: setting `value` alone leaves the iPhone keyboard's correction floating over it.
- Setting `scrollTop` does not end a flick on a phone. `jump` in `chat.js` does, and has to hold the box for a few frames.
- iPad Safari calls itself a Mac (`iPad` in `util.js`), and iOS has no `contextmenu` event (`touch.js` makes one).
- iOS 26 and later blur the top of a Home Screen app added while the page asked for a `black-translucent` status bar, whatever the page does, and keep that choice with the icon. New icons use `default`, and `#edge` keeps the blur away from them. Older ones start 28px lower. So use `var(--top)` in `app.css`, not `env(safe-area-inset-top)`.
- An open page never closes its WebSocket. `hang_up` does, or stopping would wait for it.

- Claude Code does not load CLAUDE.md in folders under the system temp folder. Test instructions elsewhere.
- Claude Code (2.1.277 or later) reads this file only while there is no CLAUDE.md here or in a folder above. Do not add one beside it.
- pywebview turns off the right-click menu. `allow_notes` turns it on and `main.js` limits it to text.
- pywebview: reading `win.width` in the closing event deadlocks. `text_select=True` is needed for highlighting.
- The window and the shortcut must share `APP_ID`, or a pinned button shows Python's icon. Rename the `.ico` if Windows keeps an old one cached.
- `turns` has a row for each model of a turn and is filled by position: put new facts about a turn in `turn_info`, so that an older version can still write to the database.
- `usage` in a result includes side questions asked since the last one. What was booked already is taken off (`booked`).
- A background agent's tool call returns at once. Only `task_notification` means it finished.
- A `result` ends the chat's turn, not its background agents. Their requests (`agent_id`) stay open until answered: the CLI waits for ever and never asks again.
- An agent woken by a message starts again under the id of that `SendMessage` call, not of its `Agent` call. Match agents by task id.
- A `SendMessage` that never arrived is not an error: its result says `"success":false`.
- The agent map is redrawn every second and at every landing. An animation in it has to be placed by time (`animation-delay`), or it starts over.
- The layout is not saved until `restore()` has run: the resize observer redraws an empty window first.
- Never find our window by title alone. A File Explorer tab on this folder has the same title.
- `render()` can run in the middle of a tab drag and makes new tab elements. The drag finds its own by `el.tab`, and `render` ends by calling `follow`. Do not keep a tab element across a redraw.
- Rebuilding tabs on pointerdown swallows the click. Use `activate()` in `layout.js`.
- Codex reports a command quoted for a Unix shell, with every backslash doubled: `shlex.split` gives it back exactly. Approval policy `never` turns every command down where Windows has no sandbox, reading too.
- `git worktree remove` follows junctions out of a copy. `drop` in `copies.py` deletes the folder itself and prunes.
- `replaceChildren` prints `false` and `undefined`. Use `put()`.
- iPhone Safari allows the microphone button and notifications only over HTTPS, which needs Tailscale certificates.
- `rich.js` is loaded by `util.js`, so it must not import a file that needs `util.js` while loading (`files.js`, `chat.js`). It fetches those at the click.
- The sanitizer drops links it takes for unknown schemes, such as `C:\notes.md` and `app.py:42`. `util.js` turns them into `#file:` first.
- Never open a network path (`\\computer\share`) that a reply names without a click: Windows would sign in to that computer. `place` in `rich.js` refuses them.
- A library added to `bootstrap.py` is missing in a copy that was only pulled. `heal` fetches it when the server starts.
- A page can outlive an update: a phone asleep, a window never reloaded. `load` in `store.js` compares `page_version` at every reconnect and reloads when nothing would be lost.
- The page's security rules forbid `eval` and `new Function`. `graph.js` has its own formula parser for that reason.
- Slide pictures come from PowerPoint in a separate process. Without it the outline is shown.

## Status

Local text chats on Windows x64 use the optional llama.cpp engine in DATA/llama and single-file GGUF models in DATA/models. See server/local_models.py for memory checks and server/local_chat.py for conversation handling. Model selection only reads headers, and asks the engine which graphics card there is. Local turns, thinking included, stay out of automatic subscription handoffs. Real generation was tried with a 9B model on the processor and on an NVIDIA card through Vulkan: thinking, changed settings, a full context and unloading when idle. AMD and Intel cards, several cards and mixture-of-experts models in a chat are untried (a 35B one ran in the engine alone, with the arguments the plan gives).

Working and exercised in a browser or the real window: chats with approvals, queued and forced messages, references, circled pictures, highlight asks and rewrites, parallel chats, agents sent, watched, stopped and messaging each other, Claude opening parts of the window, project folder limits, chats without a folder, pins, slash menus, plan limits, editing and saving, slides, projects, dictation, skills, Git diffs, terminals, themes and effects, usage, importing past chats, phone and tablet layouts in an emulated browser, looking at, copying and fully controlling a second server, question cards, notifications in the window, restart after an update, updating a clone from Settings (from a stand-in repository), a chat going from Claude to ChatGPT and back with its history (real accounts), the provider, model and account menus, held messages and going on elsewhere at a simulated limit, accounts sharing their chats (a stand-in second account), usage by plan and by hour, cache state, a red team and a swarm with Claude, ChatGPT and Gemini mixed (real models, a small task), Claude offering one, a version put in the folder and kept as a branch, a summary of an idle chat and a new chat from it, compacting from the status line, window start, single instance and close.

Not yet tried for real:

- [ ] A summary after a real 50 idle minutes (the wait was simulated, the rest was real)
- [ ] A chat with Gemini of more than one message (one answer, as a juror, was real)
- [ ] A red team or swarm on a large task, at a real usage limit, with a Gemini builder, and its monitor asking a real model (the monitor, pausing and going on are covered by tests with a stand-in)
- [ ] Web reach with ChatGPT or Gemini (with Claude it was real)
- [ ] A reply in a chat without a folder from a real model (Claude's program was real and its answers were made up; for ChatGPT only the tools it is offered were checked)
- [ ] A second ChatGPT account, and a real usage limit of any provider
- [ ] Adding a second account and moving a chat to it
- [ ] Notifications on an actual iPhone (needs HTTPS certificates), and any gesture or the keyboard fit on a real iPhone or iPad
- [ ] On a real iPhone: the correction bubble gone after sending, and a flick stopped by pressing the message at the top
- [ ] On a real iPad and iPhone: no blur at the top after adding the icon again, and the status row beside the home indicator
- [ ] Attach last photo taken with the real Shortcuts app (in WebKit on a PC, with a made-up Shortcut, it worked)
- [ ] Autocontinue after a real usage limit (covered by unit tests)
- [ ] A second real computer as a device
- [ ] Downloading in the real window (it asks where to save) and through the share sheet of a real iPhone
- [ ] Camera and screen capture on real devices
- [ ] Agents that send their own agents (covered by a unit test only)
- [ ] Creating a pull request or posting a comment from the app

Ideas, not started: tests for the interface, searching across all chats, a macOS build.
