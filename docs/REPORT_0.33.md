# Report — Mona 0.33: privacy and offline AI

The structured report asked for with this release. Details are in [PRIVACY.md](PRIVACY.md) and
[LOCAL_AI.md](LOCAL_AI.md).

## 1. Odysseus analysis

Source read: [odysseus-dev/odysseus](https://github.com/odysseus-dev/odysseus) (branch `dev`, January 2027), chiefly
[THREAT_MODEL.md](https://github.com/odysseus-dev/odysseus/blob/dev/THREAT_MODEL.md), `src/prompt_security.py`,
`src/tool_capabilities.py`, `services/search/`, `src/spec_router.py`, `src/teacher_escalation.py`,
`src/tool_index.py`, `services/hwfit/` and `website/setup.md`. The video could not be played from the build machine
(YouTube refuses automated access), so the 12:53 architecture is described from the code it presents.

* **Privacy and security**: self-hosted, local models first; authentication and 2FA; internal services not exposed;
  web results, pages, mails, memories and notes wrapped as *untrusted data* (`untrusted_context_message`); after such
  text enters a run, tools that execute, change or send ask for an exact, single-use approval (the gate cannot be
  turned off); notes display no remote images by default (no read receipts); outbound fetches only to public
  addresses with DNS pinning and redirect checks, capped sizes; search through a self-hosted **SearXNG** (DuckDuckGo as
  fallback); incognito chats; `Referrer-Policy: no-referrer`; secrets kept out of logs and settings answers; a gitleaks configuration against committed secrets.
* **What leaves the machine in Odysseus**: search queries (to SearXNG's engines or the provider), the pages read, and
  — when you choose a cloud model — the conversation as it is. **Odysseus has no pseudonymisation** of what goes to a
  cloud model; its answer is to run the model locally.
* **Architecture at 12:53**: *Ajax Router*, a small decision model (0.8B in the code, 1.7 GB download), scores in one
  forward pass which tool the 9B agent model *Ajax* (a Qwen3.5-9B fine-tune) should call next; it narrows the tools
  offered at each step and falls back to the full list on error, timeout (3 s) or low confidence. It is turned off
  without an NVIDIA GPU or Apple Silicon, because it would then be slower than it saves.
* **Direct tool access**: the agent model emits native function calls itself; the harness runs them under its
  policies. Without the router, tools are preselected by retrieval (`tool_index.py`).
* **Teacher escalation**: if a turn fails, a stronger model redoes it and writes a skill for the smaller one.

## 2. Privacy audit

Weaknesses found in 0.32.2, protections added, and exactly what each service receives: see
[PRIVACY.md › The audit](PRIVACY.md#the-audit-weaknesses-found-in-0322-and-what-033-changed) and
[› What leaves the computer](PRIVACY.md#what-leaves-the-computer-service-by-service). In short:

* added: pseudonymiser for API-key cloud models and searches (reversible; secrets never restored), optional local
  name finding, agents' telemetry/crash reports/surveys off, grammar check local-first, outbound log, private search
  and page reading, untrusted-text gate for the local agent;
* remains: Claude Code and Codex receive your messages and the files they read (needed for them to work; not
  pseudonymised, because they write real files); a description that identifies you without names or numbers is not
  caught; sites see your IP address (use a VPN or Tor for that, outside Mona).

## 3. Architecture proposal (implemented)

Diagram and rationale: [LOCAL_AI.md › The Odysseus architecture](LOCAL_AI.md#the-odysseus-architecture-and-what-mona-takes-from-it).
One model picker; the local model gets Mona's tools directly (narrowed per message, approvals in the engine); cloud
agents keep your subscriptions; API-key models go through the pseudonymiser, helped by the local model when it runs;
escalation to a bigger model is your choice in the picker, never automatic.

## 4. Model comparison

[LOCAL_AI.md › Models compared](LOCAL_AI.md#models-compared): Qwen3.5 0.8B / 2B / 4B / 9B (unsloth GGUF), Gemma 4 E4B,
and why 20B+ models do not fit 16 GB.

## 5. Per-device recommendations

| | Model and quantization | Engine and options |
|---|---|---|
| **Gaia** (ROG Ally, Z1 Extreme, 16 GB) | **Qwen3.5-9B Q4_K_M** (5.68 GB) — or 4B Q4_K_M for speed and battery | llama.cpp Vulkan, `-ngl 99 -c 16384 -fa on -ctk q8_0 -ctv q8_0 --jinja` |
| **Voyager** (Yoga, ~7 years) | 8 GB RAM: **Qwen3.5-2B Q4_K_M**; 16 GB: **Qwen3.5-4B Q4_K_M** (Mona reads which) | llama.cpp CPU, `-t <cores> -c 8192/16384 …` |
| **Selene** (ProDesk 400 G3, i5, 16 GB) | **Qwen3.5-4B Q4_K_M**, idle stop 5 min — optional | llama.cpp CPU, `-t 4 -c 16384 …` |

## 6. Implementation summary

| File | What |
|---|---|
| `src/agent_hub/privacy.py` (new) | pseudonymiser, local name finding, outbound log, service list, agents' switches, untrusted wrapper, URL hygiene and public-address check, private page reading, private search |
| `src/agent_hub/localai.py` (new) | hardware (`/proc`, `/sys`), catalog, recommendation and estimates, `llama-server` options, managed server with idle stop, install with SHA-256 checks, benchmark, CLI |
| `src/agent_hub/engine/local_agent.py` (new) | the local agent: tool narrowing, streamed tool calls (llama-server, Ollama, `<tool_call>` text), tools, approvals, web gate |
| `src/agent_hub/engine/privacy_api.py` (new) | `/api/v1/privacy…` and `/api/v1/local…` routes |
| `src/agent_hub/engine/backends.py` | API-key models pseudonymised and logged; agents started with their reporting off |
| `src/agent_hub/engine/core.py` | local models get the local agent and short instructions |
| `src/agent_hub/scheduler.py` | the installed model and running local servers appear in the picker |
| `src/agent_hub/documents/{service,grammar}.py` | grammar check: local server first, public only when allowed |
| `src/agent_hub/settings.py`, `settings_layout.py` | `privacy_*`, `local_tools`; the new page |
| `src/agent_hub/web/src/js/settings.js`, `css/app.css` | Settings › Privacy & offline AI |
| `tests/test_privacy_033.py`, `tests/test_local_ai_033.py` (new) | 26 tests, one in the browser (desktop and phone width) |

## 7. Benchmark and test results

* **Automated tests**: the two new files (26 tests) pass, with the whole suite, CI steps (`build_web --check`,
  `privacy_scan`, `pytest`).
* **Privacy validation on the wire**: a recorded provider receives `[EMAIL_1]`/`[PRIVATE_1]` and never the real
  values; the user reads the real values; the search request carries no personal detail, cookie, referrer or Mona name;
  redirects into the home network are refused; the outbound log has no content.
* **Offline**: the local agent decides "offline" from the routing table (nothing sent), offers no web tools then, and
  refuses any model server that is not on 127.0.0.1.
* **Measured performance on Gaia, Voyager, Selene: not available.** The build machine could not download models
  (Hugging Face is not reachable from it), and none of the three computers was reachable. Every speed in the docs is an
  *estimate* labelled as such; press *Measure on this computer* on each device to get measured numbers (time to first
  word, tokens/s from llama-server's timings, resident memory, 5 tasks).

## 8. Usage guide

[LOCAL_AI.md › Quick start](LOCAL_AI.md#quick-start) and Settings › Privacy & offline AI (what is active is shown
there; the test box shows what a cloud model would receive for any text).

## 9. Remaining limitations

* Real speeds and task accuracy on your three computers are unmeasured (see 7).
* Claude Code / Codex traffic cannot be pseudonymised without breaking their work on real files.
* The pseudonymiser is pattern-based; names need your list or a running local model.
* Pictures are not sent to the local model (the `mmproj` vision file is not installed).
* No learned tool router (Odysseus's Ajax Router) — on your hardware it would be slower than the word match.
* Automatic escalation to a cloud model is deliberately not done (you pick models yourself).
* The Vulkan path on the Ally's 780M depends on Mesa's RADV driver and the BIOS memory split; if the model does not
  load, raise the UMA frame buffer or use the 4B.
