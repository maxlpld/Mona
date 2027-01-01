# Security

## Reporting a vulnerability

Please report security problems privately through GitHub's *Report a vulnerability* button (Security tab of
this repository), not in a public issue. Include the version, what you did and what happened. You will get an
answer as soon as possible; fixes are released as a new version with a changelog entry.

## How Agent Hub protects you

* **Not exposed to the internet.** The engine listens on 127.0.0.1. Remote access goes through Tailscale Serve,
  private to your tailnet; Tailscale Funnel is never used. Listening on every interface needs an explicit setting
  and an acknowledged warning.
* **Every device is paired.** A one-time code (five minutes, rate limited) gives a device a 256-bit random token;
  the engine stores only its SHA-256 hash. Revoking a device cuts its open connections. Every API call needs a
  token; a strict Host and Origin check stops other web pages and DNS rebinding.
* **Approvals are enforced in the engine**, whichever client answers. Anything that sends something away on your
  behalf (e-mail, git push, uploads, posts, MCP tools that send or publish) asks every time, also with full
  access, and can never be stored as "Always allow". An e-mail leaves only with a one-time ticket bound to the
  exact message you saw on its card.
* **Skills, tool servers and repositories** are installed only after an approval card that lists their files and
  scripts, pinned to the exact content approved; updates ask again.
* **Secrets** stay in the system keyring (or, on a server without one, an encrypted file readable only by the
  Agent Hub user). They never go into files you share, logs, exports or prompts.
* **Privacy (0.33)**: personal details are replaced before a message goes to a cloud model through an API key or
  a search; the agents run with their telemetry off; each request that leaves is logged without its content; the
  local model reads only public web addresses and cannot act on what a page says without your approval
  (docs/PRIVACY.md).
* **No numbers are invented**: usage limits are shown only as reported by each provider.

## Supported versions

The latest release receives fixes.
