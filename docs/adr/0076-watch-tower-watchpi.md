# 76. The watch-tower moves to watchpi — a mainline-NixOS Pi 3

- Status: Accepted — decided by Daniel 2026-08-19, against measurements taken the same
  session rather than recalled.
- Date: 2026-08-19
- Deciders: Daniel
- Amends: [0022](0022-mesh-auto-reconcile.md) and
  [0033](0033-observability-gatus-ntfy.md) (the applier and the observer change
  residence: the roles are unchanged, the box running them becomes `watchpi`),
  [0019](0019-netbird-from-unstable-overlay.md) (scoped deviation: watchpi takes
  `netbird` from *stable* nixpkgs — see decision 4; the flake hosts keep the overlay),
  [0008](0008-gitops-deploy-pull-runner.md) (the "always-on Pi" is watchpi hereafter)
- Amended: 2026-11-11 ([[applier-on-forge]], Daniel) — **the applier left watchpi for forgebee**
  ([0022](0022-mesh-auto-reconcile.md)'s amendment of that date). Of decision 1's jobs the box keeps
  Gatus and the Pi self-watch; the Amendment at the end.
- Amended: 2026-11-12 ([[watchtower-on-beelink]], Daniel) — **Gatus becomes a docker pod on wallbee**,
  run beside watchpi's as a trial, and the watch-tower since that evening's cutover, on watchpi's
  identity and on NetBird's relays; the second Amendment at the end.
- Amended: 2026-11-12 ([[watchtower-identity-backup]], Daniel) — **the watch-tower's mesh identity
  goes into kopia** every night, taken while the pod runs; the third Amendment at the end.
- Anchors: [0074](0074-aarch64-builder-and-cache.md) (the builder this deliberately does
  NOT depend on, and the "measure eval before adding a 1 GB host" instruction this
  followed), [0070](0070-self-hosted-forge-for-architecture-repos.md) (repo home),
  [0026](0026-break-glass-fleet-shutdown-reaper.md) (the dies-last reaper slot),
  [0062](0062-wallpi-wall-display-host.md) (the standalone-NixOS-Pi mold this ports)

## Context

The estate's watch-tower — Gatus (every probe and every push row), the `netbird/` and
`dns/` tofu reconciles, the daily drift plan — runs on `githubpi`, a Raspberry Pi 5
(8 GB, measured) on Raspberry Pi OS: the estate's one deliberately imperative box
(`control/rpi5/`, "rpi5 NixOS is still rough", 2026-06). Two things changed since that
call: the Pi 5 is now wanted as the estate's native aarch64 builder
([[githubpi-aarch64-builder]] — hours of rustc must not share a box with the estate's
whole failure channel), and the replacement hardware is a Pi 3, which is
**mainline-NixOS territory**: aarch64, Hydra-cached, ordinary U-Boot boot chain, no
vendor kernel and therefore none of ADR-0074's alignment machinery.

The open question was never "is a builder needed" — ADR-0074 already scopes the builder
to vendor-kernel-perturbed derivations, which a mainline Pi 3 has zero of. It was the
question ADR-0074's consequences flag verbatim: *"It fixes builds, not eval. A weaker
future aarch64 host (a Pi 3) still evaluates its own config locally, and on 1 GB that
is the tighter constraint. Measure before adding one."*

### Measured 2026-08-19 (this session, at the estate's pinned nixpkgs b18a4b9)

- **Full toplevel eval of a watchpi-shaped config peaks at 604 MB** and completes
  inside an 850 MB, swap-denied cgroup (rc=0) — the Pi 3 worst case, simulated on
  nixmain. (Eval RAM being arch-independent is inferred, not measured on ARM;
  commissioning proves it on the box.)
- **The ADR-0019 unstable-netbird overlay is the one piece that does not fit well**:
  the second nixpkgs instantiation pushes the same eval to 883 MB — it survives the
  850 MB cap only through GC pressure (wall 4 s → 35 s).
- **The overlay is not needed here**: live githubpi runs netbird 0.72.2 (apt) against
  the hosted control plane today; stable 26.05 ships 0.71.4 — the same client class.
  Unstable's 0.77.0 is what the overlay would buy, and the watch-tower demonstrably
  does not need it.
- **nixpkgs carries a native `services.gatus` module at the pin (Gatus 5.36.0)** — the
  whole podman layer on the current box (digest-pinned container, hand-installed
  wrapper, the `--dns` resolv.conf pin race, the `gatus-reload.path` bind-mount
  workaround) exists only because "official Gatus is Docker-only" was true for a
  Debian box. On NixOS it is a package.
- Watch-tower runtime footprint, measured on githubpi: Gatus 40 MB RSS, netbird agent
  70 MB, a full `tofu plan` (netbird root, provider + sops included) peaks at 178 MB.
  All of it fits 1 GB beside an eval, with zram as the backstop.

## Decision

1. **A new host `watchpi` — Raspberry Pi 3 (1 GB), mainline NixOS on the estate's
   stable branch — takes the watch-tower**: Gatus, the `netbird/` + `dns/` tofu
   reconciles, the drift plan, the Pi self-watch, and the reaper's dies-last slot.
2. **Own repo on the forge — `architecture/watchpi`** (Daniel, 2026-08-19): the
   standalone-box mold (ADR-0062's wallpi shape — self-update timer + on-box gate),
   minus everything vendor: no nixos-raspberrypi input, no vendor cachix, no alignment
   probe. forgepi/nixci live on msa2's GitLab only because of bootstrap cycles with the
   forge; watchpi has none, so it follows the architecture-repos-on-the-forge rule
   (ADR-0070).
3. **No builder anywhere in the path.** Hydra serves a mainline aarch64 closure;
   on-box building is the same glue class the other Pis already do. Bootstrap is the
   stock Hydra SD image + an on-box rebuild to the real config. This move *precedes*
   the builder and must not wait for it (it is what frees the builder's hardware).
4. **`netbird` comes from stable nixpkgs on watchpi** — the measured 883-vs-604 MB
   eval cost of the overlay buys a version the watch-tower doesn't need (see
   measurements). ADR-0019 stands for the flake hosts. If stable's client ever falls
   behind the control plane's floor, the overlay is the known, measured, marginal
   fallback — revisit then, not before.
5. **Gatus goes native** (the nixpkgs package as a plain systemd unit). Its config
   **stays in this repo** — `control/watchpi/gatus/config.yaml`, read from the deploy
   checkout the box already pulls for tofu — because the endpoint list churns with
   estate MRs (services onboard, leashes retune) and must not cost a second repo's MR
   each time; the box's repo owns the OS, the estate's repo keeps describing the
   estate. Secrets stay the `sops exec-env` runtime pattern against the same checkout
   (the watchpi age key joins `.sops.yaml` where rpi5's is today). Retired with the
   podman layer: the hand-installed wrapper, the DNS pin race, the digest bump chore —
   and the `gatus-reload.path` hack, since fsnotify reload works on bare metal (no
   bind-mount to cross; proven at commissioning, not assumed).
6. **Mesh identity**: peer `watchpi`, enrolled via its own setup key into the existing
   `frd_me_rpi5` group — every policy binds the group, so the double-running phase
   needs zero policy edits. At the retire step the group is renamed
   `frd_me_watchpi` in place (policies reference the group id, not the name).
   `githubpi` keeps its peer and leaves only the watch-tower memberships — the builder
   task decides its future identity.
7. **The move itself follows [[gatus-tofu-to-pi3]]'s choreography**: double, prove on
   the new box (a real tofu apply, push rows fresh by timestamp, one deliberate
   dead-man fire), and only then retire the old box's roles, credentials and sops
   recipients. The single-applier invariant holds throughout: the old box's reconcile
   timers stop before the tfstate handoff, and canonical state moves exactly once.

## Consequences

- The estate's "one non-NixOS box" exception stops being load-bearing: the watch-tower
  becomes declarative like everything else. githubpi itself stays Raspberry Pi OS for
  now — its OS is [[githubpi-aarch64-builder]]'s decision, not this one.
- A fourth standalone NixOS box means a fifth repo in the update press's sibling
  resolve ([[update-one-press]] point 2). Until that lands, watchpi's lock moves by
  deliberate manual MR like every sibling did before MR 4 — accepted, not a defect.
- The ~25 files pinning the watch-tower's mesh IP (`100.94.131.135`) all move in one
  lockstep MR at cutover — stale push rows look green until their leash expires, so
  cutover verification is by row timestamp, never by color.
- watchpi has no vendor kernel, so ADR-0074's alignment hold never applies to it; its
  self-update gate keeps the substitute-only posture with the *mainline* expectation
  (glue only, Hydra serves the rest).
- The reaper's SD-baked mission list still names githubpi dead-last; the list moves to
  watchpi at the next armed-run patch window ([[wallpi-reaper-target]] precedent). Until
  then a reaper fire powers down the OLD watch-tower last while the new one holds the
  watch — acceptable during the doubling, wrong after; the retire step records it.

## Rejected, with reasons

- **Cloning the Raspberry Pi OS setup onto the Pi 3** ("double the setup" literally) —
  doubles the imperative exception instead of retiring it, keeps the podman/wrapper
  layer that exists only as a Debian workaround, and was superseded the moment eval
  was measured to fit.
- **watchpi as a fourth host in the manamesh flake** — `nix flake check` would have to
  build an aarch64 toplevel on the x86 gate (emulation on the gate's critical path),
  and it couples the watch-tower to the deploy loop it observes — the founding reason
  the rpi5 sat outside the flake (ADR-0008/0020).
- **A flake under `control/watchpi` in this repo** — leanest option (the box already
  pulls `deploy` for tofu) and seriously considered, but it makes one repo serve two
  update cadences and two gates, and breaks the standalone-box symmetry the press's
  sibling machinery just standardized on (Daniel picked the own-repo mold,
  2026-08-19).
- **Waiting for the aarch64 builder** — inverts the dependency: the builder is blocked
  on this move for its hardware, and a mainline Pi 3 has nothing for a builder to
  build.

## Amendment 2026-11-11 — the applier leaves for forgebee

Daniel, 2026-11-07, in [[pi-consolidation]]: *"netbird Terraform could go onto the forge, which fits
its role."* Carried out in that arc's session 2 ([[applier-on-forge]]).

- **Decision 1, narrowed.** The `netbird/` + `dns/` tofu reconciles and the drift plan run on
  forgebee, the box that hosts the forge (ADR-0022's amendment of this date). watchpi keeps Gatus and
  the Pi self-watch until Gatus moves too ([[watchtower-on-beelink]]); the reaper's slot went with the
  reaper (ADR-0026, 2026-11-08).
- **Decision 5 stands, and is why watchpi still pulls.** Gatus's config is read from the `deploy`
  checkout, so the box's reconcile keeps running with the applier off: it pulls and says so.
- **Decision 7, followed a second time.** The new box was proven first with its applier off — the
  pull, both token files opened, both roots initialised, the hold drilled. Then watchpi's applier went
  off, the two states moved once, and forgebee's applier went on. watchpi stays a recipient of the two
  token files until it retires, because Gatus reads NetBird's token for its mesh rows (Daniel,
  2026-11-11); its `manamesh-tofu` refuses everything that would read a state.

## Amendment 2026-11-12 — Gatus becomes a docker pod on wallbee: the trial before the cutover

Daniel, in [[pi-consolidation]]: *"lets keep gatus inhouse."* and *"no outside deadman."* (2026-11-07);
the second Beelink, which also drives the wall — *"the watchtower loses the cable but gains the wifi
adapter and the better power of a box thats not a pi3."*; how it lands there — *"keep identity if
possible; docker container + scar"* (2026-11-11); and before the cutover a second Gatus beside
watchpi's — *"yes lets split and run in parallel, no harm done."* (2026-11-12). Built in that arc's
session 23 ([[watchtower-on-beelink]]); the cutover is its session 5 and adds its own outcome here.

- **Decision 5, changed in its shape and kept in its substance.** Gatus is a docker pod again, in
  wallbee's repo (`app/gatus/`, lane 2 of ADR-0080): nixpkgs' gatus built into an image, so it still
  moves with the package set and nothing bumps a digest by hand, and a NetBird sidecar at the pin
  this repo's pods run, as a store recipe (ADR-0075). The config **stays in this repo** and is still
  read out of `deploy`: the box fetches the branch into a bare clone every half hour and renders the
  one file into a folder the pod mounts — a folder, not the file, so the rename that replaces it is
  seen, and Gatus reloaded 4 s after the file changed (measured). The secrets stay here too: live, the
  box opens the three files out of that clone with its own key, right before the pod starts, and
  refuses by name anything short of all four variables — the plumbing the last move lost its
  evening in ([[gatus-tofu-to-pi3]]).
- **Decisions 6 and 7, followed a third time.** A carried identity cannot run in two places, so the
  doubled Gatus enrols under a peer of its own, `gatus-trial`, which joins the peers-managed groups
  that carry the watch-tower's reach for its rows and is nobody's destination: zero policy edits.
  It reads the same config with the alerting taken out, and without the six rows that need a secret
  wallbee cannot open before Daniel's touches. At the cutover watchpi's own identity moves into the
  sidecar's volume — the address every box pushes to stays where it is — and the trial's peer, group
  and key are deleted.
- **The pod's code is shared.** The unit that runs a pod and the fence that keeps a container off
  the LAN live in estate-lib, for every box in a repo of its own that runs a pod (ADR-0096; Daniel,
  2026-11-12: *"we share it - thats what its for."*). forgebee still runs the copy the fence came from;
  its pod's unit is estate-lib's since 2026-12-03 ([[forge-gitlab-killed-at-stop]]).
- **What the trial showed** (2026-11-12, 14:35–14:55Z, [[watchtower-on-beelink]]'s Log): each of
  the 33 rows both probe gave the same verdict on both, across a pod restart and two losses of
  wallbee's radio, of 4 s and of 10 s, neither of which cost a probe. The pod reaches all 27 of its
  peers through NetBird's relays, where watchpi reaches the estate's seven hosts directly: the fence
  that denies a container the LAN (ADR-0068, no exception) denies its sidecar the direct paths too.
  And the box itself opened Gatus's port on the docker bridge as any user, the wall's browser user
  included; wallbee now lets root alone talk to a pod's bridge address.

**The cutover** (2026-11-12, [[pi-consolidation]] #5). The question this amendment left open is
Daniel's call: the watch-tower stands on NetBird's relays alone — *"yes we keep it on the relay for
now"*. A relay outage, or the house off the internet, reds the hosts' rows and stops their pushes
as well as the pods' rows, which were relayed already; in a relay outage mail still leaves and
ntfy does not, as before. wallbee became a recipient of the three files Gatus starts with,
watchpi's identity and its history were carried into the pod's volumes with their hashes equal on
both ends, and the pod started on them at 18:28:22Z: the sidecar came up as `watchpi` at
`100.94.182.150`, the Terraform's lookup by that name planned no change, and every row that reported
from the pod's side in its first twelve minutes was green; a drill's mail and ntfy reached Daniel. Two things the carry showed. The identity file held a host's setting —
NetBird's own SSH server allowed — which a sidecar keeps, because `netbird up` applies no flag to a
daemon already connected; the file was written with it off, the trial's value, and the address's
port 22 refuses. And Gatus left its write-ahead log beside the database when it stopped, so the
two travelled as a pair. watchpi is off and unplugged; its retirement is that arc's #3. Gatus was
dark for 47 minutes, longer than planned, and nas's watchdog paged once and recovered.

**wallbee's own host** (2026-11-12, [[pi-consolidation]] #26). One pair runs direct: wallbee's host
and its own pod, over the docker bridge inside the box. wallbee's rule that leaves a pod's bridge
address to root rejected the kernel's WireGuard there — a socket no user owns, which the owner match
reads as not root — so the host's link to its own watch-tower went direct, carried nothing, and fell
back to the relay about every 50 s, and the box's pushes to Gatus timed out in the dead windows. A
return for the host's WireGuard ahead of the reject ended it (wallbee !17; Daniel: *"as
recommended"*). Every other link of the pod stays relayed.

## Amendment 2026-11-12 — the watch-tower's identity goes into kopia

Since the cutover the watch-tower's mesh identity — the peer `watchpi`, at the address every box
pushes to and some seventy files pin — lives in a docker volume on wallbee, with its only other copy
on watchpi's drive until that drive is wiped. Decided in [[pi-consolidation]] #25
([[watchtower-identity-backup]]) on Daniel's calls: it is backed up — *"yes lets back it up."* — the
identity alone, taken while the pod runs — *"identity only"* — through a kopia client shared in
estate-lib — *"estate-lib"*.

- **What is taken.** msa2's `gatus` job, at 03:10 UTC, logs into wallbee as `kopiatrigger`, whose key
  runs one dispatch, and waits while `kopia-backup-wallbee-gatus` snapshots the sidecar's volume as
  `root@wallbee`, Gatus left running: the identity is `default.json`, which the sidecar writes when it
  enrolls and not after. A volume docker does not know, or one without a non-empty `default.json`,
  fails the job and kopia keeps its last good copy. Gatus's history is not taken.
- **Who can read it.** As with the forge's identity (0022's amendment of 2026-11-11): root on kopia,
  msa2 and nas as well as on wallbee — every kopia client shares one password, which wallbee now holds
  in its own sops file. Root on wallbee already held the mesh's apply token, which Gatus's NetBird rows
  read.
- **What a lost disk costs.** A restore, and Gatus's history: the peer comes back at its address
  (wallbee's `app/gatus/README.md`, «If the disk is lost»). Drilled on 2026-11-12: the first snapshot,
  restored into memory on wallbee, equalled the live volume file for file.
