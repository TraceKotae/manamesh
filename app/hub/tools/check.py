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
const measure = () => ({
  viewport: { w: innerWidth, h: innerHeight },
  band: box(".band"), now: box(".now"), clock: box(".clock"), minute: box(".now .minute"),
  dialsets: box(".dialsets"), setLine: box("#set-internet"), setMsa2: box("#set-msa2"),
  dialsLine: box("#dials-internet"), dialsMsa2: box("#dials-msa2"),
  spine: box(".spine"), spinerow: box(".spinerow"), spinegroups: box("#spinegroups"),
  verdict: box("#spine-verdict"), teeth: box("#spinegroups .teeth"),
  verdictText: document.getElementById("spine-verdict")?.textContent ?? "",
  chip: chipState(),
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
PLAN = {
    "live": (None, True),
    "idle": (None, False),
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


def render(chromium: str, url: str) -> dict:
    """Load the page and read the probe's answer back out of the serialized DOM."""
    out = subprocess.run(
        [chromium, "--headless", "--no-sandbox", "--disable-gpu",
         "--window-size=1920,1080", "--virtual-time-budget=12000", "--dump-dom", url],
        capture_output=True, text=True, timeout=180).stdout
    m = re.search(r"CHECK (\{.*\})", out, re.S)
    if not m:
        sys.exit("the probe never reported — is the page throwing? "
                 "re-run preview.py on the same fixtures and open the console")
    return json.loads(m.group(1))


def run_scenario(name, fixtures_dir, chromium, want_tap) -> int:
    fixtures = {}
    for route in preview.ROUTES:
        path = os.path.join(fixtures_dir, f"{route}.json")
        if os.path.exists(path):
            with open(path) as fh:
                fixtures[route] = json.load(fh)
    fixtures = preview.SCENARIOS[name](preview.freshen(copy.deepcopy(fixtures)))

    port = free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port),
                              build_handler(fixtures, preview.production_csp()))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{port}/_check.html" + ("?tap=1" if want_tap else "")
        m = render(chromium, url)
    finally:
        srv.shutdown()

    print(f"  scenario {name}" + ("  (+two-tap)" if want_tap else ""))
    r = Result()
    assert_common(m, r, name)
    extra, _ = PLAN[name]
    if extra:
        extra(m, r)
    if want_tap:
        assert_taps(m, r)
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

    print()
    if failed:
        print(f"{failed} assertion(s) FAILED — the wall would render wrong")
        return 1
    print("every assertion held")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
