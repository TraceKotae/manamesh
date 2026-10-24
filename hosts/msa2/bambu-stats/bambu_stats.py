#!/usr/bin/env python3
"""bambu-stats — the 3D printers' prints, as lanes on the wall ([[probepi-wall]]).

probepi looks at each Bambu printer over the printer's own MQTT every 15 min while it is idle,
and follows a print on the line until it ends (Daniel, 2026-10-23, [[printer-progress-pace]]) —
and writes what it saw, with how each look went, to a file it serves on wt0:8733 (probepi
modules/bambu-report.nix). This fetches that
file over the grant msa2 already has (netbird srv_acc_pihealth_tcp) — probepi never reaches msa2
— and makes a print a lane of the job contract (ADR-0081): the printer is the host, the job's
name the label, the printer's own percent the bar (Daniel, 2026-10-22). hoststats relays the
lanes into `jobs`. Each print lane names the wall's `print` face, which gives a print more room
than a one-station lane — its whole name, a full-width bar, the percent and the time left as
figures, its layer and its end under the bar ([[printer-lane-room]], ADR-0081's amendment of
2026-10-23) — and carries the one fact the contract has no field for: the layer the printer is
on. A wall that does not know the face draws the record as an ordinary lane.

What becomes a lane:
  * a print preparing, running or paused. Its station carries `eta`, the end the printer
    expects, and the wall counts down to it — "print · 87m left" — live, as ADR-0081 has every
    ticking duration drawn (Daniel: "a countdown on the wall is 100% ok for this. The "end time"
    of a print doesnt change by much."). While the printer is on a step of its own — heating,
    levelling, checking, changing filament — the step is the lane's note, in Bambu's words
    (STEPS), and before the first layer it stands where `layer 0 of N` would.
  * a print that ended — the same lane, FINISHED (`ended`), kept on the wire KEEP_S while the
    wall holds it three minutes (ADR-0081's amendment). A cancelled or stopped one ends the same
    way, its station crossed.
  * a print that failed — red, and it STAYS while the printer says so: a failure that needs a
    hand is no lap (the amendment; Daniel, 2026-10-22). A pause the printer raised with an
    error is red the same way until it is resumed.
  * a printer whose code is refused, whose certificate is not its own, or that has no code —
    red while it lasts. The first two also send ONE ntfy to manamesh-alerts when they start
    (Daniel's "4. a"), and the next only once the printer has been read again: a reader that
    restarts mid-refusal is the same refusal.
  * nothing for a printer that is idle, off or out of reach; a printer that takes the code and
    then says nothing (`silent`) is a `degraded` note.

The read itself takes one of three exits, in the payload's `read` and on the journal line:
  read     probepi's file answered and is fresh (its `at` within STALE_S of this clock)
  held     it did not; the last good one is at most HOLD_S old and stands in — a probepi
           that reboots after a landing (every landing, its tryboot) is not a cleared wall
  unread   nothing recent is held: no lanes, and a `degraded` note in the wall's attention
           zone — a report we could not read is not an all-clear

A printer's record counts while probepi's last look read it, however old that look — an idle
printer is looked at every 15 minutes, a followed print reported as it goes — and for HOLD_S
after the last look that did, once a later one failed; then not at all.

⭐ THE CAMERA'S STILL ([[printer-camera-on-wall]]). probepi photographs a followed print from a
printer whose camera it reads — grayscale, at its start, every five minutes and at its end — and
names the still in the printer's record, a file beside its report (`still`), or says why there is
none (`still_try`). The face of that printer's print carries the still (`still`: the camera's name,
`cam`, which the wall's still opens live on the hub's cams page — [[printer-camera-live-view]]; its
file, `src`, and when it was taken, `at`; `why` when a newer one is missing), and this fetches the
file the record names into the stills directory — RAM on msa2 — where the hub serves it from its own
origin (app/hub/container.nix, /api/still/). What no lane draws is deleted at the end of the run, so a
print's still leaves the wall with its lane (Daniel's defaults, 2026-10-23: "5. accept, good
defaults"). A name that is not `<printer>-<epoch>.jpg` is never fetched, and a file that is not a
JPEG, or larger than STILL_MAX, never kept.

⭐ THE CAMERAS ARE OPENED ONLY WHILE THE WALL IS LOOKED AT ([[printer-stills-when-watched]]). An H2D
still freezes a seat watching that camera, so probepi takes a still only while it has been told,
within its last 90 s, that the hub's home page is open somewhere (Daniel, 2026-10-23: "Ideally id only
poll if the wall is actually live"; "that" the page is open is the signal). This run tells it: while
the host feed's demand file — the hub's nginx touches it at every /api/host — is younger than that
feed's TTL (`--demand`, `--demand-ttl`: hub-demand.nix's, resolved at eval), one empty POST to the
door beside probepi's report (DEMAND_DOOR), over the grant this already holds; probepi keeps only the
time it was told. The rest of this run is never gated: the alert must go out with nobody looking. A
page open for SEEN_S that probepi's report (`demand_at`) has not seen is said in `degraded` — no new
still will come, and the wall would otherwise say only that nobody was looking.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

SCHEMA = "bambu-stats/v1"
SOURCE_SCHEMA = "bambu-report/v1"
STATE_SCHEMA = "bambu-stats-state/v1"
# How long a finished print's record stays ON THE WIRE. It carries `ended` and the wall owns the
# lap (app.js DONE_LAP_S, three minutes on hoststats' clock); this outlasts the lap plus one of
# this collector's ticks (bambu-stats.nix). The gate holds it there ($HUB_APP_JS, $BAMBU_STATS_NIX).
KEEP_S = 300
HOLD_S = 600            # the last good read stands in this long, and a gone printer's record too
STALE_S = 180           # probepi's `at` further than this from our clock is not a fresh read
FETCH_TIMEOUT_S = 10
MAX_BYTES = 1 << 20
# A still's file: the printer's name and the epoch it was taken, as probepi names it. The name lives
# in three files — this, the hub's route (app/hub/container.nix) and the wall (app.js STILL_NAME) —
# and the suite holds them equal. A still larger than STILL_MAX is no still of probepi's: the A1's,
# grayscale at half size, is about 30 KB (2026-10-23).
STILL_NAME = re.compile(r"([a-z0-9]{1,16})-([0-9]{9,11})\.jpg")
STILL_MAX = 2 << 20
# The door beside probepi's report that takes the word that the wall is looked at (probepi
# modules/pihealth.nix), and how long the page may be open, unseen in probepi's report, before it is
# said: four of this collector's runs, and the report's own heartbeat, so that a missed tell or a
# report written just before one never reads as a door that does not work.
DEMAND_DOOR = "demand"
SEEN_S = 120
RUNNING = ("PREPARE", "SLICING", "RUNNING", "PAUSE")
KNOWN = RUNNING + ("IDLE", "FINISH", "FAILED", "INIT", "OFFLINE", "UNKNOWN")
# Two ends of a print that need no hand. print_error 0x0300400C is Bambu's device error
# 0300-400C, "The task was canceled." (ha-bambulab's hms_en.json, read 2026-10-22). And FAILED
# with no error at all: the A1 reads so after its last job, a test cancelled from a seat
# (measured 2026-10-22, the cancel in session #3 of [[probepi]]) — a stop with no reason is no
# failure that needs a hand, and drawn red it would stand on the wall until the next print.
CANCELLED = 0x0300400C
STOPPED = (0, CANCELLED)
# The wall's face for a print (app.js PRINT_FACE; the suite holds the two equal). A reader lane
# — a refused code — and a state this file does not know name none: neither is a print.
FACE = "print"
# The face of a print that has ended — finished, stopped, cancelled or failed — carries no layer:
# the printer's is no longer the print's. The H2D zeroes it at a stop: layer 8 of 102 at 09:19Z,
# 0 of 102 at the look of 09:23:34Z that saw it stopped (2026-10-23, [[printer-lane-room]]).
FACE_ENDED = {"name": FACE}
# The step a print under way is on — `stg_cur` in probepi's report, 0 while it prints, -1 when
# there is none — in Bambu Studio's own words (src/slic3r/GUI/DeviceManager.cpp,
# `get_stage_string`, read 2026-10-23), in the wall's lower case. While a print prepares, the
# line under its bar says the step where the layer would read 0 (Daniel, 2026-10-23: "5.
# yes."): the H2D walked 29, 13, 74, 72, 4, 8, 14 before its plate of 10:21Z. A number this
# table does not know says nothing, as Bambu Studio says nothing for it.
STEPS = {
    1: "auto bed leveling", 2: "heatbed preheating", 3: "vibration compensation",
    4: "changing filament", 5: "M400 pause", 6: "paused (filament ran out)",
    7: "heating nozzle", 8: "calibrating dynamic flow", 9: "scanning bed surface",
    10: "inspecting first layer", 11: "identifying build plate type",
    12: "calibrating Micro Lidar", 13: "homing toolhead", 14: "cleaning nozzle tip",
    15: "checking extruder temperature", 16: "paused by the user",
    17: "pause (front cover fall off)", 18: "calibrating the micro lidar",
    19: "calibrating flow ratio", 20: "pause (nozzle temperature malfunction)",
    21: "pause (heatbed temperature malfunction)", 22: "filament unloading",
    23: "pause (step loss)", 24: "filament loading", 25: "motor noise cancellation",
    26: "pause (AMS offline)", 27: "pause (low speed of the heatbreak fan)",
    28: "pause (chamber temperature control problem)", 29: "cooling chamber",
    30: "pause (Gcode inserted by user)", 31: "motor noise showoff",
    32: "pause (nozzle clumping)", 33: "pause (cutter error)", 34: "pause (first layer error)",
    35: "pause (nozzle clog)", 36: "measuring motion precision",
    37: "enhancing motion precision", 38: "measure motion accuracy",
    39: "nozzle offset calibration", 40: "high temperature auto bed levelling",
    41: "auto check: quick release lever", 42: "auto check: door and upper cover",
    43: "laser calibration", 44: "auto check: platform",
    45: "confirming BirdsEye Camera location", 46: "calibrating BirdsEye Camera",
    47: "auto bed leveling -phase 1", 48: "auto bed leveling -phase 2", 49: "heating chamber",
    50: "adjusting heatbed temperature", 51: "printing calibration lines",
    52: "auto check: material", 53: "live view camera calibration",
    54: "waiting for heatbed to reach target temperature", 55: "auto check: material position",
    56: "cutting module offset calibration", 57: "measuring surface",
    58: "thermal preconditioning for first layer optimization", 59: "homing blade holder",
    60: "calibrating camera offset", 61: "calibrating blade holder position",
    62: "hotend pick and place test", 63: "waiting for the chamber temperature to equalize",
    64: "preparing hotend", 65: "calibrating the detection position of nozzle clumping",
    66: "purifying the chamber air", 67: "measuring rotary attachment",
    68: "the toolhead moves above the purge chute", 69: "cooling down the nozzle",
    70: "the toolhead moves to the center of the heatbed", 71: "active arc fitting",
    72: "hotend type detection", 73: "build plate alignment detection",
    74: "heatbed surface foreign object detection",
    75: "heatbed underside foreign object detection", 76: "pre-extrusion before printing",
    77: "preparing AMS",
}
# The reader's verdicts that are not about a print, each with the lane it draws.
BROKEN = {"refused": "access code refused",
          "untrusted": "certificate not the printer's",
          "nocode": "no access code"}
ALERT = ("refused", "untrusted")
BACK = ("read", "silent")        # what ends an alert's episode: the printer took the code
NTFY = {
    "refused": ("{label}: access code refused",
                "probepi's reader cannot log in to the {label} since {since} ({why}). A re-pair gives "
                "the printer a new access code; probepi takes it in secrets/printers.yaml (its "
                "runbook, \"A printer's access code\"). The wall shows the printer red until it "
                "reads again."),
    "untrusted": ("{label}: certificate not the printer's",
                  "probepi's reader refused the {label}'s TLS certificate since {since} ({why}) and "
                  "sent it no access code. A new mainboard brings a new serial, which probepi's "
                  "modules/bambu-report.nix names; anything else answering at the printer's "
                  "address is not the printer. The wall shows it red until it reads again."),
}


class SourceError(Exception):
    """A read that did not produce the document it was asked for; str() is the reason."""


def _iso(epoch: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def _hhmmz(epoch: float) -> str:
    return time.strftime("%H:%MZ", time.gmtime(epoch))


def _num(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def error_code(err: int) -> str:
    """Bambu's own spelling of a print error: 0x0300400C is 0300-400C."""
    return f"{err >> 16:04X}-{err & 0xFFFF:04X}"


def fetch_json(url: str, timeout: float = FETCH_TIMEOUT_S) -> object:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        raise SourceError(f"HTTP {e.code}") from e
    except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, TimeoutError):
            raise SourceError("timeout") from e
        raise SourceError(str(reason)[:80] or type(reason).__name__) from e
    if len(body) > MAX_BYTES:
        raise SourceError("response over 1 MiB")
    try:
        return json.loads(body)
    except ValueError as e:
        raise SourceError("unparseable JSON") from e


def fetch_still(url: str, timeout: float = FETCH_TIMEOUT_S) -> bytes:
    """A still's bytes, or SourceError naming why not: up to STILL_MAX, and a whole JPEG."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            body = r.read(STILL_MAX + 1)
    except urllib.error.HTTPError as e:
        raise SourceError(f"HTTP {e.code}") from e
    except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, TimeoutError):
            raise SourceError("timeout") from e
        raise SourceError(str(reason)[:80] or type(reason).__name__) from e
    if len(body) > STILL_MAX:
        raise SourceError(f"over {STILL_MAX >> 20} MiB")
    if body[:2] != b"\xff\xd8" or body[-2:] != b"\xff\xd9":
        raise SourceError("not a JPEG")
    return body


def looked_at(path: str, ttl: float, now: float) -> tuple[bool | None, str]:
    """Whether the hub's home page asked for its feed within `ttl`, from the mtime of the host feed's
    demand file (app/hub's §demand), and the words for it — None when the file could not be read: a
    read that failed is no answer, and probepi is not told on it."""
    try:
        age = max(0.0, now - os.stat(path).st_mtime)
    except FileNotFoundError:
        return False, "the home page never asked"
    except OSError as e:
        return None, f"unread ({e.strerror or e})"
    if age > ttl:
        return False, f"home page last asked {age:.0f} s ago"
    return True, f"home page asked {age:.0f} s ago"


def tell_probepi(url: str, timeout: float = FETCH_TIMEOUT_S) -> str | None:
    """POST nothing to probepi's demand door; None once it answered 2xx, else why not."""
    req = urllib.request.Request(url, data=b"", method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read(1024)
        return None
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}"
    except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, TimeoutError):
            return "timeout"
        return str(reason)[:80] or type(reason).__name__


def demand_unseen(doc: dict) -> str | None:
    """The words for a report that has not seen the wall looked at for SEEN_S — on probepi's own
    clock, and only once its reader has been up that long — or None."""
    at, seen, up = doc["at"], doc.get("demand_at"), doc.get("started_at")
    if _num(up) and at - up <= SEEN_S:
        return None     # a reader that has just started has not been told yet
    if _num(seen) and at - seen <= SEEN_S:
        return None
    since = f" since {_hhmmz(seen)}" if _num(seen) else ""
    return f"probepi has not seen the wall looked at{since} — no new camera stills"


def check_source(doc: object, now: float) -> dict:
    """probepi's file as this collector reads it, or SourceError naming what is wrong."""
    if not (isinstance(doc, dict) and doc.get("schema") == SOURCE_SCHEMA and _num(doc.get("at"))
            and isinstance(doc.get("printers"), dict)):
        raise SourceError(f"not a {SOURCE_SCHEMA} file")
    skew = now - doc["at"]
    if abs(skew) > STALE_S:
        raise SourceError(f"report {int(skew)} s old" if skew > 0 else f"report {int(-skew)} s ahead of msa2")
    return doc


# ---------------------------------------------------------------- one printer, one lane

def job_key(p: dict) -> str:
    """The identity of the WORK (ADR-0081): what holds still from the job's start to its end.
    The start time first; a job id when there is none; the job's name last."""
    start = p.get("gcode_start_time")
    if isinstance(start, str) and start.isdigit() and int(start) > 0:
        return start
    for k in ("subtask_id", "task_id", "job_id"):
        v = p.get(k)
        if isinstance(v, (str, int)) and str(v) not in ("", "0"):
            return f"{k}-{v}"
    name = p.get("subtask_name")
    return "".join(c if c.isalnum() else "-" for c in name)[:40] if isinstance(name, str) and name else "print"


def step_words(p: dict) -> str | None:
    """The step the printer is on, in Bambu's words; None while it prints (0), when it is on
    none (-1), or on a number STEPS does not know."""
    step = p.get("stg_cur")
    return STEPS.get(step) if isinstance(step, int) and not isinstance(step, bool) else None


def print_face(p: dict, step: str | None = None) -> dict:
    """The wall's print face, and the layer the printer is on — only when the two numbers add
    up: a count, not more than the print's layers. The H2D says layer 0 while it still heats
    (2026-10-23, 0 of 102 at 6 %); while it is on a step of its own, the step says what it is
    doing and layer 0 is left out (Daniel: the step "instead"), and with no step the wall shows
    layer 0 as the printer says it. A print under way only: once it has ended, the face is
    FACE_ENDED."""
    f = {"name": FACE}
    layer, layers = p.get("layer_num"), p.get("total_layer_num")
    if (isinstance(layer, int) and isinstance(layers, int) and not isinstance(layer, bool)
            and not isinstance(layers, bool) and 0 <= layer <= layers and layers > 0
            and not (step and layer == 0)):
        f["layer"], f["layers"] = layer, layers
    return f


def print_lane(name: str, label: str, rec: dict, now: float, degraded: list[str]) -> dict | None:
    p = rec.get("print") if isinstance(rec.get("print"), dict) else {}
    state = p.get("gcode_state")
    title = p.get("subtask_name") if isinstance(p.get("subtask_name"), str) and p["subtask_name"] else "print"
    lane = {"id": f"bambu-{name}-{job_key(p)}", "host": label, "label": title[:60]}
    err = p.get("print_error") if _num(p.get("print_error")) else 0
    ended = rec.get("state_since") if _num(rec.get("state_since")) else None

    if state in RUNNING:
        act = {"name": "print", "st": "on"}
        pct = p.get("mc_percent")
        if _num(pct) and 0 <= pct <= 100:
            act["p"] = round(pct / 100, 3)
        # No `since`: the H2D sends no start time (2026-10-22), and an elapsed beside the
        # countdown would read as a second countdown ("print · 65m · 87m left").
        step = step_words(p) if state != "PAUSE" else None
        if state == "PAUSE" and err:
            act["st"] = "bad"
            note = f"paused · error {error_code(int(err))}"
        elif state == "PAUSE":
            note = "paused"
        elif state in ("PREPARE", "SLICING"):
            note = step or "preparing"
        else:
            # The printer's own estimate, in whole minutes, as of the look that made it: the
            # end it implies holds still between two estimates, and the wall counts down to it.
            note = step
            left, at = p.get("mc_remaining_time"), rec.get("remaining_at")
            if _num(left) and left > 0 and _num(at):
                act["eta"] = int(at + left * 60)
        lane["acts"] = [act]
        lane["face"] = print_face(p, step)
        if note:
            lane["note"] = note
        return lane

    if state == "FINISH" or (state == "FAILED" and int(err) in STOPPED):
        # FINISHED, timed from the look that saw the state change. Not seen change — the reader
        # started after it, or no look came near it — means WHEN is unknown, and no lap is drawn.
        if ended is None or now - ended >= KEEP_S:
            return None
        lane["acts"] = [{"name": "print", "st": "done" if state == "FINISH" else "bad"}]
        lane["face"] = dict(FACE_ENDED)
        lane["ended"] = int(ended)
        if state == "FAILED":
            lane["note"] = "cancelled" if int(err) == CANCELLED else "stopped"
        return lane

    if state == "FAILED":
        lane["acts"] = [{"name": "print", "st": "bad"}]
        lane["face"] = dict(FACE_ENDED)
        lane["note"] = f"failed · error {error_code(int(err))}" if err else "failed"
        return lane

    if state is not None and state not in KNOWN:
        # A state this file does not know is a refusal, never a guess (the statuspage rule).
        degraded.append(f'{label}: printer state "{state}" is not one bambu-stats knows')
        lane["acts"] = []
        lane["note"] = f'state "{state}"'
        return lane
    return None


def printer_lanes(name: str, rec: dict, now: float, degraded: list[str],
                  stills: Stills | None = None) -> list[dict]:
    label = rec.get("label") if isinstance(rec.get("label"), str) and rec["label"] else name
    verdict = rec.get("verdict")
    if verdict in BROKEN:
        act = {"name": "read", "st": "bad"}
        if _num(rec.get("verdict_since")):
            act["since"] = int(rec["verdict_since"])
        return [{"id": f"bambu-{name}-reader", "host": label, "label": BROKEN[verdict], "acts": [act]}]
    last = rec.get("last_report_at")
    if verdict == "silent":
        since = _hhmmz(rec["verdict_since"]) if _num(rec.get("verdict_since")) else "?"
        degraded.append(f"{label}: took the code and sent no state (looks since {since})")
    current = verdict == "read" or (_num(last) and now - last <= HOLD_S)
    if not current:
        return []
    lane = print_lane(name, label, rec, now, degraded)
    # A print — running, in its lap, or failed and standing — from a printer whose camera probepi
    # reads draws its still; a reader lane and a state this file does not know name no face.
    if lane and "face" in lane and stills is not None and rec.get("camera") is True:
        lane["face"]["still"] = stills.face(name, label, rec, degraded)
    return [lane] if lane else []


# ---------------------------------------------------------------- the stills

class Stills:
    """The stills the wall draws, in `directory` — RAM on msa2, the hub's /api/still/ — each
    fetched from beside probepi's report, `base`, when a printer's record names one this does not
    hold. Whatever no lane drew in a run is deleted at its end (`prune`)."""

    def __init__(self, directory: str, base: str, fetch=fetch_still):
        self.dir, self.base, self.fetch = directory, base.rstrip("/"), fetch
        self.drawn: set[str] = set()

    def held(self, name: str) -> list[str]:
        """This printer's stills on hand, oldest first."""
        files = [f for f in os.listdir(self.dir)
                 if (m := STILL_NAME.fullmatch(f)) and m.group(1) == name]
        return sorted(files, key=lambda f: int(STILL_NAME.fullmatch(f).group(2)))

    def face(self, name: str, label: str, rec: dict, degraded: list[str]) -> dict:
        """What the print face draws for this printer's camera: its name — the name probepi's
        cameras go by, so the still opens that camera live — the newest still on hand, its file and
        when it was taken, fetched first when the record names a newer one, and why there is none
        newer when the record says so (`still_try`) or the fetch did."""
        why = None
        still = rec.get("still")
        if still is not None:
            m = STILL_NAME.fullmatch(still.get("file", "")) if isinstance(still, dict) else None
            if not (m and m.group(1) == name and still.get("at") == int(m.group(2))):
                degraded.append(f"{label}: a still this collector does not take ({json.dumps(still)[:80]})")
            elif not os.path.exists(os.path.join(self.dir, still["file"])):
                try:
                    self.keep(still["file"], self.fetch(f"{self.base}/{still['file']}"))
                except (SourceError, OSError) as e:
                    why = f"still not fetched ({e})"
        try:
            files = self.held(name)
        except OSError as e:
            # The lanes are drawn without the still; the stills' own trouble is said, not a wall
            # left without its prints.
            degraded.append(f"{label}: stills directory unreadable ({e.strerror or e})")
            files = []
        out: dict = {"cam": name}
        if files:
            self.drawn.add(files[-1])
            out.update(src=files[-1], at=int(STILL_NAME.fullmatch(files[-1]).group(2)))
        tried = rec.get("still_try")
        if (isinstance(tried, dict) and _num(tried.get("at")) and isinstance(tried.get("why"), str)
                and tried["at"] > out.get("at", 0)):
            why = tried["why"][:80]
        if why:
            out["why"] = why
        return out

    def keep(self, file: str, body: bytes) -> None:
        path = os.path.join(self.dir, file)
        with open(f"{path}.tmp", "wb") as fh:
            fh.write(body)
        os.chmod(f"{path}.tmp", 0o644)   # the hub's nginx reads it as no owner of it
        os.replace(f"{path}.tmp", path)

    def prune(self) -> None:
        """Every still no lane drew in this run, and anything else in the directory, goes."""
        try:
            present = os.listdir(self.dir)
        except OSError:
            return   # said by face(), when a lane wanted a still from here
        for f in present:
            if f not in self.drawn:
                try:
                    os.unlink(os.path.join(self.dir, f))
                except FileNotFoundError:
                    pass


# ---------------------------------------------------------------- the alert

def alerts(doc: dict, state: dict, now: float, send) -> list[str]:
    """One ntfy per episode of a refused code or a foreign certificate. An episode ends only
    when the printer is read again; a send that did not go out is tried at the next run.
    Returns the journal's words for what was sent or missed."""
    open_ = state.setdefault("alerts", {})
    said = []
    for name, rec in sorted(doc["printers"].items()):
        if not isinstance(rec, dict):
            continue
        verdict = rec.get("verdict")
        if verdict in BACK:
            open_.pop(name, None)
            continue
        if verdict not in ALERT:
            continue
        ep = open_.get(name)
        if ep and ep.get("kind") == verdict and ep.get("sent"):
            continue
        label = rec.get("label") or name
        since = rec.get("verdict_since") if _num(rec.get("verdict_since")) else now
        title, body = NTFY[verdict]
        words = {"label": label, "since": _hhmmz(since), "why": rec.get("why") or verdict}
        err = send(title.format(**words), body.format(**words))
        open_[name] = {"kind": verdict, "since": int(since), "sent": err is None}
        said.append(f"{name} {verdict}: ntfy " + ("sent" if err is None else f"NOT sent ({err})"))
    return said


def ntfy_publish(url: str, title: str, body: str) -> str | None:
    """POST one message; None once ntfy took it, else why not (omada_stats' own)."""
    req = urllib.request.Request(url, data=body.encode(), method="POST", headers={
        "X-Title": title, "X-Priority": "3", "X-Tags": "warning"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
        return None
    except Exception as exc:  # noqa: BLE001 — every miss is reported, none is fatal
        return f"{type(exc).__name__}: {exc}"[:200]


# ---------------------------------------------------------------- one run

def run(source: str, state: object, now: float, fetch=fetch_json, send=None,
        stills: Stills | None = None, demand: tuple[bool | None, str] | None = None,
        tell=None) -> tuple[dict, dict, list[str]]:
    """(payload, next state, journal words). With `stills`, a print from a printer with a camera
    draws its still, and the stills no lane drew are deleted. With `demand` — looked_at()'s answer
    for the hub's home page — probepi is told while the page is open (`tell`), before its report is
    read, and a page open SEEN_S that the report has not seen is said."""
    state = state if isinstance(state, dict) else {}
    last = state.get("last") if isinstance(state.get("last"), dict) else None
    if last is not None and not (_num(last.get("at")) and isinstance(last.get("doc"), dict)):
        last = None
    degraded: list[str] = []
    words: list[str] = []
    looked_since = None
    if demand is not None:
        looked, why = demand
        if looked:
            err = tell() if tell is not None else "no door to tell"
            words.append(f"wall looked at ({why}) · probepi " + ("told" if err is None else f"NOT told ({err})"))
            since = state.get("looked_since")
            looked_since = since if _num(since) and since <= now else now
        elif looked is None:
            degraded.append(f"the hub's demand {why}: probepi not told the wall is looked at")
            words.append(f"wall's demand {why}")
        else:
            words.append(f"wall not looked at ({why})")
    try:
        doc = check_source(fetch(source), now)
        read = {"verdict": "read"}
        last = {"at": now, "doc": doc}
        words += alerts(doc, state, now, send or (lambda t, b: "no ntfy URL"))
    except SourceError as e:
        if last is not None and 0 <= now - last["at"] <= HOLD_S:
            doc, read = last["doc"], {"verdict": "held", "why": str(e), "read_at": _iso(last["at"])}
        else:
            doc, read = None, {"verdict": "unread", "why": str(e)}
            degraded.append(f"probepi's printer report unread ({e})")
    jobs, printers = [], {}
    for name, rec in sorted((doc or {}).get("printers", {}).items()):
        if not isinstance(rec, dict):
            degraded.append(f"{name}: an unreadable printer entry was skipped")
            continue
        printers[name] = rec.get("verdict")
        jobs += printer_lanes(name, rec, now, degraded, stills)
    if stills is not None:
        stills.prune()
    if looked_since is not None and now - looked_since >= SEEN_S and read["verdict"] == "read":
        if unseen := demand_unseen(doc):
            degraded.append(unseen)
    next_state = {"schema": STATE_SCHEMA, "last": last, "alerts": state.get("alerts", {}),
                  "looked_since": looked_since}
    payload = {"schema": SCHEMA, "collected_at": _iso(now), "read": read, "printers": printers,
               "degraded": degraded, "jobs": jobs}
    return payload, next_state, words


def journal_line(payload: dict, words: list[str]) -> str:
    r = payload["read"]
    head = f"probepi {r['verdict']}" + (f" ({r['why']})" if r.get("why") else "")
    parts = [head] + [f"{n} {v}" for n, v in payload["printers"].items()]
    n = len(payload["jobs"])
    parts.append(f"{n} lane{'' if n == 1 else 's'}")
    return " · ".join(parts + words)


def write_json(payload: dict, path: str | None) -> None:
    text = json.dumps(payload, indent=2)
    if not path:
        print(text)
        return
    tmp = f"{path}.tmp"
    with open(tmp, "w") as fh:
        fh.write(text + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def load_state(state_dir: str | None) -> dict:
    """Absent or unreadable is a first run: nothing held, no alert open — at worst one ntfy
    said twice, never one swallowed."""
    if not state_dir:
        return {}
    try:
        with open(os.path.join(state_dir, "state.json")) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and data.get("schema") == STATE_SCHEMA else {}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, metavar="URL", help="probepi's bambu/latest.json")
    ap.add_argument("--output", metavar="PATH", help="write the payload to PATH atomically instead of stdout")
    ap.add_argument("--state-dir", metavar="DIR", help="the last good read and the open alerts")
    ap.add_argument("--ntfy", metavar="URL", help="the topic a refused code or a foreign certificate is said on")
    ap.add_argument("--stills-dir", metavar="DIR",
                    help="where the stills the wall draws are kept; fetched from beside --source")
    ap.add_argument("--demand", metavar="FILE",
                    help="the hub's host-feed demand file: while it is fresh, probepi is told the wall is looked at")
    ap.add_argument("--demand-ttl", type=float, metavar="S", help="how fresh: the host feed's TTL")
    args = ap.parse_args(argv)
    if (args.demand is None) != (args.demand_ttl is None):
        ap.error("--demand and --demand-ttl come together")
    now = time.time()
    base = args.source.rsplit("/", 1)[0]
    send = (lambda t, b: ntfy_publish(args.ntfy, t, b)) if args.ntfy else None
    stills = Stills(args.stills_dir, base) if args.stills_dir else None
    demand = looked_at(args.demand, args.demand_ttl, now) if args.demand else None
    payload, next_state, words = run(args.source, load_state(args.state_dir), now,
                                     fetch=fetch_json, send=send, stills=stills, demand=demand,
                                     tell=lambda: tell_probepi(f"{base}/{DEMAND_DOOR}"))
    if args.state_dir:
        write_json(next_state, os.path.join(args.state_dir, "state.json"))
    write_json(payload, args.output)
    print(journal_line(payload, words), file=sys.stderr if not args.output else sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
