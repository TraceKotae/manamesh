# 47. edgewalk CI artifact archive: Kestra → host folder → Nextcloud external storage

- Status: Accepted
- Date: 2026-07-14
- Deciders: Daniel

## Context

Daniel's game project **edgewalk** (`gitlab.manamesh.org/edgewalk/edgewalk`, its own repo — **out of
scope here, never edited**) builds three platform binaries per pipeline via `.gitlab-ci.yml`:
`export-linux` → `dist/edgewalk-linux-x86_64.tar.gz`, `export-windows` → `…-windows-x86_64.zip`,
`export-android` → `edgewalk-android.apk`. GitLab keeps only **each ref's LATEST** artifacts and expires
the rest after **4 weeks**, so older build history is gone. The ask: a durable **180-day** archive in
Nextcloud, **one folder per pipeline** (e.g. `Pipeline 456 develop 2026-07-14 (a1b2c3d4)`), browsable as
user `daniel`, with folders older than 180 days auto-deleted.

The estate has every rail this needs. Kestra (ADR-0041) is the declarative scheduler with a proven
GitLab-API shape (ADR-0044: it already reaches `gitlab.manamesh.org:443` from the worker JVM via
`srv_acc_gitlab`). Nextcloud already surfaces host folders as read-only **external storage** via
`occ files_external` (the Jellyfin "Media" + Craig "Recordings" pattern, ADR-0040). Kestra and Nextcloud
**both run on msa2**, so a shared folder is a plain local bind-mount — no NFS, no mesh hop.

What is new: a Kestra flow **writing to a host folder** for another service to read, and a **new
external-project credential** (edgewalk is not part of the monorepo).

Two mechanisms were weighed for getting the binaries into Nextcloud:

- **WebDAV PUT into daniel's real NC account.** Rejected: Kestra's native `http.Request` returns the
  body as a *string* (corrupts a binary tar.gz/apk), and its file-upload path is multipart form data,
  not the raw octet-stream PUT WebDAV needs — so a binary-safe streaming PUT is not a supported native
  primitive. It would also need a new `scar_kestra → srv_acc_nextcloud` grant and an NC app password,
  and would consume NC quota.
- **A host folder surfaced as external storage** (chosen). `io.kestra.plugin.core.http.Download` stores
  the GitLab response **binary-safe** to internal storage; `io.kestra.plugin.fs.local.Upload` (a native
  worker-JVM task that `Files.createDirectories` + copies) writes it to a bind-mounted host path. No
  mesh grant, no WebDAV, no NC quota. Retention becomes a trivial host-side `find -mtime`.

Trigger: **poll, not webhook.** CI jobs join the `manamesh-ci` *docker* network (no mesh sidecar), so
they cannot reach Kestra's mesh-internal webhook without giving job containers mesh access — a much
larger change. And a fire-once webhook lost during a deploy bounce or the daily WAN blip is a
permanently-missed archive, whereas polling + folder-existence dedup self-heals. Every other Kestra flow
polls, for the same reasons.

## Decision

**A new `edgewalk-artifacts` Kestra flow (`app/kestra-flows/`) mirrors each new successful pipeline's
binaries into `/var/lib/edgewalk-ci/<Pipeline …>/` on msa2 NVMe, surfaced to `daniel` as the read-only
"Edgewalk CI" Nextcloud external storage; a host timer prunes folders older than 180 days.**

- **All file I/O is native worker-JVM tasks** (the mesh + the host folder are worker-only; the exec
  sandbox is off-mesh and can't write host paths, ADR-0041). `http.Request`/`Download` talk to GitLab
  with a `PRIVATE-TOKEN` header; `fs.local.List`/`Upload` read/write `/artifacts`. The two Python steps
  (`select`, `map`) are **pure logic** (parse JSON from env, emit output vars) and run in the sandbox
  with its default `--network none` — they touch nothing but their inputs.
- **`fs.local` is deny-by-default**; `/artifacts` is allowlisted via `kestra.plugins.configurations`
  (⭐ kebab-case `allowed-paths`, one entry per task type — plugin-fs#219).
- **Folder per pipeline, enriched:** `Pipeline <id> <ref> <YYYY-MM-DD> (<short-sha>)` (ref `/`→`-`
  sanitized), built from each job's embedded `pipeline` object. **Clean platform binaries** inside
  (single-file GitLab artifact endpoint), **all successful pipelines** on any branch (incl. manual
  FEAT/BUG/HOT). Per-artifact download+upload is `allowFailure` (a missing/expired artifact is
  best-effort, never aborts the batch or spams the error channel).
- **Poll:** Schedule `*/15 0,7-23 * * *`, `timezone: Europe/Berlin` (07:00–00:45; no polls 01:00–07:00,
  which brackets the 03–04 UTC kopia/WAN window ≈04–06 Berlin). `select` bounds evaluation to pipelines
  active in the **last 7 days** (caps re-checking artifact-less FEAT/BUG pipelines each poll) and dedups
  by folder existence — stateless, survives Kestra's disposable DB, self-heals after an outage. Structural failures → `matrix-notify` (house pattern); no Gatus DMS
  (a missed archive is benign and must not add a WAN-blip false-alarm source).
- **Storage & perms:** msa2 NVMe (not the NAS — keeps Kestra off NFS; artifacts are regenerable, so no
  Kopia source, the tank/media precedent). `/var/lib/edgewalk-ci` is `33:33 2775` (setgid); the Kestra
  worker (uid 1001) writes via `group_add: 33`, so files land gid-33 and www-data (uid 33) reads them.
  Nextcloud mounts it **read-only** (daniel browses/downloads; deletes are the timer's job).
- **Retention:** `edgewalk-ci-retention` systemd timer (daily) removes direct child folders with mtime
  > 180 days (each folder is written once, so mtime == archive time).
- **New credential:** a project-scoped **`read_api`** token on `edgewalk/edgewalk` (base64) in
  `sops app/edgewalk-ci/secrets.yaml`, surfaced as `SECRET_EDGEWALK_GITLAB_TOKEN` and read by the flow
  as `{{ secret('EDGEWALK_GITLAB_TOKEN') }}` — never the exec sandbox. Existing GitLab tokens (scoped to
  other repos) are **not** widened. **No NetBird change** — GitLab is already reachable, NC is local.
- **One-time manual step** (post-deploy, the estate has no `files_external` automation — Media &
  Recordings were done by hand): `occ files_external:create "/Edgewalk CI" local … -c datadir=/mnt/edgewalk-ci`
  + `filesystem_check_changes 1` + `applicable --add-user daniel` (`app/edgewalk-ci/README.md`).

## Consequences

- **edgewalk stays untouched** — the collection is pull-based from the manamesh side; a `.gitlab-ci.yml`
  or webhook approach was explicitly ruled out to respect that boundary.
- **Latency, not real-time:** a build is archived within ~15 min of finishing during Daniel's hours;
  a build finishing in the 01:00–07:00 dead zone lands at 07:00. Acceptable for a 4wk–180d archival tail
  (GitLab serves the latest live).
- **First "Kestra writes a host folder" pattern** in the estate — a reusable seam (native `fs.local`
  under an `allowed-paths` allowlist + files_external) for any future flow that needs to hand a service a
  file. The sandbox posture is unchanged: only pure-logic scripts run sandboxed; all I/O stays native.
- **NVMe cost, no backup:** ~150 MB/pipeline of regenerable output on msa2 NVMe, mirror-free and
  Kopia-free by design (rebuild the pipeline to regenerate). Confirm NVMe headroom over time.
- **Blast radius of the new credential:** a read-only project token; worst case is read access to
  edgewalk's CI, and it lives only in sops on msa2 + the flow's worker env. Revocation is one click in
  GitLab + deleting the sops key.
- **Best-effort completeness:** a pipeline whose artifacts expired before it was ever archived (a Kestra
  outage longer than GitLab's 4-week window — implausible for active dev) yields a partial or empty
  folder rather than an error.
