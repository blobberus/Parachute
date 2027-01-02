# Parachute

A desktop home for [Claude Code](https://code.claude.com/docs) on Windows, with layouts for the iPhone and iPad.
Chats, files, slides, a code editor, terminals and Git sit side by side in one window. ChatGPT, Gemini and models that run on your own computer can answer in the same chats.

It drives the `claude` program you already have, so your sign-in, CLAUDE.md and AGENTS.md files and tools work as they do in the terminal.

## Install

You need Windows 10 or 11, a Claude account, [Claude Code](https://code.claude.com/docs), [Git](https://git-scm.com) and Python 3.11 or newer.
PowerPoint is needed for exact slide pictures, and the [GitHub CLI](https://cli.github.com) for pull requests.

1. Download the ZIP (on GitHub: **Code, Download ZIP**), right-click it and choose **Extract All**.
2. Double-click **Install Parachute.cmd**. It offers to install anything that is missing.
3. Parachute opens. Press **Connect your Claude** if you have not used Claude Code on this computer before.

Later, open **Parachute** from the Start Menu. To update, press **Settings, Updates, Check for updates**, or do the same with a newer ZIP. Your chats and settings are kept. Versions are named Alpha 0.1, 0.2 and so on, and that page shows yours.
The installer copies the app to `%LOCALAPPDATA%\Programs\Parachute`, so the ZIP and its folder can be deleted afterwards.
In a Git clone it runs from the clone instead, and `git pull` then the installer updates it.
Or point an agent at this repository and ask it to follow [.update](.update), which lists every feature and how to update a copy.

## What it does

- **Chats.** Several at once. Keep typing while Claude works, point back at an earlier message, and approve each change from a diff.
- **Highlight to ask.** Select text anywhere and ask, explain or rewrite it. These quick asks use a small model and stay out of the main chat.
- **Files.** Code, Markdown, HTML, PDF, images, notebooks, Word, Excel and PowerPoint open beside the chat, in VS Code or in the browser.
- **Web pages.** Right-click a link to open it beside the chat. The address bar also searches Google.
- **Slides.** Click text on a slide to edit it. Formatting is kept.
- **Pictures.** Paste, take or attach one, circle the part that matters, and send it. On an iPhone or iPad, **Attach last photo taken** adds your newest photo, after making a small Apple Shortcut once.
- **Dictation.** Speech is turned into text on your computer. The first use downloads a 480 MB model.
- **Claude, ChatGPT or Gemini.** Each chat has menus for who answers, the model and the effort. `Ctrl+M` goes to the next provider's default model. The conversation goes along, and nothing is read again until you send. Sign in under **Settings, Accounts**: Parachute runs each maker's own program with your plan. A project can have its own choice.
- **Local models.** Put GGUF files in the folder shown under **Settings, Local models**, and chat with them on your own computer. The engine, llama.cpp, is an optional 27 MB download there, and support for NVIDIA, AMD and Intel graphics cards another 31 MB. **Edit** beside a model opens its settings, each with a description, and keeps named setups. `Ctrl+Shift+M` switches a chat between local and subscription models. Text only, on 64-bit Windows.
- **At a usage limit.** Messages wait where you can still change them. Continue with another provider or account in one click, by typing "switch to ChatGPT and go on", or set that ahead for a chat.
- **Parallel chats.** Right-click any chat, or expand a highlight, to carry on in a second chat beside it.
- **Agents.** Send several to work at once, watch them on a live map, see plans, built work and reviews pass between them, read each report, and stop one.
- **Red team.** `/redteam` and a question: two agents argue it from opposite sides, each with its own way to prove its point, and a jury of fresh agents rules on every claim. It all happens in the chat where you ask: read and change the plan, start it, follow each agent, pause or stop it, and read the verdict with its evidence. A map shows both sides, their claims, the jury and the ruling on each.
- **Swarm.** `/swarm` and a task: several agents each build it in a private copy, Parachute runs your checks, others review and compare, and you put the best version in your folder or keep it as a branch. You see and change the plan before either one starts. Claude may offer one when a task calls for it, and asks first.
- **Quick menus.** `/model`, `/effort`, `/usage`, `/agents` and more, from the keyboard or the mouse. `/commands` lists them all.
- **Chats without a folder.** An ordinary chat with the web and what you attach. It cannot see, change or run anything on the computer. Gemini is not offered there.
- **Projects.** Shared instructions, reference files and folders for a set of chats. Make a folder read only, or limit Claude to the linked ones.
- **Pins.** Keep chats and projects at the top of the sidebar.
- **Clear and recover.** `/clear` empties a chat. Until your next message, `/recover` brings it all back.
- **Ask for it.** Tell Claude to open Git, a parallel chat, a file, a terminal or a new theme, and the window does it.
- **Git and GitHub.** Stage, commit, publish, read and open pull requests.
- **Accounts.** Each keeps its own sign-in and limits, so switching never signs you out. All of them share your chats, tabs, look and settings. `Ctrl+S` in a chat, or the button in the status line, changes whose plan answers there, and new chats start on it.
- **Devices.** Use it from your phone or iPad, and see the chats on your other computers, copy them here, or work there in full if that computer allows it. Files Claude made in a chat can be downloaded to the device you hold, up to 500 MB each.
- **Notifications.** When Claude has a question, finishes, or you asked to be pinged. Choose which in Settings.
- **Queue.** Write on while Claude works: messages wait for the turn to end. `Ctrl+Enter` sends one at once.
- **Fewer tokens.** Each chat shows whether its cache is still warm. A big idle chat gets a summary before the cache expires, so you can start from that instead of paying for the whole chat again. `/COMPACT` sits beside the context dial.
- **Autocontinue.** One button under the message box carries on by itself once a usage limit resets.
- **Skills.** Install from a picked list or any GitHub repository. Turned-off skills cost no context.
- **Web reach.** Off unless you turn it on in Settings: chats can then read the captions of YouTube videos, without a sign-in. Each chat can be set to off, ask first or auto-approve. YouTube sometimes refuses.
- **Usage.** Plan limits always in the sidebar. The usage page shows tokens and cost by hour or day, model and chat, for all plans or those you pick, and what rebuilt the cache. Point at a bar or click it for its cost and tokens.
- **Themes.** kitty theme files, live accent colours, background patterns you can adjust, and effects such as a cursor trail.

Press `Space` outside a text box to see the keys. `Alt` with the same key works while you type, such as `Alt+N` for a new chat.

`Ctrl+H` shows them all. `Ctrl+K` search everything, `Ctrl+N` new chat, `Ctrl+Shift+N` new chat in another folder, `Ctrl+T` empty tab, `Ctrl+W` close tab, `Ctrl+Shift+W` close the whole pane, `Ctrl+Shift+T` reopen it, `Ctrl+Tab` and `Ctrl+1` to `9` move between tabs, `Ctrl+P` find a file,
`Ctrl+F` find in the chat, `Ctrl+Shift+F` search text in files, `Ctrl+O` open a folder, `Ctrl+B` sidebar, `Ctrl+D` next device, `Ctrl+M` next provider, `Ctrl+Shift+M` local or subscription model, `Ctrl+S` next account of that provider (in the file editor it saves, on a picture or document it downloads), `` Ctrl+` `` terminal, `Ctrl+,` settings, `Ctrl+\` split.

With text highlighted, `Ctrl+B` branches off a question about it, `Ctrl+Shift+B` opens that branch as a chat beside this one, and `Ctrl+E` explains it.

## iPhone, iPad and other computers

Install Tailscale on the computer and the phone or iPad. Open **Settings, Devices** in Parachute, turn on the switch, press **Connect a phone or iPad**
and scan the code. In Safari, choose Share, then Add to Home Screen. Only devices on your own Tailscale network can reach it, and each must be paired.

Swipe right for chats and files. On a phone, swipe the title to move between open windows, or tap the number to list them.
Notifications and the microphone button need HTTPS: turn on HTTPS Certificates in the Tailscale admin console under DNS, turn the switch
in Devices off and on, and pair again at the new address.

A second computer with Parachute gives you a link under **Settings, Devices, Let a computer look at this one**. Paste it here under **Connect a computer** to read its chats.
To work on it from here too, choose **Full control** under **What other computers may do here**, on that computer.

## Privacy

Chats, sign-ins, pictures and settings stay in `%LOCALAPPDATA%\Parachute`, outside this folder. The server listens on this computer only. Devices you pair reach it through Tailscale, once you turn that on.
What you write goes to the provider that answers in that chat. A local model answers on your computer, and its turns are left out when a chat is handed on to a provider automatically.

## Develop

[AGENTS.md](AGENTS.md) has the rules, a map of the code, how things work and how to run the tests. [.update](.update) lists every feature, newest first.
