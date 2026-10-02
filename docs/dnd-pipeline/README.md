---
consumes: [craig (files), nextcloud (files), whisper (local), gitlab (git), gitlab-runner (ci), dnd-worker (ci), obsidianai (git), dndlog (files), vault (files)]
see-also: [quartz-builder]
adr: [0027, 0038]
---

# The D&D recording pipeline — one home for the whole chain

A Discord session recorded by Craig becomes, without anyone touching it, a
transcript, AI-written session notes, and a published campaign website. This page
is the composite system's front door: the chain in one place, each hop's transport
named, and pointers to where every piece is documented in depth. No single service
"is" the pipeline — that is exactly why this home exists (the estate graph's
composite-system case, `docs/README.md` "The estate graph").

## The chain

1. **Craig records → the share** *(files)* — the craig pod's exporter cooks the
   recording and writes it to `/tank/recordings/craig/…` through a bind mount,
   atomic-rename safe (`app/craig/exporter/`, `app/craig/README.md`).
2. **Share → campaign repo** *(git over the mesh)* — `recording-ingest` on msa2
   (`hosts/msa2/recording-ingest.nix`, a host timer, not a container) waits for
   the folder to go quiet, routes it by channel, and pushes a `session/<date>_<id>`
   branch (audio on git-LFS) to `gitlab.manamesh.org/campaigns/…`, then
   verify-deletes the share copy. **Nextcloud never transports the automated
   path** — it is the human browse view over the same bytes, and the manual
   ingest door: a hand-dropped folder under `craig-recordings/manual/` routes
   like a Craig cook (`app/craig/README.md`).
3. **Push → transcribe job** *(ci)* — the push itself triggers CI on the
   `manamesh-pipeline` runner lane. Job containers sit on the local `manamesh-ci`
   docker network with **no mesh sidecar**: they reach whisper at
   `http://whisper:8000` and GitLab by docker-DNS alias, never over the mesh
   (`ci/recording-transcribe.yml`, `ci/recording-meetings.yml` for meetings;
   stage contract and checkpoint rules: `app/dnd-worker/README.md`). The tool image is
   a nix build that `hosts/msa2/ci-images.nix` docker-loads onto msa2 at every converge —
   no registry in the path (`app/dnd-worker/image.nix`, [[ci-tool-images-nix]]).
4. **Land + enqueue** *(git)* — the transcript lands on main and a job-file drops
   into the content repo's `recording-jobs/pending/` — git as the queue.
5. **Agentic notes** *(git + egress)* — the obsidianai portal's scanner polls the
   content repos over the mesh, runs a Claude-Code agent in a vault clone
   (Anthropic API is plain egress through its sidecar), and pushes notes to
   `vault/` in one commit (ADR-0038; `app/obsidianai/README.md`).
6. **Publish** *(files)* — the `vault/**` push fires `ci/recording-publish.yml`:
   the job runs on the store-built `quartz-builder:ci` image (`app/quartz-builder`,
   Quartz v4 + its `node_modules` baked in, docker-loaded onto msa2 by
   `hosts/msa2/ci-images.nix`), fetches `vault/`'s own LFS files (images, PDFs — never
   the recordings), switches analytics off in the site's settings whatever the repo's own
   say, builds the vault, refuses to publish if an LFS pointer or an analytics loader is
   left in the built site, and rsyncs the site into
   `/var/lib/sites/<site>/<slug>/`, which the dndlog/vault containers serve read-only —
   content updates never touch a pod (`app/dndlog/README.md`, `app/vault/README.md`).
   The meetings site is built by Quartz v5 since 2026-10-03: its job runs `quartz-publish`
   on the `quartz:ci` image (`app/quartz/README.md`), which also serves the site's fonts and
   libraries itself; the other sites move to it one group at a time ([[quartz-v5]]).

Channels: *(files)* = a shared filesystem hop, *(git)* = a repo push/poll,
*(local)* = the `manamesh-ci` docker network, *(ci)* = a GitLab CI trigger or the
runner lane itself, egress = plain internet through a pod's own netns.

## Deliberately NOT in the path

- The `app/claude` generate pod — retired from this chain by ADR-0038 (its
  `manamesh-ci` alias survives, unused by any live recording template);
  `ci/recording-pipeline.yml`, the pre-0038 template, is kept as record — still included
  by avernus-dm-vault, obsidianbuddy, manamesh-vault and research-de for its `publish` job
  (read 2026-09-03; research-de since 2026-09-24), its session stages dead.
- kestra and tts — no recording flows, no narration; nothing rides them today.

## Operating notes

- End-to-end latency is no longer the portal's hourly scan: the exporter pokes ingest and
  the enqueue pokes the portal (`recording-pipeline-pokes`,
  landed 2026-08-27 — cook to obsidianai queue measured at 48 s; the timer (15 min) and the hourly
  scan remain as fallbacks, see `recording-pokes-relax-fallbacks`).
- Campaign-repo bootstrap (groups, tokens, runners — one-shot GitLab-side state):
  [`../runbook-phase8-campaigns.md`](../runbook-phase8-campaigns.md).
- Decisions: ADR-0027 (the pipeline), ADR-0038 (agentic notes, the current
  shape); ADR-0027's in-CI LLM description is superseded by 0038's amendments.
