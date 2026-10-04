# app/silverbullet/git-lfs.nix — git-lfs as ONE statically linked file, bound read-only into the pod's
# setup and server seats at /usr/local/bin/git-lfs (compose.yaml; ADR-0091, amended 2026-10-04;
# [[silverbullet-git-lfs]]). The vendor's image has git and no git-lfs, so a space synced with a repo
# that keeps its PDFs in Git LFS would commit them raw and check them out as pointer text.
#
# ⭐ WHY A FILE BOUND IN, NOT A LAYER ON THE IMAGE (Daniel, 2026-10-04: "mount is ok"): a layered image
# takes over only `Env` from its base (ADR-0075 §Config overlay is Env-only), so the recipe would restate
# the vendor's config by hand — entrypoint, health check, port, working directory — and upstream changed
# that config at three of its last five minors (2.7 dropped the declared volume, 2.10 changed the
# entrypoint and the health check, 2.11 the entrypoint again; each release's config read from ghcr,
# 2026-10-04), every one a held press until someone restated it. The image's labels carry its version,
# commit and build time, so the gate's parity check and the press's drift hold would both have had to
# learn to skip labels first. Bound in, the image stays the vendor's verbatim (ADR-0091 decision 1) and
# the press moves it as before — imagegen's mold (ADR-0088 §3).
#
# ⭐ WHY STATIC: nixpkgs links git-lfs against the store's glibc, and the vendor's image is Alpine with no
# /nix/store — bound in alone that binary's interpreter does not exist and the kernel answers "not found".
# With cgo off it is one file that needs nothing around it, which is also how upstream ships git-lfs for
# Linux (v3.7.1's release binary names no interpreter either, read 2026-10-04). The check below is why a
# package-set move that links it dynamically again fails HERE, in every build that needs the file — the
# gate's and msa2's — and never as a pod whose git cannot find `lfs`.
#
# MOVES WITH nixpkgs on every press: the version is the package set's, and nothing here pins one. Not in
# cache.nixos.org in this shape, so the gate and msa2 compile it when the package set moves git-lfs or
# Go (about a minute on a workstation, the package's own tests included — they pass with cgo off).
#
# ⚠ THE NAME STAYS THE PACKAGE'S. A `pname` of its own renames the vendored-modules derivation too, and
# that one is fixed-output: under the package's name its output is the one cache.nixos.org already holds,
# under any other it is fetched again — and at this pin that fetch fails (`go: inconsistent vendoring`,
# measured 2026-10-04 with a `-static` name).
{ pkgs }:
pkgs.git-lfs.overrideAttrs (old: {
  env = (old.env or { }) // { CGO_ENABLED = "0"; };

  # A guarded read: a readelf that could not look is a failure, never "no interpreter".
  postInstallCheck = (old.postInstallCheck or "") + ''
    headers=$(readelf --program-headers --wide "$out/bin/git-lfs")
    case "$headers" in
      *LOAD*) ;;
      *) echo "app/silverbullet/git-lfs.nix: the program headers could not be read" >&2; exit 1 ;;
    esac
    case "$headers" in
      *INTERP*)
        echo "app/silverbullet/git-lfs.nix: the binary names an interpreter, so it is dynamically linked and cannot run inside the vendor's image, which holds no /nix/store" >&2
        exit 1 ;;
    esac
  '';
})
