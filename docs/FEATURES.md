# Mona — feature checklist

Every feature Mona has, wherever it lived before 0.4 (this repository, the public SPM Studio, the private
SPM Studio extension, `docs/AGENT_HUB_INVENTORY.md` of the extension). Each must keep working.

Columns: **Engine** — available through the engine / API (`/api/v1`), so in every window, on every device and on a server.
**Web** — in the web interface (app window, SPM Studio panel, browser, iPhone). **Native** — in the native Qt
interface (kept; "Native interface" in Settings › General). ✓ works · ◐ partly (see note) · — not there · n/a.

The web interface becomes the default only when every row is ✓ in the Web column. Until then the native
interface stays the default and the web interface is chosen in Settings › General › Interface.

## Chats and projects

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Chats and projects, built-in projects, project instructions and folder | ✓ | ✓ | ✓ | |
| Sorting suggestions ("move this chat to …"), automatic or asked | ✓ | ✓ | ✓ | |
| Pin, archive, rename, delete, move to project | ✓ | ✓ | ✓ | |
| Search chats | ✓ | ✓ | ✓ | |
| Several chats running at once, live status per chat | ✓ | ✓ | ✓ | |
| Layouts: single, side by side, grid | n/a | ◐ | ✓ | web: one chat at a time, live status of all in the sidebar |
| Regenerate, edit the last message, copy, copy conversation, export Markdown | ✓ | ✓ | ✓ | |
| Attach text files (several, drag and drop, paste) | ✓ | ✓ | ✓ | |
| Attach files of any type (PDF with form fields, ODS/XLSX/CSV, ODT/DOCX, slides, e-mails, archives, images) | ✓ | ✓ | ✓ | 0.8; unknown formats are described, never refused |
| A card per attached file: type, size, pages / fields / sheets, upload progress, read or not and why | n/a | ✓ | ◐ | 0.8; native: a "ready" line |
| Paste or write a file path → attached; the assistant finds files by name (files.find) | ✓ | ✓ | ◐ | 0.8; native: files.find only |
| Project files: instructions.md, playbooks, templates (new version replaces, old archived) | ✓ | ✓ | ◐ | 0.8; native: used by the assistant, edited in the web interface |
| Private values: your details (every project) and project values, asked once, never shared | ✓ | ✓ | ◐ | 0.8 |
| Share a project as .zip without private values; import asks for the missing values | ✓ | ✓ | — | 0.8 |
| Fill PDF forms, ODS/XLSX cells and ODT/DOCX placeholders (item rows repeat); copies in outputs/ | ✓ | ✓ | ✓ | 0.8 |
| Wait for an e-mail answer (mail.watch): attachments saved, the chat continues | ✓ | ✓ | — | 0.8; needs the engine (web interface) |
| Attach the active scan's metadata (host context) | ✓ | ✓ | ✓ | through the bridge in SPM Studio |
| The files an agent makes in a turn: cards under its reply, previewed in the chat (Markdown, code, CSV, pictures, PDF, HTML, audio, video, Word / Excel / PowerPoint text), opened beside the chat | ✓ | ✓ | — | 0.13 |
| Code page: folder tree, tabs, editor (auto-indent, brackets, comments, find / replace, soft wrap), Run in the folder's .venv, packages, output and terminal, Mona's changes reviewed per hunk | ✓ | ✓ | — | 0.13; engine computer, or paired devices when allowed |
| Runs survive closed windows; restart → "interrupted" + Resume | ✓ | ✓ | — | new in 0.4 (engine) |
| Same live state for several devices and windows (sequence-numbered events, resume after reconnect) | ✓ | ✓ | n/a | new in 0.4 |

## Agents and models

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Pi | — | — | — | removed in 0.24 (also from the installers) |
| Claude Code (stream-json, MCP approval tool, sessions) | ✓ | ✓ | ✓ | |
| Codex (sandbox without network, sessions) | ✓ | ✓ | ✓ | |
| Direct chat: cloud APIs and local models (Ollama, LM Studio, llama.cpp), several accounts | ✓ | ✓ | ✓ | |
| Automatic model choice (Auto, routing profiles) | — | — | — | removed in 0.24: the user picks the model |
| Account capacity, queue, busy card (ask, switch, wait) | ✓ | ✓ | ✓ | |
| Model per chat, default model | ✓ | ✓ | ✓ | |
| Version (Opus, Sonnet, Haiku, or typed) and effort (low … max) per chat, in the message box | ✓ | ✓ | — | 0.24; `--model` / `CLAUDE_CODE_EFFORT_LEVEL` for Claude Code, `-m` / `model_reasoning_effort` for Codex, `reasoning_effort` / `output_config.effort` for API keys |
| Specialist agents (Searcher, Reader, Writer, Synthesist, Reviewer, Planner, Coder, yours) picked in the message box or with `@name`; none = the model decides | ✓ | ✓ | — | 0.24 |
| Agents page: how agents work, new agent, import (.md, .txt, .json, .zip, GitHub link, pasted text), change, reset, share | ✓ | ✓ | — | 0.24 |
| Per reply: model, provider colour, tokens (reported / estimated), cost, duration | ✓ | ✓ | ✓ | |
| Which agent and model answered, shown on every reply | ✓ | ✓ | ✓ | 0.5 (Codex: from its config) |
| `@claude` / `@codex` / `@local` and "ask Claude …" hand one message to that agent or model (autocomplete); never re-routed | ✓ | ✓ | ✓ | 0.5 |
| Setup self-knowledge for every agent and model (accounts, active agent or model, routing, permissions, skills; no secrets) | ✓ | ✓ | ✓ | 0.5 |
| Final message replaces the streamed one (never shown twice); external text without emoji | ✓ | ✓ | ✓ | 0.5 |
| Model picker: pill with icon + short name, grouped list (Agents / Cloud / Local) with descriptions | n/a | ✓ | ✓ | 0.5 |
| Local monitoring strip (CPU / GPU, tokens per second) | ✓ | — | ✓ | engine publishes `local.stats`; web shows no strip yet |
| GitHub through `gh` (own account; fork + PR elsewhere) | ✓ | ◐ | ✓ | web: used by agents and "Open PR"; the status page is native |
| Host integrations (Consensus, Zotero) status | n/a | — | ✓ | SPM Studio's own settings page |

## Settings, updates and shared engine (0.5)

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Settings pages: General, AI accounts, Agents, Models & usage, Permissions, Mode & server, Skills, Calendar · To-do · Email, Voice, Updates, About (+ host page) | ✓ | ✓ | ✓ | one structure (`settings_layout`) |
| Settings search by label and help text | ✓ | ✓ | ✓ | |
| Updates page: check, changelog, SHA-256 verified download, install, restart; check at start | ✓ | ✓ | ✓ | inside a host: the host's update action |
| Calendar / To-do / Email in the sidebar with badges | ✓ | ✓ | ✓ | `/api/v1/badges` |
| One shared data folder and engine with the host app (connect, newer engine serves both, handover) | ✓ | ✓ | ✓ | |

## Approvals and security

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Access modes, extra folders, full access, "Always allow" rules | ✓ | ✓ | ✓ | |
| Outbound actions (e-mail, push, upload, post) always ask, also with full access, never "always" | ✓ | ✓ | ✓ | enforced in the engine |
| Brainstorming hard-deny layer | ✓ | ✓ | ✓ | |
| Approve or deny from any paired device (phone included) | ✓ | ✓ | n/a | new in 0.4 |
| E-mail leaves only by the user's Send click on the exact message (digest-bound one-time ticket) | ✓ | ✓ | ✓ | |
| Device pairing (code + QR), hashed tokens, device list, revoke | ✓ | ✓ | n/a | new in 0.4 |
| 127.0.0.1 only; Tailscale Serve for remote access; Host / Origin checks; pairing rate limit | ✓ | n/a | n/a | new in 0.4 |
| Secrets in the keyring; encrypted owner-only file on a server without keyring | ✓ | n/a | ✓ | vault new in 0.4 |

## Brainstorming

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Brainstorming mode (economical routing, no execution) | ✓ | ✓ | ✓ | |
| Budget card, running specification | ✓ | ✓ | ✓ | |
| Generate final prompt, Start execution (linked chats) | ✓ | ✓ | ✓ | |

## Voice

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Push-to-talk (F11 hold / click), offline Vosk en / fr / de | ✓ | ✓ | ✓ | web: the browser microphone records, the engine transcribes |
| Microphone choice | n/a | ✓ | ✓ | web: the browser's microphone setting |
| Cloud transcription | removed | removed | removed | 0.33.2, asked for: recordings never leave |
| Download the offline model | — | — | ✓ | native settings |

## Usage

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Usage rings per cloud account, provider colour, only provider-reported limits ("not reported yet" with the reason otherwise) | ✓ | ✓ | ✓ | 0.5 |
| Refresh in the ring popover ("updated 3 min ago"); automatic refresh of values older than 3 hours (setting) | ✓ | ✓ | ✓ | 0.5 |
| Usage details: 5-hour and weekly windows, reset times, tokens / cost observed | ✓ | ✓ | ✓ | |

## Calendar

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Day, week, month, schedule views | ✓ | ✓ | ✓ | |
| Mini month | n/a | — | ✓ | |
| Several calendars with colours, show / hide, new calendar | ✓ | ✓ | ✓ | |
| Create by click | ✓ | ✓ | ✓ | |
| Create by drag, resize by drag | ✓ | — | ✓ | web: move by drag (day / week) |
| Recurring events: presets; custom RRULE; this / following / all | ✓ | ◐ | ✓ | web: presets when creating; edit scopes ✓ |
| Time zones | ✓ | ◐ | ✓ | web shows local time |
| Several notifications per event | ✓ | ✓ | ✓ | |
| Keys d w m a t j k c | n/a | ✓ | ✓ | `/` search: native |
| .ics import / export, iCal / webcal subscriptions | ✓ | ✓ | ✓ | |
| Two-way sync Google / Microsoft 365 / iCloud-CalDAV | ✓ | ◐ | ✓ | the engine syncs; setting up an account is native |
| Reminders as notifications (desktop and web push, iPhone) | ✓ | ✓ | ✓ | push new in 0.4 |
| "Missed / upcoming" summary at start | ✓ | — | ✓ | engine computes it (`/api/v1/reminders/summary`) |

## To-do

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Lists with colour and icon, new list | ✓ | ✓ | ✓ | |
| Tags, priority, deadline (date or time), subtasks, notes | ✓ | ✓ | ✓ | |
| Start date, repeat (edit), links to files / chats / mails / events | ✓ | ◐ | ✓ | web: repeat through quick add ("every monday"), shown on tasks |
| Today, Upcoming, Overdue, Completed, all open | ✓ | ✓ | ✓ | |
| Search; filter by tag; sort; drag-and-drop order | ✓ | ◐ | ✓ | web: search (also `#tag`); sort and drag order native |
| Natural-language quick add | ✓ | ✓ | ✓ | |
| Tasks with a deadline in the calendar, linked both ways | ✓ | ✓ | ✓ | |
| Deadlines as notifications (iPhone included) | ✓ | ✓ | ✓ | |
| 0.23: a photo of a handwritten list becomes tasks (list from its heading, ticks, dates, priorities, subtasks), checked before they are added | ✓ | ✓ | web view | the photo is deleted once read |

## Notes (0.11, files 0.15)

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Markdown and plain-text notes, projects, tags, pins, tabs, drafts kept offline, conflicts | ✓ | ✓ | web view | |
| Import any file (button or drop): Markdown and text become notes, PDFs, pictures and the rest file notes | ✓ | ✓ | web view | kept on the engine, the same on every device |
| PDF reader: pages, selectable text, zoom, find, password-protected PDFs | | ✓ | web view | PDF.js 6 (vendored, served by the engine) |
| Highlights in six colours with comments, list of highlights, written into a copy of the PDF | ✓ | ✓ | web view | stored in PDF coordinates, merged on the engine |
| Reading position kept (page, zoom) for the next device | ✓ | ✓ | web view | |
| Ask Mona: Explain, Summarise, Translate, Ask on a selection; summarise the whole file | ✓ | ✓ | web view | one chat per note, shown next to the file |
| PDF tools: compress, rotate, delete, keep or reorder, reverse, extract, split, merge, protect, unlock, title and author, pages to pictures, text as a note | ✓ | ✓ | web view | Undo (five versions); pypdf and Pillow, PyMuPDF when installed |
| Picture tools: rotate, flip, resize, crop, black and white, compress, convert, pictures to PDF | ✓ | ✓ | web view | |
| A PDF of a Markdown or text note | ✓ | ✓ | web view | WeasyPrint or Chromium when there, otherwise Mona's own writer |
| Agents use the notes and files (`mona-notes` MCP server, `python -m agent_hub.notes_tools`) | ✓ | | | Claude Code, Codex |
| Formulas: LaTeX (`$…$`), `\ce{…}` and CO2-style formulas with subscripts, in chats, notes and Purrview | ✓ | ✓ | web view | print PDF too |
| 0.23: pictures in a note: take a photo or add pictures; made small and upright, shown in Preview | ✓ | ✓ | web view | `![caption](picture:name)` |
| 0.23: a photo of handwritten notes becomes Markdown (headings, lists, formulas), as a new note or into the open one; drawings on the page become clean SVG pictures in their place | ✓ | ✓ | web view | the photo is deleted once read |
| 0.23: a photo of a sketch is redrawn as a clean vector drawing, by the model, or without AI on the computer where Mona runs (paper, squares and shadows left out, strokes smoothed) | ✓ | ✓ | web view | |

## E-mail

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Accounts: IMAP / SMTP presets, app passwords, OAuth (Gmail, Microsoft 365) | ✓ | ◐ | ✓ | set up in the native settings; then usable from every device |
| Read, search, summarise, draft with the assistant | ✓ | ✓ | ✓ | |
| Outbox card: full message, Edit, Send (click), Discard | ✓ | ✓ | ✓ | |
| Administrative e-mails → to-do + form card (fill the PDF, draft the reply) | ✓ | ◐ | ✓ | web: the to-do and a card; the form is native |

## Purrview (0.9)

A personalised newspaper of new scientific papers, prepared by the engine every day — [NEWSPAPER.md](NEWSPAPER.md).

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Daily edition at a set time (server's local time), chosen days, catch-up once after downtime, never twice a day | ✓ | ✓ | ✓ | native: when no engine runs, the window keeps the schedule |
| Prepare an edition now (within the budget), progress of each stage | ✓ | ✓ | ✓ | native: the stage in the window's status line |
| Sources: arXiv categories, OpenAlex and Crossref (journals, keywords), journal RSS feeds, Semantic Scholar; preprint and journal version merged | ✓ | ✓ | ✓ | |
| Ranking on this computer: local embeddings or TF-IDF, learned weights, quality signals, already shown, muted topics, MMR | ✓ | n/a | n/a | |
| Local shortlist (a local model scores the top 20 with a reason) | ✓ | n/a | n/a | skipped without a local model |
| Slots: New, Background (an older paper today's papers cite), Exploration (close in method; commentary marked) | ✓ | ✓ | ✓ | |
| Legal full text: open access first (arXiv, Unpaywall, OpenAlex); library proxy for chosen papers only, capped per day | ✓ | ✓ | ◐ | sign-in window in the app window (web interface); native: proxy and password settings, no sign-in button |
| Writing: one strict-JSON request per paper with long and short versions, cached by DOI, batch API and prompt caching | ✓ | n/a | n/a | |
| Daily token budget, cost cap, fallback order, subscription usage guard; tokens in the usage figures as "Purrview" | ✓ | ✓ | ✓ | |
| Faithfulness checks: numbers, source references, read next, retractions, figure licences | ✓ | ✓ | ✓ | removed or flagged statements listed under each article (web) |
| Edition view: masthead, front page, articles, sources, tokens and cost | ✓ | ✓ | ✓ | |
| Per article: Open PDF, Discuss in chat, Get full text / use my PDF, two ratings, quick tags, comment, star | ✓ | ✓ | ◐ | native: no PDF upload (use the web page) |
| Writing notes condensed from comments (weekly), view / edit / regenerate | ✓ | ✓ | ◐ | native: view and edit |
| Profile suggestions from chats of chosen projects, as cards (off by default) | ✓ | ✓ | — | |
| Print PDF with page-limit fitting (A4 / Letter, ≥ 10 pt), WeasyPrint or headless Chromium | ✓ | ✓ | ✓ | |
| Printing on the engine (CUPS `lp`, Windows) or on a paired desktop; test page | ✓ | ✓ | ✓ | |
| Magic Mirror RSS feed with its own token | ✓ | ✓ | — | settings on the web page |
| Retention (old editions and their PDFs deleted, starred articles kept) | ✓ | ✓ | ✓ | |
| Sidebar entry with a dot while an edition is unread | n/a | ✓ | ✓ | |
| Settings › Purrview, every option in the settings search | ✓ | ✓ | ✓ | secrets write-only |

## Posters (0.21)

| Feature | Engine | Web | Note |
|---|---|---|---|
| Conference projects: one folder with the abstract, the poster and their figures; conference, deadline, status, notes | ✓ | ✓ | `<documents>/Posters/<Project>/` |
| All projects at a glance (what each holds, deadline, status), search and sort; rename, duplicate, download, delete to `.trash` | ✓ | ✓ | |
| Abstract editor, a page like a text document: paragraph styles (title, authors, affiliation, heading, text, caption, references), fonts and sizes, bold, italic, underline, strike, sub- and superscript, colours, highlight, alignment, line and paragraph spacing, lists, indents | ✓ | ✓ | saved by itself |
| Figures the text flows around (left, right, centred), with caption, width and drag to resize; tables; formulas written in LaTeX; symbols; links; lines and page breaks | ✓ | ✓ | figures: PNG, JPG, SVG, GIF, PDF |
| Page setup (paper, margins, font of the whole text) and a page limit: the page shows where a page ends and warns beyond the limit | ✓ | ✓ | the exported PDF reports its real page count |
| Find and replace, undo and redo, word and character count, zoom, print | n/a | ✓ | |
| Export the abstract: PDF, .docx, .odt, .rtf, HTML, Markdown, LaTeX, plain text | ✓ | ✓ | PDF needs WeasyPrint on the engine computer (else: print to PDF) |
| Export asks where to save (Save dialog in the app window; the browser's own "Save as" where it has one, else its download folder) and says where the file went | n/a | ✓ | an app window older than this updates itself at the first export, restarts, then asks where to save the file |
| Import a document as an abstract or as a template: .docx (styles, fonts, figures with text wrap, page setup), .html, .md, .txt | ✓ | ✓ | one Import, the file says what it is |
| Templates for abstracts and posters (those that come with Mona, imported ones, saved from a project) | ✓ | ✓ | `<documents>/Templates/Abstracts`, `…/Posters` |
| One button from abstract to poster: title, authors, affiliations, text, figures with captions and references placed on a poster; "From the abstract" later updates them where the boxes are | ✓ | ✓ | |
| Posters edited with the presentation editor on one page of a poster size (A0, A1, 36 × 48 in; portrait or landscape); PDF at the size of the paper | ✓ | ✓ | import from .pptx |
| Mona's pane in the abstract editor: the chat works in the project folder | ✓ | ✓ | |

## Design studio, Scientific Graphics and document fonts (0.22)

| Feature | Engine | Web | Note |
|---|---|---|---|
| Scientific Graphics in Presentations and Posters: symbols (filled and outline), surface frames by material and face (all 48, the (111) salt terminations included), ready-made blocks and full pages; thumbnails and search; works offline | ✓ | ✓ | `resources/scientific_graphics`, built by `tools/build_scientific_graphics.py` |
| Surface frames: the pastel lattice and an empty picture box for the scan (fit inside), label and acquisition settings as editable text, one group; Add / Change the scan, Change the surface; Insert frame or Use as page background (this page or every page) | ✓ | ✓ | schematic lattices |
| Colour favourites: the Scientific Graphics palette preloaded, plus your own colours, next to every colour of the slide, poster and abstract editors; the palette as a theme only when asked | ✓ | ✓ | interface themes unchanged |
| Templates: "Scientific Graphics" presentation template and two A0 poster templates; SVG files and pages kept as templates | ✓ | ✓ | |
| Assets: your own pictures and drawings, groups, Create asset (the studio), Edit (a copy by default; "Keep original" off replaces it), import and export as a bundle | ✓ | ✓ | `<documents>/Templates/Assets` |
| Editing: groups, layers (name, hide, lock, order), one step forward or back, align and space evenly, polygons, stars, free paths with editable points, crop, flip, ellipse mask, picture adjustments, recolouring an SVG, background fit | ✓ | ✓ | the .pptx keeps groups and outlines |
| One source of fonts: the editors use the font files of the computer where Mona runs, the exports the same files; a missing font is named with "Add a font…" | ✓ | ✓ | Settings: File › Document fonts |
| 0.23.2: 62 document font families come with Mona (common, academic and publisher fonts; stand-ins of the same widths for Times New Roman, Arial, Calibri, Cambria, Georgia, Courier New, Palatino, Computer Modern …); a font of the same style is called "similar", not "missing" | ✓ | ✓ | nothing to install, Docker included |
| Export as SVG (vector), print to PDF at the poster's paper size, PDF and PNG drawn from the page itself | n/a | ✓ | |

## Notes to prompt, AI accounts, LaTeX, updates (0.22)

| Feature | Engine | Web | Note |
|---|---|---|---|
| Dictate into a note: the microphone of the message box, Ctrl+Space, hold F11 | ✓ | ✓ | words go to the caret |
| Notes → prompt: the model you choose writes a structured prompt; read and change it, then send it to a new or existing chat or project with the model you choose there | ✓ | ✓ | |
| AI accounts: Gemini, OpenAI, Anthropic, OpenRouter, Mistral, DeepSeek, xAI, Groq, Together, Fireworks, Cerebras, Perplexity, local servers; Find models; several models per account | ✓ | ✓ | |
| LaTeX out of the box: the installers and the first start install Mona's own LaTeX engine where there is none; Settings › Code › LaTeX has one button with progress | ✓ | ✓ | `agent-hub latex status | install` |
| One Update button updates the server and the app window together; a window updated but not restarted is finished | ✓ | ✓ | |

## Interface and host

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Settings window with every AI option | ✓ | ✓ | ✓ | SPM Studio's main settings duplicate none of it |
| First-run setup | ✓ | ✓ | ✓ | web: mode choice, accounts, models |
| Docked panel in the host, detach / re-dock with the same state | n/a | ✓ | ✓ | |
| Ctrl+Alt+A (show / hide the panel), full keyboard control, F1 shortcut list | n/a | ✓ | ✓ | |
| Host theme (SPM Studio colours), light and dark | n/a | ✓ | ✓ | |
| Narrow panel / phone layout | n/a | ✓ | ✓ | |
| Line icons (24 px, stroke 1.75, round caps), no emoji | n/a | ✓ | ✓ | one icon set for both (tested) |
| Host state for decorations (e.g. the companion's mood) | ✓ | ✓ | ✓ | |
| Host extras: settings pages, project actions (Develop a new analysis tool), to-do writing actions | n/a | — | ✓ | Qt widgets of the host |
| One owner per data folder (engine and native windows respect each other) | ✓ | ✓ | ✓ | |
| One-time copy of older stores (beta.7, classic assistant, older to-do file) | ✓ | ✓ | ✓ | originals never modified |
| Standalone `agent-hub` app, applications-menu entry | n/a | ✓ | ✓ | `agent-hub install-desktop` |
| `spm-agent-hub` launcher (private extension) | n/a | n/a | ✓ | unchanged |

## New in 0.4

| Feature | Engine | Web | Note |
|---|---|---|---|
| Three modes (Cloud only, This computer, My server), chosen at first run | ✓ | ✓ | modes 2 and 3 are the same code |
| Server mode `agent-hub serve`, background service (systemd / launchd / log-on task) | ✓ | ✓ | |
| Installable web app (manifest, service worker, offline shell), web push with local VAPID keys | ✓ | ✓ | |
| Worktree per chat in a repository, review card (diff, local-ci), Merge only when green, Open PR, Discard | ✓ | ✓ | |
| Skill library (Agent Skills), import from folder / .zip / .skill / GitHub / chat, approval card, pinned hash | ✓ | ✓ | |
| MCP tool servers and plain repositories detected from a GitHub URL | ✓ | ✓ | |
| Move my setup to a server (export / import without secrets), shareable profile | ✓ | ✓ | |
| Test connection, server guide with diagrams | ✓ | ✓ | |
| Privacy scan (test and pre-push) | n/a | n/a | |

## 0.24: a clearer app

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Chat · Code switch at the top left (Ctrl+.); sidebar: New chat, Agents, Organise and Create groups (they fold), chats | n/a | ✓ | — | Code: your folders in the sidebar |
| One start screen for Code, LaTeX, PDF, Notes and Presentations (like Posters): ways to start, every project as a card with a preview, search, sort | ✓ | ✓ | — | previews: first PDF page, first slide, files of a folder, the text of a note |
| LaTeX on its own page again (not inside Code) | ✓ | ✓ | — | |
| PDF page: merge, split, extract, delete, reorder, rotate, reverse, compress, protect, unlock, title and author, pages to pictures, text, pictures to PDF — no note made | ✓ | ✓ | — | `<default folder>/PDF`; Notes › file › *Open on the PDF page* |
| Default folder for new projects and exports (Settings › General › Files); the New dialogs ask where, with it first | ✓ | ✓ | — | the app window's Save dialogs open there |
| Linux app without the system title bar: minimise, maximise, close in each page's top bar, drag to move, border to resize | n/a | ✓ | — | `MONA_SYSTEM_FRAMES=1` brings the system frame back |
| Working offline on a device of a server: pages open from what the device kept, changes wait in an outbox and sync by themselves (progress in the sidebar), conflicts kept both ways | n/a | ✓ | — | notes, tasks, events, chat choices, LaTeX / code files, presentations, abstracts |

## 0.25: CAD

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| CAD page (sidebar › Create › Workshop since 0.26): start screen with every part and its picture; new part, from a sketch or photo, with Mona (beside a chat), import | ✓ | ✓ | — | `<default folder>/CAD/<part>/model.json` |
| Parametric features: sketch (on a plane or a flat face, with an offset), extrude (distance, through all, both sides), revolve, hole (M1.6–M12 clearance / tap, counterbore, countersink), fillet, chamfer, shell, box, cylinder, sphere, linear and circular patterns, mirror, move, combine parts, loft, imported STEP / STL | n/a | ✓ | — | OpenCascade (replicad) in a worker on each device; results kept per feature |
| Variables and formulas in every value (`wall * 2`, `3 mm`, `sqrt`, trigonometry in degrees); renaming a variable renames it everywhere | n/a | ✓ | — | |
| Sketch editor: line chains, rectangle, circle, arc, slot, polygon, point, construction geometry; snapping with automatic coincident / horizontal / vertical; constraints (parallel, perpendicular, equal, tangent, concentric, midpoint, symmetric, fix …) and dimensions; degrees of freedom shown | n/a | ✓ | — | solver: damped Gauss–Newton; formulas stay formulas |
| Feature list with rollback, suppress, reorder, rename; properties with live rebuild; undo / redo; several parts | n/a | ✓ | — | |
| 3D view: turn, move, zoom (mouse, pen and touch), standard views, fit, section view, measure, pick faces and edges, double-tap a face to sketch on it | n/a | ✓ | — | three.js |
| Export STEP, STL, OBJ (all parts or one), the part's .zip; saved through Mona's own Save | n/a | ✓ | — | |
| Mona builds and changes parts: a chat bound to the part, a guide to the model (`CAD/README.md`), pictures of hand sketches attached and kept in `sketches/`, Mona checks her work in `build/status.json` and the views the page writes | ✓ | ✓ | — | |
| Same part on the phone, the tablet, the laptop and the PC: changes from Mona and other devices appear within seconds; edits made offline are sent later | ✓ | ✓ | — | |

## 0.26: the desk beside a chat and the Workshop

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Panel beside a chat with tabs (3D models, live apps, boards, printers) and terminals below it; opened by Mona or with +, resizable, the same on every device | ✓ | ✓ | — | `chat.desk`; the `mona-desk` tools of Claude Code and Codex |
| Shape models: `model.scad` with sliders, colours, reset, source, versions, export STL / 3MF; live rebuild in the page, checked by Mona on the engine (Node.js) | ✓ | ✓ | — | `<default folder>/CAD/<name>/model.scad`, `params.json` |
| Exact parts (CAD) beside a chat, their variables as sliders | ✓ | ✓ | — | |
| 3D files dropped into a chat or imported: STL, STEP, 3MF, OBJ, .scad | ✓ | ✓ | — | |
| Workshop: Models (the CAD page) · Printers · Print files | ✓ | ✓ | — | |
| Bambu Lab printers, several on the network and several accounts: status, camera, filaments, alerts, light, speed, pause, resume, stop, refresh | ✓ | ✓ | — | on the network: address and access code; accounts: a code by e-mail or a token, watching only |
| Slicing with OrcaSlicer or Bambu Studio on the engine computer (found, or installed with one click) or in the desktop app connected to a server; a filament for each colour; time, grams, layers | ✓ | ✓ | — | not for printers with several nozzles |
| Starting a print from the page, or by Mona after your tap | ✓ | ✓ | — | needs *LAN only* and *Developer mode* with current firmware |
| Live apps beside a chat: reload on change, versions, saved state, errors to Mona | ✓ | ✓ | — | `<default folder>/Apps`; closed frame, no network |
| Terminal beside a chat, read (and used) by Mona on request | ✓ | ✓ | — | devices that may use Code; Linux |
| Boards: pen pressure, palm rejection, eraser, shapes, text, formulas, pictures, select and scale, undo; handwriting to notes and to-dos, sketches to 3D models; Mona draws and writes on them (`board_draw`), live, to be undone like one’s own strokes | ✓ | ✓ | — | `<default folder>/Boards` |
| Live steps with details and times, kept folded with each reply | ✓ | ✓ | — | Claude Code and Codex |
| Notification when a print finishes, stops or pauses | ✓ | ✓ | — | Settings › General › Notifications |

## 0.27: calmer chats, projects first, GitHub from Settings

- The chat follows the newest text while you are at its end and stays put when you scroll up; only new messages are
  added (no redraw from the top). Drafts of every message box and unsaved text fields survive page changes.
- Sidebar: Projects (each opens its page), then Chats (newest first, with their project). Project page: message box,
  the project's chats, and *Project knowledge* (folder, instructions, playbooks, templates, values). New project asks
  for its folder.
- Message box: text above, one row below — **+** (files, scan, agents, context), **Brainstorm** toggle,
  agents, **full access** (the paw, always there: filled when on — no banner), the context ring, the model (with effort), voice, Send. *Chat · Code* switch in a chat with a project folder.
- Context: the ring shows the share used (reported by Claude Code and Codex at each call, against the model's real window); `/context` shows details,
  `/compact` or *Compact now* summarises and continues with a fresh context (and can update the project's notes).
  Engine: `POST /api/v1/chats/{id}/compact`; the summary is a message of kind `compact_summary`; agents' sessions of
  the chat restart and read it first.
- Files a reply makes open in the panel on the right, as tabs.
- Plain confirmations are quiet (Settings › General › Notifications › Show confirmations).
- Settings closes (cross, Esc, Ctrl+,). Top bars never draw named buttons over each other.
- Settings › GitHub: install the GitHub CLI (in ~/.local/bin, checked against the release checksums), device sign-in,
  `gh auth setup-git`, commit name and address; `agent-hub github status|install|login|setup`; installer `--github` /
  `--no-github`.
- More accounts: extra Claude Code / Codex accounts (`agent_accounts`), each with its own config folder
  (`CLAUDE_CONFIG_DIR` / `CODEX_HOME` under the data folder's `accounts/`), account group, usage ring and sessions.

## 0.28: Purrsuit — learning with Mona

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Purrsuit page: “What do you want to understand?” with the chat's message box (model, version, effort, agents), lessons as cards with their progress | ✓ | ✓ | — | `#/learn` |
| A lesson is a chat in `learn` mode: the tutor's method (find where you start → lesson map → one step of reasoning at a time: predict, explain, check → practice) for every model | ✓ | ✓ | — | `agent_hub/learn/tutor.py` |
| Lesson map (dependency tree) beside the lesson; mastered / now / ready / later worked out from the transcript | ✓ | ✓ | — | |
| Quizzes graded on the page (answer kept with the message), open questions and predictions answered in a box, the smallest hint on request | ✓ | ✓ | — | |
| Curves with a slider per parameter, several formulas on one plot, a play button that sweeps a parameter, values under the pointer, “Ask Mona about this” | n/a | ✓ | — | formulas read by `mathexpr.js` (never run as JavaScript) |
| Manim animations rendered by the engine (checked first: only a scene; time limit; cached), shown as a video on every device; a failed scene goes back to the tutor to be fixed (twice at most) | ✓ | ✓ | — | installed by itself after an Update from the release's ready-made parts (`<data>/learn/manim`) |
| Knowledge record: ideas and the reasoning that joins them, plain JSONL files in `<data>/learn/`, given to later lessons; graph and list; correct or forget an idea | ✓ | ✓ | — | |
| “Learn this” in any chat (top bar, chat menu, and under each reply): Purrsuit opens on that subject with the chat's context | ✓ | ✓ | — | |
| Practise a lesson: a new session of problems on what you established | ✓ | ✓ | — | |
| Lessons fit the phone: the map one tap away, sliders sized for a finger | n/a | ✓ | — | |

## 0.29: Astrophoto — sky pictures

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Astrophoto page (Saturn icon, under Create): your sky pictures as cards with their preview; import a stacked TIFF, FITS, PNG or JPEG (button or drop), sent in parts so big files and phones work | ✓ | ✓ | — | `#/astro`; files in `<default folder>/Astrophoto` |
| The picture is never changed: its settings (`astro.json`) say how it is shown and exported; undo and redo on every device; a slider moved quickly is one step to undo | ✓ | ✓ | — | |
| Editing steps, each a switch and a few sliders, in a fixed order: framing (turn, mirror, crop with proportions), background gradient, colour calibration (grey sky, white balance from the stars), stretch (automatic or arcsinh), remove the stars (0.31.3), noise (brightness and colour), stars (smaller, no dark rings), sharpen (bright parts only), colour (saturation, vibrance, hue, temperature, tint, green removal), curves (levels, brightness, contrast, shadows, highlights, a curve per colour), put the stars back (0.31.3) | ✓ | ✓ | — | `agent_hub/astro/process.py` (numpy) |
| Automatic start: gradient, calibration, stretch, noise and colour in one click | ✓ | ✓ | — | |
| Histogram, Before (the picture only made visible), 1:1 view of any part at full size (drag to move), exactly as the export | ✓ | ✓ | — | the measured numbers of the preview are reused |
| Export: TIFF 16-bit or 32-bit float, PNG 16- or 8-bit, JPEG, FITS — saved by Mona where you choose | ✓ | ✓ | — | |
| FITS frames: 2 or 3 axes, any number type, row order, colour sensor (Bayer pattern) joined into colour | ✓ | n/a | — | |
| Beside a chat (+ › Sky picture, or Ask Mona on the page): the editor follows what Mona changes, with Undo in the notice | ✓ | ✓ | — | desk tab kind `astro` |
| Mona's tools: `astro_list`, `astro_look` (settings, numbers, picture, or a 1:1 part), `astro_edit` (partial changes, automatic start, undo), `astro_import` | ✓ | n/a | — | `mona-desk` tool server |
| Rename, note (telescope, date, sky …), duplicate, delete (to the folder's trash) | ✓ | ✓ | — | |

## 0.30: planetary stacking

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Stack a planet video (Astrophoto): a video of a planet, the Moon or the Sun → one sharp picture, tracked or not (the planet may cross the whole frame) | ✓ | ✓ | — | `agent_hub/astro/planetary.py` (numpy; videos through ffmpeg) |
| The planet found in every frame (not a moon, not a hot pixel); frames where the edge cuts it are left out | ✓ | n/a | — | |
| Frames ranked by sharpness; the sharpest kept (%); reference from the very best; whole-frame then multi-point alignment (boxes on the planet); each part weighted by its local sharpness; red and blue aligned on green | ✓ | ✓ | — | every setting in the dialog |
| Sources: SER (8/16-bit, colour, raw colour sensor), AVI, MP4, MOV, MKV …, a folder of pictures; videos from the device (sent in parts) or a folder on the server (each video on its own, or all together) | ✓ | ✓ | — | |
| Background jobs, one at a time, with progress and Stop; the result joins Astrophoto with its report and a note | ✓ | ✓ | — | |
| Detail step in the editor: sharpening by size (wavelet layers of 1–16 px) and noise in the finest layer, set on a new stack | ✓ | ✓ | — | |
| `mona-stack` on the command line (same options, sharpened PNG, report) | ✓ | n/a | — | |
| Mona's tool `astro_stack` | ✓ | n/a | — | |

## 0.30.1: the stacking screen

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Finder: every bright object compared with the sky around it, then followed; not fooled by a glow, a bright line, a text | ✓ | n/a | — | `agent_hub/astro/tracker.py` |
| Turned phone videos and uneven frame rates; any frame at once by its number | ✓ | ✓ | — | |
| The video played while the planet is found; pause, stop, step, speed, timeline of sharpness | ✓ | ✓ | — | `#/astro/stack:<id>`, `agent_hub/astro/studio.py` |
| Resize or move the square, draw around the planet; go on from there or search the whole video with it | ✓ | ✓ | — | |
| Cut-outs: see large, take out, put back; exactly the frames left in are stacked | ✓ | ✓ | — | |
| Several videos, together or apart; continue on another device; stack without checking | ✓ | ✓ | — | |

## 0.31: Telescope

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Astrophoto › Telescope: connect a mount by USB through the Mona app, a Chromium browser, `mona-bridge.py`, the server, or a network adapter; simulator | ✓ | ✓ | — | `#/astro/sky:`, `agent_hub/telescope/`, docs/TELESCOPE.md |
| Place (device, address, coordinates), north-and-level alignment, objects centred as sights, reconnecting | ✓ | ✓ | — | `telescope/align.py` |
| Objects up now, sky map, search by name or coordinates, GoTo, following, held arrows, limits, cable and gear slack, Sun kept 15° away without a confirmed filter | ✓ | ✓ | — | `telescope/sky.py`, `telescope/rig.py` |
| Camera of a phone or computer: its own controls, Automatic, focus aid, rest before recording, video or lossless frames kept on the device | ✓ | ✓ | — | `web/src/js/telecam.js` |
| Another device sees and controls the camera (WebRTC, or through Mona) | ✓ | ✓ | — |  |
| Centre it: small moves watched by the camera, which also measure the size of the picture | ✓ | ✓ | — |  |
| Projects: runs of a planet added up, versions, a run off or stacked again | ✓ | ✓ | — | `astro/projects.py` |
| Mosaics: panels from the optics, pause, continue, one again, joined or saved as ZIP | ✓ | ✓ | — | `astro/mosaic.py` |
| Mona's tools: `telescope_look`, `telescope_targets`, `telescope_point`, `telescope_camera`, `telescope_mosaic`, `telescope_stack`; desk tab `telescope` | ✓ | ✓ | — | `engine/desk.py` |

## 0.31.3: Astrophoto — stars out, nebula edited, stars back

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Remove the stars (after the stretch): the stars are set aside, so noise, stars, sharpen, detail, colour and curves work on the nebula alone | ✓ | ✓ | — | `process.py` step `starless` |
| Removed by Mona (stars found as points, not filaments, and filled from around them), or by a star-removal program on the computer that runs Mona when there is one (Best available) | ✓ | ✓ | — | `astro/starless.py` |
| The program: found in `<Astrophoto>/.tools`, the home folder, `/opt` or the PATH, or chosen (file, folder, or a command with `{input}` and `{output}`); run once for the preview and once at full size, kept in the cache; if it fails Mona does it and says why | ✓ | ✓ | — | `GET`/`PUT /api/v1/astro/settings/stars` |
| Put the stars back (last): brightness, smaller stars, star colour, screen or add, the stars alone to check them | ✓ | ✓ | — | step `recombine` |
| Mona does it too: `astro_edit` with `starless` and `recombine` | ✓ | n/a | — | |

## 0.32: the picture editor

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| A picture opens where it is used and every change is written back into its file: LaTeX (click it in the file list, click it in the PDF, double-click the name in `\includegraphics`, the status bar, the right-click menu), presentations and posters (double-click a picture, Format › Edit the picture), abstracts (double-click a figure), any file beside a chat | ✓ | ✓ | — | `#/latex`, `#/slides`, `#/poster`, `agent_hub/imaging/` |
| Layers: pixels, shapes (vector) and sketches for Mona; visibility, opacity, 16 blend modes, lock, order (drag), duplicate, merge down, to pixels, flatten | ✓ | ✓ | — | `web/src/js/imageedit.js` |
| Selections: rectangle, ellipse, lasso, magic wand, by colour; replace, add, subtract, intersect; all, none, invert, grow, shrink, soft edge; copy, cut, paste (also pictures from the clipboard or dropped), delete, fill, heal | — | ✓ | — | |
| Paint: brush (hardness, opacity, pen pressure), pencil, airbrush, eraser, bucket (threshold, touching or everywhere, every layer), gradient (linear, radial, to transparent), clone, heal, smudge, blur and sharpen, dodge and burn, colour picker | — | ✓ | — | |
| Picture: crop (tool, to the selection, trim transparent edges), rotate, flip, scale, canvas size with anchor, transform a layer or the selection | ✓ | ✓ | — | |
| Adjust (live preview, in the selection): brightness and contrast, levels, curves, hue and saturation, colour balance, exposure, threshold, posterize, black and white, sepia, invert, auto levels, colour to transparency; filters: Gaussian blur, sharpen, reduce noise, add noise, pixelate, find edges, emboss, vignette, drop shadow | ✓ | ✓ | — | `imagetools.js`, `imaging/ops.py` |
| Shapes: select, move, scale, rotate (handles), nodes, rectangle (corners), ellipse, polygon and star, line, arrow, Bézier pen, freehand, text, LaTeX formula; fill, line, width, dashes, opacity, fonts; align, distribute, order, group, flip, to path | — | ✓ | — | |
| Undo and redo of everything (Ctrl+Z); the file as it was the first time can be brought back; saving a copy as PNG, JPEG, WebP or SVG | ✓ | ✓ | — | |
| Mona works on the picture: sketch what you want (the red pen), ask her (“do it properly and remove my sketches”); she sees the picture and your sketch, draws clean shapes and text, heals, adjusts, crops, places pictures she made; each change can be undone; the editor follows live | ✓ | ✓ | — | `image_look`, `image_edit`, `image_open`, `images_list`; desk tab `image` |
| Chats: draw on a photo to show what you mean (+ › Draw on a picture, the pencil of an attached picture, a picture of a reply); the drawn copy is attached | ✓ | ✓ | — | |
| Phone and tablet: two fingers move and zoom, the Pencil draws with pressure (the finger then moves the picture), tools along the bottom | — | ✓ | — | |
| 0.32.1: the menus of a paint program and of a vector drawing program in one menu bar — Picture, Edit, Select, View, Image, Layer, Colours, Filters, Shapes, Path, Text, Tools, Mona — opening as panels with sections; Search every tool (/) | — | ✓ | — | `imagemenus.js` |
| 0.32.1: every save kept as a version (40): Undo, Redo and the History panel work also after closing the picture, days later, on another computer | ✓ | ✓ | — | `/api/v1/images/{id}/history` |
| 0.32.1: the shapes of each layer listed (pick, hide, delete, lock); a thin line or a small mark picked from a few pixels away | — | ✓ | — | |
| 0.32.1: layer masks (add white, black, from the selection or the transparency; paint on them; invert, apply, delete), guides, grid and snapping, perspective, warp, measure and straighten, rotate by any angle, offset, skew, print resolution | ✓ | ✓ | — | `imageextras.js` |
| 0.32.1: more selections (from transparency, from the mask, border, sharpen, remove holes, stroke, to a shape), copy merged, merge visible, new from visible, duplicate as a new picture, histogram | — | ✓ | — | |
| 0.32.1: 26 colour tools (colorize, channel mixer, shadows and highlights, colour temperature, equalize, white balance, colour enhance, gradient map, extract a component, dither, value and linear invert…) and 54 filters (motion, zoom, selective blur, high pass, despeckle, red eyes, lens distortion, ripple, waves, whirl and pinch, polar coordinates, spherize, kaleidoscope, newsprint, engrave, long shadow, lens flare, soft glow, noises, Laplace, difference of Gaussians, neon, convolution matrix, dilate, erode, cartoon, oil painting, photocopy, pencil drawing, border, round corners, tile, mirror, checkerboard, grid, plasma…) | — | ✓ | — | `imagefx.js` |
| 0.32.1: Path menu (union, difference, intersection, exclusion, division, combine, break apart, outset, inset, stroke to path, simplify, reverse), calligraphy pen, spiral, spray, shape eraser, gradients, arrow heads, blur, shadow and glow of shapes, clip and mask, text on a path, arrange in a grid, transform by numbers | — | ✓ | — | `imagepaths.js`, vendor `polyclip` |
| 0.32.1: Mona uses every command of the open editor (`image_commands`, `image_run`) | ✓ | ✓ | — | |

## 0.33: privacy and offline AI

| Feature | Engine | Web | Native | Note |
|---|---|---|---|---|
| Personal details replaced before a cloud model (API key) or a search, turned back in the answer | ✓ | ✓ | ✓ | docs/PRIVACY.md |
| Private words; a running local model also finds names, places, organisations | ✓ | ✓ | — | Settings › Privacy & offline AI |
| Claude Code and Codex run with their telemetry, crash reports and surveys off | ✓ | ✓ | ✓ | can be allowed |
| Outbound log (service, address, size, what was replaced; never the text) and a test box | ✓ | ✓ | — | |
| Grammar check: a local LanguageTool first, the public server only when allowed | ✓ | ✓ | n/a | |
| Local model installed in one click (llama.cpp + Qwen3.5 fitted to the computer), started and stopped by Mona | ✓ | ✓ | — | docs/LOCAL_AI.md |
| Local model uses Mona's tools (files, Python, picture editor, board, terminal, 3D) with the usual approvals | ✓ | ✓ | ✓ | tools narrowed per message |
| Private web search and page reading for the local model; web text cannot act through the tools | ✓ | ✓ | ✓ | |
| Measured speed, first word, memory and small tasks on each computer | ✓ | ✓ | — | |
| Spelling and grammar checked only on this computer, installed on first use; no other server possible | ✓ | ✓ | n/a | 0.33.1, 0.33.2 |
| Inventory of what stays and what can leave, with when; a fresh Mona contacts no other computer | ✓ | ✓ | — | 0.33.1 |
