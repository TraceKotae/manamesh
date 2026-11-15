# tests/ — NixOS VM tests

Full-system tests that boot a VM and exercise a real container. They are **flake outputs,
not `checks`**, and that is deliberate:

    nix build .#vmTests.x86_64-linux.vw-state-ownership   # ~1 min on a KVM box
    nix build .#vmTests.x86_64-linux.sops-in-container
    nix build .#vmTests.x86_64-linux.obsidianai-unit-tie
    nix build .#vmTests.x86_64-linux.exit-egress            # three VMs, ~3 min
    nix build .#vmTests.x86_64-linux.safe-stop             # two VMs, ~4 min (four shutdowns)
    nix build .#vmTests.x86_64-linux.estate-off            # three VMs, ~1 min (two shutdowns)
    nix build .#vmTests.x86_64-linux.pod-image-load
    nix build .#vmTests.x86_64-linux.ci-images-load

## Why they are not in `nix flake check`

The forge gate's runner is a **docker executor with a 3 GiB per-job memory cap**
(`ci/forge-gate.yml`, set 2026-08-13) and nothing passes `/dev/kvm` into the job
container. A NixOS VM test needs a multi-GiB guest and, without KVM, falls back to
software emulation — so wiring these into `checks` would either OOM or blow the gate's
45-minute budget, and **a red forge gate pauses every estate deploy** (ADR-0070 §7).
Gating them properly is a nixci runner change (KVM passthrough + a raised cap), not a
change to this repo.

What the gate *can* run is the cheap half, and it does: `vaultwarden-invariants` in
`flake.nix` asserts the same properties by pure evaluation — the pinned uid, the tmpfiles
owner match, and that the vault's secret is read from an in-container sops path rather
than a host one. The VM tests prove the behaviour; the eval check pins the declaration.

**A check that runs a program in its build sees two different worlds.** In a sandboxed build — a
workstation's — it has no network at all; on the forge's runner it has the job's network, and the
runner is busy. Measured 2026-10-23 with `checks.obsidianai-doors`: its control rows, which NixMain's
sandbox answered 503, connected to the internet on the runner, and a stand-in server started in the
background was not yet listening 10 ms after the server under test answered. So a check holds with a
network and without one, and waits for every helper it starts before it asks anything.

## What each one is for

- **`vw-state-ownership.nix`** — the lane-1 state handover
  ([[service-shape-migrate-vaultwarden]]). The pod ran vaultwarden as root; the module
  runs it as a pinned uid, over a bind-mounted tree that already has data in it. Pins:
  the hardened unit starts inside nspawn at all, it starts on a **root-owned** tree,
  `StateDirectory` chowns through the bind **recursively**, the owner is the **pinned**
  uid and not an allocation, `/alive` answers, and **root can still read the tree** — the
  property that makes a rollback to the pod safe.
- **`sops-in-container.nix`** — the estate's secrets-into-a-container precedent. Pins that
  sops-nix decrypts *inside* an nspawn container with the container's own age identity,
  that a rendered template is consumable as `environmentFile`, and that the plaintext
  never appears on the host. It generates its own throwaway identity and fixture **at
  runtime inside the VM**, so no key material is ever committed here.

- **`obsidianai-unit-tie.nix`** — the two-unit tie for obsidianai's lane-1 migration
  ([[service-shape-migrate-obsidianai]]). The pod's entrypoint promised "if either process
  dies, both restart, worker after api", and the api's startup sweep is the only thing that
  requeues a job the worker died inside. Two stub units import the SAME
  `app/obsidianai/units-tie.nix` the container does; the test SIGKILLs each half, stops and
  restarts each, and asserts the pair's behaviour and systemd's own start ordering. Pins that
  an auto-restart propagates through `PartOf` (so no hook script is needed) and that `After=`
  alone does not make a `Type=simple` api ready before the worker runs (hence the worker's
  `ExecStartPre` health wait). The eval half is `checks.obsidianai-invariants`.

- **`exit-egress.nix`** — the exit node's egress ([[service-shape-migrate-exit]]): three VMs
  on real WireGuard links — a "phone" on a mesh stub, the exit importing the SAME
  `app/exit/egress.nix` the container does, and a "mullvad" that is both the tunnel's far end
  and the exit's ISP, so a packet that leaks around the tunnel arrives there in plaintext where
  tcpdump can see it. Pins: the boot job queue is empty (no unit waits), the tunnel's routes live
  in table 100 only, v4 and v6 forward THROUGH the tunnel with nothing in plaintext at the ISP,
  the kill switch drops and counts with the tunnel down — and the leak detector is proven by
  removing the kill switch once — the tunnel unit restarts cleanly, the watchdog fails with a
  named reason past `handshakeMaxAge` and lands in the failed list msa2's publisher reads, and
  the `iif wt0` steering rule outlives the mesh interface. Snakeoil keys in
  `exit-egress-snakeoil.nix` (nixpkgs' own wireguard tests commit theirs the same way). The eval
  half is `checks.exit-invariants`.

- **`safe-stop.nix`** — `manamesh-safe-stop`'s one promise ([[msa2-safe-reboot]]): **the verb
  is always reached.** That cannot be drilled on the estate, because the failure it guards
  against is the estate's shutdown silently not shutting a box down — the reaper it was written
  under waited out msa2's 720 s deadline, logged `proceeding anyway`, and took nas down with msa2 still holding
  the hard NFS mount (ADR-0021). So the sad paths are forced here, where a box that will not
  come back costs a failed check. Pins: both units exist with no `wantedBy` and each carries
  its own verb in `ExecStopPost`; the happy `reboot` stops the stand-in services, drops the
  keep-up pair **after** them (the ordering that is the whole reason the two scripts are
  composed rather than flagged) and times the flush into the journal; a service that ignores
  SIGTERM is **named** as a survivor and the box powers off anyway; the body SIGKILLed
  mid-flight still powers the box off; and the empty nas/kopia shape reaches its verb with
  nothing to stop. ⚠ The stop and keep-up lists are FORCED here, so this says nothing about
  the eval-side derivation — that half is `checks.safe-stop-invariants`, which also pins that
  the shutdown's user takes the runner's key and that `off` and its sudo rule are one command, on all three hosts.
  It earned its keep on its first run: `manamesh-safe-stop reboot --dry-run` read `$1`,
  ignored the rest and **rebooted the machine** — a flag a reasonable person would assume
  exists, on a command that deliberately has no dry run.

- **`estate-off.nix`** — the estate's shutdown onto a box ([[fleet-off-button]], ADR-0026), under
  real sshd, sudo and systemd, since what it does cannot be tried on the estate: one word powers a
  box off. Pins: a box with the reaper's lingering user is switched to one without it and with
  `estate-off`, and the switch itself exits clean — a switch that met a user manager on its way
  down has rolled back before — with nothing failed, the reaper's linger gone and its uid neither
  forgotten nor handed to the new user, there and back and there again; `ready` over ssh answers
  `ready <host>` and changes nothing, and sudo allows that user the box's own poweroff and refuses
  it any other; any other word, or none, is refused with exit 2 and the box stays up; `off` takes a
  box down through its unit where it has one — the unit leaves a mark the next boot reads — and
  by a plain poweroff where it has none. The key pair is nixpkgs' own test pair. ⚠ Its logins carry
  `-n -T`: without them a login with no word takes the test driver's console for its terminal and
  the run never ends. The eval half is in `checks.safe-stop-invariants`: on msa2, nas and kopia the
  user takes the runner's key from the order, and `off` and its sudo rule are one command.

- **`pod-image-load.nix`** — pods that share an image take turns loading it
  ([[pod-image-load-race]]). Every pod unit checks for and loads its own images, and on
  2026-09-13 four units loaded the netbird sidecar at once: docker's containerd image store
  answered one of them `AlreadyExists`, and that pod never started. The loader now holds one
  lock per image around the check and the load. Pins, against the containerd image store msa2
  runs: a unit that finds another unit's load in flight names the wait and starts with the
  image it waited for, even when the holder is killed rather than released; four units started
  together load each image exactly once, five rounds running; the plain-archive body takes the
  same lock; and a failed load fails its unit and leaves no lock behind. Four fixture pods share
  `pod-image-load/shared/`, one each for the other two. There is no eval half: every pod unit
  runs the one loader `modules/service-pod.nix` writes, so no host declaration can drift from
  it.

- **`ci-images-load.nix`** — the CI tool images' loader loads only what docker lacks
  ([[ci-images-load-skip]]). `hosts/msa2/ci-images.nix` runs at every converge, and loading
  every image every time wrote 1.83 GiB to msa2's disk per run. It keeps a receipt per image
  and loads when the receipt names another store path or docker's tag no longer resolves to the
  recorded id. Its tags are fixed, so the case the pod loader's skip cannot cover is the one that
  matters: a new image under the same name. Pins, through real `switch-to-configuration` runs
  between specialisations, against the containerd image store: the boot loads every image and
  renders one keep-set line per image, two sharing a name; a switch that moves nothing loads
  nothing, and docker re-stamps no tag; a moved image loads alone, the tag answers with it, and
  docker re-stamped that tag alone, the positive control for the line before; the rollback loads
  the old one back; a tag moved by hand, an image removed and a receipt removed each load again,
  the plain-archive body included; and a failed load fails the switch, stops there and leaves no
  receipt, and the next switch finds every image held. The bytes are read on msa2, not here. The
  eval half is the module's own assertion: one keep-set line per image, in every build of msa2.

The first two encode measurements taken 2026-08-29, the third and fourth 2026-08-30, the
fifth 2026-09-05/06, the sixth 2026-09-13/14, the seventh 2026-11-15; the receipts are in the
tasks' Logs.
