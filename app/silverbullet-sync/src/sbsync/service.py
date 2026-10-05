"""The worker's loop: wait for a push, sync, and write down what happened.

Three things wake a pass. A message on the ntfy topic — a webhook's way of saying "something was
pushed" — wakes one at once. Once an hour the worker looks at every vault whether or not it heard
anything: ntfy has dropped deliveries under a rate limit while the webhook stayed green, so a pass
the hourly look had to start, on a vault nothing was known to be pending for, is counted as a push
the worker never heard about. And a pass that FAILED is tried again by itself, a minute later and
then at growing distances, instead of standing as the vault's last word until one of the other two.

What it leaves on disk, for a person and for msa2's reporter:

  status.json          one object, rewritten whole: the liveness stamp (`updated`), the subscription,
                       and for every vault its last pass, since when its passes have been failing,
                       its count of unheard pushes and why its tree page was not drawn, if it was not
  records/<vault>.jsonl  one line per pass that did or found anything — the commits it carried, whose
                       they were, what it held and what it turned away

`verdict` reads the first of those and says what a person should look at.

Before its first pass the loop waits until its pod has a way of its own to the hosts it asks
(route.py), where the settings switch that on. The wait is in status.json too — `route` — and a
wait that does not end is a finding like any other.

And before EVERY pass the loop asks whether its seat is off the internet (fence.py), where the
settings name addresses to ask. While one of them answers, no pass is made: `fence` in
status.json says since when, and `verdict` names it at once.
"""
from __future__ import annotations

import calendar
import json
import os
import threading
import time

from . import fence as fencemod
from . import route as routemod
from . import sync as syncmod
from .config import Config
from .git import GitError, Repo
from .poke import Poke

STATUS_SCHEMA = "silverbullet-sync/status/v1"
# The loop writes its stamp at every keepalive of the stream (~45 s), every retry of a lost one
# (60 s) and after every git command of a pass, the longest of which is an LFS transfer bounded
# at 15 minutes. A stamp older than this is a loop that has stopped moving.
HEALTH_MAX_AGE = 1200
STAMP_EVERY = 15
IDLE_SLICE = 60
RECORD_MAX_BYTES = 4 * 1024 * 1024

# A pass that failed — GitLab did not answer, a push was refused, a side kept moving — is tried
# again without waiting for the next push or for the hour: after one minute, then two, then five,
# then every ten. msa2's GitLab is away for a quarter of an hour at every press and for minutes
# after every boot, and the worker starts beside it; a failure nobody tried again would stay a
# vault's last verdict for up to an hour. A pass REFUSED is not tried again: only a push or a
# person changes what it refused, and a push wakes a pass.
RETRY_AFTER = (60, 120, 300, 600)
RETRIED = ("failed", "deferred")
# How long passes may go on failing before `verdict` names it: longer than GitLab is away at a press.
FAILING_MAX = 1200
# How long the loop may wait for its pod's own interface before `verdict` names it. The interface
# is there a second or two after a start; twenty minutes without one is a pod with no mesh.
AWAITED_MAX = 1200

# The hourly look finds a side that has moved since the last pass, and no message announced it.
# Before that counts as a push never heard, its message gets a minute to arrive: a push made in the
# second before the look still has one on its way, and SilverBullet pushes every thirty seconds of
# typing. The message counts only if ntfy took it within the last two minutes — one replayed from
# ntfy's cache after the stream was down is a push heard too late, which is the fault the count is
# there to show.
#
# The look waits BEFORE it syncs, never after. Its own push to the other side fires that side's
# hook, and a message says nothing of which repo sent it: waited for afterwards, that echo would
# excuse every push whose own hook is broken — the one fault the count exists for.
GRACE = 60
FRESH = 120


def log(message: str) -> None:
    print(f"{syncmod.now_iso()} {message}", flush=True)


class Service:
    def __init__(self, config: Config, opener=None, clock=time.time, run_sync=syncmod.sync,
                 peek=syncmod.heads, await_route=routemod.wait, ask_outside=fencemod.answered):
        self.config = config
        self._clock = clock
        self._sync = run_sync
        self._peek = peek
        self._await_route = await_route
        self._ask_outside = ask_outside
        self.route: dict | None = None        # the wait before the first pass; None: not waited
        self.fence: dict | None = None        # the last asking of the outside; None: never asked
        self._stamped = 0.0
        self.started = syncmod.now_iso()
        self.last_sweep: str | None = None
        self.vaults: dict[str, dict] = {
            v.name: {"missed": 0, "last_missed": None, "late": 0,
                     "failing_since": None, "failing_passes": 0, "tree_fault": ""}
            for v in config.vaults}
        self._pending: dict[str, bool] = {}
        self._left: dict[str, tuple] = {}     # where the last pass that ended left both sides
        self._retry: dict[str, float] = {}    # a vault whose pass failed -> when it is tried again
        self._owed = False                    # a message was taken while a look waited for one
        os.makedirs(os.path.join(config.state_dir, "records"), exist_ok=True)
        os.makedirs(os.path.join(config.state_dir, "vaults"), exist_ok=True)
        os.makedirs(os.path.join(config.state_dir, "home"), exist_ok=True)
        self.poke = None
        if config.poke_url:
            kwargs = {"opener": opener} if opener else {}
            self.poke = Poke(config.poke_url, on_change=self.stamp, clock=clock, **kwargs)

    # ---- what is left on disk --------------------------------------------------------------

    @property
    def status_path(self) -> str:
        return os.path.join(self.config.state_dir, "status.json")

    def status(self) -> dict:
        return {
            "schema": STATUS_SCHEMA,
            "updated": int(self._clock()),
            "started": self.started,
            "poke": self.poke.state() if self.poke else None,
            "fence": self.fence,
            "route": self.route,
            "sweep": {"every": self.config.sweep_seconds, "last": self.last_sweep},
            "vaults": self.vaults,
        }

    def stamp(self, force: bool = True) -> None:
        """Rewrite status.json, atomically. Its `updated` is the loop's sign of life."""
        now = time.monotonic()
        if not force and now - self._stamped < STAMP_EVERY:
            return
        self._stamped = now
        tmp = self.status_path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.status(), fh, indent=1, sort_keys=True)
                fh.write("\n")
            os.replace(tmp, self.status_path)
        except OSError as e:
            log(f"status: could not write {self.status_path}: {e}")

    def _record(self, record: syncmod.Record) -> None:
        path = os.path.join(self.config.state_dir, "records", f"{record.vault}.jsonl")
        try:
            if os.path.exists(path) and os.path.getsize(path) > RECORD_MAX_BYTES:
                os.replace(path, path + ".1")
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record.dump(), sort_keys=True) + "\n")
        except OSError as e:
            log(f"record: could not write {path}: {e}")

    # ---- a pass over every vault -----------------------------------------------------------

    def repo_for(self, name: str) -> Repo:
        repo = Repo(os.path.join(self.config.state_dir, "vaults", f"{name}.git"),
                    name=self.config.name, email=self.config.email,
                    home=os.path.join(self.config.state_dir, "home"),
                    credential=self.config.credential)
        repo.on_step = lambda: self.stamp(force=False)
        return repo

    def off_the_internet(self) -> bool:
        """Before a pass: may it be made? Not while a public address accepts a connection from
        this seat — then the fence that keeps the worker on the mesh is not there (fence.py), and
        no repository is read and no git is run until it is. Asked every time, never remembered."""
        if not self.config.off_the_internet:
            return True
        hit = self._ask_outside(self.config.off_the_internet)
        was_open = bool(self.fence and self.fence["open_since"])
        now = syncmod.now_iso()
        if hit is None:
            if was_open:
                log("the seat is off the internet again: passes go on")
            self.fence = {"asked": now, "answered": None, "open_since": None}
            return True
        if not was_open:
            log(f"NOT SYNCING: {hit} accepted a connection from this seat, which is to reach "
                "the mesh and nothing else")
        self.fence = {"asked": now, "answered": hit,
                      "open_since": self.fence["open_since"] if was_open else now}
        return False

    def pass_all(self, trigger: str, stop: threading.Event | None = None,
                 only: set[str] | None = None) -> list[syncmod.Record]:
        """A pass over every vault, or over `only` those named. `stop` is the loop's: with it the
        hourly look can wait for a message that is still on its way."""
        if not self.off_the_internet():
            # every vault is owed its pass: asked again in a minute, as a failed pass is, and
            # known to be waiting — work found later is no push that nobody announced
            for vault in self.config.vaults:
                if only is None or vault.name in only:
                    self._retry[vault.name] = time.monotonic() + RETRY_AFTER[0]
                    self._pending[vault.name] = True
            self.stamp()
            return []
        records = []
        for vault in self.config.vaults:
            if only is not None and vault.name not in only:
                continue
            repo = self.repo_for(vault.name)
            # the hourly look, on a vault nothing is known to be waiting for: has a side moved
            # that no message announced — and if so, is its message only late?
            looking = trigger == "sweep" and not self._pending.get(vault.name)
            unannounced, heard = self._before_the_look(repo, vault, stop) if looking else (None, False)
            record = self._sync(repo, vault, trigger)
            records.append(record)
            seen = self.vaults[vault.name]
            moved = record.verdict == "synced"
            # a pass may write the tree page alone, and that is no push anyone made
            only_tree = bool(vault.tree) and (
                set(record.to_source) | set(record.to_twin)) <= {vault.tree}
            if looking and moved:
                # nothing was known to be waiting, nothing woke the worker, and there was work
                if unannounced is False and only_tree:
                    record.notes.append("nobody pushed: the hourly look found only the tree "
                                        "page to redraw")
                elif heard:
                    seen["late"] += 1
                    record.notes.append("the hourly look was ahead of this push's message, "
                                        "which came within the minute")
                elif unannounced is False:
                    seen["late"] += 1
                    record.notes.append("pushed in the moment of the hourly look: both sides "
                                        "stood where the last pass had left them as it began")
                else:
                    # a push it never heard about
                    seen["missed"] += 1
                    seen["last_missed"] = record.ended
                    record.notes.append("the hourly look found a push no message announced")
            # known to be waiting: a pass that did not end, a file turned away or a tree page
            # not drawn — a file that crosses later (its LFS object arrived, which fires no push
            # hook) is not a push unheard
            self._pending[vault.name] = (record.verdict not in ("idle", "synced")
                                         or bool(record.refused) or bool(record.tree_fault))
            if record.verdict in ("idle", "synced"):
                # only a pass that got as far as the drawing says anything about it: one that
                # failed on the way must not clear a fault it never looked at
                seen["tree_fault"] = record.tree_fault
            # where this pass left both sides. A look reads it only after a pass that ended clean
            # — anything else is known to be waiting — and that pass is the one that wrote it.
            self._left[vault.name] = (record.src_after, record.twin_after)
            if record.verdict in RETRIED:
                seen["failing_passes"] += 1
                seen["failing_since"] = seen["failing_since"] or record.ended
                wait = RETRY_AFTER[min(seen["failing_passes"], len(RETRY_AFTER)) - 1]
                self._retry[vault.name] = time.monotonic() + wait
            else:
                seen["failing_passes"], seen["failing_since"] = 0, None
                self._retry.pop(vault.name, None)
            seen.update({
                "last_pass": record.ended, "trigger": trigger, "verdict": record.verdict,
                "reason": record.reason, "held": record.held, "refused": record.refused,
                "source": record.src_after, "twin": record.twin_after,
            })
            if moved:
                seen["last_change"] = record.ended
            if (record.verdict != "idle" or record.refused or record.held or record.notes
                    or record.tree_fault):
                self._record(record)
            if record.verdict != "idle" or record.refused or record.tree_fault:
                log(f"{vault.name}: {trigger} -> {record.verdict}"
                    + (f" ({record.reason})" if record.reason else "")
                    + f"; to source {len(record.to_source)}, to twin {len(record.to_twin)}"
                    + (f"; held {sorted(record.held)}" if record.held else "")
                    + (f"; turned away {sorted(record.refused)}" if record.refused else "")
                    + (f"; tree page not drawn ({record.tree_fault})" if record.tree_fault else ""))
            self.stamp()
        if trigger == "sweep":
            self.last_sweep = syncmod.now_iso()
        self.stamp()
        return records

    def _before_the_look(self, repo: Repo, vault: syncmod.Vault,
                         stop: threading.Event | None) -> tuple[bool | None, bool]:
        """Before the hourly look syncs a vault: (has a side moved since the last pass, was its
        message heard after all). The first is None when that could not be told — no pass has
        ended yet, or a side did not answer — and then work the look finds counts as unheard."""
        left = self._left.get(vault.name)
        if left is None:
            return None, False
        try:
            now = self._peek(repo, vault)
        except GitError:
            return None, False
        if tuple(now) == tuple(left):
            return False, False
        return True, self._message_on_its_way(stop)

    def _message_on_its_way(self, stop: threading.Event | None) -> bool:
        """A side moved and nobody announced it: is its message only late? Waits up to GRACE for
        one. A message taken here is owed a pass of its own, fresh or not."""
        if self.poke is None or stop is None:
            return False
        if not self.poke.wait(GRACE, stop):
            return False
        self._owed = True
        return self._clock() - (self.poke.last_published or 0) <= FRESH

    # ---- the loop --------------------------------------------------------------------------

    def _await_interface(self, stop: threading.Event) -> bool:
        """Before the first pass: wait until every host the settings name is reached by a route
        of the pod's own, and nothing is asked before (route.py). False when `stop` ended it."""
        hosts = routemod.targets(self.config) if self.config.wait_for_interface else []
        if not hosts:
            return True
        self.route = {"ready": False, "awaited_since": syncmod.now_iso(), "why": "", "waited": 0.0}
        said: list[str] = []

        def on_look(seen, waited: float) -> None:
            self.route.update(why=seen.why, waited=round(waited, 1))
            if said != [seen.why]:
                said[:] = [seen.why]
                log(f"waiting for the pod's own interface before the first request ({seen.why})")
                self.stamp()
            else:
                self.stamp(force=False)

        go_on, waited, why = self._await_route(hosts, stop, on_look=on_look)
        if not go_on:
            return False
        self.route = {"ready": True, "awaited_since": None, "why": why, "waited": round(waited, 1)}
        log(f"the pod's own interface carries {len(hosts)} host(s) after {waited:.1f}s"
            + (f"; {why} for {routemod.ANSWER_WAIT:.0f}s, going on" if why else ""))
        return True

    def run(self, stop: threading.Event) -> None:
        log(f"started: {len(self.config.vaults)} vault(s), "
            f"stream {self.config.poke_url or 'off'}, a look every {self.config.sweep_seconds}s")
        # asked first of all, and written down: a seat that reaches the internet is red at once,
        # whatever the wait below finds — and asked again before every pass
        self.off_the_internet()
        self.stamp()
        if not self._await_interface(stop):
            return
        self.pass_all("start", stop)
        next_sweep = time.monotonic() + self.config.sweep_seconds
        while not stop.is_set():
            # what the wait is for is settled before it: the hourly look, or a failed pass's turn
            retry_at = min(self._retry.values(), default=None)
            looking = retry_at is None or next_sweep <= retry_at
            until = next_sweep if looking else retry_at
            if self._wait(max(0.0, until - time.monotonic()), stop):
                self.pass_all("poke", stop)
            elif stop.is_set():
                break
            elif looking:
                self.pass_all("sweep", stop)
                next_sweep = time.monotonic() + self.config.sweep_seconds
                if self._owed:                # the look took a message while it waited for one
                    self._owed = False
                    self.pass_all("poke", stop)
            else:
                self.pass_all("retry", stop,
                              only={name for name, at in self._retry.items() if at <= until})

    def _wait(self, seconds: float, stop: threading.Event) -> bool:
        """True when a message arrived, False when the time is up."""
        if self.poke:
            return self.poke.wait(seconds, stop)
        deadline = time.monotonic() + seconds
        while not stop.is_set() and time.monotonic() < deadline:
            stop.wait(min(IDLE_SLICE, max(0.0, deadline - time.monotonic())))
            self.stamp()
        return False


def health(state_dir: str, clock=time.time) -> tuple[bool, str]:
    """Is the loop alive? Read from what the loop itself wrote."""
    path = os.path.join(state_dir, "status.json")
    try:
        with open(path, encoding="utf-8") as fh:
            status = json.load(fh)
        age = int(clock()) - int(status["updated"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        return False, f"status unread: {e}"
    if status.get("schema") != STATUS_SCHEMA:
        return False, f"status has schema {status.get('schema')!r}"
    if age > HEALTH_MAX_AGE:
        return False, f"the loop last moved {age}s ago"
    return True, f"alive, stamped {age}s ago"


def _epoch(stamp: str) -> int:
    return calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ"))


def verdict(status_path: str, clock=time.time) -> list[str]:
    """What a person should look at, read from what the loop itself wrote. Empty: nothing.

    msa2's reporter hands these to Gatus as its row's error and Gatus sends them on to ntfy and
    by mail, so each is a short token made of the vault's name, a kind and a number — never a
    file's name and never git's words, which stay on msa2 in status.json and the records. A status
    that cannot be read is a finding, never an empty answer. A held file is not one: it is a clash
    waiting in the SilverBullet page.

      status-unread-<why>      the file is not there, is not JSON, or misses what this reads
      status-schema            it was written by another version of the worker
      loop-stalled-<n>m        the loop's stamp is older than its own health check allows
      no-interface-<n>m        the loop has waited n minutes, longer than AWAITED_MAX, for a route
                               of its pod's own to the hosts it asks, and has asked nothing
      fence-open               a public address accepted a connection from the seat at the last
                               asking: no pass is made until none does. At once, with no grace —
                               there is no moment in which the seat is meant to reach one
      <vault>:pass-refused     the last pass refused to run: a branch rewritten, a side left empty
      <vault>:turned-away-<n>  n files the last pass could not carry across
      <vault>:failing-<n>m     passes have failed for n minutes, longer than FAILING_MAX
      <vault>:tree-not-drawn   the last pass that got that far could not draw the vault's tree
                               page; the sync went on, and both sides keep the page they had
      <vault>:push-unheard     the hourly look found a push no message announced, within its
                               last two looks — so a hook that stays broken stays red
    """
    try:
        with open(status_path, encoding="utf-8") as fh:
            status = json.load(fh)
        if status.get("schema") != STATUS_SCHEMA:
            return ["status-schema"]
        now = int(clock())
        found = []
        age = now - int(status["updated"])
        if age > HEALTH_MAX_AGE:
            found.append(f"loop-stalled-{age // 60}m")
        fence = status.get("fence")
        if fence and fence["open_since"]:
            found.append("fence-open")
        route = status.get("route")
        if route and not route["ready"]:
            awaited = now - _epoch(route["awaited_since"])
            if awaited > AWAITED_MAX:
                found.append(f"no-interface-{awaited // 60}m")
        looks = 2 * int(status["sweep"]["every"])
        for name in sorted(status["vaults"]):
            vault = status["vaults"][name]
            if vault.get("verdict") == "refused":
                found.append(f"{name}:pass-refused")
            if vault.get("refused"):
                found.append(f"{name}:turned-away-{len(vault['refused'])}")
            if vault.get("failing_since"):
                failing = now - _epoch(vault["failing_since"])
                if failing > FAILING_MAX:
                    found.append(f"{name}:failing-{failing // 60}m")
            if vault.get("tree_fault"):
                found.append(f"{name}:tree-not-drawn")
            if vault.get("last_missed") and now - _epoch(vault["last_missed"]) < looks:
                found.append(f"{name}:push-unheard")
        return found
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return [f"status-unread-{type(e).__name__}"]
