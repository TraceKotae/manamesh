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
    path = [ config.boot.zfs.package pkgs.coreutils pkgs.jq ];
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
      # This host's GitOps position (modules/deploy-pull.nix state files) rides the
      # same file, so the hub can show fleet convergence ([[hub-fleet-convergence]]).
      # Absent file = null (fresh host, or debt cleared) — never an empty string.
      state=/var/lib/manamesh/state
      sha() { s=$(cat "$state/$1" 2>/dev/null) && [ -n "$s" ] && printf '"%s"' "$s" || printf 'null'; }
      since=$(cat "$state/staged_since" 2>/dev/null || true)
      case $since in (""|*[!0-9]*) since=null ;; esac
      # estate-gc's receipt rides the same file (ADR-0079): written as ONE line of
      # JSON exactly so it can embed here verbatim; absent (never ran) = null.
      gc=$(cat /var/lib/estate-gc/receipt.json 2>/dev/null) || gc=null
      [ -n "$gc" ] || gc=null
      {
        printf '{\n'
        printf '  "schema": "tank-hubstats/v2",\n'
        printf '  "collected_at": "%s",\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
        printf '  "host": "nas",\n'
        printf '  "uptime_s": %s,\n' "$(cut -d. -f1 /proc/uptime)"
        printf '  "pool": {"size_b": %s, "alloc_b": %s, "free_b": %s},\n' "$size" "$alloc" "$free"
        printf '  "root": {"used_b": %s, "avail_b": %s},\n' "$used" "$avail"
        printf '  "deploy": {"applied": %s, "staged": %s, "staged_since": %s, "quarantined": %s},\n' \
          "$(sha applied)" "$(sha staged)" "$since" "$(sha quarantined)"
        printf '  "gc": %s,\n' "$gc"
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

      # The firewall as netfilter holds it (ADR-0068 #9): the filter table's rules, both
      # families, raw — msa2's lan-accept-reporter reads them off the same mount and walks
      # them with the gate's rule, from a file of their own so the hub's payload stays what
      # it was. The iptables the firewall itself runs: another backend's tables would read
      # empty. A table that could not be read is null, never an empty list (the Pis' shape).
      fw4=$(${config.networking.firewall.package}/bin/iptables -w -S | jq -Rsc 'split("\n") | map(select(length > 0))') || fw4=""
      fw6=$(${config.networking.firewall.package}/bin/ip6tables -w -S | jq -Rsc 'split("\n") | map(select(length > 0))') || fw6=""
      {
        printf '{"schema": "lan-filter/v1", "collected_at": "%s", "host": "nas",\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
        printf ' "filter_v4": %s,\n "filter_v6": %s}\n' "''${fw4:-null}" "''${fw6:-null}"
      } >"$dir/.nas-filter.json.tmp"
      mv "$dir/.nas-filter.json.tmp" "$dir/nas-filter.json"
    '';
  };

  # The look at the network gear's doors from 25 (modules/gear-doors.nix, LAN #21), written beside
  # nas-filter.json on the tank msa2 reads it from — and only while the tank is there to write on.
  manamesh.gearDoors = {
    enable = true;
    output = "/tank/.hubstats/nas-gear-doors.json";
  };
  systemd.services.gear-doors.unitConfig.ConditionPathIsMountPoint = "/tank";

  # What the row mesh_relays reads of this box — its lookup and its agent's relay
  # (estate-lib's mesh-relay-facts.nix, [[own-resolver-nas-kopia]]) — written beside nas-filter.json on
  # the tank msa2 reads it from, and only while the tank is there to write on.
  manamesh.meshRelayFacts = {
    enable = true;
    output = "/tank/.hubstats/nas-mesh-relays.json";
  };
  systemd.services.mesh-relay-facts.unitConfig.ConditionPathIsMountPoint = "/tank";

  systemd.timers.tank-hubstats = {
    description = "Periodic tank pool usage snapshot (hub storage card)";
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnBootSec = "3min";
      OnUnitActiveSec = "5min";
      AccuracySec = "30s";
    };
  };

  # A deploy verdict republishes promptly: on the 5-min timer alone, a convergence
  # row would sit on the wall for minutes after this host already switched — the
  # rows must clear as hosts converge ([[hub-fleet-convergence]]). The path unit
  # fires the collector on the files deploy-apply writes its verdict to (systemd
  # watches the nearest existing parent until a file appears, so absent files are
  # fine). The timer stays as the freshness floor while nothing deploys.
  systemd.paths.tank-hubstats = {
    description = "Republish tank hubstats on a deploy verdict (fleet convergence)";
    wantedBy = [ "paths.target" ];
    pathConfig.PathChanged = [
      "/var/lib/manamesh/state/applied"
      "/var/lib/manamesh/state/staged"
      "/var/lib/manamesh/state/quarantined"
    ];
  };
}
