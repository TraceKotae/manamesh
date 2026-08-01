{ config, pkgs, ... }:
# hosts/nas/hubstats.nix — publish the tank POOL's real usage for the hub dashboard.
#
# msa2 cannot see pool truth through the NFS mount: statvfs on the NFSv4
# pseudo-root reports the ROOT DATASET's view — its own (near-zero) used plus
# the pool's free space — so the hub's storage card showed "0 / 5.55T" while
# the pool really carried 1.6T (Daniel, 2026-08-01). Every child dataset lies
# the same way (ZFS gives each dataset its own statvfs window); only nas itself
# knows the pool. So nas writes the truth INTO the tank it already exports:
# /tank/.hubstats/nas.json, and msa2's hoststats reads it over the existing
# mount — no new port, no policy, no secret; the transport is the filesystem
# the two hosts already share (the file-contract pattern, hub compose header).
#
# Root-dataset location on purpose: outside every service dataset, so it is
# invisible to the Nextcloud data dir, the Kopia backup paths (which snapshot
# specific child datasets), and the media library — but traversable by msa2
# via the fsid=0 export. Atomic tmp+rename like every other contract writer.
{
  systemd.services.tank-hubstats = {
    description = "Write tank pool usage to /tank/.hubstats/nas.json (hub storage card)";
    # If the pool is not imported/mounted there is nothing truthful to say —
    # skip rather than fail (a failed unit would trip the host-health push).
    unitConfig.ConditionPathIsMountPoint = "/tank";
    path = [ config.boot.zfs.package pkgs.coreutils ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -euo pipefail
      dir=/tank/.hubstats
      mkdir -p "$dir"
      # zpool -Hp: name size alloc free ckpoint expandsz frag cap dedup health altroot
      read -r _ size alloc free _ <<<"$(zpool list -Hp tank)"
      # zfs used/avail of the pool root = what can actually be stored (slop/
      # reservations already subtracted) — the human-honest denominator.
      read -r _ used avail <<<"$(zfs list -Hp -o name,used,avail tank)"
      {
        printf '{\n'
        printf '  "schema": "tank-hubstats/v1",\n'
        printf '  "collected_at": "%s",\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
        printf '  "host": "nas",\n'
        printf '  "uptime_s": %s,\n' "$(cut -d. -f1 /proc/uptime)"
        printf '  "pool": {"size_b": %s, "alloc_b": %s, "free_b": %s},\n' "$size" "$alloc" "$free"
        printf '  "root": {"used_b": %s, "avail_b": %s},\n' "$used" "$avail"
        printf '  "datasets": ['
        first=1
        while IFS=$'\t' read -r name dused; do
          [ "$name" = tank ] && continue
          [ "$first" -eq 1 ] || printf ', '
          first=0
          printf '{"name": "%s", "used_b": %s}' "''${name#tank/}" "$dused"
        done <<<"$(zfs list -Hp -o name,used -r tank)"
        printf ']\n'
        printf '}\n'
      } >"$dir/.nas.json.tmp"
      mv "$dir/.nas.json.tmp" "$dir/nas.json"
    '';
  };

  systemd.timers.tank-hubstats = {
    description = "Periodic tank pool usage snapshot (hub storage card)";
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnBootSec = "3min";
      OnUnitActiveSec = "5min";
      AccuracySec = "30s";
    };
  };
}
