#!/usr/bin/env python3
"""manamesh-update.service — the one-press update job ([[update-one-press]]).

MR 1 built points 0-4 (press -> one commit -> gated -> merged -> deploy advanced);
MR 2 adds the orchestration ladder (stage-only landings, points 5-6) and the
post-reboot resume tail (`--resume`, run by manamesh-update-resume.service at boot).
[[press-arch-round-split]] (2026-08-25) splits the run by ARCHITECTURE: points 0-6 are
round 1 (x86: msa2/nas/kopia/nixci) and end where they always did; the four aarch64
repos merge only afterwards, in round 2 (`--pi-round`, manamesh-update-pi-round.service,
point 7), which reaches its own verdict from the Pis' own facts and never asks Gatus.

The sequence this implements, in the task file's easy words:

    0    preflight   kopia reachable? every GitLab+token good? -> else cancel + reason
    1    press       systemctl start (the hub button is MR 3; until then, by hand)
    2    resolve     nix flake update in ALL FOUR repos (manamesh + nixci/wallpi/forgepi
                     — MR 4) -> one MR per repo that moved. Pi repos move ONLY the
                     estate nixpkgs input and pass the ALIGNMENT PROBE first
                     (ADR-0074 decision 5) — a miss HOLDS that Pi, named, no MR.
                     The manamesh MR also carries the four pin resolvers' work
                     (`prefetch_pins`): the gitlab picker, the sidecar's pairing, the
                     recipe walker and the image-line walk over the CI, runner and
                     Kestra homes ([[press-recipe-versions]] parts 1–3).
    3    gate        poll every MR's pipeline             -> any red: cancel, MRs left open
    4    merge       manamesh first: sha-pinned squash merge (the squash message carries
                     the stage-only marker). A sha that landed on main while the gate ran
                     leaves the branch behind an ff-only forge: the press REBASES
                     server-side and re-gates the new head, twice at most, then merges
                     ([[press-merge-rebase]]) -> deploy advances -> every wave host STAGES
                     via `boot`, nothing activates (modules/deploy-pull.nix reads the
                     marker). The x86 SIBLING (nixci) merges only after the hosts hold
                     the manamesh landing (its landing needs no marker: the box converges
                     through its own lane, :14/15). The aarch64 siblings' MRs are gated
                     here but NOT merged: they wait, `gated`, for round 2 — so nothing
                     aarch64 is in flight while round 1 certifies, and the forge (forgepi)
                     stays up through the whole ladder.
    5.1  wallpi      no wave — its MR waits for round 2 (which watches the box's own
                     tryboot-guarded reboot, [[pi-reboot-round]]).
    5.2  stop pods   everything but the hub and ntfy (the wall + the pager stay up) —
                     a CALLER of manamesh-stop-pods.service since 2026-09-06, reading
                     its receipt while it runs ([[press-stop-pods-batch]])
    5.3  ntfy        kopia-backup-ntfy: stop -> snapshot -> its own trap restarts it
    5.4  backup all  every other kopia job, 20-s stagger, WAIT for all
    5.5  forgepi     no wave — same as 5.1: its MR waits for round 2, so the forge is NOT
                     restarted mid-ladder any more (it used to be, ~15 min, priced in).
    5.6  nas         reboot -> back on the staged generation, pool ONLINE
    5.7  kopia       reboot -> back on the staged generation, pool ONLINE
    5.8  msa2        reboots itself through manamesh-safe-reboot.service (the stop unit,
                     then the wall and the pager, then sync, then the verb); the resume
                     tail picks up at boot and reads that unit's receipt
    6    resume      poke deploy-pull estate-wide -> finalize -> pods autostart ->
                     Gatus drains green -> receipt (incl. every sibling's outcome) ->
                     hands the gated aarch64 MRs to round 2 (a separate unit, so this
                     verdict stands on its own and the wall's band folds here)
    7    pi round    manamesh-update-pi-round.service: re-verify each Pi gate at the head
                     it was green on, merge wallpi -> watchpi -> buildpi -> forgepi (the
                     forge-restarter last), then WATCH the lane — buildpi's manifest
                     (built + served at the merged tip) and each box's own pihealth
                     (current_system == that toplevel) — to a verdict of its own,
                     bounded. A dark box (wallpi is off by design) is DEFERRED, never a
                     red; a builder error or a live box not landing inside the bound is.
                     Reads the wall's own relay (hoststats' latest.json) so the verdict
                     IS what the wall shows. After a landing the round EXPECTS a reboot
                     (ADR-0078 amendment 2026-08-27: every landing reboots, tryboot-
                     guarded) and reads it from pihealth — rebooting -> booted ->
                     committed, or `reverted` (red) — inside a per-box window
                     (PI_BOX_WINDOW_S); a landed box that never reboots is named, green
                     until the box itself promises a reboot (`self_reboot`, sessions
                     3/5 of [[pi-reboot-round]]).

Every exit path writes WHICH point it exited at and why into the state file (the
CLAUDE.md which-exit rule) — hoststats relays that file to the hub, and the unit's own
failure reds `hosts_msa2` through the failed-units count (the decided failure channel:
no dedicated dead-man row, Daniel 2026-08-18).

Descended from the retired `ci/flake-lock/open-lock-mr.py` (recover:
`git show 0275c69^:ci/flake-lock/open-lock-mr.py`); its scars carried over: the
always-on self-test (a press job's dangerous state is a silent no-op), `_api` surfacing
HTTP error bodies, the 400-only create retry with the 401 counter-assertion, and the
commit identity staying the job's own. Its label machinery retired with the train;
`$PRESS` retired with the pump (ADR-0073).

Environment contract (set by hosts/msa2/update-press.nix): FORGE_URL, FORGE_PROJECT,
FORGE_REPO_URL, TOKEN_FILE, STATE_FILE, WORK_DIR, NTFY_TOPIC, KOPIA_SERVER,
HOSTSTATS_FILE, STOP_UNIT / STOP_PROGRESS_FILE / STOP_BUDGET and SAFE_REBOOT_UNIT /
SAFE_REBOOT_BOUND (5.2 and 5.8's callers, [[press-stop-pods-batch]]) — plus the
GIT_CONFIG_* lazy credential helper (the deploy-pull idiom: the token never enters argv).

Local dry run (no credentials, no push; DOES rewrite the workspace's flake.lock):
    update-press --dry-run       # or --self-test for just the teeth
"""

import base64
import copy
import glob
import http.client
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

FORGE_URL = os.environ.get("FORGE_URL", "https://forge.manamesh.org").rstrip("/")
PROJECT = os.environ.get("FORGE_PROJECT", "architecture/manamesh")
REPO_URL = os.environ.get("FORGE_REPO_URL",
                          "https://forge.manamesh.org/architecture/manamesh.git")
TOKEN_FILE = os.environ.get("TOKEN_FILE", "/run/secrets/forge_update_token")
STATE_FILE = os.environ.get("STATE_FILE", "/var/lib/manamesh-update/state.json")
WORK_DIR = os.environ.get("WORK_DIR", "/var/lib/manamesh-update/repo")
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "https://ntfy.manamesh.org/manamesh-update")
KOPIA_SERVER = os.environ.get("KOPIA_SERVER", "https://100.94.4.51:51515")
BRANCH = "press/update"

# --- the orchestration ladder's contract (MR 2; set by hosts/msa2/update-press.nix) ---
# The marker is read from the SAME deployPull option the apply script greps — writer
# and reader cannot drift (modules/deploy-pull.nix `pressStageMarker`).
PRESS_MARKER = os.environ.get("PRESS_MARKER", "Manamesh-Press: stage-only")
# Service units to stop at 5.2, in BOTH dialects (ADR-0080 rule 4) — pods
# (`manamesh-pod-*`) and lane-1 containers (`container@*`) — baked at EVAL from
# config.manamesh.pods + config.containers (hub + ntfy excluded there, in whichever
# lane they live), never a runtime glob: oneshot+RemainAfterExit units report zero
# `running` on a healthy msa2 (docs/runbook-reboot-round.md's measurement trap).
STOP_UNITS = os.environ.get("STOP_UNITS", "").split()
# The two services 5.2 never stops. Restated HERE on purpose rather than shared with
# the eval side: an independent read-side statement of the same rule catches a broken
# bake, while a shared constant would only ever agree with itself.
KEEP_UP = ("hub", "ntfy")
# The keep-up UNITS in their current dialect, resolved at eval from the declarations
# (hosts/msa2/update-press.nix keepUpUnits) — never spelled here: the literal
# `manamesh-pod-hub.service` this file carried outlived the hub's move to lane 1 by
# three days and red-lined the 2026-09-02 press at 5.2 with 24 units stopped and the
# hub container UP. KEEP_UP (names) stays for the rule-4 cross-check; this is what 5.2
# and point 6 assert.
KEEP_UP_UNITS = os.environ.get("KEEP_UP_UNITS", "").split()
# 5.2 and 5.8 are CALLERS since 2026-09-06 ([[press-stop-pods-batch]], session 4 of
# [[estate-safe-shutdown]]). Each used to carry its own mechanism: 5.2 looped
# `systemctl stop` over the list one unit at a time (2m38s / 2m24s measured 2026-08-30,
# silent for its whole span) and 5.8 was a bare `systemctl reboot` with no flush (the
# 2026-09-05 drill's 30 s shutdown-sync timeout is what that costs). Now 5.2 starts the
# estate's ONE stop unit (modules/stop-pods.nix) and 5.8 its ONE shutdown unit
# (modules/safe-stop.nix) — the same two units the reaper's poweroff and a hand
# `manamesh-safe-stop` go through — and the press reads the receipt each one publishes.
# The unit names and every bound arrive from eval: hosts/msa2/update-press.nix reads each
# unit's OWN TimeoutStartSec, so nothing here is a second copy of a number that exists
# elsewhere. The receipt's shape is the stop unit's `stop-pods/v1`.
STOP_UNIT = os.environ.get("STOP_UNIT", "")
STOP_PROGRESS_FILE = os.environ.get("STOP_PROGRESS_FILE", "")
STOP_BUDGET_S = int(os.environ.get("STOP_BUDGET") or 0)
SAFE_REBOOT_UNIT = os.environ.get("SAFE_REBOOT_UNIT", "")
SAFE_REBOOT_BOUND_S = int(os.environ.get("SAFE_REBOOT_BOUND") or 0)
STOP_RECEIPT_SCHEMA = "stop-pods/v1"
# How often 5.2 re-reads the receipt while the stop runs. The unit samples every 0.5 s;
# the station is rewritten only when what it would say has changed, so this paces the
# state file's churn, never the resolution of the numbers (which are the unit's own).
STOP_POLL_S = 2
# 5.8's allowance past the safe-reboot unit's own bound. Its ExecStopPost enqueues the
# reboot the moment the body ends — or is SIGKILLed at that bound — and the shutdown
# transaction then stops this unit within seconds, so "still up" past bound + this is a
# reboot that did not happen, never a slow one.
REBOOT_GRACE_S = 60
# 5.8's pause before the shutdown, for the wall (orchestrate): hoststats' tick + the page's poll + a margin.
WALL_BEAT_S = 15
# Backup job names for 5.4 (everything except ntfy, which is point 5.3's own step).
BACKUP_JOBS = sorted(os.environ.get("BACKUP_JOBS", "").split())
REBOOT_KEY_FILE = os.environ.get("REBOOT_KEY_FILE", "/run/secrets/reboot_trigger_key")
NAS_ADDR = os.environ.get("NAS_ADDR", "100.94.1.94")
# kopia's box = the kopia repo server's box; one pin, parsed from KOPIA_SERVER.
KOPIA_ADDR = urllib.parse.urlparse(KOPIA_SERVER).hostname or "100.94.4.51"
DEPLOY_STATE_DIR = os.environ.get("DEPLOY_STATE_DIR", "/var/lib/manamesh/state")
GATUS_API = os.environ.get("GATUS_API", "http://100.94.182.150:8080/api/v1")

# --- point 0's reads of the estate ([[press-preflight-reads]], ADR-0073's amendment of 2026-11-06) ---
# What a person read before the button, the press now reads itself (Daniel, 2026-11-06): the status
# page, msa2's root disk and NetBird's management. A press started against a red row ends red at
# 6-gatus with the estate rebooted and no Pi round (on 2026-10-09 hosts_msa2 had read
# root-disk-90pct for twenty hours at the button); one started inside a NetBird outage leaves every
# peer it restarts off the mesh (ntfy for 14½ min on 2026-10-12). A red row and a NetBird that does
# not answer are WAITED on — read again every ESTATE_POLL_S, refused by name past ESTATE_WAIT_S; a
# full disk refuses at once, since waiting frees nothing. ESTATE_WAIT_S is env-overridable like
# PI_STALL_S, for a drill's runtime drop-in; the module never sets it.
ESTATE_WAIT_S = int(os.environ.get("ESTATE_WAIT_S", str(30 * 60)))
ESTATE_POLL_S = 30
# msa2's root, read as hosts_msa2's publisher reads it (`df --output=pcent /`, rounded up), and
# refused five points under that row's red at 90: on 2026-10-12 a landing took msa2 from 89 to 89.5,
# and the Pi round then fetched 5.3 G more ([[msa2-root-disk-at-the-press]]).
DISK_PATH, DISK_LIMIT_PCT = "/", 85
# The red rows a press clears by itself: the reboot debt (ADR-0021) of the three hosts its ladder
# reboots. A press that meets that debt always runs the ladder (`staged_hosts_on`), and the reboot is
# the cure. nixci's row is not one of them: red there is a kernel it tried and is not running.
REBOOT_DEBT_ROWS = ("reboot_msa2", "reboot_nas", "reboot_kopia")
# NetBird's management, where every client a landing restarts must log in again (ADR-0002). Asked
# without a token it answers 401 while it is up (measured 2026-11-06), and it answered 503 through
# the outage of 2026-10-12 — when a restarted client got no interface back. update-press.nix bakes
# the address from modules/netbird-host.nix's managementUrl, the hosted default while that is unset.
NETBIRD_MANAGEMENT = os.environ.get("NETBIRD_MANAGEMENT", "https://api.netbird.io")
NETBIRD_UP_CODES = (401, 403)
NETBIRD_TIMEOUT_S = 15
# Where the NetBird drills send the request instead: msa2's own loopback discard port, where nothing
# listens, so the connection is refused at once.
DRILL_DEAD_URL = "http://127.0.0.1:9"

# --- the press's note ([[forgepi-self-update-round-retry]], ADR-0073's amendment of 2026-11-04) ---
# The ladder stops msa2's GitLab, and the boxes whose own config lives there poll it every 15
# minutes (forgepi, nixci: `press_note` in update-press.nix's SIBLINGS). A tick inside the absence
# failed its unit and paged, on every press since 2026-08-26, and 6-gatus then waited on the two rows
# the press had caused itself. Their quick red stays — it is the one alarm for a box cut off from a
# source that is fine — and the press says when it is the cause (Daniel, 2026-11-04): a note on the
# branch NOTE_BRANCH of each such repo, written when the merge has landed, read by the box only while
# its source does not answer (estate-lib's press-note.nix spells the branch and the file once, for
# the reader and for this writer), and deleted once GitLab answers again. Its expiry is for a run
# that dies on the way. The numbers are update-press.nix's: the note's life, how long the ladder
# waits for every box to have fetched it, and what must be left of it when the ladder starts.
NOTE_BRANCH = os.environ.get("PRESS_NOTE_BRANCH", "")
NOTE_FILE = os.environ.get("PRESS_NOTE_FILE", "")
NOTE_LIFE_S = int(os.environ.get("PRESS_NOTE_LIFE") or 0)
NOTE_DELIVERY_S = int(os.environ.get("PRESS_NOTE_DELIVERY") or 0)
NOTE_MIN_LEFT_S = int(os.environ.get("PRESS_NOTE_MIN_LEFT") or 0)
NOTE_GIT_TIMEOUT_S = 60  # a push to a GitLab that has gone dark must end, never hang the run

# --- the sibling resolve (MR 4; six repos since [[press-six-repo-resolve]]) ---
# Each sibling entry (baked by hosts/msa2/update-press.nix): name, api (WHICH GitLab —
# two exist, and the host is set per repo, never trusted from a default), project,
# repo_url, token_file, workdir, update_inputs ([] = all; Pi repos name ["nixpkgs"]
# only — vendor + sops-nix moves stay deliberate manual MRs: a vendor bump changes the
# kernel, and the vendor input joins the press only in [[pi-vendor-input-on-press]],
# once the boxes reboot themselves), lane ("prebuilt" = ADR-0078:
# buildpi evals + builds this box's complete system and harmonia serves it, so the
# press just resolves, gates and merges — the box downloads when served; absent =
# the plain lane: the repo's own gate + self-update land it, and the optional
# mr_note field carries that repo's honest MR-body sentence). The ADR-0074
# decision-5 alignment probe
# retired 2026-08-22 with the last Pi cutover: no siblings build on-box anymore,
# so there is nothing left to probe (release-proven: wallpi landed 5880666 — the
# rev the probe HELD on 2026-08-21 — via the lane, without compiling a thing).
SIBLINGS = json.loads(os.environ["SIBLINGS"]) if os.environ.get("SIBLINGS") else []
# The gate's wait follows its jobs ([[press-one-run]] session 2). It used to end at 45 min
# while the gate's own flake-check was allowed 120 (ci/forge-gate.yml, since 2026-09-09) —
# two copies of one number, and the press's the smaller ([[press-gate-wait-under-job-timeout]]);
# and it read only the pipeline's status, so jobs that had failed stayed hidden until the
# last one ended (press 1, 2026-09-13: two failed jobs behind a 45-min "did not conclude",
# [[press-waits-read-failure]]). Now a failed job reds the press at once, by name; a
# RUNNING job is bounded by the forge itself (its `timeout:`) and the press only follows it;
# and the press reds a gate as STALLED only when nothing in any watched pipeline has run or
# changed state for GATE_STALL_S and no job runs anywhere in the watched projects either
# (a runner busy with another pipeline of the press is progress, not a stall). 30 min: no
# job of any pipeline waits that long for a free runner slot while nothing of the press's
# runs. GATE_MAX_S is the hang backstop only — 3 h against the slowest gate measured
# (pipeline 2553, flake-check 59 min).
GATE_POLL_S, GATE_STALL_S, GATE_MAX_S = 20, 30 * 60, 3 * 60 * 60
# Point 4's wait for `deploy` to carry the landing follows main's own gate by the same rules
# ([[press-one-run]] session 3): a failed job reds at once — deploys are PAUSED and nothing
# will advance (ADR-0070 §7) — and the stall and the ceiling are the gate's, one home for
# both numbers. It used to read `deploy`'s commits only, so a red main gate was a 20-min
# timeout that guessed "the main gate may be red" ([[press-waits-read-failure]]).
# DEPLOY_GREEN_POLLS: main's gate green while `deploy` still does not carry the landing is a
# push that did not happen; four polls (a minute) outlast the push's own race with a read.
DEPLOY_POLL_S, DEPLOY_GREEN_POLLS = 15, 4
# --- point 4's foreign-landing wall ([[press-merge-rebase]]) ----------------------
# THREE of the six repos a press merges into are fast-forward-only — architecture/manamesh
# (point 4), manamesh/nixci (4-siblings) and architecture/wallpi (round 2), each with
# `only_allow_merge_if_pipeline_succeeds` (read from every project's API 2026-09-03) — so
# ANY sha landing on that repo's main while the gate runs leaves the press's branch behind
# and the merge unmergeable. GitLab answers with 405 and says WHY only in
# `detailed_merge_status`; the press rebases server-side and re-gates on the new head.
# Bounded: two foreign landings inside one gate is already unusual (a gate is ~2 min, the
# press's own ladder holds every other lane), and a third says something else is driving
# the repo — that is a human's question, not a loop's.
REBASE_MAX = 2
REBASE_POLL_S, REBASE_WAIT_MAX_S = 5, 5 * 60
# GitLab's own words for "not right now, ask again" — everything else it says is a state
# a wait cannot change (the estate's rollup rule: never read "could not" as "not yet").
MERGE_TRANSIENT = ("checking", "unchecked", "preparing", "ci_still_running")
# A merge waits out a GitLab that is not answering ([[press-merge-forge-restarting]]). When an
# update moves GitLab, msa2's upgrade door restarts msa2's GitLab for a fresh backup while msa2
# stages (hosts/msa2/gitlab-upgrade-preflight.sh), and 4-siblings merges nixci on that same
# GitLab moments later. Measured 2026-09-23: the door started the pod at 18:40:37Z, the merge
# met `Connection refused` at 18:40:49Z and crashed the run, and GitLab answered again at
# 18:41:53Z. Not answering = no connection, a dropped or timed-out one, or its front saying
# 502/503/504 while the app boots; every other status is an answer. The bound is Daniel's
# (2026-09-24), against the door's 76 s and a whole msa2 reboot's ~6½ min (2026-08-15).
FORGE_AWAY_CODES = (502, 503, 504)
FORGE_BACK_POLL_S, FORGE_BACK_MAX_S = 15, 30 * 60
STAGE_POLL_S, STAGE_MAX_S = 30, 60 * 60
BACKUP_POLL_S, BACKUP_MAX_S = 30, 90 * 60
WAVE_POLL_S, WAVE_MAX_S = 15, 20 * 60
RESUME_FINALIZE_MAX_S = 25 * 60
# 6-finalize reads msa2's own deploy state every poll and starts deploy-pull WITHOUT blocking
# when it is idle, at most once a minute ([[press-one-run]] session 3). A blocking start ran
# as long as the apply under it (`TimeoutStartSec=infinity`, modules/deploy-pull.nix), so the
# bound above was checked only between starts and never held; and the loop read `applied`
# only, so press 3 (2026-09-13 23:14Z) waited out all 25 min on a quarantine written at once.
FINALIZE_POLL_S, FINALIZE_RESTART_S = 15, 60
DEPLOY_PULL_UNIT = "manamesh-deploy-pull.service"
RESUME_PODS_MAX_S = 20 * 60
# Back to 30 min. It was doubled to 60 on 2026-08-22 because a Pi's lane landing
# could keep watchpi's API in IncompleteRead territory for the length of a closure
# download — the estate was green, the press just could not read it. The round
# split ([[press-arch-round-split]]) removed the cause: no Pi downloads while this
# drains. MEASURED on the first split press (2026-08-25): 6-gatus drained in
# 4m56s (14:58:25Z → 15:03:21Z), the last red being hosts_nixci's own
# self-update heartbeat — no Pi row. 30 min is six times that; a drain that
# needs more is a real red, not a budget.
RESUME_GATUS_MAX_S = 30 * 60

# --- round 2, the Pi round ([[press-arch-round-split]]) ----------------------------
# The wall's own relay of the Pi lane's facts (hosts/msa2/hoststats.nix): buildpi's
# manifest under `pibuilder.targets` and each box's pihealth under `pis` — read HERE
# rather than from the Pis directly so the round's verdict is drawn from the same
# facts the wall renders, with hoststats' live/cached distinction for free and no
# third copy of the Pi mesh-IP pins. Cost: ≤ ~3 min of staleness (the heavy lane's
# 60 s TTL + the 120 s stale floor), irrelevant against a minutes-long wait.
HOSTSTATS_FILE = os.environ.get("HOSTSTATS_FILE", "/var/lib/hoststats/latest.json")
# A snapshot older than this is a CHECK failure, named as such — the round must never
# read "hoststats stopped" as "nothing landed" (the rollup rule: what a probe could
# not look at is not a state it learned).
HOSTSTATS_STALE_S = 10 * 60
PI_ROUND_POLL_S = 30
# The Pi round follows the lane ([[press-one-run]] session 2). Its old bound — 2 h from the
# round's start, sized from a 2026-08-25 normal of ≈ 50 min — went red on press 4
# (2026-09-14 08:51Z) while msa2 was still fetching the systems from buildpi over the
# relayed path, and every box landed by itself by 09:49Z ([[pi-round-bound-vs-link]]).
# Now the round ends on its verdict, on a STALL, or on a ceiling:
#   - STALLED = for PI_STALL_S nothing in the lane moved: no open box changed stage, the
#     builder's progress text did not change, no build on buildpi used a core-minute of CPU
#     (PI_BUILD_CPU_FLOOR_S, below), and neither msa2's fetch from buildpi nor harmonia
#     serving the boxes took in / sent a floor's worth of bytes (the counters are named in
#     PI_LANE_COUNTERS, from eval; the floor is manamesh-follow's). 45 min: the lane's
#     slowest tick is pibuilder-fetch's 30-min fallback timer (a missed poke); the builder's
#     is ~16 min and a box's switch ~15. A snapshot the round cannot read is no movement — a
#     round that cannot see the lane for 45 min says so, by name.
#   - PI_ROUND_MAX_S is the hang backstop, still counted from the round's start: 12 h from
#     eval (hosts/msa2/update-press.nix `piRoundMaxS`, which also sizes the unit's own
#     timeout; Daniel 2026-09-24) — twice the 2026-09-23 lane, whose Pi 5 toolchain compile
#     put the last box's boot 5 h 11 min after the round began ([[pi-round-stall-long-build]]).
#     The default here serves only runs without the unit's environment (the self-test).
# Both env-overridable so their red paths can be DRILLED (a runtime drop-in on
# manamesh-update-pi-round); an unparsable value crashes, never silently unbounds.
PI_ROUND_MAX_S = int(os.environ.get("PI_ROUND_MAX_S", str(12 * 60 * 60)))
PI_STALL_S = int(os.environ.get("PI_STALL_S", str(45 * 60)))
PI_LANE_COUNTERS = json.loads(os.environ.get("PI_LANE_COUNTERS") or "[]")
# The builder's sign of life inside one long derivation ([[pi-round-stall-long-build]]).
# buildpi's progress text names each derivation as it STARTS, so on 2026-09-23 it sat on one
# line for 45 min while rustc compiled on all four cores, and this round red STALLED at
# 21:32Z on a lane that landed every box by itself overnight. Every build runs in the
# pibuilder unit's own cgroup (that tick: 9 h 26 min of CPU over 2 h 50 min), and buildpi's
# manifest carries each building target's `build_cpu_s` from it. Growth of one core-minute
# is movement: a hung build adds ~nothing, the builder's own once-a-minute sidecar a few ms.
PI_BUILD_CPU_FLOOR_S = 60
# The per-box window after round 2 lands a box (ADR-0078 amendment 2026-08-27: every
# landing reboots, tryboot-guarded, so the round EXPECTS a reboot after each one).
# Measured 2026-08-25/26: a Pi 5 is back in ~45 s (watchpi 30 s, a failed trial 59 s),
# tryboot-health passes by boot+7 min at the latest, tryboot-revert fires at boot+10
# min and one more ~1 min plain boot follows — a box's fate is knowable ≤ ~15 min
# after its reboot starts; 20 min is honest. Past it the round stops WAITING for the
# box and says why: landed and never dark = "no reboot seen" (green until the box
# itself promises a reboot — `self_reboot` in its pihealth, sessions 3/5 — then red);
# dark that long = deferred ("off, or a boot its own tryboot is handling"); booted
# and never committed = red. Env-overridable like PI_ROUND_MAX_S (drillable), and an
# unparsable value crashes rather than unbounding.
PI_BOX_WINDOW_S = int(os.environ.get("PI_BOX_WINDOW_S", str(20 * 60)))
# Merge order inside the round: the forge-restarter LAST. forgepi's switch restarts
# the forge that wallpi/watchpi/buildpi ls-remote (their self-updates and buildpi's
# pibuilder both), so its poke fires after theirs. One pass, not a serialized
# sub-phase: today's batch shape is measured-good (2026-08-22, 2026-08-25); the
# per-box stamps this round records will show whether the restart ever costs the
# others a tick, which is the evidence a sub-phase would need.
PI_MERGE_ORDER = ("wallpi", "watchpi", "buildpi", "probepi", "forgepi")
PI_ROUND_UNIT = "manamesh-update-pi-round.service"
RESUME_UNIT = "manamesh-update-resume.service"
# Which state object write_state/red address: the press + resume tail write the run
# (points 0-6, `verdict`); the Pi round writes `pi_round` (point 7) so round 1's
# verdict stands on its own and the wall's band — gated on `verdict == null` —
# folds at 6-done exactly as [[pi-lane-progress-visibility]] was told it would.
MODE = "press"

# --- the drill seam (the done-means proofs — a failure branch that has never
# executed is unshipped code) ------------------------------------------------------
# Armed per-drill via a RUNTIME drop-in on the unit that takes it:
#   systemctl edit --runtime manamesh-update            -> [Service] Environment=PRESS_DRILL=…
#   systemctl edit --runtime manamesh-update-pi-round   -> the round's own drills
# A runtime drop-in survives until removed or reboot — tearing it down is part of the
# drill. The backup-red drill needs no seam here: a runtime drop-in failing one
# kopia-backup unit executes 5.4's real path.
#
# ⚠ The table lives HERE, in the config, and not beside the ladder where it was born,
# because a drill is no longer a ladder-only thing: `vendor-hold` acts at point 2, and
# point 0 is where an armed drill is announced and an unknown one refused. Each entry
# names the point that takes the drilled exit and says WHAT THE RUN DOES there, because
# the three are not one kind — wave-reject and pi-merge-reject stop with a deliberate
# red, vendor-hold takes an exit the press is built to WALK PAST (the sibling holds,
# the ladder runs green). Until 2026-09-05 one blanket line promised every drill "will
# stop, by name, at the drilled point"; for vendor-hold that would be a false promise,
# and a drill whose own announcement is wrong proves nothing.
PRESS_DRILL = os.environ.get("PRESS_DRILL", "")
KNOWN_DRILLS = {
    "wave-reject": ("5.6-nas", "nas takes a deliberately-unknown reboot request and the "
                    "lane's real allowlist rejects it — the LADDER STOPS RED there, "
                    "nothing reboots"),
    "pi-merge-reject": ("7-pi-merge", "round 2 refuses wallpi's merge by name — the "
                        "ROUND ENDS RED, wallpi's MR stays open for the next press"),
    "vendor-hold": ("2-resolve", "the release guard holds wallpi and opens no MR for it "
                    "— the other siblings resolve normally and the LADDER RUNS GREEN; "
                    "the proof is the hold's own reason in the state file, the ntfy line "
                    "and the receipt, not a red"),
    "preflight-red": ("0-preflight", "point 0's read of the status page meets one red row more, "
                      "drill_preflight-red, on every read — the press WAITS out ESTATE_WAIT_S and "
                      "REFUSES naming it; nothing is touched"),
    "preflight-disk": ("0-preflight", "point 0 holds msa2's real root disk to a limit of 1 % — "
                       "the press REFUSES at once on the real reading; nothing is touched"),
    "preflight-netbird": ("0-preflight", "point 0 asks for NetBird's management at %s, where "
                          "nothing listens — the press WAITS out ESTATE_WAIT_S and REFUSES naming "
                          "what it got; nothing is touched" % DRILL_DEAD_URL),
    "ladder-netbird": ("4-mesh", "the ladder's door asks for NetBird's management at %s on its "
                       "first two reads and at NetBird itself after them — the ladder WAITS about "
                       "a minute, then RUNS as in any press" % DRILL_DEAD_URL),
}
# Which unit each drill's point belongs to — so the round can say "armed, but not mine"
# instead of announcing a red it will never produce.
DRILL_MODE = {"wave-reject": "press", "pi-merge-reject": "pi-round",
              "vendor-hold": "press", "preflight-red": "press", "preflight-disk": "press",
              "preflight-netbird": "press", "ladder-netbird": "press"}
# vendor-hold's one named sibling. wallpi by choice: it carries the vendor input the
# guard is about, and a press that does not refresh the wall's lock costs the estate
# nothing (the next press takes it). Never derived from SIBLINGS — a drill names its
# subject so it cannot wander onto forgepi, which carries the forge.
VENDOR_DRILL_SIBLING = "wallpi"

# The walk, published with the run ([[hub-press-optics]]; ADR-0081: the press owes the contract its
# per-station `since` and an explicit skip). This is the one home of the stations' order and of what
# the wall says about each: `acts` below reaches the wall through hoststats, app.js keeps no copy,
# preview.py reads this one, and the self-test holds every station this file writes to it. The ids
# do NOT sort — the run order is 4-merge -> 4-staged -> 4-siblings — so order is declared here.
#   name   the wall's word under the node, say  what its "next" line calls the station
#   down   the services are off: 5.2 stops them, the hub and ntfy excepted, and 6-pods sees them back
#   blind  the wall goes too. The hub runs on msa2, so this is msa2's reboot and nothing else
LADDER = (
    {"id": "0-preflight", "name": "0", "ph": "prepare", "say": "the preflight checks"},
    {"id": "2-resolve", "name": "2-resolve", "ph": "prepare", "say": "resolving every repo"},
    {"id": "3-gate", "name": "gate", "ph": "land", "say": "the gate"},
    {"id": "4-merge", "name": "merge", "ph": "land", "say": "the merge"},
    {"id": "4-staged", "name": "staged", "ph": "land", "say": "staging the hosts"},
    {"id": "4-siblings", "name": "siblings", "ph": "land", "say": "the sibling merges"},
    {"id": "4-note", "name": "note", "ph": "land", "say": "the boxes reading the press's note"},
    {"id": "4-mesh", "name": "mesh", "ph": "land", "say": "NetBird's management, before the ladder"},
    {"id": "5.1-wallpi", "name": "wallpi", "ph": "the wave", "say": "wallpi"},
    {"id": "5.2-stop-pods", "name": "stop", "ph": "the wave", "say": "stopping the pods",
     "down": True},
    {"id": "5.3-ntfy-backup", "name": "ntfy", "ph": "the wave", "say": "the ntfy backup",
     "down": True},
    {"id": "5.4-backup-all", "name": "backup", "ph": "the wave",
     "say": "backing up every service", "down": True},
    {"id": "5.5-forgepi", "name": "forge", "ph": "the wave", "say": "forgepi", "down": True},
    {"id": "5.6-nas", "name": "nas", "ph": "the wave", "say": "the nas reboot", "down": True},
    {"id": "5.7-kopia", "name": "kopia", "ph": "the wave", "say": "the kopia reboot", "down": True},
    {"id": "5.8-reboot", "name": "REBOOT", "ph": "the wave", "say": "the msa2 reboot", "down": True,
     "blind": True},
    {"id": "6-finalize", "name": "finalize", "ph": "finish", "say": "finalizing", "down": True},
    {"id": "6-pods", "name": "pods", "ph": "finish", "say": "the pods coming back", "down": True},
    {"id": "6-bar", "name": "bar", "ph": "finish", "say": "the moved services' own checks"},
    {"id": "6-gatus", "name": "gatus", "ph": "finish", "say": "waiting for green"},
    {"id": "6-boxes", "name": "boxes", "ph": "finish", "say": "the boxes after msa2"},
    {"id": "6-done", "name": "done", "ph": "finish", "say": "done"},
)
# Points this file writes that are not stations: a config red before the ladder starts, and the
# unhandled crash. Round 2's are its own (`7-*`, write_round). The self-test holds the rest to LADDER.
NOT_STATIONS = ("5-config", "CRASH")

_state = {"schema": "update-press/v3", "started": None, "updated": None,
          "point": None, "points": {}, "verdict": None, "detail": "", "mr": None,
          "landed": None, "siblings": {}, "pi_round": None,
          # The walk as the wall draws it (walk_acts), and the second the run's verdict was
          # written, which is what the band's three minutes after it are timed from.
          "acts": [dict(a, st="wait") for a in LADDER], "ended": None,
          # The boot this run started under — what tells the resume tail a parked
          # run from a live one ([[press-resume-boot-premise]], measured 2026-09-03).
          "boot_id": None,
          # The resolve's other three subjects ([[press-recipe-versions]] parts 1–3):
          # the sidecar's pairing, every walked recipe and every tracked image-line
          # group in the CI, runner and Kestra homes, each with its exit.
          "netbird": None, "recipes": None, "images": None,
          # GitLab's path-ruled hop ([[gitlab-update-path]]), the resolve's fourth subject.
          "gitlab": None,
          # The estate-lib commit manamesh locks, which every sibling is held to, and who
          # imports it ([[press-runs-itself]] #35, ADR-0096's amendment).
          "estate_lib": None,
          # The press's note to the boxes whose source the ladder stops: when it was written,
          # until when it holds, each repo's outcome, and when it was deleted (write_note).
          "note": None}
# The state before anything touched it — a crash that is a new press's first record starts
# from this, never from whatever a self-test left in memory (write_crash).
_STATE_BLANK = json.dumps(_state)


def current_boot_id() -> str:
    try:
        with open("/proc/sys/kernel/random/boot_id") as f:
            return f.read().strip()
    except OSError:
        return ""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


_HOLDS_RECORD = False   # see hold_record


def hold_record():
    """From here on this process writes the run record in STATE_FILE. Three processes share
    that one file — the press, the resume tail (every boot AND every activation) and the Pi
    round — and each holds the record only once it knows the run in it is its own: a new
    press past its one-change-in-flight check (claim_run), the resume tail on a run parked at
    5.8 or dead, the round on the record it loaded, a dry run on its scratch file. Before
    that, write_state still narrates to the journal and nothing reaches the file
    ([[press-crash-overwrites-record]]: on 2026-09-14 20:28:44Z the resume tail's self-test
    crashed at an activation, and the crash handler wrote the process's blank state — with
    one fixture line in it — over press 5's receipt and its Pi round)."""
    globals()["_HOLDS_RECORD"] = True


def _flush():
    """The one atomic write of the whole state file (tmp + rename) — by the process that
    holds the record, and no other (hold_record)."""
    if not _HOLDS_RECORD:
        if not SELF_TEST:
            print("[update-press] state not written: this process does not hold the run "
                  "record — the line above is the journal's only")
        return
    tmp = STATE_FILE + ".tmp"
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(tmp, "w") as f:
        json.dump(_state, f, indent=1)
    os.replace(tmp, STATE_FILE)


SELF_TEST = False   # set for the always-on self-test's duration; see write_state


def walk_acts(acts: list, point: str, at: str, verdict=None, skip: bool = False,
              k: int = None, n: int = None) -> list:
    """Pure (self-tested): the walk after one write. Each act's `st` is the contract's `done`,
    `on`, `wait` or `bad` (ADR-0081), or `skip`: a station the run passes without working, or
    never reached because it ended green earlier. `since` is when the run last walked into a
    station, and `k` of `n` an honest count where a station has one. A point off the ladder
    moves nothing, so a red there marks the station the run stands at, and the record's own
    `point` names it. Going back — a rebase returns to the gate — is a walk like any other."""
    walk = [dict(a) for a in acts]
    ids = [a["id"] for a in walk]
    was = next((i for i, a in enumerate(walk) if a.get("st") in ("on", "bad")), None)
    here = ids.index(point) if point in ids else was
    if here is None:
        return walk
    for i, a in enumerate(walk):
        if i < here:
            a["st"] = "skip" if a.get("st") == "skip" else "done"
        elif i > here:
            a["st"] = "skip" if a.get("st") == "skip" or verdict == "green" else "wait"
        elif skip:
            a["st"] = "skip"
        else:
            a["st"] = ("on" if verdict is None else "done" if verdict == "green" else "bad")
    if here != was:
        walk[here]["since"] = at
    if k is not None and n:
        walk[here].update(k=k, n=n)
    return walk


def write_state(point: str, detail: str = "", verdict=None, skip: bool = False,
                k: int = None, n: int = None):
    """Atomic state write — every point transition lands here; hoststats relays it.
    In pi-round MODE the same call addresses `pi_round` (round 2's own object), so
    a Pi-round point can never move round 1's `point`/`verdict`."""
    if MODE == "pi-round":
        return write_round(point, detail, verdict)
    _state["started"] = _state["started"] or _now()
    _state["updated"] = _now()
    _state["point"] = point
    _state["points"][point] = detail or "ok"
    _state["detail"] = detail
    # .get: a record from before the walk can be loaded, by the crash handler above all.
    _state["acts"] = walk_acts(_state.get("acts") or [dict(a, st="wait") for a in LADDER],
                               point, _state["updated"], verdict, skip, k, n)
    if verdict is not None:
        _state["verdict"] = verdict
        _state["ended"] = int(time.time())
    _flush()
    # The self-test's fixtures are production-SHAPED by design (a real-looking rev, a
    # real-looking version hop), so its state lines were indistinguishable from a live
    # run's in msa2's journal — and the always-on test runs immediately before every
    # press, i.e. its lines sit right where a reader looks for the run's. Measured
    # 2026-09-04: the walk's first real hold could not be found in the unit journal at
    # all. One marker covers every resolver's fixtures, not just the source-pin ones.
    print("[update-press]%s %s%s" % (" [self-test]" if SELF_TEST else "", point,
                                     ": " + detail if detail else ""))


def write_round(point: str, detail: str = "", verdict=None):
    """Round 2's state write: the same shape as the run's (point, points, verdict,
    detail, started, updated) plus `boxes`, kept under `_state["pi_round"]`."""
    r = _state.get("pi_round")
    if not isinstance(r, dict):
        r = _state["pi_round"] = {"started": None, "updated": None, "point": None,
                                  "points": {}, "verdict": None, "detail": "",
                                  "boxes": {}}
    r["started"] = r.get("started") or _now()
    r["updated"] = _now()
    r["point"] = point
    r.setdefault("points", {})[point] = detail or "ok"
    r["detail"] = detail
    if verdict is not None:
        r["verdict"] = verdict
    _flush()
    print("[update-press]%s pi-round %s%s" % (" [self-test]" if SELF_TEST else "", point,
                                              ": " + detail if detail else ""))


def ntfy(msg: str):
    """Best-effort page. Never fails the run (the backup-reporter discipline: a dead
    reporter must not inflate the run's verdict) — but the miss is recorded in state."""
    try:
        urllib.request.urlopen(urllib.request.Request(
            NTFY_TOPIC, data=msg.encode(), method="POST"), timeout=15).read()
    except Exception as e:  # noqa: BLE001 — deliberate: reporting is best-effort
        _state["points"]["ntfy-miss"] = "%s: %s" % (type(e).__name__, e)


def _api(path: str, token: str, data: dict | None = None, method: str | None = None,
         base: str | None = None, project: str | None = None):
    """One GitLab API call. base/project default to the forge + manamesh; sibling
    repos pass their own (TWO GitLabs exist — the host is explicit per call, never
    a trusted default: the glab-host lesson, CLAUDE.md)."""
    url = "%s/api/v4/projects/%s%s" % (
        base or FORGE_URL, urllib.parse.quote(project or PROJECT, safe=""), path)
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"PRIVATE-TOKEN": token, "Content-Type": "application/json"},
        method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode()
    except urllib.error.HTTPError as e:
        # [[pin-bot-mr-race]]'s lesson, kept: say what the server actually said — in the
        # journal, and on the exception for a caller that reds with GitLab's own words
        # (the body reads once; [[press-mr-title-length]]). The journal gets ONE line: a
        # booting GitLab answers 502 with a whole HTML page, and a merge polling it every
        # 15 s wrote ~50 journal lines a poll (measured 2026-09-24, the live proof of
        # [[press-merge-forge-restarting]]); its <title> survives the cut.
        e.forge_body = e.read().decode()[:800]
        sys.stderr.write("%s %s %s -> %d: %s\n"
                         % (base or FORGE_URL, method or "GET", path, e.code,
                            " ".join(e.forge_body.split())[:300]))
        raise
    return json.loads(body) if body else {}


def title_for(summary: str) -> str:
    inputs = re.findall(r"Updated input '([^']+)'", summary)
    named = ", ".join(inputs[:4]) + (", +%d more" % (len(inputs) - 4) if len(inputs) > 4 else "")
    return "press: flake.lock — %s" % (named or "refresh")


def press_title(lock_moved_: bool, summary: str) -> str:
    """The MR's base title, honest about what moved: the lock's inputs when it moved, else
    `press: recipes` — the first walker press (2026-09-03, `1d118ae5`) landed seven recipe
    moves under a subject reading `flake.lock — refresh` because the lock had not moved at
    all, and a squash subject is the commit's whole first line on main. The suffixes name
    gitlab's hop, the sidecar and the moved recipes. Pure."""
    return title_for(summary) if lock_moved_ else "press"

# GitLab refuses a merge-request title longer than this: `400 {"title": ["is too long
# (maximum is 255 characters)"]}`. Measured 2026-09-23: a nine-day press moved four inputs,
# gitlab, the sidecar, 13 recipes and one image group, its title ran to 305 characters, and
# the create's retry turned the refusal into a CRASH at 2-resolve ([[press-mr-title-length]]).
TITLE_MAX = 255


# The two kernel lines a nixpkgs revision offers (ADR-0097): `latest` is what msa2 runs and `default`
# what nas, kopia and nixci run, so a press can carry a new line to msa2 a day or two after its release.
KERNELS_EXPR = ('let p = (builtins.getFlake "github:NixOS/nixpkgs/%s")'
                '.legacyPackages.x86_64-linux; in { default = p.linuxPackages.kernel.version; '
                'latest = p.linuxPackages_latest.kernel.version; }')


def nixpkgs_rev(lock: dict) -> str:
    """Pure: the revision of a flake.lock's root `nixpkgs` input. Raises on any other shape."""
    nodes = lock["nodes"]
    return nodes[nodes[lock["root"]]["inputs"]["nixpkgs"]]["locked"]["rev"]


def kernels_at(rev: str) -> dict:
    """What the two lines are at a nixpkgs revision. Raises when it could not be read."""
    p = subprocess.run(["nix", "eval", "--impure", "--json", "--expr", KERNELS_EXPR % rev],
                       capture_output=True, text=True, timeout=5 * 60)
    if p.returncode != 0:
        raise ValueError("nix eval rc=%d: %s" % (p.returncode, (p.stderr or "")[-200:]))
    return json.loads(p.stdout)


def read_kernel_moves(cwd: str | None = None) -> dict | None:
    """What this press's lock does to the two lines: None when nixpkgs did not move, else
    {"old": …, "new": …}, or {"unread": why}. It only names what moved, so what it could not
    read must never stop the run: the title says so, and the kernels land the same."""
    cwd = cwd or WORK_DIR
    try:
        head = subprocess.run(["git", "show", "HEAD:flake.lock"], capture_output=True, text=True,
                              cwd=cwd, timeout=60, check=True).stdout
        before = nixpkgs_rev(json.loads(head))
        with open(os.path.join(cwd, "flake.lock")) as fh:
            after = nixpkgs_rev(json.load(fh))
        if before == after:
            return None
        return {"old": kernels_at(before), "new": kernels_at(after)}
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
        return {"unread": "%s: %s" % (type(e).__name__, str(e)[:200])}


def kernel_title_suffix() -> str:
    """'; kernels: latest 7.3 → 7.3.1, default 6.18.59 → 6.18.60', with `(new line)` when a
    line changes, and `; kernels unread` when the read failed. Nothing when neither moved.
    Pure over _state."""
    k = _state.get("kernels")
    if not k:
        return ""
    if k.get("unread"):
        return "; kernels unread"
    line = lambda v: ".".join(str(v).split(".")[:2])  # noqa: E731
    parts = ["%s %s → %s%s" % (t, k["old"].get(t), k["new"].get(t),
                               "" if line(k["old"].get(t)) == line(k["new"].get(t))
                               else " (new line)")
             for t in ("latest", "default") if k["old"].get(t) != k["new"].get(t)]
    return "; kernels: %s" % ", ".join(parts) if parts else ""


def moved_clause(label: str, names: list, compact: bool) -> str:
    """'; recipes: nginx, redis', or '; recipes: 2 moved' when compact — a list the title
    has no room for is counted, never cut mid-name. Pure."""
    if not names:
        return ""
    return "; %s: %s" % (label, "%d moved" % len(names) if compact and len(names) > 1
                         else ", ".join(names))


def fit_title(title: str) -> str:
    """The backstop at the one door every MR title passes (open_or_refresh_mr — all six
    repos, create and refresh): a title GitLab would refuse is cut to TITLE_MAX with '…',
    never sent whole. The composers keep it meaningful first (mr_title counts its lists).
    Pure."""
    return title if len(title) <= TITLE_MAX else title[:TITLE_MAX - 1] + "…"


def mr_title(lock_moved_: bool, summary: str) -> str:
    """The whole subject: base + gitlab + sidecar + recipes — `press: recipes: kestra, …`
    when only recipes moved (the first part-2 press, `5185cee3`, read `press: recipes;
    recipes: kestra, …` — the word twice), `press: flake.lock — nixpkgs; recipes: nginx`
    when the lock moved too. Past TITLE_MAX its lists collapse to counts (`recipes: 13
    moved`); the MR body keeps every name. Pure over _state."""
    def compose(compact: bool) -> str:
        t = (press_title(lock_moved_, summary) + kernel_title_suffix() + gitlab_title_suffix()
             + recipes_title_suffix(compact) + images_title_suffix(compact)
             + sources_title_suffix(compact))
        return t.replace("press; ", "press: ", 1) if t.startswith("press; ") else t
    title = compose(False)
    return fit_title(title if len(title) <= TITLE_MAX else compose(True))


def _git(*args, cwd=None):
    # cwd resolves at CALL time — a def-time default would freeze WORK_DIR before
    # main()'s dry-run redirect.
    subprocess.run(["git", *args], check=True, cwd=cwd or WORK_DIR)


def red(point: str, reason: str, cancelled: bool = False) -> "NoReturn":
    verdict = "cancelled" if cancelled else "red"
    write_state(point, reason, verdict=verdict)  # MODE-aware: round 2 reds `pi_round`
    what = "Pi round" if MODE == "pi-round" else "update run"
    # A round-1 red leaves the gated aarch64 MRs open and unmerged — say so, by name:
    # the next press refreshes them; nothing lands them meanwhile.
    left = gated_pis() if MODE != "pi-round" else []
    ntfy("%s %s at point %s: %s%s" % (what, verdict.upper(), point, reason,
                                      " — Pi MRs left open, unmerged: %s" % ", ".join(left)
                                      if left else ""))
    # A run that ends here deletes the press's note on the way out, after the page: where
    # GitLab is up — before the ladder, or after it — the boxes stop reading it at once; where it
    # is dark, the note lapses at its expiry, which is the guarantee this only shortens. Only the
    # run that holds the record has a note to clear (a refused press reads the last run's).
    if MODE != "pi-round" and _HOLDS_RECORD:
        try:
            clear_note(timeout=15)
        except Exception as e:  # noqa: BLE001 — the red stands whatever the cleanup does
            print("[update-press] the press's note was not deleted on the way out (%s); it "
                  "lapses at its expiry" % _clip(e))
    sys.exit("update-press: %s at %s — %s" % (verdict, point, reason))


# --- point 0 ---------------------------------------------------------------------

def drill_note(drill: str, mode: str) -> str:
    """Pure (self-tested): what an armed drill's announcement says on THIS unit — the
    drilled point, what the run does there, and, when the drill's exit belongs to the
    OTHER unit, that this one proceeds normally. `''` means nothing is armed. Never
    raises on an unknown name: the refusal is the caller's job and stops the run; a
    receipt line must not be the thing that crashes it."""
    if not drill:
        return ""
    if drill not in KNOWN_DRILLS:
        return "%s is not a known drill" % drill
    point, what = KNOWN_DRILLS[drill]
    if DRILL_MODE[drill] != mode:
        return ("%s is armed, but its exit is %s on the %s unit — THIS run takes it "
                "nowhere and proceeds normally" % (drill, point, DRILL_MODE[drill]))
    return "%s at %s — %s" % (drill, point, what)


def announce_drill():
    """The press's drill gate, at the point where nothing has been touched yet: refuse
    an unknown name, announce a known one.

    It lived at `5-config` until 2026-09-05, and that was wrong twice. The sibling
    resolve is point 2, so `vendor-hold` would have acted a full point BEFORE the run
    said it was drilling; and a TYPO'd name reddened only after the resolve, the gate
    and the merge had all happened — the opposite of the estate's own rule, which is to
    refuse by name where the refusal is free (the red table's `0-3 | zero — nothing
    touched`, and `REQUIRED_TOOLS` right below). The round keeps its own copy: it is a
    separate unit with a separate drop-in, and `preflight()` never runs there."""
    if not PRESS_DRILL:
        return
    if PRESS_DRILL not in KNOWN_DRILLS:
        red("0-preflight", "unknown PRESS_DRILL %r (known: %s) — refusing the press; "
            "remove the runtime drop-in" % (PRESS_DRILL, ", ".join(sorted(KNOWN_DRILLS))),
            cancelled=True)
    note = drill_note(PRESS_DRILL, MODE)
    write_state("0-preflight", "DRILL ARMED: %s" % note)
    ntfy("update run: DRILL ARMED — %s. On purpose (the done-means proof)." % note)


def missed_containers(live, stop_units, keep=KEEP_UP):
    """ADR-0080 rule 4's read side: lane-1 containers ACTIVE on this box that 5.2's
    eval-baked list does not name. Pure so the self-test can prove it — the drift it
    guards against (a container declared without teaching update-press.nix) is
    invisible from either side alone, and its consequence is silent: the service
    would run live from 5.2 through 5.4 and be snapshotted mid-write."""
    return sorted(set(live) - set(stop_units)
                  - {"container@%s.service" % n for n in keep})


def active_container_units():
    """Concrete lane-1 units on this box. NixOS writes them as `container@<name>`
    (nameValuePair, nixos-containers.nix:1055), so the glob is exact — the same
    dialect point 6 checks for failures."""
    out = _sctl("list-units", "--state=active", "--plain", "--no-legend",
                "container@*.service").stdout
    return [ln.split()[0] for ln in out.splitlines() if ln.strip()]


def active_service_units() -> list:
    """Every ACTIVE service unit in both dialects (ADR-0080 rule 4) — what 5.2 and
    point 6 compare KEEP_UP_UNITS against."""
    return [ln.split()[0]
            for g in ("manamesh-pod-*.service", "container@*.service")
            for ln in _sctl("list-units", "--state=active", "--plain", "--no-legend",
                            g).stdout.splitlines() if ln.strip()]


def kept_down(active: list, keep_units=None) -> list:
    """Pure (self-tested): the keep-up units that are NOT active, whichever dialect
    eval resolved them to. An EMPTY keep list is a broken bake, not "nothing to keep":
    it returns a sentinel so the caller refuses instead of passing a check it never
    made (the 2026-09-02 red, generalised: the check must read the units the bake
    resolved, never a name spelled in this file)."""
    keep = KEEP_UP_UNITS if keep_units is None else keep_units
    if not keep:
        return ["<KEEP_UP_UNITS unset>"]
    live = set(active)
    return [u for u in keep if u not in live]


def landing_in_progress(active: list) -> str:
    """Pure (self-tested): the previous run's units that must be idle before a new
    press may write the shared state file. One change in flight — a press started
    while the resume tail or the Pi round is still landing would overwrite the
    narrative of a run that is still going."""
    return " ".join(u for u in (RESUME_UNIT, PI_ROUND_UNIT) if u in active)


# Every binary the press shells out to, and — the half that bit — every binary ITS
# tools shell out to and do not carry themselves. A wrapper is not a dependency
# closure: `prefetch-yarn-deps` prefixes only nix-prefetch-git + coreutils, so `tar`
# (its git-dep branch) and `nix-hash` (its hashing step) are inherited from whoever
# runs it, and a lock whose deps are all registry tarballs never reaches the tar
# branch at all — the gap is invisible until one lock entry resolves to a git repo.
# Point 0 is the cheapest home for it: nothing is touched yet, and a missing tool is
# a config error, never a wait.
REQUIRED_TOOLS = {
    "git": "the workspace and every sibling repo",
    "nix": "flake update and eval",
    "systemctl": "the pod ladder and the box's own units",
    "ssh": "the reboot lane (nas, kopia)",
    "nix-prefetch-docker": "the path-ruled picker's image prefetch",
    "nix-prefetch-git": "the source walk's tree prefetch",
    "prefetch-yarn-deps": "a source pin's yarn offline cache",
    "tar": "prefetch-yarn-deps' git-dep branch — NOT in its own wrapper",
    "nix-hash": "prefetch-yarn-deps' hashing step — NOT in its own wrapper",
    "journalctl": "point 6's read of 5.8's receipt — the safe-reboot unit's own lines "
                  "from the boot the run recorded",
    "manamesh-follow": "every download's wait — result, stall or ceiling — and the Pi "
                       "round's floor (modules/follow)",
    "gpgv": "nixci's runner: GitLab's signature on the release's release.sha256",
    "nix-prefetch-url": "nixci's runner: the release binary's bytes against that checksum",
}


def missing_tools(which=shutil.which) -> list:
    """Pure (self-tested): the REQUIRED_TOOLS absent from PATH, in declaration order."""
    return [t for t in REQUIRED_TOOLS if which(t) is None]


def landing_units() -> str:
    """The previous run's units still landing, read now (landing_in_progress's verdict)."""
    return landing_in_progress(
        [u for u in (RESUME_UNIT, PI_ROUND_UNIT)
         if _sctl("is-active", "--quiet", u).returncode == 0])


def claim_run():
    """A new press's first act: the one-change-in-flight check, whose pass is what makes the
    record this run's (hold_record). A press refused here pages and exits, and the record
    stays the landing run's — this check used to run after `0-preflight` had already written
    over the record of the run it then found still landing."""
    busy = landing_units()
    if busy:
        red("0-preflight", "the previous run is still landing (%s active) — one change "
            "in flight; press again when it has concluded" % busy, cancelled=True)
    hold_record()


def preflight(token: str):
    write_state("0-preflight", "checking tools, kopia + forge")
    announce_drill()  # before anything is touched — vendor-hold acts at point 2
    gone = missing_tools()
    if gone:
        red("0-preflight", "tool(s) missing from the press's PATH: %s — teach the "
            "wrapper in hosts/msa2/update-press.nix (%s)"
            % (", ".join(gone),
               "; ".join("%s: %s" % (t, REQUIRED_TOOLS[t]) for t in gone)),
            cancelled=True)
    # Cheapest possible home for the rule-4 cross-check: point 0's red costs nothing
    # (the red table's "0-3 | zero — nothing touched"), and a config error is a
    # refuse, not a defer — there is nothing to wait for.
    missed = missed_containers(active_container_units(), STOP_UNITS)
    if missed:
        red("0-preflight", "lane-1 container(s) active but missing from 5.2's stop "
            "list: %s — they would run live through the backup window and be "
            "snapshotted mid-write; teach hosts/msa2/update-press.nix (ADR-0080 "
            "rule 4)" % " ".join(missed), cancelled=True)
    # The ladder's two callers name units EVAL declared (update-press.nix asserts they
    # exist at build). A name that no longer resolves on the running generation is a
    # config error, and it refuses HERE — the one point every shape of the run passes
    # through, with nothing touched — not at 5.2 with the merge landed, or at 5.8 with
    # the estate stopped.
    # The press's note: the boxes that read it are named in SIBLINGS, so the names it is written
    # by must be baked beside them (update-press.nix, from estate-lib's press-note.nix).
    readers = [r["name"] for r in note_siblings()]
    if readers and not (NOTE_BRANCH and NOTE_FILE and NOTE_LIFE_S and NOTE_DELIVERY_S
                        and NOTE_MIN_LEFT_S):
        red("0-preflight", "%s read the press's note, and its branch, file or timings are not "
            "baked (PRESS_NOTE_*) — hosts/msa2/update-press.nix takes them from estate-lib's "
            "press-note.nix" % ", ".join(readers), cancelled=True)
    for u in (STOP_UNIT, SAFE_REBOOT_UNIT):
        if not u or _sctl("cat", u).returncode != 0:
            red("0-preflight", "the ladder's unit %r is not declared on this box — 5.2 "
                "and 5.8 are callers of modules/stop-pods.nix's and modules/safe-stop.nix's "
                "units (hosts/msa2/update-press.nix names them)" % u, cancelled=True)
    host_port = urllib.parse.urlparse(KOPIA_SERVER)
    try:
        socket.create_connection((host_port.hostname, host_port.port or 443),
                                 timeout=10).close()
    except OSError as e:
        red("0-preflight", "kopia unreachable at %s (%s) — no kopia, no update "
            "(ADR-0073 rule 12)" % (KOPIA_SERVER, e), cancelled=True)
    try:
        _api("", token)  # project GET: proves forge reachability AND the credential
    except Exception as e:  # noqa: BLE001 — any failure here is the same verdict
        red("0-preflight", "forge unreachable or token rejected (%s)" % e, cancelled=True)
    # The sibling credentials get the same proof BEFORE anything is touched — a press
    # that would resolve manamesh and then die on a sibling's token at point 2 leaves
    # half a resolve behind; all-or-nothing at point 0 keeps the cancel free.
    for repo in SIBLINGS:
        t = read_token(repo["token_file"], repo["name"])
        try:
            _api("", t, base=repo["api"], project=repo["project"])
        except Exception as e:  # noqa: BLE001 — same verdict
            red("0-preflight", "%s unreachable or token rejected on %s (%s)"
                % (repo["name"], repo["api"], e), cancelled=True)
    # Last, because it is the one read that can wait: every config error above refuses first.
    preflight_estate()


# --- point 0's reads of the estate, and the ladder's door ([[press-preflight-reads]]) ----------

def estate_reds(eps, passing=REBOOT_DEBT_ROWS) -> tuple:
    """Pure (self-tested): the status page as point 0 reads it — (the red rows that hold the
    press, the red rows that pass because the press's own reboot clears them)."""
    reds = red_keys(eps)
    return [k for k in reds if k not in passing], [k for k in reds if k in passing]


def disk_pct(st) -> int:
    """Pure (self-tested): `df`'s Use% from a statvfs result — used over used plus what an
    unprivileged writer may still take, rounded UP, which is how hosts_msa2's publisher reads it
    (89.01 is 90). A filesystem that reports no blocks is a reading the press could not take."""
    used = st.f_blocks - st.f_bfree
    total = used + st.f_bavail
    if total <= 0:
        raise ValueError("statvfs reports %d usable blocks" % total)
    return -(-used * 100 // total)


def read_disk_pct() -> int:
    return disk_pct(os.statvfs(DISK_PATH))


def ask_netbird(base: str):
    """One request to NetBird's management, without a token: the HTTP status it answered with,
    or the exception that stood in for an answer (a refused connection, a timeout)."""
    try:
        with urllib.request.urlopen(base.rstrip("/") + "/api/peers",
                                    timeout=NETBIRD_TIMEOUT_S) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception as e:  # noqa: BLE001 — no answer, in whatever words the socket gives
        return e


def mesh_verdict(got) -> str | None:
    """Pure (self-tested): None when NetBird's management answered as it does while it is up,
    else what it did instead. `got` is the HTTP status it answered with, or the exception that
    stood in for an answer."""
    if isinstance(got, int):
        return None if got in NETBIRD_UP_CODES else "it answered HTTP %d" % got
    if isinstance(got, urllib.error.URLError):
        return "no answer: %s" % _clip(got.reason)
    return "no answer: %s: %s" % (type(got).__name__, _clip(got))


def drill_reds(drill: str, held: list) -> list:
    """Pure (self-tested): preflight-red's seam — the real read's red rows, and one more."""
    return held + ["drill_preflight-red"] if drill == "preflight-red" else held


def drill_disk_limit(drill: str, limit: int) -> int:
    """Pure (self-tested): preflight-disk's seam — the real reading, held to 1 %."""
    return 1 if drill == "preflight-disk" else limit


def drill_netbird(drill: str, point: str, nth: int, base: str) -> str:
    """Pure (self-tested): the NetBird drills' seam — the address the nth read (from 1) at
    `point` asks: DRILL_DEAD_URL on every read of point 0 under preflight-netbird and on the
    first two of the ladder's door under ladder-netbird, NetBird itself on every other."""
    if (drill == "preflight-netbird" and point == "0-preflight") or \
            (drill == "ladder-netbird" and point == "4-mesh" and nth <= 2):
        return DRILL_DEAD_URL
    return base


def estate_wait(point: str, read, max_s: int, poll_s: int = None, clock=None, sleep=None):
    """Hold `point` while `read()` names a problem — [] is the go — reading again every poll_s up
    to max_s, and writing the station only when what it says has changed. Returns (seconds
    waited, what the first read named, what the last read still named): the last is [] when the
    problems cleared, and the caller refuses on anything else."""
    poll_s = ESTATE_POLL_S if poll_s is None else poll_s
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    start, until = clock(), int(time.time()) + max_s
    first, said = None, None
    while True:
        problems = list(read())
        waited = int(clock() - start)
        if first is None:
            first = problems
        if not problems or waited >= max_s:
            return waited, first, problems
        line = ("waiting — %s; read again every %d s, and refused at %s if it has not cleared"
                % ("; ".join(problems), poll_s, _hms(until)))
        if line != said:
            write_state(point, line)
            said = line
        sleep(poll_s)


def record_estate_wait(point: str, waited: int, first: list):
    """A station that waited on the estate, kept for the receipt (estate_wait_note)."""
    _state.setdefault("estate_waits", []).append(
        {"point": point, "waited_s": waited, "for": "; ".join(first)[:300]})
    _flush()


def estate_wait_note(st: dict) -> str:
    """Pure (self-tested): the receipt's clause for a station that waited on the estate — EMPTY
    when none did, so an ordinary receipt reads as it did."""
    ws = [w for w in (st or {}).get("estate_waits") or [] if isinstance(w, dict)]
    if not ws:
        return ""
    return (" Waited on the estate: %s."
            % "; ".join("%s %d s for %s" % (w.get("point", "?"), w.get("waited_s") or 0,
                                           w.get("for", "?")) for w in ws))


def preflight_estate():
    """Point 0's reads of the estate, after its config checks — what a person read before the
    button (update-guide.md, During a press). msa2's root disk refuses at once; a red row on the
    status page, or a NetBird that does not answer, holds the press for up to ESTATE_WAIT_S and is
    then refused by name. Nothing has been touched yet, so every refusal is free."""
    try:
        pct = read_disk_pct()
    except (OSError, ValueError) as e:
        red("0-preflight", "msa2's root disk could not be read (%s) — a reading the press could "
            "not take is not one under its limit" % _clip(e), cancelled=True)
    limit = drill_disk_limit(PRESS_DRILL, DISK_LIMIT_PCT)
    if pct >= limit:
        red("0-preflight", "msa2's root disk is at %d %% and the press refuses at %d %%: the row "
            "turns red at 90, and the landing and the Pi round's fetch each take a step of their "
            "own — make the space first (update-guide.md, During a press)" % (pct, limit),
            cancelled=True)
    seen = {"n": 0, "rows": 0, "passed": [], "code": None}

    def read():
        seen["n"] += 1
        problems = []
        try:
            eps = gatus_statuses(results=1)
            held, seen["passed"] = estate_reds(eps)
            seen["rows"] = len(eps)
            held = drill_reds(PRESS_DRILL, held)
            if held:
                problems.append("%s red on the status page" % ", ".join(sorted(held)))
        except Exception as e:  # noqa: BLE001 — unread holds the press; it is never a pass
            problems.append("the status page could not be read (%s)" % _clip(e))
        got = ask_netbird(drill_netbird(PRESS_DRILL, "0-preflight", seen["n"],
                                        NETBIRD_MANAGEMENT))
        why = mesh_verdict(got)
        if why:
            problems.append("NetBird's management did not answer as it does while it is up "
                            "(%s)" % why)
        else:
            seen["code"] = got
        return problems

    write_state("0-preflight", "reading the estate: the status page, NetBird's management — "
                "msa2's root disk is at %d %%" % pct)
    waited, first, still = estate_wait("0-preflight", read, ESTATE_WAIT_S)
    if still:
        red("0-preflight", "%s — still so after %d s of waiting: the press refuses, nothing "
            "touched" % ("; ".join(still), waited), cancelled=True)
    if waited:
        record_estate_wait("0-preflight", waited, first)
    write_state("0-preflight", "the estate as a person reads it before the button: %s, msa2's "
                "root disk at %d %%, NetBird's management answering (HTTP %s)%s"
                % ("every row green (%d)" % seen["rows"] if not seen["passed"] else
                   "every row green (%d) but %s — reboot debt, which this press's reboots clear"
                   % (seen["rows"], ", ".join(seen["passed"])),
                   pct, seen["code"], "; it waited %d s for that" % waited if waited else ""))


def mesh_door(landed: str):
    """Station 4-mesh, the last before 5.2 stops the services: NetBird's management must answer,
    or every peer the ladder restarts stays off the mesh until it does (ntfy, 14½ min on
    2026-10-12 — [[landing-restarts-peer-in-netbird-outage]]). Point 0 asked too, but the gate
    alone can take an hour and a half. Held for up to ESTATE_WAIT_S, then the run stops red with
    nothing stopped. A wait that used up the press's note goes back to 4-note, which writes it
    again by its own plan, and NetBird is asked once more after it, inside what is left of the
    bound — the walk's going back is a rebase's too (walk_acts)."""
    seen = {"n": 0, "code": None}

    def read():
        seen["n"] += 1
        got = ask_netbird(drill_netbird(PRESS_DRILL, "4-mesh", seen["n"], NETBIRD_MANAGEMENT))
        why = mesh_verdict(got)
        if why:
            return ["NetBird's management did not answer as it does while it is up (%s)" % why]
        seen["code"] = got
        return []

    waited, first, still = estate_wait("4-mesh", read, ESTATE_WAIT_S)
    if waited and not still:
        record_estate_wait("4-mesh", waited, first)
        n = _state.get("note")
        if n and any(v == "written" for v in n["repos"].values()) \
                and note_plan(n["written_s"], n["until"], int(time.time()))[0] == "renew":
            note_wait()
            more, _, still = estate_wait("4-mesh", read, max(ESTATE_WAIT_S - waited, 0))
            waited += more
    if still:
        red("4-mesh", "%s — still so after %d s of waiting: the ladder did not start and nothing "
            "was stopped or rebooted; %s stays staged on msa2, nas and kopia, and the next press "
            "runs the ladder to finish it" % ("; ".join(still), waited, landed[:8]))
    write_state("4-mesh", "NetBird's management answered (HTTP %s)%s — the ladder starts"
                % (seen["code"], " after %d s of waiting" % waited if waited else ""))


# --- point 2 ---------------------------------------------------------------------

def ensure_workspace():
    if not os.path.isdir(os.path.join(WORK_DIR, ".git")):
        os.makedirs(os.path.dirname(WORK_DIR), exist_ok=True)
        subprocess.run(["git", "clone", "--branch", "main", REPO_URL, WORK_DIR],
                       check=True)
    _git("remote", "set-url", "origin", REPO_URL)
    _git("fetch", "origin", "main")
    _git("checkout", "-B", BRANCH, "origin/main")


def flake_update() -> str:
    p = subprocess.run(["nix", "flake", "update"], capture_output=True, text=True,
                       cwd=WORK_DIR)
    if p.returncode != 0:
        red("2-resolve", "`nix flake update` failed (rc=%d): %s"
            % (p.returncode, (p.stderr or p.stdout)[-400:]))
    return (p.stderr.strip() or p.stdout.strip())


# --- point 2, the path-ruled picker ([[gitlab-update-path]] MR 4) -----------------
# The press's ONE version-discovery exception (ADR-0075 amendment, 2026-08-21):
# services whose upgrades carry PATH RULES get their versions chosen here, one legal
# hop per press. gitlab is the first entry; the next path-ruled service (nextcloud's
# no-major-skip) adds a rule function and recipes, not a redesign. Everything else
# keeps riding flake.lock, and version discovery for ordinary services stays
# deliberately unbuilt ([[update-one-press]]'s ⭐).
#
# Fail-closed the SOFT way: any unreadable input (stop list, tag list, the nixci
# runner version, a prefetch) HOLDS gitlab by name and the rest of the press
# proceeds — a gitlab problem must never cancel the kernel's update. The admission
# tickets stay the merge backstop; the one-way doors stay the switch backstop.
#
# nixci's runner floor is one of the path's rules ([[gitlab-runner-floor]]): it decides
# which versions are candidates, and never vetoes the pick after it. Until 2026-10-26 it
# vetoed — the pick took 19.5.1, the floor failed it, and both GitLabs stood on 19.4.2
# for two weeks while 19.4.3, a critical patch release inside the floor, went untaken. A
# newer version the floor keeps out rides the receipt with the runner version it needs.
#
# And since 2026-10-27 the picker MOVES that runner ([[gitlab-runner-floor]] part 2, Daniel's
# call): nixci's pin is GitLab's own release binary, and each press moves GitLab and it as a
# PAIR — GitLab to the newest legal step whose runner GitLab has published and the running
# runner allows, nixci's runner to the newest patch of that same minor. Only a new major
# turns the order around (`runner_plan`). nixpkgs' source build, the runner's home until
# then, stood on 19.2.1 from 2026-08-11 while GitLab shipped 19.5 — a required stop.
#
# The picker moves VERSIONS only. A same-tag digest refresh is deliberately not
# watched (gitlab's -ee.0 tags are immutable in practice), so a no-hop press
# downloads nothing; a vendor re-tag, if it ever happens, rides a hand MR.

UPGRADE_PATH_URL = os.environ.get(
    "UPGRADE_PATH_URL",
    "https://gitlab.com/gitlab-org/gitlab/-/raw/master/config/upgrade_path.yml")
HUB_TAGS_URL = "https://hub.docker.com/v2/repositories/%s/tags?page_size=100&name=%s"
RUNNER_MINOR_LAG_MAX = 2  # lockstep with ci/gitlab-upgrade-ticket.sh + forgepi's ticket

# The gitlab pair's recipes. manamesh paths are relative to WORK_DIR and written by
# resolve_gitlab; the forgepi one is written by resolve_siblings into that sibling's
# checkout (its workspace does not exist yet when the decision is computed).
GITLAB_SERVER_RECIPES = [
    {"repo": "manamesh", "path": "app/gitlab/image.nix", "arch": "amd64"},
    {"repo": "forgepi", "path": "app/forge/image.nix", "arch": "arm64"},
]
GITLAB_RUNNER_RECIPE = {"repo": "manamesh", "path": "app/gitlab-runner/image.nix",
                        "arch": "amd64"}

# nixci's runner pin (nixci modules/gitlab-runner-release.nix), written by resolve_siblings into
# that sibling's checkout like the forge's recipe. Its contract is two lines, `version` and
# `hash`, each exactly once. The hash is GitLab's own, from the release's release.sha256, taken
# only when GitLab's signature on that file checks out against the pinned release key, and
# written only when the downloaded bytes hash to it.
NIXCI_RUNNER_PIN = {"repo": "nixci", "path": "modules/gitlab-runner-release.nix"}
RUNNER_RELEASE_URL = ("https://s3.dualstack.us-east-1.amazonaws.com/gitlab-runner-downloads/"
                      "v%s/%s")
RUNNER_BINARY = "binaries/gitlab-runner-linux-amd64"
# GitLab's package signing key, which also signs every release.sha256
# (docs.gitlab.com/runner/install/linux-repository, read 2026-10-27). The armored key ships
# beside this script (gitlab-runner-release-key.asc) and hosts/msa2/update-press.nix dearmors it
# into RUNNER_KEYRING. It expires 2027-02-26: once GitLab extends or replaces it, the key file
# needs a hand MR, and until then the runner's move holds by name — it never passes unchecked.
RUNNER_KEY_FPR = "931DA69CFA3AFEBBC97DAA8C6C57C29C6BA75A4E"
RUNNER_KEYRING = os.environ.get("RUNNER_KEYRING", "")


def parse_runner_pin(text: str) -> dict:
    """nixci's runner pin → {version, hash}: each attr exactly once, a literal double-quoted
    string, the version X.Y.Z — the contract nixci's file and rewrite_runner_pin share. Pure."""
    out = {}
    for field in ("version", "hash"):
        m = re.findall(r'^\s*%s\s*=\s*"([^"]+)"\s*;' % field, text, re.M)
        if len(m) != 1:
            raise ValueError("runner pin %s: %d matches (want exactly 1)" % (field, len(m)))
        out[field] = m[0]
    if not re.fullmatch(r"\d+\.\d+\.\d+", out["version"]):
        raise ValueError("runner pin version %r is not X.Y.Z" % out["version"])
    return out


def rewrite_runner_pin(text: str, version: str, hash_: str) -> str:
    """Line-targeted rewrite of the pin's two lines; anything but one replacement each means
    the file left the contract — refuse. Pure."""
    for field, val in (("version", version), ("hash", hash_)):
        pat = re.compile(r'^(\s*%s\s*=\s*")[^"]*(";)' % field, re.M)
        text, n = pat.subn(lambda m, v=val: m.group(1) + v + m.group(2), text)
        if n != 1:
            raise ValueError("runner pin %s: %d replacements (want exactly 1)" % (field, n))
    return text


def hex_to_sri(hexdigest: str) -> str:
    """A sha256 in hex, as release.sha256 lists it → the SRI string the pin holds. Pure."""
    if not re.fullmatch(r"[0-9a-f]{64}", hexdigest):
        raise ValueError("sha256 %r is not 64 lowercase hex digits" % hexdigest)
    return "sha256-" + base64.b64encode(bytes.fromhex(hexdigest)).decode()


def release_sha256_entry(sums: str, name: str = RUNNER_BINARY) -> str:
    """release.sha256 → the hex digest of `name`: exactly one `<hex> <name>` line, or refuse —
    a missing or doubled entry is a checksum file that does not say what the pin needs. Pure."""
    hits = [f[0] for f in (ln.split() for ln in sums.splitlines())
            if len(f) == 2 and f[1] == name]
    if len(hits) != 1:
        raise ValueError("release.sha256 lists %s %d times (want exactly 1)"
                         % (name, len(hits)))
    return hits[0]


def gpg_status_verdict(status: str, fpr: str):
    """gpgv's --status-fd output → None when the signature is GOOD and VALID and the key's
    primary fingerprint is `fpr`, else the reason to refuse. A bad signature, an expired,
    revoked or unknown key, and a valid signature by any other key are all refusals. Pure."""
    lines = [ln.split() for ln in status.splitlines() if ln.startswith("[GNUPG:] ")]
    kinds = {ln[1] for ln in lines if len(ln) > 1}
    for bad in ("BADSIG", "EXPKEYSIG", "EXPSIG", "REVKEYSIG", "ERRSIG", "NO_PUBKEY"):
        if bad in kinds:
            return "signature %s" % bad
    if "GOODSIG" not in kinds:
        return "no good signature in gpgv's status"
    valid = [ln for ln in lines if len(ln) > 2 and ln[1] == "VALIDSIG"]
    if len(valid) != 1:
        return "%d VALIDSIG lines in gpgv's status (want exactly 1)" % len(valid)
    primary = valid[0][-1]   # the line closes on the signing key's PRIMARY fingerprint
    if primary.upper() != fpr.upper():
        return "signed by %s, not GitLab's release key %s" % (primary, fpr)
    return None


def parse_recipe(text: str) -> dict:
    """The recipe contract (one attr per line, literal double-quoted strings — the
    same contract both tickets and both doors parse): each field exactly once."""
    out = {}
    for field in ("imageName", "imageDigest", "finalImageTag"):
        m = re.findall(r'^\s*%s\s*=\s*"([^"]+)"\s*;' % field, text, re.M)
        if len(m) != 1:
            raise ValueError("recipe %s: %d matches (want exactly 1)" % (field, len(m)))
        out[field] = m[0]
    return out


def recipe_version(tag: str) -> str:
    """`19.2.2-ee.0-<digest12>` / `v19.2.1-<digest12>` / `19.3.0-ee.0` → X.Y.Z —
    the tickets' strip chain."""
    v = tag.split("-")[0].lstrip("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", v):
        raise ValueError("unparsable version in tag %r" % tag)
    return v


def _mm(v: str) -> tuple:
    p = v.split(".")
    return (int(p[0]), int(p[1]))


def _vt(v: str) -> tuple:
    return tuple(int(x) for x in v.split("."))


def parse_stops(yml: str) -> list:
    """upgrade_path.yml → ['17.5', …]: the ticket's fail-closed parse, ported — a
    minor binds only to the immediately-preceding unbound major, and the 17.5 canary
    guards schema drift (absence = the stop list is UNKNOWN, never an empty green)."""
    stops, pending = [], None
    for ln in yml.splitlines():
        m = re.match(r"^-\s+major:\s*(\d+)\s*$", ln)
        if m:
            pending = m.group(1)
            continue
        m = re.match(r"^\s+minor:\s*(\d+)\s*$", ln)
        if m and pending is not None:
            stops.append("%s.%s" % (pending, m.group(1)))
            pending = None
    if "17.5" not in stops:
        raise ValueError("parsed %d stops without the 17.5 canary — schema drift; "
                         "the stop list is UNKNOWN" % len(stops))
    return stops


def pick_target(current: str, stops: list, available: list) -> tuple:
    """The gitlab path rule, pure: the highest available version reachable in ONE
    legal jump — never below current, never across an unvisited required stop
    (landing ON a stop is legal). Returns (target, reason); target == current means
    nothing to do (the reason says why)."""
    cur_v, cur_mm = _vt(current), _mm(current)
    legal = [v for v in available
             if _vt(v) > cur_v
             and not any(cur_mm < _mm(s) < _mm(v) for s in stops)]
    if not legal:
        newest = max(available, key=_vt) if available else current
        if _vt(newest) > cur_v:
            return (current, "newer %s exists but no published version lands on or "
                             "before the next required stop — held" % newest)
        return (current, "%s is the newest published version" % current)
    target = max(legal, key=_vt)
    at_stop = _mm(target) in [_mm(s) for s in stops]
    behind = [v for v in available if _vt(v) > _vt(target)]
    note = ("the next required stop (%d newer version(s) wait behind it)"
            % len(behind) if at_stop and behind else "the newest in one legal hop")
    return (target, "%s → %s — %s" % (current, target, note))


def runner_floor(target: str, runner_v: str) -> tuple:
    """The pairing floor for the ONE gitlab-runner daemon (nixci) that gates BOTH
    instances' repos: same major hard, at most 2 minors behind the target, ahead
    allowed — the tickets' rule, checked BEFORE any MR opens. It decides which
    versions are candidates at all (`floor_cap`), so a version it fails waits for a
    later press instead of becoming a press-cancelling gate red."""
    t, r = _mm(target), _mm(runner_v)
    if r[0] != t[0]:
        return (False, "nixci runner %s vs target %s: MAJOR mismatch" % (runner_v, target))
    lag = t[1] - r[1]
    if lag > RUNNER_MINOR_LAG_MAX:
        return (False, "nixci runner %s is %d minors behind target %s (floor %d)"
                % (runner_v, lag, target, RUNNER_MINOR_LAG_MAX))
    return (True, "nixci runner %s paired (lag %d ≤ %d)"
            % (runner_v, max(lag, 0), RUNNER_MINOR_LAG_MAX))


def runner_needed(version: str) -> str:
    """Pure: the oldest runner major.minor `version` pairs with — the receipt's
    'waits until nixci's runner reaches X.Y'."""
    t = _mm(version)
    return "%d.%d" % (t[0], max(t[1] - RUNNER_MINOR_LAG_MAX, 0))


def floor_cap(base: str, stops: list, available: list, runner_v: str,
              runner_versions: list) -> tuple:
    """Pure: the pick under nixci's runner floor and the pair rule. The candidates are the
    versions the RUNNING runner pairs with (the floor) whose own runner GitLab has published
    (the pair: nixci's runner takes that minor in the same press), so the target is the
    highest of THEM one legal hop allows — ADR-0075's rule, the floor and the pair among the
    path's rules. Returns (target, reason, waits): `reason` is the pick's own over the
    candidates; `waits` names the hop kept out and what it waits for, or '' when nothing is
    kept out. What nixci's runner does about it this press is its own clause
    (runner_clause)."""
    target, reason = pick_target(base, stops,
                                 [v for v in available if runner_floor(v, runner_v)[0]
                                  and pick_runner(v, runner_versions)])
    free = pick_target(base, stops, available)[0]
    if _vt(free) <= _vt(target):
        return (target, reason, "")
    if not runner_floor(free, runner_v)[0]:
        return (target, reason, "%s waits until nixci's runner (%s) reaches %s"
                % (free, runner_v, runner_needed(free)))
    return (target, reason, "%s waits for GitLab's %d.%d runner, not published yet"
            % ((free,) + _mm(free)))


def runner_plan(target: str, free: str, daemon, runner_versions: list) -> tuple:
    """Pure: nixci's runner for this press — (version or None, why). The pair: the newest
    runner patch in the minor GitLab stands on after this press (`target`). The one
    exception is a new major: the floor lets no GitLab of a newer major pass a runner of the
    old one, so when the next legal step (`free`, the path's pick before the floor) is in a
    newer major than the running runner (`daemon`), the runner crosses first, into that
    step's minor, and GitLab follows on the next press. None = GitLab has published no runner
    in that minor yet."""
    if daemon and _mm(free)[0] > _mm(daemon)[0]:
        return (pick_runner(free, runner_versions),
                "crosses to %d.%d ahead of GitLab %s — no %d.x GitLab passes a %d.x runner"
                % (_mm(free) + (free, _mm(free)[0], _mm(daemon)[0])))
    v = pick_runner(target, runner_versions)
    return (v, ("pairs with GitLab %s" % target) if v
            else "GitLab has published no %d.%d runner yet" % _mm(target))


def pick_runner(target: str, runner_versions: list):
    """Newest runner patch inside the target's major.minor (runner patch numbers do
    not mirror the server's), or None — no tag published yet = hold."""
    cands = [v for v in runner_versions if _mm(v) == _mm(target)]
    return max(cands, key=_vt) if cands else None


def rewrite_recipe(text: str, tag: str, digest: str, hash_: str) -> str:
    """Line-targeted rewrite of exactly the three pin fields; anything but exactly
    one replacement per field means the recipe left the contract — refuse."""
    for field, val in (("finalImageTag", tag), ("imageDigest", digest),
                       ("hash", hash_)):
        pat = re.compile(r'^(\s*%s\s*=\s*")[^"]*(";)' % field, re.M)
        text, n = pat.subn(lambda m, v=val: m.group(1) + v + m.group(2), text)
        if n != 1:
            raise ValueError("recipe %s: %d replacements (want exactly 1)" % (field, n))
    return text


def _pin_tag(vendor_tag: str, digest: str) -> str:
    """finalImageTag = vendor tag + the digest's first 12 hex — the tag IS the pin
    (ADR-0075); the tickets RED a stale suffix, so writer and checker agree here."""
    return "%s-%s" % (vendor_tag, digest.removeprefix("sha256:")[:12])


def gitlab_title_suffix() -> str:
    g = _state.get("gitlab") or {}
    if g.get("outcome") != "hop":
        return ""
    if (g.get("moves") or {}).get("msa2"):
        return "; gitlab %s → %s" % (g["current"], g["target"])
    return "; gitlab (forge) %s → %s" % (g.get("forge_current", "?"), g["target"])


def gitlab_summary() -> str:
    """Instance-honest: says which instance actually moves THIS run — a forge hop that
    waits, gated, for round 2 named as that, and one parked behind a held sibling MR as
    parked (the recipe was staged into the workspace but no MR carries it; the
    two-instance read heals it next press) — and closes on nixci's runner clause."""
    g = _state.get("gitlab") or {}
    o = g.get("outcome")
    if o == "hop":
        mv, parts = g.get("moves") or {}, []
        if mv.get("msa2"):
            parts.append("msa2 %s → %s (runner %s)"
                         % (g["current"], g["target"], g["runner"]))
        if mv.get("forge"):
            sib = (_state.get("siblings") or {}).get("forgepi", {}).get("outcome")
            if sib in ("ready", "merged"):
                parts.append("forge %s → %s" % (g["forge_current"], g["target"]))
            elif sib == "gated":
                # forgepi waits, gated green, for round 2 of the SAME press (the round split,
                # 2026-08-25) — this clause read PARKED there for two months.
                parts.append("forge %s → %s in round 2" % (g["forge_current"], g["target"]))
            else:
                parts.append("forge hop PARKED (sibling %s) — heals on the next "
                             "unheld press" % (sib or "unresolved"))
        if g.get("waits"):
            parts.append(g["waits"])
        out = "gitlab: " + "; ".join(parts)
    elif o == "held":
        out = "gitlab: HELD — %s" % g.get("reason", "")
        if g.get("waits"):
            out += "; " + g["waits"]
    elif o in ("current", "dry"):
        out = "gitlab: %s" % g.get("reason", o)
    else:
        out = "gitlab: not resolved this run"
    rc = runner_clause()
    return out + ("; " + rc if rc else "")


def runner_clause() -> str:
    """The receipt's clause for nixci's runner — EMPTY when it stays where it is, so a press
    that moves nothing reads as it did. Pure over the state."""
    r = _state.get("nixci_runner") or {}
    if r.get("outcome") == "moved":
        return "nixci's runner %s → %s (%s)" % (r.get("from"), r.get("to"), r.get("why"))
    if r.get("outcome") == "held":
        return "nixci's runner HELD — %s" % r.get("reason", "")
    return ""


def _http_get(url: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(url), timeout=30) as r:
        return r.read().decode()


def _api_raw(path: str, token: str, base: str = None):
    """Instance-level GET (no /projects prefix) — the runner managers endpoint."""
    req = urllib.request.Request("%s/api/v4%s" % (base or FORGE_URL, path),
                                 headers={"PRIVATE-TOKEN": token})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def parse_hub_page(page: dict, tag_re: str) -> dict:
    """One Docker Hub tags page → {version: {tag, digest}}. Entries without a digest
    are skipped (a digestless target is unbuildable fail-closed downstream). The
    digest is load-bearing twice: it prefixes the pin tag, and the tag must be KNOWN
    BEFORE the prefetch because pullImage embeds finalImageName:finalImageTag in the
    archive it hashes — prefetching without them is the hash-mismatch bug the first
    picker press red'd on (2026-08-21, caught at the gate, nothing touched)."""
    out = {}
    for t in page.get("results", []):
        name, digest = t.get("name", ""), t.get("digest", "")
        if digest and re.fullmatch(tag_re, name):
            out.setdefault(recipe_version(name), {"tag": name, "digest": digest})
    return out


def hub_versions(image: str, name_filter: str, tag_re: str) -> dict:
    """Docker Hub tag sweep → {version: {tag, digest}}. Two pages of 100 newest — a
    hop target is always near the present."""
    url = HUB_TAGS_URL % (image, name_filter)
    out = {}
    for _ in range(2):
        page = json.loads(_http_get(url))
        for v, info in parse_hub_page(page, tag_re).items():
            out.setdefault(v, info)
        url = page.get("next")
        if not url:
            break
    if not out:
        raise ValueError("no %s tags matched %s on Docker Hub — tag scheme drift?"
                         % (image, tag_re))
    return out


def nixci_runner_version(token: str):
    """The daemon's REAL version, via the forge's runner MANAGERS endpoint (measured
    2026-08-21: the runner record itself carries version=null; the live manager row
    carries it). Newest-contacted non-null manager wins; None = unreadable = hold."""
    best = (None, "")
    for r in _api("/runners", token):
        for m in _api_raw("/runners/%d/managers" % r["id"], token):
            if m.get("version") and (m.get("contacted_at") or "") > best[1]:
                best = (m["version"], m["contacted_at"])
    return best[0]


# --- the downloads' wait ([[press-one-run]] session 2) -----------------------------------
# Every prefetch runs under manamesh-follow (modules/follow): it ends on its own result, on
# a STALL — under 1 MiB in 10 min on this unit's own received-bytes counter, the numbers
# spelled once there (Daniel, 2026-09-14: "your definition makes sense") — or on
# FETCH_MAX_S, the ceiling for a trickle that never finishes (Daniel, 2026-09-13: "the
# prefetch can get a longer timeout, say 2h. and yes a 'this fetch timed out' loud
# warning"). The 30-min clock it replaces was sized for a line msa2 does not have: kokoro's
# prefetch took 28 min 59 s of it on 2026-09-13, and the same fetch took 167 s on a faster
# line. A stopped download takes its whole process group with it (the old timeout killed
# only nix-prefetch-docker and left skopeo downloading), holds its recipe with a reason that
# LEADS with the verdict (the old one began with the command list, so the [:300] and [:200]
# cuts dropped "timed out" — [[press-fetch-timeout-unnamed]]), and pages.
FETCH_MAX_S = 2 * 60 * 60
FOLLOW_BIN = os.environ.get("FOLLOW_BIN", "manamesh-follow")


class FetchStopped(ValueError):
    """A download the follow rule stopped — stalled or past its ceiling. A ValueError, so
    every resolver's existing hold path takes it unchanged; its message leads with the
    verdict."""


def run_fetch(cmd: list, what: str) -> subprocess.CompletedProcess:
    """Run one download under manamesh-follow and return it like subprocess.run would — the
    command's own code, stdout, and stderr without the tool's `[follow]` line (the callers
    excerpt stderr's tail for their errors). Every download is recorded in the state file
    under `downloads` — its bytes, time and longest quiet stretch, the receipt that says
    whether the 10-min window is ever cut close. A stopped one raises FetchStopped."""
    fd, report = tempfile.mkstemp(prefix="press-follow-", suffix=".json")
    os.close(fd)
    try:
        p = subprocess.run([FOLLOW_BIN, "--what", what, "--max", str(FETCH_MAX_S),
                            "--report", report, "--", *cmd],
                           capture_output=True, text=True)
        try:
            with open(report) as f:
                rep = json.load(f)
        except (OSError, ValueError):
            rep = None
    finally:
        os.unlink(report)
    if not isinstance(rep, dict) or rep.get("outcome") not in ("done", "stalled", "timed-out"):
        raise ValueError("%s: manamesh-follow left no report (rc=%d): %s"
                         % (what, p.returncode, (p.stderr or "")[-300:]))
    if not isinstance(_state.get("downloads"), list):
        _state["downloads"] = []
    _state["downloads"].append(
        {k: rep.get(k) for k in ("what", "outcome", "seconds", "bytes", "longest_quiet_s",
                                 "stall_s", "unread")})
    print("[update-press]%s %s" % (" [self-test]" if SELF_TEST else "", rep.get("line", "")))
    if rep["outcome"] != "done":
        verdict = str(rep.get("line", "")).split(": ", 1)[-1]   # "download STALLED — …"
        if not SELF_TEST:
            ntfy("update press: %s — %s. That update is held; the press goes on." % (what, verdict))
        raise FetchStopped("%s (%s)" % (verdict, what))
    err = "\n".join(ln for ln in (p.stderr or "").splitlines()
                    if not ln.startswith("[follow] "))
    return subprocess.CompletedProcess(p.args, rep["rc"], p.stdout, err)


def downloads_note(st: dict) -> str:
    """Pure (self-tested): the receipt's downloads clause — EMPTY when nothing was fetched,
    so an ordinary press's receipt reads as it did. Names every stopped download and the
    longest quiet stretch any download had, beside the stall window it must stay under."""
    ds = [d for d in (st or {}).get("downloads") or [] if isinstance(d, dict)]
    if not ds:
        return ""
    stopped = ["%s %s" % (d.get("what"), d.get("outcome")) for d in ds
               if d.get("outcome") != "done"]
    read = [d for d in ds if d.get("longest_quiet_s") is not None]
    quiet = max(read, key=lambda d: d["longest_quiet_s"]) if read else None
    return (" Downloads: %d%s%s%s." % (
        len(ds),
        (", STOPPED: " + "; ".join(stopped)) if stopped else "",
        (", the longest quiet stretch %d s (%s) against a %s-s stall window"
         % (quiet["longest_quiet_s"], quiet.get("what"), quiet.get("stall_s"))) if quiet else "",
        (", %d with the stall unread" % (len(ds) - len(read))) if len(read) < len(ds) else ""))


def prefetch_image(image: str, digest: str, arch: str,
                   final_name: str, final_tag: str) -> str:
    """nix-prefetch-docker → the fixed-output hash. Fetches by DIGEST and passes the
    FINAL name:tag — both load-bearing: pullImage embeds finalImageName:finalImageTag
    in the archive it hashes, so a prefetch without them hashes different bytes (the
    2026-08-21 first-press red, caught at the gate). The echoed digest is asserted
    back against the requested one."""
    p = run_fetch(
        ["nix-prefetch-docker", "--image-name", image, "--image-digest", digest,
         "--os", "linux", "--arch", arch,
         "--final-image-name", final_name, "--final-image-tag", final_tag,
         "--quiet"],
        "nix-prefetch-docker %s@%s" % (image, digest[:19]))
    if p.returncode != 0:
        raise ValueError("nix-prefetch-docker %s@%s (%s) rc=%d: %s"
                         % (image, digest[:19], arch, p.returncode,
                            (p.stderr or "")[-300:]))

    def field(name):
        m = re.search(r'%s\s*=\s*"([^"]+)"' % name, p.stdout)
        if not m:
            raise ValueError("prefetch output missing %s: %s" % (name, p.stdout[-300:]))
        return m.group(1)
    if field("imageDigest") != digest:
        raise ValueError("prefetch echoed digest %s for requested %s — refusing"
                         % (field("imageDigest"), digest))
    return field("hash")


def forge_current_version() -> str:
    """The forge instance's CURRENT pin, read from `manamesh/forgepi`'s main via its
    GitLab's file API — the press's own workspace view is not enough: once msa2's
    recipe reaches the target, a checkout-only read would report 'current' forever
    and a held forge hop would never heal (found designing the first press's skew,
    2026-08-21). Any failure raises → the picker holds, named."""
    repo = next((r for r in SIBLINGS if r["name"] == "forgepi"), None)
    if not repo:
        raise ValueError("no forgepi sibling configured — cannot read the forge pin")
    tok = open(repo["token_file"]).read().strip()
    url = "%s/api/v4/projects/%s/repository/files/%s/raw?ref=main" % (
        repo["api"], urllib.parse.quote(repo["project"], safe=""),
        urllib.parse.quote("app/forge/image.nix", safe=""))
    req = urllib.request.Request(url, headers={"PRIVATE-TOKEN": tok})
    with urllib.request.urlopen(req, timeout=30) as r:
        return recipe_version(parse_recipe(r.read().decode())["finalImageTag"])


def instance_moves(msa2_cur: str, forge_cur: str, target: str) -> dict:
    """Pure: which instances are behind the target (the same-version rule's healing
    half — a previously held forge hop moves alone on the next unheld press)."""
    return {"msa2": _vt(msa2_cur) < _vt(target),
            "forge": _vt(forge_cur) < _vt(target)}


def _write_recipe(full_path: str, tag: str, digest: str, hash_: str):
    """Rewrite via temp + rename — a failed write must never leave a truncated
    recipe (the sops `>`-truncation class)."""
    text = rewrite_recipe(open(full_path).read(), tag, digest, hash_)
    tmp = full_path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, full_path)


def resolve_gitlab(token: str, dry: bool = False):
    """The run's ONE gitlab decision: read BOTH instances' current versions (msa2
    from the workspace recipe, the forge from its repo's main — the skew-healing
    read), pick the target from the lower one among the versions nixci's runner
    pairs with and whose own runner GitLab has published (`floor_cap`), plan nixci's
    runner for the same press (`runner_plan`; resolve_siblings writes it into nixci's
    checkout), prefetch everything — and only then write (all-or-nothing: a failed
    prefetch leaves every recipe untouched). Each instance behind the target moves
    independently, so a hop held on one side heals on the next unheld press. A version
    kept out is named as `waits` — beside the hop, or as the hold when nothing inside
    is newer. Every exit names its outcome in state (the which-exit rule): hop |
    current | held | dry — and leaves nixci's runner a plan: the version that pairs
    with where GitLab stands after this run, or None with the reason."""
    def held(reason, **extra):
        _state["gitlab"] = {"outcome": "held", "reason": str(reason)[:300], **extra}
        write_state("2-resolve", "gitlab: HELD — %s%s"
                    % (reason, "; " + extra["waits"] if extra.get("waits") else ""))

    def plan(version, why):
        _state["nixci_runner"] = {"target": version, "why": why}

    try:
        srv = parse_recipe(open(os.path.join(WORK_DIR, "app/gitlab/image.nix")).read())
        msa2_cur = recipe_version(srv["finalImageTag"])
        stops = parse_stops(_http_get(UPGRADE_PATH_URL))
        server_avail = hub_versions("gitlab/gitlab-ee", "-ee.0",
                                    r"\d+\.\d+\.\d+-ee\.0")
        if dry:
            target, reason = pick_target(msa2_cur, stops, sorted(server_avail))
            _state["gitlab"] = {"outcome": "dry", "current": msa2_cur,
                                "target": target,
                                "reason": ("would target %s (msa2-only view; the "
                                           "forge read, floor and prefetch run only "
                                           "in a real press)" % target)}
            plan(None, "dry run — nixci's runner is resolved only in a real press")
            write_state("2-resolve", "gitlab (dry): msa2 %s, target %s"
                        % (msa2_cur, target))
            return
        forge_cur = forge_current_version()
        base = min((msa2_cur, forge_cur), key=_vt)
        free, reason = pick_target(base, stops, sorted(server_avail))
        runner_avail = hub_versions("gitlab/gitlab-runner", "v", r"v\d+\.\d+\.\d+")
    except Exception as e:  # noqa: BLE001 — every unreadable input is the same hold
        held("inputs unreadable: %s" % e)
        plan(None, "GitLab's inputs unreadable — nothing to pair with")
        return
    runner_versions = sorted(runner_avail)
    # Nothing newer is legal on the path: current, and the running runner is not asked —
    # nixci's runner pairs with the minor GitLab stays on, so a runner patch still moves.
    moves = instance_moves(msa2_cur, forge_cur, free)
    if not moves["msa2"] and not moves["forge"]:
        _state["gitlab"] = {"outcome": "current", "reason": reason,
                            "current": msa2_cur, "forge_current": forge_cur}
        plan(*runner_plan(base, base, None, runner_versions))
        write_state("2-resolve", "gitlab: current — %s (msa2 %s, forge %s)"
                    % (reason, msa2_cur, forge_cur))
        return
    daemon, target = None, free
    try:
        daemon = nixci_runner_version(token)
        if not daemon:
            raise ValueError("no live runner manager reported a version")
        target, reason, waits = floor_cap(base, stops, sorted(server_avail), daemon,
                                          runner_versions)
        plan(*runner_plan(target, free, daemon, runner_versions))
        moves = instance_moves(msa2_cur, forge_cur, target)
        if not moves["msa2"] and not moves["forge"]:
            held("at %s" % base, current=msa2_cur, forge_current=forge_cur,
                 target=target, waits=waits)
            return
        floor_reason = runner_floor(target, daemon)[1]
        srv_info = server_avail[target]
        pin = _pin_tag(srv_info["tag"], srv_info["digest"])
        writes, runner_target = {}, None
        if moves["msa2"]:
            # floor_cap takes only versions whose runner minor is published, so a pick
            # always has one; the raise is the contract's last line, not a path.
            runner_target = pick_runner(target, runner_versions)
            if not runner_target:
                raise ValueError("no gitlab-runner tag published in %d.%d yet"
                                 % _mm(target))
            run_info = runner_avail[runner_target]
            run_pin = _pin_tag(run_info["tag"], run_info["digest"])
            write_state("2-resolve", "gitlab: prefetching %s (amd64)…" % pin)
            writes["app/gitlab/image.nix"] = (
                pin, srv_info["digest"],
                prefetch_image("gitlab/gitlab-ee", srv_info["digest"], "amd64",
                               "gitlab-ee", pin))
            write_state("2-resolve", "gitlab: prefetching runner %s…" % run_pin)
            writes[GITLAB_RUNNER_RECIPE["path"]] = (
                run_pin, run_info["digest"],
                prefetch_image("gitlab/gitlab-runner", run_info["digest"], "amd64",
                               "gitlab-runner", run_pin))
        forge_recipe = None
        if moves["forge"]:
            write_state("2-resolve", "gitlab: prefetching %s (arm64)…" % pin)
            forge_recipe = {
                "path": "app/forge/image.nix", "tag": pin,
                "digest": srv_info["digest"],
                "hash": prefetch_image("gitlab/gitlab-ee", srv_info["digest"],
                                       "arm64", "gitlab-ee", pin)}
    except Exception as e:  # noqa: BLE001 — hold, never cancel the press
        held(e, current=msa2_cur, forge_current=forge_cur, target=target)
        # GitLab stays where it stands this run, so nixci's runner pairs with THAT — or
        # still crosses first at a new major, when the running runner was read.
        plan(*runner_plan(base, free, daemon, runner_versions))
        return
    for path, (t, d, h) in writes.items():
        _write_recipe(os.path.join(WORK_DIR, path), t, d, h)
    _state["gitlab"] = {
        "outcome": "hop", "current": msa2_cur, "forge_current": forge_cur,
        "target": target, "moves": moves, "runner": runner_target,
        "floor": floor_reason, "waits": waits, "paths": sorted(writes),
        "forge_recipe": forge_recipe}
    write_state("2-resolve", "gitlab: target %s — moves: %s (runner %s; %s)%s"
                % (target,
                   ", ".join(n for n, m in sorted(moves.items()) if m) or "none",
                   runner_target or "unchanged", floor_reason,
                   "; " + waits if waits else ""))


# --- point 2, the WALKER ([[press-recipe-versions]] part 1) and the sidecar's PAIRING ------
# ADR-0075's 2026-09-02 amendment names three homes for a version: flake.lock, a pullImage
# recipe with a declared TRACKED TAG, or a picker where a path rule exists. This is the second
# home's mover. Every recipe that declares `trackedTag` is a customer: the press asks the
# registry which digest that tag points to NOW. Same digest as the recipe's = current. A new
# one IS the version move for a floating tag (upstream chose; the estate follows): read the
# version from the image's own config — the recipe says where (`versionFrom`) — prefetch by
# digest with the final name:tag, rewrite the three pin lines. Any unreadable input HOLDS that
# one recipe by name and the walk continues (the picker's fail-closed-soft rule). Opt-in by
# construction: a recipe with no `trackedTag` is never touched (minecraft, by decision — its
# header; the exact-tag class until part 2, session 32).
#
# The contract's two extra lines live in a `let` ABOVE the pullImage call — its argument set
# is closed at this nixpkgs pin (no `...`), so nothing extra fits inside — and nix never reads
# them: this file and the declared-pin lint do, by the same regex every pin line obeys (one
# attr per line, a literal double-quoted string, exactly once).
#
# The registry read is the plain OCI distribution API: an anonymous bearer token from the
# WWW-Authenticate challenge, a manifest HEAD for the tag's digest, the platform manifest and
# its config blob for the version — one client for Docker Hub, ghcr and quay. The digest the
# recipes hold is the INDEX digest (measured 2026-09-03: postgres:18-alpine's recipe digest ==
# the tag's Docker-Content-Digest), which is what a HEAD on the tag returns and what pullImage
# resolves through `--override-arch`. skopeo was weighed and left out: `skopeo inspect`'s
# Digest is the platform manifest's, not the index's, and a subprocess cannot be stubbed the
# way every other fetch in this file is.
#
# A major-bounded tag (`18-alpine`, `18` — postgres, whose major is a dump-and-restore by
# mechanism) keeps refreshing INSIDE its major and REPORTS its successor in the receipt the
# moment `19-alpine` exists — never a hold, which would freeze patches for as long as a newer
# major existed (Daniel, 2026-09-03: the runbook is triggered by a receipt line, not by luck).
#
# A major-bounded tag WITH the `majors = "hop"` rider (nextcloud's `<N>-fpm` — the path-ruled
# picker's second customer, ADR-0075's 2026-08-21 amendment, [[nextcloud-major-picker]],
# session 26) HOPS instead: the press `<N+1>-fpm` exists, the walk takes it as the tracked
# tag — the version from the new image's env, the three pin lines AND the `trackedTag` line
# rewritten in one write, the receipt naming the hop. Nextcloud forbids skipping a major (its
# entrypoint refuses a two-major jump before it touches data) and the rule holds by
# construction: `successor_tag` computes exactly N+1, so N+2 takes a second press and is never
# asked about; an unreadable successor probe HOLDS the recipe by name (the picker's
# fail-closed-soft rule — the no-rider class only warns, because for postgres the probe decides
# nothing). The merge backstop is ci/nextcloud-upgrade-ticket.sh (a hand MR cannot skip
# either); the switch-side door stays unbuilt — a press landing is stage-only, so `occ upgrade`
# runs at boot with no switch in flight ([[nextcloud-upgrade-rollback-door]]'s answer).
#
# A release-LINE tag WITH the `majors = "line"` rider (authentik's `2026.8` — the path-ruled
# picker's third customer, [[press-release-lines]]) walks its line like any floating tag and
# moves to the NEXT line only from the newest patch of its own: upstream's rule
# (`upgrade.mdx` — the newest patch of each line, then the next line, never a skip), and the
# image refuses a skipped line at start. Lines are READ from the tag list, never computed —
# Authentik's are not arithmetic (2025.12 → 2026.2 → 2026.5 → 2026.8) — and `pick_line` takes
# the SMALLEST listed line above the tracked one, only when the recipe already holds the
# digest its line's tag points to and no newer patch of the line is tagged; otherwise the
# press takes the patch and the receipt says the hop waits. One step per press either way.
# The hop's target must carry a released version at or above the running one — never a
# pre-release, never backwards (`line_target_refusal`); an unreadable tag list holds the
# recipe by name, like every other input. The merge backstop is
# ci/authentik-upgrade-ticket.sh (no hand MR moves the recipe backwards or its trackedTag
# line apart from its pin).

REGISTRY_ACCEPT = ", ".join([
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json"])
RECIPE_DIRS = ("app", "modules")
SIDECAR_RECIPE = "modules/netbird-sidecar-image.nix"


def registry_split(image: str) -> tuple:
    """'nginx' → ('registry-1.docker.io', 'library/nginx'); 'factoriotools/factorio' → the
    Hub too; 'ghcr.io/felddy/foundryvtt' → ('ghcr.io', 'felddy/foundryvtt'); an explicit
    docker.io prefix → the Hub's registry host. Pure."""
    parts = image.split("/")
    if len(parts) > 1 and ("." in parts[0] or ":" in parts[0] or parts[0] == "localhost"):
        host, repo = parts[0], "/".join(parts[1:])
        if host in ("docker.io", "index.docker.io"):
            host = "registry-1.docker.io"
    else:
        host, repo = "registry-1.docker.io", image
    if host == "registry-1.docker.io" and "/" not in repo:
        repo = "library/" + repo
    return (host, repo)


def parse_challenge(header: str) -> dict:
    """`Bearer realm="…",service="…",scope="…"` → {realm, service, scope}. Pure."""
    if not header.lower().startswith("bearer "):
        raise ValueError("no Bearer challenge in %r" % header[:80])
    return dict(re.findall(r'(\w+)="([^"]*)"', header))


class Registry:
    """One image's registry, anonymous pull scope. Every read raises on anything but a
    clean answer — the walker turns that into a hold by name."""
    def __init__(self, image: str):
        self.host, self.repo = registry_split(image)
        self.token = None

    def _open(self, path: str, accept: str = None, head: bool = False):
        url = "https://%s/v2/%s/%s" % (self.host, self.repo, path)
        for attempt in (1, 2):
            req = urllib.request.Request(url, method="HEAD" if head else "GET")
            if accept:
                req.add_header("Accept", accept)
            if self.token:
                req.add_header("Authorization", "Bearer " + self.token)
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return dict(r.headers), r.read()
            except urllib.error.HTTPError as e:
                if e.code == 401 and attempt == 1 and not self.token:
                    ch = parse_challenge(e.headers.get("WWW-Authenticate", "") or "")
                    q = urllib.parse.urlencode(
                        {k: v for k, v in ch.items() if k != "realm"})
                    tok = json.loads(_http_get("%s?%s" % (ch["realm"], q)))
                    self.token = tok.get("token") or tok.get("access_token")
                    if not self.token:
                        raise ValueError("token endpoint %s returned no token" % ch["realm"])
                    continue
                raise
        raise ValueError("registry %s: no answer after the token round" % self.host)

    def tag_digest(self, tag: str) -> str:
        """The digest the tag points to NOW — the index for a multi-arch tag (what the
        recipes hold) — by HEAD, which Docker Hub does not count as a pull."""
        try:
            headers, _ = self._open("manifests/" + tag, REGISTRY_ACCEPT, head=True)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise ValueError("%s:%s not found on %s — tracked tag gone?"
                                 % (self.repo, tag, self.host)) from None
            raise
        d = {k.lower(): v for k, v in headers.items()}.get("docker-content-digest", "")
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", d):
            raise ValueError("no Docker-Content-Digest for %s:%s" % (self.repo, tag))
        return d

    def tag_exists(self, tag: str):
        """True / False — or the ERROR STRING when the probe itself failed: a successor
        check that could not look must say so, never read as 'absent' (the rollup rule)."""
        try:
            self._open("manifests/" + tag, REGISTRY_ACCEPT, head=True)
            return True
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return False
            return "HTTP %d" % e.code
        except Exception as e:  # noqa: BLE001 — the probe's own failure, named
            return str(e)[:80]

    def config(self, digest: str, arch: str) -> dict:
        """The linux/<arch> image's config blob (Env, Labels) behind an index or a plain
        manifest — the same bytes pullImage will store, by content address."""
        _, body = self._open("manifests/" + digest, REGISTRY_ACCEPT)
        man = json.loads(body)
        if "manifests" in man:  # an index: pick the one platform manifest
            hits = [m for m in man["manifests"]
                    if (m.get("platform") or {}).get("os") == "linux"
                    and (m.get("platform") or {}).get("architecture") == arch]
            if len(hits) != 1:
                raise ValueError("index %s has %d linux/%s manifests"
                                 % (digest[:19], len(hits), arch))
            _, body = self._open("manifests/" + hits[0]["digest"], REGISTRY_ACCEPT)
            man = json.loads(body)
        cfg = (man.get("config") or {}).get("digest")
        if not cfg:
            raise ValueError("manifest %s carries no config digest" % digest[:19])
        _, body = self._open("blobs/" + cfg)
        return json.loads(body)

    def tags(self, max_pages: int = 20) -> list:
        """Every tag the registry lists — ALL pages (the Link header's rel="next"; Docker
        Hub cuts at 1000 and sorts lexically, so the newest release sits on a later page —
        measured 2026-09-03 on kestra/kestra: 1081 tags, two pages), or raise: a truncated
        list would make the highest version tag look absent."""
        out, query, pages = [], "?n=1000", 0
        while True:
            headers, body = self._open("tags/list" + query)
            pages += 1
            out += json.loads(body).get("tags") or []
            link = {k.lower(): v for k, v in headers.items()}.get("link", "")
            m = re.search(r'<([^>]+)>\s*;\s*rel="next"', link)
            if not m:
                return out
            if pages >= max_pages:
                raise ValueError("%s lists more than %d pages of tags — not walking further"
                                 % (self.repo, max_pages))
            nxt = m.group(1)
            query = nxt[nxt.index("tags/list") + len("tags/list"):] if "tags/list" in nxt else nxt


def raw_version(config: dict, route: tuple) -> str:
    """The version string exactly as the image's own metadata spells it, by the recipe's
    route — ('env', 'NGINX_VERSION') from Config.Env or ('label',
    'org.opencontainers.image.version') from Config.Labels; "" when absent. Pure."""
    kind, key = route
    cfg = config.get("config") or {}
    if kind == "env":
        vals = [e.partition("=")[2] for e in (cfg.get("Env") or [])
                if e.startswith(key + "=")]
        return vals[0] if vals else ""
    if kind == "label":
        return (cfg.get("Labels") or {}).get(key) or ""
    raise ValueError("unknown versionFrom route %r" % kind)


def image_version(config: dict, route: tuple) -> str:
    """The version string the image's own metadata carries (`raw_version`), reduced to its
    leading numeric run (Debian's `PG_VERSION=18.6-1.pgdg13+2` → `18.6`; a `v` prefix
    dropped). Anything else raises and the recipe holds by name: the label is what makes a
    pin READABLE, and a pin whose version nobody could read is the state lane 2 was migrated
    out of. Pure."""
    kind, key = route
    raw = raw_version(config, route)
    m = re.match(r"v?(\d+(?:\.\d+)+)", raw)
    if not m:
        raise ValueError("version unreadable via %s:%s (got %r)" % (kind, key, raw[:40]))
    return m.group(1)


def config_drift(old: dict, new: dict) -> list:
    """The keys of the image config (everything but Env) whose value changed between two
    config blobs — the pre-check for a recipe that RESTATES its base's config (nextcloud,
    ADR-0075 §Config overlay, gate tooth `checks.nextcloud-image-config-parity`): a drift
    here would red the gate on the press's OWN MR and pause every deploy for a one-recipe
    cause, so the recipe holds by name instead and the press proceeds. Pure."""
    o = {k: v for k, v in (old.get("config") or {}).items() if k != "Env"}
    n = {k: v for k, v in (new.get("config") or {}).items() if k != "Env"}
    return sorted(k for k in set(o) | set(n) if o.get(k) != n.get(k))


CALL_RE = re.compile(r'^[^#\n]*dockerTools\.pullImage\s*\{', re.M)


def split_recipes(text: str) -> list:
    """A recipe file holds ONE OR MORE pullImage calls (the ytqueue pair file holds two —
    Daniel's call, 2026-09-01: the major-match invariant is the file's reason). Cut the text
    at every call: parts[0] is everything before the first call, parts[k] runs from call k to
    the next. Recipe k's PIN lines are in parts[k]; its CONTRACT lines (the `let` above the
    call) are in parts[k-1]. The two line families share no field name, so each part parses
    its own. A call named in a comment never cuts (every header names the mold). Pure."""
    cuts = [m.start() for m in CALL_RE.finditer(text)]
    if not cuts:
        raise ValueError("no dockerTools.pullImage call")
    return [text[:cuts[0]]] + [text[a:b] for a, b in zip(cuts, cuts[1:] + [len(text)])]


TRACK_FIELDS = ("trackedTag", "versionFrom", "lockstep", "landingBar", "baseConfig",
                "majors")
# A release line's floating tag: numeric runs joined by dots (`2026.8`) — its patches carry one
# run more (`2026.8.3`), and a pre-release (`2026.8.0-rc5`) is neither by construction.
LINE_TAG_RE = re.compile(r"\d+(?:\.\d+)+")


def parse_tracking(text: str):
    """The walker's contract lines, or None when the recipe declares no tracked tag (the
    opt-out — minecraft). `trackedTag` is a NAME (`alpine`, `18-alpine`, `stable` — the
    floating class, part 1) or a SHAPE with one `*` per numeric run (`v*.*.*`, `*.*.*` — the
    version-tag class, part 2). `versionFrom` is `env:<NAME>` / `label:<key>` for a name and
    exactly `tag` for a shape. Optional, exactly once when present: `lockstep = "<path>"`
    (a file carrying one literal `image:label@digest` copy, moved in the same commit or the
    recipe holds), `landingBar = "<gatus key>"` (a row that must produce a fresh green after
    the landing — ADR-0065's landing bar), `baseConfig = "restated"` (hold on any non-Env
    drift of the base's config), `majors = "hop"` (a major-bounded NAME tag hops to its
    successor the press it exists — nextcloud; refused on a shape or a floating name, which
    have no successor to hop to) or `majors = "line"` (a release-LINE name tag, numeric runs
    joined by dots, moves to the next listed line from its own newest patch — authentik;
    refused on anything else, whose next line cannot be read from its tags)."""
    f = {}
    for field in TRACK_FIELDS:
        m = re.findall(r'^\s*%s\s*=\s*"([^"]+)"\s*;' % field, text, re.M)
        if len(m) > 1:
            raise ValueError("recipe %s: %d matches (want at most 1)" % (field, len(m)))
        f[field] = m[0] if m else None
    if f["trackedTag"] is None:
        return None
    if f["versionFrom"] is None:
        raise ValueError("recipe trackedTag without versionFrom")
    shape = "*" in f["trackedTag"]
    kind, _, key = f["versionFrom"].partition(":")
    if shape and f["versionFrom"] != "tag":
        raise ValueError('recipe trackedTag %r is a shape — versionFrom must be "tag"'
                         % f["trackedTag"])
    if not shape and (kind not in ("env", "label") or not key):
        raise ValueError("recipe versionFrom %r: want env:<NAME> or label:<key>"
                         % f["versionFrom"])
    if f["baseConfig"] not in (None, "restated"):
        raise ValueError('recipe baseConfig %r: want "restated"' % f["baseConfig"])
    if f["majors"] not in (None, "hop", "line"):
        raise ValueError('recipe majors %r: want "hop" or "line"' % f["majors"])
    if f["majors"] == "hop" and (shape or successor_tag(f["trackedTag"]) is None):
        raise ValueError('recipe majors = "hop" needs a major-bounded name tag (`34-fpm`), '
                         'got %r' % f["trackedTag"])
    if f["majors"] == "line" and not LINE_TAG_RE.fullmatch(f["trackedTag"]):
        raise ValueError('recipe majors = "line" needs a release-line name tag (`2026.8`), '
                         'got %r' % f["trackedTag"])
    return {"tag": f["trackedTag"], "route": ("tag", "") if shape else (kind, key),
            "lockstep": f["lockstep"], "bar": f["landingBar"],
            "base_config": f["baseConfig"], "majors": f["majors"]}


def _recipe_attr(text: str, field: str, default: str = None) -> str:
    m = re.findall(r'^\s*%s\s*=\s*"([^"]+)"\s*;' % field, text, re.M)
    if len(m) == 1:
        return m[0]
    if not m and default is not None:
        return default
    raise ValueError("recipe %s: %d matches (want exactly 1)" % (field, len(m)))


def recipe_label(tag: str) -> str:
    """finalImageTag minus its `-<digest12>` pin suffix: `1.31.3-alpine-4a73073bd557` →
    `1.31.3-alpine`. Pure."""
    m = re.fullmatch(r"(.+)-[0-9a-f]{12}", tag)
    if not m:
        raise ValueError("finalImageTag %r carries no -<digest12> suffix" % tag)
    return m.group(1)


def next_label(current: str, version: str) -> str:
    """The new label keeps the old label's PREFIX and SUFFIX, so the shape a recipe chose
    survives every move without a table: `1.31.3-alpine` + 1.31.5 → `1.31.5-alpine`;
    `2.0.77-stable` → `2.0.78-stable`; `v1.3.33` + 1.3.37 → `v1.3.37` (the `v` is the
    label's, not the vendor's — lk-jwt's tags carry none, its label does). Pure."""
    m = re.match(r"(v?)\d+(?:\.\d+)*", current)
    if not m:
        raise ValueError("label %r does not start with a version" % current)
    return m.group(1) + version + current[m.end():]


def successor_tag(tracked: str):
    """A major-bounded tag's successor to probe: `18-alpine` → `19-alpine`, `18` → `19`,
    `34-fpm` → `35-fpm`; a floating name (`alpine`, `latest`, `stable`, `release`) has
    none. Pure."""
    m = re.fullmatch(r"(\d+)(-.*)?", tracked)
    return "%d%s" % (int(m.group(1)) + 1, m.group(2) or "") if m else None


def pick_major(tracked: str, exists) -> tuple:
    """The nextcloud path rule, pure ([[nextcloud-major-picker]]): ONE major per press,
    never a skip. `exists(tag)` is the registry probe (True / False / the error string —
    `Registry.tag_exists`'s contract). Returns (tag, hop): the successor and `"34 → 35"`
    when it exists; the tracked tag and None when it does not. N+2 is never asked about —
    a skip cannot be proposed, only taken twice. An unreadable probe raises: a picker whose
    input is unknown holds by name (the rollup rule — what it could not look at is not a
    state it learned)."""
    succ = successor_tag(tracked)
    if succ is None:
        raise ValueError('majors = "hop" on %r, which has no successor' % tracked)
    seen = exists(succ)
    if seen is True:
        return (succ, "%s → %s" % (tracked.split("-")[0], succ.split("-")[0]))
    if seen is False:
        return (tracked, None)
    raise ValueError("successor probe %s failed: %s — the hop decision is unknown"
                     % (succ, seen))


def pick_line(tracked: str, tags: list, current: str, on_tag: bool) -> tuple:
    """The release-line rule, pure ([[press-release-lines]]): the newest patch of the line
    first, then the next line, never a skip — Authentik's upgrade path (upstream's
    `upgrade.mdx`), whose image refuses a skipped line at start. `tracked` is the line's
    floating tag (`2026.8`), `tags` the registry's whole list, `current` the recipe's label
    (`2026.8.3`), `on_tag` whether the recipe already holds the digest the line's tag points
    to now. Returns (tag, hop, pending):
      - the next line, `"2026.8 → 2026.11"`, None — the recipe is on its line's newest patch
        (it holds the tag's digest AND no newer `2026.8.P` is tagged) and a line above is
        listed: the SMALLEST such line, so a skip cannot be proposed, only taken twice;
      - the tracked tag, None, a note — a line above is listed but the patch comes first:
        the tag moved (this press takes the patch), or it lags a newer patch tag (the hop
        waits for the vendor to move it);
      - the tracked tag, None, None — no line above.
    Lines are READ from the list, never computed: Authentik's are not arithmetic (2025.12 →
    2026.2 → 2026.5 → 2026.8). A line has the tracked tag's shape (`*.*`), a patch one run
    more (`2026.8.*`); a pre-release (`2026.11.0-rc1`) is neither. The patch count is read
    only when a hop is in question. A recipe whose version is not in its line, or sits
    above every listed patch, raises: what the rule cannot place holds, never a guess."""
    if not LINE_TAG_RE.fullmatch(tracked):
        raise ValueError('majors = "line" on %r, which is not a release-line tag' % tracked)
    line = tuple(int(x) for x in tracked.split("."))
    rx = shape_re(re.sub(r"\d+", "*", tracked))
    above = sorted(t for t in (tuple(int(g) for g in m.groups())
                               for tg in tags for m in [rx.fullmatch(tg)] if m) if t > line)
    if not above:
        return (tracked, None, None)
    nxt = ".".join(str(x) for x in above[0])
    have = _loose_tuple(current)
    if not have or len(have) != len(line) + 1 or have[:len(line)] != line:
        raise ValueError("the recipe's %s is not a patch of line %s — the hop decision is "
                         "unknown" % (current, tracked))
    patch_rx = shape_re(tracked + ".*")
    patches = [int(m.group(1)) for tg in tags for m in [patch_rx.fullmatch(tg)] if m]
    newest = line + (max(patches),) if patches else None
    if newest is None or have > newest:
        raise ValueError("the recipe's %s is above every listed %s.* tag — the hop decision "
                         "is unknown" % (current, tracked))
    if not on_tag:
        return (tracked, None, "line %s is out — the newest %s patch comes first"
                % (nxt, tracked))
    if have < newest:
        return (tracked, None, "line %s is out — %s is tagged but %s still points at %s; "
                "the hop waits for it" % (nxt, ".".join(map(str, newest)), tracked, current))
    return (nxt, "%s → %s" % (tracked, nxt), None)


def line_target_refusal(version: str, raw: str, current: str):
    """Why a move under the line rule must not be taken, or None — pure. `version` is the
    target's version as the walker reads it (`image_version`), `raw` the same metadata as
    spelled (`raw_version`, where a pre-release suffix survives), `current` the recipe's
    label. Never a pre-release (the reduction to the numeric run would hide one), never
    backwards: an older image only warns on a newer database, so a move down is a restore,
    never a press."""
    if PRERELEASE_RE.search(raw or ""):
        return "the target carries a pre-release version (%r) — never taken" % raw[:40]
    have, want = _loose_tuple(current), _loose_tuple(version)
    if have is None or want is None:
        return "the versions %r → %r cannot be compared — never taken" % (current, version)
    if want < have:
        return ("the target %s is older than the running %s — never backwards; the way back "
                "is a restore" % (version, current))
    return None


def rewrite_tracked(text: str, old: str, new: str) -> str:
    """The contract's `trackedTag = "<old>";` line moved to the successor — exactly one
    line, or refuse (the pin-line rule, applied to the one contract line a major hop
    moves). Pure."""
    pat = re.compile(r'^(\s*trackedTag\s*=\s*")%s(";)' % re.escape(old), re.M)
    text, n = pat.subn(lambda m: m.group(1) + new + m.group(2), text)
    if n != 1:
        raise ValueError("trackedTag %r: %d replacements (want exactly 1)" % (old, n))
    return text


def shape_re(shape: str):
    """`v*.*.*` → a regex with one group per numeric run, matched IN FULL. Pure."""
    if "*" not in shape:
        raise ValueError("tag shape %r has no *" % shape)
    return re.compile("".join(r"(\d+)" if c == "*" else re.escape(c) for c in shape))


PRERELEASE_RE = re.compile(
    r"(?<![a-z])(rc|alpha|beta|dev|nightly|snapshot|pre|canary|edge|test)", re.I)
LOOSE_VERSION_RE = re.compile(r"\d+(?:\.\d+)+")


def _loose_tuple(tag: str):
    m = LOOSE_VERSION_RE.search(tag)
    return tuple(int(x) for x in m.group().split(".")) if m else None


def pick_version_tag(tags: list, shape: str) -> tuple:
    """The version-tag class's pick: among the tags matching the recipe's shape IN FULL,
    the highest by numeric tuple — nothing else is read into a tag (a pre-release
    `v2.0.0-rc14`, a variant `-no-plugins`, a platform `-amd64` all fail the full match by
    construction; the same list always gives the same answer, page order is irrelevant).
    Returns (tag, version, outside): `outside` names up to three tags that do NOT match
    the shape yet carry a NEWER number of the SAME arity (pre-release words excluded) — the
    receipt's warning for a vendor that changed its tag scheme (a `v` dropped, a suffix
    added), which would otherwise read "current" forever. A different arity is a different
    scheme living beside ours, not a newer version: mautrix publishes `v26.08` as an alias of
    `v0.2608.0` (same digest, measured 2026-09-03) and it must not nag every receipt. Zero
    matches raises: a scheme change is a hold, never a wrong pick. Pure."""
    rx = shape_re(shape)
    hits = [(tuple(int(g) for g in m.groups()), tg) for tg in tags for m in [rx.fullmatch(tg)] if m]
    if not hits:
        raise ValueError("no tag matches shape %s (%d tags listed)" % (shape, len(tags)))
    best, tag = max(hits)
    outside = [tg for tg in tags if not rx.fullmatch(tg) and not PRERELEASE_RE.search(tg)
               and len(_loose_tuple(tg) or ()) == len(best) and _loose_tuple(tg) > best]
    outside = sorted(set(outside), key=_loose_tuple, reverse=True)[:3]
    return (tag, ".".join(str(x) for x in best), outside)


def lockstep_rewrite(text: str, old_ref: str, new_ref: str) -> str:
    """The one literal copy a lockstep file carries (`image:label@digest`, e.g. the gate
    job's kestra image) moved to the new pin — exactly one occurrence, or the recipe holds:
    a copy the lint reds on drift is moved in the same commit or not at all. Pure."""
    n = text.count(old_ref)
    if n != 1:
        raise ValueError("lockstep copy %s found %d times (want exactly 1)" % (old_ref, n))
    return text.replace(old_ref, new_ref)


def find_recipes(root: str) -> list:
    """Every pullImage recipe FILE under app/ and modules/ (relative paths, sorted) — the
    same grep the goal's Briefing counts with (`imageDigest = `); a file may hold several."""
    out = []
    for d in RECIPE_DIRS:
        for dirpath, _, files in os.walk(os.path.join(root, d)):
            for f in files:
                if not f.endswith(".nix"):
                    continue
                full = os.path.join(dirpath, f)
                try:
                    text = open(full).read()
                except OSError:
                    continue
                if re.search(r'^\s*imageDigest\s*=', text, re.M):
                    out.append(os.path.relpath(full, root))
    return sorted(out)


def _write_text(full_path: str, text: str):
    """temp + rename — a failed write must never leave a truncated file."""
    tmp = full_path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, full_path)


def _write_block(full_path: str, k: int, tag: str, digest: str, hash_: str,
                 tracked: tuple = None):
    """Rewrite recipe k's three pin lines inside a one-or-many recipe file — and, on a
    major hop, its `trackedTag` line in the `let` above the call (parts[k-1]) — re-read so
    an earlier block's write in the same walk is never clobbered."""
    parts = split_recipes(open(full_path).read())
    parts[k] = rewrite_recipe(parts[k], tag, digest, hash_)
    if tracked:
        parts[k - 1] = rewrite_tracked(parts[k - 1], *tracked)
    _write_text(full_path, "".join(parts))


def resolve_recipes(dry: bool = False) -> list:
    """The walk. Returns the paths it rewrote (a lockstep file beside its recipe); every
    recipe's exit is recorded in _state['recipes'][key] as moved | current | held | dry (the
    which-exit rule) — key = the path, or `path#name` in a file that holds several recipes
    (the ytqueue pair) — with a bounded tag's successor, a shape's newer-looking outsiders,
    its lockstep file and its landing bar beside it."""
    out, wrote = {}, []
    for path in find_recipes(WORK_DIR):
        full = os.path.join(WORK_DIR, path)
        try:
            parts = split_recipes(open(full).read())
        except Exception as e:  # noqa: BLE001 — an unparsable FILE holds by its name
            out[path] = {"name": os.path.basename(path), "file": path, "outcome": "held",
                         "reason": str(e)[:300]}
            write_state("2-resolve", "recipes: %s HELD — %s" % (path, str(e)[:200]))
            continue
        many = len(parts) > 2
        for k in range(1, len(parts)):
            name, key = os.path.basename(path), path
            try:
                track = parse_tracking(parts[k - 1])
                if track is None:
                    continue  # opt-out by construction
                rec = parse_recipe(parts[k])
                name = _recipe_attr(parts[k], "finalImageName")
                key = "%s#%s" % (path, name) if many else path
                arch = _recipe_attr(parts[k], "arch", "amd64")
                image, cur_digest = rec["imageName"], rec["imageDigest"]
                cur_label = recipe_label(rec["finalImageTag"])
                reg = Registry(image)
                row = {"name": name, "current": cur_label, "file": path}
                if track["bar"]:
                    row["bar"] = track["bar"]
                if track["route"][0] == "tag":
                    tag, version, outside = pick_version_tag(reg.tags(), track["tag"])
                    if outside:
                        row["outside"] = ("newer-looking tag(s) outside shape %s: %s"
                                          % (track["tag"], ", ".join(outside)))
                else:
                    tag, version = track["tag"], None
                    succ = successor_tag(tag)
                    if track["majors"] == "line":
                        # the tag's digest and the whole tag list, read first: either one
                        # unreadable holds this recipe by name
                        on_tag = reg.tag_digest(tag) == cur_digest
                        tag, hop, pending = pick_line(tag, reg.tags(), cur_label, on_tag)
                        if hop:
                            row["line_hop"] = hop
                        if pending:
                            row["line_pending"] = pending
                    elif succ and track["majors"] == "hop":
                        tag, hop = pick_major(tag, reg.tag_exists)  # unreadable → hold
                        if hop:
                            row["major_hop"] = hop
                    elif succ:
                        seen = reg.tag_exists(succ)
                        if seen is True:
                            row["successor"] = ("%s:%s exists — this tag stays inside its "
                                                "major by mechanism; the major hop is the "
                                                "runbook's" % (image, succ))
                        elif seen is not False:
                            row["successor"] = "successor probe %s failed: %s" % (succ, seen)
                row["tracked"] = "%s:%s" % (image, tag)
                digest = reg.tag_digest(tag)
                if digest == cur_digest:
                    out[key] = {**row, "outcome": "current"}
                    continue
                cfg = None
                if version is None:
                    cfg = reg.config(digest, arch)
                    version = image_version(cfg, track["route"])
                if track["majors"] == "line":
                    why = line_target_refusal(version, raw_version(cfg, track["route"]),
                                              cur_label)
                    if why:
                        raise ValueError("%s:%s — %s" % (image, tag, why))
                if track["base_config"]:
                    drift = config_drift(reg.config(cur_digest, arch),
                                         cfg or reg.config(digest, arch))
                    if drift:
                        raise ValueError("base config drifted (%s) — restate the config in "
                                         "%s; the parity check is the tooth"
                                         % (", ".join(drift), path))
                label = next_label(cur_label, version)
                pin = _pin_tag(label, digest)
                row.update({"target": label, "digest": digest})
                ls_text = ls_full = None
                if track["lockstep"]:
                    ls_full = os.path.join(WORK_DIR, track["lockstep"])
                    ls_text = lockstep_rewrite(open(ls_full).read(),
                                               "%s:%s@%s" % (image, cur_label, cur_digest),
                                               "%s:%s@%s" % (image, label, digest))
                    row["lockstep"] = track["lockstep"]
                if dry:
                    out[key] = {**row, "outcome": "dry"}
                    continue
                write_state("2-resolve", "recipes: %s %s → %s — prefetching…"
                            % (name, cur_label, label))
                h = prefetch_image(image, digest, arch, name, pin)
                _write_block(full, k, pin, digest, h,
                             tracked=(track["tag"], tag)
                             if row.get("major_hop") or row.get("line_hop") else None)
                if ls_text is not None:
                    _write_text(ls_full, ls_text)
                    wrote.append(track["lockstep"])
                wrote.append(path)
                out[key] = {**row, "outcome": "moved"}
            except Exception as e:  # noqa: BLE001 — every unreadable input holds THIS recipe by name
                out[key] = {"name": name, "file": path, "outcome": "held",
                            "reason": str(e)[:300]}
                write_state("2-resolve", "recipes: %s HELD — %s" % (name, str(e)[:200]))
    _state["recipes"] = out
    return sorted(set(wrote))


# --- point 2, the image-line homes ([[press-recipe-versions]] part 3) ----------------
# The YAML/TOML homes — CI job images, the runner config's floor images, the Kestra flows'
# task images — are digests the walker rewrites IN PLACE: no recipe, no prefetch (nothing is
# hashed; the runner and the exec sandbox pull by digest). A line opts in with a MARKER in its
# trailing comment, one of three words, each naming where that line's version lives:
#   # tracked: <tag|shape>   the registry — THIS walk moves it (a name tag re-resolved, or
#                            the highest full match of a shape, exactly the recipe classes)
#   # lockstep: <recipe>     a recipe's literal copy — moved WITH the recipe by
#                            `lockstep_rewrite`; the lint holds the copy to the recipe
#   # loaded: <recipe>       a store-built image's FIXED tag, re-pointed by the loader
#                            (hosts/msa2/ci-images.nix) — moves with nixpkgs, never here
#   # held: <reason>         a line a NAMED mechanism limit stops from moving — never
#                            resolved, but named HELD with its reason in every receipt, so
#                            the gap stays visible (the gate's own image under nixci's
#                            image-seeded /nix volume, 2026-09-04 — [[gate-image-nix-cache]])
# The declared-pin lint (ci/declared-pin-lint.py) imports THIS parser and THIS scan set, so
# "every image line is declared" (the lint) and "every declared line moves" (the walk) are
# one enumeration — parser and trigger are one capability (CLAUDE.md).
# The GitLab CI files among them are the homes where a job's `services:` list carries images
# too — a scratch database beside a job (the gate's authentik-walk, [[authentik-walk-in-gate]]).
# One form is read there, `- name: <image>` with its marker on that line; any other form is a
# refusal by name, so no service can sit where the lint does not look.
CI_HOMES = ("ci/*.yml", ".gitlab-ci.yml", "sites/*/.gitlab-ci.yml", "app/*/.gitlab-ci.yml")
IMAGE_HOMES = CI_HOMES + ("app/gitlab-runner/config.toml", "app/kestra-flows/*.yaml",
                          "app/*/compose.yaml")
SERVICES_RE = re.compile(r"^(?P<indent>\s*)services:(?P<rest>.*)$")
SERVICE_ITEM_RE = re.compile(r"^(?P<indent>\s*)-\s+(?P<body>.*)$")
SERVICE_FORM = ("a service is written `- name: <image>:<tag>@<digest>` with its marker on that "
                "line — the one form the declared-pin lint reads")
MARKER_WORDS = ("tracked", "lockstep", "loaded", "held")
MARKER_RE = re.compile(r"#\s*(%s):\s*(.*)$" % "|".join(MARKER_WORDS))
IMAGE_REF_RE = re.compile(
    r"^(?P<image>[a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*)*)"
    r"(?::(?P<tag>[A-Za-z0-9_][A-Za-z0-9._-]{0,127}))?"
    r"(?:@(?P<digest>sha256:[0-9a-f]{64}))?$")
YAML_KEY_RE = re.compile(r"^(?P<indent>\s*)(?P<key>image|containerImage|name):(?P<rest>.*)$")
TOML_KEY_RE = re.compile(r'^(?P<indent>\s*)image\s*=\s*"(?P<value>[^"]*)"(?P<rest>.*)$')


def parse_image_line(line: str, toml: bool = False):
    """One line of a YAML or TOML home → None when it carries no image key, else a dict:
    `key`, `indent`, `value` (the raw reference text), `empty` (a valueless `image:` — the
    block form's opener), `interp` (a `${…}` value — compose's interpolation, never a
    reference), `image`/`tag`/`digest` (parsed, or `error` naming why not), `marker`
    ((word, value) or None — two words is an `error`). A comment line never parses; a TOML
    file reads `image = "…"` alone (a runner's `name = "…"` is a runner, not an image). Pure."""
    if line.lstrip().startswith("#"):
        return None
    if toml:
        m = TOML_KEY_RE.match(line)
        if not m:
            return None
        key, value, rest = "image", m.group("value"), m.group("rest")
    else:
        m = YAML_KEY_RE.match(line)
        if not m:
            return None
        key, rest = m.group("key"), m.group("rest").strip()
        if not rest or rest.startswith("#"):
            return {"key": key, "indent": len(m.group("indent")), "value": "", "empty": True,
                    "interp": False, "marker": None}
        if rest[0] in "\"'":
            q = rest[0]
            end = rest.find(q, 1)
            if end < 0:
                return {"key": key, "indent": len(m.group("indent")), "value": rest,
                        "empty": False, "interp": False, "marker": None,
                        "error": "unterminated quote"}
            value, rest = rest[1:end], rest[end + 1:]
        elif rest.startswith("$"):
            value, rest = rest, ""  # compose's `${X:?…}` — spaces and all, never a reference
        else:
            cut = re.match(r"(\S+)(.*)$", rest)
            value, rest = cut.group(1), cut.group(2)
    out = {"key": key, "indent": len(m.group("indent")), "value": value, "empty": False,
           "interp": value.startswith("$"), "marker": None}
    rest = rest.strip()
    if rest and not rest.startswith("#"):
        out["error"] = "text after the reference: %r" % rest[:40]
    words = re.findall(r"#\s*(%s):" % "|".join(MARKER_WORDS), rest)
    if len(words) > 1:
        out["error"] = "two markers on one line (%s)" % ", ".join(words)
    elif words:
        mk = MARKER_RE.search(rest)
        mval = mk.group(2).strip()
        # a hold carries a REASON (free text, to the end of the line); the others a token
        out["marker"] = (mk.group(1), mval if mk.group(1) == "held" else mval.split()[0]
                         if mval else "")
    if out["interp"]:
        return out
    r = IMAGE_REF_RE.match(value)
    if not r:
        out.setdefault("error", "not an image reference: %r" % value[:60])
        return out
    out.update({"image": r.group("image"), "tag": r.group("tag"), "digest": r.group("digest")})
    return out


def find_image_lines(root: str) -> list:
    """Every image line in the declared homes under `root`, by path then line — each
    `parse_image_line` result plus `path` and `line`. A `name:` counts only inside the block
    form (directly under a valueless `image:`, more indented); anywhere else it is a name.
    In a CI home a `services:` list's items are images too: an item written `- name: <ref>`
    reads like any image line; any other item (a bare string, a map opening with another
    key, an empty name) and a list written inline come back with `error` (SERVICE_FORM), so
    the lint reds them by line; an item's other keys are its own. Files are read as text;
    an unreadable home is skipped (the lint walks the same set and reds what it cannot
    read)."""
    out = []
    for pat in IMAGE_HOMES:
        ci = pat in CI_HOMES
        for full in sorted(glob.glob(os.path.join(root, pat))):
            rel = os.path.relpath(full, root)
            try:
                lines = open(full).read().splitlines()
            except OSError:
                continue
            block = None  # the indent of an open valueless `image:`
            svc = None  # an open `services:` list in a CI home: [its indent, its items' indent]
            for n, raw in enumerate(lines, 1):
                if ci:
                    text, indent = raw.strip(), len(raw) - len(raw.lstrip())
                    if svc is not None and text and not text.startswith("#"):
                        item = SERVICE_ITEM_RE.match(raw)
                        if indent < svc[0] or (indent == svc[0] and not item):
                            svc = None  # the list ended; this line is read below
                        else:
                            if item and svc[1] is None:
                                svc[1] = indent  # YAML lets the items sit at the key's indent
                            if item and indent == svc[1]:
                                p = None
                                if re.match(r"name:(\s|$)", item.group("body")):
                                    p = parse_image_line(raw.replace("-", " ", 1))
                                if p is None or p.get("empty"):
                                    p = {"key": "services", "indent": indent,
                                         "value": item.group("body")[:60], "empty": False,
                                         "interp": False, "marker": None, "error": SERVICE_FORM}
                                out.append({**p, "path": rel, "line": n})
                            continue
                    m = SERVICES_RE.match(raw)
                    if m:
                        if block is not None and indent <= block:
                            block = None
                        rest = m.group("rest").strip()
                        if not rest or rest.startswith("#"):
                            svc = [indent, None]
                        else:
                            out.append({"key": "services", "indent": indent, "value": rest[:60],
                                        "empty": False, "interp": False, "marker": None,
                                        "error": "services written inline — " + SERVICE_FORM,
                                        "path": rel, "line": n})
                        continue
                p = parse_image_line(raw, toml=rel.endswith(".toml"))
                if p is None:
                    if raw.strip() and not raw.lstrip().startswith("#") and block is not None \
                            and len(raw) - len(raw.lstrip()) <= block:
                        block = None
                    continue
                if p.get("empty"):
                    block = p["indent"] if p["key"] == "image" else None
                    continue
                if p["key"] == "name":
                    if block is None or p["indent"] <= block:
                        block = None
                        continue
                block = None
                out.append({**p, "path": rel, "line": n})
    return sorted(out, key=lambda ln: (ln["path"], ln["line"]))


def rewrite_image_lines(text: str, nums: list, old_ref: str, new_ref: str) -> str:
    """The listed lines (1-based) each carry `old_ref` exactly once and get `new_ref`
    there — comment, marker, quoting and indentation untouched; every other line is left
    alone. A listed line without the reference refuses (the pin-line rule). Pure."""
    lines = text.split("\n")
    for n in nums:
        if n < 1 or n > len(lines) or lines[n - 1].count(old_ref) != 1:
            raise ValueError("line %d does not carry %s exactly once" % (n, old_ref))
        lines[n - 1] = lines[n - 1].replace(old_ref, new_ref)
    return "\n".join(lines)


def _files_clause(r: dict) -> str:
    files = r.get("files") or []
    if len(files) > 2 and len({os.path.dirname(f) for f in files}) == 1:
        where = "%d files under %s" % (len(files), os.path.dirname(files[0]))
    else:
        where = ", ".join(files)
    return "%d line%s in %s" % (r.get("lines", 0), "" if r.get("lines") == 1 else "s", where)


def resolve_images(dry: bool = False) -> list:
    """The image-line walk: every `# tracked:` line in the homes, grouped by image and
    tracked tag (the four python:3.12-alpine lines are ONE pin), each group resolved once —
    a name tag by manifest HEAD, a shape by the tag list — and rewritten on every line of the
    group in one commit, or HELD by name (a bare tag, lines that disagree, an unreadable
    registry); `dry` decides and writes nothing. Returns the paths rewritten; every group's
    exit lands in _state['images'] (the which-exit rule)."""
    groups, out, wrote = {}, {}, []
    for ln in find_image_lines(WORK_DIR):
        mk = ln.get("marker")
        if ln.get("interp") or not mk or mk[0] not in ("tracked", "held"):
            continue
        if mk[0] == "held":  # named, never resolved — the receipt carries the reason
            key = "%s:%s" % (ln.get("image") or ln.get("value", "?"), ln.get("tag") or "?")
            out[key] = {"name": key, "image": ln.get("image"), "files": [ln["path"]],
                        "lines": 1, "outcome": "held", "reason": mk[1] or "no reason given"}
            continue
        if ln.get("error") or not ln.get("image"):
            key = "%s:%d" % (ln["path"], ln["line"])
            out[key] = {"name": key, "image": ln.get("value", "?"), "files": [ln["path"]],
                        "lines": 1, "outcome": "held",
                        "reason": "unparsable marked line — %s" % ln.get("error", "no image")}
            continue
        groups.setdefault((ln["image"], mk[1]), []).append(ln)
    for (image, tracked), ls in sorted(groups.items()):
        key = "%s:%s" % (image, tracked)
        files = sorted({ln["path"] for ln in ls})
        row = {"name": key, "image": image, "files": files, "lines": len(ls)}
        try:
            refs = sorted({(ln["tag"] or "", ln["digest"] or "") for ln in ls})
            if len(refs) != 1:
                raise ValueError("its %d lines carry %d different references — align them "
                                 "by hand, then the walk moves them together" % (len(ls), len(refs)))
            cur_tag, cur_digest = refs[0]
            if not cur_digest:
                raise ValueError("bare tag at %s — pin it (a marker is not a pin; the press "
                                 "moves pins, it does not create them)"
                                 % ", ".join("%s:%d" % (ln["path"], ln["line"]) for ln in ls))
            row["current"] = cur_tag
            reg = Registry(image)
            if "*" in tracked:
                tag, _, outside = pick_version_tag(reg.tags(), tracked)
                if outside:
                    row["outside"] = ("newer-looking tag(s) outside shape %s: %s"
                                      % (tracked, ", ".join(outside)))
            else:
                tag = tracked
            row["tracked"] = "%s:%s" % (image, tag)
            digest = reg.tag_digest(tag)
            if digest == cur_digest and tag == cur_tag:
                out[key] = {**row, "outcome": "current"}
                continue
            row.update({"target": tag, "digest": digest})
            if dry:
                out[key] = {**row, "outcome": "dry"}
                continue
            old_ref = "%s:%s@%s" % (image, cur_tag, cur_digest)
            new_ref = "%s:%s@%s" % (image, tag, digest)
            for path in files:
                full = os.path.join(WORK_DIR, path)
                nums = [ln["line"] for ln in ls if ln["path"] == path]
                _write_text(full, rewrite_image_lines(open(full).read(), nums, old_ref, new_ref))
            wrote += files
            out[key] = {**row, "outcome": "moved"}
            write_state("2-resolve", "images: " + _image_line(out[key]))
        except Exception as e:  # noqa: BLE001 — every unreadable input holds THIS group by name
            out[key] = {**row, "outcome": "held", "reason": str(e)[:300]}
            write_state("2-resolve", "images: %s HELD — %s" % (key, str(e)[:200]))
    _state["images"] = out
    return sorted(set(wrote))


def _image_line(r: dict) -> str:
    """One image group's clause: its exit, where its lines live, and a shape's outsider
    warning. Pure."""
    o = r.get("outcome")
    if o in ("moved", "dry"):
        if r.get("current") == r.get("target"):
            s = "%s %s digest refresh%s" % (r["image"], r.get("current"),
                                             " (dry)" if o == "dry" else "")
        else:
            s = "%s %s → %s%s" % (r["image"], r.get("current"), r.get("target"),
                                   " (dry)" if o == "dry" else "")
        s += " (%s)" % _files_clause(r)
    elif o == "current":
        s = "%s current" % r["name"]
    else:
        s = "%s HELD (%s)" % (r["name"], r.get("reason", "?"))
    if r.get("outside"):
        s += " ⚠ " + r["outside"]
    return s


def images_summary() -> str:
    """The receipt's clause for the image-line homes — every tracked group as moved,
    current, dry, or HELD with its reason (the goal's Done means: a receipt that names
    every surface). A run that never resolved says so."""
    im = _state.get("images")
    if im is None:
        return "images: not resolved this run"
    if not im:
        return "images: no line declares a tracked tag"
    return "images: " + "; ".join(_image_line(r) for _, r in sorted(im.items()))


def images_title_suffix(compact: bool = False) -> str:
    """'; images: nixos/nix, python:3.12-alpine' — only what MOVED, by name (`compact`
    counts them)."""
    moved = [r["name"] for _, r in sorted((_state.get("images") or {}).items())
             if r.get("outcome") == "moved"]
    return moved_clause("images", moved, compact)


# --- point 2, the SOURCE pins ([[craig-upstream-on-press]], session 33) ---------------
# The fourth shape, and the last hand-typed version class: a build that fetches somebody
# else's SOURCE at a pinned rev with fixed-output hashes beside it — craig's upstream tree
# and its fdkaac helper, quartz-builder's Quartz tree. There is no registry to ask and no
# tag to re-resolve, so each pin declares its own ROUTE, exactly as a recipe declares
# `versionFrom` because kestra's OCI label reads `nightly` and factorio has none:
#   trackedRef = "branch:<name>"   the head of that branch IS the target. Upstream practice,
#                                  not a fallback: quartz's own upgrade path is a branch pull
#                                  (Daniel, 2026-09-03 — app/quartz-builder/image.nix's
#                                  version rule), and craig publishes NO version at all —
#                                  0 releases, 0 tags, `package.json` version `0.0.0` on the
#                                  live line, no OCI labels on its ghcr image, and images
#                                  tagged by branch name (measured 2026-09-04). A declared
#                                  `versionAttr` takes nixpkgs' own shape for this case:
#                                  `<base>-unstable-<commit date>`.
#   trackedRef = "tags:<shape>"    the highest tag matching the shape IN FULL — the recipe
#                                  walker's `pick_version_tag`, unchanged, over the forge's
#                                  tag list instead of a registry's (fdkaac, whose upstream
#                                  publishes tags and no releases).
# `successorRef` is REPORTED in every receipt and NEVER taken — the postgres-major rule at a
# source pin: craig's `master` is v3 (a migration, [[craig-v3-hop]]) and quartz's `v5` is a
# hold with named blockers, and a press that silently hopped either would be a service
# migration nobody asked for.
#
# What moves is NAMED, never positional: the contract states the attr holding the rev, the
# hash, the version and (craig) the yarn-deps hash, and each of those names must appear
# EXACTLY ONCE in the file as a literal double-quoted line — the same pin-line law every
# recipe obeys. `coupledFiles` are refreshed FROM THE FETCHED TREE in the same write
# (quartz vendors upstream's `package.json` + `package-lock.json`, and its build fails when
# they differ from the rev's — so moving the rev without them is a red gate by construction).
#
# ⚠ A source move is a REBUILD, not a pull: its failure mode is a red gate that stops the
# whole press, where a bad digest would only hold one line. That is why both branch-routed
# pins track a line whose shape the build is written for, and why the successor is a report.
SOURCE_FIELDS = ("trackedSource", "trackedRef", "successorRef", "revAttr", "hashAttr",
                 "versionAttr", "yarnHashAttr", "coupledFiles", "submodules")
SOURCE_RE = re.compile(r'^\s*trackedSource\s*=\s*"', re.M)
FORGE_RE = re.compile(r"^github:([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)$")
ATTR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_'-]*$")
UNSTABLE_RE = re.compile(r"-unstable-\d{4}-\d{2}-\d{2}$")


def split_sources(text: str) -> list:
    """A file's source-pin CONTRACT blocks: one part per `trackedSource` line, each running
    to the next (parts[0] is everything before the first). A file with none returns []. The
    pin ATTRS are looked up in the whole file by name, not in the part — craig's yarn-deps
    hash sits 130 lines below its contract, inside the tree derivation. Pure."""
    cuts = [m.start() for m in SOURCE_RE.finditer(text)]
    if not cuts:
        return []
    return [text[a:b] for a, b in zip(cuts, cuts[1:] + [len(text)])]


def parse_source(part: str) -> dict:
    """One contract block → its fields, validated. Raises on anything the writer cannot
    move safely — an unknown forge, a route that is neither `branch:` nor `tags:`, a missing
    required attr name, a `tags:` shape with no versionAttr to write the version into (the
    tag IS the version there, and dropping it would leave the derivation's version lying).
    Pure."""
    f = {}
    for field in SOURCE_FIELDS:
        m = re.findall(r'^\s*%s\s*=\s*"([^"]*)"\s*;' % field, part, re.M)
        if len(m) > 1:
            raise ValueError("source pin %s: %d matches (want at most 1)" % (field, len(m)))
        f[field] = m[0] if m else None
    if not FORGE_RE.match(f["trackedSource"] or ""):
        raise ValueError("trackedSource %r: want github:<owner>/<repo>" % f["trackedSource"])
    for field in ("trackedRef", "hashAttr"):
        if not f[field]:
            raise ValueError("source pin declares no %s" % field)
    for ref in (f["trackedRef"], f["successorRef"]):
        if ref is None:
            continue
        kind, _, key = ref.partition(":")
        if kind not in ("branch", "tags") or not key:
            raise ValueError("ref %r: want branch:<name> or tags:<shape>" % ref)
        if kind == "tags" and "*" not in key:
            raise ValueError("tags ref %r is not a shape (no *)" % ref)
    kind = f["trackedRef"].split(":", 1)[0]
    if kind == "branch" and not f["revAttr"]:
        raise ValueError("a branch ref moves a rev — declare revAttr")
    if kind == "tags" and not f["versionAttr"]:
        raise ValueError("a tags ref moves a version — declare versionAttr")
    for field in ("revAttr", "hashAttr", "versionAttr", "yarnHashAttr"):
        if f[field] is not None and not ATTR_NAME_RE.match(f[field]):
            raise ValueError("%s %r is not an attr name" % (field, f[field]))
    if f["submodules"] not in (None, "true"):
        raise ValueError('submodules %r: want "true" or the line omitted' % f["submodules"])
    owner, repo = FORGE_RE.match(f["trackedSource"]).groups()
    return {"source": f["trackedSource"], "owner": owner, "repo": repo,
            "name": repo, "ref": f["trackedRef"], "successor": f["successorRef"],
            "rev_attr": f["revAttr"], "hash_attr": f["hashAttr"],
            "version_attr": f["versionAttr"], "yarn_attr": f["yarnHashAttr"],
            "coupled": (f["coupledFiles"] or "").split(),
            "submodules": f["submodules"] == "true"}


def read_attr(text: str, attr: str) -> str:
    """The one literal line an attr name owns. Exactly one, or raise — the pin-line law."""
    m = re.findall(r'^\s*%s\s*=\s*"([^"]*)"\s*;' % re.escape(attr), text, re.M)
    if len(m) != 1:
        raise ValueError("attr %s: %d literal lines (want exactly 1)" % (attr, len(m)))
    return m[0]


def rewrite_attr(text: str, attr: str, new: str) -> str:
    """That same line, moved. Exactly one replacement, or raise. Pure."""
    pat = re.compile(r'^(\s*%s\s*=\s*")[^"]*(";)' % re.escape(attr), re.M)
    text, n = pat.subn(lambda m: m.group(1) + new + m.group(2), text)
    if n != 1:
        raise ValueError("attr %s: %d replacements (want exactly 1)" % (attr, n))
    return text


def unstable_version(current: str, date: str) -> str:
    """nixpkgs' own shape for a branch-tracked pin: `<base>-unstable-<YYYY-MM-DD>`, the base
    being whatever the version was before any previous `-unstable-` suffix (so the date is
    replaced, never stacked). A rev-shaped or empty base becomes `0`. Pure."""
    base = UNSTABLE_RE.sub("", current or "")
    if not base or re.fullmatch(r"[0-9a-f]{7,40}", base):
        base = "0"
    return "%s-unstable-%s" % (base, date[:10])


def find_sources(root: str) -> list:
    """Every file under app/ and modules/ carrying at least one source-pin contract
    (relative paths, sorted) — the scan set the declared-pin lint imports, so "every source
    hash is declared" and "every declared source moves" are one enumeration."""
    out = []
    for d in RECIPE_DIRS:
        for dirpath, _, files in os.walk(os.path.join(root, d)):
            for fn in files:
                if not fn.endswith(".nix"):
                    continue
                full = os.path.join(dirpath, fn)
                try:
                    text = open(full).read()
                except OSError:
                    continue
                if SOURCE_RE.search(text):
                    out.append(os.path.relpath(full, root))
    return sorted(out)


NIX32 = "0123456789abcdfghijklmnpqrsvwxyz"


def nix32_to_sri(h: str) -> str:
    """nix's base32 (what `prefetch-yarn-deps` prints) → the SRI string the recipes hold.
    Done here rather than by `nix hash convert` because a pure function is provable in the
    self-test against a measured pair, and the press then owes one fewer subprocess whose
    CLI surface moves between nix releases. Pure."""
    n = len(h) * 5 // 8
    out = bytearray(n)
    for i, c in enumerate(reversed(h)):
        d = NIX32.find(c)
        if d < 0:
            raise ValueError("nix32 %r: bad character %r" % (h, c))
        idx, off = (i * 5) // 8, (i * 5) % 8
        out[idx] |= (d << off) & 0xFF
        carry = d >> (8 - off) if off else 0
        if idx + 1 < n:
            out[idx + 1] |= carry
        elif carry:
            raise ValueError("nix32 %r: overflow past the digest" % h)
    if n != 32:
        raise ValueError("nix32 %r decodes to %d bytes, want 32" % (h, n))
    return "sha256-" + base64.b64encode(bytes(out)).decode()


class Forge:
    """One GitHub repo, anonymous. Every read raises on anything but a clean answer — the
    walk turns that into a hold by name (and the anonymous rate limit, 60/h per IP, is one
    of the things it can raise about; the press makes ~3 calls per pin)."""

    def __init__(self, owner: str, repo: str):
        self.owner, self.repo = owner, repo

    def _get(self, path: str):
        url = "https://api.github.com/repos/%s/%s/%s" % (self.owner, self.repo, path)
        try:
            return json.loads(_http_get(url))
        except urllib.error.HTTPError as e:
            raise ValueError("%s → HTTP %d %s" % (url, e.code, e.reason)) from None

    def commit(self, ref: str) -> tuple:
        """(sha, committer date) for a branch, tag or rev."""
        d = self.commit_raw(ref)
        return (d["sha"], d["commit"]["committer"]["date"])

    def commit_raw(self, ref: str) -> dict:
        d = self._get("commits/" + urllib.parse.quote(ref, safe=""))
        if not d.get("sha") or not (d.get("commit") or {}).get("committer", {}).get("date"):
            raise ValueError("commit %s: no sha/date in the answer" % ref)
        return d

    def tags(self, max_pages: int = 5) -> list:
        out = []
        for page in range(1, max_pages + 1):
            got = self._get("tags?per_page=100&page=%d" % page)
            out += [t["name"] for t in got if t.get("name")]
            if len(got) < 100:
                break
        if not out:
            raise ValueError("%s/%s lists no tags" % (self.owner, self.repo))
        return out

    def ahead_by(self, base: str, head: str):
        """How far `head` is past `base`, or None when the compare cannot be read — a
        successor's DISTANCE is decoration on a warning, never a reason to hold."""
        try:
            return self._get("compare/%s...%s" % (base, head)).get("ahead_by")
        except Exception:  # noqa: BLE001 — decoration only
            return None


def prefetch_source(owner: str, repo: str, rev: str, submodules: bool) -> tuple:
    """nix-prefetch-git → (SRI hash, the fetched tree's store path). `rev` is always a
    full sha — the caller resolves a branch or a tag to one first, so this can assert the
    echoed rev EXACTLY. `--fetch-submodules`
    is declared per pin and is load-bearing: craig fetches its `locale/` submodule, and a
    prefetch without the flag hashes a different tree (fetchFromGitHub with
    fetchSubmodules = true resolves through fetchgit, so the NAR hashes match by
    construction only when the flag does)."""
    cmd = ["nix-prefetch-git", "--url", "https://github.com/%s/%s" % (owner, repo),
           "--rev", rev, "--quiet"]
    if submodules:
        cmd.append("--fetch-submodules")
    p = run_fetch(cmd, "nix-prefetch-git %s/%s@%s" % (owner, repo, rev[:12]))
    if p.returncode != 0:
        raise ValueError("nix-prefetch-git %s/%s@%s rc=%d: %s"
                         % (owner, repo, rev[:12], p.returncode, (p.stderr or "")[-300:]))
    try:
        got = json.loads(p.stdout)
    except ValueError:
        raise ValueError("nix-prefetch-git output is not JSON: %s"
                         % (p.stdout or "")[-300:]) from None
    for field in ("hash", "path", "rev"):
        if not got.get(field):
            raise ValueError("prefetch output missing %s: %s" % (field, p.stdout[-300:]))
    if got["rev"] != rev:
        raise ValueError("prefetch echoed rev %s for requested %s — refusing"
                         % (got["rev"], rev))
    return (got["hash"], got["path"])


YARN_MASK_RE = re.compile(r"rm: cannot remove '[^']*': Directory not empty")


def yarn_err(stderr: str) -> str:
    """Pure (self-tested): prefetch-yarn-deps' failure text, with its own MASKING named.
    The tool runs four download workers under one `Promise.all` and cleans up in a
    `finally`: when a worker throws, Promise.all rejects at once but the other three
    keep writing into the temp dir, so the finally's `rm -rf` fails ENOTEMPTY — and a
    throw inside `finally` REPLACES the pending exception, so node prints the CLEANUP
    error and discards the cause. Measured 2026-09-04: the real error was
    `spawn tar ENOENT`, and not one byte of it reached stderr; the receipt pointed a
    reader at /tmp for a missing package. Keep the HEAD of the text (node's `Error:`
    line leads; the stack and the object dump follow) and drop node's deprecation
    noise, which would otherwise be the only thing a short excerpt showed."""
    lines = [ln for ln in (stderr or "").strip().splitlines()
             if not ln.startswith("(node:") and not ln.startswith("(Use `node")
             and not re.match(r"\s+at \S", ln)]
    err = "\n".join(lines).strip()[:1200]
    if YARN_MASK_RE.search(err):
        err += ("  [NOTE: this is the tool's cleanup racing its own still-running "
                "workers — the REAL error was discarded. Re-run "
                "`prefetch-yarn-deps <lock> --builder` in a scratch dir to see it.]")
    return err


def prefetch_yarn(tree: str) -> str:
    """prefetch-yarn-deps over the FETCHED tree's yarn.lock → the offline cache's SRI hash.
    The lock is read from the tree the rev just produced, never from the workspace: the two
    hashes are one move (craig's `yarn.lock` changed in +107 −1 lines across its 3-commit v2
    hop, so a rev written without this is a build that cannot resolve)."""
    lock = os.path.join(tree, "yarn.lock")
    if not os.path.exists(lock):
        raise ValueError("no yarn.lock in the fetched tree (%s)" % tree)
    p = run_fetch(["prefetch-yarn-deps", lock], "prefetch-yarn-deps %s" % tree)
    if p.returncode != 0:
        raise ValueError("prefetch-yarn-deps rc=%d: %s"
                         % (p.returncode, yarn_err(p.stderr)))
    out = [ln.strip() for ln in p.stdout.splitlines() if ln.strip()]
    if not out:
        raise ValueError("prefetch-yarn-deps printed no hash")
    return nix32_to_sri(out[-1])


def copy_coupled(tree: str, dest_dir: str, rels: list) -> list:
    """The vendored files a rev owns, refreshed FROM the fetched tree (quartz's
    `package.json` + `package-lock.json`, whose build fails when they differ from the rev's
    — so the pair moves with the rev or the gate reds). Returns what it wrote.

    EVERY source is checked before ANY is copied: these files are not the pin file, so a
    failure half-way through would leave the workspace carrying one refreshed file against
    an unmoved rev — a skew the press does not commit (it commits only what the walk
    returns) but that the workspace's own `checkout -B` does not reliably discard either.
    Validate, then write."""
    missing = [rel for rel in rels if not os.path.exists(os.path.join(tree, rel))]
    if missing:
        raise ValueError("coupled file(s) not in the fetched tree: %s" % ", ".join(missing))
    done = []
    for rel in rels:
        dst = os.path.join(dest_dir, rel)
        shutil.copyfile(os.path.join(tree, rel), dst)
        os.chmod(dst, 0o644)  # the store's copy is read-only; the workspace's must not be
        done.append(rel)
    return done


def source_successor(c: dict, forge: Forge, cur_rev: str) -> tuple:
    """The declared successor's line for the receipt — REPORTED, never taken (craig's
    `master` is v3, quartz's `v5` is a hold with named blockers) — and whether it is still
    PENDING: a `tags:` successor no tag matches yet, which the receipt says plainly and
    without a warning — bpmn-auto-layout follows its 2.0.0 pre-releases, and the final 2.0.0
    is the successor nobody has published ([[obsidianai-bpmn-layout]]). The tag list was
    read, so "not published yet" is a reading, never a probe that could not look. A probe
    that cannot be read WARNS with its reason: a successor decides nothing here, so holding
    the pin on it would freeze a line that is otherwise perfectly resolvable (the recipe
    walker's no-rider rule, same reasoning as postgres)."""
    kind, _, key = c["successor"].partition(":")
    try:
        if kind == "branch":
            sha, date = forge.commit(key)
            ahead = forge.ahead_by(cur_rev, sha) if cur_rev else None
            return ("successor %s exists (%s, %s%s) — reported, never taken: the hop is a "
                    "migration with its own session"
                    % (c["successor"], sha[:8], date[:10],
                       ", %d ahead" % ahead if ahead is not None else ""), False)
        tags = forge.tags()
        if not any(shape_re(key).fullmatch(tg) for tg in tags):
            return ("successor %s not published yet (%d tags listed)"
                    % (c["successor"], len(tags)), True)
        tag, version, _ = pick_version_tag(tags, key)
        return ("successor %s exists (%s) — reported, never taken: the hop is a migration "
                "with its own session" % (c["successor"], tag), False)
    except Exception as e:  # noqa: BLE001 — a successor probe never holds the pin
        return "successor probe %s failed: %s" % (c["successor"], str(e)[:160]), False


def resolve_sources(dry: bool = False) -> list:
    """The source-pin walk — the fifth resolver. Returns the paths it rewrote (the coupled
    files beside their recipe); every pin's exit lands in _state['sources'][key] as
    moved | current | held | dry, key = the path or `path#name` in a file holding several
    (craig's tree and its fdkaac helper). Any unreadable input holds THAT pin by name and
    the walk continues."""
    out, wrote = {}, []
    for path in find_sources(WORK_DIR):
        full = os.path.join(WORK_DIR, path)
        try:
            parts = split_sources(open(full).read())
        except Exception as e:  # noqa: BLE001 — an unreadable FILE holds by its name
            out[path] = {"name": os.path.basename(path), "file": path, "outcome": "held",
                         "reason": str(e)[:300]}
            write_state("2-resolve", "sources: %s HELD — %s" % (path, str(e)[:200]))
            continue
        many = len(parts) > 1
        for part in parts:
            name, key = os.path.basename(path), path
            try:
                c = parse_source(part)
                name = c["name"]
                key = "%s#%s" % (path, name) if many else path
                # Re-read: an earlier pin in the SAME file may have written already.
                text = open(full).read()
                # Every declared attr is read BEFORE anything is fetched, so the
                # exactly-once law holds the pin at once rather than after a 30-minute
                # prefetch whose write could never land (the self-test forces this branch
                # by deleting a declared hash line).
                for role in ("rev_attr", "hash_attr", "version_attr", "yarn_attr"):
                    if c[role]:
                        read_attr(text, c[role])
                cur_rev = read_attr(text, c["rev_attr"]) if c["rev_attr"] else None
                cur_ver = read_attr(text, c["version_attr"]) if c["version_attr"] else None
                kind, _, want = c["ref"].partition(":")
                forge = Forge(c["owner"], c["repo"])
                row = {"name": name, "file": path, "ref": c["ref"],
                       "current": cur_ver or (cur_rev or "?")[:8]}
                # `fetch_rev` is ALWAYS a 40-hex sha, whichever route named it: the
                # prefetch is then pinned to a commit rather than to a name that can move
                # between the two reads, and the echo assertion below is exact. The tags
                # route learned this the hard way — nix-prefetch-git echoes the RESOLVED
                # sha for a tag, so an echo check against the tag name refused a perfectly
                # good fdkaac v1.0.9 (measured 2026-09-04, on the walk's first real run).
                if kind == "branch":
                    target_rev, date = forge.commit(want)
                    fetch_rev = target_rev
                    target_ver = unstable_version(cur_ver, date) if c["version_attr"] else None
                    label = target_ver or target_rev[:8]
                    current = (target_rev == cur_rev)
                else:
                    tag, target_ver, outside = pick_version_tag(forge.tags(), want)
                    fetch_rev, _ = forge.commit(tag)
                    target_rev, label = tag, target_ver
                    if outside:
                        row["outside"] = ("newer-looking tag(s) outside shape %s: %s"
                                          % (want, ", ".join(outside)))
                    current = (target_ver == cur_ver)
                if c["successor"]:
                    line, pending = source_successor(c, forge, cur_rev)
                    row["successor_pending" if pending else "successor"] = line
                if current:
                    out[key] = {**row, "outcome": "current"}
                    continue
                row["target"] = label
                if dry:
                    out[key] = {**row, "outcome": "dry"}
                    continue
                write_state("2-resolve", "sources: %s %s → %s — prefetching…"
                            % (name, row["current"], label))
                h, tree = prefetch_source(c["owner"], c["repo"], fetch_rev, c["submodules"])
                new = text
                if c["rev_attr"]:
                    new = rewrite_attr(new, c["rev_attr"], target_rev)
                new = rewrite_attr(new, c["hash_attr"], h)
                if c["version_attr"]:
                    new = rewrite_attr(new, c["version_attr"], target_ver)
                if c["yarn_attr"]:
                    new = rewrite_attr(new, c["yarn_attr"], prefetch_yarn(tree))
                    row["yarn"] = c["yarn_attr"]
                if c["coupled"]:
                    got = copy_coupled(tree, os.path.dirname(full), c["coupled"])
                    wrote += [os.path.join(os.path.dirname(path), r) for r in got]
                    row["coupled"] = ", ".join(got)
                _write_text(full, new)
                wrote.append(path)
                out[key] = {**row, "outcome": "moved"}
            except Exception as e:  # noqa: BLE001 — every unreadable input holds THIS pin
                # 800/500, not 300/200: the first real hold cut its own reason off
                # mid-sentence — `rm: cannot remove '/tmp/tmp.XXXX': ` and nothing
                # after it, i.e. the receipt named a file and hid the verb. A held
                # pin is rare and its whole text is the only thing a reader gets.
                out[key] = {"name": name, "file": path, "outcome": "held",
                            "reason": str(e)[:800]}
                write_state("2-resolve", "sources: %s HELD — %s" % (name, str(e)[:500]))
    _state["sources"] = out
    return sorted(set(wrote))


def sources_summary() -> str:
    """The receipt's clause for every source pin — moved, current, dry or HELD with its
    reason, its declared successor's report beside it. A run that never resolved says so
    (the goal's Done means: a receipt that names every surface, and 'not resolved' is not
    the same fact as 'nothing to do')."""
    ss = _state.get("sources")
    if ss is None:
        return "sources: not resolved this run"
    lines = [_source_line(r) for _, r in sorted(ss.items())]
    return "sources: " + ("; ".join(lines) if lines else "none declare a tracked ref")


def _source_line(r: dict) -> str:
    """One source pin's clause: its exit, the route it took, the coupled files that moved
    with it, and any warning. Pure."""
    o = r.get("outcome")
    if o in ("moved", "dry"):
        s = "%s %s → %s%s" % (r["name"], r.get("current"), r.get("target"),
                              " (dry)" if o == "dry" else "")
        notes = [r.get("ref")]
        if r.get("yarn"):
            notes.append("+%s" % r["yarn"])
        if r.get("coupled"):
            notes.append("+%s" % r["coupled"])
        s += " (%s)" % ", ".join(n for n in notes if n)
    elif o == "current":
        s = "%s current (%s, %s)" % (r["name"], r.get("current"), r.get("ref"))
    else:
        s = "%s HELD (%s)" % (r["name"], r.get("reason", "?"))
    for w in ("successor", "outside"):
        if r.get(w):
            s += " ⚠ " + r[w]
    if r.get("successor_pending"):
        s += " · " + r["successor_pending"]
    return s


def sources_title_suffix(compact: bool = False) -> str:
    """'; sources: craig, fdkaac' — only what MOVED, by name (`compact` counts them)."""
    moved = [r["name"] for _, r in sorted((_state.get("sources") or {}).items())
             if r.get("outcome") == "moved"]
    return moved_clause("sources", moved, compact)

def host_netbird_version() -> str:
    """`pkgs.netbird.version` from the workspace flake — the version nixpkgs chose for the
    HOST agent through the ADR-0019 overlay, read AFTER `nix flake update` (main() orders it
    so) out of the lock the press just moved. Unreadable → raises → hold."""
    p = subprocess.run(["nix", "eval", "--raw",
                        ".#nixosConfigurations.msa2.pkgs.netbird.version"],
                       capture_output=True, text=True, cwd=WORK_DIR, timeout=15 * 60)
    v = (p.stdout or "").strip()
    if p.returncode != 0 or not re.fullmatch(r"\d+\.\d+\.\d+", v):
        raise ValueError("nix eval pkgs.netbird.version rc=%d: %r %s"
                         % (p.returncode, v[:40], (p.stderr or "")[-200:]))
    return v


def netbird_decision(current: str, target: str) -> tuple:
    """Pure: (outcome, reason) — equal → current; host newer → hop; host OLDER → held:
    derived means "the host's number", but a machine never moves a sidecar backwards — a
    nixpkgs regression is a human's question."""
    if current == target:
        return ("current", "sidecar %s == host agent" % current)
    if _vt(target) > _vt(current):
        return ("hop", "%s → %s (host agent)" % (current, target))
    return ("held", "host agent %s is OLDER than the sidecar %s — not moving backwards"
            % (target, current))


def resolve_netbird(dry: bool = False) -> list:
    """The sidecar's PAIRING resolver ([[netbird-sidecar-version-picker]]; ADR-0075's
    2026-08-29 amendment): the target is DERIVED from the host agent's version, so the press
    discovers nothing — the registry is asked for one thing only, the digest of a version
    already chosen. Every unreadable input holds netbird by name; nothing cancels the press."""
    def held(reason, **extra):
        _state["netbird"] = {"outcome": "held", "reason": str(reason)[:300], **extra}
        write_state("2-resolve", "netbird: HELD — %s" % str(reason)[:200])

    try:
        text = open(os.path.join(WORK_DIR, SIDECAR_RECIPE)).read()
        rec = parse_recipe(text)
        current = recipe_version(rec["finalImageTag"])
        target = host_netbird_version()
    except Exception as e:  # noqa: BLE001 — every unreadable input is the same hold
        held("inputs unreadable: %s" % e)
        return []
    outcome, reason = netbird_decision(current, target)
    if outcome != "hop":
        _state["netbird"] = {"outcome": outcome, "current": current, "target": target,
                             "reason": reason}
        write_state("2-resolve", "netbird: %s — %s" % (outcome, reason))
        return []
    try:
        digest = Registry(rec["imageName"]).tag_digest(target)
        pin = _pin_tag(target, digest)
        if dry:
            _state["netbird"] = {"outcome": "dry", "current": current, "target": target,
                                 "digest": digest, "reason": reason}
            write_state("2-resolve", "netbird (dry): would move %s" % reason)
            return []
        write_state("2-resolve", "netbird: prefetching %s…" % pin)
        h = prefetch_image(rec["imageName"], digest, _recipe_attr(text, "arch", "amd64"),
                           _recipe_attr(text, "finalImageName"), pin)
        _write_recipe(os.path.join(WORK_DIR, SIDECAR_RECIPE), pin, digest, h)
    except Exception as e:  # noqa: BLE001 — hold, never cancel the press
        held(e, current=current, target=target)
        return []
    _state["netbird"] = {"outcome": "hop", "current": current, "target": target,
                         "reason": reason}
    write_state("2-resolve", "netbird: %s" % reason)
    return [SIDECAR_RECIPE]


def recipes_summary() -> str:
    """The receipt's clause for the sidecar and every walked recipe — each named as moved,
    current, dry, or HELD with its reason, a bounded tag's successor beside it (the goal's
    Done means: a receipt that names every surface). A run that never resolved says so."""
    nb, rs = _state.get("netbird"), _state.get("recipes")
    if nb is None and rs is None:
        return "recipes: not resolved this run"
    parts = []
    if nb:
        o = nb.get("outcome")
        if o in ("hop", "dry"):
            parts.append("sidecar %s%s" % (nb.get("reason", "?"), " (dry)" if o == "dry" else ""))
        elif o == "current":
            parts.append("sidecar current (%s)" % nb.get("current", "?"))
        else:
            parts.append("sidecar HELD (%s)" % nb.get("reason", "?"))
    groups = {}  # file → its recipes' lines: a file holding two recipes IS the pair
    for key, r in sorted((rs or {}).items()):
        groups.setdefault(r.get("file") or key, []).append(_recipe_line(r))
    for f, lines in groups.items():
        if len(lines) > 1:
            parts.append("pair(%s): %s" % (os.path.basename(os.path.dirname(f)),
                                           ", ".join(lines)))
        else:
            parts.append(lines[0])
    return "recipes: " + ("; ".join(parts) if parts else "none declare a tracked tag")


def _recipe_line(r: dict) -> str:
    """One recipe's clause: its exit, a major or line hop, its lockstep file, its landing
    bar's state, and any warning (a bounded tag's successor, a shape's newer-looking
    outsiders, a line hop that waits for its patch). Pure."""
    o = r.get("outcome")
    if o in ("moved", "dry"):
        # A rebuild under the same version (the glibc postgres, 2026-08-26) is a digest
        # refresh: say so rather than printing `18.6 → 18.6`.
        if r.get("current") == r.get("target"):
            s = "%s %s digest refresh%s" % (r["name"], r.get("current"),
                                             " (dry)" if o == "dry" else "")
        else:
            s = "%s %s → %s%s" % (r["name"], r.get("current"), r.get("target"),
                                   " (dry)" if o == "dry" else "")
        notes = []
        if r.get("major_hop"):
            notes.append("major hop %s" % r["major_hop"])
        if r.get("line_hop"):
            notes.append("line hop %s" % r["line_hop"])
        if r.get("lockstep"):
            notes.append("+%s" % r["lockstep"])
        if r.get("bar"):
            notes.append("bar %s %s" % (r["bar"], "met %s" % r["bar_met"]
                                        if r.get("bar_met") else "pending"))
        if notes:
            s += " (%s)" % ", ".join(notes)
    elif o == "current":
        s = "%s current (%s)" % (r["name"], r.get("current"))
    else:
        s = "%s HELD (%s)" % (r["name"], r.get("reason", "?"))
    for w in ("successor", "outside", "line_pending"):
        if r.get(w):
            s += " ⚠ " + r[w]
    return s


def recipes_title_suffix(compact: bool = False) -> str:
    """'; sidecar 0.77.0 → 0.77.1; recipes: nginx, redis' — only what MOVED (the title is
    a git subject; the body carries every outcome); `compact` counts the list."""
    parts = []
    nb = _state.get("netbird") or {}
    if nb.get("outcome") == "hop":
        parts.append("; sidecar %s → %s" % (nb["current"], nb["target"]))
    moved = [r["name"] for _, r in sorted((_state.get("recipes") or {}).items())
             if r.get("outcome") == "moved"]
    parts.append(moved_clause("recipes", moved, compact))
    return "".join(parts)


def prefetch_pins(token: str, dry: bool = False) -> list:
    """The ADR-0075 resolve half — five resolvers over one seat, each holding its own
    subject by name and none writing compose lines: the path-ruled PICKER (gitlab, both
    instances, one legal hop), the derived PAIRING (the netbird sidecar to the host agent's
    version), the WALKER (every recipe that declares a tracked tag), the image-line walk
    (every `# tracked:` line in the CI, runner and Kestra homes — part 3) and the SOURCE-pin
    walk (every build that fetches upstream source at a declared ref — session 33). Returns
    the paths this run rewrote, for the commit."""
    resolve_gitlab(token, dry=dry)
    paths = list((_state.get("gitlab") or {}).get("paths") or [])
    paths += resolve_netbird(dry=dry)
    paths += resolve_recipes(dry=dry)
    paths += resolve_images(dry=dry)
    paths += resolve_sources(dry=dry)
    return paths


def lock_moved(cwd: str | None = None) -> bool:
    return subprocess.run(["git", "diff", "--quiet", "--", "flake.lock"],
                          cwd=cwd or WORK_DIR).returncode != 0


def mr_refused(e: urllib.error.HTTPError, project: str | None, what: str) -> "NoReturn":
    """A merge request GitLab will not take stops the run at 2-resolve in GitLab's own
    words — never an unhandled CRASH ([[press-mr-title-length]])."""
    red("2-resolve", "%s refused the merge request (%s, HTTP %d): %s"
        % (project or PROJECT, what, e.code,
           getattr(e, "forge_body", "") or "no response body read"))


def open_or_refresh_mr(token: str, title: str, body: str,
                       base: str | None = None, project: str | None = None):
    title = fit_title(title)   # every repo's create and refresh passes here
    q = urllib.parse.urlencode({"source_branch": BRANCH, "target_branch": "main",
                                "state": "opened"})
    existing = _api("/merge_requests?%s" % q, token, base=base, project=project)
    if existing:
        iid = existing[0]["iid"]
        try:
            _api("/merge_requests/%d" % iid, token,
                 data={"title": title, "description": body}, method="PUT",
                 base=base, project=project)
        except urllib.error.HTTPError as e:
            if e.code != 400:
                raise
            mr_refused(e, project, "refresh of !%d" % iid)
        return iid, existing[0]["web_url"], "refreshed"
    payload = {"source_branch": BRANCH, "target_branch": "main", "title": title,
               "description": body, "remove_source_branch": True}
    # [[pin-bot-mr-race]]: GitLab can 400 when the create lands a few hundred ms after
    # the push, so a 400 is retried — and the last one reds by name, since a refusal no
    # retry can change (a too-long title, 2026-09-23) reads the same. A 401 must fail on
    # the first attempt, loudly.
    for attempt in range(4):
        try:
            mr = _api("/merge_requests", token, data=payload, method="POST",
                      base=base, project=project)
            return mr["iid"], mr["web_url"], "opened"
        except urllib.error.HTTPError as e:
            if e.code != 400:
                raise
            if attempt == 3:
                mr_refused(e, project, "create, 4 attempts")
            time.sleep(2 * (attempt + 1))


# --- point 2, the sibling half (MR 4): resolve nixci/wallpi/forgepi ---------------

def _cred_helper(token_file: str) -> str:
    """Lazy credential helper (the deploy-pull / Pi self-update idiom, per-invocation
    -c form): git expands $(cat …) itself, so only the PATH appears in argv."""
    return ("!f() { echo \"username=update-press\"; "
            "echo \"password=$(cat %s)\"; }; f" % token_file)


def _sib_git(repo: dict, *args, cred: bool = False, cwd=None):
    cmd = ["git"]
    if cred:
        cmd += ["-c", "credential.helper=%s" % _cred_helper(repo["token_file"])]
    subprocess.run(cmd + list(args), check=True, cwd=cwd or repo["workdir"])


def ensure_sibling_workspace(repo: dict):
    """A press workspace is PRISTINE BY CONSTRUCTION. Everything uncommitted in it
    is residue of a previous run (a held press leaves its lock move behind; a
    parked recipe stays written) and the next press re-derives all of it — while
    a bare `checkout -B` refuses to cross a dirty file that also moved on main.
    Measured 2026-08-22 07:49Z: the held 08-21 press left wallpi's flake.lock
    dirty, the proof MR moved the same file on main, and the first six-repo
    press crashed at this exact line."""
    wd = repo["workdir"]
    if not os.path.isdir(os.path.join(wd, ".git")):
        os.makedirs(os.path.dirname(wd), exist_ok=True)
        _sib_git(repo, "clone", "--branch", "main", repo["repo_url"], wd,
                 cred=True, cwd="/")
    _sib_git(repo, "remote", "set-url", "origin", repo["repo_url"])
    _sib_git(repo, "fetch", "origin", "main", cred=True)
    _sib_git(repo, "checkout", "--force", "-B", BRANCH, "origin/main")
    _sib_git(repo, "reset", "--hard", "origin/main")
    _sib_git(repo, "clean", "-fd")


def sibling_recipe_writes(repo: dict) -> list:
    """Apply the press's path-ruled decision to this sibling's checkout: forgepi's half of
    a gitlab hop ([[gitlab-update-path]]; same version + digest as msa2's instance, the
    same-version rule), and nixci's runner pin, the pair's other half
    ([[gitlab-runner-floor]]). Returns the written paths; they commit beside flake.lock
    and ride the sibling's normal MR."""
    if repo["name"] == NIXCI_RUNNER_PIN["repo"]:
        return nixci_runner_write(repo)
    if repo["name"] != "forgepi":
        return []
    g = _state.get("gitlab") or {}
    if g.get("outcome") != "hop" or not g.get("forge_recipe"):
        return []
    fr = g["forge_recipe"]
    _write_recipe(os.path.join(repo["workdir"], fr["path"]),
                  fr["tag"], fr["digest"], fr["hash"])
    write_state("2-resolve", "forgepi: gitlab recipe → %s" % fr["tag"])
    return [fr["path"]]


def verify_runner_release(version: str) -> str:
    """GitLab's release.sha256 for `version`, its signature checked by gpgv against the
    pinned release key → the binary's SRI hash; raises with the reason on anything else.
    gpgv runs with an empty home of its own, so it consults no keyring but RUNNER_KEYRING,
    and the verdict still names the key (gpg_status_verdict) — never "any key it holds"."""
    if not RUNNER_KEYRING or not os.path.isfile(RUNNER_KEYRING):
        raise ValueError("no release keyring at RUNNER_KEYRING=%r" % RUNNER_KEYRING)
    sums = _http_get(RUNNER_RELEASE_URL % (version, "release.sha256"))
    sig = _http_get(RUNNER_RELEASE_URL % (version, "release.sha256.asc"))
    with tempfile.TemporaryDirectory(prefix="press-runner-sig-") as d:
        for name, body in (("release.sha256", sums), ("release.sha256.asc", sig)):
            with open(os.path.join(d, name), "w", encoding="utf-8", newline="") as f:
                f.write(body)
        p = subprocess.run(["gpgv", "--homedir", d, "--status-fd", "1",
                            "--keyring", RUNNER_KEYRING,
                            os.path.join(d, "release.sha256.asc"),
                            os.path.join(d, "release.sha256")],
                           capture_output=True, text=True)
    why = gpg_status_verdict(p.stdout, RUNNER_KEY_FPR)
    if why or p.returncode != 0:
        raise ValueError("GitLab's release.sha256 for v%s: %s (gpgv rc=%d)"
                         % (version, why or "gpgv refused", p.returncode))
    return hex_to_sri(release_sha256_entry(sums))


def prefetch_runner_binary(version: str) -> str:
    """The release binary's bytes, downloaded into msa2's store under the follow rule →
    their SRI hash. nix-prefetch-url names the path after the URL's file, as nixci's
    fetchurl does, so msa2's cache builder finds it there when it builds nixci's main."""
    url = RUNNER_RELEASE_URL % (version, RUNNER_BINARY)
    p = run_fetch(["nix-prefetch-url", "--type", "sha256", url],
                  "nix-prefetch-url gitlab-runner v%s" % version)
    out = (p.stdout or "").split()
    if p.returncode != 0 or not out:
        raise ValueError("nix-prefetch-url %s rc=%d: %s"
                         % (url, p.returncode, (p.stderr or "")[-300:]))
    return nix32_to_sri(out[-1])


def nixci_runner_write(repo: dict) -> list:
    """nixci's half of the pair: move the runner pin to resolve_gitlab's plan, never down —
    GitLab's signed checksum first, then the bytes, and only then the write (temp + rename).
    Every exit names its outcome in state (the which-exit rule): moved | current | held;
    a hold never stops the press, and GitLab's own hop does not wait on it. Returns the
    written paths."""
    r = _state.get("nixci_runner")
    if not isinstance(r, dict):
        r = _state["nixci_runner"] = {"target": None, "why": "not planned this run"}
    path = os.path.join(repo["workdir"], NIXCI_RUNNER_PIN["path"])

    def hold(why):
        r.update(outcome="held", reason=str(why)[:300])
        write_state("2-resolve", "nixci: runner HELD — %s" % why)
        return []
    try:
        pin = parse_runner_pin(open(path).read())
    except (OSError, ValueError) as e:
        return hold("its pin unreadable at %s: %s" % (NIXCI_RUNNER_PIN["path"], e))
    want = r.get("target")
    r["from"] = pin["version"]
    if not want:
        return hold(r.get("why") or "no runner planned")
    if _vt(want) <= _vt(pin["version"]):
        r.update(outcome="current", to=pin["version"])
        return []
    try:
        write_state("2-resolve", "nixci: runner %s → %s — GitLab's signed checksum…"
                    % (pin["version"], want))
        sri = verify_runner_release(want)
        write_state("2-resolve", "nixci: runner v%s — downloading the binary…" % want)
        got = prefetch_runner_binary(want)
        if got != sri:
            raise ValueError("the downloaded binary hashes %s, GitLab's signed checksum "
                             "says %s" % (got, sri))
        text = rewrite_runner_pin(open(path).read(), want, sri)
    except Exception as e:  # noqa: BLE001 — hold, never cancel the press
        return hold("v%s: %s" % (want, e))
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)
    r.update(outcome="moved", to=want, hash=sri)
    write_state("2-resolve", "nixci: runner %s → %s (%s)" % (pin["version"], want, r["why"]))
    return [NIXCI_RUNNER_PIN["path"]]


def sibling_lane(repo: dict) -> str:
    """Pure (self-tested): which point-2 treatment a sibling gets. 'prebuilt' —
    ADR-0078, the Pi lane lands it after the merge; 'plain' — x86, Hydra-cached,
    nothing to check. (The 'probe' lane died with the last Pi cutover, 2026-08-22.)"""
    return "prebuilt" if repo.get("lane") == "prebuilt" else "plain"


def sibling_round(repo: dict) -> str:
    """Pure (self-tested): which ROUND merges a sibling ([[press-arch-round-split]]).
    The split key is ARCHITECTURE, stated per repo (`arch` in update-press.nix) —
    never the lane: buildpi is aarch64 on the on-box lane (the builder must not need
    the builder, ADR-0078 §5), so a lane-keyed split would leave it switching while
    round 1 certifies, silently. 'x86' — round 1, merged at 4-siblings; 'pi' —
    round 2, gated at 3 and merged only after 6-done."""
    return "pi" if repo.get("arch") == "aarch64" else "x86"


def gate_record(repo: dict, iid: int, head: str, title: str) -> dict:
    """Pure (self-tested): what round 2 needs to merge a gated MR after msa2's reboot
    — persisted in the state file at MR-open time, because the resume tail reads
    only that file. The token's PATH, never the token: hoststats relays this file to
    the hub."""
    return {"iid": iid, "head": head, "title": title, "api": repo["api"],
            "project": repo["project"], "token_file": repo["token_file"]}


def vendor_release_mismatch(lock: dict) -> str | None:
    """Pure (self-tested): the release-branch guard for a sibling that carries the
    vendor kernel input (`nixos-raspberrypi`; [[pi-vendor-input-on-press]] part 2,
    2026-08-28 — the cheapest form of [[pi-vendor-trust]]'s alignment hold). ADR-0074's
    rule: a vendor rev move is hash-identical only while the vendor's own nixpkgs and
    the estate's sit on the SAME release branch; at a release change (26.05 → 26.11)
    every vendor path rehashes and buildpi would build the Rust chain and the kernel
    itself — hours-class, and nothing would say why. Compares the two `original.ref`s
    in the sibling's (freshly updated) lock. None = safe to open the MR; else the reason
    to HOLD by name. A lock or ref the guard cannot read is a hold, never a pass (what a
    probe could not look at is not a state it learned)."""
    try:
        nodes = lock["nodes"]
        root = nodes[lock["root"]]["inputs"]
    except (KeyError, TypeError):
        return "flake.lock unreadable — held: not comparing is not knowing"
    vendor = root.get("nixos-raspberrypi")
    if not isinstance(vendor, str):
        return None  # no vendor input (watchpi, nixci): nothing to align
    estate = root.get("nixpkgs")
    v_np = (nodes.get(vendor) or {}).get("inputs", {}).get("nixpkgs")
    if not isinstance(v_np, str) or v_np == estate:
        return None  # the vendor's nixpkgs IS (or follows) the estate's: aligned by construction

    def ref(name):
        n = nodes.get(name) if isinstance(name, str) else None
        return ((n or {}).get("original") or {}).get("ref")
    e_ref, v_ref = ref(estate), ref(v_np)
    if not e_ref or not v_ref:
        return ("vendor/estate nixpkgs ref unreadable (vendor %r, estate %r) — held: "
                "not comparing is not knowing" % (v_ref, e_ref))
    if e_ref != v_ref:
        return ("release-branch mismatch: the vendor's nixpkgs is %s, the estate's %s — "
                "held (ADR-0074: every vendor path rehashes; buildpi would build the Rust "
                "chain and the kernel itself). Move the estate's release first, or wait "
                "for nvmd." % (v_ref, e_ref))
    return None


def vendor_drill_lock(drill: str, name: str, lock: dict) -> tuple:
    """Pure (self-tested): the sibling resolve's drill seam ([[press-vendor-hold-drill]]).

    Under `vendor-hold` it hands ONE named sibling's lock to `vendor_release_mismatch`
    with exactly one variable changed — the VENDOR's own nixpkgs `original.ref`, moved
    off the estate's release — so the REAL guard produces the hold and writes its own
    reason. Synthesizing a reason here would have been three lines shorter and would
    have proven nothing: a negative probe that removes the mechanism under test is not
    a probe of it. The drill changes the INPUT; the verdict stays the guard's.

    The doctored ref is the real one plus `-drill`, never a literal release. A literal
    would silently equal the estate's the day the estate moves to it, and the drill
    would come back green while claiming to hold; `-drill` can never collide, and it
    puts the word into the hold's own text, so the state file, the ntfy line and the
    receipt all say on their face that this hold was armed.

    Returns `(lock_to_judge, state)`, three verdicts because the third is the one that
    matters: `'off'` — no drill here, the lock untouched (also every OTHER sibling, and
    every other drill: a seam that leaked would turn a proof into an outage);
    `'applied'` — the doctored copy, the original left alone; `'unavailable'` — armed,
    but this lock does not carry the shape the seam needs (no vendor input, or a vendor
    that `follows` the estate's nixpkgs, which the guard answers before it ever compares
    refs). The caller REDS on that third one rather than run a drill that no-ops and
    reads as a pass — what a probe could not look at is not a state it learned."""
    if drill != "vendor-hold" or name != VENDOR_DRILL_SIBLING:
        return lock, "off"
    try:
        nodes = lock["nodes"]
        root = nodes[lock["root"]]["inputs"]
        v_np = nodes[root["nixos-raspberrypi"]]["inputs"]["nixpkgs"]
        ref = nodes[v_np]["original"]["ref"]
    except (KeyError, TypeError):
        return lock, "unavailable"
    # `v_np == root["nixpkgs"]` is the guard's own "aligned by construction" exit, taken
    # before any ref is read — doctoring the ref could not reach the comparison.
    if not isinstance(ref, str) or v_np == root.get("nixpkgs"):
        return lock, "unavailable"
    doctored = copy.deepcopy(lock)
    doctored["nodes"][v_np]["original"]["ref"] = ref + "-drill"
    return doctored, "applied"


def read_sibling_lock(workdir: str) -> dict:
    try:
        with open(os.path.join(workdir, "flake.lock")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


# --- estate-lib, one commit in every repo ([[press-runs-itself]] #35, ADR-0096) -------
# Every repo the press moves imports architecture/estate-lib, the code the repos share: the
# forge's repos from the forge, nixci and forgepi from its read-only copy on msa2's GitLab,
# which the forge's push mirror keeps current. A copy trails its source for the moments after
# a change lands there — longer while msa2's GitLab cannot take the push — and a press that read
# it in that window would land the boxes on two commits of the same code with every gate green.
# So each sibling's pin is held to manamesh's (which reads the forge) right after the sibling's
# own update, before its outcome is judged: a copy that trails is waited for, a bounded wait,
# and its input updated again. Then every lock is compared once more, and a press whose repos
# would still lock different commits refuses before anything merges.
ESTATE_LIB = "estate-lib"     # the input's name in every repo's flake.nix
ESTATE_LIB_WAIT_S = 600       # a push mirror lands in seconds; ten minutes is a broken one
ESTATE_LIB_POLL_S = 20


def estate_lib_pin(lock: dict) -> tuple:
    """Pure (self-tested): what a parsed flake.lock pins of estate-lib. ('unread', None) when
    the lock or the input's node cannot be read — not comparing is not knowing; ('absent',
    None) when the repo has no such input — not a repo that imports it; ('pinned', pin) with
    the pin's rev, narHash, url and ref otherwise."""
    try:
        nodes = lock["nodes"]
        root = nodes[lock["root"]]["inputs"]
    except (KeyError, TypeError):
        return "unread", None
    name = root.get(ESTATE_LIB)
    if name is None:
        return "absent", None
    node = nodes.get(name) if isinstance(name, str) else None
    locked = (node or {}).get("locked") or {}
    original = (node or {}).get("original") or {}
    pin = {"rev": locked.get("rev"), "narHash": locked.get("narHash"),
           "url": original.get("url") or locked.get("url"),
           "ref": original.get("ref") or locked.get("ref") or "main"}
    if not (pin["rev"] and pin["narHash"] and pin["url"]):
        return "unread", None
    return "pinned", pin


def estate_lib_step(pin: dict, ref: dict) -> str:
    """Pure (self-tested): what a sibling's estate-lib pin asks of the press, held to
    manamesh's (`ref`, read from the forge). 'same' — one commit, one content; 'trails' — another
    source (a copy) on another commit: wait for the copy, then update the input again; 'moved' —
    the same source on another commit: estate-lib moved during the press; 'differs' — one commit
    with other content: a copy that is not its source."""
    if pin["rev"] == ref["rev"]:
        return "same" if pin["narHash"] == ref["narHash"] else "differs"
    return "trails" if pin["url"] != ref["url"] else "moved"


def estate_lib_verdict(pins: dict) -> str | None:
    """Pure (self-tested): None when every repo that imports estate-lib locks one commit with
    one content hash; else the reason to refuse, each repo's pin named. `pins` maps a repo to
    what estate_lib_pin said of its lock; a lock that could not be read refuses, because a repo
    whose pin is unknown is not known to be in step."""
    unread = sorted(r for r, (st, _) in pins.items() if st == "unread")
    if unread:
        return ("estate-lib: the lock of %s could not be read — refusing before anything "
                "merges: not comparing is not knowing" % ", ".join(unread))
    pinned = {r: p for r, (st, p) in pins.items() if st == "pinned"}
    if len({(p["rev"], p["narHash"]) for p in pinned.values()}) <= 1:
        return None
    return ("estate-lib: the repos would lock different commits — %s — refusing before "
            "anything merges (a copy that trails its source, or a change that landed during "
            "the press; the next press takes it)"
            % "; ".join("%s %s (%s) from %s" % (r, p["rev"][:8], p["narHash"][7:19], p["url"])
                        for r, p in sorted(pinned.items())))


def remote_tip(url: str, ref: str) -> str:
    """The commit a public remote's branch points at, or "" when it could not be read."""
    try:
        p = subprocess.run(["git", "ls-remote", url, "refs/heads/" + ref],
                           capture_output=True, text=True, timeout=60,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return p.stdout.split()[0] if p.returncode == 0 and p.stdout.split() else ""


def note_estate_lib():
    """manamesh's pin, right after its own update: what every sibling's is held to."""
    st, pin = estate_lib_pin(read_sibling_lock(WORK_DIR))
    _state["estate_lib"] = {"manamesh": st, "pin": pin}


def align_estate_lib(repo: dict):
    """Point 2, per sibling, after its `nix flake update` and before its outcome is judged:
    its estate-lib held to manamesh's commit (the block comment above). Appends what an update
    of the input changed to the sibling's summary, which its MR body carries."""
    ref = (_state.get("estate_lib") or {}).get("pin")
    st, pin = estate_lib_pin(read_sibling_lock(repo["workdir"]))
    if not ref or st != "pinned":
        return  # manamesh pins none, or this lock is unread or imports none: estate_lib_agreement names it
    step = estate_lib_step(pin, ref)
    if step == "same":
        return
    if step == "moved":
        red("2-resolve", "%s: estate-lib moved during the press — %s locks %s, manamesh %s, "
            "both from %s — refusing before anything merges; the next press takes it"
            % (repo["name"], repo["name"], pin["rev"][:8], ref["rev"][:8], pin["url"]))
    if step == "differs":
        red("2-resolve", "%s: estate-lib %s from %s has other content than manamesh's from %s "
            "(%s against %s) — a copy that is not its source; refusing before anything merges"
            % (repo["name"], pin["rev"][:8], pin["url"], ref["url"], pin["narHash"],
               ref["narHash"]))
    write_state("2-resolve", "%s: estate-lib's copy %s is at %s, the forge at %s — waiting up "
                "to %d s for its push mirror" % (repo["name"], pin["url"], pin["rev"][:8],
                                                 ref["rev"][:8], ESTATE_LIB_WAIT_S))
    deadline = time.monotonic() + ESTATE_LIB_WAIT_S
    tip = remote_tip(pin["url"], pin["ref"])
    while tip != ref["rev"]:
        if time.monotonic() >= deadline:
            red("2-resolve", "%s: estate-lib's copy %s still reads %s after %d s, the forge %s — "
                "refusing before anything merges: the repos would lock different commits "
                "(the push mirror on the forge's architecture/estate-lib; msa2's "
                "gitlab-mirror-watch)" % (repo["name"], pin["url"], tip[:8] or "nothing",
                                          ESTATE_LIB_WAIT_S, ref["rev"][:8]))
        time.sleep(ESTATE_LIB_POLL_S)
        tip = remote_tip(pin["url"], pin["ref"])
    p = subprocess.run(["nix", "flake", "update", ESTATE_LIB], capture_output=True,
                       text=True, cwd=repo["workdir"])
    if p.returncode != 0:
        red("2-resolve", "%s: `nix flake update %s` failed (rc=%d): %s"
            % (repo["name"], ESTATE_LIB, p.returncode, (p.stderr or p.stdout)[-400:]))
    repo["summary"] = "\n".join(s for s in (repo.get("summary"),
                                            p.stderr.strip() or p.stdout.strip()) if s)
    write_state("2-resolve", "%s: estate-lib's copy reached %s — the input updated again"
                % (repo["name"], ref["rev"][:8]))


def estate_lib_agreement(siblings: list):
    """Point 2's last word on estate-lib, before any MR opens: every lock compared once more,
    manamesh's and each sibling workspace's — a held sibling's too."""
    pins = {"manamesh": estate_lib_pin(read_sibling_lock(WORK_DIR))}
    for repo in siblings:
        pins[repo["name"]] = estate_lib_pin(read_sibling_lock(repo["workdir"]))
    reason = estate_lib_verdict(pins)
    if reason:
        red("2-resolve", reason)
    importers = sorted(r for r, (st, _) in pins.items() if st == "pinned")
    absent = sorted(r for r, (st, _) in pins.items() if st == "absent")
    rev = next((p["rev"] for st, p in pins.values() if st == "pinned"), None)
    _state["estate_lib"] = dict(_state.get("estate_lib") or {}, rev=rev,
                                importers=importers, absent=absent)
    write_state("2-resolve", "estate-lib: %s lock %s%s"
                % (", ".join(importers) or "no repo", (rev or "nothing")[:8],
                   "; no input in %s" % ", ".join(absent) if absent else ""))


def resolve_siblings() -> list:
    """Point 2 for the standalone boxes: update each sibling's lock in its own
    workspace and record one outcome per repo — every exit named (the which-exit
    rule): 'ready' | 'noop' | 'held'. ('held' died with the alignment probe on
    2026-08-22 and came back 2026-08-28 as the release-branch guard: a sibling whose
    vendor kernel input sits on another NixOS release than the estate's nixpkgs opens
    no MR — `vendor_release_mismatch`.)"""
    for repo in SIBLINGS:
        name = repo["name"]
        write_state("2-resolve", "%s: nix flake update %s"
                    % (name, " ".join(repo["update_inputs"]) or "(all inputs)"))
        ensure_sibling_workspace(repo)
        p = subprocess.run(["nix", "flake", "update"] + repo["update_inputs"],
                           capture_output=True, text=True, cwd=repo["workdir"])
        if p.returncode != 0:
            red("2-resolve", "%s: `nix flake update` failed (rc=%d): %s"
                % (name, p.returncode, (p.stderr or p.stdout)[-400:]))
        repo["summary"] = (p.stderr.strip() or p.stdout.strip())
        align_estate_lib(repo)  # before the outcome: an input updated again moves the lock
        repo["extra_paths"] = sibling_recipe_writes(repo)
        judged, drill = vendor_drill_lock(PRESS_DRILL, name,
                                          read_sibling_lock(repo["workdir"]))
        if drill == "unavailable":
            red("2-resolve", "drill vendor-hold: %s's lock does not carry the shape the "
                "seam needs (a vendor input with its own nixpkgs node) — refusing, "
                "because a drill that silently no-ops reads as a pass and would retire "
                "the very proof it was armed for" % name)
        hold = vendor_release_mismatch(judged)
        if hold and drill == "applied":
            hold = "DRILL (PRESS_DRILL=vendor-hold) — " + hold
        if hold:
            repo["outcome"], repo["detail"] = "held", hold
        elif not lock_moved(repo["workdir"]) and not repo["extra_paths"]:
            repo["outcome"], repo["detail"] = "noop", "lock already current"
        elif sibling_lane(repo) == "prebuilt":
            repo["outcome"], repo["detail"] = "ready", (
                "prebuilt lane (ADR-0078): buildpi builds this rev, the box "
                "downloads when harmonia serves it — no probe, no hold")
        else:
            # Generic on purpose: plain siblings differ (nixci x86/Hydra, buildpi
            # aarch64/on-box) — the per-repo truth lives in mr_note (the MR body);
            # a hardcoded arch claim here was measured wrong on buildpi's first
            # press (2026-08-22 receipt).
            repo["outcome"], repo["detail"] = "ready", (
                "plain lane — this repo's own gate and self-update land it")
        _state["siblings"][name] = {"outcome": repo["outcome"],
                                    "detail": repo["detail"],
                                    "round": sibling_round(repo)}
        write_state("2-resolve", "%s: %s — %s" % (name, repo["outcome"], repo["detail"]))
    return SIBLINGS


def sibling_title_suffix(name: str) -> str:
    """Pure over the state: a sibling MR title's suffix for what the picker wrote in it —
    forgepi's GitLab hop, or nixci's runner move."""
    if name == NIXCI_RUNNER_PIN["repo"]:
        r = _state.get("nixci_runner") or {}
        return ("; gitlab-runner %s → %s" % (r.get("from"), r.get("to"))
                if r.get("outcome") == "moved" else "")
    return gitlab_title_suffix()


def sibling_extra_note(name: str, extra: list) -> str:
    """Pure over the state: a sibling MR body's line for the picker's write in it."""
    if name == NIXCI_RUNNER_PIN["repo"]:
        return ("%s — this repo's half of the pair: %s ([[gitlab-runner-floor]]). GitLab's "
                "release binary: its release.sha256 signed by GitLab's release key, the "
                "downloaded bytes equal to it; this repo's gate builds the pin and runs it."
                % (runner_clause(), ", ".join(extra)))
    return ("%s — this repo's half: %s ([[gitlab-update-path]]; the ticket and the "
            "self-update door gate it as any hand bump)." % (gitlab_summary(), ", ".join(extra)))


def open_sibling_mrs(ready: list) -> list:
    """Push each ready sibling's branch and open/refresh its MR. Returns gate
    entries for watch_gates."""
    gates = []
    for repo in ready:
        token = read_token(repo["token_file"], repo["name"])
        extra = repo.get("extra_paths") or []
        # press_title, as manamesh's own MR: a runner move with no lock move is not a
        # "flake.lock — refresh".
        title = (press_title(lock_moved(repo["workdir"]), repo["summary"])
                 + (sibling_title_suffix(repo["name"]) if extra else ""))
        body = "\n".join([
            "One-press update — the sibling resolve ([[update-one-press]] MR 4, "
            "point 2; six repos since [[press-six-repo-resolve]]). Opened by "
            "`manamesh-update.service` on msa2.",
            "", "```", repo["summary"], "```", "",
            ("Prebuilt lane (ADR-0078): buildpi evals + builds this rev's complete "
             "system natively; harmonia serves it msa2-signed; the box's self-update "
             "downloads and switches when it is served — no on-box eval or build. "
             "The vendor kernel input (`nixos-raspberrypi`, the vendor's `main`) moves "
             "by press since 2026-08-28, release-guarded ([[pi-vendor-input-on-press]]); "
             "sops-nix moves stay deliberate manual MRs.")
            if sibling_lane(repo) == "prebuilt" else
            (repo.get("mr_note")
             or "Lock refresh; this repo's own gate and self-update lane land it."),
        ] + (["", sibling_extra_note(repo["name"], extra)] if extra else []))
        _sib_git(repo, "config", "user.name", "manamesh update-press")
        _sib_git(repo, "config", "user.email", "update-press@manamesh.org")
        _sib_git(repo, "commit", "-m", title, "--", "flake.lock", *extra)
        _sib_git(repo, "push", "-f", "origin", BRANCH, cred=True)
        head = subprocess.run(["git", "rev-parse", BRANCH], capture_output=True,
                              text=True, cwd=repo["workdir"]).stdout.strip()
        iid, url, verb = open_or_refresh_mr(token, title, body,
                                            base=repo["api"], project=repo["project"])
        _state["siblings"][repo["name"]]["mr"] = url
        # Round 2 rebuilds its merge from this record after msa2's reboot.
        _state["siblings"][repo["name"]]["gate"] = gate_record(repo, iid, head, title)
        write_state("2-resolve", "%s: %s %s" % (repo["name"], verb, url))
        gates.append({"name": repo["name"], "token": token, "iid": iid, "head": head,
                      "base": repo["api"], "project": repo["project"],
                      "title": title, "repo": repo})
    return gates


def merge_siblings(gates: list, shas: dict):
    """Point 4's sibling half, ROUND 1 ONLY — the x86 siblings (nixci) merge here,
    after the wave hosts hold the manamesh landing. The aarch64 siblings are
    recorded `gated` and left open for round 2 ([[press-arch-round-split]]): nothing
    aarch64 is in flight while 6-gatus certifies, and the forge stays up through the
    ladder (its restart used to ride forgepi's mid-ladder switch). A box in the press's
    one order after msa2 (`stage`, ADR-0101) merges with the stage marker: its box stages
    and waits, point 4 reads that it did (stage_siblings) and 6-boxes reboots it. The
    others merge without it and converge through their own lanes; the merge itself
    fires that repo's webhooks (poke + builder summon) — nothing to start."""
    staging = {r["name"] for r in staged_siblings()}
    for g in gates:
        if g["name"] == "manamesh":
            continue
        sib = _state["siblings"][g["name"]]
        if sib.get("round") == "pi":
            sib["outcome"] = "gated"
            sib["detail"] = ("gate green at %s — merges in the Pi round, after 6-done"
                             % shas[g["name"]][:8])
            write_state("4-siblings", "%s gated %s — held for the Pi round (round 2, "
                        "after 6-done)" % (g["name"], shas[g["name"]][:8]))
            continue
        try:
            landed = merge(g["token"], g["iid"], shas[g["name"]], g["title"],
                           base=g["base"], project=g["project"],
                           marker=g["name"] in staging,
                           regate=lambda nh, g=g: regate_one(g, nh, "4-siblings"),
                           point="4-siblings", name=g["name"])
        except MergeRefused as e:
            # Same stop as before (an unhandled 405 ended the run here too), now by name.
            red("4-siblings", str(e))
        sib["landed"] = landed
        sib["outcome"] = "merged"
        write_state("4-siblings", "%s merged %s — %s" % (
            g["name"], landed[:8],
            "it stages, and the press reboots it after msa2 (6-boxes)"
            if g["name"] in staging else "converging via its own lane"))


def staged_siblings() -> list:
    """The boxes in the press's one order after msa2 (ADR-0101), in the order the press reboots
    them: update-press.nix marks each `stage` and gives its reboot lane's `addr`."""
    return [r for r in SIBLINGS if r.get("stage")]


def stage_siblings():
    """Point 4, once the siblings merged and the note was out: each box in the order after msa2
    that merged this run holds its landing STAGED — or a no-op — and nothing live, read through
    its reboot lane as the wave hosts are at 4-staged. Its reboot target is captured here, before
    any reboot, and rides the run's state into the resume tail, whose 6-boxes reboots it. A box
    that does not stage stops the press before any pod stops (ADR-0101 decision 1)."""
    for r in staged_siblings():
        name = r["name"]
        sib = _state["siblings"].get(name) or {}
        landed = sib.get("landed")
        if sib.get("outcome") != "merged" or not landed:
            continue  # nothing new on that box this run: 6-boxes reads what it holds then
        seen: dict = {}
        unread: dict = {}
        deadline = time.monotonic() + STAGE_MAX_S
        while True:
            st, why = host_read(r["addr"])
            if st is None:
                unread.setdefault(name, {"since": time.monotonic()})["why"] = why
            else:
                unread.pop(name, None)
                seen[name] = st
                mode, top = staged_verdict(st, landed)
                if mode == "live-switched":
                    red("4-siblings", "%s LIVE-SWITCHED %s — the stage marker did not hold; "
                        "stopping before any pod stop or reboot" % (name, landed[:8]))
                if mode == "quarantined":
                    red("4-siblings", "%s QUARANTINED %s — its landing was rolled back"
                        % (name, landed[:8]))
                if mode in ("staged", "noop") and top:
                    sib["staged_top"] = top
                    write_state("4-siblings", "%s %s %s — the press reboots it after msa2 "
                                "(6-boxes)" % (name, mode, landed[:8]))
                    break
            line = stage_wait_line({name: r["addr"]}, seen, unread, time.monotonic())
            if time.monotonic() >= deadline:
                red("4-siblings", "%s did not stage %s within %d min — %s"
                    % (name, landed[:8], STAGE_MAX_S // 60, line))
            write_state("4-siblings", "waiting on %s to stage %s: %s" % (name, landed[:8], line))
            time.sleep(STAGE_POLL_S)


def box_target(st: dict) -> tuple:
    """Pure (self-tested): what a box in the order after msa2 reboots into when this run
    captured no stage for it — ('stage', top) for a stage an earlier run left and nobody
    booted, ('current', profile) when nothing is staged (every press reboots every box,
    ADR-0078's amendment), or ('unread', why) when its lane could not say."""
    staged, top = st.get("staged", ""), st.get("staged_top", "")
    if "unread" in (staged, top):
        return ("unread", "its stage's files could not be read (staged=%s, staged_top=%s)"
                % (staged or "none", top or "none"))
    if staged and top and st.get("booted") != top:
        return ("stage", top)
    if not st.get("profile"):
        return ("unread", "its lane names no system profile")
    return ("current", st["profile"])


def boxes_after_msa2():
    """6-boxes: the boxes in the press's one order after msa2 (ADR-0101), one at a time, each
    checked before the next — rebooted through its lane and watched back into the system it
    staged (wave(), with no pool to ask after). The target is the one point 4 captured, or, for a
    box that staged nothing this run, what box_target reads it holding now."""
    boxes = staged_siblings()
    if not boxes:
        write_state("6-boxes", "no box after msa2 in the press's order", skip=True)
        return
    for r in boxes:
        name = r["name"]
        sib = _state["siblings"].setdefault(name, {})
        top = sib.get("staged_top")
        if not top:
            st, why = host_read(r["addr"])
            if st is None:
                red("6-boxes", "%s could not be read before its reboot: %s" % (name, why))
            kind, top = box_target(st)
            if kind == "unread":
                red("6-boxes", "%s: %s — not rebooting it blind" % (name, top))
            write_state("6-boxes", "%s staged nothing this run — rebooting it into %s"
                        % (name, "the stage an earlier run left" if kind == "stage"
                           else "the system it runs"))
        wave("6-boxes", name, r["addr"], top, pool=False)
        sib["rebooted"] = top
    write_state("6-boxes", "back, each on what it staged: %s" % ", ".join(r["name"] for r in boxes))


def boxes_note() -> str:
    """The boxes 6-boxes rebooted, for the receipt and the pager."""
    done = [n for n, s in sorted((_state.get("siblings") or {}).items()) if s.get("rebooted")]
    return " %s rebooted after msa2." % ", ".join(done) if done else ""


def sib_note(name: str) -> str:
    s = (_state.get("siblings") or {}).get(name) or {}
    if s.get("outcome") == "gated":
        return ("its MR is gated green and waits for the Pi round (round 2, after "
                "6-done); nothing aarch64 moves during the ladder")
    if s.get("outcome") == "merged":
        return ("its MR is merged + webhook-poked; it converges through its own "
                "substitute-only gate")
    return "no %s landing this run (%s)" % (name, s.get("outcome", "none"))


def sibling_summary() -> str:
    sib = _state.get("siblings") or {}
    if not sib:
        return "siblings: none configured"
    return "siblings: " + "; ".join(
        "%s %s%s" % (n, s.get("outcome", "?"),
                     " (%s)" % s["detail"] if s.get("outcome") in ("held", "noop")
                     and s.get("detail") else
                     " %s" % s["landed"][:8] if s.get("landed") else "")
        for n, s in sorted(sib.items()))


def read_token(path: str, name: str) -> str:
    try:
        return open(path).read().strip()
    except OSError:
        red("0-preflight", "%s token file %s unreadable — mint it first (see "
            "hosts/msa2/update-press.nix)" % (name, path), cancelled=True)


# --- points 3 + 4 ----------------------------------------------------------------

def gate_verdict(mr: dict, expected: str) -> tuple:
    """Pure: one MR poll → ('green', sha) | ('red', status) | ('wait', why).
    Verdicts count ONLY for the sha this run pushed: right after a force-push +
    refresh, GitLab's head_pipeline can still be the OLD head's — a stale FAILED
    there red an entire run off the PREVIOUS press's pipeline (measured 2026-08-21,
    second press). A fresh-branch MR never hit this (no old pipeline to be stale)."""
    pipe = mr.get("head_pipeline") or {}
    if expected and (mr.get("sha") != expected or pipe.get("sha") != expected):
        return ("wait", "pipeline-pending (head/pipeline not at the pushed sha yet)")
    status = pipe.get("status", "created")
    if status == "success":
        return ("green", mr["sha"])
    if status in ("failed", "canceled", "skipped"):
        return ("red", status)
    return ("wait", status)


def failed_jobs(jobs) -> list:
    """Pure (self-tested): the jobs whose failure is already the gate's verdict — failed,
    not `allow_failure`, and not `runner_system_failure`, the one class a gate retries
    (ci/forge-gate.yml's `retry: when`): its retry replaces it in the job list, and a retry
    that fails again still ends the pipeline `failed`, which reds by the status."""
    return [j for j in (jobs if isinstance(jobs, list) else [])
            if isinstance(j, dict) and j.get("status") == "failed"
            and not j.get("allow_failure")
            and j.get("failure_reason") != "runner_system_failure"]


def jobs_line(jobs, now_s: float) -> str:
    """Pure (self-tested): what a pipeline is doing, short — running jobs with their minutes,
    then the count of pending ones and of finished ones."""
    js = [j for j in jobs if isinstance(j, dict)]
    running = ["%s running %d min" % (j.get("name"), max(0, now_s - (_parse_ts(
        j.get("started_at")) or now_s)) // 60) for j in js if j.get("status") == "running"]
    pending = sum(1 for j in js if j.get("status") in (
        "created", "pending", "waiting_for_resource", "preparing", "scheduled"))
    done = sum(1 for j in js if j.get("status") in ("success", "failed", "skipped",
                                                       "canceled", "manual"))
    return " · ".join(running + (["%d pending" % pending] if pending else [])
                      + (["%d finished" % done] if done else [])) or "no jobs yet"


def gate_step(track: dict, mr: dict, jobs, expected: str, now_s: float) -> tuple:
    """Pure (self-tested): one poll of one gate -> ('green', sha) | ('red', why) |
    ('wait', what it is doing) | ('quiet', what it is doing — and nothing has run or
    changed for GATE_STALL_S). `jobs` is the head pipeline's job list, or None when it was
    not read; jobs count only for the pipeline at the pushed sha (gate_verdict's staleness
    rule — an old head's failed jobs are never this run's verdict). `track` is the gate's
    memory between polls. A job list that could not be read is never a stall: the gate
    that cannot be seen waits for the ceiling, and says so."""
    verdict, info = gate_verdict(mr, expected)
    if verdict == "green":
        return verdict, info
    pipe = mr.get("head_pipeline") or {}
    fresh = not expected or (mr.get("sha") == expected and pipe.get("sha") == expected)
    seen = jobs if fresh and isinstance(jobs, list) else None
    bad = failed_jobs(seen)
    named = ", ".join("%s (%s) %s" % (j.get("name"), j.get("failure_reason") or "failed",
                                      j.get("web_url") or "") for j in bad)
    if verdict == "red":
        return ("red", info + (" — " + named if named else ""))
    if bad:
        return ("red", "failed at job %s — the pipeline is still running its other jobs"
                % named)
    if fresh and seen is None:
        track["moved"] = now_s   # cannot see the jobs: no stall judgment, the ceiling only
        return ("wait", "%s (jobs unread)" % info)
    doing = jobs_line(seen, now_s) if seen is not None else info
    sig = (pipe.get("id"), pipe.get("sha"), pipe.get("status"),
           tuple(sorted((j.get("id"), j.get("status")) for j in seen or [])))
    if sig != track.get("sig") or any(j.get("status") == "running" for j in seen or []):
        track["sig"], track["moved"] = sig, now_s
    if now_s - track.setdefault("moved", now_s) >= GATE_STALL_S:
        return ("quiet", doing)
    return ("wait", doing)


def gate_read(g: dict, expected: str) -> tuple:
    """One gate's poll: (its MR, that pipeline's jobs, why the MR is unread). The jobs are
    read once the MR's head pipeline is the pushed sha's (None when unread: a failed read is
    never a verdict). A GitLab that is not answering leaves the MR unread — (None, None,
    why) — where it used to crash the run; any real answer still raises
    ([[press-merge-forge-restarting]])."""
    kw = {"base": g.get("base"), "project": g.get("project")}
    try:
        mr = _api("/merge_requests/%d" % g["iid"], g["token"], **kw)
    except Exception as e:  # noqa: BLE001 — forge_away sorts silence from an answer
        why = forge_away(e)
        if why is None:
            raise
        return None, None, why
    pipe = mr.get("head_pipeline") or {}
    jobs = None
    if pipe.get("id") and (not expected or pipe.get("sha") == expected):
        try:
            got = _api("/pipelines/%d/jobs?per_page=100" % pipe["id"], g["token"], **kw)
            jobs = got if isinstance(got, list) else None
        except Exception:  # noqa: BLE001 — unread, never a verdict
            jobs = None
    return mr, jobs, None


def running_elsewhere(gates: list) -> tuple:
    """(what runs, unread): a job running anywhere in the watched projects — a runner busy
    with another pipeline is progress the press is queued behind, not a stall. `unread`
    names a project that could not be read; nothing found AND something unread is said as
    such by the caller, never as a clean 'nothing runs'."""
    unread = []
    seen = set()
    for g in gates:
        key = (g.get("base"), g.get("project"))
        if key in seen:
            continue
        seen.add(key)
        try:
            got = _api("/jobs?scope%5B%5D=running&per_page=5", g["token"],
                       base=g.get("base"), project=g.get("project"))
        except Exception as e:  # noqa: BLE001 — named below
            unread.append("%s: %s" % (g["name"], e))
            continue
        for j in got if isinstance(got, list) else []:
            if isinstance(j, dict):
                return ("%s in %s" % (j.get("name"), g["name"]), None)
        if not isinstance(got, list):
            unread.append("%s: not a job list" % g["name"])
    return (None, "; ".join(unread) or None)


def watch_gates(gates: list) -> dict:
    """Follow every open MR's gate to a verdict in ONE loop (pipelines run concurrently on
    the runners — serial watching would stack their runtimes). Returns {name: head_sha}
    once ALL are green. A red pipeline or a failed job cancels the run with the repo and
    the job named, every MR left open for inspection; a gate that has STALLED — nothing ran
    or changed for GATE_STALL_S across every open gate and the watched projects — reds by
    name; GATE_MAX_S is the hang backstop."""
    t0 = time.monotonic()
    shas: dict = {}
    tracks: dict = {g["name"]: {} for g in gates}
    while True:
        waiting, quiet = [], []
        now_s = time.time()
        for g in gates:
            if g["name"] in shas:
                continue
            mr, jobs, silent = gate_read(g, g.get("head", ""))
            if silent:
                # Cannot see it: no stall judgment, the ceiling only — the `jobs unread` rule.
                tracks[g["name"]]["moved"] = now_s
                waiting.append("%s: MR unread — its GitLab is not answering (%s)"
                               % (g["name"], silent))
                continue
            verdict, info = gate_step(tracks[g["name"]], mr, jobs, g.get("head", ""), now_s)
            if verdict == "green":
                shas[g["name"]] = info
            elif verdict == "red":
                red("3-gate", "%s gate %s — every MR left open for inspection: %s"
                    % (g["name"], info, mr["web_url"]))
            else:
                waiting.append("%s: %s" % (g["name"], info))
                if verdict == "quiet":
                    quiet.append(g)
        if not waiting:
            return shas
        if quiet and len(quiet) == len(waiting):
            busy, unread = running_elsewhere(gates)
            if not busy:
                red("3-gate", "gate(s) STALLED — nothing ran or changed for %d min: %s%s"
                    % (GATE_STALL_S // 60, "; ".join(waiting),
                       " (running jobs unread: %s)" % unread if unread else ""))
            for g in quiet:
                tracks[g["name"]]["moved"] = now_s
            waiting.append("the runner is busy with %s" % busy)
        if time.monotonic() - t0 >= GATE_MAX_S:
            red("3-gate", "gate(s) did not conclude within the %d-min ceiling: %s"
                % (GATE_MAX_S // 60, "; ".join(waiting)))
        write_state("3-gate", "; ".join(waiting))
        time.sleep(GATE_POLL_S)


class MergeRefused(Exception):
    """A merge GitLab will not perform, with the reason already in the message and the MR
    left open. RAISED, never `red()`ed, so each call site keeps the shape it had: point 4
    and 4-siblings turn it into a named red (before [[press-merge-rebase]] a refusal was an
    unhandled 405 and the state file said only `CRASH`), while round 2 catches it per box
    and goes on to the next Pi."""


def merge_block(mr: dict) -> str:
    """Pure (self-tested): why a merge was refused -> 'transient' | 'rebase' | GitLab's own
    word for it. The merge API answers 405 for every not-mergeable-right-now, so the code
    says nothing; `detailed_merge_status` is the only field that distinguishes a mergeability
    re-check still running from a branch that fell behind main from a real blocker. An
    unknown status is returned VERBATIM — the red then carries GitLab's word rather than our
    guess at it."""
    st = mr.get("detailed_merge_status") or mr.get("merge_status") or "unknown"
    if st in MERGE_TRANSIENT:
        return "transient"
    if st == "need_rebase":
        return "rebase"
    return st


def rebase(token: str, iid: int, was: str, base: str | None = None,
           project: str | None = None, name: str = "manamesh") -> str:
    """Rebase the MR's source branch onto its target, SERVER-SIDE, and return the new head.

    The verb exists because nothing else does the job on an ff project: auto-merge cannot
    even be armed while `need_rebase` (measured 2026-08-12, probe !129), and merge trains
    are Premium — the forge is EE with no licence. A local rebase + force-push would do the
    same work, but this way the whole path is `_api` calls, which is what lets every branch
    of it be proven in `_self_test` at build time.

    `was` is the head we tried to merge: the answer is not "the rebase finished" but "the
    head MOVED", because a poll landing before GitLab starts the job would otherwise read
    `rebase_in_progress: false` beside the OLD sha and call that success (the estate's
    "a unit is active is not the work is happening" shape, one API up). A conflict is a
    refusal, not a retry: the press does not resolve someone else's edit to the files it
    just wrote — its MR stays open and the next run re-resolves against the new main."""
    _api("/merge_requests/%d/rebase" % iid, token, data={}, method="PUT",
         base=base, project=project)
    deadline = time.monotonic() + REBASE_WAIT_MAX_S
    while time.monotonic() < deadline:
        mr = _api("/merge_requests/%d?include_rebase_in_progress=true" % iid, token,
                  base=base, project=project)
        if mr.get("rebase_in_progress"):
            time.sleep(REBASE_POLL_S)
            continue
        if mr.get("merge_error"):
            raise MergeRefused("%s: rebase onto the target FAILED — %s (MR left open: %s)"
                               % (name, mr["merge_error"], mr.get("web_url") or "?"))
        if (mr.get("sha") or "") == was:
            time.sleep(REBASE_POLL_S)
            continue
        return mr["sha"]
    raise MergeRefused("%s: the rebase did not move %s within %d min"
                       % (name, was[:8], REBASE_WAIT_MAX_S // 60))


def regate_one(g: dict, head: str, point: str) -> str:
    """Follow ONE rebased MR's new head to a gate verdict, and return the sha it went green
    on. Its own loop rather than `watch_gates`: this one raises instead of redding, so the
    caller decides (point 4 reds the run, round 2 fails one box). The rules are watch_gates'
    — `gate_step` — verbatim, staleness included: a verdict counts only for the sha we are
    waiting on, which is what makes the auto-cancelled pre-rebase pipeline a `wait` here
    and never a red (GitLab spells an auto-cancelled rebase pipeline `failed`;
    ci_stats.py:301 met the same thing from the other side)."""
    t0 = time.monotonic()
    track: dict = {}
    while True:
        mr, jobs, silent = gate_read(g, head)
        now_s = time.time()
        if silent:
            track["moved"] = now_s   # cannot see it: the ceiling only
            mr = {}
            verdict, info = "wait", "MR unread — its GitLab is not answering (%s)" % silent
        else:
            verdict, info = gate_step(track, mr, jobs, head, now_s)
        if verdict == "green":
            return info
        if verdict == "red":
            raise MergeRefused("%s: the rebased head %s gated %s — MR left open: %s"
                               % (g["name"], head[:8], info, mr.get("web_url") or "?"))
        if verdict == "quiet":
            busy, unread = running_elsewhere([g])
            if not busy:
                raise MergeRefused(
                    "%s: the rebased head %s STALLED at the gate — nothing ran or changed "
                    "for %d min: %s%s — MR left open: %s"
                    % (g["name"], head[:8], GATE_STALL_S // 60, info,
                       " (running jobs unread: %s)" % unread if unread else "",
                       mr.get("web_url") or "?"))
            track["moved"] = now_s
            info += " — the runner is busy with %s" % busy
        if time.monotonic() - t0 >= GATE_MAX_S:
            raise MergeRefused("%s: the rebased head %s did not gate within the %d-min "
                               "ceiling: %s" % (g["name"], head[:8], GATE_MAX_S // 60, info))
        write_state(point, "%s re-gating %s: %s" % (g["name"], head[:8], info))
        time.sleep(GATE_POLL_S)


def rebase_note(st: dict) -> str:
    """Pure (self-tested): the receipt's rebase clause — EMPTY when nothing was rebased, so
    an ordinary press's receipt reads exactly as it did. The resume tail composes the
    receipt in a different process after msa2's reboot, so the fact has to survive in the
    state file; it does, under `rebases`."""
    rs = (st or {}).get("rebases") or []
    if not rs:
        return ""
    return (" Rebased under the gate: %s."
            % "; ".join("%s %s→%s (main moved)" % (r.get("repo", "?"), r.get("from", "?"),
                                                   r.get("to", "?")) for r in rs))


def squash_message(title: str) -> str:
    """The squash commit's message carries the stage-only marker as its own line —
    modules/deploy-pull.nix greps for it (grep -qFx) and stages the landing via
    `boot` on every host, so nothing activates before the run's backups."""
    return "%s\n\n%s\n" % (title, PRESS_MARKER)


def forge_away(e) -> str | None:
    """Pure (self-tested): why this exception means the GitLab did not answer — or None when
    it answered, and the answer is the caller's to read. An HTTPError is an answer unless its
    code is one a GitLab's front gives while the app boots (FORGE_AWAY_CODES)."""
    if isinstance(e, urllib.error.HTTPError):
        return "HTTP %d" % e.code if e.code in FORGE_AWAY_CODES else None
    if isinstance(e, urllib.error.URLError):
        return str(e.reason)
    if isinstance(e, (OSError, http.client.HTTPException)):
        return "%s: %s" % (type(e).__name__, e)   # a timeout, or a reply cut off mid-way
    return None


def await_forge(read, why: str, since: float, point: str, who: str) -> dict:
    """Wait for a GitLab that did not answer: `read()` — a GET, safe to repeat — every
    FORGE_BACK_POLL_S until it returns, and return what it read. `since` (monotonic) is when
    this merge first met the silence, so every wait inside one merge shares one bound; past
    it the merge refuses by name. A reply that is an answer re-raises at once."""
    while True:
        waited = time.monotonic() - since
        if waited >= FORGE_BACK_MAX_S:
            raise MergeRefused("%s did not answer for %d min (last: %s) — the merge is "
                               "unconfirmed and the MR left open"
                               % (who, FORGE_BACK_MAX_S // 60, why))
        write_state(point, "%s is not answering (%s) — waiting for it: %d s so far, bound "
                    "%d min" % (who, why, waited, FORGE_BACK_MAX_S // 60))
        time.sleep(FORGE_BACK_POLL_S)
        try:
            return read()
        except Exception as e:  # noqa: BLE001 — an answer re-raises
            why = forge_away(e)
            if why is None:
                raise


def forge_wait_note(st: dict, prefix: str) -> str:
    """Pure (self-tested): the receipt's clause for merges that waited out a GitLab that was
    not answering — EMPTY when none did, so an ordinary receipt reads as it did. `prefix`
    picks the round by point: '4' for round 1's merges, '7' for the Pi round's."""
    ws = [w for w in (st or {}).get("forge_waits") or []
          if isinstance(w, dict) and str(w.get("point", "")).startswith(prefix)]
    if not ws:
        return ""
    return (" Waited for a GitLab to answer: %s."
            % "; ".join("%s %d s for %s (%s)" % (w.get("repo", "?"), w.get("waited_s") or 0,
                                                w.get("gitlab", "?"), w.get("why", "?"))
                        for w in ws))


def merge(token: str, iid: int, head_sha: str, title: str,
          base: str | None = None, project: str | None = None,
          marker: bool = True, regate=None, point: str = "4-merge",
          name: str = "manamesh") -> str:
    """sha-pinned squash merge (race-safe against a moved branch — the CLAUDE.md lesson),
    which SURVIVES A FOREIGN LANDING ([[press-merge-rebase]]).

    GitLab refuses with 405/406 both while it re-checks mergeability and when the branch
    has fallen behind an ff-only main, so the code alone cannot tell a wait from a wall:
    `merge_block` reads the reason off the MR. A transient re-check is retried as before; a
    branch behind main is REBASED server-side, re-gated through `regate` and merged on the
    NEW head, at most REBASE_MAX times; every other reason raises `MergeRefused` naming
    GitLab's own status, with the MR left open.

    `regate(new_head) -> sha` is the caller's own gate wait — merge() never assumes how a
    repo is gated, and a call site that passes none simply refuses a behind-main merge by
    name. marker=False for sibling repos: their landings live-switch through their own
    lanes, so a stage-only marker there would be a lie nothing reads. Note the six repos do
    not share a merge method — the three ff ones tip main with the squash commit itself,
    while manamesh/forgepi and architecture/{watchpi,buildpi} wrap it in a merge commit —
    so the returned sha is squash-first, and nothing downstream keys a sibling tip on it.

    A GitLab that does not answer — msa2's own staging restarts msa2's GitLab when an update
    moves it ([[press-merge-forge-restarting]]) — is WAITED for, up to FORGE_BACK_MAX_S for
    the whole merge, and then read before anything is sent again: a merge whose reply was
    lost may have landed, and it counts only at the head this merge pinned."""
    rebases = 0
    who = "%s's GitLab (%s, MR !%d)" % (name, base or FORGE_URL, iid)
    away: dict = {}   # the first silence this merge met: since (monotonic), at, why

    def mr_get() -> dict:
        return _api("/merge_requests/%d" % iid, token, base=base, project=project)

    def answered(e) -> dict:
        """The MR once its GitLab answers again — or `e` re-raised when it DID answer."""
        why = forge_away(e)
        if why is None:
            raise e
        if not away:
            away.update(since=time.monotonic(), at=_now(), why=why)
        mr = await_forge(mr_get, why, away["since"], point, who)
        if not away.get("recorded"):
            # Recorded when it happens, like a rebase: the receipt is written by another
            # process, and a red after this point must still show the wait took place.
            away["recorded"] = True
            _state.setdefault("forge_waits", []).append(
                {"repo": name, "point": point, "gitlab": base or FORGE_URL, "at": away["at"],
                 "waited_s": int(time.monotonic() - away["since"]), "why": away["why"]})
            _flush()
            write_state(point, "%s answered again after %d s — reading the MR before "
                        "merging" % (who, time.monotonic() - away["since"]))
        return mr

    def read() -> dict:
        try:
            return mr_get()
        except Exception as e:  # noqa: BLE001 — answered() re-raises an answer
            return answered(e)

    def attempt(sha: str):
        """One sha-pinned merge through GitLab's transient window and through its silence
        -> (landed, None) | (None, why)."""
        payload = {"sha": sha, "squash": True, "should_remove_source_branch": True,
                   "squash_commit_message": squash_message(title) if marker
                   else title + "\n"}
        tries = 0
        while True:
            try:
                _api("/merge_requests/%d/merge" % iid, token, data=payload, method="PUT",
                     base=base, project=project)
            except Exception as e:  # noqa: BLE001 — sorted here; the rest re-raises
                if isinstance(e, urllib.error.HTTPError) and e.code in (405, 406):
                    why = merge_block(read())
                    tries += 1
                    if why != "transient" or tries == 5:
                        return None, why
                    time.sleep(10)
                    continue
                mr = answered(e)
                if mr.get("state") != "merged":
                    continue   # back, and still open: the same pinned merge again
                if mr.get("sha") != sha:
                    raise MergeRefused("%s: the MR reads merged at %s, not at the head this "
                                       "merge pinned (%s) — not taking a merge the press "
                                       "did not gate (MR !%d)"
                                       % (name, str(mr.get("sha"))[:8], sha[:8], iid))
                # the PUT landed before its reply was lost
                return (mr.get("squash_commit_sha") or mr.get("merge_commit_sha") or ""), None
            mr = read()
            return (mr.get("squash_commit_sha") or mr.get("merge_commit_sha") or ""), None

    while True:
        landed, why = attempt(head_sha)
        if landed is not None:
            return landed
        if why == "transient":
            raise MergeRefused("%s: GitLab was still re-checking mergeability after 5 "
                               "attempts — nothing landed (MR !%d, head %s)"
                               % (name, iid, head_sha[:8]))
        if why != "rebase":
            raise MergeRefused("%s: GitLab refuses the merge — %s (MR !%d, head %s)"
                               % (name, why, iid, head_sha[:8]))
        if regate is None:
            raise MergeRefused("%s: the MR fell behind its target and this call site has "
                               "no re-gate (MR !%d)" % (name, iid))
        if rebases >= REBASE_MAX:
            raise MergeRefused("%s: main moved under the gate %d times and the press "
                               "stopped rebasing (bound REBASE_MAX) — something else is "
                               "landing; MR !%d left open, gated at %s"
                               % (name, rebases, iid, head_sha[:8]))
        rebases += 1
        write_state(point, "%s: main moved under the gate — rebasing (%d/%d) and re-gating"
                    % (name, rebases, REBASE_MAX))
        new_head = rebase(token, iid, head_sha, base=base, project=project, name=name)
        # Recorded the moment it happens, not at the end: a red during the re-gate must
        # still say the rebase took place, and the receipt is written by another process.
        _state.setdefault("rebases", []).append(
            {"repo": name, "at": _now(), "from": head_sha[:8], "to": new_head[:8]})
        _flush()
        write_state(point, "%s rebased onto its target (%s -> %s) — re-gating the new head"
                    % (name, head_sha[:8], new_head[:8]))
        head_sha = regate(new_head)


def deploy_read(token: str, landed: str) -> tuple:
    """Point 4's poll: (carried, pipe, newer, jobs). `carried`: the landing is an ancestor of
    `deploy`'s tip — asked as GitLab's merge base of the two, which is the landing itself exactly
    then, however far `deploy` has moved past it (None: unread; the list of `deploy`'s newest 30
    commits it replaces answered "no" for anything older). `pipe`: main's pipeline for the landing ({}: none yet, None:
    unread). `newer`: main's newest pipeline when it is newer than the landing's — main is
    fast-forward-only, so it carries the landing too, and the pipeline it superseded is
    buried by it (GitLab may spell that auto-cancel `failed`: ci_stats.py's rule). `jobs`:
    the followed pipeline's jobs (None: unread). Never raises — a failed read is never a
    verdict."""
    carried = pipe = newer = jobs = None
    try:
        got = _api("/repository/merge_base?refs%%5B%%5D=%s&refs%%5B%%5D=deploy" % landed, token)
        if isinstance(got, dict) and got.get("id"):
            carried = got["id"] == landed
    except Exception:  # noqa: BLE001 — unread
        carried = None
    if carried:
        return carried, pipe, newer, jobs
    try:
        got = _api("/pipelines?ref=main&sha=%s&per_page=1" % landed, token)
        pipe = (got[0] if got else {}) if isinstance(got, list) else None
        if pipe and pipe.get("id"):
            top = _api("/pipelines?ref=main&per_page=1", token)
            if isinstance(top, list) and top and (top[0].get("id") or 0) > pipe["id"]:
                newer = top[0]
    except Exception:  # noqa: BLE001 — unread
        pipe = newer = None
    follow = newer or pipe
    if follow and follow.get("id"):
        try:
            got = _api("/pipelines/%d/jobs?per_page=100" % follow["id"], token)
            jobs = got if isinstance(got, list) else None
        except Exception:  # noqa: BLE001 — unread
            jobs = None
    return carried, pipe, newer, jobs


def deploy_step(track: dict, carried, pipe, newer, jobs, landed: str, now_s: float) -> tuple:
    """Pure (self-tested): one poll of point 4's wait -> ('carried', sha) | ('red', why) |
    ('wait', what) | ('quiet', what — nothing ran or changed for GATE_STALL_S). Main's gate is
    followed by gate_step's rules verbatim — the landing's pipeline, or the newer one that
    buried it (deploy_read) — so a failed job reds at the first poll that sees it: nothing
    will advance `deploy` past a red main gate. A green gate whose push `deploy` still does not
    show after DEPLOY_GREEN_POLLS polls is a red of its own; an unread `deploy` never counts."""
    if carried:
        return ("carried", landed)
    follow = newer or pipe
    if follow is None:
        track["moved"] = now_s   # cannot see main's gate: no stall judgment, the ceiling only
        return ("wait", "main's pipeline for %s unread" % landed[:8])
    if not follow:
        verdict, _ = gate_step(track, {"sha": landed, "head_pipeline": {}}, None, landed, now_s)
        return (verdict, "no pipeline on main for %s yet" % landed[:8])
    sha = follow.get("sha") or landed
    verdict, info = gate_step(track, {"sha": sha, "head_pipeline": follow}, jobs, sha, now_s)
    which = ("main's gate (pipeline %s, for the newer %s)" % (follow.get("id"), sha[:8])
             if newer else "main's gate (pipeline %s)" % follow.get("id"))
    if verdict == "red":
        return ("red", "%s %s — deploys are PAUSED (ADR-0070 §7): %s"
                % (which, info, follow.get("web_url") or "?"))
    if verdict == "green":
        if carried is None:
            return ("wait", "%s green; `deploy` unread" % which)
        track["green"] = track.get("green", 0) + 1
        if track["green"] >= DEPLOY_GREEN_POLLS:
            return ("red", "%s passed, but `deploy` has not carried %s for %d polls — "
                    "advance-deploy did not push it: %s"
                    % (which, landed[:8], track["green"], follow.get("web_url") or "?"))
        return ("wait", "%s green — waiting for `deploy` to show it" % which)
    return (verdict, "%s: %s" % (which, info))


def watch_deploy(token: str, landed_sha: str):
    """`advance-deploy` fast-forwards `deploy` after the main-branch gate; the press
    is NOT a second advancer (the FF gate stays the safety boundary) — it only waits,
    following that gate to its verdict (deploy_step): a red reds at once by name, a stall
    by the gate's window, and GATE_MAX_S is the backstop."""
    t0 = time.monotonic()
    track: dict = {}
    g = {"name": "manamesh", "token": token}
    while True:
        now_s = time.time()
        verdict, info = deploy_step(track, *deploy_read(token, landed_sha), landed_sha, now_s)
        if verdict == "carried":
            return
        if verdict == "red":
            red("4-merge", "merged %s, but `deploy` will not carry it: %s"
                % (landed_sha[:8], info))
        if verdict == "quiet":
            busy, unread = running_elsewhere([g])
            if not busy:
                red("4-merge", "merged %s, but main's gate STALLED — nothing ran or changed "
                    "for %d min: %s%s" % (landed_sha[:8], GATE_STALL_S // 60, info,
                                          " (running jobs unread: %s)" % unread
                                          if unread else ""))
            track["moved"] = now_s
            info += " — the runner is busy with %s" % busy
        if time.monotonic() - t0 >= GATE_MAX_S:
            red("4-merge", "merged %s, but `deploy` did not carry it within the %d-min "
                "ceiling: %s" % (landed_sha[:8], GATE_MAX_S // 60, info))
        write_state("4-merge", "landed %s; waiting for deploy to advance — %s"
                    % (landed_sha[:8], info))
        time.sleep(DEPLOY_POLL_S)


# --- the orchestration ladder: points 5.1-5.8 (MR 2) -----------------------------

# The ladder's own drill seam. `PRESS_DRILL`, the drill table and the point-0 gate
# live in the config block at the top of this file (see the ⚠ there) — a drill is not
# a ladder-only thing since `vendor-hold` gained a seam at point 2.
def wave_command(drill: str, host: str) -> str:
    """Pure (self-tested): the reboot-lane request for a wave host. The one drill,
    'wave-reject', sends a deliberately-unknown command to NAS ONLY — the
    dispatch's real allowlist rejection (modules/reboot-trigger.nix, exit 2) fires
    over the real lane, wave() reds naming 5.6-nas, and nothing reboots — the
    cheapest honest wave red (the dispatch has no other reachable rejection)."""
    if drill == "wave-reject" and host == "nas":
        return "reboot-drill-reject"
    return "reboot"


def _sctl(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["systemctl", *args], capture_output=True, text=True)


def run_ssh(addr: str, cmd: str, timeout: int = 30):
    """One reboot-lane call (forced command on nas/kopia: `status` or `reboot`).
    Host keys are pinned in /etc/ssh/ssh_known_hosts (programs.ssh.knownHosts)."""
    try:
        p = subprocess.run(
            ["ssh", "-i", REBOOT_KEY_FILE, "-o", "IdentitiesOnly=yes",
             "-o", "StrictHostKeyChecking=yes", "-o", "BatchMode=yes",
             "-o", "ConnectTimeout=10", "reboottrigger@%s" % addr, cmd],
            capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return 255, "", "ssh timed out after %ds" % timeout


def parse_status(out: str) -> dict:
    """key=value lines from modules/reboot-trigger.nix's status script."""
    d = {}
    for line in out.splitlines():
        if "=" in line:
            k, _, v = line.partition("=")
            d[k.strip()] = v.strip()
    return d


def local_deploy_state() -> dict:
    d = {}
    for k in ("staged", "staged_top", "applied", "quarantined"):
        try:
            with open(os.path.join(DEPLOY_STATE_DIR, k)) as f:
                d[k] = f.read().strip()
        except OSError:
            d[k] = ""
    d["booted"] = os.path.realpath("/run/booted-system")
    d["profile"] = os.path.realpath("/nix/var/nix/profiles/system")
    d["boot_id"] = current_boot_id()
    return d


def staged_hosts(states: dict, tip: str) -> list:
    """Pure (self-tested): the wave hosts holding `tip` STAGED un-activated — a
    ladder's standing debt. Every wave host, not msa2 alone: a ladder that dies
    between 4-staged and the reboots leaves nas and kopia staged while msa2 is not
    (2026-09-03, the resume-premise quarantine), and a press that asked only msa2
    would declare a hollow green over their debt. A host that could not be read
    (None) is not counted — and named by the caller, never silently."""
    return sorted(h for h, st in states.items()
                  if isinstance(st, dict) and tip and st.get("staged") == tip)


def staged_hosts_on(tip: str) -> tuple:
    """(hosts staged on tip, hosts unreadable) across msa2 (local) + nas + kopia."""
    states = {"msa2": local_deploy_state(), "nas": host_state(NAS_ADDR),
              "kopia": host_state(KOPIA_ADDR)}
    return (staged_hosts(states, tip),
            sorted(h for h, st in states.items() if st is None))


def staged_verdict(st: dict, landed: str) -> tuple:
    """Pure (self-tested): one host's point-4 shape for a fresh press landing.
      ('staged', top)         staged via `boot`; the wave's reboot activates top
      ('noop', top)           the landing changed NOTHING here — the built toplevel IS
                              the booted one (profile == booted after the no-op
                              switch), so there was nothing to stage. Measured
                              2026-08-18 on nas: a nixpkgs-unstable bump builds a
                              bit-identical nas system. The reboot still runs
                              (ADR-0073: the boot path is exercised every run).
      ('live-switched', None) applied with profile != booted: NEW bits activated
                              before the backups — the real marker failure, red.
      ('quarantined', None)   deploy-pull rolled the landing back and will skip it
                              on every tick — red at once, never a 60-min wait
                              (2026-09-03: a no-op landing on msa2 died on the
                              resume tail's premise and sat `pending` to the bound).
      ('pending', None)       not there yet."""
    if st.get("quarantined") == landed:
        return ("quarantined", None)
    if st.get("staged") == landed and st.get("staged_top"):
        return ("staged", st["staged_top"])
    if st.get("applied") == landed:
        if st.get("profile") and st.get("profile") == st.get("booted"):
            return ("noop", st["profile"])
        return ("live-switched", None)
    return ("pending", None)


def host_read(addr) -> tuple:
    """(state, None), or (None, why) — `why` is the reboot lane's own last word, bounded: a
    host that cannot be read is named with its reason, never skipped in silence."""
    if addr is None:
        return local_deploy_state(), None
    rc, out, err = run_ssh(addr, "status")
    if rc == 0:
        return parse_status(out), None
    last = [ln.strip() for ln in (err or "").splitlines() if ln.strip()]
    return None, "ssh rc=%d: %s" % (rc, last[-1][:160] if last else "no output")


def host_state(addr) -> dict | None:
    return host_read(addr)[0]


def stage_wait_line(pending, seen: dict, unread: dict, now_s: float) -> str:
    """Pure (self-tested): point 4's wait, one clause per host still pending — what its last
    read showed, or that it could not be read, since when and why. The loop used to skip an
    unreadable host without a word, and its bound said only "did not reach"
    ([[press-waits-read-failure]])."""
    def short(v):
        return (v or "")[:8] or "none"
    parts = []
    for h in sorted(pending):
        if h in unread:
            u = unread[h]
            parts.append("%s UNREAD %s (%s)" % (
                h, "since the wait began" if h not in seen
                else "for %d min" % ((now_s - u["since"]) // 60), u["why"]))
        elif h in seen:
            st = seen[h]
            parts.append("%s at applied %s, staged %s" % (h, short(st.get("applied")),
                                                          short(st.get("staged"))))
        else:
            parts.append("%s not read yet" % h)
    return " · ".join(parts)


def wait_staged(landed: str, expect_stage: bool = True) -> dict:
    """Point 4's tail: every wave host holds the landing WITHOUT having activated
    anything new — staged (reboot activates it) or a no-op (its toplevel is
    unchanged). Returns each host's reboot target (staged_top / current profile),
    captured BEFORE any reboot so `back` is a measured claim. A host that ACTIVATED
    new bits live means the stage-only marker did not hold: red loudly, stop before
    any pod stop or reboot (the replacement-signal rule). expect_stage=False is the
    standing-debt ladder (nothing new landed): hosts that already applied the tip
    through normal live-switches are fine — only `pending` blocks."""
    hosts = {"msa2": None, "nas": NAS_ADDR, "kopia": KOPIA_ADDR}
    targets: dict = {}
    modes: dict = {}
    seen: dict = {}      # host -> its last state read
    unread: dict = {}    # host -> {"since", "why"} while its reads fail
    pending = dict(hosts)
    deadline = time.monotonic() + STAGE_MAX_S
    while pending and time.monotonic() < deadline:
        for h, addr in sorted(pending.items()):
            st, why = host_read(addr)
            if st is None:
                unread.setdefault(h, {"since": time.monotonic()})["why"] = why
                continue  # named on the line and in the bound's red; the deadline bounds it
            unread.pop(h, None)
            seen[h] = st
            mode, top = staged_verdict(st, landed)
            if mode == "live-switched" and not expect_stage:
                # nothing new landed this run, so the tip reached this host through
                # ordinary (marker-less) live switches — its reboot target is the
                # current profile, which the reboot makes the booted system.
                mode, top = "applied", st.get("profile", "")
            if mode == "live-switched":
                red("4-staged", "%s LIVE-SWITCHED %s — the stage-only marker did not "
                    "hold; stopping before any pod stop or reboot" % (h, landed[:8]))
            if mode == "quarantined":
                red("4-staged", "%s QUARANTINED %s — deploy-pull rolled it back and skips "
                    "it every tick; read `journalctl -u manamesh-deploy-apply` there"
                    % (h, landed[:8]))
            if mode in ("staged", "noop", "applied") and top:
                targets[h] = top
                modes[h] = mode
                del pending[h]
        if pending:
            write_state("4-staged", "waiting on %s: %s" % (
                landed[:8], stage_wait_line(pending, seen, unread, time.monotonic())))
            time.sleep(STAGE_POLL_S)
    if pending:
        red("4-staged", "%s did not reach %s within %d min — %s"
            % (",".join(sorted(pending)), landed[:8], STAGE_MAX_S // 60,
               stage_wait_line(pending, seen, unread, time.monotonic())))
    write_state("4-staged", " · ".join("%s %s" % (h, modes[h]) for h in sorted(modes)))
    return targets


def read_json(path: str):
    """A JSON file, or None — never an exception: a receipt that cannot be read is
    reported as such by its reader, not crashed on."""
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def short_unit(u: str) -> str:
    """Pure (self-tested): a service unit's short name in either dialect —
    `manamesh-pod-gitlab.service` and `container@tts.service` read as `gitlab` and `tts`.
    For the wall's line only; every red names the unit in full."""
    u = u.removesuffix(".service")
    if u.startswith("container@"):
        return u[len("container@"):]
    return u.removeprefix("manamesh-pod-")


def fresh_receipt(d, not_before: str):
    """Pure (self-tested): (receipt, None) when `d` is a stop-pods/v1 receipt written by
    THIS run — finished or still in flight — else (None, why). A consumer of the stop
    unit's published contract (modules/stop-pods/stop_pods.py, `Progress`), read with
    the discipline the shutdown wrapper reads it with: the schema must be the one this
    reader knows, and a receipt STARTED before this point began is a different run's —
    the stop writes no file at all on its refusal path, so a stale one from earlier in
    the boot would otherwise be read as this run's verdict (the "key on an observation
    NEWER than the trigger" rule, CLAUDE.md)."""
    if not isinstance(d, dict):
        return None, "no receipt could be read"
    if d.get("schema") != STOP_RECEIPT_SCHEMA:
        return None, ("receipt carries schema %r, not %r — this reader will not guess at "
                      "a shape it does not know" % (d.get("schema"), STOP_RECEIPT_SCHEMA))
    started = d.get("started") or ""
    if started < not_before:
        return None, ("receipt is from an EARLIER run (started %s, this point began %s)"
                      % (started or "<unset>", not_before))
    return d, None


def stop_progress_line(r: dict, elapsed_s: float) -> str:
    """Pure (self-tested): the station's live line from an in-flight receipt —
    `12/23 stopped · 18 s · still stopping: gitlab, kestra` — read off the unit's own
    per-unit states, so the wall says which units are holding the estate up instead of
    going quiet for the span (the 2026-08-30 complaint this task opened on)."""
    units = r.get("units") or {}
    still = sorted(short_unit(u) for u, rec in units.items()
                   if (rec or {}).get("state") == "stopping")
    line = "%d/%d stopped · %d s" % (r.get("stopped") or 0, r.get("total") or 0,
                                     round(elapsed_s))
    if still:
        line += " · still stopping: %s" % ", ".join(still[:8])
        if len(still) > 8:
            line += " +%d more" % (len(still) - 8)
    return line


def stop_summary(r: dict):
    """Pure (self-tested): a finished receipt as (problems, line). `problems` names every
    reason 5.2 must red — survivors (with the leash each one burned), failed units, units
    whose state could not be READ (its own sentence: not "it would not stop"), a keep-up
    unit down inside the stop — by unit, never as one exit code: the per-unit attribution
    the serial loop had, kept across the unit boundary. The line is the station's final
    text. Force-kills are NAMED in it and are not a problem here: the pod unit exited 0
    either way, msa2's health publisher reds `container-force-killed` estate-wide, and
    that red holds point 6's Gatus drain."""
    problems = []
    units = r.get("units") or {}
    surv = r.get("survivors") or []
    if surv:
        problems.append("would NOT stop after %ss: %s" % (
            r.get("wall_s"), " ".join(
                "%s (its own leash %s)" % (u, (units.get(u) or {}).get("leash") or "?")
                for u in surv)))
    failed = r.get("failed") or []
    if failed:
        problems.append("stopped but FAILED: %s" % " ".join(failed))
    unread = r.get("unread") or []
    if unread:
        problems.append("UNKNOWN — the state read failed, which is not 'it would not "
                        "stop': %s" % " ".join(unread))
    keep_down = r.get("keep_up_down") or []
    if keep_down:
        problems.append("keep-up unit(s) went down inside the stop: %s"
                        % " ".join(keep_down))
    if r.get("verdict") != "green" and not problems:
        problems.append("the stop unit's verdict is %r with nothing named — read its "
                        "journal" % r.get("verdict"))
    total = r.get("total") or 0
    if total == 0:
        line = "nothing to stop — %d already down, %d absent" % (
            len(r.get("already_down") or []), len(r.get("absent") or []))
    else:
        line = "%d/%d stopped in %ss · %d already down · %d absent" % (
            r.get("stopped") or 0, total, r.get("wall_s"),
            len(r.get("already_down") or []), len(r.get("absent") or []))
        timed = [(rec.get("elapsed"), u) for u, rec in units.items()
                 if (rec or {}).get("elapsed") is not None]
        if timed:
            slow_t, slow_u = max(timed)
            line += " · slowest %s %ss" % (short_unit(slow_u), slow_t)
    forced = r.get("forced") or []
    if forced:
        line += " · FORCE-KILLED by docker: %s" % ", ".join(
            "%s (%s)" % (f.get("container"), f.get("grace") or "?") for f in forced)
    else:
        line += " · 0 force-killed"
    return problems, line


def stop_pods():
    """5.2: a CALLER of the estate's one stop — `systemctl start --wait` on
    modules/stop-pods.nix's unit, the same unit the reaper's poweroff and a hand
    `manamesh-safe-stop` go through ([[msa2-stop-pods-unit]]). The unit stops every
    service but the hub (the wall) and ntfy (the pager — its stop belongs to 5.3's
    backup unit, whose trap restarts it) in ONE transaction, both dialects (ADR-0080
    rule 4); skips a unit whose file is absent (generation skew — a declared-but-idle
    pod is stopped as a rc-0 no-op and bucketed `already down`, ADR-0045); and
    publishes a receipt: per-unit state and time, survivors, force-kills, the keep-up
    pair. This point reads that receipt WHILE the stop runs — the station says which
    units are still holding the estate up instead of going quiet for the span — and
    reds on it afterwards, by unit. Its own read of the kept-up pair (KEEP_UP_UNITS,
    resolved at eval) stays as an independent check on the same rule. Until 2026-09-06
    this looped `systemctl stop` one unit at a time: 2m38s / 2m24s measured
    2026-08-30, against ~40 s for the unit's single transaction."""
    ctrs = [u for u in STOP_UNITS if u.startswith("container@")]
    write_state("5.2-stop-pods", "stopping %d units via %s — %d pods + %d lane-1 "
                "containers (hub + ntfy stay up)"
                % (len(STOP_UNITS), STOP_UNIT, len(STOP_UNITS) - len(ctrs), len(ctrs)))
    began = _now()
    t0 = time.monotonic()
    # systemctl's own words go to a FILE, never a pipe nobody drains (the stop unit's
    # own rule): a refusal names the unit and the reason better than an exit code.
    said = tempfile.TemporaryFile(mode="w+")
    proc = subprocess.Popen(["systemctl", "start", "--wait", STOP_UNIT],
                            stdout=said, stderr=subprocess.STDOUT, text=True)
    last = None
    # The unit bounds its own wait a margin inside its TimeoutStartSec and reports; this
    # client only has to outlast that. Giving up here cancels nothing — the unit and
    # its stop jobs continue in systemd — it just means the receipt is not this
    # client's to trust.
    deadline = t0 + STOP_BUDGET_S + 30
    while proc.poll() is None and time.monotonic() < deadline:
        r, _why = fresh_receipt(read_json(STOP_PROGRESS_FILE), began)
        if r is not None and not r.get("done"):
            line = stop_progress_line(r, time.monotonic() - t0)
            if line != last:
                write_state("5.2-stop-pods", line, k=r.get("stopped") or 0, n=r.get("total"))
                last = line
        time.sleep(STOP_POLL_S)
    gave_up = proc.poll() is None
    if gave_up:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    said.seek(0)
    words = said.read().strip()
    said.close()
    r, why = fresh_receipt(read_json(STOP_PROGRESS_FILE), began)
    if gave_up or r is None or not r.get("done"):
        # Not "failed to stop": a stop nobody could READ is a stop nobody knows the result
        # of (the buildpi `all_ok` rule) — and the journal is where the unit's own
        # verdict survives.
        red("5.2-stop-pods", "%s's receipt is UNUSABLE — %s; what the stop did is "
            "UNKNOWN, not clean: journalctl -b -u %s%s"
            % (STOP_UNIT,
               ("the wait ran past the unit's own bound (%ds)" % (STOP_BUDGET_S + 30))
               if gave_up else (why or "the run never finished — a receipt in flight"),
               STOP_UNIT.removesuffix(".service"),
               " (systemctl: %s)" % words if words else ""))
    problems, line = stop_summary(r)
    down = kept_down(active_service_units())
    if down:
        problems.append("keep-up unit(s) not active after the stop pass — the wall or "
                        "the pager would go dark for the whole run: %s" % " ".join(down))
    if problems:
        red("5.2-stop-pods", "%s — %s" % (line, "; ".join(problems)))
    write_state("5.2-stop-pods", "%s (hub + ntfy up)" % line,
                k=r.get("stopped") or 0, n=r.get("total"))


def ntfy_backup():
    """5.3: kopia-backup-ntfy owns the stop -> snapshot -> restart-via-trap window;
    ntfy was deliberately NOT stopped at 5.2, so the trap sees it active and
    restarts it — pages flow for the rest of the run."""
    write_state("5.3-ntfy-backup", "kopia-backup-ntfy: stop -> snapshot -> start")
    p = _sctl("start", "--wait", "kopia-backup-ntfy.service")
    if p.returncode != 0:
        red("5.3-ntfy-backup", "kopia-backup-ntfy FAILED (rc=%d) — "
            "journalctl -u kopia-backup-ntfy" % p.returncode)
    # Both keep-up units, by the units EVAL resolved — the third stale literal of this
    # class (2026-09-03 07:46Z: the pager back as `container@ntfy.service`, this line
    # asking for the pod). The self-test now refuses any such literal in this file.
    down = kept_down(active_service_units())
    if down:
        red("5.3-ntfy-backup", "keep-up unit(s) not active after ntfy's backup window: %s"
            % " ".join(down))


def backup_all():
    """5.4: every other kopia job — one start per 20 s (Daniel: overlap fine;
    1 min -> 20 s 2026-08-22), then WAIT for all; any failure reds the run with
    the job named."""
    units = ["kopia-backup-%s.service" % j for j in BACKUP_JOBS]

    def busy(names):
        return [u for u in names
                if _sctl("is-active", u).stdout.strip() in ("active", "activating")]

    for i, u in enumerate(units):
        write_state("5.4-backup-all", "starting %s (%d/%d, 20-s stagger)"
                    % (u, i + 1, len(units)),
                    k=i - len(busy(units[:i])), n=len(units))
        if _sctl("start", "--no-block", u).returncode != 0:
            red("5.4-backup-all", "could not enqueue %s" % u)
        if i < len(units) - 1:
            time.sleep(20)
    deadline = time.monotonic() + BACKUP_MAX_S
    while time.monotonic() < deadline:
        running = busy(units)
        if not running:
            break
        write_state("5.4-backup-all", "waiting on %d: %s" % (len(running), " ".join(
            u.removeprefix("kopia-backup-").removesuffix(".service") for u in running)),
            k=len(units) - len(running), n=len(units))
        time.sleep(BACKUP_POLL_S)
    else:
        red("5.4-backup-all", "backups still running after %d min" % (BACKUP_MAX_S // 60))
    failed = [u for u in units if _sctl("is-failed", "--quiet", u).returncode == 0]
    if failed:
        red("5.4-backup-all", "backup FAILED: %s — journalctl -u <unit>; run stopped "
            "before any reboot" % " ".join(failed))
    write_state("5.4-backup-all", "all %d backups green" % len(units),
                k=len(units), n=len(units))


def wave(point: str, host: str, addr: str, want_top: str, pool: bool = True):
    """5.6/5.7, and 6-boxes: reboot one host and watch it RETURN — back means a NEW
    boot (boot_id changed — for a no-op host `booted == want_top` is true BEFORE the
    reboot too, so booted alone would pass without one) into want_top (the target
    captured before any reboot) with its tank pool ONLINE — or, for a box that has no
    pool (pool=False: the boxes after msa2), the pool unasked."""
    st0 = host_state(addr)
    pre_boot_id = (st0 or {}).get("boot_id", "")
    write_state(point, "%s: reboot -> watch it return" % host)
    rc, _out, err = run_ssh(addr, wave_command(PRESS_DRILL, host))
    if rc == 2:
        red(point, "%s rejected the reboot request: %s" % (host, err.strip()))
    # any other nonzero is the connection dropping as the box goes down — expected
    time.sleep(15)
    deadline = time.monotonic() + WAVE_MAX_S
    while time.monotonic() < deadline:
        st = host_state(addr)
        if st is not None and st.get("boot_id") and st["boot_id"] != pre_boot_id:
            booted = st.get("booted", "")
            if booted == want_top and (not pool or st.get("pool") == "ONLINE"):
                write_state(point, "%s back: rebooted into the expected generation%s"
                            % (host, ", pool ONLINE" if pool else ""))
                return
            if booted and booted != want_top:
                red(point, "%s booted %s but the expected generation was %s — bad boot "
                    "or rollback; STOPPED in place (attended recovery, see the task "
                    "file's red table)" % (host, booted, want_top))
        time.sleep(WAVE_POLL_S)
    red(point, "%s did not return within %d min — STOPPED in place; console may be "
        "needed" % (host, WAVE_MAX_S // 60))


# --- point 4, its last station: the press's note (NOTE_BRANCH above) --------------------------------

def note_siblings() -> list:
    """The siblings whose box reads the press's note: update-press.nix marks them `press_note`,
    because their repo lives on the GitLab the ladder stops."""
    return [r for r in SIBLINGS if r.get("press_note")]


def note_text(press: str, until: int) -> str:
    """Pure (self-tested): the note as estate-lib's press-note.nix reads it. `press=` names the run
    in the box's journal; `until=` is the unix second it stops holding."""
    return "press=%s\nuntil=%d\n" % (press, until)


def note_plan(written_s: int, until: int, now: int) -> tuple:
    """Pure (self-tested): what 4-note does — ("go", 0), ("wait", seconds) or ("renew", 0). The
    ladder starts once the note has been out NOTE_DELIVERY_S, a tick of every box that reads it
    and that tick's fetch, and while NOTE_MIN_LEFT_S of it is left for the ladder and the restart.
    A note the staging used up is written again, never stretched where it stands: a box holds the
    note it fetched, so a longer one counts only once the boxes have had their tick."""
    wait = max(0, written_s + NOTE_DELIVERY_S - now)
    if until - (now + wait) < NOTE_MIN_LEFT_S:
        return ("renew", 0)
    return ("wait", wait) if wait else ("go", 0)


def _hms(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%H:%M:%SZ")


def _clip(e, n: int = 200) -> str:
    """An error's last line, bounded: sized for the sentence it goes into."""
    lines = str(e).strip().splitlines()
    return (lines[-1] if lines else type(e).__name__)[:n]


def note_summary(n) -> str:
    """Pure (self-tested): the note in one clause, for its station and the receipt."""
    if not n:
        return "no box reads the press's note"
    repos = n.get("repos") or {}
    reached = sorted(k for k, v in repos.items() if not v.startswith("not reached"))
    missed = sorted(k for k, v in repos.items() if v.startswith("not reached"))
    s = ("the press's note went to %s at %s, until %s" % (", ".join(reached), _hms(n["written_s"]),
                                                        _hms(n["until"]))
         if reached else "the press's note reached no box")
    if missed:
        s += "; it did not reach %s (%s) — that box fails during the ladder, as before" % (
            ", ".join(missed), "; ".join(repos[k][len("not reached: "):] for k in missed))
    if n.get("cleared"):
        s += "; deleted %s" % n["cleared"][11:19] + "Z"
    elif any(v == "written" for v in repos.values()) and n.get("clear_errors"):
        s += "; still out, to lapse at %s: %s" % (_hms(n["until"]), "; ".join(
            "%s: %s" % kv for kv in sorted(n["clear_errors"].items())))
    return s


def note_receipt(st: dict) -> str:
    """Pure (self-tested): the receipt's clause for the note, in the rebase_note mold — leading
    space, trailing period — and empty when no box reads one."""
    n = (st or {}).get("note")
    if not n:
        return ""
    s = note_summary(n)
    return " " + s[0].upper() + s[1:] + "."


def _note_git(repo: dict, *args, data: str = None, cred: bool = False,
              timeout: int = NOTE_GIT_TIMEOUT_S) -> str:
    """git in a sibling's press workspace, for the note: stdout back, bounded, never prompting, and
    a failure raised with git's own last words — the caller records it against that repo."""
    cmd = ["git"]
    if cred:
        cmd += ["-c", "credential.helper=%s" % _cred_helper(repo["token_file"])]
    p = subprocess.run(cmd + list(args), input=data, capture_output=True, text=True,
                       cwd=repo["workdir"], timeout=timeout,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    if p.returncode != 0:
        raise RuntimeError("git %s: rc=%d %s" % (" ".join(args)[:60], p.returncode,
                                                 _clip(p.stderr or p.stdout or "")))
    return p.stdout.strip()


def write_note(repo: dict, text: str, timeout: int = NOTE_GIT_TIMEOUT_S):
    """The note on NOTE_BRANCH of one sibling's repo: an orphan commit holding NOTE_FILE alone,
    force-pushed. No CI file is in its tree, so the push starts no pipeline. Raises on any failure."""
    if not os.path.isdir(os.path.join(repo["workdir"], ".git")):
        raise RuntimeError("no press workspace at %s" % repo["workdir"])
    blob = _note_git(repo, "hash-object", "-w", "--stdin", data=text, timeout=timeout)
    tree = _note_git(repo, "mktree", data="100644 blob %s\t%s\n" % (blob, NOTE_FILE),
                     timeout=timeout)
    commit = _note_git(repo, "-c", "user.name=manamesh update-press",
                       "-c", "user.email=update-press@manamesh.org", "commit-tree", tree,
                       "-m", "the press's note: " + " ".join(text.split()), timeout=timeout)
    _note_git(repo, "push", "--force", "origin", "%s:refs/heads/%s" % (commit, NOTE_BRANCH),
              cred=True, timeout=timeout)


def delete_note(repo: dict, timeout: int = NOTE_GIT_TIMEOUT_S) -> str:
    """NOTE_BRANCH deleted from one sibling's repo: "deleted", or "absent" when it was not there —
    asked first, because a delete of a ref that is not there exits 0 with a bare warning (git 2.54
    into a local repo, read 2026-11-04). Raises on anything else."""
    ref = "refs/heads/%s" % NOTE_BRANCH
    if not _note_git(repo, "ls-remote", "origin", ref, cred=True, timeout=timeout):
        return "absent"
    _note_git(repo, "push", "origin", ":" + ref, cred=True, timeout=timeout)
    return "deleted"


def announce_note():
    """The note's write, orchestrate's first act once the ladder may run: to every sibling whose box
    reads it. A repo it does not reach is recorded and the run goes on — that box fails during the
    ladder as it always did, and the receipt says so: the note buys quiet, never safety."""
    sibs = note_siblings()
    if not sibs:
        return
    now = int(time.time())
    until = now + NOTE_LIFE_S
    text = note_text("update-press %s" % (_state.get("started") or _now()), until)
    repos = {}
    for r in sibs:
        try:
            write_note(r, text)
            repos[r["name"]] = "written"
        except Exception as e:  # noqa: BLE001 — every failure is the one outcome: not reached
            repos[r["name"]] = "not reached: %s" % _clip(e)
    _state["note"] = {"written": _now(), "written_s": now, "until": until, "repos": repos,
                      "cleared": None}
    _flush()
    print("[update-press]%s %s" % (" [self-test]" if SELF_TEST else "",
                                   note_summary(_state["note"])))


def clear_note(timeout: int = NOTE_GIT_TIMEOUT_S) -> bool:
    """The note deleted from every repo it reached: True once none is left out there, or none was
    written. A delete that fails is recorded and tried again at the next call; until then that
    box's note runs to its expiry."""
    n = _state.get("note")
    if not n or n.get("cleared"):
        return True
    left = []
    for r in note_siblings():
        if n["repos"].get(r["name"]) != "written":
            continue
        try:
            n["repos"][r["name"]] = delete_note(r, timeout=timeout)
            (n.get("clear_errors") or {}).pop(r["name"], None)
        except Exception as e:  # noqa: BLE001 — recorded; the expiry still ends it
            n.setdefault("clear_errors", {})[r["name"]] = _clip(e)
            left.append(r["name"])
    if not left:
        n["cleared"] = _now()
    _flush()
    return not left


def note_wait():
    """Station 4-note: the ladder starts no sooner than NOTE_DELIVERY_S after the note was written,
    and with NOTE_MIN_LEFT_S of it left. A note the staging used up is written again and waited for
    again — once: a fresh note can only wait and then go (update-press.nix asserts the numbers)."""
    verb, wait = "go", 0
    for _ in range(2):
        n = _state.get("note")
        if not n:
            write_state("4-note", "no box reads the press's note", skip=True)
            return
        if not any(v == "written" for v in n["repos"].values()):
            write_state("4-note", "%s — the ladder goes on without it" % note_summary(n),
                        skip=True)
            return
        now = int(time.time())
        verb, wait = note_plan(n["written_s"], n["until"], now)
        if verb != "renew":
            break
        write_state("4-note", "%s — too little of it is left for the ladder: writing it again"
                    % note_summary(n))
        announce_note()
    n = _state["note"]
    if verb == "renew":
        write_state("4-note", "%s — it cannot hold for the ladder (life %d s, %d s of it needed after "
                    "a %d s wait); the ladder goes on, and a box may fail during it as before"
                    % (note_summary(n), NOTE_LIFE_S, NOTE_MIN_LEFT_S, NOTE_DELIVERY_S))
        return
    if verb == "wait":
        write_state("4-note", "%s — the ladder waits until %s, so every box has fetched it"
                    % (note_summary(n), _hms(int(time.time()) + wait)))
        time.sleep(wait)
    write_state("4-note", "%s — every box has had its tick to fetch it" % note_summary(n))


def orchestrate(landed: str, expect_stage: bool = True, after_staged=None):
    """Points 5.1-5.8. Serial, every step named in state (hoststats relays it),
    ntfy at the moments the wall cannot show. after_staged: the sibling merges
    (point 4's second half) — deliberately AFTER the wave hosts hold the manamesh
    landing, so forgepi's forge-restarting convergence cannot race their pull."""
    if not KEEP_UP_UNITS:
        red("5-config", "KEEP_UP_UNITS is empty — the eval-side bake broke; refusing "
            "to run the ladder")
    for u in KEEP_UP_UNITS:
        if u in STOP_UNITS:
            red("5-config", "%s is in STOP_UNITS — the eval-side exclusion "
                "broke; refusing to run the ladder" % u)
    # The drill's refusal and its announcement moved to point 0 on 2026-09-05
    # (`announce_drill`) — a gate at 5-config is three points too late for a seam that
    # acts at point 2, and a typo'd name had already opened and merged an MR by here.
    # The press's note goes out now, while the hosts stage, so its delivery wait at 4-note
    # overlaps the staging ([[forgepi-self-update-round-retry]]). Every shape of the run that
    # reaches the ladder passes through here, the sibling-only run's staged debt included.
    announce_note()
    staged_top = wait_staged(landed, expect_stage)
    if after_staged:
        after_staged()
    note_wait()
    # The boxes after msa2 merged with the marker in after_staged; by now their tick has fetched it.
    stage_siblings()
    mesh_door(landed)
    ntfy("update run: %s staged on msa2+nas+kopia, nothing activated. Starting the "
         "ladder: pods stop, backups, reboot waves. Gatus red storm expected and "
         "accepted (no mute — Daniel 2026-08-18). %s"
         % (landed[:8], sibling_summary()))
    write_state("5.1-wallpi", "no wave — %s; its reboot is the box's own, watched by "
                "round 2 ([[pi-reboot-round]])" % sib_note("wallpi"), skip=True)
    stop_pods()
    ntfy_backup()
    backup_all()
    write_state("5.5-forgepi", "no wave — %s; the forge stays up through the ladder "
                "(its restart rides forgepi's switch, in round 2)" % sib_note("forgepi"),
                skip=True)
    wave("5.6-nas", "nas", NAS_ADDR, staged_top["nas"])
    wave("5.7-kopia", "kopia", KOPIA_ADDR, staged_top["kopia"])
    mode, _ = staged_verdict(local_deploy_state(), landed)
    if mode == "pending" or (mode == "live-switched" and expect_stage):
        red("5.8-reboot", "msa2 no longer holds %s as staged/applied (%s) — "
            "refusing to reboot" % (landed[:8], mode))
    # 5.8 is a CALLER of the estate's one shutdown ([[msa2-safe-reboot]]): the unit
    # runs the stop unit (a no-op here — 5.2 took the pods down and every backup's trap
    # restarts only what it found ACTIVE, hosts/msa2/backups.nix), then drops the wall
    # and the pager, then syncs while the box is still fully up, then its ExecStopPost
    # reboots — the flush this point never had (a bare `systemctl reboot` until
    # 2026-09-06; the 2026-09-05 drill's 30 s shutdown-sync timeout is what it costs).
    # `--no-block`, never `--wait`: the reboot the unit enqueues cancels the very job a
    # waiting client sits on, so the wait ends non-zero on the HAPPY path (measured
    # 2026-09-06). Its receipt is the unit's own journal, read by the resume tail.
    write_state("5.8-reboot", "msa2 rebooting into the staged generation via %s — the "
                "stop unit, then the wall and the pager, then sync, then the reboot; "
                "manamesh-update-resume finishes point 6 after boot and reads its receipt"
                % SAFE_REBOOT_UNIT)
    ntfy("update run: msa2 rebooting now through the prepared shutdown (the dashboard "
         "gaps here) — the resume tail reports point 6 when it's back.")
    # The wall has to SEE this station to say what the dark means ([[hub-press-optics]]): the
    # shutdown drops the hub about three seconds after it starts, and on 2026-08-30 (twice) and
    # 2026-10-08 no page ever read `5.8-reboot`. A page reads it through hoststats' 5-s tick and its
    # own 5-s poll, so this waits out both. A page that still misses it falls to its own age read.
    time.sleep(WALL_BEAT_S)
    p = _sctl("start", "--no-block", SAFE_REBOOT_UNIT)
    if p.returncode != 0:
        red("5.8-reboot", "could not start %s (rc=%d: %s) — msa2 did NOT reboot; the run "
            "stops here with the pods down"
            % (SAFE_REBOOT_UNIT, p.returncode, (p.stderr or "").strip()))
    # The shutdown takes this unit with it, so on a run that reboots this sleep never
    # ends. Bounded by the unit's OWN start timeout plus the shutdown's allowance, so a
    # reboot that never comes is a red with the unit named — until 2026-09-06 a 600 s
    # sleep simply ran out here, orchestrate() returned, the unit went green, and the
    # wall showed a run parked at 5.8 with no verdict for as long as anyone looked.
    time.sleep(SAFE_REBOOT_BOUND_S + REBOOT_GRACE_S)
    red("5.8-reboot", "msa2 is still up %d s after %s was started — the reboot did not "
        "happen; journalctl -b -u %s"
        % (SAFE_REBOOT_BOUND_S + REBOOT_GRACE_S, SAFE_REBOOT_UNIT,
           SAFE_REBOOT_UNIT.removesuffix(".service")))


# --- the resume tail: point 6 (manamesh-update-resume.service, at boot) -----------

def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def parse_safe_reboot(text: str) -> dict:
    """Pure (self-tested): 5.8's receipt, read back from the safe-reboot unit's own
    journal lines (modules/safe-stop/safe_stop.py's `[safe-stop]` narration) once the box
    is back. Three shapes, and they must not share a sentence: CLEAN (`prepared in Ns —
    clean` and a sync time), NOT CLEAN (survivors named, the pair not stopping, a sync
    that blew its budget — each line kept verbatim under `problems`), and UNREAD (no
    `[safe-stop]` line at all, which says nothing about the shutdown — the buildpi
    `all_ok` rule). A body SIGKILLed at its own bound leaves no `prepared in` line: that
    is a problem in its own words, never a clean run with a number missing."""
    lines = [ln.strip() for ln in text.splitlines() if "[safe-stop]" in ln]
    if not lines:
        return {"read": False, "why": "no [safe-stop] line in that boot's journal"}
    d = {"read": True, "clean": None, "prepared_s": None, "sync_s": None, "stop": "",
         "problems": []}
    for ln in lines:
        body = ln.split("[safe-stop]", 1)[1].strip()
        m = re.search(r"prepared in ([0-9.]+)s \S+ (clean|NOT clean)", body)
        if m:
            d["prepared_s"] = float(m.group(1))
            d["clean"] = m.group(2) == "clean"
            continue
        m = re.match(r"sync: ([0-9.]+)s$", body)
        if m:
            d["sync_s"] = float(m.group(1))
            continue
        if body.startswith("stop: verdict="):
            d["stop"] = body
            continue
        if any(k in body for k in (
                "would NOT stop", "stopped, but FAILED", "UNKNOWN", "force-killed by docker",
                "already down before", "did NOT finish", "did not finish", "did not stop within",
                "UNUSABLE", "UNEXPECTED ERROR", "exited", "going down", "could not run",
                "REFUSING")):
            d["problems"].append(body)
    if d["clean"] is None:
        d["problems"].append("no 'prepared in' line — the body never reached its last line "
                             "(killed at its own bound?)")
    return d


def safe_reboot_receipt(boot_id: str) -> dict:
    """Point 6's read of 5.8's receipt (parse_safe_reboot): `journalctl -b <id>` for the
    boot this run recorded at point 2 — exactly the boot the shutdown ran in. The id is
    handed over WITHOUT hyphens: /proc/sys/kernel/random/boot_id prints the hyphenated
    form and journalctl refuses it (`Failed to add match … Invalid argument`, measured
    on msa2 2026-09-06). A read that fails is UNREAD with the tool's own words, never an
    empty record read as 'nothing to report'."""
    if not SAFE_REBOOT_UNIT:
        return {"read": False, "why": "no safe-reboot unit configured (SAFE_REBOOT_UNIT)"}
    if not boot_id:
        return {"read": False, "why": "the run recorded no boot id"}
    try:
        p = subprocess.run(["journalctl", "-q", "--no-pager", "-o", "cat",
                            "-b", boot_id.replace("-", ""), "-u", SAFE_REBOOT_UNIT],
                           capture_output=True, text=True, timeout=60,
                           env={**os.environ, "TZ": "UTC"})
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"read": False, "why": "journalctl: %s" % e}
    if p.returncode != 0:
        return {"read": False, "why": "journalctl rc=%d: %s"
                % (p.returncode, (p.stderr or "").strip()[:200])}
    return parse_safe_reboot(p.stdout)


def reboot_note(st: dict) -> str:
    """Pure (self-tested): the receipt's 5.8 clause from the state's `reboot` record —
    one sentence in three shapes: clean with its two numbers, NOT clean with every
    problem line, or UNREAD with why. Empty only when no record exists at all (a run
    from before 2026-09-06's caller, whose 5.8 left nothing to read). The rebase_note
    mold: leading space, trailing period, so an ordinary receipt reads unchanged."""
    r = (st or {}).get("reboot")
    if not r:
        return ""
    if not r.get("read"):
        return " Reboot receipt UNREAD: %s." % r.get("why", "?")
    prep = ("%s s" % r["prepared_s"]) if r.get("prepared_s") is not None else "UNFINISHED"
    sync = ("%s s" % r["sync_s"]) if r.get("sync_s") is not None else "UNFINISHED"
    if r.get("clean"):
        return " Reboot: prepared in %s, sync %s — clean." % (prep, sync)
    return " Reboot: NOT clean — prepared in %s, sync %s; %s." % (
        prep, sync, "; ".join(r.get("problems") or ["no problem named"]))


def resume_action(st, boot_id: str = "") -> str:
    """Pure routing (self-tested): 'noop' | 'live' | 'resume' | 'died'. Every
    ACTIVATION runs the resume unit — switch-to-configuration starts every wantedBy
    oneshot, not only a boot (the CLAUDE.md lesson) — so "a run parked here means msa2
    rebooted" is a premise, and it was false on 2026-09-03: a press landing that
    changed nothing on msa2 live-switched at 4-staged, this tail called the LIVE run
    dead, failed the activation and quarantined the sha. The run records the boot id
    it started under; only a state from an EARLIER boot can be a reboot's orphan
    (5.8-reboot → resume; any other point → died, loudly — the press unit itself is
    taken silently by the reboot, so this is that death's only voice). A run of THIS
    boot is 'live': alive, or dead by its own unit's failure, which the failed-unit
    sweep already reds — never this tail's to judge. A legacy state without a boot id
    keeps the old routing."""
    if not st or st.get("verdict") is not None:
        return "noop"
    if not st.get("point"):
        return "noop"
    if boot_id and st.get("boot_id") == boot_id:
        return "live"
    if st.get("point") == "5.8-reboot":
        return "resume"
    return "died"


# --- point 6's landing bar ([[press-recipe-versions]] part 2; ADR-0065's kestra clause and its
# 2026-09-28 amendment) --------------------------------------------------------------------------
# A moved recipe may declare `landingBar = "<gatus key>"`: a row whose newest result since the
# landing must be GREEN before the receipt may say green, so the new version re-proves the work,
# not process-up (the 1.3.28 class: /ping green, every script task dead). Two kinds of row fit: one
# pushed on a clock (kestra's exec-heartbeat, every 10 min) and one pushed once when the pod comes up
# on something new (Authentik's flow walk, at msa2's boot — [[authentik-walk-after-move]]).
# FRESH means stamped after msa2 BOOTED into the landing — never "after this point saw every pod
# up": a walk that runs once at boot can finish before the last pod is up, and would then never be
# counted. A result from before the boot is the previous state whatever its colour (the recovery
# watcher's rule). A fresh RED fails 6-bar at once, in the row's own words — every wait reads the
# failure it waits on ([[press-one-run]]). The bound is the periodic row's heartbeat interval: past
# it Gatus inserts the red itself and 6-gatus would catch it, but with the wrong story.
LANDING_BAR_MAX_S = int(os.environ.get("LANDING_BAR_MAX_S", str(25 * 60)))
BAR_POLL_S = 30


def boot_time(stat_text: str = None):
    """When this boot began — /proc/stat's `btime`, epoch seconds — or None when it cannot be
    read. Pure given `stat_text` (self-tested); reads /proc/stat otherwise."""
    if stat_text is None:
        try:
            with open("/proc/stat") as f:
                stat_text = f.read()
        except OSError:
            return None
    m = re.search(r"^btime\s+(\d+)\s*$", stat_text, re.M)
    return float(m.group(1)) if m else None


def landing_bars(recipes) -> list:
    """(key, name, gatus key) for every MOVED recipe that declared a landing bar. Pure."""
    return [(k, r.get("name", "?"), r["bar"]) for k, r in sorted((recipes or {}).items())
            if r.get("outcome") == "moved" and r.get("bar")]


def bar_result(results: list, since: float):
    """The newest result stamped after `since` — green or red — or None. Pure."""
    best, best_ts = None, None
    for r in results or []:
        ts = _parse_ts(r.get("timestamp"))
        if ts is not None and ts > since and (best_ts is None or ts > best_ts):
            best, best_ts = r, ts
    return best


def gatus_results(key: str) -> list:
    with urllib.request.urlopen(urllib.request.Request(
            "%s/endpoints/%s/statuses?page=1&pageSize=10" % (GATUS_API, key)),
            timeout=20) as r:
        return (json.loads(r.read().decode()) or {}).get("results") or []


def wait_landing_bars(bars: list, since: float, max_s: int = None):
    """Hold point 6 until every bar's newest fresh result is green — each row records
    `bar_met` for the receipt — or return the reason: at once for a bar whose newest fresh
    result is red, in the row's own words; at the bound for the first bar with no fresh result
    at all. An unreadable Gatus is retried to the bound and named in the reason."""
    max_s = LANDING_BAR_MAX_S if max_s is None else max_s
    deadline = time.monotonic() + max_s
    pending, last_err = list(bars), ""
    while True:
        for key, name, gk in list(pending):
            try:
                r = bar_result(gatus_results(gk), since)
            except Exception as e:  # noqa: BLE001 — retried to the bound, the miss named
                r, last_err = None, "%s: %s" % (type(e).__name__, e)
            if r and r.get("success"):
                met = r.get("timestamp")
                _state["recipes"][key]["bar_met"] = met
                pending.remove((key, name, gk))
                write_state("6-bar", "%s: %s green at %s" % (name, gk, met))
            elif r:
                why = "; ".join(str(e) for e in (r.get("errors") or [])) or "the row gave no reason"
                return ("%s landed and %s went RED at %s: %s — the new version fails the work"
                        % (name, gk, r.get("timestamp"), why[:300]))
        if not pending:
            return None
        if time.monotonic() >= deadline:
            _, name, gk = pending[0]
            return ("%s landed but %s produced no result since msa2 booted into it "
                    "(%d min)%s — the work is not proven (the 1.3.28 class)"
                    % (name, gk, max_s // 60,
                       "; last read failed: " + last_err if last_err else ""))
        time.sleep(BAR_POLL_S)


def gatus_statuses(results: int = 100) -> list:
    """Every row on the status page with its newest `results` results — Gatus pages a row's
    results, never the rows (measured 2026-11-06: 83 rows at pageSize=1 and at 100)."""
    with urllib.request.urlopen(urllib.request.Request(
            GATUS_API + "/endpoints/statuses?page=1&pageSize=%d" % results), timeout=20) as r:
        return json.loads(r.read().decode())


def red_keys(eps) -> list:
    """Pure (self-tested): the rows whose newest result failed. A row with no result yet is no
    row: a push row exists only after its first push."""
    reds = []
    for ep in eps or []:
        results = ep.get("results") or []
        if results and not results[-1].get("success"):  # results are oldest-first
            reds.append(ep.get("key") or ep.get("name", "?"))
    return reds


def gatus_red_endpoints() -> list:
    return red_keys(gatus_statuses())


def pi_round_pending(st) -> bool:
    """Pure (self-tested): round 2 has started and not concluded — a `pi_round` with a
    point and no verdict. The resume unit (every boot AND every activation) then
    `start`s the round's unit: a no-op if it is still running, a continuation if
    msa2 took it down mid-round — so this can never mis-call a live round dead
    (the [[press-resume-boot-premise]] class), and a round is idempotent by
    construction (merges already recorded are skipped; the watch just resumes)."""
    r = st.get("pi_round") if isinstance(st, dict) else None
    return bool(isinstance(r, dict) and r.get("point") and r.get("verdict") is None)


def gated_pis() -> list:
    sib = _state.get("siblings") or {}
    return pi_order([n for n, s in sib.items()
                     if s.get("round") == "pi" and s.get("outcome") == "gated"
                     and s.get("gate")])


def hand_off_pi_round():
    """Round 1's last act: start round 2 in its OWN unit (manamesh-update-pi-round).
    Round 1's verdict is already written and stands whatever happens next; a round
    that cannot even start is a red in `pi_round` and a failed unit here — the
    gated MRs stay open, named, for the next press to refresh."""
    names = gated_pis()
    if not names:
        _state["points"]["6-pi-round"] = "no aarch64 MR gated this run — no Pi round"
        _flush()
        return
    p = _sctl("start", "--no-block", PI_ROUND_UNIT)
    if p.returncode != 0:
        write_round("7-start", "could not start %s (rc=%d: %s) — the gated MRs stay "
                    "open: %s" % (PI_ROUND_UNIT, p.returncode, (p.stderr or "").strip(),
                                  ", ".join(names)), verdict="red")
        ntfy("Pi round could NOT start (%s rc=%d) — %s left gated, unmerged"
             % (PI_ROUND_UNIT, p.returncode, ", ".join(names)))
        sys.exit(1)
    _state["points"]["6-pi-round"] = "handed to %s: %s" % (PI_ROUND_UNIT, ", ".join(names))
    _flush()
    print("[update-press] 6-pi-round: %s" % _state["points"]["6-pi-round"])


def finalize_verdict(st: dict, landed: str) -> tuple:
    """Pure (self-tested): one read of msa2's own deploy state after 5.8's reboot ->
    ('applied', '') | ('quarantined', why) | ('pending', what it shows). The state files are
    the work's own witness; the pull unit's state is only context for the line."""
    if landed and st.get("quarantined") == landed:
        return ("quarantined", "msa2 QUARANTINED %s — deploy-pull rolled it back and skips "
                "it every tick; read `journalctl -u manamesh-deploy-apply`" % landed[:8])
    if landed and st.get("applied") == landed:
        return ("applied", "")
    return ("pending", "applied %s, staged %s" % ((st.get("applied") or "")[:8] or "none",
                                                 (st.get("staged") or "")[:8] or "none"))


def wait_finalize(landed: str):
    """6-finalize: msa2's deploy-pull applies the landing it rebooted into. Every
    FINALIZE_POLL_S it reads msa2's deploy state (finalize_verdict): `applied` proceeds, a
    quarantine reds at once by sha, and deploy-pull is started WITHOUT blocking whenever it is
    idle, at most once per FINALIZE_RESTART_S — so RESUME_FINALIZE_MAX_S is a bound that holds
    ([[press-one-run]] session 3; the old loop's blocking start ran as long as the apply)."""
    deadline = time.monotonic() + RESUME_FINALIZE_MAX_S
    last_start = None
    while True:
        verdict, why = finalize_verdict(local_deploy_state(), landed)
        if verdict == "applied":
            return
        if verdict == "quarantined":
            red("6-finalize", why)
        unit = parse_status(_sctl("show", "-p", "ActiveState", "-p", "Result",
                                  DEPLOY_PULL_UNIT).stdout)
        pull = "deploy-pull %s (last result %s)" % (unit.get("ActiveState") or "unread",
                                                    unit.get("Result") or "unread")
        now = time.monotonic()
        if now >= deadline:
            red("6-finalize", "msa2 did not finalize %s within %d min — %s; %s; journalctl "
                "-u manamesh-deploy-pull -u manamesh-deploy-apply"
                % (landed[:8], RESUME_FINALIZE_MAX_S // 60, why, pull))
        # Started unless it is KNOWN to be running: a start on a running unit joins its job,
        # and an unread state must not become "never started".
        if (unit.get("ActiveState") not in ("active", "activating", "deactivating", "reloading")
                and (last_start is None or now - last_start >= FINALIZE_RESTART_S)):
            p = _sctl("start", "--no-block", DEPLOY_PULL_UNIT)
            if p.returncode != 0:
                red("6-finalize", "could not start %s (rc=%d: %s)"
                    % (DEPLOY_PULL_UNIT, p.returncode, (p.stderr or "").strip()[:200]))
            last_start = now
        write_state("6-finalize", "waiting for msa2 to apply %s — %s; %s"
                    % (landed[:8], why, pull))
        time.sleep(FINALIZE_POLL_S)


def resume():
    st = load_state()
    act = resume_action(st, current_boot_id())
    if act == "live":
        print("[update-press] resume: a run of THIS boot sits at %s with no verdict — "
              "alive, or dead by its own unit (the failed-unit sweep reds that); not "
              "this tail's to judge" % st.get("point"))
        return
    if act == "noop":
        if pi_round_pending(st):
            p = _sctl("start", "--no-block", PI_ROUND_UNIT)
            print("[update-press] resume: the Pi round is in flight — (re)started %s "
                  "(rc=%d; a no-op if it was still running)" % (PI_ROUND_UNIT, p.returncode))
            return
        print("[update-press] resume: no press run parked at reboot — nothing to do")
        return
    _state.update(st)  # continue the SAME run's state file, points history intact
    hold_record()      # a run parked at 5.8 or dead in a reboot is this tail's to finish
    if act == "died":
        red(st["point"], "msa2 rebooted while the run was at %s — the run is dead; "
            "investigate before pressing again" % st["point"])
    landed = st.get("landed") or ""
    # 5.8's receipt: the safe-reboot unit's own lines from the boot this run recorded —
    # the only place they survive, since the stop unit's receipt file lives on tmpfs and
    # the pair was dropped before the sync. Read by BOOT ID, never `-b -1`: this tail
    # runs on every activation (CLAUDE.md), and "the previous boot" is this run's only
    # when nothing booted in between. Recorded on the station it belongs to (the wall
    # relays `points`) and under `reboot` for the receipt's clause.
    _state["reboot"] = safe_reboot_receipt(st.get("boot_id") or "")
    note = reboot_note(_state).strip()
    _state["points"]["5.8-reboot"] = "%s · %s" % (
        _state["points"].get("5.8-reboot") or "rebooted", note or "no receipt")
    print("[update-press] 5.8-reboot receipt: %s" % (note or "none"))
    # nas and kopia finalize by themselves, each from the poke it gives itself after its boot
    # (modules/deploy-poke.nix). This run waits on msa2 alone. It poked the estate here until
    # 2026-10-31, and that POST failed DNS on every press read: msa2's names answer at about +55 s.
    write_state("6-finalize", "msa2 back — finalizing %s" % landed[:8])
    wait_finalize(landed)
    write_state("6-pods", "waiting for pods to autostart (deliberately-off stays off)")
    if not KEEP_UP_UNITS:
        red("6-pods", "KEEP_UP_UNITS is empty — the eval-side bake broke; point 6 "
            "cannot tell the wall and the pager are back")
    deadline = time.monotonic() + RESUME_PODS_MAX_S
    while time.monotonic() < deadline:
        failed = _sctl("list-units", "--state=failed", "--plain", "--no-legend",
                       "manamesh-pod-*").stdout.strip()
        if failed:
            red("6-pods", "pod unit(s) FAILED after the reboot: %s" % failed)
        # Lane-1 containers (ADR-0080) speak container@*, not manamesh-pod-* — same
        # verdict, second dialect (the rule-4 coexistence cost, paid at the read site).
        failed_c = _sctl("list-units", "--state=failed", "--plain", "--no-legend",
                         "container@*").stdout.strip()
        if failed_c:
            red("6-pods", "lane-1 container unit(s) FAILED after the reboot: %s"
                % failed_c)
        # Both dialects here too (ADR-0080 rule 4): a container still activating must
        # hold this loop exactly as a pod does, or point 6 declares the estate up
        # while a lane-1 service is still coming back.
        starting = "".join(
            _sctl("list-units", "--state=activating", "--plain", "--no-legend",
                  g).stdout.strip()
            for g in ("manamesh-pod-*", "container@*"))
        if not starting and not kept_down(active_service_units()):
            break
        time.sleep(20)
    else:
        red("6-pods", "pods still starting after %d min" % (RESUME_PODS_MAX_S // 60))
    bars = landing_bars(_state.get("recipes"))
    if not bars:
        write_state("6-bar", "no moved service declares a landing bar", skip=True)
    if bars:
        # FRESH counts from msa2's boot into the landing (the bar's header above). Unread, it
        # falls back to now — the stricter reading, which can only hold a good landing, never
        # pass one on the previous state's result.
        booted = boot_time()
        since = booted or time.time()
        write_state("6-bar", "pods up — waiting for %s on %s" % (
            "a green since msa2 booted at %s" % datetime.fromtimestamp(
                booted, timezone.utc).strftime("%H:%M:%SZ")
            if booted else "a green from now on (this boot's start unread)",
            ", ".join("%s (%s)" % (gk, n) for _, n, gk in bars)))
        problem = wait_landing_bars(bars, since)
        if problem:
            red("6-bar", problem)
    write_state("6-gatus", "pods up — waiting for Gatus to drain green")
    deadline = time.monotonic() + RESUME_GATUS_MAX_S
    reds = ["not-yet-queried"]
    while time.monotonic() < deadline:
        # The press's note goes as soon as GitLab answers again: a delete into a GitLab still
        # booting fails fast (502) and is tried again on the next pass ([[forgepi-self-update-round-retry]]).
        clear_note(timeout=30)
        try:
            reds = gatus_red_endpoints()
        except Exception as e:  # noqa: BLE001 — the read is retried to the deadline
            reds = ["gatus-unreachable: %s" % e]
        if not reds:
            break
        write_state("6-gatus", "still red: %s" % ", ".join(sorted(map(str, reds))[:12]))
        time.sleep(30)
    if reds:
        red("6-gatus", "estate not green within %d min — still red: %s"
            % (RESUME_GATUS_MAX_S // 60, ", ".join(sorted(map(str, reds))[:12])))
    clear_note(timeout=30)
    # ADR-0101's order: nas, kopia, msa2 — the estate green — then the boxes after msa2.
    boxes_after_msa2()
    write_state("6-done", "round 1 green — x86 landed, estate green.%s %s. %s. %s. %s. %s%s%s"
                % (boxes_note(), gitlab_summary(), recipes_summary(), images_summary(),
                   sources_summary(), sibling_summary(),
                   rebase_note(_state) + forge_wait_note(_state, "4") + estate_wait_note(_state),
                   reboot_note(_state) + downloads_note(_state) + note_receipt(_state)),
                verdict="green")
    ntfy("update round 1 COMPLETE: %s activated on msa2/nas/kopia — backups taken, "
         "nas/kopia/msa2 rebooted, pods up, Gatus green.%s %s. %s. %s. %s. %s.%s%s %s%s"
         % (landed[:8], boxes_note(), gitlab_summary(), recipes_summary(), images_summary(),
            sources_summary(), sibling_summary(),
            rebase_note(_state) + forge_wait_note(_state, "4") + estate_wait_note(_state),
            reboot_note(_state) + downloads_note(_state) + note_receipt(_state),
            st.get("mr") or "",
            " Round 2 (the Pi round) starts now: %s." % ", ".join(gated_pis())
            if gated_pis() else ""))
    hand_off_pi_round()


# --- round 2: the Pi round (manamesh-update-pi-round.service, --pi-round) --------

def pi_order(names) -> list:
    """Pure (self-tested): PI_MERGE_ORDER first, anything unlisted after, sorted."""
    known = [n for n in PI_MERGE_ORDER if n in names]
    return known + sorted(set(names) - set(known))


def pi_drill_refuses(drill: str, name: str) -> bool:
    """Pure (self-tested): the Pi round's drill seam. 'pi-merge-reject' refuses
    wallpi's merge ONLY, with a named reason — the other three merge and land, the
    round ends red naming wallpi, and its MR stays open for the next press to
    refresh. The cheapest honest round-2 red: nothing aarch64 is touched that would
    not have been anyway. Arm it on the ROUND's unit (systemctl edit --runtime
    manamesh-update-pi-round), not the press's."""
    return drill == "pi-merge-reject" and name == "wallpi"


def branch_tip(token: str, base: str, project: str) -> str:
    """main's tip AFTER the merge — the rev buildpi's ls-remote and the box's own
    self-update will see. Never `squash_commit_sha`: msa2's GitLab wraps the squash
    in a merge commit, so the squash sha never tips main (the CLAUDE.md lesson)."""
    return _api("/repository/branches/main", token, base=base,
                project=project)["commit"]["id"]


def _parse_ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return None


def snapshot_problem(snap, now_s: float):
    """Pure (self-tested): why this hoststats snapshot cannot be read as the lane's
    state — or None. Absence and age are CHECK failures, reported as such; they are
    never allowed to read as 'nothing landed'."""
    if not isinstance(snap, dict):
        return "hoststats snapshot unreadable"
    at = _parse_ts(snap.get("collected_at"))
    if at is None:
        return "hoststats snapshot carries no collected_at"
    age = now_s - at
    if age > HOSTSTATS_STALE_S:
        return ("hoststats snapshot is %d min old (bound %d min) — cannot see the lane"
                % (age // 60, HOSTSTATS_STALE_S // 60))
    return None


def read_snapshot():
    try:
        with open(HOSTSTATS_FILE) as f:
            snap = json.load(f)
    except (OSError, ValueError) as e:
        return None, "hoststats snapshot unreadable: %s" % e
    return snap, snapshot_problem(snap, time.time())


def box_stage(target, pi, tip, box=None, now_s=None) -> tuple:
    """Pure (self-tested): one box's place in the lane — (stage, note) — from the
    manifest's target entry (buildpi, via hoststats `pibuilder.targets`), the box's
    own pihealth (`pis`) and the round's own record of the box (`box`: merged_at,
    stamps, booted_at_seen — the evidence `rebooting` and `reverted` need), anchored
    on the TIP round 2 merged. The ORDER of the checks is the whole point: a box
    whose current_system equals the manifest's toplevel is LANDED only if that
    toplevel was built at the tip — until the builder moves, the manifest still
    names the OLD system, which the box is of course already running (the
    false-landing trap, tested below). Past `served` the stage is derived from the
    FACTS on every read, never from the stage seen before: session 3 of
    [[pi-reboot-round]] reboots a box seconds after its switch and hoststats polls
    the Pis once a minute, so `landed` may never be observed on the way to `booted`.
      waiting-builder  the builder has not seen the tip / cannot reach its source
      building         wanted == tip, not built yet (progress text while it runs)
      built            built at the tip, msa2 has not fetched + served it yet
      downloading      served; the box is live and still on its old system
      dark             served; the box is unreachable and was NOT alive in this
                       round (its last answer predates the merge, or is more than
                       PI_BOX_WINDOW_S ago) — wallpi is off by design; deferred
      rebooting        served; the box is unreachable but answered AFTER the merge,
                       inside the window — it was here and went dark, which after a
                       landing is the reboot the round expects (ADR-0078: every
                       landing reboots); open until the window closes
      landed           served, current_system == toplevel, booted on the old one —
                       switched, not (yet) rebooted; open until the window closes
      booted           booted_system == toplevel, commit pending — tryboot-health
                       is running; the box commits or reverts by itself
      committed        booted_system == toplevel and commit_pending false — done
      reverted         the box rebooted after the merge and runs a booted system
                       that is not the toplevel, HAVING TAKEN IT: its pihealth says
                       the toplevel was tried (`tried_systems`, session 3+), or this
                       round saw it landed/booted and its booted_at has moved since
                       — tryboot's own revert of a failed trial (red)
      failed           the builder reports an error for this box
    Not caught, said plainly: a trial that dies before userspace inside the one
    relay gap after a landing the relay never saw reads as `landed` with no reboot
    seen — `tried_systems` from the box closes that hole once a Pi publishes it."""
    t = target if isinstance(target, dict) else {}
    p = pi if isinstance(pi, dict) else {}
    b = box if isinstance(box, dict) else {}
    now_s = time.time() if now_s is None else now_s
    short = str(tip or "")[:8]
    if not tip:
        return ("unmerged", "not merged")
    if not t:
        return ("waiting-builder", "no manifest entry for this box yet")
    if t.get("wanted_rev") != tip:
        if t.get("last_error"):
            return ("failed", "builder red before it saw %s: %s"
                    % (short, str(t["last_error"])[:120]))
        return ("waiting-builder", "builder has not seen %s yet (wants %s)"
                % (short, str(t.get("wanted_rev") or "?")[:8]))
    if t.get("built_rev") != tip:
        if t.get("last_error"):
            return ("failed", "builder: %s" % str(t["last_error"])[:120])
        if t.get("building"):
            return ("building", str(t.get("progress") or "building")[:120])
        if t.get("probe_error"):
            return ("waiting-builder", "builder can't reach the source: %s"
                    % str(t["probe_error"])[:100])
        return ("building", "queued at the builder")
    if not t.get("served"):
        return ("built", "built %s — awaiting msa2's fetch + serve" % short)
    top = t.get("toplevel") or ""
    name = top.rsplit("/", 1)[-1]
    mins = PI_BOX_WINDOW_S // 60
    merged = _parse_ts(b.get("merged_at"))
    if not p.get("live"):
        last = _parse_ts(p.get("fetched_at"))
        if last is not None and merged is not None and last >= merged:
            if now_s - last < PI_BOX_WINDOW_S:
                return ("rebooting", "dark since %s — answered after the merge, so this "
                        "is the reboot the round expects (bound %d min)"
                        % (p.get("fetched_at"), mins))
            return ("dark", "dark since %s — did not come back in %d min: off, or a "
                    "boot its own tryboot is handling" % (p.get("fetched_at"), mins))
        return ("dark", "served — box unreachable (last seen %s)"
                % (p.get("fetched_at") or "never"))
    booted = p.get("booted_system")
    if top and booted == top:
        via = " via tryboot" if p.get("booted_via_tryboot") else ""
        if p.get("commit_pending") is False:
            return ("committed", "booted %s%s and committed" % (name, via))
        return ("booted", "booted %s%s — commit pending%s"
                % (name, via, "" if p.get("commit_pending") else " (commit state unread)"))
    booted_at = _parse_ts(p.get("booted_at"))
    if top and booted_at is not None and merged is not None and booted_at > merged:
        tried = top in (p.get("tried_systems") or [])
        seen = b.get("booted_at_seen")
        if tried or (seen and p.get("booted_at") != seen):
            return ("reverted", "rebooted %s onto %s, not %s — %s"
                    % (p.get("booted_at"), str(booted or "?").rsplit("/", 1)[-1], name,
                       "the box says it tried it" if tried
                       else "this round saw it take it"))
    if top and p.get("current_system") == top:
        return ("landed", "switched to %s" % name)
    return ("downloading", "served — box still on %s" % str(p.get("rev") or "?")[:8])


# Stages the watch never re-reads: the box's fate is known.
PI_TERMINAL = ("committed", "failed", "reverted")


_FOLLOW_NUMBERS: dict = {}


def fmt_mib(n) -> str:
    """Pure: bytes as MiB, for a floor in a sentence."""
    return "%g MiB" % (n / (1 << 20))


def follow_numbers() -> dict:
    """manamesh-follow's own stall numbers ({stall_s, floor_bytes}), asked once — never a
    second spelling. {} when the tool cannot answer: the caller then has no floor, and says
    so."""
    if not _FOLLOW_NUMBERS:
        try:
            p = subprocess.run([FOLLOW_BIN, "--numbers"], capture_output=True, text=True,
                               timeout=30)
            got = json.loads(p.stdout)
            if isinstance(got.get("floor_bytes"), int):
                _FOLLOW_NUMBERS.update(got)
        except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
            pass
    return _FOLLOW_NUMBERS


def read_lane_counters() -> dict:
    """{label: (invocation id, bytes) | None} for each of PI_LANE_COUNTERS — a unit that
    cannot be read is None, which is no movement, never a reading of zero."""
    out = {}
    for c in PI_LANE_COUNTERS:
        try:
            p = _sctl("show", "-p", "InvocationID", "-p", c["property"], c["unit"])
            kv = dict(ln.split("=", 1) for ln in p.stdout.splitlines() if "=" in ln)
            out[c["label"]] = (kv.get("InvocationID", ""), int(kv[c["property"]]))
        except (KeyError, ValueError, OSError, subprocess.SubprocessError):
            out[c["label"]] = None
    return out


def builder_cpu(snap, boxes: dict, names) -> dict:
    """Pure (self-tested): the builder's CPU readings as lane counters — {label: (rev,
    build_cpu_s, PI_BUILD_CPU_FLOOR_S) | None} for every open box the builder is building,
    by the round's stage AND the manifest's own `building` (a box can read `building` while
    only queued at the builder), from its target's `build_cpu_s`. None = the manifest
    carries no number for it (a builder from before the field, a build's first minute, a
    counter buildpi could not read): no reading, never movement."""
    targets = ((snap or {}).get("pibuilder") or {}).get("targets") or {}
    out = {}
    for n in names:
        t = targets.get(n) if isinstance(targets.get(n), dict) else {}
        if (boxes.get(n) or {}).get("stage") != "building" or t.get("building") is not True:
            continue
        v = t.get("build_cpu_s")
        out["buildpi compiling %s" % n] = (
            (t.get("wanted_rev") or "", v, PI_BUILD_CPU_FLOOR_S)
            if isinstance(v, int) and not isinstance(v, bool) else None)
    return out


def cpu_clause(cpu: dict) -> str:
    """Pure (self-tested): the stall red's words for the builder's CPU — what a building box's
    build did, or that it could not be read. Empty when nothing is building."""
    if not cpu:
        return ""
    read = sorted(k for k, v in cpu.items() if v is not None)
    unread = sorted(k for k, v in cpu.items() if v is None)
    return "".join([
        ", no build CPU past %d s (%s)" % (PI_BUILD_CPU_FLOOR_S, ", ".join(read)) if read else "",
        ", the build's CPU unread (%s: no build_cpu_s in buildpi's manifest)"
        % ", ".join(unread) if unread else ""])


def lane_step(fol: dict, sig, counters: dict, problem, floor, now_s: float) -> list:
    """Pure (self-tested): one tick of the round's progress reading; returns what moved
    (empty when nothing did) and stamps `fol["moved_at"]`. `sig` is the open boxes' stages
    with the builder's progress text; `counters` is read_lane_counters()'s plus
    builder_cpu()'s, whose readings carry their own floor as a third element (every other
    counter's is `floor`). What the round cannot see never moves it: a snapshot `problem`
    freezes the stage reading, an unread counter is no reading, and a counter without a
    floor never counts. A counter that restarted (a new invocation of the fetch, a build
    begun again) counts from zero."""
    moved = []
    fol.setdefault("moved_at", now_s)
    if problem is None:
        if "sig" in fol and sig != fol["sig"]:
            moved.append("stage")
        fol["sig"] = sig
    base = fol.setdefault("base", {})
    for label, cur in sorted((counters or {}).items()):
        own = cur[2] if cur is not None and len(cur) > 2 else floor
        if cur is None or not own:
            continue
        inv, val = cur[0], cur[1]
        if label not in base:
            base[label] = (inv, val)
            continue
        same = base[label][0] == inv and val >= base[label][1]
        ref = base[label][1] if same else 0
        if val - ref >= own:
            moved.append(label)
            base[label] = (inv, val)
        elif not same:
            base[label] = (inv, 0)
    if moved:
        fol["moved_at"] = now_s
    return moved


def round_step(boxes: dict, names, snap, problem, now_s: float) -> list:
    """Pure (self-tested): one tick of the lane watch. Re-derives every non-terminal
    box's stage from this snapshot, stamps transitions, records the evidence later
    stages need (`landed_at`, `booted_at_seen`, `reboot_promised` — the box's own
    `self_reboot` fact, read at its landing) and closes the per-box window: a box
    `landed` or `booted` for PI_BOX_WINDOW_S gets `window_closed` and is no longer
    waited for (the verdict names why). Returns the names still WAITABLE — worth
    another tick. A `problem` (stale or unreadable snapshot) freezes everything:
    nothing was learned, so no stage moves and no window closes on a box nobody
    could see; every non-terminal box stays waitable so the loop keeps looking.
    `dark` is never waitable (deferred: the lane lands it when it wakes)."""
    pb = (snap or {}).get("pibuilder") or {}
    targets, pis = pb.get("targets") or {}, (snap or {}).get("pis") or {}
    stamp = (datetime.fromtimestamp(now_s, timezone.utc)
             .isoformat(timespec="seconds").replace("+00:00", "Z"))
    waitable = []
    for n in names:
        b = boxes[n]
        if b["stage"] in PI_TERMINAL:
            continue
        if problem:
            b["note"] = problem  # the stage is what it was: nothing was learned
            waitable.append(n)
            continue
        p = pis.get(n) if isinstance(pis.get(n), dict) else {}
        stage, note = box_stage(targets.get(n), p, b.get("tip"), b, now_s)
        if stage != b["stage"]:
            b.setdefault("stamps", {})[stage] = stamp
            b.pop("window_closed", None)
        b["stage"], b["note"] = stage, note
        if stage == "landed":
            b.setdefault("landed_at", stamp)
            b["reboot_promised"] = bool(p.get("self_reboot"))
        if stage in ("landed", "booted") and not b.get("booted_at_seen"):
            b["booted_at_seen"] = p.get("booted_at")
        if stage in PI_TERMINAL or stage == "dark":
            continue
        if stage in ("landed", "booted"):
            opened = _parse_ts((b.get("stamps") or {}).get(stage))
            if opened is not None and now_s - opened >= PI_BOX_WINDOW_S:
                b.setdefault("window_closed", stamp)
                continue
        waitable.append(n)
    return waitable


def round_verdict(boxes: dict) -> tuple:
    """Pure (self-tested): ('green'|'red', summary). green = every box COMMITTED,
    LANDED with no reboot seen (green by name until the box itself promises a
    reboot — `self_reboot` in its pihealth, then it is a fault) or DARK (deferred:
    the lane lands a dark box when it wakes — wallpi is switched off by design, and
    a round that reds msa2 for that would be the standing false alarm hoststats'
    relay already refuses). red = any box failed, reverted, booted but never
    committed, still mid-lane at the bound, or unobservable — each named with its
    stage and reason."""
    parts, bad = [], False
    for n in pi_order(list(boxes)):
        b = boxes[n] or {}
        st = b.get("stage")
        if st == "committed":
            parts.append("%s committed %s" % (n, (b.get("stamps") or {}).get("committed") or ""))
        elif st == "landed" and not b.get("reboot_promised"):
            parts.append("%s landed %s (no reboot seen)" % (n, b.get("landed_at") or ""))
        elif st == "landed":
            bad = True
            parts.append("%s landed %s but never rebooted — its self-reboot is built"
                         % (n, b.get("landed_at") or ""))
        elif st == "dark":
            parts.append("%s deferred (%s)" % (n, b.get("note") or "dark"))
        elif st == "booted":
            bad = True
            parts.append("%s booted, never committed — %s" % (n, b.get("note") or ""))
        else:
            bad = True
            parts.append("%s %s — %s" % (n, st or "?", b.get("note") or ""))
    return ("red" if bad else "green", "; ".join(parts))


def pi_round():
    """Round 2 (point 7): merge the gated aarch64 MRs — forge-restarter last — and
    watch the lane to a verdict of its own. Every exit is named in `pi_round`
    (the which-exit rule), per box."""
    global MODE
    MODE = "pi-round"
    st = load_state()
    if not st:
        sys.exit("update-press --pi-round: no state file — nothing was handed off")
    _state.update(st)
    hold_record()
    sib = _state.get("siblings") or {}
    names = pi_order([n for n, s in sib.items()
                      if s.get("round") == "pi" and s.get("gate")
                      and s.get("outcome") in ("gated", "merged")])
    r = _state.get("pi_round")
    resumed = isinstance(r, dict) and bool(r.get("point"))
    if resumed and r.get("verdict") is not None:
        print("[update-press] pi-round: already concluded (%s) — nothing to do"
              % r["verdict"])
        return
    if not names:
        write_round("7-pi-done", "no aarch64 MR gated this run — nothing to land",
                    verdict="green")
        return
    if PRESS_DRILL and PRESS_DRILL not in KNOWN_DRILLS:
        red("7-config", "unknown PRESS_DRILL %r (known: %s) — refusing the round; "
            "remove the runtime drop-in" % (PRESS_DRILL, ", ".join(sorted(KNOWN_DRILLS))))
    if resumed:
        r.setdefault("points", {})["resumed"] = (
            "unit (re)started %s — continuing the same round" % _now())
        _flush()
    boxes = _state["pi_round"]["boxes"] if resumed else {}
    for n in names:
        boxes.setdefault(n, {"stage": "gated", "note": sib[n].get("mr") or "",
                             "tip": sib[n].get("landed")})
    if not resumed:
        write_round("7-pi-merge", "merging %s — the forge-restarter last"
                    % ", ".join(names))
        _state["pi_round"]["boxes"] = boxes
    if PRESS_DRILL:
        # Per-drill wording: only `pi-merge-reject`'s exit is in this unit, and a round
        # that announces "a deliberate red proof" for a drill it will never take is a
        # receipt lying about its own run (fixed 2026-09-05 with the vendor-hold seam).
        note = drill_note(PRESS_DRILL, MODE)
        write_round("7-pi-merge", "DRILL ARMED: %s" % note)
        ntfy("Pi round: DRILL ARMED — %s." % note)

    for name in names:
        s, b = sib[name], boxes[name]
        if s.get("outcome") == "merged" and s.get("landed"):
            b["tip"] = s["landed"]
            if b.get("stage") == "gated":
                b["stage"] = "merged"
            continue  # merged before a restart — the watch resumes below
        g = s["gate"]
        fail, token, tip = None, "", ""
        try:
            token = open(g["token_file"]).read().strip()
        except OSError as e:
            fail = "token unreadable: %s" % e
        if not fail and pi_drill_refuses(PRESS_DRILL, name):
            fail = "DRILL pi-merge-reject: refusing this merge on purpose (the MR stays open)"
        if not fail:
            try:
                mr = _api("/merge_requests/%d" % g["iid"], token, base=g["api"],
                          project=g["project"])
                if mr.get("state") != "opened":
                    fail = ("MR is %s, expected opened — not merging (%s)"
                            % (mr.get("state"), mr.get("web_url")))
                else:
                    verdict, info = gate_verdict(mr, g["head"])
                    if verdict != "green":
                        fail = ("gate no longer green at %s (%s) — not merging"
                                % (g["head"][:8], info))
            except Exception as e:  # noqa: BLE001 — the box fails by name, the round goes on
                fail = "gate re-check failed: %s" % e
        if not fail:
            try:
                merge(token, g["iid"], g["head"], g["title"], base=g["api"],
                      project=g["project"], marker=False, point="7-pi-merge", name=name,
                      regate=lambda nh, _g={"iid": g["iid"], "token": token,
                                            "base": g["api"], "project": g["project"],
                                            "name": name}: regate_one(_g, nh,
                                                                      "7-pi-merge"))
                tip = branch_tip(token, g["api"], g["project"])
            except Exception as e:  # noqa: BLE001 — same: named per box
                fail = "merge failed: %s" % e
        if fail:
            b.update(stage="failed", note=fail, failed_at=_now())
            s["detail"] = fail
            write_round("7-pi-merge", "%s FAILED — %s" % (name, fail))
            continue
        s["outcome"], s["landed"] = "merged", tip
        b.update(stage="merged", tip=tip, merged_at=_now(),
                 note="merged; tip %s" % tip[:8])
        write_round("7-pi-merge", "%s merged — tip %s; the lane takes it from here"
                    % (name, tip[:8]))

    merged = [n for n in names if boxes[n]["stage"] != "failed"]
    if merged and not resumed:
        ntfy("Pi round: merged %s — following the lane to a verdict (stalled after %d min "
             "with nothing moving, ceiling %d min)"
             % (", ".join(merged), PI_STALL_S // 60, PI_ROUND_MAX_S // 60))
    ceiling = (_parse_ts(_state["pi_round"].get("started")) or time.time()) + PI_ROUND_MAX_S
    floor = follow_numbers().get("floor_bytes")
    fol: dict = {}
    ended = None
    while merged:
        snap, problem = read_snapshot()
        now_s = time.time()
        waitable = round_step(boxes, merged, snap, problem, now_s)
        open_ = [n for n in merged if boxes[n]["stage"] not in PI_TERMINAL]
        if not open_ or (not waitable and not problem):
            break  # everything observable concluded: dark boxes deferred, windows closed by name
        sig = tuple((n, boxes[n]["stage"],
                     boxes[n].get("note") if boxes[n]["stage"] == "building" else "")
                    for n in open_)
        cpu = builder_cpu(snap, boxes, open_)
        lane_step(fol, sig, {**read_lane_counters(), **cpu}, problem, floor, now_s)
        if now_s - fol["moved_at"] >= PI_STALL_S:
            lanes = ", ".join(c["label"] for c in PI_LANE_COUNTERS) or "no counter declared"
            ended = ("STALLED: nothing in the lane moved for %d min — no stage change, no "
                     "builder progress%s, and %s%s"
                     % (PI_STALL_S // 60, cpu_clause(cpu),
                        "no counter past %s (%s)" % (fmt_mib(floor), lanes) if floor
                        else "no counter read (manamesh-follow gave no floor)",
                        "; the round could not see the lane: %s" % problem if problem else ""))
            break
        if now_s >= ceiling:
            ended = ("the %d-min ceiling reached, the lane last moved %d min ago"
                     % (PI_ROUND_MAX_S // 60, (now_s - fol["moved_at"]) // 60))
            break
        line = " · ".join("%s %s" % (n, boxes[n]["stage"]) for n in names)
        pb = (snap or {}).get("pibuilder") or {}
        if problem:
            line += " — " + problem
        elif pb.get("live") is False:
            line += " — manifest cached (buildpi unreachable since %s)" % pb.get("fetched_at")
        compiling = ["%s %d CPU-min" % (k.rsplit(" ", 1)[-1], v[1] // 60)
                     for k, v in sorted(cpu.items()) if v is not None]
        if compiling:
            line += " — buildpi compiling %s" % ", ".join(compiling)
        if now_s - fol["moved_at"] >= 5 * 60:
            line += " — nothing moved for %d min (stalled at %d)" % (
                (now_s - fol["moved_at"]) // 60, PI_STALL_S // 60)
        write_round("7-pi-lane", line)
        time.sleep(PI_ROUND_POLL_S)

    verdict, summary = round_verdict(boxes)
    if ended:
        summary += " (%s)" % ended
    summary += forge_wait_note(_state, "7")
    if verdict == "green":
        write_round("7-pi-done", "Pi round green — %s" % summary, verdict="green")
        ntfy("Pi round COMPLETE: %s" % summary)
        return
    red("7-pi-done", summary)


# --- self-test -------------------------------------------------------------------

def _self_test():
    """Prove the teeth on every run — a press job's dangerous state is a silent no-op
    (the flake-lock mold's rule, kept verbatim in spirit)."""
    fails = []
    ran = {"n": 0}  # counted, never hardcoded — a stale total is its own silent lie
    globals()["SELF_TEST"] = True   # _press's finally clears it, whatever happens
    # Compared as TEXT at the end: a saved dict shares its nested objects with the live one,
    # so a check against it cannot see a leak into them ([[press-crash-overwrites-record]]).
    state_at_start = json.dumps(_state, sort_keys=True)

    def check(name, got, want):
        ran["n"] += 1
        if got != want:
            fails.append("%s\n      got:  %r\n      want: %r" % (name, got, want))

    seeded = ("warning: updating lock file:\n"
              "• Updated input 'nixpkgs':\n    'github:NixOS/nixpkgs/aaa' (2026-08-07)\n"
              "  → 'github:NixOS/nixpkgs/bbb' (2026-08-14)\n"
              "• Updated input 'sops-nix':\n    'github:Mic92/sops-nix/ccc' (2026-07-04)\n")
    check("title_for(two inputs)", title_for(seeded),
          "press: flake.lock — nixpkgs, sops-nix")
    check("title_for(no inputs)", title_for("nothing moved"),
          "press: flake.lock — refresh")
    check("press_title: the lock moved → its inputs", press_title(True, seeded),
          "press: flake.lock — nixpkgs, sops-nix")
    check("press_title: recipes only → the bare base, never 'flake.lock — refresh'",
          press_title(False, "nothing moved"), "press")
    _saved_title_state = (_state.get("recipes"), _state.get("netbird"), _state.get("gitlab"))
    _state["recipes"] = {"m": {"name": "nginx", "outcome": "moved"}}
    _state["netbird"], _state["gitlab"] = None, None
    check("mr_title: recipes only → 'press: recipes: …', the word once",
          mr_title(False, "nothing moved"), "press: recipes: nginx")
    check("mr_title: the lock moved → its inputs, then the recipes",
          mr_title(True, seeded), "press: flake.lock — nixpkgs, sops-nix; recipes: nginx")
    _state["netbird"] = {"outcome": "hop", "current": "0.77.0", "target": "0.77.1"}
    check("mr_title: the sidecar first, then the recipes",
          mr_title(False, "nothing moved"), "press: sidecar 0.77.0 → 0.77.1; recipes: nginx")
    _state["recipes"], _state["netbird"], _state["gitlab"] = _saved_title_state

    # The kernels a press moves (ADR-0097): only what moved, a new line said plainly, a read that
    # failed said too, and the title's other clauses after it.
    _saved_kernels = _state.pop("kernels", None)
    check("kernels: no read at all → no clause", kernel_title_suffix(), "")
    _state["kernels"] = None
    check("kernels: nixpkgs did not move → no clause", kernel_title_suffix(), "")
    _state["kernels"] = {"old": {"latest": "7.3", "default": "6.18.59"},
                         "new": {"latest": "7.3.1", "default": "6.18.60"}}
    check("kernels: both moved inside their lines", kernel_title_suffix(),
          "; kernels: latest 7.3 → 7.3.1, default 6.18.59 → 6.18.60")
    check("kernels: after the base, before the rest",
          mr_title(True, seeded).split(";")[1], " kernels: latest 7.3 → 7.3.1, default 6.18.59 → 6.18.60")
    _state["kernels"] = {"old": {"latest": "7.3.2", "default": "6.18.60"},
                         "new": {"latest": "7.4", "default": "6.18.60"}}
    check("kernels: a new line is said, and what did not move is not", kernel_title_suffix(),
          "; kernels: latest 7.3.2 → 7.4 (new line)")
    _state["kernels"] = {"old": {"latest": "7.3", "default": "6.18.60"},
                         "new": {"latest": "7.3", "default": "6.18.60"}}
    check("kernels: nixpkgs moved and the kernels did not → no clause", kernel_title_suffix(), "")
    _state["kernels"] = {"unread": "ValueError: nix eval rc=1"}
    check("kernels: a read that failed is said, never silence", kernel_title_suffix(),
          "; kernels unread")
    del _state["kernels"]
    if _saved_kernels is not None:
        _state["kernels"] = _saved_kernels
    _lock = {"root": "root", "nodes": {"root": {"inputs": {"nixpkgs": "nixpkgs_2"}},
                                       "nixpkgs_2": {"locked": {"rev": "abc"}}}}
    check("nixpkgs_rev: follows the root's name for the input", nixpkgs_rev(_lock), "abc")
    with tempfile.TemporaryDirectory() as _d:
        check("read_kernel_moves: a directory that is no repo is unread, and does not raise",
              set(read_kernel_moves(_d) or {}), {"unread"})

    def vlock(v_ref, e_ref, follows=False, vendor=True):
        inputs = {"nixpkgs": "nixpkgs_2"}
        if vendor:
            inputs["nixos-raspberrypi"] = "nixos-raspberrypi"
        return {"root": "root", "nodes": {
            "root": {"inputs": inputs},
            "nixpkgs_2": {"original": {"ref": e_ref}},
            "nixos-raspberrypi": {"inputs": {"nixpkgs": ["nixpkgs"] if follows else "nixpkgs"}},
            "nixpkgs": {"original": {"ref": v_ref} if v_ref else {}}}}
    check("vendor guard: same release → open the MR",
          vendor_release_mismatch(vlock("nixos-26.05", "nixos-26.05")), None)
    check("vendor guard: release mismatch → held by name",
          "release-branch mismatch" in (vendor_release_mismatch(vlock("nixos-26.11", "nixos-26.05")) or ""), True)
    check("vendor guard: unreadable ref → held, never a pass",
          "unreadable" in (vendor_release_mismatch(vlock(None, "nixos-26.05")) or ""), True)
    check("vendor guard: vendor follows the estate → aligned by construction",
          vendor_release_mismatch(vlock("x", "nixos-26.05", follows=True)), None)
    check("vendor guard: no vendor input (watchpi, nixci) → nothing to align",
          vendor_release_mismatch(vlock("x", "y", vendor=False)), None)
    check("vendor guard: unreadable lock → held",
          "unreadable" in (vendor_release_mismatch({}) or ""), True)

    # The vendor-hold drill seam ([[press-vendor-hold-drill]]): the seam changes the
    # guard's INPUT and the guard writes the verdict, so these checks assert the pair.
    # `aligned` is wallpi's real shape, read off the live lock 2026-09-05: the vendor's
    # own nixpkgs is a distinct node from the estate's and both sit on nixos-26.05.
    aligned = vlock("nixos-26.05", "nixos-26.05")
    check("drill: no drill leaves the lock alone",
          vendor_drill_lock("", "wallpi", aligned), (aligned, "off"))
    check("drill: vendor-hold does not touch another sibling",
          vendor_drill_lock("vendor-hold", "forgepi", aligned), (aligned, "off"))
    check("drill: the ladder's drill does not leak into the resolve",
          vendor_drill_lock("wave-reject", "wallpi", aligned), (aligned, "off"))
    _drilled, _st = vendor_drill_lock("vendor-hold", "wallpi", aligned)
    check("drill: vendor-hold applies to its one named sibling", _st, "applied")
    check("drill: the REAL guard produces the hold, not the seam",
          "release-branch mismatch" in (vendor_release_mismatch(_drilled) or ""), True)
    check("drill: the hold says on its face that it was armed",
          "-drill" in (vendor_release_mismatch(_drilled) or ""), True)
    # The pair that makes the drill a proof: the same lock, undrilled, is a PASS. If
    # this ever failed, the drill would be riding a hold that was already there.
    check("drill: the same lock without the drill opens the MR",
          vendor_release_mismatch(aligned), None)
    check("drill: the caller's lock is never mutated",
          aligned["nodes"]["nixpkgs"]["original"]["ref"], "nixos-26.05")
    # The third verdict, and the reason it exists: a drill that cannot apply must be
    # visible, never a quiet no-op that reads as a pass.
    check("drill: no vendor input → unavailable, never a silent pass",
          vendor_drill_lock("vendor-hold", "wallpi", vlock("x", "y", vendor=False))[1],
          "unavailable")
    check("drill: a vendor that follows the estate → unavailable (the guard exits first)",
          vendor_drill_lock("vendor-hold", "wallpi",
                            vlock("x", "nixos-26.05", follows=True))[1], "unavailable")
    check("drill: an unreadable lock → unavailable",
          vendor_drill_lock("vendor-hold", "wallpi", {})[1], "unavailable")

    # estate-lib in step ([[press-runs-itself]] #35): the lock's shape is manamesh's own,
    # read off its flake.lock 2026-10-28 — a files-only git input, `original` naming the URL.
    forge_el = "https://forge.manamesh.org/architecture/estate-lib"
    copy_el = "https://gitlab.manamesh.org/architecture/estate-lib"

    def ellock(rev="d2eb58cc0000", nar="sha256-ZrLJLjjS1xvBn3Q9", url=forge_el, has=True):
        inputs = {"nixpkgs": "nixpkgs"}
        if has:
            inputs[ESTATE_LIB] = ESTATE_LIB
        return {"root": "root", "nodes": {
            "root": {"inputs": inputs}, "nixpkgs": {},
            ESTATE_LIB: {"flake": False,
                         "locked": {"narHash": nar, "ref": "main", "rev": rev,
                                    "type": "git", "url": url},
                         "original": {"ref": "main", "type": "git", "url": url}}}}
    _pf, _pc = estate_lib_pin(ellock())[1], estate_lib_pin(ellock(url=copy_el))[1]
    check("estate-lib pin: a lock that imports it → its commit, content and source",
          estate_lib_pin(ellock()), ("pinned", {"rev": "d2eb58cc0000", "narHash": "sha256-ZrLJLjjS1xvBn3Q9",
                                                 "url": forge_el, "ref": "main"}))
    check("estate-lib pin: a repo with no such input → absent, not a repo that imports it",
          estate_lib_pin(ellock(has=False)), ("absent", None))
    check("estate-lib pin: an unreadable lock → unread, never absent",
          estate_lib_pin({}), ("unread", None))
    _norev = ellock()
    del _norev["nodes"][ESTATE_LIB]["locked"]["rev"]
    check("estate-lib pin: a node without its commit → unread", estate_lib_pin(_norev)[0], "unread")
    check("estate-lib step: the copy on the same commit → same", estate_lib_step(_pc, _pf), "same")
    check("estate-lib step: the copy behind → trails (wait for its mirror)",
          estate_lib_step(estate_lib_pin(ellock(rev="aaaa1111", url=copy_el))[1], _pf), "trails")
    check("estate-lib step: the forge itself on another commit → moved during the press",
          estate_lib_step(estate_lib_pin(ellock(rev="bbbb2222"))[1], _pf), "moved")
    check("estate-lib step: one commit, other content → differs (a copy that is not its source)",
          estate_lib_step(estate_lib_pin(ellock(nar="sha256-other", url=copy_el))[1], _pf), "differs")
    check("estate-lib verdict: every repo on one commit → proceed",
          estate_lib_verdict({"manamesh": ("pinned", _pf), "nixci": ("pinned", _pc),
                              "wallpi": ("pinned", _pf)}), None)
    check("estate-lib verdict: a repo without the input is no disagreement",
          estate_lib_verdict({"manamesh": ("pinned", _pf), "probepi": ("absent", None)}), None)
    _el_diff = estate_lib_verdict({"manamesh": ("pinned", _pf),
                                   "forgepi": estate_lib_pin(ellock(rev="aaaa1111", url=copy_el))})
    check("estate-lib verdict: two commits → refused, each repo's pin named",
          bool(_el_diff and "different commits" in _el_diff and "forgepi aaaa1111" in _el_diff
               and "manamesh d2eb58cc" in _el_diff), True)
    check("estate-lib verdict: one commit with two contents → refused",
          "different commits" in (estate_lib_verdict({
              "manamesh": ("pinned", _pf),
              "nixci": estate_lib_pin(ellock(nar="sha256-other", url=copy_el))}) or ""), True)
    check("estate-lib verdict: a lock the press could not read → refused, never skipped",
          "could not be read" in (estate_lib_verdict({"manamesh": ("pinned", _pf),
                                                      "nixci": ("unread", None)}) or ""), True)

    # The point-0 gate's wording — per drill, and honest about which unit takes it.
    check("drill_note: nothing armed says nothing", drill_note("", "press"), "")
    check("drill_note: the press names its own point",
          drill_note("vendor-hold", "press").startswith("vendor-hold at 2-resolve —"), True)
    check("drill: vendor-hold's line never promises a red",
          "RED" in drill_note("vendor-hold", "press"), False)
    check("drill: wave-reject's line does promise one",
          "STOPS RED" in drill_note("wave-reject", "press"), True)
    check("drill_note: a round announcing the press's drill says it takes it nowhere",
          "proceeds normally" in drill_note("wave-reject", "pi-round"), True)
    check("drill_note: the round names pi-merge-reject as its own",
          "proceeds normally" in drill_note("pi-merge-reject", "pi-round"), False)
    check("drill_note: an unknown name is a line, never a crash",
          drill_note("typo", "press"), "typo is not a known drill")
    # Every drill in the table is announceable and routed — a fourth drill added to one
    # dict and not the other would announce a KeyError at point 0.
    check("drill: every known drill names the unit that takes it",
          sorted(DRILL_MODE), sorted(KNOWN_DRILLS))

    class _FakeErr(urllib.error.HTTPError):
        def __init__(self, code=400, body=b"Branch not found"):
            super().__init__("u", code, "err", {}, None)
            self._body = body
        def read(self):
            return self._body

    real_urlopen, buf = urllib.request.urlopen, io.StringIO()
    urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(_FakeErr())
    raised = False
    try:
        err = sys.stderr
        sys.stderr = buf
        try:
            _api("/merge_requests", "tok", data={}, method="POST")
        finally:
            sys.stderr = err
    except urllib.error.HTTPError:
        raised = True
    finally:
        urllib.request.urlopen = real_urlopen
    check("_api re-raises HTTPError", raised, True)
    check("_api surfaces the response body", "Branch not found" in buf.getvalue(), True)
    boot = (b"<!DOCTYPE html>\n<html>\n<head>\n  <meta content=\"width=device-width, "
            b"initial-scale=1\" name=\"viewport\">\n  <title>Waiting for GitLab to boot"
            b"</title>\n  <style>\n" + b"    body {\n    }\n" * 60)
    buf = io.StringIO()
    urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(_FakeErr(502, boot))
    try:
        err, sys.stderr = sys.stderr, buf
        try:
            _api("/merge_requests/42", "tok")
        except urllib.error.HTTPError as e:
            kept = e.forge_body
        finally:
            sys.stderr = err
    finally:
        urllib.request.urlopen = real_urlopen
    check("_api: a booting GitLab's HTML page is ONE journal line, its title kept",
          (buf.getvalue().count("\n"), "Waiting for GitLab to boot" in buf.getvalue()),
          (1, True))
    check("_api: the exception still carries the body for a red", kept, boot.decode()[:800])

    # 401 on MR create is not retried. ⚠ The stub must let the "already open?" GET
    # succeed and fail only the POST — a stub that throws on every call never reaches
    # the retry loop and passes whether the retry is right or wrong (measured on the
    # mold's first version).
    posts = {"n": 0}

    class _Empty:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return b"[]"

    def _stub(req, *a, **k):
        if req.get_method() == "POST":
            posts["n"] += 1
            raise _FakeErr(401, b"401 Unauthorized")
        return _Empty()

    urllib.request.urlopen = _stub
    try:
        err = sys.stderr
        sys.stderr = io.StringIO()
        try:
            open_or_refresh_mr("tok", "t", "b")
        except urllib.error.HTTPError:
            pass
        finally:
            sys.stderr = err
    finally:
        urllib.request.urlopen = real_urlopen
    check("401 is not retried (exactly one POST)", posts["n"], 1)

    # [[press-mr-title-length]]: GitLab refuses a title over TITLE_MAX with 400. The
    # 2026-09-23 press's own shape — four inputs, gitlab, the sidecar, 13 recipes and one
    # image group — composed whole to 305 characters, which the forge refused four times
    # before the run CRASHED at 2-resolve.
    saved_big = json.dumps(_state)
    nine_day = "".join("• Updated input '%s':\n" % n
                       for n in ("disko", "nixpkgs", "nixpkgs-unstable", "sops-nix"))
    _state["gitlab"] = {"outcome": "hop", "moves": {"msa2": True, "forge": True},
                        "current": "19.3.2", "target": "19.4.1"}
    _state["netbird"] = {"outcome": "hop", "current": "0.78.1", "target": "0.79.0"}
    _state["recipes"] = {"%02d" % i: {"name": n, "outcome": "moved"} for i, n in enumerate((
        "factorio", "foundryvtt", "kestra-exec", "manyfold-solo", "synapse",
        "mautrix-whatsapp", "nextcloud-base", "ytptube", "nginx", "postgres-alpine",
        "postgres", "redis-alpine", "redis"))}
    _state["images"] = {"py": {"name": "python:3.12-alpine", "outcome": "moved"}}
    _state["sources"] = {}
    whole = (press_title(True, nine_day) + gitlab_title_suffix() + recipes_title_suffix()
             + images_title_suffix() + sources_title_suffix())
    check("title: the 2026-09-23 fixture composes the 305 characters GitLab refused",
          len(whole), 305)
    check("title: past TITLE_MAX the lists are counted, the rest kept",
          mr_title(True, nine_day),
          "press: flake.lock — disko, nixpkgs, nixpkgs-unstable, sops-nix; gitlab 19.3.2 → "
          "19.4.1; sidecar 0.78.1 → 0.79.0; recipes: 13 moved; images: python:3.12-alpine")
    _state.clear()
    _state.update(json.loads(saved_big))
    check("fit_title: a title GitLab would refuse is cut to TITLE_MAX with '…'",
          (len(fit_title("x" * 300)), fit_title("x" * 300)[-1], fit_title("short")),
          (TITLE_MAX, "…", "short"))

    # The door itself: every create and refresh is fitted, and a 400 GitLab keeps giving
    # reds 2-resolve in GitLab's words. ⚠ As above, the stub fails only the MR write: the
    # "already open?" GET and the red's ntfy must succeed, or the branch is never reached.
    class _Resp:
        def __init__(self, payload):
            self.payload = payload
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return json.dumps(self.payload).encode()

    refused = b'{"message":{"title":["is too long (maximum is 255 characters)"]}}'
    door = {"posts": 0, "puts": 0, "title": None, "open": [], "refuse": False}

    def _door(req, *a, **k):
        if "/merge_requests" not in req.full_url:
            return _Resp({})                                   # the red's ntfy
        if req.get_method() == "GET":
            return _Resp(door["open"])
        door["title"] = json.loads(req.data.decode()).get("title")
        door["puts" if req.get_method() == "PUT" else "posts"] += 1
        if door["refuse"]:
            raise _FakeErr(400, refused)
        return _Resp({"iid": 5, "web_url": "u"})

    real_sleep, saved_door, err = time.sleep, json.dumps(_state), sys.stderr
    urllib.request.urlopen, time.sleep, sys.stderr = _door, (lambda s: None), io.StringIO()
    try:
        open_or_refresh_mr("tok", "y" * 300, "b")
        check("door: a create is fitted to TITLE_MAX before it is sent",
              len(door["title"]), TITLE_MAX)
        door["refuse"] = True
        try:
            open_or_refresh_mr("tok", "t", "b")
            out = "no exit"
        except SystemExit:
            out = _state.get("detail", "")
        except urllib.error.HTTPError as e:   # the 2026-09-23 shape: the refusal escapes
            out = "CRASH: unhandled HTTP %d" % e.code
        check("door: a create GitLab keeps refusing reds 2-resolve in its words, never a CRASH",
              (door["posts"], _state.get("point"), _state.get("verdict"),
               "is too long" in out and PROJECT in out), (5, "2-resolve", "red", True))
        door["open"] = [{"iid": 9, "web_url": "u9"}]
        try:
            open_or_refresh_mr("tok", "t", "b")
            out = "no exit"
        except SystemExit:
            out = _state.get("detail", "")
        except urllib.error.HTTPError as e:
            out = "CRASH: unhandled HTTP %d" % e.code
        check("door: a refresh GitLab refuses reds 2-resolve by name",
              (door["puts"], "refresh of !9" in out and "is too long" in out), (1, True))
    finally:
        urllib.request.urlopen, time.sleep, sys.stderr = real_urlopen, real_sleep, err
        _state.clear()
        _state.update(json.loads(saved_door))

    # The merge is sha-pinned + squash — the race-safety this job exists to keep.
    sent = {}

    class _Body:
        def __init__(self, payload):
            self.payload = payload
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return json.dumps(self.payload).encode()

    def _capture(req, *a, **k):
        if req.get_method() == "PUT":
            sent.update(json.loads(req.data.decode()))
        return _Body({"iid": 7, "squash_commit_sha": "s" * 40})

    urllib.request.urlopen = _capture
    try:
        merge("tok", 7, "h" * 40, "press: flake.lock — nixpkgs")
    finally:
        urllib.request.urlopen = real_urlopen
    check("merge is sha-pinned", sent.get("sha"), "h" * 40)
    check("merge squashes", sent.get("squash"), True)
    # The marker must be its OWN LINE — deploy-pull matches with grep -qFx, so a
    # marker glued to other text would silently live-switch the landing mid-backup.
    check("squash message carries the marker as its own line",
          PRESS_MARKER in sent.get("squash_commit_message", "").splitlines(), True)

    # The sibling merge must NOT carry the stage-only marker (nothing reads it in a
    # sibling repo — a marker there would claim a staging that never happens), and it
    # must hit the SIBLING's GitLab, not the forge (two GitLabs exist).
    sent.clear()
    urls = []

    def _capture2(req, *a, **k):
        urls.append(req.full_url)
        if req.get_method() == "PUT":
            sent.update(json.loads(req.data.decode()))
        return _Body({"iid": 3, "squash_commit_sha": "q" * 40})

    urllib.request.urlopen = _capture2
    try:
        merge("tok", 3, "h" * 40, "press: flake.lock — nixpkgs",
              base="https://gitlab.manamesh.org", project="manamesh/nixci",
              marker=False)
    finally:
        urllib.request.urlopen = real_urlopen
    check("sibling merge carries NO marker",
          PRESS_MARKER in sent.get("squash_commit_message", ""), False)
    check("sibling merge still sha-pinned + squashed",
          (sent.get("sha"), sent.get("squash")), ("h" * 40, True))
    check("sibling calls hit the sibling's OWN GitLab",
          all(u.startswith("https://gitlab.manamesh.org/api/v4/projects/"
                           "manamesh%2Fnixci/") for u in urls) and len(urls) == 2,
          True)

    # The sibling lane router (ADR-0078; the probe lane and its classifier died
    # with the last Pi cutover 2026-08-22 — nothing builds on-box anymore).
    check("lane: prebuilt", sibling_lane({"lane": "prebuilt"}), "prebuilt")
    check("lane: default is plain", sibling_lane({}), "plain")

    # The crash floor (which-exit rule): an unhandled exception must still name
    # its exit in the state file — never a frozen in-progress line.
    check("crash: last traceback line survives",
          crash_detail("Traceback (most recent call last):\n  File x\n"
                       "ValueError: boom\n"), "unhandled: ValueError: boom")
    check("crash: empty traceback still names the exit",
          crash_detail(""), "unhandled: unknown")
    check("crash: a crashed run does not re-scream through resume",
          resume_action({"point": "CRASH", "verdict": "red"}), "noop")
    check("lane: a stale probe-era field changes nothing",
          sibling_lane({"probe_attr": "forgepi"}), "plain")

    # The drill seam (the done-means wave-red proof): the drill reaches NAS only,
    # and no drill means the real command — a drill that could leak into a normal
    # run, or touch kopia, would turn a proof into an outage.
    check("drill: wave-reject sends the unknown command to nas",
          wave_command("wave-reject", "nas"), "reboot-drill-reject")
    check("drill: wave-reject leaves kopia untouched",
          wave_command("wave-reject", "kopia"), "reboot")
    check("drill: no drill = the real command", wave_command("", "nas"), "reboot")

    # The reboot lane's status contract (modules/reboot-trigger.nix).
    check("parse_status", parse_status(
        "booted=/nix/store/aaa\nstaged=abc123\nstaged_top=/nix/store/bbb\n"
        "applied=\npool=ONLINE\n"),
        {"booted": "/nix/store/aaa", "staged": "abc123",
         "staged_top": "/nix/store/bbb", "applied": "", "pool": "ONLINE"})

    # One host's point-4 shape — the no-op case is MEASURED, not hypothetical
    # (2026-08-18, nas: a nixpkgs-unstable bump builds a bit-identical nas system,
    # and the first version of this check red a perfectly good run over it).
    check("verdict: staged",
          staged_verdict({"staged": "L", "staged_top": "/t"}, "L"), ("staged", "/t"))
    check("verdict: no-op (applied, profile == booted)",
          staged_verdict({"staged": "", "applied": "L", "profile": "/p",
                          "booted": "/p"}, "L"), ("noop", "/p"))
    check("verdict: live-switched (applied, profile != booted) is the red",
          staged_verdict({"staged": "", "applied": "L", "profile": "/new",
                          "booted": "/old"}, "L"), ("live-switched", None))
    check("verdict: pending",
          staged_verdict({"staged": "", "applied": "other"}, "L"), ("pending", None))

    # The resume tail's routing — every boot runs it, so 'noop' must be the default
    # and a mid-flight death must be 'died', never quiet.
    check("resume: concluded run is a no-op",
          resume_action({"point": "6-done", "verdict": "green"}), "noop")
    check("resume: no state file is a no-op", resume_action(None), "noop")
    check("resume: parked at 5.8 resumes",
          resume_action({"point": "5.8-reboot", "verdict": None}), "resume")
    check("resume: mid-flight death is loud",
          resume_action({"point": "5.4-backup-all", "verdict": None}), "died")
    # The boot-id gate ([[press-resume-boot-premise]], the 2026-09-03 quarantine): a run
    # of THIS boot is never a reboot's orphan, whatever point it sits at.
    check("resume: a run of THIS boot is live, not dead",
          resume_action({"point": "4-staged", "verdict": None, "boot_id": "b1"}, "b1"),
          "live")
    check("resume: parked at 5.8 in THIS boot is not finalized early",
          resume_action({"point": "5.8-reboot", "verdict": None, "boot_id": "b1"}, "b1"),
          "live")
    check("resume: parked at 5.8 from an EARLIER boot resumes",
          resume_action({"point": "5.8-reboot", "verdict": None, "boot_id": "b1"}, "b2"),
          "resume")
    check("resume: mid-flight from an EARLIER boot is a death",
          resume_action({"point": "5.4-backup-all", "verdict": None, "boot_id": "b1"},
                        "b2"), "died")
    check("resume: a concluded run of this boot stays a no-op",
          resume_action({"point": "6-done", "verdict": "green", "boot_id": "b1"}, "b1"),
          "noop")
    check("staged verdict: a quarantined landing is its own red",
          staged_verdict({"quarantined": "abc", "staged": "", "applied": "old",
                          "profile": "/p", "booted": "/p"}, "abc"), ("quarantined", None))
    check("debt: every wave host holding the tip staged counts, unreadable ones do not",
          staged_hosts({"msa2": {"staged": "x"}, "nas": {"staged": "t"},
                        "kopia": None}, "t"), ["nas"])
    check("debt: no tip, no debt", staged_hosts({"nas": {"staged": ""}}, ""), [])

    # The path-ruled picker ([[gitlab-update-path]] MR 4) — every function that
    # decides a version move is pure and proven here; the fetches are the only
    # untested seam and every one of them holds on failure.
    seeded_recipe = ('{ pkgs }:\npkgs.dockerTools.pullImage {\n'
                     '  imageName = "gitlab/gitlab-ee";\n'
                     '  imageDigest = "sha256:aaaa11112222333344445555";\n'
                     '  hash = "sha256-oldhash=";\n'
                     '  finalImageName = "gitlab-ee";\n'
                     '  finalImageTag = "19.2.2-ee.0-aaaa11112222";\n'
                     '  os = "linux";\n  arch = "amd64";\n}\n')
    check("recipe: parse", parse_recipe(seeded_recipe),
          {"imageName": "gitlab/gitlab-ee",
           "imageDigest": "sha256:aaaa11112222333344445555",
           "finalImageTag": "19.2.2-ee.0-aaaa11112222"})
    dup = seeded_recipe + '  finalImageTag = "x";\n'
    try:
        parse_recipe(dup)
        check("recipe: duplicate field refuses", "no error", "ValueError")
    except ValueError:
        pass
    check("recipe: server version", recipe_version("19.2.2-ee.0-aaaa11112222"), "19.2.2")
    check("recipe: runner version", recipe_version("v19.2.1-bbbb"), "19.2.1")
    rewritten = rewrite_recipe(seeded_recipe, "19.3.0-ee.0-cccc55556666",
                               "sha256:cccc5555666677778888", "sha256-newhash=")
    check("recipe: rewrite roundtrip", parse_recipe(rewritten),
          {"imageName": "gitlab/gitlab-ee",
           "imageDigest": "sha256:cccc5555666677778888",
           "finalImageTag": "19.3.0-ee.0-cccc55556666"})
    try:
        rewrite_recipe("nothing here", "t", "d", "h")
        check("recipe: rewrite refuses off-contract text", "no error", "ValueError")
    except ValueError:
        pass

    seeded_yml = ("- major: 17\n  minor: 5\n  comments: |\n    minor: 99 in prose\n"
                  "- major: 19\n  minor: 2\n- major: 19\n  minor: 5\n")
    check("stops: parse (comment cannot mint a stop)", parse_stops(seeded_yml),
          ["17.5", "19.2", "19.5"])
    try:
        parse_stops("- major: 19\n  minor: 2\n")
        check("stops: missing canary refuses", "no error", "ValueError")
    except ValueError:
        pass

    stops = ["17.5", "19.2", "19.5"]
    avail = ["19.2.2", "19.2.4", "19.3.0", "19.5.1", "19.6.0"]
    check("pick: patch+minor inside the window",
          pick_target("19.2.2", stops, ["19.2.4", "19.3.0"])[0], "19.3.0")
    check("pick: refuses the illegal jump — lands ON the stop, not past it",
          pick_target("19.3.0", stops, avail)[0], "19.5.1")
    check("pick: from the stop the road is open",
          pick_target("19.5.1", stops, avail)[0], "19.6.0")
    check("pick: nothing newer → current",
          pick_target("19.6.0", stops, avail)[0], "19.6.0")
    held_t, held_r = pick_target("19.3.0", stops, ["19.6.0"])
    check("pick: newer exists but no tag lands on the stop → held at current",
          (held_t, "held" in held_r), ("19.3.0", True))

    check("floor: lag 2 passes", runner_floor("19.3.0", "19.1.1")[0], True)
    check("floor: lag 3 holds", runner_floor("19.4.0", "19.1.1")[0], False)
    check("floor: major mismatch holds", runner_floor("20.0.1", "19.9.0")[0], False)
    check("floor: runner ahead passes", runner_floor("19.2.9", "19.4.0")[0], True)
    check("runner pick: newest patch in the target minor",
          pick_runner("19.3.0", ["19.2.2", "19.3.0", "19.3.2", "19.4.0"]), "19.3.2")
    check("runner pick: none published yet", pick_runner("19.7.0", ["19.6.1"]), None)
    check("runner needed: two minors under the version", runner_needed("19.5.1"), "19.3")
    check("runner needed: a new major's first minors need its .0",
          runner_needed("20.1.0"), "20.0")
    # The press of 2026-10-22 ([[gitlab-runner-floor]]): 19.5.1 is legal on the path but not
    # for nixci's 19.2.1 — the floor bounds the pick to 19.4.3 and names what 19.5.1 waits
    # for, where it used to hold GitLab whole.
    wait_195 = "19.5.1 waits until nixci's runner (19.2.1) reaches 19.3"
    av = ["19.4.2", "19.4.3", "19.5.0", "19.5.1"]
    rv = ["19.2.6", "19.3.3", "19.4.1", "19.5.0", "19.5.1"]   # GitLab's runner releases
    check("floor cap: the newest the runner pairs with, the wait named",
          floor_cap("19.4.2", stops, av, "19.2.1", rv),
          ("19.4.3", "19.4.2 → 19.4.3 — the newest in one legal hop", wait_195))
    check("floor cap: nothing newer inside the floor — stays, the wait still named",
          floor_cap("19.4.3", stops, av, "19.2.1", rv)[0::2], ("19.4.3", wait_195))
    check("floor cap: a runner that caught up keeps nothing out",
          floor_cap("19.4.2", stops, av, "19.3.3", rv),
          ("19.5.1", "19.4.2 → 19.5.1 — the newest in one legal hop", ""))
    check("floor cap: a runner ahead pairs",
          floor_cap("19.4.2", stops, av, "19.5.1", rv)[0::2], ("19.5.1", ""))
    check("floor cap: a new major waits on the runner's major",
          floor_cap("19.11.2", ["17.5", "19.11"], ["19.11.3", "20.0.1"], "19.11.0",
                    ["19.11.1", "20.0.0"])[0::2],
          ("19.11.3", "20.0.1 waits until nixci's runner (19.11.0) reaches 20.0"))
    # The pair ([[gitlab-runner-floor]] part 2): a GitLab whose minor has no runner release
    # yet is no candidate — 19.5.1's runner came out a day after its server.
    check("floor cap: a minor with no runner release is no candidate — the newest pair "
          "is taken, the wait named",
          floor_cap("19.4.2", stops, av, "19.4.1", ["19.4.1"]),
          ("19.4.3", "19.4.2 → 19.4.3 — the newest in one legal hop",
           "19.5.1 waits for GitLab's 19.5 runner, not published yet"))
    check("runner plan: the pair — the newest runner patch of the minor GitLab lands on",
          runner_plan("19.5.1", "19.5.1", "19.4.1", rv),
          ("19.5.1", "pairs with GitLab 19.5.1"))
    check("runner plan: GitLab held by the floor — the runner pairs with where GitLab "
          "stays, and the next press finds the floor open",
          runner_plan("19.4.3", "19.5.1", "19.2.1", rv),
          ("19.4.1", "pairs with GitLab 19.4.3"))
    check("runner plan: a new major — the runner crosses first, GitLab follows",
          runner_plan("19.11.3", "20.0.1", "19.11.0", ["19.11.1", "20.0.0"]),
          ("20.0.0", "crosses to 20.0 ahead of GitLab 20.0.1 — no 20.x GitLab passes a "
                     "19.x runner"))
    check("runner plan: the running runner unread — no crossing guessed, it pairs",
          runner_plan("19.11.3", "20.0.1", None, ["19.11.1", "20.0.0"])[0], "19.11.1")
    check("runner plan: no runner release in the minor yet — None, and why",
          runner_plan("19.6.0", "19.6.0", "19.5.1", rv),
          (None, "GitLab has published no 19.6 runner yet"))

    # nixci's pin, GitLab's checksum and its signature ([[gitlab-runner-floor]] part 2). The
    # pin fixture is nixci's own file's shape: `inherit version;` and `inherit hash;` must not
    # count as the attrs.
    pin_text = ('{ lib, stdenvNoCC, fetchurl }:\nlet\n  version = "19.4.1";\n'
                '  hash = "sha256-WhWbNsX/VP2pJI4AuwzftiwREqs3QfUoLASkHpTaEwY=";\nin\n'
                'stdenvNoCC.mkDerivation {\n  pname = "gitlab-runner";\n  inherit version;\n'
                '  src = fetchurl {\n    url = "https://x/v${version}/b";\n'
                '    inherit hash;\n  };\n}\n')
    check("runner pin: parsed",
          parse_runner_pin(pin_text),
          {"version": "19.4.1", "hash": "sha256-WhWbNsX/VP2pJI4AuwzftiwREqs3QfUoLASkHpTaEwY="})
    moved_pin = rewrite_runner_pin(pin_text, "19.5.1", "sha256-new=")
    check("runner pin: the rewrite moves its two lines and nothing else",
          (parse_runner_pin(moved_pin),
           moved_pin.replace('"19.5.1"', '"19.4.1"').replace(
               "sha256-new=", "sha256-WhWbNsX/VP2pJI4AuwzftiwREqs3QfUoLASkHpTaEwY=")
           == pin_text),
          ({"version": "19.5.1", "hash": "sha256-new="}, True))
    for label, bad in (("a doubled version", pin_text.replace("in\n", '  version = "1.2.3";\nin\n')),
                       ("no hash attr", pin_text.replace("  hash = ", "  sha = ")),
                       ("a version that is not X.Y.Z", pin_text.replace('"19.4.1"', '"19.4"'))):
        try:
            parse_runner_pin(bad)
            check("runner pin: refuses %s" % label, "parsed", "ValueError")
        except ValueError:
            check("runner pin: refuses %s" % label, True, True)
    check("hex → SRI against the measured pair (v19.4.1's binary, 2026-10-27)",
          hex_to_sri("5a159b36c5ff54fda9248e00bb0cdfb62c1112ab3741f5282c04a41e94da1306"),
          "sha256-WhWbNsX/VP2pJI4AuwzftiwREqs3QfUoLASkHpTaEwY=")
    sums_fx = ("5a159b36c5ff54fda9248e00bb0cdfb62c1112ab3741f5282c04a41e94da1306\t"
               "binaries/gitlab-runner-linux-amd64\n"
               "0f5c1c1d0e9a5c8b1f1d1f8e4a4b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d\t"
               "binaries/gitlab-runner-linux-amd64-fips\n")
    check("release.sha256: the exact name's line, never its -fips neighbour",
          release_sha256_entry(sums_fx)[:8], "5a159b36")
    for label, bad in (("a missing entry", sums_fx.splitlines()[1]),
                       ("a doubled entry", sums_fx + sums_fx.splitlines()[0] + "\n")):
        try:
            release_sha256_entry(bad)
            check("release.sha256: refuses %s" % label, "read", "ValueError")
        except ValueError:
            check("release.sha256: refuses %s" % label, True, True)
    # gpgv's status lines as v19.4.1's release.sha256 produced them (2026-10-27), and the ways
    # a verdict must refuse: a bad signature, an expired, revoked or unknown key, a valid
    # signature by another key, and no status at all.
    good_status = (
        "[GNUPG:] NEWSIG\n[GNUPG:] KEY_CONSIDERED %s 0\n"
        "[GNUPG:] SIG_ID KqFuHuSCHbJPsKsF4Lwy1+doaAM 2026-09-24 1790228197\n"
        "[GNUPG:] GOODSIG 6C57C29C6BA75A4E GitLab, Inc. <support@gitlab.com>\n"
        "[GNUPG:] VALIDSIG %s 2026-09-24 1790228197 0 4 0 1 8 00 %s\n"
        % (RUNNER_KEY_FPR, RUNNER_KEY_FPR, RUNNER_KEY_FPR))
    check("signature: GitLab's good, valid signature passes",
          gpg_status_verdict(good_status, RUNNER_KEY_FPR), None)
    other = "5B625A6314C24AA53829ACBDDA99C594BA114B18"
    for label, status, want in (
            ("a bad signature", good_status.replace("GOODSIG", "BADSIG"), "signature BADSIG"),
            ("an expired key", good_status.replace("GOODSIG", "EXPKEYSIG"),
             "signature EXPKEYSIG"),
            ("a revoked key", good_status.replace("GOODSIG", "REVKEYSIG"),
             "signature REVKEYSIG"),
            ("an unknown key",
             "[GNUPG:] NEWSIG\n[GNUPG:] ERRSIG 6C57C29C6BA75A4E 1 8 00 1790228197 9 -\n"
             "[GNUPG:] NO_PUBKEY 6C57C29C6BA75A4E\n", "signature ERRSIG"),
            ("another key's valid signature", good_status.replace(
                " 00 %s" % RUNNER_KEY_FPR, " 00 %s" % other),
             "signed by %s, not GitLab's release key %s" % (other, RUNNER_KEY_FPR)),
            ("no status at all", "", "no good signature in gpgv's status")):
        check("signature: refuses %s" % label, gpg_status_verdict(status, RUNNER_KEY_FPR), want)
    # The wiring, with gpgv itself: the release.sha256-shaped fixture above, signed by a key
    # made for this test (NOT a release key — its uid says so), served through the stubbed
    # fetch. verify_runner_release end to end: the good pair yields the binary's hash, one
    # changed byte is refused, and the fixture's own good signature is refused once the
    # pinned key is GitLab's.
    fx_key = base64.b64decode(
        "mDMEauCVcxYJKwYBBAHaRw8BAQdAlcP9GYlAZXs1aNrPBceExdgxkqYGolGbVc2/5NoK4A60MG1h"
        "bmFtZXNoIHByZXNzIHNlbGYtdGVzdCBrZXkgKE5PVCBhIHJlbGVhc2Uga2V5KYiQBBMWCgA4FiEE"
        "W2JaYxTCSqU4Kay92pnFlLoRSxgFAmrglXMCGwMFCwkIBwIGFQoJCAsCBBYCAwECHgECF4AACgkQ"
        "2pnFlLoRSxgELAD/U1BbhrbYGSdI9igTKGorfZBmFN4Q4p1JbGhbKzXW+pAA/1/DibBkWsCqwKeY"
        "kTzW8rQB5sKF5eb48r42uGpfo/sM")
    fx_sig = ("-----BEGIN PGP SIGNATURE-----\n\n"
              "iHUEABYKAB0WIQRbYlpjFMJKpTgprL3amcWUuhFLGAUCauCVcwAKCRDamcWUuhFL\n"
              "GJLDAP9fVBrHdZcahpFCUxowuDlF7VAyA+fL8f5LEYsj4xiJ9wD/UY9QQUNl2EWA\n"
              "gGVItYT0remtr69YL6m7KxvF+0pCCAQ=\n=nOor\n-----END PGP SIGNATURE-----\n")
    fxd = tempfile.mkdtemp(prefix="press-runner-fx-")
    with open(os.path.join(fxd, "key.gpg"), "wb") as f:
        f.write(fx_key)
    served = {"release.sha256": sums_fx, "release.sha256.asc": fx_sig}
    real_v = (_http_get, RUNNER_KEYRING, RUNNER_KEY_FPR)
    globals().update(_http_get=lambda url: served[url.rsplit("/", 1)[-1]],
                     RUNNER_KEYRING=os.path.join(fxd, "key.gpg"), RUNNER_KEY_FPR=other)
    try:
        check("gpgv: the signed fixture yields its binary's hash",
              verify_runner_release("19.4.1"),
              "sha256-WhWbNsX/VP2pJI4AuwzftiwREqs3QfUoLASkHpTaEwY=")
        served["release.sha256"] = sums_fx.replace("5a159b36", "5a159b37")
        try:
            verify_runner_release("19.4.1")
            check("gpgv: one changed byte is refused", "verified", "ValueError")
        except ValueError as e:
            check("gpgv: one changed byte is refused", "signature BADSIG" in str(e), True)
        served["release.sha256"] = sums_fx
        globals()["RUNNER_KEY_FPR"] = real_v[2]
        try:
            verify_runner_release("19.4.1")
            check("gpgv: a good signature by any key but GitLab's is refused",
                  "verified", "ValueError")
        except ValueError as e:
            check("gpgv: a good signature by any key but GitLab's is refused",
                  "not GitLab's release key" in str(e), True)
    finally:
        (globals()["_http_get"], globals()["RUNNER_KEYRING"],
         globals()["RUNNER_KEY_FPR"]) = real_v
        shutil.rmtree(fxd, ignore_errors=True)
    # The keyring this build ships (hosts/msa2/update-press.nix dearmors the repo's key file
    # into it) holds GitLab's release key by its pinned fingerprint — read with gpg, never
    # assumed. An unset or unreadable keyring answers otherwise, and fails the check.
    try:
        with tempfile.TemporaryDirectory(prefix="press-gpg-") as gh:
            p = subprocess.run(["gpg", "--homedir", gh, "--show-keys", "--with-colons",
                                RUNNER_KEYRING], capture_output=True, text=True)
        shipped = (p.returncode, RUNNER_KEY_FPR in [ln.split(":")[9] for ln in
                                                    p.stdout.splitlines()
                                                    if ln.startswith("fpr:")])
    except (OSError, IndexError) as e:
        shipped = ("unread", str(e)[:80])
    check("the shipped release keyring holds GitLab's key %s (RUNNER_KEYRING=%r)"
          % (RUNNER_KEY_FPR, RUNNER_KEYRING), shipped, (0, True))
    check("pin tag embeds digest12",
          _pin_tag("19.3.0-ee.0", "sha256:cccc5555666677778888"),
          "19.3.0-ee.0-cccc55556666")

    # The gate-race lesson (second press, 2026-08-21): a verdict only counts for the
    # pushed sha — a stale FAILED head_pipeline from the previous press must WAIT.
    check("gate: stale failed pipeline is a wait, not a red",
          gate_verdict({"sha": "NEW", "head_pipeline":
                        {"sha": "OLD", "status": "failed"}}, "NEW")[0], "wait")
    check("gate: matching success is green",
          gate_verdict({"sha": "NEW", "head_pipeline":
                        {"sha": "NEW", "status": "success"}}, "NEW"),
          ("green", "NEW"))
    check("gate: matching failed is the real red",
          gate_verdict({"sha": "NEW", "head_pipeline":
                        {"sha": "NEW", "status": "failed"}}, "NEW"),
          ("red", "failed"))
    check("gate: no pipeline yet is a wait",
          gate_verdict({"sha": "NEW"}, "NEW")[0], "wait")

    check("hub page: digestless entries are skipped",
          parse_hub_page({"results": [
              {"name": "19.3.0-ee.0", "digest": "sha256:abc"},
              {"name": "19.2.9-ee.0", "digest": ""},
              {"name": "nightly", "digest": "sha256:zzz"}]},
              r"\d+\.\d+\.\d+-ee\.0"),
          {"19.3.0": {"tag": "19.3.0-ee.0", "digest": "sha256:abc"}})
    check("skew heal: only the behind instance moves",
          instance_moves("19.3.0", "19.2.2", "19.3.0"),
          {"msa2": False, "forge": True})
    check("both current: nothing moves",
          instance_moves("19.3.0", "19.3.0", "19.3.0"),
          {"msa2": False, "forge": False})

    saved_g, saved_s = _state.get("gitlab"), _state.get("siblings")
    saved_r = _state.pop("nixci_runner", None)   # these clauses carry no runner move
    _state["gitlab"] = {"outcome": "hop", "current": "19.2.2",
                        "forge_current": "19.2.2", "target": "19.3.0",
                        "runner": "19.3.2",
                        "moves": {"msa2": True, "forge": True}}
    _state["siblings"] = {"forgepi": {"outcome": "held"}}
    check("gitlab summary is instance-honest under a held sibling",
          (gitlab_title_suffix(), gitlab_summary()),
          ("; gitlab 19.2.2 → 19.3.0",
           "gitlab: msa2 19.2.2 → 19.3.0 (runner 19.3.2); forge hop PARKED "
           "(sibling held) — heals on the next unheld press"))
    # Since the round split (2026-08-25) forgepi waits, gated green, for round 2 of the same
    # press; the receipt read PARKED there until [[gitlab-runner-floor]] part 2.
    _state["siblings"] = {"forgepi": {"outcome": "gated"}}
    check("gitlab summary: a forge hop gated for round 2 reads as that, never PARKED",
          gitlab_summary(),
          "gitlab: msa2 19.2.2 → 19.3.0 (runner 19.3.2); forge 19.2.2 → 19.3.0 in round 2")
    _state["siblings"] = {"forgepi": {"outcome": "ready"}}
    _state["gitlab"]["moves"] = {"msa2": False, "forge": True}
    check("forge-only catch-up hop",
          (gitlab_title_suffix(), gitlab_summary()),
          ("; gitlab (forge) 19.2.2 → 19.3.0",
           "gitlab: forge 19.2.2 → 19.3.0"))
    _state["gitlab"], _state["siblings"] = saved_g, saved_s
    if saved_r is not None:
        _state["nixci_runner"] = saved_r

    # resolve_gitlab end to end, every input stubbed ([[gitlab-runner-floor]]): the shape of
    # the 2026-10-22 press takes 19.4.3 on both instances and names 19.5.1's wait; the next
    # press holds at 19.4.3 with that wait as its reason and writes nothing; a runner that
    # reports no version holds; and with nothing newer published the runner is never asked.
    gws = tempfile.mkdtemp(prefix="press-gitlab-")
    D = {v: "sha256:" + c * 64 for v, c in (("19.4.2", "2"), ("19.4.3", "3"),
                                            ("19.5.0", "5"), ("19.5.1", "6"))}
    R = {"19.4.1": "sha256:" + "a" * 64, "19.5.1": "sha256:" + "b" * 64}
    pub = {"gitlab/gitlab-ee": {v: {"tag": v + "-ee.0", "digest": d} for v, d in D.items()},
           "gitlab/gitlab-runner": {v: {"tag": "v" + v, "digest": d} for v, d in R.items()}}
    seen = {"forge": "19.4.2", "runner": "19.2.1", "asked": 0}

    def _runner_stub(token):
        seen["asked"] += 1
        return seen["runner"]
    for path, image, tag, digest in (
            ("app/gitlab/image.nix", "gitlab/gitlab-ee", "19.4.2-ee.0-222222222222",
             D["19.4.2"]),
            (GITLAB_RUNNER_RECIPE["path"], "gitlab/gitlab-runner", "v19.4.1-aaaaaaaaaaaa",
             R["19.4.1"])):
        os.makedirs(os.path.dirname(os.path.join(gws, path)), exist_ok=True)
        with open(os.path.join(gws, path), "w") as f:
            f.write('{ pkgs }:\npkgs.dockerTools.pullImage {\n  imageName = "%s";\n'
                    '  imageDigest = "%s";\n  hash = "sha256-old=";\n'
                    '  finalImageTag = "%s";\n}\n' % (image, digest, tag))
    real_g = (WORK_DIR, STATE_FILE, _http_get, hub_versions, forge_current_version,
              nixci_runner_version, prefetch_image, verify_runner_release,
              prefetch_runner_binary)
    saved_gstate = json.dumps(_state)
    globals().update(
        WORK_DIR=gws, STATE_FILE=os.path.join(gws, "state.json"),
        _http_get=lambda url: seeded_yml,
        hub_versions=lambda image, *a: pub[image],
        forge_current_version=lambda: seen["forge"],
        nixci_runner_version=_runner_stub,
        prefetch_image=lambda *a, **k: "sha256-new=")
    try:
        _state["siblings"] = {"forgepi": {"outcome": "ready"}}
        resolve_gitlab("t")
        g = _state["gitlab"]
        check("gitlab e2e: the 2026-10-22 shape takes 19.4.3 on both and names the wait",
              (g.get("outcome"), g.get("target"), g.get("moves"), g.get("runner"),
               parse_recipe(open(os.path.join(gws, "app/gitlab/image.nix")).read())
               ["finalImageTag"], (g.get("forge_recipe") or {}).get("tag"),
               gitlab_summary()),
              ("hop", "19.4.3", {"msa2": True, "forge": True}, "19.4.1",
               "19.4.3-ee.0-333333333333", "19.4.3-ee.0-333333333333",
               "gitlab: msa2 19.4.2 → 19.4.3 (runner 19.4.1); forge 19.4.2 → 19.4.3; "
               + wait_195))
        pair_1943 = {"target": "19.4.1", "why": "pairs with GitLab 19.4.3"}
        check("gitlab e2e: nixci's runner planned to pair with that 19.4.3",
              _state["nixci_runner"], pair_1943)
        seen["forge"] = "19.4.3"
        before = open(os.path.join(gws, "app/gitlab/image.nix")).read()
        resolve_gitlab("t")
        check("gitlab e2e: the next press holds at 19.4.3 with the wait as its reason, "
              "writing nothing — and the stuck runner is planned to pair with where GitLab "
              "stays, so the press after finds the floor open",
              (_state["gitlab"]["outcome"], gitlab_summary(),
               open(os.path.join(gws, "app/gitlab/image.nix")).read() == before,
               _state["nixci_runner"]),
              ("held", "gitlab: HELD — at 19.4.3; " + wait_195, True, pair_1943))
        seen["runner"] = None
        resolve_gitlab("t")
        check("gitlab e2e: a runner that reports no version holds by name, and nixci's "
              "runner still pairs with where GitLab stays",
              (_state["gitlab"]["outcome"],
               "no live runner manager reported a version" in _state["gitlab"]["reason"],
               _state["nixci_runner"]),
              ("held", True, pair_1943))
        pub["gitlab/gitlab-ee"] = {v: i for v, i in pub["gitlab/gitlab-ee"].items()
                                   if v in ("19.4.2", "19.4.3")}
        seen["asked"] = 0
        resolve_gitlab("t")
        check("gitlab e2e: nothing newer published — current, the runner is never asked, "
              "and a runner patch could still move",
              (_state["gitlab"]["outcome"], seen["asked"], _state["nixci_runner"]),
              ("current", 0, pair_1943))

        # The press this change exists for ([[gitlab-runner-floor]] part 2): nixci's runner on
        # 19.4.1, both GitLabs on 19.4.3, 19.5.1 and its runner published — GitLab and nixci's
        # runner move to 19.5.1 as a pair in one press, and the receipt says the forge's half
        # waits for round 2.
        pub["gitlab/gitlab-ee"] = {v: {"tag": v + "-ee.0", "digest": d} for v, d in D.items()}
        seen["runner"] = "19.4.1"
        resolve_gitlab("t")
        nws = os.path.join(gws, "nixci")
        os.makedirs(os.path.join(nws, "modules"))
        npath = os.path.join(nws, NIXCI_RUNNER_PIN["path"])
        with open(npath, "w") as f:
            f.write(pin_text)
        nixci = {"name": "nixci", "workdir": nws}
        globals().update(verify_runner_release=lambda v: "sha256-good=",
                         prefetch_runner_binary=lambda v: "sha256-good=")
        wrote = sibling_recipe_writes(nixci)
        _state["siblings"] = {"forgepi": {"outcome": "gated"}}
        check("gitlab e2e: the pair — both GitLabs and nixci's runner to 19.5.1 in one press",
              (_state["gitlab"]["outcome"], _state["gitlab"]["target"], wrote,
               parse_runner_pin(open(npath).read()), gitlab_summary(),
               sibling_title_suffix("nixci")),
              ("hop", "19.5.1", [NIXCI_RUNNER_PIN["path"]],
               {"version": "19.5.1", "hash": "sha256-good="},
               "gitlab: msa2 19.4.3 → 19.5.1 (runner 19.5.1); forge 19.4.3 → 19.5.1 in "
               "round 2; nixci's runner 19.4.1 → 19.5.1 (pairs with GitLab 19.5.1)",
               "; gitlab-runner 19.4.1 → 19.5.1"))
        check("runner write: the pin already there — current, nothing written",
              (sibling_recipe_writes(nixci), _state["nixci_runner"]["outcome"]),
              ([], "current"))

        def runner_case(pin_version, verify, prefetch, plan=("19.5.1", "pairs")):
            """One nixci write against a pin at `pin_version`: (paths, outcome, reason,
            the pin file untouched)."""
            if pin_version:
                with open(npath, "w") as f:
                    f.write(pin_text.replace('"19.4.1"', '"%s"' % pin_version))
            elif os.path.exists(npath):
                os.unlink(npath)
            before = open(npath).read() if pin_version else None
            _state["nixci_runner"] = {"target": plan[0], "why": plan[1]}
            globals().update(verify_runner_release=verify, prefetch_runner_binary=prefetch)
            w = sibling_recipe_writes(nixci)
            r = _state["nixci_runner"]
            return (w, r.get("outcome"), r.get("reason") or "",
                    (open(npath).read() == before) if pin_version else None)

        def refuse(v):
            raise ValueError("GitLab's release.sha256 for v%s: signature EXPKEYSIG (gpgv rc=0)"
                             % v)
        w, o, why, same = runner_case("19.4.1", refuse, lambda v: "sha256-good=")
        check("runner write: a refused signature holds it by name, the pin untouched, "
              "GitLab's hop going on — the receipt says the pair is split",
              (w, o, "signature EXPKEYSIG" in why, same, _state["gitlab"]["outcome"],
               runner_clause().startswith("nixci's runner HELD — v19.5.1: ")),
              ([], "held", True, True, "hop", True))
        w, o, why, same = runner_case("19.4.1", lambda v: "sha256-good=",
                                      lambda v: "sha256-other=")
        check("runner write: bytes that do not hash to GitLab's checksum hold, untouched",
              (w, o, "the downloaded binary hashes sha256-other=" in why, same),
              ([], "held", True, True))
        w, o, why, same = runner_case("19.6.0", refuse, refuse)
        check("runner write: a pin ahead of the plan is never moved down — nothing fetched",
              (w, o, same), ([], "current", True))
        w, o, why, same = runner_case(None, refuse, refuse)
        check("runner write: an unreadable pin holds by name",
              (w, o, "its pin unreadable at %s" % NIXCI_RUNNER_PIN["path"] in why),
              ([], "held", True))
        w, o, why, same = runner_case("19.4.1", refuse, refuse,
                                      plan=(None, "GitLab's inputs unreadable — nothing "
                                                  "to pair with"))
        check("runner write: no plan holds with the plan's own reason, untouched",
              (w, o, why, same),
              ([], "held", "GitLab's inputs unreadable — nothing to pair with", True))
    finally:
        (globals()["WORK_DIR"], globals()["STATE_FILE"], globals()["_http_get"],
         globals()["hub_versions"], globals()["forge_current_version"],
         globals()["nixci_runner_version"], globals()["prefetch_image"],
         globals()["verify_runner_release"], globals()["prefetch_runner_binary"]) = real_g
        _state.clear()
        _state.update(json.loads(saved_gstate))
        shutil.rmtree(gws, ignore_errors=True)

    # --- the walker ([[press-recipe-versions]] part 1) + the sidecar's pairing --------
    # Every decision is pure and proven here; the registry is stubbed the way every other
    # fetch in this file is, and the walk runs end to end in a scratch workspace.
    check("registry split: library image", registry_split("nginx"),
          ("registry-1.docker.io", "library/nginx"))
    check("registry split: hub user image", registry_split("factoriotools/factorio"),
          ("registry-1.docker.io", "factoriotools/factorio"))
    check("registry split: ghcr", registry_split("ghcr.io/felddy/foundryvtt"),
          ("ghcr.io", "felddy/foundryvtt"))
    check("registry split: quay", registry_split("quay.io/podman/stable"),
          ("quay.io", "podman/stable"))
    check("registry split: explicit docker.io", registry_split("docker.io/library/redis"),
          ("registry-1.docker.io", "library/redis"))
    check("challenge parse",
          parse_challenge('Bearer realm="https://auth.docker.io/token",'
                          'service="registry.docker.io",scope="repository:library/nginx:pull"'),
          {"realm": "https://auth.docker.io/token", "service": "registry.docker.io",
           "scope": "repository:library/nginx:pull"})
    check("label: strip the pin suffix", recipe_label("1.31.3-alpine-4a73073bd557"),
          "1.31.3-alpine")
    try:
        recipe_label("1.31.3-alpine")
        check("label: no pin suffix refuses", "no error", "ValueError")
    except ValueError:
        pass
    check("next label keeps the suffix", next_label("1.31.3-alpine", "1.31.5"), "1.31.5-alpine")
    check("next label: channel suffix", next_label("2.0.77-stable", "2.0.78"), "2.0.78-stable")
    check("next label: bare", next_label("14.365.0", "14.367.0"), "14.367.0")
    check("successor: bounded alpine", successor_tag("18-alpine"), "19-alpine")
    check("successor: bounded bare", successor_tag("8"), "9")
    check("successor: floating names have none",
          [successor_tag(t) for t in ("alpine", "latest", "stable", "release", "v5",
                                      "8.10-alpine")], [None] * 6)
    cfg = {"config": {"Env": ["PATH=/x", "GOSU_VERSION=1.19", "PG_VERSION=18.6-1.pgdg13+2"],
                      "Labels": {"org.opencontainers.image.version": "v14.367.0"}}}
    check("version: env route, Debian suffix stripped",
          image_version(cfg, ("env", "PG_VERSION")), "18.6")
    check("version: label route, v dropped",
          image_version(cfg, ("label", "org.opencontainers.image.version")), "14.367.0")
    try:
        image_version(cfg, ("env", "NGINX_VERSION"))
        check("version: missing env refuses", "no error", "ValueError")
    except ValueError:
        pass
    try:
        image_version({"config": {"Labels": {"org.opencontainers.image.version": "nightly"}}},
                      ("label", "org.opencontainers.image.version"))
        check("version: non-numeric label refuses (kestra's `nightly`)", "no error", "ValueError")
    except ValueError:
        pass
    tracked_recipe = ('{ pkgs }:\nlet\n  trackedTag = "alpine";\n'
                      '  versionFrom = "env:NGINX_VERSION";\nin\n'
                      'pkgs.dockerTools.pullImage {\n  imageName = "nginx";\n'
                      '  imageDigest = "sha256:old";\n  hash = "sha256-old=";\n'
                      '  finalImageName = "nginx";\n'
                      '  finalImageTag = "1.31.3-alpine-4a73073bd557";\n'
                      '  os = "linux";\n  arch = "amd64";\n}\n')
    check("tracking: parsed", parse_tracking(tracked_recipe),
          {"tag": "alpine", "route": ("env", "NGINX_VERSION"), "lockstep": None,
           "bar": None, "base_config": None, "majors": None})
    check("tracking: opt-out is None", parse_tracking(seeded_recipe), None)
    try:
        parse_tracking(tracked_recipe.replace('"env:NGINX_VERSION"', '"file:/x"'))
        check("tracking: bad route refuses", "no error", "ValueError")
    except ValueError:
        pass
    try:
        parse_tracking(tracked_recipe.replace("let\n", 'let\n  versionFrom = "env:X";\n'))
        check("tracking: duplicate versionFrom refuses", "no error", "ValueError")
    except ValueError:
        pass
    check("netbird decision: equal → current", netbird_decision("0.77.1", "0.77.1")[0], "current")
    check("netbird decision: host newer → hop", netbird_decision("0.77.0", "0.77.1")[0], "hop")
    check("netbird decision: host older → held", netbird_decision("0.77.1", "0.77.0")[0], "held")

    # --- the image-line homes ([[press-recipe-versions]] part 3): the parser, pure --------
    D1, D2 = "sha256:" + "1" * 64, "sha256:" + "2" * 64
    p = parse_image_line("  image: python:3.12-alpine@%s  # tracked: 3.12-alpine" % D1)
    check("image line: CI single-line, a tracked marker",
          (p["key"], p["image"], p["tag"], p["digest"], p["marker"], p.get("error")),
          ("image", "python", "3.12-alpine", D1, ("tracked", "3.12-alpine"), None))
    p = parse_image_line("    name: nixos/nix:2.34.8@%s  # tracked: *.*.*" % D1)
    check("image line: the block form's name: line, a shape",
          (p["key"], p["image"], p["tag"], p["digest"], p["marker"]),
          ("name", "nixos/nix", "2.34.8", D1, ("tracked", "*.*.*")))
    p = parse_image_line('    image = "moby/buildkit:rootless@%s"  # tracked: rootless' % D1,
                         toml=True)
    check("image line: TOML image = \"…\", the marker after the quote",
          (p["key"], p["image"], p["tag"], p["digest"], p["marker"]),
          ("image", "moby/buildkit", "rootless", D1, ("tracked", "rootless")))
    check("image line: a TOML name = is a runner, never an image",
          parse_image_line('    name = "manamesh-ci"', toml=True), None)
    p = parse_image_line("    containerImage: docker.io/library/alpine:3")
    check("image line: a bare kestra tag parses with no digest and no marker",
          (p["key"], p["image"], p["tag"], p["digest"], p["marker"]),
          ("containerImage", "docker.io/library/alpine", "3", None, None))
    p = parse_image_line("    name: dnd-worker:ci   # loaded: app/dnd-worker/image.nix — store-built")
    check("image line: a loaded marker with prose after it",
          (p["image"], p["tag"], p["digest"], p["marker"]),
          ("dnd-worker", "ci", None, ("loaded", "app/dnd-worker/image.nix")))
    p = parse_image_line("    image: ${NGINX_IMAGE:?store-loaded image (modules/nginx-alpine-image.nix)}")
    check("image line: compose interpolation is never a reference",
          (p["interp"], p.get("image"), p.get("error")), (True, None, None))
    check("image line: a comment line never parses", parse_image_line("# image: nginx:alpine"), None)
    check("image line: a valueless image: opens the block form",
          parse_image_line("  image:")["empty"], True)
    check("image line: a quoted value",
          parse_image_line('  image: "python:3.12"  # tracked: 3.12')["tag"], "3.12")
    p = parse_image_line("  image: nginx:alpine  # tracked: alpine  # loaded: x")
    check("image line: two markers is an error", "two markers" in p.get("error", ""), True)
    p = parse_image_line("  image: nixos/nix:2.34.8@%s  # held: the volume is seeded from this image — [[x]]" % D1)
    check("image line: a hold carries its reason to the end of the line",
          (p["marker"], p["digest"]), (("held", "the volume is seeded from this image — [[x]]"), D1))
    check("image line: a marker with no value is empty, not a crash",
          parse_image_line("  image: a:b  # tracked:")["marker"], ("tracked", ""))
    p = parse_image_line("  image: nginx:alpine@sha256:abc  # tracked: alpine")
    check("image line: a short digest is not a reference",
          "not an image reference" in p.get("error", ""), True)
    p = parse_image_line("  image: nginx:alpine junk")
    check("image line: text after the reference is an error",
          "text after the reference" in p.get("error", ""), True)
    check("rewrite_image_lines: only the listed lines move, comment and quotes kept",
          rewrite_image_lines('a\n  image = "x:1@%s"  # tracked: 1\n  image = "x:1@%s"\n'
                              % (D1, D1), [2], "x:1@" + D1, "x:2@" + D2),
          'a\n  image = "x:2@%s"  # tracked: 1\n  image = "x:1@%s"\n' % (D2, D1))
    try:
        rewrite_image_lines("a\nb\n", [1], "x", "y")
        check("rewrite_image_lines: a line without the reference refuses", "no raise", "raise")
    except ValueError:
        check("rewrite_image_lines: a line without the reference refuses", "raise", "raise")
    check("images summary: an unresolved run says so", images_summary(),
          "images: not resolved this run")

    # The walk end to end against a stubbed registry (token challenge included), in a
    # scratch workspace: same digest → current (and a bounded tag reports its successor);
    # a moved tag → the target label from the config blob — dry writes nothing, a real run
    # prefetches (stubbed) and rewrites the three pin lines; an unreadable manifest holds
    # THAT recipe by name while its neighbours still resolve; an unreadable version holds;
    # a failed prefetch holds and leaves the file untouched; the opt-out is skipped.
    # --- the walker (part 1 + part 2): pure pieces first ---------------------------------
    check("shape_re: one group per numeric run, matched in full",
          (bool(shape_re("v*.*.*").fullmatch("v1.3.37")),
           bool(shape_re("v*.*.*").fullmatch("v1.3.37-no-plugins")),
           bool(shape_re("*.*.*").fullmatch("1.3.2")),
           bool(shape_re("v*.*.*").fullmatch("v1.161.0rc1"))),
          (True, False, True, False))
    kestra_tags = ["develop", "develop-slim", "v2.0.0-rc14", "v2.0.0-rc14-no-plugins",
                   "latest", "latest-lts", "v1.3", "v1.3.37", "v1.3.37-no-plugins",
                   "v1.3.37-slim", "v1.3.19", "v1.3.33"]
    check("pick: the highest full match — pre-releases, minors and variants fall out",
          pick_version_tag(kestra_tags, "v*.*.*"), ("v1.3.37", "1.3.37", []))
    check("pick: bgutil's shape without the v; sha and channel tags ignored",
          pick_version_tag(["sha-7511309-node", "1.3.2-node", "1.3.2", "node", "latest",
                            "master-node", "1.3.1", "1.3.0-deno"], "*.*.*"),
          ("1.3.2", "1.3.2", []))
    check("pick: calver sorts numerically; commit-hash tags never match",
          pick_version_tag(["39bc900ac930a060041bb819ecda0ffd8e502189-arm64", "v0.2607.0",
                            "v0.2608.0", "latest"], "v*.*.*"),
          ("v0.2608.0", "0.2608.0", []))
    check("pick: a newer-looking tag OUTSIDE the shape is warned, not picked (the scheme "
          "change that would otherwise read current forever); a different arity is a "
          "different scheme (mautrix's v26.08 alias), never a warning",
          pick_version_tag(["v1.3.37", "1.4", "26.08", "1.4.0-beta", "v2.0.0-rc1",
                            "1.3.38-node", "2.0.0"], "v*.*.*"),
          ("v1.3.37", "1.3.37", ["2.0.0", "1.3.38-node"]))
    try:
        pick_version_tag(["latest", "sha-abc", "1.2"], "v*.*.*")
        check("pick: zero matches raises (a hold, never a wrong pick)", "no raise", "raise")
    except ValueError as e:
        check("pick: zero matches raises (a hold, never a wrong pick)",
              "no tag matches shape v*.*.*" in str(e), True)
    check("next_label keeps the label's v and its suffix",
          (next_label("v1.3.33", "1.3.37"), next_label("1.31.3-alpine", "1.31.5"),
           next_label("34-fpm", "34.0.3"), next_label("v0.5.0", "0.6.0")),
          ("v1.3.37", "1.31.5-alpine", "34.0.3-fpm", "v0.6.0"))
    check("successor_tag: nextcloud's bounded name", successor_tag("34-fpm"), "35-fpm")
    # the major-hop rider ([[nextcloud-major-picker]], session 26): the rule is pure
    asked = []

    def _probe(tag, world=frozenset({"35-fpm", "36-fpm"})):
        asked.append(tag)
        return tag in world
    check("pick_major: the successor is this press's tag, the hop named",
          pick_major("34-fpm", _probe), ("35-fpm", "34 → 35"))
    check("pick_major: N+2 is never asked about — a skip cannot be proposed (36-fpm exists)",
          asked, ["35-fpm"])
    check("pick_major: no successor yet → the tracked tag, no hop",
          pick_major("34-fpm", lambda t: False), ("34-fpm", None))
    for probe, want in ((lambda t: "HTTP 500", "failed: HTTP 500"),
                        (lambda t: "timed out", "failed: timed out")):
        try:
            pick_major("34-fpm", probe)
            check("pick_major: an unreadable probe raises (a hold)", "no raise", "raise")
        except ValueError as e:
            check("pick_major: an unreadable probe raises (a hold)", want in str(e), True)
    try:
        pick_major("alpine", lambda t: True)
        check("pick_major: a floating name has no successor to hop to", "no raise", "raise")
    except ValueError as e:
        check("pick_major: a floating name has no successor to hop to",
              "no successor" in str(e), True)
    check("rewrite_tracked: the one contract line moves, the rest untouched",
          rewrite_tracked('let\n  trackedTag = "34-fpm";\n  versionFrom = "env:V";\n',
                          "34-fpm", "35-fpm"),
          'let\n  trackedTag = "35-fpm";\n  versionFrom = "env:V";\n')
    for txt, n in (('  trackedTag = "33-fpm";\n', 0),
                   ('  trackedTag = "34-fpm";\n  trackedTag = "34-fpm";\n', 2)):
        try:
            rewrite_tracked(txt, "34-fpm", "35-fpm")
            check("rewrite_tracked: %d matching lines refuse" % n, "no raise", "raise")
        except ValueError as e:
            check("rewrite_tracked: %d matching lines refuse" % n,
                  "%d replacements" % n in str(e), True)
    check("parse_tracking: the majors rider on a bounded name",
          parse_tracking('let\n  trackedTag = "34-fpm";\n  versionFrom = "env:NEXTCLOUD_VERSION";\n'
                         '  majors = "hop";\n')["majors"], "hop")
    for lead, why in (('  trackedTag = "v*.*.*";\n  versionFrom = "tag";\n  majors = "hop";\n',
                       "a shape"),
                      ('  trackedTag = "alpine";\n  versionFrom = "env:V";\n  majors = "hop";\n',
                       "a floating name"),
                      ('  trackedTag = "34-fpm";\n  versionFrom = "env:V";\n  majors = "walk";\n',
                       "an unknown value")):
        try:
            parse_tracking(lead)
            check("parse_tracking: majors refused on %s" % why, "no raise", "raise")
        except ValueError as e:
            check("parse_tracking: majors refused on %s" % why, "majors" in str(e), True)
    # the release-line rule ([[press-release-lines]]), pure: lines READ from the list — the
    # measured shape of ghcr's goauthentik/server (2026-09-28), a pre-release and a branch tag
    # among them
    LINES = ["2025.12", "2025.12.6", "2026.2", "2026.2.7", "2026.5", "2026.5.0", "2026.5.7",
             "2026.8", "2026.8.0", "2026.8.0-rc5", "2026.8.1", "2026.8.3", "gh-main",
             "2026.11.0-rc1"]
    check("pick_line: no line above → the tracked tag, nothing pending (an RC is no line)",
          pick_line("2026.8", LINES, "2026.8.3", True), ("2026.8", None, None))
    AHEAD = LINES + ["2026.11", "2026.11.0", "2027.2", "2027.2.0"]
    check("pick_line: on the newest patch → the SMALLEST line above, never N+2",
          pick_line("2026.8", AHEAD, "2026.8.3", True), ("2026.11", "2026.8 → 2026.11", None))
    check("pick_line: the tag moved → the patch comes first, the hop named as waiting",
          pick_line("2026.8", AHEAD + ["2026.8.4"], "2026.8.3", False),
          ("2026.8", None, "line 2026.11 is out — the newest 2026.8 patch comes first"))
    check("pick_line: the tag lags a newer patch tag → no hop, the wait named",
          pick_line("2026.8", AHEAD + ["2026.8.4"], "2026.8.3", True),
          ("2026.8", None, "line 2026.11 is out — 2026.8.4 is tagged but 2026.8 still points "
                           "at 2026.8.3; the hop waits for it"))
    check("pick_line: an older line climbs one line per press (2026.5 → 2026.8, not 2026.11)",
          pick_line("2026.5", AHEAD, "2026.5.7", True), ("2026.8", "2026.5 → 2026.8", None))
    check("pick_line: lines compare by number, never by text (2025.12 → 2026.2)",
          pick_line("2025.12", AHEAD, "2025.12.6", True), ("2026.2", "2025.12 → 2026.2", None))
    for args, why in ((("2026.8", AHEAD, "2026.5.7", True), "not a patch of line 2026.8"),
                      (("2026.8", AHEAD, "2026.8.9", True), "above every listed 2026.8.* tag"),
                      (("2026.8", [t for t in AHEAD if not t.startswith("2026.8.")], "2026.8.3",
                        True), "above every listed 2026.8.* tag"),
                      (("alpine", AHEAD, "1.0.0", True), "not a release-line tag")):
        try:
            pick_line(*args)
            check("pick_line: raises (a hold) — %s" % why, "no raise", "raise")
        except ValueError as e:
            check("pick_line: raises (a hold) — %s" % why, why in str(e), True)
    check("line_target_refusal: a newer release passes, and so does its own digest refresh",
          (line_target_refusal("2026.11.0", "2026.11.0", "2026.8.3"),
           line_target_refusal("2026.8.3", "2026.8.3", "2026.8.3")), (None, None))
    check("line_target_refusal: a pre-release is refused though its numeric run is newer",
          line_target_refusal("2026.11.0", "2026.11.0-rc1", "2026.8.3"),
          "the target carries a pre-release version ('2026.11.0-rc1') — never taken")
    check("line_target_refusal: backwards is refused",
          line_target_refusal("2026.8.2", "2026.8.2", "2026.8.3"),
          "the target 2026.8.2 is older than the running 2026.8.3 — never backwards; the way "
          "back is a restore")
    check("parse_tracking: the line rider on a release-line tag",
          parse_tracking('  trackedTag = "2026.8";\n'
                         '  versionFrom = "label:org.opencontainers.image.version";\n'
                         '  majors = "line";\n')["majors"], "line")
    for lead, why in (('  trackedTag = "*.*";\n  versionFrom = "tag";\n  majors = "line";\n',
                       "a shape"),
                      ('  trackedTag = "alpine";\n  versionFrom = "env:V";\n  majors = "line";\n',
                       "a floating name"),
                      ('  trackedTag = "34-fpm";\n  versionFrom = "env:V";\n  majors = "line";\n',
                       "a major-bounded name")):
        try:
            parse_tracking(lead)
            check("parse_tracking: the line rider refused on %s" % why, "no raise", "raise")
        except ValueError as e:
            check("parse_tracking: the line rider refused on %s" % why,
                  'majors = "line" needs a release-line name tag' in str(e), True)
    check("lockstep_rewrite: exactly one copy moves",
          lockstep_rewrite("  name: kestra/kestra:v1.3.33@sha256:aa\n", "kestra/kestra:v1.3.33@sha256:aa",
                           "kestra/kestra:v1.3.37@sha256:bb"),
          "  name: kestra/kestra:v1.3.37@sha256:bb\n")
    for txt, n in (("", 0), ("x kestra/kestra:v1@a\ny kestra/kestra:v1@a\n", 2)):
        try:
            lockstep_rewrite(txt, "kestra/kestra:v1@a", "z")
            check("lockstep_rewrite: %d copies refuse" % n, "no raise", "raise")
        except ValueError as e:
            check("lockstep_rewrite: %d copies refuse" % n, "found %d times" % n in str(e), True)
    check("config_drift: Env is the overlay's, everything else must agree",
          config_drift({"config": {"Env": ["A=1"], "WorkingDir": "/w", "Cmd": ["a"]}},
                       {"config": {"Env": ["A=2"], "WorkingDir": "/x", "Cmd": ["a"],
                                   "StopSignal": "SIGQUIT"}}),
          ["StopSignal", "WorkingDir"])
    two = ("{ pkgs }:\n# prose naming pkgs.dockerTools.pullImage never cuts\n{\n"
           "  a = let\n    trackedTag = \"v*.*.*\";\n    versionFrom = \"tag\";\n"
           "  in pkgs.dockerTools.pullImage {\n    imageName = \"x/a\";\n  };\n"
           "  b = pkgs.dockerTools.pullImage {\n    imageName = \"x/b\";\n  };\n}\n")
    parts = split_recipes(two)
    check("split_recipes: two calls → three parts, contract in the part before its call",
          (len(parts), parse_tracking(parts[0])["tag"], parse_tracking(parts[1]),
           _recipe_attr(parts[1], "imageName"), _recipe_attr(parts[2], "imageName")),
          (3, "v*.*.*", None, "x/a", "x/b"))
    try:
        split_recipes("{ pkgs }: 1")
        check("split_recipes: no call raises", "no raise", "raise")
    except ValueError:
        check("split_recipes: no call raises", "raise", "raise")
    check("parse_tracking: a shape takes versionFrom tag and the optional lines",
          parse_tracking('let\n  trackedTag = "v*.*.*";\n  versionFrom = "tag";\n'
                         '  lockstep = "ci/forge-gate.yml";\n'
                         '  landingBar = "services_exec-heartbeat";\n'
                         '  baseConfig = "restated";\nin\n'),
          {"tag": "v*.*.*", "route": ("tag", ""), "lockstep": "ci/forge-gate.yml",
           "bar": "services_exec-heartbeat", "base_config": "restated",
           "majors": None})
    for bad, why in (('trackedTag = "v*.*.*";\nversionFrom = "env:X";', "shape"),
                     ('trackedTag = "alpine";\nversionFrom = "tag";', "env:<NAME> or label"),
                     ('trackedTag = "alpine";\nversionFrom = "env:X";\nbaseConfig = "no";', "restated"),
                     ('trackedTag = "alpine";', "without versionFrom")):
        try:
            parse_tracking(bad)
            check("parse_tracking refuses: %s" % why, "no raise", "raise")
        except ValueError as e:
            check("parse_tracking refuses: %s" % why, why in str(e), True)

    ws = tempfile.mkdtemp(prefix="press-walk-")
    os.makedirs(os.path.join(ws, "modules"))
    os.makedirs(os.path.join(ws, "app", "x"))
    os.makedirs(os.path.join(ws, "ci"))
    OLD, NEW = "sha256:" + "a" * 64, "sha256:" + "b" * 64

    def recipe_text(image, tag, route, digest, final, label, extra="", attr=None):
        """One recipe: the contract in a `let` above the call (`extra` adds contract
        lines), the argument set below — as an attribute of a pair file when `attr`."""
        lead = 'let\n  trackedTag = "%s";\n  versionFrom = "%s";\n%sin\n' % (tag, route, extra)
        call = ('pkgs.dockerTools.pullImage {\n  imageName = "%s";\n'
                '  imageDigest = "%s";\n  hash = "sha256-old=";\n'
                '  finalImageName = "%s";\n  finalImageTag = "%s-%s";\n'
                '  os = "linux";\n  arch = "amd64";\n}'
                % (image, digest, final, label, digest.removeprefix("sha256:")[:12]))
        if attr:
            return "  %s = %s%s;\n" % (attr, lead.replace("\n", "\n  "), call)
        return "{ pkgs }:\n" + lead + call + "\n"

    def seed(rel, *a, **k):
        with open(os.path.join(ws, rel), "w") as f:
            f.write(recipe_text(*a, **k))

    GATE_LINE = "    name: kestra/kestra:v1.3.33@%s\n" % OLD

    def seed_all(gate=GATE_LINE):
        seed("modules/nginx-alpine-image.nix", "nginx", "alpine", "env:NGINX_VERSION",
             OLD, "nginx", "1.31.3-alpine")
        seed("modules/postgres-alpine-image.nix", "postgres", "18-alpine",
             "env:PG_VERSION", NEW, "postgres-alpine", "18.6-alpine")
        seed("app/x/dark-image.nix", "ghcr.io/x/dark", "latest",
             "label:org.opencontainers.image.version", OLD, "dark", "1.0.0")
        seed("app/x/mute-image.nix", "quay.io/x/mute", "latest", "env:MUTE_VERSION",
             OLD, "mute", "1.0.0")
        seed("app/x/gone-image.nix", "gone", "vanished", "env:GONE_VERSION",
             OLD, "gone", "1.0.0")
        # part 2: a version-tag customer with a lockstep file and a landing bar (kestra)
        seed("app/x/kes-image.nix", "kestra/kestra", "v*.*.*", "tag", OLD, "kestra",
             "v1.3.33", extra='  lockstep = "ci/forge-gate.yml";\n'
                              '  landingBar = "services_exec-heartbeat";\n')
        with open(os.path.join(ws, "ci/forge-gate.yml"), "w") as f:
            f.write("kestra-validate:\n  image:\n" + gate + '    entrypoint: [""]\n')
        # a bounded name tag whose recipe RESTATES the base's config (nextcloud)
        seed("app/x/nc-image.nix", "nextcloud", "34-fpm", "env:NEXTCLOUD_VERSION", OLD,
             "nextcloud-base", "34-fpm", extra='  baseConfig = "restated";\n')
        # session 26: the major-hop rider — the successor exists (and so does N+2, which
        # must never be proposed), the base config agrees; and a rider whose successor
        # probe cannot be read: a hold by name, never a guess
        seed("app/x/nchop-image.nix", "x/nchop", "34-fpm", "env:NEXTCLOUD_VERSION", OLD,
             "nchop", "34.0.3-fpm", extra='  baseConfig = "restated";\n  majors = "hop";\n')
        seed("app/x/ncprobe-image.nix", "x/ncprobe", "34-fpm", "env:NEXTCLOUD_VERSION", OLD,
             "ncprobe", "34.0.3-fpm", extra='  majors = "hop";\n')
        # the pair: two recipes in ONE file (ytqueue), the second already current
        with open(os.path.join(ws, "app/x/pair-image.nix"), "w") as f:
            f.write("{ pkgs }:\n# one file for the pair — pkgs.dockerTools.pullImage twice\n{\n"
                    + recipe_text("ghcr.io/x/ytp", "v*.*.*", "tag", OLD, "ytptube",
                                  "v2.6.7", attr="ytptube")
                    + recipe_text("x/bg", "*.*.*", "tag", NEW, "bgutil", "1.3.2",
                                  attr="bgutil")
                    + "}\n")
        with open(os.path.join(ws, "app/x/minecraft-image.nix"), "w") as f:
            f.write(seeded_recipe)  # no trackedTag: the opt-out
        with open(os.path.join(ws, SIDECAR_RECIPE), "w") as f:
            f.write(seeded_recipe.replace("gitlab/gitlab-ee", "netbirdio/netbird")
                    .replace('"gitlab-ee"', '"netbird"')
                    .replace("19.2.2-ee.0-aaaa11112222", "0.77.0-aaaa11112222"))
    seed_all()

    class _Resp:
        def __init__(self, body=b"", headers=None):
            self.body, self.headers = body, headers or {}
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return self.body

    class _RegErr(urllib.error.HTTPError):
        def __init__(self, code, hdrs=None):
            super().__init__("u", code, "err", hdrs or {}, None)
        def read(self):
            return b""

    PLAT, CFG = "sha256:" + "e" * 64, "sha256:" + "f" * 64
    PLAT_OLD, CFG_OLD = "sha256:" + "c" * 64, "sha256:" + "0" * 64
    NBD = "sha256:" + "9" * 64
    HOP, PLAT_HOP, CFG_HOP = ("sha256:" + "5" * 64, "sha256:" + "7" * 64,
                              "sha256:" + "8" * 64)  # the 35-fpm hop's index/platform/config
    calls = {"auth": 0}
    drift = {"on": False}
    # tags/list per repo, in PAGES: a second page = a Link header on the first (Docker Hub
    # sorts lexically and cuts at 1000, so the newest release sits on a later page).
    TAGS = {"kestra/kestra": [["develop", "latest", "latest-lts", "v1.3", "v1.3.33",
                               "v2.0.0-rc14"],
                              ["1.4", "1.3.40-full", "v1.3.37", "v1.3.37-no-plugins"]],
            "x/ytp": [["latest", "master", "sha-abc", "v2.6.7", "v2.7.2", "v2.7.2-amd64"]],
            "x/bg": [["1.3.1", "1.3.2", "1.3.2-node", "latest", "master-node"]],
            "nixos/nix": [["2.34.8", "2.34.8-amd64", "2.35.2", "2.35.2-amd64", "latest",
                           "master"]]}

    def _tags_page(url):
        for repo, pages in TAGS.items():
            if "/v2/%s/tags/list" % repo in url:
                m = re.search(r"last=(\d+)", url)
                idx = int(m.group(1)) if m else 0
                hdr = ({"Link": '</v2/%s/tags/list?last=%d&n=1000>; rel="next"' % (repo, idx + 1)}
                       if idx + 1 < len(pages) else {})
                return _Resp(json.dumps({"tags": pages[idx]}).encode(), hdr)
        if "/v2/x/loop/tags/list" in url:
            return _Resp(json.dumps({"tags": ["1.0.0"]}).encode(),
                         {"Link": '</v2/x/loop/tags/list?last=z&n=1000>; rel="next"'})
        raise _RegErr(404)

    def _registry_stub(req, *a, **k):
        url, m = req.full_url, req.get_method()
        if url.startswith("https://auth.example/token?"):
            calls["auth"] += 1
            return _Resp(b'{"token": "tok"}')
        if not req.get_header("Authorization"):
            raise _RegErr(401, {"WWW-Authenticate":
                                'Bearer realm="https://auth.example/token",'
                                'service="reg",scope="repository:x:pull"'})
        if "/x/dark/" in url:
            raise _RegErr(500)
        if "/tags/list" in url:
            return _tags_page(url)
        if "/x/ncprobe/manifests/35-fpm" in url:
            raise _RegErr(500)
        if "/x/nchop/manifests/36-fpm" in url:
            return _Resp(headers={"Docker-Content-Digest": "sha256:" + "6" * 64})
        if "/x/nchop/manifests/35-fpm" in url:
            return _Resp(headers={"Docker-Content-Digest": HOP})
        if url.endswith("/manifests/" + HOP):
            return _Resp(json.dumps({"manifests": [
                {"digest": PLAT_HOP, "platform": {"os": "linux", "architecture": "amd64"}}]}).encode())
        if url.endswith("/manifests/" + PLAT_HOP):
            return _Resp(json.dumps({"config": {"digest": CFG_HOP}}).encode())
        if url.endswith("/blobs/" + CFG_HOP):
            return _Resp(json.dumps({"config": {
                "Env": ["NEXTCLOUD_VERSION=35.0.0"], "Labels": {},
                "WorkingDir": "/var/www/html"}}).encode())
        if url.endswith("/manifests/19-alpine"):
            return _Resp(headers={"Docker-Content-Digest": "sha256:" + "1" * 64})
        if url.endswith("/manifests/18-alpine"):
            return _Resp(headers={"Docker-Content-Digest": NEW})
        if url.endswith("/manifests/0.77.1"):
            return _Resp(headers={"Docker-Content-Digest": NBD})
        if any(url.endswith("/manifests/" + x) for x in
               ("alpine", "latest", "v1.3.37", "v2.7.2", "1.3.2", "34-fpm",
                "3.12-alpine", "3.13-alpine", "rootless", "2.35.2")):
            return _Resp(headers={"Docker-Content-Digest": NEW})
        if url.endswith("/manifests/" + NEW):
            return _Resp(json.dumps({"manifests": [
                {"digest": "sha256:" + "d" * 64, "platform": {"os": "linux", "architecture": "arm64"}},
                {"digest": PLAT, "platform": {"os": "linux", "architecture": "amd64"}}]}).encode())
        if url.endswith("/manifests/" + OLD):
            return _Resp(json.dumps({"manifests": [
                {"digest": PLAT_OLD, "platform": {"os": "linux", "architecture": "amd64"}}]}).encode())
        if url.endswith("/manifests/" + PLAT):
            return _Resp(json.dumps({"config": {"digest": CFG}}).encode())
        if url.endswith("/manifests/" + PLAT_OLD):
            return _Resp(json.dumps({"config": {"digest": CFG_OLD}}).encode())
        if url.endswith("/blobs/" + CFG):
            return _Resp(json.dumps({"config": {
                "Env": ["NGINX_VERSION=1.31.5", "NEXTCLOUD_VERSION=34.0.3"],
                "Labels": {}, "WorkingDir": "/var/www/html"}}).encode())
        if url.endswith("/blobs/" + CFG_OLD):
            return _Resp(json.dumps({"config": {
                "Env": ["NEXTCLOUD_VERSION=34.0.2"], "Labels": {},
                "WorkingDir": "/elsewhere" if drift["on"] else "/var/www/html"}}).encode())
        raise _RegErr(404)

    real_urlopen, real_prefetch, real_host_v = (urllib.request.urlopen, prefetch_image,
                                                host_netbird_version)
    saved_wd, saved_sf = WORK_DIR, STATE_FILE
    # The WHOLE run state is snapshotted and restored (the rebase block's pattern): this
    # block's write_state calls land in the in-memory `_state` even though STATE_FILE is
    # redirected, and a two-key restore let a self-test "6-bar … green" point ride the
    # real press's first flush onto the wall (measured 2026-09-03 17:22Z, the first press
    # after part 2 — the hub showed a landing bar met before the resolve had finished).
    saved_state = json.loads(json.dumps(_state))
    globals()["WORK_DIR"] = ws
    globals()["STATE_FILE"] = os.path.join(ws, "state.json")  # the walk writes state lines
    urllib.request.urlopen = _registry_stub
    err = sys.stderr
    sys.stderr = io.StringIO()
    try:
        check("registry.tags walks every page (the Link header)",
              Registry("kestra/kestra").tags(),
              ["develop", "latest", "latest-lts", "v1.3", "v1.3.33", "v2.0.0-rc14",
               "1.4", "1.3.40-full", "v1.3.37", "v1.3.37-no-plugins"])
        try:
            Registry("x/loop").tags(max_pages=2)
            check("registry.tags: an endless Link hits the page cap", "no raise", "raise")
        except ValueError as e:
            check("registry.tags: an endless Link hits the page cap",
                  "more than 2 pages" in str(e), True)
        calls["auth"] = 0
        # dry: the decisions, nothing written
        wrote = resolve_recipes(dry=True)
        rs = _state["recipes"]
        check("walk (dry): nothing written", wrote, [])
        check("walk: the opt-out is skipped; eleven customers walked, the pair as two keys",
              sorted(rs), ["app/x/dark-image.nix", "app/x/gone-image.nix",
                           "app/x/kes-image.nix", "app/x/mute-image.nix",
                           "app/x/nc-image.nix", "app/x/nchop-image.nix",
                           "app/x/ncprobe-image.nix", "app/x/pair-image.nix#bgutil",
                           "app/x/pair-image.nix#ytptube", "modules/nginx-alpine-image.nix",
                           "modules/postgres-alpine-image.nix"])
        check("walk: the token challenge is answered once per image (pull scope is per "
              "repository on the Hub), never repeated inside one image's reads",
              calls["auth"], 11)
        check("walk: a vanished tracked tag holds by name and says which tag",
              (rs["app/x/gone-image.nix"]["outcome"],
               "library/gone:vanished not found" in rs["app/x/gone-image.nix"]["reason"]),
              ("held", True))
        check("walk (dry): moved tag → target label from the config blob",
              (rs["modules/nginx-alpine-image.nix"]["outcome"],
               rs["modules/nginx-alpine-image.nix"]["target"],
               rs["modules/nginx-alpine-image.nix"]["digest"]),
              ("dry", "1.31.5-alpine", NEW))
        check("walk: same digest → current, and the bounded tag names its successor",
              (rs["modules/postgres-alpine-image.nix"]["outcome"],
               "postgres:19-alpine exists" in rs["modules/postgres-alpine-image.nix"].get("successor", "")),
              ("current", True))
        check("walk: an unreadable manifest holds THAT recipe by name",
              (rs["app/x/dark-image.nix"]["outcome"], rs["app/x/dark-image.nix"]["name"],
               "500" in rs["app/x/dark-image.nix"]["reason"]),
              ("held", "dark", True))
        check("walk: an unreadable version holds by name",
              (rs["app/x/mute-image.nix"]["outcome"],
               "MUTE_VERSION" in rs["app/x/mute-image.nix"]["reason"]),
              ("held", True))
        k = rs["app/x/kes-image.nix"]
        check("walk (dry): the version-tag class picks the highest release tag across pages, "
              "keeps the v, names its lockstep file and its bar, warns about the outsider",
              (k["outcome"], k["tracked"], k["target"], k["digest"], k["lockstep"], k["bar"],
               k["outside"]),
              ("dry", "kestra/kestra:v1.3.37", "v1.3.37", NEW, "ci/forge-gate.yml",
               "services_exec-heartbeat", "newer-looking tag(s) outside shape v*.*.*: 1.3.40-full"))
        check("walk (dry): the pair — one recipe moves, the other is current, both keyed",
              (rs["app/x/pair-image.nix#ytptube"]["outcome"],
               rs["app/x/pair-image.nix#ytptube"]["target"],
               rs["app/x/pair-image.nix#bgutil"]["outcome"],
               rs["app/x/pair-image.nix#bgutil"]["tracked"]),
              ("dry", "v2.7.2", "current", "x/bg:1.3.2"))
        n = rs["app/x/nc-image.nix"]
        check("walk (dry): a bounded name tag with a restated base config moves when the "
              "config agrees, the label gaining the version",
              (n["outcome"], n["target"], n.get("successor")), ("dry", "34.0.3-fpm", None))
        hp = rs["app/x/nchop-image.nix"]
        check("walk (dry): the majors rider hops to the successor — never N+2 — the version "
              "from the new image, the label keeping its suffix, the hop named",
              (hp["outcome"], hp["tracked"], hp["target"], hp["digest"], hp["major_hop"],
               hp.get("successor")),
              ("dry", "x/nchop:35-fpm", "35.0.0-fpm", HOP, "34 → 35", None))
        check("walk: an unreadable successor probe holds the rider's recipe by name",
              (rs["app/x/ncprobe-image.nix"]["outcome"],
               "successor probe 35-fpm failed: HTTP 500" in rs["app/x/ncprobe-image.nix"]["reason"]),
              ("held", True))
        check("walk: recipes summary names every surface, the pair as one clause",
              recipes_summary(),
              "recipes: dark HELD (HTTP Error 500: err); "
              "gone HELD (library/gone:vanished not found on registry-1.docker.io — tracked tag gone?); "
              "kestra v1.3.33 → v1.3.37 (dry) (+ci/forge-gate.yml, bar services_exec-heartbeat pending) "
              "⚠ newer-looking tag(s) outside shape v*.*.*: 1.3.40-full; "
              "mute HELD (version unreadable via env:MUTE_VERSION (got '')); "
              "nextcloud-base 34-fpm → 34.0.3-fpm (dry); "
              "nchop 34.0.3-fpm → 35.0.0-fpm (dry) (major hop 34 → 35); "
              "ncprobe HELD (successor probe 35-fpm failed: HTTP 500 — the hop decision is "
              "unknown); "
              "pair(x): bgutil current (1.3.2), ytptube v2.6.7 → v2.7.2 (dry); "
              "nginx 1.31.3-alpine → 1.31.5-alpine (dry); "
              "postgres-alpine current (18.6-alpine) ⚠ postgres:19-alpine exists — this tag "
              "stays inside its major by mechanism; the major hop is the runbook's")
        # real: prefetch stubbed, the pin lines rewritten, the lockstep copy moved with them
        globals()["prefetch_image"] = lambda *a, **k: "sha256-new="
        wrote = resolve_recipes(dry=False)
        check("walk: the moved recipes and the lockstep file are returned for the commit",
              wrote, ["app/x/kes-image.nix", "app/x/nc-image.nix", "app/x/nchop-image.nix",
                      "app/x/pair-image.nix", "ci/forge-gate.yml",
                      "modules/nginx-alpine-image.nix"])
        got = parse_recipe(open(os.path.join(ws, "modules/nginx-alpine-image.nix")).read())
        check("walk: the recipe's three pin lines are rewritten, the contract lines kept",
              (got["imageDigest"], got["finalImageTag"],
               parse_tracking(open(os.path.join(ws, "modules/nginx-alpine-image.nix")).read())),
              (NEW, "1.31.5-alpine-bbbbbbbbbbbb",
               {"tag": "alpine", "route": ("env", "NGINX_VERSION"), "lockstep": None,
                "bar": None, "base_config": None, "majors": None}))
        gate = open(os.path.join(ws, "ci/forge-gate.yml")).read()
        check("walk: the lockstep file carries the new pin and not the old",
              (parse_recipe(open(os.path.join(ws, "app/x/kes-image.nix")).read())["finalImageTag"],
               "kestra/kestra:v1.3.37@%s" % NEW in gate, OLD in gate),
              ("v1.3.37-bbbbbbbbbbbb", True, False))
        pp = split_recipes(open(os.path.join(ws, "app/x/pair-image.nix")).read())
        check("walk: in the pair file only the moved recipe's block changed",
              (parse_recipe(pp[1])["finalImageTag"], parse_recipe(pp[2])["finalImageTag"],
               parse_recipe(pp[2])["imageDigest"]),
              ("v2.7.2-bbbbbbbbbbbb", "1.3.2-bbbbbbbbbbbb", NEW))
        check("walk: the restated-config recipe moved to the versioned label",
              parse_recipe(open(os.path.join(ws, "app/x/nc-image.nix")).read())["finalImageTag"],
              "34.0.3-fpm-bbbbbbbbbbbb")
        hop_txt = open(os.path.join(ws, "app/x/nchop-image.nix")).read()
        check("walk: the hop moved the three pin lines AND the trackedTag line, the other "
              "contract lines kept — the next press walks inside 35",
              (parse_recipe(hop_txt)["finalImageTag"], parse_recipe(hop_txt)["imageDigest"],
               parse_tracking(hop_txt)),
              ("35.0.0-fpm-555555555555", HOP,
               {"tag": "35-fpm", "route": ("env", "NEXTCLOUD_VERSION"), "lockstep": None,
                "bar": None, "base_config": "restated", "majors": "hop"}))
        check("walk: the title names only what moved", recipes_title_suffix(),
              "; recipes: kestra, nextcloud-base, nchop, ytptube, nginx")
        check("walk: the receipt after a landing shows the bar met",
              _recipe_line({"name": "kestra", "outcome": "moved", "current": "v1.3.33",
                            "target": "v1.3.37", "lockstep": "ci/forge-gate.yml",
                            "bar": "services_exec-heartbeat", "bar_met": "16:52Z"}),
              "kestra v1.3.33 → v1.3.37 (+ci/forge-gate.yml, bar services_exec-heartbeat met 16:52Z)")
        _state["recipes"] = {"m": {"name": "postgres", "outcome": "moved",
                                   "current": "18.6", "target": "18.6"}}
        check("walk: a same-version rebuild reads as a digest refresh",
              recipes_summary(), "recipes: postgres 18.6 digest refresh")
        # a failed prefetch holds and leaves the file untouched
        seed_all()

        def _boom(*a, **k):
            raise ValueError("nix-prefetch-docker rc=1: boom")
        globals()["prefetch_image"] = _boom
        wrote = resolve_recipes(dry=False)
        check("walk: a failed prefetch holds by name and writes nothing",
              (wrote, _state["recipes"]["modules/nginx-alpine-image.nix"]["outcome"],
               parse_recipe(open(os.path.join(ws, "modules/nginx-alpine-image.nix")).read())["imageDigest"],
               OLD in open(os.path.join(ws, "ci/forge-gate.yml")).read()),
              ([], "held", OLD, True))
        # a lockstep file without its copy holds the recipe BEFORE anything is written
        seed_all(gate="    name: kestra/kestra:v1.3.30@%s\n" % OLD)
        resolve_recipes(dry=True)
        check("walk: a missing lockstep copy holds by name, naming the count",
              (_state["recipes"]["app/x/kes-image.nix"]["outcome"],
               "found 0 times" in _state["recipes"]["app/x/kes-image.nix"]["reason"]),
              ("held", True))
        # a drifted base config holds the restated recipe, naming the field
        seed_all()
        drift["on"] = True
        resolve_recipes(dry=True)
        check("walk: a drifted base config holds by name and names the field",
              (_state["recipes"]["app/x/nc-image.nix"]["outcome"],
               "drifted (WorkingDir)" in _state["recipes"]["app/x/nc-image.nix"]["reason"]),
              ("held", True))
        drift["on"] = False
        # the landing bar: pure verdicts, then the wait with a stubbed Gatus
        T0 = _parse_ts("2026-09-03T16:00:00Z")
        res = [{"timestamp": "2026-09-03T15:50:03Z", "success": True},
               {"timestamp": "2026-09-03T16:05:03Z", "success": False},
               {"timestamp": "2026-09-03T16:10:03Z", "success": True}]
        check("bar_result: the newest result stamped after the landing, green or red — never an older one",
              ((bar_result(res, T0) or {}).get("timestamp"), (bar_result(res[:2], T0) or {}).get("success"),
               bar_result(res[:1], T0), bar_result([], T0)),
              ("2026-09-03T16:10:03Z", False, None, None))
        check("boot_time: /proc/stat's btime, and None when the text has none",
              (boot_time("cpu  1 2 3\nbtime 1790000000\nprocesses 7\n"), boot_time("cpu  1 2 3\n")),
              (1790000000.0, None))
        _state["recipes"] = {"app/x/kes-image.nix": {"name": "kestra", "outcome": "moved",
                                                     "bar": "services_exec-heartbeat"},
                             "m": {"name": "nginx", "outcome": "moved"}}
        check("landing_bars: only moved recipes with a bar",
              landing_bars(_state["recipes"]),
              [("app/x/kes-image.nix", "kestra", "services_exec-heartbeat")])
        real_gatus, real_poll = gatus_results, BAR_POLL_S
        globals()["BAR_POLL_S"] = 0
        globals()["gatus_results"] = lambda key: res if key == "services_exec-heartbeat" else []
        check("wait_landing_bars: a fresh green meets the bar and the row records it",
              (wait_landing_bars(landing_bars(_state["recipes"]), T0),
               _state["recipes"]["app/x/kes-image.nix"].get("bar_met")),
              (None, "2026-09-03T16:10:03Z"))
        # A fresh red ends the wait at the first read that sees it, in the row's own words. The stub
        # turns green on its second call, so a wait that ignored the red would pass the bar instead
        # of hanging — the check then fails by name.
        red = dict(res[1], errors=["FAIL reset: the right code leads to a new password"])
        reads = []

        def _gatus_red_then_green(key):
            reads.append(key)
            return [res[0], red] if len(reads) == 1 else res
        globals()["gatus_results"] = _gatus_red_then_green
        reason = wait_landing_bars(landing_bars(_state["recipes"]), T0, max_s=3600)
        check("wait_landing_bars: a fresh red fails the bar at once, in the row's own words",
              ("kestra landed and services_exec-heartbeat went RED at 2026-09-03T16:05:03Z" in (reason or ""),
               "the right code leads to a new password" in (reason or ""), len(reads)),
              (True, True, 1))
        globals()["gatus_results"] = lambda key: res[:1]
        reason = wait_landing_bars(landing_bars(_state["recipes"]), T0, max_s=0)
        check("wait_landing_bars: no fresh result by the bound → the reason names the work",
              ("kestra landed but services_exec-heartbeat produced no result since msa2 booted" in (reason or ""),
               "1.3.28" in (reason or "")), (True, True))

        def _gatus_dark(key):
            raise OSError("dark")
        globals()["gatus_results"] = _gatus_dark
        reason = wait_landing_bars(landing_bars(_state["recipes"]), T0, max_s=0)
        check("wait_landing_bars: an unreadable Gatus is named in the reason, never read as met",
              "last read failed: OSError: dark" in (reason or ""), True)
        globals()["gatus_results"], globals()["BAR_POLL_S"] = real_gatus, real_poll
        # the sidecar: derived from the host agent, one registry read for the digest
        globals()["host_netbird_version"] = lambda: "0.77.1"
        check("sidecar (dry): host newer → would move to the host's version",
              (resolve_netbird(dry=True), _state["netbird"]["outcome"],
               _state["netbird"]["target"], _state["netbird"]["digest"]),
              ([], "dry", "0.77.1", NBD))
        globals()["prefetch_image"] = lambda *a, **k: "sha256-nb="
        check("sidecar: hop rewrites the recipe at the host's version",
              (resolve_netbird(dry=False),
               parse_recipe(open(os.path.join(ws, SIDECAR_RECIPE)).read())["finalImageTag"]),
              ([SIDECAR_RECIPE], "0.77.1-999999999999"))
        check("sidecar title suffix", recipes_title_suffix().startswith("; sidecar 0.77.0 → 0.77.1"), True)
        check("sidecar: now current",
              (resolve_netbird(dry=True), _state["netbird"]["outcome"]), ([], "current"))
        globals()["host_netbird_version"] = lambda: "0.76.0"
        check("sidecar: an OLDER host holds by name (never backwards)",
              (resolve_netbird(dry=True), _state["netbird"]["outcome"]), ([], "held"))

        def _no_eval():
            raise ValueError("nix eval rc=1")
        globals()["host_netbird_version"] = _no_eval
        check("sidecar: an unreadable host version holds by name",
              (resolve_netbird(dry=True), _state["netbird"]["outcome"],
               "nix eval" in _state["netbird"]["reason"]), ([], "held", True))

        # --- the release-line rider ([[press-release-lines]]): its own workspace and stub --
        # One image per case, the recipes all at 2026.8.3: a moved line tag with the next line
        # out (the patch first), the newest patch with two lines out (the smallest), the hop
        # target a pre-release, an unreadable tag list, nothing above, and a line tag moved
        # backwards. Then the real write, and a second press: each takes the next step.
        wsl = tempfile.mkdtemp(prefix="press-lines-")
        os.makedirs(os.path.join(wsl, "app", "x"))
        L83, L84, L110, LRC, L82, L272 = ("sha256:" + c * 64 for c in "234678")
        L_VER = {L83: "2026.8.3", L84: "2026.8.4", L110: "2026.11.0", LRC: "2026.11.0-rc1",
                 L82: "2026.8.2", L272: "2027.2.0"}
        L_REPOS = {  # repo: (tags/list, or None for a 500; the tags' digests now)
            "x/akpatch": (["2026.8", "2026.8.3", "2026.8.4", "2026.11", "2026.11.0"],
                          {"2026.8": L84, "2026.11": L110}),
            "x/akhop": (["2026.8", "2026.8.3", "2026.11", "2026.11.0", "2027.2", "2027.2.0"],
                        {"2026.8": L83, "2026.11": L110, "2027.2": L272}),
            "x/akrc": (["2026.8", "2026.8.3", "2026.11"], {"2026.8": L83, "2026.11": LRC}),
            "x/akdark": (None, {"2026.8": L83}),
            "x/akcur": (["2026.8", "2026.8.0-rc5", "2026.8.3", "gh-main"], {"2026.8": L83}),
            "x/akback": (["2026.8", "2026.8.2", "2026.8.3"], {"2026.8": L82}),
        }

        def _line_stub(req, *a, **k):
            url = req.full_url
            if url.startswith("https://auth.example/token?"):
                return _Resp(b'{"token": "tok"}')
            if not req.get_header("Authorization"):
                raise _RegErr(401, {"WWW-Authenticate":
                                    'Bearer realm="https://auth.example/token",'
                                    'service="reg",scope="repository:x:pull"'})
            for repo, (tags, heads) in L_REPOS.items():
                if "/v2/%s/tags/list" % repo in url:
                    if tags is None:
                        raise _RegErr(500)
                    return _Resp(json.dumps({"tags": tags}).encode())
                for tg, dg in heads.items():
                    if url.endswith("/v2/%s/manifests/%s" % (repo, tg)):
                        return _Resp(headers={"Docker-Content-Digest": dg})
            for dg, ver in L_VER.items():
                if url.endswith("/manifests/" + dg):
                    return _Resp(json.dumps({"manifests": [
                        {"digest": "sha256:plat-" + ver,
                         "platform": {"os": "linux", "architecture": "amd64"}}]}).encode())
                if url.endswith("/manifests/sha256:plat-" + ver):
                    return _Resp(json.dumps({"config": {"digest": "sha256:cfg-" + ver}}).encode())
                if url.endswith("/blobs/sha256:cfg-" + ver):
                    return _Resp(json.dumps({"config": {"Labels": {
                        "org.opencontainers.image.version": ver}}}).encode())
            raise _RegErr(404)

        LINE_LEAD = '  majors = "line";\n'
        # the patch and the hop each carry a lockstep copy, both in ONE gate file — Authentik's
        # shape ([[authentik-walk-in-gate]]): a label route and a line hop moving their copies
        LOCK_LEAD = '  lockstep = "ci/forge-gate.yml";\n'
        for nm in ("akpatch", "akhop", "akrc", "akdark", "akcur", "akback"):
            with open(os.path.join(wsl, "app/x/%s-image.nix" % nm), "w") as f:
                f.write(recipe_text("x/" + nm, "2026.8", "label:org.opencontainers.image.version",
                                    L83, nm, "2026.8.3",
                                    extra=LINE_LEAD + (LOCK_LEAD if nm in ("akpatch", "akhop")
                                                       else "")))
        os.makedirs(os.path.join(wsl, "ci"))
        with open(os.path.join(wsl, "ci/forge-gate.yml"), "w") as f:
            f.write("walk-patch:\n  image:\n    name: x/akpatch:2026.8.3@%s\n"
                    "walk-hop:\n  image:\n    name: x/akhop:2026.8.3@%s\n" % (L83, L83))
        globals()["WORK_DIR"] = wsl
        urllib.request.urlopen = _line_stub

        def lrow(nm, *fields):
            """One case's fields from the walk's rows — .get() all the way, so a regression
            is reported by the check's NAME and never ends the self-test in a KeyError."""
            got = {os.path.basename(kk).removesuffix("-image.nix"): v
                   for kk, v in (_state.get("recipes") or {}).items()}.get(nm, {})
            return tuple(got.get(f) if f != "reason" else got.get(f, "") for f in fields)

        try:
            check("line walk (dry): nothing written", resolve_recipes(dry=True), [])
            check("line walk (dry): the line tag moved → the patch first, the hop named as "
                  "waiting",
                  lrow("akpatch", "outcome", "tracked", "target", "digest", "line_hop",
                       "line_pending"),
                  ("dry", "x/akpatch:2026.8", "2026.8.4", L84, None,
                   "line 2026.11 is out — the newest 2026.8 patch comes first"))
            check("line walk (dry): on the newest patch → the smallest line above, its newest "
                  "patch, the hop named",
                  lrow("akhop", "outcome", "tracked", "target", "digest", "line_hop"),
                  ("dry", "x/akhop:2026.11", "2026.11.0", L110, "2026.8 → 2026.11"))
            outcome, reason = lrow("akrc", "outcome", "reason")
            check("line walk: a pre-release behind the next line's tag holds by name",
                  (outcome, "pre-release version ('2026.11.0-rc1')" in reason), ("held", True))
            outcome, reason = lrow("akdark", "outcome", "reason")
            check("line walk: an unreadable tag list holds by name — the hop is never guessed",
                  (outcome, "500" in reason), ("held", True))
            check("line walk: nothing above the line → current, nothing pending",
                  lrow("akcur", "outcome", "line_pending"), ("current", None))
            outcome, reason = lrow("akback", "outcome", "reason")
            check("line walk: a line tag moved backwards holds by name — never a downgrade",
                  (outcome, "never backwards" in reason), ("held", True))
            rows = {os.path.basename(kk).removesuffix("-image.nix"): v
                    for kk, v in (_state.get("recipes") or {}).items()}
            check("line walk: the receipt names the hop, the lockstep file and the wait",
                  (_recipe_line(rows.get("akhop", {})), _recipe_line(rows.get("akpatch", {}))),
                  ("akhop 2026.8.3 → 2026.11.0 (dry) (line hop 2026.8 → 2026.11, "
                   "+ci/forge-gate.yml)",
                   "akpatch 2026.8.3 → 2026.8.4 (dry) (+ci/forge-gate.yml) ⚠ line 2026.11 is "
                   "out — the newest 2026.8 patch comes first"))
            globals()["prefetch_image"] = lambda *a, **k: "sha256-line="
            check("line walk: the hop and the patch are written with their one lockstep file, "
                  "nothing else",
                  resolve_recipes(dry=False),
                  ["app/x/akhop-image.nix", "app/x/akpatch-image.nix", "ci/forge-gate.yml"])
            gate_txt = open(os.path.join(wsl, "ci/forge-gate.yml")).read()
            check("line walk: the shared lockstep file carries both new copies — the patch's and "
                  "the hop's, each read from its label — and neither old one",
                  ("x/akpatch:2026.8.4@%s" % L84 in gate_txt, "x/akhop:2026.11.0@%s" % L110 in gate_txt,
                   "2026.8.3@" in gate_txt), (True, True, False))
            hop_txt = open(os.path.join(wsl, "app/x/akhop-image.nix")).read()
            patch_txt = open(os.path.join(wsl, "app/x/akpatch-image.nix")).read()
            check("line walk: the hop moved the pins AND the trackedTag line; the patch kept "
                  "its line",
                  (parse_recipe(hop_txt)["finalImageTag"], parse_recipe(hop_txt)["imageDigest"],
                   parse_tracking(hop_txt)["tag"], parse_tracking(hop_txt)["majors"],
                   parse_recipe(patch_txt)["finalImageTag"], parse_tracking(patch_txt)["tag"]),
                  ("2026.11.0-444444444444", L110, "2026.11", "line",
                   "2026.8.4-333333333333", "2026.8"))
            check("line walk: the title names what moved", recipes_title_suffix(),
                  "; recipes: akhop, akpatch")
            # the next press: the patched recipe now holds its line's newest patch and hops;
            # the hopped one stands on 2026.11's newest patch and takes the NEXT line, 2027.2
            resolve_recipes(dry=True)
            check("line walk, next press: the patch first, and only then the next line; one "
                  "line per press",
                  (lrow("akpatch", "tracked", "target", "line_hop"),
                   lrow("akhop", "tracked", "target", "line_hop")),
                  (("x/akpatch:2026.11", "2026.11.0", "2026.8 → 2026.11"),
                   ("x/akhop:2027.2", "2027.2.0", "2026.11 → 2027.2")))
        finally:
            globals()["WORK_DIR"] = ws
            urllib.request.urlopen = _registry_stub
            shutil.rmtree(wsl, ignore_errors=True)

        # --- the image-line homes (part 3): the walk, same stub, same workspace ---------
        os.makedirs(os.path.join(ws, "app", "kestra-flows"), exist_ok=True)
        os.makedirs(os.path.join(ws, "app", "gitlab-runner"), exist_ok=True)

        def seed_homes(second=OLD):
            with open(os.path.join(ws, "ci/diagnostics.yml"), "w") as f:
                f.write("lane:probe:\n  image: python:3.12-alpine@%s  # tracked: 3.12-alpine\n"
                        "claude:gate:\n  image: python:3.12-alpine@%s  # tracked: 3.12-alpine\n"
                        "  script:\n    - echo image: not-a-key\n" % (OLD, second))
            with open(os.path.join(ws, "ci/gate2.yml"), "w") as f:
                f.write("flake-check:\n  image: nixos/nix:2.34.8@%s  # tracked: *.*.*\n"
                        "publish:\n  image:\n    name: dnd-worker:ci   # loaded: app/dnd-worker/image.nix\n"
                        "    pull_policy: never\n  name: foo\n"
                        "stuck:\n  image: x/stuck:1@%s  # held: its volume hides a moved image\n" % (OLD, OLD))
            with open(os.path.join(ws, "app/gitlab-runner/config.toml"), "w") as f:
                f.write('[[runners]]\n  name = "manamesh-ci"\n  [runners.docker]\n'
                        '    image = "moby/buildkit:rootless@%s"  # tracked: rootless\n'
                        '[[runners]]\n  name = "manamesh-pipeline"\n  [runners.docker]\n'
                        '    image = "moby/buildkit:rootless@%s"  # tracked: rootless\n' % (OLD, OLD))
            with open(os.path.join(ws, "app/kestra-flows/heartbeat.yaml"), "w") as f:
                f.write("tasks:\n  - id: x\n    containerImage: docker.io/library/python:3.13-alpine@%s"
                        "  # tracked: 3.13-alpine\n" % NEW)
            with open(os.path.join(ws, "app/kestra-flows/probe.yaml"), "w") as f:
                f.write("tasks:\n  - id: x\n    containerImage: docker.io/library/alpine:3  # tracked: 3\n")
            with open(os.path.join(ws, "app/x/compose.yaml"), "w") as f:
                f.write("services:\n  app:\n    image: ${NGINX_IMAGE:?store-loaded}\n"
                        "  dark:\n    image: ghcr.io/x/dark:1@%s  # tracked: 1\n" % OLD)
        seed_homes()
        found = find_image_lines(ws)
        check("find_image_lines: the homes' lines by path and line — the block form's name: "
              "counted, a top-level name: and the runners' name = not, the kestra copy seen",
              [(l["path"], l["line"], l["key"], l.get("marker")) for l in found],
              [("app/gitlab-runner/config.toml", 4, "image", ("tracked", "rootless")),
               ("app/gitlab-runner/config.toml", 8, "image", ("tracked", "rootless")),
               ("app/kestra-flows/heartbeat.yaml", 3, "containerImage", ("tracked", "3.13-alpine")),
               ("app/kestra-flows/probe.yaml", 3, "containerImage", ("tracked", "3")),
               ("app/x/compose.yaml", 3, "image", None),
               ("app/x/compose.yaml", 5, "image", ("tracked", "1")),
               ("ci/diagnostics.yml", 2, "image", ("tracked", "3.12-alpine")),
               ("ci/diagnostics.yml", 4, "image", ("tracked", "3.12-alpine")),
               ("ci/forge-gate.yml", 3, "name", None),
               ("ci/gate2.yml", 2, "image", ("tracked", "*.*.*")),
               ("ci/gate2.yml", 5, "name", ("loaded", "app/dnd-worker/image.nix")),
               ("ci/gate2.yml", 9, "image", ("held", "its volume hides a moved image"))])
        wrote = resolve_images(dry=True)
        im = _state["images"]
        check("images (dry): nothing written", wrote, [])
        check("images (dry): every group's exit — grouped by image and tag, the two "
              "diagnostics lines ONE pin, a shape picked, a current group, a bare tag held "
              "before any registry read, an unreadable registry held by name",
              {k: (r["outcome"], r.get("target"), r.get("digest"), r.get("lines"), r.get("files"))
               for k, r in im.items()},
              {"python:3.12-alpine": ("dry", "3.12-alpine", NEW, 2, ["ci/diagnostics.yml"]),
               "nixos/nix:*.*.*": ("dry", "2.35.2", NEW, 1, ["ci/gate2.yml"]),
               "moby/buildkit:rootless": ("dry", "rootless", NEW, 2, ["app/gitlab-runner/config.toml"]),
               "docker.io/library/python:3.13-alpine": ("current", None, None, 1,
                                                        ["app/kestra-flows/heartbeat.yaml"]),
               "docker.io/library/alpine:3": ("held", None, None, 1, ["app/kestra-flows/probe.yaml"]),
               "ghcr.io/x/dark:1": ("held", None, None, 1, ["app/x/compose.yaml"]),
               "x/stuck:1": ("held", None, None, 1, ["ci/gate2.yml"])})
        check("images: a held line carries its declared reason, no registry read",
              im["x/stuck:1"]["reason"], "its volume hides a moved image")
        check("images: the bare tag's hold says pin it and names the line",
              im["docker.io/library/alpine:3"]["reason"].startswith(
                  "bare tag at app/kestra-flows/probe.yaml:3 — pin it (a marker is not a pin"), True)
        check("images summary: every group named, its exit and where its lines live",
              images_summary(),
              "images: docker.io/library/alpine:3 HELD (bare tag at app/kestra-flows/probe.yaml:3 "
              "— pin it (a marker is not a pin; the press moves pins, it does not create them)); "
              "docker.io/library/python:3.13-alpine current; "
              "ghcr.io/x/dark:1 HELD (HTTP Error 500: err); "
              "moby/buildkit rootless digest refresh (dry) (2 lines in app/gitlab-runner/config.toml); "
              "nixos/nix 2.34.8 → 2.35.2 (dry) (1 line in ci/gate2.yml); "
              "python 3.12-alpine digest refresh (dry) (2 lines in ci/diagnostics.yml); "
              "x/stuck:1 HELD (its volume hides a moved image)")
        wrote = resolve_images(dry=False)
        check("images: the rewritten files are returned for the commit",
              wrote, ["app/gitlab-runner/config.toml", "ci/diagnostics.yml", "ci/gate2.yml"])
        check("images: both diagnostics lines moved, markers kept, the script line untouched",
              open(os.path.join(ws, "ci/diagnostics.yml")).read(),
              "lane:probe:\n  image: python:3.12-alpine@%s  # tracked: 3.12-alpine\n"
              "claude:gate:\n  image: python:3.12-alpine@%s  # tracked: 3.12-alpine\n"
              "  script:\n    - echo image: not-a-key\n" % (NEW, NEW))
        check("images: the shape's line moved to the picked tag, the loaded block untouched",
              open(os.path.join(ws, "ci/gate2.yml")).read(),
              "flake-check:\n  image: nixos/nix:2.35.2@%s  # tracked: *.*.*\n"
              "publish:\n  image:\n    name: dnd-worker:ci   # loaded: app/dnd-worker/image.nix\n"
              "    pull_policy: never\n  name: foo\n"
              "stuck:\n  image: x/stuck:1@%s  # held: its volume hides a moved image\n" % (NEW, OLD))
        check("images: the TOML floors moved inside their quotes, the runners' names kept",
              open(os.path.join(ws, "app/gitlab-runner/config.toml")).read().count(
                  '    image = "moby/buildkit:rootless@%s"  # tracked: rootless\n' % NEW), 2)
        check("images: the title names only what moved", images_title_suffix(),
              "; images: moby/buildkit:rootless, nixos/nix:*.*.*, python:3.12-alpine")
        # a CI home's services list ([[authentik-walk-in-gate]]) — its own root, so the homes
        # above keep their numbers: `- name:` items read with their markers (a compact list
        # too), an item's own keys skipped, every other form refused by line, and a compose
        # file's `services:` map left to the compose rules
        wss = tempfile.mkdtemp(prefix="press-svc-")
        try:
            os.makedirs(os.path.join(wss, "ci"))
            os.makedirs(os.path.join(wss, "app", "x"))
            with open(os.path.join(wss, "ci/svc.yml"), "w") as f:
                f.write("walk:\n  image:\n    name: x/app:1@%s  # lockstep: app/x/app-image.nix\n"
                        "  services:\n    - name: postgres:18-alpine@%s  # tracked: 18-alpine\n"
                        "      alias: db\n      command:\n        - postgres\n"
                        "    # a comment inside the list\n  script:\n    - echo services: none\n"
                        "compact:\n  services:\n  - name: redis:8@%s  # tracked: 8\n"
                        "    alias: cache\n  image: x/other:2@%s  # tracked: 2\n"
                        "refused:\n  services:\n    - postgres:18\n    - alias: x\n"
                        "      name: redis:8\n    - name:\n        docker: {}\n"
                        "inline:\n  services: [postgres:18]\n" % (OLD, OLD, OLD, OLD))
            with open(os.path.join(wss, "app/x/compose.yaml"), "w") as f:
                f.write("services:\n  app:\n    image: ${X_IMAGE:?store-loaded}\n"
                        "    cap_add:\n      - NET_ADMIN\n")
            found = find_image_lines(wss)
            check("find_image_lines: a CI home's services — `- name:` items read with their "
                  "markers, a compact list too, an item's own keys skipped, a bare string, a "
                  "map opening with another key, an empty name and an inline list refused by "
                  "line, compose's services map untouched",
                  [(l["path"], l["line"], l["key"], l.get("marker"), bool(l.get("error")))
                   for l in found],
                  [("app/x/compose.yaml", 3, "image", None, False),
                   ("ci/svc.yml", 3, "name", ("lockstep", "app/x/app-image.nix"), False),
                   ("ci/svc.yml", 5, "name", ("tracked", "18-alpine"), False),
                   ("ci/svc.yml", 14, "name", ("tracked", "8"), False),
                   ("ci/svc.yml", 16, "image", ("tracked", "2"), False),
                   ("ci/svc.yml", 19, "services", None, True),
                   ("ci/svc.yml", 20, "services", None, True),
                   ("ci/svc.yml", 22, "services", None, True),
                   ("ci/svc.yml", 25, "services", None, True)])
            got = {l["line"]: l for l in found if l["path"] == "ci/svc.yml"}
            check("find_image_lines: a service's reference parses like an image line's, and a "
                  "refusal names the one form read",
                  ((got.get(5) or {}).get("image"), (got.get(5) or {}).get("tag"),
                   (got.get(5) or {}).get("digest"), (got.get(19) or {}).get("error"),
                   (got.get(25) or {}).get("error", "").startswith("services written inline")),
                  ("postgres", "18-alpine", OLD, SERVICE_FORM, True))
        finally:
            shutil.rmtree(wss, ignore_errors=True)
        resolve_images(dry=True)
        check("images: after the move every walked group is current",
              [r["outcome"] for k, r in sorted(_state["images"].items())
               if k in ("python:3.12-alpine", "nixos/nix:*.*.*", "moby/buildkit:rootless")],
              ["current"] * 3)
        seed_homes(second=NEW)
        resolve_images(dry=True)
        check("images: a group whose lines disagree holds by name, writing nothing",
              (_state["images"]["python:3.12-alpine"]["outcome"],
               "2 different references" in _state["images"]["python:3.12-alpine"]["reason"]),
              ("held", True))
        check("images: a moved line is named in the receipt with where it lives",
              _image_line({"name": "python:3.12-alpine", "image": "python", "outcome": "moved",
                           "current": "3.12-alpine", "target": "3.12-alpine", "lines": 4,
                           "files": ["ci/diagnostics.yml", "sites/landing/.gitlab-ci.yml"]}),
              "python 3.12-alpine digest refresh (4 lines in ci/diagnostics.yml, "
              "sites/landing/.gitlab-ci.yml)")
        check("images: many files under one directory read as a count",
              _files_clause({"lines": 8, "files": ["app/kestra-flows/%s.yaml" % c for c in "abcdefgh"]}),
              "8 lines in 8 files under app/kestra-flows")
    finally:
        sys.stderr = err
        urllib.request.urlopen = real_urlopen
        globals()["prefetch_image"] = real_prefetch
        globals()["host_netbird_version"] = real_host_v
        globals()["WORK_DIR"] = saved_wd
        globals()["STATE_FILE"] = saved_sf
        _state.clear()
        _state.update(saved_state)
        shutil.rmtree(ws, ignore_errors=True)
    check("walker self-test leaves the run state exactly as it found it (no stale point "
          "reaches the wall)", _state, saved_state)
    check("recipes summary: an unresolved run says so",
          recipes_summary(), "recipes: not resolved this run")

    # --- the SOURCE-pin walk (session 33) ------------------------------------------------
    # Pure pieces first, then the walk end to end against a stubbed forge and stubbed
    # prefetchers: a branch pin at its head stays current (and reports its successor), a
    # moved branch rewrites rev + hash + the yarn-deps hash together, a tags pin rewrites
    # version + hash, coupled files are refreshed FROM the fetched tree, a failed prefetch
    # holds THAT pin with the file untouched while its neighbour still resolves, and dry
    # writes nothing.
    check("nix32_to_sri: the measured pair (craig's v2 yarn cache, 2026-09-04)",
          nix32_to_sri("0lyghlzq6crmmdd5nvjg6yb49xl0ly9i3z2l8q69rpvsan6ry32p"),
          "sha256-VwyfjVV635wMRlT8EZOngPZEljdPbltaqzUzgz+Fz1M=")
    for bad, why in (("0lyghlzq6crmmdd5nvjg6yb49xl0ly9i3z2l8q69rpvsan6ry32u", "bad character"),
                     ("0lygh", "want 32")):
        try:
            nix32_to_sri(bad)
            check("nix32_to_sri refuses: %s" % why, "no raise", "raise")
        except ValueError as e:
            check("nix32_to_sri refuses: %s" % why, why in str(e), True)
    check("unstable_version: nixpkgs' shape, and the date is replaced not stacked",
          (unstable_version("4.5.2", "2026-04-20T09:37:30Z"),
           unstable_version("4.5.2-unstable-2026-01-01", "2026-04-20T09:37:30Z"),
           unstable_version("", "2026-04-20T09:37:30Z"),
           unstable_version("b03e1f51e8844dda0b236656c3ca0b959da03256", "2026-08-03T18:50:21Z")),
          ("4.5.2-unstable-2026-04-20", "4.5.2-unstable-2026-04-20",
           "0-unstable-2026-04-20", "0-unstable-2026-08-03"))
    SRC_BR = ('  trackedSource = "github:CraigChat/craig";\n  trackedRef = "branch:v2";\n'
              '  successorRef = "branch:master";\n  revAttr = "craigRev";\n'
              '  hashAttr = "craigHash";\n  yarnHashAttr = "craigYarnHash";\n'
              '  submodules = "true";\n')
    check("parse_source: a branch contract, every optional line read",
          {k: v for k, v in parse_source(SRC_BR).items()
           if k in ("owner", "repo", "ref", "successor", "rev_attr", "hash_attr",
                    "yarn_attr", "submodules", "coupled")},
          {"owner": "CraigChat", "repo": "craig", "ref": "branch:v2",
           "successor": "branch:master", "rev_attr": "craigRev", "hash_attr": "craigHash",
           "yarn_attr": "craigYarnHash", "submodules": True, "coupled": []})
    check("parse_source: a tags contract with coupled files",
          {k: v for k, v in parse_source(
              '  trackedSource = "github:jackyzha0/quartz";\n  trackedRef = "tags:v4.*.*";\n'
              '  versionAttr = "quartzVersion";\n  hashAttr = "quartzHash";\n'
              '  coupledFiles = "package.json package-lock.json";\n').items()
           if k in ("ref", "version_attr", "coupled", "submodules")},
          {"ref": "tags:v4.*.*", "version_attr": "quartzVersion",
           "coupled": ["package.json", "package-lock.json"], "submodules": False})
    for bad, why in (
            ('  trackedSource = "gitlab:x/y";\n  trackedRef = "branch:v";\n'
             '  revAttr = "r";\n  hashAttr = "h";\n', "github:<owner>/<repo>"),
            ('  trackedSource = "github:x/y";\n  trackedRef = "branch:v";\n'
             '  revAttr = "r";\n', "declares no hashAttr"),
            ('  trackedSource = "github:x/y";\n  trackedRef = "branch:v";\n'
             '  hashAttr = "h";\n', "declare revAttr"),
            ('  trackedSource = "github:x/y";\n  trackedRef = "tags:v*.*.*";\n'
             '  hashAttr = "h";\n', "declare versionAttr"),
            ('  trackedSource = "github:x/y";\n  trackedRef = "tags:v4";\n'
             '  versionAttr = "v";\n  hashAttr = "h";\n', "not a shape"),
            ('  trackedSource = "github:x/y";\n  trackedRef = "sha:abc";\n'
             '  hashAttr = "h";\n', "branch:<name> or tags:<shape>"),
            ('  trackedSource = "github:x/y";\n  trackedRef = "branch:v";\n'
             '  revAttr = "r";\n  hashAttr = "h";\n  submodules = "yes";\n', 'want "true"'),
            ('  trackedSource = "github:x/y";\n  trackedRef = "branch:a";\n'
             '  trackedRef = "branch:b";\n  revAttr = "r";\n  hashAttr = "h";\n',
             "2 matches")):
        try:
            parse_source(bad)
            check("parse_source refuses: %s" % why, "no raise", "raise")
        except ValueError as e:
            check("parse_source refuses: %s" % why, why in str(e), True)
    check("split_sources: one part per contract, a file with none is empty",
          (len(split_sources("x\n" + SRC_BR + "y\n" + SRC_BR)), len(split_sources("{ }\n"))),
          (2, 0))
    check("read_attr/rewrite_attr: the pin-line law — exactly one literal line",
          (read_attr('  a = 1;\n  craigRev = "old";\n', "craigRev"),
           rewrite_attr('  craigRev = "old";\n', "craigRev", "new")),
          ("old", '  craigRev = "new";\n'))
    for txt, n in (("", 0), ('  r = "a";\n  r = "b";\n', 2)):
        for fn, label in ((read_attr, "read_attr"), (lambda t, a: rewrite_attr(t, a, "z"),
                                                     "rewrite_attr")):
            try:
                fn(txt, "r")
                check("%s: %d lines refuses" % (label, n), "no raise", "raise")
            except ValueError as e:
                check("%s: %d lines refuses" % (label, n), "attr r: %d" % n in str(e), True)

    sws = tempfile.mkdtemp(prefix="press-sources-")
    os.makedirs(os.path.join(sws, "app", "two"))
    os.makedirs(os.path.join(sws, "app", "quartzish"))
    os.makedirs(os.path.join(sws, "app", "upcoming"))
    os.makedirs(os.path.join(sws, "modules"))
    tree = tempfile.mkdtemp(prefix="press-tree-")
    for rel, body in (("yarn.lock", "# a lock\n"), ("package.json", '{"v":"new"}\n'),
                      ("package-lock.json", '{"lock":"new"}\n')):
        with open(os.path.join(tree, rel), "w") as f:
            f.write(body)
    OLDREV = "b03e1f51e8844dda0b236656c3ca0b959da03256"
    NEWREV = "1bad4848990914f2c6a132900191559a352c25c8"

    def seed_sources():
        # one file, TWO pins (craig's shape: a branch tree + a tags helper), the helper's
        # hash sitting far below its own contract — attrs are found by NAME, never by cut
        with open(os.path.join(sws, "app/two/image.nix"), "w") as f:
            f.write("{ pkgs }:\nlet\n" + SRC_BR
                    + '  craigRev = "%s";\n  craigHash = "sha256-old=";\n' % OLDREV
                    + '  trackedSource = "github:nu774/fdkaac";\n'
                      '  trackedRef = "tags:v*.*.*";\n'
                      '  versionAttr = "fdkaacVersion";\n  hashAttr = "fdkaacHash";\n'
                      '  fdkaacVersion = "1.0.6";\n  fdkaacHash = "sha256-fdk-old=";\n'
                    + "  filler = 1;\n" * 40
                    + '  craigYarnHash = "sha256-yarn-old=";\nin 1\n')
        with open(os.path.join(sws, "app/quartzish/image.nix"), "w") as f:
            f.write("{ pkgs }:\nlet\n"
                    '  trackedSource = "github:jackyzha0/quartz";\n'
                    '  trackedRef = "branch:v4";\n  successorRef = "branch:v5";\n'
                    '  revAttr = "quartzRev";\n  hashAttr = "quartzHash";\n'
                    '  versionAttr = "quartzVersion";\n'
                    '  coupledFiles = "package.json package-lock.json";\n'
                    '  quartzRev = "v4.5.2";\n  quartzHash = "sha256-q-old=";\n'
                    '  quartzVersion = "4.5.2";\nin 1\n')
        for rel in ("package.json", "package-lock.json"):
            with open(os.path.join(sws, "app/quartzish", rel), "w") as f:
                f.write("{}\n")
        # a line of pre-releases whose final is the successor nobody has published yet
        # (bpmn-auto-layout's shape): the shape's one number is the pre-release's
        with open(os.path.join(sws, "app/upcoming/default.nix"), "w") as f:
            f.write("{ pkgs }:\nlet\n"
                    '  trackedSource = "github:bpmn-io/bpmn-auto-layout";\n'
                    '  trackedRef = "tags:v2.0.0-alpha.*";\n  successorRef = "tags:v2.*.*";\n'
                    '  versionAttr = "alAlpha";\n  hashAttr = "alHash";\n'
                    '  alAlpha = "2";\n  alHash = "sha256-al=";\nin 1\n')
        with open(os.path.join(sws, "modules/plain.nix"), "w") as f:
            f.write("{ pkgs }: pkgs.hello  # no contract: never touched\n")

    class _StubForge:
        HEADS = {("CraigChat", "craig"): {"v2": (NEWREV, "2026-08-03T18:50:21-04:00"),
                                          "master": ("729c9f51f2487fc96c658dc757aedcbb57168392",
                                                     "2026-09-04T03:59:00Z")},
                 ("jackyzha0", "quartz"): {"v4": ("d25a6eabf9" + "0" * 30,
                                                  "2026-04-20T09:37:30Z"),
                                           "v5": ("075afd3f71" + "0" * 30,
                                                  "2026-08-12T12:27:29Z")}}
        TAGS = {("nu774", "fdkaac"): ["v1.0.6", "v1.0.9", "v1.0.8", "v0.6.3", "v2.0.0-rc1"],
                ("bpmn-io", "bpmn-auto-layout"): ["v2.0.0-alpha.0", "v2.0.0-alpha.2",
                                                  "v2.0.0-alpha.1", "v1.3.0"]}
        # a TAG resolves to a sha too — the walk pins the prefetch to a commit, never to a
        # name (the 2026-09-04 refusal: nix-prefetch-git echoes the resolved sha)
        FDK_SHA = "1b311f7cda11ddabc11bb0e6230506796a6018c5"

        def __init__(self, owner, repo):
            self.owner, self.repo = owner, repo

        def commit(self, ref):
            if (self.owner, self.repo) in self.TAGS:
                if ref not in self.TAGS[(self.owner, self.repo)]:
                    raise ValueError("no such ref %s" % ref)
                return (self.FDK_SHA, "2026-08-03T12:37:42Z")
            try:
                return self.HEADS[(self.owner, self.repo)][ref]
            except KeyError:
                raise ValueError("no such ref %s" % ref) from None

        def tags(self, max_pages=5):
            return self.TAGS[(self.owner, self.repo)]

        def ahead_by(self, base, head):
            return 40 if base == OLDREV else None

    saved_wd2, saved_sf2 = WORK_DIR, STATE_FILE
    saved_dump2 = json.dumps(_state, sort_keys=True)
    saved_state2 = json.loads(saved_dump2)   # deep: resolve_sources writes into `points`
    real_forge, real_pf, real_py = Forge, prefetch_source, prefetch_yarn
    globals()["WORK_DIR"] = sws
    globals()["STATE_FILE"] = os.path.join(sws, "state.json")
    globals()["Forge"] = _StubForge
    fetched = []
    globals()["prefetch_source"] = lambda o, r, rev, sub: (fetched.append((r, rev))
                                                           or ("sha256-new=", tree))
    globals()["prefetch_yarn"] = lambda t: "sha256-yarn-new="
    try:
        seed_sources()
        check("find_sources: only files carrying a contract",
              find_sources(sws), ["app/quartzish/image.nix", "app/two/image.nix",
                                  "app/upcoming/default.nix"])
        wrote = resolve_sources(dry=True)
        two = open(os.path.join(sws, "app/two/image.nix")).read()
        check("dry: nothing is written and nothing is prefetched",
              (wrote, OLDREV in two, "sha256-old=" in two), ([], True, True))
        check("dry: every pin still reports its exit and its successor",
              sorted((k.split("#")[-1], v["outcome"]) for k, v in _state["sources"].items()),
              [("app/quartzish/image.nix", "dry"), ("app/upcoming/default.nix", "current"),
               ("craig", "dry"), ("fdkaac", "dry")])
        _state.pop("sources", None)
        wrote = resolve_sources()
        two = open(os.path.join(sws, "app/two/image.nix")).read()
        check("branch route: rev, hash AND the yarn-deps hash move together",
              (read_attr(two, "craigRev"), read_attr(two, "craigHash"),
               read_attr(two, "craigYarnHash")),
              (NEWREV, "sha256-new=", "sha256-yarn-new="))
        check("tags route: the highest full match writes version + hash, pre-release and "
              "wrong-arity tags ignored",
              (read_attr(two, "fdkaacVersion"), read_attr(two, "fdkaacHash")),
              ("1.0.9", "sha256-new="))
        check("every route hands the prefetch a SHA, never a name — a tag is resolved "
              "first (the 2026-09-04 refusal)",
              sorted(fetched),
              [("craig", NEWREV), ("fdkaac", _StubForge.FDK_SHA),
               ("quartz", "d25a6eabf9" + "0" * 30)])
        q = open(os.path.join(sws, "app/quartzish/image.nix")).read()
        check("branch route: a versionAttr takes nixpkgs' -unstable-<date> shape",
              (read_attr(q, "quartzRev")[:10], read_attr(q, "quartzVersion")),
              ("d25a6eabf9", "4.5.2-unstable-2026-04-20"))
        check("coupled files are refreshed FROM the fetched tree, and are in the commit",
              (open(os.path.join(sws, "app/quartzish/package.json")).read(),
               sorted(p for p in wrote if p.startswith("app/quartzish/"))),
              ('{"v":"new"}\n', ["app/quartzish/image.nix", "app/quartzish/package-lock.json",
                                 "app/quartzish/package.json"]))
        check("the successor is REPORTED, never taken",
              (_state["sources"]["app/quartzish/image.nix"].get("successor", "").split(" —")[0],
               read_attr(q, "quartzRev")[:10]),
              ("successor branch:v5 exists (075afd3f, 2026-08-12)", "d25a6eabf9"))
        check("craig's successor names v3's head and its distance",
              "successor branch:master exists (729c9f51, 2026-09-04, 40 ahead)"
              in _state["sources"]["app/two/image.nix#craig"].get("successor", ""), True)
        _state.pop("sources", None)
        resolve_sources()
        check("a pin already at its ref is current, not moved",
              sorted((k.split("#")[-1], v["outcome"]) for k, v in _state["sources"].items()),
              [("app/quartzish/image.nix", "current"), ("app/upcoming/default.nix", "current"),
               ("craig", "current"), ("fdkaac", "current")])
        up = _state["sources"]["app/upcoming/default.nix"]
        check("a tags successor no tag matches yet is PENDING — said plainly, no warning",
              (up.get("successor_pending"), "successor" in up, _source_line(up)),
              ("successor tags:v2.*.* not published yet (4 tags listed)", False,
               "bpmn-auto-layout current (2, tags:v2.0.0-alpha.*) · successor tags:v2.*.* "
               "not published yet (4 tags listed)"))
        _StubForge.TAGS[("bpmn-io", "bpmn-auto-layout")].append("v2.0.0")
        try:
            _state.pop("sources", None)
            resolve_sources()
        finally:
            _StubForge.TAGS[("bpmn-io", "bpmn-auto-layout")].remove("v2.0.0")
        up = _state["sources"]["app/upcoming/default.nix"]
        check("...and once published it is REPORTED with its warning, never taken",
              (up["outcome"], up.get("successor", "").split(" —")[0], "successor_pending" in up,
               read_attr(open(os.path.join(sws, "app/upcoming/default.nix")).read(), "alAlpha")),
              ("current", "successor tags:v2.*.* exists (v2.0.0)", False, "2"))
        # the sad paths, each forced once: an unreadable ref, a failed prefetch, a
        # contract whose attr is not in the file, a shape nothing matches
        seed_sources()

        def _boom(o, r, rev, sub):
            raise ValueError("nix-prefetch-git %s/%s@%s rc=1: boom" % (o, r, rev[:12]))
        globals()["prefetch_source"] = _boom
        _state.pop("sources", None)
        wrote = resolve_sources()
        two = open(os.path.join(sws, "app/two/image.nix")).read()
        check("a failed prefetch holds THAT pin, writes nothing, and the file is untouched",
              (_state["sources"]["app/two/image.nix#craig"]["outcome"],
               "boom" in _state["sources"]["app/two/image.nix#craig"]["reason"],
               read_attr(two, "craigRev"), wrote),
              ("held", True, OLDREV, []))
        globals()["prefetch_source"] = lambda o, r, rev, sub: ("sha256-new=", tree)

        class _DarkForge(_StubForge):
            # ONE upstream unreadable, not the whole forge: the point of the hold-by-name
            # rule is that a neighbour still resolves in the same walk.
            def commit(self, ref):
                if self.repo == "craig":
                    raise ValueError("api.github.com → HTTP 403 rate limit exceeded")
                return super().commit(ref)
        globals()["Forge"] = _DarkForge
        _state.pop("sources", None)
        resolve_sources()
        craig = _state["sources"]["app/two/image.nix#craig"]
        check("an unreadable forge holds by name while its NEIGHBOUR still resolves",
              (craig["outcome"], "403" in craig["reason"],
               _state["sources"]["app/two/image.nix#fdkaac"]["outcome"]),
              ("held", True, "moved"))
        globals()["Forge"] = _StubForge
        # a coupled file the tree does not carry: the pin holds and NOTHING is copied —
        # the validate-then-write rule, forced once (the file that would have been written
        # first must not be on disk afterwards)
        seed_sources()
        os.rename(os.path.join(tree, "package-lock.json"),
                  os.path.join(tree, "package-lock.json.away"))
        before = open(os.path.join(sws, "app/quartzish/package.json")).read()
        _state.pop("sources", None)
        wrote = resolve_sources()
        q = _state["sources"]["app/quartzish/image.nix"]
        check("a missing coupled file holds the pin and copies NOTHING",
              (q["outcome"], "package-lock.json" in q.get("reason", ""),
               open(os.path.join(sws, "app/quartzish/package.json")).read(),
               read_attr(open(os.path.join(sws, "app/quartzish/image.nix")).read(),
                         "quartzRev"),
               [w for w in wrote if w.startswith("app/quartzish/")]),
              ("held", True, before, "v4.5.2", []))
        os.rename(os.path.join(tree, "package-lock.json.away"),
                  os.path.join(tree, "package-lock.json"))
        seed_sources()
        with open(os.path.join(sws, "app/two/image.nix")) as f:
            broken = f.read().replace('  craigHash = "sha256-old=";\n', "")
        with open(os.path.join(sws, "app/two/image.nix"), "w") as f:
            f.write(broken)
        _state.pop("sources", None)
        resolve_sources()
        check("a contract naming an attr the file does not carry holds by name",
              ("attr craigHash: 0" in
               _state["sources"]["app/two/image.nix#craig"].get("reason", "")), True)
        check("sources summary: every exit and its successor, in one clause",
              sources_summary().split("; ")[1],
              "craig HELD (attr craigHash: 0 literal lines (want exactly 1))")
        check("sources title suffix names only what moved",
              sources_title_suffix(), "; sources: quartz, fdkaac")
    finally:
        globals()["Forge"] = real_forge
        globals()["prefetch_source"] = real_pf
        globals()["prefetch_yarn"] = real_py
        globals()["WORK_DIR"] = saved_wd2
        globals()["STATE_FILE"] = saved_sf2
        _state.clear()
        _state.update(saved_state2)
        shutil.rmtree(sws, ignore_errors=True)
        shutil.rmtree(tree, ignore_errors=True)
    check("source self-test leaves the run state exactly as it found it",
          json.dumps(_state, sort_keys=True), saved_dump2)
    check("sources summary: an unresolved run says so", sources_summary(),
          "sources: not resolved this run")

    # The press's PATH. A wrapper is not a dependency closure — the tool that bit was
    # not one the press names anywhere in this file (`tar`, reached only when a
    # yarn.lock entry resolves to a git repo), so the table is the only place the
    # requirement exists and these checks are what keep it honest.
    check("required tools: a full PATH has nothing missing",
          missing_tools(which=lambda t: "/run/current-system/sw/bin/" + t), [])
    check("required tools: the inherited ones are declared, not assumed",
          [t for t in ("tar", "nix-hash") if t in REQUIRED_TOOLS], ["tar", "nix-hash"])
    check("required tools: a missing tool is named, in declaration order",
          missing_tools(which=lambda t: None if t in ("tar", "git") else "/x/" + t),
          ["git", "tar"])
    check("required tools: every entry carries a why, for the refusal's own text",
          [t for t, why in REQUIRED_TOOLS.items() if not why], [])

    # prefetch-yarn-deps' masking. The receipt is the ONLY thing a reader gets for a
    # held pin, and for one press it pointed at /tmp for a missing package.
    _masked = ("(node:124723) [DEP0169] DeprecationWarning: `url.parse()` behavior\n"
               "(Use `node --trace-deprecation ...` to show where it was created)\n"
               "Error: Command failed: rm -rf /tmp/tmp.kMyzVLpQRP\n"
               "rm: cannot remove '/tmp/tmp.kMyzVLpQRP': Directory not empty\n\n"
               "    at genericNodeError (node:internal/errors:985:15)\n"
               "    at wrappedFn (node:internal/errors:539:14)\n"
               "{\n  code: 1,\n  cmd: 'rm -rf /tmp/tmp.kMyzVLpQRP',\n}")
    _m = yarn_err(_masked)
    check("yarn_err: node's deprecation noise is dropped", "DeprecationWarning" in _m,
          False)
    check("yarn_err: the stack frames are dropped", "at wrappedFn" in _m, False)
    check("yarn_err: the Error line and the object dump survive",
          _m.startswith("Error: Command failed: rm -rf") and "cmd: 'rm -rf" in _m, True)
    check("yarn_err: the cleanup race is NAMED as a mask, with the way to see the cause",
          ("REAL error was discarded" in _m and "--builder" in _m), True)
    check("yarn_err: an ordinary failure gets no mask note",
          yarn_err("Error: spawn tar ENOENT\n  syscall: 'spawn tar'"),
          "Error: spawn tar ENOENT\n  syscall: 'spawn tar'")
    check("yarn_err: an empty stderr is empty, never a note", yarn_err(""), "")
    check("yarn_err: the excerpt is bounded", len(yarn_err("Error: " + "x" * 5000)),
          1200)
    # The mask's own signature, at the boundary: a DIFFERENT rm failure is not it.
    check("yarn_err: a permission-denied rm is not the worker race",
          "REAL error" in yarn_err("rm: cannot remove '/tmp/x': Permission denied"),
          False)

    # The self-test's own journal marker — cleared by _press's finally, so what this
    # can prove here is that the flag is ON while the fixtures run.
    check("self-test: its own state lines are marked while it runs", SELF_TEST, True)

    # ADR-0080 rule 4's read side. The dangerous case is the middle one: a lane-1
    # container the eval-side bake never learned about is invisible to both sides
    # alone, and its cost is silent (live through 5.2→5.4, snapshotted mid-write).
    check("rule-4 cross-check: baked container is fine",
          missed_containers(["container@dndlog.service"],
                            ["manamesh-pod-nextcloud.service",
                             "container@dndlog.service"]), [])
    check("rule-4 cross-check: unbaked container refuses",
          missed_containers(["container@dndlog.service", "container@tts.service"],
                            ["container@dndlog.service"]),
          ["container@tts.service"])
    check("rule-4 cross-check: a lane-1 hub/ntfy is excluded, not missing",
          missed_containers(["container@hub.service", "container@ntfy.service"], []),
          [])
    # The keep-up check reads units RESOLVED AT EVAL (KEEP_UP_UNITS), both dialects —
    # the 2026-09-02 red: a literal pod name for a service that had become a container.
    check("keep-up: both kept units active → nothing down",
          kept_down(["container@hub.service", "container@ntfy.service",
                     "manamesh-pod-nextcloud.service"],
                    ["container@hub.service", "container@ntfy.service"]), [])
    check("keep-up: a kept unit missing is named, whichever dialect",
          kept_down(["container@hub.service"],
                    ["container@hub.service", "manamesh-pod-ntfy.service"]),
          ["manamesh-pod-ntfy.service"])
    check("keep-up: an empty bake is a refusal, never a pass",
          kept_down(["container@hub.service"], []), ["<KEEP_UP_UNITS unset>"])
    # Enforce, not document: no keep-up name may be spelled as a unit anywhere in this
    # file outside the self-test — three such literals outlived the hub's and ntfy's
    # moves to lane 1 (5.2 on 2026-09-02, 5.3 and point 6 on 2026-09-03), each found by
    # a press red with the estate stopped. A migration that moves a service between
    # dialects fails THIS build if it forgets one.
    try:
        with open(__file__) as f:
            own = f.read()
        body = own[:own.index("def _self_test")]
        # Quoted, on a code line: prose in comments and docstrings may NAME the units
        # (this file's own history does); only a string literal can be asserted on.
        lits = re.compile(r'"(?:manamesh-pod-|container@)(?:%s)\.service"' % "|".join(KEEP_UP))
        spelled = sorted(set(m.group(0) for line in body.splitlines()
                             if not line.lstrip().startswith("#")
                             for m in lits.finditer(line)))
    except (OSError, ValueError) as e:  # noqa: BLE001 — an unreadable self is a failure
        spelled = ["<own source unreadable: %s>" % e]
    check("keep-up names are never spelled as units outside the self-test", spelled, [])
    # The walk the wall draws ([[hub-press-optics]]). Every station this file writes is on the
    # ladder, and every station on the ladder is written: the wall used to keep its own copy of
    # the list and hide the whole band at a station it lacked ([[press-band-hidden-at-landing-bar]]),
    # and a station added here without a line in LADDER would still draw no cell of its own.
    written = set()
    for line in body.splitlines():
        if not line.lstrip().startswith("#"):
            written.update(re.findall(r'\b(?:write_state|red|wave)\("([^"]+)"', line))
    written = {w for w in written if not w.startswith("7-") and w not in NOT_STATIONS}
    ladder_ids = [a["id"] for a in LADDER]
    check("ladder: every station written is on it", sorted(written - set(ladder_ids)), [])
    check("ladder: every station on it is written", sorted(set(ladder_ids) - written), [])
    check("ladder: the run's walk starts as the ladder, all waiting",
          [(a["id"], a["st"]) for a in json.loads(_STATE_BLANK)["acts"]],
          [(i, "wait") for i in ladder_ids])

    def walk_of(*writes, acts=None):
        """Fold writes through walk_acts: each (point, stamp) plus its keywords."""
        walk = acts if acts is not None else [dict(a, st="wait") for a in LADDER]
        for w in writes:
            walk = walk_acts(walk, w[0], w[1], **(w[2] if len(w) > 2 else {}))
        return walk

    def sts(walk, *ids):
        by = {a["id"]: a for a in walk}
        return [by[i]["st"] for i in ids]

    w = walk_of(("0-preflight", "t0"), ("2-resolve", "t1"))
    check("walk: a station walked past is done and the next is on",
          sts(w, "0-preflight", "2-resolve", "3-gate"), ["done", "on", "wait"])
    check("walk: since is when the run walked in", next(a for a in w if a["id"] == "2-resolve")["since"], "t1")
    w2 = walk_of(("2-resolve", "t9"), acts=w)
    check("walk: a second line at one station keeps its since",
          next(a for a in w2 if a["id"] == "2-resolve")["since"], "t1")
    w3 = walk_of(("5.1-wallpi", "t2", {"skip": True}), ("5.2-stop-pods", "t3", {"k": 3, "n": 29}), acts=w)
    check("walk: a skipped station stays skipped behind the run",
          sts(w3, "4-merge", "5.1-wallpi", "5.2-stop-pods"), ["done", "skip", "on"])
    stop = next(a for a in w3 if a["id"] == "5.2-stop-pods")
    check("walk: a count rides its station", (stop["k"], stop["n"]), (3, 29))
    w4 = walk_of(("5.2-stop-pods", "t4", {"k": 0, "n": None}), acts=w3)
    check("walk: a count with no total is no count",
          next(a for a in w4 if a["id"] == "5.2-stop-pods")["k"], 3)
    w5 = walk_of(("5.4-backup-all", "t5", {"verdict": "red"}), acts=w3)
    check("walk: a red is bad at its station and the rest still wait",
          sts(w5, "5.2-stop-pods", "5.4-backup-all", "5.6-nas"), ["done", "bad", "wait"])
    w6 = walk_of(("5-config", "t5", {"verdict": "red"}), acts=w3)
    check("walk: a red off the ladder marks the station the run stands at",
          sts(w6, "5.1-wallpi", "5.2-stop-pods", "5.3-ntfy-backup"), ["skip", "bad", "wait"])
    w7 = walk_of(("0-preflight", "t0"), ("2-resolve", "t1", {"verdict": "green"}))
    check("walk: a green before the end leaves the rest never reached",
          sts(w7, "0-preflight", "2-resolve", "3-gate", "6-done"), ["done", "done", "skip", "skip"])
    w8 = walk_of(("3-gate", "t1"), ("4-merge", "t2"), ("3-gate", "t3"))
    check("walk: going back to a station walks back",
          sts(w8, "2-resolve", "3-gate", "4-merge"), ["done", "on", "wait"])
    check("walk: going back enters the station again",
          next(a for a in w8 if a["id"] == "3-gate")["since"], "t3")
    check("walk: a point off the ladder with no station under it moves nothing",
          sts(walk_of(("CRASH", "t0", {"verdict": "red"})), "0-preflight", "6-done"), ["wait", "wait"])
    pure = [dict(a, st="wait") for a in LADDER]
    walk_acts(pure, "3-gate", "t0")
    check("walk: it writes nothing into the walk it was given",
          sts(pure, "3-gate"), ["wait"])
    saved_walk = json.dumps(_state)
    write_state("3-gate", "seed")
    check("walk: a write with no verdict has no end", _state["ended"], None)
    write_state("3-gate", "seed", verdict="red")
    check("walk: the verdict's write stamps the end", isinstance(_state["ended"], int), True)
    check("walk: and walks the station", sts(_state["acts"], "3-gate"), ["bad"])
    _state.clear()
    _state.update(json.loads(saved_walk))
    # The record's three holders, by the call that makes each one its holder: a shape that
    # never holds narrates to the journal only, and the wall freezes with no red.
    try:
        def fn_body(name):
            start = own.index("\ndef %s(" % name)
            end = own.find("\ndef ", start + 1)
            return own[start:end if end > 0 else len(own)]
        holders = [fn_body("resume").count("hold_record()"),
                   fn_body("pi_round").count("hold_record()"),
                   fn_body("_press").count("claim_run()"),
                   fn_body("_press").count("hold_record()")]
    except ValueError as e:
        holders = ["<own source unreadable: %s>" % e]
    check("the record's holders: resume, pi_round, a press's claim and a dry run's scratch",
          holders, [1, 1, 1, 1])

    # --- 5.2 and 5.8 as callers ([[press-stop-pods-batch]]) -----------------------
    # The receipt reader is a CONSUMER of the stop unit's `stop-pods/v1` contract, so
    # the fixture is that shape verbatim — the same 15 keys the unit's own suite pins.
    def receipt(**kw):
        d = {"schema": "stop-pods/v1", "started": "2026-09-06T10:00:05Z",
             "updated": "2026-09-06T10:00:45Z", "total": 3, "stopped": 3, "absent": [],
             "already_down": ["manamesh-pod-factorio.service"], "done": True,
             "verdict": "green",
             "units": {"manamesh-pod-gitlab.service":
                       {"state": "stopped", "elapsed": 39.9, "result": "success"},
                       "manamesh-pod-kestra.service":
                       {"state": "stopped", "elapsed": 9.7, "result": "success"},
                       "container@tts.service":
                       {"state": "stopped", "elapsed": 2.8, "result": "success"}},
             "survivors": [], "failed": [], "forced": [], "unread": [],
             "keep_up_down": [], "wall_s": 39.9}
        d.update(kw)
        return d
    check("5.2: short names in both dialects",
          [short_unit("manamesh-pod-gitlab.service"), short_unit("container@tts.service")],
          ["gitlab", "tts"])
    check("5.2: a receipt of THIS run is fresh, finished or not",
          fresh_receipt(receipt(done=False), "2026-09-06T10:00:00Z")[1], None)
    check("5.2: a receipt from an EARLIER run is refused by name",
          fresh_receipt(receipt(), "2026-09-06T10:30:00Z")[0], None)
    check("5.2: an unknown schema is refused, never guessed at",
          fresh_receipt(receipt(schema="stop-pods/v2"), "2026-09-06T10:00:00Z")[0], None)
    check("5.2: nothing readable is not a receipt",
          fresh_receipt(None, "2026-09-06T10:00:00Z")[1], "no receipt could be read")
    inflight = receipt(done=False, verdict=None, stopped=1)
    for u in ("manamesh-pod-gitlab.service", "manamesh-pod-kestra.service"):
        inflight["units"][u] = {"state": "stopping", "elapsed": None, "result": None}
    check("5.2: the live line names the units still holding the estate up",
          stop_progress_line(inflight, 18.4),
          "1/3 stopped · 18 s · still stopping: gitlab, kestra")
    check("5.2: a clean receipt has no problems and names the slowest unit",
          stop_summary(receipt()),
          ([], "3/3 stopped in 39.9s · 1 already down · 0 absent · slowest gitlab 39.9s"
               " · 0 force-killed"))
    surv = receipt(verdict="red", stopped=2, survivors=["manamesh-pod-gitlab.service"],
                   wall_s=210.0)
    surv["units"]["manamesh-pod-gitlab.service"] = {"state": "survivor", "elapsed": None,
                                                    "result": None, "leash": "3min"}
    check("5.2: a survivor reds by unit, with the leash it burned",
          stop_summary(surv)[0],
          ["would NOT stop after 210.0s: manamesh-pod-gitlab.service (its own leash 3min)"])
    check("5.2: an UNREAD unit is its own sentence, never a survivor",
          stop_summary(receipt(verdict="red", unread=["container@tts.service"]))[0],
          ["UNKNOWN — the state read failed, which is not 'it would not stop': "
           "container@tts.service"])
    check("5.2: a keep-up unit down inside the stop reds",
          stop_summary(receipt(verdict="red",
                               keep_up_down=["container@hub.service"]))[0],
          ["keep-up unit(s) went down inside the stop: container@hub.service"])
    check("5.2: a force-kill is NAMED in the line and is not a 5.2 red",
          stop_summary(receipt(forced=[{"container": "nextcloud-cron", "id": "abc",
                                        "grace": "10s", "signal": "15"}])),
          ([], "3/3 stopped in 39.9s · 1 already down · 0 absent · slowest gitlab 39.9s"
               " · FORCE-KILLED by docker: nextcloud-cron (10s)"))
    check("5.2: a red verdict with nothing named is still a red",
          stop_summary(receipt(verdict="red"))[0],
          ["the stop unit's verdict is 'red' with nothing named — read its journal"])
    check("5.2: everything already down is the quiet shape, not an error",
          stop_summary(receipt(total=0, stopped=0, units={}, already_down=["a", "b"])),
          ([], "nothing to stop — 2 already down, 0 absent · 0 force-killed"))
    # 5.8's receipt is the safe-reboot unit's narration, verbatim from the live
    # 2026-09-06 runs (safe_stop.py's own lines) — three shapes, three sentences.
    clean_txt = (
        "[safe-stop] preparing to reboot — stop, flush, then the unit's ExecStopPost takes "
        "the box down\n"
        "[safe-stop] stopping every service except the keep-up pair via "
        "manamesh-stop-pods.service\n"
        "[safe-stop] stop: verdict=green · 0/0 stopped in 0.0s · 0 survivor(s) · 0 failed "
        "· 0 unread · 0 force-killed\n"
        "[safe-stop] dropping the keep-up pair (the wall and the pager): "
        "container@hub.service container@ntfy.service\n"
        "[safe-stop] sync: 0.01s\n"
        "[safe-stop] prepared in 2.8s — clean. Handing over to reboot.\n"
        "manamesh-safe-reboot.service: Deactivated successfully.\n")
    rr = parse_safe_reboot(clean_txt)
    check("5.8: a clean receipt parses its two numbers and names no problem",
          (rr["read"], rr["clean"], rr["prepared_s"], rr["sync_s"], rr["problems"]),
          (True, True, 2.8, 0.01, []))
    check("5.8: the clean clause", reboot_note({"reboot": rr}),
          " Reboot: prepared in 2.8 s, sync 0.01 s — clean.")
    bad_txt = (
        "[safe-stop] stop: verdict=red · 2/3 stopped in 210.0s · 1 survivor(s) · 0 failed "
        "· 0 unread · 0 force-killed\n"
        "[safe-stop]   would NOT stop: manamesh-pod-gitlab.service\n"
        "[safe-stop] dropping the keep-up pair (the wall and the pager): "
        "container@hub.service container@ntfy.service\n"
        "[safe-stop] sync did NOT finish within 60s — the shutdown's own flush inherits "
        "the rest, which is the 30 s-bounded one this step exists to avoid\n"
        "[safe-stop] prepared in 271.2s — NOT clean (see above). Handing over to "
        "poweroff.\n")
    rb = parse_safe_reboot(bad_txt)
    check("5.8: a NOT-clean receipt keeps every problem line verbatim",
          (rb["clean"], rb["prepared_s"], rb["sync_s"], rb["problems"]),
          (False, 271.2, None,
           ["would NOT stop: manamesh-pod-gitlab.service",
            "sync did NOT finish within 60s — the shutdown's own flush inherits the "
            "rest, which is the 30 s-bounded one this step exists to avoid"]))
    check("5.8: the NOT-clean clause names them",
          reboot_note({"reboot": rb}),
          " Reboot: NOT clean — prepared in 271.2 s, sync UNFINISHED; would NOT stop: "
          "manamesh-pod-gitlab.service; sync did NOT finish within 60s — the shutdown's "
          "own flush inherits the rest, which is the 30 s-bounded one this step exists "
          "to avoid.")
    check("5.8: no [safe-stop] line is UNREAD, which is not 'not clean'",
          parse_safe_reboot("-- No entries --\n"),
          {"read": False, "why": "no [safe-stop] line in that boot's journal"})
    check("5.8: the UNREAD clause says so",
          reboot_note({"reboot": {"read": False,
                                  "why": "no [safe-stop] line in that boot's journal"}}),
          " Reboot receipt UNREAD: no [safe-stop] line in that boot's journal.")
    check("5.8: a body killed at its bound is a problem in its own words",
          parse_safe_reboot("[safe-stop] stop: verdict=green · 0/0 stopped in 0.0s · "
                            "0 survivor(s) · 0 failed · 0 unread · 0 force-killed\n")
          ["problems"],
          ["no 'prepared in' line — the body never reached its last line (killed at its "
           "own bound?)"])
    check("5.8: a run with no record gets no clause", reboot_note({}), "")

    # --- round 2, the Pi round ([[press-arch-round-split]]) ---------------------
    # The split key is ARCHITECTURE, stated per repo — never the lane: buildpi is
    # aarch64 on the on-box lane and a lane-keyed split would leave it in round 1.
    check("round: aarch64 is round 2", sibling_round({"arch": "aarch64"}), "pi")
    check("round: buildpi-shaped entry (aarch64, NO lane) is still round 2",
          sibling_round({"arch": "aarch64", "mr_note": "on-box lane"}), "pi")
    check("round: x86_64 is round 1", sibling_round({"arch": "x86_64"}), "x86")
    check("round: unstated arch defaults to round 1 (nixci's shape)",
          sibling_round({"lane": "prebuilt"}), "x86")
    check("pi order: forge-restarter last, unknowns appended sorted",
          pi_order(["forgepi", "zpi", "probepi", "buildpi", "wallpi", "apix", "watchpi"]),
          ["wallpi", "watchpi", "buildpi", "probepi", "forgepi", "apix", "zpi"])
    # The gate record persists everything round 2 needs across msa2's reboot — and
    # never the token itself (hoststats relays this file to the hub).
    rec = gate_record({"api": "https://forge.manamesh.org", "project": "architecture/wallpi",
                       "token_file": "/run/secrets/t", "name": "wallpi"},
                      12, "h" * 40, "press: flake.lock — nixpkgs")
    check("gate record: the merge's inputs survive the reboot",
          (rec["iid"], rec["head"], rec["title"], rec["api"], rec["project"],
           rec["token_file"]),
          (12, "h" * 40, "press: flake.lock — nixpkgs", "https://forge.manamesh.org",
           "architecture/wallpi", "/run/secrets/t"))
    check("gate record: NO token in the state file", "token" in rec, False)
    # The one-change-in-flight refusal at point 0.
    check("preflight: a landing round refuses a new press",
          landing_in_progress([PI_ROUND_UNIT, "foo.service"]), PI_ROUND_UNIT)
    check("preflight: idle units let the press through",
          landing_in_progress(["foo.service"]), "")
    # The box stage machine — the FALSE-LANDING TRAP first: before the builder
    # moves, the manifest still names the old system and the box is on it.
    old_top, new_top = "/nix/store/aaa-nixos-system-wallpi-old", "/nix/store/bbb-nixos-system-wallpi-new"
    old_t = {"wanted_rev": "O" * 40, "built_rev": "O" * 40, "served": True,
             "toplevel": old_top, "building": False}
    on_old = {"live": True, "current_system": old_top, "rev": "O" * 40}
    check("stage: old toplevel still matching is NOT a landing",
          box_stage(old_t, on_old, "N" * 40)[0], "waiting-builder")
    check("stage: building with progress",
          box_stage({"wanted_rev": "N" * 40, "built_rev": "O" * 40, "building": True,
                     "progress": "3 drvs built"}, on_old, "N" * 40),
          ("building", "3 drvs built"))
    check("stage: wanted moved, not started = building (queued)",
          box_stage({"wanted_rev": "N" * 40, "built_rev": "O" * 40, "building": False},
                    on_old, "N" * 40)[0], "building")
    check("stage: unreachable source is a wait, not a red",
          box_stage({"wanted_rev": "N" * 40, "built_rev": "O" * 40, "building": False,
                     "probe_error": "ls-remote failed"}, on_old, "N" * 40)[0],
          "waiting-builder")
    check("stage: built, not served",
          box_stage({"wanted_rev": "N" * 40, "built_rev": "N" * 40, "served": False,
                     "toplevel": new_top}, on_old, "N" * 40)[0], "built")
    new_t = {"wanted_rev": "N" * 40, "built_rev": "N" * 40, "served": True,
             "toplevel": new_top}
    check("stage: served, box live on the old system = downloading",
          box_stage(new_t, on_old, "N" * 40)[0], "downloading")
    check("stage: served, box dark = dark (deferred, never a red)",
          box_stage(new_t, {"live": False, "current_system": new_top,
                            "fetched_at": "2026-08-25T10:00:00Z"}, "N" * 40)[0], "dark")
    check("stage: a CACHED current_system on a dark box is not a landing",
          box_stage(new_t, {"live": False, "current_system": new_top}, "N" * 40)[0],
          "dark")
    check("stage: served + live + current_system == toplevel = landed",
          box_stage(new_t, {"live": True, "current_system": new_top}, "N" * 40),
          ("landed", "switched to bbb-nixos-system-wallpi-new"))
    check("stage: builder error at the tip = failed",
          box_stage({"wanted_rev": "N" * 40, "built_rev": "O" * 40,
                     "last_error": "boom"}, on_old, "N" * 40)[0], "failed")
    check("stage: builder red before it saw the tip = failed (it cannot land)",
          box_stage({"wanted_rev": "O" * 40, "built_rev": "O" * 40,
                     "last_error": "unreachable 120 min"}, on_old, "N" * 40)[0],
          "failed")
    check("stage: a stale last_error behind a successful build does not red",
          box_stage({**new_t, "last_error": "old"},
                    {"live": True, "current_system": new_top}, "N" * 40)[0], "landed")
    check("stage: no manifest entry yet is a wait",
          box_stage(None, on_old, "N" * 40)[0], "waiting-builder")
    check("stage: no tip = unmerged", box_stage(new_t, on_old, "")[0], "unmerged")
    # The round's verdict: dark boxes DEFER, everything else unfinished is red.
    check("verdict: all landed = green",
          round_verdict({"wallpi": {"stage": "landed", "landed_at": "T1"},
                         "forgepi": {"stage": "landed", "landed_at": "T2"}}),
          ("green", "wallpi landed T1 (no reboot seen); forgepi landed T2 (no reboot seen)"))
    check("verdict: landed + dark = green, the dark box named as deferred",
          round_verdict({"wallpi": {"stage": "dark", "note": "served — box unreachable"},
                         "watchpi": {"stage": "landed", "landed_at": "T"}}),
          ("green", "wallpi deferred (served — box unreachable); watchpi landed T (no reboot seen)"))
    check("verdict: a box still mid-lane is red, by stage",
          round_verdict({"watchpi": {"stage": "landed", "landed_at": "T"},
                         "buildpi": {"stage": "building", "note": "2 drvs"}}),
          ("red", "watchpi landed T (no reboot seen); buildpi building — 2 drvs"))
    check("verdict: a failed merge is red",
          round_verdict({"wallpi": {"stage": "failed", "note": "gate no longer green"}})[0],
          "red")
    # --- the reboot stages ([[press-pi-round-reboot-stages]]; ADR-0078 amendment
    # 2026-08-27: every landing reboots, so the round expects one after each) ------
    M = "2026-08-27T12:00:00Z"                       # the merge
    t_m = _parse_ts(M)
    rb = {"stage": "merged", "tip": "N" * 40, "merged_at": M}   # the round's record
    up_old = "2026-08-27T09:00:00Z"                  # booted before the merge
    up_new = "2026-08-27T12:30:00Z"                  # booted after it
    on_new = {"live": True, "current_system": new_top, "booted_system": old_top,
              "booted_at": up_old}
    check("stage: switched, booted on the old system = landed (open — a reboot is expected)",
          box_stage(new_t, on_new, "N" * 40, rb, t_m + 300)[0], "landed")
    check("stage: dark, last answer AFTER the merge, inside the window = rebooting",
          box_stage(new_t, {"live": False, "current_system": new_top,
                            "fetched_at": "2026-08-27T12:10:00Z"},
                    "N" * 40, rb, t_m + 720)[0], "rebooting")
    check("stage: dark, last answer after the merge but past the window = dark, by name",
          box_stage(new_t, {"live": False, "current_system": new_top,
                            "fetched_at": "2026-08-27T12:10:00Z"},
                    "N" * 40, rb, t_m + 600 + PI_BOX_WINDOW_S),
          ("dark", "dark since 2026-08-27T12:10:00Z — did not come back in %d min: off, "
                   "or a boot its own tryboot is handling" % (PI_BOX_WINDOW_S // 60)))
    check("stage: dark, last answer BEFORE the merge = dark (wallpi off by design, deferred at once)",
          box_stage(new_t, {"live": False, "current_system": new_top,
                            "fetched_at": "2026-08-27T11:00:00Z"},
                    "N" * 40, rb, t_m + 720)[0], "dark")
    check("stage: dark with no round record (no merged_at) is dark, never rebooting",
          box_stage(new_t, {"live": False, "fetched_at": "2026-08-27T12:10:00Z"},
                    "N" * 40, None, t_m + 720)[0], "dark")
    check("stage: booted on the toplevel, commit pending = booted",
          box_stage(new_t, {"live": True, "current_system": new_top,
                            "booted_system": new_top, "booted_at": up_new,
                            "booted_via_tryboot": True, "commit_pending": True},
                    "N" * 40, rb, t_m + 1800),
          ("booted", "booted bbb-nixos-system-wallpi-new via tryboot — commit pending"))
    check("stage: commit state unread is booted (open), never committed",
          box_stage(new_t, {"live": True, "current_system": new_top,
                            "booted_system": new_top, "commit_pending": None},
                    "N" * 40, rb, t_m + 1800)[0], "booted")
    check("stage: booted on the toplevel and committed = committed",
          box_stage(new_t, {"live": True, "current_system": new_top,
                            "booted_system": new_top, "booted_at": up_new,
                            "booted_via_tryboot": True, "commit_pending": False},
                    "N" * 40, rb, t_m + 1800),
          ("committed", "booted bbb-nixos-system-wallpi-new via tryboot and committed"))
    check("stage: booted == toplevel is booted whatever path led there (landed never seen)",
          box_stage(new_t, {"live": True, "current_system": new_top,
                            "booted_system": new_top, "commit_pending": False},
                    "N" * 40, {"stage": "downloading", "merged_at": M}, t_m + 900)[0],
          "committed")
    # reverted: rebooted after the merge, not on the toplevel, having TAKEN it.
    back_old = {"live": True, "current_system": new_top, "booted_system": old_top,
                "booted_at": up_new, "booted_via_tryboot": False}
    check("stage: the box says it tried the toplevel and is booted elsewhere = reverted",
          box_stage(new_t, {**back_old, "tried_systems": [new_top]}, "N" * 40, rb,
                    t_m + 2400),
          ("reverted", "rebooted 2026-08-27T12:30:00Z onto aaa-nixos-system-wallpi-old, not "
                       "bbb-nixos-system-wallpi-new — the box says it tried it"))
    check("stage: this round saw it land and booted_at moved since = reverted",
          box_stage(new_t, back_old, "N" * 40,
                    {**rb, "stamps": {"landed": "2026-08-27T12:05:00Z"},
                     "booted_at_seen": up_old}, t_m + 2400)[0], "reverted")
    check("stage: reverted even before the old generation re-switches (current still old)",
          box_stage(new_t, {**back_old, "current_system": old_top}, "N" * 40,
                    {**rb, "booted_at_seen": up_old}, t_m + 2400)[0], "reverted")
    check("stage: NOT reverted — rebooted after the merge with no evidence it took the "
          "toplevel (wallpi switched on mid-round) = landed",
          box_stage(new_t, back_old, "N" * 40, rb, t_m + 2400)[0], "landed")
    check("stage: NOT reverted — seen landing, booted_at unchanged = landed",
          box_stage(new_t, {**on_new}, "N" * 40, {**rb, "booted_at_seen": up_old},
                    t_m + 600)[0], "landed")
    check("stage: NOT reverted — power-cycled before it downloaded = downloading",
          box_stage(new_t, {**back_old, "current_system": old_top, "rev": "O" * 40},
                    "N" * 40, rb, t_m + 600)[0], "downloading")
    check("stage: tried the toplevel but booted BEFORE the merge is not a revert",
          box_stage(new_t, {**on_new, "tried_systems": [new_top]}, "N" * 40, rb,
                    t_m + 600)[0], "landed")

    # The watch, one tick at a time, on fixture snapshots — the loop seam.
    def snap(pi, target=new_t):
        return {"collected_at": M, "pibuilder": {"targets": {"wallpi": target}},
                "pis": {"wallpi": pi}}

    def fresh():
        return {"wallpi": {"stage": "merged", "tip": "N" * 40, "merged_at": M}}

    W = PI_BOX_WINDOW_S
    # landed -> rebooting -> booted -> committed
    bx = fresh()
    check("step: landed opens the box (waitable), stamps it, records the evidence",
          (round_step(bx, ["wallpi"], snap({**on_new, "self_reboot": True}), None, t_m + 60),
           bx["wallpi"]["stage"], bx["wallpi"]["landed_at"], bx["wallpi"]["booted_at_seen"],
           bx["wallpi"]["reboot_promised"]),
          (["wallpi"], "landed", "2026-08-27T12:01:00Z", up_old, True))
    check("step: landed -> dark after the merge = rebooting, still waitable",
          (round_step(bx, ["wallpi"], snap({"live": False, "current_system": new_top,
                                            "fetched_at": "2026-08-27T12:01:00Z"}),
                      None, t_m + 180), bx["wallpi"]["stage"]),
          (["wallpi"], "rebooting"))
    check("step: rebooting -> booted (commit pending), still waitable",
          (round_step(bx, ["wallpi"], snap({"live": True, "current_system": new_top,
                                            "booted_system": new_top, "booted_at": up_new,
                                            "commit_pending": True}), None, t_m + 240),
           bx["wallpi"]["stage"]), (["wallpi"], "booted"))
    check("step: booted -> committed is terminal (nothing left to wait for)",
          (round_step(bx, ["wallpi"], snap({"live": True, "current_system": new_top,
                                            "booted_system": new_top, "booted_at": up_new,
                                            "commit_pending": False}), None, t_m + 300),
           bx["wallpi"]["stage"], sorted(bx["wallpi"]["stamps"])),
          ([], "committed", ["booted", "committed", "landed", "rebooting"]))
    check("step: a terminal box is never re-read (a later snapshot cannot move it)",
          (round_step(bx, ["wallpi"], snap(on_new), None, t_m + 360), bx["wallpi"]["stage"]),
          ([], "committed"))
    check("verdict: committed is green, stamped",
          round_verdict(bx), ("green", "wallpi committed 2026-08-27T12:05:00Z"))
    # landed -> rebooting -> reverted
    bx = fresh()
    round_step(bx, ["wallpi"], snap(on_new), None, t_m + 60)
    round_step(bx, ["wallpi"], snap({"live": False, "fetched_at": "2026-08-27T12:01:00Z"}),
               None, t_m + 180)
    check("step: rebooting -> back on the old generation with booted_at moved = reverted, terminal",
          (round_step(bx, ["wallpi"], snap(back_old), None, t_m + 900), bx["wallpi"]["stage"]),
          ([], "reverted"))
    check("verdict: reverted is red, by name",
          round_verdict(bx),
          ("red", "wallpi reverted — rebooted 2026-08-27T12:30:00Z onto aaa-nixos-system-wallpi-old, "
                  "not bbb-nixos-system-wallpi-new — this round saw it take it"))
    # dark by design: deferred at once, not waitable, never terminal
    bx = fresh()
    check("step: dark since before the merge = dark, not waitable (deferred), the round may end",
          (round_step(bx, ["wallpi"], snap({"live": False, "current_system": new_top,
                                            "fetched_at": "2026-08-27T11:00:00Z"}),
                      None, t_m + 600), bx["wallpi"]["stage"]),
          ([], "dark"))
    check("step: a dark box that wakes is re-read (lands while others still run)",
          (round_step(bx, ["wallpi"], snap(on_new), None, t_m + 660), bx["wallpi"]["stage"]),
          (["wallpi"], "landed"))
    # landed, no reboot ever: the window closes by name; green until promised
    bx = fresh()
    round_step(bx, ["wallpi"], snap(on_new), None, t_m + 60)
    check("step: landed inside the window stays waitable",
          (round_step(bx, ["wallpi"], snap(on_new), None, t_m + 60 + W - 30),
           "window_closed" in bx["wallpi"]), (["wallpi"], False))
    check("step: landed for the whole window = window closed, no longer waited for",
          (round_step(bx, ["wallpi"], snap(on_new), None, t_m + 60 + W),
           bx["wallpi"]["stage"], bx["wallpi"]["window_closed"]),
          ([], "landed", "2026-08-27T12:21:00Z"))
    check("verdict: landed with no reboot seen is GREEN by name (the reboot is not built)",
          round_verdict(bx), ("green", "wallpi landed 2026-08-27T12:01:00Z (no reboot seen)"))
    bx["wallpi"]["reboot_promised"] = True
    check("verdict: the same, when the box PROMISED a reboot (self_reboot), is red",
          round_verdict(bx),
          ("red", "wallpi landed 2026-08-27T12:01:00Z but never rebooted — its self-reboot is built"))
    check("step: a late reboot after the window is still seen (window_closed cleared on a move)",
          (round_step(bx, ["wallpi"], snap({"live": True, "current_system": new_top,
                                            "booted_system": new_top, "commit_pending": False}),
                      None, t_m + 60 + W + 600),
           bx["wallpi"]["stage"], "window_closed" in bx["wallpi"]),
          ([], "committed", False))
    # booted, never committed
    bx = fresh()
    booted_pi = {"live": True, "current_system": new_top, "booted_system": new_top,
                 "booted_at": up_new, "commit_pending": True}
    round_step(bx, ["wallpi"], snap(booted_pi), None, t_m + 60)
    check("step: booted for the whole window = window closed",
          (round_step(bx, ["wallpi"], snap(booted_pi), None, t_m + 60 + W),
           bx["wallpi"]["stage"]), ([], "booted"))
    check("verdict: booted but never committed is red",
          round_verdict(bx),
          ("red", "wallpi booted, never committed — booted bbb-nixos-system-wallpi-new — commit pending"))
    # a problem freezes the box: no stage move, no window closes on the unseen
    bx = fresh()
    round_step(bx, ["wallpi"], snap(on_new), None, t_m + 60)
    check("step: a stale snapshot moves nothing, closes nothing, keeps waiting",
          (round_step(bx, ["wallpi"], None, "hoststats snapshot is 12 min old", t_m + 60 + 2 * W),
           bx["wallpi"]["stage"], bx["wallpi"]["note"], "window_closed" in bx["wallpi"]),
          (["wallpi"], "landed", "hoststats snapshot is 12 min old", False))
    check("step: a problem does not resurrect a terminal box",
          round_step({"wallpi": {"stage": "failed", "note": "gate"}}, ["wallpi"], None,
                     "stale", t_m), [])
    # two boxes: the round waits for the slower, names each
    bx = {"wallpi": {"stage": "merged", "tip": "N" * 40, "merged_at": M},
          "forgepi": {"stage": "merged", "tip": "N" * 40, "merged_at": M}}
    two = {"collected_at": M, "pibuilder": {"targets": {"wallpi": new_t, "forgepi": new_t}},
           "pis": {"wallpi": {"live": False, "fetched_at": "2026-08-27T11:00:00Z"},
                   "forgepi": {"live": True, "current_system": new_top,
                               "booted_system": new_top, "commit_pending": False}}}
    check("step: names are per box — dark wallpi deferred, forgepi committed, nothing waitable",
          (round_step(bx, ["wallpi", "forgepi"], two, None, t_m + 60),
           bx["wallpi"]["stage"], bx["forgepi"]["stage"]), ([], "dark", "committed"))
    check("verdict: the pair, in merge order",
          round_verdict(bx),
          ("green", "wallpi deferred (served — box unreachable (last seen 2026-08-27T11:00:00Z)); "
                    "forgepi committed 2026-08-27T12:01:00Z"))
    # What the round says when it could not look.
    now_s = _parse_ts("2026-08-25T12:00:00Z")
    check("snapshot: fresh is fine",
          snapshot_problem({"collected_at": "2026-08-25T11:58:00Z"}, now_s), None)
    check("snapshot: stale is a named CHECK failure",
          "cannot see the lane" in (snapshot_problem(
              {"collected_at": "2026-08-25T11:30:00Z"}, now_s) or ""), True)
    check("snapshot: unreadable is a named CHECK failure",
          snapshot_problem(None, now_s), "hoststats snapshot unreadable")
    # Routing across the reboot boundary.
    check("pi-round pending: in flight",
          pi_round_pending({"verdict": "green", "pi_round": {"point": "7-pi-lane",
                                                                 "verdict": None}}), True)
    check("pi-round pending: concluded",
          pi_round_pending({"verdict": "green", "pi_round": {"point": "7-pi-done",
                                                                 "verdict": "green"}}), False)
    check("pi-round pending: never started", pi_round_pending({"verdict": "green"}), False)
    check("pi-round pending: no state", pi_round_pending(None), False)
    check("resume: round 1 concluded with the Pi round in flight is NOT a death",
          resume_action({"point": "6-done", "verdict": "green",
                         "pi_round": {"point": "7-pi-lane", "verdict": None}}), "noop")
    # The round's drill seam: wallpi only, and no drill = the real merge.
    check("drill: pi-merge-reject refuses wallpi",
          pi_drill_refuses("pi-merge-reject", "wallpi"), True)
    check("drill: pi-merge-reject leaves forgepi alone",
          pi_drill_refuses("pi-merge-reject", "forgepi"), False)
    check("drill: no drill merges", pi_drill_refuses("", "wallpi"), False)
    check("drill: the ladder's drill does not leak into the round",
          pi_drill_refuses("wave-reject", "wallpi"), False)

    # --- point 4's foreign-landing wall ([[press-merge-rebase]]) ----------------------
    # The refusal is a real one on this estate: three of the six repos a press merges are
    # ff-only, so a sha landing while the gate runs makes the MR unmergeable. Every branch
    # below used to be one unhandled 405.
    check("block: mergeable is not a block", merge_block({"detailed_merge_status": "mergeable"}),
          "mergeable")
    for st in MERGE_TRANSIENT:
        check("block: %s is transient" % st, merge_block({"detailed_merge_status": st}),
              "transient")
    check("block: need_rebase is the wall", merge_block({"detailed_merge_status": "need_rebase"}),
          "rebase")
    check("block: a real blocker keeps GitLab's own word",
          merge_block({"detailed_merge_status": "conflict"}), "conflict")
    check("block: no detailed field falls back to merge_status",
          merge_block({"merge_status": "cannot_be_merged"}), "cannot_be_merged")
    check("block: an MR that says nothing is 'unknown', never 'transient'",
          merge_block({}), "unknown")
    # A GitLab that did not answer ([[press-merge-forge-restarting]]): what counts as silence.
    check("forge_away: a front's 502 while the app boots is silence",
          forge_away(_FakeErr(502)), "HTTP 502")
    check("forge_away: any other status is an answer", forge_away(_FakeErr(404)), None)
    check("forge_away: a refused connection is silence",
          forge_away(urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))),
          "[Errno 111] Connection refused")
    check("forge_away: a timeout and a reply cut off are silence",
          (forge_away(TimeoutError("timed out")),
           forge_away(http.client.RemoteDisconnected("closed"))),
          ("TimeoutError: timed out", "RemoteDisconnected: closed"))
    check("forge_away: a reply that is not JSON is not silence",
          forge_away(ValueError("Expecting value")), None)
    check("receipt: no GitLab wait, no clause",
          (forge_wait_note({}, "4"), forge_wait_note(None, "7")), ("", ""))
    check("receipt: no rebase, no clause", rebase_note({"rebases": []}), "")
    check("receipt: no state at all is still empty", rebase_note(None), "")
    check("receipt: one rebase is named with both shas",
          rebase_note({"rebases": [{"repo": "manamesh", "from": "aaaaaaaa", "to": "bbbbbbbb"}]}),
          " Rebased under the gate: manamesh aaaaaaaa→bbbbbbbb (main moved).")

    # --- the waits follow progress ([[press-one-run]] session 2) ------------------------
    j = lambda name, st, **kw: {"id": hash(name) % 1000, "name": name, "status": st, **kw}
    check("failed_jobs: a real failure is the verdict",
          [x["name"] for x in failed_jobs([j("kestra-validate", "failed",
                                               failure_reason="script_failure")])],
          ["kestra-validate"])
    check("failed_jobs: allow_failure and a runner blip (retried) are not",
          failed_jobs([j("image-ident", "failed", allow_failure=True),
                       j("flake-check", "failed", failure_reason="runner_system_failure")]), [])
    check("failed_jobs: an unread list is no failure", failed_jobs(None), [])
    check("jobs_line: running with minutes, then counts",
          jobs_line([j("flake-check", "running", started_at="2026-09-14T12:00:00Z"),
                     j("a", "pending"), j("b", "created"), j("c", "success")],
                    _parse_ts("2026-09-14T12:12:30Z")),
          "flake-check running 12 min · 2 pending · 1 finished")
    check("jobs_line: nothing yet", jobs_line([], 0), "no jobs yet")
    mr_at = lambda st, sha="b" * 40: {"sha": "b" * 40, "web_url": "u",
                                      "head_pipeline": {"id": 9, "sha": sha, "status": st}}
    tr: dict = {}
    check("gate_step: an old head's failed job is never this run's verdict",
          gate_step(tr, mr_at("failed", sha="a" * 40),
                    [j("x", "failed", failure_reason="script_failure")], "b" * 40, 0)[0],
          "wait")
    v, why = gate_step({}, mr_at("running"), [j("nextcloud-ticket", "failed",
                       failure_reason="script_failure", web_url="J"), j("f", "running")],
                       "b" * 40, 0)
    check("gate_step: a failed job reds while the pipeline still runs, by name",
          (v, why.startswith("failed at job nextcloud-ticket (script_failure) J")), ("red", True))
    v, why = gate_step({}, mr_at("failed"), [j("kestra-validate", "failed",
                       failure_reason="script_failure")], "b" * 40, 0)
    check("gate_step: a failed pipeline names its jobs", (v, "kestra-validate" in why),
          ("red", True))
    tr = {}
    check("gate_step: a running job is followed, never quiet",
          [gate_step(tr, mr_at("running"), [j("flake-check", "running")], "b" * 40, t)[0]
           for t in (0, GATE_STALL_S, 3 * GATE_STALL_S)], ["wait", "wait", "wait"])
    tr = {}
    check("gate_step: nothing running or changing is quiet after the window, not before",
          [gate_step(tr, mr_at("running"), [j("a", "pending")], "b" * 40, t)[0]
           for t in (0, GATE_STALL_S - 1, GATE_STALL_S)], ["wait", "wait", "quiet"])
    check("gate_step: a state change restarts the window",
          gate_step(tr, mr_at("running"), [j("a", "running")], "b" * 40, GATE_STALL_S + 5)[0],
          "wait")
    tr = {}
    check("gate_step: jobs that could not be read are never a stall",
          [gate_step(tr, mr_at("running"), None, "b" * 40, t) for t in (0, 9 * GATE_STALL_S)],
          [("wait", "running (jobs unread)")] * 2)
    check("gate_step: green is green", gate_step({}, mr_at("success"), None, "b" * 40, 0),
          ("green", "b" * 40))
    check("downloads receipt: nothing fetched, no clause", downloads_note({}), "")
    check("downloads receipt: counted, stopped named, the longest quiet stretch beside its window",
          downloads_note({"downloads": [
              {"what": "kokoro", "outcome": "done", "longest_quiet_s": 190.2, "stall_s": 600},
              {"what": "craig", "outcome": "stalled", "longest_quiet_s": 600.0, "stall_s": 600},
              {"what": "fdk", "outcome": "done", "longest_quiet_s": None, "stall_s": 600}]}),
          " Downloads: 3, STOPPED: craig stalled, the longest quiet stretch 600 s (craig) "
          "against a 600-s stall window, 1 with the stall unread.")
    fol: dict = {}
    c = lambda inv, v: {"fetch": (inv, v)}
    steps = [lane_step(fol, ("wallpi", "built"), c("i1", 0), None, 100, 0),
             lane_step(fol, ("wallpi", "built"), c("i1", 99), None, 100, 10),
             lane_step(fol, ("wallpi", "built"), c("i1", 150), None, 100, 20),
             lane_step(fol, ("wallpi", "downloading"), c("i1", 150), None, 100, 30),
             lane_step(fol, ("wallpi", "landed"), c("i2", 50), "hoststats stale", 100, 40),
             lane_step(fol, ("wallpi", "landed"), c("i2", 120), None, 100, 50),
             lane_step(fol, ("wallpi", "landed"), {"fetch": None}, None, 100, 60),
             lane_step(fol, ("wallpi", "landed"), c("i2", 9999), None, None, 70)]
    check("lane_step: first tick / under the floor / over it / a stage / a blind stage "
          "change and a restarted counter under the floor / its growth from zero / unread / "
          "no floor",
          steps, [[], [], ["fetch"], ["stage"], [], ["stage", "fetch"], [], []])
    check("lane_step: the last movement is stamped", fol["moved_at"], 50)

    # The builder's CPU inside one long derivation ([[pi-round-stall-long-build]]).
    snap_b = lambda v, b=True: {"pibuilder": {"targets": {"wallpi": {
        "wanted_rev": "r1", "building": b, "build_cpu_s": v}}}}
    bx = {"wallpi": {"stage": "building"}, "watchpi": {"stage": "waiting-builder"}}
    check("builder_cpu: a building box's reading carries its own floor; one not building "
          "is not read", builder_cpu(snap_b(3600), bx, ["wallpi", "watchpi"]),
          {"buildpi compiling wallpi": ("r1", 3600, PI_BUILD_CPU_FLOOR_S)})
    check("builder_cpu: a box only queued at the builder is not read as compiling",
          builder_cpu(snap_b(None, b=False), bx, ["wallpi"]), {})
    check("builder_cpu: no number is no reading — absent, null, a bool, a string",
          [builder_cpu(s_, bx, ["wallpi"]) for s_ in (
              {"pibuilder": {"targets": {"wallpi": {"wanted_rev": "r1", "building": True}}}},
              snap_b(None), snap_b(True), snap_b("60"))],
          [{"buildpi compiling wallpi": None}] * 4)
    check("builder_cpu: no snapshot, nothing read (the round names that blindness itself)",
          builder_cpu(None, bx, ["wallpi"]), {})
    frozen = (("wallpi", "building", "342 drvs built, 1159 paths copied, now: "
               "unit-wpa_supplicant.service"),)
    cc = lambda v: {"buildpi compiling wallpi": ("r1", v, PI_BUILD_CPU_FLOOR_S)}
    fol = {}
    steps = [lane_step(fol, frozen, cc(v), None, None, t) for t, v in (
        (0, 0), (30, 59), (60, 120), (90, 30), (120, 59), (150, 60))]
    steps.append(lane_step(fol, frozen, {"buildpi compiling wallpi": None}, None, None, 180))
    check("lane_step: build CPU under its floor / over it (its own floor, no byte floor at "
          "all) / a build begun again / under the floor from zero / over it / unread",
          steps, [[], [], ["buildpi compiling wallpi"], [], [], ["buildpi compiling wallpi"],
                  []])

    def night(rate):
        """2026-09-23 replayed: the progress line frozen on one derivation, no bytes moving,
        buildpi's build using `rate` CPU-seconds per tick — stalled at the window's end?"""
        f: dict = {}
        for t in range(0, PI_STALL_S + 60, PI_ROUND_POLL_S):
            lane_step(f, frozen, cc(int(t / PI_ROUND_POLL_S * rate)), None, 1 << 20, t)
        return t - f["moved_at"] >= PI_STALL_S
    check("the 2026-09-23 night: four cores under a frozen line never stall; the sidecar's "
          "own trickle (~0.3 s a minute) and a flat CPU still do",
          (night(4 * PI_ROUND_POLL_S), night(0.15), night(0)), (False, True, True))
    check("cpu_clause: nothing building, nothing said", cpu_clause({}), "")
    check("cpu_clause: a read build CPU and an unread one, each named",
          (cpu_clause(cc(5)), cpu_clause({"buildpi compiling wallpi": None})),
          (", no build CPU past 60 s (buildpi compiling wallpi)",
           ", the build's CPU unread (buildpi compiling wallpi: no build_cpu_s in buildpi's "
           "manifest)"))

    # run_fetch: the real tool once (it must be on PATH wherever the press runs), then its
    # stopped ends through a stub that writes the report the tool would.
    had_downloads, saved_downloads, saved_follow = ("downloads" in _state,
                                                    _state.get("downloads"), FOLLOW_BIN)
    _state["downloads"] = []
    stub = os.path.join(tempfile.mkdtemp(prefix="press-follow-selftest-"), "stub")
    try:
        check("follow: its floor is readable", isinstance(follow_numbers().get("floor_bytes"),
                                                          int), True)
        # The interpreter already running, never `sh`: the unit's PATH has no shell, and the
        # build runs this on the unit's PATH (update-press.nix's `unitPath`).
        p = run_fetch([sys.executable, "-c", "import sys; print('out'); "
                       "sys.stderr.write('err\\n'); sys.exit(3)"], "t-real")
        check("run_fetch (real tool): the command's code, stdout, stderr without the tool's line",
              (p.returncode, p.stdout, p.stderr), (3, "out\n", "err"))
        check("run_fetch (real tool): recorded", [d["what"] for d in _state["downloads"]],
              ["t-real"])
        with open(stub, "w") as f:
            f.write("#!%s\nimport json, os, sys\na = sys.argv\n"
                    "open(os.environ['STUB_ARGV'], 'w').write(' '.join(a[1:]))\n"
                    "o = os.environ['STUB_OUTCOME']\n"
                    "o == 'none' or json.dump({'what': 't', 'outcome': o, 'rc': 124, "
                    "'seconds': 1440, 'bytes': 1181116006, 'longest_quiet_s': 600, "
                    "'stall_s': 600, 'unread': None, 'line': '[follow] t: download ' + "
                    "('STALLED — 0.2 MiB in the last 10 min (1.10 GiB over 24 min)' if o == "
                    "'stalled' else 'TIMED OUT after 2 h, still moving') + '; stopped its "
                    "process group'}, open(a[a.index('--report') + 1], 'w'))\n"
                    "sys.exit(124)\n" % sys.executable)
        os.chmod(stub, 0o755)
        globals()["FOLLOW_BIN"] = stub
        os.environ["STUB_ARGV"] = stub + ".argv"
        for outcome, lead in (("stalled", "download STALLED — 0.2 MiB"),
                              ("timed-out", "download TIMED OUT after 2 h")):
            os.environ["STUB_OUTCOME"] = outcome
            try:
                run_fetch(["nix-prefetch-docker", "--image-name", "x"], "nix-prefetch-docker x")
                got = "no exception"
            except FetchStopped as e:
                got = str(e)
            check("run_fetch: %s is a hold whose reason LEADS with the verdict" % outcome,
                  (got.startswith(lead), got[:200].count("download"), got.endswith(
                      "(nix-prefetch-docker x)")), (True, 1, True))
        check("run_fetch: the ceiling handed to the tool is FETCH_MAX_S",
              ("--max %d " % FETCH_MAX_S) in open(stub + ".argv").read() + " ", True)
        os.environ["STUB_OUTCOME"] = "none"
        try:
            run_fetch(["true"], "t-none")
            got = "no exception"
        except ValueError as e:
            got = str(e)
        check("run_fetch: a tool that left no report is an error, never a download",
              "left no report" in got, True)
        check("run_fetch: every stopped download is in the receipt",
              [d["outcome"] for d in _state["downloads"]], ["done", "stalled", "timed-out"])
    finally:
        globals()["FOLLOW_BIN"] = saved_follow
        if had_downloads:
            _state["downloads"] = saved_downloads
        else:
            _state.pop("downloads", None)   # the live run that follows starts with none
        for k in ("STUB_ARGV", "STUB_OUTCOME"):
            os.environ.pop(k, None)
        shutil.rmtree(os.path.dirname(stub), ignore_errors=True)   # runs before every press
    check("run_fetch: the self-test leaves the run's downloads as it found them",
          ("downloads" in _state, _state.get("downloads")), (had_downloads, saved_downloads))

    # A scripted GitLab. `blocks` is what detailed_merge_status says on each refused merge
    # (None = that attempt merges); `shas` are the heads the rebases produce.
    def forge(blocks, shas=(), sha0="a" * 40, merge_error=None, progress=0, stale=0):
        st = {"sha": sha0, "merges": 0, "rebases": 0, "gets": 0, "payloads": [],
              "block": "mergeable", "progress": progress, "stale": stale}

        def stub(req, *a, **k):
            url, method = req.full_url, req.get_method()
            if method == "PUT" and url.endswith("/merge"):
                st["payloads"].append(json.loads(req.data.decode()))
                i = st["merges"]; st["merges"] += 1
                blk = blocks[i] if i < len(blocks) else None
                st["block"] = blk or "mergeable"
                if blk:
                    raise _FakeErr(405, b"405 Method Not Allowed")
                st["merged"] = True   # a merged MR carries the squash sha on GET too
                return _Body({"iid": 7, "squash_commit_sha": "s" * 40})
            if method == "PUT" and url.endswith("/rebase"):
                i = st["rebases"]; st["rebases"] += 1
                st["pending"] = shas[i] if i < len(shas) else st["sha"]
                return _Body({"rebase_in_progress": True})
            st["gets"] += 1
            mr = {"iid": 7, "sha": st["sha"], "web_url": "https://forge/mr/7",
                  "detailed_merge_status": st["block"], "merge_error": merge_error,
                  "head_pipeline": {"sha": st["sha"], "status": "success"}}
            if st.get("merged"):
                mr["squash_commit_sha"] = "s" * 40
            if "pending" in st:                      # a rebase is settling
                if st["progress"] > 0:               # ... still running
                    st["progress"] -= 1
                    mr["rebase_in_progress"] = True
                elif st["stale"] > 0:                # ... finished, sha not updated YET
                    st["stale"] -= 1                 #     (the race this guard exists for)
                else:
                    st["sha"] = st.pop("pending")
                    mr["sha"] = st["sha"]
                    mr["head_pipeline"] = {"sha": st["sha"], "status": "success"}
            return _Body(mr)
        return st, stub

    real_sleep, real_state_file = time.sleep, STATE_FILE
    real_bounds = (REBASE_WAIT_MAX_S, GATE_MAX_S, GATE_STALL_S)
    snapshot = json.loads(json.dumps(_state))
    time.sleep = lambda *_a, **_k: None       # every bound below is proven, not waited out
    # ... and the bounds shrink to seconds with it: sleep is gone, so a stub scripted wrong
    # SPINS the real bound (5 min, then 45) and hangs the BUILD this test guards — measured
    # while writing check 6. A hung gate is worse than a red one: it reads as a slow runner.
    globals()["REBASE_WAIT_MAX_S"], globals()["GATE_MAX_S"] = 2, 2
    globals()["STATE_FILE"] = os.path.join(os.environ.get("TMPDIR", "/tmp"),
                                           "update-press-selftest-state.json")
    try:
        # 1. the wall itself: refused as need_rebase -> rebase -> re-gate -> merge the NEW
        #    head. The sha the merge is pinned to MUST be the rebased one, or the press
        #    would race exactly the landing it just made room for.
        _state["rebases"] = []
        seen = []
        st, stub = forge(["need_rebase", None], shas=["b" * 40])
        urllib.request.urlopen = stub
        landed = merge("tok", 7, "a" * 40, "press: t",
                       regate=lambda nh: (seen.append(nh), nh)[1])
        check("wall: the merge lands after one rebase", landed, "s" * 40)
        check("wall: exactly one rebase was asked for", st["rebases"], 1)
        check("wall: the re-gate ran on the NEW head", seen, ["b" * 40])
        check("wall: the second merge is pinned to the new head",
              st["payloads"][-1]["sha"], "b" * 40)
        check("wall: the stage-only marker survives the rebase",
              PRESS_MARKER in st["payloads"][-1]["squash_commit_message"].splitlines(), True)
        check("wall: the rebase is recorded for the receipt",
              [(r["repo"], r["from"], r["to"]) for r in _state["rebases"]],
              [("manamesh", "a" * 8, "b" * 8)])
        check("wall: and the receipt names it",
              "manamesh aaaaaaaa→bbbbbbbb" in rebase_note(_state), True)

        # 2. the transient window is UNTOUCHED — a mergeability re-check is not a wall,
        #    and nothing may rebase over it.
        _state["rebases"] = []
        st, stub = forge(["ci_still_running", None])
        urllib.request.urlopen = stub
        landed = merge("tok", 7, "a" * 40, "press: t", regate=lambda nh: nh)
        check("transient: retried, not rebased", (landed, st["rebases"]), ("s" * 40, 0))

        # 3. a real blocker refuses BY NAME, with GitLab's word, and never rebases.
        _state["rebases"] = []
        st, stub = forge(["conflict"] * 6)
        urllib.request.urlopen = stub
        try:
            merge("tok", 7, "a" * 40, "press: t", regate=lambda nh: nh)
            refusal = "no exception"
        except MergeRefused as e:
            refusal = str(e)
        check("blocker: refused by name", "conflict" in refusal and "manamesh" in refusal, True)
        check("blocker: nothing was rebased", st["rebases"], 0)

        # 4. the bound: main that keeps moving is a human's question, not a loop.
        _state["rebases"] = []
        st, stub = forge(["need_rebase"] * 9, shas=["b" * 40, "c" * 40, "d" * 40])
        urllib.request.urlopen = stub
        try:
            merge("tok", 7, "a" * 40, "press: t", regate=lambda nh: nh)
            refusal = "no exception"
        except MergeRefused as e:
            refusal = str(e)
        check("bound: stops at REBASE_MAX", st["rebases"], REBASE_MAX)
        check("bound: says so, and leaves the MR open",
              "stopped rebasing" in refusal and "left open" in refusal, True)

        # 5. a call site with no re-gate refuses instead of merging blind.
        st, stub = forge(["need_rebase"] * 6)
        urllib.request.urlopen = stub
        try:
            merge("tok", 7, "a" * 40, "press: t")
            refusal = "no exception"
        except MergeRefused as e:
            refusal = str(e)
        check("no re-gate: refused, not merged", "no re-gate" in refusal, True)
        check("no re-gate: and no rebase attempted", st["rebases"], 0)

        # 6. rebase(): the answer is "the head MOVED", not "the job says it is done" — a
        #    poll that lands between the PUT and GitLab starting the work reads the OLD sha
        #    beside rebase_in_progress:false, and returning that would merge the pre-rebase
        #    head (the estate's "a unit is active is not the work is happening" shape).
        st, stub = forge([], shas=["b" * 40], sha0="a" * 40)
        urllib.request.urlopen = stub
        st["progress"], st["stale"] = 2, 2
        got = rebase("tok", 7, "a" * 40)
        check("rebase: waits through in-progress AND the stale-sha window", got, "b" * 40)

        # 7. a conflict is a refusal, not a retry.
        st, stub = forge([], merge_error="merge conflict in flake.lock")
        urllib.request.urlopen = stub
        try:
            rebase("tok", 7, "a" * 40, name="manamesh")
            refusal = "no exception"
        except MergeRefused as e:
            refusal = str(e)
        check("rebase: a conflict names the file and leaves the MR open",
              "flake.lock" in refusal and "left open" in refusal, True)

        # 8. regate_one: a red pipeline on the rebased head refuses (it never reds the run
        #    itself — round 2 must be able to fail ONE box), and a pipeline still carrying
        #    the PRE-rebase sha is a wait, never that box's verdict.
        gate = {"iid": 7, "token": "tok", "name": "manamesh"}
        urllib.request.urlopen = lambda req, *a, **k: _Body(
            {"iid": 7, "sha": "b" * 40, "web_url": "u",
             "head_pipeline": {"sha": "b" * 40, "status": "failed"}})
        try:
            regate_one(gate, "b" * 40, "4-merge")
            refusal = "no exception"
        except MergeRefused as e:
            refusal = str(e)
        check("re-gate: a red on the rebased head refuses by name",
              "gated failed" in refusal, True)
        polls = {"n": 0}

        def _late_green(req, *a, **k):
            polls["n"] += 1
            sha = "a" * 40 if polls["n"] < 3 else "b" * 40   # the auto-cancelled old one
            return _Body({"iid": 7, "sha": "b" * 40, "web_url": "u",
                          "head_pipeline": {"sha": sha, "status": "failed" if sha == "a" * 40
                                            else "success"}})
        urllib.request.urlopen = _late_green
        check("re-gate: the auto-cancelled pre-rebase pipeline is a WAIT, not a red",
              regate_one(gate, "b" * 40, "4-merge"), "b" * 40)

        # 9. the gate's loops follow the jobs, on a clock the test moves: sleep advances it.
        clock = [1_000_000.0]
        real_time, real_mono = time.time, time.monotonic
        time.time = time.monotonic = lambda: clock[0]
        time.sleep = lambda s_=0, *_a, **_k: clock.__setitem__(0, clock[0] + (s_ or 0))
        # Ten minutes per poll keeps the journal short: this runs before every press.
        real_poll = GATE_POLL_S
        globals()["GATE_POLL_S"], globals()["GATE_STALL_S"], globals()["GATE_MAX_S"] = (
            600, 1200, 3600)

        def gate_forge(script, elsewhere=()):
            """`script`: (pipeline status, jobs) per MR poll, the last one repeating; the
            jobs endpoint answers the current poll's jobs, `/jobs?scope` answers elsewhere."""
            st = {"poll": 0, "elsewhere_reads": 0, "cur": script[0]}

            def stub(req, *a, **k):
                url = req.full_url
                if "/jobs?scope" in url:
                    st["elsewhere_reads"] += 1
                    return _Body(list(elsewhere))
                if "/pipelines/" in url:
                    return _Body(st["cur"][1])
                if "/merge_requests/" in url:
                    st["cur"] = script[min(st["poll"], len(script) - 1)]
                    st["poll"] += 1
                    return _Body({"iid": 7, "sha": "b" * 40, "web_url": "u", "head_pipeline":
                                  {"id": 9, "sha": "b" * 40, "status": st["cur"][0]}})
                return _Body({})   # ntfy
            return st, stub

        gates9 = [{"name": "manamesh", "iid": 7, "token": "tok", "head": "b" * 40}]
        try:
            st, urllib.request.urlopen = gate_forge([("running", [
                j("f", "running"), j("kestra-validate", "failed", failure_reason="script_failure")])])
            try:
                watch_gates(gates9)
                out = "no exit"
            except SystemExit:
                out = _state.get("detail", "")
            check("watch_gates: a failed job reds at the FIRST poll, by name",
                  (st["poll"], "failed at job kestra-validate" in out), (1, True))

            st, urllib.request.urlopen = gate_forge([("pending", [j("a", "pending")])])
            try:
                watch_gates(gates9)
                out = "no exit"
            except SystemExit:
                out = _state.get("detail", "")
            check("watch_gates: nothing running or changing reds STALLED after the window",
                  ("STALLED" in out and "1 pending" in out, st["elsewhere_reads"] > 0),
                  (True, True))

            st, urllib.request.urlopen = gate_forge(
                [("pending", [j("a", "pending")])] * 5 + [("success", [])],
                elsewhere=[{"name": "flake-check"}])
            check("watch_gates: queued behind a job running elsewhere is progress",
                  watch_gates(gates9), {"manamesh": "b" * 40})

            st, urllib.request.urlopen = gate_forge(
                [("running", [j("flake-check", "running")])] * 13 + [("success", [])])
            globals()["GATE_MAX_S"] = 3 * 3600
            check("watch_gates: a job running for 2 h is followed to its green",
                  watch_gates(gates9), {"manamesh": "b" * 40})
            globals()["GATE_MAX_S"] = 3600

            st, urllib.request.urlopen = gate_forge([("running", [j("f", "running")])])
            try:
                watch_gates(gates9)
                out = "no exit"
            except SystemExit:
                out = _state.get("detail", "")
            check("watch_gates: the ceiling is the backstop, and says so",
                  "did not conclude within the 60-min ceiling" in out, True)

            st, urllib.request.urlopen = gate_forge([("pending", [j("a", "pending")])])
            try:
                regate_one(gate, "b" * 40, "4-merge")
                refusal = "no exception"
            except MergeRefused as e:
                refusal = str(e)
            check("re-gate: a stalled rebased head refuses by name",
                  "STALLED at the gate" in refusal and "left open" in refusal, True)

            # 11. A GitLab that is not answering ([[press-merge-forge-restarting]]): the merge
            #     waits for it on the moved clock, reads the MR before sending anything again,
            #     and refuses by name at the bound. The first case is 2026-09-23's crash.
            real_back = FORGE_BACK_POLL_S
            globals()["FORGE_BACK_POLL_S"] = 300   # six polls in the bound: a short journal
            refused = urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
            opened = {"iid": 42, "state": "opened", "sha": "a" * 40, "web_url": "u"}
            merged = dict(opened, state="merged", squash_commit_sha="s" * 40)

            def silent_forge(puts, gets):
                """What each PUT and each GET answers, in order, the last one repeating — an
                exception instance is raised, a dict is the reply."""
                st = {"PUT": 0, "GET": 0}

                def stub(req, *a, **k):
                    m = "PUT" if req.get_method() == "PUT" else "GET"
                    out = (puts if m == "PUT" else gets)[
                        min(st[m], len(puts if m == "PUT" else gets) - 1)]
                    st[m] += 1
                    if isinstance(out, BaseException):
                        raise out
                    return _Body(out)
                return st, stub

            def nixci_merge():
                return merge("tok", 42, "a" * 40, "press: t", base="https://gitlab.manamesh.org",
                             project="manamesh/nixci", marker=False, point="4-siblings",
                             name="nixci")
            try:
                _state["forge_waits"] = []
                st, urllib.request.urlopen = silent_forge(
                    [refused, {"iid": 42}],
                    [refused, _FakeErr(502, b"GitLab is not responding"), opened, merged])
                check("silent GitLab: 2026-09-23's refusal is waited out and the merge lands",
                      (nixci_merge(), st["PUT"]), ("s" * 40, 2))
                check("silent GitLab: the wait is recorded — repo, point, how long, first why",
                      [(w["repo"], w["point"], w["waited_s"], w["why"])
                       for w in _state["forge_waits"]],
                      [("nixci", "4-siblings", 900, "[Errno 111] Connection refused")])
                check("silent GitLab: and the round-1 receipt names it, the Pi round's does not",
                      (forge_wait_note(_state, "4"), forge_wait_note(_state, "7")),
                      (" Waited for a GitLab to answer: nixci 900 s for "
                       "https://gitlab.manamesh.org ([Errno 111] Connection refused).", ""))

                st, urllib.request.urlopen = silent_forge(
                    [http.client.RemoteDisconnected("Remote end closed connection without "
                                                    "response")], [merged])
                check("silent GitLab: a merge whose reply was lost is read, never sent twice",
                      (nixci_merge(), st["PUT"]), ("s" * 40, 1))

                st, urllib.request.urlopen = silent_forge([{"iid": 42}],
                                                          [TimeoutError("timed out"), merged])
                check("silent GitLab: a read cut off after the merge waits too",
                      (nixci_merge(), st["PUT"]), ("s" * 40, 1))

                st, urllib.request.urlopen = silent_forge([refused], [dict(merged, sha="z" * 40)])
                try:
                    nixci_merge()
                    refusal = "no exception"
                except MergeRefused as e:
                    refusal = str(e)
                check("silent GitLab: a merge at a head the press did not pin is refused",
                      "merged at zzzzzzzz" in refusal and "did not gate" in refusal, True)

                _state["forge_waits"] = []
                st, urllib.request.urlopen = silent_forge([refused], [refused])
                try:
                    nixci_merge()
                    refusal = "no exception"
                except MergeRefused as e:
                    refusal = str(e)
                check("silent GitLab: one that never answers refuses at the bound, by name",
                      ("nixci's GitLab (https://gitlab.manamesh.org, MR !42) did not answer "
                       "for 30 min (last: [Errno 111] Connection refused)" in refusal,
                       "left open" in refusal, st["GET"], _state["forge_waits"]),
                      (True, True, FORGE_BACK_MAX_S // FORGE_BACK_POLL_S, []))

                st, urllib.request.urlopen = silent_forge([_FakeErr(401, b"401 Unauthorized")],
                                                          [opened])
                try:
                    nixci_merge()
                    got = "no exception"
                except urllib.error.HTTPError as e:
                    got = e.code
                check("silent GitLab: an answer is never a wait — a 401 raises at once",
                      (got, st["GET"], _state["forge_waits"]), (401, 0, []))

                # The gate's MR read: silence is `unread` — never a crash, never a stall.
                def flaky_gate(silent_polls):
                    st = {"poll": 0}

                    def stub(req, *a, **k):
                        if "/merge_requests/" in req.full_url:
                            st["poll"] += 1
                            if st["poll"] <= silent_polls:
                                raise refused
                            return _Body({"iid": 7, "sha": "b" * 40, "web_url": "u",
                                          "head_pipeline": {"id": 9, "sha": "b" * 40,
                                                            "status": "success"}})
                        return _Body({})   # ntfy
                    return st, stub

                st, urllib.request.urlopen = flaky_gate(3)   # 30 min silent > the 20-min stall
                check("silent GitLab: the gate reads it as unread and follows it to its green",
                      (watch_gates(gates9), st["poll"]), ({"manamesh": "b" * 40}, 4))
                st, urllib.request.urlopen = flaky_gate(2)
                check("silent GitLab: so does a rebased head's re-gate",
                      regate_one(gate, "b" * 40, "4-merge"), "b" * 40)
                st, urllib.request.urlopen = flaky_gate(10 ** 6)
                try:
                    watch_gates(gates9)
                    out = "no exit"
                except SystemExit:
                    out = _state.get("detail", "")
                check("silent GitLab: a gate that stays unread meets only the ceiling, by name",
                      ("did not conclude within the 60-min ceiling" in out,
                       "MR unread — its GitLab is not answering ([Errno 111] Connection "
                       "refused)" in out), (True, True))
            finally:
                globals()["FORGE_BACK_POLL_S"] = real_back

            # 10. Every wait reads the failure it waits on ([[press-one-run]] session 3):
            #     point 4's deploy wait, 4-staged's unreadable host, 6-finalize's quarantine
            #     and its bound — each loop driven through its failure, on the moved clock.
            real_waits = (DEPLOY_POLL_S, STAGE_POLL_S, STAGE_MAX_S, FINALIZE_POLL_S,
                          FINALIZE_RESTART_S, RESUME_FINALIZE_MAX_S)
            real_reads = (local_deploy_state, _sctl, host_read)
            (globals()["DEPLOY_POLL_S"], globals()["STAGE_POLL_S"], globals()["STAGE_MAX_S"],
             globals()["FINALIZE_POLL_S"], globals()["FINALIZE_RESTART_S"],
             globals()["RESUME_FINALIZE_MAX_S"]) = (600, 600, 3600, 60, 120, 600)
            L = "c" * 40

            def exit_detail(fn, *a):
                try:
                    fn(*a)
                    return "no exit"
                except SystemExit:
                    return _state.get("detail", "")
            try:
                pl = lambda st_, pid=9, sha=L: {"id": pid, "sha": sha, "status": st_,
                                                "web_url": "P%d" % pid}
                v, why = deploy_step({}, False, pl("running"), None,
                                     [j("flake-check", "failed", failure_reason="script_failure",
                                        web_url="J"), j("x", "running")], L, 0)
                check("deploy_step: a failed main job reds at once — deploys PAUSED, by name",
                      (v, "failed at job flake-check" in why and "PAUSED" in why), ("red", True))
                check("deploy_step: `deploy` carrying the landing is the verdict",
                      deploy_step({}, True, None, None, None, L, 0), ("carried", L))
                v, why = deploy_step({}, False, None, None, None, L, 0)
                check("deploy_step: an unread pipeline waits and says so",
                      (v, "unread" in why), ("wait", True))
                v, why = deploy_step({}, False, {}, None, None, L, 0)
                check("deploy_step: no pipeline yet waits and says so",
                      (v, "no pipeline on main for cccccccc yet" in why), ("wait", True))
                v, why = deploy_step({}, False, pl("failed"), pl("running", 12, "d" * 40),
                                     [j("f", "running")], L, 0)
                check("deploy_step: a landing pipeline buried by a newer one follows the newer",
                      (v, "for the newer dddddddd" in why), ("wait", True))
                v, why = deploy_step({}, False, pl("failed"), pl("failed", 12, "d" * 40),
                                     [j("tofu-validate", "failed",
                                        failure_reason="script_failure")], L, 0)
                check("deploy_step: the newer pipeline's failure is the verdict",
                      (v, "tofu-validate" in why and "pipeline 12" in why), ("red", True))
                trk: dict = {}
                check("deploy_step: a green gate whose push never shows reds after its polls",
                      [deploy_step(trk, False, pl("success"), None, [], L, i)[0]
                       for i in range(DEPLOY_GREEN_POLLS)],
                      ["wait"] * (DEPLOY_GREEN_POLLS - 1) + ["red"])
                trk = {}
                check("deploy_step: a green gate over an unread `deploy` never counts",
                      [deploy_step(trk, None, pl("success"), None, [], L, i)[0]
                       for i in range(DEPLOY_GREEN_POLLS + 1)], ["wait"] * (DEPLOY_GREEN_POLLS + 1))

                def deploy_forge(script):
                    """per poll: (deploy carries the landing, the landing pipeline's status or
                    None for none yet, its jobs); the last entry repeats."""
                    st = {"poll": 0, "cur": script[0]}

                    def stub(req, *a, **k):
                        url = req.full_url
                        if "/repository/merge_base" in url:
                            st["cur"] = script[min(st["poll"], len(script) - 1)]
                            st["poll"] += 1
                            return _Body({"id": L if st["cur"][0] else "e" * 40})
                        if "/jobs?scope" in url:
                            return _Body([])
                        if "/pipelines/" in url:
                            return _Body(st["cur"][2])
                        if "/pipelines?" in url:
                            s_ = st["cur"][1]
                            return _Body([] if s_ is None else
                                         [{"id": 9, "sha": L, "status": s_, "web_url": "P9"}])
                        return _Body({})   # ntfy
                    return st, stub

                st, urllib.request.urlopen = deploy_forge([(False, "running", [
                    j("flake-check", "failed", failure_reason="script_failure"),
                    j("f", "running")])])
                out = exit_detail(watch_deploy, "tok", L)
                check("watch_deploy: a failed main job reds at the FIRST poll, by name",
                      (st["poll"], "failed at job flake-check" in out and "PAUSED" in out),
                      (1, True))
                st, urllib.request.urlopen = deploy_forge(
                    [(False, None, [])] * 2 + [(False, "running", [j("f", "running")])]
                    + [(True, "success", [])])
                check("watch_deploy: no pipeline yet, then running, then carried — returns",
                      (watch_deploy("tok", L), st["poll"]), (None, 4))
                st, urllib.request.urlopen = deploy_forge([(False, "pending", [j("a", "pending")])])
                out = exit_detail(watch_deploy, "tok", L)
                check("watch_deploy: nothing running or changing reds STALLED",
                      "main's gate STALLED" in out and "1 pending" in out, True)
                st, urllib.request.urlopen = deploy_forge([(False, "running", [j("f", "running")])])
                out = exit_detail(watch_deploy, "tok", L)
                check("watch_deploy: the ceiling is the backstop, and says so",
                      "within the 60-min ceiling" in out, True)

                urllib.request.urlopen = lambda *a, **k: _Body({})   # red()'s ntfy
                staged_ = ({"staged": L, "staged_top": "/nix/store/t"}, None)

                def hosts_reading(script):
                    n: dict = {}

                    def read(addr):
                        h = {None: "msa2", NAS_ADDR: "nas", KOPIA_ADDR: "kopia"}[addr]
                        i = n[h] = n.get(h, -1) + 1
                        return script[h][min(i, len(script[h]) - 1)]
                    return read
                timeout_ = (None, "ssh rc=255: ssh: connect to host 100.94.1.94 port 22: "
                                  "Connection timed out")
                globals()["host_read"] = hosts_reading(
                    {"msa2": [staged_], "kopia": [staged_], "nas": [timeout_]})
                out = exit_detail(wait_staged, L)
                check("wait_staged: a host never read is named with its reason at the bound",
                      ("nas did not reach cccccccc within 60 min" in out,
                       "nas UNREAD since the wait began (ssh rc=255: ssh: connect to host "
                       "100.94.1.94 port 22: Connection timed out)" in out), (True, True))
                globals()["host_read"] = hosts_reading(
                    {"msa2": [staged_], "kopia": [staged_],
                     "nas": [({"applied": "a" * 40}, None)] * 2
                     + [(None, "ssh rc=255: No route to host")]})
                out = exit_detail(wait_staged, L)
                check("wait_staged: a host that went dark says how long, and its last word",
                      "nas UNREAD for 40 min (ssh rc=255: No route to host)" in out, True)
                globals()["host_read"] = hosts_reading(
                    {"msa2": [staged_], "kopia": [staged_], "nas": [({"applied": "a" * 40}, None)]})
                out = exit_detail(wait_staged, L)
                check("wait_staged: a readable host that never staged says what it shows",
                      "nas at applied aaaaaaaa, staged none" in out, True)
                globals()["host_read"] = hosts_reading(
                    {"msa2": [staged_], "kopia": [staged_], "nas": [timeout_, staged_]})
                check("wait_staged: a host unread at first and staged after is taken",
                      sorted(wait_staged(L)), ["kopia", "msa2", "nas"])
                check("stage_wait_line: each host's own clause",
                      stage_wait_line({"a": 1, "b": 1, "c": 1, "d": 1},
                                      {"b": {"applied": "b" * 40, "staged": L}, "c": {}},
                                      {"a": {"since": 0, "why": "w"}, "c": {"since": 60, "why": "x"}},
                                      660),
                      "a UNREAD since the wait began (w) · b at applied bbbbbbbb, staged cccccccc"
                      " · c UNREAD for 10 min (x) · d not read yet")

                # The boxes after msa2 (ADR-0101, [[press-one-order]]): a sibling marked `stage`
                # merges with the marker, point 4 reads it staged through its lane, and 6-boxes
                # reboots it — each branch driven once, on the moved clock.
                real_box = (SIBLINGS, _state["siblings"], wave, merge)
                NX = "100.94.167.39"
                NL = "d" * 40
                globals()["SIBLINGS"] = [{"name": "nixci", "stage": True, "addr": NX},
                                         {"name": "wallpi"}]
                try:
                    check("staged_siblings: only the boxes marked `stage`, in their order",
                          [r["name"] for r in staged_siblings()], ["nixci"])

                    def box_reading(script):
                        n = {"i": -1}

                        def read(addr):
                            if addr != NX:
                                raise AssertionError("read a box that is not in the order: %r" % addr)
                            n["i"] += 1
                            return script[min(n["i"], len(script) - 1)]
                        return read
                    _state["siblings"] = {"nixci": {"outcome": "merged", "landed": NL}}
                    globals()["host_read"] = box_reading(
                        [({"applied": "a" * 40}, None),
                         ({"staged": NL, "staged_top": "/nix/store/nx"}, None)])
                    stage_siblings()
                    check("stage_siblings: a box that staged its landing hands 6-boxes its target",
                          _state["siblings"]["nixci"].get("staged_top"), "/nix/store/nx")
                    _state["siblings"] = {"nixci": {"outcome": "merged", "landed": NL}}
                    globals()["host_read"] = box_reading(
                        [({"applied": NL, "profile": "/nix/store/new", "booted": "/nix/store/old"}, None)])
                    out = exit_detail(stage_siblings)
                    check("stage_siblings: a box that went live reds before any pod stops",
                          "nixci LIVE-SWITCHED dddddddd" in out, True)
                    _state["siblings"] = {"nixci": {"outcome": "merged", "landed": NL}}
                    globals()["host_read"] = box_reading(
                        [({"applied": "a" * 40}, None), (None, "ssh rc=255: No route to host")])
                    out = exit_detail(stage_siblings)
                    check("stage_siblings: a box that never stages is named at the bound, with its last word",
                          ("nixci did not stage dddddddd within 60 min" in out,
                           "nixci UNREAD for" in out and "No route to host" in out), (True, True))
                    _state["siblings"] = {"nixci": {"outcome": "noop"}}
                    globals()["host_read"] = box_reading([])
                    stage_siblings()
                    check("stage_siblings: a box with nothing merged this run is not read at all",
                          _state["siblings"]["nixci"].get("staged_top"), None)

                    check("box_target: a stage an earlier run left and nobody booted",
                          box_target({"staged": NL, "staged_top": "/s", "booted": "/b", "profile": "/s"}),
                          ("stage", "/s"))
                    check("box_target: nothing staged — the system it runs",
                          box_target({"staged": "", "staged_top": "", "booted": "/b", "profile": "/p"}),
                          ("current", "/p"))
                    check("box_target: a stage already booted is no stage",
                          box_target({"staged": NL, "staged_top": "/s", "booted": "/s", "profile": "/s"}),
                          ("current", "/s"))
                    check("box_target: a stage file its lane could not read is unread, never booted blind",
                          box_target({"staged": "unread", "staged_top": "", "profile": "/p"})[0], "unread")
                    check("box_target: no profile named is unread",
                          box_target({"staged": "", "staged_top": "", "profile": ""})[0], "unread")

                    waves = []
                    globals()["wave"] = lambda pt, h, a, top, pool=True: waves.append((pt, h, a, top, pool))
                    _state["siblings"] = {"nixci": {"outcome": "merged", "landed": NL,
                                                    "staged_top": "/nix/store/nx"}}
                    boxes_after_msa2()
                    check("boxes_after_msa2: the target point 4 captured, through the lane, no pool asked",
                          waves, [("6-boxes", "nixci", NX, "/nix/store/nx", False)])
                    check("boxes_note: the receipt names the box rebooted after msa2",
                          boxes_note(), " nixci rebooted after msa2.")
                    waves.clear()
                    _state["siblings"] = {"nixci": {"outcome": "noop"}}
                    globals()["host_read"] = box_reading(
                        [({"staged": "", "staged_top": "", "booted": "/b", "profile": "/p"}, None)])
                    boxes_after_msa2()
                    check("boxes_after_msa2: a box that staged nothing is rebooted into what it runs",
                          waves, [("6-boxes", "nixci", NX, "/p", False)])
                    waves.clear()
                    _state["siblings"] = {}
                    globals()["host_read"] = box_reading([(None, "ssh rc=255: Connection refused")])
                    out = exit_detail(boxes_after_msa2)
                    check("boxes_after_msa2: a box its lane cannot read is never rebooted blind",
                          ("nixci could not be read before its reboot" in out, waves), (True, []))
                    globals()["SIBLINGS"] = [{"name": "wallpi"}]
                    boxes_after_msa2()
                    check("boxes_after_msa2: no box in the order, nothing rebooted, the station skipped",
                          (waves, _state["acts"][[a["id"] for a in _state["acts"]].index("6-boxes")]["st"]),
                          ([], "skip"))

                    globals()["SIBLINGS"] = [{"name": "nixci", "stage": True, "addr": NX},
                                             {"name": "forgepi"}]
                    marks = {}
                    globals()["merge"] = lambda tok, iid, sha, title, marker=True, name="", **k: (
                        marks.__setitem__(name, marker) or sha)
                    _state["siblings"] = {"nixci": {"round": "x86"}, "forgepi": {"round": "x86"}}
                    merge_siblings([{"name": "manamesh"},
                                    {"name": "nixci", "token": "t", "iid": 1, "title": "x",
                                     "base": None, "project": None},
                                    {"name": "forgepi", "token": "t", "iid": 2, "title": "y",
                                     "base": None, "project": None}],
                                   {"nixci": NL, "forgepi": "e" * 40})
                    check("merge_siblings: the box in the order merges with the stage marker, the others without",
                          marks, {"nixci": True, "forgepi": False})
                finally:
                    (globals()["SIBLINGS"], _state["siblings"], globals()["wave"],
                     globals()["merge"]) = real_box
                globals()["host_read"] = real_reads[2]

                def finalize_box(states, units, start_rc=0):
                    """msa2's deploy state per read and deploy-pull's ActiveState per show, the
                    last of each repeating; every start's clock recorded."""
                    st = {"reads": 0, "shows": 0, "starts": []}

                    def lds():
                        st["reads"] += 1
                        return states[min(st["reads"] - 1, len(states) - 1)]

                    def sctl(*args):
                        if args[0] == "show":
                            st["shows"] += 1
                            return subprocess.CompletedProcess(args, 0, "ActiveState=%s\nResult="
                                                               "success\n" % units[min(
                                                                   st["shows"] - 1,
                                                                   len(units) - 1)], "")
                        if args[0] == "start":
                            st["starts"].append(clock[0])
                            return subprocess.CompletedProcess(
                                args, start_rc, "", "Unit x.service not found." if start_rc
                                else "")
                        return subprocess.CompletedProcess(args, 0, "", "")
                    globals()["local_deploy_state"], globals()["_sctl"] = lds, sctl
                    return st
                waiting_ = {"applied": "a" * 40, "staged": L}
                st = finalize_box([waiting_, {"applied": "a" * 40, "quarantined": L}], ["inactive"])
                out = exit_detail(wait_finalize, L)
                check("wait_finalize: a quarantine reds at the read that sees it, by sha",
                      (st["reads"], "msa2 QUARANTINED cccccccc" in out), (2, True))
                st = finalize_box([waiting_] * 3 + [{"applied": L}], ["inactive"])
                t0_ = clock[0]
                check("wait_finalize: applied proceeds; an idle pull is started, once a minute "
                      "at most", (wait_finalize(L), st["reads"],
                                  [t - t0_ for t in st["starts"]]), (None, 4, [0, 120]))
                st = finalize_box([waiting_], ["activating"])
                out = exit_detail(wait_finalize, L)
                check("wait_finalize: the bound holds over a pull still running, and names both",
                      ("did not finalize cccccccc within 10 min" in out,
                       "applied aaaaaaaa, staged cccccccc" in out,
                       "deploy-pull activating" in out, st["starts"]), (True, True, True, []))
                st = finalize_box([waiting_], ["inactive"], start_rc=5)
                out = exit_detail(wait_finalize, L)
                check("wait_finalize: a start the box refuses reds by name",
                      "could not start manamesh-deploy-pull.service (rc=5: Unit x.service not "
                      "found.)" in out, True)
                globals()["local_deploy_state"], globals()["_sctl"] = real_reads[:2]

                # A crash marks the record it belongs to, and no other
                # ([[press-crash-overwrites-record]]) — each shape against a real file.
                check("run_mode: the four shapes",
                      [run_mode(a) for a in (["x"], ["x", "--resume"], ["x", "--pi-round"],
                                             ["x", "--self-test", "--resume"])],
                      ["press", "resume", "pi-round", "self-test"])
                parked = {"schema": "update-press/v2", "started": "2026-09-14T12:00:32Z",
                          "point": "5.8-reboot", "points": {"5.8-reboot": "rebooting"},
                          "verdict": None, "landed": L, "boot_id": "b-earlier", "pi_round": None}
                finished = dict(parked, point="6-done", verdict="green",
                                pi_round={"point": "7-pi-done", "verdict": "red", "points": {},
                                          "boxes": {}})
                rounding = dict(finished, pi_round={"point": "7-pi-lane", "verdict": None,
                                                    "points": {}, "boxes": {}})
                check("crash_claim: a run of THIS boot is live — not the tail's",
                      crash_claim("resume", False, dict(parked, boot_id="b1"), "b1", ""), "none")
                check("crash_claim: a run that died in a reboot is the tail's",
                      crash_claim("resume", False, dict(parked, point="5.4-backup-all"), "b1",
                                  ""), "parked")
                check("crash_claim: a process that holds the record marks it",
                      crash_claim("press", True, None, "", "busy"), "held")
                crash_file = os.path.join(os.environ.get("TMPDIR", "/tmp"),
                                          "update-press-selftest-crash.json")
                real_argv, real_mode, real_sf3 = sys.argv, MODE, STATE_FILE
                globals()["STATE_FILE"] = crash_file

                def crash_as(argv, record, busy=""):
                    with open(crash_file, "w") as f:
                        json.dump(record, f)
                    with open(crash_file) as f:
                        before = f.read()
                    sys.argv = ["update-press"] + argv
                    globals()["_sctl"] = lambda *a: subprocess.CompletedProcess(
                        a, 0 if busy and a[-1] == busy else 3, "", "")
                    _state.clear()
                    _state.update(json.loads(_STATE_BLANK))
                    _state["points"]["2-resolve"] = "a fixture line"   # what a self-test leaves
                    try:
                        write_crash("unhandled: FileNotFoundError: 'sh'")
                    finally:
                        globals()["_HOLDS_RECORD"], globals()["MODE"] = False, real_mode
                        sys.argv = real_argv
                        globals()["_sctl"] = real_reads[1]
                    with open(crash_file) as f:
                        after = f.read()
                    return before == after, json.loads(after)
                try:
                    check("write_crash: the resume tail leaves a finished run's record alone",
                          crash_as(["--resume"], finished)[0], True)
                    same, rec = crash_as(["--resume"], parked)
                    check("write_crash: a run parked at 5.8 is marked, its history intact",
                          (same, rec["point"], rec["verdict"], rec["landed"],
                           sorted(rec["points"])), (False, "CRASH", "red", L,
                                                    ["5.8-reboot", "CRASH"]))
                    same, rec = crash_as(["--pi-round"], rounding)
                    check("write_crash: a round in flight is marked in pi_round; round 1 stands",
                          (rec["pi_round"]["point"], rec["pi_round"]["verdict"], rec["verdict"],
                           rec["point"]), ("CRASH", "red", "green", "6-done"))
                    check("write_crash: a round that concluded is left alone",
                          crash_as(["--pi-round"], finished)[0], True)
                    same, rec = crash_as([], finished)
                    check("write_crash: a new press's crash is its own fresh record — no fixture",
                          (rec["point"], rec["verdict"], sorted(rec["points"]), rec["landed"]),
                          ("CRASH", "red", ["CRASH"], None))
                    check("write_crash: a new press never writes over a run still landing",
                          crash_as([], parked, busy=RESUME_UNIT)[0], True)
                    check("write_crash: a bare self-test never writes a record",
                          crash_as(["--self-test"], parked)[0], True)
                    with open(crash_file, "w") as f:
                        json.dump(parked, f)
                    globals()["_sctl"] = lambda *a: subprocess.CompletedProcess(
                        a, 0 if a[-1] == RESUME_UNIT else 3, "", "")
                    out = exit_detail(claim_run)
                    with open(crash_file) as f:
                        kept = json.load(f) == parked
                    check("claim_run: a press refused while a run lands writes nothing over it",
                          ("still landing" in out, kept, _HOLDS_RECORD), (True, True, False))
                finally:
                    globals()["STATE_FILE"], globals()["_HOLDS_RECORD"] = real_sf3, False
                    globals()["_sctl"] = real_reads[1]
                    try:
                        os.remove(crash_file)
                    except OSError:
                        pass
            finally:
                (globals()["DEPLOY_POLL_S"], globals()["STAGE_POLL_S"], globals()["STAGE_MAX_S"],
                 globals()["FINALIZE_POLL_S"], globals()["FINALIZE_RESTART_S"],
                 globals()["RESUME_FINALIZE_MAX_S"]) = real_waits
                (globals()["local_deploy_state"], globals()["_sctl"],
                 globals()["host_read"]) = real_reads
        finally:
            time.time, time.monotonic = real_time, real_mono
            globals()["GATE_POLL_S"] = real_poll
    finally:
        urllib.request.urlopen = real_urlopen
        time.sleep = real_sleep
        (globals()["REBASE_WAIT_MAX_S"], globals()["GATE_MAX_S"],
         globals()["GATE_STALL_S"]) = real_bounds
        globals()["STATE_FILE"] = real_state_file
        _state.clear()
        _state.update(snapshot)

    # The press's note ([[forgepi-self-update-round-retry]]): what it says, when the ladder may go,
    # its clause, its station's three endings, and a real write and delete against a repo in a
    # scratch directory — the branch holds the note alone in an orphan commit, a second delete finds
    # it gone, and a remote that is not there raises for the caller to record.
    check("the note: its branch and file are baked from estate-lib's press-note.nix",
          bool(NOTE_BRANCH and NOTE_FILE), True)
    check("note_text: press= names the run, until= the second it lapses",
          note_text("update-press 2026-11-05T18:00:00Z", 1800000000),
          "press=update-press 2026-11-05T18:00:00Z\nuntil=1800000000\n")
    real_note_timing = (NOTE_LIFE_S, NOTE_DELIVERY_S, NOTE_MIN_LEFT_S)
    real_note_sibs, real_note_sleep = SIBLINGS, time.sleep
    note_snapshot = json.dumps(_state)
    globals().update(NOTE_LIFE_S=5400, NOTE_DELIVERY_S=960, NOTE_MIN_LEFT_S=3600)
    try:
        w = 1800000000
        check("note_plan: just written → the boxes' tick first", note_plan(w, w + 5400, w),
              ("wait", 960))
        check("note_plan: out a tick, life enough → go", note_plan(w, w + 5400, w + 960), ("go", 0))
        check("note_plan: the staging took 20 min → go at once", note_plan(w, w + 5400, w + 1200),
              ("go", 0))
        check("note_plan: the staging took 45 min, 45 of the 60 needed left → written again",
              note_plan(w, w + 5400, w + 2700), ("renew", 0))
        check("note_plan: enough now, not after the wait → written again",
              note_plan(w, w + 4200, w + 300), ("renew", 0))
        check("note_plan: a note written again can only wait, then go",
              note_plan(w + 2700, w + 2700 + 5400, w + 2700), ("wait", 960))
        n = {"written": "2026-11-05T18:00:00Z", "written_s": w, "until": w + 5400, "cleared": None,
             "repos": {"nixci": "written", "forgepi": "not reached: git push: rc=128 refused"}}
        check("note_summary: whom it reached, whom not and why", note_summary(n),
              "the press's note went to nixci at 08:00:00Z, until 09:30:00Z; it did not reach "
              "forgepi (git push: rc=128 refused) — that box fails during the ladder, as before")
        n2 = dict(n, repos={"nixci": "deleted", "forgepi": "absent"},
                  cleared="2026-11-05T18:41:07Z")
        check("note_receipt: deleted, in the rebase_note mold", note_receipt({"note": n2}),
              " The press's note went to forgepi, nixci at 08:00:00Z, until 09:30:00Z; deleted "
              "18:41:07Z.")
        n3 = dict(n, repos={"nixci": "written"}, clear_errors={"nixci": "git push: rc=128 502"})
        check("note_summary: a delete that failed says the note runs to its expiry",
              note_summary(n3), "the press's note went to nixci at 08:00:00Z, until 09:30:00Z; "
              "still out, to lapse at 09:30:00Z: nixci: git push: rc=128 502")
        check("note_receipt: no box reads one → nothing", note_receipt({"note": None}), "")

        slept = []
        time.sleep = lambda s: slept.append(s)
        now = int(time.time())
        _state["note"] = {"written": "x", "written_s": now, "until": now + 5400,
                          "repos": {"box": "written"}, "cleared": None}
        note_wait()
        check("note_wait: a fresh note → the ladder waits the boxes' tick, at its station",
              (len(slept) == 1 and 955 <= slept[0] <= 960, _state["point"]), (True, "4-note"))
        slept.clear()
        _state["note"] = None
        note_wait()
        check("note_wait: no box reads a note → the station passed, no wait",
              (slept, [a["st"] for a in _state["acts"] if a["id"] == "4-note"]), ([], ["skip"]))
        globals()["SIBLINGS"] = []
        _state["note"] = {"written": "x", "written_s": now - 2700, "until": now + 2700,
                          "repos": {"box": "written"}, "cleared": None}
        note_wait()
        # No sibling to write to: the renewal finds the same used-up note, and the station says so.
        check("note_wait: a note the staging used up is written again, and one that cannot hold "
              "is said, with no wait", ("cannot hold for the ladder" in _state["detail"], slept),
              (True, []))

        with tempfile.TemporaryDirectory() as td:
            def q(*a):
                return subprocess.run(list(a), capture_output=True, text=True)
            bare, wd = os.path.join(td, "up.git"), os.path.join(td, "box")
            q("git", "init", "-q", "--bare", "-b", "main", bare)
            q("git", "clone", "-q", bare, wd)
            tok = os.path.join(td, "token")
            with open(tok, "w") as f:
                f.write("unused: a local remote asks no credential\n")
            box = {"name": "box", "workdir": wd, "token_file": tok, "press_note": True}
            globals()["SIBLINGS"] = [box, {"name": "other", "workdir": td}]
            check("note_siblings: the boxes marked press_note alone",
                  [r["name"] for r in note_siblings()], ["box"])
            _state["note"] = None
            announce_note()
            n = _state.get("note") or {}
            check("announce_note: written, and recorded", n.get("repos"), {"box": "written"})
            ref = "refs/heads/" + NOTE_BRANCH
            check("write_note: the note's branch holds the note alone",
                  q("git", "-C", bare, "ls-tree", "--name-only", ref).stdout.split(), [NOTE_FILE])
            check("write_note: an orphan commit, so no CI file and no pipeline",
                  len(q("git", "-C", bare, "rev-list", "--parents", "-n", "1", ref).stdout.split()), 1)
            body = q("git", "-C", bare, "show", "%s:%s" % (ref, NOTE_FILE)).stdout
            check("write_note: the note as press-note.nix reads it",
                  (body.startswith("press=update-press "), body.endswith("\nuntil=%d\n" % n["until"]),
                   n["until"] - n["written_s"]), (True, True, 5400))
            check("clear_note: deleted, and the run says so",
                  (clear_note(), n["repos"], bool(n.get("cleared")),
                   q("git", "-C", bare, "rev-parse", "-q", "--verify", ref).returncode),
                  (True, {"box": "deleted"}, True, 1))
            check("delete_note: a branch already gone → absent", delete_note(box), "absent")
            q("git", "-C", wd, "remote", "set-url", "origin", os.path.join(td, "nowhere.git"))
            try:
                write_note(box, note_text("x", w))
                got = "wrote"
            except RuntimeError:
                got = "raised"
            check("write_note: a remote that is not there raises, for the caller to record", got,
                  "raised")
            _state["note"] = None
            announce_note()
            check("announce_note: a repo it cannot reach is recorded, and the run goes on",
                  ((_state["note"] or {}).get("repos") or {}).get("box", "")[:12], "not reached:")
    finally:
        time.sleep = real_note_sleep
        globals()["SIBLINGS"] = real_note_sibs
        globals().update(zip(("NOTE_LIFE_S", "NOTE_DELIVERY_S", "NOTE_MIN_LEFT_S"),
                             real_note_timing))
        _state.clear()
        _state.update(json.loads(note_snapshot))

    # Point 0's reads of the estate and the ladder's door ([[press-preflight-reads]], ADR-0073's
    # amendment of 2026-11-06): each verdict pure, each seam both ways, the wait's endings on a clock of
    # its own, and point 0 and the door end to end on stand-ins for Gatus, NetBird and the disk.
    ids = [a["id"] for a in LADDER]
    check("ladder: the door on NetBird comes after the note and before the first stop",
          ids.index("4-note") < ids.index("4-mesh") < ids.index("5.1-wallpi")
          < ids.index("5.2-stop-pods"), True)
    check("ladder: at the door the services are still up",
          [bool(a.get("down") or a.get("blind")) for a in LADDER if a["id"] == "4-mesh"], [False])

    def _ep(key, *oks):
        return {"key": key, "results": [{"success": ok} for ok in oks]}

    eps = [_ep("hosts_msa2", False, True), _ep("services_taskmesh", True, False),
           _ep("reboot_nas", False), _ep("reboot_nixci", False), {"key": "hosts_new", "results": []}]
    check("red_keys: the newest result decides, and a row with none yet is no row",
          red_keys(eps), ["services_taskmesh", "reboot_nas", "reboot_nixci"])
    check("estate_reds: the three hosts' reboot debt passes; nixci's red and the rest hold",
          estate_reds(eps), (["services_taskmesh", "reboot_nixci"], ["reboot_nas"]))

    class _Vfs:
        def __init__(self, blocks, bfree, bavail):
            self.f_blocks, self.f_bfree, self.f_bavail = blocks, bfree, bavail

    check("disk_pct: df's Use%, rounded up — 89.01 is 90", disk_pct(_Vfs(10000, 1099, 1099)), 90)
    check("disk_pct: exactly 85 is 85", disk_pct(_Vfs(1000, 150, 150)), 85)
    check("disk_pct: blocks kept for root are neither used nor available, as in df",
          disk_pct(_Vfs(1000, 200, 100)), 89)
    try:
        disk_pct(_Vfs(0, 0, 0))
        got = "a number"
    except ValueError:
        got = "unread"
    check("disk_pct: a filesystem that reports no blocks is a reading not taken", got, "unread")

    refused = urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
    check("mesh_verdict: 401 and 403 to a request without a token are management up",
          (mesh_verdict(401), mesh_verdict(403)), (None, None))
    check("mesh_verdict: the outage's 503, and a 200 no token earns, are not",
          (mesh_verdict(503), mesh_verdict(200)), ("it answered HTTP 503", "it answered HTTP 200"))
    check("mesh_verdict: a refused connection and a timeout, each in its own words",
          (mesh_verdict(refused), mesh_verdict(TimeoutError("timed out"))),
          ("no answer: [Errno 111] Connection refused", "no answer: TimeoutError: timed out"))

    check("drill_reds: preflight-red adds its row, any other drill or none leaves the read alone",
          (drill_reds("preflight-red", ["a"]), drill_reds("preflight-disk", ["a"]), drill_reds("", [])),
          (["a", "drill_preflight-red"], ["a"], []))
    check("drill_disk_limit: preflight-disk holds the real reading to 1 %, nothing else moves it",
          (drill_disk_limit("preflight-disk", 85), drill_disk_limit("preflight-red", 85),
           drill_disk_limit("", 85)), (1, 85, 85))
    nb = "https://netbird.example"
    check("drill_netbird: preflight-netbird sends every read of point 0 to the dead address, "
          "none of the door's",
          [drill_netbird("preflight-netbird", "0-preflight", i, nb) for i in (1, 9)]
          + [drill_netbird("preflight-netbird", "4-mesh", 1, nb)],
          [DRILL_DEAD_URL, DRILL_DEAD_URL, nb])
    check("drill_netbird: ladder-netbird sends the door's first two reads there, then NetBird, "
          "and none of point 0's",
          [drill_netbird("ladder-netbird", "4-mesh", i, nb) for i in (1, 2, 3)]
          + [drill_netbird("ladder-netbird", "0-preflight", 1, nb)],
          [DRILL_DEAD_URL, DRILL_DEAD_URL, nb, nb])
    check("drill_netbird: no drill asks NetBird itself", drill_netbird("", "4-mesh", 1, nb), nb)
    check("drills: the four are the press's, each at the point that takes it",
          [(DRILL_MODE[d], KNOWN_DRILLS[d][0])
           for d in ("preflight-red", "preflight-disk", "preflight-netbird", "ladder-netbird")],
          [("press", "0-preflight")] * 3 + [("press", "4-mesh")])
    check("drill_note: a wait drill says it waits and refuses, the disk's that it refuses at "
          "once, the door's that the ladder runs",
          ("WAITS" in drill_note("preflight-netbird", "press")
           and "REFUSES" in drill_note("preflight-netbird", "press"),
           "REFUSES at once" in drill_note("preflight-disk", "press"),
           "RUNS as in any press" in drill_note("ladder-netbird", "press")), (True, True, True))

    check("estate_wait_note: nothing waited → nothing", estate_wait_note({"estate_waits": []}), "")
    check("estate_wait_note: each wait by station, seconds and cause",
          estate_wait_note({"estate_waits": [
              {"point": "0-preflight", "waited_s": 90, "for": "hosts_msa2 red on the status page"},
              {"point": "4-mesh", "waited_s": 60, "for": "NetBird quiet"}]}),
          " Waited on the estate: 0-preflight 90 s for hosts_msa2 red on the status page; "
          "4-mesh 60 s for NetBird quiet.")

    real_est = {k: globals()[k] for k in (
        "gatus_statuses", "ask_netbird", "read_disk_pct", "ntfy", "note_wait", "write_state",
        "PRESS_DRILL", "ESTATE_WAIT_S", "NOTE_LIFE_S", "NOTE_DELIVERY_S", "NOTE_MIN_LEFT_S")}
    real_est_sleep, real_est_mono = time.sleep, time.monotonic
    est_snapshot = json.dumps(_state)
    clock, naps, wrote, pages, replans = {"t": 0.0}, [], [], [], []

    def _nap(sec):
        naps.append(sec)
        clock["t"] += sec

    def _ws(point, detail="", *a, **k):
        wrote.append((point, detail))
        return real_est["write_state"](point, detail, *a, **k)

    try:
        time.sleep, time.monotonic = _nap, (lambda: clock["t"])
        globals().update(write_state=_ws, ntfy=pages.append, ESTATE_WAIT_S=120, PRESS_DRILL="",
                         NOTE_LIFE_S=5400, NOTE_DELIVERY_S=960, NOTE_MIN_LEFT_S=3600)

        check("estate_wait: nothing named → the go at once, no nap, nothing written",
              (estate_wait("0-preflight", lambda: [], 1800), naps, wrote), ((0, [], []), [], []))
        script = [["x red"], ["x red"], []]
        check("estate_wait: named twice, then clear → the go after two naps, the first cause kept",
              (estate_wait("0-preflight", lambda: script.pop(0), 1800), naps),
              ((60, ["x red"], []), [30, 30]))
        check("estate_wait: the station says why it waits, written once while that holds",
              [(p, d[:38]) for p, d in wrote], [("0-preflight", "waiting — x red; read again every 30 s")])
        naps.clear()
        check("estate_wait: never clear → back at the bound with what is still named, read every poll",
              (estate_wait("4-mesh", lambda: ["y"], 120), naps), ((120, ["y"], ["y"]), [30, 30, 30, 30]))
        naps.clear()
        check("estate_wait: a bound of 0 reads once and waits not at all",
              (estate_wait("4-mesh", lambda: ["z"], 0), naps), ((0, ["z"], ["z"]), []))

        green = [_ep("hosts_msa2", True), _ep("reboot_nas", False)]
        rows = {"seq": [green]}

        def _gatus(results=100):
            got = rows["seq"].pop(0) if len(rows["seq"]) > 1 else rows["seq"][0]
            if isinstance(got, Exception):
                raise got
            return got

        def _eio():
            raise OSError("EIO")

        globals().update(gatus_statuses=_gatus, read_disk_pct=lambda: 64,
                         ask_netbird=lambda base: refused if base == DRILL_DEAD_URL else 401)

        def _pre():
            clock["t"] = 0.0
            _state.pop("estate_waits", None)
            _state["verdict"] = None
            try:
                preflight_estate()
                return "go", _state["detail"]
            except SystemExit:
                return _state.get("verdict"), _state["detail"]

        verdict, said = _pre()
        check("point 0: a green page with reboot debt goes, and names the debt it lets through",
              (verdict, "every row green (2) but reboot_nas — reboot debt" in said,
               "root disk at 64 %" in said, "(HTTP 401)" in said, _state.get("estate_waits")),
              ("go", True, True, True, None))
        globals()["read_disk_pct"] = lambda: 85
        verdict, said = _pre()
        check("point 0: msa2's root disk at the limit refuses at once, by its numbers",
              (verdict, "is at 85 % and the press refuses at 85 %" in said, clock["t"]),
              ("cancelled", True, 0.0))
        globals()["read_disk_pct"] = _eio
        verdict, said = _pre()
        check("point 0: a disk it could not read refuses — unread is never under the limit",
              (verdict, "could not be read (EIO)" in said), ("cancelled", True))
        globals()["read_disk_pct"] = lambda: 64
        rows["seq"] = [OSError("timed out"), [_ep("hosts_msa2", False)], green]
        verdict, said = _pre()
        check("point 0: an unread page, then a red row, are waited on, and the clear goes on",
              (verdict, "it waited 60 s for that" in said,
               [(w["point"], w["waited_s"], w["for"][:42]) for w in _state.get("estate_waits") or []]),
              ("go", True, [("0-preflight", 60, "the status page could not be read (timed o")]))
        rows["seq"] = [[_ep("services_x", False)]]
        pages.clear()
        verdict, said = _pre()
        check("point 0: a row that stays red is refused at the bound by name, nothing touched, paged",
              (verdict, said.startswith("services_x red on the status page — still so after 120 s"),
               said.endswith("the press refuses, nothing touched"),
               pages[-1].startswith("update run CANCELLED at point 0-preflight: services_x red")),
              ("cancelled", True, True, True))
        rows["seq"] = [green]
        globals()["PRESS_DRILL"] = "preflight-netbird"
        verdict, said = _pre()
        check("point 0, preflight-netbird: the silence is waited on and refused, in the socket's words",
              (verdict, said.startswith("NetBird's management did not answer as it does while it is "
                                        "up (no answer: [Errno 111] Connection refused) — still so")),
              ("cancelled", True))
        globals()["PRESS_DRILL"] = "preflight-red"
        verdict, said = _pre()
        check("point 0, preflight-red: the drill's row on a green page is refused at the bound",
              (verdict, said.startswith("drill_preflight-red red on the status page — still so")),
              ("cancelled", True))
        globals()["PRESS_DRILL"] = "preflight-disk"
        verdict, said = _pre()
        check("point 0, preflight-disk: the real reading, held to 1 %",
              (verdict, "is at 64 % and the press refuses at 1 %" in said), ("cancelled", True))

        globals().update(PRESS_DRILL="", note_wait=lambda: replans.append(_state["point"]))
        _state.update(note=None, verdict=None)
        _state.pop("estate_waits", None)
        clock["t"] = 0.0
        mesh_door("a" * 40)
        check("the door: NetBird answering → the ladder starts, no wait, no note re-planned",
              (_state["point"], _state["detail"], replans, _state.get("estate_waits")),
              ("4-mesh", "NetBird's management answered (HTTP 401) — the ladder starts", [], None))
        now = int(time.time())
        _state["note"] = {"written": "x", "written_s": now - 3000, "until": now + 2400,
                          "repos": {"box": "written"}, "cleared": None}
        globals()["PRESS_DRILL"] = "ladder-netbird"
        clock["t"] = 0.0
        mesh_door("a" * 40)
        check("the door, ladder-netbird: two dead reads waited out, the used-up note sent back to "
              "4-note, NetBird asked again, then the ladder",
              (_state["point"], _state["detail"], replans,
               [(w["point"], w["waited_s"]) for w in _state.get("estate_waits") or []]),
              ("4-mesh", "NetBird's management answered (HTTP 401) after 60 s of waiting — the "
               "ladder starts", ["4-mesh"], [("4-mesh", 60)]))
        replans.clear()
        _state["note"]["until"] = now + 5000
        _state.pop("estate_waits", None)
        clock["t"] = 0.0
        mesh_door("a" * 40)
        check("the door: a wait that leaves the note enough life does not go back to 4-note",
              (replans, [(w["point"], w["waited_s"]) for w in _state.get("estate_waits") or []]),
              ([], [("4-mesh", 60)]))
        globals().update(PRESS_DRILL="", ask_netbird=lambda base: 503)
        _state.update(note=None, verdict=None)
        clock["t"] = 0.0
        try:
            mesh_door("b" * 40)
            out = "no exit"
        except SystemExit:
            out = _state["detail"]
        check("the door: a NetBird that does not answer stops the run red, nothing stopped, by name",
              (_state["verdict"], out.startswith("NetBird's management did not answer as it does "
                                                 "while it is up (it answered HTTP 503) — still so "
                                                 "after 120 s"),
               "nothing was stopped or rebooted; bbbbbbbb stays staged" in out),
              ("red", True, True))
    finally:
        time.sleep, time.monotonic = real_est_sleep, real_est_mono
        globals().update(real_est)
        _state.clear()
        _state.update(json.loads(est_snapshot))

    check("self-test: every block leaves the run state exactly as it found it",
          json.dumps(_state, sort_keys=True), state_at_start)
    check("self-test: it ends holding no record", _HOLDS_RECORD, False)
    if fails:
        print("update-press self-test: FAILED %d of %d" % (len(fails), ran["n"]),
              file=sys.stderr)
        for f in fails:
            print("  - " + f, file=sys.stderr)
        sys.exit(1)
    print("update-press self-test: %d/%d — title parsing, the MR title inside GitLab's "
          "limit (the 305-character press counted down, the door's backstop), "
          "error-body surfacing, no-retry-on-401, a refused MR create or refresh red "
          "by name, sha-pinned squash merge + stage-only marker, sibling "
          "merge (marker-less, own GitLab), sibling lane router (ADR-0078), "
          "status parsing, staged verdicts, resume routing, drill seams (wave-reject "
          "reaches nas only; every drill announceable and routed to the unit that "
          "takes it, per-drill wording so a hold is never announced as a red), "
          "path-ruled picker "
          "(recipes, stops, one-legal-hop rule incl. the illegal-jump refusal, "
          "the runner floor bounding the pick with the wait named, the pair — a minor "
          "with no runner release no candidate — and nixci's runner plan: the pair, "
          "the stuck runner, a new major crossed first, none published; its pin "
          "contract, GitLab's checksum entry and signature verdicts, gpgv on a signed "
          "fixture — good, one changed byte, another key — and the shipped keyring's "
          "fingerprint; and resolve_gitlab end to end: the hop under the floor, the hold "
          "at it, an unreadable runner, the runner unasked when nothing is newer, the "
          "pair moved in one press with the forge's half named for round 2, and the "
          "runner's write current, never down, held by name on a refused signature, a "
          "byte mismatch, an unreadable pin or no plan), 5.2's two-dialect stop list + "
          "the eval-resolved keep-up "
          "check + the no-spelled-keep-up-unit scan (ADR-0080 rule 4), 5.2's receipt "
          "reader (a receipt of this run or refused by name, the live line naming the "
          "units still up, survivors/failed/UNREAD/keep-up each its own sentence by "
          "unit, a force-kill named but not a red, the everything-already-down shape) "
          "+ 5.8's receipt parse (clean with its two numbers, NOT clean with every "
          "problem line verbatim, UNREAD, a body killed at its bound), the resume "
          "tail's boot-id gate + the quarantine verdict + the estate-wide debt check, "
          "the Pi "
          "round (arch split, gate persistence without the token, the box stage "
          "machine incl. the false-landing trap and the reboot stages — rebooting/"
          "booted/committed/reverted, the per-box window, the loop seam — the "
          "defer-vs-red verdict, the "
          "reboot-boundary routing, the pi-merge-reject seam), the vendor release-branch guard (same release opens, a mismatch or an unreadable ref HOLDS by name, follows/no-vendor pass) and its vendor-hold DRILL (the seam doctors one variable of one named sibling's lock and the REAL guard writes the hold, the same lock undrilled still passes, the caller's lock unmutated, no leak to another sibling or another drill, and a shape the seam cannot use is 'unavailable' rather than a silent pass), estate-lib in step (a lock's pin read, an input absent told from a lock unread, a copy that trails told from a source that moved and from a copy with other content, every repo on one commit passing, two commits, two contents or an unread lock refused with each repo's pin named — [[press-runs-itself]] #35), and point 4's foreign-landing wall (GitLab's block vocabulary, the transient window untouched, rebase + re-gate + merge on the NEW head, the REBASE_MAX bound, a conflict and a red re-gate refused by name, the rebase's head-MOVED answer through both races, the receipt clause), a merge that waits out a GitLab that is not answering (a refused connection and a booting front's 502 waited through, a lost reply read before anything is sent again, a merge at a head the press did not pin refused, the bound by name, an answer never waited on, the receipt clause per round; the gate and a re-gate reading it as unread to their green or their ceiling), the walker (registry split + token challenge, the version routes incl. the Debian suffix and a non-numeric label, label composition incl. the kept v, the successor probe, the version-tag class: the shape's full match, the highest pick, the newer-looking outsider warning, every tags/list page + the page cap; a dry and a real walk in a scratch workspace: current / moved / held-by-name ×3 / the opt-out / the pair file as two recipes / the lockstep copy moved with its recipe or held on a missing copy / the restated base config held on drift, the rewrite roundtrip, the receipt clause; point 6's landing bar: counted from msa2's boot into the landing, a fresh green met, a fresh red failing it at the first read in the row's own words, the bound's reason, an unreadable Gatus named) the major-hop rider (the successor taken and N+2 never asked, an unreadable probe held by name, the trackedTag line moved with the pins — session 26), the release-line rider (lines read from the list and the smallest above taken, never N+2; the patch first, the wait named; a tag lagging a newer patch waits; a pre-release, a backwards tag and an unreadable list held by name; the trackedTag line moved with the pins, and the next press taking the next step — [[press-release-lines]]), the sidecar's pairing (equal / newer / OLDER host, unreadable eval, the hop's rewrite), and the SOURCE-pin walk (nix32→SRI against a measured pair, the -unstable-<date> version shape, the contract's eight refusals, the exactly-once attr law both ways; a dry and a real walk: a branch route moving rev + hash + the yarn-deps hash together, a tags route moving version + hash, coupled files refreshed from the fetched tree, the successor REPORTED and never taken, current on the second pass, and four sad paths — a failed prefetch, a dark forge whose neighbour still resolves, a missing coupled file that copies NOTHING, and a declared attr the file does not carry, held before anything is fetched), the press's own PATH (every required tool carries its why, a missing one is named in declaration order, and the two INHERITED from prefetch-yarn-deps' branches are declared rather than assumed), that tool's MASKING (node noise and stack frames dropped, the Error line and object dump kept, the worker-race named with the way to see the cause, a different rm failure not mistaken for it, the excerpt bounded), the self-test's own journal marker, and the waits that follow progress (a download under the real follow tool keeps its code, stdout and stderr; a stall and a ceiling hold by a verdict-first reason and land in the receipt; a missing report is an error; the gate reds a failed job at the first poll, never an old head's, a blip the gate retries or an unreadable job list, stalls only when nothing runs anywhere, follows a runner busy elsewhere and a 2-h job, and keeps its ceiling; the Pi round's lane reading — stages, a blind snapshot, counters over the floor, a restarted fetch, an unread counter, and the builder's CPU inside one long derivation: its own floor, a build begun again, unread, the 2026-09-23 night replayed), the waits that read their failure (main's gate followed to `deploy`: a failed job reds at the first poll, a newer pipeline buries the one it superseded, a green gate whose push never shows reds, a stall and the ceiling; an unreadable wave host named with its reason and how long; 6-finalize reds a quarantine at the read that sees it, starts an idle pull once a minute at most and holds its bound over a running one), the press's note (its text; the ladder's plan — wait, go, written again; its clause; 4-note's three endings; a real write and delete in a scratch repo, the note alone in an orphan commit, a second delete finding it gone, a remote that is not there recorded and the run going on — [[forgepi-self-update-round-retry]]), point 0's reads of the estate (the newest result decides, the three hosts' reboot debt passing and nixci's not, df's Use%% rounded up and a disk not read refused, NetBird's 401 as up and a 503, a refused connection or a timeout as not, the wait's go, clear and bound on a clock of its own, each refusal paged by name, the four drills' seams both ways) and the ladder's door (NetBird answering, two dead reads waited out with a used-up note sent back to 4-note, and the red with nothing stopped — [[press-preflight-reads]]), and the run record's one writer (a crash marks the run it belongs to or leaves the record alone, a refused press writes nothing, the self-test leaves the state as it found it and holds no record)"
          % (ran["n"], ran["n"]))


# --- main ------------------------------------------------------------------------

def crash_detail(tb: str) -> str:
    """Pure (self-tested): the one-line CRASH state for an unhandled exception —
    the which-exit rule's floor. Without it a crash freezes the state file at the
    last in-progress line and the wall shows 'still resolving' forever (measured
    2026-08-22: 40 minutes of 'wallpi: nix flake update' over a dead press)."""
    lines = [ln for ln in tb.strip().splitlines() if ln.strip()]
    return "unhandled: %s" % (lines[-1].strip() if lines else "unknown")


def run_mode(argv) -> str:
    """Pure (self-tested): which of the script's four shapes this process is."""
    for flag, mode in (("--self-test", "self-test"), ("--resume", "resume"),
                       ("--pi-round", "pi-round")):
        if flag in argv:
            return mode
    return "press"


def crash_claim(mode: str, holds: bool, disk, boot_id: str, busy: str) -> str:
    """Pure (self-tested): whose record an unhandled crash is written onto.
      'held'   this process already holds the record — mark the crash on it.
      'parked' it crashed before reading a record that is waiting on it: the resume tail's
               run parked at 5.8 or dead in a reboot, or a Pi round with a point and no
               verdict — load that record and mark the crash there, its history intact.
      'fresh'  a new press that crashed before its claim while nothing is landing — the
               crash is its own new record, as a new run's first line always is.
      'none'   the record belongs to a run still going or to a finished one this process
               has no claim on — leave it; this unit's failure and the journal are the
               crash's voice. A bare --self-test never holds a record.
    Without it the handler flushed whatever the process held, which before a load is a
    blank state (2026-09-14 20:28:44Z: press 5's receipt and Pi round, replaced)."""
    if holds:
        return "held"
    if mode == "resume":
        return "parked" if resume_action(disk, boot_id) in ("resume", "died") else "none"
    if mode == "pi-round":
        return "parked" if pi_round_pending(disk) else "none"
    if mode == "press":
        return "none" if busy else "fresh"
    return "none"


def write_crash(detail: str):
    """main()'s CRASH line, onto the record crash_claim names."""
    global MODE
    mode = run_mode(sys.argv)
    disk = None if _HOLDS_RECORD else load_state()
    busy = landing_units() if mode == "press" and not _HOLDS_RECORD else ""
    claim = crash_claim(mode, _HOLDS_RECORD, disk, current_boot_id(), busy)
    print("[update-press]%s CRASH onto the record: %s — %s" % (
        " [self-test]" if SELF_TEST else "", claim, {
            "held": "this run's", "parked": "the run waiting on this unit, loaded from disk",
            "fresh": "a new press's own", "none": "left as it is"}[claim]))
    if claim == "none":
        return
    if claim in ("parked", "fresh"):
        _state.clear()
        _state.update(disk if claim == "parked" else json.loads(_STATE_BLANK))
        if mode == "pi-round":
            MODE = "pi-round"
        hold_record()
    # verdict="red" is load-bearing, not decoration: the press unit's own
    # failure is this crash's voice. A verdict-less CRASH state would make
    # the resume unit scream "died" a SECOND time — into whatever converge
    # restarts it next, failing that activation and quarantining an
    # unrelated rev (measured 2026-08-22 08:20Z, rev 718cf3e8).
    write_state("CRASH", detail, verdict="red")


def main():
    try:
        return _press()
    except SystemExit:
        raise
    except Exception:
        tb = traceback.format_exc()
        try:
            write_crash(crash_detail(tb))
        except Exception:
            pass
        print(tb, file=sys.stderr)
        sys.exit(1)


def _press():
    try:
        _self_test()  # always-on: prove the teeth before trusting them
    finally:
        # The clear lives where no exit can skip it: a check that RAISES would leave
        # the marker on, and the next state line is main()'s CRASH — the one line that
        # must never read as a fixture.
        globals()["SELF_TEST"] = False
    if "--self-test" in sys.argv:
        return
    if "--resume" in sys.argv:
        return resume()  # point 6, run by manamesh-update-resume.service at boot
    if "--pi-round" in sys.argv:
        return pi_round()  # point 7, manamesh-update-pi-round.service (round 2)

    global WORK_DIR, STATE_FILE
    dry = "--dry-run" in sys.argv
    token = ""
    if dry:
        # Dry run operates on the current checkout (the mold's behaviour): no
        # credentials, no push — but it DOES rewrite that checkout's flake.lock.
        WORK_DIR = os.getcwd()
        STATE_FILE = os.path.join(os.environ.get("TMPDIR", "/tmp"),
                                  "update-press-dry-state.json")
        hold_record()   # its own scratch record, never the live one
    else:
        claim_run()
        try:
            token = open(TOKEN_FILE).read().strip()
        except OSError:
            red("0-preflight", "token file %s unreadable — mint the update-press "
                "project token first (see hosts/msa2/update-press.nix)" % TOKEN_FILE,
                cancelled=True)
        preflight(token)

    _state["boot_id"] = current_boot_id()
    write_state("2-resolve", "nix flake update")
    if not dry:
        ensure_workspace()
    summary = flake_update()
    note_estate_lib()
    pins = prefetch_pins(token, dry=dry)
    print("[update-press] resolve: %s" % gitlab_summary())
    print("[update-press] resolve: %s" % recipes_summary())
    print("[update-press] resolve: %s" % images_summary())
    print("[update-press] resolve: %s" % sources_summary())
    moved_lock = lock_moved()
    manamesh_moved = moved_lock or bool(pins)
    if moved_lock:
        _state["kernels"] = read_kernel_moves()

    if dry:
        # Dry run stays manamesh-only: sibling workspaces + credentials live on msa2.
        if manamesh_moved:
            print("update-press (dry-run): would open/refresh %s as %r"
                  % (BRANCH, mr_title(moved_lock, summary)))
            subprocess.run(["git", "--no-pager", "diff", "--stat", "--",
                            "flake.lock"], cwd=WORK_DIR)
        else:
            print("update-press (dry-run): manamesh lock current, 0 pins")
        would = [r for r in (_state.get("recipes") or {}).values() if r["outcome"] == "dry"]
        if (_state.get("netbird") or {}).get("outcome") == "dry":
            would.append(_state["netbird"])
        print("update-press (dry-run): %d recipe move(s) would be prefetched + rewritten "
              "in a real press (dry resolves, never downloads)" % len(would))
        print("update-press (dry-run): %d image group(s) would be rewritten in place"
              % len([r for r in (_state.get("images") or {}).values()
                     if r["outcome"] == "dry"]))
        print("update-press (dry-run): %d source pin(s) would be prefetched + rewritten "
              "(dry resolves the ref, never fetches the tree)"
              % len([r for r in (_state.get("sources") or {}).values()
                     if r["outcome"] == "dry"]))
        print("update-press (dry-run): %d sibling repo(s) configured — resolved "
              "only in a real run" % len(SIBLINGS))
        return

    siblings = resolve_siblings()
    estate_lib_agreement(siblings)
    ready = [r for r in siblings if r["outcome"] == "ready"]

    if not manamesh_moved and not ready:
        # Standing debt: an earlier run landed a press commit and stopped before its
        # ladder (or a marker landing is otherwise staged un-activated). A press's job
        # is "the estate has TAKEN the update", so finish it: run the ladder against
        # the current tip instead of declaring a hollow green (2026-08-18, the
        # second press's false red left exactly this state behind).
        tip = subprocess.run(["git", "rev-parse", "origin/main"],
                             capture_output=True, text=True,
                             cwd=WORK_DIR).stdout.strip()
        debt, unread = staged_hosts_on(tip) if tip else ([], [])
        if debt:
            _state["landed"] = tip
            write_state("2-resolve", "nothing new to update — but %s is staged "
                        "un-activated on %s%s; running the ladder to finish it"
                        % (tip[:8], ",".join(debt),
                           " (unread: %s)" % ",".join(unread) if unread else ""))
            orchestrate(tip, expect_stage=False)
            return
        write_state("2-resolve", "nothing to update — no-op press. %s. %s. %s. %s. %s%s"
                    % (gitlab_summary(), recipes_summary(), images_summary(),
                       sources_summary(), sibling_summary(), estate_wait_note(_state)),
                    verdict="green")
        ntfy("update press: nothing to update (flake inputs current; %s; %s; %s; %s). %s"
             % (gitlab_summary(), recipes_summary(), images_summary(), sources_summary(),
                sibling_summary()))
        return

    gates = []
    title = ""
    if manamesh_moved:
        title = mr_title(moved_lock, summary)
        body = "\n".join([
            "One-press update, points 2–4 of the sequence ([[update-one-press]] — "
            "every MR in the arc claims its points). Opened by "
            "`manamesh-update.service` on msa2.",
            "", "```", summary, "```", "",
            "Scope: flake inputs + declared `pullImage` recipes (the press never "
            "writes compose lines, ADR-0075). " + gitlab_summary() + " — a moved "
            "gitlab recipe is still gated by the admission ticket and doored by the "
            "switch preflight ([[gitlab-update-path]]). " + recipes_summary() + " — "
            "the sidecar paired to the host agent's version and every recipe with a "
            "tracked tag re-resolved ([[press-recipe-versions]]); each moved recipe is "
            "gated as a derivation by the forge and lands under the ladder below. "
            + images_summary() + " — every marked image line in the CI, runner and "
            "Kestra homes re-resolved in place (part 3: the consumers pull by digest, "
            "nothing is prefetched). " + sources_summary() + " — every build that fetches "
            "upstream SOURCE re-resolved at its declared ref, rev and hashes rewritten "
            "together ([[craig-upstream-on-press]]); a moved source pin is a REBUILD the "
            "forge gates before this MR can merge. The squash commit carries "
            "the stage-only marker: hosts STAGE this landing (`boot`, nothing "
            "activates) and the press's ladder (backups, then reboot waves "
            "nas→kopia→msa2) activates it. " + sibling_summary() + ".",
        ])
        _git("config", "user.name", "manamesh update-press")
        _git("config", "user.email", "update-press@manamesh.org")
        _git("commit", "-m", title, "--", "flake.lock", *pins)
        _git("push", "-f", "origin", BRANCH)
        head = subprocess.run(["git", "rev-parse", BRANCH], capture_output=True,
                              text=True, cwd=WORK_DIR).stdout.strip()
        iid, url, verb = open_or_refresh_mr(token, title, body)
        _state["mr"] = url
        write_state("2-resolve", "%s %s" % (verb, url))
        gates.append({"name": "manamesh", "token": token, "iid": iid, "head": head,
                      "base": None, "project": None, "title": title})
    gates += open_sibling_mrs(ready)

    shas = watch_gates(gates)

    if not manamesh_moved:
        # Sibling-only press: nothing lands on the wave hosts, so no marker, no
        # backups, no reboots — merge the siblings and let their own lanes converge.
        # A parked staged landing from an earlier run still gets its ladder.
        merge_siblings(gates, shas)
        tip = subprocess.run(["git", "rev-parse", "origin/main"],
                             capture_output=True, text=True,
                             cwd=WORK_DIR).stdout.strip()
        debt, unread = staged_hosts_on(tip) if tip else ([], [])
        if debt:
            _state["landed"] = tip
            write_state("4-siblings", "sibling MRs merged; %s is also staged "
                        "un-activated on %s%s — running the ladder to finish it"
                        % (tip[:8], ",".join(debt),
                           " (unread: %s)" % ",".join(unread) if unread else ""))
            orchestrate(tip, expect_stage=False)
            return
        # A box after msa2 that merged stages and waits: no ladder runs, so its reboot is here.
        if any((_state["siblings"].get(r["name"]) or {}).get("outcome") == "merged"
               for r in staged_siblings()):
            stage_siblings()
            boxes_after_msa2()
        write_state("6-boxes" if boxes_note() else "4-siblings",
                    "x86 sibling landings merged — %snothing to stage on the wave hosts. "
                    "%s%s%s" % ("each converges via its own lane; " if not boxes_note()
                                else boxes_note().strip() + " ",
                                sibling_summary(), forge_wait_note(_state, "4"),
                                estate_wait_note(_state)), verdict="green")
        ntfy("update press: sibling-only round 1 complete — %s.%s%s" % (
            sibling_summary(),
            boxes_note() or " Nothing staged on the boxes after msa2.",
            " The Pi round starts now: %s." % ", ".join(gated_pis()) if gated_pis() else ""))
        # Nothing x86 is in flight, so round 2 needs no green to wait for.
        hand_off_pi_round()
        return

    write_state("4-merge", "gate green — merging %s" % shas["manamesh"][:8])
    mg = next(g for g in gates if g["name"] == "manamesh")
    try:
        landed = merge(token, mg["iid"], shas["manamesh"], title,
                       regate=lambda new_head: regate_one(mg, new_head, "4-merge"))
    except MergeRefused as e:
        # The which-exit rule at the one point that used to have no exit line: before
        # [[press-merge-rebase]] a refused merge was an unhandled 405 and the state file
        # said `CRASH`, with the MR and every gated Pi MR open and nothing naming why.
        red("4-merge", str(e))
    _state["landed"] = landed
    watch_deploy(token, landed)

    write_state("4-merge", "landed %s, deploy advanced — hosts STAGE it (stage-only "
                "marker; nothing activates before the backups)" % landed[:8])
    # Points 5.1-5.8; the sibling merges ride after_staged (point 4's second half —
    # see merge_siblings). Ends in msa2's own reboot; the resume tail (--resume, at
    # boot) finishes point 6 and the receipt.
    orchestrate(landed, after_staged=lambda: merge_siblings(gates, shas))


if __name__ == "__main__":
    main()
