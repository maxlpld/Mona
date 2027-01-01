# Offline AI in Mona (0.33)

A model that runs on your computer, without internet, and uses Mona's tools itself: files, Python for data, the
picture editor, the board, terminals, 3D models. It complements Claude and ChatGPT; it does not replace them.

## Quick start

1. Settings › **Privacy & offline AI** › **Offline AI**: Mona reads this computer's memory, processor and graphics
   chip and marks the model that fits. Press **Install** (once, online: about 1–6 GB).
   Or in a terminal: `python -m agent_hub.localai recommend`, then `python -m agent_hub.localai install`.
2. In the message box, pick **Local · Qwen3.5 …**. Mona starts the model when the chat needs it (the first reply
   waits for it to load) and stops it after 15 quiet minutes, so it takes no memory when you don't use it.
3. **Measure on this computer** runs five small tasks and keeps the measured speed, time to the first word, memory
   and results — these replace the estimates.

Switching: pick Claude Code, Codex or an API model in the same picker at any time; the chat continues with it.
When offline, only local models answer; the web tools of the local model appear only when there is a network.

## Model and inference engine

* The **model** is the file of learned weights (here a `.gguf` file, e.g. `Qwen3.5-4B-Q4_K_M.gguf`). *Quantization*
  stores each weight in fewer bits (Q4_K_M ≈ 4.8 bits): 4× smaller than 16-bit, with a small loss of quality.
* The **inference engine** is the program that runs the model: it reads the weights and computes one token after the
  other. [llama.cpp](https://github.com/ggml-org/llama.cpp) is an engine written in C/C++ (by Georgi Gerganov, now
  ggml-org), not a model. It started as a way to run Meta's *LLaMA* models on ordinary CPUs — hence the name — and now
  runs almost every open model. The "other implementation" you heard of is most likely Meta's reference code in
  Python/PyTorch, which needs a large GPU. [Ollama](https://ollama.com) and LM Studio are friendlier programs built
  around llama.cpp.
* llama.cpp does not "prefer RAM over VRAM": it runs on the CPU with the weights in RAM, or puts as many layers as you
  ask (`-ngl`) on a GPU (CUDA, Vulkan, Metal, ROCm). That is why it fits small computers: whatever does not fit the GPU
  still runs from RAM.

### What makes it fast or slow

Writing each token reads (almost) all weights once, so **speed ≈ memory bandwidth ÷ model size**:

* a 2-channel DDR4 desktop (~34 GB/s peak) and a 2.7 GB model: at best ~10 tokens/s, in practice 5–8;
* the ROG Ally's LPDDR5X (~120 GB/s peak), shared with its GPU: a 5.7 GB model ~12 tokens/s, a 2.7 GB one ~25.

Reading your message first (*prefill*) is compute-bound: fast on a GPU (hundreds of tokens/s), slow on an old CPU
(tens). Long instructions and long tool lists therefore cost seconds *before the first word* on a CPU. RAM and VRAM
matter for *whether* a model fits (weights + the context's KV cache); bandwidth decides *how fast* it writes.

### Why your earlier experiments were slow and inaccurate — and what Mona does

| Cause | Mona 0.33 |
|---|---|
| Thinking mode on: a small model "thinks" for hundreds of tokens before answering | Thinking off (`enable_thinking: false` / `think: false`) |
| Huge prompts: every tool and every instruction, re-read on a CPU | Short instructions (< 1,500 characters) and 4–9 tools per message instead of ~40 |
| Old or tiny models (Llama 3 8B, 1B models) | Qwen3.5 (March 2026), the strongest under 10B at tool calling |
| Too small a context (Ollama's old 2,048 default) cutting the instructions | 16K context, with an 8-bit KV cache to halve its memory |
| Everything on the CPU while a GPU was idle | Vulkan build on an AMD/Intel graphics chip, all layers on it |
| Very low quantizations (Q2/Q3) | Q4_K_M (Q8_0 for the 0.8B) |

## The Odysseus architecture, and what Mona takes from it

I could not play the video (YouTube refuses automated access here); this description comes from Odysseus's source
and setup guide, which the video presents:

* **Ajax** ([setup](https://github.com/odysseus-dev/odysseus/blob/dev/website/setup.md#run-ajax)) is Odysseus's own
  9B agent model: a fine-tune of Qwen3.5-9B (a 0.35 GB adapter), served by llama.cpp (GGUF), vLLM or MLX.
* **Ajax Router** ([`src/spec_router.py`](https://github.com/odysseus-dev/odysseus/blob/dev/src/spec_router.py)) is a
  small decision model (the code says 0.8B; a 1.7 GB download) that reads your message and, *in one forward pass*,
  scores which tool the agent should call next (or "answer directly", or "ask the user"). It does no work itself: it
  narrows the tools the big model is offered before each step (`round_granularity`), falling back to the normal tool
  list on an error, a timeout (3 s) or low confidence. That is the "smaller, faster model distributing work to a
  larger model": it routes, the larger model acts.
* **Direct tool access**: the agent model itself emits the tool calls (native function calling), and the harness runs
  them under its approval gate. Without the router — Odysseus turns it **off** when there is no NVIDIA GPU or Apple
  Silicon, because it would be too slow — the model picks among tools selected by retrieval
  ([`src/tool_index.py`](https://github.com/odysseus-dev/odysseus/blob/dev/src/tool_index.py)).
* **Teacher escalation** ([`src/teacher_escalation.py`](https://github.com/odysseus-dev/odysseus/blob/dev/src/teacher_escalation.py)):
  when the chosen model fails a turn, a stronger model answers the same request and writes its steps down as a skill
  the smaller one can follow next time.

Is this unique? The parts are known patterns: tool retrieval / "tool RAG", routers and cascades (small model first,
bigger model on failure), and Qwen3.5's native function calling that both rely on. Odysseus's contribution is a
router trained on its own tools, and the combination. Qwen itself ships no router; its models simply call tools.

**For Mona on your hardware** (none of the three has an NVIDIA GPU or Apple Silicon): a second model would cost more
than it saves, as Odysseus found. Mona keeps the ideas without the extra model:

* tool narrowing by a word match (English and French), instant and free, tools used earlier in the chat kept;
* direct tool access with Mona's existing approvals (`policy.decide`, the desk's own rules) and the untrusted-text gate;
* small-helps-big, the other way round: a running local model looks for names before a message goes to a cloud model
  (privacy filter, on this computer);
* escalation stays **your** choice: when the local model gives up, it says so and you pick Claude or ChatGPT in the
  picker (Mona never switches models by itself, as you asked in 0.24).

```
you ──► message box ──► [ local model, this computer ]  ◄── tools: files · Python · pictures · board · terminal · 3D
          │                 ▲ 4–9 tools per message (word match), approvals in the engine, no web text can act
          │                 └─ offline: only this
          └─ or ──► [ Claude Code / Codex ] (your files, your subscriptions; their reporting off)
          └─ or ──► [ cloud model, API key ] ◄── pseudonymiser (+ local model finds names) ──► answer turned back
```

## Models compared

Sizes are unsloth's GGUF files ([Qwen3.5-9B](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF),
[4B](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF), [2B](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF)).
Scores are the **publishers'** or third parties', not measured by Mona.

| Model | File (Q4_K_M) | Memory with 16K context | Tool calling | Coding, LaTeX, data | Notes |
|---|---|---|---|---|---|
| **Qwen3.5 9B** | 5.68 GB | ~7 GB | BFCL-V4 66.1, TAU2 79.1 (Qwen) | the best under 10B | needs the Ally's GPU to be pleasant |
| **Qwen3.5 4B** | 2.74 GB | ~4 GB | BFCL-V4 50.3 (Qwen); 97.5 % of a 40-case MCP test (third party) | good for small fixes and sections | the CPU pick |
| Qwen3.5 2B | 1.28 GB | ~2.3 GB | weaker | short tasks | 8 GB computers |
| Qwen3.5 0.8B | 0.87 GB (Q8_0) | ~1.5 GB | unreliable | — | privacy filter, quick chat |
| Gemma 4 E4B | ~3–4 GB | ~5 GB | native, weaker in tests | fair | an alternative, not in Mona's list |
| gpt-oss 20B, Qwen3.6/4 35B-A3B | 13–25 GB | > 16 GB | strong | strong | do not fit 16 GB with the rest of the system |

All Qwen3.5 small models: Apache 2.0, 262K context, thinking that can be turned off, text and images (Mona installs the
text part; pictures need the separate `mmproj` file). Like every small model they invent facts readily (high
hallucination rates in Artificial Analysis's tests): use them for work on your own material, not as an encyclopedia.

## Per device

Estimates until you press **Measure** on that computer (Mona then shows the measured numbers).

| | Gaia — ROG Ally (Z1 Extreme, 16 GB, Radeon 780M) | Voyager — Lenovo Yoga (~7 years old) | Selene — ProDesk 400 G3 Mini (Core i5, 16 GB) |
|---|---|---|---|
| Engine | llama.cpp **Vulkan** build, all layers on the 780M (`-ngl 99`) | llama.cpp **CPU** build (an Intel UHD chip is rarely faster than the CPU) | llama.cpp **CPU** build |
| Model | **Qwen3.5-9B Q4_K_M** (5.68 GB); 4B Q4_K_M when you want speed or the battery | specs not known to me: Mona reads them. 8 GB RAM → **Qwen3.5-2B Q4_K_M**; 16 GB → **Qwen3.5-4B Q4_K_M** | **Qwen3.5-4B Q4_K_M**, or none: it is your server and offline you usually cannot reach it |
| Context | 16K, 8-bit KV cache | 8K (8 GB) / 16K | 16K |
| Estimate | 9B ~12 tokens/s, 4B ~25 | 4B ~6–8 tokens/s | 4B ~6–7 tokens/s |
| Memory in use | ~7 GB (9B) | ~2.3 / ~4 GB | ~4 GB, stops after 15 min |

Gaia notes: install `mesa-vulkan-drivers libvulkan1` if Mona says Vulkan is missing. If `llama-server` reports that
the GPU memory is too small, raise the *UMA frame buffer* in the Ally's BIOS (4–6 GB), or use the 4B.
Selene notes: Mona runs there in Docker; the model then runs inside the container, on the CPU, next to Nextcloud and
Navidrome — set “Stop the model after” to 5 minutes.

One model for all three? The **4B** runs acceptably everywhere (and gives identical behaviour); the 9B is worth it on
Gaia only.

## How the local agent works

* [`engine/local_agent.py`](../src/agent_hub/engine/local_agent.py): the tool loop (OpenAI-style streaming tool calls
  with llama-server, native with Ollama; calls written as `<tool_call>` text are understood too), the tool narrowing,
  the tools and the approvals. At most 10 steps per message; tool results are cut to 3,500 characters.
* [`localai.py`](../src/agent_hub/localai.py): hardware, catalog, recommendation, `install()` (GitHub's llama.cpp
  release and the Hugging Face file, each checked against its published SHA-256), the managed server, `benchmark()`.
* `llama-server` options: `--jinja` (tool calls), `-c 16384`, `-fa on`, `-ctk q8_0 -ctv q8_0`, `--parallel 1`,
  `-ngl 99` (GPU) or `-t <physical cores>` (CPU), `--host 127.0.0.1`, port 8091.
* Also detected: a llama.cpp server you start yourself (port 8080), LM Studio (1234), Ollama.
* Settings › Privacy & offline AI › “Local models use Mona's tools” turns the tools off (chat only, as before).

## Tested, and not tested

Tested (automatically, `tests/test_local_ai_033.py`): hardware read from `/sys` and `/proc`, the pick for an Ally-like,
a ProDesk-like and an 8 GB laptop profile, the server options, tool narrowing, the tool loop end to end in the engine
against a recorded llama-server stream, approvals, the gate after web text.
**Not measured**: real speeds on Gaia, Voyager and Selene — this work was done on a build machine that could not
download models. The numbers above marked *estimate* stay estimates until **Measure** runs on each computer.
