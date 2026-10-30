# 86. Manyfold: a 3D-model library for Daniel and Robin, single-user behind its mesh group

- Status: Accepted — decided by Daniel in the design session of 2026-09-13 and his go on the build
  the same day; the build is [[manyfold-library]]. [amended 2026-09-13, Daniel's call: the library
  dataset deduplicates — §4.] [amended 2026-10-30, Daniel's call: a second library, for FDM prints, on
  a dataset of its own — §4, §5; the build is [[manyfold-fdm-library]].]
- Date: 2026-09-13
- Deciders: Daniel
- Anchors: [0080](0080-two-lane-service-shapes.md) (lane 2),
  [0042](0042-ytqueue-youtube-portal.md) (the three-landing rollout),
  [0014](0014-storage-layout.md) (bulk on the NAS, the database on NVMe),
  [0011](0011-backups-kopia.md) (backup-by-default, the restore pair),
  [0013](0013-access-control-model.md) (the capability group as the gate),
  [0075](0075-store-built-images.md) (the store-built image)

## Context

Daniel wants one place for 3D-printable models — STL files and their kin — that he and Robin can
browse, upload to and send straight to their slicers. Models are often bought, or vanish from the
sites they came from, so the library is worth backing up together with the tags and collections that
describe it. Manyfold is the self-hosted application built for exactly that: a web library that
indexes model folders, previews models in the browser and opens them in a desktop slicer.

Measured at the design session: nixpkgs carries no Manyfold package or module at either pin, and
NGIpkgs' package is 0.134.0 — below 0.140.0's fix for CVE-2026-46336 — with its NixOS tests marked
broken. There is no first-class nix path, so ADR-0080's ladder puts Manyfold in lane 2.

## Decision

1. **A lane-2 H2S pod at `manyfold.manamesh.org`** — the NetBird sidecar, the Manyfold image and nginx
   terminating the wildcard — rolled out in ADR-0042's three landings: mesh identity, then the pod,
   then the DNS record and the Gatus row.
2. **The `manyfold-solo` image** — SQLite and an internal Redis in one container — instead of
   upstream's advice of a separate Postgres for best performance: Daniel's pick, named to him as that
   departure. It buys a pod with no database container and no database major to migrate; at two users
   the performance case is not expected to bite.
3. **Single-user, no login.** Daniel: *"multiuser is not needed at the current scope (robin and me). If
   we open up access in the future it will become a necessity."* Manyfold signs every visitor in as its
   administrator, so the `acc_manyfold` group — Daniel's four devices and Robin's three — is the whole
   access control. Letting anyone else in means turning multiuser on first.
4. **Storage per ADR-0014.** The models on their own dataset, `tank/manyfold`, with Manyfold the only
   writer, owned 33:33 so that a later Nextcloud view needs no chown; nas holds the ownership with a
   tmpfiles rule. The SQLite database and plugins on msa2's NVMe, `/var/lib/manyfold/config`.
   *Amended 2026-09-13 (Daniel):* `tank/manyfold` deduplicates (`dedup=blake3`) — the estate's only
   deduplicated dataset. Models share byte-identical parts, the busts' above all, and Manyfold keeps a
   full copy of each in every model's folder: it only flags identical files as "Duplicated file"
   (SHA-512), and its fix deletes the copy. ZFS consults the dedup table on writes and deletes, never
   on reads; at the dataset's 1M records the table is about 10,000 entries per 10 GB, and the pool
   runs OpenZFS 2.4 with fast_dedup. Only blocks written after the change deduplicate. Proven when
   enabled: two identical 64 MiB writes gave 64 blocks allocated and 128 referenced.
   *Amended 2026-10-30 (Daniel):* FDM prints get a library of their own, `FDM`, on a dataset of their
   own, `tank/manyfold-fdm`, bound at `/libraries-fdm`, beside the first library, named `MSLA` in the
   app, which does not move. It stays one Manyfold: one pod, one database, one mesh group, so
   whoever reaches the page administers both. The bind is a sibling because `/libraries` is itself a
   library and Manyfold refuses a library inside another. The new dataset deduplicates too, so
   `tank/manyfold` is no longer the only one. Daniel: *"dedup on its free today"*, shown that the first
   dataset's table then held 226 blocks with none shared, against the agent's proposal of off. The table
   is the pool's, so identical files are stored once across both libraries. Proven before any model
   landed: a plain write of a `tank/manyfold` file into the new dataset left the table at 226 blocks
   allocated, and took its five blocks to two references each.
5. **One restore pair in Kopia** (ADR-0011): `/var/lib/manyfold/config` and `/tank/manyfold`,
   snapshotted in one pod-stopped window, nightly at 03:40 UTC. *Amended 2026-10-30:*
   `/tank/manyfold-fdm` joins the same job, because one database describes both libraries: all three
   sources come from one window, and a separate job could not promise that.
6. **The image moves with the press** (`trackedTag = "*.*.*"`), like every vendor recipe.

## Consequences

- Anyone who reaches the page is an administrator: they can delete models — which deletes the
  folders on the NAS — and change every setting. The mesh group decides who that is, and Kopia is the
  undo. Accepted for a two-person library. No library can be kept from anyone who reaches the page.
- Multiuser stays available as a later, deliberate change: an environment variable
  (`MULTIUSER=enabled`) and a restart, with the administrator's first-use credentials as its sign-in.
- The pod's one inbound rule is `acc_manyfold -> scar_manyfold:443`. The app's own port and its Redis
  listen inside the pod's network namespace with no mesh rule, so default-deny refuses them.
- The 3D viewer loads some decoders from the internet — gstatic, raw.githubusercontent and jsDelivr —
  for Draco GLTF, LDraw and `.3dm` previews. The browser fetches code; no library data leaves. Written
  down rather than blocked, because a content security policy would break those previews.
- `/health` is Rails' boot check, not a database check, so the Gatus row says the app is up, not that
  every part of it works.
- A new image migrates the database when it starts, so going back past a migration is a restore of
  the pair, not a generation switch.

## Alternatives considered

- **The plain `manyfold` image with a Postgres beside it** — upstream's recommendation; not chosen at
  this scale (decision 2).
- **NGIpkgs' package and module, lane 1** — below a security fix, with its tests broken.
- **Multiuser from day one** — a login for both people with nothing to protect between them; it stays
  one switch away (decision 3).
- **A folder Nextcloud also shows, or one under `tank/media`** — not chosen: Daniel picked a dataset of
  its own with Manyfold the only writer. Manyfold deletes model folders and writes its own files into
  them, and ADR-0011 wants a backup source nothing else shares.
- **For FDM (2026-10-30): one dataset with two folders** — no new dataset or Kopia source, but the live
  library's files move by hand and its bind is re-pointed in step with a landing. **A tag instead** — no
  folder tree, upload target or navigation link of its own. **A second Manyfold pod** — a second
  database and mesh identity, with nothing to separate between the same two people.
