#!/usr/bin/env python3
"""manamesh-update.service — the one-press update job ([[update-one-press]]).

MR 1 built points 0-4 (press -> one commit -> gated -> merged -> deploy advanced);
MR 2 adds the orchestration ladder (stage-only landings, points 5-6) and the
post-reboot resume tail (`--resume`, run by manamesh-update-resume.service at boot).

The sequence this implements, in the task file's easy words:

    0    preflight   kopia reachable? forge reachable?   -> else cancel + ntfy the reason
    1    press       systemctl start (the hub button is MR 3; until then, by hand)
    2    resolve     nix flake update -> one MR  (prefetch pass: 0 pullImage sets today)
    3    gate        poll the MR pipeline                 -> red: cancel, MR left open
    4    merge       sha-pinned squash merge (the squash message carries the stage-only
                     marker) -> deploy advances -> every wave host STAGES via `boot`,
                     nothing activates (modules/deploy-pull.nix reads the marker)
    5.1  wallpi      SKIPPED in v1 — harmonia holds no Pi artifacts yet
    5.2  stop pods   everything but the hub and ntfy (the wall + the pager stay up)
    5.3  ntfy        kopia-backup-ntfy: stop -> snapshot -> its own trap restarts it
    5.4  backup all  every other kopia job, 1-min stagger, WAIT for all
    5.5  forgepi     SKIPPED in v1 — same reason as 5.1
    5.6  nas         reboot -> back on the staged generation, pool ONLINE
    5.7  kopia       reboot -> back on the staged generation, pool ONLINE
    5.8  msa2        reboots itself; the resume tail picks up at boot
    6    resume      finalize -> pods autostart -> Gatus drains green -> receipt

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
FORGE_REPO_URL, TOKEN_FILE, STATE_FILE, WORK_DIR, NTFY_TOPIC, KOPIA_SERVER — plus the
GIT_CONFIG_* lazy credential helper (the deploy-pull idiom: the token never enters argv).

Local dry run (no credentials, no push; DOES rewrite the workspace's flake.lock):
    update-press --dry-run       # or --self-test for just the teeth
"""

import io
import json
import os
import re
import socket
import subprocess
import sys
import time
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
# Pod units to stop at 5.2 — baked at EVAL from config.manamesh.pods (hub + ntfy
# excluded there), never a runtime glob: oneshot+RemainAfterExit units report zero
# `running` on a healthy msa2 (docs/runbook-reboot-round.md's measurement trap).
POD_STOP_UNITS = os.environ.get("POD_STOP_UNITS", "").split()
# Backup job names for 5.4 (everything except ntfy, which is point 5.3's own step).
BACKUP_JOBS = sorted(os.environ.get("BACKUP_JOBS", "").split())
REBOOT_KEY_FILE = os.environ.get("REBOOT_KEY_FILE", "/run/secrets/reboot_trigger_key")
NAS_ADDR = os.environ.get("NAS_ADDR", "100.94.1.94")
# kopia's box = the kopia repo server's box; one pin, parsed from KOPIA_SERVER.
KOPIA_ADDR = urllib.parse.urlparse(KOPIA_SERVER).hostname or "100.94.4.51"
DEPLOY_STATE_DIR = os.environ.get("DEPLOY_STATE_DIR", "/var/lib/manamesh/state")
GATUS_API = os.environ.get("GATUS_API", "http://100.94.131.135:8080/api/v1")

GATE_POLL_S, GATE_MAX_S = 20, 45 * 60
DEPLOY_POLL_S, DEPLOY_MAX_S = 15, 20 * 60
STAGE_POLL_S, STAGE_MAX_S = 30, 60 * 60
BACKUP_POLL_S, BACKUP_MAX_S = 30, 90 * 60
WAVE_POLL_S, WAVE_MAX_S = 15, 20 * 60
RESUME_FINALIZE_MAX_S = 25 * 60
RESUME_PODS_MAX_S = 20 * 60
RESUME_GATUS_MAX_S = 30 * 60

_state = {"schema": "update-press/v1", "started": None, "updated": None,
          "point": None, "points": {}, "verdict": None, "detail": "", "mr": None,
          "landed": None}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def write_state(point: str, detail: str = "", verdict=None):
    """Atomic state write — every point transition lands here; hoststats relays it."""
    _state["started"] = _state["started"] or _now()
    _state["updated"] = _now()
    _state["point"] = point
    _state["points"][point] = detail or "ok"
    _state["detail"] = detail
    if verdict is not None:
        _state["verdict"] = verdict
    tmp = STATE_FILE + ".tmp"
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(tmp, "w") as f:
        json.dump(_state, f, indent=1)
    os.replace(tmp, STATE_FILE)
    print("[update-press] %s%s" % (point, ": " + detail if detail else ""))


def ntfy(msg: str):
    """Best-effort page. Never fails the run (the backup-reporter discipline: a dead
    reporter must not inflate the run's verdict) — but the miss is recorded in state."""
    try:
        urllib.request.urlopen(urllib.request.Request(
            NTFY_TOPIC, data=msg.encode(), method="POST"), timeout=15).read()
    except Exception as e:  # noqa: BLE001 — deliberate: reporting is best-effort
        _state["points"]["ntfy-miss"] = "%s: %s" % (type(e).__name__, e)


def _api(path: str, token: str, data: dict | None = None, method: str | None = None):
    url = "%s/api/v4/projects/%s%s" % (
        FORGE_URL, urllib.parse.quote(PROJECT, safe=""), path)
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"PRIVATE-TOKEN": token, "Content-Type": "application/json"},
        method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode()
    except urllib.error.HTTPError as e:
        # [[pin-bot-mr-race]]'s lesson, kept: say what the server actually said.
        sys.stderr.write("forge %s %s -> %d: %s\n"
                         % (method or "GET", path, e.code, e.read().decode()[:800]))
        raise
    return json.loads(body) if body else {}


def title_for(summary: str) -> str:
    inputs = re.findall(r"Updated input '([^']+)'", summary)
    named = ", ".join(inputs[:4]) + (", +%d more" % (len(inputs) - 4) if len(inputs) > 4 else "")
    return "press: flake.lock — %s" % (named or "refresh")


def _git(*args, cwd=None):
    # cwd resolves at CALL time — a def-time default would freeze WORK_DIR before
    # main()'s dry-run redirect.
    subprocess.run(["git", *args], check=True, cwd=cwd or WORK_DIR)


def red(point: str, reason: str, cancelled: bool = False) -> "NoReturn":
    verdict = "cancelled" if cancelled else "red"
    write_state(point, reason, verdict=verdict)
    ntfy("update run %s at point %s: %s" % (verdict.upper(), point, reason))
    sys.exit("update-press: %s at %s — %s" % (verdict, point, reason))


# --- point 0 ---------------------------------------------------------------------

def preflight(token: str):
    write_state("0-preflight", "checking kopia + forge")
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


def prefetch_pins() -> list[str]:
    """The ADR-0075 half of the resolve pass: refresh every declared `pullImage`
    argument set via nix-prefetch-docker. ZERO sets are declared today — the seam is
    here so each [[service-shape-migrate-rest]] landing enlarges what a press covers
    without touching the sequence. Never writes compose lines (ADR-0075)."""
    return []


def lock_moved() -> bool:
    return subprocess.run(["git", "diff", "--quiet", "--", "flake.lock"],
                          cwd=WORK_DIR).returncode != 0


def open_or_refresh_mr(token: str, title: str, body: str):
    q = urllib.parse.urlencode({"source_branch": BRANCH, "target_branch": "main",
                                "state": "opened"})
    existing = _api("/merge_requests?%s" % q, token)
    if existing:
        iid = existing[0]["iid"]
        _api("/merge_requests/%d" % iid, token,
             data={"title": title, "description": body}, method="PUT")
        return iid, existing[0]["web_url"], "refreshed"
    payload = {"source_branch": BRANCH, "target_branch": "main", "title": title,
               "description": body, "remove_source_branch": True}
    # [[pin-bot-mr-race]]: GitLab can 400 when the create lands a few hundred ms after
    # the push. Retry the RACE only — a 401 must fail on the first attempt, loudly.
    for attempt in range(4):
        try:
            mr = _api("/merge_requests", token, data=payload, method="POST")
            return mr["iid"], mr["web_url"], "opened"
        except urllib.error.HTTPError as e:
            if e.code != 400 or attempt == 3:
                raise
            time.sleep(2 * (attempt + 1))


# --- points 3 + 4 ----------------------------------------------------------------

def watch_gate(token: str, iid: int) -> str:
    """Poll the MR's head pipeline to a verdict. Returns the MR head sha on green."""
    deadline = time.monotonic() + GATE_MAX_S
    while time.monotonic() < deadline:
        mr = _api("/merge_requests/%d" % iid, token)
        pipe = mr.get("head_pipeline") or {}
        status = pipe.get("status", "created")
        write_state("3-gate", "pipeline %s (%s)" % (status, pipe.get("web_url", "queued")))
        if status == "success":
            return mr["sha"]
        if status in ("failed", "canceled", "skipped"):
            red("3-gate", "gate %s — MR left open for inspection: %s"
                % (status, mr["web_url"]))
        time.sleep(GATE_POLL_S)
    red("3-gate", "gate did not conclude within %d min" % (GATE_MAX_S // 60))


def squash_message(title: str) -> str:
    """The squash commit's message carries the stage-only marker as its own line —
    modules/deploy-pull.nix greps for it (grep -qFx) and stages the landing via
    `boot` on every host, so nothing activates before the run's backups."""
    return "%s\n\n%s\n" % (title, PRESS_MARKER)


def merge(token: str, iid: int, head_sha: str, title: str) -> str:
    """sha-pinned squash merge (race-safe against a moved branch — the CLAUDE.md
    lesson). Retries ONLY GitLab's not-yet-mergeable 405/406 window."""
    payload = {"sha": head_sha, "squash": True, "should_remove_source_branch": True,
               "squash_commit_message": squash_message(title)}
    for attempt in range(5):
        try:
            _api("/merge_requests/%d/merge" % iid, token, data=payload, method="PUT")
            break
        except urllib.error.HTTPError as e:
            if e.code not in (405, 406) or attempt == 4:
                raise
            time.sleep(10)
    mr = _api("/merge_requests/%d" % iid, token)
    return mr.get("squash_commit_sha") or mr.get("merge_commit_sha") or ""


def watch_deploy(token: str, landed_sha: str):
    """`advance-deploy` fast-forwards `deploy` after the main-branch gate; the press
    is NOT a second advancer (the FF gate stays the safety boundary) — it only waits."""
    deadline = time.monotonic() + DEPLOY_MAX_S
    while time.monotonic() < deadline:
        commits = _api("/repository/commits?ref_name=deploy&per_page=30", token)
        if any(c["id"] == landed_sha for c in commits):
            return
        write_state("4-merge", "landed %s; waiting for deploy to advance"
                    % landed_sha[:8])
        time.sleep(DEPLOY_POLL_S)
    red("4-merge", "merged %s but `deploy` did not advance within %d min — the main "
        "gate may be red (deploys PAUSED, ADR-0070 §7)"
        % (landed_sha[:8], DEPLOY_MAX_S // 60))


# --- the orchestration ladder: points 5.1-5.8 (MR 2) -----------------------------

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
    for k in ("staged", "staged_top", "applied"):
        try:
            with open(os.path.join(DEPLOY_STATE_DIR, k)) as f:
                d[k] = f.read().strip()
        except OSError:
            d[k] = ""
    d["booted"] = os.path.realpath("/run/booted-system")
    d["profile"] = os.path.realpath("/nix/var/nix/profiles/system")
    try:
        with open("/proc/sys/kernel/random/boot_id") as f:
            d["boot_id"] = f.read().strip()
    except OSError:
        d["boot_id"] = ""
    return d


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
      ('pending', None)       not there yet."""
    if st.get("staged") == landed and st.get("staged_top"):
        return ("staged", st["staged_top"])
    if st.get("applied") == landed:
        if st.get("profile") and st.get("profile") == st.get("booted"):
            return ("noop", st["profile"])
        return ("live-switched", None)
    return ("pending", None)


def host_state(addr) -> dict | None:
    if addr is None:
        return local_deploy_state()
    rc, out, _err = run_ssh(addr, "status")
    return parse_status(out) if rc == 0 else None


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
    pending = dict(hosts)
    deadline = time.monotonic() + STAGE_MAX_S
    while pending and time.monotonic() < deadline:
        for h, addr in sorted(pending.items()):
            st = host_state(addr)
            if st is None:
                continue  # host mid-splay/mid-build; the deadline bounds this
            mode, top = staged_verdict(st, landed)
            if mode == "live-switched" and not expect_stage:
                # nothing new landed this run, so the tip reached this host through
                # ordinary (marker-less) live switches — its reboot target is the
                # current profile, which the reboot makes the booted system.
                mode, top = "applied", st.get("profile", "")
            if mode == "live-switched":
                red("4-staged", "%s LIVE-SWITCHED %s — the stage-only marker did not "
                    "hold; stopping before any pod stop or reboot" % (h, landed[:8]))
            if mode in ("staged", "noop", "applied") and top:
                targets[h] = top
                modes[h] = mode
                del pending[h]
        if pending:
            write_state("4-staged", "waiting for %s on %s"
                        % (",".join(sorted(pending)), landed[:8]))
            time.sleep(STAGE_POLL_S)
    if pending:
        red("4-staged", "%s did not reach %s within %d min"
            % (",".join(sorted(pending)), landed[:8], STAGE_MAX_S // 60))
    write_state("4-staged", " · ".join("%s %s" % (h, modes[h]) for h in sorted(modes)))
    return targets


def stop_pods():
    """5.2: stop every pod but the hub (the wall) and ntfy (the pager — its stop
    belongs to 5.3's backup unit, whose trap restarts it). An absent unit is
    off-mode/disabled — a cold tree, fine (ADR-0045)."""
    write_state("5.2-stop-pods", "stopping %d pod units (hub + ntfy stay up)"
                % len(POD_STOP_UNITS))
    fails = []
    for u in POD_STOP_UNITS:
        if _sctl("cat", u).returncode != 0:
            continue
        if _sctl("stop", u).returncode != 0:
            fails.append(u)
    if fails:
        red("5.2-stop-pods", "failed to stop: %s" % " ".join(fails))
    if _sctl("is-active", "--quiet", "manamesh-pod-hub.service").returncode != 0:
        red("5.2-stop-pods", "hub pod not active after the stop pass — the wall "
            "would go dark for the whole run")


def ntfy_backup():
    """5.3: kopia-backup-ntfy owns the stop -> snapshot -> restart-via-trap window;
    ntfy was deliberately NOT stopped at 5.2, so the trap sees it active and
    restarts it — pages flow for the rest of the run."""
    write_state("5.3-ntfy-backup", "kopia-backup-ntfy: stop -> snapshot -> start")
    p = _sctl("start", "--wait", "kopia-backup-ntfy.service")
    if p.returncode != 0:
        red("5.3-ntfy-backup", "kopia-backup-ntfy FAILED (rc=%d) — "
            "journalctl -u kopia-backup-ntfy" % p.returncode)
    if _sctl("is-active", "--quiet", "manamesh-pod-ntfy.service").returncode != 0:
        red("5.3-ntfy-backup", "ntfy pod not active after its backup window")


def backup_all():
    """5.4: every other kopia job — one start per minute (Daniel: overlap fine),
    then WAIT for all; any failure reds the run with the job named."""
    units = ["kopia-backup-%s.service" % j for j in BACKUP_JOBS]
    for i, u in enumerate(units):
        write_state("5.4-backup-all", "starting %s (%d/%d, 1-min stagger)"
                    % (u, i + 1, len(units)))
        if _sctl("start", "--no-block", u).returncode != 0:
            red("5.4-backup-all", "could not enqueue %s" % u)
        if i < len(units) - 1:
            time.sleep(60)
    deadline = time.monotonic() + BACKUP_MAX_S
    while time.monotonic() < deadline:
        running = [u for u in units
                   if _sctl("is-active", u).stdout.strip() in ("active", "activating")]
        if not running:
            break
        write_state("5.4-backup-all", "waiting on %d: %s" % (len(running), " ".join(
            u.removeprefix("kopia-backup-").removesuffix(".service") for u in running)))
        time.sleep(BACKUP_POLL_S)
    else:
        red("5.4-backup-all", "backups still running after %d min" % (BACKUP_MAX_S // 60))
    failed = [u for u in units if _sctl("is-failed", "--quiet", u).returncode == 0]
    if failed:
        red("5.4-backup-all", "backup FAILED: %s — journalctl -u <unit>; run stopped "
            "before any reboot" % " ".join(failed))
    write_state("5.4-backup-all", "all %d backups green" % len(units))


def wave(point: str, host: str, addr: str, want_top: str):
    """5.6/5.7: reboot one wave host and watch it RETURN — back means a NEW boot
    (boot_id changed — for a no-op host `booted == want_top` is true BEFORE the
    reboot too, so booted alone would pass without one) into want_top (the target
    captured at 4-staged) with its tank pool ONLINE."""
    st0 = host_state(addr)
    pre_boot_id = (st0 or {}).get("boot_id", "")
    write_state(point, "%s: reboot -> watch it return" % host)
    rc, _out, err = run_ssh(addr, "reboot")
    if rc == 2:
        red(point, "%s rejected the reboot request: %s" % (host, err.strip()))
    # any other nonzero is the connection dropping as the box goes down — expected
    time.sleep(15)
    deadline = time.monotonic() + WAVE_MAX_S
    while time.monotonic() < deadline:
        st = host_state(addr)
        if st is not None and st.get("boot_id") and st["boot_id"] != pre_boot_id:
            booted = st.get("booted", "")
            if booted == want_top and st.get("pool") == "ONLINE":
                write_state(point, "%s back: rebooted into the expected generation, "
                            "pool ONLINE" % host)
                return
            if booted and booted != want_top:
                red(point, "%s booted %s but the expected generation was %s — bad boot "
                    "or rollback; STOPPED in place (attended recovery, see the task "
                    "file's red table)" % (host, booted, want_top))
        time.sleep(WAVE_POLL_S)
    red(point, "%s did not return within %d min — STOPPED in place; console may be "
        "needed" % (host, WAVE_MAX_S // 60))


def orchestrate(landed: str, expect_stage: bool = True):
    """Points 5.1-5.8. Serial, every step named in state (hoststats relays it),
    ntfy at the moments the wall cannot show."""
    for u in ("manamesh-pod-hub.service", "manamesh-pod-ntfy.service"):
        if u in POD_STOP_UNITS:
            red("5-config", "%s is in POD_STOP_UNITS — the eval-side exclusion "
                "broke; refusing to run the ladder" % u)
    staged_top = wait_staged(landed, expect_stage)
    ntfy("update run: %s staged on msa2+nas+kopia, nothing activated. Starting the "
         "ladder: pods stop, backups, reboot waves. Gatus red storm expected and "
         "accepted (no mute — Daniel 2026-08-18)." % landed[:8])
    write_state("5.1-wallpi", "SKIPPED — harmonia holds no wallpi artifacts yet, a "
                "poke would mean a Pi compiling ([[pi-nixcache-consumers]]); v1 waves "
                "are nas/kopia/msa2")
    stop_pods()
    ntfy_backup()
    backup_all()
    write_state("5.5-forgepi", "SKIPPED — same reason as 5.1 (forgepi is aarch64; "
                "its artifacts are not in harmonia)")
    wave("5.6-nas", "nas", NAS_ADDR, staged_top["nas"])
    wave("5.7-kopia", "kopia", KOPIA_ADDR, staged_top["kopia"])
    mode, _ = staged_verdict(local_deploy_state(), landed)
    if mode == "pending" or (mode == "live-switched" and expect_stage):
        red("5.8-msa2-reboot", "msa2 no longer holds %s as staged/applied (%s) — "
            "refusing to reboot" % (landed[:8], mode))
    write_state("5.8-reboot", "msa2 rebooting into the staged generation — "
                "manamesh-update-resume finishes point 6 after boot")
    ntfy("update run: msa2 rebooting now (the dashboard gaps here) — the resume "
         "tail reports point 6 when it's back.")
    subprocess.run(["systemctl", "reboot"], check=False)
    time.sleep(600)  # the shutdown takes this unit with it; never reached


# --- the resume tail: point 6 (manamesh-update-resume.service, at boot) -----------

def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def resume_action(st) -> str:
    """Pure routing (self-tested): 'noop' | 'resume' | 'died'. Every boot runs the
    resume unit; only a run parked at 5.8-reboot is continued, and a run caught
    mid-flight by an UNPLANNED reboot dies LOUDLY — the press unit itself is taken
    silently by the reboot, so this is that death's only voice."""
    if not st or st.get("verdict") is not None:
        return "noop"
    if st.get("point") == "5.8-reboot":
        return "resume"
    if st.get("point"):
        return "died"
    return "noop"


def gatus_red_endpoints() -> list:
    with urllib.request.urlopen(urllib.request.Request(
            GATUS_API + "/endpoints/statuses?page=1&pageSize=100"), timeout=20) as r:
        eps = json.loads(r.read().decode())
    reds = []
    for ep in eps:
        results = ep.get("results") or []
        if results and not results[-1].get("success"):  # results are oldest-first
            reds.append(ep.get("key") or ep.get("name", "?"))
    return reds


def resume():
    st = load_state()
    act = resume_action(st)
    if act == "noop":
        print("[update-press] resume: no press run parked at reboot — nothing to do")
        return
    _state.update(st)  # continue the SAME run's state file, points history intact
    if act == "died":
        red(st["point"], "msa2 rebooted while the run was at %s — the run is dead; "
            "investigate before pressing again" % st["point"])
    landed = st.get("landed") or ""
    write_state("6-finalize", "msa2 back — poking deploy-pull to finalize %s" % landed[:8])
    deadline = time.monotonic() + RESUME_FINALIZE_MAX_S
    while time.monotonic() < deadline:
        _sctl("start", "manamesh-deploy-pull.service")  # blocks through the apply
        if local_deploy_state().get("applied") == landed:
            break
        time.sleep(60)
    else:
        red("6-finalize", "msa2 did not finalize %s within %d min (deploy state: %r)"
            % (landed[:8], RESUME_FINALIZE_MAX_S // 60, local_deploy_state()))
    write_state("6-pods", "waiting for pods to autostart (deliberately-off stays off)")
    deadline = time.monotonic() + RESUME_PODS_MAX_S
    while time.monotonic() < deadline:
        failed = _sctl("list-units", "--state=failed", "--plain", "--no-legend",
                       "manamesh-pod-*").stdout.strip()
        if failed:
            red("6-pods", "pod unit(s) FAILED after the reboot: %s" % failed)
        starting = _sctl("list-units", "--state=activating", "--plain", "--no-legend",
                         "manamesh-pod-*").stdout.strip()
        hub_up = _sctl("is-active", "--quiet", "manamesh-pod-hub.service").returncode == 0
        ntfy_up = _sctl("is-active", "--quiet", "manamesh-pod-ntfy.service").returncode == 0
        if not starting and hub_up and ntfy_up:
            break
        time.sleep(20)
    else:
        red("6-pods", "pods still starting after %d min" % (RESUME_PODS_MAX_S // 60))
    write_state("6-gatus", "pods up — waiting for Gatus to drain green")
    deadline = time.monotonic() + RESUME_GATUS_MAX_S
    reds = ["not-yet-queried"]
    while time.monotonic() < deadline:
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
    write_state("6-done", "estate green — run complete", verdict="green")
    ntfy("update COMPLETE: %s activated estate-wide — backups taken, nas/kopia/msa2 "
         "rebooted, pods up, Gatus green. %s" % (landed[:8], st.get("mr") or ""))


# --- self-test -------------------------------------------------------------------

def _self_test():
    """Prove the teeth on every run — a press job's dangerous state is a silent no-op
    (the flake-lock mold's rule, kept verbatim in spirit)."""
    fails = []

    def check(name, got, want):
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

    if fails:
        print("update-press self-test: FAILED %d of 17" % len(fails), file=sys.stderr)
        for f in fails:
            print("  - " + f, file=sys.stderr)
        sys.exit(1)
    print("update-press self-test: 17/17 — title parsing, error-body surfacing, "
          "no-retry-on-401, sha-pinned squash merge + stage-only marker, status "
          "parsing, staged verdicts, resume routing")


# --- main ------------------------------------------------------------------------

def main():
    if "--self-test" in sys.argv:
        return _self_test()
    _self_test()  # always-on: prove the teeth before trusting them
    if "--resume" in sys.argv:
        return resume()  # point 6, run by manamesh-update-resume.service at boot

    global WORK_DIR, STATE_FILE
    dry = "--dry-run" in sys.argv
    token = ""
    if dry:
        # Dry run operates on the current checkout (the mold's behaviour): no
        # credentials, no push — but it DOES rewrite that checkout's flake.lock.
        WORK_DIR = os.getcwd()
        STATE_FILE = os.path.join(os.environ.get("TMPDIR", "/tmp"),
                                  "update-press-dry-state.json")
    else:
        try:
            token = open(TOKEN_FILE).read().strip()
        except OSError:
            red("0-preflight", "token file %s unreadable — mint the update-press "
                "project token first (see hosts/msa2/update-press.nix)" % TOKEN_FILE,
                cancelled=True)
        preflight(token)

    write_state("2-resolve", "nix flake update")
    if not dry:
        ensure_workspace()
    summary = flake_update()
    pins = prefetch_pins()
    print("[update-press] prefetch: %d pullImage argument sets declared "
          "(grows as services migrate — ADR-0075)" % len(pins))

    if not lock_moved() and not pins:
        # Standing debt: an earlier run landed a press commit and stopped before its
        # ladder (or a marker landing is otherwise staged un-activated). A press's job
        # is "the estate has TAKEN the update", so finish it: run the ladder against
        # the current tip instead of declaring a hollow green (2026-08-18, the
        # second press's false red left exactly this state behind).
        tip = ""
        if not dry:
            tip = subprocess.run(["git", "rev-parse", "origin/main"],
                                 capture_output=True, text=True,
                                 cwd=WORK_DIR).stdout.strip()
        if tip and local_deploy_state().get("staged") == tip:
            _state["landed"] = tip
            write_state("2-resolve", "nothing new to update — but %s is staged "
                        "un-activated; running the ladder to finish it" % tip[:8])
            orchestrate(tip, expect_stage=False)
            return
        write_state("2-resolve", "nothing to update — no-op press", verdict="green")
        ntfy("update press: nothing to update (flake inputs current, 0 pins declared)")
        return

    title = title_for(summary)
    if dry:
        print("update-press (dry-run): would open/refresh %s as %r" % (BRANCH, title))
        subprocess.run(["git", "--no-pager", "diff", "--stat", "--", "flake.lock"],
                       cwd=WORK_DIR)
        return

    body = "\n".join([
        "One-press update, points 2–4 of the sequence ([[update-one-press]] — every MR "
        "in the arc claims its points). Opened by `manamesh-update.service` on msa2.",
        "", "```", summary, "```", "",
        "v1 scope: flake inputs only — 0 `pullImage` sets are declared yet, and the "
        "press never writes compose lines (ADR-0075). The squash commit carries the "
        "stage-only marker: hosts STAGE this landing (`boot`, nothing activates) and "
        "the press's ladder (backups, then reboot waves nas→kopia→msa2) activates it.",
    ])
    _git("config", "user.name", "manamesh update-press")
    _git("config", "user.email", "update-press@manamesh.org")
    _git("commit", "-m", title, "--", "flake.lock")
    _git("push", "-f", "origin", BRANCH)

    iid, url, verb = open_or_refresh_mr(token, title, body)
    _state["mr"] = url
    write_state("2-resolve", "%s %s" % (verb, url))

    head_sha = watch_gate(token, iid)
    write_state("4-merge", "gate green — merging %s" % head_sha[:8])
    landed = merge(token, iid, head_sha, title)
    _state["landed"] = landed
    watch_deploy(token, landed)

    write_state("4-merge", "landed %s, deploy advanced — hosts STAGE it (stage-only "
                "marker; nothing activates before the backups)" % landed[:8])
    orchestrate(landed)  # points 5.1-5.8; ends in msa2's own reboot — the resume
    #                      tail (--resume, at boot) finishes point 6 and the receipt


if __name__ == "__main__":
    main()
