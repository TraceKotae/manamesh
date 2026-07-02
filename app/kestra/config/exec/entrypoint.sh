#!/bin/sh
# Rootless-podman exec daemon for Kestra script-task execution (ADR-0041, cycle 2b).
#
# Runs as the dedicated unprivileged uid 1100 (kestra-exec — owns nothing else on
# msa2), so a task-container breakout maps HERE, never to msa2 root or the reaper
# break-glass identity (which owns other services' secrets). It serves a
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

# podman creates the API socket mode 0600; relax it to 0660 (group kestra-exec)
# once it appears so kestra-app (uid 1001, a member of the kestra-exec group) can
# connect. Nothing else can: the socket dir is 0750 kestra-exec and only the app
# and exec containers mount it.
( while [ ! -S /run/kestra-exec/podman.sock ]; do sleep 0.2; done
  chmod 0660 /run/kestra-exec/podman.sock ) &

exec podman system service --time=0 unix:///run/kestra-exec/podman.sock
