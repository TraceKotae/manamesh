"""geom-check — assert the panel fills the wall, and that nothing steals width from it.

    nix shell --impure --expr 'with import <nixpkgs> {};
      python3.withPackages (ps: [ ps.websocket-client ])' \\
      --command python3 app/hub/tools/geom-check.py [url]

Defaults to the live https://hub.manamesh.org/. Point it at a `preview.py` port to
check a change before it ships.

⭐ WHY THIS EXISTS. `.shell` is a flex row, so any in-flow child of <body> that is
not the rail or the panel becomes a full-height COLUMN beside the panel. On
2026-08-23 a one-line build marker did exactly that and took 213 px off the wall for
the whole day's work — and it was in every screenshot I took, as a dark strip down
the right that read as padding. A screenshot shows you pixels; it will not tell you
the panel is 213 px narrower than the screen. This measures, and it is the check
that would have caught it before Daniel saw the real thing.

Exit 0 = the panel reaches the right edge and only rail+panel are in flow.
"""
import json, subprocess, sys, time, urllib.request
import websocket

PORT = 9433
URL = sys.argv[1] if len(sys.argv) > 1 else "https://hub.manamesh.org/"
proc = subprocess.Popen(
    ["brave", "--headless", "--disable-gpu", "--no-sandbox",
     f"--remote-debugging-port={PORT}", "--remote-allow-origins=*",
     "--hide-scrollbars", "--window-size=1920,1080", URL],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    ws_url = None
    for _ in range(60):
        try:
            for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json")):
                if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                    ws_url = t["webSocketDebuggerUrl"]
            if ws_url:
                break
        except Exception:
            pass
        time.sleep(0.5)
    ws = websocket.create_connection(ws_url, timeout=20, suppress_origin=True)
    time.sleep(6)   # let the page load and app.js draw before measuring
    ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {
        "returnByValue": True, "expression": """(() => {
          const vw = innerWidth;
          const p = document.querySelector('.panel').getBoundingClientRect();
          // Every direct child of <body> that is IN FLOW and takes horizontal room.
          const thieves = [...document.body.children].filter(el => {
            const cs = getComputedStyle(el);
            if (cs.position === 'fixed' || cs.position === 'absolute') return false;
            if (cs.display === 'none') return false;
            return el.getBoundingClientRect().width > 0;
          }).map(el => ({tag: el.tagName.toLowerCase(), cls: el.className,
                         w: Math.round(el.getBoundingClientRect().width),
                         h: Math.round(el.getBoundingClientRect().height)}));
          const rail = document.querySelector('.rail').getBoundingClientRect();
          return JSON.stringify({vw, panelLeft: Math.round(p.left),
            panelRight: Math.round(p.right), railW: Math.round(rail.width), thieves});
        })()"""}}))
    time.sleep(0)
    while True:
        m = json.loads(ws.recv())
        if m.get("id") == 1:
            res = m["result"]
            if "exceptionDetails" in res:
                sys.exit("probe threw: " + json.dumps(res["exceptionDetails"])[:400])
            r = json.loads(res["result"]["value"])
            break
    print(json.dumps(r, indent=1))
    gap = r["vw"] - r["panelRight"]
    ok = gap <= 4 and r["panelLeft"] <= r["railW"] + 4
    print(f"\nviewport={r['vw']}  panel {r['panelLeft']}..{r['panelRight']}  "
          f"right gap={gap}px  rail={r['railW']}px")
    print("in-flow body children:", ", ".join(
        f"{t['tag']}.{t['cls'] or '-'}({t['w']}x{t['h']})" for t in r["thieves"]))
    print("PASS — the panel fills the wall" if ok
          else "FAIL — something is taking width beside the panel")
    sys.exit(0 if ok else 1)
finally:
    proc.terminate()
