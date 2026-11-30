{ lib, pkgs, ... }:
# Server-side PREVIEW generation for Nextcloud — the laptop-fleet thumbnail feature
# (ADR-0036). The fleet (nixsurfer; later meglaptop) mounts Nextcloud on-demand over rclone
# and shows GNOME thumbnails from the SERVER's rendered previews instead of downloading
# originals. This unit is the declarative half: it turns previews on and enumerates the
# providers we want. The ffmpeg BINARY the video provider needs ships in the store-built
# image (nixpkgs ffmpeg-headless — app/nextcloud/image.nix, ADR-0075); image previews use
# the bundled imagick.
#
# ON-DEMAND, deliberately: NO previewgenerator app, NO scheduled pre-generation. Nextcloud
# renders a preview the first time the preview endpoint is requested (the laptop browsing a
# folder IS the trigger) and caches it — so only files someone actually opens are ever
# computed/stored (no 1am render of thumbnails nobody sees). Scope is images + video ONLY:
# no PDF (no ghostscript) and no office (no libreoffice) — those binaries are deliberately
# absent from the image.
#
# Pattern + failure posture mirror nextcloud-users.nix / recording-ingest.nix: a oneshot
# that waits for an INSTALLED Nextcloud then RE-ASSERTS on every switch under `set -e`, so a
# broken converge fails activation and the deploy loop rolls back. The container-not-running
# guard makes a disabled/booting pod converge on the NEXT switch instead of failing this one.
let
  occ = "${pkgs.docker}/bin/docker exec -u 33 nextcloud-app php occ";
  waitReady = import ./nextcloud-ready.nix { inherit pkgs occ; unit = "nextcloud-previews"; };

  # enabledPreviewProviders REPLACES Nextcloud's default list, so EVERY wanted provider must
  # be enumerated. Images (imagick/GD) + Movie (ffmpeg) + the harmless text ones. NO PDF
  # (OC\Preview\PDF needs ghostscript) and NO MS office (OC\Preview\Office needs libreoffice).
  # OpenDocument needs neither — OC\Preview\OpenDocument reads the thumbnail the file carries
  # inside it (read on 35.0.3) — and stays out with the rest: Daniel, 2026-11-30, "i dont need
  # the previews" ([[nextcloud-previews]]).
  providers = [
    "OC\\Preview\\PNG"
    "OC\\Preview\\JPEG"
    "OC\\Preview\\GIF"
    "OC\\Preview\\BMP"
    "OC\\Preview\\XBitmap"
    "OC\\Preview\\WebP"
    "OC\\Preview\\HEIC"    # imagick-with-HEIF; harmless no-op if the build lacks the delegate
    "OC\\Preview\\Movie"   # the video provider — shells out to the baked-in ffmpeg
    "OC\\Preview\\TXT"
    "OC\\Preview\\MarkDown"
  ];

  # Rebuild the indexed array from scratch (delete, then set 0..N) so SHRINKING the list later
  # actually drops providers — `config:system:set <key> <i>` never deletes stale higher indices.
  # The delete is `|| true`: on the very first run the key is unset and delete would otherwise
  # error under `set -e` before any provider is written.
  setProviders = ''
    ${occ} config:system:delete enabledPreviewProviders || true
  '' + lib.concatStrings (lib.imap0 (i: cls: ''
    ${occ} config:system:set enabledPreviewProviders ${toString i} --value=${lib.escapeShellArg cls}
  '') providers);
in
{
  systemd.services.nextcloud-previews = {
    description = "Declarative Nextcloud preview providers (images + video, on-demand; ADR-0036)";
    wantedBy = [ "multi-user.target" ];
    after = [ "docker.service" "manamesh-pod-nextcloud.service" ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true; # changed module => changed unit => re-asserts on switch
    };
    script = ''
      set -euo pipefail
      # Pod disabled or down: converge on the next activation instead of failing this one
      # (a failed unit at switch time would trip the deploy loop's rollback).
      if [ "$(${pkgs.docker}/bin/docker inspect -f '{{.State.Running}}' nextcloud-app 2>/dev/null)" != true ]; then
        echo "nextcloud-app not running; skipping (re-runs on next switch/boot)"
        exit 0
      fi
      # Wait for a READY Nextcloud — the shared predicate + defer posture of every nextcloud
      # reconciler (hosts/msa2/nextcloud-ready.nix): installed AND out of maintenance AND no DB
      # upgrade pending, 600 s, and past the budget a DEFER with exit 0 — never a failed unit at
      # switch time ([[nextcloud-upgrade-rollback-door]]; this unit carried the same
      # `installed == true` loop that opened the 2026-08-17 door).
${waitReady}

      # Previews on (default true; asserted explicitly so a future global flip is visible here).
      ${occ} config:system:set enable_previews --type=boolean --value=true
      # The provider set (images + video; rebuilt from scratch each run).
      ${setProviders}
      # Cap a single render's dimensions => bounds both the on-demand work and the cache-file
      # size (previews land on the NAS data dir). 2048 halves Nextcloud's 4096 default; the
      # fleet only needs ~256, but the web UI shares this instance, so keep a sane middle.
      ${occ} config:system:set preview_max_x --value=2048
      ${occ} config:system:set preview_max_y --value=2048

      echo "nextcloud preview providers converged (images + video, on-demand)"
    '';
  };
}
