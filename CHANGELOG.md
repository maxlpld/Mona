# Changelog

## 0.33.2 — No way out for your voice and your words

- **Cloud dictation is removed** (asked for): the option, the account choice, the consent switch and the code. Your
  voice is turned into text where Mona runs, and nowhere else. An older setting that allowed it is forgotten.
- **Spelling and grammar use only Mona's own checker** (asked for): the public server and the "Checking server"
  address are removed, from the settings and from the code, which now refuses any address that is not this computer.
  Nothing to install by hand: the checker (the open-source LanguageTool, run by Mona) is downloaded once, the first
  time the LaTeX editor checks a text, and works offline from then on. It is
  tested for real with the network cut (English, French, German), its download is checked against a fixed SHA-256, and
  it takes about 0.8 GB of memory while you write, freed after 15 quiet minutes.
- **The underlines now appear by themselves** once the checker has started (in 0.33.1 you had to type again), and
  changes are checked faster: the pauses the public server required are gone.
- **A web proxy no longer sees local text**: with a proxy set on the computer, even requests to the computer itself
  (the spelling checker, the local model) went through it. This computer is now always excluded.
- **Mona's page can open a live connection only to your Mona**, no longer to any address.
- **The list of what can leave is completed** with what it lacked: Git (GitHub, an online LaTeX project, skills),
  terminals and programs, extra tool servers, and the small apps an agent builds beside a chat.
- The checker and the local model stop when Mona stops. The voice model's download is in the outbound log.

## 0.33.1 — Spelling and grammar on your computer, and nothing leaves by itself

- **Spelling and grammar in LaTeX work again, entirely on your computer** (reported: 0.33.0 had only turned the public
  server off). Settings › Privacy & offline AI › **Spelling and grammar** › Install puts LanguageTool 6.6 (and Java 21
  when the computer has none, checked against its published SHA-256) into Mona's own folder — no administrator. Mona
  starts it when the editor checks a text (the first check waits a few seconds), on 127.0.0.1 only, and stops it after 15 quiet minutes. Also `python -m agent_hub.documents.grammar_local install`.
- **Every network call in Mona was checked** (asked for). What stays on the computer and what can leave — with *when*
  it happens, what the service must receive and what Mona does — is listed in Settings › Privacy & offline AI and in
  docs/PRIVACY.md. A fresh Mona started and left alone contacts no other computer (a new test checks it).
- **Two requests that ran by themselves are off** (turned off once for existing installs; each can be turned on
  again): the usage refresh at start (a tiny Claude request for the usage rings — the rings still follow your own
  use) and the update check at start (the Update button still checks when you press it).
- **Two downloads that started by themselves now wait until you need them** (found by the new test): Manim, for
  Purrsuit's animations, is installed the first time an animation is asked for (it waits for it), no longer 20 seconds
  after each new version starts; Mona's own LaTeX engine is installed the first time the LaTeX page opens on a
  computer without LaTeX, no longer at the first start.
- **The outbound log now covers every way out**: Purrview, Zotero web, Consensus, e-mail, calendar, notifications,
  printers through an account, cloud dictation, the place search, updates and every download you ask for — service,
  address and size, never the content; bulk requests once per ten minutes.

## 0.33.0 — Privacy first, and Mona offline on your own computer

- **Personal details stay on your computer** (asked for). Before a message goes to a cloud model through an API key,
  or a search goes to the web, e-mail addresses, phone numbers, IBANs, card numbers, IP and MAC addresses, private
  host names (your tailnet, `.local`…), your user name in paths, keys and tokens, and the **private words** you list
  (your name, your employer, a project code name) become placeholders such as `[EMAIL_1]`; the answer is turned back
  before you read it. A local model, when one runs, also finds names of people, places and organisations — on this
  computer. Secrets are never turned back. On by default.
- **Settings › Privacy & offline AI** (new page): every service Mona talks to, what it *must* receive to work and what
  Mona does about it; a **log of the requests** that left the computer (service, address, size, what was replaced —
  never the text); a box to **test the filter** on any text (nothing is sent). Written out in docs/PRIVACY.md,
  including what cannot be hidden: a cloud model must see the text it works on.
- **Claude Code and Codex run with their own reporting off**: telemetry, crash reports, `/bug` reports and surveys
  (their documented switches; Claude Code's updater keeps working). Their work itself still goes to Anthropic and
  OpenAI — they read your files to work on them, so they are not pseudonymised. Can be allowed again in Settings.
- **Spelling and grammar in LaTeX no longer send your text to the public LanguageTool server by default**: a
  LanguageTool running on this computer (port 8081) is used first; the public one only once you allow it (the editor
  says so, once). Your own server in the LaTeX settings works as before.
- **Offline AI** (asked for): Settings › Privacy & offline AI › Offline AI reads this computer (memory, processor,
  graphics chip and the memory it shares, Vulkan) and marks the model that fits — Qwen3.5 9B on a ROG Ally, 4B on a
  4-core desktop, 2B on an 8 GB laptop. **Install** downloads llama.cpp's official `llama-server` (the Vulkan build
  for AMD and Intel graphics, else the CPU build) and the model, each checked against its published SHA-256 (also
  `python -m agent_hub.localai install`). Pick **Local · Qwen3.5 …** in the model picker: Mona starts the model when a
  chat needs it and stops it after 15 quiet minutes (or 5, 60, never). A llama.cpp server or LM Studio you run
  yourself is found too.
- **The local model uses Mona's tools itself**: it lists, reads, searches, writes and edits files, runs Python for
  calculations and data (plots saved as files), and uses the picture editor, the board, terminals and 3D models —
  with the same approval cards and folders as Claude Code. Inspired by Odysseus's router, it is shown only the 4–9
  tools the message needs instead of about 40 (a word match in English and French, no second model: on a CPU that
  would cost more than it saves), with short instructions, thinking off and a 16K context with an 8-bit cache: the
  first word comes much sooner on a CPU. When online (and allowed) it can **search privately** (DuckDuckGo's HTML page
  or your SearXNG) and read public pages — no cookies, no referrer, nothing of your home network; once web text is in
  a turn, every change and every program asks, even with full access. When it gives up, it says so: send the message
  to Claude or ChatGPT from the picker (Mona never switches the model for you).
- **Measure on this computer**: five small tasks (a tool call, a code fix, LaTeX, a calculation, a question) with the
  time to the first word, words per second (llama-server's own timings) and the memory of the model — measured, kept
  per computer, shown next to the estimates. docs/LOCAL_AI.md explains models, inference engines, RAM, VRAM and the
  recommendation for each of your computers.
- Engine: `agent_hub/privacy.py`, `agent_hub/localai.py`, `engine/local_agent.py`, `engine/privacy_api.py`; routes in
  docs/API.md; settings `privacy_*` and `local_tools`. Nothing was removed: local models can still be used chat only
  (turn off "Local models use Mona's tools").

## 0.32.2 — Full access is a paw, Mona's panel is live, the context is measured right, and the picture editor by hand

- **Full access: the cat's paw, always in the message bar** (asked for): no longer in the **+** menu, no octopus. Off,
  the paw is drawn in outline; on, only the paw itself is filled, in the text colour of the theme (no white disc
  behind it), so it reads the same in every theme. The desktop window uses the same paw.
- **No more "Full access is on" banner**, anywhere: the paw in the bar says it.
- **Mona beside LaTeX, Presentations, Posters (abstracts) and CAD is as quick as in Chats** (reported: the reply
  appeared after seconds, sometimes minutes, and approvals showed as "no longer waiting"). These panels did not receive
  the live events at all and only caught up now and then; they now stream word by word, steps and approval cards
  included, exactly like a chat opened from a project or New chat.
- **The context meter** (reported: "full" after one question in a project): it compared what Claude Code reported
  with a 200,000-token window, while the model used a larger one (it showed 357,822 of 200,000). The window is now the
  one Claude Code reports for the model, and a reply larger than the assumed window is never shown as full. Agents
  are also told to keep the context small: search and read only the lines needed, take a PDF's text with pdftotext or
  render only the pages needed at low resolution instead of reading the whole PDF, look at pictures one at a time,
  ask literature searches for few results, hand wide searches to a helper agent, and not read the same file twice.
- **Picture editor, by hand as well as with Mona** (reported): a text written earlier can be picked again and its
  colour changed — a swatch or the colour well colours the shapes picked (a text its letters, a shape its line or its
  fill), and a picked text has its own **Text colour**; a text just written stays picked. The **Move** tool picks the
  shape under the pointer whatever layer is active (it used to move the pixels of the picture instead). In the
  **Layers** panel, **drag a layer** to change the order in which the layers are drawn, and **drag a shape** to
  another place in its layer or onto another shapes layer (a line shows where it goes; mouse, pen or finger; one
  step to undo).

## 0.32.1 — The picture editor: everything of a paint and a vector program, and nothing lost when you come back

- **Coming back to a picture, everything can still be changed** (reported: an arrow could not be removed after closing
  and opening the picture again). Two causes, both fixed: Undo only knew what was done since the picture was opened,
  and a thin line was hard to pick (the click had to land on the line itself). Now every save is **kept as a version**
  (the last 40) on the engine: **Undo and Redo work after closing the picture, days later, on another computer**, and
  the new **History** panel (and the clock button) shows every version with a small picture, to go back to any of them —
  going back keeps the current one too. The **Layers** panel lists the **shapes of each layer** (Arrow, Text “…”,
  Rectangle…), to pick, hide or delete any of them; a thin line or a small mark is picked from a few pixels away. A
  picture inside the documents folder keeps its layers in the offline copy of the desktop app as well.
- **A menu bar with every tool**, organised as in a paint program and a vector drawing program (asked for): Picture,
  Edit, Select, View, Image, Layer, Colours, Filters, Shapes, Path, Text, Tools, Mona. Each menu opens as a panel with
  its sections side by side, icons and shortcuts; what cannot be used yet is greyed. **Search every tool** (the / key)
  finds any command by its name. The tools on the left stay, with new ones.
- **New tools and commands**: layer masks (add — white, black, from the selection or the transparency — paint on them,
  invert, apply, delete); guides, grid and snapping; perspective (drag four corners), warp, measure and straighten,
  rotate by any angle, offset, skew, print resolution (written into the file); selections from the transparency or the
  mask, border, sharpen, remove holes, stroke the selection, selection to a shape; copy merged, merge visible, new from
  visible, duplicate as a new picture, histogram; 26 colour tools in all (colorize, channel mixer, shadows and
  highlights, colour temperature, equalize, white balance, gradient map, extract a component, dither…) and 54 filters
  (motion and zoom blur, selective blur, high pass, red eyes, lens distortion, ripple, waves, whirl and pinch, polar
  coordinates, spherize, kaleidoscope, newsprint, long shadow, lens flare, noises, Laplace, difference of Gaussians,
  neon, convolution matrix, dilate, erode, cartoon, oil painting, photocopy, pencil drawing, border, round corners,
  tile, checkerboard, grid, plasma…). For shapes: the **Path** menu (union, difference, intersection, exclusion,
  division, combine, break apart, outset, inset, stroke to path, simplify, reverse), calligraphy pen, spiral, spray,
  shape eraser, gradient fills, arrow heads, blur, drop shadow and glow, clip and mask, text on a path, arrange in a
  grid, transform by numbers, hide and lock.
- **Mona uses all of it**: `image_commands` lists every command of the open editor, `image_run` runs them one after the
  other (on a region, a layer or shapes she names); each change can be undone.
- **Mona only in the right panel**: the message bar under the picture is gone; you write to Mona in the Mona panel
  (beside a chat: a text box there; elsewhere: her chat). In a chat, **Attach to the message** puts the drawn picture
  in the message box, where you write as usual.
- Engine: versions in `history/` and `redo/` of each picture (layers shared, not copied), masks `M_<layer>.png`, the
  command bridge (`image.command`), routes in docs/API.md. Web: `imagemenus.js`, `imageextras.js`, `imagefx.js`,
  `imagepaths.js`; polygon-clipping 0.15.7 (MIT) vendored for the Path menu.

## 0.32.0 — The picture editor: every picture, where it is used, and Mona on it with you

- **A picture editor wherever there are pictures** (asked for): in **LaTeX** click a figure in the file list, click a
  picture of the PDF (it is outlined under the pointer), double-click the name in `\includegraphics` or use the button
  that shows in the status bar on that line, or right-click; in **Presentations** and **Posters** double-click a picture
  (or Format › Edit the picture); in an **abstract** double-click a figure. The editor opens over the page and **every
  change is written back into the file** a moment later, in its own format (PNG, JPEG, WebP, GIF, BMP, TIFF, SVG — an SVG
  stays shapes; a PDF figure becomes pixels, after a question) — the LaTeX PDF compiles again, the slide and the poster
  show it at once. Opened again, a picture has its layers again; the file as it was the first time can always be
  brought back (Picture › Back to the original file).
- **The tools of a paint program and of a vector drawing program** in one: layers (pixels, shapes, sketches) with
  opacity, 16 blend modes, lock, order, duplicate, merge down, to pixels, flatten; selections (rectangle, ellipse,
  lasso, magic wand, by colour; add, subtract, intersect; invert, grow, shrink, soft edge; copy, cut, paste — also a
  picture pasted or dropped — fill, delete, heal); brush with hardness and pen pressure, pencil, airbrush, eraser,
  bucket, gradient, clone, heal, smudge, blur and sharpen, dodge and burn, colour picker; move, crop, rotate, flip,
  scale, canvas size, transform; adjustments with a live preview (levels, curves, brightness and contrast, hue and
  saturation, colour balance, exposure, threshold, posterize, black and white, sepia, invert, auto levels, colour to
  transparency — a white background gone in one step) and filters (Gaussian blur, sharpen, reduce noise, noise,
  pixelate, edges, emboss, vignette, drop shadow); shapes (rectangle with round corners, ellipse, polygon and star,
  line, arrow, Bézier pen, freehand, text, LaTeX formula) with fill, line, dashes and fonts, handles to move, scale and
  turn them, nodes to edit, align, distribute, order, group, flip. Undo and redo of everything; Save a copy as PNG,
  JPEG, WebP or SVG. Keyboard shortcuts close to the usual programs.
- **Sketch, then ask Mona** (asked for): the red **Sketch for Mona** pen draws on a layer of its own, never written into
  the file; tell Mona what you want at the bottom (“remove my sketches and draw it properly”, or one of the suggestions)
  and she works beside the picture in the document's own chat: she sees the picture and your sketch over a pale copy,
  draws clean shapes and text, heals what must go, adjusts, crops, places a picture she made with Python, and hides your
  sketches. The editor follows each change live, and Undo takes any of them back.
- **Draw on a photo in a chat** (asked for), as on a whiteboard: + › Draw on a picture (or a new drawing), the pencil
  of an attached picture, or the pencil of a picture in the panel of a reply; **Attach to the message** puts the drawn
  copy in the message box (a message typed at the bottom of the editor is sent with it).
- **Beside a chat** too: + › Picture to edit, or New drawing; Mona's tools `image_look`, `image_edit`, `image_open`,
  `images_list` (desk tab `image`).
- iPhone and iPad: two fingers move and zoom, the Pencil draws with pressure (the finger then moves the picture), the
  tools along the bottom, the panels over the picture.
- Engine: `agent_hub/imaging/` (documents, history, writing back, Mona's steps), routes `/api/v1/images…` (docs/API.md);
  web: `imageedit.js`, `imagetools.js`. Tests: `tests/test_images_032.py`, `tests/test_images_ui_032.py`.

## 0.31.9 — Offline, everything is there (not only the documents)

- **All of Mona on this computer** (asked for): the desktop app's offline copy now also holds your chats with their
  whole history and attached files, projects and their knowledge, notes, to-do, calendar, Purrview, Purrsuit, agents
  and skills — downloaded in the background while the server answers. Without the server this computer's Mona opens
  on all of it: you read and search old chats, open projects, write notes, tick tasks, plan events and work on your
  documents; only the AI needs the server.
- **Offline changes go back record by record**: notes, tasks, lists, events and projects changed offline are merged
  into the server's when it answers again — a record changed on one side takes that side's version, changed on both
  the newer one, deleted on one side and untouched on the other is deleted; nothing is sent twice. Project knowledge
  files sync both ways like the documents. Then this computer takes the server's version of everything.
- The first time Mona's data arrives on a computer, what its own Mona had is kept aside
  (`offline/before-copy-<date>/`); its built-in projects and Inbox are never pushed over the server's.
- Never copied: the engine's own folder (device tokens), secrets, caches, work folders, uploads in progress.
- Engine: `POST /api/v1/sync/merge` (three-way by id), the `data` and `library` folders in `/api/v1/sync/roots`;
  `agent_hub/travel/records.py`. The desktop app's offline Mona is now this computer's own Mona folder (it was a
  separate one, without your data). Tests: `tests/test_offline_0317.py`.

## 0.31.8 — The window no longer waits for ever on a network that does not answer

- **Fixed** (reported: the window stayed blank, loading): on a network that takes the request but never answers —
  a train's phone hotspot without internet, Tailscale up but cut off — the page waited for the server for ever.
  Now, after a few seconds, the copy this device kept opens (the browser, the iPhone/iPad web app and the desktop
  app), and the first readings of the engine give up after 6 s instead of hanging; the network's answer, if it
  comes, still refreshes the copy.

## 0.31.7 — Working without a connection in the desktop app

- **The desktop app opens without the server** (asked for: on a train it did not even open). It keeps an
  **offline copy** of your documents on this computer — LaTeX, presentations, posters and abstracts, CAD parts,
  boards, astrophotos, and the LaTeX projects and presentations opened from elsewhere on the server (a project in
  `~/github` …) — fresh in the background while the server answers. Without the server (at start, or after ~20 s
  without it while you work) the window changes to a Mona of its own on that copy, at the same page: you keep
  writing, compiling and editing.
- **Back online, it syncs by itself**: what you did goes to the server, what changed there comes here, file by
  file. A file changed on both sides is kept twice (`name (offline copy, date).ext` beside the server's version),
  nothing is lost; a deleted file goes to a trash folder (`.Trash-sync`, kept 30 days), never straight away. When
  the sync is done and you are not typing, the window goes back to the server, at the same page.
- **Ready for the train**: LaTeX projects that changed are compiled once on this computer while online, so their
  PDF is there and every package they need is already here (if this computer has no LaTeX, Mona's own engine is
  installed by itself, once).
- **You see it** (asked for): at the bottom of the sidebar a crossed-out Wi-Fi with the changes waiting while
  offline, and a ring that fills while it syncs. A click shows when it last synced, the space used, the files changed
  on both sides, and buttons: Sync now, Back to the server, Work offline now, Open the folder — and what to keep on
  this computer (leave out Astrophoto to spare space and a phone's data, for example).
- Raw planet videos never travel (they stay on the device that filmed them), nor build files.
- Engine: `engine/sync_api.py` (routes `/api/v1/sync/roots|manifest|file`, files streamed both ways),
  `agent_hub/travel/` (rules, three-way plan, background sync), the desktop window's switch in `shell.py`.
  Tests: `tests/test_offline_0317.py` (also the real window: server stopped → offline copy → edit → server back →
  synced and back to the server).

## 0.31.6 — The LaTeX editor, much nearer the online editors

- **Text ↔ PDF with a double-click** (asked for): double-click a word in a .tex file and the PDF scrolls to it and
  marks the line in yellow; double-click the PDF and the right file opens at the right line, which lights up for a
  moment. Works across `\input`/`\include` files, read from the compiler's own SyncTeX data (no other program).
- **Folders open and close** in the file list (asked for): click a folder to open or close it, remembered for each
  project; the folders of the open file stay open; one button closes them all. Folders come first, then files.
- **Build files hidden** (.aux, .log, .fls, .synctex.gz, .bbl …): the eye button shows them again.
- **Fixed: a click in the middle of a file name opened its menu** instead of the file (the menu button sat beside
  the name); the whole row now opens the file, long names end with "…".
- **Fixed: a double-clicked word disappeared** (the selection hid the text): the selection is see-through now.
- **LaTeX in colours** (asked for): commands, `\begin`/`\end` and their environment, `\item`, section titles,
  labels and references, maths (also display maths over several lines), braces and comments each in their own colour.
- **Completion like the online editors** (asked for): the list opens from the first letter after `\`, right under
  the cursor; Tab or Enter takes one. The usual commands come first and write everything: `\begin{itemize}` writes
  the list with its first `\item` and its `\end{itemize}`, `\begin{figure}` the figure with caption and label,
  `\section{}`, `\frac{}{}` … put the cursor where you type next.
- **`\end` and `\item` by themselves**: Enter after a `\begin{…}` line adds its `\end{…}` (unless it is already
  closed) and, in a list, the first `\item`; Enter after an `\item` starts the next one; Enter on an empty `\item`
  ends the items.
- **Spelling and grammar** (asked for): mistakes are underlined — red for spelling, orange for grammar, blue for
  style; click one to see what is wrong and pick a fix, add the word to your words or ignore that kind of remark.
  The LaTeX commands, maths, labels and comments are left out of the check. Only paragraphs that changed are checked
  again, a few seconds after typing stops. Editor settings: on/off, the language (found by itself by default) and
  the checking server (the public one by default; your own server's address keeps the text at home).
- Faster typing in long files (one measure of the text per change instead of two).
- Engine: `documents/synctex.py`, `documents/grammar.py`, routes `GET /api/v1/docs/latex/synctex/forward|inverse`,
  `POST /api/v1/docs/latex/check`; settings `latex_grammar`, `latex_grammar_language`, `latex_grammar_server`.
  Tests: `tests/test_latex_0316.py`.

## 0.31.5 — Linking LaTeX to a project works

- **Fixed: a LaTeX document could not be linked** (reported): *Link…* found only the LaTeX projects in Mona's own
  LaTeX folder, not those opened from elsewhere (a project folder in `~/github`, opened in the LaTeX panel). It now
  lists those too, and the recent presentations.
- **Work inside the project's folder is part of the project by itself**: a LaTeX document, presentation, poster or CAD
  part in the project's folder shows in *Linked work* as "in the project folder", without linking it, and its chat
  is in the project — an older chat of it joins the project the next time it is opened.
- If some kind of work cannot be listed, the reason goes to the engine's log instead of an empty list with no word.

## 0.31.4 — Imports up to 5 GB, work linked to a project, project colours and icons, a wider LaTeX PDF

- **No more "too large"** (asked for): importing a project, a LaTeX or presentation archive, a file given to a chat, a
  note's file, a CAD file or a PDF now takes anything up to **5 GB**. A big upload is written to disk as it arrives
  (in Mona's own data folder), never kept in memory, and removed once it is handled; an unpaired device cannot send
  one. A big import shows its progress.
- **Import a project from a .tar too** (.tar, .tar.gz, .tgz, .tar.xz) as well as a .zip, unpacked file by file. A
  failed import leaves no empty project behind.
- **Link work to a project** (asked for): on a project's page, *Linked work › Link…* lists your LaTeX documents,
  presentations, posters and abstracts, CAD parts and Code folders (or *A folder…*). Once linked, its chat (LaTeX,
  Poster, Presentations, CAD or Code) is in the project: it gets the project's instructions, knowledge and folder, and
  every chat of the project is told what else is linked and where, so Mona works with the whole project in view. A
  piece of work is linked to one project at a time; *Unlink* takes it out. Open any linked work from the list.
- **A project's own look** (asked for): *Edit project* has an icon (one of Mona's, or **Import a picture**, made into a
  small square icon kept with the project on every device), an **icon colour** and a **name colour**, shown in the
  sidebar, on the project's page and on its chats.
- **LaTeX: a wider PDF** (asked for): drag the PDF's left edge to make it wider; its old size is the smallest, and a
  double-click on the edge goes back to it. The width is remembered. Ctrl + wheel (or a touchpad pinch) zooms the PDF,
  beside the zoom buttons.
- **LaTeX: the PDF shows much sooner** (asked for): only the pages in view (and one screen around) are drawn, the rest
  as you scroll, and a new drawing (zoom, width, recompile) stops the old one instead of drawing every page each time.
- Engine: `engine/server.py` (`SpooledBody`, `body_source`), `project_links.py`, routes `GET`/`POST`/`DELETE
  /api/v1/projects/{id}/links`; project fields `icon`, `text_color`, `links`. Tests: `tests/test_projects_0314.py`.

## 0.31.3 — Astrophoto: take the stars out, edit the nebula, put them back

- **Remove the stars** (asked for), a new step right after the stretch: the stars are set aside, so Noise, Stars,
  Sharpen, Detail, Colour and Curves then work on the nebula alone, without blurring or bloating the stars.
- **Put the stars back**, the last step, when the nebula is done: their brightness, smaller stars, their colour, blended
  as screen (natural) or added, and *The stars alone* to check them.
- **Two ways to remove them** (How): Mona does it herself (stars found as points, never the filaments of a nebula, filled
  from what is around them), or a **star-removal program on the computer that runs Mona**, which does it better. *Best
  available* uses the program when there is one. Put a command-line one in `Astrophoto/.tools/` (kept by updates), or
  choose its place with *Choose a program*; it runs once for the preview and once at full size, then is kept. If it
  fails, Mona removes them herself and says why.
- **Mona does it too**: ask her to remove the stars, denoise the nebula and put the stars back (`astro_edit`).
- Engine: `astro/starless.py`, steps `starless` and `recombine` in `astro/process.py`; routes `GET`/`PUT
  /api/v1/astro/settings/stars`. Tests: `tests/test_starless_0313.py`, `tests/test_astro_ui_029.py`.

## 0.31.2 — Astrophoto: Undo is never missed

- **Fixed**: a click on Undo or Redo right after a change could be lost, or take back the step before it: two changes made
  close together were sometimes saved in the wrong order.

## 0.31.1 — Telescope: the USB button works in the Mona app

- **Fixed**: in the Mona app, *This computer's USB* did nothing: the app's web view has no window to choose a port. The
  button now connects through the app itself, and says what is wrong when it cannot (no port, no permission, an app that
  is too old, Mona not reached).
- **Fixed**: when the app was paired again, it did not lend its USB port until it was restarted.

## 0.31.0 — Telescope: point, follow, record and make mosaics from any device

**Linux only for now** (server, desktop app, and iPhone and iPad through the browser): Windows and macOS are not
supported by this release (README).

**Not yet tried on a real telescope**: tested on a simulated mount and a filmed planet. Make the first connection by
daylight, away from the Sun, with a hand on the power switch.

- **Astrophoto › Telescope** (asked for), for a NexStar 8SE and mounts with the same hand controller. Setup, permissions
  and what to do when something goes wrong: [docs/TELESCOPE.md](docs/TELESCOPE.md).
- **Connect** through the computer the USB cable goes to: the Mona app there (by itself), a Chromium browser, a small
  script on any other computer, or the server. iPhone and iPad then control it over the network: they cannot use the
  cable themselves.
- **Guided alignment**: place (location, address or coordinates), north and level, Done. One centred object makes it
  exact there, a second one everywhere, even when the base is not level.
- **Point**: what is up tonight, a map of the sky, names or coordinates, arrows that move while they are held, following
  the stars, the Moon, the Sun and planets. *Centre it* brings the object to the middle by watching the camera.
- **The Sun**: Mona keeps 15° away from it, on the way too, until you confirm a filter over the front.
- **Camera**: an iPhone on the eyepiece or a USB webcam-type camera, with the controls it allows, Automatic, a focus aid,
  lossless frames, and a rest before each recording. An iPad or a laptop sees and controls it, without a touch.
- **Recordings stay on the device.** Only the sharpest cut-outs are sent when you stack.
- **Projects**: runs of one planet are added up; every change makes a new version, earlier ones stay.
- **Mosaics** of the Moon, the Sun or a field: panels from your optics, pause, continue, take one again, join, or save the
  panels for other software.
- **Mona helps**: she sees the telescope's state and picture, finds targets, points (you confirm), centres, sets the
  camera, records, runs mosaics and stacks. Ask Mona on the page opens the telescope beside the chat.
- **Fixed**: on the stacking screen, a frame taken out right after the search could come back.
- Engine: `agent_hub/telescope/`, `astro/projects.py`, `astro/mosaic.py`; routes `/api/v1/astro/telescope`,
  `/api/v1/astro/projects`. Tests: `tests/test_telescope_031.py`, `tests/test_telescope_ui_031.py`.

## 0.30.1 — Planetary stacking you can watch, correct and check

**Linux only for now** (server, desktop app, and iPhone and iPad through the browser): Windows and macOS are not
supported by this release (README).

- **Fixed: "the planet was not found whole in any frame (it touches the edge of the frame)"** when it was not at the
  edge. A glow on one side, a bright line at the border or a text in the picture was taken for the planet. Mona now
  compares every bright object with the sky around it, and follows the planet from frame to frame.
- **Fixed: videos of a phone held upright** were read scrambled, and an uneven frame rate could repeat or drop frames.
- **Stack a planet video now opens its own screen** (asked for):
  - The video plays while Mona looks for the planet: a circle on what she follows, the square she cuts out, and where
    it has been. **Pause, stop, one frame back or forward**, and a speed (the video's own, slower, faster, fastest).
  - A **timeline** shows how sharp each frame is and which ones are in the stack; click it to go to any frame.
  - Paused on any frame, **drag the corners** to change the size of the square, or drag the square onto the planet.
  - **Draw around the planet** to show it to Mona. She then goes on from there, or searches the whole video with it.
    It also works on a part of the Moon, where nothing stands out: she follows its look.
  - Zoom (wheel, pinch, or on the planet) and brighten, to see a faint planet. Neither changes the stack.
  - **Frames**: all the cut-outs, sharpest first, blurriest first or in order. See one large, take it out, put it back
    (Shift for several). The share of sharpest frames kept applies at once.
  - **Stack** uses exactly the frames left in. The screen stays open afterwards, to change something and stack again.
  - Several videos: one tab each, stacked apart or into one picture. *Stack without checking* does it all as before.
  - Open stackings are on the Astrophoto page, on every device, until closed (or two days without use).
- When nothing is found, the message says in how many frames nothing stood out and in how many it was cut.
- Engine: `agent_hub/astro/tracker.py` (reading any frame, finding, following), `agent_hub/astro/studio.py` (sessions),
  routes `/api/v1/astro/sessions` (docs/API.md).
- Tests: `tests/test_studio_0301.py`, `tests/test_studio_ui_0301.py`.

## 0.30.0 — Planetary stacking: from a video of a planet to one sharp picture

**Linux only for now** (server, desktop app, and iPhone and iPad through the browser): Windows and macOS are not
supported by this release (README).

- **Stack a planet video** (asked for), on the Astrophoto page: a video of a planet, the Moon or the Sun becomes one
  sharp picture, **whether the telescope tracked or not**. The planet may wander, jump or cross the whole frame.
- How it works:
  1. Mona finds the planet in every frame: the largest bright object, not a moon or a hot pixel. Frames where the
     edge cuts it are left out.
  2. She ranks the frames by sharpness and keeps the best ones (you choose how many).
  3. She makes a reference from the very best frames, then aligns every frame on it, first as a whole and then
     **piece by piece** on a grid of small boxes, which undoes the wobble of the air.
  4. Each part of the picture takes most from the frames that were sharpest **there**.
  5. Red and blue are aligned on green, which fixes the colour fringes of a planet low in the sky.
- **Settings you can play with**: share of sharpest frames kept, alignment box size, how much the sharpest frames
  win, multi-point alignment on or off, local weighting, colour alignment. Under *More settings*: the edge of the
  planet, the space around it, how many frames to read, one frame out of N, and a colour sensor's raw pattern.
- **Videos**: SER (8- or 16-bit, colour, raw colour sensor), AVI, MP4, MOV, MKV and more, or a folder of pictures.
  Send videos from this device (in parts, so big files work from the phone too) or pick **a folder on the server**:
  each video gives its own picture, or all of them one picture together.
- It runs in the background, one stacking at a time, with its progress and a Stop button. When it is done, a notice
  opens the picture. It joins Astrophoto with a note (frames kept, frames cut by the edge, planet size) and its full
  report (`stack_report.json`).
- **Detail** (new step in the editor, for planets, the Moon and the Sun): sharpening by size, from the finest detail
  (1 px) to the coarsest (16 px), and the noise of the finest layer. A new stack starts with Detail already on, so you
  only adjust the sliders. Like every step, it never changes the stack itself.
- **On the command line**: `mona-stack jupiter.ser`, or a folder, with the same settings (`--keep`, `--box`,
  `--no-local`, `--together`, `--sharpen` …). It writes the 16-bit stack, a sharpened PNG and the report.
- **Mona's tool** `astro_stack`: "stack the videos of last night in ~/Videos/Jupiter". She stacks them, shows the
  picture beside the chat and says what she found.
- In normal view a small picture (a planet) now fills the stage.
- Fix: a message already sent could come back in the message box when the page was reloaded right after sending.
  An open chat's draft now comes back once the chat is loaded, and never when it is the message sent last.
- Engine: `agent_hub/astro/planetary.py` (numpy; ffmpeg reads videos other than SER), routes `/api/v1/astro/stack`,
  `/jobs`, `/videos` (docs/API.md).
- Tests: `tests/test_planetary_030.py` (a made-up planet crossing an untracked field, with seeing),
  `tests/test_planetary_ui_030.py`.

## 0.29.0 — Astrophoto: your sky pictures, from the telescope to the finished image

**Linux only for now** (server, desktop app, and iPhone and iPad through the browser): Windows and macOS are not
supported by this release (README).

- **Astrophoto** (asked for), in the sidebar under Create, with a Saturn icon: your sky pictures as cards with their
  preview. Import the stacked TIFF your telescope saved at the end of the night (or a FITS, PNG or JPEG) with the button
  or by dropping it on the page. Big files are sent in parts, so it works from the phone too.
- **The picture itself is never changed**: only its settings are, so every change can be undone (Undo, Redo, on every
  device). Moving one slider for a while counts as one step to undo. A new picture starts only stretched, so you see it.
- **The editing steps**, each with a switch and a few sliders, always in the right order:
  - **Framing**: turn, mirror, crop with handles and proportions (free, 1:1, 4:5, 3:2, 16:9).
  - **Background gradient**: removes light pollution, moonlight and vignetting.
  - **Colour calibration**: a neutral grey sky and a white balance taken from the stars.
  - **Stretch**: automatic, or arcsinh (keeps the colour of the stars).
  - **Noise**: brightness and colour noise, stronger in the dark sky than on the object.
  - **Stars**: makes them smaller, without dark rings.
  - **Sharpen**: only the bright parts, so the sky's noise stays down.
  - **Colour**: saturation, vibrance, hue, temperature, tint, removing green. The sky stays grey.
  - **Curves**: black and white points, brightness, contrast, shadows, highlights, and a curve for all colours or
    each one (drag the points).
- **Automatic**: gradient, calibration, stretch, noise and colour in one click, a good start to adjust from.
- **Looking closely**: the histogram, **Before** (the picture only made visible), and **1:1** (or double-click a
  spot) shows that part at full size, exactly as the export will be. Drag to move around.
- **Export**: TIFF 16-bit or 32-bit, PNG 16-bit or 8-bit, JPEG, or FITS, at full size, saved by Mona where you choose.
- **Ask Mona**: the box under the steps (or *Ask Mona* at the top) opens the picture beside a chat. Mona looks at it,
  changes the settings, looks at the result again and says what she did. The editor follows live, and the notice
  has an Undo button. Beside any chat: **+ › Sky picture**.
- **Mona's tools**: `astro_list`, `astro_look` (the settings, numbers such as sky level, colour, noise and clipping,
  the picture, or a part at full size), `astro_edit` (only the settings that change, the automatic start, undo) and
  `astro_import` (a picture file from the chat's folder).
- FITS frames: 2 or 3 axes, any number type, the row order, and frames from a colour sensor (their Bayer pattern)
  joined into colour.
- Each picture has a note (telescope, date, sky …), and can be renamed, duplicated or deleted (to the folder's trash).
- **Nothing to install by hand**: the Update button installs what the editor needs (numpy, tifffile), on the server
  in Docker as on the desktop.
- Engine: `agent_hub/astro/` (imageio, process, library), routes under `/api/v1/astro` (docs/API.md), desk tab kind
  `astro`.
- Tests: `tests/test_astro_029.py`, `tests/test_astro_ui_029.py`.
- Coming next: connecting the telescope over its Wi-Fi so the night's pictures arrive here by themselves, and
  planning what to point at from your place and the time.

## 0.28.0 — Purrsuit: learn a subject with Mona as a tutor

**Linux only for now** (server, desktop app, and iPhone and iPad through the browser): Windows and macOS are not
supported by this release (README).

- **Purrsuit** (asked for), in the sidebar under Purrview: type what you want to understand, with the same message box
  as a chat (you choose the model, its version and effort). Mona first finds what you already know with a few quick
  questions, then draws the **lesson map** from there to your goal (each idea after the ones it needs), then teaches
  **one step of reasoning at a time**: you predict the next move, she explains it, then checks it. When you are stuck
  you get the smallest hint, never the whole answer; a wrong answer sends her back to the idea that was missing.
- **In a lesson**: the map beside it (mastered, now, ready, later), quizzes graded at once, predictions and open
  answers in a box, and the progress in the top bar. Answered quizzes stay answered on every device.
- **Curves you move**: several formulas on the same axes, a slider for each important parameter, a play button that
  sweeps one so you see every curve change together, the values under the pointer, and *Ask Mona about this* with the
  values you set. Formulas are read by Mona's own small parser — nothing from a reply ever runs as code in the page.
- **Animations** (Manim): Mona writes a scene and the engine renders it by itself, then it plays in the lesson on the
  PC, the iPhone or the iPad. A scene is checked before it runs (only a scene: manim, numpy, math and random; no files,
  no processes, no network) and has a time limit. A scene that fails goes back to Mona with the error, and she sends
  the corrected one (twice at most).
- **Nothing to install by hand**: after the Update, Mona installs Manim by herself in her own folder (a few minutes,
  once). Its two compiled parts are now built by the release itself with their libraries inside and published with
  it, checked against the release's checksums, so nothing is compiled on your computer and no command is needed — on
  the server in Docker as on the desktop. Settings › General › Purrsuit shows whether it is ready, the quality, and a
  button to try again.
- **Your knowledge**: what you established in a lesson is kept — short statements and the reasoning that joins them —
  as plain files (`learn/ideas.jsonl`, `learn/links.jsonl` in Mona's data folder). Later lessons are told what you
  already know and build on it. The *Your knowledge* page shows them as a graph and a list; correct or forget one.
- **Learn this** (asked for): in any chat (top bar, the chat's menu, and under each reply), one click opens Purrsuit on
  what you were working on, with that conversation as its starting point and the chat's model. The lesson links back.
- **Practise**: a session of problems on what a lesson established, a little harder after each success.
- Lessons are chats in learn mode, so they sync, run on the server, use your agents and research sources, and are found
  by the chat search; they are listed on Purrsuit's page rather than among the sidebar's chats.
- Docker: the *Update* button is enough. A later image rebuild also adds `dvisvgm`, which typesets formulas inside
  animation videos with LaTeX; until then those formulas are drawn as text (formulas in the lesson and on the curves
  are typeset either way).
- Release: a new job builds pycairo and manimpango for Python 3.10 to 3.14 (Linux, x86-64) and ships them.
- Engine: `agent_hub/learn/` (blocks, tutor, record, anim, service); routes under `/api/v1/learn` (docs/API.md).
- Tests: `tests/test_purrsuit_028.py`.

## 0.27.3 — Terminals show max@mona

- In Docker, Mona's terminals now show `max@mona` instead of `agenthub@<random letters>`: the user inside the
  container is called max (same number and same home folder, so the data on the volume stays as it is) and the
  container is called mona.
- A chat's folder shows as `mona/<chat>` in the prompt instead of the long path of Mona's data folder (your own
  ~/.bashrc is still read first).
- Needs one rebuild of the image (`install.sh --docker`); the Update button alone keeps the old names.

## 0.27.2 — Several terminals side by side, each computer in its own colour; project chats on their project's page

**Linux only for now** (server, desktop app, and iPhone and iPad through the browser): Windows and macOS are not
supported by this release (README).

- **A project's chats are on its page only** (asked for): the sidebar's *Chats* lists the chats that belong to no
  project. A search still finds every chat.
- **Several terminals, up to three side by side** (asked for): the terminal button in the terminals' tab bar opens
  another one; *Side by side* shows one, two or three next to each other (never more, so they stay readable). The one
  you click is in front. On a phone they are one at a time, as tabs, with the extra keys (Esc, Tab, Ctrl C …) below.
- **Each computer in its own colour** (asked for): Mona reads the prompt (`user@computer`) of every terminal. The
  computer where Mona runs keeps the normal colours; every other one you reach with ssh gets its own colour — a band at
  the top, a light tint, a badge with `user@computer`, and its tab underlined — the same colour in every terminal and
  every time. Tabs are named after the computer they are on.
- **Mona and the terminals:** she reads any of them (`terminal_read`, by its name such as `max@selene`), is told
  which ones are open, and types a command in one (`terminal_run`) only after you allow it on a card that names the
  terminal and says when it is connected to another computer.
- **ssh in the Docker image:** the image now has the ssh client (`openssh-client`), so the terminals of Mona on a
  server can reach your other computers. This needs the image to be built again once: `install.sh --docker` (the
  *Update* button alone keeps the old image). Your ssh keys and `~/.ssh/config` live in Mona's home on the volume
  (`ssh-keygen` in a Mona terminal makes one; add its `.pub` to the other computer's `~/.ssh/authorized_keys`).
- Tests: `tests/test_terminals_0272.py`.

## 0.27.1 — A project's message box is the chat's own

**Linux only for now** (server, desktop app, and iPhone and iPad through the browser): Windows and macOS are not
supported by this release (README).

- **The message box on a project's page is the same as in a chat** (asked for): **+** (files, agents, full access,
  context), **Brainstorm**, the agents, **Chat · Code**, the **model with its effort**, the voice and Send. You choose
  the model before the first message; the chat starts in the project with it and opens once sent. Files attached
  there go with the first message, and what you type stays when you leave the page.
- Tests: `tests/test_mona_027.py` checks the project's message box part by part.

## 0.27.0 — Calmer chats: projects first, a message box like Claude's, files beside the chat, context and compacting, GitHub from Settings

**Linux only for now** (server, desktop app, and iPhone and iPad through the browser): Windows and macOS are not
supported by this release (README).

- **The chat stays at its end.** When a reply finishes, the page no longer jumps back to the top: it follows the
  newest text while you are at the bottom (also while pictures and previews grow), and leaves you where you are once
  you scroll up to read. Only new messages are added; the chat is no longer redrawn from the top.
- **Projects first, then your chats.** The sidebar lists your projects (each one opens its own page), then all your
  chats, newest first, with their project in small letters. Redrawing the list keeps its place.
- **A project page like Claude's.** A message box that starts a chat in the project (with brainstorming), the
  project's chats below it, and on the right what Mona knows: the folder (*Change…*, *Open in Code*), the instructions
  for every chat, the playbooks, templates and values.
- **A folder when the project is made.** *New project* asks for the name, the folder (typed or chosen) and the
  instructions at once; *Edit project* has the same folder chooser.
- **Chat · Code inside a project.** In a chat whose project has a folder, the message box has a small *Chat · Code*
  switch: *Code* opens the folder in the editor with **the same chat** beside it, *Chat* goes back. In Code your
  projects stay in the sidebar. (Chat is the conversation; Code is the editor, files, terminal and the changes to accept
  or reject — both on the same work.)
- **The message box reads like Claude's.** The text, then one quiet row: **+** (files, the active scan, agents, full
  access, context), **Brainstorm** (a toggle, now in the bar), the agents; on the right how full the context is, the
  model with its effort, the voice and Send. The octopus (full access) moved into **+** and shows in the bar only while
  it is on.
- **How full the context is, and compacting.** A small ring beside the model shows the share of the context used,
  as the agent reports it (Claude Code and Codex, at every model call). Click it — or type `/context` — for the
  details. **Compact now** (or `/compact`) asks Mona for a complete summary; she continues from it with a fresh
  context, and can first bring the project's notes file up to date without contradicting it. Nothing in the chat is
  deleted.
- **Files open beside the chat, as tabs.** A file a reply makes (Markdown, code, PDF, pictures …) opens in the panel on
  the right instead of inside the chat; each file is a tab you can switch to or close. The cards under the reply open
  them again.
- **Fewer notices.** Plain confirmations of what you just did and can see (*Saved*, *Copied*, *New note …*) are no
  longer shown; errors, warnings and what you could not see still are. *Settings › General › Notifications › Show
  confirmations* brings them back.
- **What you type stays.** A message you were writing, and any unsaved text field of a page, is still there when you
  come back from another page or chat (on this device).
- **Settings closes.** A cross where the gear always is, `Esc` or `Ctrl+,` take you back to where you were.
- **No more buttons on top of each other.** Top-bar buttons with a name (*Mona*, *Print…* on the Workshop page) were
  squeezed to an icon's width and their names were drawn over the next button. Every top bar now gives a named button
  its width, and shows the buttons as icons when they do not fit. The same buttons stay in the same places: back arrow
  first, … More, then the gear, then the window buttons.
- **Deleting a part works.** *Delete* in the Workshop's list did nothing; it deletes the part now, and the part's
  *File* menu has *Delete this part…*.
- **GitHub from Settings.** *Settings › GitHub* installs the GitHub CLI in your home folder (no administrator rights;
  on a server in Docker it stays on the volume, so updates keep it), signs you in with a one-time code typed at
  github.com/login/device from any device, lets git use the sign-in and gives your commits a name and GitHub's private
  address. The agents can then push, open pull requests and publish releases. The server installer asks *now or
  later?* (`--github`, `--no-github`), and `agent-hub github setup` does it in a terminal. The agents were told
  "gh is not installed" even when it was: Mona now checks at start.
- **More than one Claude or ChatGPT account.** *Settings › AI accounts › More accounts*: add another account (work,
  personal …). Each one signs in on its own, keeps its own usage ring and works in parallel with the others; switch
  between them in the message box like a model. Its sessions are its own.
- What *Review changes* is (unchanged): in a project whose folder is a git repository, each chat works on its own
  branch (a worktree). *Review changes* commits that branch, brings in the main branch, runs your CI and shows the
  diff, with *Merge* (when CI is green), *Open PR*, *Keep working* or *Discard*.
- Tests: `tests/test_mona_027.py`.

## 0.26.2 — The Workshop works: slicer, new parts, Mona draws, Apple Pencil

**Linux only for now** (server, desktop app, and iPhone and iPad through the browser): Windows and macOS are not
supported by this release (README).

- **The slicer is really installed, also on the server.** *Install the slicer* seemed to do nothing: the newest version of
  the slicer hides its printer settings from other programs, needs a newer Linux than the Docker image had, and refused
  the options Mona gave it. Mona now installs one version she was tested with (2.4.2, checked with its checksum), slices
  a small cube with it before she says *ready*, and says why when it does not work. **The Docker image has the slicer in
  it** (its base is now Debian 13), so a print can be prepared and started from the phone or the iPad. Without Docker,
  `install.sh` installs it. On a server: `agent-hub slicer status | install | test`.
- **Update the image once.** The new slicer needs the new image, which the *Update* button cannot bring: run `install.sh
  --docker` again. It keeps your folder, port, address, chats and settings. (Python environments you made on the Code page
  of a server in Docker have to be made again: the image has a newer Python.)
- **New part opens, and stays open.** The start screen was drawn over it again after half a second. The same mistake is
  gone from the PDF page. In windows without 3D graphics the part opens too, and Mona's desktop app now shows 3D on PCs
  where its web view had refused to.
- **Old messages no longer come back.** Every page that was opened received the last events once more: "print paused"
  popped up again and again, and pages were redrawn for nothing.
- **Mona draws on the board.** Ask for a drawing, a diagram or a correction, and it appears on the board beside the chat,
  stroke by stroke, in colours that fit light and dark. Undo takes it back; each stroke can be moved, recoloured and
  erased. She sees the result and corrects it. *Ask Mona* works on an empty board too.
- **Apple Pencil on the board and in sketches of parts.** The pencil draws while the hand rests on the glass, a finger moves
  and zooms, strokes are not lost to the handwriting feature of the iPad, and two taps open a text. In a sketch a stroke
  makes a line, a rectangle or a circle; taps select several lines; *Stop the line* and *Close the shape* are buttons (they
  were keys only). On a tablet the sketch has the whole width, and *Done* is always in view.
- **One way to start with Mona:** *Describe it to Mona* is gone from the Workshop, *Model with Mona* does the same.
- Printing: parts of certain sizes (a block of 10 × 10 × 8 mm, for example) were refused by the slicer as unreadable;
  they are sliced now. Where the slicer puts its tower for changing colours over the edge of the plate, Mona lays out the
  parts and the tower herself. Copies of a model that does not stand at height zero stand on the plate. Warnings in plain words; a model of one colour is turned for the best print when asked; the answer says when a
  model of several colours was not turned.
- Tests: `tests/test_fixes_0262.py`; on GitHub the Docker image is now built and has to slice a real model.

## 0.26.1 — No other names in the Workshop

**Linux only for now** (server, desktop app, and iPhone and iPad through the browser): Windows and macOS are not
supported by this release (README).

- The Printers page, its set-up windows and the settings no longer name other products: *Printer account*, *Install the
  slicer*. What they do is unchanged; the guide ([docs/WORKSHOP.md](docs/WORKSHOP.md)) says which ones work.

## 0.26.0 — The Workshop: 3D models with live sliders, your printers, live apps, a terminal and boards beside the chat

**Linux only for now** (server, desktop app, and iPhone and iPad through the browser): Windows and macOS are not
supported by this release (README).

- **Beside the chat.** The new panel button (top right of a chat) opens 3D models, live apps, boards, terminals and your
  printers next to the conversation, in tabs, the same on every device. Mona opens them when she makes something; you
  open them with **+**. Drag the edge to resize; on the phone the panel takes the whole page, and its first button leads back.
- **3D models while you talk.** Ask for a model and it appears beside the chat, in its colours, with **sliders** for its
  sizes and options: move one and the model changes at once. *Reset*, *Reset all*, the source, versions (*‹ Version 2 ›*,
  go back to one), export to STL and 3MF. Mona knows what you moved ("what did I change?"). These *shape models* are
  small scripts in the OpenSCAD language, built by Mona's own interpreter on the Manifold kernel, in the page and on
  the engine; exact parts (the CAD page of 0.25) open there too, their variables as sliders.
- **Drop a 3D file into a chat** (STL, STEP, 3MF, OBJ, .scad): it opens beside it, ready to be changed and printed.
- **The Workshop** (sidebar › Create) holds the models (the CAD page, with everything it had), **Printers** and **Print
  files**.
- **All your Bambu Lab printers on one page**, on the network and from several accounts at once: state, progress, layers,
  time left, temperatures, camera, filaments, alerts; light, speed, pause, resume, stop. Accounts sign in with the code
  that Bambu Lab sends by e-mail (Mona never asks for the password); access codes stay on the computer where Mona runs.
  *What a printer allows:* with current firmware, control and starting prints need the printer on your network with
  *LAN only mode* and *Developer mode*; through an account Mona watches only, without the camera. Mona says so on the card.
- **Slice and print**, from a model (*Print…*) or by telling Mona: quality, infill, supports, brim, copies, plate, a loaded
  filament for each colour, then the time and grams, then *Start*. OrcaSlicer does the slicing on the computer where
  Mona runs (one click installs it) or in the desktop app of a computer connected to a server. A print that Mona starts,
  continues or stops waits for your tap (Settings › General › 3D printing). Printers with several nozzles are watched
  and controlled, not sliced for. A notification says when a print finishes, stops or pauses.
- **Live apps.** Ask for a small program (a game, a simulation, a tool): it runs beside the chat, reloads as Mona changes
  it, keeps its versions and what it saved, and its errors have *Ask Mona to fix it*. It runs in a closed frame, without
  access to Mona, your files or the internet.
- **A terminal** below the chat, on the computer where Mona runs. Mona reads it when you ask her about it, and can run a
  command in it.
- **Boards** (sidebar, or beside a chat): handwriting with pen pressure while your hand rests on the glass, highlighter,
  shapes, text, formulas (`$…$`), pictures, on a sheet without edges; saved by itself, merged when two devices draw at
  once. *To a note* and *To the to-do list* turn handwriting into text you check first; *To a 3D model* builds what you
  sketched; or tell Mona in the chat.
- **What Mona is doing, live.** Next to the cat: the current step, what she says about it, and a clock; the arrow shows
  every step with its command, change or result. Above each finished reply the same list stays, folded (*Ran 2 scripts ·
  5 steps*).
- **Calmer to look at.** The sidebar scrolls as one, pages sit in two short columns, search is next to *New chat*, chats show
  how old they are; replies have more air, and their model, tokens and time appear when you point at them.
- For those who run Mona on a server: the Docker image has the libraries of the slicer and ffmpeg (cameras of the X and H
  series); without Docker, the Printers page says what is missing.
- Tests: `tests/test_desk_026.py`, `tests/test_desk_ui_026.py` (with a pretend printer and a pretend slicer).

## 0.25.0 — CAD: parts on every device, built with Mona

**Linux only for now** (server, desktop app, and iPhone and iPad through the browser): Windows and macOS are not
supported by this release (README).

- **A CAD page** (sidebar › Create › CAD). A part is a recipe of features — sketches, extrude, revolve, holes,
  fillets, chamfers, shell, boxes, cylinders, spheres, patterns, mirror, move, combine, loft, imported STEP or STL —
  kept in `<default folder>/CAD/<part>/model.json`. Each device builds the 3D part itself (a geometry kernel in the
  page, about 23 MB, downloaded once and kept), so the phone, the tablet, the laptop and the PC show the same part,
  and the server does no heavy work.
- **Parametric.** Variables with formulas in every value (`wall * 2`, `len / 2 + 3 mm`); a feature list with
  rollback, suppress, reorder and rename; properties that rebuild the part as you type; undo and redo; several parts in
  one project.
- **Sketches** on the top, front or right plane, with an offset, or on a flat face of the part (double-tap it): line
  chains, rectangles, circles, arcs, slots, polygons, points, construction lines; snapping to points (coincident),
  level and upright lines (horizontal, vertical) and round values; constraints — parallel, perpendicular, equal,
  tangent, concentric, midpoint, symmetric, fix — and dimensions, with the degrees of freedom left.
- **Holes** by size (M1.6 to M12, clearance, close, loose or tap drill), through or to a depth, with a counterbore or a
  countersink. **Edges and faces** picked in the view, or described (all vertical edges, the top face …) so they
  follow size changes.
- **The 3D view** turns, moves and zooms with the mouse, a pen or fingers; standard views (keys 1, 2, 3, 0), fit,
  section view, measuring between two points.
- **Export** STEP, STL and OBJ (all parts or one), or the whole project as a .zip — through Mona's own Save. Import
  STEP and STL files, a model, or a project.
- **Mona builds parts.** *Describe it to Mona* or *From a sketch or photo* on the start screen (or the camera button
  in the Mona pane): Mona reads the picture of your hand sketch, puts the main sizes in variables, builds the part,
  checks the result in the views the page writes for her (`build/`), and says what she had to guess. In a part, ask
  for any change; a feature that fails has *Ask Mona to fix it*. The format is explained to her in
  `<default folder>/CAD/README.md`.
- **In sync**: a change made by Mona or on another device appears within seconds; changes made offline wait in the
  outbox and are sent when the server answers.
- Tests: `tests/test_cad_025.py`.

## 0.24.0 — You choose the model, agents you can see, one clear layout, and work that goes on offline

**Linux only for now** (server, desktop app, and iPhone and iPad through the browser): Windows and macOS are not
supported by this release (README).

- **Pi and Auto are gone.** Mona never chooses a model by itself any more: no Auto, no routing profiles, no Pi (removed
  from the app, the engine, the server installer and the Docker image; running the server installer again removes the
  Pi that earlier versions installed). Purrview never used them and is unchanged. A chat that was on Auto or Pi uses
  your default model (Settings › Models & usage), else the first signed-in agent.
- **Model, version and effort in the message box.** The model pill lists Claude Code, Codex, your API accounts and
  local models; under Claude Code and Codex, their versions (Opus, Sonnet, Haiku, or any model name you type — kept for
  next time). The effort pill sets how hard the model thinks (low … max, or the model's default). New chats start with
  the choices of Settings › Models & usage.
- **Specialist agents, clear and easy to add.** Searcher, Reader, Writer, Synthesist, Reviewer (the research crew,
  with what Purrview taught them), Planner and Coder — each with its own mark. The **Agents** button next to the model
  picks the ones that work on the request; with none picked, all are available and the model decides which help, one
  or several (as parallel sub-agents when the agent can run them). `@reviewer` in a message asks one agent for that
  message only. The new **Agents** page (sidebar) explains this in three steps, creates an agent with a form (name,
  mark, what it is for, instructions — or *Write it with Mona*), and imports agents from a file (.md as used by
  Claude Code and most agent collections, .txt, .json, .zip), a GitHub link to a file, a folder or a whole repository,
  or pasted text. Built-in agents can be changed and reset.
- **Chat · Code** at the top left, like Claude: Code shows your folders in the sidebar and opens the Code page;
  Chat brings back where you were (Ctrl+.).
- **A calmer sidebar**: New chat, Agents, then the pages in two groups that fold — *Organise* (Calendar, To-do, Notes,
  Email, Purrview) and *Create* (LaTeX, PDF, Presentations, Posters) — then your chats. Settings: *Routing & usage*
  became *Models & usage*; Claude Code and Codex moved to AI accounts; worktrees and GitHub to Code.
- **One start screen for every page that makes things**, in the spirit of Posters: the ways to start at the top, then
  every project as a card with a preview — the first page of a LaTeX PDF (or its text), the first slide of a
  presentation, the files, languages and git branch of a code folder, the text, first PDF page or picture of a note —
  searchable and sortable. Code, LaTeX, PDF, Notes and Presentations.
- **LaTeX has its own page again**, apart from Code.
- **A PDF page**: merge, split, extract, delete or reorder pages, rotate, reverse, compress, protect, unlock, title and
  author, pages to pictures, the text, pictures to PDF — without making a note. Results are new files beside the
  originals (or the file itself when you say so); Download asks where to save. A file of Notes goes there with
  *Open on the PDF page*.
- **Default folder** (Settings › General › Files): new LaTeX projects, presentations, posters and PDFs go there first,
  and the app window's Save dialogs open there. The *New* dialogs of LaTeX, Presentations and Code ask where, with the
  default folder already filled in.
- **The Linux app draws its own window**: no system title bar; minimise, maximise and close sit at the right of each
  page's top bar, an empty part of a top bar moves the window (double-click maximises), the border resizes it.
  `MONA_SYSTEM_FRAMES=1` brings the system frame back.
- **Work offline on a server's devices.** When the server cannot be reached (no Wi-Fi while travelling), the
  laptop, the phone and the browser keep what they opened: notes, tasks, events, chats, documents and files. Changes
  made meanwhile — notes, tasks, events, LaTeX and code files, presentations, abstracts, a chat's model — are kept in
  an outbox on the device and sent by themselves, in order, as soon as the server answers; a small bar in the sidebar
  shows *Syncing 2 of 5* while you keep working. A note changed on both sides becomes two notes; a file changed on both
  sides asks which version to keep. The app window now opens offline too (the pages are kept like on the phone).
- Phones and tablets: every new page and dialog fits a phone and an iPad in both orientations.
- Tests: `tests/test_mona_024.py`.

## 0.23.2 — A workspace that works, fonts that come with Mona, phones and tablets both ways

**Linux only for now** (server, desktop app, and iPhone and iPad through the browser): Windows and macOS are not
supported by this release (README).

- **Presentations, Posters and LaTeX no longer collapse when a panel is hidden.** Hiding the slide list squeezed the
  slide and its ribbon into a strip 0 px wide; hiding the file list made the LaTeX editor vanish. Every panel now has
  its own column, and the side panels take at most their share of a smaller window, so the page in the middle keeps
  room. Panels hidden by that bug are shown again once after the update.
- **The LaTeX live PDF**: its switch now says "PDF", and the PDF is beside the source again (it was hidden by a
  switch you could not see behind the crowded header). A compilation always ends: one that cannot run says why, a
  TeX run that prints nothing for 3 minutes or runs longer than 15 is stopped with its last lines, instead of
  "Compiling…" for ever.
- **Headers never draw buttons over each other**: when a header is too narrow the secondary buttons show their icon
  only (the name as a tooltip), what still does not fit scrolls sideways, the document's name stays readable and the
  main action (Recompile, Present) comes first on a phone.
- **62 document font families come with Mona**, so nothing has to be added: stand-ins of the same widths for Times
  New Roman, Arial, Helvetica, Courier New, Calibri, Cambria, Georgia, Palatino, Book Antiqua, Bookman, Century
  Schoolbook, Avant Garde and Computer Modern, and the fonts journals and theses use (STIX Two, EB Garamond, Charis
  SIL, Latin Modern, TeX Gyre, Source Serif and Sans, Noto, IBM Plex, Libre Baskerville, Crimson Pro, Lora,
  Merriweather …) besides Inter, Roboto, Open Sans, Lato, Montserrat and more. They are in the wheel, so a server
  updated with the Update button (Docker included) has them at once. A font of the same style for one that cannot be
  shipped (Garamond, Minion, Segoe UI …) is called "similar", without a warning.
- **Phones and tablets, in both orientations and when turned**: a phone held sideways gets the phone layout (the
  menu as a drawer, the page the whole width); an iPad held upright has the menu as a drawer too and the editors with
  their panels (LaTeX with its live PDF beside the source); turning the device closes the editors' side panels on a
  phone and brings back the ones you had open on a tablet or computer.
- Tests: `tests/test_workspace_0232.py` (every panel combination at the size of the report, every page on iPhone and
  iPad sizes both ways and turned, the fonts with only DejaVu installed, compilations that break or hang).

## 0.23.1 — Release notes for everything since 0.21.3

0.22.0 was never released on its own: it went out inside 0.23.0, whose release page listed only the 0.23.0
changes. This release carries the complete list, and from now on a release page lists every version merged since the
previous release. One change in the app: in Presentations, Posters and Abstract, pop-ups and notices (such as a
missing font) come up at the bottom of the window, no longer over the ribbon's buttons.

**Since 0.21.3 (0.22.0 and 0.23.0):**

- **Scientific Graphics** in Presentations and Posters: 103 symbols (filled and outline), 48 surface frames by
  material and face, the (111) salt terminations and Ag⁺ sputtering included, ready-made blocks and pages; a
  surface frame is the lattice with an empty box for the scan, its label and settings, and survives save, reopen,
  duplicate and .zip.
- **A design studio** in both editors: groups, layers, align and distribute, drawing point by point and editing
  nodes, crop, flip, masks and filters for pictures, SVG templates uploaded and any page saved as a template.
- **The asset library**: the kit, Create Asset, Edit (a copy by default, Keep original to change it), import and
  export of bundles.
- **The scientific palette** pinned in the colour favourites (Copper RT nc-AFM, Cobalt LT nc-AFM, Tide STM, Fern
  deposition, Mulberry heating, Iris sputtering), with an optional theme, separate from the interface themes.
- **The page and its PDF in the same font**: the editors and the exports use the font files of the computer running
  Mona; a missing font is named, File › Document fonts… adds one; docs/EXPORTS.md lists what each export keeps.
- **AI accounts**: Gemini fixed, and xAI, Groq, Together, Fireworks, Cerebras and Perplexity added; Find models and
  several models per account, selectable everywhere.
- **LaTeX out of the box**: the installers and the first start install it where it is missing; Settings › Code ›
  LaTeX has one button with progress.
- **One Update button** updates the server and the app window together.
- **Notes**: dictation (the chat bar's microphone, Ctrl+Space, hold F11), Notes → prompt sent to a new or existing
  chat or project with the model you choose, pictures in notes.
- **Photos of paper**: handwritten notes become a note, a handwritten to-do list becomes tasks, a sketch is redrawn
  as a clean drawing (by the model, or without AI); the photo is deleted as soon as it has been read.

## 0.23.0 — Photos of paper, and pictures in notes

- **A photo of handwritten notes becomes a note.** In Notes, the camera button (beside New, and the picture button
  of an open note): on a phone the camera opens; a model that reads pictures (Claude, Codex, Pi, an API account
  with OpenAI, Anthropic or Gemini, or a local vision model; Auto, or the one you choose once) writes the page as
  Markdown — headings, lists, formulas, words it could not read marked [?] — for you to check, then as a new note or
  into the open one. Drawings on the page become clean SVG pictures in their place.
- **A photo of a handwritten to-do list becomes tasks**, with the list named in its heading (or the open list),
  ticked items done, dates, priorities and subtasks; untick or correct before they are added.
- **A sketch is redrawn cleanly**: by the model as a tidy vector drawing, or without AI on the computer where Mona
  runs (the paper, its squares and shadows left out, the strokes smoothed). Kept as SVG, sharp at any size.
- **The photos are not kept.** The phone sends a smaller copy; the engine keeps it in memory or, for Claude Code,
  Codex and Pi, in a private temporary folder, and deletes it as soon as the model has read it, with the agent's
  own record of that session. Results are read once and forgotten; leftovers after a crash go at the next start.
- **Pictures in notes**: take a photo or add pictures to a Markdown note; they are made upright and at most
  2400 px, shown in Preview, and deleted a day after they leave the note (all of them with the note).

## 0.22.0 — Scientific Graphics, a design studio, and the page and its PDF in the same font

- **Scientific Graphics** in Presentations and Posters (ribbon, right-click menu, Ctrl+Shift+G with nothing
  selected): 103 symbols with filled and outline variants, 48 surface frames by material and face (the (111) salt
  terminations included, Ag⁺ sputtering beside generic sputtering), ready-made blocks and full pages; search and
  thumbnails, offline. A symbol is placed and selected at once, undo takes it back. A surface frame is the pastel
  lattice with an empty picture box for the scan (fit inside, so axes and scale bars stay), its label and the
  acquisition settings, as one group: add or change the scan, change the surface, or use the lattice as the page
  background (this page or every page; what is on the page stays). Everything placed is copied into the deck's own
  media, so it survives save, reopen, duplicate and .zip.
- **Colour favourites**: the Scientific Graphics palette is preloaded next to every colour of the slide, poster and
  abstract editors, with your own colours below; the palette as a theme is a separate, explicit action. New
  templates: "Scientific Graphics" (16:9) and two A0 posters.
- **The design studio**: groups (move and resize together; Alt+click reaches one item), a Layers tab (name, hide,
  lock, drag to reorder), one step forward or back, align and space evenly, polygons, stars, free paths with
  editable points, crop, flip, ellipse mask, picture adjustments, recolouring an SVG, background fit, Export as SVG.
  **Assets**: your own pictures and drawings, Create asset (this editor on a canvas of its own), Edit (a copy by
  default; untick "Keep original" to replace it), SVG files and pages kept as templates, import and export as a
  bundle — also the .zip of a graphics kit.
- **The page and its PDF use the same font.** Reproduced: the editors used the fonts of the *device* and the engine
  the fonts of *its* computer, silently — an abstract in Calibri showed Carlito on screen and became Liberation
  Sans in the PDF made in Docker, with other line breaks, while the PDF named fonts it did not contain. Now the
  computer where Mona runs is the single source: the editors load its font files, the exports use the same files
  and embed the font really used, a replacement is named, and File › Document fonts adds a font to Mona. The slide
  export (PDF, PNG) no longer drew text on its own guess: words, bullets, underlines, strike-through and
  see-through items are placed as the page shows them, after the fonts, pictures and formulas are really loaded.
  Printing waits for them too (no fixed delay) and prints a poster at its paper size. docs/EXPORTS.md lists every
  export path and how it is checked.
- **Notes**: dictate with the microphone of the message box (Ctrl+Space, hold F11). **To prompt** turns long notes
  into a structured prompt, written by the model you pick; read it, then send it to a new or existing chat or
  project with the model you pick there.
- **AI accounts**: xAI, Groq, Together, Fireworks, Cerebras and Perplexity join Gemini, OpenAI, Anthropic,
  OpenRouter, Mistral and DeepSeek. *Find models* lists what a key can use; an account can offer several models,
  each a choice in every model picker. Gemini: a model id with its `models/` prefix works, a thinking model's notes
  are left out of the answer, a blocked answer says why.
- **LaTeX out of the box**: the installers and the first start install Mona's own LaTeX engine where there is none;
  Settings › Code › LaTeX shows what is there and has one **Install LaTeX** button with its progress.
  `agent-hub latex status | install`.
- **One Update button for everything**: the page no longer reloads itself when the server comes back with its new
  version while the app window's update still runs (that left the window on the old version); a server that is
  already current is not a failure; an app window updated on disk but never restarted is finished.

## 0.21.3 — Export saves from a Mona window of any age

- **Export works in the window as it is.** The Mona window on a computer can be much older than the page it shows:
  a window installed before 0.11 has no update of its own, so no update ever reached it, and 0.21.2 only answered
  that it "cannot save files yet". Now Export opens the Save window of the page itself (at a secure address:
  https, or this computer), in any Mona window whatever its age: choose where, the file is written. Nothing to
  update or install first. Checked with the real 0.10.0 app against this version.
- **A window that cannot update itself says so, once, with the fix.** Where the page has no Save window of its own
  (a plain http address) and the app is from before 0.11, Mona shows the one line that installs the app again on
  this computer, with a Copy button; from then on the app updates itself. Settings › Updates shows the same line
  for such a window.
- A file that took long to make (the click is then too old for the Save window) asks with one more click instead
  of failing.
- Settings › Updates no longer prints "null" under the release notes.

## 0.21.2 — The Export button saves the file itself, in every window

- **A file is never handed to another program.** In 0.21.1, a Mona app window older than the page (the server was
  updated, the window on this computer was not) opened the exported file in another program "to save it from
  there", and could not save some formats at all. That is removed. Export saves the file itself, from Mona, in
  every case.
- **An older app window brings itself up to date.** When Export meets a window that cannot save yet, Mona shows
  what it is doing — it installs the update of the app on this computer, restarts, comes back on the same page —
  and then asks where to save the file that was waiting. One click on Export, nothing else to do. A window older
  than the server also updates itself in the background when Mona starts, and a pop-up offers **Restart**; an
  update that fails says why and can be tried again.
- **Where first, the file after.** The Save dialog opens as soon as you choose a format, before the file is made;
  Cancel makes no file.
- **Every export of every page.** The same saving is used by all the formats of an abstract (PDF, .docx, .odt,
  .rtf, HTML, Markdown, LaTeX, text), a poster and a presentation (PDF, pictures, .pptx, archive), the project
  archives, a LaTeX document's PDF and archive, a chat saved as a file, a calendar, files kept in Notes and the
  settings: in the app window each asks where to save.

## 0.21.1 — Exports are really saved, where you say

- **Export asks where to save, and says what it did.** In the Mona app window, Export › PDF, .docx and every other
  format now opens this computer's **Save dialog** (it opens in the folder of your last export, proposes
  "Project - abstract.docx" and asks before replacing a file); a notice then says **Saved: …** with a **Show in
  folder** button. In a browser, the browser's own "Save as" window is asked where it has one; otherwise the file
  goes to its download folder and the notice says so. On an iPhone or iPad the share sheet opens ("Save to Files").
  Cancel saves nothing.
- **Fixed: in the app window an export saved nothing.** The window did not follow the download a page starts, and
  nothing said so. This is repaired for every page that saves a file this way (the project archive of a LaTeX
  document, a file kept in Notes), not only for abstracts. **Update the Mona app on each computer** to get the Save
  dialog (Settings › Updates); a window from an older version opens the file in its viewer instead and says so.
- **The .docx file is checked against the format's own rules.** A character a paste can carry (a vertical tab, a
  form feed, a null) made the file one a word processor refuses to open: such characters are now removed when the
  text is cleaned and again when a file is written. The file also carries its settings part, never has two tables
  stuck together (some programs merge them), and every picture, link and list in it has its part. If a picture
  cannot be put in the file, the export says which one instead of leaving it out in silence.
- **Nothing of the text is lost in the .docx.** Written in the editor with a figure, a table, a list, a formula,
  sub- and superscripts, symbols and a highlight, then exported: every word is in the file, with its formatting, the
  figure and its caption at their place with the text around them.
- The header cells of a table are centred and its other cells left-aligned in every export, as on the page; a
  sub- or superscript made with a pasted style has the same size on the page and in the PDF.
- The tools of a figure or a table appear over the top of the page area: the page no longer moves under the pointer
  when they show.

## 0.21.0 — Posters: the abstract to submit, and its poster

- **A new page, Posters** (after Presentations, Ctrl+9). It opens on two choices — **New abstract** and **New
  poster** — and on your **projects**: one per conference, each showing what it holds (abstract, poster), its
  deadline and its status (draft, submitted, accepted, presented). A project opens on its abstract and its poster,
  side by side, with a small picture of each.
- **The abstract editor: a page like a text document.** Paragraph styles (title, authors, affiliation, heading,
  text, caption, references), fonts and sizes, bold, italic, underline, strike, sub- and superscript, colours and
  highlight, alignment, line and paragraph spacing, lists, indents, tables, links, symbols, formulas written in
  LaTeX, lines and page breaks, find and replace, undo, zoom, word count. **Figures the text flows around** (left,
  right or centred) with their caption; drag the corner to resize. It saves by itself.
- **The page limit is watched.** The page shows where a page ends and turns the rest red beyond the limit of the
  conference; the exported PDF says how many pages it really has. Paper, margins and the font of the whole text are
  in *File › Page setup*.
- **Export in the format the conference wants**: PDF, .docx, .odt, .rtf, HTML, Markdown, LaTeX, plain text. In the
  .docx and .odt files the figure still has the text around it and the styles keep their names.
- **Templates, yours included.** Four abstract templates and four poster templates come with Mona. *Import…* reads
  the document a conference hands out (.docx, with its fonts, sizes, margins and figure) as a template or as a new
  project; .html, .md and .txt work too, .pptx for posters. *Save as template…* keeps one of yours.
- **From the abstract to the poster with one button.** *To poster* places the title, authors, affiliations, text,
  figures with captions and references on a poster (A0, A1 or 36 × 48 in, portrait or landscape), with the
  sections still to write. The poster opens in the presentation editor; *From the abstract* later brings it up to
  date without moving your boxes. Its PDF has the size of the paper.
- **Mona helps there too**: her pane in the abstract editor works in the project folder.
- Servers get fonts with the widths of Times New Roman and Arial, so the PDF breaks its lines as the page does.

## 0.20.1 — Purrview writes with your subscription; a Code page that reads at a glance

- **Purrview: Claude Code and Codex were refused "for the budget".** The daily token budget and the cost cap are
  for pay-per-use keys; they were applied to subscriptions too, so whole papers no longer fitted and articles came
  out unwritten. A subscription is now limited by its usage guard only. *Write it now* is your own request for one
  article and is never stopped by the daily budget.
- **Purrview: never a title alone.** When the metadata has no abstract, the abstract is read from the paper's first
  page; an article that could be neither written nor shown with an abstract is left out, and the edition says why.
- **Code page, start screen.** Three cards on the whole width: your folders, LaTeX, and each linked application
  with its folders by category (Scripts, Personalisation, Results). Mona's own Presentations and Templates folders
  are no longer listed there.
- **Code, LaTeX and Presentations: one tool row.** A round back arrow beside the title on all three; buttons of one
  height, text buttons for actions, one group for showing and hiding panes.
- **Notices that leave by themselves.** The orange "No virtual environment" label is gone: a folder of Python code
  without one gets a notice in the app's look (with *Create .venv*) that fades after a few seconds — a folder of
  notes or LaTeX gets none. All messages now use the app's colours and type.
- Guides and template texts written by an earlier version are brought up to date.

## 0.20.0 — LaTeX inside Code, LaTeX that installs itself, messages that join a running task

- **A message sent while Mona works joins the task.** It used to be refused. Now it waits beside the reply
  ("Added to the task") and goes to the agent as soon as the current step ends, with the instruction to adapt what
  it did, not to start over; *Send now* interrupts the step and gives it at once; *Remove* takes it back; Stop
  drops it. Chats still run side by side, each on its own.
- **LaTeX is part of the Code page.** The separate LaTeX entry is gone from the sidebar: the Code page lists your
  LaTeX projects (new, import, open) and a project opens in the LaTeX editor with its **PDF compiled live** beside
  the source. Presentations keeps its own page (Ctrl+8).
- **No more dead ends.** Code and the LaTeX editor have a back arrow to the list of folders and projects, pressing
  **Code** in the sidebar again goes there too, and coming back to Code shows that list instead of reopening the
  last folder. Presentations has the same back arrow.
- **LaTeX without an administrator.** Where the computer Mona runs on has no LaTeX (a server, a container), the
  page offers **Install LaTeX**: Mona downloads its own engine into its data folder (about 15 MB) and uses it for
  documents and for the formulas of slides; it fetches packages when a document needs them. More places are
  searched for an existing installation.
- **Packages by name.** *Packages* in the LaTeX editor: type a name or what the package does, tick it, and it is
  added to the preamble and installed where LaTeX looks for it.
- **One Import.** LaTeX: an archive of a project or its files, Mona works out which. Presentations: one *Import…*
  for every file it can read. The separate import buttons are gone.
- **No other product named** on the document pages and in the templates (the sync menu, exports, messages).
- The chat of a LaTeX project or a presentation is created when you first open Mona's pane, not when the project
  opens; the editing ribbon stays on one line.

## 0.19.0 — Purrview reads the papers; smarter Auto; settings you can take in

- **Purrview reads whole papers and explains them.** Until now the writer got a selection of the paper (for many
  papers, little more than the abstract and the captions). Now it gets the whole text, page by page, and pictures
  of the figures to look at; Claude Code opens the PDF itself. A second call, the fact checker, reads the paper
  again and corrects the article before the local number checks. The article starts with the finding, the paper
  explained and its figures; the rest is under *More about this paper*.
- **Published papers only, from established journals.** Preprints (arXiv and other servers) are left out; a paper
  counts once a journal has published it. By default only established journals pass (h-index and citedness from
  OpenAlex, or a journal you listed). Settings › Purrview › Sources.
- **Papers that can be read.** A paper whose full text cannot be read gives way to the next best one that can; a
  paper with neither full text nor abstract is no longer shown. More routes to an open copy (every copy OpenAlex
  and Semantic Scholar know, the PDF an open-access journal names on its page).
- **Consensus takes part.** Signed in to Consensus, Purrview asks it for published papers on your focus (new ones
  join the candidates, an established one can be the background paper) and for the literature on each paper's
  question: the article gets an *In context* section that names only works Consensus returned.
- **Claude Code and Codex were kept from writing.** The usage guard skipped a subscription whenever one of its
  windows reset in more than four hours — the weekly window nearly always does — so editions fell back to
  abstracts. Now only a window used above the guard blocks.
- **Is Purrview ready?** Settings › Purrview starts with a check: schedule, interests, sources, who writes, where
  full texts come from, Consensus, the last edition — each with what to do.
- **Auto reasons better.** Questions that need reasoning (why, how, compare, analyse, plan, review …) get the
  strong setting, not the quick one; a short follow-up ("yes, do it", "continue") stays with the strong setting
  of the task it carries on. Every agent and model gets the same working method: understand, look first, plan,
  change only what was asked, check, result first, never invent.
- **Settings in groups, sections that fold.** The settings pages are in four groups (Basics, AI, Pages, System);
  long pages show their sections as a short list that opens on a click (and remembers it); the advanced routing
  options are folded. Nothing was removed; the search opens the right section.
- **Fixed**: a reply could vanish from the chat page until the next reload (it arrived while the page fetched
  the chat); text boxes without a type were unstyled; the GitHub line in Settings repeated the command-line
  tool's whole message.
- **Releases by themselves**: merging a new version to `main` tests, tags and publishes it. The repository is
  now called **Mona**.

## 0.18.0 — LaTeX and Presentations pages, and applications that work together with Mona

- **LaTeX page.** The LaTeX editor that was in SPM Studio is now a page of Mona, with the same options, on every
  device (the phone too): project files and outline, the source with highlighting, completion (commands,
  environments, labels, citations, files, packages), the ribbon (sections, bold/italic/underline, math, equations,
  symbols, lists, figures, tables, packages, references, comments, find and replace), auto-compile and Recompile with
  the choice of compiler (latexmk, pdfLaTeX, XeLaTeX, LuaLaTeX, Tectonic), from scratch, stop, delete build files,
  the PDF beside the source, logs with every error and warning (click → line, lines marked in the editor), one-click
  install of missing packages, templates, import of a source zip, download of the source and the PDF, save as,
  save as template, main document, word count, editor settings, and Overleaf (link, push, pull, import, upload).
  It compiles on the computer where Mona runs (the Docker image and the server installer now include TeX Live).
- **Presentations page.** The presentation editor of SPM Studio, also with the same options: slides with
  thumbnails (drag to reorder, hide), eight layouts, text boxes (fonts, sizes, colours, bold, italic, underline,
  alignment, bullets), LaTeX boxes compiled to vector graphics, pictures, animated GIFs, videos, shapes, snapping
  guides, the Format, Slide and Design tabs (theme colours and fonts, title band, footer, slide numbers, background
  pictures, slide size, LaTeX packages, templates), speaker notes, undo, a full-screen slide show with transitions
  (keys, clicks and swipes), and exports to PDF, PowerPoint, PNG images and .zip; PowerPoint files can be imported.
- **Mona writes them with you.** Each LaTeX project and presentation has its Mona chat beside it, working in the
  project: it reads, writes and corrects, compiles and fixes errors, adds slides. Every model can do it, also
  without file tools (`<mona-doc>` requests, SPM Studio's `<spm-doc>` still work); the page shows each change at once.
- **Applications that work together with Mona** (host contract 1.7). SPM Studio is no longer something Mona runs
  inside: both are separate programs that each work alone, and when both are installed they work together through
  the engine you use — this computer or your server. SPM Studio registers its folders (scripts, built-in scripts,
  every kind of personalisation, the results of the current work folder): the **Code page** lists them by
  application and category, each with its guide. On a server, Mona keeps copies that SPM Studio syncs both ways, so
  a script patched from the phone reaches SPM Studio, also after it was closed. While SPM Studio is open, the agents
  know what is open (scan, channels, script, newest results) and can read it, reload or run a script, open a scan;
  the LaTeX and Presentations pages can ask it to export the open scan into the document. `agent-hub link` tells an
  application where Mona is.
- Requests to documents and linked applications show as short notes in the chat, not as JSON.

## 0.17.0 — Mona reads SPM Studio's guides first, and the panel no longer closes SPM Studio

- **SPM Studio no longer closes when Mona's panel opens.** With PySide6 6.12, a web page shown inside an application
  that watches its events (SPM Studio does) crashed the whole program as soon as it got the focus. Mona now loads
  the missing Qt part first. This also protects older SPM Studio versions.
- **Every folder can have a guide.** SPM Studio gives each of its folders on the Code page (scripts, profiles,
  themes, colormaps …) the `README.md` that says how files are built there. An agent working in such a folder, or
  below it, is told to read that guide completely before it creates or changes anything, and to follow it. A folder
  with an `AGENTS.md` gets the same.
- **Mona on its own still knows SPM Studio.** When Mona runs as its app or background service and SPM Studio
  registered its folders, the agents of every chat with tools learn where SPM Studio's folders and guides are.
  Asking Mona to build or adapt an SPM Studio script now works without any set-up.
- Host contract 1.6: `code_folders()` entries may carry `guide`. Hosts written for 1.0–1.5 keep working.
## 0.16.0 — Purrview explains the papers, PDFs can be signed, SPM Studio's folders on the Code page

- **Purrview explains each paper** instead of showing its abstract. The articles were often not written at all: with
  no API key, the writing fell back to "abstract only", because the agents (Claude Code, Codex) were used only when
  picked and only with a reported usage. Now the agents write when nothing else can (within the usage guard), and
  each article has **The paper, explained** — a clear, step-by-step recap of the whole paper that keeps to the
  source (every number checked) — then the **key equations** and up to three **figures** that illustrate it, with
  their pictures cut from the PDF. Older summaries are written again in this form.
- An article that stays "abstract only" says why (no model, no full text, an error), and **Write it now** writes it.
  New settings in Settings › Purrview › Writing model: *Let the agents write*, *Unknown usage is fine*, *Recap,
  equations and figures* (all on).
- **Sign PDFs in Notes**: *Sign* in the PDF reader lists your signatures, as in Apple's Preview. Draw one (mouse,
  trackpad, pen or finger) or import a photo or scan of it (the paper becomes transparent); keep several; choose
  one, drag it into place, size it, *Sign here*. Undo gives back the unsigned file, and your signatures are on every
  device. The agents can sign too (`signatures_list`, `pdf.sign`) when you ask them.
- **SPM Studio's folders on the Code page**: inside SPM Studio 0.0.34, Mona's Code page lists its folders — your
  scripts, the personalisation, the app's scripts and guides, documents, data, settings — one click to open
  (host contract 1.5, `code_folders()`).

## 0.15.1 — Purrview

- The Daily Paper is now called **Purrview**, everywhere: the sidebar, the settings, the page, the printed PDF, the
  feed and the docs. The settings, editions and schedule are kept as they were.
- The masthead shows only the date: the edition number and "about … min of reading" are gone (the reading time
  still sets how long an edition is, in Settings › Purrview).

## 0.15.0 — Formulas shown right, and Notes that read, highlight and change your PDFs and pictures

- **Formulas in the Daily Paper are shown correctly.** Collecting the papers turned every tag of the publishers'
  abstracts into a space, so CO<sub>2</sub> became "CO 2" and formulas lost their indices. Subscripts,
  superscripts, MathML and TeX are now kept (as LaTeX), the writer is told to keep every formula, and the page and
  the printed PDF draw them: LaTeX (`$…$`, `$$…$$`, `\(…\)`), chemistry in `\ce{…}` and formulas written plainly
  (CO2, Fe2O3, SO4^2-, Na+). Words such as COVID19, H1N1 or B12 stay as they are, and `$5` stays money.
- **Formulas in chats and notes** too, with the same renderer (no library, nothing loaded from another site); inline
  code and links are left as they are.
- **Notes hold files.** Import Markdown and text files (they become notes you edit), PDFs, pictures and any other
  file, with the Import button or by dropping them on Notes. They are kept on the engine: open them on the PC,
  continue on the phone or another computer. New plain-text notes; download a note as `.md` or `.txt`; make a PDF of
  a note.
- **A PDF reader**: pages drawn as you scroll, selectable text, zoom, find, password-protected PDFs, and the page
  where you stopped is kept for your next device. Highlights in six colours with comments, a list of them, and a
  copy of the PDF with the highlights written in (any reader shows them). Built on PDF.js 6, served by the engine.
- **Ask Mona while you read**: select text and choose Explain, Summarise, Translate or Ask; or ask about the whole
  file (summary, key points, questions to check your understanding). The answer appears next to the file, in the
  note's own chat.
- **PDF and picture tools** (no other program to install): compress, rotate, delete, keep, reorder, reverse,
  extract, split, merge, pages to pictures, text as a note, title and author, protect with a password or remove it;
  pictures: rotate, flip, resize, crop, black and white, compress, convert, pictures to one PDF; Word, Excel and
  PowerPoint files to PDF when LibreOffice is installed. A change keeps the
  earlier file: Undo, five steps back.
- **Mona does it for you**: agents get the `mona-notes` tools (Claude Code and Codex as an MCP server, Pi and any
  shell as `python -m agent_hub.notes_tools`) to find, read, create and change notes and run every PDF and picture
  tool, and `python -m agent_hub.doctools` works on any file. See [docs/NOTES.md](docs/NOTES.md).
- pypdf and Pillow are now installed with Mona (and kept by every update, the Docker image and `install.sh`).

## 0.14.0 — Switches that never blank the app, printing out of the box, settings you can share

- **Turning a switch on or off no longer blanks the app.** Clicking a switch (for example *Suggest from chats* in
  Settings › Daily Paper) scrolled the whole window to the switch's hidden checkbox: the app moved out of sight and
  stayed blank until a restart. It happened with switches on every page. The hidden controls now stay in their own
  box, and the app's window is put back at once if anything scrolls it. A test turns every switch of every settings
  page on and off again, changes every choice and back, ticks the boxes of the other pages, and checks each time that
  the app is still on screen.
- **The Daily Paper prints out of the box.**
  - The Docker image has the printing software (CUPS), WeasyPrint's libraries and fonts, and the Daily Paper's Python
    parts; the container uses the server's CUPS through its socket, read-only (no privileged container, no extra
    capability, no printing port); without CUPS on the server, printing says so and the PDF still works.
  - `install.sh` installs them on Linux, and every update (the Update button too) keeps them.
  - Settings › Daily Paper › Printing shows a **check**: PDF renderer and WeasyPrint version, CUPS (installed and reachable),
    the printers found and their status, the printer used, the last print and the last error, each problem as a
    sentence that says what to do, and the administrator's command when a system package is missing. Buttons:
    Refresh printers, Check again, Repair (installs missing Python parts into Mona's own folder, kept across
    updates), Print a test page, Generate a test PDF, Print the latest edition now.
  - **Colour printing on or off** (black and white saves the colour ink).
  - A printer can be chosen without a system default printer; a printing problem never stops the edition.
- **Export and import your settings** (Settings › General): a file to give to someone or to use on another
  installation. Never in it: your names, addresses, accounts, folders, server, printer or secrets, nor what agents may
  do without asking; your Daily Paper interests only when you tick it. Importing shows what changes before it does.
- **Mona (automatic) is Mona by day and Mona Night by night in the desktop app too.** The app was taken for a host
  app with its own colours (like SPM Studio), so the page fell back to the Classic colours (brown and orange at
  night). Now only a host that gives colours counts, and the app tells the page when the system turns light or dark.
  General › Theme (light / dark) re-applies the Mona theme at once. The native window has Mona, Mona Night and
  *Mona (automatic)* (the default) too.

## 0.13.2 — Continue your code from any of your devices

- **The Code page works from your paired devices by default** (your phone, your laptop, the browser of a server):
  start at work, continue at home on the same folders, files and Mona chat. Settings › Code › *Use from paired
  devices* is now on, also for installs that saved the old default once. Any device can turn it off; only the
  engine computer turns it on again (on a server: `agent-hub code allow`).
- **`agent-hub code allow | deny | status`** on the engine's computer (over SSH on a server; in Docker:
  `docker compose exec agent-hub agent-hub code allow`), with `--python` for the interpreter of new virtual
  environments. With Mona on a server every browser is a paired device, so this is where it is decided.
- **Unsaved edits follow you.** What you type is kept on the engine as a draft (until you save, or close the tab
  without saving); opening the folder on another device restores it, marked *Unsaved changes from your other
  device* with Save and Discard (and a warning when the file changed on disk meanwhile).
- **The last run, from any device.** Opening the folder shows the last program run there with its output; when it is
  still running, its output keeps coming in and it can be given input or stopped.

## 0.13.1 — Settings pages appear at once

- Every section of a settings page starts at the same time. Before, a section waited for the one above it, so on a
  busy computer the check of Pi's router (Settings › Agents) kept the worktree settings below it off the page until
  it finished (this also made a test fail now and then on CI).

## 0.13.0 — A Code page, and files you can read in the chat

- **Files an agent makes open in the chat.** When an agent creates or changes files during a turn (a report, a
  script, a table, a PDF …), they are listed as cards under its reply, and the first ones are shown right there:
  Markdown as a document (headings, tables, lists), code coloured with line numbers, CSV as a table, pictures, PDFs,
  web pages (without their scripts), audio and video, and the text of Word, Excel, PowerPoint and OpenDocument
  files. A card opens the file beside the chat to read it at full size, or downloads it. Files the reply names by
  path are listed too; keys, wallets and `.env` files never are, and the preview serves only the files listed in
  that chat.
- **The Code page (Ctrl+7)**, a light editor in the spirit of VS Code, for Python first but for any language:
  - On the left the folder's files (new file, new folder, rename, delete, search in the folder, Ctrl+P to go to a
    file); in the middle tabs and the editor; below it the program's output and a terminal; on the right Mona,
    working in the same folder.
  - The editor writes the code in shape: Enter keeps the indentation and adds a level after `:` or an opening
    bracket (and goes back one after `return`, `pass` …), Tab and Shift+Tab indent and outdent the selected lines,
    brackets and quotes close themselves, Ctrl+/ comments lines, Alt+Up/Down moves them, Ctrl+F / Ctrl+H find and
    replace, Ctrl+G goes to a line. Long lines wrap at the window's edge and follow it when it is resized (Settings ›
    Code turns wrapping off). Format tidies the file (ruff or black for Python when installed).
  - **Mona's changes show live**, the new lines in green and the old ones in red, each change with its own Accept
    and Reject (or all of them at once). Files Mona creates open by themselves; nothing you saved yourself is ever
    shown as a change.
  - **Run (F5)** starts the open file: Python in the folder's virtual environment, which is found and used by
    itself (`.venv`, `venv`, `env`); node, bash, go, ruby, Rscript, julia, C/C++ and Rust (compiled first) … by
    extension; or a run command set for the folder. The output streams below, with input for the program, and
    `File "x.py", line 3` opens the file at that line. **Ask Mona to fix this** sends the error to Mona.
  - **Create .venv** with one click, and **Packages** lists, installs (names, `requirements.txt`, `pip install -e .`)
    and removes packages in it. The terminal runs commands in the folder with its venv active.
  - Mona's chat for the folder works in the folder itself (no worktree), and gets the open file, the cursor line,
    the selection and, when asked, the output with each message.
  - The Code page works on the engine computer. A paired phone or browser can use it only when Settings › Code ›
    *Use from paired devices* is turned on — on the engine computer (a paired device cannot turn it on, nor change
    the Python interpreter).
- **Windows:** saving the Daily Paper's settings (and chats) no longer fails with "Access is denied" when another
  part of Mona is reading the file at that moment: the file is replaced after a short retry.

## 0.12.1 — Settings in the corner, the octopus by the microphone, the host's theme

- **Settings is the gear in the top-right corner of every page** (chats, calendar, to-do, notes, e-mail, Daily
  Paper); the sidebar no longer lists it a second time. Ctrl+, still opens it.
- **The octopus (full access) sits in the message box**, right of the microphone, instead of the top-right corner.
- **Inside a host app, Mona follows the host's theme** and changes with it, even when another theme was picked in
  the Mona app (they share one settings file). Settings › Personalisation › *Follow the host app's theme* turns it
  off; picking a theme there inside the host turns it off too.
- **Mona as a module of a host app.** A host that loads Mona as a separate module (SPM Studio 0.0.33) ships no copy
  of its own: the Updates page then says that Mona updates on its own and that the host's updates never change it,
  and offers no "Return to the bundled version".
- The calendar's toolbar stays on one line (the title gives way).

## 0.12.0 — Small questions get small models, Pi works, commands, Zotero and Consensus

- **Auto picks a small model for a small question.** The size rules counted the word "test" as a coding task, so
  "test auto" or "this is a test, tell me which model…" went to the strongest setting (Opus). Short questions now
  get the quick setting: Claude Code uses **Haiku** (the old default "sonnet" moves to "haiku" once; a model you
  chose yourself is kept) and Codex a low reasoning effort. The agent is told how Mona chose it, so "which model and
  why?" gets a true answer, and an agent that is answering is no longer described as "not signed in".
- **Pi never answers with a blank.** When Pi's model call failed (for example its router waited for a local judge
  model that is not running), the error stayed in the log and the reply was empty. The chat now says why, with what
  to do.
- **Pi's router, checked and set up for you.** Settings › Agents › *Pi's router* reads Pi's router setup, lists what
  is wrong with it, and proposes one built from the accounts signed in to Pi and the models it lists (a small model
  for Fast, the strongest for Smart, the judge on the Fast tier unless a local model runs). Nothing changes until you
  click *Use this setup*; the old file is kept as a backup.
- **Auto, or Pi's router.** Settings › Routing › *Auto decides*: Mona picks the agent and its strength (as before),
  or every Auto message goes to Pi and Pi's router picks the model.
- **The routing profile is in the model picker.** Eco · Balanced · Performance · Local only · Manual sit at the top of
  the list that opens from the message box, with a link to the routing settings; each entry shows its Mona icon
  (fish: Claude, bowl: ChatGPT, yarn: other clouds) instead of a colour bar. The top-right corner has a Settings
  button instead of the profile list.
- **Commands.** Type `/` in the message box: `/claude`, `/codex`, `/pi`, `/local`, `/auto`, `/quick`, `/deep`,
  `/research`, `/zotero`, `/consensus`, `/note`, `/todo`, `/new`, `/brainstorm`, `/profile`, `/help`. Settings ›
  **Commands** lists them all. They work the same on every device.
- **Zotero and Consensus for the research agents.** Settings › **Research sources**: your Zotero library (its
  database file, the Zotero app, or zotero.org with a key when Mona runs on a server) and your Consensus account
  (signed in from any device: Consensus sends the browser back to Mona's own address, or you paste the address).
  Claude Code and Codex get them as tools with each turn, Pi as a command; the research crew searches them first and
  cites exactly. `/research` addresses the crew; a message asking for papers or sources gets it automatically.
- Agents are told they run in **Mona** (they still said Agent Hub).

## 0.11.1 — A reply no longer vanishes

- **Replies stay on the page.** When the page fetched the chat again while a reply was arriving (after the live
  connection reconnected, for instance on a phone or a slow computer), the older copy replaced the reply, which
  only came back after a reload, and the Stop button could stay. The page now fetches again until it has the newer
  copy. The same holds when the page reloads everything after a reconnection: a chat that changed meanwhile keeps
  its newer state (an approval card could go missing).

## 0.11.0 — One Update button for everything, notes that grow with you, mail accounts everywhere

- **One Update button, with progress.** Settings › Updates › Update Mona updates everything the device uses: the
  server (or the engine on this computer) and, in the desktop app connected to a server, the app itself, side by
  side with a progress bar each (download, check, install, restart). The page reloads, or the app restarts, by
  itself at the end. The applications-menu entry is refreshed too, so the taskbar shows Mona instead of the old name.
- **Notes.** As many notes as you like: a title, Markdown text with a preview, a project, tags and a pin; a list with
  search and filters by project and tag; several notes open at once as tabs; archive and delete. A task (Task ›
  Note) and an event (Event › Notes) open their own note. On the phone: the list, then the note, full screen. The
  to-do list's single Notes page became the first note and stays in step. Every note saves by itself and is never
  overwritten by another device.
- **Calendar and to-do on the phone.** A round + button, swipe left and right in the calendar, a compact toolbar,
  larger rows; the to-do list groups Upcoming and All open by day and its lists sit in a row of chips.
- **Mail accounts from any device.** Settings › Email adds, tests, edits and removes accounts from the web pages
  too (it only said "add accounts in the desktop app", which a server cannot do): several accounts, each with its
  other addresses. **Replies go out from the address the e-mail was written to** (an alias or a forwarded address),
  not always from the main one. Reply to all lost its Cc list when the original had no Cc: fixed.
- **No price for subscriptions.** Claude Code and Codex use your Claude and ChatGPT plans: replies now say "included
  in your plan" (what the turn would cost on the API stays in the tooltip). A price shows only for API keys, which
  bill per token.
- **Who answered, as Mona's icons**: the fish (Claude), the kibble bowl (ChatGPT), the yarn (other clouds) instead
  of coloured dots; the reply also says which strength Auto chose (quick · sonnet, strongest …).
- **Agents see the settings as they are now.** Claude Code and Codex kept the context of the first message of a chat
  (so they still said "routing profile: manual" after a change); it is read fresh for every message.
- The documentation follows the Mona look and name.

## 0.10.0 — Mona

Agent Hub is now **Mona**, with a black cat as its mascot and a quiet black-and-white look (the program, its
commands and its data folder keep their technical names, so nothing has to be installed again).

- **Pair once.** A device stays signed in. The desktop app remembers the server it was opened with, so the icon opens
  your server next time instead of a new engine on the PC. Browsers and the iPhone home-screen app get their sign-in
  back from a cookie of the site itself (HttpOnly, SameSite=Strict, about a year) when their storage was cleared, so
  closing the app no longer asks for a code.
- **Add a device from any device.** Settings › Devices (also under Mode & server) shows a QR code and a code from
  the phone or a PC already connected, not only from the server; "New code" makes another one. Revoking a device
  stays on the engine computer.
- **Auto works again, and picks the strength.** Auto only chooses agents that are signed in (it chose Pi without an
  account, which answered "No API key found"); when an agent still fails for lack of a sign-in, Auto gives the
  request to the next one and skips it from then on. Like the Pi router's Fast and Smart tiers, Auto also matches
  the model to the request: a faster, cheaper model for short requests (Claude Code: sonnet; Codex: low effort) and
  the strongest for development tasks (Settings › Routing & usage › Model by request).
- **Personalisation.** A new settings page with Mona, Mona Night and every SPM Studio theme (Clean Slate, Monolith,
  Porcelain, The Grid, Apricot, Ember, Imperial, Rebel, Unibasel Light and Dark), and the Classic look from before.
  The choice is kept in the settings: the same on every device and still chosen the next time. "Mona (automatic)",
  the default, follows the system's light or dark mode.
- **The Mona look.** New logo, wordmark and app icons; the sidebar uses the brand board's module icons; the cat
  thinks (a small loop) while Mona prepares and writes a reply; usage is shown as the fish (Claude), the kibble bowl
  (ChatGPT) and the yarn (every other cloud account), each emptying as its limit is used (or rings, as before:
  Settings › Personalisation).
- **A clean icon on the iPhone.** The home-screen icon is the white M on full-bleed black, with no transparent or
  light margin, so iOS no longer draws a white border around it (remove the old bookmark and add it again).

## 0.9.3 — The research crew no longer holds up the next edition

- After an edition is ready, the research crew practises on its own, so "Prepare an edition now" works at once
  instead of answering "an edition is being prepared" while the crew's skills are written (seen on Windows).
- The settings page no longer fails to open when a skill changes while it is loading (for example when the crew's
  skills are rewritten right then).

## 0.9.2 — The research crew practises on the Daily Paper; Notes on every device; one pairing for every window

- **The research crew.** Five agent roles — Scout (finds sources), Reader (reads a paper faithfully), Explainer
  (explains and writes clearly), Synthesist (connects papers, builds an argument, theorises carefully) and Critic
  (checks a text against its sources) — practise on every Daily Paper edition, the way reading papers is practice
  for a researcher. They learn from the fact checker's corrections, your ratings, tags and comments, and which
  sources gave you good papers, and the Synthesist keeps a research notebook of every paper read (finding, DOI,
  terms, topics) with a glossary and its sources. They become skills for Claude Code, Codex and Pi (and context for
  chat models), so they help when you write an article or a report, look for sources or want something explained;
  each ends with "What practice has taught", rewritten after every edition. Learning costs no tokens; an optional
  weekly reflection (one small request within the budget) writes practice notes you can edit. The paper's own
  writing follows what the crew learned. Settings › Daily Paper › Research crew; turn any role off in Settings ›
  Skills (it stays off).
- **Notes on every device.** The to-do list's Notes page, until now only in the native window, is in the web
  interface (sidebar › Notes, Ctrl+6) on the phone, the browser, the app and SPM Studio. It saves by itself on the
  engine — your server when you use one — so you continue on the PC what you wrote on the phone. A change saved
  meanwhile on another device is never overwritten: you keep yours, take theirs or keep both. Text typed while the
  connection is lost is kept on the device and saved when it is back.
- **SPM Studio finds the one-command app.** A host app also uses the Agent Hub installed by `install-desktop.sh`
  when it is newer than its bundled copy.
- **Pair once, every window connects.** A server pairing is kept in the keyring of the computer instead of each
  window's own storage, so the Agent Hub app and the panel inside SPM Studio share it: pair in one, the other
  connects by itself. An existing pairing is moved over the first time the window opens.
- **For host apps (contract 1.4, nothing changes for 1.3 hosts):** `settings.interface_choice(conf)` tells a host
  which window to show (the user's server, the web interface here, or the native one), and `HubWebDock.open_page()`
  opens one page (calendar, to-do, notes, mail, Daily Paper), so a host's menus open the same pages as the phone.

## 0.9.1 — One-command install, one Update button everywhere, the app opens your server, a real app icon

- **One command to install.** On a PC: `curl -fsSL …/install-desktop.sh | bash` installs the app for your user with
  its icon in the applications menu and on the desktop, then opens it; the first start asks how to work (your
  server, cloud AI accounts, local models). On a server: `curl -fsSL …/install.sh | sudo bash` installs what is
  missing, the service, Claude Code, Codex and Pi, sets up Tailscale Serve when Tailscale is ready (never over
  something already on port 443) and prints a pairing code; `--docker` does the same in Docker, with memory and CPU
  limits sized to the computer and a free local port. Both check the wheel against `SHA256SUMS.txt`.
- **One Update button, wherever the engine runs.** Settings › Updates installs the new release on the computer that
  runs the engine, whichever device you press it on: on the iPhone or a PC connected to your server it reads
  "Update the server", and nothing has to be typed on the server. In Docker the update goes to the container's
  volume and the container restarts into it (a newer image always wins); a server service updates its own
  environment and restarts; the desktop app installs and restarts itself. The page reloads by itself when the new
  version answers. Nothing is installed while agents are working, and only the checksum-verified official wheel.
- **The side panel always comes back.** Hiding it in the browser left an empty page with no way back: the page sat in
  the hidden panel's empty column. The page now uses the whole width and the menu button brings the panel back.

- **The app opens the web interface by default** — the same pages as in the browser, with everything in them. With
  Settings › Mode & server set to **My server**, the app always opens your server (and asks for a pairing code the
  first time), whatever interface was chosen before: the native interface only ever worked on this computer. Choosing
  My server in the native settings now offers to open the server at once. The native interface stays available
  (`agent-hub --native`, or Settings › General › Interface).
- **A real app on the desktop.** A new app icon (a hub linking agents, on the Agent Hub orange), installed in every
  size the desktop asks for, and `agent-hub install-desktop` now also puts a shortcut on the desktop
  (`--no-desktop-shortcut` skips it). The iPhone home-screen icon uses the same picture.
- **Docker Compose builds as published.** The release's `docker-compose.yml` used Compose variables that Compose
  filled in from the server's shell (an empty version, so the download failed) and saved the wheel under a name pip
  refuses. Both are fixed and tested. Updating with Docker is now documented as it works: download the new
  `docker-compose.yml`, then `docker compose up -d --build` (a `compose.override.yaml` next to it is kept).
- The server guide signs in to Codex with `codex login --device-auth`, which works on a server without a browser.

## 0.9.0 — The Daily Paper: a short newspaper of new papers chosen for you, every morning

- **The Daily Paper.** Every day at the time you set (03:00 by default, the server's local time), the engine prepares
  an edition of a few new scientific papers chosen for your interests, and a "Daily Paper" entry in the sidebar shows
  a dot when it is ready. It works on the app, the background service and — its natural home — your server: the
  edition is ready in the morning whether your PC was on or not. If the engine was off at that time, it prepares the
  edition once when it starts, never twice the same day. See docs/NEWSPAPER.md.
- **Chosen on your own computer.** New papers come from arXiv (your categories), OpenAlex and Crossref (your journals
  and keywords), journal RSS feeds and Semantic Scholar; a preprint and its journal version are one item with both
  links. They are ranked against your focus, keywords, interests, seed papers and followed authors with a local
  embedding model (or word statistics when none is set), what your ratings taught it, and quality signals; muted
  topics never appear. A local model may shortlist the best 20. No cloud model is involved before the writing.
- **Your subject, but not only.** Besides the new papers closest to your focus, an edition can hold a *Background*
  paper (an older work today's papers cite, that you were never shown — "helps to understand …") and an
  *Exploration* paper (outside your focus, close in method), whose "Why this could matter to you" is marked as the
  assistant's own reasoning.
- **Faithful, clear articles.** Each paper gets a TL;DR, the question, what they did, the main results (each with the
  section or page it comes from), the key figure with its original caption, why it matters to you (commentary,
  labelled), the limits the authors state, a glossary and what to read next. Every number must appear in the paper,
  every result must point to a real section or page, "read next" must come from the paper's references or today's
  candidates — anything failing is removed or flagged, never kept silently. A retracted paper is never chosen.
- **Open access first.** The full text comes from arXiv (also the arXiv version of a journal paper), Unpaywall or
  OpenAlex. Optionally, your institution's library proxy (EZproxy style): you sign in once in a window of the app
  (single sign-on and two-factor work), the session is kept in the keyring or the server's vault, and the library is
  used only for the papers chosen for an edition, at most 5 a day (10 at most), one at a time. A paper without a
  legal full text is written from its abstract, labelled as such, with *Get full text* and *Use my PDF*.
- **Few tokens.** The cloud is used once per chosen paper, with strict JSON that holds a long and a short version of
  every part; the batch API when the account offers it; prompt caching; a paper is never summarised twice. A daily
  token budget and an optional cost cap are checked before writing: over it, fewer papers, then another API key, a
  local model, or abstracts only. A Claude or ChatGPT subscription is used only if you pick it, and only while its
  usage ring shows at most half of the window used and a reset within 4 hours. The edition's tokens appear in the
  usage figures as "Daily Paper".
- **It learns from you.** Two ratings per article (quality of the presentation, relevance to you), quick tags, a
  comment and a star. Ratings move the ranking weights; once a week one small request condenses your comments into
  writing notes you can read and edit in the settings. A changed focus fades out over weeks instead of vanishing.
  Optional keyword suggestions from your chats appear as cards you accept or reject.
- **Discuss in chat** opens a new chat in "Research & literature" with the stored text and presentation waiting in
  the message box — no new download, no new summary. **Open PDF** opens the legal copy, or the right link.
- **Printing.** A print PDF (A4 or Letter, body text never below 10 pt) fitted to a page limit: short versions first,
  then smaller figures, no glossary, then without the exploration and background articles. It prints at a set time
  on a printer the engine sees (CUPS `lp`, Windows), or on the Agent Hub app of a paired desktop at home; with no
  desktop online, later that day or not at all. A local action you set up once: no approval card each day.
- **Magic Mirror feed.** `GET /feed/daily-paper.rss` with its own regenerable token, only where the engine is
  reachable (this computer or your tailnet): titles, the reason each was chosen, authors, venue and link; no images.
- **Settings › Daily Paper** on the web page and in the native settings window, every option in the settings search.
  Your interests, contact e-mail, proxy and printer live in the data folder; secrets only in the keyring or vault.
- Engine API: `/api/v1/newspaper/…` (editions, run now, status, article actions, printing, settings, library sign-in,
  writing notes, feed token, suggestions) and the events `newspaper.progress`, `newspaper.ready`, `newspaper.print`;
  `/api/v1/badges` also counts unread editions. Optional install extra: `pip install "agent-hub[newspaper]"` (PyMuPDF,
  WeasyPrint, pypdf).
- `tools/screenshots.py` works again with the 0.7 settings (the server guide opens in a dialog, the pairing button is
  "Pair a device"), takes the Daily Paper too, and can take only some screenshots (`--only`).
- `tools/privacy_scan.py --history` no longer counts GitHub's own committer address of merges made on github.com
  (`noreply@github.com`, no person); every other address is still a finding.

## 0.8.0 — any file, visible uploads, project files that teach the assistant your tasks

- **Any file type.** PDFs (text, and every form field with its label and value), spreadsheets (ODS, XLSX, CSV —
  every sheet, with cell references), documents (ODT, DOCX, RTF, HTML), slides (ODP, PPTX), e-mails (.eml), archives
  (the list of files), notebooks, images (size; agents look at the file itself) and plain text or code. A format
  Agent Hub cannot read is described (type, size) instead of being refused, and the model always gets the file's
  path so agents can open the file itself. Before, only small UTF-8 text files could be attached.
- **You see that a file arrived.** Each attached file shows a card: its type icon, name, size, pages / form fields /
  sheets, an upload progress bar, then a check mark — or what went wrong. The cards stay on the message after
  sending (click the eye to open the file again), and the message shows what you typed, not the extracted text.
- **File paths and "look for it".** Paste a path (`~/Downloads/form.pdf`, `C:\Users\…`) and it becomes a card; a path
  written in a message is attached too (Settings › General › Files). The assistant finds files by name itself
  (`files.find`: "the newest invoice in Downloads"). Key and password files are never read.
- **Project files** (the book icon beside a project, or "Project files…" in its menu): `instructions.md`, the
  assistant's **playbooks** (one per repeatable task: when it applies, the steps, which field or cell gets which
  value, the e-mails), **templates** (a newer version with the same name replaces the old one, which is archived),
  filled copies (`outputs/`) and files saved from e-mails (`inbox/`). The assistant reads all of it at the start of
  every chat of the project.
- **The assistant learns a task once.** The first time, it does the task with you and asks only for what it cannot
  find; then it proposes a playbook, shown as a change you approve. The next times it shows the values it will use
  (and where each comes from) and asks you to confirm before filling anything.
- **Private values, never shared.** "Your details" (used by every project: name, address, e-mail …) and "Project
  values" (a supervisor's address, an account number …) live only on this computer. Playbooks use placeholders such
  as `{{me.name}}`; the assistant refuses to write a private value into a playbook.
- **Share a project.** "Share project (.zip)" packs the instructions, playbooks and templates plus the names of the
  values they need — never the values, the filled copies or received files. "Import a shared project" (beside
  New project) creates the project and asks the new user for their own values.
- **Filling forms and spreadsheets:** `fill.pdf` (form fields by name), `fill.cells` (ODS / XLSX cells; formulas are
  kept and recalculated when the file opens), `fill.doc` (`{{placeholders}}` in ODT / DOCX / ODS / XLSX; a table row
  with `{{item.…}}` repeats once per item, for order lines or expenses), `file.to_pdf` (with LibreOffice).
  Templates are never changed: copies go to the project's `outputs/` folder.
- **Waiting for an answer** (`mail.watch`): "when my supervisor answers with the signed form, draft the e-mail to
  HR". When the e-mail arrives, its attachments are saved into the project and the chat continues by itself; the
  e-mail it prepares still waits in the outbox for your Send. Settings › Email › Wait for answers.
- The native window attaches any file type too (read into text, with its path).
- A web build left over from an older version in a source checkout (`web/dist`) is no longer served instead of the
  current pages: the engine uses it only when it was built from the current sources.
- `tools/privacy_scan.py` also looks, on your own computer, for the values of your private details and project
  values and for the words in `~/.config/agent-hub/privacy-words.txt`, so none of them can be pushed by mistake
  (findings name the key, never the value).

## 0.7.1 — two small to-do fixes

- Esc closes the to-do detail panel only when you press it in the to-do window; it no longer catches Esc meant for
  another window of the app.
- The to-do search field is as high as the lists beside it, also inside a host app with its own style.

## 0.7.0 — calendar fixed, meeting links and reminders, a calmer to-do panel, clearer settings

- **Creating events works again.** The event editor crashed as soon as it opened, so the Create button, clicking
  or dragging in the calendar, the `c` key and double-clicking a day did nothing, and existing events could not be
  edited. All of them work, and each has a test.
- **"This and following events" works** when you change the time in the editor (it stopped with an error).
- **Event types**, chosen at the top of the editor: Event, Task, Meeting, Out of office and Focus time. A Task is a
  to-do with that date, linked both ways with its calendar entry.
- **Video calls.** Paste any meeting link into the new "Video call" field. Links of Zoom, Microsoft Teams, Google
  Meet, Webex, Jitsi, Whereby, GoTo Meeting, Skype, Slack huddles and Discord are recognised and named, also in the
  location, the description and imported .ics files (URL, LOCATION, DESCRIPTION, X-GOOGLE-CONFERENCE and the
  Microsoft Teams fields). Any other link is shown as "Meeting link".
- **Meeting reminders.** A few minutes before a meeting (5 by default, Settings › Calendar), a small window appears
  on top of everything, also when Agent Hub is minimised: title, time, "starts in 5 min", and Join, Snooze (1, 5 or
  10 min), Open event and Dismiss. Join opens the meeting in its desktop app when it is installed and in your
  browser otherwise. Each event can set its own time or turn it off. A reminder missed while the app was closed is
  shown once at the next start, and the phone gets the same reminder as a notification with Join.
- **Undo** after deleting, moving or changing an event (native and web).
- **To-do: the detail panel appears only when you ask for it**: double-click a task, press Enter or Ctrl+E, choose
  Edit in its menu, or add a task with details (Shift+Enter). Esc, its close icon or a click on empty space hide it
  again, and the list takes the full width. Its width is remembered.
- **To-do fixes:** an empty deadline or start date reads "No date" instead of "Sat 1 Jan 2000"; the panel no longer
  cuts off the time field and the Delete button; the title field says "Task name"; tags are listed with their counts
  right under the lists, or a hint says how to add one.
- **Clearer settings.** One word per idea everywhere (see docs/GLOSSARY.md): engine, server, device, account,
  agent, model, routing, approval, full access. Every page starts with one short sentence; options have short
  names and one line saying what they change; ports, addresses and paths are under "Advanced"; long explanations
  moved to "Learn more". Calendar, To-do and Email have a page each.
- **Mode & server:** "Where the AI runs" with three plain choices (Cloud only, This computer, My server). The server
  address sits beside "Test connection", the port is under Advanced, and you can pair a phone or PC right there
  (code and QR code) and revoke devices. The diagram was redrawn so no label touches a box or a line.
- Dark mode: lists in the settings, the to-do panel and the event editor follow the theme.

## 0.6.2 — a crash fix

- Closing a window while the local monitoring strip was reading a slow sensor could stop the whole program
  (inside a host app too). The reading now finishes on its own first.

## 0.6.1 — small fixes

- Web interface: the chevron of the "Advanced" parts turns when they open, and the settings search field keeps its
  width on a narrow screen (it was squeezed to a small box).

## 0.6.0 — clearer settings, easy skill installs, updates inside SPM Studio

- **Pages named by what they contain.** Inside SPM Studio, the page that held Consensus and Zotero was called
  "SPM Studio"; it is now "Literature", with the book icon. A host app's pages appear only inside that host, never
  named after it. The confusing "Connections · From … · One source of truth" box is gone: the Literature page is
  the one place for those connections.
- **Tidier settings pages.** Flat sections (a title, then its content; no box inside a box), an "&" in a title is
  shown instead of disappearing, "Advanced" parts open and close with a chevron, buttons and text sit on one grid,
  and plain buttons, lists and check boxes follow the light or dark theme.
- **Add a skill by pasting what the skills website shows**: a GitHub address (repository, folder or SKILL.md page),
  `owner/repo`, an install command such as `npx skills add owner/repo --skill name` or `/plugin marketplace add
  owner/repo`, or the text of a SKILL.md. Commands are only read, never run: Agent Hub does the same install
  itself. Also "Import file" (.zip / .skill), "Import folder" and drag and drop. Before anything is installed you see
  a preview: name, description, source, every file (scripts marked), the commit or content it is pinned to, and
  which agents get it; a repository with several skills shows a checklist. Installed skills are listed with an
  on/off switch, "Check for update" (shows the changes before replacing anything) and Remove. Asking in a chat to
  install a skill shows the same preview, in the app window too.
- **"Check for update" of a skill** from a repository with several skills no longer reports a change every time.
- **Agents page, understandable at a glance**: one sentence on what an agent is, then one card each for Pi, Claude
  Code and Codex with what it does, its status ("Installed and signed in", "Installed, not signed in", "Not
  installed") and one button that fits (Install help, Sign in, Test). Paths, the host's Pi setup, Pi's router and
  the other details are in each card's "Advanced" part; nothing was removed.
- **Updates inside SPM Studio.** Agent Hub can now be updated on its own, without waiting for an SPM Studio
  release. The Updates page shows the version that comes with SPM Studio and the one in use; "Check for Agent Hub
  updates" downloads a newer release, checks its checksum, wheel hash and files, and keeps it in your user folder
  (never in SPM Studio's install folder). SPM Studio uses the newest version that fits it at its next start, falls
  back to its own copy if that version fails (and says so), and "Return to the bundled version" or "Use the previous
  version" go back. "Check for SPM Studio updates" is still there. The standalone app updates as before.
- **English only.** Agent Hub's own interface no longer names SPM Studio anywhere (a host's name comes from the
  host), and a test flags French words in the interface.
- For hosts: host contract 1.3 (page icons and intros, `agent_hub_versions()`, `versions.py`); see
  docs/INTEGRATION_CONTRACT.md.

## 0.5.0 — it works with your real tools, clearer settings, a calmer look

- **Every backend answers for real**, checked on a real computer with Pi, Claude Code, Codex and a local Ollama model,
  in both interfaces. Each reply shows which backend and which model answered (Codex now shows its model too).
- **The assistant knows its own setup.** Every backend gets a short, current note: which accounts are connected
  (Claude subscription, ChatGPT / Codex, Pi's own accounts, API keys, local models), which backend answers, the
  routing profile, the permissions mode and the skills. "Are you connected to my Claude subscription?" now gets a
  correct answer. No key, token or e-mail address is ever in it.
- **Ask another AI from the chat**: start a message with `@claude`, `@codex`, `@pi` or `@local` (the message box
  completes them), or write "ask Claude …". That one message goes to that AI, in the same chat, and the reply says
  who answered. A model you name is never replaced by the router.
- **No more doubled replies.** Some models stream a draft and then the final answer; the draft is now replaced by
  the final answer instead of being shown in front of it.
- **No emoji from other tools.** Status lines, tool names and model names passed through by Pi or its router are
  shown without emoji or symbols.
- **Usage rings for cloud accounts only.** Pi has no ring any more (it is a router); when Pi uses your Claude or
  ChatGPT account, that use counts in that account's ring. Each ring has a Refresh button ("updated 3 min ago");
  for Claude it sends one tiny request to read the 5-hour and weekly windows. Old values (more than 3 hours) are
  refreshed when Agent Hub opens; you can turn that off. When a provider reports nothing you see "not reported
  yet" and why, never a made-up number.
- **Settings, rebuilt** like SPM Studio's: General, AI accounts, Agents, Routing & usage, Permissions, Mode & server,
  Skills, Calendar · To-do · Email, Voice, Updates and About — each with one plain sentence at the top — plus one
  page named after the host app when Agent Hub runs inside one. Every option is still there and keeps its value;
  the search finds any option, also by its help text.
- **Updates page** in the standalone app: your version, the latest release with its changes, download with a
  checksum check, install, restart; optionally a check when the app starts. Inside SPM Studio, Agent Hub comes with
  SPM Studio and the page shows SPM Studio's update button.
- **One engine for Agent Hub and SPM Studio**, whichever you installed first: they use the same folder (chats,
  accounts, settings, skills) and connect to the engine that already runs instead of starting a second one. The
  newer engine serves both; an older one hands over when nothing is running. A window of one app hands the chats to
  the other when you open it there (unless agents are working).
- **Calmer look.** No coloured status blobs: a thin spinner while working, a line warning icon when a chat waits for
  you (accent colour) or failed (red), a small dot for a reply you have not read. Tab close buttons are a small line
  cross. Fewer toolbar icons: Calendar, To-do and Email moved to the sidebar with counts; help is in the More menu;
  the layout is one button. The model selector is a clean pill with a grouped list. Popups wrap their text and stay
  on screen at any size and scaling.
- Fixes found on the way: saving the settings without changes could change the default to-do list; the lock of the
  data folder could be taken from a running engine; a new engine could not be found by other apps until a window
  asked it for a token.

## 0.4.5 — questions from the host application, with earlier chats

- A question sent by the host application (SPM Studio's editors) right as the web panel opens now always lands in
  its new chat. With earlier chats present, the chat opened first could take the question, and the new chat then
  showed an empty message box.

## 0.4.4 — Windows

- Calendar events imported on Windows keep their time zone (the time-zone database is now installed there).
- Skills on Windows: disabling a skill removes it from Claude Code's, Codex's and Pi's skill folders again (also
  when Windows does not allow links and the skill was copied).
- A worktree's CI command written as a command line runs in the system's own shell (cmd on Windows).
- Tested on Linux, Windows and macOS for every change (public CI).

## 0.4.3 — host actions on the right thread

- In a host application (SPM Studio) using the web panel, actions the assistant asks the application to do (for
  example editing a document) and the companion's mood now run on the application's interface thread, as in the
  native panel.

## 0.4.2 — questions from the host application

- When a host application asks the assistant something (SPM Studio's editors, the to-do list) right as the
  panel opens, the question now waits until the page is ready and opens in a new chat, as in the native panel;
  before, it could be lost.

## 0.4.1 — host panel fix

- The web panel in a host window (SPM Studio) can be detached into its own window again: an older one-argument
  version of "detach" was still in the code and replaced the new one.

## 0.4.0 — your own engine: app, browser, iPhone, server

- **One engine for every window.** Agent Hub now runs as an engine that the app window, SPM Studio's panel, a
  browser and the iPhone all show at the same time, with the same live chats, replies and approval cards. Runs
  belong to the engine: closing every window never stops them, and after a restart a cut-off reply is marked
  *interrupted* with a Resume button.
- **New web interface**, the same everywhere (app window, SPM Studio panel, browser, iPhone), in the familiar line
  icons, light and dark, fully usable with the keyboard, working offline on this computer. The native interface
  is kept and stays the default until the web interface covers every feature (Settings › General › Interface).
- **iPhone**: add the page to the home screen and it opens like an app; notifications for approval cards,
  finished replies, calendar reminders and to-do deadlines; approve from the phone; voice input with the phone's
  microphone.
- **Three modes**, chosen at first start: Direct (a cloud API or a local model), Local agent (everything on your PC)
  and Remote agent (the same on your home server or a VPS). The server guide in the app explains every step, with
  a *Test connection* button; "Move my setup to a server" exports chats, projects and settings without any secret.
- **Server mode**: `agent-hub serve`, an installer for Linux servers (`install.sh`) and a Docker Compose file. The
  engine listens on the machine itself only; your devices reach it through Tailscale. Every device is paired once
  with a code or a QR code and can be revoked.
- **Keep running in the background** after closing the window (systemd, launchd or a Windows log-on task).
- **Worktrees**: a chat that changes a git repository works in its own copy and branch, so several agents can work
  on the same project at once. *Review changes* shows the diff and the local CI result; Merge is possible only
  when CI is green; Open PR, Keep working and Discard are on the same card.
- **Skills**: one library for Claude Code, Codex and Pi in the open Agent Skills format. Add a skill from a folder,
  a .zip / .skill file, a GitHub address or by asking in a chat; an approval card lists the files and scripts
  first, and the exact approved content is pinned (updates ask again). A GitHub address can also add a tool server
  (disabled until you enable it) or clone a project into `~/github`.
- **Shareable profile** (routing, skill list, project templates) with personal values removed automatically.
- **Privacy scan** as a test and a check before every push: no home paths, addresses, tokens or private names.
- Unchanged and still enforced in the engine: nothing is sent on your behalf (e-mail or anything else) without
  your click, whichever device you use; usage limits only as reported by the provider.

## 0.3.1 — robustness

- Delayed actions (banner hiding, stopping an agent, calendar scrolling, the event popup after a search) are tied
  to their window, so closing a window just before never raises an error.

## 0.3.0 — calendar, to-do, e-mail; the send rule; usage rings; new sidebar

- **Calendar** in the style of a web calendar: day, week, month and schedule views, mini month, several calendars
  with colours and show / hide, create by click or drag, move and resize by drag, recurring events (daily,
  weekly, monthly, yearly, custom RRULE, exceptions, "this / following / all events"), time zones, several
  notifications per event, keyboard shortcuts (d w m a t j k c /). Import / export .ics, read-only iCal / webcal
  subscriptions with a refresh interval, optional two-way sync with Google Calendar, Microsoft 365 / Outlook and
  iCloud / CalDAV (credentials in the system keyring). Desktop notifications, and a "missed / upcoming" summary
  on start.
- **To-do**: lists with colour and icon, tags, priority, deadline with optional time, start date, repeat,
  subtasks, notes, links to files, chats, e-mails and events; Today, Upcoming, Overdue, Completed; search, sort,
  filter, drag and drop; natural-language quick add ("call Bob friday 10am #admin !high"). A task with a
  deadline appears in the calendar, linked both ways by stable ids. A host's older to-do file is copied once
  (never modified).
- **E-mail**: IMAP / SMTP for any mailbox (presets, app passwords) and optional OAuth with your own client id
  (Gmail; Microsoft 365 / Outlook through Graph). The assistant reads, searches, summarises and drafts.
  Administrative e-mails (forms, home-office days, timesheets) become a to-do with the deadline and a form card
  that asks only for the missing values, fills the PDF and drafts the reply, shown side by side.
- **The send rule, in the engine**: sending, replying, forwarding or moving e-mail only creates an outbox item;
  it leaves when the user presses Send on the card that shows the full message (a one-time ticket bound to the
  exact content). Any other action that would send something away — a push, a pull request, an upload, a web
  form post, a mail command, an MCP tool that sends or publishes — asks every time, **also with full access**,
  and can no longer be stored as "Always allow". Full access now keeps the approval path open (Pi gate always
  loaded; Claude Code uses the permission tool instead of bypassing permissions; Codex runs without sandbox
  network).
- **Assistant tools** for calendar, to-do and e-mail, usable by every backend (`<hub-tool>` blocks): list,
  search, create, update, delete, free time, plan time ("plan 3 hours for the report this week"), reminders on
  its own initiative (dismissible cards), preparation / follow-up to-dos for events (never duplicated), plan the
  day. Changes to the user's own events and to-dos ask first unless full access is on.
- **Usage rings**: one per connected cloud account, in the provider's colour (also used in the model picker and
  under each reply), always visible; the share of the current limit window and the time to reset as **reported**
  by the provider (Claude Code rate-limit events, Codex session log, API rate-limit headers); otherwise "limit
  n/a". A click shows the 5-hour and weekly windows, reset times and the tokens / cost observed in Agent Hub.
- **Sidebar**: "Projects" header with a + button, folder icons in per-project colours, regular weight, muted
  counts, fold / unfold, elided names with the full name as tooltip, hover and selection highlights, a project
  menu (rename, colour, archive, delete with confirmation), "Recent chats" with relative times.
- **Full access button**: icon only, an octopus (its tentacles reach anything), accent colour when on.
- Host contract 1.1 (optional additions: organizer folder, older to-do files, reply follow-ups, extra
  instructions, settings pages, project actions, notifications, display filter). Hosts for 1.0 keep working.

## 0.2.1 — icons

- Every icon is now the SPM Studio line-icon set (24 px SVG, 1.75 stroke, round caps), coloured from the theme;
  new icons (brainstorm, dock, full access, layouts, archive, help, regenerate, final prompt, usage, warning) are
  drawn in the same style. No emoji or font symbols anywhere in the interface (enforced by a test). Status
  badges are vector shapes.

## 0.2.0 — first independent release (private)

Extracted from SPM Studio's private Agent Hub (beta.7) into its own package; one engine for every view.

- Independent package (`agent_hub`) with a host contract (`agent_hub.host`, contract 1.0): runs without SPM
  Studio; SPM-specific context, folders, Pi set-up, theme and integrations come from a host adapter.
- Views: standalone window, **dockable panel** for a host main window, **detached window**; detach / re-dock
  re-parents the same widget (no restart, no lost stream, approval, draft, attachment or scroll position).
- Shared store in a per-user folder; safe one-time copy of the SPM beta.7 store (original untouched); one owner
  process at a time (lock + local socket; a second start brings the owner to the front).
- New: brainstorming mode (engine-enforced, economical routing, budget, running specification, final prompt,
  Start execution with linked chats); voice input (click / push-to-talk, en/fr/de offline, optional cloud with
  consent); routing profiles (Eco, Balanced, Performance, Local only, Manual); direct connections (API keys in the
  keyring, local servers, multiple accounts, model discovery); usage ledger (reported vs estimated, quotas never
  invented); local monitoring strip; per-reply model, route, duration, tokens, cost; pin / archive / export;
  regenerate / edit / copy; drag-and-drop attachments; narrow mode; light & dark themes, SPM theme tokens;
  onboarding with four paths; settings in 15 categories.
- Kept from beta.7: projects and sorting, parallel chats, layouts, account capacity and queue, approvals (Claude
  Code MCP tool, Pi gate, Codex sandbox), access policy and "Always allow", GitHub through `gh`, every shortcut.
