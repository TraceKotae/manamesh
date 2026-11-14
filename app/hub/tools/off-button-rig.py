#!/usr/bin/env python3
"""off-button-rig — the estate's off button, driven in a real browser, path by path.

    nix shell --impure --expr 'with import <nixpkgs> {};
      python3.withPackages (ps: [ ps.websocket-client ])' --command \
      python3 app/hub/tools/off-button-rig.py --fixtures <dir> \
        --button <architecture/wallbee>/modules/estate-off-button/button.py [--chromium <path>]

`check.py --static` holds what a file can show: every page loads wall.js, and the pod's
connect-src admits the loopback ports it asks. This drives the rest ([[fleet-off-button]],
ADR-0026) — the button, the question, the count, the one request, the box's answer — because
the one thing that must never happen here is a touch that shuts the estate down by accident,
and that is a property of a running page.

What stands in for what, so that the page and the wall's program are the real ones:

  the pod        preview.py, which serves site/ under the Content-Security-Policy it lifts out
                 of container.nix
  the wall's box wallbee's own estate-off-button (--button), told that the preview is the hub;
                 its login to forgebee is a script that accepts, refuses or answers in markup,
                 and writes a line each time it runs — the witness that a start went out — and
                 its stop of Gatus is another
  kiosk-screen   a few lines here that answer the screen's power, so the wall can go dark
  the wall       Chromium, headless, 1920×1080, touch events over the DevTools protocol

⚠ A Chromium from another nixpkgs than this desktop's does not start under the desktop's
LD_LIBRARY_PATH (seen on NixMain, 2026-11-14), so it gets an environment of its own here.

The fixtures are check.py's: the hub's /api/* answers captured from the live pod (README,
«checking a change»). It needs the ports 8099, 8734, 8735 and 9413 free, about seven minutes —
its waits are the page's real ones — and exits 1 on the first run with a check that failed.
"""
import argparse, base64, json, os, shutil, signal, subprocess, sys, tempfile, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import websocket
except ImportError:
    sys.exit("off-button-rig: needs python's websocket-client (the nix shell line in this file's docstring)")

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("--fixtures", required=True, metavar="DIR", help="the /api/* answers captured from the live pod")
ap.add_argument("--button", required=True, metavar="FILE", help="wallbee's modules/estate-off-button/button.py")
ap.add_argument("--chromium", default=shutil.which("chromium") or "chromium", metavar="PATH")
ap.add_argument("--shots", metavar="DIR", help="keep a screenshot of each state there")
args = ap.parse_args()
for path, what in ((args.fixtures, "--fixtures"), (args.button, "--button")):
    if not os.path.exists(path):
        sys.exit(f"off-button-rig: {what} {path}: no such file or directory")

WT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))   # the repo under test
RIG = tempfile.mkdtemp(prefix="off-button-rig-")
BUTTON = os.path.abspath(args.button)
CHROMIUM = args.chromium
ORIGIN = "http://127.0.0.1:8099"
CDP = 9413
procs, fails, n = [], [], [0]

def check(name, ok, detail=""):
    n[0] += 1
    print(("    ok    " if ok else "    FAIL  ") + name + (f"  ({detail})" if detail else ""), flush=True)
    if not ok: fails.append(name)

def put(name, text): open(os.path.join(RIG, name), "w").write(text)
def lines(name):
    try: return open(os.path.join(RIG, name)).read().splitlines()
    except OSError: return []

# The stand-in for the program's login to forgebee: what it does is the word in `mode`.
put("start.sh", """#!/bin/sh
echo "$(date -u +%H:%M:%S) start" >> "$RIG/presses.log"
case "$(cat "$RIG/mode")" in
  accept) exit 0 ;;
  refuse) echo "estate-off-start@forgebee: Permission denied (publickey)." >&2; exit 255 ;;
  markup) echo '<img src=x onerror="window.pwned=1"><b>bold</b>' >&2; exit 3 ;;
  *) exit 9 ;;
esac
""")
put("silence.sh", """#!/bin/sh
echo "$(date -u +%H:%M:%S) silenced" >> "$RIG/silence.log"
""")
os.chmod(os.path.join(RIG, "start.sh"), 0o755); os.chmod(os.path.join(RIG, "silence.sh"), 0o755)

class Screen(BaseHTTPRequestHandler):
    """kiosk-screen's answers: the power word in `power`, to the preview's origin."""
    def log_message(self, *a): pass
    def answer(self):
        power = (lines("power") or ["on"])[0].strip()
        raw = json.dumps({"power": power, "intent": power, "page_seen_s": 0}).encode()
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", ORIGIN)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers(); self.wfile.write(raw)
    def do_GET(self): self.answer()
    def do_POST(self):
        put("power", "off" if self.path.endswith("/off") else "on"); self.answer()

def start_button():
    env = dict(os.environ, RIG=RIG, BUTTON_PORT="8735", BUTTON_ORIGIN=ORIGIN,
               BUTTON_START_CMD=json.dumps([os.path.join(RIG, "start.sh")]),
               BUTTON_SILENCE_CMD=json.dumps([os.path.join(RIG, "silence.sh")]))
    p = subprocess.Popen([sys.executable, BUTTON], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    procs.append(p); return p

def program_state():
    return json.load(urllib.request.urlopen("http://127.0.0.1:8735/v1/off", timeout=5))

put("mode", "accept"); put("power", "on")
procs.append(subprocess.Popen([sys.executable, os.path.join(WT, "app/hub/tools/preview.py"), "--fixtures",
                               os.path.abspath(args.fixtures), "--port", "8099"], cwd=WT,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
screen = ThreadingHTTPServer(("127.0.0.1", 8734), Screen)
threading.Thread(target=screen.serve_forever, daemon=True).start()
button = start_button()
profile = tempfile.mkdtemp(prefix="rig-chromium-")
procs.append(subprocess.Popen([CHROMIUM, "--headless=new", "--no-sandbox", "--disable-gpu",
                               f"--remote-debugging-port={CDP}", "--remote-allow-origins=*",
                               "--window-size=1920,1080", f"--user-data-dir={profile}", "about:blank"],
                              # a clean environment: this desktop's LD_LIBRARY_PATH breaks the wall's Chromium
                              env={"HOME": profile, "PATH": "/run/current-system/sw/bin", "XDG_RUNTIME_DIR": profile},
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
try:
    ws_url = None
    for _ in range(80):
        try:
            for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json")):
                if t.get("type") == "page" and t.get("webSocketDebuggerUrl"): ws_url = t["webSocketDebuggerUrl"]
            if ws_url: break
        except Exception: pass
        time.sleep(0.25)
    if not ws_url: sys.exit("no devtools tab")
    ws = websocket.create_connection(ws_url, timeout=30, suppress_origin=True)
    mid, events = [0], []
    def cdp(method, **params):
        mid[0] += 1
        ws.send(json.dumps({"id": mid[0], "method": method, "params": params}))
        while True:
            m = json.loads(ws.recv())
            if m.get("id") == mid[0]:
                if "error" in m: raise RuntimeError(f"{method}: {m['error']}")
                return m.get("result", {})
            events.append(m)
    def ev(expr):
        r = cdp("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r: raise RuntimeError(r["exceptionDetails"].get("text", "") + str(r["exceptionDetails"].get("exception", {}).get("description", "")))
        return r["result"].get("value")
    def requests_to(port):
        return [e["params"]["request"] for e in events if e.get("method") == "Network.requestWillBeSent"
                and f"127.0.0.1:{port}" in e["params"]["request"]["url"]]
    def console_errors():
        out = []
        for e in events:
            if e.get("method") == "Runtime.exceptionThrown": out.append(e["params"]["exceptionDetails"].get("text", "exception"))
            if e.get("method") == "Log.entryAdded" and e["params"]["entry"]["level"] == "error": out.append(e["params"]["entry"]["text"][:140])
        return out
    def goto(path):
        cdp("Page.navigate", url=ORIGIN + path)
        for _ in range(100):
            if ev("document.readyState") == "complete": break
            time.sleep(0.1)
        time.sleep(1.5)                       # the box's first answers
    def tap(selector):
        box = ev(f"(() => {{ const r = document.querySelector({json.dumps(selector)}).getBoundingClientRect(); return [r.x + r.width/2, r.y + r.height/2, r.width, r.height]; }})()")
        tap_at(box[0], box[1])
    def tap_at(x, y):
        cdp("Input.dispatchTouchEvent", type="touchStart", touchPoints=[{"x": x, "y": y}])
        cdp("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
        time.sleep(0.4)
    hidden = lambda sel: ev(f"(() => {{ const e = document.querySelector({json.dumps(sel)}); return !e || e.classList.contains('hidden') || getComputedStyle(e).display === 'none'; }})()")
    state = lambda: ev("document.querySelector('#off-sheet')?.dataset.state ?? (document.querySelector('#off-sheet') ? 'closed' : null)")
    text = lambda sel: ev(f"document.querySelector({json.dumps(sel)})?.textContent ?? null")
    def wait(cond, seconds, step=0.5):
        end = time.time() + seconds
        while time.time() < end:
            if cond(): return True
            time.sleep(step)
        return cond()

    for d in ("Page", "Runtime", "Network", "Log"): cdp(d + ".enable")
    cdp("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=1)
    cdp("Emulation.setDeviceMetricsOverride", width=1920, height=1080, deviceScaleFactor=1, mobile=False)

    print("  a desk (no ?wall=1)")
    goto("/")
    check("no button and no sheet are built off the wall", ev("!document.querySelector('#estate-off') && !document.querySelector('#off-sheet')"))
    time.sleep(2)
    check("a desk sends its own loopback nothing", not requests_to(8735) and not requests_to(8734),
          f"{len(requests_to(8735))} to 8735, {len(requests_to(8734))} to 8734")

    print("  the wall (?wall=1), the program answering")
    events.clear()
    goto("/?wall=1")
    check("the button is offered once the program answers", wait(lambda: not hidden("#estate-off"), 6), text("#estate-off"))
    check("the sheet is built and closed", hidden("#off-sheet") and state() == "closed", str(state()))
    geom = ev("(() => { const a = document.querySelector('#estate-off').getBoundingClientRect(), b = document.querySelector('#screen-off').getBoundingClientRect(); return [a.x, a.y, a.width, a.height, b.x, b.y, b.width, b.height]; })()")
    check("it sits above the screen's button and overlaps nothing of it", geom[1] + geom[3] <= geom[5] and geom[0] == geom[4],
          f"estate off y {geom[1]:.0f}–{geom[1]+geom[3]:.0f}, screen off y {geom[5]:.0f}–{geom[5]+geom[7]:.0f}")
    gets = [r for r in requests_to(8735)]
    check("so far the page only read the program (GET), nothing was posted", gets and all(r["method"] == "GET" for r in gets), f"{len(gets)} requests")
    cdp("Page.captureScreenshot")  # warm the compositor
    def shot(name):
        if args.shots:
            os.makedirs(args.shots, exist_ok=True)
            open(os.path.join(args.shots, name), "wb").write(base64.b64decode(cdp("Page.captureScreenshot")["data"]))
    shot("1-wall.png")

    print("  the first tap, and every way out of the question")
    tap("#estate-off")
    check("a tap opens the question", state() == "ask" and not hidden("#off-sheet"), str(state()))
    check("the question says what will happen, in words", "Shut the whole estate down?" == text("#off-title") and "by hand" in (text("#off-text") or ""), text("#off-title"))
    check("both answers are offered and the count is not", not hidden("#off-go") and not hidden("#off-cancel") and hidden("#off-count"))
    check("the button is gone while a question is open", hidden("#estate-off"))
    over = ev("(() => { const g = document.querySelector('#off-go').getBoundingClientRect(), b = document.querySelector('.offcard').getBoundingClientRect(); return [g.x, g.y, g.width, g.height, b.x, b.y, b.width, b.height]; })()")
    check("the second tap's target is nowhere near the first's", over[0] > geom[0] + geom[2] + 200, f"go at x {over[0]:.0f}, the rail button at x {geom[0]:.0f}–{geom[0]+geom[2]:.0f}")
    shot("2-ask.png")
    tap("#off-cancel")
    check("cancel closes it", state() == "closed" and hidden("#off-sheet") and not hidden("#estate-off"), str(state()))
    tap("#estate-off"); tap_at(40, 40)
    check("a touch beside the question closes it", state() == "closed", str(state()))
    tap("#estate-off")
    t0 = time.time()
    check("a question nobody answers closes by itself within its half minute", wait(lambda: state() == "closed", 34), f"{time.time()-t0:.0f} s")
    check("none of that started anything", lines("presses.log") == [] and program_state()["state"] == "idle", str(lines("presses.log")))

    print("  the count, cancelled")
    tap("#estate-off"); tap("#off-go")
    check("the second tap starts the count at thirty, with no button left", state() == "count" and text("#off-count") in ("30", "29") and hidden("#off-go") and hidden("#off-cancel"), f"{state()} {text('#off-count')}")
    time.sleep(3.2)
    c = int(text("#off-count"))
    check("the count runs down", 25 <= c <= 27, str(c))
    shot("3-count.png")
    tap_at(1500, 200)
    check("any touch cancels the count", state() == "closed", str(state()))
    time.sleep(33)
    check("a cancelled count starts nothing, half a minute later too", lines("presses.log") == [] and program_state()["state"] == "idle" and state() == "closed", str(lines("presses.log")))

    print("  a reload in the count")
    tap("#estate-off"); tap("#off-go"); time.sleep(2)
    goto("/?wall=1"); time.sleep(33)
    check("a page that reloaded mid-count has forgotten it", lines("presses.log") == [] and state() == "closed", str(lines("presses.log")))

    print("  the wall going dark under a count")
    wait(lambda: not hidden("#estate-off"), 6)
    tap("#estate-off"); tap("#off-go"); time.sleep(1)
    put("power", "off")
    check("the dark wall closes the count and hides the button", wait(lambda: state() == "closed" and hidden("#estate-off"), 8), f"{state()}")
    time.sleep(33)
    check("and nothing started under the cover", lines("presses.log") == [], str(lines("presses.log")))
    put("power", "on")
    check("the button is back with the light", wait(lambda: not hidden("#estate-off"), 8))

    print("  the count run out: forgebee accepts")
    events.clear()
    tap("#estate-off"); tap("#off-go")
    t0 = time.time()
    ok = wait(lambda: state() == "said", 40)
    took = time.time() - t0
    posts = [r for r in requests_to(8735) if r["method"] == "POST"]
    check("thirty seconds after the second tap the page asks the box, once", ok and 29 <= took <= 34 and len(posts) == 1, f"{took:.1f} s, {len(posts)} POST")
    check("the POST is a plain one — no body, no header a preflight would need", posts and not posts[0].get("hasPostData") and "Content-Type" not in posts[0].get("headers", {}), str(posts[0].get("headers", {}) if posts else None)[:120])
    check("the box's stand-in for ssh ran once, and Gatus's stop after it", len(lines("presses.log")) == 1 and len(lines("silence.log")) == 1, f"{lines('presses.log')} {lines('silence.log')}")
    check("the page says the estate is shutting down, in the box's words", text("#off-title") == "The estate is shutting down" and "forgebee accepted" in (text("#off-text") or "") and "Gatus silenced" in text("#off-text"), text("#off-text"))
    check("the program holds the same", program_state()["state"] == "started", str(program_state()))
    shot("4-started.png")
    tap("#off-cancel")
    check("close closes it", state() == "closed")

    print("  the count run out: forgebee refuses")
    put("mode", "refuse")
    tap("#estate-off"); tap("#off-go")
    ok = wait(lambda: state() == "said", 40)
    check("a refused start says nothing was started, why, and the way by hand", ok and text("#off-title") == "Nothing was started" and "does not take this box's key" in (text("#off-text") or "") and "sudo systemctl start estate-off" in text("#off-text"), text("#off-text"))
    check("Gatus was left alone", len(lines("silence.log")) == 1, str(lines("silence.log")))
    shot("5-refused.png")
    tap("#off-cancel")

    print("  the box's words are text")
    put("mode", "markup")
    tap("#estate-off"); tap("#off-go")
    ok = wait(lambda: state() == "said", 40)
    check("markup in the box's answer is shown as text and builds nothing", ok and "<img" in (text("#off-text") or "") and ev("!document.querySelector('#off-sheet img') && !document.querySelector('#off-sheet b') && window.pwned === undefined"), (text("#off-text") or "")[:90])
    tap("#off-cancel")

    print("  the program gone")
    button.send_signal(signal.SIGTERM); button.wait(5)
    put("mode", "accept")
    tap("#estate-off"); tap("#off-go")
    ok = wait(lambda: state() == "said", 40)
    check("a box that does not answer is said as that, and as not known — never as nothing started", ok and text("#off-title") == "The wall's box did not answer" and "not known" in (text("#off-text") or "") and "Nothing was started" not in (text("#off-title") + text("#off-text")), f"{text('#off-title')} / {text('#off-text')}")
    tap("#off-cancel")
    check("within its minute the button is gone", wait(lambda: hidden("#estate-off"), 70, 2))
    button = start_button()
    check("and back when the program is", wait(lambda: not hidden("#estate-off"), 70, 2))

    errs = console_errors()
    check("the page logged no error but the refused fetches it expects", all("8735" in e or "8734" in e or "Failed to load resource" in e for e in errs), "; ".join(errs)[:300])
finally:
    for p in procs:
        try: p.terminate()
        except Exception: pass
    for p in procs:
        try: p.wait(5)
        except Exception: p.kill()
    screen.shutdown()
    shutil.rmtree(profile, ignore_errors=True)
    shutil.rmtree(RIG, ignore_errors=True)
print(f"\n{n[0]} checks, {len(fails)} failed" + ("" if not fails else ": " + "; ".join(fails)))
sys.exit(1 if fails else 0)
