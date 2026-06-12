#!/usr/bin/env bash
# Flash + bake the reaper SD card (ADR-0026). Reproduces the device end-to-end from
# this directory — the SD is disposable, this script is the source of truth.
#
#   sudo ./flash.sh <device> <raspios-lite-arm64.img.xz> <reaper_ed25519> [setup-key-file]
#
#   <device>          the SD/USB block device, e.g. /dev/sdd  (WIPED!)
#   <img.xz>          Raspberry Pi OS Lite arm64 image (Trixie or later)
#   <reaper_ed25519>  the Pi's SSH private key (public half is pinned in
#                     modules/reaper-target.nix). MOVED onto the card: the source
#                     file is shredded after a successful bake.
#
# --bake-only (first arg): re-apply the bake to an ALREADY-flashed card — no wipe/dd,
# image not required (pass any path). Pass `-` as the key to keep the card's existing
# reaper_ed25519 (the original was shredded by design); configs/units/Wi-Fi refresh.
#   [setup-key-file]  optional: the NetBird setup key (netbird output
#                     setup_key_reaper). Can also be staged later: put it on the
#                     card's boot partition as `reaper-setup-key` from any machine.
#
# Wi-Fi (optional): pass WIFI_SSID + WIFI_PSK (and optionally WIFI_COUNTRY, default
# DE) in the environment. Credentials land ONLY on the card (NetworkManager keyfile),
# never in the repo. WPA2-PSK.
#
# The card is produced DISARMED: first boot provisions (netbird + enroll + update)
# and stays up. Arming = creating `reaper-armed` on the boot partition.
set -euo pipefail

BAKE_ONLY=0
if [ "${1:-}" = "--bake-only" ]; then # re-bake an already-flashed card (no wipe/dd)
  BAKE_ONLY=1
  shift
fi

DEV="${1:?block device, e.g. /dev/sdd}"
IMG="${2:?raspios .img.xz}"
PRIVKEY="${3:?path to reaper_ed25519 (will be MOVED onto the card)}"
SETUPKEY="${4:-}"

ADMIN_PUBKEY='ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILBnQGQv6COYBStsceXIwuGEFytR/IL8XRC/S0iMISAC daniel@mainpc'

[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
[ -b "$DEV" ] || { echo "$DEV is not a block device" >&2; exit 1; }
if [ "$BAKE_ONLY" = 0 ]; then # a fresh flash needs both; a re-bake needs neither
  [ -s "$IMG" ] || { echo "$IMG missing/empty" >&2; exit 1; }
  [ -s "$PRIVKEY" ] || { echo "$PRIVKEY missing/empty" >&2; exit 1; }
fi

# Only ever write a removable/USB device, and never one with mounted partitions.
tran=$(lsblk -ndo TRAN "$DEV" || true)
rm_=$(lsblk -ndo RM "$DEV" || true)
{ [ "$tran" = "usb" ] || [ "$rm_" = "1" ]; } || { echo "$DEV is neither USB nor removable — refusing" >&2; exit 1; }
lsblk -no MOUNTPOINTS "$DEV" | grep -q . && { echo "$DEV has mounted partitions — refusing" >&2; exit 1; }

if [ "$BAKE_ONLY" = 0 ]; then
  echo "About to WIPE $DEV — $(lsblk -ndo SIZE,MODEL,SERIAL "$DEV")"
  read -rp "type the device path to confirm: " confirm
  [ "$confirm" = "$DEV" ] || { echo "aborted" >&2; exit 1; }

  wipefs -a "$DEV" >/dev/null
  xz -dc "$IMG" | dd of="$DEV" bs=4M conv=fsync status=progress
  sync
fi
partprobe "$DEV" 2>/dev/null || true
udevadm settle 2>/dev/null || true

# the partition nodes can take a moment to (re)appear after a large fsync'd write
P1="${DEV}1" P2="${DEV}2"
[ -b "$P1" ] || { P1="${DEV}p1" P2="${DEV}p2"; }
for _ in $(seq 1 30); do
  [ -b "$P1" ] && [ -b "$P2" ] && break
  sleep 1
done
[ -b "$P1" ] && [ -b "$P2" ] || { echo "partition nodes for $DEV never appeared" >&2; exit 1; }
echo "flash ok — baking"
B=$(mktemp -d) R=$(mktemp -d)
cleanup() {
  rc=$?
  sync
  umount "$B" "$R" 2>/dev/null || true
  rmdir "$B" "$R" 2>/dev/null || true
  [ "$rc" -ne 0 ] && echo "FAILED (rc=$rc) — card is NOT fully baked" >&2
  exit "$rc"
}
trap cleanup EXIT
mount "$P1" "$B"
mount "$P2" "$R"

HERE="$(cd "$(dirname "$0")" && pwd)"

# --- boot partition (FAT): headless enablement ----------------------------------
: >"$B/ssh" # enable sshd on first boot
# Console-fallback user via userconf; the password lands ONLY on the card (physical
# possession of the card is console access anyway) — read it once, then delete it.
# (openssl rand, not `tr </dev/urandom | head`: the latter dies of SIGPIPE under pipefail.)
CONSOLE_PW=$(openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | cut -c1-20)
echo "daniel:$(echo "$CONSOLE_PW" | openssl passwd -6 -stdin)" >"$B/userconf.txt"
echo "$CONSOLE_PW" >"$B/reaper-console-password.txt"

# --- rootfs: identity, ssh, the reaper artifacts --------------------------------
echo reaper >"$R/etc/hostname"
sed -i 's/\braspberrypi\b/reaper/g' "$R/etc/hosts"
ln -sf /usr/share/zoneinfo/Europe/Berlin "$R/etc/localtime"
echo Europe/Berlin >"$R/etc/timezone"

# Admin SSH (mesh: admin -> frd_me_reaper:22) — root key-only; password auth off.
install -d -m 700 "$R/root/.ssh"
echo "$ADMIN_PUBKEY" >"$R/root/.ssh/authorized_keys"
chmod 600 "$R/root/.ssh/authorized_keys"
install -d "$R/etc/ssh/sshd_config.d"
cat >"$R/etc/ssh/sshd_config.d/10-reaper.conf" <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
EOF

# The Pi's mesh-kill identity (public half pinned in modules/reaper-target.nix).
# Absent on a re-bake (`-`): the card's existing key is kept.
if [ -s "$PRIVKEY" ]; then
  install -m 600 "$PRIVKEY" "$R/root/.ssh/reaper_ed25519"
  [ -f "${PRIVKEY}.pub" ] && install -m 644 "${PRIVKEY}.pub" "$R/root/.ssh/reaper_ed25519.pub"
fi

# Wi-Fi (optional): NetworkManager keyfile + regulatory domain via cmdline + the
# rfkill unblock unit (headless images ship Wi-Fi soft-blocked until a country is set).
if [ -n "${WIFI_SSID:-}" ] && [ -n "${WIFI_PSK:-}" ]; then
  install -d -m 755 "$R/etc/NetworkManager/system-connections"
  NMFILE="$R/etc/NetworkManager/system-connections/${WIFI_SSID}.nmconnection"
  cat >"$NMFILE" <<EOF
[connection]
id=${WIFI_SSID}
uuid=$(cat /proc/sys/kernel/random/uuid)
type=wifi
autoconnect=true
autoconnect-priority=10

[wifi]
mode=infrastructure
ssid=${WIFI_SSID}

[wifi-security]
key-mgmt=wpa-psk
psk=${WIFI_PSK}

[ipv4]
method=auto

[ipv6]
method=auto
EOF
  chmod 600 "$NMFILE"
  grep -q 'ieee80211_regdom' "$B/cmdline.txt" ||
    sed -i "s/\$/ cfg80211.ieee80211_regdom=${WIFI_COUNTRY:-DE}/" "$B/cmdline.txt"
  # The image ships Wi-Fi DOUBLY soft-disabled (live findings, 2026-06-12): a
  # persisted rfkill block and NM's own WirelessEnabled=false. Neutralize both:
  ln -sf /dev/null "$R/etc/systemd/system/systemd-rfkill.service" # mask (this appliance never wants persisted radio state)
  ln -sf /dev/null "$R/etc/systemd/system/systemd-rfkill.socket"
  rm -f "$R/var/lib/systemd/rfkill/"*
  install -d "$R/var/lib/NetworkManager"
  cat >"$R/var/lib/NetworkManager/NetworkManager.state" <<'EOF'
[main]
NetworkingEnabled=true
WirelessEnabled=true
WWANEnabled=true
EOF
  echo "wifi baked: ${WIFI_SSID} (regdom ${WIFI_COUNTRY:-DE}; rfkill + NM soft-switches cleared)"
fi

# Mission + provisioning (+ wifi unblock), enabled by symlink (offline equivalent of
# systemctl enable).
install -m 755 "$HERE/reaper-mission.sh" "$R/usr/local/bin/reaper-mission"
install -m 755 "$HERE/reaper-provision.sh" "$R/usr/local/bin/reaper-provision"
install -m 644 "$HERE/reaper-mission.service" "$R/etc/systemd/system/reaper-mission.service"
install -m 644 "$HERE/reaper-provision.service" "$R/etc/systemd/system/reaper-provision.service"
install -m 644 "$HERE/reaper-wifi-unblock.service" "$R/etc/systemd/system/reaper-wifi-unblock.service"
install -d "$R/etc/systemd/system/multi-user.target.wants"
ln -sf ../reaper-mission.service "$R/etc/systemd/system/multi-user.target.wants/reaper-mission.service"
ln -sf ../reaper-provision.service "$R/etc/systemd/system/multi-user.target.wants/reaper-provision.service"
ln -sf ../reaper-wifi-unblock.service "$R/etc/systemd/system/multi-user.target.wants/reaper-wifi-unblock.service"

# --- setup key (optional now; can be staged later from any machine) --------------
if [ -n "$SETUPKEY" ] && [ -s "$SETUPKEY" ]; then
  install -m 600 "$SETUPKEY" "$B/reaper-setup-key"
  echo "setup key staged"
else
  echo 'NO setup key staged — stage the output of `sudo manamesh-tofu output -raw setup_key_reaper` (run on the rpi5) on the boot partition as reaper-setup-key before first boot'
fi

# DISARMED by default. Arming is a deliberate act: touch reaper-armed on the boot
# partition (any machine, or over SSH: touch /boot/firmware/reaper-armed).
rm -f "$B/reaper-armed"

sync
if [ -s "$PRIVKEY" ]; then
  shred -u "$PRIVKEY" 2>/dev/null || rm -f "$PRIVKEY"
  rm -f "${PRIVKEY}.pub"
fi
echo "done — card is DISARMED. First boot: provision + enroll + update, then stays up."
echo "console password: reaper-console-password.txt on the boot partition (read, then delete)."
