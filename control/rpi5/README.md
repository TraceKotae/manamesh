# control/rpi5 — the Pi control node

A Raspberry Pi 5 (Raspberry Pi OS / Debian, aarch64) at `192.168.0.5`, mesh IP
`100.94.131.135`. It is the **always-on terraform-apply runner** and the future
observability node (ADR-0008/0015). It is the estate's **one non-NixOS box** — a
conscious exception (rpi5 NixOS is still rough), so this folder is its IaC.

## Why it exists (ADR-0008/0017/0018)

terraform-apply needs the NetBird **admin token** + in-house **state**, so it must
run on our hardware — never on GitHub-hosted Actions (which would leak the token and
force state off-box). nixmain could do it but is off most of the time; the always-on
Pi runs the **daily drift `plan`** and is reachable whenever a mesh change merges.

It is **off the deploy/host-SSH path**: identity group `frd_me_rpi5`, **not** `admin`
(no `hosts:22`). It reaches only the public NetBird API + GitHub for its job; the mesh
membership is for management reach (`admin → frd_me_rpi5:22`) and future observability.

## Usage

Mesh changes are **GitOps-driven** (ADR-0022): merge to `main` → CI gates + advances
`deploy` → the Pi's `manamesh-tofu-reconcile.timer` pulls `deploy` every 5 min and
`tofu apply`s any diff. No human in the apply path; the whole estate (hosts + mesh)
converges ~5 min after a merge.

```sh
# break-glass / inspection only — normal changes flow through git:
sudo manamesh-tofu plan                                # pull deploy, show the mesh diff
sudo manamesh-tofu apply                               # manually apply (e.g. recovering from an alert)
sudo systemctl start manamesh-tofu-reconcile.service   # force a reconcile now (don't wait 5 min)
journalctl -u manamesh-tofu-reconcile -n 50            # what the loop did
```

Three timers run on the box:
- **`manamesh-tofu-reconcile.timer`** — every 5 min: `plan -detailed-exitcode` →
  `apply` only on a real diff (ADR-0022). The GitOps applier. Because `plan` refreshes
  live state, it also **reverts out-of-band dashboard edits** to managed resources, so
  the NetBird dashboard is break-glass-only.
- **`manamesh-tofu-plan.timer`** — daily 05:00 UTC drift `plan -detailed-exitcode`,
  alert-only; a redundant belt-and-suspenders detector.
- **`manamesh-health-publisher.timer`** — every ~5 min: push THIS box's failed-units +
  root-disk to the local Gatus (`hosts_githubpi`, heartbeat 11m) → email + ntfy. The
  Pi self-watch (ADR-0033, 2026-07-25) — the alert path the two tofu units' old
  "Phase 9 OnFailure" comments reserved; added after the #595 reconcile wedge looped
  red 42h unalerted.

Safety (ADR-0022): a `tofu apply` has no rollback, so broken HCL is blocked by the CI
`tofu validate` gate before it can reach `deploy`, and a bad-but-valid change is
recovered by `git revert` (which the loop then auto-applies) — the Pi reaches the
NetBird API + GitHub off the mesh data plane, so it can never lock itself out.

**Break-glass (making an out-of-band change hold).** The loop reverts anything not in
`deploy` within ~5 min, so an emergency dashboard edit / manual `apply` only sticks
while the applier is **off**:
1. **Power off the Pi** (power button) — kills the applier; `systemctl stop
   manamesh-tofu-reconcile.timer` is the soft equivalent.
2. Make the change (dashboard or local `manamesh-tofu apply`).
3. **Codify it into git and land it on `deploy` before powering the Pi back on** — on
   boot it reconciles after `OnBootSec=2min` and reverts anything un-codified.

## Layout on the box

| Path | What |
|---|---|
| `/var/lib/manamesh/repo` | `deploy` checkout — pulled from **forge.manamesh.org over :443** since the ADR-0070 cutover (was: GitHub via SSH-443) |
| `/var/lib/manamesh/repo/netbird/terraform.tfstate` | **canonical** state — the Pi is the single applier (don't also run tofu from nixmain) |
| `/var/lib/manamesh/age.key` | host-key-derived age identity; decrypts the sops'd NetBird token |
| `/root/.forge-deploy-token-user` | forge deploy-token **username** (`rpi5-deploy-pull`) — hand-placed, `chmod 600`; this box has no sops rendering |
| `/root/.forge-deploy-token` | forge deploy token, `read_repository` only, no expiry — the pull credential for both wrappers |
| `/root/.ssh/manamesh-deploy` | `rpi5-ro` read-only GitHub deploy key — **dead after the cutover**, left in place pending the deliberate GitHub-credential sweep ([[forge-cut-github]] Log) |
| `/usr/local/bin/manamesh-tofu` | break-glass wrapper (manual plan/apply) |
| `/usr/local/bin/manamesh-tofu-reconcile` | the 5-min auto-apply loop (ADR-0022) |
| `/usr/local/bin/manamesh-health-publisher` | the Pi self-watch push (ADR-0033; failed-units + disk → local Gatus) |
| `/var/lib/manamesh/state/tofu-applied` | last reconciled `deploy` SHA (Phase-9 observability) |

## Provision

`setup.sh` installs the tooling + wrapper + timer (idempotent). The one-off secret
bootstrap (enroll, deploy key, age recipient, state handoff) is listed at the top of
`setup.sh`. Tooling is apt/standalone-managed (outside Nix) — the trade-off of a
non-NixOS node; bump it by hand and pin in this README if drift matters.

## Gatus — the observability node (ADR-0033)

Realized 2026-06-14: Gatus runs here as a **digest-pinned Podman container** (`manamesh-gatus`
wrapper → `gatus.service`), the estate's OUTSIDE observer — always-on, no `hosts:22`, READ-only
over the mesh, so it survives msa2/nas being down and still emails. It black-box-probes every H2S
service (`config.yaml` `endpoints`), RECEIVES host-health pushes from msa2/nas **and the Pi itself**
(`external-endpoints` + heartbeat dead-man's-switch; the self-push rides 127.0.0.1, see
`manamesh-health-publisher`), and alerts to **email (Mailgun)** + **ntfy**.

- Config: `control/rpi5/gatus/config.yaml` — rides `deploy` (the reconcile pulls it); a change is
  picked up by **`gatus-reload.path`** → a Gatus restart (its fsnotify reload can't cross the
  Podman bind-mount, so the Pi watches the file host-side; the msa2 `*-cert-reload` precedent).
- Container DNS is **pinned** (`--dns 100.94.131.135` = the netbird stub on the Pi's own wt0 IP;
  `--dns 1.1.1.1` = stub-down fallback so public names/email alerting keep resolving): podman
  snapshots resolv.conf at container create, so an unpinned container that wins the boot race
  against netbird keeps the DHCP resolvers forever — all mesh probes red, update-train parked
  (2026-07-29). Wrapper edits are hand-installed (NOT auto-synced):
  `sudo install -m755 /var/lib/manamesh/repo/control/rpi5/manamesh-gatus /usr/local/bin/ && sudo systemctl restart gatus`.
- Secrets via `sops exec-env` at run time (never on disk): `secrets/monitoring.yaml` (Mailgun pw
  + the forge gate-verdict read token, ADR-0070 §7) + `secrets/gatus-push.yaml` (the host-push
  token). History in the `gatus-data` Podman volume. ⚠ A NEW secret var needs both a source file
  in the chain AND its own `-e` line in the wrapper — and wrapper edits are the hand-install
  above, so install the new wrapper BEFORE merging the config that references the var (an
  installed-but-unreferenced `-e` is inert; the reverse pages a false red).
- Served to humans at `status.manamesh.org` (an msa2 reverse-proxy pod, `app/status/`).
- `journalctl -u gatus -n 50` for probe results; `sudo podman inspect gatus` for the env (the
  image has no `printenv`).
