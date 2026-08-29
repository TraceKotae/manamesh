# modules/busybox-image.nix — the config-render toolbox, store-BUILT (ADR-0075
# streamLayeredImage, the app/whisper mold). Built by [[nginx-alpine-drv]]'s
# vendor-image sweep; replaces the `alpine:3.24` seats in app/livekit and app/matrix.
#
# WHY THIS SEAT IS NOT A pullImage RECIPE — the ladder's rung 1, asked and answered.
# Both seats do exactly one thing: `command: ["sh", "/render.sh"]` against a script
# mounted from the pod's own config/. They run no application, expose no port and hold
# no state — the vendor image was never anything but a shell. And both scripts already
# declared the contract in their own headers, long before this migration: livekit's says
# "busybox ip/awk/sed only", matrix's says "busybox sh/awk only".
#
# `[M] 2026-08-29` THIS IS A SMALLER CHANGE THAN IT LOOKS. alpine:3.24's core userspace
# IS busybox, at v1.37.0 — the exact version in this flake's pin — and inside the running
# image `sh`, `awk`, `sed` and `ip` all resolve to /bin/busybox. So the swap is busybox
# 1.37.0 -> busybox 1.37.0, differently built, not one userspace for another. All ten
# applets the two scripts use (sh awk sed ip seq sleep printf chown chmod mkdir) were
# verified present in the nixpkgs build before this file was written.
#
# WHAT IT BUYS, AND IT IS THE WHOLE POINT OF THE SWEEP. This is the only image in the
# estate's vendor set that needs no bump mechanism ever: its version is nixpkgs' at the
# flake.lock rev, so it moves on EVERY press with the rest of the package set. The four
# pullImage recipes beside it still need a human (or a future picker) to move a digest;
# this one is done. Where a seat is genuinely just a toolbox, lane 2's store-BUILT half
# is strictly better than its pullImage half — that is the reusable lesson here.
#
# The tag is content-derived (omitted on purpose, per ADR-0075 and app/whisper/image.nix):
# the tag IS the pin, so a rebuilt busybox is a new ref, `docker load` of an unchanged one
# is a fast no-op, and the previous generation keeps the previous drv for rollback.
{ pkgs }:
pkgs.dockerTools.streamLayeredImage {
  name = "busybox";
  # tag: omitted on purpose — content-derived (ADR-0075).
  contents = [ pkgs.busybox ];
  config = {
    Env = [ "PATH=/bin" ];
    # Both callers override this with `command: ["sh", "/render.sh"]`; it is a sane
    # default so `docker run` on the image is debuggable rather than an error.
    Cmd = [ "/bin/sh" ];
  };
}
