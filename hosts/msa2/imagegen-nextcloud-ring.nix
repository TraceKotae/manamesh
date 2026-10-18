# hosts/msa2/imagegen-nextcloud-ring.nix — a render shows up in Daniel's Nextcloud by itself (ADR-0094,
# [[imagegen-nextcloud-ring]]).
#
# ComfyUI writes straight to the tank, behind Nextcloud's back, so Nextcloud's index never learns of a
# render and no ETag changes. The Imagegen storage's `filesystem_check_changes 1` re-checks a folder
# only when a client LISTS it, and Daniel's desktop client never does: it polls the root's ETag every
# ~30 s and walks down only when that changed [measured 2026-10-18: 45 polls over a clip that stayed
# missing from the index for 14 min; one shallow scan of its folder, and the client fetched it 6 s
# later].
#
# THE RING: the pod's supervisor appends a receipt the moment a prompt leaves ComfyUI's queue (≤ 2 s,
# its queue poll) and when a session ends. That file is on msa2's own disk — inotify cannot miss it
# — and the engine keeps no network. THE WALK (./imagegen-nextcloud-ring-script.nix): every folder
# of the storage whose mtime moved since the last walk that finished is shallow-scanned, parents
# first, which also propagates the ETags up to the storage's root, the thing the client polls. The
# timer is the backstop: a ring dropped while a walk ran, a deferred walk, a write nothing rang for.
# A walk with nothing changed touches neither Nextcloud nor the tank's files.
#
# THE WITNESS is the ring's own state file, written by ExecStopPost on every run whatever the walk
# did, and judged by the imagegen-lane row (hosts/msa2/imagegen-lane-check) — bounded, because that
# row pages on its first red push: a scan still failing 20 min later, a Nextcloud that could not be
# told for two hours, no run for an hour. Every branch runs at build against a stub docker, and each
# record it writes is read back by the lane check itself (checks.imagegen-nextcloud-ring-tests).
{ config, lib, pkgs, ... }:
let
  dir = "/var/lib/imagegen-nextcloud-ring";
  # The supervisor's file (app/imagegen/supervisor/records.py; the dir is declared in services.nix).
  receipts = "/var/lib/imagegen/state/receipts.jsonl";
  ring = import ./imagegen-nextcloud-ring-script.nix {
    inherit pkgs dir receipts;
    docker = "${pkgs.docker}/bin/docker";
    root = "/tank/imagegen";
    # The same folder as Nextcloud names it: the /Imagegen storage, daniel's alone, made by hand
    # (app/imagegen/README.md, The pictures in Nextcloud). Renaming the storage without this line
    # fails every scan, and the row says so after 20 min.
    ncPath = "/daniel/files/Imagegen";
  };
in
{
  options.manamesh.imagegen.nextcloudRing.stateFile = lib.mkOption {
    type = lib.types.str;
    default = "${dir}/state.json";
    readOnly = true;
    description = "The ring's record of its last run: written by its ExecStopPost, judged by the imagegen-lane check.";
  };

  config = {
    systemd.services.imagegen-nextcloud-ring = {
      description = "Tell Nextcloud about the folders ComfyUI changed on the tank (ADR-0094)";
      after = [ "docker.service" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "imagegen-nextcloud-ring";
        ExecStart = "${ring.walk}";
        ExecStopPost = "${ring.record}";
        # The readiness wait is 600 s and each scan a second: past this, a hung occ is killed, and
        # ExecStopPost writes the kill down as a failure.
        TimeoutStartSec = "20min";
      };
    };

    # PathModified, NOT PathChanged: it fires on the write as well as the close, so it does not lean
    # on the supervisor closing the file — records.py appends and closes today; agenda-stats.nix
    # records what a writer that never closes does to PathChanged. A local file, so no mount
    # ordering here — the cycle hosts/msa2/recording-ingest.nix documents needs a path unit ordered
    # after /tank.
    systemd.paths.imagegen-nextcloud-ring = {
      description = "Ring the Nextcloud walk when an imagegen prompt or session ends";
      wantedBy = [ "paths.target" ];
      pathConfig = {
        PathModified = receipts;
        Unit = "imagegen-nextcloud-ring.service";
      };
    };

    systemd.timers.imagegen-nextcloud-ring = {
      description = "Backstop for the imagegen Nextcloud ring";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47
        # lesson); then 15 min after the last run of either kind ended.
        OnActiveSec = "2min";
        OnUnitInactiveSec = "15min";
        RandomizedDelaySec = "30s";
      };
    };
  };
}
