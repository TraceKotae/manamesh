# app/nextcloud/image.nix — the Nextcloud app+cron image as a store artifact (ADR-0075;
# lane 2 per ADR-0080 and [[service-shape-migrate-nextcloud]]): the vendor's `<major>-fpm` image
# as a pullImage base plus a nix customisation layer for the two things the estate adds —
# ffmpeg (video previews, ADR-0036) and the ADR-0064 webhook mesh-delivery hook. This is
# the FIRST vendor-base + nix-layer body (ADR-0075 names three derivation bodies; whisper
# proved streamLayeredImage, the sweep proved pullImage, this one proves the third).
#
# ⭐ WHY LANE 2 WITH A NIX PATH PRESENT (Daniel, 2026-09-01 — the matrix grounds, third
# designation decided against a live nix path). At pickup the pin had MOVED: stable
# nixpkgs ships nextcloud34 = 34.0.3, exactly the running release, module first-class —
# the task's recorded blocker ("nixpkgs tops out at 32") had expired. Lane 2 is therefore
# a choice at parity, not a forced move: lane 1 meant a musl→glibc postgres dump/restore
# (the collation rule) plus a vendor-rsync-tree → module-store-layout translation on the
# estate's heaviest, most user-visible state, and the update axis is not a lane property
# ([[press-recipe-versions]]). The weighing is ADR-0080's residents amendment 2026-09-01.
#
# THE VERSION DOES NOT MOVE IN THIS MR. The base digest below is byte-identical to the
# retired Dockerfile's FROM (the gitlab/kokoro/sidecar precedent), so the cutover changes
# the MECHANISM only; the one deliberate delta is ffmpeg's provenance — Debian's apt build
# becomes nixpkgs' ffmpeg-headless, proven by a real video preview at cutover. Known at
# introduction: upstream has re-pushed 34-fpm since this digest (same 34.0.3 release,
# newer base build — update-guide.md §3); the bump is a follow-up MR, never a cutover rider.
#
# ⚠ THE WHOLE NON-ENV CONFIG IS RESTATED, not just Entrypoint/Cmd — a derived image
# inherits ONLY Env from its base (ADR-0075 §Config overlay is Env-only), and the first
# landing proved the fuller rule the hard way: the config below originally restated the
# two fields the pilot named, the base's `WorkingDir=/var/www/html` was silently dropped,
# and every host reconciler that runs `docker exec … php occ` (a RELATIVE path — previews,
# webhooks, users) died with "Could not open input file: occ" for its full 600 s wait
# while the front door served green — activation failed, deploy-pull rolled back and
# quarantined `093d015` (2026-09-01, the arc's second quarantine). Every field below is
# read from this very tar (2026-09-01), and the build is only correct when the final
# image's `.config | del(.Env)` equals the base's — verify that on any base bump.
# StopSignal matters too: SIGQUIT is php-fpm's graceful stop; docker's SIGTERM default
# is its immediate one. (The Env merge itself was verified the same way: 15 vendor vars
# merge through, PATH intact.)
#
# ⚠ The layer lands in /usr/local/bin (FIRST on the vendor PATH) and must NEVER create a
# top-level /bin: the base is usr-merged Debian, whose /bin is a SYMLINK to usr/bin, and a
# real /bin directory in an upper layer would replace the symlink and hide /bin/sh from
# every shebang in the image — the entrypoint's and the hook's included.
#
# ffmpeg-headless, not pkgs.ffmpeg — the whisper precedent: full ffmpeg drags gtk/
# gstreamer/pipewire for playback surfaces OC\Preview\Movie never touches; frame
# extraction is decode-only. Its version moves with the package set on every press.
#
# TO BUMP the base BY HAND (one major at a time — Nextcloud's rule; ci/nextcloud-upgrade-ticket.sh
# parks a skip, a downgrade and a trackedTag whose major disagrees with the pin's; README
# §Image pinning):
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name nextcloud \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name nextcloud-base --final-image-tag <X.Y.Z>-fpm-<first 12 hex>
#
# The final name/tag are not cosmetic: they land in the tarball's RepoTags and change the
# fixed-output hash (measured at the kokoro recipe, 2026-08-23).
#
# MOVED BY THE PRESS — within the major AND across it ([[press-recipe-versions]] part 2 and
# [[nextcloud-major-picker]], both 2026-09-03; the `let` below). The tracked tag is the
# major-bounded name `<N>-fpm`: inside the major the walker re-resolves it on every press
# (the postgres class), the version read from the image's own NEXTCLOUD_VERSION env; and
# `majors = "hop"` makes the press take `<N+1>-fpm` the moment it exists — the three pin
# lines and the trackedTag line rewritten together, the receipt naming the hop — so the
# next press walks inside the new major. One hop per press by construction (`pick_major`
# asks for N+1 only); an unreadable successor probe holds this recipe by name. The landing
# is the ladder's: the kopia pair taken before the reboot, `occ upgrade` at boot, the three
# reconcilers deferring until it is done ([[nextcloud-upgrade-rollback-door]]).
# `baseConfig = "restated"` is the other rider: the walker compares the old and new base
# config blobs minus Env and HOLDS on any drift (a major often changes them) — the
# alternative was the parity check redding the gate on the press's own MR, pausing every
# deploy for a one-recipe cause; restate the config below by hand and the next press hops.
# The label carries the version (`35.0.0-fpm-…`).
{ pkgs }:
let
  # The walker's contract lines (the header): a NAME tag (moved by a major hop), an env
  # route, the drift hold, the major-hop rider.
  trackedTag = "35-fpm";
  versionFrom = "env:NEXTCLOUD_VERSION";
  baseConfig = "restated";
  majors = "hop";

  base = pkgs.dockerTools.pullImage {
    imageName = "nextcloud";
    imageDigest = "sha256:2556e045d57fff50d2b50ddd160d2d0730e6d5b6f71c33b903d491baa8444f03";
    hash = "sha256-xtEnleHmUoEuyV/TId2kBpE/+aKWKAxMFvMm74kqKAs=";
    finalImageName = "nextcloud-base";
    finalImageTag = "35.0.2-fpm-2556e045d57f";
    os = "linux";
    arch = "amd64";
  };

  # What the estate adds, as one tree the image overlays at /: ffmpeg+ffprobe on the
  # vendor PATH, and the hook where run_path looks. The store mode IS the exec bit
  # (r-xr-xr-x), so the Dockerfile's chmod-or-silently-skipped hazard (run_path SKIPS a
  # non-executable hook with only a log line) is structurally gone.
  layer = pkgs.runCommand "nextcloud-manamesh-layer" { } ''
    mkdir -p $out/usr/local/bin $out/docker-entrypoint-hooks.d/before-starting
    ln -s ${pkgs.ffmpeg-headless}/bin/ffmpeg  $out/usr/local/bin/ffmpeg
    ln -s ${pkgs.ffmpeg-headless}/bin/ffprobe $out/usr/local/bin/ffprobe
    install -m 0755 ${./hooks/before-starting/10-webhook-local-address.sh} \
      $out/docker-entrypoint-hooks.d/before-starting/10-webhook-local-address.sh
  '';
in
pkgs.dockerTools.streamLayeredImage {
  name = "nextcloud";
  fromImage = base;
  # Exposed for checks.nextcloud-image-config-parity (flake.nix), which diffs the final
  # image's non-Env config against this very tar — the gate tooth for the rule above.
  passthru = { inherit base; };
  contents = [ layer ];
  config = {
    Entrypoint = [ "/entrypoint.sh" ];
    Cmd = [ "php-fpm" ];
    WorkingDir = "/var/www/html";        # occ's home — `docker exec … php occ` is relative
    StopSignal = "SIGQUIT";              # php-fpm graceful stop (SIGTERM = immediate)
    ExposedPorts = { "9000/tcp" = { }; };
    Volumes = { "/var/www/html" = { }; }; # masked by the bind in this pod; restated for parity
  };
}
