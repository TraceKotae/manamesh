# hosts/msa2/nextcloud-ring.nix — a file written into a Nextcloud storage behind Nextcloud's back shows
# up in Daniel's synced folder by itself (ADR-0094; the front door is app/nextcloud/README.md, The rings).
#
# Things other than Nextcloud write into some of its Local storages, so Nextcloud's index never learns
# of the file and no ETag changes. `filesystem_check_changes 1` re-checks a folder only when a client
# LISTS it, and Daniel's desktop client never does: it polls the root's ETag every ~30 s and walks down
# only when that changed [measured 2026-10-18: 45 polls over a clip that stayed missing from the index
# for 14 min; one shallow scan of its folder, and the client fetched it 6 s later].
#
# ONE MOLD, ONE INSTANCE PER STORAGE (manamesh.nextcloudRing.storages, the entries at the bottom):
#   THE RING — a writer's own event on msa2 starts nextcloud-ring-<storage>: a file it writes when it
#     changed the storage (ringFiles, PathModified); an entry created, removed or renamed in a folder it
#     writes into (ringDirs, PathChanged — on the tank too, since msa2's writers go through msa2's own
#     NFS client and its kernel raises the event, the mechanism recording-ingest.path proved); or a
#     writer that is a unit on msa2 finishing (ringAfter). A writer on nas itself raises nothing on
#     msa2: its changes wait for the backstop.
#   THE WALK (./nextcloud-ring-script.nix) — every folder under the storage's root whose mtime moved
#     since the last walk that finished is shallow-scanned, parents first, which also propagates the
#     ETags up to the storage's root, the thing the client polls; never a folder under skipDirs, a
#     writer's scratch. A walk with nothing changed touches neither Nextcloud nor the files.
#   THE BACKSTOP — a timer, 15 min after the last run of any kind ended: a ring dropped while a walk
#     ran, a deferred walk, a write nothing rang for.
#   THE WITNESS — each ring's own state file, written by ExecStopPost on every run whatever the walk
#     did, and judged, every storage's together, by ONE Gatus row, services_nextcloud-ring (Daniel,
#     2026-11-15: "one place is preferred"), through ./nextcloud-ring-check. Bounded, because the row
#     pages on its first red push: a ring still failing 20 min later, a Nextcloud or tank that could not
#     be told for two hours, no run for an hour.
# Every branch of the walk and the record runs at build against a stub docker, and each record it
# writes is read back by the check that judges it (checks.nextcloud-ring-tests); the check's own
# verdicts are checks.nextcloud-ring-check-tests.
#
# EVERY PATH UNIT IS LATE: DefaultDependencies=false, pulled in by multi-user.target, the shutdown edges
# put back, ordered after the mounts its paths need. A ring path on the tank would otherwise close the
# boot cycle ./recording-ingest.nix records (path unit → tank.mount → netbird-mesh → basic.target →
# paths.target → path unit), which systemd breaks by deleting a job, silently — so the safe shape is
# the only shape, and a storage added later cannot get it wrong. The price is recording-ingest's too:
# msa2 booting while nas is away leaves a path unit on the tank failed until it is started again; its
# storage's backstop runs regardless, so its files arrive within a quarter hour meanwhile.
#
# A NEW STORAGE is one entry at the bottom: its root on msa2, its folder as Nextcloud names it for one
# user it is applicable to, and what rings it. The storages were made by hand with occ, so renaming one
# without its `ncPath` fails every scan, and the row says so after 20 min.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.nextcloudRing.storages;
  base = "/var/lib/nextcloud-ring";
  pi = "100.94.182.150"; # watchpi, Gatus :8080 on wt0; no DNS record on hosts -> by IP (the reporters' precedent)

  ringOf = name: s: import ./nextcloud-ring-script.nix {
    inherit pkgs name;
    inherit (s) root ncPath skipDirs;
    ringPaths = s.ringFiles ++ s.ringDirs;
    docker = "${pkgs.docker}/bin/docker";
    dir = "${base}/${name}";
  };

  check = pkgs.runCommand "nextcloud-ring-check" { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
    install -Dm755 ${./nextcloud-ring-check}/nextcloud_ring_check.py $out/bin/nextcloud-ring-check
    wrapProgram $out/bin/nextcloud-ring-check --prefix PATH : ${lib.makeBinPath [ pkgs.python3 ]}
  '';
  checkArgs = lib.concatMapStringsSep " " (n: lib.escapeShellArg "${n}=${cfg.${n}.stateFile}") (lib.attrNames cfg);

  # The scripts carry root and ring paths as bare shell words and ncPath inside double quotes.
  pathOk = spaces: p: builtins.match (if spaces then "/[A-Za-z0-9._/ -]*" else "/[A-Za-z0-9._/-]*") p != null;
  # A skipped folder is relative to root, one or more plain segments, never `..`.
  skipOk = d: builtins.match "[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*" d != null && !(lib.elem ".." (lib.splitString "/" d));
in
{
  options.manamesh.nextcloudRing.storages = lib.mkOption {
    description = "The Nextcloud storages written behind Nextcloud's back, one ring each (ADR-0094).";
    default = { };
    type = lib.types.attrsOf (lib.types.submodule ({ name, ... }: {
      options = {
        root = lib.mkOption {
          type = lib.types.str;
          description = "The storage's tree on msa2.";
        };
        ncPath = lib.mkOption {
          type = lib.types.str;
          description = "The same folder as Nextcloud names it, for one user the storage is applicable to.";
        };
        ringFiles = lib.mkOption {
          type = lib.types.listOf lib.types.str;
          default = [ ];
          description = "Files on msa2 a writer changes when it has changed the storage: a modification rings.";
        };
        ringDirs = lib.mkOption {
          type = lib.types.listOf lib.types.str;
          default = [ ];
          description = "Folders a writer on msa2 writes into: an entry created, removed or renamed there rings.";
        };
        ringAfter = lib.mkOption {
          type = lib.types.listOf lib.types.str;
          default = [ ];
          description = "Units on msa2 that write the storage: each run of one rings the walk once it has finished.";
        };
        skipDirs = lib.mkOption {
          type = lib.types.listOf lib.types.str;
          default = [ ];
          description = "Folders under root, relative to it, the walk never enters: a writer's scratch.";
        };
        stateFile = lib.mkOption {
          type = lib.types.str;
          default = "${base}/${name}/state.json";
          readOnly = true;
          description = "The ring's record of its last run: written by its ExecStopPost, judged by the nextcloud-ring check.";
        };
      };
    }));
  };

  config = {
    assertions = lib.concatLists (lib.mapAttrsToList (name: s: [
      {
        assertion = builtins.match "[a-z0-9-]+" name != null;
        message = "nextcloud-ring: storage '${name}' — a name is [a-z0-9-]: it names the units and the row's verdicts";
      }
      {
        assertion = lib.all (pathOk false) ([ s.root ] ++ s.ringFiles ++ s.ringDirs);
        message = "nextcloud-ring ${name}: root, ringFiles and ringDirs are carried as bare shell words — absolute, no spaces or shell characters";
      }
      {
        assertion = lib.all skipOk s.skipDirs;
        message = "nextcloud-ring ${name}: skipDirs are folders relative to root — plain segments, never absolute, never ..";
      }
      {
        assertion = lib.all (u: builtins.match "[A-Za-z0-9@._-]+\\.service" u != null) s.ringAfter;
        message = "nextcloud-ring ${name}: ringAfter names services (foo.service)";
      }
      {
        assertion = pathOk true s.ncPath;
        message = "nextcloud-ring ${name}: ncPath is carried inside double quotes — absolute, no shell characters";
      }
    ]) cfg);

    manamesh.nextcloudRing.storages = {
      # ComfyUI's renders (ADR-0088). The pod's supervisor appends a receipt the moment a prompt leaves
      # ComfyUI's queue (≤ 2 s, its queue poll) and when a session ends — on msa2's own disk, and the
      # engine keeps no network (app/imagegen/supervisor/records.py; the dir is declared in
      # services.nix). The /Imagegen storage is daniel's alone, made by hand (app/imagegen/README.md,
      # The pictures in Nextcloud).
      imagegen = {
        root = "/tank/imagegen";
        ncPath = "/daniel/files/Imagegen";
        ringFiles = [ "/var/lib/imagegen/state/receipts.jsonl" ];
      };

      # The media library on the tank. Its writers on msa2 are YTPTube (a download lands in its target
      # folder by rename from .ytptube-tmp/, the same dataset on purpose, then its .nfo, .info.json and
      # thumbnail), tts (the daily briefing and audiobooks, renamed into place from a `.part` beside
      # them — Nextcloud's scanner skips *.part), ytqueue-prune, ytqueue-automove (a video YTPTube
      # left in the root, renamed into Youtube/ — both folders watched), and files dropped on the host; each
      # lands in one of these folders, and the watch rings through msa2's NFS client. YTPTube's
      # scratch is never walked: what is in it is half-written. nas's own tmpfiles ages briefings out,
      # which no event on msa2 can hear — the backstop has those. admin and daniel see the storage.
      media = {
        root = "/tank/media";
        ncPath = "/daniel/files/Media";
        ringDirs = map (d: "/tank/media" + d) [ "" "/Youtube" "/Movies" "/audiobooks" "/briefings" ];
        skipDirs = [ ".ytptube-tmp" ];
      };

      # The edgewalk CI build archive, on msa2's own disk (ADR-0047). The Kestra subflow
      # edgewalk-archive-one writes a pipeline's binaries straight into its folder over a minute or two,
      # then, once its end-state check has found every one, writes this file through its /ring mount
      # (app/kestra/compose.yaml) — so the folder rings once, whole. The daily retention prune rings by
      # finishing. daniel's alone.
      edgewalk-ci = {
        root = "/var/lib/edgewalk-ci";
        ncPath = "/daniel/files/Edgewalk CI";
        ringFiles = [ "/var/lib/edgewalk-ci-ring/archived" ];
        ringAfter = [ "edgewalk-ci-retention.service" ];
      };

      # The craig exporter's cooks on the tank, mounted at /recordings/craig-recordings. Every writer
      # ends in recording-ingest: a cook's .poke starts it, its timer runs it every 15 min, and it
      # deletes each session folder once its branch is pushed — so it rings by finishing, and a cook
      # it ingested at once never shows up at all. Daniel's desktop client does not sync this storage
      # (its selective sync leaves recordings/ out); it rings anyway, being cheap (Daniel, 2026-11-15).
      # admin and daniel see the storage.
      recordings = {
        root = "/tank/recordings/craig";
        ncPath = "/daniel/files/recordings/craig-recordings";
        ringAfter = [ "recording-ingest.service" ];
      };
    };

    systemd.services = lib.mapAttrs'
      (name: s: lib.nameValuePair "nextcloud-ring-${name}" {
        description = "Tell Nextcloud about the folders that changed under ${s.root} (ADR-0094)";
        # ringAfter: a run of the writer pulls this in, and it starts once the writer has finished,
        # however it ended. A writer that runs while a walk is going joins that walk (systemd merges
        # the start), and its changes wait for the backstop.
        wantedBy = s.ringAfter;
        after = [ "docker.service" ] ++ s.ringAfter;
        serviceConfig = {
          Type = "oneshot";
          StateDirectory = "nextcloud-ring/${name}";
          ExecStart = "${(ringOf name s).walk}";
          ExecStopPost = "${(ringOf name s).record}";
          # The readiness wait is 600 s and each scan a second: past this, a hung occ is killed, and
          # ExecStopPost writes the kill down as a failure.
          TimeoutStartSec = "20min";
        };
      })
      cfg // {
      nextcloud-ring-reporter = {
        description = "Push every Nextcloud ring's health to Gatus on watchpi (ADR-0094)";
        after = [ "network-online.target" ];
        wants = [ "network-online.target" ];
        path = [ pkgs.curl pkgs.coreutils ];
        serviceConfig.Type = "oneshot";
        script = ''
          set -uo pipefail
          tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
          # The exit status is read, not just the output (the gpu-hold-reporter rule): a checker that
          # crashes prints nothing, and silence must never push green.
          if err="$(${check}/bin/nextcloud-ring-check ${checkArgs} 2>/dev/null)"; then
            if [ -z "$err" ]; then ok=true; else ok=false; fi
          else
            ok=false; err="checker-crashed"
          fi
          # Best-effort: a push that does not arrive is caught by the row's heartbeat (the dead-man's
          # switch), so swallow curl errors and NEVER fail this unit.
          curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
            "http://${pi}:8080/api/v1/endpoints/services_nextcloud-ring/external?success=$ok&error=$err" \
            >/dev/null 2>&1 || true
        '';
      };
    };

    # A ring FILE is PathModified, not PathChanged: it fires on the write as well as the close, so it
    # does not lean on the writer closing the file — agenda-stats.nix records what a writer that never
    # closes does to PathChanged. A ring FOLDER is PathChanged: an entry created, removed, renamed or
    # closed after writing, but not every write into a file still being written, which would ring on
    # each block of a download. Late, every one (the header).
    systemd.paths = lib.mapAttrs'
      (name: s: lib.nameValuePair "nextcloud-ring-${name}" {
        description = "Ring the Nextcloud walk of ${s.root} when its writer says it changed it (ADR-0094)";
        wantedBy = [ "multi-user.target" ];
        unitConfig = {
          DefaultDependencies = false;
          RequiresMountsFor = s.ringFiles ++ s.ringDirs;
          Conflicts = [ "shutdown.target" ];
          Before = [ "shutdown.target" ];
          After = [ "sysinit.target" ];
        };
        pathConfig = {
          PathModified = s.ringFiles;
          PathChanged = s.ringDirs;
          Unit = "nextcloud-ring-${name}.service";
        };
      })
      (lib.filterAttrs (_: s: s.ringFiles ++ s.ringDirs != [ ]) cfg);

    systemd.timers = lib.mapAttrs'
      (name: s: lib.nameValuePair "nextcloud-ring-${name}" {
        description = "Backstop for the Nextcloud ring of ${s.root}";
        wantedBy = [ "timers.target" ];
        timerConfig = {
          # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47
          # lesson); then 15 min after the last run of any kind ended.
          OnActiveSec = "2min";
          OnUnitInactiveSec = "15min";
          RandomizedDelaySec = "30s";
        };
      })
      cfg // {
      nextcloud-ring-reporter = {
        wantedBy = [ "timers.target" ];
        # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson).
        timerConfig = {
          OnActiveSec = "4min";
          OnUnitActiveSec = "5min";
          RandomizedDelaySec = "20s";
        };
      };
    };
  };
}
