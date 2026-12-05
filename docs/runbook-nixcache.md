# Runbook — estate nix build + binary cache (ADR-0060)

msa2 pre-builds fleet machines' flake closures **on summon** (`nixcache-build` via
`nixcache-summon`, hosts/msa2/nixcache.nix — no timer since 2026-08-18, ADR-0060
§Revision) and serves its whole `/nix/store` as a **signed binary cache** (harmonia,
`http://nixcache.manamesh.org:5000`, mesh-only via `srv_acc_nixcache` → `host_msa2:5000`).
A consumer whose repo tip msa2 has already built substitutes everything — nixsurfer's
~3 h Surface-kernel week becomes a ~minutes download.

**Two kinds of consumer** since ADR-0102 (decision 2, [[harmonia-store]]):

- **The estate's x86 boxes and its gates take what msa2's store holds, on cache.nixos.org's key
  alone.** They ask harmonia before cache.nixos.org and trust no key for it but cache.nixos.org's,
  so they take the packages, sources and images msa2 already holds — at the wire's speed instead
  of the internet's — and still build their own system. One module carries it, estate-lib's
  `nix-cache.nix`, which refuses a build that would trust another key («The estate's boxes», below).
- **The laptops and probepi also trust msa2's own key** and take systems msa2 built for them: the
  kernel a Surface would compile for three hours, the whole system a Pi 3 cannot evaluate. That is
  the lane the rest of this runbook grew up around («Onboard a consumer»).

**The two invariants** (ADR-0060): the cache is **never a dependency** (unreachable ⇒ the
machine builds locally exactly as before) and **never a gate** (nothing waits for the
builder). Every recipe below must preserve both. What "unreachable" costs is measured: a Nix run
tries a cache that does not answer five times, 5 s each — 29.8 s on wallbee on 2026-11-14,
against a port nothing serves — then passes it over for that run and fetches from cache.nixos.org.

**The one hard rule**: `srv_acc_nixcache` is **fleet-owned machines only** — flake eval
copies private repo *source trees* into the store, and harmonia serves the whole store.
This grant is read access to the estate's private repos. Never friend devices.

Signing key (public half — safe, commit it anywhere):

```
nixcache.manamesh.org-1:vLemMlmb/7Bq7oP6Tzwih/gS1xc2yPQwPWNheh8Qfp4=
```

## The estate's boxes (ADR-0102, decision 2)

Which boxes: `nas` and `kopia` (this repo, `modules/nixcache-consumer.nix`) and `nixci`, `forgebee`
and `wallbee` (each its own repo), since 2026-11-14. Each imports estate-lib's `nix-cache.nix` and
hands it the cache's address — msa2's host on the mesh, `http://100.94.12.253:5000`, by value: nas
and kopia resolve no mesh name, and one spelling serves every box — a job container on nixci rode
public resolvers too until 2026-12-04 ([[nixci-gate-jobs-own-resolver]]). The mesh lets a box in as a member of `srv_acc_nixcache` (`netbird/groups.tf`).

Which gates, the same day — every lane a gate of the estate runs on:

- **nixci's two lanes** (`forge-gate`, every repo on the forge; `forgebee-gate`, forgebee's): the
  gate image is built with the address nixci's host holds, so a job's `nix.conf` asks the cache as
  the box does. A job container leaves nixci as its host, so nixci's membership covers both lanes.
  Both mount one `/nix` volume (nixci's README, «The estate's cache»).
- **msa2's `nixci-gate` lane**, the gate of nixci's own repo: its jobs run on a docker network of
  their own and ask `http://nixcache:5000`, an alias the runner pod's sidecar holds there; the
  pod's forwarder carries it to harmonia over the mesh and admits that network alone. The cache's
  door does not stand on the CI street, where every job of msa2's GitLab runs
  (`app/gitlab-runner/README.md`, «nixci-gate»; ADR-0102's amendment of 2026-11-14). It keeps no
  `/nix` volume, by Daniel's call on that number: its first job filled an empty store from the
  cache in 25 s (2026-11-14).

A gate's verdict never rests on a build of msa2's: a job trusts cache.nixos.org's key alone, the
only key the gate image is written with. **`nix flake check` is the exception nix makes:** since
2.32 it builds only the checks it finds missing, and a check whose output a cache offers is not
missing to it — nix takes the cache's word without checking a signature and counts the check
passed without running it. So every gate runs its flake check on its own repo's
`nixVersions.latest` with `--print-out-paths`, which makes nix 2.35 build every check — manamesh's
`flake-check` (`ci/forge-gate.yml`) and the five other gates' `.gitlab-ci.yml`, since 2026-11-22
(ADR-0070's and ADR-0102's amendments of that day); the gate image's own nix, 2.34, has no such
flag. A job's log shows it: `ignoring substitute for '…' … not signed` for a result msa2 built,
then `building '…drv'`, and one bare path per check after `all checks passed!` — `running N flake
checks` counts only what nix found missing. Only manamesh's gate keeps each check's result and
refuses one its store lacks, so it alone would turn red on a nix that stopped building every check
([[gates-build-every-check]]).

**A gate's flake check gives a connection 60 s** — `--option connect-timeout 60` on each call of that
nix, since 2026-12-05 (ADR-0102's amendment of that day): from nix 2.36, `nixVersions.latest` on
nixos-26.11, a download that times out is never tried again and its cache is switched off for a minute
at the first («Traps», below). The gate image's own nix and the boxes keep the module's 5 s: they run
2.34 or 2.35, which try a timeout again. An absent msa2 then costs a check on 2.36 one 60 s wait a
minute, and a check still on 2.35 five of them before nix passes the cache over.

- **What the module sets** (estate-lib's `nix-cache-settings.nix` says why): the cache as one more
  substituter, `connect-timeout = 5`, `fallback = true`, `narinfo-cache-negative-ttl = 60`. No key.
  harmonia's priority, 30, puts it ahead of cache.nixos.org's 40.
- **What it refuses, at the build:** a second trusted key, `require-sigs = false`, an address that
  carries `trusted=`. A box that should take msa2's own builds does not import the module.
- **What a box takes and what it does not.** A package that came from cache.nixos.org carries
  cache.nixos.org's signature in msa2's store, and a source tree or an image is named by its own
  content: both are taken. What msa2 built itself carries only msa2's signature, and the box's Nix
  says so and passes it over: `warning: ignoring substitute for '…' from
  'http://100.94.12.253:5000', as it's not signed by any of the keys in 'trusted-public-keys'`.
- **What msa2's store holds** is what msa2 built or fetched for itself and for its build targets
  — nothing fetches on a box's demand. Since 2026-11-14 the press's part 1 builds every box's
  system there, each time a hand starts it, and keeps a run's six systems for seven days
  ([`hosts/msa2/press/README.md`](../hosts/msa2/press/README.md)): what a box's system is made
  of is then in the cache. Since 2026-11-15 each run also reads what every other box would
  fetch to build its own system — its build tools, a vendored source — fetches what this store
  lacked of it and keeps the list for as long as the run is kept («Each box's own view» in that
  README). Between runs a box finds what the last run left and fetches the rest from
  cache.nixos.org.
- **A dry run does not say what a box takes.** `nix build --dry-run` plans without checking a
  signature: with this cache named, it lists as "will be fetched" what msa2 built — which the
  box then refuses, and builds (measured 2026-11-15, nix 2.34.9: 307 builds for wallbee by the
  dry run, 408 in truth). What a box takes is read from a real fetch, the `copying path … from`
  lines below, or asked the way the press asks it: the plan of cache.nixos.org alone, and this
  store asked about each path.
- **Reading it on a box:**

  ```sh
  nix config show substituters                             # as root: both caches
  grep -E '^(extra-substituters|trusted-public-keys)' /etc/nix/nix.conf
  curl -s http://100.94.12.253:5000/nix-cache-info         # does the cache answer this box
  journalctl -u manamesh-deploy-apply | grep -c "from 'http://100.94.12.253:5000'"  # nas, kopia
  journalctl -u wallbee-self-update | grep -c "from 'http://100.94.12.253:5000'"    # wallbee; nixci's and forgebee's units are named the same way
  ```

  A landing that only changes the box's own units fetches nothing — its lines are all
  `building '…drv'`. To see the cache used, realise a path msa2 holds and the box does not
  (`nix-store --realise /nix/store/<hash>-<name>`, as root; unrooted, the weekly collection takes
  it again): every line reads `copying path '…' from 'http://100.94.12.253:5000'`.
- **The wire's speed, measured 2026-11-14** on one 206.8 MB file sent at full length: kopia
  107 MB/s, nas 51 MB/s (the first to read it), wallbee 11 MB/s and forgebee 9.6 MB/s over Wi-Fi.
  What a box waits for is the bytes, and harmonia sends them as zstd since that evening («What
  the cache sends», below).
- **Adding a box:** its peer into `srv_acc_nixcache` first, read back from the box with the
  `curl` above; then the import and the address in its own repo. The gate lanes are their boxes'
  READMEs (nixci's «The estate's cache»).

## What the cache sends (zstd, since 2026-11-14)

harmonia compresses on the fly (`enable_compression` in `hosts/msa2/nixcache.nix`; Daniel's call,
ADR-0102's amendment of 2026-11-14): a client that sends `Accept-Encoding: zstd` gets the file as
zstd, and every Nix on the estate sends it. One server stands behind every consumer, so it is on
for all of them — the boxes, the gate lanes, the laptops and probepi.

- **Nothing a consumer checks changes.** The compression is the transfer's, not the file's: a
  narinfo still says `Compression: none` and names the same hash, size and signatures, and Nix
  checks them on what it has unpacked. A client that does not ask — a plain `curl` — gets the
  full length, and so does a request for a byte range.
- **The settings are harmonia's own defaults** (3.1.0, read in its source): level 1 with
  long-distance matching and a 32 MiB window. A worker compresses up to 16 large files that way
  at once, about 35 MiB each — 2.2 GiB across the 4 workers at the most — and a file beyond that
  without the long window, lighter in memory and a little larger on the wire.
- **⚠ A broken download is not resumed.** Nix 2.34 picks a download up at its offset only when
  it came uncompressed (`filetransfer.cc`: a retry wants a server that takes ranges and a
  response with no content encoding). Fired on 2026-11-14 with a proxy cutting the connection
  midway: on a rig before the switch went on — this harmonia and this Nix on loopback — and on
  the live cache from forgebee and from NixMain, before the switch and after it:
  - **uncompressed**, as it was until that day: `retrying from offset … (attempt 1/5)`, and the
    path arrived — on the rig and from both seats;
  - **compressed**: `error: unable to download … (curl error: Transferred a partial file)`, and
    no second try. **A box with cache.nixos.org behind this cache** — the five boxes and every
    gate — copies the path from cache.nixos.org and its run completes. forgebee did; its Nix,
    which runs `fallback = true` like every box, first said `disabling binary cache … for 60
    seconds`, so what that run asks for in that minute comes from cache.nixos.org too. For a
    source or an image cache.nixos.org does not hold, `fallback = true` is what is left, the
    fetch from its origin as before the cache: read, not fired.
  - **A client with no second source** for what msa2 built fails that run — `path … is
    required, but there is no substituter that can build it` — and takes the file from zero when
    it asks again, as NixMain did for a file msa2 built. That is probepi, for the part of its
    system msa2 builds (295 of its 774 paths, 100 MiB, the largest file 50 MB, read in msa2's
    store that day): its self-update fails once, `hosts_probepi` turns red by that failed unit,
    and the next quarter-hour's run fetches the file again — read in probepi's repo, not fired
    on the box. And it is a laptop, for the system msa2 built for it.
  - **How often a download breaks:** nixci's journal, the one long history of this cache over
    Wi-Fi, held 3,432 paths copied from it between 2026-08-16 and 2026-11-14 and one broken
    download, resumed (2026-10-12); nas's, kopia's, wallbee's and forgebee's held none. On a
    box: `journalctl --grep 'unable to download|retrying from offset'`.
- **Nothing pages when the cache stops compressing**: it is slower then, not broken, and
  `services_nixcache` still says whether it serves. Read it from any member's seat — the number
  is the bytes that crossed the wire, to hold against the narinfo's `NarSize`:

  ```sh
  curl -s http://100.94.12.253:5000/<the hash of a store path, 32 characters>.narinfo | grep -E '^(URL|NarSize)'
  curl -s -o /dev/null -H 'Accept-Encoding: zstd' -w '%{size_download}\n' 'http://100.94.12.253:5000/<that URL>'
  ```
- **Measured 2026-11-14**, the same fetch from every seat in the twenty minutes before the
  switch and the six after it: Nix taking the nixpkgs source msa2 holds, 206.8 MB, into a
  throwaway store, with what came in on the seat's interface meanwhile. On the wire the file is
  49.2 MB, 24% of its length.

  | seat | before | after |
  |---|---|---|
  | kopia, wired | 6.3 s, 221 MB | 6.0 s, 53 MB |
  | nas, wired | 3.8 s, 221 MB | 2.8 s, 53 MB |
  | forgebee, Wi-Fi | 21.9 s, 221 MB | 7.6 s, 53 MB |
  | wallbee, Wi-Fi | 22.0 s, 222 MB | 7.9 s, 53 MB |
  | nixci, Wi-Fi | 22.3 s, 221 MB | 7.7 s, 53 MB |
  | a job-shaped container on nixci, the gate image | 24.1 s, 210 MB | 10.6 s, 50 MB |
  | a job-shaped container on msa2's `nixci-gate` network, through the forwarder | 4.3 s, 207 MB | 4.2 s, 50 MB |
  | NixMain, relayed | 56.6 s, 221 MB | 18.6 s, 53 MB |
  | probepi, relayed — the NixOS manual, 29.1 MB | 9.4 s, 31 MB | 1.4 s, 3.1 MB |

  A large package, llvm's library — 566.5 MB, 150.9 MB on the wire — with its closure, ten
  paths: kopia 5.8 s and 659 MB before, 1.7 s and 178 MB after; forgebee 62.5 s and 659 MB
  before, 15.7 s and 178 MB after. Where the wire is not the wait the time hardly moves: kopia
  takes the source's bytes in 1.0 s by `curl`, and the rest of its 6.0 s is unpacking a tree of
  small files. Serving all of the above cost harmonia 28 s of CPU, and 132 MB at its peak.

## The build trigger (since 2026-08-18 — ADR-0060 §Revision: summoned, never polled)

Four ways a build starts, and no others:

- **The update press** (once it exists — [[update-one-press]]) summons directly:
  `systemctl start nixcache-summon` and reads the exit code as its verdict.
- **The poke**: publish anything to the mesh-only topic —
  `curl -d go https://ntfy.manamesh.org/manamesh-builders` — from any peer that can reach
  ntfy (either admin station, the phone). msa2's `nixcache-poke` subscription starts a summon per
  message. This is the path for hand-landed commits — and since 2026-08-18
  ([[pi-deploy-poke]]) the Pi repos on the forge publish it on every landing, through their
  push-to-main webhooks (forgebee `modules/forge-users.nix`). harmonia's Pi-class root — wallpi's
  kernel `configfile` — tracked its repo's tip that way until wallpi retired
  ([[pi-consolidation]] #3), and `manamesh/forgepi` (msa2's GitLab) did the same until forgepi
  retired ([[forgepi-retired]]). Since 2026-11-13 the `probepi` target rides it: architecture/probepi's
  push-to-main hook (forge project 6) summons the build of each new tip, and the manifest below
  tells probepi when it is served. (wallpi's landing also poked the box's own self-update,
  through its `wallpi-deploy` topic.)
- **A hand on msa2**: `systemctl start nixcache-summon` (queues behind any in-flight
  build, runs fresh, prints per-target verdicts, exits nonzero on failure).
- **One clock** (`nixcache-renovate-summon`, Fri **08:37 UTC**), aimed 20 min after
  nixsurfer's Renovate automerge when that merge came at about 08:17 UTC — the last
  unattended rev producer, whose GitHub-hosted repo cannot poke mesh ntfy. It no longer
  hits: Renovate's window has been the whole of Friday since 2026-09-26, and since it
  merges again (2026-10-05) the merge comes after the clock, so the week's first login on
  nixsurfer summons the build itself and waits for it (nixsurfer's ADR-0015, its revisions
  of those dates). Re-aiming it is not queued ([[nixsurfer-build-gates-merge]]). Not
  `Persistent`: a missed Friday falls back like any other unsummoned commit. Dies with
  the nixsurfer lane.

There is no discovery poll, no backoff and no catch-up: a commit nobody summons for is
built at the next press, and until then the consumer does what it always could — build
locally (never worse than pre-ADR-0060). nixsurfer does not build first: its login screen
asks whether an update is pre-built, summons the builder itself, and names what is not,
kernel first, before it asks to build it (nixsurfer's ADR-0025). The old :07/15-vs-:14/15
phase choreography is gone with the tick; consumers no longer race anything.

## The build lock (since 2026-11-16)

The builder and the press's part 1 (`manamesh-press-prepare`) build on msa2 under the same memory
caps, which are sized for one build. They take turns on one lock, so neither builds while the
other does (Daniel, 2026-11-16; ADR-0102's amendment of that day).

```sh
cat /run/lock/msa2-build.lock                                              # on msa2: who last took it — true only while it is held
flock --nonblock /run/lock/msa2-build.lock true && echo free || echo held  # whether it is held now
journalctl -u nixcache-build -n 5                                          # a builder that waits says whom it waits for
```

- **A summon during a run of the press waits.** `nixcache-build` starts, says `msa2's build lock is
  held by the press's part 1, run …, pid … — waiting up to 25200 s` and builds once the run has
  ended. `nixcache-summon` waits with it, as it waits for any build.
- **It waits seven hours, longer than a run of the press can live** — that run's unit ends it after
  six. A wait that does run out, or a lock that could not be asked, marks every target failed:
  `state/<name>.failed` reads `- <epoch> msa2's build lock was not free after 25200 s, held by … —
  nothing was read or built; summon again`. Nothing was built and nothing is wrong with the
  target: find what held the lock that long, then summon again, which clears the markers.
- **The lock is the kernel's** and goes with its holder's process however that ends, so a build
  that died holds nothing. The line in the file is the holder's own word and is true only while
  the lock is held; one left behind names nobody.
- **The press's side** — a run waits two hours for the builder, then ends `not prepared` by name:
  `hosts/msa2/press/README.md`, «msa2's build lock». The path and the builder's wait are
  `buildLock` and `buildLockWaitS` in `hosts/msa2/nixcache.nix`; the lock's shell half and the
  harness that fires each of its endings at the build are `hosts/msa2/build-lock/`.
- **It keeps these two apart and nothing else.** msa2's own landings build in the deploy loop's
  unit and take no lock.

## The Pi manifest (msa2:8732, since 2026-11-13)

A target with `manifest = true` — `probepi` alone — is also published: at the end of every run
`nixcache-manifest-write` turns its state files into `/var/lib/nixcache/manifest/latest.json`,
and `nixcache-manifest` serves that directory read-only on wt0:8732 (ADR-0078's amendment of
2026-11-13). The document is buildpi's own `pibuilder/v1` shape, so probepi's self-update reads
it unchanged: `.targets.probepi.built_rev` (the last rev built), `.toplevel` (its system) and
`.served` (true once that system is in msa2's store, which harmonia serves whole). probepi
takes it only when `built_rev` is its repo's tip and `served` is true, and otherwise waits for
its next quarter-hour tick, its unit clean (`DEFER` in its journal). Since 2026-11-28 its
self-update is estate-lib's, ready-built ([[probepi-in-the-press]]): a landing that carries the
press's stage marker is staged — the system set for the next boot as its trial, nothing
activated — and the press's part 3 boots it; any other is switched to and booted once by the
box itself. A press's merge of its repo summons the build through the repo's hook like any
merge, and finds the system part 2 already built for that commit.

- **Who reads it:** probepi, and Gatus's identity, through `srv_acc_pibuilder_tcp` (`netbird/`).
  Nobody else reaches the port: the firewall opens it on wt0 alone. Gatus's `nixcache-manifest`
  row turns red when the door is down or no longer names probepi's system as served — beside
  `nixcache` (serving) and `nixcache-build` (building).
- **A failed build** keeps the last good rev and system in the document, names the failure in
  `last_error` (`all_ok` false), and leaves `state/probepi.failed`, which
  `services_nixcache-build` pushes red by name; probepi stays on the system it runs. **A failed
  write** of the document leaves the one before it and `state/manifest.failed`, red the same way.
- **Nothing watches the tip between runs** — the builder is summoned, never polled (above). So
  `building` and `stale` are always false, the fields buildpi's lane filled from its own polls
  (`progress`, `vendor_locked`, `probe_error`) are null, and a probepi commit that no summon
  reached waits for the next one: a press, a merge to another repo on the same topic, a poke by
  hand or Friday's clock. The document's `wanted_rev` is the tip the last run saw.
- **Read it:** `curl -s http://100.94.12.253:8732/latest.json | jq .` from a member peer —
  msa2's host address, pinned by IP like every estate host's (probepi `modules/self-update.nix`)
  — or `jq . /var/lib/nixcache/manifest/latest.json` on msa2.

## Status / triage

```sh
curl -s http://nixcache.manamesh.org:5000/nix-cache-info   # from a member peer, e.g. nixmain — NEVER from msa2 itself (hairpin)
ssh root@msa2.manamesh.org journalctl -u nixcache-build -n 50   # builder verdicts per target
ssh root@msa2.manamesh.org 'ls -l /var/lib/nixcache/roots/ /var/lib/nixcache/state/'
```

- **harmonia `inactive` is not harmonia down.** Its socket holds the port and starts the server on
  a connection, so after a landing that changes it the unit is stopped and stays `inactive
  (dead)` until somebody asks — 55 s on 2026-11-14, ended by the first request, which waited
  0.17 s for the start. Whether it serves is the `curl` above, or `services_nixcache`; whether
  it could not start is `systemctl list-units --state=failed`.
- `state/<name>.rev` = last successfully built rev; `roots/<name>` = its GC root.
- `state/<name>.failed` = **the verdict**: `<rev> <first-failure-epoch> <reason>`, kept from
  the FIRST failure so its age is the outage's age. Cleared by a successful build, or by the
  target turning out to be up to date again (a reverted bad rev). Sticky: with no timer,
  nothing retries it — fix the cause, then re-summon.
- `state/last-tick` = epoch of the last **completed** run, written only at the very end.
  Informational since 2026-08-18: nothing alarms on its age (an on-demand builder has no
  cadence to be late against) — it answers "when did it last complete" in triage.
  (`state/<name>.attempt` retired with the backoff the same day.)
- Persistent build failure is **not** an incident today (consumers just build locally) — fix
  at leisure. That changes when a consumer needs a path only msa2 makes (ADR-0074).
- **A builder that is SLOW rather than failed is a memory stall, and the log will not say so.**
  Local-lane builds run `--cores 16` — one compiler per physical core, because peak memory is
  cores × per-translation-unit and msa2 has no swap (`localBuildCores` in
  `hosts/msa2/nixcache.nix`; [[nixcache-build-memory-throttle]] has the measurements). The
  signature, if a heavy package still pins it:

  ```sh
  ssh root@msa2 'cd /sys/fs/cgroup/system.slice/nixcache-build.service && \
    echo "current=$(cat memory.current) high=$(cat memory.high)"; grep full memory.pressure; \
    grep -E "^(anon|file) " memory.stat'
  ```

  `current` parked at `high` with `full avg10` in double digits *is* the stall; `anon` huge
  against a tiny `file` means reclaim has nothing left to free and the unit will crawl
  indefinitely without ever erroring. ⚠ **Raising the cap is not the fix** — tried twice on
  2026-09-20 (32G→44G→60G) and each ceiling was simply re-pinned. Lower `localBuildCores`
  instead. CPU is never the constrained resource; `cpu.pressure` reads 0.00 through the whole
  stall, and capping CPU would make it worse by keeping the same compilers resident longer.
- **A target that outgrows emulation had a pre-decided answer** (2026-08-18,
  `docs/tasks/done/investigate-native-aarch64-builder.md`): a test suite dying under
  qemu-user (the zram-generator class) or a build msa2's caps can't politely absorb meant
  buying a **Pi 5 16 GB + NVMe** as a native builder — never forgepi as the builder, never
  rented capacity (ADR-0060 invariants 3+4). That bought buildpi, which retired with
  [[pi-consolidation]] #8 on 2026-11-13. For `probepi`, the one aarch64 target left, nothing is decided:
  Daniel's lean of 2026-11-13 — *"Should nixos be too much of a hassle on the pi (harmonia,
  builds failing etc.). The simplest possible setup may really just be raspios"* — and the way
  measured that day, where msa2 only evaluates and the Pi builds its own glue natively from the
  `.drv` closure harmonia serves (taken on cache.nixos.org's key alone: derivations are
  content-addressed), are the inputs, ADR-0078's amendment of that date the record.
- Gatus watches both halves since 2026-08-17: `services_nixcache` = **serving**
  (`/nix-cache-info` pull probe), `services_nixcache-build` = **building** (msa2's
  `nixcache-reporter` pushes every 30 min, round the clock; red = the last summoned run
  left a target failed, named in the error, until a later summon clears it).
- Summon (any attended context): `ssh root@msa2.manamesh.org systemctl start nixcache-summon`
  — waits out any in-flight build, runs fresh, prints per-target verdicts, exits nonzero on
  failure. (Plain `systemctl start nixcache-build` is a silent no-op if a build is active —
  use the summon.)

## Onboard a consumer (point another NixOS machine at the cache)

Two sides, landed as **two serial PRs** (mesh first — the record/policy must exist before
the machine references the name, or NXDOMAIN negative-caching bites):

**1. manamesh PR — mesh membership.** In `netbird/groups.tf`, append the machine's peer
to `srv_acc_nixcache.peers` (inside the `sort([...])`, keep the per-peer comment; mind
the #595 header rules). Nothing else: the policy, DNS record, and zone distribution ride
the group. Wait for the applier's tofu reconcile — forgebee's, every 30 minutes, or kicked there
with `sudo systemctl start manamesh-reconcile` — then verify **from that machine**:

```sh
curl -s http://nixcache.manamesh.org:5000/nix-cache-info   # expect StoreDir: /nix/store
```

**2. machine-repo PR — the nix.settings block** (its own repo for standalone machines —
nixsurfer/megbook/nixci — with a small ADR there per their conventions; for manamesh
hosts a shared module can carry it):

```nix
nix.settings = {
  extra-substituters        = [ "http://nixcache.manamesh.org:5000" ];
  extra-trusted-public-keys = [ "nixcache.manamesh.org-1:vLemMlmb/7Bq7oP6Tzwih/gS1xc2yPQwPWNheh8Qfp4=" ];
  connect-timeout = 5;              # unreachable cache = fast fall-through, not a hang
  fallback = true;                  # mid-download failure falls back to building
  narinfo-cache-negative-ttl = 60;  # a just-published path isn't masked for an hour
};
```

Variants:
- **Roaming laptops** (mesh DNS via the netbird agent): use the DNS name as above —
  off-mesh it NXDOMAINs instantly, the fastest "cache absent" signal.
- **nixci**: onboarded 2026-07-31 as the 2nd proving lane (unattended machinery), by the cache's
  name and with msa2's key; since 2026-11-14 a consumer of the other kind — «The estate's boxes»,
  above, by address and with no key of msa2's (Daniel: *"1. agree."*). It left the builder's
  targets on 2026-11-15: what its own build fetches is in msa2's store through the press's part
  1, which builds every box's system on a schedule (`hosts/msa2/press/README.md`).
- **manamesh hosts nas/kopia**: consumers of the other kind since 2026-11-14 — «The estate's
  boxes», above, with no key of msa2's. Their hardened agents have **no host mesh DNS**, hence the
  address. (msa2 itself is never a consumer — self-substitution is a pointless loop, and
  `modules/nixcache-consumer.nix` refuses it.)
- **nixmain**: already in the group (admin verification path); the zaneyos config owns
  its client seat — same block there if/when wanted. As a build TARGET it stays out by
  decision (2026-07-31): `zcli rebuild` builds local working-tree states, not a pushed
  branch tip, so pre-building main would miss on every local tweak — and the box has
  neither the weak-hardware nor the uncached-artifact problem the cache exists to solve.

## Tracking cache-vs-local (per update, both lanes)

harmonia logs no per-request lines at its default level — the evidence lives on the
CONSUMERS, and it's definitive either way:

- **nixci (unattended lane):** each self-update's journal shows every substitution as
  `copying path '…' from 'http://100.94.12.253:5000'` (`from 'http://nixcache.manamesh.org:5000'`
  until 2026-11-14) and every local compile as `building '/nix/store/….drv'`:
  `ssh daniel@100.94.167.39 sudo journalctl -u nixci-self-update --since -2d | grep -cE "from 'http://(100\.94\.12\.253|nixcache)"` —
  nonzero = the cache served that update. Zero copies AND zero `building` lines = a
  no-op tick (rev unchanged). The box builds its own units and system since it trusts
  cache.nixos.org's key alone, so `building` lines are every landing's, and the copies are packages.
- **nixsurfer (consent lane):** the fleet-logs ledger archives the same lines
  permanently — each `updated_*`/`reboot-pending` entry contains the nom-rendered build
  log; grep it for `nixcache.manamesh.org` (first proof: the 2026-07-31 11:37
  `reboot-pending` entry, kernel `copying path …linux-6.19.8 from http://nixcache…`).
- **Cross-check (either lane):** the machine's realized toplevel equals msa2's
  `roots/<name>` store path for the same rev — same drv either way; the copying-vs-
  building journal lines are what distinguish substituted from locally built.

**Verify** (the machine's next build): `nix store info --store http://nixcache.manamesh.org:5000`
succeeds, and a rebuild's log shows `copying path … from 'http://nixcache.manamesh.org:5000'`.
Also run the **deny test** once per onboarding round (onboarding §9): the same curl from a
peer *not* in the group must time out.

## Onboard a build target (msa2 pre-builds machine X's closure)

Only worthwhile for machines whose closures contain **uncached compiles** (custom kernels,
in-repo packages) or that are too weak/power-gated to build comfortably (nas, kopia,
nixci). A machine can be a consumer without being a target.

1. **Mint a per-repo read-only credential.** GitHub-hosted repo (deploy keys are
   strictly one-repo): `ssh-keygen -t ed25519 -N "" -C msa2-nixcache-ro-<name> -f
   <scratchpad>/deploy_<name>` — plaintext only in a scratchpad, never the repo
   working tree ([the sops runbook](runbook-sops.md) says why). Register the `.pub` on
   the GitHub repo (Settings → Deploy keys, read-only), e.g.
   `gh api repos/TraceKotae/<repo>/keys -f title="msa2 nixcache builder (read-only, ADR-0060)" -f key="$(cat …pub)" -F read_only=true`.
   Repo on **msa2's own GitLab** (nixci) or on **the forge**
   (`forge.manamesh.org`): mint a project **deploy token** instead
   (`read_repository`, no expiry — the app/gitlab/README.md DB-side class); the credential
   is a username+token pair. `glab` reaches both instances, but only the forge is its
   default host, so name the other explicitly — and the array field needs a JSON body:
   ```sh
   printf '%s' '{"name":"msa2-nixcache-pull","scopes":["read_repository"]}' \
     | glab api [--hostname gitlab.manamesh.org] --method POST \
       -H "Content-Type: application/json" "projects/<ns>%2F<repo>/deploy_tokens" --input -
   ```
   ⚠ **Prove the token before it goes into sops, with the helper list CLEARED.**
   `git -c credential.helper=<X>` *appends*, so your own keyring credentials answer first and
   a broken (or over-privileged) token reads as fine — measured 2026-08-17, where a
   `read_repository` token appeared to accept a push. The honest probe is
   `git -c credential.helper= -c credential.helper='<X>' ls-remote <url>` (expect the tip)
   plus the same with `push --dry-run` (expect a 403), and once more with
   `-c credential.helper=` alone (expect an auth failure — that control is what proves the
   first two used the token and not the keyring).
2. **Add the credential to sops**: GitHub key → `nix develop --command sops
   secrets/hosts/msa2-nixcache.yaml`, new key `nixcache_key_<name>` (the file already
   carries the signing key + `nixcache_key_nixsurfer`). GitLab pair →
   `nixcache_token_<name>_user`/`_token` (probepi's live in
   `secrets/hosts/msa2-nixcache-probepi.yaml` — its own file so creation was a pure
   encrypt; the note in .sops.yaml). manamesh-repo targets (nas/kopia) skip 1–2:
   reuse msa2's existing forge deploy-token pair (`secrets/hosts/msa2-forge.yaml`) and
   the `deploy` branch (the `github_deploy_key` lane died at forge-cut-github).
3. **Register the target** in `hosts/msa2/nixcache.nix`: one `targets.<name>` entry —
   GitHub: repo **ssh over :443** (`ssh://git@ssh.github.com:443/…` — port-22 git is
   router-blocked, ADR-0004) + `keyFile`; either GitLab: plain https over the mesh +
   `tokenUserFile`/`tokenFile` (branch; `attr` if not
   `nixosConfigurations.<name>.…toplevel`) — plus the matching `sops.secrets.…` line next
   to the existing ones. A **vendor-kernel aarch64** target — a Pi 5 — has no lane here since
   buildpi retired ([[pi-consolidation]] #8): msa2 would build the vendor kernel and the whole
   16K-page Rust chain under qemu, which is the one thing ADR-0074 says not to do, and the
   vendor cache that kept emulation cheap for the Pi 5s left with the last of them. A
   **mainline** aarch64 target (`probepi`) takes no vendor cache — everything with a test suite
   comes from cache.nixos.org — and `manifest = true` when the box reads what msa2 built for it
   (below, «The Pi manifest»).
4. **Verify after deploy**: summon (`systemctl start nixcache-summon`, or the
   manamesh-builders poke) → journal shows `built + rooted`, `roots/<name>` exists, and
   from a member peer:
   `nix path-info --store http://nixcache.manamesh.org:5000 $(ssh root@msa2.manamesh.org readlink -f /var/lib/nixcache/roots/<name>)`.

## Key rotation (signing)

New name `nixcache.manamesh.org-2`: generate (`nix key generate-secret --key-name …`,
scratchpad), replace `nixcache_signing_key` in sops, ship **both** public keys in every
consumer's `extra-trusted-public-keys`, then retire `-1` from consumers at leisure.
Old-key-signed paths already downloaded stay valid; harmonia signs on the fly, so serving
switches to `-2` at the msa2 deploy.

## Traps (learned / by construction)

- **A github degradation reads as a dead key.** 2026-08-13: gh's Git-Operations
  incident (14:32–14:46 UTC, their status history) returned `Permission denied
  (publickey)` for the nixsurfer target — the key was untouched and active, the unit
  failed, `hosts_msa2` went red, and a direct key test *during* the window "confirmed"
  the false diagnosis. Check githubstatus.com before declaring a credential dead; the
  unit self-heals on the next tick once upstream recovers. The dependency's disposition
  (skip-on-unreachable vs move) is [[github-dependency-resolution]].

- **ssh.github.com:443 only** — a `git@github.com:` URL hangs forever from the estate LAN.
  (GitHub targets; a target on msa2's own GitLab rides plain https :443 over the mesh.)
- **Create mesh objects before consumer references** — NXDOMAIN negative-caching
  (vaultwarden lesson) makes a premature name lookup sticky.
- **Same rev is the whole cache-hit contract** — the builder checks out the exact branch
  tip into a *clean* tree so `self.rev`/drv hashes match the consumer's own clone. A
  consumer on a different rev (builder lag, login race) simply misses and builds locally.
- **priority 30 < 40** — harmonia must stay below cache.nixos.org's 40 or consumers
  prefer WAN; set explicitly in the module (upstream default is 50).
- **Don't probe from msa2** — the estate's no-hairpin rule; verify from nixmain.
- **A nix inside a build cannot say its connect timeout.** It finds no network there, warns
  ("you don't have Internet access"), and answers `connect-timeout = 1` and `download-attempts = 0`
  whatever its `nix.conf` holds (measured 2026-11-14). A check that runs in a build reads that
  line in the file (estate-lib's `gate-image-test.nix`).
- **A download that is still waiting for a connection can time out — and on nix 2.36 that
  drops the whole cache for a minute.** libcurl starts a download's connect clock when the
  download is set up, before it has a connection (curl 8.23.0, `multistate_setup`): one that
  finds all of nix's connections busy — `http-connections`, 25, with at most 125 downloads handed
  to curl at once — waits in curl's queue with that clock running, and the name lookup counts too.
  When the estate's `connect-timeout = 5` runs out there, nix logs `Operation timed out after 5000
  milliseconds with 0 bytes received`: no byte came, no connect was tried. nix 2.34.9 and 2.35.6
  (26.05's) try such a download again, up to five times, and switch the cache off for 60 s only
  when the last try fails and `fallback` is true; nix 2.36.0 (26.11's `nixVersions.latest`, and
  unstable's) never tries a timeout again (upstream `1a80bcab`) and switches the cache off for
  60 s at the first, whatever `fallback` says. While it is off, everything that nix asks of it fails
  at once with the stored error: a dry run lists the path as one to build, a flake check builds
  it from source. Fired on NixMain on 2026-12-05 against a stand-in cache that answers after 2 s,
  the estate's settings otherwise: 2.36.0 dropped it at its first timeout, 2.35.6 tried 122
  timed-out downloads again and kept it. On the gates: probepi's 26.11 draft lost both caches
  beside three other gates on 2026-12-04, while on 26.05's nixes the same kind of timeout was
  tried again and went through, at the press of 2026-11-29 too ([[parallel-gates-lose-network]];
  [[gates-lose-cache-on-timeout]]). **In a job's log:** `disabling binary
  cache '…' for 60 seconds` is the cache going off; the failures that touched the network are the
  unindented `error: unable to download` lines (on 2.34 and 2.35, `warning: … retrying in`), and
  every `… temporarily disabled because of this error we received before` repeats one of them
  without a request.
  **The gates' answer, since 2026-12-05:** each gate's flake check gives a connection 60 s, Daniel's
  call on the measurement (ADR-0102's amendment of that day). A download waits in curl's queue about
  four times as long as one download takes, so the wait grows with the line's load and no fixed
  timeout is safe: with nixci's line busy — about 12.5 MB/s of other downloads — and three dry runs
  of msa2's 26.11 system side by side, 2.36 lost both caches at 5 s in every run, a cache at 20 s in
  five runs of nine, and none at 60 s in fifteen, the longest wait 27.9 s. Past 60 s a gate still loses
  a cache, and its log says so as above. Reported upstream with a reproduction: NixOS/nix#16961.
- **The store is the cache** — harmonia can only serve what msa2 has built/substituted;
  GC (Mon 02:30, 30d) bounds the tail. If a consumer needs an old rev's paths after GC,
  that's a local build, by design.
