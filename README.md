# Parachute

A desktop home for [Claude Code](https://code.claude.com/docs) on Windows, with a layout for the iPhone.
Chats, files, slides, a code editor, terminals and Git sit side by side in one window.

It drives the `claude` program you already have, so your sign-in, CLAUDE.md files and tools work as they do in the terminal.

## Install

You need Windows 10 or 11, a Claude account, [Claude Code](https://code.claude.com/docs), [Git](https://git-scm.com) and Python 3.11 or newer.
PowerPoint is needed for exact slide pictures, and the [GitHub CLI](https://cli.github.com) for pull requests.

1. Download the ZIP (on GitHub: **Code, Download ZIP**), right-click it and choose **Extract All**.
2. Double-click **Install Parachute.cmd**. It offers to install anything that is missing.
3. Parachute opens. Press **Connect your Claude** if you have not used Claude Code on this computer before.

Later, open **Parachute** from the Start Menu. To update, do the same with a newer ZIP. Your chats and settings are kept.
The installer copies the app to `%LOCALAPPDATA%\Programs\Parachute`, so the ZIP and its folder can be deleted afterwards.
In a Git clone it runs from the clone instead, and `git pull` then the installer updates it.
Or point an agent at this repository and ask it to follow [.update](.update), which lists every feature and how to update a copy.

## What it does

- **Chats.** Several at once. Keep typing while Claude works, point back at an earlier message, and approve each change from a diff.
- **Highlight to ask.** Select text anywhere and ask, explain or rewrite it. These quick asks use a small model and stay out of the main chat.
- **Files.** Code, Markdown, HTML, PDF, images, notebooks, Word, Excel and PowerPoint open beside the chat, in VS Code or in the browser.
- **Web pages.** Right-click a link to open it beside the chat. The address bar also searches Google.
- **Slides.** Click text on a slide to edit it. Formatting is kept.
- **Pictures.** Paste, take or attach one, circle the part that matters, and send it.
- **Dictation.** Speech is turned into text on your computer. The first use downloads a 480 MB model.
- **Parallel chats.** Right-click any chat, or expand a highlight, to carry on in a second chat beside it.
- **Agents.** Send several to work at once, watch them on a live map, read each report, and stop one.
- **Quick menus.** `/model`, `/effort`, `/usage`, `/agents` and more, from the keyboard or the mouse.
- **Projects.** Shared instructions, reference files and folders for a set of chats. Make a folder read only, or limit Claude to the linked ones.
- **Pins.** Keep chats and projects at the top of the sidebar.
- **Ask for it.** Tell Claude to open Git, a parallel chat, a file, a terminal or a new theme, and the window does it.
- **Git and GitHub.** Stage, commit, publish, read and open pull requests.
- **Accounts.** Each keeps its own sign-in, so switching never signs you out. Each has its own chats, tabs, theme, chat defaults and usage counts. One button in the status line switches, and work on the other account carries on.
- **Skills.** Install from a picked list or any GitHub repository. Turned-off skills cost no context.
- **Usage.** Plan limits always in the sidebar, with tokens and cost by day, model and chat.
- **Themes.** kitty theme files, live accent colours, background patterns you can adjust, and effects such as a cursor trail.

Press `Space` outside a text box to see the keys. `Alt` with the same key works while you type, such as `Alt+N` for a new chat.

`Ctrl+N` new chat, `Ctrl+T` empty tab, `Ctrl+W` close tab, `Ctrl+Shift+T` reopen it, `Ctrl+Tab` and `Ctrl+1` to `9` move between tabs, `Ctrl+P` find a file,
`Ctrl+Shift+F` search text, `Ctrl+O` open a folder, `Ctrl+B` sidebar, `` Ctrl+` `` terminal, `Ctrl+,` settings, `Ctrl+\` split.

## iPhone

Install Tailscale on the computer and the phone, then turn on **Settings, Phone, Phone link** and scan the code.
Only devices on your own Tailscale network can reach it, and each must be paired.

## Privacy

Chats, sign-ins, pictures and settings stay in `%LOCALAPPDATA%\Parachute`, outside this folder. The server listens on this computer only.

## Develop

See [CLAUDE.md](CLAUDE.md).
