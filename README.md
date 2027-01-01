# Mona

> [!WARNING]
> **The current release supports Linux only** — Mona on a Linux server (Docker or not) or a Linux PC, used from
> the Linux desktop app, a browser, or an **iPhone or iPad** (Safari, or the web app added to the Home Screen).
> **Windows and macOS are not supported by the current release** and are not tested: the installers may still
> run there, but expect problems. Support for them will come back in a later release.

<img src="docs/mona-wordmark.svg" alt="Mona" height="56">

Mona is your own AI assistant: one app for your AI agents and the work you do with them — chats and projects,
code, LaTeX, presentations, a daily newspaper of the papers that matter to you, lessons with a tutor, calendar, to-do list, notes and
e-mail. It runs on your computer or on your own server, and you use it from the PC, a browser or the phone.
Nothing leaves on your behalf without your click.

Linux (server and desktop) · iPhone and iPad, Android as an installable web app · MIT licence. Windows and macOS: not
supported by the current release (see above).

## Install

One command; at its first start Mona asks how you want to work.

```bash
# PC (Linux, macOS): the app, with its icon in the applications menu
curl -fsSL https://github.com/maxlpld/Mona/releases/latest/download/install-desktop.sh | bash

# Server (Linux with systemd; add "-s -- --docker" after bash for Docker)
curl -fsSL https://github.com/maxlpld/Mona/releases/latest/download/install.sh | sudo bash
```

* **Phone**: open your server's address in the browser, then *Add to Home Screen*.
* **Updates**: Settings › Updates, one button, from any device.
* Windows, pipx, uninstall, rollback, data folders: [docs/INSTALL.md](docs/INSTALL.md).

## Three ways to run it

![The three modes side by side](docs/img/modes.svg)

| Mode | What you get |
|---|---|
| **Cloud only** | Chat with a cloud API or a local model. The simplest setup; no agents or file tools. |
| **This computer** | Everything, on your PC: agents, approvals, skills, all the pages. |
| **My server** | The same, with the engine on a home server or a VPS. It keeps working when your PC is off, and your PC and phone are its devices. Nothing is open to the internet: devices reach it through Tailscale, a private network. Guide: [docs/SERVER_MODE.md](docs/SERVER_MODE.md) (also in the app). **No connection?** Your laptop and phone keep working with what they opened; changes sync by themselves when the server is back. |

![How the server setup fits together](docs/img/server-overview.svg)

## The pages

| Page | What it is for |
|---|---|
| **Chats** | Talk to your agents. Projects with a folder and instructions, several chats running at once, a message sent while Mona works joins the running task, files in and out (PDF, spreadsheets, documents, pictures), voice input, `/` commands. A brainstorming mode plans without executing anything. |
| **Calendar** | Day, week, month and schedule; several calendars, repeats, reminders, .ics, sync with Google, Microsoft and iCloud. |
| **To-do** | Lists, tags, priorities, deadlines, subtasks; quick add in plain language; dated tasks show in the calendar. |
| **Notes** | Your notes, and files Mona can read and write with you. |
| **Email** | IMAP / SMTP or OAuth. Mona reads and drafts; **every message waits in the outbox for your Send click**. |
| **Purrview** | A short daily newspaper of newly *published* papers on your subject. Mona reads each paper in full, figures included, and explains it faithfully. See below. |
| **Purrsuit** | Learn a subject properly. Mona finds what you already know, draws the lesson map to your goal, then teaches one step at a time — you predict, she explains, you check — with quizzes, curves whose parameters you move with sliders, and animations (Manim) rendered by the engine. What you establish is kept and later lessons build on it. **Learn this** in any chat opens a lesson on what you were working on. |
| **Code** | The other side of the **Chat · Code** switch at the top left: your folders as cards, a light editor (files, tabs, Run in the folder's `.venv`, packages, a terminal) and Mona working in the folder, each change shown in green and red for you to accept or reject. |
| **LaTeX** | Projects with a live PDF beside the source, completion, logs, packages found by name and installed for you, templates, sync with an online LaTeX service through Git. Where the computer has no LaTeX, one click installs Mona's own engine (no administrator). |
| **PDF** | Merge, split, extract, reorder, rotate, compress, protect or unlock PDFs, pictures to PDF, pages to pictures — no note needed. |
| **Presentations** | Slides with LaTeX formulas, pictures, videos and shapes, themes, speaker notes, a full-screen slide show; export to PDF, .pptx and PNG. Mona builds slides with you. |
| **Posters** | One project per conference: the **abstract** to submit, written on a page like a text document (styles, figures the text flows around, formulas, a page limit) and exported as PDF, .docx, .odt, LaTeX and more — and its **poster**, made from the abstract with one button. Templates for both, imported from the file a conference hands out. |
| **Workshop** | 3D models you make by talking, with sliders that change them live, or drawn feature by feature (CAD); your Bambu Lab printers on one page (status, camera, filaments, pause, stop); slicing and printing. Set-up: [docs/WORKSHOP.md](docs/WORKSHOP.md). |
| **Boards** | A sheet without edges for handwriting, sketches and formulas; Mona turns them into notes, to-dos or 3D models. |
| **Picture editor** | Opens wherever a picture is used — a figure of a LaTeX project (in the file list, the PDF or the `\includegraphics`), a picture of a slide, a poster or an abstract, a photo in a chat — and writes every change back into that file. Layers, selections, brushes, retouching, adjustments and filters as in a paint program; shapes, text, formulas and nodes as in a vector drawing program. Sketch roughly what you want and ask Mona: she does it properly, and every change of hers can be undone. In a chat, draw on a photo to show what you mean. |

Beside every chat you can open a model, a small live app Mona wrote, a board, a terminal or your printers.

Every page where you make something (Code, LaTeX, PDF, Notes, Presentations, Posters) opens on the same kind of
start screen: the ways to start, then your projects as cards with a preview. New projects go to your default folder
(Settings › General › Files) unless you choose another place. Everything works with the keyboard (F1 lists the
shortcuts).

## The agents

Mona works with the AI you already have:

* **Agents** that use tools and work on your files: Claude Code and Codex.
* **Models** for chat: OpenAI, Anthropic, Gemini, OpenRouter, Mistral and DeepSeek keys, any OpenAI-compatible
  endpoint, and local models (Ollama, LM Studio, llama.cpp). Details: [docs/PROVIDERS.md](docs/PROVIDERS.md).

What Mona adds on top:

| | |
|---|---|
| **You choose** | The message box shows the model, its version (Opus, Sonnet, Haiku …) and its effort (low … max). Mona never picks one for you. |
| **Specialist agents** | Searcher, Reader, Writer, Synthesist, Reviewer, Planner, Coder — and yours (write one, or import a file or a GitHub link). Pick them next to the model, or write `@reviewer` in a message; with none picked the model decides which help, several at once if useful. |
| **One working method** | Every agent and model gets the same rules: understand first, look before changing, plan, change only what was asked, check the work, answer with the result first, never invent a fact. |
| **Approvals** | Agents work freely in the folders you allow; anything else shows an Allow / Always allow / Deny card, answerable from any device. Whatever would leave on your behalf (e-mail, push, upload) always asks. |
| **Worktrees** | A chat that changes a git repository works in its own branch; *Review changes* shows the diff and the test result before you merge. |
| **Skills** | One library in the open Agent Skills format for every agent; each skill is shown and approved before it is installed. |
| **Research sources** | Your Zotero library and Consensus: the agents search them first and cite exactly. [docs/RESEARCH.md](docs/RESEARCH.md) |
| **Usage** | One ring per account, with the share of the limit and the reset time as the provider reports them — never guessed. |
| **Privacy** | Personal details (addresses, numbers, host names, your private words) are replaced before a message reaches a cloud model through an API key or a search, and turned back in the answer; the agents run with their own statistics off; every request that leaves is logged. [docs/PRIVACY.md](docs/PRIVACY.md) |
| **Offline** | A local model (llama.cpp and Qwen3.5, fitted to your computer in one click) that uses Mona's tools itself — files, Python, the picture editor, the board. [docs/LOCAL_AI.md](docs/LOCAL_AI.md) |

## Purrview: papers read, not skimmed

Every morning, a few papers chosen for what you work on:

1. **Published work only.** Preprints are left out; a paper counts once a journal has published it. By default only
   established journals pass (by their citation record, or because you listed them); retracted papers never do.
2. **Read in full.** Mona gets a legal full text (open access first, your library if you set it up) and sends the
   whole paper and pictures of its figures to the writing model. A paper that cannot be read in full gives way to
   the next best one that can.
3. **Explained, not reworded.** Each article gives the finding, the paper explained step by step, its figures and
   what to look at, the main results with where they are in the paper — and, with Consensus, how it stands next
   to the published literature.
4. **Checked twice.** A second call reads the paper again and corrects the article; then every number is compared
   with the source on your computer, and what is not in the paper is removed.

Settings › Purrview shows at a glance whether everything is ready (who writes, where full texts come from).
Optional: printing every morning, a feed for a Magic Mirror. Guide: [docs/NEWSPAPER.md](docs/NEWSPAPER.md).

## Works with SPM Studio

[SPM Studio](https://github.com/maxlpld/SPM-Studio) (scanning-probe microscopy) and Mona are two separate
programs; each works alone. With both, SPM Studio's scripts and results appear on Mona's Code page by category,
stay in step with your server (patch a script from the phone, find it in SPM Studio), and Mona can act in the open
SPM Studio. Any application can link the same way: [docs/INTEGRATION_CONTRACT.md](docs/INTEGRATION_CONTRACT.md).

## The look

Quiet, black and white, with Mona the cat; a night theme and more in Settings › Personalisation. Usage shows as
the fish (Claude), the kibble bowl (ChatGPT) and the yarn (other accounts), each emptying as its limit is used.

## Documentation

| | |
|---|---|
| Install, update, uninstall | [docs/INSTALL.md](docs/INSTALL.md) |
| Server mode, pairing devices | [docs/SERVER_MODE.md](docs/SERVER_MODE.md) |
| Every feature and where it is | [docs/FEATURES.md](docs/FEATURES.md) |
| Purrview | [docs/NEWSPAPER.md](docs/NEWSPAPER.md) |
| Code page and LaTeX | [docs/CODE.md](docs/CODE.md) |
| Chat commands | [docs/COMMANDS.md](docs/COMMANDS.md) |
| Zotero and Consensus | [docs/RESEARCH.md](docs/RESEARCH.md) |
| E-mail and calendar accounts | [docs/EMAIL_CALENDAR_OAUTH.md](docs/EMAIL_CALENDAR_OAUTH.md) |
| Models and providers | [docs/PROVIDERS.md](docs/PROVIDERS.md) |
| Privacy, offline AI | [docs/PRIVACY.md](docs/PRIVACY.md) · [docs/LOCAL_AI.md](docs/LOCAL_AI.md) · [0.33 report](docs/REPORT_0.33.md) |
| Architecture, API | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/API.md](docs/API.md) |
| Linking another application | [docs/INTEGRATION_CONTRACT.md](docs/INTEGRATION_CONTRACT.md) |
| Security, contributing | [SECURITY.md](SECURITY.md) · [CONTRIBUTING.md](CONTRIBUTING.md) |

## Development

```bash
python -m pip install -e ".[test,server]" numpy && python -m playwright install chromium
python tools/build_web.py           # icons, dist/ for the wheel, offline and emoji checks
QT_QPA_PLATFORM=offscreen python -m pytest -q
python tools/privacy_scan.py        # no personal data in the repository
python tools/build_dist.py          # wheel, pin file, install scripts, docker-compose.yml, SHA256SUMS.txt
```

A release needs only a merge: when `main` gets a new version (`src/agent_hub/__init__.py` and a `CHANGELOG.md`
section), the Release workflow tests it, tags it and publishes. The command and the Python package are still
called `agent-hub` / `agent_hub`, from the project's first name.

MIT licence.
