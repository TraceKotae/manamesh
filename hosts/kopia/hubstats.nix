{ config, pkgs, ... }:
# hosts/kopia/hubstats.nix — serve this box's tank usage to msa2 (hub storage card).
#
# The hub needs the BACKUP pool's fill level, and no existing channel can carry
# it: the kopia server protocol hides its storage from clients (`repository
# status` over an API-server connection returns storage.type="" — verified
# 2026-08-01), the box shares no filesystem with msa2 (deliberately: the
# last-resort box depends on nothing, so no NFS here), and Gatus pushes carry
# verdicts, not payloads. So: a 5-min collector writes /run/hubstats/latest.json
# and a stdlib HTTP server serves that directory read-only on wt0:8731; msa2's
# hoststats polls it and caches the last answer. The cache is the point —
# designed for the box's future idle-shutdown sleep (ADR-0011 Phase 10): while
# it's off, the hub shows the cached numbers with their age instead of a hole,
# which is honest, because this disk only changes during the backup window.
#
# No secrets, no bearer: read-only, non-sensitive disk numbers; the mesh ACL
# (host_msa2 → host_kopia:8731, netbird/policies.tf) plus the wt0-only firewall
# is the entire auth story — the hub pod's own model.
let
  # SimpleHTTPRequestHandler logs every request to stderr; msa2 polls twice a
  # minute and this box's journal is backup forensics — keep it quiet.
  server = pkgs.writeText "hubstats-server.py" ''
    import functools
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer


    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass


    Handler.extensions_map[".json"] = "application/json"
    # 0.0.0.0 so the socket never races wt0's address assignment (the
    # kopia-server precedent); the firewall restricts reachability to wt0.
    ThreadingHTTPServer(
        ("0.0.0.0", 8731), functools.partial(Handler, directory="/run/hubstats")
    ).serve_forever()
  '';
in
{
  # The served directory. tmpfiles (not RuntimeDirectory): a oneshot's runtime
  # dir is torn down when the unit goes inactive, i.e. right after every run.
  systemd.tmpfiles.rules = [ "d /run/hubstats 0755 root root -" ];

  networking.firewall.interfaces.wt0.allowedTCPPorts = [ 8731 ];

  systemd.services.hubstats = {
    description = "Write tank pool usage to /run/hubstats/latest.json (hub storage card)";
    unitConfig.ConditionPathIsMountPoint = "/tank";
    path = [ config.boot.zfs.package pkgs.coreutils pkgs.jq ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -euo pipefail
      # zpool -Hp: name size alloc free ckpoint expandsz frag cap dedup health altroot
      read -r _ size alloc free _ <<<"$(zpool list -Hp tank)"
      read -r _ used avail <<<"$(zfs list -Hp -o name,used,avail tank)"
      read -r _ repo_used <<<"$(zfs list -Hp -o name,used tank/kopia)"
      # This host's GitOps position (modules/deploy-pull.nix state files) rides the
      # same file, so the hub can show fleet convergence ([[hub-fleet-convergence]]).
      # msa2's cache carries it across this box's sleep — a sleeping box's row logic
      # lives with the reader; here we only state what was true when awake.
      state=/var/lib/manamesh/state
      sha() { s=$(cat "$state/$1" 2>/dev/null) && [ -n "$s" ] && printf '"%s"' "$s" || printf 'null'; }
      since=$(cat "$state/staged_since" 2>/dev/null || true)
      case $since in (""|*[!0-9]*) since=null ;; esac
      # estate-gc's receipt rides the same file (ADR-0079): one line of JSON by
      # contract so it embeds verbatim; absent (never ran) = null. msa2's cache
      # carries it across this box's sleep like everything else here.
      gc=$(cat /var/lib/estate-gc/receipt.json 2>/dev/null) || gc=null
      [ -n "$gc" ] || gc=null
      {
        printf '{\n'
        printf '  "schema": "kopia-hubstats/v2",\n'
        printf '  "collected_at": "%s",\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
        printf '  "host": "kopia",\n'
        printf '  "uptime_s": %s,\n' "$(cut -d. -f1 /proc/uptime)"
        printf '  "pool": {"size_b": %s, "alloc_b": %s, "free_b": %s},\n' "$size" "$alloc" "$free"
        printf '  "root": {"used_b": %s, "avail_b": %s},\n' "$used" "$avail"
        printf '  "deploy": {"applied": %s, "staged": %s, "staged_since": %s, "quarantined": %s},\n' \
          "$(sha applied)" "$(sha staged)" "$since" "$(sha quarantined)"
        printf '  "gc": %s,\n' "$gc"
        printf '  "repo_used_b": %s\n' "$repo_used"
        printf '}\n'
      } >/run/hubstats/.latest.json.tmp
      mv /run/hubstats/.latest.json.tmp /run/hubstats/latest.json

      # The firewall as netfilter holds it (ADR-0068 #9): the filter table's rules, both
      # families, raw — msa2's lan-accept-reporter walks them with the gate's rule, served
      # here as a file of their own so the hub's payload stays what it was. The iptables
      # the firewall itself runs: another backend's tables would read empty. A table that
      # could not be read is null, never an empty list (the Pis' pihealth shape).
      fw4=$(${config.networking.firewall.package}/bin/iptables -w -S | jq -Rsc 'split("\n") | map(select(length > 0))') || fw4=""
      fw6=$(${config.networking.firewall.package}/bin/ip6tables -w -S | jq -Rsc 'split("\n") | map(select(length > 0))') || fw6=""
      {
        printf '{"schema": "lan-filter/v1", "collected_at": "%s", "host": "kopia",\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
        printf ' "filter_v4": %s,\n "filter_v6": %s}\n' "''${fw4:-null}" "''${fw6:-null}"
      } >/run/hubstats/.filter.json.tmp
      mv /run/hubstats/.filter.json.tmp /run/hubstats/filter.json
    '';
  };

  # The look at the network gear's doors from 27 (modules/gear-doors.nix, LAN #21), served beside
  # filter.json on wt0:8731, where msa2 reads it.
  manamesh.gearDoors = {
    enable = true;
    output = "/run/hubstats/gear-doors.json";
  };

  # What the row mesh_relays reads of this box — its lookup and its agent's relay
  # (estate-lib's mesh-relay-facts.nix, [[own-resolver-nas-kopia]]) — served beside filter.json on
  # wt0:8731, where msa2 reads it.
  manamesh.meshRelayFacts = {
    enable = true;
    output = "/run/hubstats/mesh-relays.json";
  };

  systemd.timers.hubstats = {
    description = "Periodic tank pool usage snapshot (hub storage card)";
    wantedBy = [ "timers.target" ];
    timerConfig = {
      # Fast first run: after the 02:55 RTC wake the file should exist before
      # msa2's first poll of the backup window.
      OnBootSec = "60s";
      OnUnitActiveSec = "5min";
      AccuracySec = "30s";
    };
  };

  # A deploy verdict republishes promptly — the nas twin's reasoning
  # ([[hub-fleet-convergence]]): rows must clear as hosts converge, and the 5-min
  # timer alone would leave them minutes stale. Watches the files deploy-apply
  # writes its verdict to; the timer stays as the freshness floor.
  systemd.paths.hubstats = {
    description = "Republish hubstats on a deploy verdict (fleet convergence)";
    wantedBy = [ "paths.target" ];
    pathConfig.PathChanged = [
      "/var/lib/manamesh/state/applied"
      "/var/lib/manamesh/state/staged"
      "/var/lib/manamesh/state/quarantined"
    ];
  };

  systemd.services.hubstats-server = {
    description = "Serve /run/hubstats read-only on wt0:8731 (hub storage card)";
    after = [ "network.target" ];
    wantedBy = [ "multi-user.target" ];
    serviceConfig = {
      ExecStart = "${pkgs.python3}/bin/python3 ${server}";
      Restart = "always";
      RestartSec = 5;
      # Least privilege: a static reader needs nothing but the socket + /run.
      DynamicUser = true;
      NoNewPrivileges = true;
      ProtectSystem = "strict";
      ProtectHome = true;
      PrivateTmp = true;
    };
  };
}
