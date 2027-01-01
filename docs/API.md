# Mona engine API (v1)

Base: the engine's address (`http://127.0.0.1:<port>` locally, `https://<server>.<tailnet>.ts.net` through
Tailscale Serve). JSON in and out unless stated. Every route needs `Authorization: Bearer <device token>`
except `GET /api/v1/hello` and `POST /api/v1/pair`. Routes marked *(engine computer)* accept only the engine
computer's own device token. Errors: `{"error": "…"}` with 400 (bad input), 401 (no / wrong token), 403
(refused — e.g. a changed message, a red CI, another device), 404, 409 (state conflict — e.g. a card already
answered), 421 (unknown host name), 504.

`tests/test_engine_api.py` checks that every route of the engine is listed here.

## Pairing and devices

| Method | Path | |
|---|---|---|
| GET | `/api/v1/hello` | name, version, API version, host contract, epoch, push availability (no token) |
| POST | `/api/v1/pair` | `{code, name}` → `{token, device}`; one-time code, rate limited (no token) |
| GET | `/api/v1/me` | this device |
| GET | `/api/v1/devices` | paired devices (name, kind, created, last seen — never the token) |
| POST | `/api/v1/devices/pairing` | *(engine computer)* `{name?, base?}` → `{code, seconds, link, qr}` (QR as SVG) |
| PATCH | `/api/v1/devices/{id}` | *(engine computer)* rename |
| DELETE | `/api/v1/devices/{id}` | *(engine computer)* revoke (open streams of that device close) |

## Files and project files

`{id}` of a project may be `general` (chats without a project).

| Method | Path | |
|---|---|---|
| POST | `/api/v1/files` | `?name=`; body: the file (any type, 5 GB at most; a big one is written to disk, never kept in memory) → `{id, name, size, kind, label, summary, error?, path, pages?, fields?, sheets?}` |
| POST | `/api/v1/files/from-path` | `{path}` of a file on the engine computer → the same (a copy; key and password files are refused, 403) |
| GET | `/api/v1/files/search?q=&where=&limit=` | files whose name matches, newest first (hidden and program folders skipped) |
| GET | `/api/v1/files/{id}` | description of an uploaded file |
| GET | `/api/v1/files/{id}/content` | the file itself |
| GET | `/api/v1/projects/{id}/library` | `{folder, files, archived, me, values, placeholders, missing, watches}` |
| GET | `/api/v1/projects/{id}/library/file?path=` | one project file |
| PUT | `/api/v1/projects/{id}/library/file` | `{path, content}` — a text file (instructions.md, playbooks/*.md); the old version is archived |
| DELETE | `/api/v1/projects/{id}/library/file?path=` | moves the file to the project's trash |
| POST | `/api/v1/projects/{id}/library/upload` | `?name=&section=&replace=`; body: a file kept in the project (default section: templates; .md → playbooks); a file of the same name is archived and replaced; `me.private.json` / `profile.private.json` are merged into the private values instead (the file is not kept) |
| POST | `/api/v1/projects/{id}/library/keep` | `{file_id \| path, section?}` — keep an uploaded or local file in the project |
| PUT | `/api/v1/projects/{id}/library/values` | `{scope: me\|project, values, replace?}` — private values (never exported) |
| GET | `/api/v1/watches` | `?chat=`; open "wait for this e-mail" watches |
| DELETE | `/api/v1/watches/{id}` | stop waiting |

## Live state

| Method | Path | |
|---|---|---|
| GET | `/api/v1/state` | `{epoch, seq, overall, runs: {chat: snapshot}, queue, interrupted, version, mode}` |
| GET | `/api/v1/events?since=&epoch=&wait=` | long-poll fallback: events after `since` (`resync` true when some were lost) |
| GET (WebSocket) | `/api/v1/stream` | first message `{"type":"auth","token":…,"since":n,"epoch":e}`; then `hello` and every event |

Events: `{seq, epoch, type, time, chat?, …}` — `run.state`, `run.delta` (text), `run.info`, `run.model`,
`run.activity`, `run.finished`, `run.final_prompt`, `chat.message`, `chats.changed`, `approval.asked` (card),
`approval.answered` (id, choice, device), `route.asked` / `route.answered`, `budget.asked` / `budget.answered`,
`tool.approval` / `tool.answered`, `tool.card`, `move.suggested`, `skill.approval` / `skill.answered`,
`skills.changed`, `worktree.changed`, `worktree.review`, `organizer.changed`, `outbox.sent`, `admin.found`,
`settings.changed`, `backends.changed`, `usage.changed`, `limits.changed`, `local.stats`, `devices.changed`,
`newspaper.progress`, `newspaper.ready`, `newspaper.failed`, `newspaper.print`, `newspaper.settings`,
`notify` (kind, title, text), `overall`, `library.changed` (project).

## Projects and chats

| Method | Path | |
|---|---|---|
| GET | `/api/v1/projects` | projects |
| POST | `/api/v1/projects` | `{name, instructions?, folder?}` |
| PATCH | `/api/v1/projects/{id}` | name, instructions, folder, colour, icon, pinned, archived, order |
| DELETE | `/api/v1/projects/{id}` | `?delete_chats` |
| POST | `/api/v1/projects/import` | body: an exported project, or a plain archive of files (.zip or .tar, 5 GB at most) → `{project, files, missing}` (a new project; private values are never in the file) |
| GET | `/api/v1/projects/{id}/links` | 0.31.4: `{links: [{kind, path, name, exists}], candidates: [{kind, path, name, modified, linked_to}], kinds}` — work linked to the project (kind `latex`, `slides`, `poster`, `cad` or `folder`) and what could be |
| POST | `/api/v1/projects/{id}/links` | `{kind, path, name?}` → `{project, chats_moved}`: links it (taken from any other project); its chats join this project |
| DELETE | `/api/v1/projects/{id}/links` | `?path=` → `{project}` |
| GET | `/api/v1/projects/{id}/export` | the shared part of the project as .zip: instructions, playbooks, templates, `profile.schema.json` (value names only) |
| GET | `/api/v1/chats` | `?project=&q=&archived=1|all` |
| POST | `/api/v1/chats` | `{project?, backend?, title?, mode?: "brainstorm"}` |
| GET | `/api/v1/chats/{id}` | the chat with its messages and the run snapshot |
| PATCH | `/api/v1/chats/{id}` | title, project, pinned, archived, backend, mode, budget |
| DELETE | `/api/v1/chats/{id}` | (stop it first) |
| POST | `/api/v1/chats/{id}/send` | `{text, backend?, attachments?: [{id} \| {path} \| {name, text}]}` — files are read into the prompt (any type); file paths written in `text` are attached too (setting `attach_paths`). The user message keeps `display` (what was typed) and `files` (for the cards) |
| POST | `/api/v1/chats/{id}/added` | messages sent while the agent works wait for the running task (`send` adds them; the run's `added` lists them): `{now: true}` interrupts the step and gives them at once, `{drop: id \| '*'}` takes them back |
| POST | `/api/v1/chats/{id}/stop` · `/regenerate` · `/resume` · `/edit-last` · `/final-prompt` | |
| POST | `/api/v1/chats/{id}/compact` | 0.27: `{notes?}` — the agent writes a summary of the chat (and, with `notes`, brings the project's notes file up to date); the chat then continues from it with a fresh context (its agent sessions start again) |
| POST | `/api/v1/chats/{id}/execute` | `{prompt, backend?}` → the new linked chat (brainstorming → execution) |
| POST | `/api/v1/chats/{id}/approval` | `{card, choice: allow|always|deny}` (outbound: "always" counts as allow once) |
| POST | `/api/v1/chats/{id}/route` | `{card, choice: alternative|queue|anyway}` |
| POST | `/api/v1/chats/{id}/budget` | `{card, choice: continue|stop}` |
| POST | `/api/v1/chats/{id}/tool` | `{card, allow}` (a change to the user's own event / to-do) |
| POST | `/api/v1/chats/{id}/move` | `{project}` |
| GET | `/api/v1/chats/{id}/worktree` | the chat's worktree (repo, path, branch, base, state, last CI) |
| POST | `/api/v1/chats/{id}/worktree/{action}` | `review` (commit, merge base, CI → card) · `merge` (green only) · `pr` · `keep` · `discard` · `venv` |
| GET | `/api/v1/worktrees` | every chat worktree |

## Models, usage, settings

| Method | Path | |
|---|---|---|
| GET | `/api/v1/backends` | models and agents found on the engine computer |
| POST | `/api/v1/backends/refresh` | detect again |

## GitHub (0.27, Settings › GitHub)

| Method | Path | |
|---|---|---|
| GET | `/api/v1/github` | `{installed, version, path, login, error, identity: {name, email}, git_uses_gh, can_install, login_flow: {state, code, url}}` — never a token |
| POST | `/api/v1/github/install` | download the newest GitHub CLI for this Linux computer, check it against the release checksums, put it in `~/.local/bin` (no root; on the Docker volume) |
| POST | `/api/v1/github/login` | start a device sign-in → `{state, code, url}`: type the code at github.com/login/device; when done, git uses it (`gh auth setup-git`) and commits get a name |
| POST | `/api/v1/github/login/cancel` | stop a sign-in that is waiting |
| POST | `/api/v1/github/logout` | sign out of GitHub |
| POST | `/api/v1/github/setup-git` | let git use the GitHub sign-in; give commits GitHub's private address when none is set |
| PUT | `/api/v1/github/identity` | `{name?, email?}` — the name and e-mail of commits (`git config --global`) |
| GET | `/api/v1/usage` | observed usage, provider-reported limits (`null` = nothing reported yet, with `reasons`), one ring per cloud account (`rings`) |
| GET | `/api/v1/settings/layout` | settings pages (one-sentence intros) and every option's label and help, for the search; `?pages=<json>` adds the host app's own pages (`[{title, icon, intro, place}]`, named by what they contain) |
| GET | `/api/v1/accounts` | sign-in states of Claude Code and Codex (names and states only, never a secret) and one plain line each |
| POST | `/api/v1/accounts/refresh` | look again for agents, sign-ins and local models, and refresh the usage rings |
| GET | `/api/v1/updates/check` | the latest Mona release: version, newer, changelog, wheel and checksum file |
| POST | `/api/v1/engine/handoff` | this computer only: a newer Mona asks for the data folder; accepted only when no agent is working (the windows reconnect to the newer engine) |
| POST | `/api/v1/updates/install` | this computer only: download the wheel, verify its SHA-256, install it (pipx / pip); `{hosted: true, needs: [1, 3]}` inside a host: also check the release pin (wheel and package tree hash) and unpack it into the user versions folder |
| GET | `/api/v1/updates/progress` | the running update: `{state, percent, message, version, error, current}` (with `{background: true}` the install returns at once) |
| GET | `/api/v1/research` | 0.12: research sources: Zotero (on, mode, library, key stored) and Consensus (on, signed in); no secrets |
| POST | `/api/v1/research/zotero/detect` | look for the Zotero app and its data folder on the computer that runs Mona |
| POST | `/api/v1/research/zotero/key` | `{key}`: store the zotero.org API key (keyring or the engine vault) |
| DELETE | `/api/v1/research/zotero/key` | forget the zotero.org API key |
| POST | `/api/v1/research/zotero/test` | test the Zotero connection: `{connected, message}` |
| POST | `/api/v1/research/consensus/signin` | `{origin}`: start the Consensus sign-in; answers `{url, state, paste}` (open `url`; with `paste` the user pastes the address the browser ends on) |
| GET | `/api/v1/research/consensus/callback` | where consensus.app sends the browser back (public, checked by the one-time `state`); shows a small page |
| POST | `/api/v1/research/consensus/finish` | `{address}`: finish the sign-in with the address the browser ended on |
| POST | `/api/v1/research/consensus/key` | `{key}`: use a Consensus API key instead of the sign-in |
| DELETE | `/api/v1/research/consensus` | sign out of Consensus (the token and the key are forgotten) |
| POST | `/api/v1/research/consensus/test` | test the Consensus connection: `{connected, message}` |
| POST | `/api/v1/research/search` | `{source: 'zotero' \| 'consensus', query, limit}`: one search (the chat commands /zotero and /consensus use it) |
| GET | `/api/v1/commands` | 0.12: the chat commands (`/claude`, `/research`, `/note` …) with their arguments, description and group |
| GET | `/api/v1/badges` | sidebar badges: `calendar` (events left today), `todo` (due today or overdue), `mail` (unread + drafts waiting) |
| POST | `/api/v1/usage/refresh` | refresh one ring now: `{group}` (`anthropic`: one tiny Claude Code request; `openai`: re-reads Codex's logs) |
| GET | `/api/v1/settings` | every setting (no secrets) |
| PUT | `/api/v1/settings` | change settings (keys with key / token / secret / password are refused) |
| GET | `/api/v1/settings/export` | the settings as a file to share (0.14; `?interests=1` adds Purrview's interests): never personal data, secrets or permissions |
| POST | `/api/v1/settings/import` | `{data, apply}`: what a settings file would change (`settings`, `newspaper`, `labels`); with `apply`, saved. Personal data, secrets and permissions in a file are ignored |
| GET | `/api/v1/providers` | provider catalogue and direct connections (`has_key`, never the key) |
| POST | `/api/v1/providers` | `{provider, model, label?, base?, api_key?}` (the key goes to the keyring / vault) |
| DELETE | `/api/v1/providers/{id}` | |
| PATCH | `/api/v1/providers/{id}` | 0.22: `{model, enabled: [...], label}` — the main model of an account and the other models it offers (each one a choice of its own in every model picker: `api:<id>:<model>`) |
| POST | `/api/v1/providers/models` | 0.22: the models an account offers — `{id}` of a saved account, or `{provider, base, api_key}` of one being added (the key is used for this request only) → `{models}`; Gemini lists only models that answer in a chat |

## The Code page (0.13)

Every route needs a device that may use the Code page: the engine computer, or a paired device when Settings › Code ›
Use from paired devices is on (on by default since 0.13.2; any device may turn it off, only the engine computer — or
`agent-hub code allow` on it — turns it on again; only the engine computer changes the Python interpreter). Every
route but the first three takes `folder` (an opened folder, or a Mona project's folder) in the query or the body;
`path` is relative to that folder and is refused when it leaves it.

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/code` | `{allowed, folders (recent), projects (Mona project folders), home}` |
| POST | `/api/v1/code/open` | `{path}`: open a folder (an absolute path; not a whole disk); answers the folder's description |
| GET | `/api/v1/code/peek` | `?path=`: a quick look for the start screen's cards `{files, count, languages, branch, readme}` (0.24) |
| POST | `/api/v1/code/mkdir` | `{path}`: a new empty project folder (0.24) |
| DELETE | `/api/v1/code/recent` | `?path=`: take a folder off the recent list |
| GET | `/api/v1/code/browse` | `?path=`: the folders inside a folder, to pick one to open |
| GET | `/api/v1/code/folder` | the folder: its Python (`venv`, `version`), run command, remembered tabs, jobs, changes waiting |
| PUT | `/api/v1/code/tabs` | `{open, active}`: the open tabs, remembered for the next visit |
| GET | `/api/v1/code/tree` | `?path=`: one folder's entries (folders first; `heavy` for .git, node_modules, venvs …) |
| GET | `/api/v1/code/file` | `?path=`: a file's text (`content`, `eol`, `encoding`, `mtime`) or `binary` / `too_large` |
| GET | `/api/v1/code/raw` | `?path=`: a file's bytes (pictures, PDFs and web pages in the preview) |
| PUT | `/api/v1/code/file` | `{path, content, base_mtime, force}`: save (line endings kept; `409` when it changed on disk since `base_mtime`) |
| DELETE | `/api/v1/code/file` | `?path=`: delete a file or a folder |
| POST | `/api/v1/code/create` | `{path, dir}`: a new file or folder |
| POST | `/api/v1/code/rename` | `{path, to}`: rename or move inside the folder |
| GET | `/api/v1/code/drafts` | unsaved edits kept on the engine (0.13.2): `{drafts: {path: {content, base_mtime, at}}}` |
| PUT | `/api/v1/code/draft` | `{path, content, base_mtime}`: keep an unsaved edit (removed when the file is saved, renamed or deleted) |
| DELETE | `/api/v1/code/draft` | `?path=`: drop it (the tab was closed without saving) |
| GET | `/api/v1/code/files` | every file of the folder (for Go to file), without the heavy folders |
| GET | `/api/v1/code/search` | `?q=`: file names and lines containing the text |
| POST | `/api/v1/code/format` | `{path, content}`: formatted text (`ruff` or `black` for Python when installed, JSON, tidy spacing) |
| POST | `/api/v1/code/watch` | the page shows this folder: `code.changed` events for changes made outside Mona for 30 s |
| GET | `/api/v1/code/python` | the folder's virtual environment and the Python used without one |
| POST | `/api/v1/code/venv` | create `.venv` (a job) |
| GET | `/api/v1/code/packages` | the installed packages (`pip list`) of the folder's Python |
| POST | `/api/v1/code/packages` | `{specs}`: `pip install` (names and versions, `-r <file>`, `-e .`, `-U`; anything else is refused) |
| DELETE | `/api/v1/code/packages` | `?name=`: `pip uninstall` |
| POST | `/api/v1/code/run` | `{path}` or `{command}`: run a file (Python in the folder's venv; node, bash, go … by extension) or the folder's run command; a job |
| PUT | `/api/v1/code/run-command` | `{command}`: the folder's run command (empty: Run runs the open file) |
| POST | `/api/v1/code/terminal` | `{command, cwd}`: a terminal command in the folder's venv (a job); `cd` answers `{state: 'cd', cwd}` |
| GET | `/api/v1/code/jobs` | the folder's jobs (runs, terminal commands, venv and pip) |
| GET | `/api/v1/code/jobs/{id}` | one job with its kept output (`[{stream, text}]`) |
| POST | `/api/v1/code/jobs/{id}/input` | `{text}`: a line for the program's input |
| POST | `/api/v1/code/jobs/{id}/stop` | stop the program (and the programs it started) |
| GET | `/api/v1/code/changes` | what an agent changed since you last approved: `[{path, status, added, removed, hunks}]` |
| GET | `/api/v1/code/changes/file` | `?path=`: one file's change with its old text and hunks |
| POST | `/api/v1/code/changes/accept` | `{path, hunk}`: keep one change (`hunk` empty: the whole file) |
| POST | `/api/v1/code/changes/reject` | `{path, hunk}`: put the old lines back (a new file is removed, a deleted one restored) |
| POST | `/api/v1/code/changes/accept-all` | keep everything |
| POST | `/api/v1/code/changes/reject-all` | undo every change waiting |
| POST | `/api/v1/code/chat` | the folder's chat with Mona (created once): its agent works in the folder itself, no worktree |
| GET | `/api/v1/chats/{id}/file` | `?path=`: a file listed under one of this chat's replies (`&as=text`: its readable text, for Word, Excel …); other paths are refused |

Events: `code.output {job, folder, stream, text}`, `code.job {job}`, `code.changed {folder, paths, by: agent / outside /
you / review}`, `code.python {folder, python}`, `code.packages {folder}`. `POST /api/v1/chats/{id}/send` takes
`context` (the Code page's open file, selection or output), sent to the model before the message.

## Linked applications (0.18)

Applications that work together with Mona (see INTEGRATION_CONTRACT.md, 1.7).

| Method | Path | |
|---|---|---|
| GET | `/api/v1/apps` | registered applications: `{id, name, version, live, state, folders}` |
| GET | `/api/v1/apps/{app}` | one application |
| PUT | `/api/v1/apps/{app}` | register: folders by category with their guides, instructions, request tags |
| DELETE | `/api/v1/apps/{app}` | forget the registration (its synced copies stay) |
| GET | `/api/v1/apps/{app}/sync/{key}` | manifest of a synced folder `{files: {path: {sha, size, mtime}}}` |
| GET / PUT / DELETE | `/api/v1/apps/{app}/sync/{key}/file` | one file of a synced folder (`?path=`, raw bytes) |
| PUT / DELETE | `/api/v1/apps/{app}/live` | what the open application shows `{state}` / it was closed |
| GET | `/api/v1/apps/{app}/requests` | requests for the open application (`?wait=25`, long poll) |
| POST | `/api/v1/apps/{app}/requests/{rid}` | its answer `{message, summary}` |
| POST | `/api/v1/apps/{app}/ask` | a page asks the open application `{request}` (waits up to 60 s) |

Events: `apps.changed {app}`, `apps.files {app, key, path}`.

## LaTeX and Presentations (0.18)

Projects are folders in `<documents>/LaTeX/` and `<documents>/Presentations/` (`<documents>` = `~/Documents/Mona`, or `<data>/documents` without a Documents folder). `path` is the project folder (LaTeX) or the `.spmdeck` file.

| Method | Path | |
|---|---|---|
| GET / PATCH | `/api/v1/docs/settings` | the pages' preferences (the sync token is never returned) |
| PUT | `/api/v1/docs/open/{kind}` | what a page shows `{path, file, line, slide, selection}` (`latex` or `slides`, for the agents) |
| POST | `/api/v1/docs/chat` | the Mona chat of a project `{kind, path}` → `{id}` |
| POST | `/api/v1/docs/import/{kind}` | a project sent as a zip (`?name=`; a linked application's older projects) |
| GET / POST | `/api/v1/docs/latex` | projects, templates, compilers / a new project `{name, template, folder}` (0.24: `folder` = where to create it; default `<documents>/LaTeX`) |
| POST | `/api/v1/docs/latex/import` | a project archive (.zip), or one file (a .tex) that becomes a new project (`?name=` the file's name) |
| POST | `/api/v1/docs/latex/open` | a project folder elsewhere on the engine computer (engine computer only) |
| GET / PATCH | `/api/v1/docs/latex/project` | files, main document, compiler, last compile (`?path=`) / `{path, main, engine}` |
| GET / PUT / DELETE | `/api/v1/docs/latex/file` | a project file; `PUT {path, file, content, base_mtime}` answers `conflict` when it changed |
| GET | `/api/v1/docs/latex/raw` | a file's bytes (pictures, PDFs) |
| POST | `/api/v1/docs/latex/create` | a new file or folder `{path, file, folder}` |
| POST | `/api/v1/docs/latex/rename` | rename `{path, file, to}` |
| POST | `/api/v1/docs/latex/upload` | upload a file (`?path=&file=`, raw bytes) |
| POST | `/api/v1/docs/latex/figure` | a figure into `figures/` (`?path=&name=`; SVG becomes PDF) → `{path}` |
| POST | `/api/v1/docs/latex/figure-text` | the text with a figure inserted at the cursor |
| POST | `/api/v1/docs/latex/packages` | the text with packages added to the preamble, and those not installed |
| POST | `/api/v1/docs/latex/table` | a table snippet |
| GET | `/api/v1/sync/roots` | 0.31.7: the folders of the desktop app's offline copy: `{roots: [{id, name, path, kind}], areas}` — the documents folder and the LaTeX projects / presentations opened from elsewhere |
| GET | `/api/v1/sync/manifest` | `?root=` → `{root, files: {path: [size, mtime, sha1]}}` (build files and raw videos left out) |
| GET | `/api/v1/sync/file` | `?root=&path=` → the file, streamed |
| PUT | `/api/v1/sync/file` | `?root=&path=&mtime=`, body: the content (up to 5 GB, written to disk as it arrives; the version it replaces goes to `.Trash-sync`) → `{path, size, mtime, sha1}`; raw videos refused (403) |
| POST | `/api/v1/sync/merge` | 0.31.9: `{store: projects/notes/todo/calendar, base, mine}` (each `{collection: {id: record}}`) → `{store, now}` — what the desktop app changed offline, merged three-way by id into the server's store |
| DELETE | `/api/v1/sync/file` | `?root=&path=` → the file moves to `.Trash-sync/<date>/` of the documents folder (kept 30 days) |
| GET | `/api/v1/docs/latex/synctex/forward` | 0.31.6: `?path=&file=&line=` → `{boxes: [{page, x, y, w, h}]}` — where a line of a .tex is in the PDF (points from the page's top left) |
| GET | `/api/v1/docs/latex/synctex/inverse` | `?path=&page=&x=&y=` → `{file, line}` — the line of the project that made that point of the PDF (`file` '' when none) |
| POST | `/api/v1/docs/latex/check` | `{text, language?}` → `{matches: [{offset, length, message, short, rule, kind, replacements}], language}` — spelling (`kind` spelling), grammar and style mistakes of a piece of LaTeX, offsets in that piece; `{off: true}` when turned off, `{retry: s}` when the server asks to wait |
| POST | `/api/v1/docs/latex/complete` | completions (commands, environments, labels, citations, files, packages) |
| POST | `/api/v1/docs/latex/outline` | outline and word count of a text |
| POST | `/api/v1/docs/latex/compile` | compile in the background `{path, clean, wait}` → `{compiling, result}` |
| GET | `/api/v1/docs/latex/compile` | `?path=&wait=` the running compilation and the last result, without starting one |
| POST | `/api/v1/docs/latex/stop` | stop the compilation |
| DELETE | `/api/v1/docs/latex/build` | delete the build files |
| GET | `/api/v1/docs/latex/pdf` | the PDF |
| GET | `/api/v1/docs/latex/zip` | the source zip |
| POST | `/api/v1/docs/latex/copy` | save as `{path, name}` |
| POST | `/api/v1/docs/latex/template` | save as template `{path, name, include_figures}` |
| GET | `/api/v1/docs/latex/words` | word count |
| GET / POST | `/api/v1/docs/latex/install` | the package manager / install or update packages `{packages, update}` |
| GET | `/api/v1/docs/latex/install/{id}` | progress of an installation |
| POST | `/api/v1/docs/latex/engine` | install Mona's own LaTeX engine into its data folder (no administrator) → a job as above |
| GET | `/api/v1/docs/latex/status` | 0.22: `{installed, engines, own, where, job, last, auto, hint}` — is there a LaTeX where Mona runs, and an install going on (one at a time: `…/latex/engine` answers the running job) |
| GET | `/api/v1/docs/latex/packages` | `?search=` packages by name or description (CTAN's catalogue) → `{packages: [{key, name, caption, installed}]}` |
| POST | `/api/v1/docs/latex/package` | `{name}` install one package with what the computer has → a job as above |
| GET | `/api/v1/docs/overleaf` | sync settings (whether a token is saved, never the token) |
| PUT | `/api/v1/docs/overleaf/token` | save or remove the Git token (keyring or vault) |
| POST | `/api/v1/docs/overleaf/run` | `{path, action: link | push | pull, project}` |
| POST | `/api/v1/docs/overleaf/import` | clone an online project as a new project |
| POST | `/api/v1/docs/overleaf/upload` | upload a file to an online project (`?project=&folder=&name=`) |
| GET / POST | `/api/v1/docs/slides` | presentations, layouts, templates / a new one `{name, template, size, folder}` (0.24: `folder` = where to save it) |
| POST | `/api/v1/docs/slides/import` | a .pptx file or a zip (`?name=&kind=pptx|zip`) |
| GET / PUT | `/api/v1/docs/slides/deck` | the presentation; `PUT {path, deck, base_mtime}` answers `conflict` when it changed |
| GET / POST | `/api/v1/docs/slides/media` | a picture, GIF or video / add one (`?path=&name=`; a PDF becomes PNG) |
| POST | `/api/v1/docs/slides/copy` | save as `{path, name}` |
| GET / POST | `/api/v1/docs/slides/template` | a template's theme (`?name=&path=`) / save as template |
| GET | `/api/v1/docs/slides/zip` | the presentation as a zip |
| POST | `/api/v1/docs/slides/pptx` | the .pptx export (LaTeX boxes and SVG pictures drawn by the page) |
| POST | `/api/v1/docs/slides/pdf` | PDF export of the slides drawn by the page |
| POST | `/api/v1/docs/slides/png` | PNG images of the slides drawn by the page, in a zip |
| POST | `/api/v1/docs/formula` | a LaTeX box as SVG `{source, color, width_pt, align, preamble}` |

### Posters (0.21)

A project is a folder of `<documents>/Posters/`: `project.json`, `abstract.json` (the abstract, its text as cleaned HTML), `poster.spmdeck` (the poster: a presentation with one page of a poster size, opened with the `slides` routes above) and `media/`. `project` is the folder's name.

| Method | Path | Purpose |
|---|---|---|
| GET / POST | `/api/v1/docs/poster` | projects, templates (abstract, poster), poster sizes, export formats, fonts / a new project `{title, event, deadline, abstract: template or "(none)", poster: bool, size, template}` |
| GET / PATCH / DELETE | `/api/v1/docs/poster/project` | one project (`?project=`) / `{project, title, event, deadline, status, notes}` / delete (the folder moves to `.trash`) |
| POST | `/api/v1/docs/poster/copy` | duplicate `{project, title}` |
| GET | `/api/v1/docs/poster/zip` | the project as a zip (`?project=`) |
| GET / POST / PUT | `/api/v1/docs/poster/abstract` | the abstract, its stylesheet (`{scope}` = the page) / create it `{project, template}` / save `{project, abstract, base_mtime}` (answers `conflict` when it changed) |
| POST | `/api/v1/docs/poster/styles` | the stylesheet of an abstract being edited `{abstract}` (page setup, fonts) |
| GET / POST | `/api/v1/docs/poster/media` | a figure (`?project=&file=media/…`) / add one (`?project=&name=`; a PDF becomes PNG) |
| POST | `/api/v1/docs/poster/export` | the abstract as a file `{project, format: pdf, docx, odt, rtf, html, md, tex, txt}` → `{name, mime, data (base64), pages, page_limit, warnings: [what could not be put in the file]}`; the interface asks where to save it (the app window's Save dialog, a browser's own, else its download folder) |
| POST | `/api/v1/docs/poster/import` | a file (`?name=&as=project|template&project=`): .docx, .html, .md, .txt become an abstract, .pptx, .zip, .spmdeck a poster, .json a template |
| POST / DELETE | `/api/v1/docs/poster/template` | save a project's abstract or poster as a template `{project, kind, name}` / delete one (`?kind=&name=`) |
| POST | `/api/v1/docs/poster/poster` | create the poster `{project, size, template, from_abstract}`: title, authors, text and figures of the abstract are placed on it |
| POST | `/api/v1/docs/poster/sync` | bring the poster up to date with the abstract `{project}` → `{changed, added}` |

### Assets, Scientific Graphics and document fonts (0.22)

| Method | Path | |
|---|---|---|
| GET | `/api/v1/docs/assets` | the Scientific Graphics kit (symbols, surfaces, frame and layout geometry), the user's library, colour favourites (`colours`: the preloaded Scientific Graphics group, then "My colours") and the palette theme |
| GET | `/api/v1/docs/assets/file` | `?id=symbol:<id>`, `surface:<id>` or a library id → the picture |
| POST | `/api/v1/docs/assets/place` | `{path, id}`: copy an asset into the deck's own `media/` → `{src, kind, w, h, name}` (portable: saved, copied, zipped with the deck) |
| POST | `/api/v1/docs/assets/layout` | `{path, id, mode?}`: a ready-made block, page, or surface frame (`frame:<surface>`) as native items for this deck's page, fitted and grouped → `{items, box, mode, name, group}` |
| POST | `/api/v1/docs/assets/add` | a picture as the body (`?name=&kind=asset|template&group=`); an SVG is cleaned (scripts, handlers, outside links) |
| PATCH / DELETE | `/api/v1/docs/assets/item` | rename, regroup, tag `{id, name, group, tags}` / delete (`?id=`) |
| POST | `/api/v1/docs/assets/duplicate` | `{id, name?}` |
| POST | `/api/v1/docs/assets/export` | `{ids: []}` (empty: everything) → a bundle `.zip` with `mona-asset-bundle.json` |
| POST | `/api/v1/docs/assets/import` | a bundle, a Scientific Graphics kit archive, a `.zip` of pictures, or one picture (`?name=`) → `{added, skipped, favourites}` |
| PUT | `/api/v1/docs/assets/favourites` | `{colours: ['#RRGGBB', …]}` — the user's own colours |
| POST | `/api/v1/docs/assets/studio` | `{name, width, height, edit?}`: a one-page drawing for the asset studio (`edit`: start from a copy of that asset) → `{path, edit, editable}` |
| POST | `/api/v1/docs/assets/studio/save` | `{path, picture (SVG text or PNG data address), name, edit, keep_original}`; with `edit` and `keep_original: false` the user's asset is replaced, otherwise a new one is added (the kit is never replaced) |
| POST / GET | `/api/v1/docs/assets/page` | keep a page as a template `{path, deck?, index, name}` / that template as a slide for this deck (`?path=&id=`, pictures copied, items scaled) |
| GET | `/api/v1/docs/fonts` | the font families documents can use where Mona runs, and the fonts added to Mona |
| POST | `/api/v1/docs/fonts/resolve` | `{families}` → `{fonts: [{requested, family, status: exact | substitute | fallback | none, styles, missing_styles, message}], problems}` |
| GET | `/api/v1/docs/fonts/face` | `?family=&style=regular|bold|italic|bolditalic` → the font file the editors load (the one the exports use) |
| POST / DELETE | `/api/v1/docs/fonts/add`, `/api/v1/docs/fonts/file` | add a font file (`?name=`, .ttf .otf .ttc) / remove one (`?name=`) |

Event: `docs.changed {kind: latex | slides | poster | settings, path, by: you | agent | compile | overleaf | abstract, …}`.

## Agents (0.24)

Specialist agents (Searcher, Reader, Writer, Synthesist, Reviewer, Planner, Coder and the user's own) are Markdown files
with a short front matter in `<data>/hub/agents/`. A chat or one message names the agents it asks (`agents` in
`POST /api/v1/chats`, `PATCH /api/v1/chats/{id}`, `POST /api/v1/chats/{id}/send`, or `@reviewer` in the text); none =
the model decides which to involve.

| Method | Path | What it does |
|---|---|---|
| GET / POST | `/api/v1/agents` | every agent `{agents}` / a new or changed one `{id?, name, mark, role, instructions, tools}` |
| POST | `/api/v1/agents/import` | a file in the body (`?name=`; .md, .txt, .json or a .zip of them), or `{url}` (a GitHub file, folder or repository: its `agents` or `.claude/agents` folder), or `{text, name}` |
| GET / PUT / DELETE | `/api/v1/agents/{id}` | one agent / change it / remove it (built-in agents come back as they were) |
| GET | `/api/v1/agents/{id}/file` | the agent as a Markdown file to share |

## PDF (0.24)

PDF files live in `<documents>/PDF/`; nothing needs a note.

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/pdf` | `{folder, files}` with pages, size and dates |
| GET / DELETE | `/api/v1/pdf/file` | `?name=`: a file / move it to the trash |
| POST | `/api/v1/pdf/import` | a file in the body (`?name=`): a PDF, or an office, text or picture file converted to PDF |
| POST | `/api/v1/pdf/run` | `{op, files, args, replace, name}`: merge, split, extract or delete pages, rotate, compress, pictures to PDF… |
| POST | `/api/v1/pdf/rename` | `{name, to}` |
| POST | `/api/v1/pdf/from-note` | `{note}`: copy a note's PDF into the PDF library |

## CAD (0.25)

Parts live in `<documents>/CAD/<Part>/`: `model.json` (the recipe of features — format in `<documents>/CAD/README.md`),
`preview.png`, `build/` (what the page reports after each build: `status.json` and four views, for Mona),
`sketches/` (pictures to build from) and `imports/` (STEP / STL files). The geometry is built by each device; the
engine keeps the files. The page's chat is `POST /api/v1/docs/chat {kind: "cad", path: <part>}`.

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/cad` | `{root, projects: [{project, title, modified, features, parts, preview, errors}]}` |
| POST | `/api/v1/cad` | `{title, model?}` → `{project, path}`: a new part (its own folder, a number added when the name is taken) |
| POST | `/api/v1/cad/import` | a file in the body (`?name=`): STEP or STL (a new part with an import feature), a model (.json) or a part's .zip |
| GET | `/api/v1/cad/model` | `?project=` → `{model, mtime, project, path}` |
| PUT | `/api/v1/cad/model` | `{project, model, base_mtime}` → `{mtime}`, or `{conflict, model, mtime}` when it changed since `base_mtime` |
| GET | `/api/v1/cad/stat` | `?project=` → `{mtime, status_mtime}` (the page asks every few seconds: Mona's and other devices' changes) |
| GET / POST | `/api/v1/cad/file` | `?project=&file=`: a file of the part / write the body there (only `sketches/`, `imports/`, `build/`, `preview.png`) |
| POST | `/api/v1/cad/rename` | `{project, title}` → `{project}` |
| POST | `/api/v1/cad/copy` | `{project, title?}` → `{project}` (with its sketches and imports) |
| DELETE | `/api/v1/cad/project` | `?project=`: moved to `CAD/.trash` |
| GET | `/api/v1/cad/zip` | `?project=`: the part's folder as a .zip |
| GET | `/api/v1/cad/script` | 0.26: a shape model: `?project=` → `{source, values, files, sources, mtime, path, node, key?}` (`key` only without Node.js on the engine: the page then builds and uploads under it) |
| PUT | `/api/v1/cad/script` | `{project, source?, values?, base_mtime?, client?}` → `{mtime, key?}` \| `{conflict: true, …}` |
| POST | `/api/v1/cad/build` | `{project}`: build on the engine (Node.js) when it is not up to date → `build/status.json` |
| GET | `/api/v1/cad/versions` | `?project=` → `{versions: [{n, at, by, note}]}` |
| GET | `/api/v1/cad/version` | `?project=&n=`: the source and values, or the model, of a version |
| POST | `/api/v1/cad/versions` | `{project, note?}` keep a version · `{project, restore: n}` go back to one |

## The desk beside a chat, the Workshop and boards (0.26)

A chat has a desk: tabs of the kinds `model`, `app`, `terminal`, `board` and `printers`, the same on every device (`chat.desk`).
Mona uses the same functions through the `mona-desk` tools of Claude Code and Codex. Events: `desk.changed` (`chat`, `desk`,
`client`), `run.step` (`chat`, `step`: a tool or a thought, begun or — with `took` — finished), `app.changed` and `app.state` (`app`,
`state`, `by`), `board.changed` (`board`, `by`: `mona` when she drew), `term.output` (`term`, `data`, `end`: the length of everything it printed) and `term.closed`,
`printers.changed`, `printer.changed` (`printer`), `slice.changed` (`slice` or `removed`), `slice.ask` (`slice`, `device`), and
`notify` with kind `print`. `client` is a random word of the page that made a change, so it can ignore its own echo.

| Method | Path | |
|---|---|---|
| PUT | `/api/v1/chats/{id}/desk` | `{tabs: [{id, kind, ref, title}], active, open, client?}` |
| POST | `/api/v1/desk/tool` | *(engine computer)* `{chat, tool, args}`: one call of the `mona-desk` tools → `{content}` \| `{error}` |
| GET | `/api/v1/live` | live apps `{apps: [{app, title, folder, modified, versions}], root}`; `app` is the secret part of its address |
| GET | `/api/v1/live/{app}` | `{title, entry, folder, state, mark, versions}` |
| PUT | `/api/v1/live/{app}/state` | `{state, client?}`: what the app keeps |
| POST | `/api/v1/live/{app}/log` | `{items: [{level, text, where}]}`: errors of the running app, for Mona |
| POST | `/api/v1/live/{app}/restore` | `{n}`: back to a version |
| GET | `/preview/{app}/{live or n}/…` | the files of the app, without a sign-in (the address is the secret), in a closed frame: no access to Mona, no network |
| POST | `/api/v1/terminals` | *(may use Code)* `{chat?, cwd?, cols, rows}`: a shell on the engine computer |
| GET | `/api/v1/terminals` | *(may use Code)* those open |
| GET | `/api/v1/terminals/{id}` | *(may use Code)* with `buffer` and `end` |
| POST | `/api/v1/terminals/{id}/input` | *(may use Code)* `{data}` |
| POST | `/api/v1/terminals/{id}/size` | *(may use Code)* `{cols, rows}` |
| DELETE | `/api/v1/terminals/{id}` | *(may use Code)* end it |
| GET | `/api/v1/boards` | `{boards: [{board, title, modified, preview}], root}` |
| POST | `/api/v1/boards` | `{title?}` → `{board}` |
| GET | `/api/v1/boards/{board}` | `{data: {items, paper}, mtime}` |
| PUT | `/api/v1/boards/{board}` | `{data, base_mtime?, client?}` → `{mtime}` \| `{conflict: true, data, mtime}` |
| PATCH | `/api/v1/boards/{board}` | `{title}` → `{board}` |
| DELETE | `/api/v1/boards/{board}` | to the trash of the Boards folder |
| GET | `/api/v1/boards/{board}/picture` | PNG |
| PUT | `/api/v1/boards/{board}/picture` | `?box=x0,y0,x1,y1` (the part of the board it shows); body: PNG (what Mona sees) |
| GET | `/api/v1/printers` | `{printers, accounts, models, slicer}`; a printer has `status`, `control`, `can_start`, `why`, `help`; never an access code |
| POST | `/api/v1/printers` | `{host, code, serial?, name?, model?}`: tried, then kept |
| POST | `/api/v1/printers/find` | `{seconds?}`: printers that announce themselves on the network |
| POST | `/api/v1/printers/accounts/code` | `{email, region}`: the maker sends a code by e-mail |
| POST | `/api/v1/printers/accounts` | `{email, region, code}` or `{token, region}` → `{account, added}` |
| POST | `/api/v1/printers/accounts/{id}/refresh` | look for new printers |
| DELETE | `/api/v1/printers/accounts/{id}` | sign out |
| PATCH | `/api/v1/printers/{id}` | `{name?, model?, nozzle?}` |
| DELETE | `/api/v1/printers/{id}` | forget it and its access code |
| POST | `/api/v1/printers/{id}/act` | `{action: pause, resume, stop, light, speed, bed, nozzle or refresh, value?}` → `{confirmed}`; 409 with the reason when the printer refuses |
| GET | `/api/v1/printers/{id}/camera` | the newest picture (JPEG) |
| POST | `/api/v1/printers/{id}/match` | `{filaments: [{type, color}]}` → the loaded slot that suits each |
| POST | `/api/v1/printers/{id}/check` | `{slice, mapping?}`: what a start would do, or why not |
| POST | `/api/v1/printers/{id}/print` | `{slice, mapping?, options}`: send the file and start |
| GET | `/api/v1/slices` | `{slices, slicer}` |
| POST | `/api/v1/slices` | `{project, printer, options: {quality, infill, supports, brim, walls, copies, plate, material}, slots?}`: slice a model |
| POST | `/api/v1/slices/file` | body: a sliced `.gcode.3mf` (`?name=`) |
| GET | `/api/v1/slices/{id}` | state, time, grams, layers, filaments |
| DELETE | `/api/v1/slices/{id}` | delete it (stops a running one) |
| GET | `/api/v1/slices/{id}/picture` | PNG |
| GET | `/api/v1/slices/{id}/file` | the sliced file |
| GET | `/api/v1/slices/{id}/job` | the settings and shapes, for the desktop app that slices for a server |
| POST | `/api/v1/slices/{id}/result` | `{data}` (base64) or `{error}` from that app |
| POST | `/api/v1/slicer/install` | `{file?}`: install OrcaSlicer 2.4.2 on the engine computer (or use a file that was found there); `slicer.installing` says `{state, percent, step, error}`, `slicer.cannot` why it cannot be installed there |
| POST | `/api/v1/slicer/helper` | `{slicer, name}`: a desktop app says it can slice (heartbeat) |

## Skills and tool servers

| Method | Path | |
|---|---|---|
| GET | `/api/v1/skills` | installed skills, waiting approval cards, agent skill folders, MCP servers |
| POST | `/api/v1/skills/prepare` | `{input}` (anything pasted into "Add a skill": GitHub URL, `owner/repo`, `npx skills add …` / `/plugin marketplace add …` — read, never run — or a SKILL.md text), `{source}` (folder, .zip / .skill path, GitHub or git URL), `{files: [{path, data}]}` (a folder, base64) or a .zip body → preview card (files, scripts, pinned commit or content hash, agents, checklist of skills) |
| POST | `/api/v1/skills/approve` | `{id, hash}` — installs exactly the content that was shown |
| POST | `/api/v1/skills/reject` | `{id}` |
| PATCH | `/api/v1/skills/{name}` | `{enabled}` |
| DELETE | `/api/v1/skills/{name}` | uninstall |
| POST | `/api/v1/skills/{name}/update` | fetch again; a change returns a new approval card |

## Calendar, to-do, e-mail

| Method | Path | |
|---|---|---|
| GET | `/api/v1/calendar/calendars` | |
| POST | `/api/v1/calendar/calendars` | `{name, color?}` |
| PATCH | `/api/v1/calendar/calendars/{id}` | name, colour, visible, order |
| POST | `/api/v1/calendar/subscriptions` | `{url, name?}` (read-only iCal / webcal) |
| GET | `/api/v1/calendar/events` | `?start=&end=` → occurrences, each with `link` (the detected meeting link or null) |
| POST | `/api/v1/calendar/events` | event fields (title, start, end, all_day, calendar, rrule, reminders, location, description, `kind: event|meeting|task|ooo|focus`, `conference`, `meeting_reminder`); `kind: task` creates a linked to-do |
| PATCH | `/api/v1/calendar/events/{id}` | fields + `instance`, `scope: this|following|all` |
| DELETE | `/api/v1/calendar/events/{id}` | `?instance=&scope=this|following|all` → `{deleted, undo}` |
| POST | `/api/v1/calendar/restore` | `{undo}` from a DELETE: puts the event (and its to-do) back |
| POST | `/api/v1/calendar/link` | `{conference, location, description}` → `{link}`: the meeting link the editor shows |
| GET | `/api/v1/calendar/search` | `?q=` |
| GET | `/api/v1/calendar/ics` | export (`text/calendar`), `?calendar=` |
| POST | `/api/v1/calendar/ics` | import (`text/calendar` body), `?name=` |
| GET | `/api/v1/todo/lists` | lists, counts, tags |
| POST | `/api/v1/todo/lists` | `{name, color?, icon?}` |
| GET | `/api/v1/todo/tasks` | `?view=today|upcoming|overdue|completed|open|list:<id>&q=&tag=&sort=` |
| POST | `/api/v1/todo/tasks` | task fields |
| POST | `/api/v1/todo/quick` | `{text, list?}` natural-language quick add |
| PATCH | `/api/v1/todo/tasks/{id}` | fields, or `{done}`, or `{subtask, subtask_done}` |
| DELETE | `/api/v1/todo/tasks/{id}` | |
| GET | `/api/v1/notes` | the notes (`?q=`, `?project=`, `?tag=`, `?task=`, `?event=`, `?archived=1`): list with previews, and every tag |
| POST | `/api/v1/notes` | `{title, body, project, tags, pinned, task, event}`: a new note |
| GET | `/api/v1/notes/{id}` | one note with its text and `version` |
| PUT | `/api/v1/notes/{id}` | change it; with `base` (the version the editor started from) a change made meanwhile elsewhere answers 409 with the current note |
| DELETE | `/api/v1/notes/{id}` | delete a note |
| POST | `/api/v1/notes/import` | 0.15: the request body is a file (`?name=`, `?project=`, `?tags=`); Markdown and text become editable notes (`kind` `md` / `txt`), anything else a file note (`kind` `file`, with `file: {name, mime, size, sha, rev}`); `?as=file` keeps a Markdown or text file as a file |
| GET | `/api/v1/notes/{id}/file` | the note's file (a text note: its text); HTML and other text files are sent as plain text |
| PUT | `/api/v1/notes/{id}/file` | a new version of the file (body; `?name=`, `?highlights=0` drops the highlights); the earlier one stays for Undo |
| POST | `/api/v1/notes/{id}/undo` | back to the earlier version (up to five are kept) |
| GET | `/api/v1/notes/{id}/text` | `{text, truncated, chars}`: the text read from the file (or the note's text); `?max=` |
| POST | `/api/v1/notes/{id}/highlights` | `{add: {page, rects: [[x1, y1, x2, y2] in PDF points], text, note, color}}`, `{change: {id, color, note}}` or `{remove: id}`; answers `{highlights}`. Merged on the engine: never a conflict |
| PUT | `/api/v1/notes/{id}/position` | `{page, zoom, top}`: where reading stopped, for the next device (event `notes.position`) |
| GET | `/api/v1/notes/tools` | the operations (`op`, what they work on, `in_place`) and which of pypdf, Pillow and PyMuPDF are installed |
| POST | `/api/v1/notes/{id}/tool` | `{op, args, others, as_new}`: run one operation (`pdf.compress`, `pdf.rotate`, `pdf.keep`, `pdf.delete`, `pdf.reverse`, `pdf.extract`, `pdf.split`, `pdf.merge`, `pdf.protect`, `pdf.unlock`, `pdf.metadata`, `pdf.sign` (`{placements: [{page, rect, signature}]}`), `pdf.annotate`, `pdf.text`, `pdf.images`, `image.edit`, `image.compress`, `image.convert`, `image.pdf`, `text.pdf`); answers `{note}` (changed in place, Undo keeps the old file) or `{created: [notes]}`, and `text` |
| POST | `/api/v1/notes/tools/merge` | `{ids}`: PDFs merged, or pictures put into one PDF, as a new note |
| POST | `/api/v1/notes/{id}/ask` | `{question, selection, page}`: a message in the note's own chat (made the first time) with the note's text and the passage; answers `{chat, run}` |
| POST | `/api/v1/notes/{id}/prompt` | 0.22: `{backend, text?, style?}` — the chosen model rewrites the note (or `text`) as a structured prompt, in a hidden chat of its own → `{job}` |
| GET / DELETE | `/api/v1/notes/prompt/{job}` | `{state: running | done | error | asking, text, model, backend, error}` (the hidden chat is removed once read) / cancel |
| POST | `/api/v1/notes/{id}/images` | 0.23: the body is a picture (`?name=`): photos are turned upright and made at most 2400 px, SVG is made safe; answers `{name, ref, size}` where `ref` is the Markdown to put in the note, `![caption](picture:name)`. Pictures no longer in the note are deleted a day later, all of them with the note |
| GET | `/api/v1/notes/{id}/images/{name}` | 0.23: a picture of the note |
| POST | `/api/v1/capture` | 0.23: the body is a photo of paper; `?kind=notes|todo|sketch&backend=<key or auto>` (`&local=1`: a sketch traced on this computer, no model). The photo is kept in memory or, for Claude Code and Codex, in a private temporary folder, and deleted as soon as the model has read it, with the agent's record of that session → `{id, state: running, label}` |
| GET / DELETE | `/api/v1/capture/{job}` | 0.23: `{state: running | done | error | cancelled, result, error, model, photo_kept: false}`; `result` is `{title, markdown, drawings: [svg]}` (notes; `[[drawing N]]` marks where each drawing goes), `{list, tasks: [{title, done, due, priority, notes, subtasks}]}` (todo) or `{svg, title, traced?}` (sketch). Read once, then forgotten / cancel |
| GET | `/api/v1/signatures` | 0.16: the saved signatures `{signatures: [{id, name, width, height, created}]}` |
| POST | `/api/v1/signatures` | 0.16: the body is a picture (a drawn PNG, or a photo or scan of a signature; a light background becomes transparent, the border is cut); `?name=` |
| GET | `/api/v1/signatures/{sid}/image` | 0.16: the signature as a transparent PNG |
| PUT | `/api/v1/signatures/{sid}` | 0.16: `{name}` |
| DELETE | `/api/v1/signatures/{sid}` | 0.16: delete a signature (PDFs already signed keep it) |
| GET | `/api/v1/todo/notes` | the notes page: `{notes, version, updated}` |
| PUT | `/api/v1/todo/notes` | `{notes, base}`: save; with `base` (the version the editor started from) a change saved meanwhile elsewhere answers 409 with the current notes |
| GET | `/api/v1/mail/presets` | the mail providers (servers and hints) and whether passwords are kept safely |
| POST | `/api/v1/mail/accounts` | add an IMAP account (`address`, `preset` or servers, `password`, `aliases`, `display_name`) |
| POST | `/api/v1/mail/accounts/test` | connect with the fields as typed: the folders, or why not |
| PATCH | `/api/v1/mail/accounts/{id}` | change an account (and its password) |
| DELETE | `/api/v1/mail/accounts/{id}` | remove an account and its password |
| GET | `/api/v1/mail/accounts` | (no passwords) |
| GET | `/api/v1/mail/messages` | `?account=&folder=&q=&cached=0|1` |
| GET | `/api/v1/outbox` | waiting items with their digest |
| POST | `/api/v1/outbox/{id}/send` | `{digest}` of the message shown on the card — the only way anything is sent |
| PATCH | `/api/v1/outbox/{id}` | edit (the digest changes: review again) |
| DELETE | `/api/v1/outbox/{id}` | discard |
| GET | `/api/v1/reminders/summary` | missed / upcoming / overdue counts at start |

## Notifications and voice

| Method | Path | |
|---|---|---|
| GET | `/api/v1/push/key` | the engine's VAPID public key |
| POST | `/api/v1/push/subscribe` | `{subscription, kinds?}` for this device |
| DELETE | `/api/v1/push/subscribe` | this device |
| POST | `/api/v1/push/test` | |
| GET | `/api/v1/voice/status` | offline engine and model present, language, cloud consent |
| POST | `/api/v1/voice/transcribe` | body: 16-bit mono PCM (`?rate=16000`) or WAV → `{text}` |

## Purrsuit (0.28)

A lesson is a chat with `mode: "learn"` (all the chat routes apply). Its replies carry `<learn-…>` blocks
(`map`, `step`, `quiz`, `predict`, `plot`, `anim`, `record`; see `agent_hub/learn/blocks.py`). A quiz answer is sent
with `POST /api/v1/chats/{id}/send` and `learn: {node, correct, kind, block, choice}`, kept on the message.
Events: `learn.anim` (`id`, `state`: queued, rendering, ready, failed, `error`, `scene`), `learn.record` (`chat`,
`ideas`, `links`), `learn.install` (installing Manim).

| Method | Path | |
|---|---|---|
| GET | `/api/v1/learn` | `{sessions: [{id, title, goal, total, done, phase, answered, right, from, of, updated}], ideas, manim}` |
| POST | `/api/v1/learn/start` | `{topic}`, `{from: chat, upto?, focus?}` (Learn this) or `{practice: session}`, with `backend`, `model`, `effort` → the new lesson (its first message is sent) |
| GET | `/api/v1/learn/record` | the knowledge record: `{ideas: [{id, text, session, title, ts}], links: [{from, to, why, session}]}` |
| PATCH | `/api/v1/learn/record/{id}` | `{text}`: correct an idea (its links follow) |
| DELETE | `/api/v1/learn/record/{id}` | forget an idea (and the links that use it) |
| POST | `/api/v1/learn/anim` | `{code}` → `{id, state}`: render a scene once (checked first) |
| GET | `/api/v1/learn/anim/{id}` | its state · `/video`: the MP4 |
| GET | `/api/v1/learn/manim` | `{available, python, latex, ffmpeg, install, system_libs}` |
| POST | `/api/v1/learn/manim/install` | install Manim in Mona's own environment (`<data>/learn/manim`) |

## Astrophoto (0.29)

A picture is a folder in `<default folder>/Astrophoto/<id>/`: the file as it was imported (never changed) and
`astro.json` (`title`, `recipe`, `history`, `redo`, `rev`, `note`). The recipe has one entry per step, applied in this
order: `frame`, `background`, `calibrate`, `stretch`, `noise`, `stars`, `sharpen`, `colour`, `curves`
(`agent_hub/astro/process.py`: `DEFAULTS`, `LIMITS`). Previews and the working copy are in `<data>/cache/astro`.
Events: `astro.list` (added, renamed, deleted), `astro.changed` (`image`, `rev`, `by`: you | mona, `client`), `astro.job` (`job`:
a stacking's progress, 0.30). Stacking options: `agent_hub/astro/planetary.py` (`Options`); also on the command line,
`mona-stack --help`.

| Method | Path | |
|---|---|---|
| GET | `/api/v1/astro` | `{pictures: [{id, title, source, width, height, format, bits, object, made, modified, rev, steps_on, edited, can_undo, can_redo, note}], root}` |
| POST | `/api/v1/astro/upload` | `?upload=&offset=`, a part of a file as the body (at most 60 MB a part) → `{upload, size}`; the first part without `upload` |
| POST | `/api/v1/astro/import` | `{upload, name, title?}` → the new picture (TIFF, FITS, PNG, JPEG) |
| GET | `/api/v1/astro/{id}` | the picture with `recipe`, `histogram` (`r`, `g`, `b`, `l`, `clipped_black`, `clipped_white`), `stats`, `framed_size`, `formats`, `defaults`, `stars` (0.31.3: `{program, path, chosen, used: builtin or program, note}`) |
| PUT | `/api/v1/astro/{id}` | `{recipe}` (all of it) or `{change}` (only what moves), `group?` (quick changes of one thing: one step to undo), `client?` → `{rev, histogram, stats, changed, star_method, star_note}` |
| GET | `/api/v1/astro/settings/stars` | 0.31.3: the star-removal program of this computer → `{found, path, command, chosen}` |
| PUT | `/api/v1/astro/settings/stars` | `{program}`: its file, folder, or a command with `{input}` and `{output}`; empty: looked for by itself (devices that may use the Code page) → as above |
| POST | `/api/v1/astro/{id}/auto` · `/undo` · `/redo` · `/duplicate` | the automatic start, undo, redo, a copy |
| PATCH | `/api/v1/astro/{id}` | `{title?}` (rename), `{note?}` |
| DELETE | `/api/v1/astro/{id}` | to `.trash` in the Astrophoto folder |
| GET | `/api/v1/astro/{id}/preview` · `/thumb` · `/before` (`?crop=0`: not cropped) | JPEG |
| GET | `/api/v1/astro/{id}/region` | `?box=x0,y0,x1,y1`: a part at full size (fractions of the framed picture), JPEG |
| GET | `/api/v1/astro/videos` | `?path=` a folder on the engine computer → `{path, videos: [{name, path, size}], pictures}` (devices that may use the Code page) |
| POST | `/api/v1/astro/stack` | `{paths?: [video, SER or folder on the engine computer], uploads?: [{upload, name}], options?, together?, title?}` → the job; one runs at a time |
| GET | `/api/v1/astro/sessions` | 0.30.1: the videos open on the stacking screen: `{sessions: [{id, videos: [{name, state, searched, count}], together, made, job}]}` |
| POST | `/api/v1/astro/sessions` | `{paths?, uploads?, options?}` → the session (as below) |
| GET | `/api/v1/astro/sessions/{id}` | `?video=` its number → `state` (ready, running, paused, done), `width`, `height`, `count`, `records` `[[frame, x, y, radius, sharpness, marks]]` (1 found, 2 cut by the edge, 4 shown by the user), `used` (frames in the stack), `picks`, `side`, `region`, `options`, `speed` |
| PATCH | `/api/v1/astro/sessions/{id}` | `{video, options?, region? (side in pixels, 0: automatic), picks?: {frame: true, false, null}, together?, speed? (0: fastest), title?}` → `{used, picks, side, …}` |
| DELETE | `/api/v1/astro/sessions/{id}` | close it (videos sent for it are deleted) |
| POST | `/api/v1/astro/sessions/{id}/search` | `{video, do: play, pause, stop, forget, from?}` |
| GET | `/api/v1/astro/sessions/{id}/live` | `?video=&after=&width=&bright=`: the frame being searched (`image`, base64 JPEG) and the records after a frame; waits up to a second |
| GET | `/api/v1/astro/sessions/{id}/look` | `?video=&frame=&width=&bright=&fresh=`: any frame with its record (`guess`: not searched yet) |
| POST | `/api/v1/astro/sessions/{id}/show` | `{video, frame, shape: [[x, y]…]` or `box: {x, y, size}}`: this is the planet |
| GET | `/api/v1/astro/sessions/{id}/cutouts` | `?video=&frames=1,2,3` → `{cutouts: {frame: [base64 JPEG, side]}}` |
| POST | `/api/v1/astro/sessions/{id}/stack` | `{title?, alone? (Mona chooses)}` → the job |
| GET | `/api/v1/astro/jobs` | `{jobs: [{id, state: queued, running, done, failed, cancelled, stage, done, total, names, current, pictures, error, options}]}` |
| DELETE | `/api/v1/astro/jobs/{id}` | stop a stacking |
| GET | `/api/v1/astro/{id}/export` | `?format=` `tif16`, `tif32`, `png16`, `png`, `jpg`, `fits`: the full picture with its settings |

## Purrview (0.9)

A personalised newspaper of scientific papers (see [NEWSPAPER.md](NEWSPAPER.md)). `{id}` is an edition (`2026-12-07`,
or `2026-12-07-2` for a second edition of the day); `{article}` is an article's `key` (a URL-safe id in the edition).
Events on the stream: `newspaper.progress` (`edition`, `stage`, `index` of `stages`, `done`, `total`),
`newspaper.ready` (`edition`), `newspaper.failed` (`edition`, `error`), `newspaper.print` (`edition`, `devices`,
`printer`, `copies`, `duplex`, `paper`: the paired desktops that should print it), `newspaper.settings`, and
`notify` with kind `newspaper` ("Today's paper is ready", "Library sign-in needed").

| Method | Path | |
|---|---|---|
| GET | `/api/v1/newspaper/status` | `{running, edition, progress, unread, next, renderer, enabled}` |
| GET | `/api/v1/newspaper/check` | is Purrview set up to read and explain papers: `{checks: [{level: ok|warn|bad, title, text, page}]}` |
| GET | `/api/v1/newspaper/editions` | editions, newest first (`id, date, number, status, reading_minutes, read, titles, has_pdf`) and `unread` |
| GET | `/api/v1/newspaper/editions/{id}` | one edition: masthead fields, `articles` (with each one's `feedback`), `sources`, `usage`, `notes`, `progress`; `?read=1` marks it read |
| GET | `/api/v1/newspaper/editions/{id}/html` | the private copy as one HTML page (figure images allowed) |
| GET | `/api/v1/newspaper/editions/{id}/pdf` | the print PDF (rendered within the page limit when missing; `?fresh=1` renders again) |
| POST | `/api/v1/newspaper/editions/{id}/print` | `{where?: engine\|device}` — print now on the engine's printer, or send `newspaper.print` to the paired desktops online |
| POST | `/api/v1/newspaper/run` | "Prepare an edition now" → `{edition}` (respects the daily budget; 409 while one is being prepared) |
| POST | `/api/v1/newspaper/editions/{id}/articles/{article}/rate` | `{quality?, relevance?}` (1–5 each) → the article's feedback |
| POST | `/api/v1/newspaper/editions/{id}/articles/{article}/tag` | `{tags}`: Too long, Too technical, Unclear figure explanation, Great pick, Not my field |
| POST | `/api/v1/newspaper/editions/{id}/articles/{article}/comment` | `{text}` |
| POST | `/api/v1/newspaper/editions/{id}/articles/{article}/star` | `{star}` — keep the article after the retention period |
| POST | `/api/v1/newspaper/editions/{id}/articles/{article}/fulltext` | "Get full text": open access, then the library now (counts toward the daily maximum); the article is written again → `{ok, rewritten?, reason?, signin?}` |
| POST | `/api/v1/newspaper/editions/{id}/articles/{article}/upload` | body: a PDF the user has → the article is written again from it |
| GET | `/api/v1/newspaper/editions/{id}/articles/{article}/pdf` | the cached legal copy (`application/pdf`), else `{url}`: the open-access link, else the DOI link (through the library prefix when set); `?url=1` never sends the file |
| POST | `/api/v1/newspaper/editions/{id}/articles/{article}/write` | 0.16: "Write it now" — written (again) from the kept PDF, a full text found now, or the abstract → `{ok, rewritten, reason?}` |
| GET | `/api/v1/newspaper/editions/{id}/articles/{article}/figure/{n}` | 0.16: figure `n` of the article as PNG, cut from its PDF (404 when there is no picture of it) |
| POST | `/api/v1/newspaper/editions/{id}/articles/{article}/discuss` | a new chat in "Research & literature" with the stored presentation and extracted text → `{chat, title, files}` (no download, no new summary) |
| GET | `/api/v1/newspaper/printers` | `{printers, default, system: cups\|windows, error, renderer, devices}` (devices: paired desktops online that can print) |
| POST | `/api/v1/newspaper/printers/test` | print a test page on the chosen printer |
| GET | `/api/v1/newspaper/printing/check` | 0.14: PDF renderer (WeasyPrint version, or why it does not load), CUPS (installed and reachable), printers with their status, the printer used, last success and last error, the problems in plain words and what an administrator must install |
| POST | `/api/v1/newspaper/printing/repair` | install the missing Python parts (WeasyPrint, PyMuPDF, pypdf) into Mona's own folder (`~/.local/share/agent-hub-extras`) |
| GET | `/api/v1/newspaper/printing/test-pdf` | a one-page PDF made like the edition's, without a printer |
| POST | `/api/v1/newspaper/printing/print-latest` | print the latest edition now (`{where}` optional) |
| POST | `/api/v1/newspaper/print-device` | `{desktop: true, name, printers}` — a paired desktop app says it is online and can print (heartbeat) |
| GET | `/api/v1/newspaper/settings` | every Purrview setting, `has_library_password` / `has_library_session` (never the secrets), `renderer`, `feed_token` (when the feed is on), `library_state` |
| PUT | `/api/v1/newspaper/settings` | change settings; `library_password` is accepted and goes to the keyring / vault (write-only) |
| POST | `/api/v1/newspaper/library/signin` | `{url, host, method}`: the proxy's sign-in page to open in a window |
| POST | `/api/v1/newspaper/library/session` | `{cookie}` — the session cookie after signing in (write-only, kept in the keyring / vault until it expires) |
| GET | `/api/v1/newspaper/library/status` | `{enabled, state: ok\|expired\|none, has_library_session, used_today, remaining}` |
| POST | `/api/v1/newspaper/library/test` | `{doi}` → which way a full text was found now (`open-access` or `library`) |
| GET | `/api/v1/newspaper/notes` | the writing notes and the number of comments |
| PUT | `/api/v1/newspaper/notes` | `{notes}` (300 words at most) |
| POST | `/api/v1/newspaper/notes/regenerate` | condense every comment again (one small model call) |
| GET | `/api/v1/newspaper/crew` | the research crew: practice counts, notebook size, each role's lessons, practice notes |
| POST | `/api/v1/newspaper/crew/learn` | practise on every stored edition not learned yet, and rewrite the crew's skills |
| POST | `/api/v1/newspaper/crew/reflect` | the weekly reflection now (one small model call) |
| PUT | `/api/v1/newspaper/crew/notes` | `{notes}`: edit the practice notes |
| POST | `/api/v1/newspaper/crew/forget` | `{confirm: true}`: start the practice again |
| POST | `/api/v1/newspaper/feed/token` | a new feed token (the old feed address stops working) |
| GET | `/api/v1/newspaper/suggestions` | open profile suggestions from recent chats (only when that option is on) |
| POST | `/api/v1/newspaper/suggestions/{id}` | `{accept}` — accepted suggestions are added to the keywords; nothing is applied otherwise |
| GET | `/feed/daily-paper.rss?token=…` | the RSS feed for a Magic Mirror: titles, the one-line reason, authors, venue, DOI link; no images. No device token: the feed's own token (401 without it, 404 while the feed is off). The host check applies as everywhere |

`GET /api/v1/badges` also returns `paper`: the number of unread editions (the sidebar shows a dot).

## Moving a setup, profiles, diagnostics, service

| Method | Path | |
|---|---|---|
| GET | `/api/v1/export` | .zip of chats, projects, settings, skills, calendar, to-do — no secrets, no machine identity |
| POST | `/api/v1/import` | *(engine computer)* the .zip; existing chats / projects are kept |
| GET | `/api/v1/profile` | shareable profile (model choices, skill list, project templates), personal values stripped |
| POST | `/api/v1/profile` | apply a profile |
| GET | `/api/v1/diagnose` | checks: engine, local-only, Tailscale, Serve, Funnel off, names, agents, push |
| GET | `/api/v1/service` | background service installed? |
| POST | `/api/v1/service` | *(engine computer)* `{enable}` |

## The picture editor (0.32)

A picture opened where it is used becomes a document in `<data>/images/<id>/`: `doc.json` (the layers bottom first:
`{id, name, kind: raster | vector | sketch, visible, opacity, blend, locked, svg?}`, `width`, `height`, `rev`,
`flat_rev`, `source`, `target`), a PNG per pixel layer (`L_<layer>.png`), the last picture a page drew (`flat.png`), the
sketches alone (`sketch.png`), the file as it was the first time (`original.<ext>`) and a copy before each change by
Mona (`history/`, 25 kept). A file keeps its document while it stays where it is (id from its path); changed elsewhere
meanwhile, it is opened again (the layers made before stay in Undo). Each save writes the picture back into the file in
its own format (PNG, JPEG, WebP, GIF, BMP, TIFF, one-page PDF figures, SVG — an SVG stays shapes); the layers of kind
`sketch` (instructions for Mona) are never written into a document's file, only into a chat's picture. Sources:
`{kind: latex, path, file}`, `{kind: slides, path, file}` (presentations and posters), `{kind: poster, project, file}`
(figures of abstracts), `{kind: path, path}` (a file of this computer: devices that may use the Code page), `{kind: file,
id}` (a file sent in a chat: a copy). After a write: `docs.changed` (`by: image`, `file` or `media`) for the page that
uses it. Events: `image.changed` (`image`, `rev`, `by`: you | mona | undo, `client`), `image.command` (`image`, `request`,
`command`, `params`: Mona runs a command of the open editor). Mona's tools: `image_look`, `image_edit`, `image_open`,
`images_list`, `image_commands`, `image_run` (`agent_hub/desk_tools.py`); desk tab kind `image`. 0.32.1: a picture inside
the documents folder has the same id on every computer (from its path there; the file is recognised by its bytes), a
pixel layer may have a mask (`mask: true`, `M_<layer>.png`; sent in a save as `rasters['mask:<layer>']`), a save may
carry `label` (kept with the version before it), `history: false` (no version kept) and `dpi` (written into the file). Code:
`agent_hub/imaging/` (documents, Mona's steps), `web/src/js/imageedit.js` (the editor), `imagetools.js` (pixels).

| Method | Path | |
|---|---|---|
| GET | `/api/v1/images` | `{pictures: [{id, title, file, source, width, height, changed}]}` latest first |
| POST | `/api/v1/images/open` | `{source, title?}` → the document (as below) |
| POST | `/api/v1/images/upload` | `?name=&title=`, the picture as the body → a document of its own (a chat's picture: its sketches are part of it) |
| POST | `/api/v1/images/new` | `{width, height, title?, background? (colour, or none)}` → a new picture |
| GET | `/api/v1/images/{id}` | `{id, title, source, file, format, width, height, rev, flat_rev, sketch_in_file, pending_write, by, layers, can_undo, has_original}` |
| PUT | `/api/v1/images/{id}` | `{base_rev, layers, rasters?: {layer: PNG}, flat?: PNG (the file's layers), file?: PNG (what is written), sketch?: PNG or '', width?, height?, write? (default true), client?}`; a PNG is base64 or `staged:<key>` → `{rev, written, file_mtime}` or `{conflict, rev}` |
| PUT | `/api/v1/images/{id}/stage/{key}` | a PNG as the body (large pictures, no JSON limit), named `staged:<key>` in the next save |
| GET | `/api/v1/images/{id}/layer/{layer}` | the pixels of a layer, PNG |
| GET | `/api/v1/images/{id}/flat` | the picture now, PNG |
| GET | `/api/v1/images/{id}/original` | the file as it was the first time |
| POST | `/api/v1/images/{id}/revert` | the file back to the original (the layers since stay in Undo) |
| POST | `/api/v1/images/{id}/undo` | `{client?}`: takes back the last change kept on the engine (Mona's, a revert) |
| POST | `/api/v1/images/{id}/edit` | `{steps}`: Mona's steps (see `image_edit`), as the user |
| POST | `/api/v1/images/{id}/redo` | `{client?}`: forward again after an undo (0.32.1) |
| GET | `/api/v1/images/{id}/history` | `{versions: [{id, when, why, by, layers, width, height, undone}]}` latest first: every save is kept (40), also days later and on another device (0.32.1) |
| GET | `/api/v1/images/{id}/history/{version}` | a small picture of that version, PNG |
| POST | `/api/v1/images/{id}/history/{version}/restore` | back to that version (the picture as it was is kept too) |
| PUT | `/api/v1/images/catalog` | `{commands: [{id, label, menu, params}]}`: the editor's commands, sent by a page (Mona's `image_commands`) |
| GET | `/api/v1/images/catalog` | the last list sent |
| POST | `/api/v1/images/commands/{request}/claim` | `{client}` → `{ok}`: the first page that shows the picture runs Mona's command (`image.command` event) |
| POST | `/api/v1/images/commands/{request}/done` | `{ok, error?, note?, rev?}`: its result, for `image_run` |

## Telescope (0.31)

How it works, states and setup: docs/TELESCOPE.md. Event: `astro.projects`.

| Method | Path | |
|---|---|---|
| GET | `/api/v1/astro/telescope` | the state (`link`, `place`, `align`, `doing`, `target`, `look`, `off_by`, `camera`, `job`, `mosaic`, `view`, `mail` …); `?rev=` waits up to 10 s for a change, `?client=` also brings signalling meant for that page |
| GET | `/api/v1/astro/telescope/ways` | USB ports that can be reached: `{ways: [{where, name, on, allowed}]}` |
| POST | `/api/v1/astro/telescope/connect` | `{where: {kind: usb, port} | {kind: pipe, pipe, port} | {kind: net, address} | {kind: try}}` → the state |
| POST | `/api/v1/astro/telescope/do` | `{do}`: `hold {x, y, speed 1-5}` (again at least every second), `stop`, `goto {target: {id} | {ra, dec, name}}`, `track {on}`, `centre`, `north`, `sight {target?}`, `unalign`, `filter {on}`, `place {lat, lon, name}`, `settings {settings}`, `pause`, `resume`, `redo {panel}`, `close` (mosaic), `disconnect` |
| POST | `/api/v1/astro/telescope/pipe` | a device that lends a USB port: `{pipe, name, kind, ports, answers}` → `{asks, guard}`; waits up to 8 s |
| GET | `/api/v1/astro/telescope/bridge` | `mona-bridge.py` |
| GET | `/api/v1/astro/telescope/tonight` | objects with their direction now, best first; `?id=` one object: when it is best, rises, sets; `?time=` |
| GET | `/api/v1/astro/telescope/find` | `?q=` a name or coordinates → `{found: [object]}` |
| GET | `/api/v1/astro/telescope/places` | `?q=` a town or address → `{places: [{name, lat, lon}]}` (OpenStreetMap) |
| POST | `/api/v1/astro/telescope/camera` | the camera's device says how it is and gets its orders: `{client, done, results, state, settings, can, seen, …}` → `{orders, relay, n}` |
| POST | `/api/v1/astro/telescope/order` | an order for the camera: `{do: set, auto, focus, record, stop, device, format, stack, delete, …}` → `{n}` |
| POST | `/api/v1/astro/telescope/signal` | WebRTC signalling: `{client, to, data}` |
| POST | `/api/v1/astro/telescope/frame` | `?client=`: a JPEG of the live picture, when a device cannot get it directly |
| GET | `/api/v1/astro/telescope/frame` | `?client=&after=`: the next one (JPEG, its number in `X-Frame`), or 204 |
| GET | `/api/v1/astro/telescope/takes` | what was recorded, on which device (the recordings stay there) |
| DELETE | `/api/v1/astro/telescope/takes/{id}` | take one off the list |
| GET | `/api/v1/astro/telescope/mosaics` | `{mosaics: [{id, name, made, panels, have, picture}]}` |
| POST | `/api/v1/astro/telescope/mosaics` | `{target?, overlap, width?, height?, seconds, settle?, keep?, only_plan?}` → the plan, or the state once started |
| POST | `/api/v1/astro/telescope/mosaics/{id}/pictures` | `?panel=&n=`: a sharp picture of a panel (JPEG) |
| POST | `/api/v1/astro/telescope/mosaics/{id}/stitch` | join them → the job |
| GET | `/api/v1/astro/telescope/mosaics/{id}/zip` | the panels |
| DELETE | `/api/v1/astro/telescope/mosaics/{id}` | delete the panels |
| GET | `/api/v1/astro/projects` | `{projects: [{id, title, target, runs, frames, picture}]}` |
| POST | `/api/v1/astro/projects` | `{title, target?}` → the project |
| GET | `/api/v1/astro/projects/{id}` | with `runs` (settings, counts, sharpness) and `versions` |
| PATCH | `/api/v1/astro/projects/{id}` | `{title?, use?: {run: true or false}}`: another choice of runs makes a new version |
| DELETE | `/api/v1/astro/projects/{id}` | to `.trash` |
| POST | `/api/v1/astro/projects/{id}/runs` | `{upload, name}` or `{path}`, `options?`, `meta?` → the job |
| POST | `/api/v1/astro/projects/{id}/runs/{run}/stack` | `{options}`: stack a run again → the job |
| GET | `/api/v1/astro/projects/{id}/runs/{run}/thumb` | JPEG |

## Privacy & offline AI (0.33)

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/privacy` | `{services: [{service, hosts, must, protection}], log: [{at, service, host, purpose, bytes, replaced, note}], settings}`; `?limit=` |
| POST | `/api/v1/privacy/preview` | `{text}` → `{sent, replaced, labels, local_filter, search_words}`: what a cloud model and a search would receive (nothing is sent) |
| DELETE | `/api/v1/privacy/log` | clear the outbound log |
| GET | `/api/v1/local` | `{recommendation: {hardware, accelerator, pick, models, context}, installed, running, memory_bytes, servers, benchmarks, idle_minutes, job}` |
| PUT | `/api/v1/local` | `{idle_minutes}`: stop the local model after this many quiet minutes (0: never) |
| POST | `/api/v1/local/install` | `{model?}`: download llama-server and the model (checked by SHA-256) in the background → `{job}`; `local.job` events |
| POST | `/api/v1/local/benchmark` | measure the installed model on this computer in the background → `{job}` |
| POST | `/api/v1/local/stop` | stop the local model now |
| GET | `/api/v1/grammar/local` | 0.33.1: `{installed, java, languagetool, running, version, size_mb, job}`: the spelling and grammar checker of this computer |
| POST | `/api/v1/grammar/local/install` | 0.33.1: download Java (when needed, SHA-256 checked) and LanguageTool into Mona's folder → `{job}` |

