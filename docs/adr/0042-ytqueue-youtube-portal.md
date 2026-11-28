# 42. ytqueue: a sequential YouTube download-job portal

- Status: Accepted
- Date: 2026-06-30
- Deciders: Daniel
- Amended: 2026-07-22 — the wedged-lane alarm is built: `hosts/msa2/ytqueue-lane-reporter.nix` reads YTPTube's SQLite every ~5 min and pushes Gatus `services_ytqueue-lane` (16m heartbeat DMS; email+ntfy — the estate alert path, upgrading the sketched bare-ntfy idea)
- Amended by [0064](0064-media-rescan-doorbell.md) (2026-08-02) — the `ytqueue-jellyfin-rescan` 5-minute `find -newer` timer this ADR shipped is **removed**: YTPTube now rings a Kestra doorbell on `ITEM_COMPLETED` (instant, and it covers deletions, which `-newer` structurally could not), with a daily backstop behind it. The age-prune keeps its own direct `/Library/Refresh` poke.
- Amended: 2026-09-17 — **no app login, still** ([[stale-page-shell]]). YTPTube 2.7.0 shipped accounts switched ON by default. Once that release was live the portal was locked: every call without a session answered 401, and the UI opened on "Create your account". `YTP_DISABLE_AUTH=true` restores this ADR's posture (the mesh ACL is the gate). Gatus's `ytqueue` row now asserts it from the app's own `/api/auth/status` (`disabled == true`), so a release that drops the switch turns the row red. Separately, from 2.7.3 the ytptube image runs its own PO-token provider on `:4416`, the port the `bgutil` sibling already holds in the pod's netns. It is held off (`YTP_BGUTIL_ENABLED=false`) so the pod keeps the two-container shape decided here; whether to adopt the bundled provider instead is open ([[ytqueue-bundled-provider]]).
- Amended: 2026-11-25 — **one target, and a video in the media root moves into it** (Daniel; [[ytqueue-root-downloads]]). The registry's `Movies` row is dropped: Jellyfin never had a library for it. A job that brought no folder, under a preset without one, landed in the media root, outside every library and out of the prune's reach; the channel task of 2026-11-23 did so with its first download. The `pipeline` preset now carries `Youtube` and is YTPTube's default (`YTP_DEFAULT_PRESET`), and `ytqueue-automove` on msa2 (every 15 min, root over the NFS mount like the prune) moves a video YTPTube's own history says it wrote to the root into `Youtube/` — never a file YTPTube did not write, never over one already there — and a failed run turns `hosts_msa2` red.
- Amended: 2026-11-26 — **the bgutil sibling stays the provider, the bundled one stays off** (Daniel: *"keep"*; [[ytqueue-bundled-provider]]). The question the 2026-09-17 amendment left open closes on this ADR's own shape: a fix to the provider alone moves without waiting for a YTPTube release, and the pair's pins, the press's paired move and the pair check stay with it.
- Amended: 2026-11-28 — **Robin's phone, iPad and PC join the audience** (Daniel: *"Robins phone and pc gets access to jellyfin and ytqueue"*, *"Robins ipad joins ytqueue and jellyfin"*; [[robin-media-exit-optin]]). They are in `acc_ytqueue` beside Daniel's four, so the Decision's "Daniel-only" no longer holds. The mesh stays the gate, still with no app login, so every member shares the one queue and history with the same rights: submit, cancel, remove records, edit presets and tasks, `pipeline` among them. No member deletes a file through YTPTube: `remove_files`, the file browser's control and the console stay at YTPTube's off defaults (read at v2.7.7) and `compose.yaml` turns none on. Robin's downloads land in the one `Youtube` target with Daniel's, so they show in its Jellyfin library and in Nextcloud's "Media", pruned at 60 days.

## Context

The shape this converged on: a **sequential
download-job portal** that pulls any YouTube video into the media tree.

The decision that usually dominates here — download robustness — is handled by tool choice plus a runtime-freshness exception, below. And the
consumers already exist: **Jellyfin** (ADR-0040) and **Nextcloud** both already read the NAS `tank/media`
dataset, so this is **one new pod feeding existing consumers**, not a media stack.

## Decision

Add **ytqueue** as a per-service H2S pod on msa2 (ADR-0003) — the **vaultwarden/jellyfin class** (sidecar +
app + nginx, SQLite, no DB container) **plus a 4th internal container** (the bgutil POT provider) — via the
canonical **3-cycle mesh rollout** (tofu identity → nix pod → tofu DNS).

- **Engine `yt-dlp`, tool YTPTube** (`ghcr.io/arabcoders/ytptube`) — a WebUI + REST queue purpose-built for
  this. **Sequential** (`YTP_MAX_WORKERS=1`). The browser extension and a future Kestra flow (ADR-0041) hit
  the **same** source-agnostic API.
- **`target` is a per-job field** mapped by a declarative **target registry** (subfolder / Jellyfin library /
  retention) — the one source of truth that the submission and the age-prune both derive from.
- **PO tokens** — yt-dlp's `tv` default needs no PO token, so the stock path frequently works
  token-free; **bgutil** (`brainicism/bgutil-ytdlp-pot-provider`, pinned to the SAME version as YTPTube's
  bundled bgutil plugin — currently `1.3.1`; a major-version mismatch makes the plugin refuse the provider)
  is the **backstop**. **yt-dlp freshness**: pin the image **but** let `YTP_YTDLP_AUTO_UPDATE` refresh yt-dlp at
  runtime — the **felddy/Foundry auto-download precedent (ADR-0028)**, a bounded documented exception to
  strict pinning (ADR-0010).
- **Storage** — the NAS `tank/media` mirror, as a **subtree** (`tank/media/Youtube/` beside `Movies/`), **not**
  a new dataset and **not** msa2 NVMe (keeps a churny cache off the single unmirrored OS disk; reuses the
  existing Jellyfin/Nextcloud mounts). YTPTube runs `user: "33:33"` so downloads land group-uniform on the
  `33:33 2775` setgid tree. Config on msa2 NVMe (ADR-0014).
- **Exposure** — mesh-only `acc_ytqueue → scar_ytqueue:443` (nginx terminates the wildcard, ADR-0006/0012),
  `acc_baseline` posture-gated, **Daniel-only**. The mesh is the auth gate (no app login in v1).
- **Eviction** — per-target **age-based** (`Youtube` ~30d, `Movies` permanent), **no quota**. The prune is a
  host-root `find` over NFS (`no_root_squash`) next to the curated library, so it **must** be defensively
  scoped to the named transient targets (lands with the prune PR).
- **Backups** — **none** (ADR-0011 exemption, recorded in `app/ytqueue/README.md`): bulk downloads are
  mirror-protected + re-acquirable (the jellyfin `tank/media` precedent), and `/config` is re-creatable.

## Consequences

- Adds one always-on pod, one mesh peer (`ytqueue`), one DNS record, one Gatus probe, and **one extra
  internal container** (bgutil) beyond the standard H2S three.
- **In-app config is not declarative** (like Jellyfin libraries / Foundry worlds): the YTPTube presets (format,
  the bgutil `--extractor-args`, the `--socket-timeout/--retries` watchdog, `.nfo` output) and the per-target
  Jellyfin libraries are set once and recorded in `app/ytqueue/README.md`.
- **yt-dlp drifts from the pinned image at runtime** by design; the image digest
  still pins everything else.
- **The age-prune runs as host-root over `no_root_squash` NFS** next to the movie library — one typo from
  wiping it — so it is hardcoded-path + `[ -d … ] || exit 1` + `-mindepth 1`, scoped to the named target only.
- **No per-job timeout exists in this tool class** (a wedged job blocks the single lane) → a queue-depth /
  oldest-running-age **ntfy alarm** compensates (follow-up; "alert me, I cancel" in v1). **Built
  2026-07-22** — see the header amendment (`ytqueue-lane-reporter` → Gatus `services_ytqueue-lane`).
- **Mixed Nextcloud view is intentional** — the youtube subtree shows in the "Media" external storage, so
  downloads are reachable for desktop sync + the mobile app; prune deletes propagate there.
- **Mesh-only consumption** — submitting/serving devices must run NetBird (the Jellyfin constraint, ADR-0040).

## Alternatives considered

- **MeTube** (proven, `folder` API) — rejected: no native PO-token/bgutil and no `.nfo`. The fallback if
  YTPTube's bus-factor bites.
- **ytdl-sub** — native variable per-job target + lightest, but a **CLI with no HTTP API**; the fallback if we
  ever want the engine fully behind our own contract (a thin shim / Kestra shelling out).
- **Cobalt** — own (non-yt-dlp) extractor, but public instance YouTube-blocked, self-host IP-blocked under
  load, returns a stream not a library file. Wrong shape.
- **Tube Archivist** (fixed channel/video layout, Elasticsearch+Redis) — wrong shape, wrong weight.
- **A separate `tank/youtube` ZFS dataset** — rejected: age-only eviction needs no per-dataset quota, and the
  subtree inherits `tank/media`'s backup-exempt + no-snapshot properties for free.
- **Storage on msa2 NVMe** — rejected: keeps the churny cache off the single critical disk and reuses the
  existing `tank/media` + Jellyfin + Nextcloud mounts.
- **The jim60105 Rust bgutil provider** (`ghcr.io/jim60105/bgutil-pot`) — rejected after a live test: its
  `v0.8.x` major-mismatches YTPTube's bundled Brainicism plugin (`1.3.1`), so the plugin refuses it and the
  backstop fails when a token is required. The provider must version-match the bundled plugin — hence
  Brainicism `1.3.1` (recency misled the first pick; the version pairing is what matters).
- **App-level auth (`YTP_AUTH_*`)** — deferred: the mesh ACL is the Daniel-only gate and app-auth would add
  friction to the very submission path the portal exists for. A clean later hardening.
