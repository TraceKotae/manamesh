# hosts/msa2/kestra-task-images.nix — the Kestra EXEC SANDBOX's task image loader
# ([[kestra-task-images-loaded]], ADR-0075's 2026-09-04 amendment): how a nix-built image
# reaches a rootless podman running INSIDE a container, with no registry and no pull.
#
# The rendezvous is the sandbox's own Docker-compat API socket. `exec` publishes it on a
# shared host dir (/var/lib/kestra/run, 0750 kestra-exec — app/kestra/compose.yaml), and
# the HOST's docker CLI drives it directly: `docker -H unix://…/podman.sock load` is the
# ci-images mold (hosts/msa2/ci-images.nix) at a different socket. Measured 2026-09-04
# against podman 5.8.4: the load names the image exactly as the derivation declares it
# (`localhost/kestra-task:exec` — no short-name normalisation to guess at), 3.4 s cold and
# 1.5 s warm for 240 MB, and a scratch flow then ran python, shell, TLS and DNS tasks on
# it with NO pull attempted.
#
# WHY A LOADER AT ALL — the limit that ended the digest era: Kestra's task runner cannot
# PULL a `tag@digest` reference (docker-java sends `…@sha256:latest`; app/kestra/task-images.nix
# has the measurement). So the sandbox must already hold every image a flow names, which
# it did only by cache accident until this unit. Now it holds it by declaration.
#
# THREE VERDICTS, because this runs inside `switch-to-configuration` on a shared host:
#   * PROCEED — the sandbox answers, the image loads. The tag is a moving pointer in the
#     sandbox's graphroot; the pin is the deployed generation; rollback is the previous
#     generation's loader script, which is a store path and runs by hand.
#   * REFUSE (exit 1, the switch fails, deploy-pull rolls back and quarantines) — the
#     sandbox ANSWERS and will not take the image. That is a real fault with no benign
#     reading, and it is exactly the signal a pod's ExecStartPre has.
#   * DEFER (exit 0, loudly) — the socket never answers inside the bound. A down or slow
#     sandbox is `manamesh-pod-kestra.service`'s own red, not this unit's; quarantining a
#     good generation because a JVM pod was slow is the mistake `manamesh-kestra-flows`
#     already refuses to make. The consumer carries the real signal either way:
#     `services_exec-heartbeat` runs a script task every 10 minutes behind a 25-minute
#     dead-man, so an image that is genuinely missing reds within 25 minutes — and the
#     press's own `landingBar` waits on that row, so a press cannot report green over it.
#
# `KESTRA_EXEC_SOCK` is the TEST SEAM, not a knob: both sad paths above are forced through
# it (a path that never answers = DEFER; a socket that answers and refuses the load =
# REFUSE), because a failure branch that has never executed is unshipped code.
#
# Shape, and why each line — the ci-images header carries the long form; the deltas here:
#   * Type=oneshot WITHOUT RemainAfterExit + wantedBy multi-user.target: every
#     switch-to-configuration starts an inactive oneshot, so every converge re-loads
#     (1.5 s warm) and a hand `podman rmi` self-heals at the next one. A plain oneshot
#     never enters `active`: read its fire from ExecMainStartTimestamp + Result, never
#     from an empty ActiveEnterTimestamp. Unlike ci-images it keeps no receipt: podman
#     writes almost nothing for an image it holds — +0.1 MiB in kestra-exec's own cgroup for
#     one run, where ci-images' docker wrote 1.83 GiB (measured 2026-11-15; ADR-0075's
#     amendment of that day). docker.service's io.stat cannot see this unit's writes.
#   * after + wants the kestra pod — the OPPOSITE direction from ci-images, which must run
#     BEFORE the runner. Here the sandbox must be up first, so the unit waits for the
#     socket rather than racing it, bounded at 180 s. The bound is generous on purpose: a
#     DEFER means no image until the NEXT converge, which may be hours away, while the
#     sandbox's own start is seconds — so the cheap fix for the common case (a pod that
#     restarted moments ago) is to wait, not to give up early. A truly dead sandbox fails
#     its own pod unit and the switch with it.
#   * before manamesh-kestra-flows.service — the flows name this image, so the tag exists
#     before the YAML that references it is pushed into the running server. Ordering only:
#     a deferred or failed load does not stop the flow sync, which has its own reasons to
#     run and its own reasons never to fail a generation.
#   * NO `Environment=<NAME>_IMAGE=` lines. Those exist in ci-images.nix so the estate GC
#     can derive docker's keep-set (estate-lib's estate-gc, which reads every
#     `manamesh-pod-*.service` and the units msa2 names in `manamesh.estateGc.imageUnits`,
#     `manamesh-ci-images.service` alone — never this unit). This image lives in podman's graphroot, which docker's GC does not see and
#     must not be told about; the prune below is its housekeeping instead.
#   * the prune, in two steps, because the second cannot work without the first. A converge
#     that moves the image leaves the previous one UNTAGGED in the graphroot, and nothing
#     else in the estate collects podman — `image prune -f` removes exactly those (a tagged
#     or in-use image is never touched), so the sandbox holds one generation of one image
#     rather than one per press. But **a stopped container pins its image**, and Kestra's
#     auto-remove is not a guarantee: measured 2026-09-04 at this unit's own landing, a task
#     container that exited TWO WEEKS earlier was still holding `python:3.13-alpine` and
#     refused its deletion. One orphan is therefore enough to keep an old generation alive
#     forever, silently, which is the exact growth this prune exists to stop. So stopped
#     containers older than 24 h go first. The bound is what makes it safe: the longest task
#     timeout in app/kestra-flows/ is 15 minutes, so a 24-hour-old stopped container cannot
#     be one whose logs the worker is still streaming, and a RUNNING container is never a
#     prune candidate at any age.
{ config, lib, pkgs, imagePkgs, ... }:

let
  image = import ../../app/kestra/task-images.nix { pkgs = imagePkgs; };
  ref = "${image.imageName}:${image.imageTag}";

  load = pkgs.writeShellScript "manamesh-kestra-task-images-load" ''
    # No `set -e`: each step below owns its verdict (and NixOS's `script` wrapper, which
    # would add one behind our back, is deliberately not used — this is an ExecStart).
    set -uo pipefail

    sock="''${KESTRA_EXEC_SOCK:-/var/lib/kestra/run/podman.sock}"
    host="unix://$sock"

    # Ready = the daemon ANSWERS, not merely that the socket file exists: `exec`'s
    # entrypoint creates the socket before podman is serving on it.
    ready=""
    for _ in $(seq 1 90); do
      if docker -H "$host" version --format '{{.Server.Version}}' >/dev/null 2>&1; then
        ready=yes
        break
      fi
      sleep 2
    done

    if [ -z "$ready" ]; then
      echo "kestra-task-images: DEFER — $sock did not answer within 180 s, so ${ref} was NOT loaded."
      echo "kestra-task-images: a sandbox that is down or slow is manamesh-pod-kestra.service's red, not this unit's."
      echo "kestra-task-images: if it stays missing, services_exec-heartbeat reds within 25 min (its dead-man)."
      exit 0
    fi

    echo "kestra-task-images: loading ${ref} into the exec sandbox ($(docker -H "$host" version --format '{{.Server.Version}}'))"
    if ! ${image} | docker -H "$host" load; then
      echo "kestra-task-images: REFUSE — the sandbox answers but would not take ${ref}." >&2
      echo "kestra-task-images: every Kestra script task runs this image; failing the switch is the point." >&2
      exit 1
    fi

    # Housekeeping, not a verdict — and orphaned containers FIRST, because a stopped
    # container pins its image and would keep the untagged generation below uncollectable
    # (the header's measurement). Bounded at 24 h, far outside any real task's life.
    if ! docker -H "$host" container prune -f --filter until=24h >/dev/null; then
      echo "kestra-task-images: prune of stopped task containers failed — not fatal, but an orphan pins its image and blocks the image prune below." >&2
    fi
    if ! docker -H "$host" image prune -f >/dev/null; then
      echo "kestra-task-images: prune of untagged images failed — the load stands; the graphroot keeps the previous generation." >&2
    fi
  '';
in
{
  # From the images' package set, like every image (modules/images-overlay.nix; ADR-0080's amendment
  # of 2026-11-23): the sandbox's python must not move with a release bump of the hosts.
  assertions = [{
    assertion = (image.packageSet or null) == "images";
    message = "hosts/msa2/kestra-task-images.nix: ${ref} is not built from the images' package set — app/kestra/task-images.nix takes `{ pkgs = imagePkgs; }` (flake.nix, modules/images-overlay.nix)";
  }];

  systemd.services.manamesh-kestra-task-images = {
    description = "manamesh Kestra task image: load ${ref} into the exec sandbox (ADR-0075)";
    wantedBy = [ "multi-user.target" ];
    after = [ "manamesh-pod-kestra.service" ];
    wants = [ "manamesh-pod-kestra.service" ];
    before = [ "manamesh-kestra-flows.service" ];
    path = [ pkgs.docker ];
    serviceConfig = {
      Type = "oneshot";
      ExecStart = load;
    };
  };
}
