{ config, pkgs, ... }:
# recording-ingest — the share→GitLab staging engine (Phase 8 item 2 / P2.4,
# docs/plan-phase8-recording-pipeline.md decision #4/#6).
#
# Scans the craig exporter's archive tree (/tank/recordings/craig/<guild>/
# <channel>/<YYYY-MM-DD>_<id>/), routes each completed session folder by
# CHANNEL-NAME SUBSTRING (avernus → descent-into-avernus-recordings, pirate →
# pirate-campaign-recordings, anything else → meeting-minutes), pushes it as a
# `session/<date>_<id>` branch into the campaign repo (audio via LFS), and —
# only after the branch is VERIFIED on the remote — deletes the share folder.
# That delete is the staging reclassification: /tank/recordings is a WINDOW,
# the campaign repos (on /tank/gitlab, existing Kopia coverage) are the durable
# home. A folder that lingers on the Nextcloud share IS the stuck-state alarm.
#
# The push is the pipeline trigger (the campaign repo's stub includes
# ci/recording-pipeline.yml from the mirror; inert until P3 lands the real
# template — branches queue, P3.3 catches up).
#
# Host-side like gitlab-mirror.nix and for the same reasons: Craig stays Craig
# (routing-map changes never touch the craig pod), msa2 already holds the
# GitLab reach (srv_acc_gitlab), and a HAND-DROPPED folder on the Nextcloud
# mount (craig/manual/<channel-hint>/<date>_<id>/) ingests exactly like a cook.
# Craig's cooks arrive by atomic mv (folder appearance = complete), but manual
# drops trickle in over WebDAV — the quiescence gate (newest mtime > 10 min)
# covers both.
#
# The POKE ([[recording-pipeline-pokes]], ADR-0027 amendment 2026-08-27): the
# exporter drops a `.complete` marker INSIDE the tmpdir before its atomic rename
# (so the marker arrives with the folder, never before it) and then writes the
# share-root flag `/tank/recordings/craig/.poke`; the path unit below watches that
# flag through the NFS client mount msa2 and the exporter container share (same
# kernel, so the client VFS raises the inotify event) and starts this service at
# once. A marker-bearing folder skips the 10-min wait — it is whole by
# construction. The manual door never carries a marker and still settles; the
# timer (15 min since the relax) stays as the fallback. The flag's CONTENT is never read: a poke
# carries zero capability (modules/deploy-poke.nix), the tick re-walks the whole
# share exactly as before. ⚠ Proven by firing once, on purpose, after landing —
# a path unit reads `active (waiting)` whether or not it can ever fire (the
# symlink lesson, [[pi-kernel-lag-visibility]]); the boot-time risk is the share
# automount not yet mounted when the watch is armed, which RequiresMountsFor= orders away.
#
# Idempotence: remote branch exists ⇒ the push landed ⇒ delete the folder and
# move on. A crash between push and delete re-enters there. A re-export under
# the SAME id after its branch exists is silently dropped (manual case: delete
# the remote branch to re-ingest). Clone/push failures are transient — retry
# next tick, the folder stays. No state file: the share tree + the remote refs
# ARE the state.
{
  # The campaigns-group bot token (api + write_repository, Maintainer; minted
  # P2.2, renewal ~2027-06 — see docs/runbook-phase8-campaigns.md). Shared by
  # this unit and nothing else host-side; pipeline jobs use the group CI var.
  sops.secrets."gitlab_campaigns_token".sopsFile = ../../app/gitlab/secrets.yaml;

  systemd.services.recording-ingest = {
    description = "Ingest cooked recordings from /tank/recordings into campaign repos (session/* branches)";
    path = [ pkgs.git pkgs.git-lfs pkgs.coreutils pkgs.findutils pkgs.gnugrep ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -euo pipefail
      share=/tank/recordings/craig
      workroot=/var/lib/recording-ingest
      url_base=https://gitlab.manamesh.org/campaigns
      helper='!f() { echo username=oauth2; echo "password=$(cat ${config.sops.secrets.gitlab_campaigns_token.path})"; }; f'

      # NFS automount guard (mesh-gated like every /tank consumer): a nas-down
      # tick is a clean no-op, never a hang or a failure.
      timeout 10 ls "$share" >/dev/null 2>&1 || { echo "share unavailable, skipping tick"; exit 0; }

      now=$(date +%s)

      # One session, fully isolated: any failure returns 1 and the TICK
      # continues with the next folder (P2.4b — a single bad session used to
      # abort the whole tick under set -e: the avernus whitelist-.gitignore
      # 'nothing to commit' incident, 2026-06-12).
      ingest_one() {
        local dir=$1 session=$2 channel=$3 repo=$4
        local url=$url_base/$repo.git branch=session/$session work ok=0

        # Idempotence short-circuit (also the crash-between-push-and-delete heal).
        if git -c credential.helper="$helper" ls-remote --exit-code "$url" "refs/heads/$branch" >/dev/null 2>&1; then
          echo "$branch already on $repo — removing share folder"
          rm -rf "$dir"
          return 0
        fi

        echo "ingesting $session (#$channel -> $repo)"
        work=$(mktemp -d "$workroot/work.XXXXXX")
        # Shallow + skip-smudge: we add audio, we never need historical LFS blobs.
        if GIT_LFS_SKIP_SMUDGE=1 git -c credential.helper="$helper" clone -q --depth 1 "$url" "$work/repo"; then
          git -C "$work/repo" lfs install --local >/dev/null
          git -C "$work/repo" checkout -q -b "$branch"
          mkdir -p "$work/repo/recordings/$session"
          cp -a "$dir"/. "$work/repo/recordings/$session/"
          # The exporter's marker is a share-side fact, not a recording: never an
          # (empty) LFS pointer in the campaign repo.
          rm -f "$work/repo/recordings/$session/.complete"
          git -C "$work/repo" add -A
          # Whitelist-.gitignore alarm: if nothing staged, the repo's ignore
          # rules ate the files — a repo-side bug, not a transient. Loud log;
          # the folder stays on the share (the visible stuck-state alarm).
          if [ -z "$(git -C "$work/repo" status --porcelain)" ]; then
            echo "ERROR: $repo staged NOTHING for $session — its .gitignore ignores recordings/ (fix the repo); folder kept"
            rm -rf "$work"
            return 1
          fi
          git -C "$work/repo" -c user.name="recording-ingest" -c user.email="ingest@msa2.manamesh.org" \
            commit -q -m "session $session: audio from #$channel (craig cook -> recordings/$session)"
          if git -C "$work/repo" -c credential.helper="$helper" push -q origin "$branch"; then
            ok=1
          else
            echo "push failed (transient) for $session — retrying next tick"
          fi
        else
          echo "clone failed (transient) for $repo — retrying next tick"
        fi
        rm -rf "$work"

        # Delete from the share ONLY after the remote VERIFIES the branch.
        if [ "$ok" = 1 ] && git -c credential.helper="$helper" ls-remote --exit-code "$url" "refs/heads/$branch" >/dev/null 2>&1; then
          rm -rf "$dir"
          echo "ingested + share folder removed: $session"
          return 0
        elif [ "$ok" = 1 ]; then
          echo "VERIFY FAILED for $session — share folder kept"
        fi
        return 1
      }

      failures=0
      # NUL-safe walk; depth 3 = craig/<guild>/<channel>/<session>
      while IFS= read -r -d "" dir; do
        session=$(basename "$dir")
        channel=$(basename "$(dirname "$dir")")

        # Only <YYYY-MM-DD>_<id> folders are sessions; anything else is noise.
        case "$session" in
          [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]_?*) ;;
          *) echo "skip (not a session folder): $dir"; continue ;;
        esac

        # A cook the exporter finished carries `.complete` (header): whole by
        # construction, ingest now. Otherwise quiescence: newest file mtime must
        # be >10 min old — manual WebDAV drops trickle and wait out a tick or two.
        if [ -e "$dir/.complete" ]; then
          echo "complete marker: $session — ingesting without the settle wait"
        else
          # errexit-ok: a folder find cannot read should end the run loudly; empty is the empty folder, skipped below
          newest=$(find "$dir" -type f -printf "%T@\n" | sort -rn | head -1 | cut -d. -f1)
          if [ -z "$newest" ]; then echo "skip (empty): $dir"; continue; fi
          if [ $((now - newest)) -lt 600 ]; then echo "not quiescent yet: $session"; continue; fi
        fi

        # The routing map (plan decision #6; the old CHANNEL_CAMPAIGN_MAP as
        # substring rules, fallback included). Player audio now lands in the
        # `<campaign>-recordings` repos (ADR-0038 content/pipeline split); meetings
        # stay single-repo until ADR-0038 Stage 3.
        case "$channel" in
          *avernus*) repo=descent-into-avernus-recordings ;;
          *pirate*)  repo=pirate-campaign-recordings ;;
          *)         repo=meeting-minutes ;;
        esac

        ingest_one "$dir" "$session" "$channel" "$repo" || failures=$((failures + 1))
      done < <(find "$share" -mindepth 3 -maxdepth 3 -type d -print0)

      echo "ingest tick complete ($failures failure(s))"
      # Failures stay visible (journal + lingering folders) but never mark the
      # unit failed — the tick DID run; transients retry on the next one.
      exit 0
    '';
  };

  # The poke (header). PathChanged = IN_CLOSE_WRITE: the exporter writes the flag
  # with a real open/write/close (never a bare touch — the agenda-stats lesson in
  # reverse). RequiresMountsFor: the share is a mesh-gated automount; without the
  # ordering a boot could arm the watch on the bare /tank directory and sit
  # `active (waiting)` forever — the never-fires-and-looks-healthy shape.
  systemd.paths.recording-ingest = {
    description = "Ingest the moment the exporter finishes a cook (share-root flag)";
    # ⭐⭐ NOT paths.target (2026-09-01). An early-activation path unit carries an
    # implicit Before=paths.target, and this one is ordered after a MESH-GATED mount —
    # which closes a boot ordering cycle: this unit → tank.mount → netbird-mesh →
    # basic.target → paths.target → this unit. systemd breaks a cycle by DELETING an
    # arbitrary job, a different victim each transaction, silently: the 2026-08-30 boot
    # deleted THIS unit's start (a later transaction happened to re-pull it); the
    # 2026-09-01 boot deleted NETBIRD-MESH's start instead, which dropped tank.mount and
    # both of its Requires-consumers — container@jellyfin red on its Gatus row, this
    # watch dark with nothing watching it, and not one journal line for any of them. The
    # same loop's stop side deleted both tank umount jobs at the 08-30 shutdown.
    # DefaultDependencies=false removes the Before=paths.target edge (the loop's close);
    # multi-user.target pulls the same start, late, behind the mount chain it Requires.
    wantedBy = [ "multi-user.target" ];
    unitConfig = {
      DefaultDependencies = false;
      # Stays — see above: without the mount ordering, a boot arms the watch on the bare
      # /tank autofs dir and sits active-waiting forever (the never-fires shape).
      RequiresMountsFor = "/tank/recordings/craig";
      # DefaultDependencies=false also dropped the standard shutdown behavior; put back
      # exactly the two edges that stop this watch BEFORE the mounts unwind.
      Conflicts = [ "shutdown.target" ];
      Before = [ "shutdown.target" ];
      After = [ "sysinit.target" ];
    };
    pathConfig = {
      PathChanged = "/tank/recordings/craig/.poke";
      Unit = "recording-ingest.service";
    };
  };

  # The path unit is the responsiveness; this is the fallback for the manual door
  # and for a lost inotify watch. Relaxed 5 -> 15 min on 2026-08-27 after the poke
  # was proven on real recordings AND drilled suppressed (the timer collected a
  # marked cook without the settle wait; [[recording-pokes-relax-fallbacks]]). The
  # manual door's bound is therefore 10 min quiet + ≤15 min; the wall's ingest cell
  # glides to this timer's next fire, so the wait is honest at whatever length.
  systemd.timers.recording-ingest = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      # OnActiveSec (NOT OnBootSec): never fire into a mid-switch window — the
      # gitlab-mirror #47 lesson, same shape.
      OnActiveSec = "3min";
      OnUnitActiveSec = "15min";
      RandomizedDelaySec = "30s";
    };
  };

  # Transient clone+LFS staging on the NVMe (a session copy is a few GB for
  # the minutes of one tick). 0750 root: nothing else reads it.
  systemd.tmpfiles.rules = [ "d /var/lib/recording-ingest 0750 root root -" ];
}
