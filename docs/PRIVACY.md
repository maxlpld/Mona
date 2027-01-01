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

## What leaves the computer, service by service

| Service | Who receives it | What it must receive to work | What Mona does |
|---|---|---|---|
| Claude Code, Codex (your subscriptions) | Anthropic, OpenAI | Your messages, Mona's instructions, and the files and command outputs the agent reads | Telemetry, error reports, `/bug` and surveys off (Claude Code: `DISABLE_TELEMETRY`, `DISABLE_ERROR_REPORTING`, `DISABLE_BUG_COMMAND`, `CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY`, `DO_NOT_TRACK`; Codex: `analytics.enabled=false`). The agent edits only the folders you allow. **Not pseudonymised**: the agent works on your real files, placeholders would end up in them |
| Cloud models with an API key (Claude, OpenAI, Gemini, OpenRouter, Mistral…) | the provider | The conversation (and a picture you attach) | E-mails, phone numbers, IBANs, card numbers, IP and MAC addresses, private host names (`*.ts.net`, `.local`…), your user name in paths, keys and tokens, and your private words become `[EMAIL_1]`-style placeholders; a running local model can also find names, places and organisations; the answer is turned back here. Logged |
| Web search (local agent) | DuckDuckGo's HTML page, or your SearXNG | The search words; your IP address | Private details are removed from the words (a placeholder means nothing to a search engine); a common browser's headers, no cookies, no referrer; logged |
| Web pages (local agent) | the site | The address; your IP address | Tracking parameters removed, only public addresses (localhost, your home network, Tailscale and cloud-metadata addresses are refused, every redirect checked again), size and time limits, text wrapped as untrusted |
| Zotero web, Consensus | api.zotero.org, mcp.consensus.app | Your search words and your sign-in | Used only when turned on |
| Purrview | arXiv, OpenAlex, Crossref, Unpaywall, Semantic Scholar | Your interests as search words; the contact e-mail you set, if any (asked by those APIs for polite use) | Leave the contact e-mail empty to send none |
| Spelling and grammar (LaTeX) | api.languagetool.org, or your server | The text being checked | **Changed in 0.33**: a LanguageTool running here (port 8081) is used first; the public server only once you allow it in Settings › Privacy |
| Telescope place search | nominatim.openstreetmap.org | The place you type | — |
| Calendar, e-mail | your providers | What syncing and sending need | E-mails leave only with your approval (unchanged) |
| Updates | github.com | That this computer asks for a version | Files checked by SHA-256 (unchanged) |
| Local models (llama.cpp, Ollama) | this computer | nothing | Only `127.0.0.1` servers count as local; the local agent refuses any other |

## The audit: weaknesses found in 0.32.2, and what 0.33 changed

| Found | Risk | 0.33 |
|---|---|---|
| Direct API chats sent the conversation as typed | e-mail addresses, numbers, host names of your tailnet reached the provider | Pseudonymiser, on by default; a local model can add names |
| Claude Code and Codex ran with their default reporting | usage statistics and crash reports with environment details | Turned off by default (their documented switches) |
| The LaTeX grammar check sent the text to the public LanguageTool server by default | unpublished research text sent to a third party on every pause in typing | Local LanguageTool first; public server off until allowed |
| No record of what left the computer | impossible to check | Outbound log (no content), shown in Settings |
| No offline model with tools | private work had to go to the cloud | The local agent (see [LOCAL_AI.md](LOCAL_AI.md)) |
| Local models were chat only and got Mona's full instructions | slow on a CPU, and little use | Short instructions, tools narrowed per message |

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
