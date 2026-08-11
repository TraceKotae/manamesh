#!/usr/bin/env bash
# Provision the Pi (rpi5) control node — Raspberry Pi OS / Debian aarch64.
#
# The Pi is the always-on terraform-apply runner + (later) the observability node
# (ADR-0008/0015). It is deliberately NOT NixOS (rpi5 NixOS is still rough) and is
# the estate's one imperative box — so this script + README are its "IaC". Re-run is
# idempotent for the tooling/units; the secret bootstrap steps are one-off (below).
#
# ONE-OFF BOOTSTRAP (done by hand from nixmain, not here — they move secrets):
#   1. terraform `frd_me_rpi5` group + `control-rpi5` setup key (netbird/); apply.
#   2. install netbird, `netbird up --setup-key <key>` (enroll on the mesh).
#   3. .sops.yaml: add the Pi host-key age id; `sops updatekeys secrets/netbird-token.yaml`.
#   4. place the forge deploy-token pair (read_repository on architecture/manamesh,
#      ADR-0070) -> /root/.forge-deploy-token-user + /root/.forge-deploy-token (0600).
#   5. seed /var/lib/manamesh/repo/netbird/terraform.tfstate from nixmain (one-time
#      handoff; the Pi is the canonical applier thereafter).
set -euo pipefail

# --- tooling (binaries; the Pi is apt/standalone-managed, outside Nix) ---
sudo apt-get update -qq
sudo apt-get install -y -qq age git curl jq
command -v tofu       >/dev/null || { curl -fsSL https://get.opentofu.org/install-opentofu.sh -o /tmp/it.sh && sudo bash /tmp/it.sh --install-method standalone; }
command -v sops       >/dev/null || echo "INSTALL sops: getsops/sops releases (linux.arm64) -> /usr/local/bin/sops"
command -v ssh-to-age >/dev/null || echo "INSTALL ssh-to-age: Mic92/ssh-to-age releases (linux-arm64) -> /usr/local/bin/ssh-to-age"

# --- state dir + the Pi's age identity (host-key-derived, ADR-0009) ---
sudo install -d -m 700 /var/lib/manamesh
[ -s /var/lib/manamesh/age.key ] || sudo sh -c 'ssh-to-age -private-key -i /etc/ssh/ssh_host_ed25519_key > /var/lib/manamesh/age.key && chmod 600 /var/lib/manamesh/age.key'

# --- break-glass wrapper + daily drift plan + 5-min auto-reconcile (ADR-0018/0022) ---
HERE="$(cd "$(dirname "$0")" && pwd)"
sudo install -d -m 700 /var/lib/manamesh/state
sudo install -m 755 "$HERE/manamesh-tofu"           /usr/local/bin/manamesh-tofu
sudo install -m 755 "$HERE/manamesh-tofu-reconcile" /usr/local/bin/manamesh-tofu-reconcile
sudo install -m 644 "$HERE/manamesh-tofu-plan.service"      /etc/systemd/system/manamesh-tofu-plan.service
sudo install -m 644 "$HERE/manamesh-tofu-plan.timer"        /etc/systemd/system/manamesh-tofu-plan.timer
sudo install -m 644 "$HERE/manamesh-tofu-reconcile.service" /etc/systemd/system/manamesh-tofu-reconcile.service
sudo install -m 644 "$HERE/manamesh-tofu-reconcile.timer"   /etc/systemd/system/manamesh-tofu-reconcile.timer

# --- Gatus healthcheck engine (ADR-0033) — the observability node, a digest-pinned Podman
#     container (official Gatus is Docker-only — no release binary — so the Pi gains podman) ---
command -v podman >/dev/null || sudo apt-get install -y -qq podman
sudo podman pull 'ghcr.io/twin/gatus:stable@sha256:c5f210d095fa78e6efaa20ffeb14803f2ba4f10615e16a6d12087697149617f0' >/dev/null
sudo install -m 755 "$HERE/manamesh-gatus" /usr/local/bin/manamesh-gatus
sudo install -m 644 "$HERE/gatus.service"  /etc/systemd/system/gatus.service
# gatus-reload: a host-side path-watcher restarts gatus when the config changes on a deploy pull
# (Gatus's own fsnotify reload can't cross the bind-mount — see gatus-reload.path).
sudo install -m 644 "$HERE/gatus-reload.path"    /etc/systemd/system/gatus-reload.path
sudo install -m 644 "$HERE/gatus-reload.service" /etc/systemd/system/gatus-reload.service

# --- Pi self-watch (ADR-0033, 2026-07-25): push THIS box's failed-units/disk to the local
#     Gatus every ~5 min — the msa2/nas health-publisher pattern, closing the Phase-9
#     OnFailure TODO (the #595 reconcile wedge ran 42h unalerted without it) ---
sudo install -m 755 "$HERE/manamesh-health-publisher"         /usr/local/bin/manamesh-health-publisher
sudo install -m 644 "$HERE/manamesh-health-publisher.service" /etc/systemd/system/manamesh-health-publisher.service
sudo install -m 644 "$HERE/manamesh-health-publisher.timer"   /etc/systemd/system/manamesh-health-publisher.timer

# --- reaper target (ADR-0026, amended 2026-07-28): accept the kill switch's
#     poweroff-only identity — the raspios twin of modules/reaper-target.nix. Any
#     successful auth as `reaper` IS `systemctl poweroff` (forced command + scoped
#     sudo); NEVER test-authenticate the reaper key against this box. The Pi goes
#     DEAD LAST in the mission so it watches the estate die before going dark itself. ---
sudo useradd --create-home --shell /bin/bash reaper 2>/dev/null || true
sudo install -d -m 700 /home/reaper/.ssh
printf '%s\n' 'restrict,command="sudo /usr/bin/systemctl poweroff" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILSKPzwjFWblha1Lh5KfVs5v9B7ALHSRISRkoTZKYrLN reaper@rpi3' | sudo tee /home/reaper/.ssh/authorized_keys >/dev/null
sudo chmod 600 /home/reaper/.ssh/authorized_keys
sudo chown -R reaper:reaper /home/reaper/.ssh
printf '%s\n' 'reaper ALL=(root) NOPASSWD: /usr/bin/systemctl poweroff' | sudo tee /etc/sudoers.d/reaper >/dev/null
sudo chmod 440 /etc/sudoers.d/reaper

sudo systemctl daemon-reload
sudo systemctl enable --now manamesh-tofu-plan.timer
sudo systemctl enable --now manamesh-tofu-reconcile.timer
sudo systemctl enable --now gatus.service
sudo systemctl enable --now gatus-reload.path
sudo systemctl enable --now manamesh-health-publisher.timer

echo "control node ready."
echo "  mesh auto-reconciles from deploy every 5 min (manamesh-tofu-reconcile.timer)"
echo "  gatus healthcheck engine running (podman); status: sudo systemctl status gatus"
echo "  break-glass:  sudo manamesh-tofu plan | apply"
