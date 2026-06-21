# Known Deferred TODOs

Intentionally-deferred work — known issues we've **decided not to fix yet**, captured with
enough context to pick up cold in a fresh session. This is not a tracker for unknowns;
every entry is a deliberate deferral. Remove an entry once it's fixed (fold the detail
into the PR / runbook).

---

## obsidianai — vault FTS index races the NetBird sidecar at startup

- **Logged:** 2026-06-20
- **Severity:** low — degraded search context, self-limiting; NOT an outage.
- **Same bug class as:** PR #259, which fixed the *orchestrator-room* version of this race.
  This is its *vault-index* sibling, deliberately left out of #259 to keep that PR focused.
  Background: memory `mesh-pod-startup-race`, and the 2026-06-20 field lesson in
  `docs/runbook-obsidianai.md`.

**Symptom.** On every obsidianai pod (re)start, two tracebacks appear in
`docker logs obsidianai`:
`vault/indexer.py:47 clone_or_pull` → `git pull --ff-only … gitlab.manamesh.org … Could
not connect … after 1 ms` — one per vault profile (`daily`, `dnd`).

**Root cause.** `main.lifespan` runs the per-profile vault indexer
(`indexer.clone_or_pull()` then `reindex()`, `app/obsidianai/src/main.py` ≈L81–98) as a
**one-shot, best-effort** step **before the NetBird sidecar has finished peering** — the
exact window that used to strand the orchestrator rooms. The failure is caught ("Vault
indexing failed for profile … (continuing anyway)"), so the bot still starts, but the
FTS5 search index is **not rebuilt this boot** and stays stale until the next clean
restart that wins the race.

**Why it's only "low".** The *worker* re-`git pull`s the full vault per job
(`worker_vault_path`), and the index clone persists from the prior boot, so the agent
still reads current notes — only the bot's FTS context pre-selection (the "N context
notes" it injects) is stale. No messages are dropped.

**Fix options (decide in the follow-up session).**
1. **Retry until success** — mirror the orchestrator-room fix
   (`MatrixBot._provision_orchestrator_rooms` in `app/obsidianai/src/bot/matrix_bot.py`).
   Indexing isn't on the bot's sync task, so it needs its own retry/deferral wrapper.
2. **Defer indexing to after proven connectivity** — kick it from `sync_forever` (after the
   first successful sync) or a background task instead of from `lifespan`. Cleanest robust fix.
3. **Entrypoint mesh-gate** — `app/obsidianai/src/entrypoint.sh` curl-waits for
   `gitlab.manamesh.org` / `matrix.manamesh.org:443` before `python main.py`. Simplest and
   also de-noises first-boot logs, but a fixed timeout doesn't eliminate the one-shot flaw
   the way a retry does → treat as defense-in-depth on top of 1 or 2, not a replacement.

**Pointers.** `app/obsidianai/src/main.py` (lifespan indexer loop) ·
`app/obsidianai/src/vault/indexer.py` (`clone_or_pull`, `reindex`) ·
`app/obsidianai/src/bot/matrix_bot.py` (`_provision_orchestrator_rooms` — the precedent) ·
`docs/runbook-obsidianai.md` (2026-06-20 field lesson).

---

## Nextcloud preview cache inflates the nightly Kopia tree-walk

- **Logged:** 2026-06-22
- **Severity:** low — a backup-window efficiency cost, not correctness; nothing is at risk.
- **Trigger:** ADR-0036 turned on server-side previews (images + video, on-demand). Previews cache
  under `/tank/nextcloud/appdata_*/preview` — the **nas-resident** Kopia source.

**Why deferred.** The preview cache is a pure, **regenerable** cache (re-renders on demand), yet it
lands in the NAS Kopia source and adds to the nightly small-file **tree-walk** that ADR-0011 /
`docs/runbook-backups.md` already call the *dominant* nightly cost (~8–9 min, tree-walk-bound, not
hash/upload). On-demand keeps the cache to only-viewed files, so it isn't urgent — but excluding it is
the single highest-leverage backup tidy-up and would *shrink* the existing nightly, not just hold the
line.

**The fix (decide in the follow-up session).** A per-source Kopia exclude on the nas-resident client:
`kopia policy set /tank/nextcloud --add-ignore '/appdata_*/preview'` — declaratively via the
`hosts/kopia/kopia.nix` `policy set` idiom; the nextcloud snapshot itself is defined in
`hosts/nas/backups.nix`. Zero data risk (regenerable). Amend `docs/adr/0011-backups-kopia.md` +
`docs/runbook-backups.md` with the exclusion when done.

**Pointers.** `hosts/nas/backups.nix` (nextcloud snapshot source) · `hosts/kopia/kopia.nix` (`policy
set` idiom) · `docs/adr/0011-backups-kopia.md` (tree-walk-is-dominant note) · ADR-0036 / memory
`nextcloud-previews`.
