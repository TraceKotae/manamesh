#!/usr/bin/env python3
"""check — assert the wall still holds its SHAPE, in the browser the pod serves to.

    python3 app/hub/tools/check.py --fixtures <dir> [--scenario storm] [--chromium PATH]
    # every scenario that carries assertions, against fixtures captured from the pod:
    for r in host omada estate agenda; do
      curl -fsS https://hub.manamesh.org/api/$r -o fixtures/$r.json; done

`preview.py` serves the page and you LOOK at it. This drives the SAME server and
measures it, because the two failures that reached the wall on 2026-08-23 were both
invisible to a screenshot of a healthy estate:

  * a storm (61/61 red) let the spine's verdict claim its whole max-content width —
    `flex: 0 0 auto` + `nowrap` — so the teeth were crushed into a third of their row,
    drawn over their own labels, and the text still ran off the edge of the SCREEN.
    `preview.py`'s `stress` scenario reddens three probes and never came near it.
  * the update tile's armed overlay REPLACED `cls`, dropping `.chip.bad` and with it
    `flex-grow: 3.2`, so the tile shrank under the finger and jumped back on disarm.

Neither is a bug you see by reading a diff, and neither reddens a unit. They are
geometry, so the check is geometry.

⭐ WHICH OF THE TWO WAYS THIS IS, AND WHY. There are now two ways to read a rendered
page in this repo, and they are not rivals:

  * CDP over a websocket — `geom-check.py` (does the panel reach the wall's right edge,
    is anything else in flow) and `glide-probe.py` (does a cell glide between polls).
    CDP evaluates arbitrary JS in the live page, ignores CSP, and is the only way to
    reach a property that needs ONE standing page sampled over time. It costs a python
    dependency provisioned through a nix shell (`websocket-client`).
  * this file — `--dump-dom` against a page the harness itself serves, with the probe
    delivered as an EXTERNAL script beside an in-memory copy of index.html (the pod
    sends `script-src 'self'`, so an inline one is dropped; nothing is ever written
    into `site/`, so no crash can leave droppings in the tree).

This one is deliberately the dependency-free half: it sweeps many SCENARIOS, each
needing its own fixtures and its own server, and it is the half meant to end up in CI
([[hub-render-gate]]) where every dependency is a cost on nixci's serial slots. Reach
for CDP when the property needs a live page or time; reach for this when it needs many
states and no dependencies. `geom-check.py` asserts the page's OUTER frame, this one
asserts the head's INNER shape — run both.

⭐ TWO KINDS OF PASS. Every scenario is rendered with `--force-prefers-reduced-motion`
and asked about a SETTLED page — that is the only honest question to ask a DOM dump,
because `--virtual-time-budget` does not drive the animation clock (see render()). One
extra pass drops the flag and asks whether the motion is DECLARED, reading
`animation-name` and `transition-property` back out of the page. A dropped CSS rule is
invisible by construction — it looks exactly like the thing it replaced — and only that
reading finds it.

Exit status is the point: 0 = every assertion held, 1 = at least one did not, with
the measured numbers printed. It needs a chromium (--chromium, $CHROMIUM, or PATH).
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import preview  # noqa: E402  (same directory, deliberately not a package)


# ---------------------------------------------------------------- the probe

# Injected as an EXTERNAL script (see the module docstring): `script-src 'self'`
# drops inline ones, exactly as the pod does. Keep it dependency-free — it runs in
# the same page as app.js and must not disturb it.
PROBE_JS = r"""
const box = (sel) => {
  const el = document.querySelector(sel);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width),
           h: Math.round(r.height), right: Math.round(r.right),
           bottom: Math.round(r.bottom) };
};
const chipState = () => {
  const c = document.querySelector('.chip[data-key="update"]');
  return c ? { exists: true, cls: c.className, tap: c.classList.contains("tap"),
               role: c.getAttribute("role"),
               val: c.querySelector(".chipval")?.textContent ?? "",
               note: c.querySelector(".chipnote")?.textContent ?? "" }
           : { exists: false };
};

// ── the status node and its rail ─────────────────────────────────────────────
// ⭐ Two questions here, and only one of them is geometry. The SHAPE is measured
// under forced reduced motion with everything else in this probe. Whether the
// motion is ARMED is the second pass (`--motion`, see render()), because a dropped
// CSS rule is invisible by construction — it looks exactly like the thing it
// replaced. Two of them shipped inside one afternoon on 2026-08-23 and neither
// changed the page's appearance; only reading animation-name and
// transition-property back out of a rendered page found either.
const vbH = (svg) => Number(svg.getAttribute("viewBox").split(/\s+/)[3]) || 1;

function walk(box, cellSel) {
  const b = box.getBoundingClientRect();
  return [...box.querySelectorAll(cellSel)].map((c) => {
    const n = c.querySelector(".node");
    const nb = n.getBoundingClientRect();
    const lk = c.querySelector(".rlink");
    const lb = lk && getComputedStyle(lk).display !== "none"
      ? lk.getBoundingClientRect() : null;
    const cs = (sel) => getComputedStyle(n.querySelector(sel));
    return {
      name: (c.querySelector(".pname, .ciname")?.textContent ?? "").trim(),
      st: n.dataset.st, indet: n.hasAttribute("data-indet"), d: Math.round(nb.width),
      mid: Math.round(nb.left + nb.width / 2 - b.left),
      y: Math.round(nb.top + nb.height / 2 - b.top),
      // ⭐ y1/y2 are viewBox units and the viewBox is stretched — a flat link uses a
      // 2-unit-tall box on purpose, so it fits any node size with no constant in the
      // JS. Resolve them to pixels HERE; comparing raw units against a pixel node
      // centre is comparing two different spaces and it looks like a real failure.
      link: lb ? { l: Math.round(lb.left - b.left), r: Math.round(lb.right - b.left),
                   y1: Math.round(lb.top - b.top + Number(lk.querySelector(".rl-base")
                         .getAttribute("y1")) * lb.height / vbH(lk)),
                   y2: Math.round(lb.top - b.top + Number(lk.querySelector(".rl-base")
                         .getAttribute("y2")) * lb.height / vbH(lk)) }
                : null,
      arc: Math.round(parseFloat(cs(".n-arc").strokeDashoffset)),
      disc: Number(cs(".n-disc").opacity),
      tick: Number(cs(".n-tick").opacity),
      cross: Number(cs(".n-x1").opacity),
    };
  });
}

function armed() {
  const proto = document.querySelector(".node");
  if (!proto) return null;
  const el = proto.cloneNode(true);
  proto.parentElement.appendChild(el);
  const read = (sel) => {
    const c = getComputedStyle(el.querySelector(sel));
    return `${c.animationName}/${c.transitionProperty}`;
  };
  const out = {};
  for (const st of ["run", "ok", "bad"]) {
    el.dataset.st = st;
    if (st === "run") el.setAttribute("data-indet", "");
    else el.removeAttribute("data-indet");
    out[st] = { arc: read(".n-arc"), disc: read(".n-disc"), tick: read(".n-tick"),
                x1: read(".n-x1"), shock: read(".n-shock") };
  }
  el.remove();
  const done = document.querySelector(".rlink .rl-done");
  out.link = done ? getComputedStyle(done).transitionProperty : "MISSING";
  const row = document.querySelector(".wrow") || document.querySelector(".pstage");
  out.rows = row ? getComputedStyle(row).transitionProperty : "MISSING";
  return out;
}

function nodes() {
  const lanes = [...document.querySelectorAll(".wrow .wtrack")]
    .filter((t) => t.querySelector(".cistage")).map((t) => walk(t, ".cistage"));
  const band = document.getElementById("pressband");
  const lad = document.getElementById("p-ladder");
  const tail = document.getElementById("p-tailrow");
  return {
    lanes,
    ladder: lad && !band.classList.contains("hidden") ? walk(lad, ".pstage") : null,
    tail: tail && tail.querySelector(".pbox")
      ? { boxes: tail.querySelectorAll(".pbox").length,
          links: tail.querySelectorAll(".rlink").length }
      : null,
    armed: armed(),
  };
}

const measure = () => ({
  viewport: { w: innerWidth, h: innerHeight },
  band: box(".band"), now: box(".now"), clock: box(".clock"), minute: box(".now .minute"),
  dialsets: box(".dialsets"), setLine: box("#set-internet"), setMsa2: box("#set-msa2"),
  dialsLine: box("#dials-internet"), dialsMsa2: box("#dials-msa2"),
  spine: box(".spine"), spinerow: box(".spinerow"), spinegroups: box("#spinegroups"),
  verdict: box("#spine-verdict"), teeth: box("#spinegroups .teeth"),
  verdictText: document.getElementById("spine-verdict")?.textContent ?? "",
  chip: chipState(),
  nodes: nodes(),
  panes: {
    rowDisplay: getComputedStyle(document.querySelector(".panerow")).display,
    mineHidden: document.getElementById("pane-mine").classList.contains("hidden"),
    nextHidden: document.getElementById("pane-next").classList.contains("hidden"),
    mineW: Math.round(document.getElementById("pane-mine").getBoundingClientRect().width),
    nextW: Math.round(document.getElementById("pane-next").getBoundingClientRect().width),
  },
});

// The pane row's three states are a LAYOUT contract, so they are exercised by hiding
// the panes the way their renderers do rather than by hunting fixtures that empty them.
function paneStates() {
  const mine = document.getElementById("pane-mine");
  const next = document.getElementById("pane-next");
  const wasM = mine.classList.contains("hidden");
  const wasN = next.classList.contains("hidden");
  const read = () => ({
    rowDisplay: getComputedStyle(document.querySelector(".panerow")).display,
    mineW: Math.round(mine.getBoundingClientRect().width),
    nextW: Math.round(next.getBoundingClientRect().width),
  });
  const out = {};
  mine.classList.remove("hidden"); next.classList.remove("hidden");
  out.both = read();
  mine.classList.add("hidden");
  out.onlyNext = read();
  mine.classList.remove("hidden"); next.classList.add("hidden");
  out.onlyMine = read();
  mine.classList.add("hidden");
  out.neither = read();
  mine.classList.toggle("hidden", wasM);
  next.classList.toggle("hidden", wasN);
  return out;
}

function emit(payload) {
  document.getElementById("CHECK").textContent = "CHECK " + JSON.stringify(payload);
}

const wantTap = new URLSearchParams(location.search).get("tap") === "1";

setTimeout(() => {
  const out = measure();
  out.paneStates = paneStates();
  if (!wantTap) { emit(out); return; }
  // The two-tap, fired for real: arm, then fire inside the window. The POST goes to
  // the harness, which has no write route — so the REFUSAL branch is what runs, and
  // that is deliberate: it is the branch a human never exercises on purpose.
  const chip = document.querySelector('.chip[data-key="update"]');
  out.taps = [{ when: "resting", ...chipState() }];
  chip.click();
  setTimeout(() => {
    out.taps.push({ when: "armed", ...chipState() });
    chip.click();
    setTimeout(() => {
      out.taps.push({ when: "fired", ...chipState() });
      emit(out);
    }, 1200);
  }, 250);
}, 2600);
"""


def build_handler(fixtures, csp):
    """preview.py's handler plus two synthetic routes — nothing touches site/."""
    base = preview.build_handler(fixtures, csp)
    site = os.path.abspath(preview.SITE)
    with open(os.path.join(site, "index.html")) as fh:
        page = fh.read()
    if "</body>" not in page:
        sys.exit("index.html has no </body> — the probe has nowhere to go")
    page = page.replace(
        "</body>", '<pre id="CHECK"></pre><script src="/_check.js"></script></body>')

    class Handler(base):
        def do_GET(self):
            route = self.path.split("?")[0]
            if route in ("/_check.html", "/_check.js"):
                body = (page if route.endswith(".html") else PROBE_JS).encode()
                ctype = "text/html" if route.endswith(".html") else "text/javascript"
                self.send_response(200)
                self.send_header("Content-Type", f"{ctype}; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

    return Handler


# ---------------------------------------------------------------- the assertions

class Result:
    def __init__(self):
        self.failed = 0
        self.passed = 0

    def check(self, name, ok, detail=""):
        if ok:
            self.passed += 1
            print(f"    ok    {name}" + (f"  ({detail})" if detail else ""))
        else:
            self.failed += 1
            print(f"    FAIL  {name}  {detail}")


# The dead-air bound. The band's row is exact arithmetic (see --dialsize in app.css),
# so a changed gap that nobody re-solved shows up here as a margin creeping back in
# rather than as a screenshot nobody compares.
MAX_DIAL_DEAD_AIR = 24
# The teeth's floor. `.spineverdict` is capped at a third of the row, so two thirds is
# the contract; 0.60 leaves room for the gap without letting a regression hide.
MIN_TEETH_SHARE = 0.60
# The spine is ONE ROW of teeth with a line under them — 68px on the wall. A verdict
# that wraps to ten lines does not overflow and does not squeeze the teeth (the guard
# holds), it just quietly turns a strip into a paragraph and shoves the column down.
# ⭐ Measured 2026-08-23: removing the CSS guard alone changed nothing, because the
# WORDING keeps the text short — so a suite that only watched the teeth would have
# missed either half regressing on its own. Two checks, one per half.
MAX_SPINE_HEIGHT = 110


def assert_common(m, r, scenario):
    sr, sg = m["spinerow"], m["spinegroups"]
    share = sg["w"] / sr["w"] if sr["w"] else 0
    r.check("spine: teeth keep the row", share >= MIN_TEETH_SHARE,
            f"{share:.0%} of {sr['w']}px, floor {MIN_TEETH_SHARE:.0%}")
    r.check("spine: the plate stays a strip, not a paragraph",
            m["spine"]["h"] <= MAX_SPINE_HEIGHT,
            f"{m['spine']['h']}px tall, bound {MAX_SPINE_HEIGHT}px")
    r.check("spine: verdict stays inside its plate",
            m["verdict"]["right"] <= m["spine"]["right"],
            f"verdict right {m['verdict']['right']} vs plate {m['spine']['right']}")

    # Level with the resting teeth: the bottom 5px of a 15px box, the rest being the
    # room a failing tooth grows into.
    teeth = m["teeth"]
    resting_centre = teeth["y"] + teeth["h"] - 2.5
    v = m["verdict"]
    r.check("spine: verdict level with the greens",
            abs((v["y"] + v["h"] / 2) - resting_centre) <= 3,
            f"verdict centre {v['y'] + v['h'] / 2:.0f} vs teeth {resting_centre:.0f}")

    r.check("band: the minute rule is clock-wide, not band-wide",
            m["minute"] is not None and m["minute"]["w"] <= m["now"]["w"] + 1,
            f"{m['minute']['w'] if m['minute'] else '-'}px vs clock {m['now']['w']}px")

    r.check("band: nine rings share one row",
            abs(m["dialsLine"]["y"] - m["dialsMsa2"]["y"]) <= 2,
            f"line y={m['dialsLine']['y']} msa2 y={m['dialsMsa2']['y']}")
    dead = m["dialsets"]["right"] - m["setMsa2"]["right"]
    r.check("band: the rings fill their row", 0 <= dead <= MAX_DIAL_DEAD_AIR,
            f"{dead}px dead air, bound {MAX_DIAL_DEAD_AIR}px")

    ps = m["paneStates"]
    r.check("panes: 50/50 when both have content",
            abs(ps["both"]["mineW"] - ps["both"]["nextW"]) <= 2,
            f"{ps['both']['mineW']} vs {ps['both']['nextW']}")
    r.check("panes: full width when only one does",
            ps["onlyNext"]["nextW"] > ps["both"]["nextW"] * 1.5
            and ps["onlyMine"]["mineW"] > ps["both"]["mineW"] * 1.5,
            f"next {ps['onlyNext']['nextW']}, mine {ps['onlyMine']['mineW']}")
    r.check("panes: the row collapses when neither does",
            ps["neither"]["rowDisplay"] == "none", ps["neither"]["rowDisplay"])

    r.check("shelf: the update tile exists", m["chip"]["exists"], m["chip"].get("cls", ""))


def assert_storm(m, r):
    t = m["verdictText"]
    r.check("storm: the verdict summarises rather than lists",
            re.match(r"^\d+ down · ", t) and len(t) <= 90, f"{len(t)} chars: {t[:70]}")
    r.check("storm: it names the biggest corner first", " · services " in f" {t} ", t[:70])


def assert_stormgroup(m, r):
    r.check("one group down: the verdict says so once",
            "all in " in m["verdictText"], m["verdictText"])


def assert_stale(m, r, want_cls):
    c = m["chip"]
    r.check(f"update tile ages to {want_cls}", want_cls in c["cls"], c["cls"])
    r.check("update tile reads its age, not its old verdict",
            re.match(r"^\d+d$", c["val"] or ""), f"val={c['val']!r}")
    r.check("update tile keeps its affordance visible",
            "tap twice" in (c["note"] or ""), f"note={c['note']!r}")


def assert_taps(m, r):
    taps = {t["when"]: t for t in m.get("taps", [])}
    if not taps:
        r.check("two-tap fired", False, "no tap log — did the probe run with ?tap=1")
        return
    r.check("two-tap: the tile is tappable at rest", taps["resting"]["tap"],
            taps["resting"]["cls"])
    r.check("two-tap: the first tap arms", "armed" in taps["armed"]["cls"],
            f"{taps['armed']['cls']} val={taps['armed']['val']!r}")
    # ⭐ The regression this exists for: an overlay must COMPOSE with severity, never
    # replace it — `.chip.bad` carries flex-grow 3.2, so dropping it resizes the row
    # under the finger.
    base_sev = [c for c in ("bad", "warn") if c in taps["resting"]["cls"]]
    r.check("two-tap: arming keeps the tile's severity",
            all(c in taps["armed"]["cls"] for c in base_sev),
            f"resting={taps['resting']['cls']} armed={taps['armed']['cls']}")
    r.check("two-tap: the second tap fires and the refusal branch renders",
            taps["fired"]["val"] not in ("", "really?"),
            f"val={taps['fired']['val']!r} note={taps['fired']['note']!r}")


# scenario -> (extra assertions, needs a tap run)
def assert_nodes(m, r, scenario):
    """The status node's RESTING shape, and the rail's continuity.

    Every assertion here is about a settled page, which is why it belongs in the
    reduced-motion pass. The one thing motion adds is checked separately by
    `assert_armed`, run once without the flag.
    """
    n = m.get("nodes") or {}
    walks = [("lane", w) for w in (n.get("lanes") or [])]
    if n.get("ladder"):
        walks.append(("ladder", n["ladder"]))
    # Only the two synthetic scenarios can promise a walk exists — `idle` is the
    # resting estate and draws none at all, which is the correct answer there.
    if scenario in ("gate", "press"):
        r.check("nodes: something draws through the node", bool(walks),
                f"{len(walks)} walk(s)")

    # ⭐ The rail's endpoints, and this is the assertion that pays for the file. An
    # <svg> is a REPLACED element: its viewBox gives it an intrinsic aspect ratio, so
    # `left` + `right` leaves width `auto`, the ratio wins, and a 34px-tall link comes
    # out 1700px wide. On screen that reads as a styling opinion — a rail that
    # overshoots — not as a broken box, and it is invisible in a diff.
    for kind, w in walks:
        gaps = [(i, c) for i, c in enumerate(w)
                if (c["link"] is None) != (i == 0)]
        r.check(f"{kind}: the first station has no link, every other one does",
                not gaps, f"wrong at {[i for i, _ in gaps]}")
        off = [(i, c["link"]["l"], w[i - 1]["mid"], c["link"]["r"], c["mid"])
               for i, c in enumerate(w)
               if i and c["link"]
               and (abs(c["link"]["l"] - w[i - 1]["mid"]) > 1
                    or abs(c["link"]["r"] - c["mid"]) > 1)]
        r.check(f"{kind}: every link runs centre to centre", not off, str(off[:2]))
        # The link's own y endpoints are viewBox units measured from its box top, so
        # they have to land on the node centres they claim to join — this is what
        # keeps a valley ramp attached to the two stations it ramps between.
        bad_y = [i for i, c in enumerate(w)
                 if i and c["link"]
                 and (abs(c["link"]["y2"] - c["y"]) > 1
                      or abs(c["link"]["y1"] - w[i - 1]["y"]) > 1)]
        r.check(f"{kind}: link ends sit on the node centres", not bad_y, str(bad_y))

    # ⭐ Every lane starts and ends at the same x whatever its station count. With
    # equal columns and centred nodes a three-station lane began a hundred pixels
    # right of a seven-station one (Daniel, 2026-08-23: the stack read as ragged),
    # and nothing about that is visible in a diff — it is a flex ratio.
    lanes = [w for kind, w in walks if kind == "lane"]
    ends = {(w[0]["mid"], w[-1]["mid"]) for w in lanes if len(w) > 1}
    r.check("lanes: every walk starts and ends at the same x", len(ends) <= 1,
            str(sorted(ends)))
    solo = [w[0]["mid"] - w[0]["d"] // 2 for w in lanes if len(w) == 1]
    r.check("lanes: a one-station walk sits whole against the left edge",
            all(abs(x) <= 1 for x in solo), str(solo))

    cells = [c for _, w in walks for c in w]
    # ⭐ The ring law, enforced on the object that bends it. A completion node earns
    # its closed ring by immediately becoming a glyph; a RUNNING one must never close,
    # or the panel is drawing "saturated" at a station that is merely busy.
    # `indet` is exempt and must be: an orbiting node sits at offset 0 with a 25/75
    # dasharray, which is a quarter arc, not a closed ring.
    closed = [c["name"] for c in cells
              if c["st"] == "run" and not c["indet"] and c["arc"] <= 0]
    r.check("nodes: a running arc never closes", not closed, str(closed))
    empty = [c["name"] for c in cells if c["st"] in ("todo", "wait") and c["arc"] < 100]
    r.check("nodes: an unstarted station draws no arc", not empty, str(empty))
    # ⭐ The resting state IS the finished one. Written the other way round — the glyph
    # invisible until an animation reveals it — this is what a reduced-motion viewer
    # and every screenshot would get: an empty circle where the verdict should be,
    # which looks exactly like a station that never started.
    blank = [c["name"] for c in cells
             if c["st"] == "ok" and (c["disc"] < 1 or c["tick"] < 1)]
    r.check("nodes: a done station rests as a tick, with no animation to reveal it",
            not blank, str(blank))
    blankx = [c["name"] for c in cells
              if c["st"] == "bad" and (c["disc"] < 1 or c["cross"] < 1)]
    r.check("nodes: a failed station rests as a cross", not blankx, str(blankx))

    if n.get("tail"):
        # ⭐ The tail's MISSING rail is the fact it exists to state: four Pis on their
        # own clocks, and a link between them would claim an order they do not have.
        r.check("tail: parallel work draws no rail", n["tail"]["links"] == 0,
                f"{n['tail']['boxes']} boxes, {n['tail']['links']} links")

    # Under this pass motion is FORCED OFF, so the reduced-motion branch has to be
    # genuinely quiet — not merely un-looked-at.
    a = n.get("armed") or {}
    running = sorted({f"{st}.{part}: {v.split('/')[0]}"
                      for st, parts in a.items() if isinstance(parts, dict)
                      for part, v in parts.items() if v.split("/")[0] != "none"})
    r.check("motion: reduced motion is actually still", not running, str(running))


def assert_valley(m, r):
    """The press ladder's three levels — the headline shape of this whole change."""
    lad = (m.get("nodes") or {}).get("ladder")
    if not lad:
        r.check("valley: the press band renders", False, "no ladder")
        return
    r.check("valley: eighteen stations", len(lad) == 18, f"{len(lad)}")
    levels = sorted({c["y"] for c in lad})
    r.check("valley: three levels", len(levels) == 3, str(levels))
    if len(levels) == 3:
        deep = [c["name"] for c in lad if c["y"] == levels[-1]]
        r.check("valley: the wall's own blind window is the deepest step alone",
                deep == ["REBOOT"], str(deep))
        floor = [c for c in lad if c["y"] == levels[1]]
        r.check("valley: the floor is flat and nine wide", len(floor) == 8,
                f"{len(floor)} on the floor + REBOOT = {len(floor) + 1}")
    r.check("valley: a legitimately skipped station is neither done nor running",
            sorted(c["name"] for c in lad if c["st"] == "skip") == ["forge", "wallpi"],
            str([c["name"] for c in lad if c["st"] == "skip"]))


def assert_armed(m, r):
    """⭐ Is the motion DECLARED? — the one question a headless run can answer.

    `--virtual-time-budget` does not drive the animation clock (see render()), so
    asking "did it move" from a DOM dump is asking a question whose answer depends on
    machine load. Asking "is the rule there" is not: it reads declarations, it is
    exact, and it is precisely the check that would have caught the two rules that
    vanished silently on 2026-08-23 — a malformed comment that swallowed the FLIP
    rule, and a doubled timing function in one shorthand, which Chromium drops
    outright (`transition: transform var(--settle) var(--out)` computes to `all / 0s`).
    Neither changed how the page looked.
    """
    a = (m.get("nodes") or {}).get("armed")
    if not a:
        r.check("armed: a node exists to read", False, "none on the page")
        return
    want = [
        ("the running arc orbits", a["run"]["arc"].split("/")[0], "orbit"),
        ("a done disc blooms", a["ok"]["disc"].split("/")[0], "nbloom"),
        ("a done tick strokes itself in", a["ok"]["tick"].split("/")[0], "ndraw"),
        ("a failed cross strokes itself in", a["bad"]["x1"].split("/")[0], "ndraw"),
        ("a failure fires one shock ring", a["bad"]["shock"].split("/")[0], "nshock"),
        ("the rail advances on a transform", a["link"], "transform"),
    ]
    for name, got, exp in want:
        r.check(f"armed: {name}", got == exp,
                repr(got) if got == exp else f"{got!r}, wanted {exp!r}")
    # The FLIP rule itself: a row that should MOVE needs a transform transition, and
    # without one the inverse transform simply snaps home and the reorder is a no-op
    # that costs two layout reads.
    r.check("armed: rows move rather than teleport (FLIP)",
            "transform" in a["rows"], repr(a["rows"]))
    # A verdict must not close its arc on the same slow curve a reading travels: the
    # resolve is a different beat, and 0.9s of ring-closing before the tick reads as
    # the node hanging.
    r.check("armed: a verdict closes faster than a reading travels",
            a["ok"]["arc"] != a["run"]["arc"], repr(a["ok"]["arc"]))


PLAN = {
    "live": (None, True),
    "idle": (None, False),
    "gate": (None, False),
    "press": (assert_valley, False),
    "storm": (assert_storm, False),
    "stormgroup": (assert_stormgroup, False),
    "updatestale": (lambda m, r: assert_stale(m, r, "warn"), True),
    "updateoverdue": (lambda m, r: assert_stale(m, r, "bad"), False),
}


# ---------------------------------------------------------------- the run


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def find_chromium(explicit: str | None) -> str:
    for cand in (explicit, os.environ.get("CHROMIUM")):
        if cand and os.path.exists(cand):
            return cand
    for name in ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    sys.exit("no chromium found — pass --chromium PATH, set $CHROMIUM, or "
             "`nix shell nixpkgs#chromium`")


def render(chromium: str, url: str, motion: bool = False) -> dict:
    """Load the page and read the probe's answer back out of the serialized DOM.

    ⭐ REDUCED MOTION IS FORCED, and it is not a convenience — it is what makes a
    geometry assertion mean anything now that sections fold instead of popping.
    Two reasons, and the second is the one that bites:

      1. Geometry and timing are different questions. "The surviving pane takes
         the full width" is true of the SETTLED page; mid-fold it is half width
         by design, and a suite that forbids intermediate states forbids
         animation outright. This suite asserts shape, so it measures shape.
      2. `--virtual-time-budget` does NOT drive the animation clock. It
         fast-forwards timers while transitions advance on real frames, so the
         dump lands at an arbitrary point in every animation and the same
         assertion passes or fails depending on how loaded the machine is. That
         is a flaky gate, which is worse than no gate.

    It buys a third thing for free: the reduced-motion branch is now on the
    measured path, and until this flag went in nothing tested it at all.

    ⭐ `motion=True` is the ONE pass that drops the flag, and it deliberately asks a
    different KIND of question: not "did anything move" — unanswerable from a DOM
    dump for the reason above — but "is the rule there at all". See assert_armed.
    """
    argv = [chromium, "--headless", "--no-sandbox", "--disable-gpu"]
    if not motion:
        argv.append("--force-prefers-reduced-motion")
    argv += ["--window-size=1920,1080", "--virtual-time-budget=12000", "--dump-dom", url]
    out = subprocess.run(argv, capture_output=True, text=True, timeout=180).stdout
    m = re.search(r"CHECK (\{.*\})", out, re.S)
    if not m:
        sys.exit("the probe never reported — is the page throwing? "
                 "re-run preview.py on the same fixtures and open the console")
    return json.loads(m.group(1))


def load_fixtures(name, fixtures_dir):
    fixtures = {}
    for route in preview.ROUTES:
        path = os.path.join(fixtures_dir, f"{route}.json")
        if os.path.exists(path):
            with open(path) as fh:
                fixtures[route] = json.load(fh)
    return preview.SCENARIOS[name](preview.freshen(copy.deepcopy(fixtures)))


def measure_scenario(name, fixtures_dir, chromium, want_tap=False, motion=False):
    fixtures = load_fixtures(name, fixtures_dir)
    port = free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port),
                              build_handler(fixtures, preview.production_csp()))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{port}/_check.html" + ("?tap=1" if want_tap else "")
        return render(chromium, url, motion=motion)
    finally:
        srv.shutdown()


def run_scenario(name, fixtures_dir, chromium, want_tap) -> int:
    m = measure_scenario(name, fixtures_dir, chromium, want_tap=want_tap)
    print(f"  scenario {name}" + ("  (+two-tap)" if want_tap else ""))
    r = Result()
    assert_common(m, r, name)
    assert_nodes(m, r, name)
    extra, _ = PLAN[name]
    if extra:
        extra(m, r)
    if want_tap:
        assert_taps(m, r)
    return r.failed


# The motion pass, and it is ONE render for the whole suite. Motion is a property of
# the stylesheet, not of a scenario's data — the same rules arm on every page — so
# sweeping every scenario without the reduced-motion flag would buy nothing and
# double the suite's wall clock. `press` is the scenario chosen because it puts the
# most objects on screen at once: a ladder, a tail and the work lanes.
MOTION_SCENARIO = "press"


def run_motion(fixtures_dir, chromium) -> int:
    m = measure_scenario(MOTION_SCENARIO, fixtures_dir, chromium, motion=True)
    print(f"  motion   {MOTION_SCENARIO}  (prefers-reduced-motion NOT forced)")
    r = Result()
    assert_armed(m, r)
    return r.failed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fixtures", required=True, metavar="DIR")
    ap.add_argument("--scenario", default="all",
                    help=f"one of: all, {', '.join(PLAN)}")
    ap.add_argument("--chromium", help="path to a chromium binary")
    args = ap.parse_args(argv)

    names = list(PLAN) if args.scenario == "all" else [args.scenario]
    for n in names:
        if n not in PLAN:
            sys.exit(f"no assertions for scenario {n!r} (have: {', '.join(PLAN)})")

    chromium = find_chromium(args.chromium)
    failed = 0
    for n in names:
        failed += run_scenario(n, args.fixtures, chromium, PLAN[n][1])
    if args.scenario == "all":
        failed += run_motion(args.fixtures, chromium)

    print()
    if failed:
        print(f"{failed} assertion(s) FAILED — the wall would render wrong")
        return 1
    print("every assertion held")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
