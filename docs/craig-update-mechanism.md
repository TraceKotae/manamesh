# craig — update mechanism & recommended fix (DEFERRED)

> **Status:** recommendation only — NOT applied. To be picked up later (Daniel, week of 2026-06-18).
> Surfaced 2026-06-18 while wiring `claude-usage` and fixing the pin-bot churn (#224): unlike
> whisper (Renovate covers the base digest + every pip dep incl. the faster-whisper engine),
> craig receives almost no automatic updates.

## Current state — what craig actually receives

| Layer | Pinning | Auto-updates? |
|---|---|---|
| **Upstream Craig** (the bot) | `git checkout b03e1f51e8844dda0b236656c3ca0b959da03256` (raw SHA; 2026-05-18 = upstream HEAD at onboarding) | **No** — Renovate can't track a git-checkout SHA. Deliberate (Dockerfile comment: *"a deliberate follow-up, never implicit"*). |
| **node 18.18.2 / yarn 1.22.22 / pm2 5.4.3** | pinned in `ENV`/`RUN`, matched to upstream | **No** — manual, tied to upstream Craig. |
| **Base images** `ubuntu:22.04` ×2, `debian:bookworm-slim` | plain tags, **no `@sha256`** | **Partial** — Renovate's `dockerfile` manager is enabled, so a major distro rollover (ubuntu 24.04 / debian trixie) would surface, but with no digest there are **no routine digest/security-patch refresh PRs** (the stream whisper gets, e.g. #96). |

Net: the running craig image keeps whatever `ubuntu:22.04` snapshot it last built against; the base never gets security refreshes unless craig is rebuilt for some other reason — and craig rebuilds rarely (it's pinned upstream).

## Two issues, two verdicts

### 1. Base images not digest-pinned — the real gap (FIX THIS)

No `@sha256` ⇒ no Renovate digest-refresh ⇒ no security-patch stream. Also violates **ADR-0010** ("pin every image by tag+digest"); craig is the lone custom image not following it.

**Recommended — declarative, one line:** add `"docker:pinDigests"` to `renovate.json` `extends`:

```json
"extends": [
  "config:recommended",
  "docker:pinDigests",
  "helpers:pinGitHubActionDigests"
],
```

Effect: Renovate opens a one-time PR pinning craig's `ubuntu:22.04` / `debian:bookworm-slim` by digest, then keeps those digests refreshed exactly like whisper's `python:3.11-slim` base — and enforces tag+digest on any future image.

- **Caveat: estate-wide.** It also pins *any other* currently-unpinned docker image — **audit the resulting PR** (likely just craig; nextcloud/gitlab/n8n/netbird/foundry are already digest-pinned per Renovate #54/#55/#182/#183).
- Once pinned, bumps flow the normal way: Renovate PR → `craig:build` re-triggers (the `Dockerfile` is an image input under the #224 scoping) → pin-bot opens `pin/craig` → merge → deploy.

**Alternative — targeted (no global change):** hand-add the current digests to craig's three `FROM` lines (`app/craig/Dockerfile` ×2 + `app/craig/exporter/Dockerfile` ×1). Renovate then maintains the *existing* digests without `docker:pinDigests`. Less complete (doesn't enforce future discipline), zero estate-wide change.

### 2. Upstream Craig SHA — keep manual (by design)

Auto-bumping a whole app's HEAD is risky; bumping the SHA stays a reviewed event (re-run the build's `grep` patch-guards; verify the bot shows **ONLINE in Discord** after deploy — `app/craig/README.md`). Real-world risk = gradual drift from Discord-API compat; remedy = a manual SHA bump when it eventually breaks.

- **Optional polish:** a Renovate **custom-regex manager** can watch the pinned SHA against `CraigChat/craig` and post drift to the dependency dashboard (visibility, no auto-PR). Nice-to-have.

## When you pick this up

1. Choose: `docker:pinDigests` (recommended) vs targeted hand-pin.
2. If `docker:pinDigests`: add the line → let Renovate open the pin PR → **audit it** (only craig + any intended images) → merge → then merge the resulting `pin/craig`.
3. (Optional) add the upstream-Craig dashboard-nudge regex manager.
4. Consider a one-line **ADR-0010** note recording craig brought into tag+digest compliance.
