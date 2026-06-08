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

```sh
sudo manamesh-tofu plan            # pulls deploy, shows the mesh diff
sudo manamesh-tofu apply           # apply a merged mesh change (human-in-loop)
```

`manamesh-tofu-plan.timer` runs `plan -detailed-exitcode` daily at 05:00 UTC; a
non-zero exit (drift) fails the unit → wire `OnFailure` to alerting in Phase 9.
**apply is never automatic** (ADR-0018: mesh = plan-daily-alert, apply on merge).

## Layout on the box

| Path | What |
|---|---|
| `/var/lib/manamesh/repo` | `deploy` checkout (pulled via the `rpi5-ro` read-only deploy key over SSH-443) |
| `/var/lib/manamesh/repo/netbird/terraform.tfstate` | **canonical** state — the Pi is the single applier (don't also run tofu from nixmain) |
| `/var/lib/manamesh/age.key` | host-key-derived age identity; decrypts the sops'd NetBird token |
| `/root/.ssh/manamesh-deploy` | `rpi5-ro` read-only GitHub deploy key |
| `/usr/local/bin/manamesh-tofu` | the wrapper |

## Provision

`setup.sh` installs the tooling + wrapper + timer (idempotent). The one-off secret
bootstrap (enroll, deploy key, age recipient, state handoff) is listed at the top of
`setup.sh`. Tooling is apt/standalone-managed (outside Nix) — the trade-off of a
non-NixOS node; bump it by hand and pin in this README if drift matters.
