# Privacy in Mona (0.33)

What leaves your computer, why it has to, and what Mona does so that as little of it as possible is about you.
Settings › **Privacy & offline AI** shows the same list, a log of the requests and a box to test the filter.

Mona's design borrows from the privacy model of the [Odysseus](https://github.com/odysseus-dev/odysseus) workspace
(its [THREAT_MODEL.md](https://github.com/odysseus-dev/odysseus/blob/dev/THREAT_MODEL.md)): text from the web is
data and never instructions, a page and a search learn as little as possible about you, and every way out is known.
Odysseus is built around local models; Mona mostly uses Claude and ChatGPT, so Mona adds a filter that Odysseus does
not have: personal details are replaced before a message reaches a cloud model through an API key or a search.

## The honest limit

A cloud model must receive the text it works on. If you ask Claude to fix a file, Claude reads the file. No filter can
make a cloud model help with a text it does not see. What Mona can do:

* keep **identifiers** (addresses, numbers, names you list, your user name, your home network) out of what is sent
  when the task does not need them — for API-key models and searches;
* turn off what is **not needed** for the work (the agents' own statistics, crash reports, surveys);
* keep the **web** from learning about you (no cookies, no referrer, no Mona name, no home-network addresses);
* make everything **visible**: each request is logged (service, address, size, what was replaced — never the text);
* offer a model that runs **here**, offline, for whatever should not leave at all.

## Stays on this computer

Chats, projects, notes, to-do, calendar entries, files, pictures, boards, 3D models, LaTeX, slides, posters, learning
and Astrophoto projects (in Mona's folder, or on your own server reached through Tailscale); spelling and grammar with
Mona's own checker (**0.33.2**: the only one; an address that is not this computer is refused in the code); local
models and the privacy filter; dictation (**0.33.2**: offline only, the cloud option is removed); LaTeX compiling, PDF tools, the picture editor,
slicing, stacking, the CAD; printers in LAN mode and the telescope; the web interface loads nothing from other sites.

## What can leave, when, and why (every network call in the code checked)

Nothing in this table happens by itself unless you set it up. The **When** column says what starts it. A fresh Mona,
started and left alone, contacts no other computer (checked by `test_a_started_engine_contacts_no_other_computer`).

| Service | Who receives it | When | What it must receive to work | What Mona does |
|---|---|---|---|---|
| Claude Code, Codex (your subscriptions) | Anthropic, OpenAI | when you write to them | Your messages, Mona's instructions, and the files, command outputs and web searches the agent uses | Telemetry, error reports, `/bug` and surveys off (Claude Code: `DISABLE_TELEMETRY`, `DISABLE_ERROR_REPORTING`, `DISABLE_BUG_COMMAND`, `CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY`, `DO_NOT_TRACK`; Codex: `analytics.enabled=false`). Folders you allow only. **Not pseudonymised**: the agent works on your real files. Its own updater still checks for new versions |
| Cloud models with an API key | the provider | when you write to them | The conversation (and a picture you attach) | Placeholders for personal details, turned back here |
| Web search and pages (local model) | DuckDuckGo or your SearXNG, then each site | when the local model searches, online only | The search words; your IP address | Private details removed; no cookies, referrer, Mona name; public addresses only |
| Zotero web, Consensus | api.zotero.org, mcp.consensus.app | only if turned on | Search words and your sign-in | Zotero can be read from your own computer instead |
| Purrview | arXiv, OpenAlex, Crossref, Unpaywall, Semantic Scholar | only if turned on, at its hour | Your interests as search words; the contact e-mail you set | Leave the contact e-mail empty to send none |
| E-mail, calendar | your providers | only for accounts you added | Sign-in; what syncing and sending need | A mail leaves only after your yes |
| Notifications | Apple's or Google's push service | only if turned on | An encrypted message | End-to-end encrypted (RFC 8291): the service sees time and size only |
| 3D printers with an account | the maker's cloud | only for printers added with an account | Sign-in, jobs, state | LAN-mode printers use no cloud |
| Place search (telescope) | nominatim.openstreetmap.org | when you type a place | The place typed | — |
| GitHub, an online LaTeX project, skills from Git | github.com, the Git address you linked | when you push, pull, publish or add one | Your sign-in and that project's files | Only what you linked; an agent's push asks first unless it has full access |
| Terminals, programs, extra tool servers (MCP) | wherever they connect | when you or an agent runs them | Depends on the program | Mona cannot filter or log these; an agent's commands follow your approval rules |
| Small apps an agent builds beside a chat | any site the app uses | while the app is open | What the app sends; it can load libraries from the internet | Sandboxed: it sees its own folder only |
| Downloads you ask for | github.com, Hugging Face, PyPI, CTAN, languagetool.org, alphacephei.com (voice) | when you press Install or Update, or the first time you use LaTeX, its spelling checker, an animation or dictation | That this computer asks for the file (Tectonic also fetches each LaTeX package the first time a document uses it) | SHA-256 checked where one is published or fixed |
| Update check and usage refresh at start | github.com, Anthropic | never, unless you turn them on | nothing personal | **0.33.1**: turned off (they ran by themselves before) |

Except for what agents' programs, terminals and small apps do themselves, and Git, these requests are written to the outbound log (Settings › Privacy & offline AI › What leaves this computer):
service, address, size and what was replaced — never the content. Bulk requests (a sync, an edition) are listed once
per ten minutes.

## The audit: weaknesses found in 0.32.2, and what 0.33 changed

| Found | Risk | 0.33 |
|---|---|---|
| Direct API chats sent the conversation as typed | e-mail addresses, numbers, host names of your tailnet reached the provider | Pseudonymiser, on by default; a local model can add names |
| Claude Code and Codex ran with their default reporting | usage statistics and crash reports with environment details | Turned off by default (their documented switches) |
| The LaTeX grammar check sent the text to the public LanguageTool server by default | unpublished research text sent to a third party on every pause in typing | Only Mona's own checker on this computer; the public server is removed (0.33.2) |
| No record of what left the computer | impossible to check | Outbound log (no content), shown in Settings |
| No offline model with tools | private work had to go to the cloud | The local agent (see [LOCAL_AI.md](LOCAL_AI.md)) |
| Local models were chat only and got Mona's full instructions | slow on a CPU, and little use | Short instructions, tools narrowed per message |
| (0.33.1) The usage rings sent a tiny request to Claude at each start | a request nobody asked for | Off by default (turned off once for existing installs) |
| (0.33.1) The desktop app looked for a new version at each start | a request nobody asked for | Off by default; the Update button checks when you press it |
| (0.33.1) Manim was downloaded 20 s after each new version started, the LaTeX engine at the first start | downloads nobody asked for | Installed the first time they are used |
| (0.33.2) With a web proxy set, requests to this computer (spelling, local model) went through it | the text reached the proxy | This computer is always excluded from the proxy |
| (0.33.2) The page's rules allowed a live connection to any address | a way out for a page that was tampered with | Only to this Mona |
| (0.33.1) Spelling and grammar worked only with a server you ran yourself | the check was simply off | Mona installs and runs LanguageTool here by herself |

Unchanged and still good: the engine listens on 127.0.0.1 only, devices are paired with tokens, every outbound action
(mail, push, upload) waits for your approval also with full access, secrets are in the keyring or an encrypted file.

## The pieces (code)

* [`agent_hub/privacy.py`](../src/agent_hub/privacy.py) — the pseudonymiser, the outbound log, private search and
  page reading, the untrusted-text wrapper, the agents' telemetry switches, the list of services.
* [`agent_hub/engine/backends.py`](../src/agent_hub/engine/backends.py) — `DirectBackend` pseudonymises every message to
  a model that is not on this computer and turns the answer back; `CliBackend` starts the agents with their reporting off.
* [`agent_hub/engine/local_agent.py`](../src/agent_hub/engine/local_agent.py) — after a web page or search result entered
  a turn, every change and every program the local model wants to run asks a card of Mona's own, even with full access
  (Odysseus's "post-external-context tool approval gate").
* [`agent_hub/documents/service.py`](../src/agent_hub/documents/service.py) — the grammar gate.

## What the pseudonymiser does not catch

It works on patterns and on your list. It does not understand meaning: a sentence that describes you without a name or
a number (“the only woman in my group who works on AFM tips”) still identifies you. Names of people are found only by
your list or by a running local model, which can miss some. Secrets are replaced and never turned back. Use the test box
in Settings to see exactly what would be sent for a given text.

## How it was verified

`tests/test_privacy_033.py` checks, among others: each kind of detail is replaced and turned back; ordinary numbers,
versions, dates, DOIs and code are left alone; a recorded provider on the wire receives placeholders only, and the user
reads the real values; the search request carries no personal detail, no cookie, no referrer and no Mona name;
redirects to the home network are refused; the log keeps no content; the agents get their switches.
