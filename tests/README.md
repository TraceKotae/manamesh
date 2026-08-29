# tests/ — NixOS VM tests

Full-system tests that boot a VM and exercise a real container. They are **flake outputs,
not `checks`**, and that is deliberate:

    nix build .#vmTests.x86_64-linux.vw-state-ownership   # ~1 min on a KVM box
    nix build .#vmTests.x86_64-linux.sops-in-container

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

Both encode measurements taken 2026-08-29; the receipts are in the task's Log.
