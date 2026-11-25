# hosts/msa2/ytqueue-automove.nix — a video YTPTube wrote to the media root moves into Youtube/
# (ADR-0042, amended 2026-11-25; app/ytqueue/README.md, «A download that lands in the root»).
#
# A job with no folder, under a preset with none, lands in /tank/media itself: no Jellyfin library
# looks there and ytqueue-prune never reaches it. The pipeline preset now carries Youtube and is
# the default preset, so that takes a job choosing another preset and leaving its folder empty;
# this is the backstop Daniel asked for: every 15 minutes such a video moves into the target, with
# its thumbnail and sidecars, and Jellyfin is told. The script (ytqueue-automove/) moves only what
# YTPTube's own history says it wrote to the root, never overwrites, and marks each moved file's
# ctime, so its 60 days count from the move. checks.ytqueue-automove-tests fires its branches.
#
# Its failure signal: any refusal, a history it cannot read, or a move that fails exits 1, and
# the failed unit turns hosts_msa2 red through the health publisher's failed-units count; the
# journal says which file and why. A run with nothing to move prints nothing.
#
# Runs as root over the no_root_squash NFS mount, like ytqueue-prune: a rename keeps the files'
# owner and mode (33:33 0664).
{ config, pkgs, ... }:
let
  # Each set once, here: YTP_DOWNLOAD_PATH as the pod sees it and the host folder bound there
  # (app/ytqueue/compose.yaml), and the registry's one target (app/ytqueue/README.md), the folder
  # ytqueue-prune empties after 60 days (hosts/msa2/services.nix). checks.ytqueue-automove-tests
  # reds when compose or the prune stops agreeing with these.
  containerRoot = "/media";
  hostRoot = "/tank/media";
  dest = "Youtube";
in
{
  systemd.services.ytqueue-automove = {
    description = "Move videos YTPTube wrote to the media root into ${dest}/";
    unitConfig.RequiresMountsFor = hostRoot;
    serviceConfig.Type = "oneshot";
    path = [ pkgs.coreutils pkgs.curl ];
    environment = {
      YTQ_DB = "/var/lib/ytqueue/config/ytptube.db";
      YTQ_CONTAINER_ROOT = containerRoot;
      YTQ_HOST_ROOT = hostRoot;
      YTQ_DEST = dest;
    };
    script = ''
      rc=0
      moved=$(${pkgs.python3}/bin/python3 ${./ytqueue-automove/ytqueue_automove.py}) || rc=$?
      if [ -n "$moved" ]; then
        printf '%s\n' "$moved"
        # The prune's poke (ADR-0064): this run knows the library changed, so it says so rather
        # than waiting for the 07:20 rescan. The key goes to curl on stdin, never in its argv.
        if printf 'Authorization: MediaBrowser Token=%s\n' "$(cat ${config.sops.secrets."jellyfin_refresh_api_key".path})" \
          | curl -fsS -m 20 -X POST -H @- -o /dev/null https://jellyfin.manamesh.org/Library/Refresh; then
          echo "ytqueue-automove: poked Jellyfin to show what moved"
        else
          echo "ytqueue-automove: the Jellyfin poke failed - what moved shows after the 07:20 rescan" >&2
        fi
      fi
      exit "$rc"
    '';
  };

  systemd.timers.ytqueue-automove = {
    wantedBy = [ "timers.target" ];
    # OnActiveSec (NOT OnBootSec): never fire into a mid-switch window — the gitlab-mirror #47 lesson.
    timerConfig = {
      OnActiveSec = "5min";
      OnUnitActiveSec = "15min";
      RandomizedDelaySec = "30s";
    };
  };
}
