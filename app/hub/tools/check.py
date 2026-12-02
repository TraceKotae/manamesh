#!/usr/bin/env python3
"""check — assert the wall still holds its SHAPE, in the browser the pod serves to.

    python3 app/hub/tools/check.py --fixtures <dir> [--scenario storm] [--chromium PATH]
    # the agenda page's own pass builds its feed itself — any directory will do:
    python3 app/hub/tools/check.py --fixtures <dir> --scenario agenda
    # every scenario that carries assertions, against fixtures captured from the pod:
    for r in host omada estate agenda board; do
      curl -fsS https://hub.manamesh.org/api/$r -o fixtures/$r.json; done
    curl -fsS https://hub.manamesh.org/api/board/closed -o fixtures/board-closed.json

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
import tempfile
import threading
from datetime import date, timedelta
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import preview  # noqa: E402  (same directory, deliberately not a package)


# ---------------------------------------------------------------- the probe

# Injected as an EXTERNAL script (see the module docstring): `script-src 'self'`
# drops inline ones, exactly as the pod does. Keep it dependency-free — it runs in
# the same page as app.js and must not disturb it.
PROBE_JS = r"""
// ── rows the zone MOVES ([[hub-oai-two-answers-one-turn]]) ──────────────────────────
// Watched from the probe's first moment, which is before the first render: this script runs
// right after app.js, whose first fetch has not answered yet. A row put back where it already
// stood is removed and added again in one batch, and a moved node restarts its animations — so
// every such node is counted, across the page's own 1 s re-renders of one payload. A row that
// arrives is only added, one that leaves only removed: neither is a move.
const zoneMoves = [];
new MutationObserver((recs) => {
  const gone = new Set(recs.flatMap((r) => [...r.removedNodes]));
  for (const r of recs) {
    for (const n of r.addedNodes) {
      if (gone.has(n)) zoneMoves.push(n.querySelector?.(".wjob")?.textContent ?? "?");
    }
  }
}).observe(document.getElementById("work"), { childList: true });
// ...and what the page says of a key it was handed twice (syncList names each once).
const dupNotes = [];
const warnAsIs = console.warn.bind(console);
console.warn = (...args) => {
  if (String(args[0]).includes("two rows under one key")) dupNotes.push(args.map(String).join(" "));
  warnAsIs(...args);
};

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
  if (!c) return { exists: false };
  // A word that does not fit is cut with an ellipsis, and the tile's last words are what
  // say it is a control: measured, never estimated from a character count.
  const cut = (el) => !!el && el.scrollWidth > el.clientWidth + 1;
  const tall = (el) => !!el && el.scrollHeight > el.clientHeight + 1;
  const val = c.querySelector(".chipval"), note = c.querySelector(".chipnote");
  const rest = document.querySelector('.chip[data-key="estate"]');
  // How much of the note's own box its first sixteen characters — `tap for the menu` — take:
  // what an ellipsis eats is the end, so these are whole exactly when they fit.
  let hintW = null;
  const words = note?.querySelector("[data-txt]") ?? note;
  const text = [...(words?.childNodes ?? [])].find((n) => n.nodeType === 3 && n.length >= 16);
  if (text) {
    const range = document.createRange();
    range.setStart(text, 0);
    range.setEnd(text, 16);
    hintW = Math.ceil(range.getBoundingClientRect().width);
  }
  return { exists: true, cls: c.className, tap: c.classList.contains("tap"),
           role: c.getAttribute("role"),
           age: c.querySelector(".chipage")?.textContent ?? "",
           val: val?.textContent ?? "", note: note?.textContent ?? "",
           valCut: cut(val), noteCut: cut(note) || tall(note),
           hintW, noteW: note ? note.clientWidth : null,
           w: Math.round(c.getBoundingClientRect().width),
           restW: rest ? Math.round(rest.getBoundingClientRect().width) : null,
           nowMs: Date.now() };
};
// The press's menu, as the page drew it: every word a row holds. The page builds the sheet
// at the first tap on the tile, so before that there is none.
const menuState = () => {
  const s = document.getElementById("press-sheet");
  if (!s) return { exists: false, open: false, sub: "", rows: [] };
  const text = (el, sel) => el.querySelector(sel)?.textContent ?? "";
  return { exists: true, open: !s.classList.contains("hidden"), sub: text(s, ".pmsub"),
           rows: [...s.querySelectorAll(".pmrow")].map((row) => ({
             part: Number(row.dataset.part), cls: row.className, disabled: row.disabled,
             name: text(row, ".pmname"), does: text(row, ".pmdoes"), acts: text(row, ".pmacts"),
             last: text(row, ".pmlast"), state: text(row, ".pmstate") })) };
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
      par: c.classList.contains("par"),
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
  // A print's next camera still fades in over the last (app.js paintStill, `.in`) — read off a
  // scratch frame, since a picture changing is a moment no static page holds.
  const pic = document.createElement("span");
  pic.className = "wstillpic";
  const img = document.createElement("img");
  img.className = "in";
  pic.appendChild(img);
  document.body.appendChild(pic);
  out.stillIn = getComputedStyle(img).animationName;
  pic.remove();
  return out;
}

// ⭐ The text roll is WAAPI, so it never appears in `animation-name` and armed()
// above is structurally blind to it. It is also an EVENT rather than a resting rule,
// so no static dump can catch it. The probe therefore FIRES it on scratch elements
// and asks the same deterministic question armed() asks of the stylesheet — is the
// mechanism declared — by counting animations carrying setText's own tag.
//
// Three cases, because two of them are the ones that break quietly: a string that did
// NOT change must animate nothing (or the 1 Hz view clock turns every label into a
// permanent loop), and a ticker that opted out must still LAND its text (or the
// panel goes silently stale wherever the opt-out was applied).
function roll() {
  if (typeof setText !== "function") return { no: "setText" };
  const mk = (txt) => {
    const el = document.createElement("span");
    if (txt) el.textContent = txt;
    document.body.appendChild(el);
    return el;
  };
  const tagged = (el) => el.getAnimations().filter((a) => a.id === "txtroll").length;
  const a = mk("before"), b = mk("before"), c = mk(), d = mk("before");
  setText(a, "before");   // the 1 Hz case: the data did not move
  setText(b, "after");    // a real delta on a settled element
  setText(c, "hello");    // an ENTRANCE: an empty element arriving
  // ⭐ Two changes back to back — a countdown. The first is an entrance and earns its
  // gesture; the second must go quiet and simply update. "Animate on enter, then just
  // update" (Daniel, 2026-08-23).
  setText(d, "one");
  const churnFirst = tagged(d);
  setText(d, "two");
  const out = {
    same: tagged(a), changed: tagged(b), entrance: tagged(c),
    churnFirst, churnSecond: tagged(d), churnText: d.textContent,
    target: b.dataset.txt,        // recorded even while the DOM still shows the old
    shown: b.textContent,         // mid-roll under motion; already landed without it
  };
  a.remove(); b.remove(); c.remove(); d.remove();
  // ⭐ Self-maintaining: setText stamps `data-txt` on everything it owns, so this
  // finds the call sites without anyone maintaining a list. `transform` is inert on a
  // non-replaced INLINE box, so a rolled element left inline plays its opacity and
  // silently drops its travel — half an animation, indistinguishable from a whole one
  // unless you measure. Three were inline when the sweep landed.
  out.inline = [...document.querySelectorAll("[data-txt]")]
    .filter((el) => getComputedStyle(el).display === "inline")
    .map((el) => el.id || el.className || el.tagName);
  return out;
}

// The spawn sequence, asked the same way as the roll: fire it on a scratch row and
// read the declared timings back out. What matters is not that it moves — a DOM dump
// cannot answer that — but that the ORDER is what it claims: the frame and the ground
// on the row, structure before strings, and a stagger that is bounded rather than
// growing with the child count.
function spawn() {
  if (typeof spawnIn !== "function") return { no: "spawnIn" };
  const MS = 1000;
  const tag = (el) => el.getAnimations().filter((a) => a.id === "rowspawn");
  const delay = (el) => { const a = tag(el)[0]; return a ? a.effect.getTiming().delay : -1; };

  const mkRow = (framed) => {
    const el = document.createElement("div");
    // CSSOM, not a style="" attribute: the pod sends `script-src 'self'` AND
    // `style-src 'self'`, so a parsed inline style is DROPPED and this row would come
    // back frameless — silently testing the same branch twice.
    if (framed) el.style.background = "rgb(20, 20, 20)";
    el.innerHTML = '<svg class="rlink"></svg><span class="node"></span>'
                 + '<span data-txt="a">a</span><span data-txt="b">b</span>';
    document.body.appendChild(el);
    spawnIn(el, MS);
    return el;
  };
  // What a keyframe list actually animates, so "the rail DRAWS" is a checked claim
  // rather than a comment. A link that quietly fell back to the fade would still be
  // armed, still count as one animation, and still look wrong.
  const props = (el) => {
    const a = tag(el)[0];
    if (!a) return "NONE";
    return a.effect.getKeyframes()
      .map((k) => k.transform ?? k.opacity ?? "?").join(" -> ");
  };

  // ⭐ Both branches, because a frameless row is the CI lane and a framed one is the
  // tile, and they take different paths through spawnIn. A clip sweep across a row
  // with nothing to draw is dead air, so the frameless row must NOT declare one — and
  // must start its content almost immediately instead of waiting out a phase that
  // paints nothing.
  const bare = mkRow(false);
  const out = {
    frame: tag(bare).length,
    struct: delay(bare.querySelector(".node")),
    texts: [...bare.querySelectorAll("[data-txt]")].map(delay),
    kidsArmed: [...bare.querySelectorAll("*")].every((k) => tag(k).length === 1),
    rail: props(bare.querySelector(".rlink")),
    node: props(bare.querySelector(".node")),
  };
  bare.remove();

  const tile = mkRow(true);
  out.tileFrame = tag(tile).length;               // clip sweep + ground blend = 2
  out.tileStruct = delay(tile.querySelector(".node"));
  tile.remove();

  // ⭐ The bound. A wide lane can carry a dozen stations and their names; if the
  // stagger simply multiplied out, a spawn would run long past the poll that made it.
  const wide = document.createElement("div");
  wide.innerHTML = Array.from({ length: 40 }, (_, i) =>
    `<span data-txt="${i}">${i}</span>`).join("");
  document.body.appendChild(wide);
  spawnIn(wide, MS);
  out.widest = Math.max(...[...wide.querySelectorAll("*")].map(delay));
  // ⭐ When does the LAST thing in the sequence finish? The queue hands each area a slot
  // of exactly its pace and starts the next when that expires, so a sequence ending even
  // slightly past its pace puts two areas on screen at once.
  out.lastEnd = Math.max(...[...wide.querySelectorAll("*")].map((k) => {
    const a = tag(k)[0];
    if (!a) return 0;
    const t = a.effect.getTiming();
    return (t.delay || 0) + (t.duration || 0);
  }));
  out.pace = MS;
  wide.remove();
  return out;
}

// The folding areas, and how long each of their beats actually lasts. A tall box that
// folds at a small box's speed is a snap however correct the mechanism is — the press
// band was 374 px collapsing in 0.5 s — and a fade that finishes long before the fold
// empties the box before it moves.
function folds() {
  const out = {};
  for (const sel of [".zone", ".pane", ".pressband"]) {
    const el = document.querySelector(sel);
    if (!el) { out[sel] = null; continue; }
    const cs = getComputedStyle(el);
    const props = cs.transitionProperty.split(",").map((s) => s.trim());
    const durs = cs.transitionDuration.split(",").map((s) => parseFloat(s));
    const of = (p) => durs[props.indexOf(p)] ?? -1;
    out[sel] = { h: of("height"), o: of("opacity"),
                 px: Math.round(el.getBoundingClientRect().height) };
  }
  return out;
}

// The gesture queue. Three properties, and the first is the one that decides whether a
// queue is safe to have at all: an element already on screen must update the instant its
// data does, no matter what is animating elsewhere. Daniel named it before it was built —
// "once something has rendered updates to content should not depend on other boxes
// spawning or despawning" — and a regression there would be invisible until the wall was
// quietly showing a stale number behind a long spawn.
function queue() {
  if (typeof queueGesture !== "function") return { no: "queueGesture" };
  const boxes = ["shelf", "work", "pressband"]
    .map((id) => document.getElementById(id)).filter(Boolean);
  if (boxes.length < 2) return { no: "boxes" };

  const before = gestures.length;
  // Enqueued in a deliberately WRONG order, so the document-order sort has to do work.
  for (const b of [...boxes].reverse()) {
    queueGesture({ box: b, ms: 400, hold: [], run: () => {} });
  }
  const out = {
    queued: gestures.length - before,
    // ⭐ Nothing may have run yet: the drain is deferred to a microtask so one render
    // tick's worth of areas can all arrive before anything is sorted.
    ranSynchronously: gestures.length - before !== boxes.length,
  };

  // ⭐ An UPDATE, while that queue is full. It must land immediately.
  const t = document.querySelector("[data-txt]");
  if (t) {
    setText(t, "QUEUEPROBE");
    out.updateLanded = t.dataset.txt === "QUEUEPROBE";
  } else {
    out.updateLanded = "no [data-txt]";
  }
  // ⭐ The stalled path: a job that has waited past the cap plays with NO gesture rather
  // than waiting longer. A queue that can stall is a way to hide content forever.
  let gotMs = null;
  queueGesture({ box: boxes[0], ms: 400, hold: [],
                 run: (ms) => { gotMs = ms; } });
  gestures[gestures.length - 1].at = -1e9;   // pretend it has waited since the epoch
  out.stalledPending = gotMs === null;

  // ⭐ THE DUPLICATE-JOB BUG. setArea used to compare against the DOM class, which does
  // not change until its queued job runs — so every 1 Hz render during the wait enqueued
  // another job for the same transition, and they ran in sequence each cancelling the
  // last. Daniel saw the press band "spawn multiple times... before at some point after
  // like 5 cancels actually spawning fully". Five cancels is five seconds of queue wait.
  const band = document.getElementById("pressband");
  if (band && typeof setArea === "function") {
    // The press band only takes the queued path once its AREA has arrived; force that,
    // or this measures the class-toggle shortcut instead of the branch that broke.
    const zone = document.getElementById("zone");
    if (zone) arrived.add(zone);
    arrived.add(band);
    // Clear any intent the live page already has for this box, or the first ask below
    // matches it and returns early — measuring nothing.
    if (typeof areaWanted !== "undefined") areaWanted.delete(band);
    const want = band.classList.contains("hidden");
    const base = gestures.length;
    setArea(band, want, 400);
    out.firstAsk = gestures.length - base;
    setArea(band, want, 400);      // same target again, while the first is still queued
    out.secondAsk = gestures.length - base;
    gestures.length = base;
    if (typeof areaWanted !== "undefined") areaWanted.delete(band);
  }
  gestures.length = before;                  // leave the real queue as we found it
  return out;
}

// The AREAS — the queue's unit, and the thing the first cut got wrong. Two structural
// facts, both of which were false in the broken version and both of which are invisible
// on a healthy screenshot: every list must sit inside exactly one area, and no area may
// nest inside another. A list outside every area never gets an entrance (it pops); a
// nested area gets TWO entrances for one box, which is how `#pressband` inside `#zone`
// produced an empty frame that filled in slowly.
function areas() {
  const SEL = "#band, #spine, #pressband, #zone, #pane-att, #shelf, #pane-mine, #pane-next";
  const found = [...document.querySelectorAll(SEL)];
  const LISTS = ["spinegroups", "work", "shelf", "attlist", "minelist", "nextlist",
                 "p-ladder"];
  const orphans = [];
  const homes = {};
  for (const id of LISTS) {
    const el = document.getElementById(id);
    if (!el) continue;
    const a = el.closest(SEL);
    if (!a) orphans.push(id); else homes[id] = a.id;
  }
  return {
    ids: found.map((a) => a.id),
    // ⭐ The coupling that would gut the tail of the build in silence: a job waiting
    // past QUEUE_WAIT_MAX plays with NO gesture, and the LAST area starts
    // (areaCount - 1) * AREA_MS into the build. If the cap is under that, every area
    // below the first few simply appears while the top of the page performs.
    areaMs: typeof AREA_MS !== "undefined" ? AREA_MS : -1,
    waitMax: typeof QUEUE_WAIT_MAX !== "undefined" ? QUEUE_WAIT_MAX : -1,
    budget: typeof QUEUE_BUDGET !== "undefined" ? QUEUE_BUDGET : -1,
    lastStartsAt: found.length ? (found.length - 1) * (typeof AREA_MS !== "undefined" ? AREA_MS : 0) : 0,
    // An area inside another area — the nesting that made one box two jobs.
    nested: found.filter((a) => a.parentElement && a.parentElement.closest(SEL))
                 .map((a) => a.id),
    orphanLists: orphans,
    homes,
  };
}

// ⭐ THE COLLAPSED LIFECYCLE, forced on purpose. Half the gate's stages are shorter
// than the 5 s poll, so `wait -> done` inside one frame is the wall's MOST COMMON event —
// the station never had a running beat and the choreography degrades to ignite+resolve as
// one gesture. The rule it must not break: it may not INVENT a sustain phase that did not
// happen. A spinner shown for work already finished is the panel lying to look busy.
//
// Named sad path, and the estate's rule is that one which has never executed is unshipped
// code. So this drives it: a node is taken from `wait` straight to `ok` in a single step
// and the resolve is read back off it.
function collapsed() {
  const proto = document.querySelector(".node");
  if (!proto) return { no: "node" };
  const el = proto.cloneNode(true);
  el.removeAttribute("data-indet");
  el.dataset.st = "wait";
  proto.parentElement.appendChild(el);
  const anim = (sel) => getComputedStyle(el.querySelector(sel)).animationName;
  const waitOrbit = anim(".n-arc");
  el.dataset.st = "ok";                       // the whole life in one frame
  const out = {
    waitOrbit,
    arcAfter: anim(".n-arc"),
    disc: anim(".n-disc"),
    tick: anim(".n-tick"),
    discOpacity: Number(getComputedStyle(el.querySelector(".n-disc")).opacity),
    tickOpacity: Number(getComputedStyle(el.querySelector(".n-tick")).opacity),
  };
  el.remove();
  return out;
}

// A print lane, read the way the eye reads it: does its name start where the track does and
// run uncut, does the bar span the track, how full is it, and what do the figures say. The bar
// is exact under reduced motion — setLoad writes the truth straight to the style.
function printOf(r) {
  const job = r.querySelector(".wjob"), bar = r.querySelector(".wbar");
  const fill = bar?.querySelector("i"), figs = r.querySelector(".gvitals");
  const left = r.querySelector(".wleft .gval");
  const x = (el) => (el ? Math.round(el.getBoundingClientRect().x) : null);
  return {
    jobX: x(job), barX: x(bar),
    jobCut: job ? job.scrollWidth > job.clientWidth : null,
    figsRight: figs ? Math.round(figs.getBoundingClientRect().right) : null,
    barPct: bar && fill && bar.clientWidth
      ? Math.round((100 * fill.getBoundingClientRect().width) / bar.clientWidth) : null,
    pct: r.querySelector(".wpct .gval")?.textContent ?? null,
    left: left ? (left.dataset.txt ?? left.textContent) : null,
    // The camera still at the row's right ([[printer-camera-on-wall]]): where its frame stands,
    // the picture it shows — loaded, not waiting — and what its caption says.
    still: (() => {
      const fig = r.querySelector(":scope > .wstill");
      if (!fig) return null;
      const box = fig.querySelector(".wstillpic").getBoundingClientRect();
      const img = [...fig.querySelectorAll(".wstillpic > img")].pop() ?? null;
      const cap = fig.querySelector(".wstillcap");
      // The way to the camera live ([[printer-camera-live-view]]): where it goes, and whether it
      // lies over the whole frame, picture and caption.
      const go = fig.querySelector(":scope > .wstillgo");
      const fb = fig.getBoundingClientRect(), gb = go?.getBoundingClientRect();
      return { x: Math.round(box.x), right: Math.round(box.right), w: Math.round(box.width),
               h: Math.round(box.height), none: fig.classList.contains("none"),
               frame: getComputedStyle(fig.querySelector(".wstillpic")).borderTopColor,
               src: img ? img.getAttribute("src") : null,
               loaded: img ? img.complete && img.naturalWidth > 0 && !img.classList.contains("pending") : false,
               cap: cap ? (cap.dataset.txt ?? cap.textContent) : null,
               go: go ? go.getAttribute("href") : null,
               goCovers: gb ? Math.abs(gb.x - fb.x) <= 1 && Math.abs(gb.y - fb.y) <= 1
                 && Math.abs(gb.width - fb.width) <= 1 && Math.abs(gb.height - fb.height) <= 1 : false };
    })(),
  };
}

function nodes() {
  const lanes = [...document.querySelectorAll(".wrow .wtrack")]
    .filter((t) => t.querySelector(".cistage")).map((t) => walk(t, ".cistage"));
  // Per ROW, not per track: the row's class decides the lane's register (queued
  // thins, parked keeps shape), so the assertion needs the class beside the cells.
  const rows = [...document.querySelectorAll(".wrow")].map((r) => {
    const cells = [...r.querySelectorAll(".cistage")];
    return {
      cls: r.className, job: r.querySelector(".wjob")?.textContent ?? "",
      // ⭐ The contract's two load-bearing reads (ADR-0081). `host` because a lane
      // that does not name its box answers half the question, and it is the field a
      // regression would silently replace with the relaying host's name. The arc
      // offsets because REDUCED MOTION makes them deterministic — setArc writes
      // `100 - fill` and takes no transition branch — so "did it fill, and did it
      // stop where the law says" is an exact question here and a flaky one anywhere
      // else. `indet` is the same question for the no-numerator case, asked as
      // existence: the attribute is there or it is not.
      host: r.querySelector(".whost")?.textContent ?? "",
      note: r.querySelector(".wnote")?.textContent ?? "",
      // Each station's name and resolved mark: a lap is a statement about WHICH stations
      // passed and which failed ([[hub-finished-lap]]), so the row carries both.
      names: cells.map((c) => (c.querySelector(".ciname")?.textContent ?? "").trim()),
      // Parallel work claims no rail (ADR-0081's `par`): the backups' stations are drawn so.
      par: cells.map((c) => c.classList.contains("par")),
      st: cells.map((c) => c.querySelector(".node")?.dataset.st ?? null),
      indet: cells.map((c) => c.querySelector(".node").hasAttribute("data-indet")),
      arcs: cells.map((c) => Math.round(
        parseFloat(getComputedStyle(c.querySelector(".n-arc")).strokeDashoffset))),
      // Each tick's hue, as drawn: the disc's resting fill — green, or the warn register's for
      // a stage done not as it should ([[hub-oai-listening-stage]]).
      disc: cells.map((c) => getComputedStyle(c.querySelector(".n-disc")).fill),
      d: cells.length ? Math.round(cells[0].querySelector(".node").getBoundingClientRect().width) : null,
      namesShown: cells.length
        ? cells.every((c) => getComputedStyle(c.querySelector(".ciname")).display !== "none")
        : null,
      walked: cells.some((c) => c.classList.contains("done")),
      // The print face ([[printer-lane-room]]): every row's track box, so a print's can be
      // held to the x every lane's track starts and ends at, and a print's own reading.
      track: (() => {
        const t = r.querySelector(".wtrack")?.getBoundingClientRect();
        return t ? { x: Math.round(t.x), right: Math.round(t.right) } : null;
      })(),
      print: r.classList.contains("print") ? printOf(r) : null,
    };
  });
  const band = document.getElementById("pressband");
  const lad = document.getElementById("p-ladder");
  // The two tick hues as the stylesheet declares them, resolved the way a fill is: a check
  // holds a disc to the variable, never to a colour copied here.
  const hue = (v) => {
    const probe = document.createElement("i");
    probe.style.color = `var(${v})`;
    document.body.appendChild(probe);
    const got = getComputedStyle(probe).color;
    probe.remove();
    return got;
  };
  return {
    lanes, rows, hues: { warn: hue("--warn"), ok: hue("--ok-rest") },
    // The zone header, read as text: "N running · M done" keeps a lap out of the count
    // of running work ([[hub-finished-lap]]).
    count: document.getElementById("zone-count")?.textContent ?? "",
    // The hot-and-empty note: a hot box whose board claims nothing says so in words.
    blind: document.querySelector("#zone .blind")?.textContent ?? "",
    // Read on its own, not inferred from `ladder`: "is the band open" is the whole
    // question in the phantom-press scenario, and a null ladder could also mean the
    // element went missing.
    bandHidden: band.classList.contains("hidden"),
    ladder: lad && !band.classList.contains("hidden") ? walk(lad, ".pstage") : null,
    // The band's words go through setText, so the latest value is `dataset.txt` — mid-roll
    // the DOM still holds the old string.
    band: band.classList.contains("hidden") ? null : (() => {
      const said = (el) => (el ? (el.dataset.txt ?? el.textContent) : "");
      const id = (x) => said(document.getElementById(x));
      const cutOff = (el) => !!el && el.scrollWidth > el.clientWidth;
      return {
        away: band.classList.contains("away"),
        overdue: band.classList.contains("overdue"),
        blind: said(band.querySelector(".pblind")),
        verdict: band.dataset.verdict ?? null,
        what: id("p-what"), station: id("p-station"), elapsed: id("p-elapsed"),
        update: id("p-update"), now: id("p-now"), next: id("p-next"),
        note: id("p-note"), noteK: id("p-note-k"),
        noteShown: !document.getElementById("p-note")?.classList.contains("hidden"),
        // The update's three products: each tooth's state, its words, and its height.
        teeth: [...band.querySelectorAll("#p-parts .ppart")].map((el) => ({
          st: ["ok", "on", "bad", "todo"].find((c) => el.classList.contains(c)) ?? "",
          word: said(el.querySelector(".ppword")), when: said(el.querySelector(".ppwhen")),
          whenCut: cutOff(el.querySelector(".ppwhen")),
          wordY: Math.round(el.querySelector(".ppword").getBoundingClientRect().top),
          h: Math.round(el.querySelector(".pptooth").getBoundingClientRect().height),
        })),
        // Each span's label as the stylesheet draws it, and the one line under each station.
        spans: [...lad.querySelectorAll(".pstage.newphase")].map((el) => el.dataset.ph ?? ""),
        facts: [...lad.querySelectorAll(".pstage")].map((el) => ({
          name: said(el.querySelector(".pname")), fact: said(el.querySelector(".pfact")),
          cut: cutOff(el.querySelector(".pfact")), nameCut: cutOff(el.querySelector(".pname")),
          box: el.classList.contains("box"),
          y: Math.round(el.querySelector(".pfact").getBoundingClientRect().top
                        - lad.getBoundingClientRect().top),
        })),
        h: Math.round(band.getBoundingClientRect().height),
        nowMs: Date.now(),
      };
    })(),
    offline: !document.getElementById("offline").classList.contains("hidden"),
    att: [...document.querySelectorAll("#attlist .minerow")].map((row) => row.textContent),
    armed: armed(),
  };
}

// The card area ([[gpu-work-on-the-wall]]): its two readings beside the bar and the queue line.
// Reduced motion makes the readings exact (tweenReading writes the value straight through), so
// "is the number there" and "is it graded" are deterministic questions here.
function gpuState() {
  const sec = document.getElementById("gpu");
  if (!sec) return null;
  const val = (id) => document.getElementById(id)?.querySelector(".gval")?.textContent ?? null;
  const rect = (el) => el ? el.getBoundingClientRect() : null;
  const row = rect(sec.querySelector(".grow")), bar = rect(document.getElementById("gpu-bar"));
  const vit = rect(sec.querySelector(".gvitals"));
  const q = document.getElementById("gpu-queue");
  return {
    hidden: sec.classList.contains("hidden"),
    temp: val("gpu-temp"), busy: val("gpu-busy"),
    tempCls: document.getElementById("gpu-temp")?.className ?? "",
    busyCls: document.getElementById("gpu-busy")?.className ?? "",
    queue: q ? (q.dataset.txt ?? q.textContent) : null,
    queueHidden: q ? q.classList.contains("hidden") : null,
    rowW: row ? Math.round(row.width) : 0, rowRight: row ? Math.round(row.right) : 0,
    barW: bar ? Math.round(bar.width) : 0,
    barMid: bar ? Math.round(bar.top + bar.height / 2) : 0,
    vitMid: vit ? Math.round(vit.top + vit.height / 2) : 0,
    vitRight: vit ? Math.round(vit.right) : 0,
    release: releaseState(),
  };
}

// The area's one control ([[imagegen-wall-release]]). Its labels go through setText, so the
// latest value is `dataset.txt` — mid-roll the DOM still holds the old string.
function releaseState() {
  const b = document.getElementById("gpu-release");
  if (!b) return null;
  const txt = (sel) => { const e = b.querySelector(sel); return e ? (e.dataset.txt ?? e.textContent) : null; };
  return { hidden: b.classList.contains("hidden"), val: txt(".gactval"), note: txt(".gactnote"),
           cls: b.className, disabled: b.disabled };
}

const measure = () => ({
  zoneMoves: zoneMoves.slice(), dupNotes: dupNotes.slice(),
  viewport: { w: innerWidth, h: innerHeight },
  band: box(".band"), now: box(".now"), clock: box(".clock"), minute: box(".now .minute"),
  dialsets: box(".dialsets"), setLine: box("#set-internet"), setMsa2: box("#set-msa2"),
  dialsLine: box("#dials-internet"), dialsMsa2: box("#dials-msa2"),
  spine: box(".spine"), spinerow: box(".spinerow"), spinegroups: box("#spinegroups"),
  verdict: box("#spine-verdict"), teeth: box("#spinegroups .teeth"),
  verdictText: document.getElementById("spine-verdict")?.textContent ?? "",
  verdictBad: document.getElementById("spine-verdict")?.classList.contains("bad") ?? null,
  // The spine's own age line, which says why the spine is stale when the estate's read failed:
  // through setText, so the settled value is `dataset.txt`.
  estateAge: (() => {
    const el = document.getElementById("estate-age");
    return el ? (el.dataset.txt ?? el.textContent) : null;
  })(),
  estateAgeBad: document.getElementById("estate-age")?.classList.contains("bad") ?? null,
  spineStale: document.getElementById("spine")?.classList.contains("stale") ?? null,
  // Whether the page took itself for the wall (wall.js's marker), and when it loaded, in
  // seconds on the epoch as a station's `since` is.
  isWall: typeof hubWall === "object" ? hubWall.isWall() : null,
  pageLoadedS: performance.timeOrigin / 1000,
  chip: chipState(),
  nodes: nodes(),
  roll: roll(),
  spawn: spawn(),
  folds: folds(),
  queue: queue(),
  areas: areas(),
  collapsed: collapsed(),
  gpu: gpuState(),
  panes: {
    rowDisplay: getComputedStyle(document.querySelector(".panerow")).display,
    mineHidden: document.getElementById("pane-mine").classList.contains("hidden"),
    nextHidden: document.getElementById("pane-next").classList.contains("hidden"),
    mineW: Math.round(document.getElementById("pane-mine").getBoundingClientRect().width),
    nextW: Math.round(document.getElementById("pane-next").getBoundingClientRect().width),
    // What expected load ANNOUNCES, row by row ([[expected-load-shows-load]]). Which rows
    // are in it is the pane's whole contract, and `nextHidden` cannot tell a pane holding
    // the right three from one holding the wrong three. Through setText, so the settled
    // value is `dataset.txt`.
    next: [...document.querySelectorAll("#nextlist .jobrow")].map((el) => {
      const txt = (sel) => { const e = el.querySelector(sel); return e ? (e.dataset.txt ?? e.textContent) : ""; };
      return { what: txt(".what"), impact: txt(".impact"), raw: el.classList.contains("raw") };
    }),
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

const tapMode = new URLSearchParams(location.search).get("tap");
// How long the page runs before it is measured. Most questions are about the first answer; the
// band's blind window is about what time does to it (WAIT_MS).
const waitMs = Number(new URLSearchParams(location.search).get("wait")) || 2600;

setTimeout(() => {
  const out = measure();
  out.paneStates = paneStates();
  if (tapMode === "release") {
    // The same two-tap on the gpu area's button. The harness has no write route, so the POST
    // is refused and the REFUSAL branch renders — the one a human never fires on purpose.
    const b = document.getElementById("gpu-release");
    out.releaseTaps = [{ when: "resting", ...releaseState() }];
    b.click();
    setTimeout(() => {
      out.releaseTaps.push({ when: "armed", ...releaseState() });
      b.click();
      setTimeout(() => {
        out.releaseTaps.push({ when: "fired", ...releaseState() });
        emit(out);
      }, 1200);
    }, 250);
    return;
  }
  if (!["menu", "menulapse", "menuidle", "menustage"].includes(tapMode)) { emit(out); return; }
  // The press's menu, driven for real. ONE tap on the tile opens it. A row that would not
  // start takes no tap. The first tap on a row that would start arms it; the second asks the
  // part, and the harness answers as the scenario says — started, the part's own no, a fault,
  // or its plain 501. Then the menu is closed. Each step is logged as the page drew it.
  const chip = document.querySelector('.chip[data-key="update"]');
  const row = (n) => document.querySelector(`#press-sheet .pmrow[data-part="${n}"]`);
  const log = (when) => out.menuTaps.push({ when, nowMs: Date.now(), chip: chipState(), menu: menuState() });
  out.menuTaps = [];
  log("resting");
  chip.click();
  setTimeout(() => {
    log("open");
    if (tapMode === "menuidle") {
      // Nobody touches it: it closes itself, as the off sheet's question does.
      setTimeout(() => { log("idle"); emit(out); }, 31000);
      return;
    }
    // The row this pass starts: part 2's in the scene where the roster lets it walk whole,
    // part 1's in every other.
    const go = tapMode === "menustage" ? 2 : 1;
    if (go !== 2) row(2)?.click();  // would not start: a tap here must arm nothing
    // ...and not through a row the page failed to disable either: two taps on part 3 with
    // its button forced open. The entry decides, so nothing is armed and nothing is asked.
    const three = row(3);
    // (Forced open before EACH tap: the page disables the row again at every paint.)
    if (three) { three.disabled = false; three.click(); three.disabled = false; three.click(); }
    log("off-row");
    row(go)?.click();
    setTimeout(() => {
      log("armed");
      if (tapMode === "menulapse") {
        // The five seconds run out untouched: the row lets go, and nothing was asked.
        setTimeout(() => { log("lapsed"); emit(out); }, 5600);
        return;
      }
      row(go)?.click();
      setTimeout(() => {
        log("fired");
        document.getElementById("press-close")?.click();
        log("closed");
        emit(out);
      }, 1200);
    }, 250);
  }, 250);
}, waitMs);
"""


BOARD_PROBE_JS = r"""
// Served as /_board.js beside an in-memory copy of board.html. External, because the
// container sends `script-src 'self'` and an inline probe is dropped outright.
const out = { ok: true };
const emit = (o) => { document.getElementById("CHECK").textContent = "CHECK " + JSON.stringify(o); };
const cs = (el, p) => getComputedStyle(el).getPropertyValue(p);

function readBoard() {
  const o = {};
  o.hidden = { board: document.getElementById("board-area").classList.contains("hidden"),
               reader: document.getElementById("reader-area").classList.contains("hidden") };
  o.age = document.getElementById("board-age").textContent.trim();
  o.ageBad = document.getElementById("board-age").classList.contains("bad");
  o.src = document.getElementById("srcline").textContent.trim();
  o.srcBad = document.getElementById("srcline").classList.contains("bad");
  o.flight = document.getElementById("flight-read").textContent.trim();
  o.arcs = document.querySelectorAll("#arcs .barc").length;
  o.tracks = document.querySelectorAll("#arcs .bwalk").length;

  // The walk's holes. A link is `.walked` only when BOTH its endpoints say so; the
  // whole point is that a done · planned · done arc draws no green at all.
  o.links = [...document.querySelectorAll("#arcs .bwalk")].map((w) => {
    const cells = [...w.children];
    return cells.map((c, i) => ({
      st: c.querySelector(".node")?.dataset.st ?? null,
      prev: i ? cells[i - 1].querySelector(".node")?.dataset.st ?? null : null,
      walked: c.classList.contains("walked"),
      nolink: c.classList.contains("nolink"),
      // The rendered width of the done overlay: `scaleX(0)` vs `scaleX(1)` is the
      // only thing that separates a traversed link from an untraversed one, and it
      // lives in a transform, which a class name alone would not prove.
      doneScale: cs(c.querySelector(".rl-done"), "transform"),
    }));
  });

  // ⭐ A QUEUED ROW DRAWS NO MARK. Measured as a ratio, not a count: the assertion
  // must survive the board changing under it.
  const rows = [...document.querySelectorAll(".qlist .qrow")];
  o.rows = rows.length;
  o.rowsWithNode = rows.filter((r) => r.querySelector(".node")).length;
  o.nodeStates = {};
  for (const n of document.querySelectorAll(".node")) {
    o.nodeStates[n.dataset.st] = (o.nodeStates[n.dataset.st] ?? 0) + 1;
  }
  // Nothing may run off the panel: the track's end stations hang half a node past it. Only what is
  // drawn: a page opened on the plan view holds the board undrawn, and an undrawn box sits at x 0.
  const panel = document.querySelector(".panel").getBoundingClientRect();
  o.overflow = [...document.querySelectorAll("#arcs .cistage .node, .qrow")]
    .map((e) => e.getBoundingClientRect())
    .filter((b) => (b.width || b.height) && (b.right > panel.right + 1 || b.left < panel.left - 1))
    .length;
  o.docOverflow = document.documentElement.scrollWidth > window.innerWidth + 1;

  // ⭐ What can start comes first ([[board-ready-first]]). Every list as the page drew it, in
  // order — each row's slug and depth, whether it is drawn as waiting and the line beside it —
  // and the arcs with the legends where each later group starts. The assertions hold them
  // against the payload, which alone says what waits.
  const item = (e) => e.matches(".qrow")
    ? { slug: e.querySelector(".qslug")?.textContent ?? null,
        depth: Number((/\bd(\d)\b/.exec(e.className) ?? [0, 0])[1]),
        waits: e.classList.contains("waits"),
        line: e.querySelector(".qblock")?.textContent ?? null }
    : { slug: e.querySelector(":scope > .archead .arcname")?.textContent ?? null, depth: 0,
        arc: true, waits: e.classList.contains("waits"),
        line: e.querySelector(":scope > .arcwait")?.textContent ?? null };
  o.lists = [...document.querySelectorAll(".qlist, .arckids")].map((l) => ({
    where: l.id || `under ${l.closest(".barc")?.querySelector(":scope > .archead .arcname")?.textContent}`,
    items: [...l.children].filter((e) => e.matches(".qrow, .barc")).map(item),
  }));
  o.arcList = [...document.getElementById("arcs").children].map((e) => (e.matches(".btier")
    ? { label: (e.firstChild?.textContent ?? "").trim(),
        count: e.querySelector(".count")?.textContent ?? null }
    : item(e)));
  // Keyed by the label's own word: the open tile's label carries its trend after it.
  o.tallies = Object.fromEntries([...document.querySelectorAll(".band .tally")].map((t) =>
    [t.querySelector(".tallyl")?.firstChild?.textContent.trim(),
     t.querySelector(".tallyn")?.textContent.trim()]));
  o.nextUp = document.getElementById("flight-next").textContent.trim();
  o.flightFree = document.getElementById("flight-read").classList.contains("free");
  // How a waiting row and arc LOOK beside ones that can start, read off the computed style: a
  // dropped rule leaves the class in place and the row looking like any other, which no class
  // assertion can see. `--dim` itself is read off a ready row's description, which wears it.
  const st = (e, p) => (e ? cs(e, p) : null);
  const rw = document.querySelector(".qrow.waits"), rr = document.querySelector(".qrow:not(.waits)");
  o.dim = {
    dim: st(rr?.querySelector(".qdesc"), "color"),
    rowSlug: [st(rr?.querySelector(".qslug"), "color"), st(rw?.querySelector(".qslug"), "color")],
    rowDesc: [st(rr?.querySelector(".qdesc"), "opacity"), st(rw?.querySelector(".qdesc"), "opacity")],
    rowLine: st(rw?.querySelector(".qblock"), "color"),
    arcName: [st(document.querySelector(".barc:not(.waits) > .archead .arcname"), "color"),
              st(document.querySelector(".barc.waits > .archead .arcname"), "color")],
    arcTrack: [st(document.querySelector(".barc:not(.waits) > .bwalk"), "opacity"),
               st(document.querySelector(".barc.waits > .bwalk"), "opacity")],
    arcLine: st(document.querySelector(".barc.waits > .arcwait"), "color"),
  };
  return o;
}

function readReader() {
  const o = {};
  o.hidden = { board: document.getElementById("board-area").classList.contains("hidden"),
               reader: document.getElementById("reader-area").classList.contains("hidden") };
  o.slug = document.getElementById("r-slug").textContent.trim();
  o.title = document.getElementById("r-title").textContent.trim();
  o.fields = document.querySelectorAll("#r-fields .rf").length;
  o.headings = document.querySelectorAll("#r-body h2, #r-body h3, #r-body h4").length;
  o.nav = document.querySelectorAll("#r-nav .rnavi").length;
  o.wikilinks = document.querySelectorAll("#r-body .wl").length;
  o.marks = document.querySelectorAll("#r-body svg.mk").length;
  o.paras = document.querySelectorAll("#r-body p").length;
  o.lists = document.querySelectorAll("#r-body ul, #r-body ol").length;
  o.codes = document.querySelectorAll("#r-body code").length;
  // ⭐ The <pre> blocks MUST resolve to the mono stack — that is the only thing
  // keeping the queue's ASCII diagrams aligned, and a dropped rule is invisible.
  const pre = document.querySelector("#r-body pre");
  o.preFont = pre ? cs(pre, "font-family") : null;
  o.preCodeFont = pre ? cs(pre.querySelector("code") ?? pre, "font-family") : null;
  o.pres = document.querySelectorAll("#r-body pre").length;
  // A document has a MEASURE. 1828 px of 14 px text is ~230 characters a line.
  const body = document.getElementById("r-body");
  o.bodyWidth = Math.round(body.getBoundingClientRect().width);
  o.bodyOverflow = body.scrollWidth > body.clientWidth + 1;
  return o;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const readAge = () => ({ age: document.getElementById("board-age").textContent.trim(),
                         ageBad: document.getElementById("board-age").classList.contains("bad") });

// ⭐ The plan view ([[board-open-tasks-chart]]): what the page opened on, the switch, the chart at
// every window, the readout under a finger and the way back — each read off the page as drawn, for
// the assertions to hold against the feed's own `history`.
const hid = (id) => document.getElementById(id).classList.contains("hidden");
const viewOf = () => ({
  hidden: { board: hid("board-area"), plan: hid("plan-area"), reader: hid("reader-area"),
            switch: hid("board-views") },
  current: [...document.querySelectorAll("#board-views .viewchip.current")].map((c) => c.dataset.view),
  query: location.search,
});
function readChart() {
  const box = document.getElementById("hist");
  const line = box.querySelector(".hc-line"), endn = box.querySelector(".hc-endn");
  const pts = (line?.getAttribute("points") ?? "").trim().split(/\s+/).filter(Boolean);
  const vr = box.querySelector(".hc-void");
  const panel = document.querySelector(".panel").getBoundingClientRect();
  const spark = (document.querySelector("#open-spark .os-line")?.getAttribute("points") ?? "")
    .trim().split(/\s+/).filter(Boolean);
  return {
    current: [...document.querySelectorAll("#hist-range .viewchip.current")].map((c) => Number(c.dataset.days)),
    query: location.search,
    unread: box.querySelector(".hc-unread")?.textContent.trim() ?? null,
    points: pts.length, from: line?.dataset.from ?? null, to: line?.dataset.to ?? null,
    firstX: pts.length ? Number(pts[0].split(",")[0]) : null,
    end: endn?.textContent.trim() ?? null,
    bars: [...box.querySelectorAll(".hc-bar")].map((b) => ({
      n: Number(b.dataset.n), from: b.dataset.from, to: b.dataset.to, part: b.classList.contains("part") })),
    cap: box.querySelector(".hc-cap")?.textContent.trim() ?? null,
    void: vr ? { edge: Number(vr.getAttribute("x")) + Number(vr.getAttribute("width")),
                 width: Number(vr.getAttribute("width")),
                 label: box.querySelector(".hc-voidl")?.textContent.trim() ?? null } : null,
    sum: document.getElementById("hist-sum").textContent.trim(),
    note: hid("hist-note") ? null : document.getElementById("hist-note").textContent.trim(),
    tile: { n: document.getElementById("n-open").textContent.trim(),
            trend: document.getElementById("open-trend").textContent.trim(), spark: spark.length },
    overflow: endn ? endn.getBoundingClientRect().right > panel.right + 1 : false,
    docOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
  };
}
// The readout under a finger on the window's last day, and gone when the finger leaves.
async function hoverLast() {
  const hit = document.querySelector("#hist .hc-hit");
  if (!hit) return null;
  const r = hit.getBoundingClientRect();
  hit.dispatchEvent(new PointerEvent("pointermove", { clientX: r.right - 1, clientY: r.top + r.height / 2,
                                                      bubbles: true }));
  await sleep(60);
  const tip = document.getElementById("hist-tip");
  const o = { shown: !tip.classList.contains("hidden"), lines: [...tip.children].map((c) => c.textContent.trim()) };
  hit.dispatchEvent(new PointerEvent("pointerleave"));
  await sleep(30);
  o.goneAfter = tip.classList.contains("hidden");
  return o;
}
// Hue is severity: what the chart draws in, beside the tokens it must use.
function readHue() {
  const tok = (v) => {
    const e = document.createElement("i");
    e.style.color = `var(${v})`;                 // CSSOM, which the CSP admits
    document.body.appendChild(e);
    const c = cs(e, "color");
    e.remove();
    return c;
  };
  const st = (sel, p) => { const e = document.querySelector(sel); return e ? cs(e, p) : null; };
  return { dim: tok("--dim"), ink2: tok("--ink-2"), ink: tok("--ink"),
           bar: st("#hist .hc-bar:not(.part)", "fill"),
           line: st("#hist .hc-line", "stroke"), spark: st("#open-spark .os-line", "stroke") };
}
// ⭐ The plan as order ([[board-plan-view]]): every name and bar as drawn, the waits drawn between
// goals, a finger on the first goal any wait touches, and how each look is coloured — read off the
// page, for the assertions to hold against the feed's own `plan`.
async function readOrder() {
  const box = document.getElementById("pl-box");
  const panel = document.querySelector(".panel").getBoundingClientRect();
  const mid = (e) => { const r = e.getBoundingClientRect(); return r.top + r.height / 2; };
  const now = box.querySelector(".pl-now");
  const o = {
    unread: box.querySelector(".hc-unread")?.textContent.trim() ?? null,
    sum: document.getElementById("pl-sum").textContent.trim(),
    colW: now ? Number(now.getAttribute("width")) : null,
    labs: [...box.querySelectorAll(".pl-labs > .pl-group, .pl-labs > .pl-lab")].map((e) =>
      (e.matches(".pl-group") ? { group: e.textContent.trim() }
        : { goal: e.dataset.goal, waits: e.classList.contains("waits"),
            bare: e.classList.contains("bare"),
            href: e.querySelector(".pl-slug")?.getAttribute("href") ?? null,
            many: e.querySelector(".pl-many")?.textContent ?? null,
            prio: e.querySelector(".pl-prio")?.textContent ?? null,
            next: e.querySelector(".pl-next")?.textContent ?? null, mid: mid(e) })),
    lanes: [...box.querySelectorAll(".pl-lane")].map((g) => ({
      goal: g.dataset.goal,
      bars: [...g.querySelectorAll(".pl-bar")].map((b) => ({
        n: Number(b.dataset.n), x: Number(b.getAttribute("x")), mid: mid(b),
        state: [...b.classList].find((c) => c.startsWith("s-"))?.slice(2) ?? null })),
    })),
    edges: [...box.querySelectorAll(".pl-edges .pl-edge")].map((e) => [e.dataset.from, e.dataset.to]),
    named: [...document.querySelectorAll("#pl-note .pl-un")].map((a) => a.textContent),
    keys: [...document.querySelectorAll("#pl-note .pl-key")].map((k) => k.textContent.trim()),
    overflow: box.getBoundingClientRect().right > panel.right + 1,
    docOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
  };
  const ed = Array.isArray(snap?.plan?.edges) ? snap.plan.edges : [];
  const goal = o.lanes.map((l) => l.goal)
    .find((g) => ed.some((e) => e.from?.goal === g || e.to?.goal === g));
  if (goal) {
    const hit = box.querySelector(`.pl-lane[data-goal="${CSS.escape(goal)}"] .pl-hit`);
    const r = hit.getBoundingClientRect();
    hit.dispatchEvent(new PointerEvent("pointermove", { clientX: r.left + r.width / 2,
                                                        clientY: r.top + r.height / 2, bubbles: true }));
    await sleep(60);
    const tip = document.getElementById("hist-tip");
    o.focus = {
      goal,
      hot: box.querySelectorAll(".pl-hot .pl-edge").length,
      soft: box.querySelectorAll(".pl-hot .pl-edge.soft").length,
      dimLanes: [...box.querySelectorAll(".pl-lane.dim")].map((g) => g.dataset.goal),
      dimLabs: [...box.querySelectorAll(".pl-lab.dim")].map((g) => g.dataset.goal),
      baseDim: box.querySelector(".pl-edges")?.classList.contains("dim") ?? null,
      tip: tip.classList.contains("hidden") ? null : [...tip.children].map((c) => c.textContent.trim()),
    };
    hit.dispatchEvent(new PointerEvent("pointerleave"));
    await sleep(30);
    o.focus.after = { tipGone: tip.classList.contains("hidden"),
                      dim: box.querySelectorAll(".dim").length,
                      hot: box.querySelectorAll(".pl-hot *").length };
  }
  // A finger on the first goal that waits: its next session is never in now, so its readout counts
  // the steps in front of it — words a finger on a goal in now never brings up.
  const wl = box.querySelector(".pl-lane.waits");
  if (wl) {
    const hit = wl.querySelector(".pl-hit");
    const r = hit.getBoundingClientRect();
    hit.dispatchEvent(new PointerEvent("pointermove", { clientX: r.left + r.width / 2,
                                                        clientY: r.top + r.height / 2, bubbles: true }));
    await sleep(60);
    const tip = document.getElementById("hist-tip");
    o.waitTip = { goal: wl.dataset.goal,
                  tip: tip.classList.contains("hidden") ? null
                    : [...tip.children].map((c) => c.textContent.trim()) };
    hit.dispatchEvent(new PointerEvent("pointerleave"));
    await sleep(30);
  }
  const st = (sel, p) => { const e = document.querySelector(sel); return e ? cs(e, p) : null; };
  o.hue = { ready: st(".pl-bar.s-ready", "fill"), running: st(".pl-bar.s-running", "fill"),
            queued: st(".pl-bar.s-queued", "fill"), queuedOp: st(".pl-bar.s-queued", "fill-opacity"),
            once: st(".pl-bar.s-once", "stroke"), waits: st(".pl-bar.s-waits", "stroke"),
            waitsDash: st(".pl-bar.s-waits", "stroke-dasharray"), edge: st(".pl-edge", "stroke"),
            name: st(".pl-lab:not(.waits) .pl-slug", "color"),
            nameWaits: st(".pl-lab.waits .pl-slug", "color"), prio: st(".pl-prio", "color") };
  return o;
}
async function readPlan() {
  const tap = async (sel) => {
    const b = document.querySelector(sel);
    if (!b) throw new Error("nothing to tap: " + sel);
    b.click();
    await sleep(250);
  };
  const o = { opened: viewOf(), openedChart: readChart() };
  await tap('#board-views [data-view="plan"]');
  o.plan = viewOf();
  o.windows = {};
  for (const d of [30, 60, 90, 180]) {
    await tap(`#hist-range [data-days="${d}"]`);
    o.windows[d] = readChart();
  }
  o.hover = await hoverLast();
  o.hue = readHue();
  o.order = await readOrder();
  await tap('#hist-range [data-days="90"]');
  await tap('#board-views [data-view="board"]');
  o.board = viewOf();
  return o;
}
async function until(test, what) {
  for (let i = 0; i < 100; i++) {
    if (test()) return;
    await sleep(30);
  }
  throw new Error("never happened: " + what);
}

// The board first, then the reader on the same page — the reader is a state of this
// page, not another one, so measuring it anywhere else would measure a different
// thing.
(async () => {
  const t0 = performance.now();
  try {
    // What the fetch that opened the page drew, before any look after it (board.js, viewBoard).
    await until(() => readAge().age !== "", "the opening fetch");
    out.rest = readAge();
    await sleep(2200 - (performance.now() - t0));
    out.board = readBoard();
    // The looks after the opening fetch: wait them out, then count what reached the feed — the
    // opening fetch and every look after it. The page's own schedule; a page without looks has
    // none to wait for, and fails the count rather than the probe.
    const looks = typeof FOLLOW_MS === "undefined" ? [] : FOLLOW_MS;
    await sleep(looks.reduce((a, b) => a + b, 0) + 1500);
    out.gets = await (await fetch("/_board_gets", { cache: "no-store" })).json();
    out.followed = readAge();
    // After the fetches are counted: a tap on the switch or a window fetches nothing, and the board
    // is the view again when the reader opens below.
    out.plan = await readPlan();
    const slug = new URLSearchParams(location.search).get("open");
    if (!slug) { emit(out); return; }
    location.hash = slug;
    await sleep(1200);
    out.reader = readReader();
    // ⭐ Every fetch repaints the open task. Read off the window's scroll — the reader's
    // scroller, since the panel is not one: where it stands after a fetch through the page's
    // own path, and where another task opens — the longest other one, which could stay low.
    scrollTo(0, 1500);
    await sleep(100);
    out.reader.scrolledTo = Math.round(scrollY);
    await pollBoard();
    await sleep(100);
    out.reader.afterFetch = Math.round(scrollY);
    const len = (s) => (snap.bodies[s] ?? "").length;
    out.reader.other = Object.keys(snap.bodies).filter((s) => s !== slug)
      .sort((a, b) => len(b) - len(a))[0] ?? null;
    if (out.reader.other) {
      location.hash = out.reader.other;
      await sleep(600);
      out.reader.otherAt = Math.round(scrollY);
      out.reader.otherCould = document.documentElement.scrollHeight - innerHeight;
    }
  } catch (e) {
    out.ok = false;
    out.error = String(e);
  }
  emit(out);
})();
"""


AGENDA_PROBE_JS = r"""
// Served as /_agenda.js beside an in-memory copy of agenda.html — external for the same
// reason the board's probe is: `script-src 'self'` drops an inline one.
const out = { ok: true };
const emit = (o) => { document.getElementById("CHECK").textContent = "CHECK " + JSON.stringify(o); };
const el = (id) => document.getElementById(id);
const box = (e) => e.getBoundingClientRect();
const mid = (e) => box(e).top + box(e).height / 2;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function read() {
  const chips = [...document.querySelectorAll("#views .viewchip")];
  const tallies = document.querySelector("#card-tasks .tallies");
  return {
    chips: chips.map((b) => ({
      id: b.dataset.view,
      name: b.querySelector(".viewname").textContent,
      n: b.querySelector(".viewn").textContent,
      current: b.classList.contains("current"),
      pressed: b.getAttribute("aria-pressed"),
      h: Math.round(box(b).height),
      cut: b.querySelector(".viewname").scrollWidth > b.querySelector(".viewname").clientWidth,
    })),
    rows: [...document.querySelectorAll("#tasklist .task")].map((r) => ({
      id: r.dataset.id,
      when: r.querySelector(".taskwhen").textContent,
      over: r.classList.contains("over"),
      done: r.classList.contains("done"),
      failed: r.classList.contains("failed"),
      tick: !!r.querySelector("button.tick[data-close]"),
    })),
    more: document.querySelector("#tasklist .taskmore")?.textContent ?? null,
    tallies: [el("n-overdue").textContent, el("n-today").textContent],
    age: el("agenda-age").textContent.trim(),
    ageBad: el("agenda-age").classList.contains("bad"),
    // Where the buttons sit: level with the tallies, to their right, inside the card.
    level: chips.length ? Math.round(Math.abs(mid(el("views")) - mid(tallies))) : null,
    inCard: chips.length ? box(el("views")).left >= box(tallies).right
      && box(el("views")).right <= box(el("card-tasks")).right + 1 : null,
    docOverflow: document.documentElement.scrollWidth > window.innerWidth + 1,
  };
}

const chip = (id) => document.querySelector(`#views .viewchip[data-view="${id}"]`);
const tick = (id) => document.querySelector(`#tasklist .tick[data-close="${id}"]`);
const posted = async () => (await fetch("/_closed", { cache: "no-store" })).json();
async function until(test, what) {
  for (let i = 0; i < 100; i++) {
    if (await test()) return;
    await sleep(30);
  }
  throw new Error("never happened: " + what);
}

(async () => {
  try {
    await until(() => el("agenda-age").textContent.trim() !== "", "the first poll");
    out.rest = read();
    // The looks after the fetch that opened the page (agenda.js, viewAgenda): wait them out,
    // then count what reached the feed — the opening fetch and every look after it.
    await sleep(FOLLOW_MS.reduce((a, b) => a + b, 0) + 1500);
    out.gets = await (await fetch("/_agenda_gets", { cache: "no-store" })).json();
    out.followed = read();
    if (!new URLSearchParams(location.search).get("walk")) { emit(out); return; }

    chip("pInbox").click();
    out.inbox = read();

    // The one write, both ways: a recurring task the stand-in takes, then one it
    // refuses. The refusal is awaited on the glass, and it reached the wire after the
    // first close was answered — so by then the page has taken that answer too.
    tick("r1").click();
    await until(async () => (await posted()).includes("r1"), "the close of r1");
    chip("pSec").click();
    tick("bad1").click();
    await until(() => document.querySelector('#tasklist .task[data-id="bad1"].failed'),
      "the refusal of bad1");
    out.refused = read();
    out.posted = await posted();

    chip("pInbox").click();
    out.struck = read();
    await pollAgenda();           // poll 2 — the SAME snapshot, fetched again
    out.same = read();
    await pollAgenda();           // poll 3 — one newer
    out.one = read();
    await pollAgenda();           // poll 4 — two newer: the recurring task is back
    out.two = read();

    chip("pSec").click();
    out.sec = read();
    await pollAgenda();           // poll 5 — that project has emptied
    out.emptied = read();
  } catch (e) {
    out.ok = false;
    out.error = String(e);
  }
  emit(out);
})();
"""


CAMS_PROBE_JS = r"""
// Served as /_cams.js beside an in-memory copy of cams.html ([[printer-camera-live-view]]), external
// for the same reason the agenda's probe is. Two loads in one browser profile: the first finds nothing
// remembered and walks the top bar; the second comes in the way a print's still does, `?cam=x1c`, and
// finds what the first left on. The stand-in for bambu-cams says which cameras the page asked for.
const out = { ok: true };
const emit = (o) => { document.getElementById("CHECK").textContent = "CHECK " + JSON.stringify(o); };
// `nap`, not `sleep`: cams.js declares that name in the page's one global scope.
const nap = (ms) => new Promise((r) => setTimeout(r, ms));
const phase = new URLSearchParams(location.search).get("phase") || "1";
const asked = async () => (await fetch("/_asked", { cache: "no-store" })).json();
const button = (name) => document.querySelector(`#cams-bar button[data-cam="${name}"]`);
const figure = (name) => document.querySelector(`figure.cam[data-cam="${name}"]`);
const drew = (name) => +(figure(name)?.dataset.drawn || 0) >= 1;
async function until(test, what) {
  for (let i = 0; i < 200; i++) {
    if (await test()) return;
    await nap(30);
  }
  throw new Error("never happened: " + what);
}

function read() {
  const note = document.getElementById("cams-note");
  let stored;
  try { stored = localStorage.getItem("cams.on"); } catch { stored = "unreadable"; }
  return {
    buttons: [...document.querySelectorAll("#cams-bar button")].map((b) => ({
      cam: b.dataset.cam, label: b.textContent, pressed: b.getAttribute("aria-pressed"),
      current: b.classList.contains("current"), h: Math.round(b.getBoundingClientRect().height) })),
    figures: [...document.querySelectorAll("figure.cam")].map((f) => f.dataset.cam),
    shown: [...document.querySelectorAll("figure.cam")].filter((f) => !f.hidden && f.offsetHeight > 0)
      .map((f) => f.dataset.cam),
    note: note.hidden ? null : note.textContent,
    search: location.search,
    stored,
    rail: document.querySelector(".rail .railitem.current")?.getAttribute("href") ?? null,
  };
}

// Each camera that is on, measured at the top of the page: its picture's box and proportion, its
// figure's, the column's width, the bar's height and the screen's.
function geometry() {
  const col = document.getElementById("cams");
  const cs = getComputedStyle(col);
  const colW = col.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
  return {
    bar: Math.round(document.getElementById("cams-bar").getBoundingClientRect().height),
    vh: innerHeight, colW: Math.round(colW),
    cams: [...document.querySelectorAll("figure.cam")].filter((f) => !f.hidden).map((f) => {
      const c = f.querySelector("canvas").getBoundingClientRect();
      const fb = f.getBoundingClientRect();
      return { cam: f.dataset.cam, w: Math.round(c.width), h: Math.round(c.height),
               ratio: +(c.width / c.height).toFixed(3), top: Math.round(fb.top),
               bottom: Math.round(fb.bottom), figH: Math.round(fb.height) };
    }),
  };
}

(async () => {
  try {
    await until(() => document.querySelectorAll("#cams-bar button").length === 3, "the top bar");
    if (phase === "1") {
      out.rest = read();
      out.restAsked = await asked();
      button("h2d").click();
      // A wait for a picture is bounded and never the verdict: what the page shows when it ends is
      // read as it stands, and the checks say what is wrong with it.
      await until(() => drew("h2d"), "the H2D's first picture").catch(() => {});
      out.h2dOn = read();
      out.h2dAsked = await asked();
      button("h2d").click();
      out.h2dOff = read();
      button("a1").click();
      out.a1On = read();
    } else {
      out.back = read();
      await until(() => out.back.shown.length && out.back.shown.every(drew), "the pictures").catch(() => {});
      scrollTo(0, 0);
      out.geo = geometry();
      out.backAsked = await asked();
    }
  } catch (e) {
    out.ok = false;
    out.error = String(e);
  }
  emit(out);
})();
"""


def _probed(site, name, script):
    """A page with the probe stapled on, in memory — site/ is never written to."""
    with open(os.path.join(site, name)) as fh:
        page = fh.read()
    if "</body>" not in page:
        sys.exit(f"{name} has no </body> — the probe has nowhere to go")
    return page.replace(
        "</body>", f'<pre id="CHECK"></pre><script src="{script}"></script></body>')


def build_handler(fixtures, csp):
    """preview.py's handler plus the probed pages and their scripts — nothing touches
    site/ — and a stand-in for the one write the agenda page makes."""
    base = preview.build_handler(fixtures, csp)
    site = os.path.abspath(preview.SITE)
    pages = {"/_check.html": _probed(site, "index.html", "/_check.js"),
             "/_board.html": _probed(site, "board.html", "/_board.js"),
             "/_agenda.html": _probed(site, "agenda.html", "/_agenda.js"),
             "/_cams.html": _probed(site, "cams.html", "/_cams.js")}
    scripts = {"/_check.js": PROBE_JS, "/_board.js": BOARD_PROBE_JS,
               "/_agenda.js": AGENDA_PROBE_JS, "/_cams.js": CAMS_PROBE_JS}
    closes = []        # every task id a page asked to close, in the order it asked
    asked = []         # every camera a page asked to watch, in the order it asked
    starts = []        # every part of the press a page asked to start, in the order it asked
    gets = {"agenda": 0, "board": 0}  # every fetch of /api/agenda and /api/board, a page's and its probe's

    class Handler(base):
        def _send(self, code, ctype, body):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            route = self.path.split("?")[0]
            if route in pages or route in scripts:
                html = route in pages
                body = (pages[route] if html else scripts[route]).encode()
                ctype = "text/html" if html else "text/javascript"
                self._send(200, f"{ctype}; charset=utf-8", body)
                return
            if route == "/_closed":
                self._send(200, "application/json", json.dumps(closes).encode())
                return
            if route == "/_asked":
                self._send(200, "application/json", json.dumps(asked).encode())
                return
            if route in ("/_agenda_gets", "/_board_gets"):
                feed = route.removeprefix("/_").removesuffix("_gets")
                self._send(200, "application/json", json.dumps(gets[feed]).encode())
                return
            if route in ("/api/agenda", "/api/board"):
                gets[route.removeprefix("/api/")] += 1
            # bambu-cams stood in for, finitely: one picture drawn by hand, then the line ends — a
            # stream that stayed open would hold the browser's virtual clock still — and the page asks
            # again two seconds later, as for a camera it is still watching.
            m = re.fullmatch(r"/api/cams/([a-z0-9]{1,16})", route)
            if m and "_cams" in fixtures:
                asked.append(m.group(1))
                with open(os.path.join(preview.HERE, "still.jpg"), "rb") as fh:
                    self._send(200, "application/x-bambu-live", preview.cam_record(b"J", fh.read()))
                return
            super().do_GET()

        def do_POST(self):
            # update-control's one verb, stood in for: the route the hub's nginx takes, one
            # digit of three and, after part 2, the update's run — answered as the scenario
            # says (`_press_post`: [status, body]) — a start, the part's own no, a fault. Every
            # ask is logged, a named update with its part (`2/20261121T200028Z`), so a pass can
            # say that exactly one part was asked, on which update, or none.
            m = re.fullmatch(r"/api/press/([1-3])/start(?:/([0-9]{8}T[0-9]{6}Z))?", self.path)
            if m:
                starts.append(m.group(1) + ("/" + m.group(2) if m.group(2) else ""))
                if "_press_post" in fixtures:
                    code, body = fixtures["_press_post"]
                    self._send(code, "application/json", json.dumps(body).encode())
                    return
            # agenda-control's one verb, stood in for: it takes any close but one whose
            # id starts `bad`, which it answers the way the daemon answers a close
            # Todoist refused. Every other POST stays what it was without this method —
            # a 501 — because the gpu area's two-tap and the press menu's unread scene
            # assert their refusal branch against exactly that.
            m = re.fullmatch(r"/api/tasks/([A-Za-z0-9_-]{1,48})/close", self.path)
            if not m:
                self.send_error(501, "Unsupported method ('POST')")
                return
            closes.append(m.group(1))
            if m.group(1).startswith("bad"):
                self._send(502, "application/json", b'{"error": "todoist HTTP 500: "}')
            else:
                self._send(200, "application/json",
                           json.dumps({"closed": m.group(1), "sync": "coalesced"}).encode())

    Handler.asked = asked
    Handler.starts = starts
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

    # ⭐ A row the zone MOVES restarts its animations, and the page re-renders one payload every
    # second — so rows that move between two of those renders are the wall replaying their
    # entrance once a second ([[hub-oai-two-answers-one-turn]]), and in no scenario may one. A
    # key a list is handed twice is named in the console; only `twoanswers` hands one on purpose.
    r.check("zone: no row moves between two renders of one payload",
            m.get("zoneMoves") == [], str(m.get("zoneMoves")))
    if scenario != "twoanswers":
        r.check("lists: no list is handed a key twice", m.get("dupNotes") == [],
                str(m.get("dupNotes")))

    # ⭐ The OFF branch of the text roll, on the measured path for every scenario.
    # Quiet is only tested if you assert it: under forced reduced motion setText must
    # declare NOTHING and still deliver the string. A roll that kept animating here
    # would look identical in a screenshot and be wrong for every viewer who asked
    # the wall to hold still.
    rl = m.get("roll") or {}
    r.check("roll: reduced motion declares no animation at all",
            rl.get("changed") == 0 and rl.get("same") == 0
            and rl.get("entrance") == 0 and rl.get("churnFirst") == 0, str(rl))
    r.check("roll: reduced motion still LANDS the text immediately",
            rl.get("shown") == "after" and rl.get("churnText") == "two", str(rl))
    # Geometry, so it belongs on the settled pass rather than the motion one.
    r.check("roll: no rolled element is inline (transform would be inert)",
            rl.get("inline") == [], str(rl.get("inline")))
    # The spawn's OFF branch. A row that still clipped itself open under reduced
    # motion would hide content from exactly the viewer who asked for stillness.
    sp = m.get("spawn") or {}
    r.check("spawn: reduced motion declares nothing",
            sp.get("frame") == 0 and sp.get("struct") == -1, str(sp))
    # ⭐ The collapsed lifecycle's OFF branch, and it belongs here rather than on the
    # motion pass: with the gesture stripped, a station that went wait -> done inside one
    # poll must still show the verdict. Under motion the disc reads opacity 0 mid-run-up
    # (nbloom fills `backwards`, so during its delay the first keyframe is what computes)
    # — a real value, but not the one this question is about.
    co = m.get("collapsed") or {}
    # Scenarios with nothing running have no node to clone; that is not a failure.
    if "no" not in co:
        r.check("collapsed: the verdict is right without the gesture",
                co.get("discOpacity") == 1 and co.get("tickOpacity") == 1, str(co))

def assert_parked(m, r):
    """[[parked-strip-keeps-shape]]: a strip that has WALKED and now waits keeps its
    stations at full size with their names; only a lane with nothing walked thins.
    The `recording` scenario carries both: a session parked on `notes` after three
    done stations, and live strips beside it to compare the node size against."""
    rows = (m.get("nodes") or {}).get("rows") or []
    parked = [w for w in rows if "parked" in w["cls"].split()]
    live = [w for w in rows if w["d"] and not {"parked", "queued"} & set(w["cls"].split())]
    r.check("parked: a walked strip that waits is parked, never queued",
            bool(parked) and not any("queued" in w["cls"].split() and w["walked"] for w in rows),
            f"{len(parked)} parked, "
            f"{sum(1 for w in rows if 'queued' in w['cls'].split() and w['walked'])} walked-but-queued")
    for w in parked:
        ref = live[0]["d"] if live else None
        r.check("parked: stations keep their size", ref is not None and w["d"] == ref,
                f"{w['job']}: d={w['d']} vs live {ref}")
        r.check("parked: station names stay visible", w["namesShown"] is True,
                f"{w['job']}: namesShown={w['namesShown']}")


def assert_storm(m, r):
    t = m["verdictText"]
    r.check("storm: the verdict summarises rather than lists",
            re.match(r"^\d+ down · ", t) and len(t) <= 90, f"{len(t)} chars: {t[:70]}")
    r.check("storm: it names the biggest corner first", " · services " in f" {t} ", t[:70])


def _group_scene(m, r):
    """The group a one-group scene took down, as its scenario chose it from the capture — or
    a failure that says the capture had none to take: a scene that could not be set never
    counts as one that passed."""
    scene = m.get("_scene") or {}
    if not scene.get("group"):
        r.check("one group down: the capture has such a group", False,
                scene.get("why", "the scenario left no word of what it took down"))
        return None
    return scene


def assert_stormgroup(m, r):
    scene = _group_scene(m, r)
    if scene:
        want = f"{len(scene['names'])} down · all in {scene['group']}"
        r.check("one group down: the verdict says so once", m["verdictText"] == want,
                f"{m['verdictText']!r}, want {want!r}")


def assert_stormnamed(m, r):
    """The other side of the same number: a whole group that is few enough is named row by
    row. The scene `stormgroup` asked for `all in deploy` of a group that had shrunk to four
    rows, and failed for two days on a page that was right ([[hub-check-two-reds]])."""
    scene = _group_scene(m, r)
    if scene:
        head, _, tail = m["verdictText"].partition(" down · ")
        r.check("a small group down: its rows are named, each once",
                head == str(len(scene["names"])) and sorted(tail.split(", ")) == scene["names"],
                f"{m['verdictText']!r}, want {len(scene['names'])} down · {', '.join(scene['names'])}")


def assert_stale(m, r, want_cls):
    c = m["chip"]
    hues = {"warn", "bad"} & set(c["cls"].split())
    r.check(f"update tile ages to {want_cls}, and to no other hue", hues == {want_cls}, c["cls"])
    r.check("update tile reads its age, not what is prepared",
            re.match(r"^\d+d$", c["val"] or ""), f"val={c['val']!r}")
    r.check("update tile keeps its affordance visible",
            "tap for the menu" in (c["note"] or "") and not c.get("noteCut"),
            f"note={c['note']!r} cut={c.get('noteCut')}")


# ── the chip: where the press stands ([[pi-consolidation]] #37) ─────────────────────────────
# What the tile must say in each scene: its hue (None for none), its big reading, its note —
# a string it must equal, or a function of the entry and the page's clock — and its age chip,
# as a pattern. Every word is the entry's, which the press's own feed.py composed.
HINT = "tap for the menu"


CHIP = {
    "chiprest": dict(hue=None, val="12 moves", note=HINT, age=r"^2d ago$"),
    # One count, said as a person would say it; an update that moves nothing is not no update;
    # and an update from before runs counted is said as prepared, never as a number.
    "chipone": dict(hue=None, val="1 move", note=HINT, age=r"^2d ago$"),
    "chipnothing": dict(hue=None, val="nothing to move", note=HINT, age=r"^2d ago$"),
    # An update a hand holds whole moves nothing too, and is another thing: the tile says whose
    # doing it is, in no hue of its own.
    "chipbyhand": dict(hue=None, val="held by hand", note=HINT, age=r"^2d ago$"),
    "chipuncounted": dict(hue=None, val="prepared", note=HINT, age=r"^2d ago$"),
    "chipuptodate": dict(hue=None, val="up to date", note=HINT, age=r"^2h ago$"),
    "chipnone": dict(hue=None, val="none prepared", note=HINT, age=r"^2d ago$"),
    "chipnever": dict(hue="warn", val="never", note=f"{HINT} · prepared", age=r"^$"),
    "updatestale": dict(hue="warn", val="8d", note=f"{HINT} · prepared", age=r"^$"),
    "updateseed": dict(hue="warn", val="15d", note=f"{HINT} · prepared", age=r"^$"),
    "updateoverdue": dict(hue="bad", val="15d", note=f"{HINT} · prepared", age=r"^$"),
    "chipstaged": dict(hue="warn", val="staged", note=f"{HINT} · main closed", age=r"^14h ago$"),
    # The same tile beside a neighbour that has turned red and grown: squeezed, its note may
    # lose its end — never the words that say it is a control.
    "chipsqueezed": dict(hue="warn", val="staged", note=f"{HINT} · main closed", age=r"^14h ago$",
                         squeezed=True),
    "chipheld": dict(hue="bad", val="held · kopia", age=r"^42m ago$",
                     note="kopia fell back to the system it ran before · "
                          "to lift, on msa2: manamesh-press lift"),
    "chiprun": dict(hue=None, val="part 1 · kopia", note=HINT, age=r"^\d+s ago$"),
    "chipunread": dict(hue="warn", val="not read", note=HINT, age=r"^$"),
    "chipabsent": dict(hue="warn", val="not read", note=HINT, age=r"^$"),
}


def assert_chip(m, r, name):
    want, c = CHIP[name], m["chip"]
    entry = m.get("_press")
    hues = {"warn", "bad"} & set(c["cls"].split())
    r.check(f"chip: its hue is {want['hue'] or 'none'}, and no other",
            hues == ({want["hue"]} if want["hue"] else set()), c["cls"])
    r.check("chip: its reading is the entry's", c["val"] == want["val"], f"val={c['val']!r}")
    note = want["note"](entry, c["nowMs"]) if callable(want["note"]) else want["note"]
    r.check("chip: its note is the entry's", c["note"] == note, f"note={c['note']!r}, want {note!r}")
    r.check("chip: its age chip", re.match(want["age"], c["age"]) is not None, f"age={c['age']!r}")
    if want.get("squeezed"):
        r.check("chip: squeezed by a red neighbour, it is narrower than a tile at rest",
                c["w"] < 250, f"{c['w']} px")
        r.check("chip: ...and its reading is whole", not c["valCut"], f"valCut={c['valCut']}")
    else:
        r.check("chip: neither line is cut", not c["valCut"] and not c["noteCut"],
                f"valCut={c['valCut']} noteCut={c['noteCut']} at {c['w']} px")
    # The words that say it is a control are whole, however narrow the tile is.
    if c["note"].startswith(HINT):
        r.check("chip: `tap for the menu` is whole", c["hintW"] is not None and c["hintW"] <= c["noteW"],
                f"the hint takes {c['hintW']} px of the note's {c['noteW']}")
    # It is the shelf's one control in every state, the held one and the unread ones included.
    r.check("chip: it takes a tap and says so to a screen reader",
            c["tap"] is True and c["role"] == "button", repr((c["tap"], c["role"])))
    if want["hue"] == "bad":
        r.check("chip: red, it grows in place", c["restW"] and c["w"] > 2 * c["restW"],
                f"{c['w']} px beside a resting {c['restW']} px")
    else:
        r.check("chip: not red, it keeps a resting tile's width",
                c["restW"] and abs(c["w"] - c["restW"]) <= 2, f"{c['w']} px beside {c['restW']} px")


# ── the press's menu ([[pi-consolidation]] #35) ─────────────────────────────────────────────
# What each menu scenario must show. `live` is whether row 1 would start; `words` is what row
# 1 says in the place of its target before any tap; `sub` a word of the line under the title;
# and for a row that would start, what the second tap's answer puts on it — `state`, `said`,
# and whether that is a fault (`bad`) — with `starts`, the parts the page asked the hub to
# start, in order. Every word in here is the press's own (feed.py) or the daemon's: the page
# adds only the row's state.
MENU = {
    "pressmenu": dict(live=True, words="each repo's main, as it stands", sub="the update prepared",
                      last="· prepared", state="started ✓", said="the part takes it from here",
                      bad=False, starts=["1"], counts=" · 12 moves, 2 held"),
    "pressmenubyhand": dict(live=True, words="each repo's main, as it stands", sub="the update prepared",
                            last="· prepared", state="started ✓", said="the part takes it from here",
                            bad=False, starts=["1"], counts=" · moves nothing, held by hand"),
    "pressmenustale": dict(live=True, words="each repo's main, as it stands", sub="the update prepared",
                           last="· prepared", state="started ✓", said="the part takes it from here",
                           bad=False, starts=["1"], tile="warn"),
    "pressmenurefused": dict(live=True, words="each repo's main, as it stands", sub="the update prepared",
                             last="· not prepared", state="not now", said="part 1 is running",
                             bad=False, starts=["1"]),
    "pressmenufault": dict(live=True, words="each repo's main, as it stands", sub="the update prepared",
                           last="· prepared", state="not started",
                           said="part 1's check did not answer", bad=True, starts=["1"]),
    "pressmenuunread": dict(live=True, words="each repo's main, as it stands",
                            sub="not read — the press's status was not read", last="has not run yet",
                            state="not started", said="the hub answered 501", bad=True, starts=["1"]),
    "pressmenurun": dict(live=False, words="part 1 is running", sub="the update prepared",
                         last="· prepared", starts=[]),
    "pressmenuabsent": dict(live=False, words="not read", sub="the press's entry was not read",
                            last="", starts=[]),
    # Row 2 would start ([[pi-consolidation]] #16): its own words, the second tap's answer
    # and the start, which names the update — are read off the entry in `assert_menu_stage`.
    "pressmenustage": dict(live=True, words="each repo's main, as it stands", sub="the update prepared",
                           last="· prepared", state="started ✓", said="the part takes it from here",
                           bad=False, counts=" · moves nothing, held by hand"),
}


def _menu_steps(m, r, mode):
    steps = {t["when"]: t for t in m.get("menuTaps", [])}
    if not steps:
        r.check("menu: the probe drove it", False, f"no tap log — did the probe run with ?tap={mode}")
        return None
    return steps


def _row(step, part):
    return next((x for x in step["menu"]["rows"] if x["part"] == part), None) or {}


def assert_menu_opens(steps, r, want):
    """What every menu pass shares: the tile, the one tap that opens the menu, and the rows as
    the press's entry has them."""
    rest, opened = steps["resting"], steps["open"]
    r.check("menu: the tile is tappable at rest and says what a tap does",
            rest["chip"].get("tap") and "tap for the menu" in (rest["chip"].get("note") or ""),
            repr(rest["chip"]))
    r.check("menu: nothing is open before a tap", rest["menu"]["open"] is False, repr(rest["menu"])[:80])
    r.check("menu: ONE tap on the tile opens it", opened["menu"]["open"] is True, repr(opened["menu"])[:80])
    # ⭐ The regression the old two-tap's check existed for, kept: a tap must not change the
    # tile — `.chip.bad` and `.chip.warn` carry the tile's width, so a class that came or went
    # under the finger would resize the row.
    r.check("menu: the tap leaves the tile exactly as it was",
            opened["chip"]["cls"] == rest["chip"]["cls"] and opened["chip"]["val"] == rest["chip"]["val"],
            f"resting={rest['chip']['cls']!r} open={opened['chip']['cls']!r}")
    if want.get("tile"):
        r.check(f"menu: ...its severity ({want['tile']}) included", want["tile"] in opened["chip"]["cls"],
                opened["chip"]["cls"])
    rows = opened["menu"]["rows"]
    r.check("menu: a row per part, in the press's order, by name",
            [(x["part"], x["name"]) for x in rows] == [(1, "prepare"), (2, "stage"), (3, "go live")],
            repr([(x["part"], x["name"]) for x in rows]))
    r.check("menu: the line under the title is the entry's", want["sub"] in opened["menu"].get("sub", ""),
            repr(opened["menu"].get("sub")))
    one = _row(opened, 1)
    r.check(f"menu: row 1 {'would start' if want['live'] else 'would not start'}, and is drawn so",
            one.get("disabled") is (not want["live"])
            and ("live" in one.get("cls", "").split()) is want["live"]
            and one.get("state") == ("ready · tap twice" if want["live"] else "not now"),
            repr(one))
    r.check("menu: row 1 says what it would act on, or the press's own reason",
            one.get("acts") == want["words"], repr(one.get("acts")))
    r.check("menu: row 1 says when it last ran and how that ended",
            (want["last"] in one.get("last", "")) if want["last"] else one.get("last") == "",
            repr(one.get("last")))
    # The times, on the wall's clock, in a browser set fourteen hours away from it (MENU_TZ).
    entry, now_ms = want.get("_entry") or {}, opened.get("nowMs")
    prepared = (entry.get("stands") or {}).get("prepared")
    if prepared and not entry.get("unread"):
        # ...and beside the time, what the update moves and how many pins it holds — the
        # entry's two counts, in the page's words; nothing where the entry carries no count.
        moves, held = prepared.get("moves"), prepared.get("held")
        counts = ""
        if prepared.get("by_hand"):
            # A hand holds the whole update: said so, and no count beside it.
            counts = " · moves nothing, held by hand"
        elif isinstance(moves, int):
            counts = " · " + ("nothing to move" if moves == 0 else "1 move" if moves == 1
                              else f"{moves} moves") + (f", {held} held" if held else "")
        said = f"the update prepared {wall_when(prepared['at'], now_ms)}{counts}"
        r.check("menu: the prepared update's time is the wall's, not the browser's, and its "
                "counts are the entry's",
                opened["menu"].get("sub") == said, f"{opened['menu'].get('sub')!r}, want {said!r}")
        if want.get("counts"):
            r.check("menu: the line says what the update moves and holds",
                    opened["menu"].get("sub", "").endswith(want["counts"]),
                    repr(opened["menu"].get("sub")))
    last = ((entry.get("parts") or [{}])[0] or {}).get("last")
    if last:
        said = f"last ran {wall_when(last['at'], now_ms)} · {last['outcome']}"
        r.check("menu: ...and so is the time row 1 last ran", one.get("last") == said,
                f"{one.get('last')!r}, want {said!r}")
    if "pressmenuabsent" != want.get("_name"):
        # Part 3's row says the part's own answer — on msa2 while the part is built in part,
        # that no update is staged or how far it is built — and takes no tap.
        three, row = ((entry.get("parts") or [{}, {}, {}])[2] or {}), _row(opened, 3)
        r.check("menu: part 3 would not start, in the press's own words, and takes no tap",
                three.get("live") is False and row.get("disabled") is True
                and row.get("acts") == three.get("why") and bool(three.get("why"))
                and row.get("state") == "not now" and row.get("last") == "has not run yet",
                repr(row))
        # Part 2's row says the part's own answer: what it would stage, or why it would not —
        # on msa2 between the part's real runs, that its roster stops it at its gates.
        two, row = ((entry.get("parts") or [{}, {}])[1] or {}), _row(opened, 2)
        if two.get("live"):
            r.check("menu: part 2 would start, says the update it would stage, and is drawn so",
                    row.get("disabled") is False and "live" in row.get("cls", "").split()
                    and row.get("acts") == two.get("acts_on") and two.get("update")
                    and two["update"] in (row.get("acts") or "")
                    and row.get("state") == "ready · tap twice", repr(row))
        else:
            r.check("menu: part 2 would not start, in the press's own words, and takes no tap",
                    row.get("disabled") is True and row.get("acts") == two.get("why")
                    and bool(two.get("why")) and row.get("state") == "not now", repr(row))
    else:
        for part in (2, 3):
            row = _row(opened, part)
            r.check(f"menu: part {part} was not read either, and takes no tap",
                    row.get("disabled") is True and row.get("acts") == "not read", repr(row))


def assert_menu(m, r, name):
    want = dict(MENU[name], _name=name, _entry=m.get("_press"))
    steps = _menu_steps(m, r, "menu")
    if steps is None:
        return
    assert_menu_opens(steps, r, want)
    armed_rows = [x["part"] for x in steps["off-row"]["menu"]["rows"] if "armed" in x["cls"].split()]
    r.check("menu: a tap on a row that would not start arms nothing — its button forced open included",
            armed_rows == [], repr(armed_rows))
    armed, fired = _row(steps["armed"], 1), _row(steps["fired"], 1)
    if want["live"]:
        r.check("menu: the first tap on row 1 arms it and says so",
                "armed" in armed.get("cls", "").split() and armed.get("state") == "tap again to start part 1",
                repr(armed))
        r.check("menu: ...and arms no other row",
                [x["part"] for x in steps["armed"]["menu"]["rows"] if "armed" in x["cls"].split()] == [1],
                repr(steps["armed"]["menu"]["rows"]))
        r.check("menu: the second tap asks the part, and its answer is on the row",
                fired.get("state") == want["state"] and want["said"] in fired.get("acts", ""),
                repr(fired))
        r.check(f"menu: ...{'as a fault' if want['bad'] else 'with no alarm in it'}",
                ("bad" in fired.get("cls", "").split()) is want["bad"]
                and "armed" not in fired.get("cls", "").split(), repr(fired.get("cls")))
    else:
        r.check("menu: row 1 would not start, so two taps on it arm and ask nothing",
                "armed" not in armed.get("cls", "").split() and fired.get("state") == "not now"
                and fired.get("acts") == want["words"], repr(fired))
    r.check("menu: the hub was asked to start exactly what was tapped twice — part 1, or nothing",
            m.get("_starts") == want["starts"], repr(m.get("_starts")))
    r.check("menu: close closes it", steps["closed"]["menu"]["open"] is False,
            repr(steps["closed"]["menu"])[:80])


def assert_menu_stage(m, r, name):
    """Row 2 started on the update it showed ([[pi-consolidation]] #16; Daniel, 2026-11-15:
    the start names the update its row showed, so a run of part 1 between the look and the
    tap cannot change what is staged)."""
    entry = m.get("_press") or {}
    want = dict(MENU[name], _name=name, _entry=entry)
    steps = _menu_steps(m, r, "menustage")
    if steps is None:
        return
    assert_menu_opens(steps, r, want)
    update = (((entry.get("parts") or [{}, {}])[1]) or {}).get("update")
    r.check("menu stage: the entry names the update part 2 would stage", bool(update), repr(update))
    armed, fired = _row(steps["armed"], 2), _row(steps["fired"], 2)
    r.check("menu stage: the first tap on row 2 arms it and says so",
            "armed" in armed.get("cls", "").split() and armed.get("state") == "tap again to start part 2",
            repr(armed))
    r.check("menu stage: ...and arms no other row",
            [x["part"] for x in steps["armed"]["menu"]["rows"] if "armed" in x["cls"].split()] == [2],
            repr(steps["armed"]["menu"]["rows"]))
    r.check("menu stage: the second tap asks part 2, and its answer is on the row",
            fired.get("state") == want["state"] and want["said"] in fired.get("acts", "")
            and "bad" not in fired.get("cls", "").split(), repr(fired))
    r.check("menu stage: the hub was asked to start part 2 on that update, and nothing else",
            m.get("_starts") == [f"2/{update}"], repr(m.get("_starts")))
    r.check("menu stage: close closes it", steps["closed"]["menu"]["open"] is False,
            repr(steps["closed"]["menu"])[:80])


def assert_menu_lapse(m, r, name):
    steps = _menu_steps(m, r, "menulapse")
    if steps is None:
        return
    armed, lapsed = _row(steps["armed"], 1), _row(steps["lapsed"], 1)
    r.check("menu lapse: row 1 was armed", "armed" in armed.get("cls", "").split(), repr(armed))
    r.check("menu lapse: five seconds on, untouched, it has let go",
            "armed" not in lapsed.get("cls", "").split() and lapsed.get("state") == "ready · tap twice",
            repr(lapsed))
    r.check("menu lapse: ...and nothing was asked of the hub", m.get("_starts") == [], repr(m.get("_starts")))
    r.check("menu lapse: the menu is still open", steps["lapsed"]["menu"]["open"] is True,
            repr(steps["lapsed"]["menu"])[:80])


def assert_menu_idle(m, r, name):
    steps = _menu_steps(m, r, "menuidle")
    if steps is None:
        return
    r.check("menu idle: it opened", steps["open"]["menu"]["open"] is True, repr(steps["open"]["menu"])[:80])
    r.check("menu idle: thirty seconds untouched, it closed itself",
            steps["idle"]["menu"]["open"] is False, repr(steps["idle"]["menu"])[:80])
    r.check("menu idle: ...and nothing was asked of the hub", m.get("_starts") == [], repr(m.get("_starts")))


MENU_ASSERT = {"menu": assert_menu, "menulapse": assert_menu_lapse, "menuidle": assert_menu_idle,
               "menustage": assert_menu_stage}
# ⭐ The menu's passes run in a browser whose own zone is NOT the wall's. The page shows every
# time on the wall's clock (`TZ` in app.js) because the wall's box runs in UTC; a time that
# asked the browser instead reads right on a workstation in Berlin, where this tool is run,
# and wrong on the wall — which is how the menu's first cut showed its times an hour early
# there (2026-11-15). Kiritimati is fourteen hours ahead of UTC: the hour is always another,
# and for half of every day so is the date.
MENU_TZ = "Pacific/Kiritimati"
WALL_TZ = "Europe/Berlin"


def wall_when(iso, now_ms):
    """A moment as the page's `pressWhen` must say it: on the wall's clock, whatever the
    browser's own zone is."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(WALL_TZ)
    then = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(tz)
    days = (datetime.fromtimestamp(now_ms / 1000, tz).date() - then.date()).days
    hm = then.strftime("%H:%M")
    if days == 0:
        return f"today {hm}"
    if days == 1:
        return f"yesterday {hm}"
    if 1 < days < 7:
        return f"{then.strftime('%a').lower()} {hm}"
    return f"{then.day} {then.strftime('%b').lower()} {hm}"
# How long the page must run for a menu pass that waits on the menu's own clocks.
MENU_BUDGET_MS = {"menulapse": 16000, "menuidle": 42000}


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
    if scenario in ("gate", "bandpart3"):
        r.check("nodes: something draws through the node", bool(walks),
                f"{len(walks)} walk(s)")

    # ⭐ The rail's endpoints, and this is the assertion that pays for the file. An
    # <svg> is a REPLACED element: its viewBox gives it an intrinsic aspect ratio, so
    # `left` + `right` leaves width `auto`, the ratio wins, and a 34px-tall link comes
    # out 1700px wide. On screen that reads as a styling opinion — a rail that
    # overshoots — not as a broken box, and it is invisible in a diff.
    for kind, w in walks:
        # ⭐ A `par` node is parallel work and has no link BY DESIGN — several jobs in
        # one stage, no order between them ([[hub-parallel-stage-nodes]]). Every
        # other non-first station must have one: a missing rail elsewhere is a
        # broken box, not a claim.
        gaps = [(i, c) for i, c in enumerate(w)
                if (c["link"] is None) != (i == 0 or c.get("par", False))]
        r.check(f"{kind}: the first station and parallel nodes have no link, "
                "every other one does", not gaps, f"wrong at {[i for i, _ in gaps]}")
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
    # ⭐ ONE-STATION walks are in the START set, not exempt from it. Exempting them is
    # how the defect shipped: a lone node kept its whole body inside the track, so its
    # centre sat half a node right of every neighbour's first station — the one lane on
    # the page that did not line up, and precisely the case this work was about.
    lanes = [w for kind, w in walks if kind == "lane"]
    # The parallel block, proven on the fixture that models the real gate: at least
    # two unlinked job nodes, and an ordered station after them that keeps its rail.
    if scenario == "gate":
        shaped = [w for w in lanes
                  if sum(1 for c in w if c.get("par")) >= 2
                  and any(c["link"] is not None and not c.get("par") for c in w)]
        r.check("gate: a parallel stage draws unlinked job nodes and the ordered "
                "station after them keeps its rail", bool(shaped),
                f"{len(shaped)} lane(s) shaped so")
    starts = {w[0]["mid"] for w in lanes}
    r.check("lanes: every walk starts at the same x, one station or seven",
            len(starts) <= 1, str(sorted(starts)))
    ends = {w[-1]["mid"] for w in lanes if len(w) > 1}
    r.check("lanes: every multi-station walk ends at the same x", len(ends) <= 1,
            str(sorted(ends)))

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

    # Under this pass motion is FORCED OFF, so the reduced-motion branch has to be
    # genuinely quiet — not merely un-looked-at.
    a = n.get("armed") or {}
    running = sorted({f"{st}.{part}: {v.split('/')[0]}"
                      for st, parts in a.items() if isinstance(parts, dict)
                      for part, v in parts.items() if v.split("/")[0] != "none"})
    r.check("motion: reduced motion is actually still", not running, str(running))


def assert_jobs(m, r):
    """The job contract stayed GENERIC (ADR-0081).

    Six records the hub has no code for, one per rule of the bar law. Every check
    here fails the day someone teaches app.js what a kopia snapshot is: the point of
    the contract is that a producer joins the wall by emitting a shape, and the only
    way to keep that true is to gate a producer nothing in the renderer names.

    Deterministic by construction — the arc offsets are `100 - fill` written straight
    to the style under forced reduced motion, and the two shapes that must NOT fill
    are asked as existence questions (`data-indet` is there or it is not), which is
    the one kind a DOM dump answers honestly.
    """
    rows = {row["job"]: row for row in (m.get("nodes") or {}).get("rows") or []}
    want = ["backup · nightly", "nix · wallpi", "nixci · pin soak",
            "kestra · dnd-notes", "tts · briefing", "orphan · unattributed"]
    missing = [j for j in want if j not in rows]
    r.check("jobs: every contract record drew a lane", not missing, f"missing {missing}")
    if missing:
        return

    # ⭐ The host is the producer's, never the relay's. This is the assertion that
    # pays for the scenario: `jobRows` files every one of its rows under msa2 by
    # construction, and the contract's whole reason for carrying `host` is that
    # nixci can be pinned while msa2 sleeps.
    hosts = {j: rows[j]["host"] for j in want}
    r.check("jobs: each lane names its OWN box",
            [hosts[j] for j in want[:4]] == ["kopia", "buildpi", "nixci", "msa2"],
            str(hosts))
    # A record with no host says so. Borrowing the relay's name is the bug this
    # replaced, and it is invisible once it happens.
    r.check("jobs: a record with no host draws '?', not a borrowed one",
            hosts["orphan · unattributed"] == "?", hosts["orphan · unattributed"])

    # 1 · counted work fills to its numerator: 3 of 4 is 75, so the offset is 25.
    tank = rows["backup · nightly"]["arcs"][1]
    r.check("jobs: counted work fills to k/n (3 of 4 = 75%)", tank == 25, f"offset {tank}")

    # 2 · a job's own NORM stops at 95 even when the job has overrun it 4x — past
    # its median a build is slower, not nearly done.
    build = rows["nix · wallpi"]["arcs"][1]
    r.check("jobs: an overrun norm caps at 95, never 100", build == 5, f"offset {build}")

    # 3 · a known deadline glides toward it; halfway through the window is ~50, and
    # the elapsed second between fixture and render is the only slack allowed.
    soak = rows["nixci · pin soak"]["arcs"][0]
    r.check("jobs: a known deadline fills to its position in the window",
            48 <= soak <= 52, f"offset {soak}")

    # 4 · no numerator, no bar. The act ORBITS: honest ignorance, drawn as motion
    # rather than as an invented fraction.
    summarise = rows["kestra · dnd-notes"]["indet"][1]
    r.check("jobs: a running act with no numerator orbits", summarise is True,
            "it filled instead")

    # 5 · a record with no acts draws no track at all — and keeps its lane, because
    # "something is running here" is still worth the row.
    tts = rows["tts · briefing"]
    r.check("jobs: no acts means no track", tts["arcs"] == [], str(tts["arcs"]))
    r.check("jobs: a producer's own note wins over the default",
            tts["note"] == "queued behind the morning run", tts["note"])

    # 6 · …and a producer that ships none gets one for free, off the acts alone.
    note = rows["backup · nightly"]["note"]
    r.check("jobs: a producer that ships no note gets the default",
            note == "tank · 3/4", note)


def assert_laps(m, r):
    """Finished work, one way ([[hub-finished-lap]], ADR-0081's amendment).

    Until 2026-09-29 only forge pipelines held a lap and everything else vanished the
    moment it ended. The rule is now the wall's: a lane that finished holds DONE_LAP_S
    after its END, green or red, in place — then draws nothing. Every check reads the
    settled DOM, so none of them depends on time passing during the render: the laps
    that must be gone ended 200 s before the fixture was stamped.
    """
    n = m.get("nodes") or {}
    rows = {row["job"]: row for row in n.get("rows") or []}
    lapped = ["gate · bbbbbbb", "forge · !77", "edgewalk · fix/zigbee2mqtt",
              "lap · passed", "lap · failed", "lap · noted"]
    missing = [j for j in lapped if j not in rows]
    r.check("laps: every lane inside its three minutes drew", not missing,
            f"missing {missing}")
    # ⭐ The re-timing. forge · !76 is still on the wire (ci-stats keeps ten minutes of
    # news) but ended 200 s ago; the old first-sighting clock drew it for a full lap.
    gone = [j for j in ("forge · !76", "lap · over") if j in rows]
    r.check("laps: a lane past its three minutes draws nothing, timed from its end",
            not gone, f"still drawn: {gone}")
    if missing:
        return
    cls = {j: rows[j]["cls"].split() for j in lapped}
    r.check("laps: a passed lane holds green and a failed one red",
            all("done" in cls[j] for j in ("gate · bbbbbbb", "forge · !77",
                                           "lap · passed", "lap · noted"))
            and all("bad" in cls[j] for j in ("edgewalk · fix/zigbee2mqtt", "lap · failed")),
            str(cls))
    gate = rows["gate · bbbbbbb"]
    r.check("laps: the gate on main holds its own lap, on its own box",
            gate["host"] == "nixci" and gate["note"].startswith("✓ passed · "),
            f"{gate['host']} {gate['note']!r}")
    passed, failed, noted = rows["lap · passed"], rows["lap · failed"], rows["lap · noted"]
    r.check("laps: a finished record ticks every station and says it is done",
            passed["st"] == ["ok", "ok"] and passed["note"].startswith("✓ done · "),
            f"{passed['st']} {passed['note']!r}")
    r.check("laps: a failed record marks the station it failed at, and names it",
            failed["st"] == ["ok", "bad"] and failed["note"].startswith("two failed · "),
            f"{failed['st']} {failed['note']!r}")
    r.check("laps: a producer's own word leads the verdict",
            noted["note"].startswith("✓ resolved · ") and noted["host"] == "netbird",
            f"{noted['host']} {noted['note']!r}")
    # Daniel, 2026-09-29: "cut the first station as its a duplicate" — the gate's lap
    # above says what the landing strip's `gate` station used to.
    landing = next((row for row in rows.values() if row["job"].endswith("· landing")), None)
    r.check("laps: the landing strip opens at estate, with no gate station",
            landing is not None and landing["names"] == ["estate", "soak"],
            repr(landing and landing["names"]))
    r.check("laps: the header counts running and done apart",
            n.get("count") == "2 running · 6 done", repr(n.get("count")))


def assert_lapshot(m, r):
    """A hot box over a board of laps ([[hub-finished-lap]]). A lap is finished work, not
    load: counted as running it kept the hot-and-empty note quiet while nothing on the
    board was using the box."""
    n = m.get("nodes") or {}
    r.check("lapshot: a board of laps holds no work, so the hot box says so",
            "nothing on the board claims it" in (n.get("blind") or ""), repr(n.get("blind")))
    r.check("lapshot: the header counts the laps as done and none as running",
            n.get("count") == "6 done", repr(n.get("count")))


def assert_load(m, r):
    """What counts as load, and how a timer's run ends ([[expected-load-shows-load]],
    [[timers-kestra-finished-work]]). The timer rows are hoststats' own, parsed from the
    two outputs systemd gives it (preview.scenario_load), so each check reads the
    collector and the page together.

    Settled DOM only: what must be gone ended 200 s before the fixture was built, and what
    must not have appeared yet began 3 s before it.
    """
    n = m.get("nodes") or {}
    rows = {row["job"]: row for row in n.get("rows") or []}
    nxt = (m.get("panes") or {}).get("next") or []
    announced = [row["what"] for row in nxt]

    # -- expected load: load, and not noise
    r.check("load: expected load announces declared load, measured load and the backups",
            announced == ["estate cleanup", "long-rebuild", "nightly backups · 3 services"],
            repr(announced))
    # ⭐ Asked as "nothing ELSE", never as a list of names to look for: a plumbing row that
    # leaks draws under whatever label its map entry has — none — and a check that looked
    # for `omada-stats` by name passed over it (found by breaking the rule on purpose).
    noise = [w for w in announced
             if w not in ("estate cleanup", "long-rebuild", "nightly backups · 3 services")]
    r.check("load: nothing else is announced — not a quick run, a skip, plumbing or a "
            "unit systemd does not know", not noise, f"announced: {noise}")
    r.check("load: the cache builder is never announced, however long it last built",
            "nixcache builder" not in announced, repr(announced))
    raw = {row["what"]: row["raw"] for row in nxt}
    r.check("load: a unit nobody declared is marked as such where it is announced",
            raw.get("long-rebuild") is True and raw.get("estate cleanup") is False, str(raw))

    # -- in flight: the run, then its three minutes
    drawn = ["WAN speed baseline", "estate cleanup", "SSD trim", "nixcache builder",
             "pibuilder-fetch", "long-rebuild", "backup: forge, gitlab"]
    missing = [j for j in drawn if j not in rows]
    r.check("load: every run that counts drew, running or inside its three minutes",
            not missing, f"missing {missing}; drew {sorted(rows)}")
    r.check("load: a run that ended more than three minutes ago draws nothing, though it "
            "is still on the wire", "old-rebuild" not in rows, repr(sorted(rows)))
    quiet = sorted(j for j in rows if j not in drawn and j != "old-rebuild")
    r.check("load: nothing else drew — not a run under a minute, plumbing, a skip or a "
            "unit systemd does not know", not quiet, f"drawn: {quiet}")
    if missing:
        return
    cls = {j: rows[j]["cls"].split() for j in drawn}
    green, red = ["WAN speed baseline", "long-rebuild"], ["estate cleanup", "nixcache builder",
                                                          "backup: forge, gitlab"]
    live = ["SSD trim", "pibuilder-fetch"]
    r.check("load: a clean exit holds green and a failed one red",
            all("done" in cls[j] for j in green) and all("bad" in cls[j] for j in red),
            str({j: " ".join(c) for j, c in cls.items()}))
    r.check("load: a running row is neither",
            not any({"done", "bad"} & set(cls[j]) for j in live),
            str({j: " ".join(cls[j]) for j in live}))
    r.check("load: a finished timer says it is done, and when",
            rows["WAN speed baseline"]["note"].startswith("✓ done · "),
            repr(rows["WAN speed baseline"]["note"]))
    r.check("load: a failed timer says so in the unit's own word",
            rows["estate cleanup"]["note"].startswith("failed (exit-code) · ")
            and rows["nixcache builder"]["note"].startswith("failed (exit-code) · "),
            f'{rows["estate cleanup"]["note"]!r} {rows["nixcache builder"]["note"]!r}')
    r.check("load: a running declared row keeps what it costs as its note",
            rows["SSD trim"]["note"] == "brief I/O load", repr(rows["SSD trim"]["note"]))
    # ⭐ The one row for every backup: red when one of those that just ended failed, and it
    # names that one — never the backup that ended outside the three minutes.
    backup = rows["backup: forge, gitlab"]
    r.check("load: the backup row names the backup that failed",
            backup["note"].startswith("gitlab failed · "), repr(backup["note"]))
    r.check("load: every one of these rows is msa2's, and none but the backups' draws a track",
            all(rows[j]["host"] == "msa2"
                and (rows[j]["names"] == []) == (j != "backup: forge, gitlab") for j in drawn),
            str({j: (rows[j]["host"], rows[j]["names"]) for j in drawn}))
    # The backups' lap is their stations, ended ([[kopia-backup-progress]]): forge ticked, gitlab
    # crossed, in the order they began.
    r.check("load: the backups' lap ticks the backup that passed and crosses the one that failed",
            backup["names"] == ["forge", "gitlab"] and backup["st"] == ["ok", "bad"],
            f'{backup["names"]} {backup["st"]}')
    r.check("load: the header counts running and done apart",
            n.get("count") == "2 running · 5 done", repr(n.get("count")))


def assert_loadrun(m, r):
    """One row per key ([[timers-kestra-finished-work]]): while a backup runs the row is
    that run. gitlab failed forty seconds before the fixture was built and forge is still
    snapshotting — the row must not be a lap, and must not be two rows. Its stations are both
    ([[kopia-backup-progress]]): forge walking, with nothing on its row to measure it, and
    gitlab crossed beside it, in the order they began."""
    n = m.get("nodes") or {}
    rows = [row for row in n.get("rows") or []]
    backups = [row for row in rows if row["job"].startswith("backup:")]
    r.check("loadrun: a running backup is one live row, naming its backups",
            [row["job"] for row in backups] == ["backup: forge, gitlab"]
            and not {"done", "bad"} & set(backups[0]["cls"].split()),
            repr([(row["job"], row["cls"]) for row in backups]))
    if len(backups) == 1:
        b = backups[0]
        r.check("loadrun: the running backup walks, unmeasured, and the failed one is crossed",
                b["names"] == ["forge", "gitlab"] and b["st"] == ["run", "bad"]
                and b["indet"][0] is True, f'{b["names"]} {b["st"]} {b["indet"]}')
        r.check("loadrun: a backup that has said nothing of its run reads as any act does",
                b["note"].startswith("forge · "), repr(b["note"]))
    r.check("loadrun: nothing is announced — no schedule is inside the hour",
            (m.get("panes") or {}).get("next") == [], repr((m.get("panes") or {}).get("next")))
    r.check("loadrun: the header counts one running and nothing done",
            n.get("count") == "1 running", repr(n.get("count")))


def _backup_row(m, r, name, job):
    """The one backups' row a backup scenario draws, or None — said once if it is not one."""
    rows = [row for row in (m.get("nodes") or {}).get("rows") or [] if row["job"].startswith("backup:")]
    r.check(f"{name}: the backups are one row", [row["job"] for row in rows] == [job],
            repr([row["job"] for row in rows]))
    return rows[0] if len(rows) == 1 else None


def assert_backupfill(m, r):
    """How far a backup is, on its one row ([[kopia-backup-progress]]; Daniel, 2026-12-02: "3. a").
    hoststats' own reading of each job's word (preview.scenario_backupfill): gitlab ended, nextcloud
    43 % into nas's snapshot, forge's snapshot forgebee's own. Settled DOM, reduced motion, so a
    fill is an exact offset (the `jobs` rule)."""
    b = _backup_row(m, r, "backupfill", "backup: gitlab, nextcloud, forge")
    if b is None:
        return
    r.check("backupfill: the row is live while a backup runs, a lap after none does",
            not {"done", "bad"} & set(b["cls"].split()), b["cls"])
    r.check("backupfill: one station a backup, in the order they began",
            b["names"] == ["gitlab", "nextcloud", "forge"], str(b["names"]))
    r.check("backupfill: the backups are parallel work and claim no rail",
            b["par"] == [True, True, True], str(b["par"]))
    r.check("backupfill: the ended one is ticked, the running ones walk",
            b["st"] == ["ok", "run", "run"], str(b["st"]))
    # 140,212 of 326,730 is 42.91 %, so the offset is 57.
    r.check("backupfill: a snapshot fills by the files kopia has gone through of the snapshot before",
            b["indet"][1] is False and b["arcs"][1] == 57, f'{b["indet"]} {b["arcs"]}')
    r.check("backupfill: a backup with nothing to measure orbits",
            b["indet"][2] is True, str(b["indet"]))
    r.check("backupfill: the note says where the first running backup's snapshot is",
            b["note"] == "nas · /tank/nextcloud · 2 of 2", repr(b["note"]))
    r.check("backupfill: every station is the backups' own, on msa2", b["host"] == "msa2", b["host"])
    n = m.get("nodes") or {}
    r.check("backupfill: the header counts one row running", n.get("count") == "1 running",
            repr(n.get("count")))


def assert_backupstep(m, r):
    """A backup between snapshots says its step (preview.scenario_backupstep)."""
    b = _backup_row(m, r, "backupstep", "backup: matrix")
    if b is None:
        return
    r.check("backupstep: the note says the step", b["note"] == "stopping matrix", repr(b["note"]))
    r.check("backupstep: a step is not measured", b["st"] == ["run"] and b["indet"] == [True],
            f'{b["st"]} {b["indet"]}')


def assert_backupunread(m, r):
    """A snapshot whose progress cannot be read says so and is never measured
    (preview.scenario_backupunread)."""
    b = _backup_row(m, r, "backupunread", "backup: craig")
    if b is None:
        return
    r.check("backupunread: the note says where, and that its progress is unread",
            b["note"] == "msa2 · /var/lib/craig · progress unread", repr(b["note"]))
    r.check("backupunread: nothing is measured", b["st"] == ["run"] and b["indet"] == [True],
            f'{b["st"]} {b["indet"]}')
    # A feeds note is cut at 34 characters on the wall (attention's own rule), so what it can say
    # is whose and what — the backup and kopia's progress; the whole reason is on the feed.
    att = [t for t in (m.get("nodes") or {}).get("att") or [] if t.startswith("feeds")]
    r.check("backupunread: the attention pane's feeds row names the backup and kopia's progress",
            any(t.startswith("feedsbackup craig: kopia's progress") for t in att), str(att))


def assert_kestra(m, r):
    """Kestra's flows as lanes, and how a run ends ([[timers-kestra-finished-work]]). The
    fixture is kestra-stats' own `snapshot()` for two search answers in Kestra's shape,
    relayed by hoststats' own relay (preview.scenario_kestra) — so each check reads the
    collector and the page together, and the page has no kestra code to read.

    Settled DOM only: what must be gone ended 200 s before the fixture was built, and what
    must not have appeared yet began 20 s before it.
    """
    n = m.get("nodes") or {}
    order = [row["job"] for row in n.get("rows") or []]
    rows = {row["job"]: row for row in n.get("rows") or []}
    live = ["kestra · edgewalk-artifacts", "kestra · media-rescan"]
    green = ["kestra · calendar-agenda", "kestra · wall-probe"]
    red = ["kestra · exec-heartbeat"]
    drawn = live + green + red
    missing = [j for j in drawn if j not in rows]
    r.check("kestra: every run past a minute drew, running or inside its three minutes",
            not missing, f"missing {missing}; drew {sorted(rows)}")
    # ⭐ Asked as "nothing ELSE", never as a list of names to look for (`load`'s lesson).
    quiet = sorted(j for j in rows if j not in drawn)
    r.check("kestra: nothing else drew — not a run under a minute, a waited-on child, a "
            "doorbell, a killed or a cancelled run, or a lap that is over",
            not quiet, f"drawn: {quiet}")
    announced = [row["what"] for row in (m.get("panes") or {}).get("next") or []]
    r.check("kestra: nothing is announced in expected load", announced == [], repr(announced))
    if missing:
        return
    cls = {j: rows[j]["cls"].split() for j in drawn}
    r.check("kestra: a run that passed holds green and one that failed red",
            all("done" in cls[j] for j in green) and all("bad" in cls[j] for j in red),
            str({j: " ".join(c) for j, c in cls.items()}))
    r.check("kestra: a running flow is neither",
            not any({"done", "bad"} & set(cls[j]) for j in live),
            str({j: " ".join(cls[j]) for j in live}))
    # One station, and no numerator behind it: it orbits rather than filling, and the
    # note is the wall's own — the station and how long, never prose from the collector.
    archive = rows["kestra · edgewalk-artifacts"]
    r.check("kestra: a running flow is one station that orbits, with how long it has run",
            archive["names"] == ["run"] and archive["st"] == ["run"]
            and archive["indet"] == [True] and archive["note"] == "run · 12m",
            f"{archive['names']} {archive['st']} {archive['indet']} {archive['note']!r}")
    probe = rows["kestra · wall-probe"]
    r.check("kestra: a flow that passed ticks its station and says it is done, and when",
            probe["st"] == ["ok"] and probe["note"].startswith("✓ done · "),
            f"{probe['st']} {probe['note']!r}")
    heart = rows["kestra · exec-heartbeat"]
    r.check("kestra: a flow that failed crosses its station and says so",
            heart["st"] == ["bad"] and heart["note"].startswith("run failed · "),
            f"{heart['st']} {heart['note']!r}")
    # Daniel, 2026-10-06: WARNING is what a failure the flow allows leaves — green, and
    # it says so in Kestra's sense rather than passing as a clean run.
    agenda = rows["kestra · calendar-agenda"]
    r.check("kestra: a flow that ended with warnings is green and says so",
            agenda["st"] == ["ok"] and agenda["note"].startswith("✓ done, with warnings · "),
            f"{agenda['st']} {agenda['note']!r}")
    r.check("kestra: every lane is msa2's",
            all(rows[j]["host"] == "msa2" for j in drawn),
            str({j: rows[j]["host"] for j in drawn}))
    # Oldest start first, whatever a run's state: a lane keeps the slot it walked in when
    # it ends, and the doorbell's child sits among the laps that began before it.
    r.check("kestra: a finished lane keeps its slot among the ones still running",
            order == ["kestra · edgewalk-artifacts", "kestra · calendar-agenda",
                      "kestra · wall-probe", "kestra · media-rescan", "kestra · exec-heartbeat"],
            repr(order))
    r.check("kestra: the header counts running and done apart",
            n.get("count") == "2 running · 3 done", repr(n.get("count")))


def assert_ends(m, r):
    """How the producers behind hoststats end ([[hoststats-finished-work]]): the fixture is
    the COLLECTOR's own output for queues the harness builds (preview.scenario_ends), so each
    check here reads producer and page together — obsidianai's messages through the builder
    this page still carries for them, the speech portal through the contract with no code of
    its own.

    Settled DOM only, like `laps`: what must be gone ended 200 s before the fixture was built.
    """
    n = m.get("nodes") or {}
    order = [row["job"] for row in n.get("rows") or []]
    rows = {}
    for row in n.get("rows") or []:
        rows.setdefault(row["job"], row)
    green = ["oai · Guitar practice plan", "tts · ephemeral · higgs"]
    red = ["oai · Weekend trip", "oai · Tax return", "oai · briefing", "tts · audiobook · kokoro"]
    missing = [j for j in green + red if j not in rows]
    r.check("ends: every lane inside its three minutes drew", not missing, f"missing {missing}")
    gone = [j for j in ("oai · Old chat", "tts · briefing · higgs") if j in rows]
    r.check("ends: work that ended more than three minutes ago draws nothing, though it is "
            "still on the wire", not gone, f"still drawn: {gone}")
    if missing:
        return
    cls = {j: rows[j]["cls"].split() for j in green + red}
    r.check("ends: what passed holds green and what failed holds red",
            all("done" in cls[j] for j in green) and all("bad" in cls[j] for j in red),
            str({j: " ".join(c) for j, c in cls.items()}))

    # -- obsidianai: the message's own walk, completed where it stood
    spoken = rows["oai · Guitar practice plan"]
    r.check("ends: a message read aloud ticks every station of its walk and says it is done",
            spoken["names"] == ["transcribe", "reply", "rewrite", "speak"]
            and spoken["st"] == ["ok"] * 4
            and spoken["note"].startswith("✓ done · "),
            f"{spoken['names']} {spoken['st']} {spoken['note']!r}")
    failed = rows["oai · Weekend trip"]
    r.check("ends: a reply that failed crosses its station and names it",
            failed["st"] == ["bad"] and failed["note"].startswith("reply failed · "),
            f"{failed['st']} {failed['note']!r}")
    # ⭐ Daniel, 2026-10-01: a message that ends without an answer is red. The worker could
    # not make the voice note out, so nothing ran at `reply`, `rewrite` or `speak` — they stay
    # unlit rather than ticked, and the lane keeps the stations its room engraved.
    rejected = rows["oai · Tax return"]
    r.check("ends: a voice note that got no answer is red where it stopped, the rest unlit",
            rejected["names"] == ["transcribe", "reply", "rewrite", "speak"]
            and rejected["st"] == ["bad", "wait", "wait", "wait"]
            and rejected["note"].startswith("transcribe failed · "),
            f"{rejected['names']} {rejected['st']} {rejected['note']!r}")
    briefing = rows["oai · briefing"]
    r.check("ends: a briefing delivered without its reading is red at speak",
            briefing["st"] == ["ok", "bad"] and briefing["note"].startswith("speak failed · "),
            f"{briefing['st']} {briefing['note']!r}")
    live = rows.get("oai · Avernus session planning")
    r.check("ends: a message still walking is not a lap",
            live is not None and not {"done", "bad"} & set(live["cls"].split())
            and live["note"].startswith("chat · reply "), repr(live and (live["cls"], live["note"])))
    # A finished strip keeps the slot its walk had: the live reply arrived between two
    # messages that have since ended, and stays between them.
    oai = [j for j in order if j.startswith("oai · ")]
    r.check("ends: a finished strip keeps its slot among the ones still walking",
            oai == ["oai · Guitar practice plan", "oai · Avernus session planning",
                    "oai · Weekend trip", "oai · Tax return", "oai · briefing"], str(oai))

    # -- the contract's producers: no page code, so these read the COLLECTOR's shape
    done, broke = rows["tts · ephemeral · higgs"], rows["tts · audiobook · kokoro"]
    r.check("ends: a render that ended keeps its engine's stations, a failed one red at render",
            done["names"] == ["queue", "card", "render"] and done["st"] == ["ok"] * 3
            and broke["names"] == ["queue", "render"] and broke["st"] == ["ok", "bad"]
            and broke["note"].startswith("render failed · "),
            f"{done['names']} {done['st']} / {broke['names']} {broke['st']} {broke['note']!r}")
    # -- recordings ([[recording-finished-work]]): recording-stats' own snapshot of a GitLab
    #    the harness answers, relayed by hoststats — through the two builders this page
    #    still carries for a session and its track strip.
    rec = {j: rows.get(j) for j in ("rec · meetings", "whisper · meetings", "rec · avernus",
                                    "rec · pirates", "whisper · pirates", "rec · one-shots")}
    lost = [j for j, row in rec.items() if row is None]
    r.check("ends: every recording lane inside its three minutes drew", not lost, f"missing {lost}")
    r.check("ends: a session published more than three minutes ago draws nothing, though it "
            "is still on the wire", "rec · old-campaign" not in rows, "still drawn")
    if not lost:
        ACTS = ["cook", "ingest", "transcribe", "notes", "publish"]
        done = rec["rec · avernus"]
        r.check("ends: a published session ticks all five stations and says it is done",
                done["names"] == ACTS and done["st"] == ["ok"] * 5
                and "done" in done["cls"].split() and done["note"].startswith("✓ done · "),
                f"{done['names']} {done['st']} {done['cls']!r} {done['note']!r}")
        failed = rec["rec · pirates"]
        r.check("ends: a transcription that failed is red at transcribe, nothing lit after it",
                failed["st"] == ["ok", "ok", "bad", "wait", "wait"]
                and "bad" in failed["cls"].split()
                and failed["note"].startswith("transcribe failed · "),
                f"{failed['st']} {failed['cls']!r} {failed['note']!r}")
        tracks = rec["whisper · pirates"]
        r.check("ends: its track strip is red at the speaker it stopped on, the next unlit",
                tracks["names"] == ["daniel", "robin", "senor_spacco"]
                and tracks["st"] == ["ok", "bad", "wait"] and "bad" in tracks["cls"].split()
                and tracks["note"].startswith("robin failed · "),
                f"{tracks['names']} {tracks['st']} {tracks['cls']!r} {tracks['note']!r}")
        unpub = rec["rec · one-shots"]
        r.check("ends: a publish that ran and failed is red at publish",
                unpub["st"] == ["ok", "ok", "ok", "ok", "bad"]
                and unpub["note"].startswith("publish failed · "),
                f"{unpub['st']} {unpub['note']!r}")
        # ⭐ The transcription has ended and the session has not: two lanes, two answers.
        walking, strip = rec["rec · meetings"], rec["whisper · meetings"]
        # ...and its notes job has already failed once: a closed job, newer than the
        # transcription, on a session whose job-file is still pending. One row per key —
        # it is drawn walking, naming the failure, and never also as an ending.
        r.check("ends: a session whose transcription just passed walks on — a live lane, "
                "though a job of it has closed",
                not {"done", "bad"} & set(walking["cls"].split())
                and walking["st"] == ["ok", "ok", "ok", "wait", "wait"]
                and "notes · failed ×1 · push rejected" in walking["note"],
                f"{walking['cls']!r} {walking['st']} {walking['note']!r}")
        r.check("ends: ...while its track strip holds its lap, both speakers ticked",
                strip["names"] == ["daniel", "robin"] and strip["st"] == ["ok", "ok"]
                and "done" in strip["cls"].split() and strip["note"].startswith("✓ done · "),
                f"{strip['names']} {strip['st']} {strip['cls']!r} {strip['note']!r}")
        recs = [j for j in order if j.startswith(("rec · ", "whisper · "))]
        r.check("ends: the recordings keep the collector's order, a track strip under its session",
                recs == ["rec · one-shots", "rec · pirates", "whisper · pirates",
                         "rec · meetings", "whisper · meetings", "rec · avernus"], str(recs))
    # whisper's last job was the track pirates failed on: hoststats says a session owned it
    # (the fixture refuses to build otherwise), so it must not ALSO draw as its own lane.
    twice = [j for j in rows if j.startswith("whisper · ") and j not in rec]
    r.check("ends: a session's finished track draws no whisper lane of its own", not twice,
            f"drawn twice: {twice}")
    r.check("ends: the header counts running and done apart",
            n.get("count") == "2 running · 11 done", repr(n.get("count")))


def assert_whisperlast(m, r, drawn):
    """whisper's LAST job, alone ([[recording-finished-work]]): its lane holds a lap only
    when hoststats has said the job was nobody's. `drawn` False covers the two feeds that
    must draw NOTHING — the collector could not tell (`unread`), and a feed from before it
    stamped anything, where the key is absent: a lap drawn on that absence would draw
    every voice note and every recording track a second time."""
    rows = {row["job"]: row for row in (m.get("nodes") or {}).get("rows") or []}
    lane = rows.get("whisper · interview-2026-10-06.flac")
    if not drawn:
        r.check("whisperlast: a finished job nobody could attribute draws no lane",
                lane is None, repr(lane and (lane["cls"], lane["note"])))
        return
    r.check("whisperlast: a finished job that was nobody's holds its lap", lane is not None,
            f"lanes: {sorted(rows)}")
    if lane is None:
        return
    r.check("whisperlast: one station ticked, the lane done, the minute it ended",
            lane["names"] == ["transcribe"] and lane["st"] == ["ok"]
            and "done" in lane["cls"].split() and lane["note"].startswith("✓ done · ")
            and lane["host"] == "msa2",
            f"{lane['names']} {lane['st']} {lane['cls']!r} {lane['note']!r} {lane['host']!r}")


def assert_ttslanes(m, r):
    """The speech portal's lanes and a whisper wait ([[gpu-work-on-the-wall]]): every shape the
    tts producer emits drew with no hub code, the counted render filled to its pieces, the
    Kokoro run orbited, and both waits read as waits."""
    rows = {row["job"]: row for row in (m.get("nodes") or {}).get("rows") or []}
    want = ["tts · briefing · higgs", "tts · audiobook · kokoro", "tts · ephemeral",
            "whisper · card-vitals-probe.wav"]
    missing = [j for j in want if j not in rows]
    r.check("ttslanes: every lane drew", not missing, f"missing {missing}")
    if missing:
        return
    higgs, kokoro, queued, wj = (rows[j] for j in want)
    r.check("ttslanes: a Higgs render fills to its pieces (3 of 9)",
            len(higgs["arcs"]) == 3 and higgs["arcs"][2] == 67, str(higgs["arcs"]))
    r.check("ttslanes: a Kokoro run has no numerator, so it orbits",
            len(kokoro["indet"]) == 2 and kokoro["indet"][1] is True, str(kokoro["indet"]))
    r.check("ttslanes: a job queued at the portal reads queued",
            "queued" in queued["cls"].split() and queued["note"].startswith("queue queued"),
            f"{queued['cls']!r} {queued['note']!r}")
    r.check("ttslanes: whisper waiting for the card says so, not 'transcribing'",
            "queued" in wj["cls"].split() and wj["note"].startswith("waiting for the card")
            and "1 ahead" in wj["note"], f"{wj['cls']!r} {wj['note']!r}")


def assert_speak(m, r):
    """A spoken answer as its message's last station ([[hub-oai-speak-stage]]): the station
    fills to its render's pieces and says them as pieces, waits the way the render waits, is
    full once rendered — and speech never carries the usage gate's note. The card's own lane
    for the same render still draws."""
    rows = {row["job"]: row for row in (m.get("nodes") or {}).get("rows") or []}
    want = ["oai · Guitar practice plan", "oai · Weekend trip", "oai · Tax return",
            "oai · Avernus — #5 — Recap", "tts · ephemeral · higgs"]
    missing = [j for j in want if j not in rows]
    r.check("speak: every lane drew", not missing, f"missing {missing}")
    if missing:
        return
    speaking, card, queued, posting, lane = (rows[j] for j in want)
    r.check("speak: the station fills to its render's pieces (3 of 22)",
            speaking["arcs"] == [0, 0, 0, 86], str(speaking["arcs"]))
    r.check("speak: the note counts pieces, never seconds",
            speaking["note"].startswith("voice · speak ") and speaking["note"].endswith(" · 3/22"),
            repr(speaking["note"]))
    r.check("speak: a render waiting for the card says so, with how many are ahead",
            "parked" in card["cls"].split()
            and card["note"].startswith("chat · waiting for the card") and "1 ahead" in card["note"],
            f"{card['cls']!r} {card['note']!r}")
    r.check("speak: a queued speech job is never usage-gated",
            queued["note"].startswith("chat · queued") and "usage-gated" not in queued["note"],
            repr(queued["note"]))
    r.check("speak: a rendered answer is full while its audio is posted",
            posting["arcs"][-1] == 4 and posting["note"].endswith("rendered · posting"),
            f"{posting['arcs']} {posting['note']!r}")
    r.check("speak: the card's lane for the render still draws its pieces",
            lane["arcs"] == [0, 0, 86], str(lane["arcs"]))
    briefing = rows.get("oai · briefing")
    r.check("speak: the morning briefing's reading, queued at the portal, is never usage-gated",
            briefing is not None and briefing["note"].startswith("briefing · queued")
            and "usage-gated" not in briefing["note"],
            repr(briefing and briefing["note"]))


def assert_rewrite(m, r):
    """The rewrite for listening as a station of its own ([[hub-oai-listening-stage]]), each moment
    drawn from what hoststats' producers make of obsidianai's queue and the worker's own record:
    queued, under way, done with the card rendering, done but read as written — a yellow tick,
    the lane never red — and the two laps."""
    rows = {row["job"]: row for row in (m.get("nodes") or {}).get("rows") or []}
    want = ["oai · Packing list", "oai · Garden plan", "oai · Tax return", "oai · Weekend trip",
            "oai · Avernus recap", "oai · Wi-Fi notes"]
    missing = [j for j in want if j not in rows]
    r.check("rewrite: every lane drew", not missing, f"missing {missing}")
    if missing:
        return
    queued, rewriting, card, yellow, lap, failed = (rows[j] for j in want)
    r.check("rewrite: every spoken answer walks reply, rewrite, speak",
            all(rows[j]["names"] == ["reply", "rewrite", "speak"] for j in want),
            str({j: rows[j]["names"] for j in want}))
    r.check("rewrite: a reading waiting in its lane waits at the rewrite, never usage-gated",
            queued["st"] == ["ok", "wait", "wait"] and queued["note"].startswith("chat · queued ")
            and "usage-gated" not in queued["note"], f"{queued['st']} {queued['note']!r}")
    r.check("rewrite: the model turn under way orbits at its own station and counts its seconds",
            rewriting["st"] == ["ok", "run", "wait"] and rewriting["indet"][1]
            and re.fullmatch(r"chat · rewrite \d+s", rewriting["note"]) is not None,
            f"{rewriting['st']} {rewriting['indet']} {rewriting['note']!r}")
    r.check("rewrite: once it is done, speak fills from the card (3 of 22)",
            card["st"] == ["ok", "ok", "run"] and card["arcs"][2] == 86
            and card["note"].endswith(" · 3/22"), f"{card['st']} {card['arcs']} {card['note']!r}")
    hues = m.get("nodes", {}).get("hues") or {}
    r.check("rewrite: an answer read as written is a yellow tick, in the warn register's hue",
            yellow["st"] == ["ok", "warn", "run"] and yellow["disc"][1] == hues.get("warn")
            and yellow["disc"][0] == hues.get("ok") != hues.get("warn"),
            f"{yellow['st']} {yellow['disc']} {hues}")
    r.check("rewrite: ...the lane walks on, never red, and its note says why",
            "bad" not in yellow["cls"].split() and yellow["indet"][2]
            and yellow["note"].startswith("chat · speak ")
            and yellow["note"].endswith(" · read as written"),
            f"{yellow['cls']!r} {yellow['note']!r}")
    r.check("rewrite: the lap of one read as written is green, its rewrite still yellow",
            lap["st"] == ["ok", "warn", "ok"] and "done" in lap["cls"].split()
            and lap["note"].startswith("✓ done · "), f"{lap['st']} {lap['cls']!r} {lap['note']!r}")
    r.check("rewrite: the portal failing after the rewrite laps red at speak, the rewrite ticked",
            failed["st"] == ["ok", "ok", "bad"] and "bad" in failed["cls"].split()
            and failed["note"].startswith("speak failed · "),
            f"{failed['st']} {failed['cls']!r} {failed['note']!r}")


def assert_twoanswers(m, r):
    """One turn's two answers ([[hub-oai-two-answers-one-turn]]): what the collector ships for a
    turn whose run was held open draws as one row at each of its moments, and a key the feed
    carries twice — the feed before the change — is drawn once, moves nothing, and is named."""
    rows = (m.get("nodes") or {}).get("rows") or []
    by = {}
    for row in rows:
        by.setdefault(row["job"], []).append(row)
    want = ["oai · One key twice", "oai · Background command test", "oai · Two readings, one turn",
            "oai · Second reading next", "oai · Ended at its backstop", "tts · ephemeral · higgs"]
    missing = [j for j in want if j not in by]
    r.check("twoanswers: every lane drew", not missing, f"missing {missing}")
    if missing:
        return
    r.check("twoanswers: every lane drew once",
            all(len(by[j]) == 1 for j in want), str({j: len(by[j]) for j in want}))
    twice, held, both, gap, stop, card = (by[j][0] for j in want)
    r.check("twoanswers: no row of the zone moved between two renders of one payload",
            m.get("zoneMoves") == [], str(m.get("zoneMoves")))
    notes = m.get("dupNotes") or []
    r.check("twoanswers: the key handed twice is named once, in the console",
            len(notes) == 1 and "oai-c-old:m1" in notes[0], repr(notes))
    r.check("twoanswers: of a key handed twice, the first row is the one drawn",
            twice["st"] == ["ok", "run"], str(twice["st"]))
    r.check("twoanswers: a run held open keeps its reply lit while its first answer is read",
            held["st"] == ["run", "ok", "run"] and held["indet"][0] and held["arcs"][2] == 86
            and held["note"].startswith("chat · reply "),
            f"{held['st']} {held['indet']} {held['arcs']} {held['note']!r}")
    r.check("twoanswers: both readings of one turn wait in one row",
            both["st"] == ["ok", "wait", "wait"] and both["note"].startswith("chat · queued "),
            f"{both['st']} {both['note']!r}")
    r.check("twoanswers: the gap before the second reading still walks",
            gap["st"] == ["ok", "wait", "wait"] and not gap["note"].startswith("✓"),
            f"{gap['st']} {gap['note']!r}")
    r.check("twoanswers: a run ended at its backstop laps red at its reply",
            stop["st"] == ["bad", "ok", "ok"] and "bad" in stop["cls"].split()
            and stop["note"].startswith("reply failed · "),
            f"{stop['st']} {stop['cls']!r} {stop['note']!r}")
    r.check("twoanswers: the card's lane for the reading still draws its pieces",
            card["st"][-1] == "run" and card["arcs"][-1] == 86, f"{card['st']} {card['arcs']}")


def assert_bots(m, r):
    """The usage gate's note, from the side the speak rule must not reach
    ([[hub-briefing-speak-stage]]): a briefing parked on the closed gate, before its Claude
    work has begun, still says it is gated — only a `speak` station never does."""
    rows = {row["job"]: row for row in (m.get("nodes") or {}).get("rows") or []}
    parked = rows.get("oai · briefing")
    r.check("bots: a briefing parked on the gate still says so",
            parked is not None and "usage-gated" in parked["note"]
            and parked["note"].startswith("briefing · queued"),
            repr(parked and parked["note"]))


def assert_netbird(m, r):
    """NetBird's own status page as lanes ([[netbird-status-on-wall]]): every shape the
    statuspage-stats collector emits drew with no hub code, named the vendor as its host,
    and took no hue — an incident is work in flight, not a failed act (Daniel, 2026-09-15:
    no colour by impact)."""
    rows = {row["job"]: row for row in (m.get("nodes") or {}).get("rows") or []}
    want = ["Unavailability of Management service", "Signal service outage",
            "Dashboard unavailable", "Management Service"]
    missing = [j for j in want if j not in rows]
    r.check("netbird: every lane drew", not missing, f"missing {missing}")
    if missing:
        return
    live, walking, lap, comp = (rows[j] for j in want)
    r.check("netbird: each lane names the vendor, not the box that relayed it",
            all(rows[j]["host"] == "netbird" for j in want),
            str({j: rows[j]["host"] for j in want}))
    r.check("netbird: no lane takes a hue",
            not any("bad" in rows[j]["cls"].split() for j in want),
            str({j: rows[j]["cls"] for j in want}))
    # ⭐ An incident has no numerator, no deadline and no norm: the station it is in ORBITS
    # (bar law rule 5), and the wall's own default note ticks how long it has been there.
    r.check("netbird: an open incident walks four stations and orbits the one it is in",
            len(live["indet"]) == 4 and live["indet"] == [True, False, False, False]
            and not live["walked"], str(live["indet"]))
    r.check("netbird: its note is the wall's own, ticking from the update",
            live["note"].startswith("investigating") and "16m" in live["note"], live["note"])
    r.check("netbird: a walk in progress keeps its passed stations lit",
            walking["walked"] and walking["indet"] == [False, False, True, False],
            str(walking["indet"]))
    # The resolved incident is FINISHED work since [[hoststats-finished-work]]: the collector's
    # record carries `ended`, so the wall draws the lap every lane shares — receded, the
    # vendor's own word leading the verdict — instead of a live lane that merely said so.
    r.check("netbird: the resolved lap lights every station and says so, the wall's one way",
            lap["walked"] and not any(lap["indet"]) and len(lap["indet"]) == 4
            and lap["st"] == ["ok"] * 4 and "done" in lap["cls"].split()
            and lap["note"].startswith("✓ resolved · "),
            f"{lap['indet']} {lap['st']} {lap['cls']!r} {lap['note']!r}")
    r.check("netbird: a degraded component draws no track, its status as the note",
            comp["arcs"] == [] and comp["note"] == "partial outage",
            f"{comp['arcs']} {comp['note']!r}")


def _wall_end(eta):
    """app.js endsAt: a print's end as the wall's clock time, with its day when not today's."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Berlin")
    end, today = datetime.fromtimestamp(eta, tz), datetime.now(tz)
    return f"ends {'' if end.date() == today.date() else end.strftime('%a ')}{end:%H:%M}"


def assert_print(m, r):
    """The print face ([[printer-lane-room]], ADR-0081's amendment of 2026-10-23), from
    bambu-stats' own records: a print gets its room — its whole name where the track starts,
    a full-width bar at the printer's own percent, the percent and the time left beside it,
    the layer and the end under it — its lap and its red stay every lane's, and a face the
    wall does not know is the ordinary lane. Exact under reduced motion: setLoad writes the
    bar's truth to the style and tweenReading writes the figure straight through."""
    import time as _time
    rows = {row["job"]: row for row in (m.get("nodes") or {}).get("rows") or []}
    want = ["Bolt_Rifle_-_WH40K_Inspired_Cosplay_Prop", "Benchy", "Gridfinity_Bin_3x2",
            "Tool_Holder_Plate_2", "Cable_Clip_x12", "a face the wall does not know"]
    missing = [j for j in want if j not in rows]
    r.check("print: every record drew a lane", not missing, f"missing {missing}")
    if missing:
        return
    live, lap, paused, prep, nostill, other = (rows[j] for j in want)
    prints = (live, lap, paused, prep, nostill)
    r.check("print: a print draws with its face, an unknown face as the ordinary lane",
            all(p["print"] for p in prints) and other["print"] is None
            and other["names"] == ["fetch", "render"] and other["arcs"][1] == 75,
            str({j: (rows[j]["cls"], rows[j]["names"]) for j in want}))
    if not all(p["print"] for p in prints):
        return
    lp, dp, pp, qp = live["print"], lap["print"], paused["print"], prep["print"]
    r.check("print: each print names its printer",
            [p["host"] for p in prints] == ["H2D", "A1", "P1S", "X1C", "P1P"],
            str([p["host"] for p in prints]))
    # ⭐ The room itself. The name runs from where the track starts and is never cut, and the
    # bar starts there too and its figures end where every track ends — the zone still reads
    # as one ruled list, the print's lane just taller.
    tx, tr = other["track"]["x"], other["track"]["right"]
    r.check("print: the whole name, uncut, where the track starts",
            not lp["jobCut"] and abs(lp["jobX"] - tx) <= 1,
            f"cut={lp['jobCut']} name x={lp['jobX']} track x={tx}")
    r.check("print: the bar and its figures span the track every lane has",
            abs(lp["barX"] - tx) <= 1 and abs(lp["figsRight"] - tr) <= 1
            and live["track"] == other["track"],
            f"bar x={lp['barX']} figures right={lp['figsRight']} track {other['track']} "
            f"print track {live['track']}")
    # The bar is the printer's own percent (Daniel, 2026-10-22), and the figures say it and
    # the time to the printer's own end — 93 min at the look, a few seconds before the render.
    r.check("print: the bar is the printer's percent (24 %)", lp["barPct"] == 24, str(lp["barPct"]))
    r.check("print: the figures are the percent and the time left",
            lp["pct"] == "24" and lp["left"] in ("1h 32m", "1h 31m"), f"{lp['pct']!r} {lp['left']!r}")
    now = _time.time()
    ends = {_wall_end(now + 93 * 60 - back) for back in (0, 60)}
    r.check("print: under the bar, the layer and the end as the wall's clock time",
            live["note"] in {f"layer 13 of 52 · {e}" for e in ends},
            f"{live['note']!r}, the end one of {sorted(ends)}")
    r.check("print: a running print's bar is the lane's live one",
            "on" in live["cls"].split() and "bad" not in live["cls"].split(), live["cls"])
    # Its end is every lane's lap: green, receded, the verdict and the minute — and a finished
    # print stands on no layer.
    r.check("print: a finished print laps green with its bar full",
            "done" in lap["cls"].split() and lap["note"].startswith("✓ done · ")
            and " · layer" not in lap["note"] and dp["barPct"] == 100 and dp["pct"] == "100"
            and dp["left"] == "–", f"{lap['cls']!r} {lap['note']!r} {dp}")
    # A failure that needs a hand is no lap: red while the printer says so, its bar full like
    # every failed bar, and the line says the printer's word and the layer it stopped on; the
    # figure keeps the percent it stopped at. No countdown past a stop.
    r.check("print: a pause the printer raised stands red, with where it stopped",
            "bad" in paused["cls"].split() and "done" not in paused["cls"].split()
            and paused["note"] == "paused · error 0700-8011 · layer 88 of 140"
            and pp["barPct"] == 100 and pp["pct"] == "61" and pp["left"] == "–",
            f"{paused['cls']!r} {paused['note']!r} {pp}")
    # A print that prepares says the step its printer is on, in Bambu's words, where `layer 0
    # of 210` would stand ([[printer-progress-pace]]; Daniel's "5. yes."), and still counts
    # down to its end: the step is bambu-stats' note, which the face leads its line with.
    pends = {_wall_end(now + 148 * 60 - back) for back in (0, 60)}
    r.check("print: a print that prepares says its printer's step, not layer 0",
            prep["note"] in {f"heatbed surface foreign object detection · {e}" for e in pends}
            and "on" in prep["cls"].split() and qp["pct"] == "0"
            and qp["left"] in ("2h 28m", "2h 27m"),
            f"{prep['note']!r} {prep['cls']!r} {qp}, the end one of {sorted(pends)}")
    # ⭐ The camera stills ([[printer-camera-on-wall]]). A print from a printer whose camera probepi
    # reads draws its still at the row's right, 320 px wide (Daniel, 2026-10-23: "4. ok"): the
    # frame's right edge is where every lane's track ends and the name, the bar and its figures end
    # where the frame begins, so the zone's outer edges stay ruled. The picture is the one
    # bambu-stats keeps, served from this origin, loaded; under it the camera's word — how old the
    # picture is, counted live, and why a newer one is missing. The H2D's camera is not read: no
    # still, and the bar the whole track, as above.
    xp, ap_, sp_, np_ = prep["print"], dp, pp, nostill["print"]
    r.check("print: a print whose camera is not read draws no still", lp["still"] is None,
            str(lp["still"]))
    st = xp["still"] or {}
    r.check("print: the still stands at the row's right, 320 px, where every track ends",
            st.get("w") == 320 and abs((st.get("right") or 0) - tr) <= 1
            and abs((xp["figsRight"] or 0) - ((st.get("x") or 0) - 18)) <= 1
            and abs((xp["barX"] or 0) - tx) <= 1 and abs((xp["jobX"] or 0) - tx) <= 1,
            f"still {st} figures right {xp['figsRight']} bar x {xp['barX']} track {tx}..{tr}")
    r.check("print: a running print shows the still bambu-stats keeps, loaded, and its age",
            bool(st.get("loaded")) and re.fullmatch(r"/api/still/x1c-\d{9,11}\.jpg", st.get("src") or "")
            is not None and re.fullmatch(r"camera · [12]m ago", st.get("cap") or "") is not None,
            str(st))
    lst = ap_["still"] or {}
    r.check("print: a finished print keeps its last still through its lap",
            bool(lst.get("loaded")) and re.fullmatch(r"camera · (\d+s|1m) ago", lst.get("cap") or "")
            is not None, str(lst))
    pst = sp_["still"] or {}
    r.check("print: a still that missed says why beside the picture before it, red with its print",
            bool(pst.get("loaded")) and re.fullmatch(r"camera · [67]m ago · no frame within 20 s",
                                                      pst.get("cap") or "") is not None
            and pst.get("frame") != st.get("frame"), f"{pst} beside {st.get('frame')}")
    nst = np_["still"] or {}
    r.check("print: a camera with no still yet says so, in an empty frame",
            nst.get("none") is True and nst.get("src") is None and nst.get("cap") == "camera · no still yet"
            and nst.get("w") == 320, str(nst))
    # ⭐ The still is the way to its camera live ([[printer-camera-live-view]]; Daniel: "If I click a
    # cams still image on home that cam can already be active"): the whole frame, picture and caption,
    # one link to the cams page with that printer's camera on — running, in its lap, red, or empty.
    gos = {name: (s or {}).get("go") for name, s in
           (("x1c", st), ("a1", lst), ("p1s", pst), ("p1p", nst))}
    r.check("print: every still opens its own camera on the cams page",
            all(href == f"/cams.html?cam={name}" for name, href in gos.items()), str(gos))
    r.check("print: the link lies over the whole frame, picture and caption",
            all((s or {}).get("goCovers") is True for s in (st, lst, pst, nst)),
            str([(s or {}).get("goCovers") for s in (st, lst, pst, nst)]))


# ── the band: one part's walk ([[pi-consolidation]] #37) ───────────────────────────────────
#
# What the band shows of a press, held against the entry the page was fed — which the press's
# own feed.py composed, from walks its own walk.py made and moved. Every scene here runs in a
# browser whose zone is not the wall's (MENU_TZ): the band shows three kinds of time — when a
# product was made, since when a hold stands, when the services are expected back — and each
# is the wall's clock.

BAND_NODE_PX = 46         # a station's node: half again the old band's 30 (ADR-0102, 2026-11-15)
BAND_TEETH = ["1 · prepared", "2 · staged", "3 · live"]
BAND_NODE_ST = {"wait": "todo", "on": "run", "done": "ok", "bad": "bad", "skip": "skip"}


def _band(m):
    return (m.get("nodes") or {}).get("band") or {}


def _lad(m):
    return (m.get("nodes") or {}).get("ladder") or []


def _lit(m):
    return [c["name"] for c in _lad(m) if c["st"] == "run"]


def _run(m):
    """The run the entry names as in flight or last ended."""
    return (m.get("_press") or {}).get("run") or {}


def _hold(m):
    return ((m.get("_press") or {}).get("stands") or {}).get("hold") or {}


def wall_hm(epoch_s):
    """A moment as the page's `fmtT` must say it: HH:MM on the wall's clock."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.fromtimestamp(epoch_s, ZoneInfo(WALL_TZ)).strftime("%H:%M")


def band_dur(s):
    """A station's own length as the band says it: 38s, 1m 52s, 1h 04m."""
    s = max(0, round(s))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60:02d}s"
    return f"{s // 3600}h {s % 3600 // 60:02d}m"


def band_fact(act):
    """The one line under a station, from the station's own words."""
    st = act.get("st")
    if st == "done":
        return " · ".join(x for x in (act.get("did"), band_dur(act["took_s"])
                                      if isinstance(act.get("took_s"), int) else None) if x)
    if st == "on":
        return (f"{act['k']} of {act['n']}" if act.get("k") is not None and act.get("n")
                else act.get("doing") or "")
    if st == "bad":
        return act.get("failed") or "failed"
    if st == "skip":
        return "passed over"
    return act.get("will") or ""


def assert_band_shut(m, r, why):
    n = m.get("nodes") or {}
    r.check(f"band: shut — {why}", n.get("bandHidden") is True, repr(n.get("bandHidden")))
    r.check("band: ...and no walk is drawn with it", n.get("ladder") is None,
            f"{len(n.get('ladder') or [])} stations")


def assert_band_walk(m, r, run, part, name):
    """The band is open and draws THIS run's walk: every station the part wrote, in its order,
    on one level, each in its own state with its own line under it, under three teeth."""
    n, b, lad = m.get("nodes") or {}, _band(m), _lad(m)
    r.check("band: open", n.get("bandHidden") is False, repr(n.get("bandHidden")))
    if not b:
        return
    acts = run.get("acts") or []
    r.check("band: its head names the part", b.get("what") == f"press · part {part} of 3 · {name}",
            repr(b.get("what")))
    r.check("band: every station of the run's own walk, in its order, by name",
            [c["name"] for c in lad] == [a["name"] for a in acts],
            f"{[c['name'] for c in lad]}")
    r.check("band: each station in the state its part wrote",
            [c["st"] for c in lad] == [BAND_NODE_ST.get(a["st"]) for a in acts],
            str([c["st"] for c in lad]))
    r.check("band: no valley — every station on one level", len({c["y"] for c in lad}) == 1,
            str(sorted({c["y"] for c in lad})))
    r.check(f"band: a node is {BAND_NODE_PX} px", {c["d"] for c in lad} == {BAND_NODE_PX},
            str(sorted({c["d"] for c in lad})))
    facts = b.get("facts") or []
    want = [band_fact(a) for a in acts]
    r.check("band: one line under each station, the station's own", [f["fact"] for f in facts] == want,
            f"{[f['fact'] for f in facts]} want {want}")
    cut = [f["name"] for f in facts if f["cut"] or f["nameCut"]]
    r.check("band: no name and no line under one is cut", not cut, str(cut))
    r.check("band: the lines under the stations stand on one level, box or step",
            len({f["y"] for f in facts}) == 1, str(sorted({f["y"] for f in facts})))
    r.check("band: a box is marked a box, a step between boxes is not",
            [f["box"] for f in facts] == [bool(a.get("box")) for a in acts],
            str([f["box"] for f in facts]))
    spans = []
    for a in acts:
        if not spans or spans[-1] != a["ph"]:
            spans.append(a["ph"])
    r.check("band: its spans are the walk's, each named once",
            [s.split(" · back ~")[0] for s in b.get("spans") or []] == spans, str(b.get("spans")))
    teeth = b.get("teeth") or []
    r.check("band: three teeth, the update's three products", [t["word"] for t in teeth] == BAND_TEETH,
            str([t["word"] for t in teeth]))
    r.check("band: no tooth's time is cut", not any(t["whenCut"] for t in teeth),
            str([t["when"] for t in teeth if t["whenCut"]]))


def _teeth(m, r, states, whens):
    teeth = _band(m).get("teeth") or []
    r.check(f"band: its teeth are {', '.join(states)}", [t["st"] for t in teeth] == states,
            str([t["st"] for t in teeth]))
    r.check("band: each tooth says when its product was made, on the wall's clock, or what "
            "its part is doing", [t["when"] for t in teeth] == whens,
            f"{[t['when'] for t in teeth]} want {whens}")


def _made(m, run, key):
    """When a product of the run's update was made, as a tooth must say it."""
    return wall_when(run["update"][key], _band(m).get("nowMs", 0))


def assert_bandpart1(m, r):
    run, b = _run(m), _band(m)
    assert_band_walk(m, r, run, 1, "prepare")
    r.check("part 1: the head says the station it is at", b.get("station") == "kopia", repr(b.get("station")))
    r.check("part 1: how long it has run, and how long here",
            re.fullmatch(r"7m · here \d+m", b.get("elapsed", "")) is not None, repr(b.get("elapsed")))
    r.check("part 1: it carries no update yet and says so", b.get("update") == "preparing an update",
            repr(b.get("update")))
    _teeth(m, r, ["on", "todo", "todo"], ["running", "", ""])
    r.check("part 1: its one running station is lit", _lit(m) == ["kopia"], str(_lit(m)))
    lit = [c for c in _lad(m) if c["st"] == "run"]
    r.check("part 1: it fills by its usual length instead of orbiting",
            bool(lit) and lit[0]["indet"] is False, str(lit))
    r.check("part 1: with no sentence of the part's, the line says what the station is called",
            b.get("now") == "building kopia", repr(b.get("now")))
    r.check("part 1: next is the three stations ahead",
            b.get("next") == "building msa2, building nixci, then building wallbee", repr(b.get("next")))
    r.check("part 1: no verdict on a run in flight", b.get("verdict") == "", repr(b.get("verdict")))
    r.check("part 1: no line by hand", b.get("noteShown") is False, repr(b.get("note")))


def assert_bandshort(m, r):
    assert_band_shut(m, r, "part 1 has run under a minute")
    r.check("short: the chip says the part is running", m["chip"]["val"] == "part 1 · kopia",
            repr(m["chip"]["val"]))


def assert_banddone1(m, r):
    run, b = _run(m), _band(m)
    assert_band_walk(m, r, run, 1, "prepare")
    r.check("done 1: the head says its product, made", b.get("station") == "prepared ✓", repr(b.get("station")))
    r.check("done 1: in the ok hue", b.get("verdict") == "green", repr(b.get("verdict")))
    r.check("done 1: how long the run took", b.get("elapsed") == "11m", repr(b.get("elapsed")))
    _teeth(m, r, ["ok", "todo", "todo"], [_made(m, run, "prepared"), "", ""])
    r.check("done 1: the update it made is named", b.get("update") == f"the update prepared {_made(m, run, 'prepared')}",
            repr(b.get("update")))
    r.check("done 1: nothing is lit", _lit(m) == [], str(_lit(m)))
    r.check("done 1: nothing is said to come next", b.get("next") == "nothing — this part is done",
            repr(b.get("next")))


def assert_bandfailed(m, r):
    run, b = _run(m), _band(m)
    assert_band_walk(m, r, run, 1, "prepare")
    r.check("failed: the head says how the run ended, in the part's word",
            b.get("station") == "not prepared", repr(b.get("station")))
    r.check("failed: in the alarm hue", b.get("verdict") == "red", repr(b.get("verdict")))
    _teeth(m, r, ["bad", "todo", "todo"], ["not prepared", "", ""])
    teeth = b.get("teeth") or [{}]
    r.check("failed: the tooth it did not make stands taller", teeth[0].get("h") == 9, str(teeth[0].get("h")))
    r.check("failed: ...and the three teeth's words stay on one line",
            len({t["wordY"] for t in teeth}) == 1, str([t.get("wordY") for t in teeth]))
    lad = _lad(m)
    r.check("failed: red at its own station", [c["name"] for c in lad if c["st"] == "bad"] == ["repos"],
            str([c["name"] for c in lad if c["st"] == "bad"]))
    r.check("failed: the box it passed over is neither done nor running",
            [c["name"] for c in lad if c["st"] == "skip"] == ["wallbee"],
            str([c["name"] for c in lad if c["st"] == "skip"]))
    r.check("failed: the line under the walk is the run's own reason, whole",
            b.get("now") == "wallbee: its repo was not read — HTTP 401", repr(b.get("now")))
    r.check("failed: nothing is said to come next", b.get("next") == "nothing — the run stopped here",
            repr(b.get("next")))
    r.check("failed: a run that touched nothing prints no command", b.get("noteShown") is False,
            repr(b.get("note")))


def assert_bandpart2(m, r):
    run, b = _run(m), _band(m)
    assert_band_walk(m, r, run, 2, "stage")
    r.check("part 2: the head is the part's own headline, which counts the boxes",
            b.get("station") == "3 of 6 staged", repr(b.get("station")))
    _teeth(m, r, ["ok", "on", "todo"], [_made(m, run, "prepared"), "running", ""])
    r.check("part 2: the boxes that work side by side are all lit",
            _lit(m) == ["msa2", "wallbee", "forgebee"], str(_lit(m)))
    lit = [c for c in _lad(m) if c["st"] == "run"]
    r.check("part 2: and each fills by itself", len({c["arc"] for c in lit}) == len(lit) == 3
            and not any(c["indet"] for c in lit), str([(c["name"], c["arc"], c["indet"]) for c in lit]))
    r.check("part 2: the line under the walk is the part's own sentence", b.get("now") == run.get("detail"),
            repr(b.get("now")))
    r.check("part 2: with nothing waiting, next says how the part ends",
            b.get("next") == "nothing more — the part ends when these are done", repr(b.get("next")))
    r.check("part 2: the chip says the same headline", m["chip"]["val"] == "part 2 · 3 of 6 staged",
            repr(m["chip"]["val"]))


def assert_band_hold(m, r, part, name, box):
    """A hold's picture: the run the hold carries, red, with the way to lift it — and it is
    there long after any three minutes."""
    hold, b = _hold(m), _band(m)
    run = hold.get("run") or {}
    assert_band_walk(m, r, run, part, name)
    r.check("hold: the head says where the press is held", b.get("station") == f"held at {box}",
            repr(b.get("station")))
    r.check("hold: in the alarm hue", b.get("verdict") == "red", repr(b.get("verdict")))
    r.check("hold: since when, on the wall's clock",
            b.get("elapsed") == "since " + wall_when(hold.get("at"), b.get("nowMs", 0)), repr(b.get("elapsed")))
    lad = _lad(m)
    r.check("hold: red at the box it stopped at", [c["name"] for c in lad if c["st"] == "bad"] == [box],
            str([c["name"] for c in lad if c["st"] == "bad"]))
    r.check("hold: nothing is lit", _lit(m) == [], str(_lit(m)))
    r.check("hold: the line under the walk is the part's own sentence", b.get("now") == run.get("detail"),
            repr(b.get("now")))
    r.check("hold: nothing comes next", b.get("next") == "nothing — the press is held here", repr(b.get("next")))
    r.check("hold: the command that lifts it, by hand",
            b.get("noteShown") is True and b.get("noteK") == "by hand" and b.get("note") == hold.get("lift"),
            repr((b.get("noteShown"), b.get("noteK"), b.get("note"))))
    from datetime import datetime, timezone
    ended = datetime.strptime(run["ended"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    r.check("hold: it stays — the run ended far more than three minutes ago",
            b.get("nowMs", 0) / 1000 - ended > 30 * 60, f"{round(b.get('nowMs', 0) / 1000 - ended)} s ago")
    r.check("hold: the chip is red with the same box", m["chip"]["val"] == f"held · {box}", repr(m["chip"]["val"]))


def assert_bandhalf(m, r):
    assert_band_hold(m, r, 2, "stage", "wallbee")
    _teeth(m, r, ["ok", "bad", "todo"], [_made(m, _hold(m)["run"], "prepared"), "held", ""])


def assert_bandheld(m, r):
    assert_band_hold(m, r, 3, "go live", "kopia")
    run = _hold(m)["run"]
    _teeth(m, r, ["ok", "ok", "bad"], [_made(m, run, "prepared"), _made(m, run, "staged"), "held"])


def assert_bandheldrun(m, r):
    """Part 1 runs under the hold, long enough to be load: the entry's run is part 1's, and
    the band is still the hold's."""
    from datetime import datetime, timezone
    run = _run(m)
    began = datetime.strptime(run["started"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    r.check("held, part 1 running: the entry's run in flight is part 1's, with its stations, "
            "and has run more than a minute",
            # Nine: the repos, what moves, the six boxes, the views (hosts/msa2/press/walk.py).
            (run.get("part"), run.get("outcome"), len(run.get("acts") or [])) == (1, "running", 9)
            and _band(m).get("nowMs", 0) / 1000 - began > 60, repr((run.get("part"), run.get("outcome"))))
    assert_bandheld(m, r)


def assert_bandcrashed(m, r):
    run, b = _run(m), _band(m)
    r.check("crashed: the press says the run did not end well, and no station of it went bad",
            run.get("ok") is False and not any(a["st"] == "bad" for a in run.get("acts") or []),
            repr((run.get("ok"), [a["st"] for a in run.get("acts") or []])))
    assert_band_walk(m, r, run, 1, "prepare")
    r.check("crashed: the head says how it ended, in the part's word", b.get("station") == "crashed",
            repr(b.get("station")))
    r.check("crashed: in the alarm hue", b.get("verdict") == "red", repr(b.get("verdict")))
    _teeth(m, r, ["bad", "todo", "todo"], ["crashed", "", ""])
    r.check("crashed: the line under the walk is the run's own reason",
            b.get("now") == "it crashed: KeyError: 'attr'", repr(b.get("now")))


def assert_banddied(m, r):
    run = _run(m)
    r.check("died: the entry tells the run as died, with no moment it ended at",
            (run.get("outcome"), run.get("ok"), run.get("ended")) == ("died", False, None),
            repr((run.get("outcome"), run.get("ok"), run.get("ended"))))
    r.check("died: the station it left running is told as bad",
            [a["name"] for a in run.get("acts") or [] if a["st"] == "bad"] == ["nas"],
            str([a["st"] for a in run.get("acts") or []]))
    assert_band_shut(m, r, "a run that names no end has no three minutes to time")


def _back(m):
    """When the services are expected back, from the entry: what is left of the running station
    that keeps them off, by its usual length, and the usual length of every such one ahead."""
    acts = _run(m).get("acts") or []
    on = next(a for a in acts if a["st"] == "on" and a.get("down"))
    ahead = [a for a in acts if a["st"] == "wait" and a.get("down")]
    return on["since"] + on["typical_s"] + sum(a["typical_s"] for a in ahead)


def assert_bandpart3(m, r):
    run, b = _run(m), _band(m)
    assert_band_walk(m, r, run, 3, "go live")
    r.check("part 3: the head says the box it is at", b.get("station") == "kopia", repr(b.get("station")))
    _teeth(m, r, ["ok", "ok", "on"], [_made(m, run, "prepared"), _made(m, run, "staged"), "running"])
    want = f"services off · back ~{wall_hm(_back(m))}"
    r.check("part 3: the span the services are off in says when they are expected back, "
            "on the wall's clock", (b.get("spans") or [""])[0] == want, f"{b.get('spans')} want {want!r}")
    r.check("part 3: the line under the walk is the part's own sentence", b.get("now") == run.get("detail"),
            repr(b.get("now")))
    r.check("part 3: next is the three stations ahead",
            b.get("next") == "the msa2 reboot, the estate turning green, then the nixci reboot",
            repr(b.get("next")))
    # The reds are the press's own doing while a station keeps the services off.
    t = m["verdictText"]
    r.check("part 3: the spine's verdict explains the reds, in the station's own words",
            re.fullmatch(r"\d+ down · expected — the press: the kopia reboot", t) is not None, t)
    r.check("part 3: ...and does not alarm at them", m["verdictBad"] is False, repr(m["verdictBad"]))
    rows = [t for t in (m.get("nodes") or {}).get("att") or [] if t.startswith("feeds")]
    r.check("part 3: the feeds' notes are one row", len(rows) == 1, str(rows))
    r.check("part 3: it says they are expected, and of which station",
            bool(rows) and "13 down · expected — the press: the kopia reboot" in rows[0], str(rows))
    r.check("part 3: it counts them by source",
            bool(rows) and "recordings 9" in rows[0] and "ci 3" in rows[0], str(rows))


def assert_bandnoback(m, r):
    run, b = _run(m), _band(m)
    assert_band_walk(m, r, run, 3, "go live")
    no_usual = [a["name"] for a in run.get("acts") or [] if a.get("down") and not a.get("typical_s")]
    r.check("no back: one station that keeps the services off has no usual length",
            no_usual == ["green"], str(no_usual))
    r.check("no back: so nothing is said of when they are back",
            b.get("spans") == ["services off", "the other three"], str(b.get("spans")))


def assert_bandlate(m, r):
    run, b = _run(m), _band(m)
    assert_band_walk(m, r, run, 3, "go live")
    acts = run.get("acts") or []
    on = next(a for a in acts if a["st"] == "on")
    ahead = sum(a["typical_s"] for a in acts if a["st"] == "wait" and a.get("down"))
    now = b.get("nowMs", 0) / 1000
    r.check("late: the running station has outrun its usual length",
            now - on["since"] > on["typical_s"], f"{round(now - on['since'])} s of ~{on['typical_s']}")
    # The page drew within the last second or two: either minute is its own clock's.
    want = {f"services off · back ~{wall_hm(t + ahead)}" for t in (now - 2, now)}
    r.check("late: so the services are expected back in what is still ahead, from now",
            (b.get("spans") or [""])[0] in want, f"{b.get('spans')} want one of {sorted(want)}")


def assert_bandcount(m, r):
    run, b = _run(m), _band(m)
    assert_band_walk(m, r, run, 3, "go live")
    lit = [c for c in _lad(m) if c["st"] == "run"]
    r.check("count: the backup station is lit", [c["name"] for c in lit] == ["backup"], str(lit))
    r.check("count: and it fills, 6 of 17, instead of orbiting",
            bool(lit) and lit[0]["indet"] is False and 60 <= lit[0]["arc"] <= 70, str(lit))
    r.check("count: its line says the count",
            [f["fact"] for f in b.get("facts") or [] if f["name"] == "backup"] == ["6 of 17"],
            str(b.get("facts")))


def assert_bandup(m, r):
    run, b = _run(m), _band(m)
    assert_band_walk(m, r, run, 3, "go live")
    r.check("up: the head says the box it is at", b.get("station") == "nixci", repr(b.get("station")))
    r.check("up: past the span, nothing is said of when the services are back",
            b.get("spans") == ["services off", "the other three"], str(b.get("spans")))
    t = m["verdictText"]
    r.check("up: with the services back the reds alarm again",
            m["verdictBad"] is True and "expected" not in t, t)
    rows = [t for t in (m.get("nodes") or {}).get("att") or [] if t.startswith("feeds")]
    r.check("up: every note of the feeds has its row", len(rows) == 13, str(len(rows)))
    r.check("up: and none says expected", not any("expected" in t for t in rows), str(rows[:2]))


def assert_bandblind(m, r):
    """The hub's box rebooting, seen: the calm line, nothing alarming yet."""
    b = _band(m)
    r.check("blind: the band stays open with the hub gone", b.get("away") is True, repr(b.get("away")))
    r.check("blind: it says why, in the station's own words",
            re.fullmatch(r"the msa2 reboot — the wall is blind until it is back · \d+s", b.get("blind", ""))
            is not None, repr(b.get("blind")))
    r.check("blind: it is not alarming yet", b.get("overdue") is False, repr(b.get("overdue")))
    r.check("blind: the station that takes the hub is the one lit", _lit(m) == ["msa2"], str(_lit(m)))


def assert_bandoverdue(m, r):
    """The same, and it never comes back: past the bound the line reads as broken."""
    b = _band(m)
    r.check("overdue: past the bound the band alarms by itself", b.get("overdue") is True, repr(b.get("overdue")))
    r.check("overdue: it says the box has not come back, and what was expected",
            re.fullmatch(r"msa2 has not come back in \d+m — expected ~5m", b.get("blind", "")) is not None,
            repr(b.get("blind")))
    r.check("overdue: the page's own banner says the hub is gone",
            (m.get("nodes") or {}).get("offline") is True, repr((m.get("nodes") or {}).get("offline")))


def assert_bandquiet(m, r):
    """No word at a station that announced nothing: said, and calm."""
    b = _band(m)
    r.check("quiet: the band's own age read speaks", b.get("away") is True, repr(b.get("away")))
    r.check("quiet: it says how long, and that this is the run as it last stood",
            re.fullmatch(r"no word from msa2 for \d+s — this is the run as it last stood", b.get("blind", ""))
            is not None, repr(b.get("blind")))
    r.check("quiet: it is not alarming yet", b.get("overdue") is False, repr(b.get("overdue")))


def assert_bandquietover(m, r):
    """The same past the bound, with no latch ever armed."""
    b = _band(m)
    r.check("quiet over: past the bound the band alarms by itself", b.get("overdue") is True,
            repr(b.get("overdue")))
    r.check("quiet over: it names the station it stopped at",
            re.fullmatch(r"no word from msa2 for \d+m, last at backup — no press explains this",
                         b.get("blind", "")) is not None, repr(b.get("blind")))


WALL_CALM = "the wallbee reboot — this wall goes dark and comes back by itself in about a minute"


def _fact(m, name):
    """The one line under the station of that name, as the band draws it."""
    return [f["fact"] for f in _band(m).get("facts") or [] if f["name"] == name]


def _began_vs_load(m):
    """(the running `wall` station's start, the page's load), in seconds — the page's rule for
    the calm line compares the two."""
    on = [a for a in _run(m).get("acts") or [] if a.get("st") == "on" and a.get("wall")]
    return (on[0].get("since") if on else None), m.get("pageLoadedS")


def assert_bandwall(m, r):
    """On the wall, the beat before its own box's reboot: the calm line over the dimmed walk."""
    run, b = _run(m), _band(m)
    r.check("wall: the page took itself for the wall", m.get("isWall") is True, repr(m.get("isWall")))
    began, loaded = _began_vs_load(m)
    r.check("wall: wallbee's station began after this page loaded, as on the wall",
            isinstance(began, (int, float)) and isinstance(loaded, (int, float)) and loaded < began,
            f"began {began}, page loaded {loaded}")
    assert_band_walk(m, r, run, 3, "go live")
    r.check("wall: the station that takes the wall's own screen is the one lit",
            _lit(m) == ["wallbee"], str(_lit(m)))
    r.check("wall: the walk is dimmed", b.get("away") is True, repr(b.get("away")))
    r.check("wall: the calm line says what is about to happen, in the station's own words",
            b.get("blind") == WALL_CALM, repr(b.get("blind")))
    r.check("wall: it is not an alarm", b.get("overdue") is False, repr(b.get("overdue")))
    r.check("wall: the station keeps its own line under it",
            _fact(m, "wallbee") == [preview.WALL_BEAT], str(_fact(m, "wallbee")))


def assert_bandwalldesk(m, r):
    """The same beat on a workstation, whose screen stays lit: no calm line, the station's own."""
    run, b = _run(m), _band(m)
    r.check("desk: the page is not the wall", m.get("isWall") is False, repr(m.get("isWall")))
    assert_band_walk(m, r, run, 3, "go live")
    r.check("desk: wallbee is lit", _lit(m) == ["wallbee"], str(_lit(m)))
    r.check("desk: the walk is not dimmed and no calm line is drawn",
            b.get("away") is False and b.get("blind") == "", repr((b.get("away"), b.get("blind"))))
    r.check("desk: the station's own line says the beat",
            _fact(m, "wallbee") == [preview.WALL_BEAT], str(_fact(m, "wallbee")))


def assert_bandwallreturned(m, r):
    """On the wall, a kiosk back before the press read wallbee back: the station still runs, but
    it began before this page loaded — no calm line, the station's own line."""
    b = _band(m)
    r.check("wall returned: the page took itself for the wall", m.get("isWall") is True,
            repr(m.get("isWall")))
    began, loaded = _began_vs_load(m)
    r.check("wall returned: wallbee's station still runs, and began before this page loaded",
            _lit(m) == ["wallbee"] and isinstance(began, (int, float))
            and isinstance(loaded, (int, float)) and began < loaded,
            f"lit {_lit(m)}, began {began}, page loaded {loaded}")
    r.check("wall returned: no calm line says the wall goes dark — the walk not dimmed",
            b.get("away") is False and b.get("blind") == "", repr((b.get("away"), b.get("blind"))))
    r.check("wall returned: the station keeps its own line",
            _fact(m, "wallbee") == [preview.WALL_AWAY], str(_fact(m, "wallbee")))


def assert_bandwallback(m, r):
    """On the wall, back: wallbee done and forgebee's turn running — no calm line."""
    run, b = _run(m), _band(m)
    r.check("wall back: the page took itself for the wall", m.get("isWall") is True, repr(m.get("isWall")))
    assert_band_walk(m, r, run, 3, "go live")
    r.check("wall back: forgebee is lit and wallbee is done",
            _lit(m) == ["forgebee"]
            and [c["st"] for c in _lad(m) if c["name"] == "wallbee"] == ["ok"], str(_lit(m)))
    r.check("wall back: no calm line, the walk not dimmed",
            b.get("away") is False and b.get("blind") == "", repr((b.get("away"), b.get("blind"))))


def assert_bandwallrefused(m, r):
    """On the wall, wallbee's reboot refused: the ended run, red — and no calm line."""
    run, b = _run(m), _band(m)
    r.check("wall refused: the page took itself for the wall", m.get("isWall") is True,
            repr(m.get("isWall")))
    r.check("wall refused: the run ended not live, by the press's own word",
            (run.get("outcome"), run.get("ok")) == ("not live", False),
            repr((run.get("outcome"), run.get("ok"))))
    assert_band_walk(m, r, run, 3, "go live")
    r.check("wall refused: red, at wallbee, in its own words",
            b.get("verdict") == "red" and _fact(m, "wallbee") == ["reboot refused"],
            repr((b.get("verdict"), _fact(m, "wallbee"))))
    r.check("wall refused: no calm line for a reboot that is not coming",
            b.get("away") is False and b.get("blind") == "", repr((b.get("away"), b.get("blind"))))


def _watch_read(m):
    return (m.get("estateAge"), m.get("estateAgeBad"), m.get("spineStale"))


def assert_bandwatch(m, r):
    """Gatus away with wallbee's station running: stale, and said to be the press's doing."""
    r.check("watch: the page is a workstation", m.get("isWall") is False, repr(m.get("isWall")))
    r.check("watch: wallbee is lit", _lit(m) == ["wallbee"], str(_lit(m)))
    r.check("watch: the spine keeps its last read, stale", m.get("spineStale") is True,
            repr(_watch_read(m)))
    r.check("watch: its caption says the press took Gatus, in the station's own words",
            m.get("estateAge") == "unreachable · expected — the press: the wallbee reboot",
            repr(_watch_read(m)))
    r.check("watch: and does not alarm", m.get("estateAgeBad") is False, repr(_watch_read(m)))


def assert_bandwatchover(m, r):
    """The same past the blind window's bound: the alarm, with the number attached."""
    r.check("watch over: the spine is stale", m.get("spineStale") is True, repr(_watch_read(m)))
    r.check("watch over: the caption says wallbee has not come back, and for how long",
            re.fullmatch(r"unreachable · wallbee has not come back in \d+m", m.get("estateAge") or "")
            is not None, repr(_watch_read(m)))
    r.check("watch over: in the alarm hue", m.get("estateAgeBad") is True, repr(_watch_read(m)))


def assert_bandwatchturns(m, r):
    """The bound passed after the estate's last read failed: the caption turned by itself, on
    the host feed's beat, with no read of the estate in between."""
    on = [a for a in _run(m).get("acts") or [] if a.get("st") == "on"]
    s = _band(m).get("nowMs", 0) / 1000 - on[0]["since"] if on and on[0].get("watch") else None
    r.check("watch turns: wallbee's station passed the bound in the last fifteen seconds — after "
            "the estate's read a minute in, which failed",
            s is not None and 600 < s <= 615 and _lit(m) == ["wallbee"], f"{s} s, lit {_lit(m)}")
    r.check("watch turns: the caption has turned to the alarm without another read of Gatus",
            re.fullmatch(r"unreachable · wallbee has not come back in \d+m", m.get("estateAge") or "")
            is not None and m.get("estateAgeBad") is True, repr(_watch_read(m)))


def assert_bandwatchnone(m, r):
    """Gatus away at a station that does not take it: a fault."""
    r.check("watch none: forgebee is lit, not a station that takes the watch-tower",
            _lit(m) == ["forgebee"], str(_lit(m)))
    r.check("watch none: the caption is the plain alarm",
            (m.get("estateAge"), m.get("estateAgeBad"), m.get("spineStale")) == ("unreachable", True, True),
            repr(_watch_read(m)))


def assert_bandwatchquiet(m, r):
    """Gatus away at wallbee's station, with msa2's word stale: the entry vouches for nothing."""
    b = _band(m)
    r.check("watch quiet: the band says msa2's word has stopped",
            b.get("away") is True and (b.get("blind") or "").startswith("no word from msa2"),
            repr(b.get("blind")))
    r.check("watch quiet: so the caption is the plain alarm",
            (m.get("estateAge"), m.get("estateAgeBad"), m.get("spineStale")) == ("unreachable", True, True),
            repr(_watch_read(m)))


def assert_banddone3(m, r):
    run, b = _run(m), _band(m)
    assert_band_walk(m, r, run, 3, "go live")
    r.check("done 3: the head says its product, made", b.get("station") == "live ✓", repr(b.get("station")))
    r.check("done 3: in the ok hue", b.get("verdict") == "green", repr(b.get("verdict")))
    _teeth(m, r, ["ok", "ok", "ok"], [_made(m, run, k) for k in ("prepared", "staged", "live")])
    r.check("done 3: nothing is lit and every station is done",
            _lit(m) == [] and {c["st"] for c in _lad(m)} == {"ok"}, str({c["st"] for c in _lad(m)}))
    r.check("done 3: nothing is said to come next", b.get("next") == "nothing — this part is done",
            repr(b.get("next")))
    r.check("done 3: an ended part has no span that says when the services are back",
            b.get("spans") == ["services off", "the other three"], str(b.get("spans")))


def assert_bandother(m, r):
    r.check("other: the entry took no station of another run's", _run(m).get("acts") is None
            and (_run(m).get("part"), _run(m).get("outcome")) == (2, "running"), repr(_run(m).get("acts")))
    assert_band_shut(m, r, "the run in flight has no stations of its own")
    r.check("other: the chip still says a part is running", m["chip"]["val"] == "part 2 · starting",
            repr(m["chip"]["val"]))


BAND_PLAN = {
    "bandpart1": assert_bandpart1,
    "bandshort": assert_bandshort,
    "banddone1": assert_banddone1,
    "banddone1short": lambda m, r: assert_band_shut(m, r, "part 1 ended prepared after seconds: it was never load"),
    "bandfailed": assert_bandfailed,
    "bandfailedover": lambda m, r: assert_band_shut(m, r, "a failed part 1 is past its three minutes"),
    "bandpart2": assert_bandpart2,
    "bandhalf": assert_bandhalf,
    "bandpart3": assert_bandpart3,
    "bandnoback": assert_bandnoback,
    "bandlate": assert_bandlate,
    "bandcount": assert_bandcount,
    "bandup": assert_bandup,
    "bandblind": assert_bandblind,
    "bandoverdue": assert_bandoverdue,
    "bandquiet": assert_bandquiet,
    "bandquietover": assert_bandquietover,
    "bandwall": assert_bandwall,
    "bandwalldesk": assert_bandwalldesk,
    "bandwallback": assert_bandwallback,
    "bandwallrefused": assert_bandwallrefused,
    "bandwallreturned": assert_bandwallreturned,
    "bandwatch": assert_bandwatch,
    "bandwatchover": assert_bandwatchover,
    "bandwatchturns": assert_bandwatchturns,
    "bandwatchnone": assert_bandwatchnone,
    "bandwatchquiet": assert_bandwatchquiet,
    "bandheld": assert_bandheld,
    "bandheldrun": assert_bandheldrun,
    "bandcrashed": assert_bandcrashed,
    "banddied": assert_banddied,
    "banddone3": assert_banddone3,
    "banddone3over": lambda m, r: assert_band_shut(m, r, "part 3 is past its three minutes"),
    "bandother": assert_bandother,
}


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
        ("a print's next camera still fades in over the last", a.get("stillIn"), "stillin"),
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

    # ⭐ The text roll, asked the only way a WAAPI gesture CAN be asked: fire it and
    # count the animations carrying its tag. armed() above cannot see this — WAAPI
    # never populates `animation-name` — so without these three the 41 swept call
    # sites would be unguarded, and a roll that silently stopped firing would look
    # exactly like the panel it replaced.
    rl = m.get("roll") or {}
    r.check("roll: a changed string declares a tagged animation",
            rl.get("changed") == 1, str(rl))
    # The one that turns a label into a permanent loop if it regresses: the view clock
    # re-renders everything 60x a minute, so an unchanged string MUST animate nothing.
    r.check("roll: an unchanged string declares nothing (the 1 Hz guard)",
            rl.get("same") == 0, str(rl))
    r.check("roll: the target is recorded before the DOM shows it",
            rl.get("target") == "after" and rl.get("shown") == "before", str(rl))
    r.check("roll: an empty element arriving gets its entrance",
            rl.get("entrance") == 1, str(rl))
    # ⭐ The churn rule, and it is the assertion that replaces a hand-maintained list of
    # tickers. First change animates (an entrance), the immediate second does not — and
    # it must still LAND, or "quiet" would mean "stale" and the countdown would freeze.
    r.check("roll: a value's first change animates",
            rl.get("churnFirst") == 1, str(rl))
    r.check("roll: a value changing again immediately goes quiet",
            rl.get("churnSecond") == 0, str(rl))
    r.check("roll: a churning value still updates its text",
            rl.get("churnText") == "two", str(rl))

    # ── the spawn sequence ───────────────────────────────────────────────────
    sp = m.get("spawn") or {}
    r.check("spawn: a framed row draws its frame and its ground",
            sp.get("tileFrame") == 2, str(sp))
    # ⭐ The dead-air guard. A CI lane has no background, border or shadow, so a clip
    # sweep across it paints NOTHING — and if the content bands still waited for that
    # phase the lane would open with over a second of blank. Frameless rows must
    # declare no frame and start their content almost at once.
    r.check("spawn: a frameless row declares no frame to draw",
            sp.get("frame") == 0, str(sp))
    r.check("spawn: a frameless row does not wait out a phase it cannot paint",
            0 <= sp.get("struct", -1) < sp.get("tileStruct", 0), str(sp))
    r.check("spawn: every child is armed to arrive",
            sp.get("kidsArmed") is True, str(sp))
    # On a frameless row the rail is the closest thing to a frame, so it must DRAW —
    # scaleX from its left edge — where everything else fades and lifts.
    r.check("spawn: the rail draws rather than fades",
            "scale" in (sp.get("rail") or ""), repr(sp.get("rail")))
    r.check("spawn: an ordinary child still fades and lifts",
            "translate" in (sp.get("node") or ""), repr(sp.get("node")))
    # ⭐ The progressive-disclosure claim, and the one that would regress in silence:
    # a lane must show its stations before their names. Daniel saw this happen by
    # accident through poll lag and asked for it on purpose; if the bands ever
    # collapsed to one delay the page would look fine and the intent would be gone.
    texts = sp.get("texts") or [-1]
    r.check("spawn: structure arrives before any string",
            sp.get("struct", -1) >= 0 and sp["struct"] < min(texts), str(sp))
    r.check("spawn: strings arrive staggered, not together",
            len(set(texts)) > 1, str(texts))
    # ⭐ Bounded by construction, expressed as the RULE rather than a number: going from
    # 2 children to 40 may add no more than one cap's worth of delay. Stated this way it
    # survives any retuning of the band fractions, where a hard bound would red on a
    # change that was perfectly correct — and it still fails loudly if the cap is ever
    # dropped, because 38 extra children would then add ~760 ms instead of ~240 ms.
    widest, texts_max = sp.get("widest", 1e9), max(sp.get("texts") or [0])
    r.check("spawn: 38 more children add no more than the cap",
            0 < widest - texts_max <= 260, f"{texts_max} -> {widest}")
    # ⭐ The gateable half of "only one gesture at a time". Real-time serialization
    # cannot be measured here — the queue's slots are setTimeouts and
    # --virtual-time-budget fast-forwards those while animations run on real frames, so
    # a headless read of it shows overlap that is not there (measured: 33/99 samples
    # "concurrent" with the queue provably holding, `draining` true throughout). What IS
    # deterministic is whether a sequence can outlast the slot it was given, which is the
    # only way a correct queue still ends up with two areas moving at once.
    r.check("spawn: the sequence finishes inside its own pace",
            0 < sp.get("lastEnd", 1e9) <= sp.get("pace", 0), str(sp))

    # ── the folding areas ────────────────────────────────────────────────────
    # These are stylesheet facts, so they read the same on every pass.
    fo = m.get("folds") or {}
    pb = fo.get(".pressband") or {}
    # ⭐ The press band is the tallest thing that folds — measured 374 px — and it was
    # doing it in the same 0.5 s as a pane of three rows, at ~750 px/s. Tie the rule to
    # its HEIGHT rather than to a duration, so it keeps meaning something if the band
    # grows another station.
    r.check("fold: the press band folds slower than a small pane",
            pb.get("h", 0) >= 1.0, str(pb))
    r.check("fold: the press band folds no faster than 500 px/s",
            pb.get("h", 0) > 0 and pb.get("px", 0) / pb["h"] <= 500, str(pb))
    # ⭐ The regression this exists for: override --fold, forget --foldfade, and the box
    # empties itself in the first quarter of its own fold. Nothing looks broken; the
    # gesture is just gone.
    r.check("fold: the fade never outruns the fold it belongs to",
            pb.get("o", 0) >= pb.get("h", 1) * 0.6, str(pb))

    # ── the gesture queue ────────────────────────────────────────────────────
    q = m.get("queue") or {}
    # ⭐ THE rule. Everything else about the queue is polish; this one is why a queue is
    # safe to have. An element already on screen updates the instant its data does,
    # whatever is animating elsewhere on the page.
    r.check("queue: an update lands while the queue is busy",
            q.get("updateLanded") is True, str(q))
    # One render tick enqueues several areas; the drain waits a microtask so the sort
    # has all of them. Running on the first would order by render order, not document
    # order, and would keep working by coincidence until a render moved.
    r.check("queue: a tick's areas all enqueue before anything runs",
            q.get("ranSynchronously") is False and q.get("queued") == 3, str(q))
    r.check("queue: a stalled job is still pending, not lost",
            q.get("stalledPending") is True, str(q))
    # ⭐ Asking for the same transition twice while the first is still queued must not
    # enqueue it twice — the second would cancel the first mid-flight.
    r.check("queue: a repeated request does not double-enqueue",
            q.get("firstAsk") == 1 and q.get("secondAsk") == 1, str(q))

    # ── the areas, which are the queue's unit ────────────────────────────────
    ar = m.get("areas") or {}
    r.check("areas: the eight page areas are all present",
            len(ar.get("ids") or []) == 8, str(ar.get("ids")))
    # ⭐ Every list must have an area to belong to. One that does not never gets an
    # entrance — it simply pops into an already-built page.
    r.check("areas: every list lives inside exactly one area",
            ar.get("orphanLists") == [], str(ar.get("orphanLists")))
    # ⭐ No area inside another. A nested one takes TWO entrances for a single box,
    # which is how the first cut left an empty frame filling in slowly.
    r.check("areas: no area nests inside another",
            ar.get("nested") == [], str(ar.get("nested")))
    # ⭐ Two coupled constants, asserted as a RELATIONSHIP rather than as numbers, so
    # retuning the pace cannot quietly break them.
    r.check("areas: the wait cap outlasts the whole build",
            ar.get("waitMax", 0) > ar.get("lastStartsAt", 1e9),
            f"cap {ar.get('waitMax')} vs last area starting at {ar.get('lastStartsAt')}")
    # And the budget must not squeeze a normal build below the pace it was given —
    # otherwise AREA_MS is a number that looks set and does nothing.
    r.check("areas: the budget does not squeeze a normal build",
            ar.get("budget", 0) >= len(ar.get("ids") or []) * ar.get("areaMs", 1e9),
            f"budget {ar.get('budget')} vs {len(ar.get('ids') or [])} x {ar.get('areaMs')}")

    # ── the collapsed lifecycle, forced ──────────────────────────────────────
    co = m.get("collapsed") or {}
    # ⭐ It may not invent a sustain that never happened: a station that went wait -> done
    # inside one poll never ran, so no orbit — before OR after.
    r.check("collapsed: a station that never ran never orbits",
            co.get("waitOrbit") == "none" and co.get("arcAfter") == "none", str(co))
    # ...and it must still RESOLVE. Ignite and resolve collapse into one gesture; what
    # they may not collapse into is nothing.
    r.check("collapsed: it still blooms and strokes its tick",
            co.get("disc") == "nbloom" and co.get("tick") == "ndraw", str(co))


def assert_gpu(m, r):
    """The loaded card: one holder, its temperature and load BESIDE the bar, and the job
    waiting behind it named on the queue line ([[gpu-work-on-the-wall]])."""
    g = m.get("gpu") or {}
    r.check("gpu: the area is open while the card is held", g.get("hidden") is False,
            f"hidden={g.get('hidden')}")
    r.check("gpu: the temperature is beside the bar", g.get("temp") == "71", repr(g.get("temp")))
    r.check("gpu: the load is beside the bar", g.get("busy") == "97", repr(g.get("busy")))
    r.check("gpu: a working temperature wears no severity",
            not any(c in g.get("tempCls", "").split() for c in ("warn", "crit")), g.get("tempCls"))
    r.check("gpu: the readings sit in the bar's row, not under it",
            abs(g.get("vitMid", 0) - g.get("barMid", 0)) <= 12 and g.get("vitRight", 0) <= g.get("rowRight", 0),
            f"bar mid {g.get('barMid')}, readings mid {g.get('vitMid')}, right {g.get('vitRight')} of {g.get('rowRight')}")
    r.check("gpu: the bar keeps most of its row", g.get("barW", 0) >= 0.7 * max(1, g.get("rowW", 0)),
            f"{g.get('barW')}px of {g.get('rowW')}px")
    r.check("gpu: the job behind the holder is named as waiting",
            g.get("queueHidden") is False and str(g.get("queue")).startswith("waiting · whisper "),
            repr(g.get("queue")))
    r.check("gpu: another consumer holding the card offers no end button",
            (g.get("release") or {}).get("hidden") is True, repr(g.get("release")))


def assert_imagegen(m, r):
    """imagegen holds the card: the area offers the one control that ends its session
    ([[imagegen-wall-release]]), and the job it keeps waiting is still named."""
    g = m.get("gpu") or {}
    b = g.get("release") or {}
    r.check("imagegen: the area is open", g.get("hidden") is False, f"hidden={g.get('hidden')}")
    r.check("imagegen: the end button is offered", b.get("hidden") is False, repr(b))
    r.check("imagegen: ...and says what a tap does", "tap twice" in (b.get("note") or ""), repr(b.get("note")))
    r.check("imagegen: the job it keeps waiting is named",
            str(g.get("queue")).startswith("waiting · whisper "), repr(g.get("queue")))


def assert_release_taps(m, r):
    taps = {t["when"]: t for t in m.get("releaseTaps", [])}
    if not taps:
        r.check("release two-tap fired", False, "no tap log — did the probe run with ?tap=release")
        return
    r.check("release two-tap: offered and enabled at rest",
            taps["resting"]["hidden"] is False and taps["resting"]["disabled"] is False, repr(taps["resting"]))
    r.check("release two-tap: the first tap arms, and fires nothing",
            "armed" in taps["armed"]["cls"] and taps["armed"]["val"] == "really?",
            f"{taps['armed']['cls']} val={taps['armed']['val']!r}")
    r.check("release two-tap: the second tap fires and the refusal branch renders on the button",
            taps["fired"]["val"] in ("refused", "unreachable") and "warn" in taps["fired"]["cls"]
            and taps["fired"]["hidden"] is False,
            f"val={taps['fired']['val']!r} note={taps['fired']['note']!r} cls={taps['fired']['cls']}")


def assert_gpuidle(m, r):
    """Awake with nothing holding it: the collector does not read the vitals (a read would be
    what keeps the card awake), so they must draw as unread — and nothing waits."""
    g = m.get("gpu") or {}
    r.check("gpuidle: unread readings draw as '–', never 0",
            g.get("temp") == "–" and g.get("busy") == "–", f"{g.get('temp')!r} / {g.get('busy')!r}")
    r.check("gpuidle: an empty queue draws no line", g.get("queueHidden") is True, repr(g.get("queue")))


def assert_gpuhot(m, r):
    """Near the card's own critical limit the temperature is graded; the full load beside it
    is a card doing its job and is not."""
    g = m.get("gpu") or {}
    r.check("gpuhot: the temperature is graded against the card's own limit",
            "crit" in g.get("tempCls", "").split(), g.get("tempCls"))
    r.check("gpuhot: 100 % load wears no severity",
            not any(c in g.get("busyCls", "").split() for c in ("warn", "crit")), g.get("busyCls"))
    r.check("gpuhot: one job and nobody waiting draws no queue line",
            g.get("queueHidden") is True, repr(g.get("queue")))


# How long a scenario's page runs before it is measured, in virtual milliseconds. The blind window
# is about what time does to the band: one poll, then the hub gone, past the wall's bound.
WAIT_MS = {"bandblind": 8000, "bandquiet": 8000,
           "bandoverdue": 625000, "bandquietover": 625000,
           # The watch-tower's scenes: Gatus answers the page's first read and fails the next,
           # which the estate's 60 s poll makes a minute in.
           **{name: 66000 for name in ("bandwatch", "bandwatchover", "bandwatchnone",
                                      "bandwatchquiet")},
           # ...and the one whose bound passes fifteen seconds after that failed read.
           "bandwatchturns": 75000,
           # wallbee's station begins after the page loaded, at the host feed's fourth read.
           "bandwall": 24000, "bandwalldesk": 24000}

# The scenes whose page is the wall's own, loaded with the kiosk's `?wall=1` (wall.js): what
# the wall says across its own box's reboot is said there alone.
WALL_SCENES = {"bandwall", "bandwallback", "bandwallrefused", "bandwallreturned"}

PLAN = {
    "live": (None, False),
    "idle": (None, False),
    "gate": (None, False),
    **{name: (check, False) for name, check in BAND_PLAN.items()},
    "storm": (assert_storm, False),
    "recording": (assert_parked, False),
    "jobs": (assert_jobs, False),
    "laps": (assert_laps, False),
    "lapshot": (assert_lapshot, False),
    "ends": (assert_ends, False),
    "load": (assert_load, False),
    "loadrun": (assert_loadrun, False),
    "backupfill": (assert_backupfill, False),
    "backupstep": (assert_backupstep, False),
    "backupunread": (assert_backupunread, False),
    "kestra": (assert_kestra, False),
    "whisperlast": (lambda m, r: assert_whisperlast(m, r, True), False),
    "whisperlastunread": (lambda m, r: assert_whisperlast(m, r, False), False),
    "whisperlastbare": (lambda m, r: assert_whisperlast(m, r, False), False),
    "ttslanes": (assert_ttslanes, False),
    "speak": (assert_speak, False),
    "twoanswers": (assert_twoanswers, False),
    "rewrite": (assert_rewrite, False),
    "bots": (assert_bots, False),
    "netbird": (assert_netbird, False),
    "print": (assert_print, False),
    "gpu": (assert_gpu, False),
    "gpuidle": (assert_gpuidle, False),
    "gpuhot": (assert_gpuhot, False),
    "imagegen": (assert_imagegen, "release"),
    "stormgroup": (assert_stormgroup, False),
    "stormnamed": (assert_stormnamed, False),
    "updatestale": (lambda m, r: (assert_stale(m, r, "warn"), assert_chip(m, r, "updatestale")), False),
    "updateoverdue": (lambda m, r: (assert_stale(m, r, "bad"), assert_chip(m, r, "updateoverdue")), False),
    # Fifteen days and no update of the rebuilt press live yet: yellow, never red.
    "updateseed": (lambda m, r: (assert_stale(m, r, "warn"), assert_chip(m, r, "updateseed")), False),
    **{name: ((lambda m, r, name=name: assert_chip(m, r, name)), False)
       for name in ("chiprest", "chipone", "chipnothing", "chipbyhand", "chipuncounted", "chipuptodate", "chipnone", "chipnever", "chipstaged", "chipheld",
                    "chiprun", "chipunread", "chipabsent", "chipsqueezed")},
    "pressmenu": (None, "menu"),
    "pressmenubyhand": (None, "menu"),
    "pressmenustale": (lambda m, r: assert_stale(m, r, "warn"), "menu"),
    "pressmenurefused": (None, "menu"),
    "pressmenufault": (None, "menu"),
    "pressmenuunread": (None, "menu"),
    "pressmenurun": (None, "menu"),
    "pressmenuabsent": (None, "menu"),
    "pressmenustage": (None, "menustage"),
    # The same scene twice more, for the menu's two clocks: a row armed and left alone, and a
    # menu opened and left alone.
    "pressmenulapse": (None, "menulapse"),
    "pressmenuidle": (None, "menuidle"),
}


# ---------------------------------------------------------------- the run


# ── the board page ─────────────────────────────────────────────────────────────
#
# Everything here is a way the board could be WRONG WHILE LOOKING RIGHT, which is the
# only kind of failure this file exists for. A rail filled from the left, a mark on
# every row, an unreadable source drawn as an empty queue and a <pre> that lost its
# mono stack all render as a perfectly handsome page.

NODE_STATES = {"todo", "wait", "run", "ok", "bad", "skip"}


def assert_board(m, r, scenario):
    b = m["board"]
    # A page opened on the plan view (BOARD_QUERY) rests there; plan_switch holds that case.
    if scenario not in BOARD_QUERY:
        r.check("the board area is the resting state", not b["hidden"]["board"]
                and b["hidden"]["reader"],
                f"board hidden={b['hidden']['board']} reader hidden={b['hidden']['reader']}")

    bad = [s for s in b["nodeStates"] if s not in NODE_STATES]
    r.check("every node resolves to a known state", not bad,
            f"unknown: {bad}" if bad else f"{b['nodeStates']}")

    # Nothing runs off the panel. The track's END stations hang half a node past the
    # cells on purpose (that is what pins every walk to the same x), so the container
    # has to have room for them — at 4px of padding the last node was cut in half and
    # the first label lost its `#1`, and because the CUT happened at the container the
    # label's own ellipsis never fired.
    r.check("nothing overflows the panel", b["overflow"] == 0 and not b["docOverflow"],
            f"{b['overflow']} elements past the edge, doc overflow={b['docOverflow']}")

    if scenario == "boardunread":
        # ⚠ "Could not look" is not "nothing there". An unreadable checkout must be
        # NAMED. An empty queue would say "there is no work", which is a different and
        # false claim — the estate's rollup lesson, on a wall panel.
        r.check("an unread board says so", b["age"] == "unread" and b["ageBad"],
                f"age={b['age']!r} bad={b['ageBad']}")
        r.check("the reason is shown, not swallowed", b["srcBad"] and "No such file" in b["src"],
                f"srcline={b['src']!r}")
        r.check("and it does not pretend to be a board", b["arcs"] == 0 and b["rows"] == 0,
                f"{b['arcs']} arcs, {b['rows']} rows")
        return

    r.check("the arcs render", b["arcs"] >= 1 and b["tracks"] >= 1,
            f"{b['arcs']} arcs, {b['tracks']} tracks")

    # ⭐ A QUEUED ROW DRAWS NO MARK. 78 of 79 live tasks are queued, so a glyph per row
    # is 98% noise — and the first thing a well-meaning refactor would add back.
    # ⚠ It lives below the unread return on purpose: at 0 rows `0 < 0` is false and the
    # first cut of this check FAILED on the empty board, which is the assertion having
    # an opinion about a page it could not look at.
    r.check("queued rows draw no mark",
            b["rows"] > 0 and b["rowsWithNode"] < b["rows"] * 0.15,
            f"{b['rowsWithNode']} of {b['rows']} rows carry a node")
    r.check("the source line names a commit", "committed" in b["src"] and not b["srcBad"],
            f"srcline={b['src']!r}")

    # ⭐ THE WALK IS NOT A PREFIX, and this is the assertion that says so. A link is
    # traversed only when its own two endpoints agree: the station behind it is settled
    # (done or dropped) AND this one has been reached. taskboard-schedule is done ·
    # planned · done today, so a rail filled from the left would draw a green link into
    # a session nobody has started.
    wrong = []
    for track in b["links"]:
        for i, c in enumerate(track):
            if c["nolink"]:
                continue
            want = (track[i - 1]["st"] in ("ok", "skip")) and c["st"] != "todo"
            if c["walked"] != want:
                wrong.append(f"{track[i-1]['st']}->{c['st']} walked={c['walked']}")
            # and the class must actually reach the transform
            scaled = "matrix(1," in c["doneScale"].replace(" ", "") or c["doneScale"] == "none"
            if c["walked"] and not scaled:
                wrong.append(f"walked link not scaled: {c['doneScale']}")
    r.check("a link is drawn from its OWN two endpoints", not wrong,
            "; ".join(wrong[:3]) if wrong else
            f"{sum(len(x) for x in b['links'])} stations across {len(b['links'])} walks")


# ── what can start comes first ([[board-ready-first]]) ──────────────────────────
#
# The collector says what every row waits on (`waits`) and the page orders and dims by that
# alone, so each assertion holds the drawn page against the payload it was served. Daniel's
# words: what can start comes first, and what waits sinks and dims with what it waits on beside it.

TIER_LABEL = {1: "once its precondition holds", 2: "no session planned",
              3: "waits on other work or a date"}


def board_nodes(board):
    """Every row of a board payload by slug, however deep it nests."""
    out, todo = {}, (list(board.get("goals") or [])
                     + [n for v in (board.get("buckets") or {}).values() for n in v]
                     + list(board.get("watches") or []))
    while todo:
        n = todo.pop()
        out[n["slug"]] = n
        todo.extend(n.get("children") or [])
    return out


def schema_at_least(board, n):
    """Whether the feed is board/vN or later — read off its schema, never off what a scene added."""
    m = re.fullmatch(r"board/v(\d+)", str(board.get("schema") or ""))
    return bool(m) and int(m.group(1)) >= n


def plan_lanes(board):
    """The feed's plan by goal ([[board-plan-view]]): each goal's lane, and since board/v6 the row of
    each goal no session is planned for, marked `bare` ([[board-goals-without-sessions]]) — or
    nothing for a feed from before the plan."""
    p = board.get("plan")
    if not isinstance(p, dict):
        return {}
    out = {lane["goal"]: lane for lane in p.get("lanes") or []}
    out.update({u["goal"]: {**u, "bare": True} for u in p.get("unplanned") or []
                if isinstance(u, dict)})
    return out


def plan_rows(p):
    """The plan's goals in the order the page draws them, each as (goal, lane or row, waits): the
    lanes that wait on nothing, the goals no session is planned for that wait on nothing, then what
    waits — the lanes first, then the goals with none. A feed from before board/v6 has lanes only."""
    lanes = p.get("lanes") or []
    bare = [u for u in p.get("unplanned") or [] if isinstance(u, dict)]
    return ([(x["goal"], x, False) for x in lanes if x["state"] != "waits"]
            + [(u["goal"], u, False) for u in bare if not u["waits"]]
            + [(x["goal"], x, True) for x in lanes if x["state"] == "waits"]
            + [(u["goal"], u, True) for u in bare if u["waits"]])


def bare_line(u, read_in):
    """What the page says beside a goal no session is planned for."""
    held = ("no open task" if u["tasks"] == 0
            else f"{u['tasks']} open task{'' if u['tasks'] == 1 else 's'}")
    return " · ".join(x for x in [wait_line(u["waits"], read_in) if u["waits"] else None,
                                  "every session settled" if u["settled"] else "no sessions yet",
                                  held] if x)


def start_of(g, lanes):
    """A goal's place, one rule for the arcs and the plan (Daniel, [[board-shows-what-can-start]]
    session 4): its next session's state as the plan says it; a goal no session is planned for, its
    row's wait, and with none `unplanned` (board/v6, [[board-goals-without-sessions]]); in a feed
    from before board/v6, the goal's own wait alone; and in one from before the plan, the goal's own
    wait then its precondition."""
    lane = lanes.get(g["slug"])
    if lane and lane.get("bare"):
        return "waits" if lane.get("waits") else "unplanned"
    if lane:
        return lane["state"]
    if g.get("waits"):
        return "waits"
    n = (g.get("walk") or {}).get("next")
    return "once" if n and n.get("status") != "running" and n.get("precondition") else "ready"


def arc_tier(g, lanes):
    """0 can start now or runs; 1 once its next session's precondition holds; 2 no session planned,
    and waits on nothing; 3 waits on other work or a date."""
    return {"once": 1, "unplanned": 2, "waits": 3}.get(start_of(g, lanes), 0)


def wait_of(n, lanes):
    """What a row says it waits on: a goal its next session's wait, which holds its own, or its
    row's when no session is planned; a task its own."""
    if "walk" not in n:
        return n.get("waits")
    if start_of(n, lanes) != "waits":
        return None
    lane = lanes.get(n["slug"])
    if lane and lane.get("bare"):
        return lane.get("waits") or n.get("waits")
    return (lane["sessions"][0].get("waits") if lane else None) or n.get("waits")


def assert_board_waits(m, r, scenario, board):
    b = m["board"]
    counts = board.get("counts") or {}
    rows = [it for lst in b["lists"] for it in lst["items"]] + [
        it for it in b["arcList"] if "label" not in it]
    if "waiting" not in counts:
        if scenario == "boardwaits":
            r.check("the scene could be set — the capture says what every row waits on", False,
                    f"schema {board.get('schema')!r}: capture again after the collector's first "
                    "run on board/v2")
            return
        # ⚠ A board/v1 payload — read in the minutes between a landing and the collector's
        # first run on the new code — says nothing about what waits, and that is not "nothing
        # waits": the page draws the board it drew before, and the band's two counts read "–".
        idx = board_nodes(board)
        wrong = [it["slug"] for it in rows if it["waits"] or (it["line"] or "").startswith("waits")]
        wrong += [f"{it['slug']}: {it['line']!r}" for it in rows if not it.get("arc")
                  and it["slug"] in idx and idx[it["slug"]]["blocked_by"]
                  and it["line"] != f"blocked by {', '.join(idx[it['slug']]['blocked_by'])}"]
        drawn = [it["slug"] for it in b["arcList"] if "label" not in it]
        t = b["tallies"]
        r.check("an old payload draws the board it drew before, and claims nothing can start",
                not wrong and drawn == [g["slug"] for g in board["goals"]]
                and t.get("ready") == "–" and t.get("waiting") == "–",
                "; ".join(wrong[:3]) if wrong else
                f"{len(drawn)} arcs in the tool's order, ready {t.get('ready')!r}, "
                f"waiting {t.get('waiting')!r}")
        return

    idx, lanes = board_nodes(board), plan_lanes(board)
    read_in = str(board.get("collected_at") or "")[:4]
    # Every row that waits is drawn as waiting and names what it waits on — the goal it waits
    # through, and the day it waits for — and no row that can start is dimmed or carries a line:
    # a date that has come is no wait, so it is drawn as nothing at all. An arc says what its next
    # session waits on, as the plan does ([[board-plan-view]]).
    wrong, n_wait = [], 0
    for it in rows:
        node = idx.get(it["slug"])
        if node is None:
            wrong.append(f"{it['slug']!r} is drawn but in no list of the payload")
            continue
        w, line = wait_of(node, lanes), it["line"] or ""
        if w:
            n_wait += 1
            named = (w["on"] + ([w["via"]] if w.get("via") else [])
                     + ([f"until {until_day(w['until'], read_in)}"] if w.get("until") else []))
            if not it["waits"] or not line.startswith("waits") or any(s not in line for s in named):
                wrong.append(f"{it['slug']} waits on {named}: drawn waits={it['waits']} line={line!r}")
        elif it["waits"] or line:
            wrong.append(f"{it['slug']} can start: drawn waits={it['waits']} line={line!r}")
    r.check("every row that waits is dimmed and names what it waits on, and no other is",
            not wrong and (n_wait > 0 or scenario != "boardwaits"),
            "; ".join(wrong[:3]) if wrong else f"{n_wait} of {len(rows)} rows and arcs wait")

    # …and LOOKS it: its name in --dim, the rest at half weight, the line in --dim — no hue of
    # its own, since hue is severity and waiting is no fault (app/hub/README.md §design).
    d = b.get("dim") or {}
    seen = all(v is not None for v in (d.get("dim"), *d.get("rowSlug", [None]), *d.get("rowDesc", [None]),
                                       d.get("rowLine"), *d.get("arcName", [None]),
                                       *d.get("arcTrack", [None]), d.get("arcLine")))
    if seen:
        dim = d["dim"]
        r.check("what waits is drawn dimmer than what can start, in no hue of its own",
                d["rowSlug"][1] == dim != d["rowSlug"][0] and d["arcName"][1] == dim != d["arcName"][0]
                and float(d["rowDesc"][1]) < float(d["rowDesc"][0])
                and float(d["arcTrack"][1]) < float(d["arcTrack"][0])
                and d["rowLine"] == dim and d["arcLine"] == dim,
                f"name {d['rowSlug'][0]} -> {d['rowSlug'][1]}, arc {d['arcName'][0]} -> "
                f"{d['arcName'][1]}, desc opacity {d['rowDesc'][0]} -> {d['rowDesc'][1]}, track "
                f"{d['arcTrack'][0]} -> {d['arcTrack'][1]}, lines {d['rowLine']} / {d['arcLine']}; "
                f"--dim {dim}")
    elif scenario == "boardwaits":
        r.check("what waits is drawn dimmer than what can start, in no hue of its own", False,
                f"the scene's waiting row and arc were not found to compare: {d}")

    # Inside every list what can start comes first, each part in the tool's order — so the drawn
    # siblings are the payload's, ready ones then waiting ones, each in payload order.
    def payload_children(where, stack):
        if stack:
            return idx[stack[-1]].get("children") or []
        if where.startswith("under "):
            return idx[where[6:]].get("children") or []
        return {"q-front": board["buckets"]["front"], "q-next": board["buckets"]["next"],
                "q-later": board["buckets"]["later"], "q-watches": board["watches"]}[where]

    bad, moved, groups = [], 0, 0
    for lst in b["lists"]:
        sib, stack = {}, []
        for it in lst["items"]:
            stack = stack[:it["depth"]]
            sib.setdefault(tuple(stack), []).append(it["slug"])
            stack.append(it["slug"])
        for stack, drawn in sib.items():
            groups += 1
            kids = [n["slug"] for n in payload_children(lst["where"], list(stack))]
            want = ([s for s in kids if not wait_of(idx[s], lanes)]
                    + [s for s in kids if wait_of(idx[s], lanes)])
            if drawn != want:
                bad.append(f"{lst['where']}{' > ' + stack[-1] if stack else ''}: {drawn[:4]}… "
                           f"want {want[:4]}…")
            elif want != kids:
                moved += 1
    r.check("in every list what can start comes first, then what waits, each in the tool's order",
            not bad and (moved > 0 or scenario != "boardwaits"),
            "; ".join(bad[:2]) if bad else f"{groups} lists, {moved} reordered by what waits")

    # The arcs in four groups, each in the tool's order, and a legend where each later one starts. A
    # goal no session is planned for has its group, or waits with what waits, never "can start now"
    # (Daniel, 2026-11-30, [[board-goals-without-sessions]]) — on a board/v6 feed; one from before it
    # keeps the rule the page used then.
    want = []
    for k in (0, 1, 2, 3):
        gs = [g["slug"] for g in board["goals"] if arc_tier(g, lanes) == k]
        if gs and k:
            want.append(("legend", TIER_LABEL[k], str(len(gs))))
        want += [("arc", s) for s in gs]
    drawn = [("legend", it["label"], it["count"]) if "label" in it else ("arc", it["slug"])
             for it in b["arcList"]]
    at = next((i for i in range(max(len(drawn), len(want)))
               if (drawn + [None] * len(want))[i] != (want + [None] * len(drawn))[i]), None)
    v6 = schema_at_least(board, 6)
    r.check("the arcs come in four groups — can start now, once its precondition holds, no session "
            "planned, waits on other work or a date — each in the tool's order",
            at is None and (scenario != "boardwaits"
                            or {1, 3} | ({2} if v6 else set())
                            <= {arc_tier(g, lanes) for g in board["goals"]}),
            f"{sum(d[0] == 'arc' for d in drawn)} arcs, legends "
            f"{[(i, d[1], d[2]) for i, d in enumerate(drawn) if d[0] == 'legend']}" if at is None
            else f"at {at}: drawn {(drawn + [None] * len(want))[at]}, want {(want + [None] * len(drawn))[at]}")

    t = b["tallies"]
    r.check("the band counts the tasks that can start and the tasks that wait",
            t.get("ready") == str(counts["ready"]) and t.get("waiting") == str(counts["waiting"])
            and t.get("open") == str(counts["tasks"])
            and not {"front", "next", "blocked", "tasks"} & set(t),
            f"band {t}; payload tasks {counts['tasks']}, ready {counts['ready']}, "
            f"waiting {counts['waiting']}")

    # With nothing in flight the band says what is next: the first arc that can start now —
    # never one that waits, or waits on its precondition.
    if b["flightFree"]:
        first = next((g["walk"]["next"] for g in board["goals"]
                      if arc_tier(g, lanes) == 0 and (g.get("walk") or {}).get("next")), None)
        want_next = f"next up #{first['n']} {first['title']}" if first else ""
        r.check("next up is the first arc that can start now", b["nextUp"] == want_next,
                f"{b['nextUp']!r}, want {want_next!r}")
    elif scenario == "boardwaits":
        r.check("next up is the first arc that can start now", False,
                "the scene stops every running session, and a session still reads as in flight")


def assert_reader(m, r, kind):
    d = m.get("reader")
    if d is None:
        r.check("the reader opened", False, "no reader measurement — did the hash apply?")
        return
    r.check("a tap swaps the AREA, it does not grow a row",
            d["hidden"]["board"] and not d["hidden"]["reader"],
            f"board hidden={d['hidden']['board']} reader hidden={d['hidden']['reader']}")
    r.check("the file's identity is its header", bool(d["slug"]) and bool(d["title"])
            and d["fields"] >= 4, f"slug={d['slug']!r} {d['fields']} fields")
    # ⭐ Every fetch repaints the open task, whose body may have changed. The reader stays where
    # it was through one, and opening another task starts at the top — until 2026-11-24 every
    # repaint went to the top, so a long file jumped back to its first line at each minute's poll
    # ([[board-fresh-on-open]]). Each read needs a page that could have gone the other way, or
    # the assertion had nothing to look at and must not pass.
    r.check("a fetch leaves the open reader where it was",
            (d.get("scrolledTo") or 0) >= 600 and d.get("afterFetch") == d.get("scrolledTo"),
            f"scrolled to {d.get('scrolledTo')} px, at {d.get('afterFetch')} px after a fetch")
    r.check("opening another task starts at the top",
            (d.get("otherCould") or 0) >= 600 and d.get("otherAt") == 0,
            f"{d.get('other')} opened at {d.get('otherAt')} px, with {d.get('otherCould')} px to scroll")
    if kind == "closed":
        # ⭐ The chronicle is a SECOND route, fetched lazily on the first follow of a
        # [[wiki-link]] into a closed task — and 76 of the 109 link targets are closed,
        # so this is the common path, not the rare one. If it silently failed the reader
        # would show a slug and nothing else, which looks like a slow page rather than a
        # broken one.
        r.check("a closed task is read from the chronicle",
                d["headings"] >= 1 and d["paras"] >= 1,
                f"{d['headings']} headings, {d['paras']} paragraphs from /api/board/closed")
        return
    r.check("the whole file renders", d["headings"] >= 3 and d["paras"] >= 3
            and d["lists"] >= 1 and d["codes"] >= 1,
            f"{d['headings']} headings, {d['paras']} paras, {d['lists']} lists, "
            f"{d['codes']} code spans")
    r.check("the section index is built from those headings", d["nav"] >= 3,
            f"{d['nav']} entries")
    r.check("[[wiki-links]] became controls", d["wikilinks"] >= 1,
            f"{d['wikilinks']} links")
    # ⭐ IBM Plex has no emoji, so a pictographic mark left as a character draws tofu
    # or falls back to whatever the wall Pi happens to have. They are inline SVG.
    r.check("pictographic marks are SVG, not glyphs", d["marks"] >= 1,
            f"{d['marks']} substituted marks")
    # ⭐ The one that keeps the ASCII diagrams aligned. A dropped rule here is
    # invisible by construction: the page still renders, in the wrong face.
    # ⚠ `d["pres"] > 0` is REQUIRED, not tolerated. The first cut allowed zero blocks
    # and went green against a file that has none — an assertion passing because it
    # could not look, which is the exact shape this repo keeps getting bitten by. The
    # pass opens the reader's specimen, which always has a fenced block to ask about.
    # ⚠⚠ And it asks for PLEXMONO by name, not for "a family whose name contains
    # mono". Forcing this red once is what exposed the difference: with the panel's
    # own --mono gone entirely, a <pre> still computes to the UA default `monospace`,
    # so the loose test went green on a page that had lost the rule. A check that
    # cannot fail is worse than no check.
    # ⚠⚠⚠ And it asks it of BOTH, the <pre> and the <code> inside it, whose face is the one
    # the text is drawn in. It took either until 2026-11-25: with `.rbody code`'s rule gone the
    # block's text computed to the UA's `monospace` and the check stayed green on the <pre>'s
    # PlexMono, met when that red was forced on purpose ([[check-board-mono-subject]]).
    plex = lambda f: "plexmono" in (f or "").lower().replace(" ", "")  # noqa: E731
    r.check("pre blocks resolve to the panel's own mono stack",
            d["pres"] > 0 and plex(d["preFont"]) and plex(d["preCodeFont"]),
            f"pre={d['preFont']!r} code={d['preCodeFont']!r} across {d['pres']} blocks")
    # A document has a measure — the panel's "fill the width you are given" law is
    # about an instrument row, not prose.
    r.check("the prose keeps a measure", 600 <= d["bodyWidth"] <= 1000
            and not d["bodyOverflow"],
            f"{d['bodyWidth']}px, overflow={d['bodyOverflow']}")


# ── the rail, and this one needs no browser ────────────────────────────────────
#
# ⭐ THE COUNT WAS THE BUG. The rail is duplicated verbatim into every page (ADR-0058:
# no build step, and a static rail still draws if the JS dies), and the number of
# copies lived in prose — index.html's comment and app/hub/README.md both said "three"
# for weeks after agenda shipped, and "four" until board did. A count kept by hand
# drifts every single time. So the copies are COMPARED instead: whatever pages exist
# in site/, their rails must be identical modulo the one thing that legitimately
# differs — which page marks itself current.
RAIL_RE = re.compile(r'<nav class="rail">(.*?)</nav>', re.S)
CURRENT_RE = re.compile(r'\s*current|\s*aria-current="page"')


def rails():
    site = os.path.abspath(preview.SITE)
    out = {}
    for name in sorted(os.listdir(site)):
        if not name.endswith(".html"):
            continue
        with open(os.path.join(site, name)) as fh:
            m = RAIL_RE.search(fh.read())
        if m:
            out[name] = CURRENT_RE.sub("", m.group(1))
    return out


def assert_rail(r):
    got = rails()
    r.check("every page carries the rail", len(got) >= 5,
            f"{len(got)} pages: {', '.join(got)}")
    if not got:
        return
    ref_name, ref = next(iter(got.items()))
    drift = [n for n, v in got.items() if v != ref]
    r.check("all copies of the rail are identical", not drift,
            f"{', '.join(drift)} differ from {ref_name}" if drift
            else f"{len(got)} copies, {ref.count('railitem')} items each")
    # And the pages the rail POINTS at must exist, or the wall gets a 404 it cannot
    # navigate back from.
    site = os.path.abspath(preview.SITE)
    hrefs = re.findall(r'href="/([^"]*)"', ref)
    missing = [h for h in hrefs if h and not os.path.exists(os.path.join(site, h))]
    r.check("every rail destination exists", not missing, f"missing: {missing}")


# ── the wall's part of every page, and this one needs no browser either ─────────
#
# ⭐ wall.js is the wall's whole part of a page — the marker, asking the wall's box for its
# screen, the button and the cover, the hour's return home — and the one gate every page's
# polls ask (`hubWall.mayAsk`). It works only where it is loaded: until 2026-11-13 the home
# page alone asked the box, and the wall on any other page paged Daniel as a page that had
# stopped ([[wall-page-silent-off-home]]). So, whatever pages exist in site/: each loads it
# exactly once and before any other script — the page's own reads `hubWall` at load — and a
# page script that reloads itself on a new build names it in its `WATCHED` list, or a change
# to wall.js never reaches a wall parked on that page. A script with no list does not reload
# itself; the hour's return home takes it to one that does.
SCRIPT_RE = re.compile(r'<script\s+src="([^"]+)"\s*>\s*</script>')
WATCHED_RE = re.compile(r'\bWATCHED\s*=\s*\[([^\]]*)\]')
# The wall's box answers the page on its own loopback — the screen's switch, and the start of the
# estate's shutdown ([[fleet-off-button]]) — and each address lives in two files: wall.js, which
# asks it, and the pod's connect-src (container.nix), without which the browser refuses the
# request before it leaves and the button is simply not there. Both are read, never spelled here.
LOOPBACK_RE = re.compile(r'"(http://127\.0\.0\.1:\d+)[/"]')


def assert_wall(r):
    site = os.path.abspath(preview.SITE)
    r.check("wall.js exists", os.path.exists(os.path.join(site, "wall.js")))
    pages = sorted(n for n in os.listdir(site) if n.endswith(".html"))
    unloaded, late, unwatched = [], [], []
    for name in pages:
        with open(os.path.join(site, name)) as fh:
            srcs = SCRIPT_RE.findall(fh.read())
        if srcs.count("wall.js") != 1:
            unloaded.append(name)
            continue
        if srcs[0] != "wall.js":
            late.append(name)
        for src in srcs[1:]:
            try:
                with open(os.path.join(site, src)) as fh:
                    m = WATCHED_RE.search(fh.read())
            except OSError as err:
                unwatched.append(f"{src} unread: {err.strerror}")
                continue
            if m and '"/wall.js"' not in m.group(1):
                unwatched.append(src)
    r.check("every page loads wall.js once", not unloaded,
            f"missing or twice: {', '.join(unloaded)}" if unloaded else f"{len(pages)} pages")
    r.check("wall.js loads before the page's own script", not late, f"after: {', '.join(late)}")
    r.check("every page's reload list names wall.js", not unwatched, f"not named: {', '.join(unwatched)}")

    try:
        with open(os.path.join(site, "wall.js")) as fh:
            asked = set(LOOPBACK_RE.findall(fh.read()))
    except OSError as err:
        asked = set()
        r.check("wall.js is read for the loopback addresses it asks", False, err.strerror)
    connect = [d.split()[1:] for d in preview.production_csp().split(";")
               if d.split()[:1] == ["connect-src"]]
    admitted = {t for t in (connect[0] if connect else []) if t.startswith("http://127.0.0.1:")}
    r.check("wall.js asks the wall's box on loopback, and the pod's policy has a connect-src",
            bool(asked) and len(connect) == 1,
            f"asked: {sorted(asked)}, connect-src directives: {len(connect)}")
    r.check("the pod's connect-src admits every loopback address wall.js asks", asked <= admitted,
            f"asked and not admitted: {', '.join(sorted(asked - admitted))}"
            if asked - admitted else f"{', '.join(sorted(asked))}")
    r.check("the pod's connect-src admits no loopback address wall.js does not ask",
            admitted <= asked, f"admitted and never asked: {', '.join(sorted(admitted - asked))}")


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


def render(chromium: str, url: str, motion: bool = False, profile: str | None = None,
           budget_ms: int = 12000, tz: str | None = None) -> dict:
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
    # A profile of its own when a pass asks what a page keeps in the browser across two loads (the
    # cams page's memory); otherwise each render starts clean.
    if profile:
        argv.append(f"--user-data-dir={profile}")
    argv += ["--window-size=1920,1080", f"--virtual-time-budget={budget_ms}", "--dump-dom", url]
    # `tz` is the BROWSER'S own zone for this pass (MENU_TZ says why a pass sets one).
    run = subprocess.run(argv, capture_output=True, text=True, timeout=180,
                         env=dict(os.environ, TZ=tz) if tz else None)
    m = re.search(r"CHECK (\{.*\})", run.stdout, re.S)
    if not m:
        # A browser that never STARTED reports the same silence as a page that threw, and
        # only its own last words tell the two apart (2026-10-06: a shell that exported
        # LD_LIBRARY_PATH, and a chromium that died on a glibc it did not ship with — on
        # every scenario, unmodified main included).
        if run.returncode != 0 and not run.stdout.strip():
            sys.exit(f"the browser exited {run.returncode} before it drew anything — its "
                     f"last words: {run.stderr.strip()[-400:] or '(none)'}")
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
    for route, stem in preview.SUBROUTES.items():
        path = os.path.join(fixtures_dir, f"{stem}.json")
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
        query = [f"tap={want_tap}"] if want_tap else []
        wait = WAIT_MS.get(name)
        if wait:
            query.append(f"wait={wait}")
        # A scene of the wall's own screen loads as the kiosk does, with wall.js's marker.
        if name in WALL_SCENES:
            query.append("wall=1")
        url = f"http://127.0.0.1:{port}/_check.html" + ("?" + "&".join(query) if query else "")
        budget = wait + 4000 if wait else MENU_BUDGET_MS.get(want_tap)
        # The band's scenes too: its teeth, a hold's `since` and the span's `back ~` are times.
        far = want_tap in MENU_ASSERT or name.startswith("band")
        m = render(chromium, url, motion=motion, tz=MENU_TZ if far else None,
                   **({"budget_ms": budget} if budget else {}))
        # What the page asked the hub to start, as the harness logged it: the page's own word
        # that it "asked" is not the evidence.
        m["_starts"] = list(srv.RequestHandlerClass.starts)
        # The entry the page was fed, for the passes that hold what it shows against it.
        # The last one, where a scene's host feed flips (`_host2`): the page draws that one.
        m["_press"] = (fixtures.get("_host2") or fixtures.get("host") or {}).get("press")
        # What a scenario chose from the capture and its assertion must know (`_scene`).
        m["_scene"] = fixtures.get("_scene") or {}
        return m
    finally:
        srv.shutdown()


def run_scenario(name, fixtures_dir, chromium, want_tap) -> int:
    m = measure_scenario(name, fixtures_dir, chromium, want_tap=want_tap)
    print(f"  scenario {name}" + (f"  (+taps: {want_tap})" if want_tap else ""))
    r = Result()
    assert_common(m, r, name)
    assert_nodes(m, r, name)
    extra, _ = PLAN[name]
    if extra:
        extra(m, r)
    if want_tap == "release":
        assert_release_taps(m, r)
    elif want_tap:
        MENU_ASSERT[want_tap](m, r, name)
    return r.failed


# The motion pass, and it is ONE render for the whole suite. Motion is a property of
# the stylesheet, not of a scenario's data — the same rules arm on every page — so
# sweeping every scenario without the reduced-motion flag would buy nothing and
# double the suite's wall clock. `bandpart3` is the scenario chosen because it puts the
# most objects on screen at once: the band's walk of ten stations and the work lanes.
MOTION_SCENARIO = "bandpart3"


def run_motion(fixtures_dir, chromium) -> int:
    m = measure_scenario(MOTION_SCENARIO, fixtures_dir, chromium, motion=True)
    print(f"  motion   {MOTION_SCENARIO}  (prefers-reduced-motion NOT forced)")
    r = Result()
    assert_armed(m, r)
    return r.failed


# ⚠ THE FLICKER IS STILL NOT GATED — but the STALL now is, and the difference is the
# whole of why the earlier attempt was removed. Read both before touching this.
#
# The removed pass targeted the despawn re-enqueue ([[hub-area-despawn-reenqueue]]),
# whose failure is a TRANSIENT mid-fold state: the close re-enqueues, the content snaps
# back to opacity 1, and it folds again — but it does eventually land `.hidden`.
# `--virtual-time-budget` fast-forwards the fold's `setTimeout`, collapsing the window in
# which that can be seen, so the pass reported green on deliberately broken code and was
# rightly deleted. That reasoning stands, and the flicker class remains ungated.
#
# It does NOT generalise to a close that never completes. On 2026-08-30 the press band
# stood open and hollow on the wall for the whole morning after `6-done`: `setArea`
# cleared the pending `.hidden` timer ABOVE its early-return guard, so every render inside
# the 780 ms fold window disarmed the close and then bailed without re-arming it. That
# leaves the END STATE permanently wrong, and an end state is exactly what a dump can see
# — virtual time makes it MORE reliable, not less. Measured A/B on the same harness and
# fixtures: with the fix reverted `#pressband` dumps as `"pressband"`, with it in place
# `"pressband hidden"`.
#
# So the rule is not "pressclose cannot be gated", it is: assert the SETTLED state, never
# the frames on the way there. `preview.py --scenario pressclose` still reproduces the
# transition for eyes, which is what the flicker class continues to need.


def render_dom(chromium: str, url: str, motion: bool = False) -> str:
    """The raw serialized DOM.

    `motion=True` LEAVES MOTION ON, which `render()` never does: it forces reduced
    motion, sending `setArea` down its first branch — a direct `classList.toggle`, no
    gesture and no timer. Every assertion built on `render()` therefore runs on the one
    path where a fold cannot strand, which is why the wall could stand hollow all
    morning with the suite green. Leave it False for anything asking about SETTLED
    content rather than about the gesture machinery.
    """
    argv = [chromium, "--headless", "--no-sandbox", "--disable-gpu"]
    if not motion:
        argv.append("--force-prefers-reduced-motion")
    argv += ["--window-size=1920,1080", "--virtual-time-budget=30000", "--dump-dom", url]
    return subprocess.run(argv, capture_output=True, text=True, timeout=180).stdout


def dom_of(name, fixtures_dir, chromium, motion=False) -> str:
    """One scenario, served the way the pod serves it, dumped once."""
    fixtures = load_fixtures(name, fixtures_dir)
    port = free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port),
                              build_handler(fixtures, preview.production_csp()))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        return render_dom(chromium, f"http://127.0.0.1:{port}/", motion=motion)
    finally:
        srv.shutdown()


# ⭐ A CLASS ASSERTION, not a fix for one tile. `NaN` reaching the glass means a number
# was formatted through a path that could not tell "absent" from "wrong" — `agoStr`
# guarded `s == null`, which is FALSE for NaN, so a seconds value handed to a function
# expecting an ISO string fell past every threshold and printed `NaNd ago` on the wall
# for as long as the cleanup chip has existed (measured 2026-08-30, both before and
# after that morning's deploy). Naming the tile would have fixed the instance; this
# names the symptom, so the next component to make the same mistake reds instead of
# shipping.
NAN_SCENARIOS = ("live", "gc", "bandpart3", "bandheld")


def run_no_nan(fixtures_dir, chromium) -> int:
    r = Result()
    for name in NAN_SCENARIOS:
        dom = dom_of(name, fixtures_dir, chromium)
        hits = sorted({m.group(0).strip()
                       for m in re.finditer(r"[^<>]{0,20}NaN[^<>]{0,10}", dom)})
        r.check(f"no-nan: {name} renders no NaN anywhere",
                not hits, "; ".join(hits[:3]) if hits else "clean")
    return r.failed


def run_press_close(fixtures_dir, chromium) -> int:
    """Does the band actually CLOSE when a run ends? (the settled state, not the frames)"""
    dom = dom_of("pressclose", fixtures_dir, chromium, motion=True)

    print("  motion   pressclose  (prefers-reduced-motion NOT forced)")
    r = Result()
    m = re.search(r'<div class="([^"]*)" id="pressband"', dom) \
        or re.search(r'<div id="pressband" class="([^"]*)"', dom)
    cls = m.group(1) if m else None
    r.check("pressclose: #pressband survives the transition", cls is not None,
            f'class="{cls}"' if cls is not None
            else "absent from the dump — is the page throwing?")
    if cls is not None:
        r.check("pressclose: the band is closed once the run ends",
                "hidden" in cls.split(), f'class="{cls}"')
    return r.failed


# The board page's own passes, each a scenario of the captured board: one that cannot be
# reached by looking at a healthy estate (a collector that could not read the checkout), the
# looks after the opening fetch, and two that open the reader.
# ⚠ The reader's assertions ask about the RENDERER — a fenced block in the panel's own mono
# face, a mark drawn as SVG, a link turned into a control — so they open a page of the check's
# own: the specimen `boardreader` adds to the capture (preview.READER_SPECIMEN). They opened a
# task file twice, and twice it lost what it was chosen for. hub-press-optics, named here for
# its eight fenced blocks, was rewritten without them on 2026-10-07 and the mono assertion
# failed on untouched main ([[hub-check-two-reds]]); then the live task with the most fenced
# blocks, chosen from the capture — and on 2026-11-25 one live file in 238 had one at all
# ([[check-board-mono-subject]]). A closed task follows, because that is a different route —
# the chronicle, fetched lazily — and most link targets in the live queue are closed, so it is
# the reader's COMMON path.
# `boardwaits` brings the check's own shapes of what waits, as `boardreader` brings the reader's
# page; `boardv1` is the feed the old collector wrote, which the page reads in the minutes
# between a landing and the collector's first run on the new code ([[board-ready-first]]).
# `boardhistory` brings the plan view's own series and opens on it from the URL, as a reload after a
# merge does; `boardv2` is the feed from before `history` ([[board-open-tasks-chart]]).
# `boardplan` brings the plan's own goals, every shape it draws among the captured ones; `boardv3`
# is the feed from before `plan` ([[board-plan-view]]); `boardv5` the feed from before the goals no
# session is planned for became rows ([[board-goals-without-sessions]]).
BOARD_SCENARIOS = (("boardreader", preview.READER_SPECIMEN, "live"),
                   ("live", "nextcloud-upgrade-rollback-door", "closed"),
                   ("boardunread", None, "unread"),
                   ("boardfollow", None, "follow"),
                   ("boardwaits", None, "waits"),
                   ("boardv1", None, "v1"),
                   ("boardv2", None, "v2"),
                   ("boardhistory", None, "history"),
                   ("boardv3", None, "v3"),
                   ("boardplan", None, "plan"),
                   ("boardv5", None, "v5"))
BOARD_QUERY = {"boardhistory": "view=plan&days=180"}


def assert_board_follow(m, r, scenario):
    """The looks after the fetch that opens the page ([[board-fresh-on-open]]). That fetch is
    answered before the run it wakes on msa2, so the page looks again 2, 4 and 8 s later and
    stops at the first snapshot that is not the one it opened on — both ways out fired: a run
    that lands between two looks (boardfollow), and a feed that never moves (every other pass)."""
    gets, first, then = m.get("gets"), m.get("rest") or {}, m.get("followed") or {}
    if scenario == "boardfollow":
        r.check("the opening fetch shows the board from the last look, marked old",
                first.get("age") == "2 h" and first.get("ageBad") is True,
                f"age={first.get('age')!r} bad={first.get('ageBad')}")
        r.check("a look after it shows the run the opening woke",
                bool(re.fullmatch(r"\d+s", then.get("age") or "")) and then.get("ageBad") is False,
                f"age={then.get('age')!r} bad={then.get('ageBad')}")
        r.check("…and the page looks no more once it has it", gets == 3,
                f"{gets} fetches of /api/board, want the opening one and two looks")
        return
    r.check("a board that never moves is looked at three times, then left to the minute's poll",
            gets == 4, f"{gets} fetches of /api/board, want the opening one and three looks")


# ── the plan view: the open tasks over time ([[board-open-tasks-chart]]) ──────────
#
# The collector puts the series on the feed — `history`: the tasks open at the end of each day and
# the tasks finished as done that day — and the page draws it; each assertion holds the drawn chart
# against the payload it was served, at every window. Daniel's words: "a linechart, only caring
# about open tasks. closed tasks can be bars".

PLAN_WINDOWS = (30, 60, 90, 180)
HIST_SUM = re.compile(r"^(\d+) open · ([+−±]\d+ (?:in \d+ d|since .+)) · (\d+) finished$")


def plan_expected(h, days):
    """What the chart must draw from history H at a window of DAYS days, read independently of the
    page: the line from the window's first day the queue existed to the feed's last; the finished
    per day to 60 days and per Monday week beyond, each bin only the window's days and a week cut
    short marked; the change across the window; and whether it reaches back before the queue."""
    to, frm = date.fromisoformat(h["to"]), date.fromisoformat(h["from"])
    t0 = to - timedelta(days=days - 1)
    s = max(t0, frm)

    def fin(d):
        return h["finished"][(d - frm).days]

    def span(a, b):
        return [a + timedelta(days=k) for k in range((b - a).days + 1)]

    if days > 60:
        bins, wk = [], s - timedelta(days=s.weekday())
        while wk <= to:
            a, b = max(wk, s), min(wk + timedelta(days=6), to)
            bins.append({"n": sum(fin(d) for d in span(a, b)), "from": a.isoformat(),
                         "to": b.isoformat(), "part": (b - a).days < 6})
            wk += timedelta(days=7)
    else:
        bins = [{"n": fin(d), "from": d.isoformat(), "to": d.isoformat(), "part": False}
                for d in span(s, to)]
    return {"points": (to - s).days + 1, "from": s.isoformat(), "to": to.isoformat(),
            "end": h["open"][-1], "bins": bins, "since": t0 < frm,
            "change": h["open"][-1] - h["open"][(s - frm).days],
            "finished": sum(b["n"] for b in bins)}


def signed(d):
    return f"{'+' if d > 0 else '−' if d < 0 else '±'}{abs(d)}"


def assert_board_plan(m, r, scenario, board):
    p = m.get("plan")
    if not isinstance(p, dict):
        r.check("the plan view was read", False, m.get("error") or "no plan measurement")
        return
    h, counts = board.get("history"), board.get("counts") or {}
    o, v, back = p["opened"], p["plan"], p["board"]
    w = {d: p["windows"][str(d)] for d in PLAN_WINDOWS}

    # The switch, and the URL that keeps the view and its window through the reload a merge sets off.
    if scenario in BOARD_QUERY:
        r.check("a page opened on the plan at 180 d — as a reload after a merge does — opens there",
                o["hidden"]["board"] and not o["hidden"]["plan"] and o["current"] == ["plan"]
                and p["openedChart"]["current"] == [180],
                f"opened {o}, window {p['openedChart']['current']}")
    else:
        r.check("the board is the resting view, and the switch says so",
                not o["hidden"]["board"] and o["hidden"]["plan"] and o["current"] == ["board"]
                and "view=" not in o["query"], f"opened {o}")
    r.check("a tap on plan swaps the board for the plan, and the URL keeps it",
            v["hidden"]["board"] and not v["hidden"]["plan"] and not v["hidden"]["switch"]
            and v["current"] == ["plan"] and "view=plan" in v["query"], f"after the tap {v}")
    r.check("a tap on board brings the board back, and the URL drops the view and the window",
            not back["hidden"]["board"] and back["hidden"]["plan"] and back["current"] == ["board"]
            and "view=" not in back["query"] and "days=" not in back["query"],
            f"after the tap {back}")
    bad = [f"{d} d: current {c['current']}, url {c['query']!r}" for d, c in w.items()
           if c["current"] != [d] or (f"days={d}" in c["query"]) != (d != 90)]
    r.check("one window is current at a time and the URL keeps it — 90 d, the first, leaves it out",
            not bad, "; ".join(bad) or "30, 60, 90 and 180 d, each current once")

    want_n = "–" if counts.get("tasks") is None else str(counts["tasks"])
    if not isinstance(h, dict):
        # ⚠ A feed from before the field, or a board never read, has no history — and that is not a
        # queue with no past: the chart says unread, the band keeps its count, its trend reads "–".
        bad = [f"{d} d: {c['unread']!r}, {c['points']} points, {len(c['bars'])} bars, band "
               f"{c['tile']}" for d, c in w.items()
               if not (c["unread"] or "").startswith("unread") or c["points"] or c["bars"]
               or c["tile"] != {"n": want_n, "trend": "· –", "spark": 0}]
        r.check("with no history in the feed the chart says unread, and the band its count with no trend",
                not bad, "; ".join(bad[:2]) or f"{w[90]['unread']!r}; band {w[90]['tile']}")
        return

    unplaced = h.get("unplaced") or []
    want_note = ("not on the line — no date it can place: " + ", ".join(
        f"{u['slug']} ({'open' if u['live'] else 'closed'})" for u in unplaced)) if unplaced else None
    lines, bars, sums, tiles, voids, notes, edges = [], [], [], [], [], [], []
    for d, c in w.items():
        e = plan_expected(h, d)
        if (c["points"], c["from"], c["to"], c["end"]) != (e["points"], e["from"], e["to"],
                                                           str(e["end"])):
            lines.append(f"{d} d: {c['points']} points {c['from']}..{c['to']} ending {c['end']}, "
                         f"want {e['points']} {e['from']}..{e['to']} ending {e['end']}")
        drawn = [(b["n"], b["from"], b["to"], b["part"]) for b in c["bars"]]
        want = [(b["n"], b["from"], b["to"], b["part"]) for b in e["bins"] if b["n"]]
        cap = "finished per week" if d > 60 else "finished per day"
        if drawn != want or c["cap"] != cap:
            at = next((i for i, (x, y) in enumerate(zip(drawn + [None] * len(want),
                                                        want + [None] * len(drawn))) if x != y), None)
            bars.append(f"{d} d: {c['cap']!r}, {len(drawn)} bars, want {len(want)}; at {at} drawn "
                        f"{(drawn + [None] * len(want))[at] if at is not None else '-'}, want "
                        f"{(want + [None] * len(drawn))[at] if at is not None else '-'}")
        mm = HIST_SUM.match(c["sum"])
        words = f"{signed(e['change'])} " + ("since" if e["since"] else f"in {d} d")
        if not mm or int(mm[1]) != e["end"] or not mm[2].startswith(words) or int(mm[3]) != e["finished"]:
            sums.append(f"{d} d: {c['sum']!r}, want '{e['end']} open · {words}… · "
                        f"{e['finished']} finished'")
        if c["tile"] != {"n": want_n, "trend": f"· {mm[2] if mm else '?'}", "spark": e["points"]}:
            tiles.append(f"{d} d: {c['tile']}, want {want_n}, '· {mm[2] if mm else '?'}', "
                         f"{e['points']} points")
        vd = c["void"]
        if (vd is not None) != e["since"] or (vd is not None and (
                c["firstX"] is None or abs(vd["edge"] - c["firstX"]) > 0.6
                or (vd["width"] >= 170) != (vd["label"] or "").startswith("the queue opened"))):
            voids.append(f"{d} d: well {vd}, line from x={c['firstX']}; reaches back before the "
                         f"queue: {e['since']}")
        if c["note"] != want_note:
            notes.append(f"{d} d: {c['note']!r}, want {want_note!r}")
        if c["overflow"] or c["docOverflow"]:
            edges.append(f"{d} d: end label past the panel {c['overflow']}, page {c['docOverflow']}")

    mine = scenario == "boardhistory"   # the check's own series: every shape must be there to look at
    r.check("the line draws one point per day of the window the queue has existed, to the feed's last",
            not lines, "; ".join(lines[:2]) or ", ".join(f"{d} d {c['points']}" for d, c in w.items())
            + f" points, ending {w[90]['end']}")
    r.check("the finished bars are the feed's own: per day to 60 d, per Monday week beyond, a week "
            "cut short marked",
            not bars and (not mine or (w[90]["bars"][0]["part"] and w[90]["bars"][-1]["part"])),
            "; ".join(bars[:2]) or ", ".join(f"{d} d {len(c['bars'])}" for d, c in w.items())
            + " bars")
    r.check("the chart's sum says the window's change and what was finished in it",
            not sums, "; ".join(sums[:2]) or w[90]["sum"])
    r.check("the band's open is the open count, with its trend and change over the chart's window",
            not tiles, "; ".join(tiles[:2]) or str(w[90]["tile"]))
    r.check("before the queue opened is a well that says so, never a line at zero",
            not voids and (not mine or w[180]["void"] is not None),
            "; ".join(voids[:2]) or f"180 d: {w[180]['void']}")
    r.check("a task the line cannot place is named under the chart, never dropped",
            not notes and (not mine or bool(unplaced)), "; ".join(notes[:2]) or repr(w[90]["note"]))
    live_unplaced = sum(1 for u in unplaced if u.get("live"))
    r.check("the line ends at the band's count, less the open tasks it cannot place",
            w[90]["end"] is not None and int(w[90]["end"]) + live_unplaced == counts.get("tasks"),
            f"line ends at {w[90]['end']}, {live_unplaced} open unplaced, band {counts.get('tasks')}")
    r.check("nothing in the plan view runs off the panel", not edges, "; ".join(edges) or "none")

    hv, last = p.get("hover") or {}, date.fromisoformat(h["to"])
    wk = plan_expected(h, 180)["bins"][-1]["n"]
    got = hv.get("lines") or []
    r.check("the readout under a finger names the day, its open count and what was finished, and "
            "goes when the finger does",
            bool(hv.get("shown")) and len(got) == 3 and str(last.day) in got[0]
            and last.strftime("%a") in got[0] and got[1] == f"{h['open'][-1]} open"
            and got[2].startswith(f"{wk} finished") and bool(hv.get("goneAfter")),
            f"{got}, want [{last:%a} {last.day} …, '{h['open'][-1]} open', '{wk} finished …'], "
            f"gone after: {hv.get('goneAfter')}")
    hue = p.get("hue") or {}
    r.check("the chart wears no hue: its bars in --dim, its line and the band's trend in --ink-2",
            bool(hue.get("dim")) and hue.get("bar") == hue.get("dim")
            and hue.get("line") == hue.get("ink2") == hue.get("spark"),
            f"bars {hue.get('bar')} (--dim {hue.get('dim')}), line {hue.get('line')}, trend "
            f"{hue.get('spark')} (--ink-2 {hue.get('ink2')})")


# ── the plan as order ([[board-plan-view]]) ───────────────────────────────────────
#
# The collector places every planned session — its column, its state, the waits between goals,
# the goals' order — and the page draws it; each assertion holds the drawn plan against the payload
# it was served. Daniel's words: "i can start this now" and "this is blocked by that", never a time
# prediction.

PL_KEYS = (("ready", "can start now"), ("running", "running"),
           ("once", "can start once its precondition holds"),
           ("queued", "after the session before it"), ("waits", "waits on other work or a date"))

# How Chromium's en-GB spells a day's short names — its ICU says `Sept`, where python says `Sep`
# (the agenda's pass met it), so the names are written out rather than left to a locale.
WEEKDAY_SHORT = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTH_SHORT = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sept", "Oct", "Nov", "Dec")


def until_day(iso, read_in):
    """board.js's untilDay: the day a row waits for — "Wed 2 Dec", the year only when it is not
    READ_IN, the year the board was read in — or as written, should it be no date a calendar has."""
    try:
        d = date.fromisoformat(iso) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", iso or "") else None
    except ValueError:
        d = None
    if d is None:
        return iso
    day = f"{WEEKDAY_SHORT[d.weekday()]} {d.day} {MONTH_SHORT[d.month - 1]}"
    return day if str(d.year) == read_in else f"{day} {d.year}"


def wait_line(w, read_in):
    """board.js's waitLine: what a waiting row or session says it waits on, and the day it waits
    for — READ_IN the year the board was read in."""
    what = [f"on {', '.join(w['on'])}" if w.get("on") else None,
            f"until {until_day(w['until'], read_in)}" if w.get("until") else None]
    line = f"waits {' · '.join(x for x in what if x)}" if any(what) else "waits — blocked"
    return f"{line} · through {w['via']}" if w.get("via") else line


def plan_tip(goal, s, own, read_in):
    """The readout under a finger on session S of GOAL, OWN its record on the goal's row."""
    once = "; ".join([x for x in [own.get("precondition")] if x]
                     + [f"{a} is done" for a in s.get("after") or []])
    why = {"waits": wait_line(s["waits"], read_in) if s.get("waits") else None,
           "once": f"can start once {once}", "ready": "can start now", "running": "running",
           "queued": "after the session before it" + (f" · once {once}" if once else "")}[s["state"]]
    col = s["col"]
    ahead = ("nothing stands in front of it" if col == 0
             else f"{col} step{'s stand' if col > 1 else ' stands'} in front of it")
    return ([f"{goal} · {own.get('kind') or 'session'}", f"#{s['n']} {own.get('title')}", why, ahead]
            + ([", ".join(own["tasks"])] if own.get("tasks") else []))


def assert_board_order(m, r, scenario, board):
    o = ((m.get("plan") or {}).get("order"))
    if not isinstance(o, dict):
        r.check("the plan was read", False, m.get("error") or "no plan measurement")
        return
    p = board.get("plan")
    if not isinstance(p, dict):
        if scenario == "boardplan":
            r.check("the scene could be set — the capture carries a plan", False,
                    f"schema {board.get('schema')!r}: capture again after the collector's first "
                    "run on board/v4")
            return
        # ⚠ A feed from before the field, or a board never read, has no plan — and that is not
        # "nothing is planned": the plan says unread and draws nothing.
        r.check("with no plan in the feed the plan says unread, and draws nothing",
                (o["unread"] or "").startswith("unread") and not o["lanes"] and not o["labs"]
                and not o["sum"], f"{o['unread']!r}, {len(o['lanes'])} lanes, sum {o['sum']!r}")
        return

    idx, lanes = board_nodes(board), p["lanes"]
    read_in = str(board.get("collected_at") or "")[:4]
    own = {(g, s["n"]): s for g, n in idx.items() for s in n.get("sessions") or []}
    mine = scenario == "boardplan"     # the check's own goals: every shape must be there to look at
    v6 = schema_at_least(board, 6)
    rows = plan_rows(p)
    bare = [x for _, x, _ in rows if "sessions" not in x]

    # The goals in the payload's order, each name on its own row and a link to its file: the lanes
    # that wait on nothing; the goals no session is planned for that wait on nothing, under their
    # legend — each with Daniel's priority word, saying it has no sessions yet or every session has
    # settled and the open tasks it holds; then what waits under its legend, the lanes first, the
    # goals with no session after them ([[board-goals-without-sessions]]). A legend where each
    # group begins, and only there.
    want_labs, legend = [], 0
    for goal, x, waits in rows:
        tier = 3 if waits else 2 if "sessions" not in x else 0
        if tier > legend:
            want_labs.append({"group": TIER_LABEL[tier]})
            legend = tier
        if "sessions" not in x:
            want_labs.append({"goal": goal, "waits": waits, "bare": True, "href": f"#{goal}",
                              "many": None, "prio": x["priority"], "next": bare_line(x, read_in)})
            continue
        s0, k = x["sessions"][0], len(x["unblocks"])
        o0 = own.get((goal, s0["n"]), {})
        nxt = f"#{s0['n']} {o0.get('title')}"
        want_labs.append({
            "goal": goal, "waits": waits, "bare": False, "href": f"#{goal}",
            "many": f"{k} wait{'s' if k == 1 else ''} on it" if k else None, "prio": None,
            "next": (f"{wait_line(s0['waits'], read_in)} · {nxt}" if x["state"] == "waits"
                     else f"running {nxt}" if x["state"] == "running" else nxt)})
    got_labs = [{k: v for k, v in lab.items() if k != "mid"} for lab in o["labs"]]
    at = next((i for i, (x, y) in enumerate(zip(got_labs + [None] * len(want_labs),
                                                want_labs + [None] * len(got_labs))) if x != y), None)
    shapes = {("held" if u["waits"] else "settled" if u["settled"] else "intent") for u in bare}
    r.check("one row per goal in the payload's order — what others wait on first with how many, the "
            "goals with no session planned under their legend, what waits last under its own — each "
            "name a link to its file",
            at is None and (not mine or (any(x.get("group") == TIER_LABEL[3] for x in want_labs)
                                         and (not v6 or {"intent", "settled", "held"} <= shapes))),
            f"{sum('goal' in x for x in got_labs)} goals, {len(bare)} with no session planned "
            f"({sorted(shapes)})" if at is None else
            f"at {at}: drawn {(got_labs + [None] * len(want_labs))[at]}, want "
            f"{(want_labs + [None] * len(got_labs))[at]}")

    # Every planned session drawn once, in its column and its state — the payload's, never the
    # page's own idea of either.
    colW, bad, drawn_states = o["colW"], [], set()
    for lane, got in zip(lanes, o["lanes"] + [None] * len(lanes)):
        want = [(s["n"], s["col"], s["state"]) for s in lane["sessions"]]
        have = None if got is None or not colW else [
            (b["n"], round((b["x"] - 4) / colW), b["state"]) for b in got["bars"]]
        if got is None or got["goal"] != lane["goal"] or have != want:
            bad.append(f"{lane['goal']}: drawn {have}, want {want}")
        drawn_states |= {b["state"] for b in (got or {}).get("bars", [])}
    n_sessions = sum(len(lane["sessions"]) for lane in lanes)
    r.check("every planned session is drawn once, in its column and its state",
            not bad and len(o["lanes"]) == len(lanes)
            and (not mine or set(dict(PL_KEYS)) <= drawn_states),
            "; ".join(bad[:2]) or f"{n_sessions} sessions in {len(lanes)} goals, "
            f"{len(o['lanes'])} drawn; looks {sorted(drawn_states)}")

    # Nothing that waits is drawn in the first column, now (Daniel, 2026-11-26,
    # [[board-blocked-until]]): a wait the plan cannot place after other work — a date, work no
    # session holds, a hand-set block — stands one step in front of its session. Read off the drawn
    # bars, so a collector that puts one back in now reds here on a capture of the live feed too;
    # the check's own goals carry a first session that waits for a date alone, the shape that sat
    # there before.
    waiting = [(g["goal"], b) for g in o["lanes"] for b in g["bars"] if b["state"] == "waits"]
    in_now = [f"{g}#{b['n']}" for g, b in waiting if colW and round((b["x"] - 4) / colW) == 0]
    dated_first = [lane["goal"] for lane in lanes if lane["sessions"][0]["state"] == "waits"
                   and (lane["sessions"][0].get("waits") or {}).get("until")]
    r.check("nothing that waits is drawn in the now column — a wait stands one step in front of "
            "its session",
            (bool(colW) or not lanes) and not in_now and (not mine or bool(dated_first)),
            f"in now: {', '.join(in_now[:4])}" if in_now else
            f"{len(waiting)} waiting bars, none in now; dated first sessions {dated_first[:3]}")

    # Each name sits on its own row: the names and the bars are two columns that must line up.
    mids = {lab["goal"]: lab["mid"] for lab in o["labs"] if "goal" in lab}
    off = [f"{g['goal']} {mids.get(g['goal'])} vs {g['bars'][0]['mid']}" for g in o["lanes"]
           if g["bars"] and (mids.get(g["goal"]) is None or abs(mids[g["goal"]] - g["bars"][0]["mid"]) > 1.5)]
    r.check("each goal's name sits on its own row of bars", not off and bool(o["lanes"]),
            "; ".join(off[:2]) or f"{len(o['lanes'])} rows")

    # Every wait between goals is a line, faint, and a soft `after:` draws none until a finger asks.
    hard = sorted((f"{e['from']['goal']}#{e['from']['n']}", f"{e['to']['goal']}#{e['to']['n']}")
                  for e in p["edges"] if not e["soft"])
    r.check("every wait between goals is a line, and only those",
            sorted(tuple(e) for e in o["edges"]) == hard
            and (not mine or (hard and any(e["soft"] for e in p["edges"]))),
            f"{len(o['edges'])} drawn, want {len(hard)}: {hard[:3]}")

    # A finger on a goal: its own waits bright, soft ones too; every goal it shares none with dims;
    # the readout says what the session is and why it sits where it does; all gone when it lifts.
    f = o.get("focus")
    if f:
        g = f["goal"]
        touch = [e for e in p["edges"] if g in (e["from"]["goal"], e["to"]["goal"])]
        near = {g} | {e[k]["goal"] for e in touch for k in ("from", "to")}
        apart = [lane["goal"] for lane in lanes if lane["goal"] not in near]
        # Every name the finger's goal shares no wait with dims, a goal with no session planned
        # among them — none can share one — in the order the rows are drawn.
        apart_labs = [goal for goal, _, _ in rows if goal not in near]
        lane = next(x for x in lanes if x["goal"] == g)
        s0 = lane["sessions"][0]
        tip = plan_tip(g, s0, own.get((g, s0["n"]), {}), read_in)
        r.check("a finger on a goal brightens its own waits, dims what shares none, and says why "
                "its session sits where it does — and all of it goes when the finger does",
                f["hot"] == len(touch) and f["soft"] == sum(e["soft"] for e in touch)
                and f["dimLanes"] == apart and f["dimLabs"] == apart_labs and f["baseDim"] is True
                and f["tip"] == tip and f["after"] == {"tipGone": True, "dim": 0, "hot": 0},
                f"{g}: {f['hot']} lines ({f['soft']} soft), want {len(touch)}; "
                f"{len(f['dimLanes'])} goals dimmed, want {len(apart)}; {len(f['dimLabs'])} names "
                f"dimmed, want {len(apart_labs)}; tip {f['tip']}, want {tip}; after {f['after']}")
    elif mine or any(True for _ in p["edges"]):
        r.check("a finger on a goal brightens its own waits", False,
                "no goal with a wait between goals was found to put a finger on")

    # A finger on the first goal that waits: its next session is never in now, so the readout says
    # how many steps stand in front of it — the words the finger above, on a goal others wait on and
    # so usually in now, never reads.
    first_wait = next((lane for lane in lanes if lane["state"] == "waits"), None)
    if first_wait or mine:
        wt = o.get("waitTip") or {}
        s0 = (first_wait or {"sessions": [{}]})["sessions"][0]
        want = (plan_tip(first_wait["goal"], s0, own.get((first_wait["goal"], s0["n"]), {}), read_in)
                if first_wait else None)
        r.check("a finger on a goal that waits says how many steps stand in front of its session",
                first_wait is not None and wt.get("goal") == first_wait["goal"]
                and wt.get("tip") == want and s0["col"] > 0,
                f"{wt.get('goal')}: tip {wt.get('tip')}, want {want}")

    total = sum(len(lane["sessions"]) for lane in lanes)
    cnt = {st: sum(lane["state"] == st for lane in lanes) for st in dict(PL_KEYS)}
    free = sum(1 for u in bare if not u["waits"])
    want_sum = " · ".join(x for x in [
        f"{cnt['running']} running" if cnt["running"] else None, f"{cnt['ready']} can start now",
        f"{cnt['once']} once a precondition holds",
        f"{free} with no session planned" if free else None,
        f"{cnt['waits'] + len(bare) - free} waiting",
        f"{total} sessions in {len(lanes)} goals"] if x) if lanes or bare else ""
    r.check("the plan's sum counts the goals by what their next session can do, and those with no "
            "session planned",
            o["sum"] == want_sum, f"{o['sum']!r}, want {want_sum!r}")
    # A board/v6 feed draws every goal with no session planned as a row, and names none beneath the
    # plan; a feed from before it names them there, as the page did then.
    want_keys = [w for st, w in PL_KEYS if st != "running" or cnt["running"]] if lanes or bare else []
    want_named = [] if v6 else p["unplanned"]
    r.check("the key names every look drawn, and a goal with no session planned is drawn as a row "
            "— or, from a feed before board/v6, named beneath",
            o["keys"] == want_keys and o["named"] == want_named
            and (not mine or bool(p["unplanned"])),
            f"keys {o['keys']}; named {o['named'][:4]}…, want {want_named[:4]}…")

    # Hue is severity: every look is --ink, --ink-2 or --dim, and what waits is told by its shape.
    h, hue = o.get("hue") or {}, (m.get("plan") or {}).get("hue") or {}
    ink, ink2, dim = hue.get("ink"), hue.get("ink2"), hue.get("dim")
    r.check("the plan wears no hue: can start now in --ink-2, running in --ink, once outlined in "
            "--ink-2, after the one before in --dim at .4, what waits dashed in --dim, its waits in "
            "--dim, and the priority of a goal with no session planned in --dim",
            bool(ink) and bool(ink2) and bool(dim) and h.get("ready") == ink2
            and (h.get("running") == ink if mine else h.get("running") in (None, ink))
            and h.get("once") == ink2
            and h.get("queued") == dim and h.get("queuedOp") == "0.4" and h.get("waits") == dim
            and h.get("waitsDash") not in (None, "none") and h.get("edge") == dim
            and (h.get("nameWaits") is None or h.get("nameWaits") == dim != h.get("name"))
            and (not bare or h.get("prio") == dim),
            f"{h}; --ink {ink}, --ink-2 {ink2}, --dim {dim}")
    r.check("nothing in the plan runs off the panel", not o["overflow"] and not o["docOverflow"],
            f"box past the panel {o['overflow']}, page {o['docOverflow']}")


def run_board(fixtures_dir, chromium) -> int:
    failed = 0
    for scenario, open_slug, kind in BOARD_SCENARIOS:
        fixtures = load_fixtures(scenario, fixtures_dir)
        if "board" not in fixtures:
            print(f"  board    {scenario}  SKIPPED — no board.json fixture")
            continue
        port = free_port()
        srv = ThreadingHTTPServer(("127.0.0.1", port),
                                  build_handler(fixtures, preview.production_csp()))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{port}/_board.html"
            query = [f"open={open_slug}"] if open_slug else []
            if scenario in BOARD_QUERY:
                query.append(BOARD_QUERY[scenario])
            if query:
                url += "?" + "&".join(query)
            # The probe waits out the looks after the opening fetch (8 s) before the reader.
            m = render(chromium, url, budget_ms=20000)
        finally:
            srv.shutdown()
        print(f"  board    {scenario}"
              + (f"  (+{kind} reader {open_slug})" if open_slug else ""))
        r = Result()
        if not m.get("ok", True):
            r.check("the probe ran without throwing", False, m.get("error", "?"))
        assert_board(m, r, scenario)
        if scenario != "boardunread" and "board" in m:
            assert_board_waits(m, r, scenario, fixtures["board"])
        assert_board_follow(m, r, scenario)
        assert_board_plan(m, r, scenario, fixtures["board"])
        assert_board_order(m, r, scenario, fixtures["board"])
        if open_slug:
            assert_reader(m, r, kind)
        failed += r.failed
    return failed


# ── the agenda page ────────────────────────────────────────────────────────────
#
# The page's one piece of state — which list is shown — and its one write. Every
# assertion below is a way the card could be wrong while looking right: a project's list
# quietly cut at the due list's twelve rows, a row filed under the UTC day instead of
# the Berlin one, a closed task that stays struck for good, a button for a list that
# could not be read.

AGENDA_SCENARIOS = ("agenda", "agendaunread", "agendav1", "agendafollow")
INBOX_ORDER = ["o1", "o2", "t1", "m1", "l0", "l1", "l2", "l3", "r1", "l4", "y1", "u1", "u2"]
DUE_TAIL = "+4 more"                     # 16 due in the fixture, 12 drawn


def _day_label(offset):
    """What the page should call the day `offset` days out — as a pattern, because the
    month's short name is the browser's to choose (ICU says `Sept`, python says `Sep`)."""
    today = preview.datetime.now(preview.BERLIN).date()
    d = today + preview.timedelta(days=offset)
    year = f" {d.year % 100:02d}" if d.year != today.year else ""
    return re.compile(rf"{d.day} [A-Z][a-z]{{2,3}}{year}")


def _rows(v):
    return {row["id"]: row for row in v["rows"]}


def assert_agenda_rest(v, r, chips):
    """The resting card: the due list, and the buttons (or none)."""
    got = [(c["id"], c["name"], c["n"]) for c in v["chips"]]
    r.check("the buttons are `due` and each project with an open task", got == chips,
            f"{got}")
    r.check("the list at rest is the due list, overdue first, twelve rows",
            len(v["rows"]) == 12 and [x["id"] for x in v["rows"][:2]] == ["o1", "o2"]
            and all(x["over"] for x in v["rows"]),
            f"{len(v['rows'])} rows, first {[x['id'] for x in v['rows'][:2]]}")
    r.check("and it says how many rows that cost", v["more"] == DUE_TAIL, repr(v["more"]))
    r.check("the tallies count the whole due list", v["tallies"] == ["14", "2"],
            f"{v['tallies']}")
    r.check("every row carries its ✓", all(x["tick"] for x in v["rows"]),
            f"{sum(x['tick'] for x in v['rows'])} of {len(v['rows'])}")
    r.check("nothing overflows the page", not v["docOverflow"], "")


def assert_agenda_follow(m, r, scenario):
    """The looks after the fetch that opens the page ([[agenda-fresh-on-open]]). That fetch is
    answered before the run it wakes on msa2, so the page looks again 2, 4 and 8 s later and
    stops at the first snapshot that is not the one it opened on — both ways out fired: a run
    that lands between two looks, and a feed that never moves."""
    gets, first, then = m.get("gets"), m["rest"], m["followed"]
    if scenario == "agendafollow":
        r.check("the opening fetch shows the snapshot from the last look, grey",
                first["age"] == "120m old" and first["ageBad"],
                f"age={first['age']!r} bad={first['ageBad']}")
        r.check("a look after it shows the run the opening woke",
                bool(re.fullmatch(r"\d+s", then["age"])) and not then["ageBad"],
                f"age={then['age']!r} bad={then['ageBad']}")
        r.check("…and the page looks no more once it has it", gets == 3,
                f"{gets} fetches of /api/agenda, want the opening one and two looks")
        return
    r.check("a feed that never moves is looked at three times, then left to the minute's poll",
            gets == 4, f"{gets} fetches of /api/agenda, want the opening one and three looks")


def assert_agenda(m, r, scenario):
    rest = m["rest"]
    assert_agenda_follow(m, r, scenario)
    if scenario == "agendafollow":
        return
    if scenario == "agendaunread":
        # ⚠ "Could not look" is not "no projects": no button is offered for a list
        # that was not read, and the page names which half of the feed is down.
        assert_agenda_rest(rest, r, [])
        r.check("an unread project feed is named", rest["age"] == "todoist-projects down"
                and rest["ageBad"], f"age={rest['age']!r} bad={rest['ageBad']}")
        return
    if scenario == "agendav1":
        assert_agenda_rest(rest, r, [])
        r.check("the old feed is not a fault", not rest["ageBad"], f"age={rest['age']!r}")
        return

    # An empty project (Arbeit) has no button; `due` is the one that is pressed.
    assert_agenda_rest(rest, r, [("due", "due", "16"),
                                 ("pInbox", "Inbox", str(len(INBOX_ORDER))),
                                 ("pSec", "manamesh-security", "9")])
    cur = [c["id"] for c in rest["chips"] if c["current"] and c["pressed"] == "true"]
    r.check("`due` is the pressed one at rest", cur == ["due"], f"{cur}")
    r.check("the buttons are wall targets, and no name is cut",
            all(c["h"] >= 44 and not c["cut"] for c in rest["chips"]),
            f"{[(c['name'], c['h'], c['cut']) for c in rest['chips']]}")
    r.check("they sit beside the tallies, inside the card",
            rest["level"] is not None and rest["level"] <= 12 and rest["inCard"],
            f"centres {rest['level']}px apart, inCard={rest['inCard']}")

    # ── a project's list ──
    box = m["inbox"]
    cur = [c["id"] for c in box["chips"] if c["current"] and c["pressed"] == "true"]
    r.check("a tap moves the pressed state to that project", cur == ["pInbox"], f"{cur}")
    ids = [x["id"] for x in box["rows"]]
    # ⭐ THIRTEEN rows, past the due list's twelve, with no count line: a project is
    # shown whole. And `l0` leads its day although the feed shipped it after `l1`.
    r.check("a project is shown whole, in the order it comes due", ids == INBOX_ORDER
            and box["more"] is None, f"{ids} more={box['more']!r}")
    rows = _rows(box)
    words = {"o1": "overdue", "o2": "overdue", "t1": "today", "m1": "tomorrow",
             "u1": "no date", "u2": "no date"}
    off = [f"{k}={rows[k]['when']!r}" if k in rows else f"{k} is not drawn"
           for k, w in words.items() if rows.get(k, {}).get("when") != w]
    r.check("overdue, today, tomorrow and undated are said in words", not off,
            "; ".join(off) or f"{len(words)} rows")
    # ⭐ `l2` is 00:30 Berlin three days out; its UTC string carries the day before.
    days = {"l0": 2, "l1": 2, "l2": 3, "l3": 3, "r1": 5, "l4": 7, "y1": 400}
    off = [f"{k}={rows[k]['when']!r} want {_day_label(n).pattern}" if k in rows
           else f"{k} is not drawn" for k, n in days.items()
           if not _day_label(n).fullmatch(rows.get(k, {}).get("when", ""))]
    r.check("a later row is labelled with its BERLIN day, the year only when it differs",
            not off, "; ".join(off) or
            f"l2={rows['l2']['when']!r} y1={rows['y1']['when']!r}")
    r.check("only what is overdue is drawn overdue",
            [x["id"] for x in box["rows"] if x["over"]] == ["o1", "o2"],
            f"{[x['id'] for x in box['rows'] if x['over']]}")

    # ── the write, from a project's list ──
    r.check("the ✓ posts the task's own id, from any list", m["posted"] == ["r1", "bad1"],
            f"{m['posted']}")
    bad = _rows(m["refused"]).get("bad1", {})
    r.check("a refused close un-strikes and says so",
            bad.get("failed") is True and bad.get("done") is False, f"{bad}")
    sec = m["sec"]
    # ⚠ Read again after the list has been drawn afresh, twice over. The row above is the
    # one the tap touched; a page that only un-struck THAT element and kept the task in
    # its books would strike it again at the next render, for good — a failed close kept
    # silently, which is the one thing this button must never do.
    again = _rows(sec).get("bad1", {})
    r.check("…and it stays un-struck when the list is drawn again",
            again.get("done") is False, f"{again}")
    r.check("what the feed left out of a project is a count",
            [x["id"] for x in sec["rows"]] == ["s1", "s2", "s3", "bad1"]
            and sec["more"] == "+5 more in Todoist", f"{len(sec['rows'])} rows, {sec['more']!r}")

    # ── letting a struck row go ──
    def struck(name):
        return _rows(m[name]).get("r1", {}).get("done")
    r.check("a closed row stays struck across a change of list", struck("struck") is True,
            f"{struck('struck')}")
    r.check("…and through the SAME snapshot fetched again", struck("same") is True,
            f"{struck('same')}")
    r.check("…and through one newer snapshot", struck("one") is True, f"{struck('one')}")
    back = _rows(m["two"]).get("r1", {})
    r.check("after two newer snapshots a recurring task is back, on its next date",
            back.get("done") is False and bool(_day_label(12).fullmatch(back.get("when", ""))),
            f"{back}")

    # ── a project that empties ──
    gone = m["emptied"]
    r.check("a project that empties takes its button, and the list goes back to `due`",
            [(c["id"], c["current"]) for c in gone["chips"]] == [("due", True), ("pInbox", False)]
            and len(gone["rows"]) == 12 and gone["more"] == DUE_TAIL,
            f"{[(c['id'], c['current']) for c in gone['chips']]} {len(gone['rows'])} rows")


def run_agenda(fixtures_dir, chromium) -> int:
    failed = 0
    for scenario in AGENDA_SCENARIOS:
        fixtures = load_fixtures(scenario, fixtures_dir)
        port = free_port()
        srv = ThreadingHTTPServer(("127.0.0.1", port),
                                  build_handler(fixtures, preview.production_csp()))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{port}/_agenda.html"
            # The probe waits out the looks after the opening fetch (8 s) before its walk.
            m = render(chromium, url + ("?walk=1" if scenario == "agenda" else ""),
                       budget_ms=20000)
        finally:
            srv.shutdown()
        print(f"  agenda   {scenario}")
        r = Result()
        if not m.get("ok", True):
            r.check("the probe ran without throwing", False, m.get("error", "?"))
        else:
            assert_agenda(m, r, scenario)
        failed += r.failed
    return failed


# ── the cams page ──────────────────────────────────────────────────────────────
#
# [[printer-camera-live-view]]: a top bar turning each camera on and off, the cameras that are on one
# under another, each as large as fits the screen, and a print's still opening it with its camera on.
# Two loads of the page in one browser profile on one server — the same origin, so the second finds
# what the first kept — over three cameras as bambu-cams would list them (preview.py's `cams`): the A1's
# pictures and two video cameras, which the page's rule stands H2D, X1C, A1.
CAMS_ORDER = ["h2d", "x1c", "a1"]


def assert_cams(first, second, r):
    rest, on, off, a1 = first["rest"], first["h2dOn"], first["h2dOff"], first["a1On"]
    pressed = lambda v: [b["cam"] for b in v["buttons"] if b["pressed"] == "true" and b["current"]]
    r.check("cams: the page is on the rail, marked as the one shown", rest["rail"] == "/cams.html",
            str(rest["rail"]))
    r.check("cams: the bar has a button per camera, video above pictures, otherwise by name",
            [b["cam"] for b in rest["buttons"]] == CAMS_ORDER
            and [b["label"] for b in rest["buttons"]] == ["H2D", "X1C", "A1"],
            str([(b["cam"], b["label"]) for b in rest["buttons"]]))
    r.check("cams: every button is a wall target, 44 px tall",
            all(b["h"] >= 44 for b in rest["buttons"]), str([b["h"] for b in rest["buttons"]]))
    r.check("cams: the figures stand in the bar's order", rest["figures"] == CAMS_ORDER,
            str(rest["figures"]))
    # ⭐ Only on demand: nothing remembered is every camera off — and no camera asked for.
    r.check("cams: remembering nothing, every camera is off and none is asked for",
            pressed(rest) == [] and rest["shown"] == [] and first["restAsked"] == []
            and rest["note"] == "every camera is off — turn one on above",
            f"{pressed(rest)} {rest['shown']} asked {first['restAsked']} note {rest['note']!r}")
    r.check("cams: a button turns its camera on — its picture drawn, it alone asked for",
            pressed(on) == ["h2d"] and on["shown"] == ["h2d"] and set(first["h2dAsked"]) == {"h2d"}
            and on["note"] is None and on["stored"] == '["h2d"]',
            f"{pressed(on)} {on['shown']} asked {first['h2dAsked']} stored {on['stored']!r}")
    r.check("cams: the same button turns it off again",
            pressed(off) == [] and off["shown"] == [] and off["stored"] == "[]"
            and off["note"] == "every camera is off — turn one on above",
            f"{pressed(off)} {off['shown']} stored {off['stored']!r}")
    r.check("cams: another camera on, and the browser keeps it",
            pressed(a1) == ["a1"] and a1["shown"] == ["a1"] and a1["stored"] == '["a1"]',
            f"{pressed(a1)} {a1['shown']} stored {a1['stored']!r}")
    # The way in from a still: its camera on, the others as the browser remembered them.
    back = second["back"]
    r.check("cams: opened from a still, its camera is on beside the one remembered",
            pressed(back) == ["x1c", "a1"] and back["shown"] == ["x1c", "a1"]
            and set(second["backAsked"]) == {"x1c", "a1"},
            f"{pressed(back)} {back['shown']} asked {second['backAsked']}")
    r.check("cams: the still's link has done its work — a reload shows what the bar says",
            back["search"] == "" and sorted(json.loads(back["stored"] or "[]")) == ["a1", "x1c"],
            f"search {back['search']!r} stored {back['stored']!r}")
    # ⭐ As large as it fits (Daniel: "3. yep as big as it fits."): every camera that is on fits the
    # screen whole below the bar, the first one at the top of the page, in its picture's own
    # proportion — and none could be larger: as wide as the column, or as tall as the screen allows.
    g = second["geo"]
    cams = g["cams"]
    ratio = 768 / 540   # tools/still.jpg, the picture the stand-in sends
    r.check("cams: each camera keeps its picture's proportion",
            len(cams) == 2 and all(abs(c["ratio"] - ratio) < 0.01 for c in cams),
            str([(c["cam"], c["ratio"]) for c in cams]))
    r.check("cams: the first camera fits the screen whole at the top of the page",
            bool(cams) and cams[0]["bottom"] <= g["vh"], f"{cams[:1]} screen {g['vh']}")
    r.check("cams: each camera fits whole below the bar",
            all(c["figH"] + g["bar"] <= g["vh"] for c in cams),
            f"{[(c['cam'], c['figH']) for c in cams]} bar {g['bar']} screen {g['vh']}")
    # Larger would not fit: each is as wide as the column, or — standing where the first does — it
    # reaches to within a few pixels of the screen's foot.
    top = cams[0]["top"] if cams else 0
    r.check("cams: and none could be larger — as wide as the column, or as tall as fits",
            all(g["colW"] - c["w"] <= 1 or 0 <= g["vh"] - (top + c["figH"]) <= 8 for c in cams),
            f"{[(c['cam'], c['w'], c['h'], c['figH']) for c in cams]} column {g['colW']} "
            f"first at {top} screen {g['vh']}")


def run_cams(fixtures_dir, chromium) -> int:
    fixtures = load_fixtures("cams", fixtures_dir)
    port = free_port()
    handler = build_handler(fixtures, preview.production_csp())
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    profile = tempfile.mkdtemp(prefix="hub-cams-")
    try:
        url = f"http://127.0.0.1:{port}/_cams.html"
        first = render(chromium, url, profile=profile)
        handler.asked.clear()
        second = render(chromium, url + "?cam=x1c&phase=2", profile=profile)
    finally:
        srv.shutdown()
        shutil.rmtree(profile, ignore_errors=True)
    print("  cams")
    r = Result()
    broken = [m.get("error", "?") for m in (first, second) if not m.get("ok", True)]
    if broken:
        r.check("the probe ran without throwing", False, "; ".join(broken))
    else:
        assert_cams(first, second, r)
    return r.failed


def run_static() -> int:
    """The passes that need no browser — so they can run where chromium cannot.

    Whether chromium belongs in the forge gate is [[hub-render-gate]]'s call to make
    (it costs nixci's serial slots). The rail comparison has no such cost and catches a
    class that has already drifted twice, so it runs in the gate today
    (checks.hub-rail-in-step) and here as part of the suite — and so does the wall's part
    of every page, whose miss paged Daniel.
    """
    print("  static   (no browser)")
    r = Result()
    assert_rail(r)
    assert_wall(r)
    return r.failed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fixtures", metavar="DIR")
    ap.add_argument("--scenario", default="all",
                    help=f"one of: all, agenda, cams and board (those pages' own passes), {', '.join(PLAN)}")
    ap.add_argument("--chromium", help="path to a chromium binary")
    ap.add_argument("--static", action="store_true",
                    help="only the passes that need no browser (and no fixtures)")
    args = ap.parse_args(argv)
    if not args.static and not args.fixtures:
        ap.error("--fixtures is required unless --static")

    if args.static:
        failed = run_static()
        print()
        print(f"{failed} assertion(s) FAILED" if failed else "every static assertion held")
        return 1 if failed else 0

    # The agenda and cams pages' passes run alone under their own names: each builds its feed
    # itself, so it needs no captured fixture — an empty --fixtures directory will do.
    names = [] if args.scenario in ("agenda", "cams", "board") else \
        list(PLAN) if args.scenario == "all" else [args.scenario]
    for n in names:
        if n not in PLAN:
            sys.exit(f"no assertions for scenario {n!r} (have: {', '.join(PLAN)}, agenda, cams, board)")

    chromium = find_chromium(args.chromium)
    failed = 0
    for n in names:
        failed += run_scenario(n, args.fixtures, chromium, PLAN[n][1])
    if args.scenario == "agenda":
        failed += run_agenda(args.fixtures, chromium)
    if args.scenario == "cams":
        failed += run_cams(args.fixtures, chromium)
    if args.scenario == "board":
        failed += run_board(args.fixtures, chromium)
    if args.scenario == "all":
        failed += run_motion(args.fixtures, chromium)
        failed += run_press_close(args.fixtures, chromium)
        failed += run_no_nan(args.fixtures, chromium)
        failed += run_board(args.fixtures, chromium)
        failed += run_agenda(args.fixtures, chromium)
        failed += run_cams(args.fixtures, chromium)
        failed += run_static()

    print()
    if failed:
        print(f"{failed} assertion(s) FAILED — the wall would render wrong")
        return 1
    print("every assertion held")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
