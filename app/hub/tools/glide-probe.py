"""glide-probe — measure the panel's MOTION on the live page, instead of asserting it.

    nix shell --impure --expr 'with import <nixpkgs> {};
      python3.withPackages (ps: [ ps.websocket-client ])' \\
      --command python3 app/hub/tools/glide-probe.py [samples]

The property under test ([[hub-view-mechanics]]): a stage cell advances continuously
between polls, and above all does NOT snap when a poll lands. ONE page, sampled at
4 Hz over CDP — a screenshot per sample would be a fresh load that re-anchors from
truth every time, which proves nothing about what a standing viewer sees.

⭐ Why this exists at all: every other claim on this panel is checkable from a
payload or a screenshot, and motion is the one that is not. `preview.py` renders
deterministic scenarios, so it can prove pixels and never proves a glide. This is
the seam for the one property the screenshot harness structurally cannot reach —
and the reason a measurement got made instead of a paragraph asserting one.

Run it against a LIVE CI run (a gate takes ~2 min), or nothing will be lit.
"""
import json, subprocess, sys, time, urllib.request
import websocket  # noqa: E402  (nix shell provides it)

PORT = 9411
URL = "https://hub.manamesh.org/"
proc = subprocess.Popen(
    ["brave", "--headless", "--disable-gpu", "--no-sandbox",
     f"--remote-debugging-port={PORT}", "--remote-allow-origins=*",
     "--window-size=1920,1080", URL],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

try:
    ws_url = None
    for _ in range(60):
        try:
            tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json"))
            for t in tabs:
                if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                    ws_url = t["webSocketDebuggerUrl"]
            if ws_url:
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not ws_url:
        sys.exit("no devtools tab")

    ws = websocket.create_connection(ws_url, timeout=20, suppress_origin=True)
    mid = [0]

    def ev(expr):
        mid[0] += 1
        ws.send(json.dumps({"id": mid[0], "method": "Runtime.evaluate",
                            "params": {"expression": expr, "returnByValue": True}}))
        while True:
            m = json.loads(ws.recv())
            if m.get("id") == mid[0]:
                return m["result"]["result"].get("value")

    # Read every lit CI cell's DRAWN width (not its model value) plus the lane note,
    # so a step and a walk are distinguishable in the record.
    # Markup-agnostic on purpose: the LIVE page still runs the pre-relayout code
    # (.strip > .cistrip > .cistage), and the same probe has to work after MR 363
    # lands (.wrow > .wtrack > .cistage). Both put the drawn width on `.cibody i`.
    PROBE = """(() => {
      const out = [];
      for (const c of document.querySelectorAll('.cistage.on')) {
        const row = c.closest('.strip, .wrow');
        const job = row?.querySelector('.plabel, .wjob')?.textContent ?? '?';
        const i = c.querySelector('i');
        const w = i.getBoundingClientRect().width;
        const p = c.querySelector('.cibody').getBoundingClientRect().width || 1;
        out.push({job, name: c.querySelector('.ciname')?.textContent,
                  pct: +(100 * w / p).toFixed(2)});
      }
      return JSON.stringify({t: Date.now(), cells: out});
    })()"""

    time.sleep(6)          # let the first /api/host poll land and the lanes draw
    samples = []
    for _ in range(int(sys.argv[1]) if len(sys.argv) > 1 else 60):
        raw = ev(PROBE)
        if raw:
            samples.append(json.loads(raw))
        time.sleep(0.25)

    t0 = samples[0]["t"] if samples else 0
    prev = {}
    moves = 0
    steps = 0
    for s in samples:
        for c in s["cells"]:
            k = (c["job"], c["name"])
            if k in prev:
                d = c["pct"] - prev[k]
                if 0 < d < 4:
                    moves += 1        # a walk: sub-poll advance
                elif d >= 4:
                    steps += 1        # a jump: what the old page did every 5 s
            prev[k] = c["pct"]
        if s["cells"]:
            print(f"+{(s['t']-t0)/1000:5.2f}s  " + "  ".join(
                f"{c['job'][:22]}/{c['name']}={c['pct']:6.2f}%" for c in s["cells"]))
    print(f"\nsamples={len(samples)}  sub-poll advances={moves}  jumps>=4pp={steps}")
finally:
    proc.terminate()
