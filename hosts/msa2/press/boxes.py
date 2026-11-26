#!/usr/bin/env python3
"""press-boxes — what the press asks a box, what it sends one, and the judgments it takes from
the answers (ADR-0102's amendments of 2026-11-17 and 2026-11-21 on the read of every box, and
of 2026-11-24 on part 3's reboots). Part 2 imports it (stage.py), and part 3 (live.py); it is
no program of its own.

A BOX IS ASKED THROUGH THE PRESS'S LANE, and only so (Daniel, 2026-11-17, against a feed of
its own on each box). The roster hands each box the command that asks it — `lane`, a list
of words: for the five boxes msa2 reaches, ssh onto the lane's one user with the lane's
key, whose forced command answers `status` (estate-lib's reboot-lane.nix, which every one
of them carries); for the box the press runs on, that same status script, started here
with no login. Nothing in this file knows a box, an address or a key, and both ways give
the same lines:
    booted       the system the box booted
    profile      the system it boots next
    boot_id      this boot's own id: it changes at every boot, and at nothing else
    staged       the commit the box staged, and `staged_top`, the system it staged for it
    applied      the commit the box runs
    quarantined  the commit the box rolled back and will not try again (msa2, nas, kopia)
    failed       the receipt of an apply that did not go through (nixci, forgebee, wallbee):
                 `<commit> <stage|switch> <tries> <when> <how the unit ended>`
A state file that is not there prints empty. One that is there and could not be read
prints `unread`, which matches nothing below. Part 3 reads six lines more, on what the box's
own reboot unit is doing (UNIT_KEYS, below); `ask` does not require them, so that part 2 and
the hand's `boxes` read a box whose lane is older all the same.

AN ANSWER, OR NONE. `ask` returns what the box said, or raises Unread: the lane did not
answer in time, ended badly, or answered without one of the lines above. Whoever asked has
then read NOTHING, and a box that could not be read is unread — never staged, and never
failed. A lane that is away is waited for by its caller, bounded by the caller's own wait.

HOW A BOX STANDS TO AN UPDATE BEFORE ITS REBOOT (`stage`). An update is, for a box, one
commit — its repo's `main` after the press's merge — and one system, the path msa2 built
for it from that commit. Daniel's calls of 2026-11-20 and 2026-11-21:
    staged    the box names the commit as staged, the system it staged is msa2's, and that
              system is the one it boots next
    running   the box names the commit as applied and booted msa2's system already: an
              update that changes nothing on a box that still runs what it booted is never
              staged there (modules/deploy-pull.nix), and that box has the update all the
              same. The record says which of the two it was
    failed    by name, and the caller's wait ends at once:
                * it quarantined the commit
                * it staged the commit with another system than msa2 built, or boots
                  another one next
                * it names the commit as applied and booted another system: it took the
                  update live, with no reboot
                * its receipt names the commit and counts `tries` or more: one failed try
                  is waited on — a download that broke passes at the next tick — and the
                  second is the box that does not stage (Daniel: «the second it is.»)
    waiting   none of those: the box has not got that far, and says where it stands
    unread    a state file it needs printed `unread`, or a path where a system belongs was
              empty. A caller that cannot tell must not take that for "not staged yet"

WHETHER A BOX HAS BOOTED THE UPDATE (`boot`), for the lift: it booted msa2's system and
names the commit — as applied, or still as staged for the minutes between its reboot and
its next tick, which is what turns a stage into `applied`.

PART 3'S REBOOT (`send`, `ready`, `back`, `up`). The roster hands each box the press reboots
through its lane a second command, `reboot` — the same ssh, saying `reboot` — and none for the
box the press runs on, whose reboot is part 3's own. The lane answers it with the box's own
way down: on nas and kopia the estate's one stop (`manamesh-safe-reboot.service`, started
without waiting), which sudo allows there and no plain reboot (checks.safe-stop-invariants).
    ready     before the reboot: whether the box may be sent it, and the system it is to boot
              — with an update staged the one msa2 built, which the box must have staged as
              part 2 read it (`stage`); with nothing staged, a run by hand, its own next boot
              (Daniel, 2026-11-22, D2 of [[pi-consolidation]] #52). A box whose pool is not
              ONLINE is not rebooted, nor one that cannot be read
    back      after it: a new boot id, the system it was to boot, and its pool ONLINE where it
              was before. Daniel's rule at #52 — part 3 judges no boot's health of its own
              beyond those three. A box still on its boot of before has not gone down yet; a
              pool the lane does not see yet is waited for, one with a health word but ONLINE
              is not, nor another system: neither mends by waiting
    up        whether msa2's services may start against a box the part sent a reboot (its
              unit's stop step; Daniel, 2026-11-24, D1 of #55: «Services on msa2 stay dark if
              nas is down.»): it answers from a new boot with its pool there, where it had one
The lane prints `pool=none` for a box with no pool and for one whose pool `zpool` did not
list: a box is held to the pool it showed before its reboot, and one that showed none there
has its pool unasked.

A BOX'S OWN WAY DOWN (`unit`; Daniel, 2026-11-26, D1 and D2 of [[pi-consolidation]] #64). A
box whose lane names a reboot unit of its own goes down its own way, and that way may rightly
take long: nixci's waits out a self-update tick and drains a CI job, forgebee's waits out a
tick or the nightly snapshot and takes the forge's own. The lane says what that unit is doing
(estate-lib's reboot-lane.nix): `reboot_unit`, its name or `none`; `reboot_unit_state`,
systemd's word — at work (AT_WORK), `failed`, `inactive` — or the load state of a name systemd
does not know (`not-found`), or `unread`; `reboot_unit_result`; `reboot_unit_run`, the run's
invocation id, empty where it has not run in this boot and after a clean end, when systemd
unloads it; `reboot_unit_said`, the newest line the run's own process wrote; and
`system_state`, `stopping` on a box going down. A run is this send's when its id differs from
the one the box showed before its reboot. While the box answers from its boot of before:
    going down    its system is stopping, whatever its unit says: a safe stop whose own stop
                  failed still reaches its verb, which is the stop step's (modules/safe-stop.nix)
    working       its unit is at work: part 3 waits for it, up to its own bound
    failed        a run newer than the send failed, or ended unclean, and the box is not going
                  down: named at once, in the unit's own words
    ended         a run newer than the send ended clean: the box is about to go down
    not started   no run newer than the send — or one that ended clean and was unloaded at once,
                  which reads the same, and is a box about to go down
    none          the box reboots plainly: nothing to read but its boot
    unread        the lines are not there, or say `unread`
`ready` refuses a box whose lane says nothing of its unit, one whose unit is at work already
— a reboot sent then would join that run, and none would be told from it — one whose unit
systemd would not run, and one already going down. `up` takes a box whose own reboot failed
and that is not going down for up: it never went down, and will not.
"""
import subprocess

# The lines an answer must have: with one missing, the box was not read.
FACTS = ("booted", "profile", "boot_id", "staged", "staged_top", "applied", "quarantined", "failed")
# What the lane prints for a state file that is there and could not be read.
NOT_READ = "unread"
# What the lane says of the box's own reboot unit and of its system (A BOX'S OWN WAY DOWN): part
# 3's own, never required by `ask`.
UNIT_KEYS = ("reboot_unit", "reboot_unit_state", "reboot_unit_result", "reboot_unit_run",
             "reboot_unit_said", "system_state")
NO_UNIT = "none"
# systemd's ActiveState for a unit at work — its start running, or its stop step — and for one
# that is not; any other word in the state's line is a load state systemd would not run it in.
AT_WORK = ("activating", "deactivating", "active", "reloading", "refreshing")
AT_REST = ("inactive", "failed")
STOPPING = "stopping"
GOING_DOWN, WORKING, ENDED, NOT_STARTED, NONE = "going down", "working", "ended", "not started", "none"
# How long one ask may take. ssh gives up on a box that does not take the connection after
# ten seconds by itself (the lane's command, hosts/msa2/press.nix); this bounds the rest.
ASK_S = 25

STAGED, RUNNING, FAILED, WAITING, UNREAD = "staged", "running", "failed", "waiting", "unread"
BOOTED, NOT_BOOTED = "booted", "not booted"
READY, BACK = "ready", "back"
# How `ready` begins the sentence of a box that does not stand on the staged update — which part
# 3's ask of every box before anything stops tells from a box unread or unready (live.py, EVERY
# BOX FIRST): one name, so the two cannot drift apart.
OFF_UPDATE = "it does not stand staged on the update"
# A pool's health as `zpool list -o health` says it when all is well, and what the lane prints
# where it read no pool (estate-lib's reboot-lane.nix).
POOL_OK = "ONLINE"
NO_POOL = "none"


class Unread(Exception):
    """The box did not say. Nothing was read."""


def one_line(text, n=200):
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n - 1] + "…"


def short(commit):
    """A commit in a sentence."""
    return commit[:12] if isinstance(commit, str) and commit else "nothing"


def named(system):
    """A system in a sentence: its store path without the store, cut to what tells two apart."""
    if not (isinstance(system, str) and system):
        return "no system"
    base = system.rsplit("/", 1)[-1]
    return base[:8] + "…" + base[32:] if len(base) > 40 else base


def parse(text):
    """`key=value` lines, as the lane prints them: the first `=` parts a line, a line without
    one says nothing, and a key said twice keeps its last word."""
    said = {}
    for line in text.splitlines():
        key, eq, value = line.partition("=")
        if eq and key.strip():
            said[key.strip()] = value.strip()
    return said


def ask(box, timeout=ASK_S):
    """One ask of a box: its `lane` command, as the roster has it. Returns what it said, a
    dict with every line of FACTS — or Unread (the header)."""
    try:
        p = subprocess.run(list(box["lane"]), stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Unread("its lane did not answer in %d s" % timeout)
    except OSError as e:
        raise Unread("its lane was not asked: %s" % one_line(e))
    if p.returncode != 0:
        raise Unread("its lane ended %d — %s"
                     % (p.returncode, one_line(p.stderr or p.stdout) or "it said nothing"))
    said = parse(p.stdout)
    missing = [key for key in FACTS if key not in said]
    if missing:
        raise Unread("its lane answered without %s" % ", ".join(missing))
    return {key: said[key] for key in said}


def receipt(text):
    """The receipt of an apply that did not go through, as the box's `failed` line has it
    (estate-lib's self-update.nix, THE RECEIPT): {commit, kind, tries, when, how}, or None
    for a box whose last apply went through. A count that is no number is None: the receipt
    names a commit, and how often it failed there was not read."""
    words = text.split() if isinstance(text, str) else []
    if not words:
        return None
    words += [""] * (5 - len(words))
    tries = int(words[2]) if words[2].isdigit() else None
    return {"commit": words[0], "kind": words[1], "tries": tries, "when": words[3],
            "how": " ".join(words[4:]).strip()}


def _unread(said, keys):
    """Why a judgment cannot be taken from this answer, or None: a state file it needs was
    not read on the box, or a system's path is not there."""
    for key in keys:
        if said.get(key) == NOT_READ:
            return "its `%s` was not read on the box" % key
    for key in ("booted", "profile"):
        if not said.get(key):
            return "it named no system as `%s`" % key
    return None


def times(count):
    return "once" if count == 1 else "twice" if count == 2 else "%d times" % count


def stage(said, commit, system, tries):
    """How a box stands to an update before its reboot (the header): (staged | running |
    failed | waiting | unread, a few words, the sentence). `said` is what `ask` returned,
    `commit` and `system` the update for this box, and `tries` the failed try at which a
    box that keeps trying counts as one that does not stage. The few words are the wall's,
    under the box's station: about 27 characters hold there."""
    why = _unread(said, ("staged", "staged_top", "applied", "quarantined", "failed"))
    if why:
        return UNREAD, "unread on the box", why
    if said["quarantined"] == commit:
        return FAILED, "quarantined", ("it quarantined %s: the commit would not apply there, "
                                       "and it will not try again" % short(commit))
    if said["staged"] == commit:
        if said["staged_top"] != system:
            return FAILED, "another system", (
                "it staged %s as %s, another system than msa2 built (%s)"
                % (short(commit), named(said["staged_top"]), named(system)))
        if said["profile"] != system:
            return FAILED, "boots another system", (
                "it staged %s as msa2 built it, and boots another system next: %s"
                % (short(commit), named(said["profile"])))
        return STAGED, "staged", "it staged %s as %s, which it boots next" % (
            short(commit), named(system))
    if said["applied"] == commit:
        if said["booted"] == system and said["profile"] == system:
            return RUNNING, "runs it already", (
                "it runs %s already: it booted %s, and the update changes nothing there"
                % (short(commit), named(system)))
        return FAILED, "took it live", (
            "it names %s as applied and booted %s, not the system msa2 built (%s): it took "
            "the update live, with no reboot"
            % (short(commit), named(said["booted"]), named(system)))
    got = receipt(said["failed"])
    if got is not None and got["commit"] == commit:
        count = got["tries"]
        what = "its %s of %s" % (got["kind"] or "apply", short(commit))
        how = " (%s%s)" % (got["how"] or "it does not say how",
                           ", %s" % got["when"] if got["when"] else "")
        if count is None:
            return UNREAD, "unread on the box", (
                "%s failed, and how often was not read off its receipt%s" % (what, how))
        if count >= tries:
            return FAILED, "failed %s" % times(count), "%s failed %s%s" % (what, times(count), how)
        return WAITING, "a try failed", ("%s failed %s%s — it tries again at its next tick"
                                         % (what, times(count), how))
    stands_ = "it runs %s" % short(said["applied"])
    if said["staged"]:
        stands_ += ", with %s staged" % short(said["staged"])
    return WAITING, "not there yet", "%s — the update's %s has not reached it" % (
        stands_, short(commit))


def boot(said, commit, system):
    """Whether a box has booted an update (the header): (booted | not booted | unread, the
    words for it)."""
    why = _unread(said, ("staged", "staged_top", "applied"))
    if why:
        return UNREAD, why
    if said["booted"] == system:
        if said["applied"] == commit:
            return BOOTED, "it booted %s and runs %s" % (named(system), short(commit))
        if said["staged"] == commit and said["staged_top"] == system:
            return BOOTED, ("it booted %s, which it staged for %s — its next tick records it "
                            "applied" % (named(system), short(commit)))
        return NOT_BOOTED, ("it booted %s and names another commit: it runs %s%s"
                            % (named(system), short(said["applied"]),
                               ", with %s staged" % short(said["staged"]) if said["staged"] else ""))
    if said["staged"] == commit and said["staged_top"] == system:
        return NOT_BOOTED, "it has %s staged and has not booted it: it booted %s" % (
            named(system), named(said["booted"]))
    return NOT_BOOTED, "it booted %s, not the update's %s" % (named(said["booted"]), named(system))


def stands(said):
    """What a box says of itself, with no update to hold it to: one line. A box whose next
    boot is another system than it booted is one of two things, and the line says which:
    it STAGED that system, and a reboot takes it live; or it SWITCHED to it live since its
    boot and runs it already — what every landing without the press's marker leaves — and
    waits for nothing. A stage that could not be read is neither: the line names the next
    boot and that the stage was not read."""
    booted, profile = said.get("booted"), said.get("profile")
    staged, top = said.get("staged"), said.get("staged_top")
    has_stage = bool(staged) and staged != NOT_READ
    parts = ["booted %s" % named(booted)]
    if profile != booted:
        if not has_stage and NOT_READ not in (staged, top):
            parts.append("switched live to %s since" % named(profile))
        elif not (has_stage and top == profile):
            parts.append("boots %s next" % named(profile))
    for key, word in (("applied", "runs"), ("staged", "staged"), ("quarantined", "quarantined")):
        value = said.get(key)
        if value == NOT_READ:
            parts.append("its `%s` was not read on the box" % key)
        elif value and key == "staged":
            if top == profile and profile != booted:
                parts.append("staged %s as %s: a reboot takes it live" % (short(value), named(top)))
            elif top and top == booted:
                parts.append("staged %s, which it has booted — its next tick records it applied"
                             % short(value))
            else:
                parts.append("staged %s as %s" % (short(value), named(top)))
        elif value:
            parts.append("%s %s" % (word, short(value)))
    got = receipt(said.get("failed")) if said.get("failed") != NOT_READ else None
    if said.get("failed") == NOT_READ:
        parts.append("its `failed` was not read on the box")
    elif got is not None:
        parts.append("its %s of %s failed %s" % (
            got["kind"] or "apply", short(got["commit"]),
            times(got["tries"]) if got["tries"] is not None else "an unread number of times"))
    return ", ".join(parts)


# ---------------------------------------------------------------- part 3's reboot

def send(box, timeout=ASK_S):
    """One `reboot` sent to a box: its `reboot` command, as the roster has it (the header,
    PART 3'S REBOOT). Returns (its exit — None where it could not be run or did not return in
    time — and its words). A reboot the lane took ends 0 at once, the box's own way down
    started without waiting; see `taken` for what the other endings say."""
    try:
        p = subprocess.run(list(box["reboot"]), stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "it did not return in %d s" % timeout
    except OSError as e:
        return None, "it was not sent: %s" % one_line(e)
    return p.returncode, one_line(p.stderr or p.stdout)


def taken(code):
    """Whether a reboot whose send ended with `code` was taken: True; False, refused — 2 is the
    lane refusing the word, any other the box itself, sudo or systemd — or None, where only the
    box's boot id can tell: ssh's own 255, or no exit at all."""
    if code == 0:
        return True
    return None if code in (None, 255) else False


def pool_of(said):
    """The pool a box showed, as its lane printed it: None where the answer had no such line."""
    pool = said.get("pool") if isinstance(said, dict) else None
    return pool if isinstance(pool, str) else None


def _has_pool(said):
    """Whether a box showed a pool to hold it to: any word but none, or no line at all."""
    return pool_of(said) not in (None, "", NO_POOL)


def ready(said, update=None, tries=2):
    """Whether a box may be sent its reboot (the header, PART 3'S REBOOT): (ready | failed |
    unread, a few words, the sentence, the system it is to boot — None but where ready).
    `update` is (commit, system), the update a box staged as part 2's record has it, or None
    with nothing staged; `tries` is part 2's failed try at which a box that keeps trying
    fails. The few words are the wall's, under the box's station."""
    why = _unread(said, ())
    if why:
        return UNREAD, "unread on the box", why, None
    if not said.get("boot_id"):
        return UNREAD, "unread on the box", "it named no boot id", None
    pool = pool_of(said)
    if not pool or pool == NOT_READ:
        return UNREAD, "unread on the box", "it said nothing of its pool", None
    why = _unit_unready(said)
    if why is not None:
        return why + (None,)
    if update is not None:
        commit, system = update
        how, brief, words = stage(said, commit, system, tries)
        if how == UNREAD:
            return UNREAD, brief, words, None
        if how not in (STAGED, RUNNING):
            return FAILED, "not staged" if how == WAITING else brief, (
                "%s: %s" % (OFF_UPDATE, words)), None
        want = system
    else:
        want = said["profile"]
    if pool not in (POOL_OK, NO_POOL):
        return FAILED, "pool %s" % pool, "its pool is %s before its reboot" % pool, None
    return READY, "ready", "it boots %s next, %s" % (
        named(want), "its pool %s" % pool if pool != NO_POOL else "with no pool to read"), want


def _words_of(said):
    """What the box's own reboot unit last wrote, for the end of a sentence: empty where it wrote
    nothing yet, and said so where the lane could not read it."""
    text = said.get("reboot_unit_said") if isinstance(said, dict) else None
    if text == NOT_READ:
        return " — what it wrote was not read"
    return ": «%s»" % one_line(text, 160) if text else ""


def _unit_unready(said):
    """Why a box may not be sent its reboot, for what its own reboot unit and its system say (the
    header, A BOX'S OWN WAY DOWN): (unread | failed, a few words, the sentence), or None."""
    missing = [key for key in UNIT_KEYS if key not in said]
    if missing:
        return UNREAD, "unread on the box", (
            "its lane says nothing of its own reboot unit (no %s): its estate-lib is older than "
            "part 3's reading" % ", ".join(missing))
    system = said["system_state"]
    if not system or system == NOT_READ:
        return UNREAD, "unread on the box", "it did not say how its system stands"
    if system == STOPPING:
        return FAILED, "going down already", "it is on its way down already"
    name, state = said["reboot_unit"], said["reboot_unit_state"]
    if name == NO_UNIT:
        return None
    if not state or state == NOT_READ:
        return UNREAD, "unread on the box", "what its own reboot unit, %s, is doing was not read" % name
    if state in AT_WORK:
        return FAILED, "its own reboot at work", (
            "its own reboot unit, %s, is at work already%s — a reboot sent now would join that run"
            % (name, _words_of(said)))
    if state not in AT_REST:
        return FAILED, "its own reboot %s" % state, (
            "its own reboot unit, %s, is %s: systemd would not run it" % (name, state))
    return None


def unit(said, before):
    """What a box's own way down is doing after part 3 sent its reboot, while the box answers from
    its boot of before (the header, A BOX'S OWN WAY DOWN): (going down | working | failed | ended |
    not started | none | unread, a few words, the sentence). `before` is what it said before its
    reboot."""
    if not isinstance(said, dict) or any(key not in said for key in UNIT_KEYS):
        return UNREAD, "unread on the box", "its lane says nothing of its own reboot unit"
    if said["system_state"] == STOPPING:
        return GOING_DOWN, "going down", "it is on its way down"
    name, state = said["reboot_unit"], said["reboot_unit_state"]
    if name == NO_UNIT:
        return NONE, "not down yet", "it answers from its boot of before"
    if not state or state == NOT_READ:
        return UNREAD, "unread on the box", "what its own reboot unit, %s, is doing was not read" % name
    run, result = said["reboot_unit_run"], said["reboot_unit_result"]
    newer = bool(run) and run != (before or {}).get("reboot_unit_run")
    if state in AT_WORK:
        return WORKING, "its own reboot at work", "its own reboot unit, %s, is at work%s" % (
            name, _words_of(said))
    if state not in AT_REST:
        return FAILED, "its own reboot %s" % state, (
            "its own reboot unit, %s, is %s: systemd would not run it" % (name, state))
    if newer and (state == "failed" or result not in ("", "success")):
        return FAILED, "its own reboot failed", (
            "its own reboot unit, %s, failed (%s)%s, and the box is not going down"
            % (name, result or "no result", _words_of(said)))
    if newer:
        return ENDED, "going down", "its own reboot unit, %s, ended clean%s" % (name, _words_of(said))
    return NOT_STARTED, "not down yet", (
        "its own reboot unit, %s, has no run newer than its reboot's send" % name)


def back(said, before, want):
    """How a box stands after the reboot part 3 sent it (the header, PART 3'S REBOOT): (back |
    waiting | failed | unread, a few words, the sentence). `before` is what it said before its
    reboot, `want` the system it was to boot."""
    boot_id = said.get("boot_id")
    if not boot_id:
        return UNREAD, "unread on the box", "it named no boot id"
    if boot_id == before.get("boot_id"):
        return WAITING, "not down yet", "it answers from its boot of before"
    booted = said.get("booted")
    if not booted:
        return UNREAD, "unread on the box", "it named no system as booted"
    if booted != want:
        return FAILED, "booted another system", "it booted %s, not the %s it was to boot" % (
            named(booted), named(want))
    pool = pool_of(said)
    if _has_pool(before):
        if pool in (None, "", NO_POOL, NOT_READ):
            return WAITING, "pool not there yet", "it booted %s, and its pool is not there yet" % (
                named(booted),)
        if pool != POOL_OK:
            return FAILED, "pool %s" % pool, "it booted %s, and its pool is %s" % (named(booted), pool)
        return BACK, "back", "it booted %s, its pool %s" % (named(booted), pool)
    return BACK, "back", "it booted %s" % named(booted)


def up(said, before):
    """Whether msa2's services may start against a box part 3 sent a reboot (the header, PART 3'S
    REBOOT): (True | False, the words). `before` is what it said before its reboot — None where
    that is not known, and then an answer from it at all will do. A box that answers from its
    boot of before is not up: its reboot may still be under way — unless its own reboot unit
    failed and it is not going down (`unit`), when it never went down, and is up."""
    boot_id = said.get("boot_id")
    if not boot_id:
        return False, "it named no boot id"
    if before is None:
        return True, "it answers"
    if boot_id == before.get("boot_id"):
        how, _, words = unit(said, before)
        if how == FAILED:
            # Its own way down failed and it is not going down: it never went down, and will not.
            return True, "it never went down: %s" % words
        return False, "it answers from its boot of before, and its reboot may be under way"
    if _has_pool(before) and pool_of(said) in (None, "", NO_POOL, NOT_READ):
        return False, "it is back, and its pool is not there"
    return True, "it is back%s" % (", its pool %s" % pool_of(said) if _has_pool(before) else "")
