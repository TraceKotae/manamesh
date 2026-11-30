#!/bin/sh
# Rootless-podman exec daemon for Kestra script-task execution (ADR-0041, cycle 2b).
#
# Runs as the dedicated unprivileged uid 1100 (kestra-exec — owns nothing else on
# msa2), so a task-container breakout maps HERE, never to msa2 root or to uid 1000,
# which owns other services' secrets (the `reaper` login's until 2026-11-14, no
# login's since). It serves a
# Docker-compat API socket that kestra-app drives; the task containers it launches
# get --network none plus podman's default seccomp profile and capability set.
set -eu
umask 0007
# XDG_RUNTIME_DIR lives on the PERSISTENT graphroot volume, but its content is by
# definition per-boot state: podman caches the host boot ID under rt/, and a stale
# cache (host reboot, or any container recreate after one) makes every podman
# invocation refuse with "current system boot ID differs from cached boot ID" — a
# crash-loop with no API socket (found live 2026-07-02 by the taskmesh gate-3 smoke,
# after the #405 pod bounce). Runtime state is disposable: clear it on every start.
rm -rf "$XDG_RUNTIME_DIR"
mkdir -p "$XDG_RUNTIME_DIR" "$XDG_DATA_HOME" "$XDG_CONFIG_HOME"

# The socket dir is a PERSISTENT host mount, so a socket corpse from the previous
# run survives restarts and reboots. Remove it BEFORE podman starts: on the
# 2026-08-22 cold boot the old one-shot chmod watcher saw the stale socket
# immediately, chmodded the corpse and exited — then podman replaced it with a
# fresh 0600 socket nobody fixed, and every script task died on permission denied
# (engine green, sandbox dead — the exact 1.3.28-class failure exec-heartbeat
# exists to catch; it caught it, red + matrix page within one tick).
rm -f /run/kestra-exec/podman.sock

# podman creates the API socket mode 0600; relax it to 0660 (group kestra-exec)
# so kestra-app (uid 1000, a member of the kestra-exec group) can connect.
# Nothing else can: the socket dir is 0750 kestra-exec and only the app and exec
# containers mount it. ⭐ A SUPERVISING loop, not a fire-once watcher: podman may
# unlink+recreate its socket at any point, and a mode that can regress needs an
# asserter with the same lifetime as the daemon (the 2026-08-22 lesson above —
# a one-shot fixer for regressable state is a signal shipped once).
# `|| true` on the chmod: the subshell inherits set -eu, and losing the
# check-then-chmod race against a podman unlink would otherwise kill the
# supervisor silently (the unit-script-set-e class).
( while :; do
    [ -S /run/kestra-exec/podman.sock ] \
      && chmod 0660 /run/kestra-exec/podman.sock || true
    sleep 1
  done ) &

exec podman system service --time=0 unix:///run/kestra-exec/podman.sock
