"""The worker's loop: wait for a push, sync, and write down what happened.

Two things wake a pass. A message on the ntfy topic — a webhook's way of saying "something was
pushed" — wakes one at once. And once an hour the worker looks at every vault whether or not it
heard anything: ntfy has dropped deliveries under a rate limit while the webhook stayed green, so a
pass the hourly look had to start, on a vault nothing was known to be pending for, is counted as a
push the worker never heard about.

What it leaves on disk, for a person and for msa2's reporter:

  status.json          one object, rewritten whole: the liveness stamp (`updated`), the subscription,
                       and for every vault its last pass and its count of unheard pushes
  records/<vault>.jsonl  one line per pass that did or found anything — the commits it carried, whose
                       they were, what it held and what it turned away
"""
from __future__ import annotations

import json
import os
import threading
import time

from . import sync as syncmod
from .config import Config
from .git import Repo
from .poke import Poke

STATUS_SCHEMA = "silverbullet-sync/status/v1"
# The loop writes its stamp at every keepalive of the stream (~45 s), every retry of a lost one
# (60 s) and after every git command of a pass, the longest of which is an LFS transfer bounded
# at 15 minutes. A stamp older than this is a loop that has stopped moving.
HEALTH_MAX_AGE = 1200
STAMP_EVERY = 15
IDLE_SLICE = 60
RECORD_MAX_BYTES = 4 * 1024 * 1024


def log(message: str) -> None:
    print(f"{syncmod.now_iso()} {message}", flush=True)


class Service:
    def __init__(self, config: Config, opener=None, clock=time.time, run_sync=syncmod.sync):
        self.config = config
        self._clock = clock
        self._sync = run_sync
        self._stamped = 0.0
        self.started = syncmod.now_iso()
        self.last_sweep: str | None = None
        self.vaults: dict[str, dict] = {v.name: {"missed": 0, "last_missed": None}
                                        for v in config.vaults}
        self._pending: dict[str, bool] = {}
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

    def pass_all(self, trigger: str) -> list[syncmod.Record]:
        records = []
        for vault in self.config.vaults:
            record = self._sync(self.repo_for(vault.name), vault, trigger)
            records.append(record)
            seen = self.vaults[vault.name]
            moved = record.verdict == "synced"
            if trigger == "sweep" and moved and not self._pending.get(vault.name):
                # nothing was known to be waiting, nothing woke the worker, and there was work:
                # a push it never heard about
                seen["missed"] += 1
                seen["last_missed"] = record.ended
                record.notes.append("the hourly look found a push no message announced")
            # known to be waiting: a pass that did not end, or a file turned away — a file that
            # crosses later (its LFS object arrived, which fires no push hook) is not a push unheard
            self._pending[vault.name] = (record.verdict not in ("idle", "synced")
                                         or bool(record.refused))
            seen.update({
                "last_pass": record.ended, "trigger": trigger, "verdict": record.verdict,
                "reason": record.reason, "held": record.held, "refused": record.refused,
                "source": record.src_after, "twin": record.twin_after,
            })
            if moved:
                seen["last_change"] = record.ended
            if record.verdict != "idle" or record.refused or record.held or record.notes:
                self._record(record)
            if record.verdict != "idle" or record.refused:
                log(f"{vault.name}: {trigger} -> {record.verdict}"
                    + (f" ({record.reason})" if record.reason else "")
                    + f"; to source {len(record.to_source)}, to twin {len(record.to_twin)}"
                    + (f"; held {sorted(record.held)}" if record.held else "")
                    + (f"; turned away {sorted(record.refused)}" if record.refused else ""))
            self.stamp()
        if trigger == "sweep":
            self.last_sweep = syncmod.now_iso()
        self.stamp()
        return records

    # ---- the loop --------------------------------------------------------------------------

    def run(self, stop: threading.Event) -> None:
        log(f"started: {len(self.config.vaults)} vault(s), "
            f"stream {self.config.poke_url or 'off'}, a look every {self.config.sweep_seconds}s")
        self.stamp()
        self.pass_all("start")
        next_sweep = time.monotonic() + self.config.sweep_seconds
        while not stop.is_set():
            wait = max(0.0, next_sweep - time.monotonic())
            if self._wait(wait, stop):
                self.pass_all("poke")
            elif not stop.is_set():
                self.pass_all("sweep")
                next_sweep = time.monotonic() + self.config.sweep_seconds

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
