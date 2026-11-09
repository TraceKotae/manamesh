#!/usr/bin/env bash
# tools/parts-read.sh — who made this box's drives and memory, and what its network chips and
# firmware are: ADR-0100's arrival check, read over ssh instead of under the lid.
#
# It runs as root on the box being checked and changes nothing. A box booted from the
# installer stick has it on the PATH as `parts-read` (tools/installer-stick.nix).
#
# The last line is the verdict. It has three values, and the exit code says the same:
#   crucial: none            0   every drive and every memory module named its maker, and no
#                                part is Crucial's
#   crucial: FOUND <parts>   1   a part names Crucial, carries a Crucial part number (CT…) or
#                                sits on Crucial's PCI vendor id (0xc0a9)
#   crucial: unread <what>   3   something could not be read — a module the firmware lists
#                                without a maker, a drive without a model, no drive at all —
#                                so the answer is a look at the part itself, never "none"
# Micron makes Crucial's parts and sells its own; a Micron-branded part is named on the
# verdict line as Daniel's call, since ADR-0100 bans the Crucial brand.
#
# The stick the box booted from is listed and left out of the verdict: it is no part of the box.
set -euo pipefail

if [ "$#" -ne 0 ]; then
  echo "usage: parts-read    (no arguments; run as root on the box being checked)" >&2
  exit 2
fi
if [ "$(id -u)" -ne 0 ]; then
  echo "parts-read: run as root — dmidecode and the drives' identities need it" >&2
  exit 2
fi

found=()
unread=()
micron=()

section() { printf '\n== %s\n' "$1"; }
# A file that could not be read prints as such, never as empty.
rd() {
  local v
  if v=$(cat "$1" 2>/dev/null); then printf '%s' "$v"; else printf '(unread)'; fi
}
trim() {
  local s=$1
  s=${s#"${s%%[![:space:]]*}"}
  s=${s%"${s##*[![:space:]]}"}
  printf '%s' "$s"
}
join() {
  local out="" x
  for x in "$@"; do out+="${out:+; }$x"; done
  printf '%s' "$out"
}
# The controller writes MACs upper case with dashes (control/lan/members.nix).
ctlform() {
  local m=${1^^}
  printf '%s' "${m//:/-}"
}
# judge LABEL MAKER MODEL [PCI-VENDOR-ID]
judge() {
  local label=$1 maker=$2 model=$3 vid=${4:-}
  local lmaker=${maker,,} lmodel=${model,,}
  if [[ $lmaker == *crucial* || $lmodel == *crucial* || $model =~ ^CT[0-9] ||
    $maker == 859B || $vid == 0xc0a9 ]]; then
    found+=("$label")
  elif [[ $lmaker == *micron* || $lmodel == *micron* || $model =~ ^(MTFD|MTA|MT[0-9]) ||
    $maker =~ ^(802C|2C00)$ || $vid == 0x1344 ]]; then
    micron+=("$label")
  fi
}

section "firmware"
for f in sys_vendor product_name product_version board_vendor board_name bios_vendor bios_version bios_date; do
  printf '%-14s %s\n' "$f" "$(trim "$(rd "/sys/class/dmi/id/$f")")"
done
if ! cpu=$(awk -F: '/^model name/ { print $2; exit }' /proc/cpuinfo) || [ -z "$cpu" ]; then cpu="(unread)"; fi
printf '%-14s %s, %s threads\n' cpu "$(trim "$cpu")" "$(nproc)"
if mem_kb=$(awk '/^MemTotal:/ { print $2 }' /proc/meminfo) && [[ $mem_kb =~ ^[0-9]+$ ]]; then
  printf '%-14s %s MiB\n' "memory total" "$((mem_kb / 1024))"
else
  printf '%-14s (unread)\n' "memory total"
fi
if [ -d /sys/firmware/efi ]; then
  sbvar=/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c
  if sb=$(od -An -t u1 -j4 -N1 "$sbvar" 2>/dev/null); then
    case $(trim "$sb") in
      1) sb=enabled ;;
      0) sb=disabled ;;
      *) sb="unread ($(trim "$sb"))" ;;
    esac
  else
    sb="unread (no SecureBoot variable)"
  fi
  printf '%-14s UEFI, Secure Boot %s\n' boot "$sb"
else
  printf '%-14s legacy BIOS, no UEFI\n' boot
fi
if [ -r /sys/class/tpm/tpm0/tpm_version_major ]; then
  printf '%-14s version %s\n' tpm "$(rd /sys/class/tpm/tpm0/tpm_version_major)"
else
  printf '%-14s none seen\n' tpm
fi

section "drives"
stick=""
if src=$(findmnt -n -o SOURCE /iso 2>/dev/null); then
  if ! stick=$(lsblk -n -d -o PKNAME "$src" 2>/dev/null) || [ -z "$stick" ]; then
    stick=${src#/dev/}
  fi
fi
ndrives=0
for d in /sys/block/*; do
  name=${d##*/}
  case $name in loop* | ram* | zram* | sr* | dm-* | md* | nbd*) continue ;; esac
  [ -e "$d/device" ] || continue
  path=$(readlink -f "$d")
  if [[ $name == nvme* ]]; then
    tran=nvme
  elif [[ $path == */usb* ]]; then
    tran=usb
  elif [[ $path == */ata* ]]; then
    tran=sata
  elif [[ $path == */virtio* ]]; then
    tran=virtio
  else
    tran=other
  fi
  vendor=""
  vid=""
  if [ "$tran" = nvme ]; then
    model=$(trim "$(rd "$d/device/model")")
    vid=$(rd "$d/device/device/vendor")
  else
    # sysfs keeps the 16 characters a SCSI inquiry has room for; udev keeps the drive's own
    # model in full. "ATA" is the translation layer's vendor, not a maker.
    if ! model=$(lsblk -d -n -o MODEL "/dev/$name" 2>/dev/null) || [ -z "$(trim "$model")" ]; then
      model=$(rd "$d/device/model")
    fi
    model=$(trim "$model")
    vendor=$(trim "$(rd "$d/device/vendor")")
    if [ "$vendor" = ATA ]; then vendor=""; fi
  fi
  if ! sectors=$(cat "$d/size" 2>/dev/null); then sectors=0; fi
  label="$name ($tran, $((sectors * 512 / 1000000000)) GB, ${vendor:+$vendor }$model)"
  if [ "$name" = "$stick" ]; then
    printf '%s — the stick this box booted from, not judged\n' "$label"
    continue
  fi
  ndrives=$((ndrives + 1))
  # NVMe keeps serial and firmware in sysfs; a SATA or USB drive's serial comes from udev,
  # its firmware revision from `rev`.
  if [ "$tran" = nvme ]; then
    serial=$(trim "$(rd "$d/device/serial")")
    fw=$(trim "$(rd "$d/device/firmware_rev")")
  else
    if ! serial=$(lsblk -d -n -o SERIAL "/dev/$name" 2>/dev/null) || [ -z "$serial" ]; then serial="(unread)"; fi
    fw=$(trim "$(rd "$d/device/rev")")
  fi
  printf '%s  serial %s  firmware %s%s\n' "$label" "$(trim "$serial")" "$fw" "${vid:+  pci vendor $vid}"
  for l in /dev/disk/by-id/*; do
    if [ "$(readlink -f "$l")" = "/dev/$name" ]; then printf '    by-id: %s\n' "${l##*/}"; fi
  done
  if [ -z "$model" ] || [ "$model" = "(unread)" ]; then
    unread+=("$name: no model")
  else
    judge "$name: ${vendor:+$vendor }$model" "$vendor" "$model" "$vid"
  fi
done
if [ "$ndrives" -eq 0 ]; then unread+=("drives: none seen besides the stick"); fi

section "memory"
if dmi=$(dmidecode -t 17 2>&1); then
  nmods=0
  # One line per slot, fields split by the unit separator: read collapses runs of tabs,
  # which would shift an empty field into the next one.
  while IFS=$'\x1f' read -r size loc type speed maker part; do
    if [ -z "$size" ] || [ "$size" = "No Module Installed" ]; then continue; fi
    maker=$(trim "$maker")
    part=$(trim "$part")
    nmods=$((nmods + 1))
    printf '%s: %s %s %s  maker %s  part %s\n' "$loc" "$size" "$type" "$speed" \
      "${maker:-(none)}" "${part:-(none)}"
    # A maker of zeros is a module that sent no JEDEC code: the firmware writes it with or
    # without `0x` (the first Beelink's said `0x0000`, 2026-11-09), so the prefix goes first.
    mk=${maker,,}
    mk=${mk#0x}
    if [[ $mk =~ ^0+$ ]]; then mk=0000; fi
    case $mk in
      "" | unknown | "not specified" | undefined | "to be filled by o.e.m." | 0000 | "no dimm")
        if [[ $part =~ ^CT[0-9] ]]; then
          found+=("memory $loc: part $part")
        else
          unread+=("memory $loc: no maker")
        fi
        ;;
      *) judge "memory $loc: $maker $part" "$maker" "$part" ;;
    esac
  done < <(printf '%s\n' "$dmi" | awk '
    function emit() { if (inb) print size "\037" loc "\037" type "\037" speed "\037" maker "\037" part; inb = 0 }
    function val(  v) { v = $0; sub(/^[ \t]*[^:]*:[ \t]*/, "", v); return v }
    /^Memory Device/      { emit(); inb = 1; size = loc = type = speed = maker = part = ""; next }
    /^Handle /            { emit(); next }
    inb && /^\tSize:/         { size = val() }
    inb && /^\tLocator:/      { loc = val() }
    inb && /^\tType:/         { type = val() }
    inb && /^\tSpeed:/        { speed = val() }
    inb && /^\tManufacturer:/ { maker = val() }
    inb && /^\tPart Number:/  { part = val() }
    END { emit() }')
  if [ "$nmods" -eq 0 ]; then unread+=("memory: the firmware lists no module"); fi
else
  printf 'dmidecode failed: %s\n' "$dmi"
  unread+=("memory: dmidecode failed")
fi

section "network"
for n in /sys/class/net/*; do
  i=${n##*/}
  [ -e "$n/device" ] || continue
  if drvp=$(readlink -e "$n/device/driver"); then drv=${drvp##*/}; else drv="(no driver)"; fi
  kind=wired
  if [ -d "$n/wireless" ] || [ -e "$n/phy80211" ]; then kind=wifi; fi
  mac=$(rd "$n/address")
  aat=$(rd "$n/addr_assign_type")
  if ! perm=$(ip -o link show dev "$i" | grep -o 'permaddr [0-9a-f:]*' | cut -d' ' -f2); then perm=""; fi
  chip=""
  if devp=$(readlink -e "$n/device"); then
    bus=${devp##*/}
    if [[ $bus =~ ^[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-9]$ ]]; then
      if ! chip=$(lspci -nn -s "$bus" 2>/dev/null | cut -d' ' -f2-); then chip=""; fi
    else
      chip=$(rd "$n/device/modalias")
    fi
  fi
  if ! addrs=$(ip -4 -o addr show dev "$i" | awk '{ print $4 }' | paste -sd, -); then addrs=""; fi
  # The MAC a house key binds is the radio's own: permaddr when the kernel shows a different
  # one in use, else the address when the kernel says it is the permanent one (type 0).
  if [ -n "$perm" ]; then
    own=$(ctlform "$perm")
  elif [ "$aat" = 0 ]; then
    own=$(ctlform "$mac")
  else
    own="unread (address type $aat, no permaddr)"
  fi
  printf '%s  %s  driver %s\n    chip: %s\n    MAC in use %s, its own %s\n    IPv4: %s\n' \
    "$i" "$kind" "$drv" "${chip:-(unread)}" "$mac" "$own" "${addrs:-none}"
done

section "pci devices"
if ! lspci -nn; then echo "(lspci failed)"; fi

section "verdict"
note=""
if [ "${#micron[@]}" -gt 0 ]; then
  note="  (Micron, Crucial's maker — Daniel's call: $(join "${micron[@]}"))"
fi
if [ "${#found[@]}" -gt 0 ]; then
  also=""
  if [ "${#unread[@]}" -gt 0 ]; then also="  (also unread: $(join "${unread[@]}"))"; fi
  printf 'crucial: FOUND %s%s%s\n' "$(join "${found[@]}")" "$also" "$note"
  exit 1
fi
if [ "${#unread[@]}" -gt 0 ]; then
  printf 'crucial: unread %s%s\n' "$(join "${unread[@]}")" "$note"
  exit 3
fi
printf 'crucial: none%s\n' "$note"
