# 94. Nextcloud learns of files written behind its back from a ringer

- Status: Accepted — Daniel's call, 2026-10-18, on the agent's proposal: *"lets do imagegen now, the
  others as a task. As the "ringer" type you mentioned."* The build is [[imagegen-nextcloud-ring]];
  the other storages are [[nextcloud-external-ringers]].
- Date: 2026-10-18
- Deciders: Daniel
- Anchors: [0088](0088-imagegen-comfyui-session-on-the-card.md) (the imagegen pod, whose receipts
  ring), [0064](0064-media-rescan-doorbell.md) (a doorbell and a backstop — the same shape for
  Jellyfin), [0033](0033-observability-gatus-ntfy.md) (host-pushed health rows), [0068](0068-container-lan-default-deny.md)
  (no path between two workloads is added), [0014](0014-storage-layout.md) (the tank reaches msa2 over NFS)

## Context

Four tank folders appear in Nextcloud as Local external storages — Recordings, Media, Edgewalk CI and
Imagegen — and things other than Nextcloud write into each of them. Every one carries
`filesystem_check_changes 1`, and the estate's docs said that makes such a write show "on next
browse". Measured on 2026-10-18, that is true only for a client that **lists the folder that
changed**:

- Daniel's desktop client (mirall 34.0.4) polls the root folder's ETag about every 30 s and walks
  down only when it changed. A file written behind Nextcloud's back changes no ETag — Nextcloud's
  index does not know it — so the client never lists the folder, and the check never runs. A
  ComfyUI clip written at 21:32:36Z had no row in the file cache fourteen minutes later, while the
  client polled the root 45 times.
- One `occ files:scan --shallow` of the clip's folder took under a second, added the row, and
  changed the ETags of the folder, its parent and the storage's root. The client's next poll walked
  down and fetched the clip **six seconds after the scan**.
- Daniel's workaround — touching anything in the storage through Nextcloud — worked for the same
  reason: an edit through Nextcloud changes ETags, the client walks down, and its listing finally
  runs the check.
- `occ files:scan` exits 0 on a path it cannot find; only its own `Errors` count says so.

The web UI and rclone list what they open, so they never showed the problem. Raising the check
setting cannot help: no setting makes Nextcloud look at a folder nobody asks for.

## Decision

1. **A writer that changes a storage behind Nextcloud's back rings, and msa2 answers with a walk**:
   every folder of the storage whose mtime moved since the last walk that finished is
   shallow-scanned by the Nextcloud that serves it, parents first. A file added, removed or renamed
   moves its own folder's mtime, so walking **folders** sees deletions too — ADR-0064's blind spot was
   `find -newer` over files. The scan propagates ETags to the storage's root, which is what sync
   clients poll. A walk's mark is set a minute back, because the tank's mtimes come from nas's clock;
   a folder scanned twice costs a second.
2. **The ring is an event on msa2's own disk, never a network call.** Imagegen's is the supervisor's
   receipts file, appended ≤ 2 s after a prompt leaves ComfyUI's queue and when a session ends, and
   watched by a systemd path unit. The engine keeps no network, and no workload-to-workload path is
   added (ADR-0068): msa2 tells the Nextcloud container through `docker exec`, as every Nextcloud
   reconciler on msa2 does.
3. **A backstop timer runs the same walk** 15 minutes after the last run ended: a ring dropped while a
   walk ran (the walk also walks again when a receipt lands during it, up to five times), a deferred
   walk, a write nothing rang for. A walk with nothing changed touches neither Nextcloud nor the
   tank's files.
4. **Readiness is the estate's one predicate** (`hosts/msa2/nextcloud-ready.nix`), and not ready is a
   deferral; the pod down and the tank away are too. A scan's verdict is its own `Errors` count, never
   its exit code. A folder the walk cannot read fails the walk.
5. **The ring's witness is its own record**, written by `ExecStopPost` whatever the walk did — a crash
   or a kill included — and judged by the storage's health row. Bounded, because the imagegen row
   pages on its first red push: failing for 20 minutes, deferred for two hours, no run for an hour.
   No record at all is a ring that has not run yet, and is not red.
6. **Imagegen first.** Recordings, Media and Edgewalk CI get their ringers in
   [[nextcloud-external-ringers]], each from what its writer can ring with.

## Consequences

- A render reaches Daniel's synced folder by itself, about half a minute after it finishes — the
  client's poll, not the scan, is most of that.
- One short `occ` run per changed folder per finished prompt, and nothing while nobody renders.
- The storage's mount point and user are spelled in the ring module (`ncPath`): the storage was made
  by hand (`app/imagegen/README.md`), so renaming it without that line fails every scan, and the
  row says so after 20 minutes.
- `filesystem_check_changes 1` stays on every storage: it is still what makes the web UI and rclone
  see a change the moment they list a folder.
- Every branch of the walk and the record runs at build against a stub `docker`, and each record is
  read back by the lane check that judges it (`checks.imagegen-nextcloud-ring-tests`).

## Alternatives considered

- **Nextcloud's own listener** (`occ files_external:notify` with the `files_inotify` app): it would
  cover every storage at once, but needs the PHP inotify extension built into the image (absent),
  an app whose support for this version was not checked, and a long-running listener per storage to
  supervise — and writes made on nas itself would still go unseen.
- **A scan every minute while a session is up**: no ring needed, but it walks the tree over NFS every
  minute while Daniel works — the shape ADR-0064 retired for Media.
