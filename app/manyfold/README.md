# app/manyfold — Manyfold, the 3D-model library (mesh-only)

**Manyfold** is where Daniel's and Robin's 3D-printable models live: STL files and their kin, browsed
and tagged in a web page, previewed in the browser, and handed straight to a slicer. It runs at
`https://manyfold.manamesh.org`, reachable only from their own devices over the mesh
([ADR-0086](../../docs/adr/0086-manyfold-model-library.md)).

## Who can reach it, and what that means
- **Two people, seven devices** — Daniel's four and Robin's three, the `acc_manyfold` group in
  `netbird/groups.tf`. Nothing else on the mesh can open it.
- **There is no login.** Manyfold runs single-user: every visitor is signed in as its one
  administrator. So that group *is* the gate — whoever reaches the page can upload, edit and delete
  anything and change every setting. Adding a person is an access decision, and opening it to anyone
  beyond Daniel and Robin makes multiuser a necessity first (Daniel, 2026-09-13).
- **Deleting a model deletes its folder on the NAS.** The undo is Kopia (Backups, below).

## First use
The first visit — Daniel's — sets the administrator's email, username and password. Single-user mode
never asks for them again, but they are the sign-in if multiuser is ever turned on, so they go into
Vaultwarden. Manyfold then asks for a library: give it the path **`/libraries`**, the NAS dataset as
the container sees it. Models uploaded in the web page land there.

## Libraries
Two, in the one Manyfold ([ADR-0086](../../docs/adr/0086-manyfold-model-library.md) §4):

| Library | For | In the pod | On the NAS |
|---|---|---|---|
| **MSLA** (the default) | resin prints | `/libraries` | `tank/manyfold` |
| **FDM** | filament prints | `/libraries-fdm` | `tank/manyfold-fdm` |

- **Both are open to everyone who can open the page.** There is one administrator and no login, so
  no library can be hidden from anyone.
- **A model lives in one library.** The Library field on its edit page moves it: Manyfold copies the
  files over, makes the renders again and deletes the old folder.
- **A new library goes beside the others, never inside one.** Manyfold refuses a library inside
  another (read in 0.153.0's source), so `/libraries/fdm` was never possible: `/libraries` is itself a
  library.

## Shape
An H2S pod ([ADR-0080](../../docs/adr/0080-two-lane-service-shapes.md) lane 2): the NetBird sidecar
(peer `manyfold`), `manyfold-app` — the `manyfold-solo` image: the Rails app, two Sidekiq workers,
SQLite and its own Redis — and `manyfold-nginx`, which terminates the `*.manamesh.org` wildcard on
`wt0:443`. Only nginx is reachable; the app's port 3214 and its Redis have no mesh rule.

The image's entrypoint starts as root, migrates the database, hands its files to `PUID`/`PGID` (33)
and drops to that user — which is why `compose.yaml` sets those two variables and never `user:`.
Plugins are Ruby code loaded from `/config/plugins` when the app starts.

## Storage
- **Models** — a NAS dataset per library (the table above), mounted over NFS. Manyfold is their only
  writer, as uid/gid 33; nas holds that ownership with tmpfiles rules (`hosts/nas/configuration.nix`).
  Manyfold also writes a `datapackage.json` and a `.manyfold/` folder into each model's folder.
- **Identical parts are stored once.** Both datasets deduplicate (`dedup=blake3`, ADR-0086 §4): when
  models share a byte-identical file, like the busts' common parts, every model keeps its own copy in
  its folder, but the NAS stores the blocks once. The table is the pool's, so that holds across the two
  libraries as well. On `tank/manyfold` only files written after 2026-09-13 count. Manyfold still flags
  such files as "Duplicated file"; ignore those warnings, because its fix deletes the copy from that
  model. `zpool get dedupratio tank` on nas shows the saving.
- **Database and plugins** — `/var/lib/manyfold/config` on msa2's NVMe, mounted at `/config`
  (`manyfold.sqlite3`, `plugins/`), owned 33:33 by tmpfiles (`hosts/msa2/services.nix`). A database
  never lives on NFS (ADR-0014).
- **Nothing scans on its own.** Files put on the dataset outside the web page appear after a scan,
  started from the library's page.

## Backups
One restore pair, `manyfold` in `modules/backup-jobs.nix`: `/var/lib/manyfold/config` on msa2, and
`/tank/manyfold` and `/tank/manyfold-fdm` on nas, snapshotted in one window with the pod stopped,
nightly at 03:40 UTC. Restore all three from the same night — the database describes the files of both
libraries.

## Image and updates
`image.nix` pins `manyfold-solo` by digest, and the press moves it to the newest `X.Y.Z` release on
every run (`update-guide.md`). A new image migrates the database when it starts, so going back past a
migration means restoring the pair, not just booting the previous generation.

## Settings kept in the app
Manyfold keeps its settings in its database, so they are written down here rather than declared.
- **Settings → File Derivatives → 3D Renders: on** (Daniel, 2026-09-13). Each 3D file gets a 512×512
  render made on msa2 by `f3d` — about 2 s for a 65 MiB STL — and cards and pages show that image
  instead of loading the mesh. It is saved as `.manyfold/derivatives/<file>/render.<ext>` in the
  model's folder: a PNG, whatever the extension says. A model that renders on its side was probably
  exported Y-up; tick **Y Up** on the file's edit page and it renders again. **A `.3mf` gets no
  render:** `f3d` could not load the one tried in 0.153.0 (`failed to load scene`), and none of the
  three in the library on 2026-10-30 had one. Add an image to the model if its card should show one.
- **Image thumbnails** (the same page): off.
- **Libraries → Show libraries: on** (2026-10-30). The navigation bar gets a link per library and the
  upload form a Library field, which starts on the default library. With it off, that field is gone
  and every upload goes to the default library, whatever else exists.
- **Both libraries' Folder name template: `{creator}/{collection}/{modelName}{modelId}`** (Daniel,
  2026-09-13) — designer, then release, then model, e.g.
  `mammothfactory/dragons-of-the-immortal-flame/varaxathra#1`. It is set per library, and a new library
  starts on the default instead, so set it when creating one. It replaced that default,
  `{tags}/{modelName}{modelId}`, whose tag folders are ordered by how many models in the whole
  library use each tag, so folders drifted as the library grew. A model's folder moves only when
  it is organized: at upload, on an edit saved with **Organize files** ticked, or when a "file
  naming" problem is resolved — so a model uploaded before its creator or collection is set sits
  in `@unattributed` or `@uncollected` until then. Organizing moves the model folder but leaves its
  old parent folders behind, empty; they are harmless.

## Notes
- **Only file types Manyfold recognises are kept.** Anything else is dropped at upload — a Blueprint
  Studio `.bpsp` project, for one. In 0.149.0 that drop also crashes its background job
  (`AddUploadedFileToModelJob`: `undefined method 'valid?' for true`), which retries and then gives
  up; the model itself is unaffected. To keep such a file with its model, zip it and add the zip to
  the existing model — zips are kept, and only a single zip that creates a new model gets extracted
  (read in 0.149.0's source).
- **`/health` means booted, not healthy.** It is Rails' own boot check and does not touch the
  database. It is what Gatus probes (`manyfold` in `control/watchpi/gatus/config.yaml`), so a green
  row says the app is up, not that every part of it works.
- **The 3D viewer fetches some decoders from the internet** when a model needs one: Draco-compressed
  GLTF (www.gstatic.com), LDraw parts (raw.githubusercontent.com) and Rhino `.3dm` (cdn.jsdelivr.net).
  The browser downloads code; no model data leaves. Left unblocked on purpose — a content security
  policy would break those previews.
- **"Open in slicer"** hands the slicer a signed `https://manyfold.manamesh.org/…` link, good for an
  hour, so the slicer must run on one of the seven devices. The `https` comes from `HTTPS_ONLY` in
  `compose.yaml`: without it Manyfold builds `http://` links, which time out, because the mesh opens
  only :443. Bambu Studio is only offered on `.3mf` files, because it does not seem to open anything
  else by link (Manyfold's own comment, read in 0.153.0's source); Orca is also offered on `.stl` and
  `.step`, among others. The link is proven by fetching it as a slicer would, with no cookie; no slicer
  has yet been seen opening one (2026-10-30).
- **A model deleted soon after its upload leaves a `.nfs…` file** in its folder on the NAS, because a
  background worker still has the file open (measured twice, 2026-10-30). The pod's next stop removes
  it, the nightly backup's at the latest. The empty folder stays and is harmless.
- Federation and usage reporting stay at their off defaults.
