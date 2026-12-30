# Parachute

A desktop home for [Claude Code](https://code.claude.com/docs) on Windows, with a layout for the iPhone.
Chats, files, slides, a code editor, terminals and Git sit side by side in one window.

It drives the `claude` program you already have, so your sign-in, CLAUDE.md files and tools work as they do in the terminal.

## Install

You need Windows, [Claude Code](https://code.claude.com/docs), [Git](https://git-scm.com) and Python 3.11 or newer.
PowerPoint is needed for exact slide pictures, and the [GitHub CLI](https://cli.github.com) for pull requests.

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
```

Then open **Parachute** from the Start Menu. Run the same command again to update.

## What it does

- **Chats.** Several at once. Keep typing while Claude works, point back at an earlier message, and approve each change from a diff.
- **Highlight to ask.** Select text anywhere and ask, explain or rewrite it. These quick asks use a small model and stay out of the main chat.
- **Files.** Code, Markdown, HTML, PDF, images, notebooks, Word, Excel and PowerPoint open beside the chat, in VS Code or in the browser.
- **Slides.** Click text on a slide to edit it. Formatting is kept.
- **Pictures.** Paste, take or attach one, circle the part that matters, and send it.
- **Dictation.** Speech is turned into text on your computer. The first use downloads a 480 MB model.
- **Agents.** Send several to work at once, watch them on a live map, read each report, and stop one.
- **Quick menus.** `/model`, `/effort`, `/usage`, `/agents` and more, from the keyboard or the mouse.
- **Projects.** Shared instructions, reference files and linked folders for a set of chats.
- **Git and GitHub.** Stage, commit, publish, read and open pull requests.
- **Accounts.** Each keeps its own sign-in, so switching never signs you out.
- **Skills.** Install from a picked list or any GitHub repository. Turned-off skills cost no context.
- **Usage.** Plan limits always in the sidebar, with tokens and cost by day, model and chat.
- **Themes.** kitty theme files, live accent colours, and effects such as a cursor trail and scanlines.

Press `Space` outside a text box to see the keys. `Alt` with the same key works while you type, such as `Alt+N` for a new chat.

## iPhone

Install Tailscale on the computer and the phone, then turn on **Settings, Phone, Phone link** and scan the code.
Only devices on your own Tailscale network can reach it, and each must be paired.

## Privacy

Chats, sign-ins, pictures and settings stay in `%LOCALAPPDATA%\Parachute`, outside this folder. The server listens on this computer only.

## Develop

See [CLAUDE.md](CLAUDE.md).
