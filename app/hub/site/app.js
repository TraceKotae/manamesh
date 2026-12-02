// app/hub — the home screen's whole runtime (ADR-0058 mold: vanilla, no framework).
// Three pollers patch the DOM in place: /api/host 5s, /api/omada 30s, /api/estate 60s.
// Staleness is per-instrument and payload-driven: each source carries collected_at, and
// everything it feeds greys itself past ~3x its writer's cadence (hoststats ~5s fast
// lane / 60s heavy lane via heavy_at, omada ~2min, gatus live) — so "the page is up
// but a collector is stuck" is visible, not silently stale. Built for an always-on kiosk: the offline banner covers a dead
// pod/mesh, and the page reloads itself when index.html's ETag changes (a merged PR
// reaches the wall untouched).
//
// Rendering follows one rule (README §design): a ring is a fraction of capacity and a
// FULL RING IS ALWAYS BAD. Anything good at 100% — estate health — must not be a ring.
"use strict";

const $ = (id) => document.getElementById(id);

// All human-facing times render in Berlin, explicitly: estate hosts (wallbee, the
// wall's box, included) run Etc/UTC by convention, so the browser's own zone is UTC on
// the wall — new Date() alone would show a clock two hours wrong to the human in
// front of it.
const TZ = "Europe/Berlin";

// ---------------------------------------------------------------- helpers

async function getJSON(url) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), 8000);
  try {
    const r = await fetch(url, { signal: ctl.signal, cache: "no-store" });
    if (!r.ok) throw new Error(`${url} -> ${r.status}`);
    return await r.json();
  } finally {
    clearTimeout(t);
  }
}

const mbps = (bps) => (bps / 1e6).toFixed(bps >= 99.5e6 ? 0 : 1);
const gib = (b) => (b / 2 ** 30).toFixed(b >= 99.5 * 2 ** 30 ? 0 : 1);
const tib = (b) => (b / 2 ** 40).toFixed(2);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

// Clamped at zero: msa2 stamps collected_at from its own clock, so a second or two of
// NTP skew against the browser would otherwise render an age of "-2s".
// ⭐ `null` means "no answer" — and UNPARSEABLE is no answer, exactly like absent.
// This used to return NaN for anything `Date.parse` could not read, and NaN is the worst
// of the three: every caller guards `== null`, which is FALSE for NaN, and every
// comparison against it (`>= UPDATE_BAD_S`, `> 20`) is also false — so a bad timestamp
// read as "fresh" everywhere and printed `NaNd ago` where it reached the glass (the
// cleanup chip did exactly that, for as long as it had existed). Absent and wrong are
// the same answer here — *no answer* — and the callers already know how to say it.
function ageSeconds(iso) {
  if (!iso) return null;
  const t = Date.parse(iso);
  return Number.isFinite(t) ? Math.max(0, Math.round((Date.now() - t) / 1000)) : null;
}

// ⭐ Days past 48h, added 2026-08-23 with the update tile: a threshold stated in DAYS
// ("yellow at 7, red at 14") announced itself as "192h ago", which is a number nobody
// converts from across a room. The unit has to match the decision the reader is making.
// Every other tile inherits it and reads better for it — an unstamped backup job says
// "3d ago" instead of "72h ago".
function agoStr(iso) {
  const s = ageSeconds(iso);
  if (s == null) return "?";
  return s < 90 ? `${s}s ago`
       : s < 5400 ? `${Math.round(s / 60)}m ago`
       : s < 172800 ? `${Math.round(s / 3600)}h ago`
       : `${Math.round(s / 86400)}d ago`;
}

// Grey every instrument a source feeds once its payload outlives ~3x the writer's cadence.
function setAge(ids, ageId, iso, staleAfterS) {
  const age = ageSeconds(iso);
  const el = $(ageId);
  const stale = age == null || age > staleAfterS;
  for (const id of ids) $(id).classList.toggle("stale", stale);
  el.classList.toggle("bad", stale);
  setText(el, age == null ? "no data" : age < 90 ? `${age}s` : `${Math.round(age / 60)}m old`);
}

function markStale(ids, ageId, why) {
  for (const id of ids) $(id).classList.add("stale");
  setText($(ageId), why);
  $(ageId).classList.add("bad");
}

// ---------------------------------------------------------------- keyed lists
//
// ⭐ Create once, update in place, remove what is gone. The strip renderer has always
// done this by hand (see renderStrips) because it HAD to: re-inserting a node kills its
// running width transition, and the first cell renderer rebuilt everything per poll on
// detached nodes, so every bar spawned at its glide target. Everything else on this
// page used innerHTML, which is the same bug in a quieter form — a node that is
// REPLACED can only appear, never move, so no row could ever transition and every
// change read as a snap. One helper now, used by every list on the page.
//
// `key` must be stable across polls and unique within its box: it IS the identity that
// survives, and two rows sharing one key silently collapse into one.
// How long a leaving row is kept in the DOM after it starts collapsing. Must
// out-last --leave in app.css; the row is inert (`.leaving`, pointer-events none,
// key freed) for the whole window, so over-waiting costs nothing and under-waiting
// deletes the animation.
const LEAVE_MS = 320;

// A row going OUT of existence. It stops being addressable immediately — the key
// is freed and `leaving` marks it out of every index calculation — and only then
// collapses, so its siblings close the gap in the same movement instead of
// snapping up once it is gone. ⭐ Freeing the key is the load-bearing half: a row
// that comes back mid-exit (a lane that flaps across two polls) must become a NEW
// node, or `find(c => c.dataset.key === k)` hands the next render a corpse that is
// already animating to zero height.
// ⭐ The duration is passed in, not read from a constant. It used to be one global
// pair — LEAVE_MS here and `--leave` in app.css — shared by all eight lists, so the
// 5 s-poll CI lanes and the tiles were locked to the same number and slowing one meant
// a finished lane holding its space for most of a poll cycle. The CSS variable is
// written per element so the two can no longer disagree: the JS timeout that REMOVES
// the node must outlast the CSS that collapses it, or the corpse is yanked mid-fold.
// ⭐ Despawn is the spawn run backwards, and it is a SEQUENCE for the same reason the
// arrival is: a row that simply collapses has no middle to watch. Strings leave first,
// then the structure, then the rails un-draw, then the frame closes, and only then does
// the height fold — so the gap closes after the thing in it has gone, not around it.
const LEAVE_TEXT = [0, 0.20];
const LEAVE_BONES = [0.10, 0.32];
const LEAVE_RAILS = [0.18, 0.40];
const LEAVE_FRAME = [0.30, 0.58];
const LEAVE_FOLD = 0.54;   // where the height starts collapsing under all of it
// ⭐ Marked gone IMMEDIATELY, animated when the queue reaches it. `leaving` and the
// freed key are data-model facts — every later render must index the list as though the
// row has already gone — so they are set here, synchronously, and only the gesture is
// deferred. Queueing the whole thing would leave a departed row still keyed and still
// counted for however long another area was busy.
function leaveRow(el, ms) {
  el.dataset.leaving = "1";
  el.dataset.key = "";
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) { el.remove(); return; }
  queueGesture({ box: el, ms, run: (t) => leaveRowNow(el, t || 1) });
}

function leaveRowNow(el, ms) {
  const h = el.getBoundingClientRect().height;
  // The fold is the tail of the gesture, so it gets what is left after the wait.
  el.style.setProperty("--leave", `${Math.round(ms * (1 - LEAVE_FOLD))}ms`);
  el.style.setProperty("--leavewait", `${Math.round(ms * LEAVE_FOLD)}ms`);
  el.style.height = `${h}px`;
  void el.offsetHeight;                 // commit the measured height first
  el.classList.add("leaving");

  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const at = (f) => Math.round(ms * f);
    const span = ([a, b]) => ({ delay: at(a), duration: at(b) - at(a) });
    const out = (nodes, phase, kf) => nodes.forEach((n, i) => n.animate(kf, {
      ...span(phase), delay: span(phase).delay + Math.min(i * at(SPAWN_STEP), at(0.12)),
      easing: "ease-in", fill: "forwards", id: SPAWN_ID }));
    const fade = [{ opacity: 1, transform: "translateY(0)" },
                  { opacity: 0, transform: "translateY(-4px)" }];
    const [rails, bones, text] = bandsOf(el);
    out(text, LEAVE_TEXT, fade);
    out(bones, LEAVE_BONES, fade);
    out(rails, LEAVE_RAILS, [{ transform: "scaleX(1)" }, { transform: "scaleX(0)" }]);
    el.animate([{ clipPath: "inset(0 0 0 0)" }, { clipPath: "inset(0 100% 100% 0)" }],
               { ...span(LEAVE_FRAME), easing: "ease-in", fill: "forwards",
                 id: SPAWN_ID });
  }
  el.style.height = "0px";
  setTimeout(() => el.remove(), ms + 60);
}

// ⭐ One row per key, whatever a producer ships ([[hub-oai-two-answers-one-turn]]). Two items
// under one key can never match the DOM's order, so the loop below moved every row after them
// on every render — on the wall, each row replaying its entrance once a second, for as long as
// a held turn's two answers were in flight. The first item of a key is drawn and the rest are
// dropped, each named once in the console: a producer's fault, never the wall's motion.
const dupNamed = new Set();
function firstOfEachKey(box, items, key) {
  const seen = new Set();
  return items.filter((item) => {
    const k = key(item);
    if (!seen.has(k)) { seen.add(k); return true; }
    if (!dupNamed.has(`${box.id}|${k}`)) {
      dupNamed.add(`${box.id}|${k}`);
      console.warn(`hub: #${box.id} was handed two rows under one key; the later is not drawn:`, k);
    }
    return false;
  });
}

function syncList(box, items, { key, create, update, pace = PACE.row }) {
  items = firstOfEachKey(box, items, key);
  const motion = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  const live = () => [...box.children].filter((c) => !c.dataset.leaving);

  // FLIP, first half: where every surviving row is right now. One read of the
  // whole list before any mutation — batched deliberately, because interleaving
  // reads and writes is what turns a cheap transform animation into a layout
  // thrash on a Pi.
  const before = new Map();
  if (motion) {
    for (const el of live()) {
      const r = el.getBoundingClientRect();
      before.set(el.dataset.key, [r.left, r.top]);
    }
  }

  const want = new Set(items.map(key));
  for (const el of [...box.children]) {
    if (el.dataset.leaving || want.has(el.dataset.key)) continue;
    if (motion) leaveRow(el, pace.leave); else el.remove();
  }
  const born = [];
  items.forEach((item, i) => {
    const k = key(item);
    const now = live();
    let el = now.find((c) => c.dataset.key === k);
    const fresh = !el;
    if (fresh) { el = create(item); el.dataset.key = k; }
    // ⭐ Marked BEFORE update populates it, so every setText inside a spawning row sees
    // the flag and stands down — the row owns the reveal, and a label that also played
    // its own entrance would animate twice and hide the stagger.
    if (fresh && motion) el.dataset.spawn = "1";
    // Reorder only when the order actually changed — an unconditional insertBefore
    // moves the node, and a moved node restarts its transitions.
    if (now[i] !== el) box.insertBefore(el, now[i] ?? null);
    update(el, item, fresh);
    if (fresh && motion) born.push(el);
  });
  // ...and the sequence runs after update, because the bands are read off the populated
  // DOM: `[data-txt]` does not exist until the strings have been written. One job for
  // the whole batch, not one per row — the queue sequences AREAS, and five lanes
  // arriving together are one area's arrival, not five.
  // ⭐ Rows only get a gesture of their own once their AREA has made its entrance.
  // Before that they belong to the area's arrival — queueing them separately is what
  // left `#spine` and `#shelf` standing empty while their rows trickled in.
  if (born.length) {
    const area = box.closest(AREA_SEL);
    if (area && !arrived.has(area)) arriveArea(area);
    else {
      queueGesture({ box, ms: pace.spawn, hold: born,
                     run: (ms) => { for (const el of born) spawnIn(el, ms); } });
    }
  }

  // FLIP, second half: hand each moved row its own inverse and release it. Fresh
  // rows are skipped — they have no `before`, and they already arrive on the
  // `settle` keyframe; giving them a transform too would fight it.
  if (!motion) return;
  for (const el of live()) {
    const was = before.get(el.dataset.key);
    if (!was) continue;
    const r = el.getBoundingClientRect();
    const dx = was[0] - r.left, dy = was[1] - r.top;
    if (!dx && !dy) continue;
    // ⭐ The shove is its OWN beat now, and it has to be slow enough to read as one:
    // the room opens, and only then does the new thing start building in it. Written
    // as a custom property rather than an inline `transition`, because an inline
    // shorthand would also out-cascade `.leaving`'s transition and break the fold.
    el.style.setProperty("--shove", `${pace.shove}ms`);
    el.style.transition = "none";
    el.style.transform = `translate(${dx}px, ${dy}px)`;
    requestAnimationFrame(() => { el.style.transition = ""; el.style.transform = ""; });
  }
}

// A throw in model/render code is NOT "unreachable" — the payload arrived and
// the fault is the page's own. Grey the same instruments with the state NAMED
// and keep the stack in the console: a transient throw used to die in the same
// catch as a dead pod, freezing the zone on its last good frame — whose CSS
// glides kept running, so it LOOKED alive (hub-wall-render-freeze, 2026-08-12).
// The state self-clears on the next clean render, exactly like staleness.
function renderFault(err, ...marks) {
  console.error("hub render error:", err);
  for (const [ids, ageId] of marks) markStale(ids, ageId, "render error");
}

// ---------------------------------------------------------------- the dial
//
// Engraved scale outside, indicator ring inside, reading in the middle. The ring is
// ALWAYS a fraction of a real capacity, so a closed ring means "at the limit" —
// which is why estate health (44/44 green) is teeth, not a dial.

const DIALS = [
  { id: "wan-down", host: "dials-internet", name: "down" },
  { id: "wan-up", host: "dials-internet", name: "up" },
  // Latency is a fraction of a usable ceiling, so it obeys the ring rule: a closed
  // ring means "the line is unusable", which is exactly what a full ring must mean.
  // These sit beside the throughput rings on purpose — when the line chokes they fill
  // TOGETHER, and that pairing is the whole diagnosis.
  //
  // TWO rings rather than one, because they answer different questions and a link can
  // fail either way independently: `ping` is "how far away does everything feel right
  // now" (with packet loss colouring it), `jitter` is "how STEADY has it been" — and
  // steadiness is what calls and games actually need. A line can sit at a respectable
  // median and still be unusable if it wobbles.
  // ⭐ LAN is a ring because a 1 Gbit/s wire is a STATIC, REAL ceiling — unlike the
  // WAN pair, whose denominator is a speedtest baseline that can go stale under it.
  // Source is the controller's own clients.activity_bps_sum. KNOWN GAP, written down
  // rather than papered over: that sum may not count traffic which never leaves the
  // switch, and msa2<->nas over NFS is the heaviest LAN flow on this estate. If it
  // misses, the honest source is per-port octet counters over SNMP — the technique
  // omada_stats.py already uses for the gateway ([[hub-wall-layout]]).
  { id: "lan", host: "dials-internet", name: "lan" },
  { id: "ping", host: "dials-internet", name: "ping" },
  { id: "jitter", host: "dials-internet", name: "jitter", mark: true },
  { id: "cpu", host: "dials-msa2", name: "cpu" },
  { id: "ram", host: "dials-msa2", name: "memory" },
  { id: "temp", host: "dials-msa2", name: "temp" },
  // One ring for all three pools — the worst fill wins the band (Daniel's
  // 2026-08-04 shape); the caption names the winner, the notes line keeps the roll.
  { id: "storage", host: "dials-msa2", name: "storage" },
];

function buildDials() {
  for (const d of DIALS) {
    const fig = document.createElement("figure");
    fig.className = "dial blank";
    fig.id = `dial-${d.id}`;
    fig.innerHTML = `
      <div class="face">
        <svg viewBox="0 0 100 100" aria-hidden="true">
          <circle class="scale" cx="50" cy="50" r="46" pathLength="100"></circle>
          <circle class="track" cx="50" cy="50" r="38" pathLength="100"></circle>
          <circle class="arc"   cx="50" cy="50" r="38" pathLength="100"></circle>
          ${d.mark ? '<circle class="mark" cx="50" cy="50" r="38" pathLength="100"></circle>' : ""}
        </svg>
        <div class="read"><span class="val">–</span><span class="suf"></span></div>
      </div>
      <figcaption><span class="dname">${esc(d.name)}</span><span class="dabs"></span></figcaption>`;
    $(d.host).appendChild(fig);
  }
}

// pct drives the ring (null = no denominator, ring stays engraved and empty);
// val/suf are the reading; abs is the caption underneath.
function setDial(id, { pct, val, suf = "", abs = "", warn = 70, crit = 90,
                       mark = null, floor = null }) {
  const fig = $(`dial-${id}`);
  const arc = fig.querySelector(".arc");
  const known = pct != null && Number.isFinite(pct);
  fig.classList.toggle("blank", !known);
  // `floor` lets a second fact raise the severity without touching the ring: packet
  // loss is worse than slowness, and a dial that stayed ink-coloured through 30% loss
  // because the median RTT looked fine would be lying by omission.
  const sev = Math.max(known ? pct : 0, floor ?? 0);
  fig.classList.toggle("warn", known && sev >= warn && sev < crit);
  fig.classList.toggle("crit", known && sev >= crit && sev < 100);
  fig.classList.toggle("over", known && sev >= 100);
  // ⭐ A dial whose AREA is still making its entrance is held INVISIBLE, so a tween
  // started now plays out behind an opacity-0 element and is already over by the time
  // anyone sees it. That is exactly what Daniel got when the zero-start went in: *"the
  // circles render at an arbitrary value, then snap to the actual value. no 0 in there
  // at all."* The animation was working — it was just happening in the dark.
  //
  // So a held dial is PINNED at zero and does not travel. The 1 Hz view clock re-renders
  // everything within a second of the reveal, and that render walks the ring and the
  // number up together, in view. Gated on `spawning` so the ancestor walk stays off the
  // hot path whenever nothing is arriving, which is almost always.
  // ⭐ Enrol the band HERE, not only in renderHost. The line's dials are written by
  // `pollOmada` — a different poll on a different clock — so whichever of the two
  // resolves first writes a dial, and if that is omada the band has not been enrolled
  // yet and those dials skip the hold entirely. Measured: ping and jitter (renderHost)
  // pinned at zero while down/up/lan (omada) sat at real values in the same frame.
  // Putting it in setDial means every path that fills the band enrols it first, so no
  // caller has to remember. Guarded inside arriveArea, so it costs one WeakSet hit.
  const bandEl = $("band");
  if (bandEl && !arrived.has(bandEl)) arriveArea(bandEl);
  const held = spawning > 0 && fig.closest("[data-spawn]") !== null;
  arc.style.strokeDashoffset = held
    ? 100 : 100 - Math.max(0, Math.min(100, known ? pct : 0));
  // The reading travels with its own ring instead of arriving 0.9 s ahead of it. Both
  // endpoints are numbers the collector supplied and the middle is the needle in
  // transit — but the severity classes above already switched on the TRUE value, so a
  // threshold crossing is never late.
  tweenReading(fig.querySelector(".val"), held ? "0" : val);
  setText(fig.querySelector(".suf"), suf);
  setText(fig.querySelector(".dabs"), abs);

  // The range mark: a faint tick further round the same ring. The GAP between the arc
  // and the tick IS the spread — one instrument carrying two facts, rather than a
  // second ring for something that has no capacity of its own.
  const el = fig.querySelector(".mark");
  if (el) {
    const show = mark != null && Number.isFinite(mark) && known && !held;
    el.style.opacity = show ? "" : "0";
    if (show) el.style.strokeDashoffset = 100 - Math.max(0, Math.min(100, mark));
  }
}

// A reading walks to its new value over the same 0.9 s the arc takes. Non-numeric
// readings (the em-dash of a blank dial) swap instantly: there is nothing to travel.
const tweens = new Map();
function tweenReading(el, val) {
  const to = Number(val);
  // ⭐ A reading that has never held a number starts at ZERO rather than appearing at its
  // value — Daniel's *"numbers all at 0 -> converge to their actual values"*. Cheap
  // because tweenReading already walks from wherever it is; the only change is what
  // "wherever" means on the first paint. A dial coming back from "–" gets the same
  // treatment, which is right: that is an arrival too.
  const seen = parseFloat(el.textContent);
  const from = Number.isFinite(seen) ? seen : (Number.isFinite(to) ? 0 : NaN);
  if (!Number.isFinite(to) || !Number.isFinite(from) || from === to
      || matchMedia("(prefers-reduced-motion: reduce)").matches) {
    cancelAnimationFrame(tweens.get(el) ?? 0);
    el.textContent = val;
    return;
  }
  cancelAnimationFrame(tweens.get(el) ?? 0);
  const dp = (String(val).split(".")[1] ?? "").length;
  const t0 = performance.now();
  const ease = (x) => 1 - Math.pow(1 - x, 3);
  const step = (t) => {
    // ⭐ Clamped at BOTH ends. The easing is a cubic, so a k below zero does not
    // merely start early — it explodes: ease(-5) is -215, and the dial paints
    // -1529% on a reading whose endpoints were 2 and 41. Found the moment the
    // preview gained a fixture that actually moves (`--scenario reel`); every
    // static scenario returns early on from === to and never enters this loop,
    // which is exactly why it survived this long.
    const k = Math.max(0, Math.min(1, (t - t0) / 900));
    el.textContent = (from + (to - from) * ease(k)).toFixed(dp);
    if (k < 1) tweens.set(el, requestAnimationFrame(step));
    else el.textContent = val;          // land on the collector's own string
  };
  tweens.set(el, requestAnimationFrame(step));
}

// A WORD traverses too. tweenReading above counts a number to its new value; there is
// no counting a hostname, a verdict or a note, so those ROLL — the old string leaves
// upward while the new one arrives from below. Opacity and transform only, both
// composited, which is what makes it affordable at ~48 call sites on a Pi 5.
//
// Until 2026-08-23 every one of those sites was a bare assignment: the old string in
// one frame, the new one in the next. It is the largest single class of jump the panel
// had left, and the one nothing had ever looked at.
//
// ⭐ WAAPI rather than a class toggle, and the reason is the Pi rather than taste.
// Retriggering a CSS animation needs a forced reflow (`void el.offsetWidth`); doing
// that at every text site on every poll interleaves reads and writes across the whole
// page, which is precisely the layout thrash syncList batches its measurements to
// avoid. element.animate() retriggers with no reflow at all. The price is that a WAAPI
// animation does NOT show up in `animation-name`, so the gate's motion pass has to
// read getAnimations() for these — see assert_armed in tools/check.py.
//
// ⭐ Idempotent under the 1 Hz view clock: same string in, nothing happens. The target
// is remembered ON the element rather than read back from the DOM, because mid-roll
// the DOM still holds the OLD string and a naive compare would restart the roll on
// every render — sixty times a minute, forever.
//
// ⭐ ANIMATE ON ENTER, THEN JUST UPDATE — Daniel's rule, 2026-08-23, watching the reel:
// a value's arrival is an event and earns its roll, but a value that keeps changing is
// a live readout and must go quiet. A countdown that rolled every second was the one
// thing on the swept page that read as too much.
//
// The classification is MEASURED, not declared. The first draft carried a `roll: false`
// flag at each site I judged to be a ticker, and it missed one — `.wnote`, the CI
// lane's countdown, which is exactly the element Daniel objected to. A hand-maintained
// list of tickers is a list someone has to keep correct forever; asking the element how
// recently it last changed cannot be forgotten, and it classifies sites that do not
// exist yet. (fix the class, not the instance.)
//
// The threshold has to sit between the two clocks that drive this page: above the 1 Hz
// view clock, so a per-second countdown is always caught, and below the 5 s host poll,
// so ordinary data changes still roll. 2.5 s has ~1.5 s of margin on both sides.
const ROLL_OUT_MS = 90;
const ROLL_IN_MS = 140;
const ROLL_STABLE_MS = 2500;
// Per-element clock. A WeakMap rather than another data- attribute: a ticker would
// otherwise write an attribute every second for the life of the page, and this one is
// read by nothing but the function below.
const rollAt = new WeakMap();
// ⭐ Tagged, and cancelled BY TAG. `el.getAnimations()` returns every animation on the
// element including CSS ones — a bare `.forEach(a => a.cancel())` would silently kill
// a stylesheet animation that happened to be running on the same node, which is the
// dropped-CSS-rule failure all over again except JS did it. Cancelling only what this
// function started keeps the two registers from reaching into each other.
const ROLL_ID = "txtroll";

// ⭐ Invariant: an element setText owns is never written by a bare assignment as well.
// The comparison is against `dataset.txt` — mid-roll the DOM holds the OLD string —
// so a direct write elsewhere would leave the two disagreeing and the next setText
// would decide, wrongly, that nothing had changed.
function setText(el, val) {
  if (!el) return;
  const next = val == null ? "" : String(val);
  if ((el.dataset.txt ?? el.textContent) === next) return;

  const now = performance.now();
  const last = rollAt.get(el);
  // No previous change means this is the element's entrance, which always gets its
  // gesture — that is the half of Daniel's rule a plain ticker flag threw away.
  const churning = last !== undefined && now - last < ROLL_STABLE_MS;
  el.dataset.txt = next;
  rollAt.set(el, now);

  // ⭐ Inside a row that is mid-spawn the row owns the reveal, so the entrance roll
  // must stand down — otherwise every label animates twice, once for itself and once
  // for the sequence, and the stagger the spawn is building is invisible underneath.
  // Gated on the counter so the `closest()` walk stays off the hot path entirely:
  // spawns are rare, and this runs at ~41 sites on every poll.
  if (spawning && el.closest("[data-spawn]")) { el.textContent = next; return; }

  if (churning || matchMedia("(prefers-reduced-motion: reduce)").matches) {
    // Cancel first: a value that starts churning mid-roll must drop the gesture, not
    // let it finish over the top of a string it has already replaced.
    for (const a of el.getAnimations()) if (a.id === ROLL_ID) a.cancel();
    el.textContent = next;
    return;
  }
  const land = () => {
    // ⭐ The FRESHEST target, not the one captured when this roll began. A value that
    // changed again mid-roll re-aims here for nothing: the swap reads where the data
    // is NOW, so the panel never plays a string it has already superseded.
    el.textContent = el.dataset.txt;
    el.animate([{ opacity: 0, transform: "translateY(3px)" },
                { opacity: 1, transform: "translateY(0)" }],
               { duration: ROLL_IN_MS, easing: "cubic-bezier(.22,.68,.24,1)",
                 id: ROLL_ID });
  };
  // An empty element has no old string to carry out — it only arrives. Without this a
  // cell filling for the first time spends 90 ms fading out its own blank.
  if (el.textContent === "") { land(); return; }
  // Cancelling rejects the in-flight `finished`, which the handler below swallows on
  // purpose: the roll that REPLACED it owns the landing now, and it will read the
  // newer target. Two rolls must never both land.
  for (const a of el.getAnimations()) if (a.id === ROLL_ID) a.cancel();
  el.animate([{ opacity: 1, transform: "translateY(0)" },
              { opacity: 0, transform: "translateY(-3px)" }],
             { duration: ROLL_OUT_MS, easing: "ease-in", id: ROLL_ID })
    .finished.then(land, () => {});
}

// ---------------------------------------------------------------- arriving and leaving
//
// A thing coming into existence on this panel used to simply BE there on the next
// frame. Daniel, watching the reel: *"too little animation: a new ci line spawning or
// closing"*, and the shape he wants is a sequence — *"The existing tile moves out of
// the way -> the frame spawns in (somehow expanding, perhaps being 'drawn' from the
// topleft to the bottom right, with the background color then blending in) -> The
// content fills the new tile, animated."*
//
// So, in order, and all of it off the layout path:
//
//   the neighbours move    FLIP, already in syncList — transform only
//   the frame is DRAWN     clip-path sweeps top-left to bottom-right, revealing the
//                          border and the inset hairline progressively. Same verb as
//                          the node's `ndraw`, at the scale of a whole row.
//   the ground fills       background blends up from transparent, UNDER the frame
//   the content arrives    two bands, staggered: structure first, then every string
//
// ⭐ STAGGER FROM ONE t0, NEVER A CHAIN. Every animation below is created in the same
// synchronous pass with its own `delay`, and `fill: "backwards"` holds each start state
// until its turn. Nothing waits on anything else finishing, so a child that never
// arrives cannot strand the rest — and the total is bounded by SPAWN_STEP_CAP rather
// than growing with the number of children.
//
// ⭐ The two bands are read off the DOM rather than declared: a string is anything
// setText owns (`[data-txt]`), structure is everything else that draws. That is why
// the lane shows its stations before their names — Daniel's own observation about the
// half-loaded pipeline, built on purpose instead of inherited from lag.
//
// ⭐ Sized to the object, not to taste, and safe for a reason worth writing down: a
// spawn is TRIGGERED by a poll, so the next poll lands a full interval later and no
// spawn is ever interrupted by data. Only `renderSpineGroups` runs on the 60 s estate
// poll; everything else here is fed by the 5 s host poll.
// ⭐ A SPAWN HAS A MIDDLE. Daniel, 2026-08-23, on the first cut: *"a spawn should be
// more than 'other containers slide to the side -> something else takes their place',
// it should be: 'other containers slide to the side -> something spawns over a couple
// of seconds -> something new is there now.'"* The first version had the shove and the
// build starting together, so there was no construction to watch — the room opened and
// the thing was simply in it. `shove` is now its own beat and the build waits for it.
const PACE = {
  tile: { spawn: 5200, leave: 2000, shove: 800 },  // a CI lane, a shelf tile, a press box
  row:  { spawn: 2000, leave: 700, shove: 380 },   // a ledger, agenda or spine line
};
// Phases as FRACTIONS of the pace, so one number tunes the whole sequence. They overlap
// deliberately — each beat starts while the one before is still finishing, which is
// what makes it read as one movement rather than four queued ones.
const SPAWN_FRAME = [0.04, 0.34];    // the clip sweeping open, after the shove
const SPAWN_GROUND = [0.20, 0.48];   // the ground blending up under the frame
// Three bands, not two: rails DRAW, structure lands, strings arrive. A frameless row
// has no clip phase to watch, so its rail starts early and becomes the frame.
const BANDS_FRAMED = [0.24, 0.40, 0.58];
const BANDS_BARE = [0.06, 0.28, 0.52];
const SPAWN_STEP = 0.020;           // one child's share of the pace
const SPAWN_STEP_CAP = 0.22;        // ...and the bound, so a wide lane cannot run long
// ⭐ The last band must END inside the pace, not at 1.01x it. The queue gives each
// area a slot of exactly `ms` and starts the next area when it expires, so a
// sequence that runs even slightly long puts two areas on screen at once — which is
// the one thing the queue exists to prevent. Keep `start + SPAWN_STEP_CAP + dur <= 1`
// for every band; the gate asserts it rather than trusting the arithmetic here.
const SPAWN_ID = "rowspawn";
// >0 while any row is mid-spawn. setText reads it to keep an ancestor walk off the
// hot path when nothing is spawning, which is almost always.
let spawning = 0;

const OUT_EASE = "cubic-bezier(.22, .68, .24, 1)";

// ── ONE GESTURE AT A TIME ────────────────────────────────────────────────────
// Daniel, 2026-08-23: *"I want the page to load top to bottom. Only one 'spawn' or
// 'despawn' animation should be running at a time… sequence area after area, not 'spawn
// all areas, then fill with content then with text' but rather these same steps, per
// area, top to bottom, left to right."*
//
// ⭐ This looks like it contradicts OVERLAP-NEVER-SEQUENCE and it does not, because that
// rule is about ROWS. A chain over rows is unbounded — a storm of lanes takes as long to
// draw as there are lanes — and a row that never finishes stalls every row behind it. A
// queue over AREAS is bounded by the PAGE's structure: there are about nine and there
// will never be forty. Inside an area everything still overlaps and staggers exactly as
// before; only the seams between areas are serial.
//
// ⭐ THE QUEUE HOLDS ARRIVALS AND DEPARTURES, NEVER UPDATES. Daniel saw this coming:
// *"once something has rendered updates to content should not depend on other boxes
// spawning or despawning."* setText, setArc and setLoad never consult the queue. An
// element already on screen updates the instant its data does, whatever is animating
// elsewhere — that is what keeps "motion may never delay information" true even though
// a queue now exists.
//
// ⭐ THE DATA MODEL NEVER WAITS, ONLY THE GESTURE. A departing row is marked `leaving`
// and has its key freed at ENQUEUE time, so every later render indexes the list
// correctly from that instant. All that waits is the exit animation.
//
// ⭐ BOUNDED WAIT. A queue that can stall is a way to make content permanently
// invisible, so a job that has waited past QUEUE_WAIT_MAX plays with NO gesture — it
// simply appears. The sad path is the one worth having: a page that shows everything
// unanimated is fine, a page that never shows something is not.
//
// ⭐ BUDGETED, NOT SUMMED. Nine areas at their natural pace would take three quarters of
// a minute to draw the wall. Each job's duration is squeezed to fit what is still
// waiting, so a full reload has a ceiling while a lone lane arriving later still gets
// its unhurried 5.2 s.
// ⭐ THE QUEUE IS OVER AREAS, AND AN AREA IS A BOX — not a batch of rows inside one.
// The first cut got this wrong and it broke the page, exactly as Daniel described:
// *"we have empty boxes that should fill up with data… reloading the website is very
// broken, it has a stroke for roughly 5s where stuff is randomly blinking and only some
// random elements render, while the rest stays blank."* Measured: 8 queued jobs and 9
// separate elements held invisible, revealed one at a time.
//
// The cause was granularity. The areas are STATIC containers in index.html and several
// of them are always visible (`#spine`, `#shelf`), so holding their ROWS left the boxes
// standing there empty while their contents trickled in one job at a time — and the
// shelf alone produced seven jobs, because `paintShelf` runs once per `shelfSet`.
//
// So: the six areas below are the queue's unit. An area makes ONE entrance — the box
// itself is what is held, so an empty frame is never on screen — and everything inside
// it arrives as part of that same gesture. Only once an area has ARRIVED do rows
// appearing inside it get gestures of their own.
// ⭐ `#band` is here on Daniel's ask — *"I would prefer a continuous flow from top to
// bottom"*. It carries no list, so nothing enqueues it by way of `syncList`; it is
// enrolled from renderHost instead, which is the first thing that gives it content.
// Being first in the document it is also first out of the queue, so the build now
// starts at the very top of the page rather than under the instrument.
const AREA_SEL = "#band, #spine, #pressband, #zone, #gpu, #pane-att, #shelf, #pane-mine, #pane-next";
const arrived = new WeakSet();
const arriving = new WeakSet();
const AREA_MS = 7000;

// ⭐ MUST EXCEED THE WHOLE BUILD, and this is a coupling that would have broken the tail
// of the page in silence. A job that has waited this long plays with NO gesture — and at
// seven seconds an area, the eighth starts 49 s in. An earlier 4.5 s would have meant
// every area below the first simply appearing, unanimated, while the top of the page
// performed. The gate asserts the relationship rather than the number, which is what
// caught it when the pace went up.
const QUEUE_WAIT_MAX = 90000;
// ⭐ THE BUDGET, NOT `AREA_MS`, IS WHAT SET THE PACE — and that is why the areas still
// felt quick after everything else had been slowed. A slot is `min(job.ms, budget /
// pending)`, so with four areas waiting each got 6000/4 = 1500 ms however large AREA_MS
// was. Raising one without the other changes nothing: exactly the kind of knob that looks
// adjusted and is not.
//
// ⭐ So AREA_MS is a MAXIMUM and the budget is a CEILING ON THE WHOLE BUILD, not on one
// area — which means raising the budget alone changes nothing while AREA_MS is the
// binding constraint. Daniel: *"I think we put the budget to a full minute. Its only on
// pi boot and makes everything look nice."* Both moved: eight areas at seven seconds is a
// ~56 s build, just inside the minute, and the budget stops biting until a ninth area
// exists. It still exists for the pathological case — a burst of row spawns landing on
// top of a build — where without it the queue would run for several minutes.
const QUEUE_BUDGET = 60000;
const QUEUE_FLOOR = 1400;
const gestures = [];
let draining = false;
let scheduled = false;

// ⭐ Drained on a MICROTASK, never synchronously on the first job. One render tick
// enqueues several areas back to back; draining on the first would sort a queue of one
// and run whichever area happened to render first. That produced the right order only
// because renderHost happens to call its renders in column order — a coincidence, and
// one that would break silently the day a render moved. Waiting a microtask lets the
// whole tick's worth arrive, so the sort has everything to sort.
// ⭐ A microtask is not long enough to collect one PAGE's worth of areas. The polls are
// separate fetches that resolve in whatever order the network gives them, so the spine
// (fed by pollEstate) and the zone (pollHost) land in different ticks — and a queue that
// drains per tick sorts each tick separately, which put the spine BELOW the zone on
// screen despite sitting above it in the document. Measured on a reload: the spine
// arrived last, after everything under it.
//
// So a drain that starts from IDLE waits a beat and lets the burst gather; drains
// BETWEEN jobs stay on a microtask, because by then the sort has everything it needs and
// any extra delay is dead air between areas.
const QUEUE_GATHER_MS = 300;
let gather = 0;

function schedule({ gathered = false } = {}) {
  if (draining || scheduled || !gestures.length) return;
  if (gathered) {
    scheduled = true;
    queueMicrotask(() => { scheduled = false; drain(); });
    return;
  }
  clearTimeout(gather);
  gather = setTimeout(() => { schedule({ gathered: true }); }, QUEUE_GATHER_MS);
}

function queueGesture(job) {
  job.at = performance.now();
  // Held from this moment, so a row cannot be visible-then-animated: it is created and
  // populated (its data is correct immediately) but not yet painted. Inline, because a
  // WAAPI animation out-cascades inline style and `run` starts one in the same frame it
  // clears this — so there is no gap for a flash to happen in.
  for (const el of job.hold ?? []) el.style.opacity = "0";
  spawning += 1;
  gestures.push(job);
  schedule();
}

// An area's ONE entrance. The box is what is held, so it is never on screen empty, and
// everything already inside it rides the same gesture rather than queueing behind it.
// Enqueued once — `arriving` matters because paintShelf alone calls syncList seven times
// in a tick, which is how the first cut ended up with seven jobs for one footer.
function arriveArea(area) {
  if (arrived.has(area) || arriving.has(area)) return;
  arriving.add(area);
  area.dataset.spawn = "1";
  queueGesture({
    box: area, ms: AREA_MS, hold: [area],
    run: (ms) => {
      arriving.delete(area);
      arrived.add(area);
      spawnIn(area, ms);
    },
  });
}

function drain() {
  if (!gestures.length) { draining = false; return; }
  draining = true;
  // Top to bottom, and left to right inside a row of boxes — document order is both.
  gestures.sort((a, b) => {
    const rel = a.box.compareDocumentPosition(b.box);
    if (rel & Node.DOCUMENT_POSITION_FOLLOWING) return -1;
    if (rel & Node.DOCUMENT_POSITION_PRECEDING) return 1;
    return 0;
  });
  const job = gestures.shift();
  const stalled = performance.now() - job.at > QUEUE_WAIT_MAX;
  const share = Math.max(QUEUE_FLOOR, Math.round(QUEUE_BUDGET / (gestures.length + 1)));
  const ms = stalled ? 0 : Math.min(job.ms, share);
  for (const el of job.hold ?? []) el.style.opacity = "";
  try { job.run(ms); } catch { /* one bad job must not wedge the queue */ }
  setTimeout(() => {
    spawning -= 1;
    draining = false;
    schedule({ gathered: true });   // mid-build: no gathering pause between areas
  }, ms);
}

// The three bands, in build order, shared by every sequence: rails DRAW, structure
// lands, strings arrive. One definition, so a spawn, a despawn and an area opening
// cannot drift into disagreeing about what counts as structure.
function bandsOf(el) {
  return [
    [...el.querySelectorAll(".rlink")],
    [...el.querySelectorAll(".node, .wbar, .teeth, .pptooth, svg")]
      .filter((n) => !n.classList.contains("rlink")),
    // ⭐ `.val` is here because it does NOT go through setText — a dial's number is
    // counted by tweenReading, so it carries no `data-txt` and no band owned it. It
    // therefore arrived before the ring it belongs to, which is what Daniel saw:
    // "numbers first, then circles, then the circles adjust to the actual numbers".
    // A print lane's percent is counted the same way, so it joins too.
    [...el.querySelectorAll("[data-txt], .val, .wrow .gval")],
  ];
}

function spawnIn(el, ms) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
    delete el.dataset.spawn;
    return;
  }
  const at = (f) => Math.round(ms * f);
  const span = ([a, b]) => ({ delay: at(a), duration: at(b) - at(a) });

  // ⭐ `settle` is the old arrival — a 0.22 s fade-and-lift that fires from the
  // stylesheet the moment the row exists. It is what this sequence REPLACES, so it has
  // to be called off or the row lifts into place while the frame is still being drawn.
  // Cancelled by name rather than by dropping the CSS rule: removing an attribute to
  // un-suppress it would re-trigger the animation at the end of the spawn, which is
  // the bug this looks like it is avoiding and would actually cause.
  for (const a of el.getAnimations()) if (a.animationName === "settle") a.cancel();

  // ⭐ Not every row HAS a frame. A `.chip` carries a background and an inset hairline,
  // so a clip sweeping top-left to bottom-right genuinely draws it. A `.wrow` — a CI
  // lane, which is the case Daniel asked for — is a bare grid: no background, no
  // border, no shadow. Sweeping a clip across nothing draws nothing, and because the
  // content bands wait for that phase the lane would open with 1.3 s of dead air, which
  // is WORSE than the pop it replaced. So the frame phase is conditional, and a
  // frameless row starts its content almost immediately instead.
  const cs = getComputedStyle(el);
  const framed = cs.backgroundColor !== "rgba(0, 0, 0, 0)" || cs.boxShadow !== "none"
                 || parseFloat(cs.borderTopWidth) > 0;
  if (framed) {
    // An empty second keyframe lands on the stylesheet's own value, so the resting
    // state stays the source of truth and this only owns the run-up to it.
    el.animate([{ clipPath: "inset(0 100% 100% 0)" }, { clipPath: "inset(0 0 0 0)" }],
               { ...span(SPAWN_FRAME), easing: OUT_EASE, fill: "backwards",
                 id: SPAWN_ID });
    el.animate([{ backgroundColor: "transparent" }, {}],
               { ...span(SPAWN_GROUND), easing: OUT_EASE, fill: "backwards",
                 id: SPAWN_ID });
  }
  const starts = framed ? BANDS_FRAMED : BANDS_BARE;

  // ⭐ Three bands, and the first of them is the one Daniel singled out as working:
  // *"i like the chaining of animations you did for the ci lanes… more of what you did
  // for the ci lanes."* Rails DRAW (scaleX from their left edge), structure lands, then
  // every string arrives. On a frameless row the rail IS the frame, which is why it
  // starts first and takes the longest of the three.
  const bands = bandsOf(el);
  // ⭐ Long children, spread across the whole slot. The first cut front-loaded the
  // frame and then crammed three bands into the last half, so it read exactly as Daniel
  // put it: *"it spawns in nice and slow and then rushes the end."* Each band now starts
  // earlier and each child takes far longer — a rail draws for 0.24 of the pace rather
  // than 0.18, text arrives over 0.18 rather than 0.11 — and the only thing still
  // bounding anything is the stagger cap, which exists solely to stop a wide lane
  // overrunning its slot. Slow everywhere, bound only where it would genuinely overshoot.
  const DUR = [0.24, 0.20, 0.18];

  let last = 0;
  bands.forEach((band, b) => {
    band.forEach((child, i) => {
      const step = Math.min(i * SPAWN_STEP, SPAWN_STEP_CAP);
      const delay = at(starts[b] + step);
      last = Math.max(last, delay + at(DUR[b]));
      child.animate(b === 0
        ? [{ transform: "scaleX(0)" }, { transform: "scaleX(1)" }]
        : [{ opacity: 0, transform: "translateY(6px)" },
           { opacity: 1, transform: "translateY(0)" }],
        { delay, duration: at(DUR[b]), easing: OUT_EASE,
          fill: "backwards", id: SPAWN_ID });
    });
  });

  // ⭐ `spawning` is the QUEUE's counter, not this function's — a row is held before it
  // ever gets here, and setText has to stand down for that whole wait too, not just for
  // the animation. Cleared on a timer rather than on any animation's `finished`, because
  // a child removed mid-spawn cancels its animation and REJECTS, which would leak.
  setTimeout(() => { delete el.dataset.spawn; }, last + 40);
}

// ── an AREA opens and closes ─────────────────────────────────────────────────
// The press band is not a list row: it is a persistent element that hides and re-shows
// rather than being created and destroyed, so syncList's spawn and leave never touched
// it. It was folding — measured, 6 transitions including height — but it is **374 px
// tall** and `--fold` is 0.5 s, with the opacity gone in 0.3. A third of a metre of
// panel disappearing at ~750 px/s, its content killed before the box had moved, reads
// as exactly what Daniel called it: *"It is relatively high. It snaps on close."*
//
// So it gets both halves of the fix: its own much longer fold (`.pressband` overrides
// `--fold` in app.css) and the same band sequence everything else has — the content
// leaves in reverse, and only then does the box collapse under it.
// Longer than any row's, because it is taller than any row. Paired with the `--fold`
// override on `.pressband` in app.css: this drives the CONTENT sequence, that drives
// the box, and the two have to agree or the fold outruns what it is folding.
const PRESS_FOLD_MS = 2600;
const areaTimer = new WeakMap();

// ⭐ What a QUEUED job will make true, which is not what the DOM says yet. Without this
// setArea compares against the class — and the class does not change until the job runs.
// The press band's job waits behind the whole page build, and `renderPressBand` is called
// from renderHost at 1 Hz, so every single tick of that wait saw "still hidden, still
// needs showing" and enqueued ANOTHER job. They then ran in sequence, each cancelling the
// last: Daniel, exactly — *"the press area spawns multiple times, cancelling the
// animation and replaying it, before at some point after like 5 cancels actually
// spawning fully."* Five cancels is five seconds of queue wait.
const areaWanted = new WeakMap();

function setArea(el, show, ms) {
  const hidden = el.classList.contains("hidden");
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
    clearTimeout(areaTimer.get(el));
    areaWanted.delete(el);
    el.classList.toggle("hidden", !show);
    return;
  }
  // Compare against where it is GOING, falling back to where it is.
  const pending = areaWanted.get(el);
  // ⭐ THE GUARD MUST RETURN WITHOUT DISARMING THE CLOSE. `areaNow` adds `.hidden` on a
  // timer as the LAST beat of a fold, and the content is held invisible by `fill:
  // forwards` until it lands. This function used to `clearTimeout` on entry, ABOVE this
  // line — harmless while the guard was unreachable during a close, and fatal the moment
  // it was not: the fix that made `areaWanted` outlive the gesture's start is exactly
  // what made "agree, and return" the normal path, so every render inside the fold window
  // cancelled the pending `.hidden` and then bailed without re-arming it. The band then
  // stood open forever with every child at opacity 0 — measured on the wall 2026-08-30,
  // 07:34Z, the first press band close after that change, and reproduced deterministically
  // by tools/press-close-probe. A 780 ms window (LEAVE_FRAME[0] x PRESS_FOLD_MS) against a
  // 1 s view clock is ~78% of closes. Disarm only where a NEW gesture is actually starting.
  if (show === (pending === undefined ? !hidden : pending)) return;
  clearTimeout(areaTimer.get(el));
  // ⭐ Before its AREA has arrived, an inner box has no gesture of its own — the press
  // band lives inside `#zone`, and letting it queue separately would put two jobs on
  // one area and reintroduce the empty-box trickle. Toggle the class and let the area's
  // entrance animate it along with everything else in there.
  const area = el.closest(AREA_SEL);
  if (area && area !== el && !arrived.has(area)) {
    areaWanted.delete(el);
    el.classList.toggle("hidden", !show);
    return;
  }
  // An area is a queued gesture like any other, so the whole page still builds one box
  // at a time. `.hidden` IS the hold while it waits to open — nothing to paint, nothing
  // to suppress — and while it waits to close the band is genuinely still on screen, so
  // `pressLive` reading it as visible stays true rather than becoming a lie.
  // ⭐ `areaWanted` is cleared when the gesture SETTLES, never when it starts — and
  // that one beat is the whole bug ([[hub-area-despawn-reenqueue]], watched on the wall
  // 2026-08-28: "the window despawned — popped back into existence — despawned again").
  // Clearing it at `run` left the fallback in charge for the length of the animation,
  // and the fallback reads `.hidden`, which `areaNow` adds as the LAST beat of a close.
  // So for the ~1.2 s fold the guard saw "still shown, want hidden", disagreed, and
  // re-enqueued the close on every render; each re-entry cancels the in-flight exit
  // animations, snapping the content back to full opacity before folding again.
  // Opening never showed it because `.hidden` comes off synchronously there — the
  // asymmetry in `areaNow` is exactly why only the despawn misbehaved.
  areaWanted.set(el, show);
  queueGesture({ box: el, ms, run: (t) => areaNow(el, show, t || 1) });
}

function areaNow(el, show, ms) {
  // A reopen mid-close must drop the exit rather than play over it. Subtree, because
  // the sequence lives on the children — the box itself only folds.
  for (const a of el.getAnimations({ subtree: true })) {
    if (a.id === SPAWN_ID) a.cancel();
  }
  const at = (f) => Math.round(ms * f);
  const bands = bandsOf(el);

  if (show) {
    el.classList.remove("hidden");               // the CSS fold opens the box
    areaWanted.delete(el);   // settled: the fallback now reads "shown" and agrees
    // ...and the content builds inside it while it opens. Later starts than a row's,
    // because here the FOLD is the frame and it takes the whole first half.
    const starts = [0.24, 0.40, 0.56];
    bands.forEach((band, b) => band.forEach((child, i) => {
      child.animate(b === 0
        ? [{ transform: "scaleX(0)" }, { transform: "scaleX(1)" }]
        : [{ opacity: 0, transform: "translateY(6px)" },
           { opacity: 1, transform: "translateY(0)" }],
        { delay: at(starts[b] + Math.min(i * SPAWN_STEP, SPAWN_STEP_CAP)),
          duration: at(0.20), easing: OUT_EASE, fill: "backwards", id: SPAWN_ID });
    }));
    return;
  }

  const fade = [{ opacity: 1, transform: "translateY(0)" },
                { opacity: 0, transform: "translateY(-4px)" }];
  const starts = [LEAVE_RAILS[0], LEAVE_BONES[0], LEAVE_TEXT[0]];
  [bands[0], bands[1], bands[2]].forEach((band, b) => band.forEach((child, i) => {
    child.animate(b === 0
      ? [{ transform: "scaleX(1)" }, { transform: "scaleX(0)" }] : fade,
      { delay: at(starts[b] + Math.min(i * SPAWN_STEP, at(0.12) / ms)),
        duration: at(0.20), easing: "ease-in", fill: "forwards", id: SPAWN_ID });
  }));
  // The box folds only once the content has gone. `.hidden` is still the mechanism, so
  // every `:has()` rule and every other reader of it is untouched — it just arrives as
  // the last beat instead of the whole event.
  // …and only THEN is the close settled, so the wanted state is held until the class
  // that the fallback reads has actually arrived. A reopen mid-close clears this timer
  // and overwrites `areaWanted` with `true`, so nothing is stranded either way.
  areaTimer.set(el, setTimeout(() => {
    el.classList.add("hidden");
    areaWanted.delete(el);
  }, at(LEAVE_FRAME[0])));
}

// ---------------------------------------------------------------- the line's feel
//
// Throughput says how much of the pipe is in use; this says whether using it is
// pleasant. They belong side by side because the interesting case is BOTH — a full WAN
// ring next to a full ping ring is bufferbloat, and it is the honest answer to "why is
// everything laggy right now", which no throughput number gives you.
//
// The ceiling is 100 ms of round trip: a fixed, stated number rather than a learned
// baseline, because "how slow is too slow" is a property of what people do with a link
// (calls, games, remote shells) and not of this link's history. On a healthy fibre line
// resting at ~9 ms that is a whisper of arc — which is the point, in a room where the
// resting panel should be almost colourless.
const PING_CEILING_MS = 100;
// Jitter has a much lower bar than latency, because it is the fault that actually
// breaks calls and games: 50 ms of wobble makes a link unusable long before 50 ms of
// steady delay would bother anyone. Different ceiling, same rule — a closed ring means
// "unusable".
const JITTER_CEILING_MS = 50;

function renderPing(n) {
  const net = n?.internet;
  if (!net || net.p50_ms == null) {
    // No sample yet (the first minute after the wall wakes) or the collector could not
    // reach the anchor at all. Blank rings, no invented numbers.
    setDial("ping", { pct: null, val: "–", abs: net?.loss_pct === 100 ? "no reply" : "" });
    setDial("jitter", { pct: null, val: "–", mark: null });
    return;
  }

  // --- ring one: how far away everything feels, coloured by loss ----------------
  // Packet loss outranks slowness. A few percent already ruins a call while the median
  // round trip still looks fine, so loss RAISES the severity without touching the ring:
  // the ring keeps meaning "how slow", and the colour means "how bad".
  const loss = net.loss_pct ?? 0;
  setDial("ping", {
    pct: (100 * net.p50_ms) / PING_CEILING_MS,
    floor: loss >= 20 ? 100 : loss >= 5 ? 92 : loss > 0 ? 72 : null,
    val: net.p50_ms.toFixed(net.p50_ms < 10 ? 1 : 0),
    suf: "ms",
    abs: [loss ? `${loss}% loss` : null,
      // The LAN leg earns a word only when it is the problem — on a healthy network it
      // is 0.4 ms of noise and would be three metres of wasted panel.
      (n.lan?.p50_ms != null && n.lan.p50_ms > 5) ? `lan ${n.lan.p50_ms.toFixed(0)}ms` : null,
    ].filter(Boolean).join(" · ") || "of 100 ms",
  });

  // --- ring two: how steady it has BEEN ------------------------------------------
  // The worst of the recent window rather than the latest sample, because jitter is
  // intermittent by nature: one calm minute should not erase the memory of a link that
  // was unusable a moment ago. The window is kept by the collector (last 10 samples,
  // none older than 30 min) so it survives the page reloading itself on a merged PR.
  // The CURRENT sample rides the same ring as a tick — a wide arc with a small tick
  // reads as "it was bad recently, it is calm now", which is the honest picture.
  const worst = net.jitter_max_ms ?? net.jitter_ms;
  const now = net.jitter_ms;
  setDial("jitter", {
    pct: worst != null ? (100 * worst) / JITTER_CEILING_MS : null,
    mark: now != null ? (100 * now) / JITTER_CEILING_MS : null,
    val: worst == null ? "–" : worst.toFixed(worst < 10 ? 1 : 0),
    suf: "ms",
    abs: net.jitter_samples ? `worst of ${net.jitter_samples}` : "of 50 ms",
  });
}

// ---------------------------------------------------------------- clock

let lastMinutePct = 0;
function tickClock() {
  const now = new Date();
  const t = new Intl.DateTimeFormat("de-DE", {
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false, timeZone: TZ,
  }).format(now);
  setText($("clock"), t.slice(0, 5));
  setText($("date"), now.toLocaleDateString("en-GB",
    { weekday: "long", day: "numeric", month: "long", timeZone: TZ }));

  // The minute bar is the panel's only moving part and its proof of life. Cut the
  // transition on the wrap so it snaps back to zero instead of sliding leftwards.
  const pct = (Number(t.slice(6, 8)) / 60) * 100;
  const fill = $("minute-fill");
  if (pct < lastMinutePct) {
    fill.style.transition = "none";
    fill.style.width = "0%";
    void fill.offsetWidth;
    fill.style.transition = "";
  }
  fill.style.width = `${pct}%`;
  lastMinutePct = pct;
}

// ---------------------------------------------------------------- estate (gatus)
//
// The spine: one tooth per check, in config order, with a wider gap where the group
// changes — so the shape of the estate (hosts | mesh | reboot | services …) is legible
// even though no tooth is labelled. A failure grows its tooth and names itself below.

// Whether the last read of the estate failed: the spine is then stale, and its caption says
// why — the press's own doing while a station that takes the watch-tower runs (`pressWatch`),
// and the alarm otherwise. The host poll repaints it every 5 s and the view clock every second,
// so the caption follows the press without a fetch of its own.
let estateUnread = false;

function paintEstateAge(now = Date.now() / 1000) {
  if (!estateUnread) return;
  const el = $("estate-age");
  const w = pressWatch(lastHost, now);
  setText(el, !w ? "unreachable"
    : w.overdue ? `unreachable · ${w.act.name} has not come back in ${fmtDur(w.s)}`
    : `unreachable · expected — the press: ${w.act.say ?? w.act.name}`);
  el.classList.toggle("bad", !w || w.overdue);
}

async function pollEstate() {
  let eps;
  try {
    eps = await getJSON("/api/estate");
    markUp("estate");
  } catch {
    estateUnread = true;
    $("spine").classList.add("stale");
    paintEstateAge();
    markDown("estate");
    return;
  }
  estateUnread = false;
  try {
    const rows = eps.map((e) => ({
      key: e.key || e.name || "?",
      name: e.name || e.key || "?",
      group: e.group || "",
      ok: (e.results && e.results.length) ? e.results[e.results.length - 1].success : null,
    }));

    lastEstate = rows;
    renderSpineGroups(rows);

    const known = rows.filter((r) => r.ok !== null);
    const down = known.filter((r) => !r.ok);
    paintSpineVerdict(known.length, down);

    $("spine").classList.remove("stale");
    setText($("estate-age"), "");
    $("estate-age").classList.remove("bad");
  } catch (err) {
    renderFault(err, [["spine"], "estate-age"]);
  }
}

// ---------------------------------------------------------------- msa2 (hoststats)

// --- the workload card: running now (top, pulsing) fed by the upcoming queue
// (below). One card, one data source (/api/host): a timer row lights up while
// its service runs (the collector's `running` flag), then drops back into the
// queue — nothing is shown when idle (no filler chips; Daniel 2026-08-01).
//
// FILTERED to load-relevant work (round 3, Daniel: "whats interesting to me is
// mainly stuff that can slow down msa2"): known-routine plumbing renders
// NOWHERE (the map below classifies it away), and the queue is WINDOWED to the
// next hour since 2026-08-04 (round 4): the day belongs to the agenda page; this
// card answers what is about to touch the box.
//
// ⭐ What counts as load is MEASURED since 2026-10-06 ([[expected-load-shows-load]];
// Daniel: "make the expected load show load and not noise"). The rows the map names
// `major` and the backups always count: they pause a service or saturate the line
// however long they take. Any other timer counts only when its unit's own last run
// took LOAD_MIN_S or longer — hoststats' `took_s`, systemd's record of that run — and
// that one bar decides all three places a row can show: announced in expected load,
// drawn while it runs (once the run itself is that old), held three minutes after it
// ends. Until then a timer the map did not know surfaced BY NAME, as major, which is
// how a reconciler that runs every five minutes for under a second came to sit in
// expected load around the clock — four such rows by that October. A unit nobody has
// classified still shows itself, by what it does: the first run that lasts a minute
// draws, and is announced from then on.
//
// Every row NAMES a piece of work. Container CPU used to earn rows of its own —
// any container over ≥50% of a core — which is how `gitlab · 100% cpu` reached
// the wall as a workload (2026-08-03, Daniel: "100% is a measurement and not the
// workload that caused it"). The containers ranking itself left the wall on
// 2026-08-11 ("doesn't tell me much of value"); load pressure reads on the
// band's dials, service health on the Gatus spine. The on-demand lanes the old
// rule stood in for (whisper, kokoro) are owed probes that name the work
// instead — queued as docs/tasks/hub-lane-probes.md.
const TIMERS = {
  // major — can slow the box / pauses services; these always count as load.
  "estate-gc.timer": { label: "estate cleanup", impact: "frees old generations + images", major: true },
  "fstrim.timer": { label: "SSD trim", impact: "brief I/O load", major: true },
  "speedtest.timer": { label: "WAN speed baseline", impact: "line saturated ~1 min", major: true },
  // Named, and measured like any unit the map does not know. Every build runs through
  // `nixcache-summon` — started by this weekly timer, a poke, the press or a hand — and
  // that unit exits with the build's own verdict (hosts/msa2/nixcache.nix), so its lap is
  // honest. Not `major`: a summon that finds every target current takes seconds, and one
  // follows every landing. `runningOnly` as before: whether the weekly one will build
  // anything is not known ahead.
  // (This line was keyed `nixcache-build.timer` until 2026-10-06 — a timer that left on
  // 2026-08-18, so the key matched nothing and a running build drew no row at all: the
  // acme-renew shape below, the other way round.)
  "nixcache-renovate-summon.timer": { label: "nixcache builder", runningOnly: true },
  // known-routine plumbing — an entry with no label, so it renders NOWHERE (neither
  // queue nor running) however long a run takes; an unlisted unit is NOT plumbing and
  // shows once its own run lasts LOAD_MIN_S.
  // The deploy tick renders nowhere as a QUEUE row — every five minutes forever is
  // the definition of plumbing — but the delivery card below reads its `next`
  // directly, because "when does my merge reach the hosts" is a real question.
  "manamesh-deploy-pull.timer": {},
  "hoststats.timer": {},
  "omada-stats.timer": {},
  "kestra-stats.timer": {},
  // The hub's own feed collectors. agenda-stats had been self-surfacing amber on the
  // wall since #764 shipped it — the rule worked, the classification was simply
  // missing, exactly like the acme-renew key that named a unit which never existed.
  "agenda-stats.timer": {},
  "ci-stats.timer": {},
  // netlat joined them and self-surfaced the same way — and worse than most, because
  // its ~40 s beat put a row in the queue that was ALWAYS about to run. A collector
  // feeding this very panel is the definition of plumbing.
  "netlat.timer": {},
  // Self-surfaced amber the day after [[recording-story-wall]] shipped it — the
  // rule worked, the classification was missing, the acme-renew shape again
  // (caught in the `bots` preview screenshot, 2026-08-12).
  "recording-stats.timer": {},
  "health-publisher.timer": {},
  "gitlab-mirror-watch.timer": {},
  // Self-surfaced amber after the forge cutover added it (2026-08-11) — the
  // rule worked, the classification was missing, the acme-renew shape again.
  "forge-version-watch.timer": {},
  "recording-ingest.timer": {},
  "tts-lane-reporter.timer": {},
  "ytqueue-lane-reporter.timer": {},
  "ytqueue-prune.timer": {},
  "logrotate.timer": {},
  "systemd-tmpfiles-clean.timer": {},
  "backup-reporter.timer": {},
  "edgewalk-ci-retention.timer": {},
  // The unit is `acme-renew-<domain>.timer`; the map used to say `acme-order-renew-…`,
  // a key that never matched — so cert renewal self-surfaced as an unknown amber row
  // on the wall. The self-surfacing rule did its job; the classification was wrong.
  "acme-renew-manamesh.org.timer": {},
};

// The suffix rule behind the `acme-renew shape` fix in jobRows(). Deliberately does
// NOT include `-fetch`: pibuilder-fetch pulls whole closures onto msa2 and is real
// load, which is exactly the kind of unit that must keep surfacing.
const PLUMBING_SUFFIX = /-(stats|reporter|verify|watch|probe)\.timer$/;

// How long a run has to last before a timer nobody declared counts as load: long enough
// to be felt on the box and seen from the sofa. One minute was the agent's proposal
// (Daniel, 2026-10-06: "yes"). On msa2 that day everything undeclared had last run for
// under 50 s — the two collectors that take longest, 31 s and 22 s — and the declared
// rows for 66 s to 11 min.
const LOAD_MIN_S = 60;

const fmtT = (s) => new Date(s * 1000).toLocaleTimeString("de-DE",
  { hour: "2-digit", minute: "2-digit", timeZone: TZ });

// The schedule's window. One hour, not the day: the agenda page owns the day,
// and a wall card listing tomorrow 05:05 at noon was schedule cosplay.
const SCHED_WINDOW_S = 3600;

// A running backup's station, from its job's own word (`backup` on its timer row, hoststats/v11,
// [[kopia-backup-progress]]). By the bar law it fills by kopia's own fraction and by nothing
// else — `p`, the files and links kopia has gone through of the source's snapshot before — and
// it orbits wherever there is nothing to measure: a step that is not a snapshot, a snapshot with
// no snapshot before, a read that could not look. Parallel work, so it claims no rail.
function backupAct(name, t) {
  const b = t.backup ?? {};
  const a = { name, st: "on", par: true };
  if (typeof t.since === "number") a.since = t.since;
  if (b.step === "snapshot" && !b.unread && typeof b.p === "number") a.p = b.p;
  return a;
}

// A running backup's word as the row's note (Daniel, 2026-12-02: "3. a"): where its snapshot is —
// the box, the source, and which of the job's sources it is when there are several — or the
// step its job is on. A job that has said nothing for this run reads as any act does.
function backupNote(name, t, now) {
  const b = t.backup ?? {};
  const unread = b.unread ? " · progress unread" : "";
  switch (b.step) {
    case "ask": return `${name} · waiting for kopia`;
    case "stop": return `stopping ${name}`;
    case "start": return `starting ${name}`;
    case "away": return `on ${b.host ?? "?"}${unread}`;
    case "snapshot":
      return [b.host ?? "?", b.path ?? "?", b.parts > 1 ? `${b.part} of ${b.parts}` : null]
        .filter(Boolean).join(" · ") + unread;
    default:
      return b.unread ? `${name} · progress unread`
        : actNote([{ name, st: "on", since: t.since }], now);
  }
}

// -> { running, queue } — msa2's timer units, the backups among them. Everything that
// renders is load; classification happened above and at the bar. `running` is the
// in-flight zone's rows: a unit mid-run, and one whose run has just ENDED, for its three
// minutes (`fin`, with the lap's class and note — [[timers-kestra-finished-work]]).
// Pipelines render NOWHERE here since the strip redesign — running AND queued, they are
// the in-flight zone's whole subject (one fact, one instrument), and deploy APPLY is its
// landing strip.
function jobRows(d) {
  const now = Date.now() / 1000;
  // A run's age and a lap are read on the PAYLOAD's clock, like every lap: the wall's
  // clock was a Pi's with no RTC until 2026-11-11, and the 1 Hz re-render of one payload
  // must not move the answer.
  const at = payloadClock(d, now);
  const timers = (d.timers ?? []).filter((t) => t.unit);
  const running = [];
  const queue = [];

  // Minutes only: nobody reads seconds from the sofa. NB `asMin` takes a
  // DURATION; the file's other helper, `mins`, takes an epoch — two functions
  // of the same name would be a trap worth avoiding.
  const asMin = (s) => Math.max(0, Math.round(s / 60));

  // Backups collapse into ONE row either way (the agent's proposal; Daniel, 2026-10-06:
  // "agree"). While any snapshot runs it names the services running; the rest of the day
  // it is one queued line for the whole window. Every backup is a timer's unit, so each
  // row below carries its own record and `running` and `ended` cannot disagree.
  // ⭐ When the last running backup ends the row HOLDS, under the same key, for three
  // minutes from that end: green when every backup that ended inside those minutes
  // exited clean, red and naming the one that did not. A backup that failed earlier in
  // a long night is not in it — the shelf's backups chip and Gatus's backups_nightly
  // are where that one stays said.
  // ⭐ The row's stations are the backups (Daniel, 2026-12-02: "3. a", [[kopia-backup-progress]]):
  // one for every backup that runs or ended inside those three minutes, in the order they
  // began, each parallel work that claims no rail. A running one fills by how far into its
  // snapshot kopia is (backupAct), and the note says where that snapshot is or the step its
  // job is on (backupNote). An ended one is ticked, or crossed where it failed, so the hold
  // after the last one is the same stations, all ended — and a backup that ends while another
  // still runs keeps its station, ticked, instead of leaving the row. The label names them all.
  const backups = timers.filter((t) => t.unit.startsWith("kopia-backup-"));
  const svc = (t) => t.unit.replace("kopia-backup-", "").replace(/\.timer$/, "");
  const began = (t) => (t.running ? t.since
    : typeof t.took_s === "number" ? t.ended - t.took_s : t.ended);
  const inRow = backups
    .filter((t) => t.running || (typeof t.ended === "number" && inLap(t.ended, at)))
    .sort((a, b) => (began(a) ?? Infinity) - (began(b) ?? Infinity));
  const acts = inRow.map((t) => (t.running ? backupAct(svc(t), t)
    : { name: svc(t), st: t.ok ? "done" : "bad", par: true }));
  const label = `backup: ${inRow.map(svc).join(", ")}`;
  const on = inRow.find((t) => t.running);
  if (on) {
    running.push({ key: "job|backups", label, acts, note: backupNote(svc(on), on, now) });
  } else {
    const lap = inRow.length
      ? lapOf(Math.max(...inRow.map((t) => t.ended)), acts, null, at) : null;
    if (lap) running.push({ key: "job|backups", label, acts, ...lap });
    const next = Math.min(...backups.map((t) => t.next).filter(Boolean));
    if (Number.isFinite(next) && next < now + SCHED_WINDOW_S) {
      queue.push({ at: next, label: `nightly backups · ${backups.length} services`,
        impact: "services pause briefly" });
    }
  }

  for (const t of timers) {
    if (t.unit.startsWith("kopia-backup-")) continue;
    const k = TIMERS[t.unit];
    // Known-routine plumbing renders nowhere: a map entry with no label, or —
    // ⭐ the "acme-renew shape", fixed as a CLASS instead of a fourth map entry. Three
    // separate comments in the table above record the same incident: a collector lands,
    // nobody adds it to TIMERS, and it self-surfaces amber on the wall. A unit whose
    // name ENDS in one of these is a collector, a reporter or a checker by
    // construction — plumbing, and in several cases plumbing that feeds this very
    // panel. An explicit TIMERS entry still wins either way, so a suffix-matching unit
    // that turns out to be heavy can be promoted by name.
    // Caught on the wall the day the relayout landed: meshcanary-reporter and
    // gitlab-runner-verify were both sitting amber in `expected load`.
    if (k ? !k.label : PLUMBING_SUFFIX.test(t.unit)) continue;
    const key = `job|${t.unit}`;
    const row = { label: k ? k.label : t.unit.replace(/\.timer$/, ""),
      impact: k?.impact ?? "", raw: !k };
    // ⭐ The bar. Declared load counts whatever it takes; anything else by what its own
    // last run took. A length nobody has read (no run since boot, a feed from before
    // hoststats/v7) is not a minute, so an unknown unit stays quiet until it has shown
    // otherwise — and it shows by running: the row below appears once the run itself
    // is LOAD_MIN_S old, whatever the unit is.
    const load = !!k?.major || t.took_s >= LOAD_MIN_S;
    if (t.running) {
      if (k?.major || (typeof t.since === "number" && at - t.since >= LOAD_MIN_S)) {
        running.push({ key, ...row });
      }
      continue;
    }
    // Its run has ended: the lap every finished lane shares, green or red by the unit's
    // own exit (`ok`), under the key the running row had. The collector ships `ended`
    // only for a real run — a skipped start and a unit systemd does not know have none.
    if (load && typeof t.ended === "number") {
      const lap = lapOf(t.ended, [{ name: "run", st: t.ok ? "done" : "bad" }],
        t.ok ? null : `failed${t.result ? ` (${t.result})` : ""}`, at);
      if (lap) running.push({ key, ...row, ...lap });
    }
    if (load && !k?.runningOnly && t.next && t.next < now + SCHED_WINDOW_S) {
      queue.push({ ...row, at: t.next });
    }
  }

  // Kestra's flows left this function on 2026-10-06 ([[timers-kestra-finished-work]]):
  // kestra-stats writes a run as a contract lane once it has lasted LOAD_MIN_S — the bar
  // above, applied in the collector and held equal to this constant by the gate — and
  // keeps it on the wire when it ends, so `contractLanes` draws it and its lap with no
  // code here. Until then every flow a tick caught drew as a bare row and vanished.
  //
  // ⭐ Kestra's schedule is announced NOWHERE, and is no longer on the feed (Daniel,
  // 2026-10-06, on the agent's proposal). It used to join the queue at hourly-or-rarer
  // cadence, read off the trigger's cron — and a cadence is not a cost. Nor does a flow's
  // last run say what its next will take: measured on msa2, 651 hourly syncs in thirty
  // days, seven of them a minute or longer, and each of the seven followed by a short one.
  // A flow shows itself by running long, and holds its three minutes after.

  queue.sort((a, b) => a.at - b.at);
  return { running, queue };
}

const dayOf = (s) => new Date(s * 1000).toLocaleDateString("en-GB", { timeZone: TZ });

// What a daybreak separator says. "tomorrow" only when it IS tomorrow; otherwise the
// weekday, so a second turn or a stale epoch names itself instead of lying.
function dayLabel(epoch) {
  const now = Date.now() / 1000;
  if (dayOf(epoch) === dayOf(now + 86400)) return "tomorrow";
  if (dayOf(epoch) === dayOf(now)) return "today";
  return new Date(epoch * 1000)
    .toLocaleDateString("en-GB", { weekday: "long", timeZone: TZ });
}


// --- the in-flight zone: one segmented STRIP per live pipeline, plus the landing.
//
// The second reimagination in one day (Daniel 2026-08-11: "Im happy for a full
// redesign or a departure from the 'train' aesthetic" — after the wagon version
// kept too much of the old model's shape). The rules that survived it:
//
//   * The zone is MOTION: present while anything runs or a fault demands it,
//     one quiet line for a landed change's 10-minute lap, display:none when
//     idle. The ledger carries the resting facts and the staleness home.
//   * EVERY live pipeline is one full-width strip of stage cells — the gate
//     (two stages since 2026-08-27, ci/forge-gate.yml: `gate`, every verdict job
//     at once, then `deploy`; one job per stage 2026-08-11..27), MR checks, image
//     builds. A stage holding several jobs draws them as UNLINKED nodes, one per
//     job — parallel work claims no rail — and the ordered station after it
//     resumes the rail; the note counts that stage's jobs k/n
//     ([[hub-parallel-stage-nodes]]: the one-summary-per-stage cut drew the whole
//     gate as one node whose caption cycled through job names). Queued pipelines
//     draw quiet in place (waiting for nixci's five slots is a fact worth seeing,
//     not motion) — nothing live is ever hidden.
//   * The LANDING is its own strip — estate · soak — because after
//     the green FF the only real duration left is the soak: pull and apply are
//     sub-poll events on the poke lane and render as a binary estate cell
//     (Daniel: "pull and apply should not be progress bars at all"). The old
//     replay ladder and the fallback-crawl fills died with them; a pull
//     genuinely overdue (poke dead) warns in words instead.
//   * Double occupancy is just two strips: the newer merge's gate strip above
//     the older sha's landing strip. No monotone pass, no wagon choreography.
//
// ⭐ Built with createElement + CSSOM, never innerHTML carrying `style="…"`: the pod's
// CSP is `style-src 'self'` with no 'unsafe-inline', which DROPS parsed inline style
// attributes (#769). And strips/cells are PERSISTENT, KEYED DOM — the first cell
// renderer rebuilt every poll on detached nodes, so the browser skipped the width
// transition on insert and every bar spawned at its glide TARGET ("renovate at
// almost complete while reading 1/6 min"). Update in place; never re-insert a node
// whose transition is running.

const shortSha = (s) => (typeof s === "string" && s.length >= 7 ? s.slice(0, 7) : null);
const mins = (fromEpoch) => Math.max(0, Math.round(Date.now() / 1000 - fromEpoch) / 60);

// The landed line's lap after a verified landing — cut from 30 min on 2026-08-11
// (Daniel, the day the zone shipped: "soak should be over by now and the train
// should disappear"). The applied sha keeps its permanent home on the ledger.
const LANDED_WARM_S = 10 * 60;
const DEFAULT_SOAK_S = 5 * 60;   // the flat landing soak (ADR-0069)
// ⭐ Finished work of EVERY kind holds its ✓/red lap this long, counted from when the work
// ended ([[hub-finished-lap]]; Daniel 2026-09-29: "all completed pipelines … remain on the
// board after completion for 3 minutes"; ADR-0081's amendment). Long enough to be seen
// from the sofa, short enough that the zone stays "now". The ONE length: a producer keeps
// its finished work on the wire at least this long, and never decides it.
const DONE_LAP_S = 3 * 60;
// The poke lane lands a pull within seconds of the FF; deploy ahead of applied
// for longer than this is a dead poke, and the landing strip says so in words.
const PULL_OVERDUE_S = 120;

// The renderer's own clocks, ONE object in sessionStorage so they survive the
// ETag self-reload — the refactor task's ask, kept through the redesign:
//   seen:     sha -> epoch this session first saw it APPLIED (the settle clock)
//   baseline: the sha the session woke to — it never becomes a settle clock, or
//             every reboot invents a fresh soak (the `waiting` scenario, 2026-08-04)
//   behindAt: when deploy first ran ahead of applied, by our own watching — the
//             overdue-pull clock (hoststats ships states, never since-when)
//   pipes:    pipeline id -> the cells last seen on its LIVE walk (a name, or {n, p}
//             for a parallel node), so a done lap can complete the engraved cells
//             in place ([[hub-ci-done-strips]])
// No lap clock lives here any more. `done` — the epoch this session first saw a pipeline
// finished — granted a full lap to a wall that woke late, so a pipeline nine minutes gone
// drew as just finished; a lap now ends DONE_LAP_S after the work did
// ([[hub-finished-lap]]). An older session's `done` key is simply not read.
function loadMem() {
  try {
    const m = JSON.parse(sessionStorage.getItem("forgeMem") || "{}");
    return { seen: m.seen || {}, baseline: m.baseline ?? null,
             behindAt: m.behindAt ?? null, pipes: m.pipes || {} };
  } catch {
    return { seen: {}, baseline: null, behindAt: null, pipes: {} };
  }
}
function saveMem(mem) {
  try { sessionStorage.setItem("forgeMem", JSON.stringify(mem)); } catch { /* private mode */ }
}

// refs/merge-requests/12/head -> "!12"; a web/trigger pipeline was started by
// hand from one of ci/forge-gate.yml's manual doors.
function refPretty(p) {
  if (p.source === "web" || p.source === "trigger") return "manual";
  const mr = /^refs\/merge-requests\/(\d+)\//.exec(p.ref ?? "");
  return mr ? `!${mr[1]}` : (p.ref ?? "?");
}

// ⭐ Below this median, a norm-derived fraction ORBITS instead of filling — and the
// status node is what forced the decision ([[hub-status-node]]). These fills are a
// job's elapsed against its MEDIAN, capped at 95: on a 7-second gate stage that means
// the reading sits at 95 for most of the station's life, and 95% of a ring is the one
// shape this panel reserves for "nearly out of capacity". It was survivable as a bar,
// where full means a walk COMPLETE; as a ring it says the opposite of what it means.
// A median of half a minute is six host polls, which is where elapsed/median stops
// being a guess and starts being a reading. Counted work (k/n) and real deadlines are
// unaffected — they have honest numerators and build their own cells.
const NORM_FILL_MIN_S = 30;

// Gate jobs run 5-25 s each: the wall speaks seconds below 90 and
// minutes above, rather than flooring an 8-second job to "0m".
const fmtDur = (s) => (s < 90 ? `${Math.max(0, Math.round(s))}s`
  : `${Math.floor(s / 60)}m`);

// A job WAITING for the card ([[gpu-work-on-the-wall]]): one job has the card at a time, in
// arrival order, and a wait behind a long render is accepted by decision — so the wall says
// "waiting", from the wait's own start (never the file's age, which a heartbeat keeps young),
// with how many jobs are ahead when that is known.
const cardWait = (since, ahead, now) =>
  `waiting for the card${since != null ? ` ${fmtDur(now - since)}` : ""}${ahead > 0 ? ` · ${ahead} ahead` : ""}`;

// The usage gate's verdict as note words, for a PARKED claude-lane job
// ([[obsidianai-wall-card]]). The verdict is the WORKER's own (hoststats relays
// its /data/usage-gate.json, fresh-only), so override and fail-open are already
// honoured — this only speaks when the gate actually holds work. Reset epoch
// formats here, never collector-side, so it can't go stale in prose.
function gateNote(gate, now) {
  if (!gate?.gated) return [];
  const left = gate.resets_at != null && gate.resets_at > now
    ? ` · resets ${fmtDur(gate.resets_at - now)}` : "";
  return [`usage-gated${left}`];
}

// -> { mode, strips, landedLine, exceptions, forge, inStepMain, nextPull }
// One PURE model for every state the zone can be in: (payload, mem) -> model,
// with mem the sessionStorage record loadMem/saveMem carry across polls and
// reloads. Full-sha comparison only — never hand-expand or match on a short
// sha (a staged-watcher once looped forever on a guessed long form).
// ── the estate's job contract (ADR-0081) ──────────────────────────────────────
// One shape for every long-running thing the house does:
//
//   { id, host, label, acts: [{name, st, k, n, p, since, eta, typical_s, par}], note }
//
// ⭐ `id` is the identity of the WORK, never of the record that reports it
// ([[hub-oai-pipeline-split]], 2026-08-24). `syncList` reconciles by key, so an id that
// changes mid-walk tears the lane down and builds a second one beside it — on the wall,
// one pipeline closing and another spawning with its first station already full. A
// producer whose work spans more than one record (a retry, a chained job, a rerun) has
// to answer this before it emits anything.
//
// ⭐ `host` is not decoration. nixci can be pinned while msa2 sleeps, so a lane that
// does not name its box answers half the question the wall was asked.
//
// The three functions below are the ONE implementation of each law. This file used to
// carry SIX copies of the fill rule alone — CI's norms, the recording session's
// k/n-or-deadline, obsidianai's k/n, whisper's per-track fraction, the unclaimed whisper
// job's seconds-of-audio and the landing soak — each with its own idea of the cap; the
// copies are gone. A producer that speaks this shape needs NO code in this
// file — it appears on the wall as a lane, with a bar where it supplies a numerator and
// a sweep where it does not.

// The bar law (README §design), in priority order — and the order IS the law:
//
//   1. counted work fills to 100    — k of n, plus the running unit's own fraction
//   2. a bare fraction fills to 100 — one unit of counted work with nothing to count
//   3. a known DEADLINE glides      — the payload supplies the endpoint, so travelling
//                                     toward it is a prediction the data supports
//   4. a job's own NORM stops at 95 — past its median a job is slower, not nearly done
//   5. honest ignorance ORBITS      — no fill at all; setArc draws indeterminate
//
// Only an `on` act may fill: a done cell is full by its state, and a waiting one is a
// fact about waiting rather than a measurement of anything.
function actFill(a, now) {
  if (a.st !== "on") return null;
  if (a.k != null && a.n > 0) {
    // `p` is the RUNNING unit's own fraction — whisper's seconds decoded against the
    // file's duration — so the cell moves INSIDE a unit instead of lurching once per
    // unit. Every part of the numerator is counted work; an absent `p` is the coarser
    // fill, never a guess.
    return { fill: Math.min(100, ((a.k + (a.p ?? 0)) / a.n) * 100), cap: 100 };
  }
  if (a.p != null) return { fill: Math.min(100, Math.max(0, a.p) * 100), cap: 100 };
  if (a.since != null && a.eta > a.since) {
    return { fill: Math.max(0, Math.min(100, (100 * (now - a.since)) / (a.eta - a.since))),
             eta: a.eta, cap: 100 };
  }
  if (a.typical_s >= NORM_FILL_MIN_S && a.since != null) {
    return { fill: Math.min(95, ((now - a.since) / a.typical_s) * 100),
             eta: a.since + a.typical_s, cap: 95 };
  }
  return null;
}

// acts[] → the cells renderWorkLanes draws. The only translation there is.
const actCells = (acts, now) => (acts ?? []).map((a) => {
  const c = { name: a.name, st: a.st };
  if (a.par) c.par = true;                 // parallel work claims no rail
  // A stage that is done but not as it should be — the producer says what in `warn` — draws
  // its tick in the warn hue (ADR-0081's amendment of 2026-12-01). It stays `done` for every
  // law here: the lane walks on, nothing reds, and a lap is still a pass.
  if (a.warn && a.st === "done") c.warn = a.warn;
  return Object.assign(c, actFill(a, now));
});

// The act the lane is ON — the first that is not finished. Every note and every class
// below is a statement about this one act.
const curAct = (acts) => (acts ?? []).find((a) => a.st !== "done") ?? null;

// The lane's class, from its walk. A failed act reds the lane. A lane that WAITS is
// `queued` when nothing has walked yet — the rule made for a pipeline with an empty
// box — and `parked` once it has: a rail that reached a station and stopped there is a
// different fact, and thinning it shrank the stations to specks (Daniel, 2026-08-26,
// first live recording: "looks broken"). Nothing pulses either way.
function laneCls(acts) {
  const cur = curAct(acts);
  if (cur?.st === "bad") return "bad";
  if (cur?.st !== "wait") return "";
  return (acts ?? []).some((a) => a.st === "done") ? "parked" : "queued";
}

// The note a producer gets for free when it ships none. Deliberately plain: it states
// the act, its counted position and how long it has been there, and nothing else —
// domain prose (a settle deadline, a usage gate, a track's speaker) is the producer's
// own and rides the contract's `note` field.
//
// ⭐ Live durations are rendered HERE, never shipped as text. A note is re-read every
// render; a producer-supplied "4m elapsed" would be frozen at the moment the collector
// wrote it, and a frozen elapsed on a moving job is the wall lying quietly.
function actNote(acts, now) {
  const cur = curAct(acts);
  if (!cur) return "";
  if (cur.st === "bad") return `${cur.name} failed`;
  const el = cur.since != null ? fmtDur(now - cur.since) : null;
  if (cur.st === "wait") return `${cur.name} queued${el ? ` ${el}` : ""}`;
  const bits = [cur.name];
  if (cur.k != null && cur.n > 0) bits.push(`${cur.k}/${cur.n}`);
  if (el) bits.push(el);
  // A known end counts down, live like the elapsed beside it: the producer ships the moment
  // (`eta`), never "37m left" ([[probepi-wall]] — a print's end is its printer's own estimate,
  // which holds still between looks). Once the end has passed, nothing: a countdown below
  // zero is a promise broken, not a measurement.
  if (typeof cur.eta === "number" && cur.eta > now) bits.push(`${fmtDur(cur.eta - now)} left`);
  return bits.join(" · ");
}

// ── finished work: the lap ([[hub-finished-lap]], ADR-0081's amendment) ───────────
// A record carrying `ended` is FINISHED: its work stopped at that moment (epoch seconds),
// and its acts carry the verdict — a `bad` act failed it, anything else passed. The wall
// draws it in place, under the key its walk had, for DONE_LAP_S after `ended`, then
// drops it. That is the whole of what a producer does to get the ending every lane
// shares: keep the finished record on the wire at least that long, with the same id.
//
// ⭐ Timed on the PAYLOAD's clock — hoststats' `collected_at`, the moment msa2 read the
// facts — and never the wall's: a Pi has no RTC and boots believing it is the moment its
// power was lost, and the 1 Hz view re-render of one payload must not move the answer.
// The cost is a lap that ends on the first poll past its three minutes, ≤ 5 s late.
const payloadClock = (d, now) => {
  const t = Date.parse(d?.collected_at ?? "");
  return Number.isFinite(t) ? t / 1000 : now;
};
// An `ended` that is not a number cannot be timed, so its lap never runs out: the record
// stays for as long as its producer ships it, its time drawn as "?". The producer is
// wrong and the wall says so — the `host: "?"` rule, applied to the clock.
const inLap = (ended, at) => typeof ended !== "number" || at - ended < DONE_LAP_S;

// The finished face: -> {cls, note, fin} while the lap runs, null once it is over. The
// note is the verdict and the minute it was reached; a producer's own word leads it (a
// status page says `resolved`), and a failure names the station it failed at, the way
// actNote does for a live one.
function lapOf(ended, acts, note, at) {
  if (!inLap(ended, at)) return null;
  const bad = (acts ?? []).find((a) => a.st === "bad");
  const when = typeof ended === "number" ? fmtT(ended) : "?";
  return bad ? { cls: "bad", fin: true, note: `${note ?? `${bad.name} failed`} · ${when}` }
    : { cls: "done", fin: true, note: `✓ ${note ?? "done"} · ${when}` };
}

// Every contract-shaped job, whatever produced it — and NOTHING in this function knows
// what any of them are. That is the whole of the contract's promise: kopia and the nix
// builders become a collector change and no hub change at all, as kestra's flows did.
//
// A record with no `host` draws "?" rather than borrowing msa2's name. The producer is
// wrong and the wall says so — the alternative is the bug this contract replaced, where
// every unattributed job was silently filed under the box that happened to relay it.
function contractLanes(d, now) {
  const at = payloadClock(d, now);
  return (d.jobs ?? [])
    .filter((j) => j && j.id != null)
    .flatMap((j) => {
      const acts = Array.isArray(j.acts) ? j.acts : [];
      const lane = { key: `job|${j.id}`, host: j.host ?? "?", job: j.label ?? String(j.id),
                     kind: acts.length ? "cells" : "none", cells: actCells(acts, now) };
      let out;
      // A finished record draws its lap — or nothing at all, once the lap is over.
      if (j.ended != null) {
        const lap = lapOf(j.ended, acts, j.note, at);
        if (!lap) return [];
        out = { ...lane, ...lap };
      } else {
        out = { ...lane, cls: laneCls(acts), note: j.note ?? actNote(acts, now) };
      }
      return [j.face?.name === PRINT_FACE ? printFace(out, j, acts, now) : out];
    });
}

// ── a face: a renderer a record may name (ADR-0081's amendment of 2026-10-23) ───────
// The lane is the default renderer, and a device may specialise over the same shape — the
// press band was the first. A record NAMES the face it is drawn with (`face: {name, …}`);
// the wall draws a face it knows, and a name it does not know is ignored, so the record
// draws as the lane above. Nothing here matches on a host, an id or a label: the producer
// asks, by name. One face so far.
//
// ⭐ The print face ([[printer-lane-room]]). A 3D print is one act walked for hours, and the
// one-station lane gave it a 34px ring at the left of an empty track and its name cut at the
// who column (Daniel, 2026-10-22: "it deserves more room"). Here its whole name runs where
// the track starts, the bar is the track's full width at the printer's own percent, the
// percent and the time left stand beside it in the gpu meter's figures, and the line under
// it says where the print stands and when it ends. Every verdict is still the act's and the
// lap's: this lays them out and decides nothing.
const PRINT_FACE = "print";

// The time left in hours and minutes: "312m left" is a sum to do from the sofa.
const fmtLeft = (s) => (s >= 3600
  ? `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m` : fmtDur(s));

// A print's end as a clock time, with its day when that is not today's: a long print can end
// tomorrow at an hour that has not come round yet today.
const wallDay = (s) => new Date(s * 1000).toLocaleDateString("en-CA", { timeZone: TZ });
const endsAt = (eta, now) => `ends ${wallDay(eta) === wallDay(now) ? ""
  : `${new Date(eta * 1000).toLocaleDateString("en-GB", { weekday: "short", timeZone: TZ })} `}${fmtT(eta)}`;

// ⭐ A print's camera still ([[printer-camera-on-wall]]). The face of a printer whose camera probepi
// reads carries `still`: `src`, the picture's name, `at`, when it was taken, and `why` a newer one
// is missing — an empty `still` is a camera with no picture yet. The picture is this origin's own
// (/api/still/<name>, img-src 'self') and grayscale from probepi, so it spends no colour on a wall
// that keeps colour for alarms; its age is counted here, live, like every duration on the wall. A
// name that is not bambu-stats' shape is never asked for: STILL_NAME is a name in three files —
// bambu-stats, the hub's route and this — and bambu-stats' suite holds them equal.
const STILL_NAME = /^[a-z0-9]{1,16}-[0-9]{9,11}\.jpg$/;
// ⭐ The still opens its camera live ([[printer-camera-live-view]]): `cam` is the camera's name as
// bambu-cams passes it on (bambu_cams.NAME), and a tap on the still opens the cams page with that
// camera on — the picture is the way in, so even an empty frame is one.
const CAM_NAME = /^[a-z0-9]{1,16}$/;

function stillOf(s) {
  if (!s || typeof s !== "object") return null;
  return { src: typeof s.src === "string" && STILL_NAME.test(s.src) ? `/api/still/${s.src}` : null,
           at: typeof s.at === "number" ? s.at : null,
           why: typeof s.why === "string" && s.why ? s.why : null,
           cam: typeof s.cam === "string" && CAM_NAME.test(s.cam) ? s.cam : null };
}

// The lane, laid out as a print. The bar is the act's own fill — the printer's percent, by the
// bar law — and its states are setLoad's, a failed one full and red like every failed bar; the
// figures are the printer's percent wherever the act carries it (a pause the printer raised
// keeps the percent it stopped at) and the time to the act's `eta`, "–" when there is none to
// give, so the bar never changes width.
function printFace(lane, j, acts, now) {
  const a = acts[0] ?? null;
  const f = a ? actFill(a, now) : null;
  const pct = a?.st === "done" ? 100 : f ? f.fill : typeof a?.p === "number" ? a.p * 100 : null;
  const ahead = a?.st === "on" && typeof a.eta === "number" && a.eta > now;
  const { layer, layers } = j.face;
  const layered = Number.isInteger(layer) && Number.isInteger(layers);
  // The line under the bar: the record's own word first — the lap's verdict, the producer's
  // note (preparing, paused, a failure) or a failure's default — then the layer the print is
  // on and when it ends. A running print's default note is not that word: the figures carry
  // its countdown. A finished print stands on no layer.
  const head = j.ended != null || j.note != null || a?.st === "bad" ? lane.note : null;
  const note = [head, layered && a?.st !== "done" ? `layer ${layer} of ${layers}` : null,
    ahead ? endsAt(a.eta, now) : null].filter(Boolean).join(" · ");
  const still = stillOf(j.face.still);
  return { ...lane, kind: "print", note, still,
           cls: [lane.cls, "print", a?.st === "on" ? (f ? "on" : "indet") : "", still ? "still" : ""]
             .filter(Boolean).join(" "),
           bar: { st: a?.st ?? "todo", fill: f?.fill ?? null },
           pct: pct == null ? "–" : String(Math.round(pct)),
           left: ahead ? fmtLeft(a.eta - now) : "–" };
}

// The still in its frame at the row's right, and under it what the camera last said: how old the
// picture is, and why a newer one is missing — "no still yet" before the first. A new picture
// waits unseen until it has loaded and then fades in over the last (`.in`, app.css) — the change
// is the cause, never a timer — and the last leaves once it is covered. One that will not load
// is taken away and said, the picture before it standing.
const STILL_FADE_MS = 900;

function paintStill(row, still, now) {
  let fig = row.querySelector(":scope > .wstill");
  if (!still) {
    fig?.remove();
    return;
  }
  if (!fig) {
    fig = document.createElement("figure");
    fig.className = "wstill";
    fig.innerHTML = '<span class="wstillpic"></span><figcaption class="wstillcap"></figcaption>';
    row.appendChild(fig);
  }
  const pic = fig.querySelector(".wstillpic");
  const src = still.src ?? "";
  if (pic.dataset.src !== src) {
    pic.dataset.src = src;
    delete fig.dataset.broken;
    if (!src) {
      pic.textContent = "";
    } else {
      const img = document.createElement("img");
      img.alt = "";
      img.className = "pending";
      img.addEventListener("load", () => {
        const before = [...pic.querySelectorAll("img")].filter((o) => o !== img);
        img.className = before.length ? "in" : "";
        if (before.length) setTimeout(() => before.forEach((o) => o.remove()), STILL_FADE_MS);
      }, { once: true });
      img.addEventListener("error", () => {
        img.remove();
        fig.dataset.broken = src;
      }, { once: true });
      img.src = src;
      pic.appendChild(img);
    }
  }
  const broken = !!src && fig.dataset.broken === src;
  const words = [still.at != null && src ? `${fmtDur(Math.max(0, now - still.at))} ago` : null,
    broken ? "picture not loaded" : still.why, !src && !still.why ? "no still yet" : null];
  setText(fig.querySelector(".wstillcap"), ["camera", ...words.filter(Boolean)].join(" · "));
  fig.classList.toggle("none", !src || (broken && !pic.querySelector("img")));
  // The way to the camera live: one link over the whole frame, picture and caption, so the tap
  // lands wherever the finger does.
  let go = fig.querySelector(":scope > .wstillgo");
  if (!still.cam) {
    go?.remove();
  } else {
    if (!go) {
      go = document.createElement("a");
      go.className = "wstillgo";
      go.setAttribute("aria-label", "watch this camera live");
      fig.appendChild(go);
    }
    const href = `/cams.html?cam=${still.cam}`;
    if (go.getAttribute("href") !== href) go.setAttribute("href", href);
  }
}


function forgeModel(d, mem) {
  const now = Date.now() / 1000;
  const rows = d.ci?.gitlab ?? [];
  // The delivery row BY FLAG (ci-stats v3 emits it); the presence-of-main_sha
  // fallback covers the minutes a deploy race leaves an old snapshot behind.
  const forge = rows.find((p) => p.delivery)
    ?? rows.find((p) => p.main_sha != null) ?? null;
  const dep = d.deploy ?? {};
  const applying = d.units?.deploy_apply === "active";
  const nextPull = (d.timers ?? []).find((t) => t.unit === "manamesh-deploy-pull.timer")?.next;

  // -- the renderer's clocks (mem) --
  const applied = dep.applied ?? null;
  if (applied && mem.seen[applied] == null) {
    const first = !Object.keys(mem.seen).length && mem.baseline == null;
    mem.seen[applied] = now;
    if (first) mem.baseline = applied;
    mem.seen = Object.fromEntries(Object.entries(mem.seen)
      .sort((a, b) => b[1] - a[1]).slice(0, 4));
  }
  const settleAge = applied && applied !== mem.baseline && mem.seen[applied] != null
    ? now - mem.seen[applied] : null;

  // -- the walk's facts, keyed on shas --
  const main = forge?.main_sha ?? null;
  const deploySha = forge?.deploy_sha ?? null;
  const unverified = forge?.unverified ?? 0;
  const gateRed = (forge?.failing ?? []).length > 0;
  const inStepMain = applied && main ? applied === main : null;
  const behindPull = !!(deploySha && applied && deploySha !== applied);
  const hostCurrent = !!(deploySha && applied && deploySha === applied);
  if (behindPull && mem.behindAt == null) mem.behindAt = now;
  else if (!behindPull) mem.behindAt = null;
  // The gate's own pipeline: push-source on main, matching the walk's sha when
  // both sides know it. web/trigger pipelines on main are hand-started sessions.
  const gatePipe = (forge?.running ?? []).find((r) =>
    r.ref === "main" && (r.source == null || r.source === "push")
    && (!main || !r.sha || r.sha === main)) ?? null;

  const QUEUED = ["created", "pending", "waiting_for_resource", "scheduled"];
  const strips = [];

  // Collector stages -> contract acts. `typical_s` is ci-stats' own field name and
  // the contract adopted it rather than renaming a live wire (the estate already does
  // it — ladder rung 2), so the gate needed no collector change to join the contract.
  // The fill it used to compute for itself now lives once, in actFill.
  const stageActs = (stages) => (stages ?? []).flatMap((s) => {
    // ⭐ A stage holding several jobs is PARALLEL WORK: one node per job and no rail
    // between them — the rail is a claim about order, and inside the stage there is
    // none (README §the rail). Each node fills against its
    // OWN norm. The forge gate has been this shape since 2026-08-27, and the
    // one-summary-per-stage cut drew its whole walk as a single node whose caption
    // cycled through job names ([[hub-parallel-stage-nodes]]).
    if ((s.jobs?.length ?? 0) > 1) {
      return s.jobs.map((j) => ({ name: j.name, st: j.st, par: true,
                                  since: j.since, typical_s: j.typical_s }));
    }
    return [{ name: s.name, st: s.st,
              since: s.job?.since, typical_s: s.job?.typical_s }];
  });
  const cells = (stages) => actCells(stageActs(stages), now);

  const stripNote = (r) => {
    const st = r.stages ?? [];
    const act = st.find((s) => s.st === "on");
    const doneN = st.filter((s) => s.st === "done").length;
    const bits = [`#${r.iid ?? "?"}`];
    if (act?.job?.name && act.job.name !== act.name) bits.push(act.job.name);
    if (act?.job?.since != null) {
      bits.push(fmtDur(now - act.job.since)
        + (act.job.typical_s ? ` of ~${fmtDur(act.job.typical_s)}` : ""));
    }
    // A parallel stage counts its JOBS — counted work, an honest numerator — where
    // a serial walk counts its stations.
    if (act?.jobs?.length > 1) bits.push(`${act.done}/${act.total} jobs`);
    else if (st.length) bits.push(`${Math.min(doneN + 1, st.length)}/${st.length}`);
    return bits.join(" · ");
  };

  const pipeStrip = (r, label) => {
    const queued = QUEUED.includes(r.status);
    // Remember the walk's engraved stations while we can see them: the done lap
    // completes THESE cells in place once the pipeline finishes.
    // (A parallel node is remembered as {n, p} so the lap redraws it unlinked;
    // older sessions hold plain names and still read.)
    if (r.id != null && r.stages?.length) {
      mem.pipes[r.id] = cells(r.stages).map((c) => (c.par ? { n: c.name, p: 1 } : c.name));
    }
    return { key: `p${r.id ?? `${label}-${r.iid}`}`, label,
      cls: queued ? "queued" : "",
      cells: r.stages?.length ? cells(r.stages)
        : [{ name: queued ? "queued" : "starting", st: "wait" }],
      note: queued
        ? `#${r.iid ?? "?"} · queued${r.since != null ? ` ${fmtDur(now - r.since)}` : ""}`
        : stripNote(r) };
  };

  // The gate leads: its live pipeline, or the red verdict, or the wait for a
  // runner — a red gate stays on the wall until a re-run goes green.
  if (gatePipe) {
    strips.push({ ...pipeStrip(gatePipe, `gate · ${shortSha(gatePipe.sha ?? main) ?? "main"}`), host: "nixci" });
  } else if (gateRed) {
    const f = forge.failing[0];
    strips.push({ key: "gate-red", cls: "bad", host: "nixci",
      label: `gate · ${shortSha(f.sha ?? main) ?? "main"}`,
      cells: [{ name: "gate", st: "bad" }],
      note: `failed #${f.iid}` });
  } else if (unverified > 0) {
    strips.push({ key: "gate-wait", host: "nixci", label: `gate · ${shortSha(main) ?? "main"}`,
      cells: [{ name: "gate", st: "wait" }],
      note: `${unverified} at gate · waiting for a runner` });
  }

  // Every OTHER live pipeline — running or queued, ALL of them ("I don't see
  // all running pipelines" was the finding; waiting on nixci's serial slots is
  // a fact worth seeing, drawn quiet). Running first, queued behind.
  const others = [];
  for (const p of rows) {
    for (const r of p.running ?? []) {
      if (r === gatePipe) continue;
      others.push(pipeStrip(r, `${p.project} · ${refPretty(r)}`));
    }
  }
  strips.push(...others.filter((s) => !s.cls), ...others.filter((s) => s.cls));

  // -- done laps ([[hub-ci-done-strips]], [[hub-finished-lap]]): ci-stats v4 ships
  // `recent` — finished pipelines, already judged (no canceled, no buried reds, and on
  // the gate ref a green only: a red gate is the red-gate strip's, above). Same strip
  // key as the live walk, so the persistent DOM node completes IN PLACE: cells the
  // session watched fill to a whispered green, the note flips to the verdict.
  // ⭐ Timed from the pipeline's own end (`at`) on the payload's clock — the rule every
  // finished lane shares. It used to run DONE_LAP_S from this session's first SIGHTING,
  // which granted a full lap to a wall that woke late.
  const lapAt = payloadClock(d, now);
  const liveIds = new Set(rows.flatMap((p) => (p.running ?? []).map((r) => r.id)));
  const lapIds = new Set();
  for (const p of rows) {
    for (const r of p.recent ?? []) {
      if (r.id == null || liveIds.has(r.id) || !inLap(r.at, lapAt)) continue;
      lapIds.add(r.id);
      const ok = r.status === "success";
      const names = mem.pipes[r.id] ?? [];
      // ⭐ The gate on main holds its lap under the name its walk had — and that lap is
      // why the landing strip below no longer opens with a `gate` station: the two said
      // the same thing side by side (Daniel, 2026-09-29).
      const gate = p === forge && r.ref === "main" && (r.source == null || r.source === "push");
      // The lap's host is where that project's runner RUNS: the forge's gate on nixci,
      // the mirror's and edgewalk's lanes on msa2 (app/gitlab-runner). A blanket
      // "nixci" here had the mirror's diagnostics pipelines read as nixci reds
      // (Daniel's sighting, 2026-08-30).
      strips.push({ key: `p${r.id}`, host: p.project === "forge" ? "nixci" : "msa2",
        label: gate ? `gate · ${shortSha(r.sha) ?? "main"}` : `${p.project} · ${refPretty(r)}`,
        cls: ok ? "done" : "bad", fin: true,
        cells: ok
          ? (names.length ? names : ["done"]).map((n) => (typeof n === "string"
            ? { name: n, st: "ok" } : { name: n.n, st: "ok", par: true }))
          : [{ name: "failed", st: "bad" }],
        note: ok ? `✓ passed · ${fmtT(r.at)}`
          : `failed #${r.iid ?? "?"} · ${fmtT(r.at)}` });
    }
  }
  // Remembered walks would otherwise grow one key per pipeline forever — sessionStorage
  // is small and the ids never recur. A walk is kept while its pipeline runs or its lap
  // does, and forgotten only while the CI feed is there to say so: a dead feed learned
  // nothing about any walk ending.
  if (d.ci) {
    for (const id of Object.keys(mem.pipes)) {
      if (!liveIds.has(Number(id)) && !lapIds.has(Number(id))) delete mem.pipes[id];
    }
  }

  // -- the recording story ([[recording-story-wall]]): one strip per in-flight
  // session — the pipe device: fixed engraved stations, full = complete. The
  // collector (hosts/msa2/recording-stats.nix) ships the acts pre-walked
  // (done/on/wait/bad in story order); this only turns them into cells. Fills:
  // ingest glides toward its known quiescence deadline, transcribe fills k/n
  // (the dnd-worker's own per-track commits — real progress, not a norm), and
  // an `on` act with neither pulses full ("active, progress unknown"). A
  // session parked in a wait is a quiet strip — waiting is a fact, not motion.
  for (const s of d.recordings?.sessions ?? []) {
    // The acts arrive pre-walked and the bar law is actFill's — a k/n transcribe is
    // counted work, an ingest glides to the quiescence gate it knows, and both may
    // reach 100 where a CI cell stops at 95 (Daniel 2026-08-12: "bars that should
    // show completed stop just short" — the difference is a counted numerator and a
    // KNOWN deadline against a mere median).
    const cells = actCells(s.acts, now);
    const cur = curAct(s.acts);
    // The session's DATE is for humans; its hash tail is an id and ids are not
    // for the wall (Daniel 2026-08-12) — the strip key keeps the full identity.
    const bits = [s.session.slice(0, 10)];
    if (cur?.st === "bad") bits.push(`${cur.name} failed`);
    else if (cur?.k != null && cur.n) {
      // With whisper's pointer the note names the track being DECODED (k done, so
      // the (k+1)th) and how far into its audio; without it, the count of done ones.
      if (cur.cur?.waiting_since != null) {
        bits.push(`track ${Math.min(cur.k + 1, cur.n)}/${cur.n} · `
          + cardWait(cur.cur.waiting_since, cur.cur.ahead, now));
      } else if (cur.p != null && cur.cur?.duration_s > 0) {
        bits.push(`track ${Math.min(cur.k + 1, cur.n)}/${cur.n} · `
          + `${fmtDur(cur.cur.processed_s ?? 0)} of ${fmtDur(cur.cur.duration_s)}`);
      } else bits.push(`track ${cur.k}/${cur.n}`);
    } else if (cur?.st === "on" && cur.name === "ingest" && cur.settle_at != null) {
      // The two moments the collector knows ([[recording-ingest-eta-honest]]): when
      // the folder counts as quiet, and the timer tick that actually collects it —
      // the cell glides to the second, never to the first. A marked cook (settle ==
      // since) was poked and needs neither.
      if (cur.settle_at <= cur.since) bits.push("ingest · marked whole · ingesting");
      else bits.push(`ingest · settles ${fmtT(cur.settle_at)} · picked up ${fmtT(cur.eta)}`);
    } else if (cur?.st === "on") {
      bits.push(cur.name + (cur.since != null ? ` ${fmtDur(now - cur.since)}` : ""));
    } else if (cur?.st === "wait" && cur.name === "notes" && cur.last) {
      // The job RAN and closed without taking the file out of pending/ — a failure the
      // scanner retries (then escalates), or a no-op on a tree that could not see the
      // file ([[recording-stats-job-errors]], 2026-09-06). Name it: "queued 47m" hid an
      // error that was thirty seconds old in obsidianai's jobs table, for an hour.
      bits.push(cur.last.st === "failed"
        ? `notes · failed ×${cur.last.n} · ${cur.last.error || "no error text"}`
        : "notes · completed as a no-op · re-enqueued each scan");
    } else if (cur?.st === "wait" && cur.name === "notes" && cur.since != null && cur.eta != null) {
      // The poke path is not live: the next grid hour is the honest pickup.
      bits.push(`notes · landed ${fmtT(cur.since)} · scanned ${fmtT(cur.eta)}`);
    } else if (cur?.st === "wait" && cur.since != null) {
      bits.push(`${cur.name} queued ${fmtDur(now - cur.since)}`);
      // The notes act is claude-lane work: a parked one under an active usage
      // gate names the gate (Daniel 2026-08-12: "did we account for that?"),
      // so a budget hold never reads as a stuck scanner.
      if (cur.name === "notes") bits.push(...gateNote(d.obsidianai?.gate, now));
    }
    // ⭐ A session that has ENDED ([[recording-finished-work]]). recording-stats keeps the
    // row, under the session it walked as, with `ended` and the verdict in its acts — all
    // five done once its notes are published, `publish` crossed when that failed,
    // `transcribe` crossed when the transcription failed after its retries. The lap is the
    // one every finished lane shares (lapOf): the strip completes in place, and a station
    // nothing ran at stays unlit.
    if (s.ended != null) {
      const lap = lapOf(s.ended, s.acts, null, lapAt);
      if (lap) {
        strips.push({ key: `rec-${s.session}`, host: "msa2",
          label: `rec · ${s.channel ?? s.repo ?? "?"}`, cells, ...lap });
      }
    } else {
      strips.push({ key: `rec-${s.session}`, host: "msa2", cls: laneCls(s.acts),
        label: `rec · ${s.channel ?? s.repo ?? "?"}`, cells,
        note: bits.join(" · ") });
    }

    // The transcription as its own JOB lane, one station per track (Daniel
    // 2026-08-26: "spawn one job with 7 checkpoints" over "whisper 5/7 on one bar").
    // The pipe above answers where the SESSION is in its story; this answers what
    // whisper is doing — a second track, while the act runs and for its lap after.
    // Stations are the speakers (the collector's mirror of dnd-worker's filename parse);
    // the lit one fills whisper's own `p` and pulses without it. The strip key is the
    // session — the WORK's identity ([[hub-oai-pipeline-split]]), so a retried
    // pipeline does not respawn the lane.
    const tr = (s.acts ?? []).find((a) => a.name === "transcribe");
    const trackActs = (tracks) => tracks.map((t) => ({ name: t.name.slice(0, 12), st: t.st,
                                                      p: t.p }));
    // ⭐ The transcription's own end rides the act ([[recording-finished-work]]): `ended`
    // is when its pipeline finished, and every track carries its last state — all done,
    // or the one it stopped on crossed and the rest unlit. The strip holds its lap from
    // THAT end, while the session's strip above walks on to its notes.
    if (tr?.ended != null && tr.tracks?.length) {
      const acts = trackActs(tr.tracks);
      const lap = lapOf(tr.ended, acts, null, lapAt);
      if (lap) {
        strips.push({ key: `whisper-${s.session}`, host: "msa2",
          label: `whisper · ${s.channel ?? s.repo ?? "?"}`,
          cells: actCells(acts, now), ...lap });
      }
    } else if (tr?.st === "on" && tr.tracks?.length) {
      const k = tr.tracks.filter((t) => t.st === "done").length;
      const lit = tr.tracks[k];
      const tb = [s.session.slice(0, 10)];
      if (lit) {
        tb.push(`track ${k + 1}/${tr.tracks.length}`);
        if (tr.cur?.waiting_since != null) {
          tb.push(cardWait(tr.cur.waiting_since, tr.cur.ahead, now));
        } else if (lit.p != null && tr.cur?.duration_s > 0) {
          tb.push(`${fmtDur(tr.cur.processed_s ?? 0)} of ${fmtDur(tr.cur.duration_s)}`);
        }
      } else tb.push("merging");
      strips.push({ key: `whisper-${s.session}`, host: "msa2",
        label: `whisper · ${s.channel ?? s.repo ?? "?"}`,
        cells: actCells(trackActs(tr.tracks), now),
        note: tb.join(" · ") });
    }
  }

  // -- obsidianai's bots ([[obsidianai-wall-card]]): one strip per MESSAGE — while it
  // walks, and for its lap after it ends —
  // and the walks DIFFER by kind — a voice message is transcribe → reply (two
  // chained db jobs, joined collector-side), a text message is reply alone, a
  // digest its own single station. A room that reads its answers aloud ends every
  // walk in `speak` ([[hub-oai-speak-stage]]), the chain's third job, and the
  // morning briefing walks briefing → speak inside its one job
  // ([[hub-briefing-speak-stage]]). Since [[hub-oai-listening-stage]] a spoken answer walks
  // `rewrite` before `speak` — the one model turn that rewrites it for listening, from the
  // worker's own record — and a rewrite that failed, so the answer is read as written, is a
  // yellow tick whose reason rides the note. Same pipe device, no fills for the Claude
  // stages: they have no honest numerator (a Claude reply has no denominator — nor a
  // rewrite), so an active cell pulses full
  // and the note carries elapsed. A pending job draws quiet — the usage-gated lane
  // parking is a fact.
  // ⭐ The strip's key is `j.key`, the collector's MESSAGE identity, never a job
  // id ([[hub-oai-pipeline-split]]): a voice message hands off from one db job to
  // the next mid-walk, and keying on the job made syncList tear the lane down and
  // build a new one beside it — on the wall, one pipeline closing and a second
  // spawning with its first station already full.
  for (const j of d.obsidianai?.jobs ?? []) {
    // The label speaks HUMAN identity, never a kind slug and never an id
    // (Daniel 2026-08-12): the Matrix room's title when the conversation has
    // one, the vault when it is a named one, the service name otherwise.
    const who = j.room ?? (j.vault && j.vault !== "daily" ? j.vault : "obsidianai");
    // ⭐ A message whose chain has ENDED ([[hoststats-finished-work]]). The collector keeps
    // the row, under the key its walk had, with `ended` and the verdict in its acts — a
    // failed job's station `bad`, and so the first station of a voice note the worker could
    // not make out (Daniel, 2026-10-01: red, on the ordinary three minutes). The lap is the
    // one every finished lane shares (lapOf): the lane completes in place, and stations the
    // walk never reached stay unlit, because nothing ran there.
    if (j.ended != null) {
      const lap = lapOf(j.ended, j.acts, null, lapAt);
      if (lap) {
        strips.push({ key: `oai-${j.key}`, host: "msa2", label: `oai · ${who.slice(0, 26)}`,
          cells: actCells(j.acts, now), ...lap });
      }
      continue;
    }
    const cur = curAct(j.acts);
    const bits = [j.kind];
    if (cur?.st === "on") {
      bits.push(cur.name + (cur.since != null ? ` ${fmtDur(now - cur.since)}` : ""));
      // A transcribe with whisper's own pointer ([[whisper-progress-any-caller]]):
      // seconds of the message decoded against its length — k/n in seconds. Once
      // whisper has returned, the handler's tail (Haiku cleanup, the room) keeps
      // the act `on`: the bar stays FULL and the note says what is left.
      if (cur.post === "cleanup") bits.push("transcribed · cleaning up");
      // A spoken answer whose render has answered: the bar is full, and what is left
      // is the audio reaching the room.
      else if (cur.post === "posting") bits.push("rendered · posting");
      // whisper counts SECONDS of the message; a `speak` station counts its render's
      // PIECES — the engine's own k of n, read as the card's lane beside it reads them.
      else if (cur.k != null && cur.n > 0) {
        bits.push(cur.name === "transcribe" ? `${fmtDur(cur.k)} of ${fmtDur(cur.n)}`
          : `${cur.k}/${cur.n}`);
      }
    } else if (cur?.st === "wait" && "card_wait" in cur) {
      bits.push(cardWait(cur.since, cur.card_wait, now));    // whisper has the message
    } else if (cur?.st === "wait") {
      bits.push(`queued${cur.since != null ? ` ${fmtDur(now - cur.since)}` : ""}`);
      // The gate holds Claude work and never a render: the morning briefing is a
      // claude-lane job, but its `speak` station queues at the speech portal.
      if (j.lane === "claude" && cur.name !== "speak") bits.push(...gateNote(d.obsidianai?.gate, now));
    }
    // A station done not as it should says why while the strip walks: a rewrite that failed,
    // so the answer is read as written ([[hub-oai-listening-stage]]).
    for (const a of j.acts ?? []) if (a.st === "done" && a.warn) bits.push(a.warn);
    // Same parked/queued split as the recording strip, and it is the shared one now:
    // a message between its transcribe and its reply has walked, and keeps its shape
    // while it waits. ⭐ laneCls also reds a lane whose act FAILED, which this builder
    // never did — an obsidianai job that died drew as an ordinary lane.
    strips.push({ key: `oai-${j.key}`, host: "msa2", cls: laneCls(j.acts),
      label: `oai · ${who.slice(0, 26)}`,
      // Still no fills for the Claude stages — no denominator exists, so actFill
      // returns nothing and they orbit. A transcribe act carries k/n when whisper
      // reported the message ([[whisper-progress-any-caller]]), a speak act when the
      // engine has counted its render's pieces: counted work, both fill.
      cells: actCells(j.acts, now),
      note: bits.join(" · ") });
  }

  // -- a whisper job NOBODY claims ([[whisper-progress-any-caller]], Daniel:
  // "transcription of ANY kind in whisper -> show progress"): a recording session
  // claims its track (recording-stats), obsidianai its voice message (hoststats), and
  // hoststats stamps `claimed_by` so those draw exactly once. Anything else — a
  // hand-submitted file, a client not yet taught to the wall — still deserves a lane:
  // one station, whisper's own fraction. The key is the WORK (file + start), so a
  // second job with the same filename is a new lane, not a reused one.
  // ⭐ Its lap is whisper's LAST job, and only when hoststats has said it was nobody's
  // ([[recording-finished-work]]). whisper says how a job ended and not whose it was, so
  // the collector asks the records that cover the job's own start to finish
  // (hoststats.claim_last) and stamps the answer: `claimed_by` names an owner, whose own
  // strip shows the ending; `unread` means it could not tell, and a lane nobody could
  // attribute is not drawn. The key must be THERE and null — a feed from before this
  // change carries no `claimed_by` at all, and drawing on its absence would lap every
  // voice note a second time, which is the misfire this lane was held back for.
  const wj = d.whisper?.job;
  if (wj && !wj.claimed_by) {
    // Seconds decoded of seconds of audio: counted work, so the contract carries it
    // as k/n and actFill does the rest. A job WAITING for the card has not begun — the
    // station waits and the lane reads queued, not "transcribing" for as long as it waits.
    const waiting = !!wj.waiting_for_card;
    const known = !waiting && wj.duration_s > 0;
    const acts = [{ name: "transcribe", st: waiting ? "wait" : "on",
                    k: known ? wj.processed_s ?? 0 : null,
                    n: known ? wj.duration_s : null }];
    const began = wj.running_since ?? wj.started;
    strips.push({ key: `whisper-${wj.file}-${wj.started ?? 0}`, host: "msa2",
      cls: laneCls(acts),
      label: `whisper · ${String(wj.file ?? "?").slice(0, 26)}`, cells: actCells(acts, now),
      note: waiting ? cardWait(wj.waiting_since, wj.card_queue_ahead, now)
        : known ? `${fmtDur(wj.processed_s ?? 0)} of ${fmtDur(wj.duration_s)}`
          : `transcribing${began != null ? ` ${fmtDur(now - began)}` : ""}` });
  }
  const wl = d.whisper?.last;
  if (wl && wl.finished != null && "claimed_by" in wl && wl.claimed_by == null && !wl.unread) {
    // Under the key its walk had (file + start), so the lane completes in place. whisper
    // keeps ONE last job: a second hand-run job that ends inside these three minutes
    // takes the first one's place here.
    const acts = [{ name: "transcribe", st: wl.ok ? "done" : "bad" }];
    const lap = lapOf(wl.finished, acts, null, lapAt);
    if (lap) {
      strips.push({ key: `whisper-${wl.file}-${wl.started ?? 0}`, host: "msa2",
        label: `whisper · ${String(wl.file ?? "?").slice(0, 26)}`,
        cells: actCells(acts, now), ...lap });
    }
  }

  // -- the landing strip: estate · soak — the delivery tail of the
  // sha the estate is swallowing. Pull and apply are sub-poll events on the
  // poke lane (Daniel: "they are instant to our watcher"), so `estate` is
  // BINARY: lit when this box runs the sha, pulsing in the short gap, red on
  // quarantine — and a genuinely overdue pull warns in words, never a crawl
  // toward an invented denominator.
  // The settle clock is the wall's own: soak runs DEFAULT_SOAK_S from the first
  // poll that saw the sha applied (mem.seen), never from the merge.
  let soak = null;
  let landingLabel = null;
  if (hostCurrent && !dep.quarantined && !applying
      && settleAge != null && settleAge < DEFAULT_SOAK_S) {
    // A known deadline, which is the contract's third fill rule — so the soak states
    // its two moments and actFill glides it, rather than computing a fraction of its
    // own. The wall is the producer here: the clock starts at the first poll that saw
    // the sha applied, never at the merge.
    soak = { since: mem.seen[applied], eta: mem.seen[applied] + DEFAULT_SOAK_S,
      note: `soak ${Math.floor(settleAge / 60)} / ${DEFAULT_SOAK_S / 60} min` };
    landingLabel = `${shortSha(applied) ?? "?"} · landed`;
  }
  const behindLong = behindPull && mem.behindAt != null
    && now - mem.behindAt > PULL_OVERDUE_S;
  if (dep.quarantined || applying || behindPull || soak) {
    const estate = dep.quarantined ? { name: "estate", st: "bad" }
      : soak ? { name: "estate", st: "done" }
      : { name: "estate", st: "on" };
    const soakAct = !soak ? { name: "soak", st: "wait" }
      : { name: "soak", st: "on", since: soak.since, eta: soak.eta };
    strips.push({ key: "landing", host: "estate",
      cls: dep.quarantined ? "bad" : behindLong ? "warn" : "",
      label: dep.quarantined
        ? `${shortSha(dep.quarantined) ?? "?"} · quarantined`
        : landingLabel ?? `${shortSha(deploySha ?? applied) ?? "?"} · landing`,
      // No `gate` station ([[hub-finished-lap]], Daniel 2026-09-29: "cut the first
      // station as its a duplicate"): the gate's own lane holds its ✓ lap above it.
      cells: actCells([estate, soakAct], now),
      note: dep.quarantined ? "journalctl deploy-apply"
        : soak ? soak.note
        : applying ? "applying"
        : behindLong ? `pull overdue · fallback ${nextPull ? fmtT(nextPull) : "?"}`
        : "pull due (poke)" });
  }

  const warm = !strips.length
    && settleAge != null && settleAge < LANDED_WARM_S;
  const mode = strips.length ? "live" : warm ? "landed" : "hidden";
  const landedLine = mode === "landed"
    ? `landed ${fmtT(mem.seen[applied] ?? now)} · ${shortSha(applied) ?? "?"}`
    : "";

  const exceptions = exceptionRows(d, rows, forge);

  return { mode, strips, landedLine, exceptions, forge, inStepMain, nextPull };
}

// Everything that is only true when something is wrong, worst first — the cap below
// keeps the head of this list, so the order IS the priority. A quarantined sha is
// NOT here (the apply station gone red), and neither is a red gate (the gate strip).
function exceptionRows(d, rows, forgeRow) {
  const out = [];
  const dep = d.deploy ?? {};
  // Only failed builds: a green one is the resting state and shows nothing, a
  // running one is already on the zone's pipes, and a CANCELED one is a human
  // (or auto-cancel) changing their mind — parse_gate's own judgment. Sessions
  // (web/trigger) are not builds. The delivery row's red gate is the gate strip.
  for (const p of rows ?? []) {
    if (p.degraded) {
      out.push({ label: p === forgeRow ? "forge" : "builds",
        value: `${p.project} unreadable`, cls: "warn",
        note: String(p.degraded).slice(0, 22) });
      continue;
    }
    if (p === forgeRow) continue;
    const last = p.last;
    if (last && !["success", "manual", "canceled"].includes(last.status)
        && !["web", "trigger"].includes(last.source)) {
      out.push({ label: "builds", cls: "bad",
        value: `${p.project} #${last.iid} ${last.status}`,
        note: last.at ? agoStr(new Date(last.at * 1000).toISOString()) : "" });
    }
  }
  // [[hub-fleet-convergence]] — one row per out-of-step fleet host, gone on
  // converge. nas/kopia only: msa2's own walk is the landing strip (one fact, one
  // instrument). Staged-at-target counts as converged (ADR-0021 — the reboot row
  // carries the debt), a sleeping kopia is not out of step, and an unknown side
  // (no deploy target, no applied sha) shows nothing rather than a false row.
  // A quarantined host jumps the whole list — tidiness never outranks bad.
  const target = forgeRow?.deploy_sha ?? null;
  for (const [host, f] of Object.entries(d.fleet ?? {})) {
    if (f?.quarantined) {
      out.unshift({ label: host, cls: "bad",
        value: `${shortSha(f.quarantined) ?? "?"} quarantined`,
        note: "journalctl deploy-apply" });
      continue;
    }
    if (f?.staged) {
      const h = f.staged_since ? Math.floor(mins(f.staged_since) / 60) : null;
      out.push({ label: "reboot", value: `${host} staged for reboot`,
        cls: h != null && h >= 24 ? "bad" : "warn", note: h != null ? `${h} h` : "" });
    }
    if (!f?.live || !target || !f.applied) continue;
    if (f.applied !== target && f.staged !== target) {
      out.push({ label: host, value: `${shortSha(f.applied) ?? "?"} → ${shortSha(target)}`,
        note: "converging" });
    }
  }
  if (dep.staged) {
    // ADR-0021 reboot debt: deliberately NOT a failure (deploy_<host> stays green),
    // so it needs its own aging signal — red once it is a day old.
    const h = dep.staged_since ? Math.floor(mins(dep.staged_since) / 60) : null;
    out.push({ label: "reboot", value: "staged for reboot",
      cls: h != null && h >= 24 ? "bad" : "warn", note: h != null ? `${h} h` : "" });
  }
  // hoststats' own degraded notes, last: the replacement signal for the drawer
  // that used to grey — a dead ci-stats collector ("ci stats stale") now NAMES
  // itself on the wall instead of quietly emptying the zone.
  // ⭐ Except while the press has the services off. Then these are its own doing — 13 rows on
  // 2026-08-30, nine for recordings alone, each cut at 34 characters where the difference
  // starts — under a heading that says "wrong, and nobody is on it". One row, by source, with
  // the same re-caption as the spine's verdict and for exactly as long: while a part in
  // flight stands at a station that says it keeps the services off (`pressOff`).
  const notes = (d.degraded ?? []).map(String);
  const off = notes.length ? pressOff(d.press) : null;
  if (off) {
    const by = new Map();
    for (const n of notes) {
      const src = n.split(":")[0].trim();
      by.set(src, (by.get(src) ?? 0) + 1);
    }
    out.push({ key: "feeds|press", label: "feeds",
      value: `${notes.length} down · expected — the press: ${off.say ?? off.name}`,
      note: [...by].sort((x, y) => y[1] - x[1]).map(([src, c]) => `${src} ${c}`).join(" · ") });
  } else {
    for (const noteStr of notes) {
      out.push({ label: "feeds", value: noteStr.slice(0, 34), cls: "warn" });
    }
  }
  return out;
}

// ⭐ Re-anchor, then GLIDE (Daniel 2026-08-04: a bar that only moves on the
// poll "is not moving but polling" — no speed to read). Each load is set to
// NOW's truth instantly, then where the model names an endpoint (`eta`) CSS
// carries it to its cap arriving exactly when the clock does — the minute
// bar's own set → reflow → transition trick, re-anchored every poll so a
// reshaped denominator just snaps and glides again. Inline transitions bypass
// the house motion media query, so the viewer's choice is honoured in JS.
// How far a bar may be from the payload's truth and still be treated as DRIFT rather
// than a reshape. Above this the denominator changed or the job restarted, and a snap
// is the honest answer.
const CATCHUP_MAX = 9;
// ⭐ The slowest thing on the wall, on purpose. A determinate reading — a transcribe
// with real track progress, a stage with an honest numerator — is the one place where
// a long travel is unambiguously better than a fast one: the number it is heading at
// is already correct in the DOM, so only the paint is behind, and a reading that
// crawls to its value is legible in a way one that jumps is not. Daniel, 2026-08-23:
// *"these can get the slowest animations of the whole bunch. The animation can catch
// up to the true state with a duration of 3s."*
const ARC_CATCHUP_S = 3;

function renderedPct(el) {
  const w = parseFloat(getComputedStyle(el).width) || 0;
  const p = parseFloat(getComputedStyle(el.parentElement).width) || 1;
  return (100 * w) / p;
}

function setLoad(f, seg, glide, nowS) {
  const st = seg.st;
  // Active with no honest numerator ("active, progress unknown"): the CSS sweep
  // owns this bar (.cistage.on.indet), so no inline width may be left behind —
  // it would override the sweep AND the reduced-motion fallback.
  if (st === "on" && seg.fill == null) {
    f.style.transition = "none";
    f.style.width = "";
    return;
  }
  const live = st === "on" || st === "wait";
  const truth = st === "done" || st === "bad" || st === "ok" ? 100
    : live ? Math.max(0, Math.min(100, seg.fill ?? 0)) : 0;

  // ⭐ A cell reaching its terminal state used to TELEPORT: `done` hard-set 100%
  // with transition:none, so a stage sitting at 47% jumped the rest of the way in
  // one frame and the next cell lit at the same instant. That pop from one segment
  // to the next is the second half of Daniel's "ick" (2026-08-23). Let the last of
  // the bar walk home instead — it is the same fact, arriving as a movement.
  //
  // Idempotent by construction: once the inline width IS the terminal width every
  // later render returns here immediately, so the 1 Hz view clock can neither
  // restart the finish nor cut it off half way. Only a bar that was genuinely
  // MID-RUN gets the walk; a cell that was already full, or one whose stage never
  // started, still lands instantly — there is nothing to travel.
  // ⭐ The duration is PROPORTIONAL TO THE DISTANCE, and a fixed one is why the
  // first attempt at this still read as "instant catch-up" (Daniel, 2026-08-23).
  // 340 ms is right for a cell closing its last few percent and violent for one
  // closing eighty — and eighty is the common case, not the rare one: these cells
  // cap at 95 against a MEDIAN, and half the gate's stages have a median shorter
  // than the 5 s poll, so a stage is routinely sampled once at 14% and is `done`
  // by the next frame. Same rate either way; a long move simply takes longer.
  if (!live) {
    const target = `${truth}%`;
    if (f.style.width === target) return;
    const wasRunning = f.dataset.live === "1";
    f.dataset.live = "";
    if (glide && wasRunning && truth === 100) {
      const dist = Math.max(0, 100 - renderedPct(f));
      f.style.transition = `width ${Math.round(Math.min(520, 150 + dist * 4.4))}ms var(--out)`;
    } else {
      f.style.transition = "none";
    }
    f.style.width = target;
    return;
  }

  // ⭐ Re-anchor from where the EYE last saw it, not from the payload. Hard-setting the
  // bar to truth on every render is a snap-then-glide — twelve times a minute at the
  // 5 s poll, and once a second now that the view clock re-renders — and that snap is
  // most of what reads as "jumpy" from the sofa. Within CATCHUP_MAX the bar stays where
  // it is drawn and the transition is merely re-aimed, so it WALKS to the new value.
  // Backwards drift is held rather than followed: progress that reverses a percent
  // because two polls disagree is stutter, not information. A gap too large to be drift
  // still snaps — that is a real reshape and pretending otherwise would be the lie.
  // ⭐ Same change as setArc's, and for the same reason: the bar TRAVELS rather than
  // snapping. Only a small BACKWARD move is held (two polls disagreeing is stutter, not
  // information); everything else walks from wherever the bar is actually drawn.
  const shown = live ? renderedPct(f) : truth;
  const was = live && f.dataset.live === "1";
  const backward = truth < shown;
  const start = was ? (backward && shown - truth <= CATCHUP_MAX ? truth : shown) : truth;

  f.style.transition = "none";
  f.style.width = `${start}%`;
  f.dataset.live = live ? "1" : "";
  const cap = seg.cap ?? 100;
  const to = glide && live && seg.eta > nowS && cap > truth ? cap : truth;
  if (was && glide && live && to !== start) {
    void f.offsetWidth;
    // Floored at ARC_CATCHUP_S so a late chunk never sprints to catch up — arriving a
    // little after the eta is the trade, and it is the one Daniel asked for.
    const secs = Math.max(ARC_CATCHUP_S, Math.round(seg.eta - nowS) || 0);
    f.style.transition = `width ${secs}s linear`;
    f.style.width = `${to}%`;
  }
}

// ── the status node ───────────────────────────────────────────────────────────
// The object that replaced every stage cell on 2026-08-23 ([[hub-status-node]]):
// a ring that fills and then STOPS BEING A RING. Seven states, one setter, and every
// station on the page draws through it — CI stages, press stations, converging Pis.
//
//   todo  engraved: the station exists and has not started
//   wait  queued: dashed, and nothing moves. Waiting is a fact, not activity
//   run   working — with a fraction the arc walks to it, with none it orbits
//   ok    done: the arc closes, a disc blooms, a tick strokes itself in
//   warn  done, not as it should: the same tick in the warn register — an act that is
//         `done` and carries `warn` (ADR-0081's amendment of 2026-12-01)
//   bad   failed: the same shape in the alarm register, plus one shock ring
//   skip  no-opped, and NOT done
//
// The look of each state lives in app.css §the status node; the 44-unit viewBox is
// internal and the drawn SIZE is CSS's (`--d`), so one component serves a ten-wide
// press walk and a 5-wide CI lane without a second copy.
const SVGNS = "http://www.w3.org/2000/svg";

function makeNode() {
  const el = document.createElement("span");
  el.className = "node";
  const svg = document.createElementNS(SVGNS, "svg");
  svg.setAttribute("viewBox", "0 0 44 44");
  svg.setAttribute("aria-hidden", "true");
  // innerHTML on an SVG element parses in the SVG namespace, so this needs no
  // createElementNS per part. No style="" anywhere: the pod sends
  // `style-src 'self'`, which drops parsed inline styles outright (#769).
  svg.innerHTML =
      '<circle class="n-well" cx="22" cy="22" r="15.5"/>'
    + '<path class="n-slash" d="M15.5 28.5 L28.5 15.5"/>'
    + '<circle class="n-arc" cx="22" cy="22" r="15.5" pathLength="100"/>'
    + '<circle class="n-shock" cx="22" cy="22" r="15.5"/>'
    + '<circle class="n-disc" cx="22" cy="22" r="16.8"/>'
    + '<path class="n-glyph n-tick" d="M15 22.6 L19.8 27.4 L29.4 16.9"/>'
    + '<path class="n-glyph n-x1" d="M16.6 16.6 L27.4 27.4"/>'
    + '<path class="n-glyph n-x2" d="M27.4 16.6 L16.6 27.4"/>';
  el.appendChild(svg);
  el.dataset.st = "todo";
  return el;
}

// The model's station words in the node's vocabulary. ⭐ `done` and `ok` resolve to
// the SAME mark: a completed stage is a completed stage, and the distinction those
// two words used to carry (a grey full cell inside a running pipeline, a green one
// once the lap finished) was a property of BARS — a full grey bar had to mean
// something other than a full green one. A tick does not, and the lane itself
// already recedes when its walk is over (`.wrow.done`).
const NODE_ST = { on: "run", done: "ok", ok: "ok", bad: "bad",
                  skip: "skip", wait: "wait", rest: "wait", todo: "todo" };
const nodeState = (st) => NODE_ST[st] ?? "todo";
// Has the walk ARRIVED here? — which is what decides whether the link feeding this
// station is drawn, and it is deliberately not "did it succeed": the link is
// traversal, the node is the verdict.
const reached = (ns) => ns !== "todo" && ns !== "wait";

// ⭐ The ONE way a node changes state, and the early return is the point: the view
// clock re-renders this page once a second, so a resolve gesture keyed on anything
// but a real change would bloom sixty times a minute. "No animation without a
// cause", in code rather than in a comment.
function setNode(el, st) {
  if (el.dataset.st !== st) el.dataset.st = st;
}

// ── the rail: one link per station ────────────────────────────────────────────
// The segment from the PREVIOUS station's centre to this one's. app.css §the rail
// carries the argument for one SVG per link rather than one polyline behind the
// row; the short version is that this shape needs no measurement at all, because
// `preserveAspectRatio="none"` lets the box be any width and a straight line stays
// straight under an affine transform.
//
// A FLAT link is scale-free — h=2, y=1 works at every node size, so a CI lane and the
// press band need no geometry constant at all. The band's walk had a profile, a valley,
// until 2026-11-15, and passed real numbers then; a walk that has one again would.
function makeLink(h, y1, y2) {
  const s = document.createElementNS(SVGNS, "svg");
  s.setAttribute("class", "rlink");
  s.setAttribute("preserveAspectRatio", "none");
  s.setAttribute("aria-hidden", "true");
  s.innerHTML = '<line class="rl-base" x1="0" x2="100" pathLength="1"/>'
              + '<line class="rl-done" x1="0" x2="100" pathLength="1"/>';
  aimLink(s, h, y1, y2);
  return s;
}
function aimLink(s, h, y1, y2) {
  const sig = `${h}|${y1}|${y2}`;
  if (s.dataset.aim === sig) return;
  s.dataset.aim = sig;
  s.setAttribute("viewBox", `0 0 100 ${h}`);
  for (const l of s.children) {
    l.setAttribute("y1", String(y1));
    l.setAttribute("y2", String(y2));
  }
}

// ── the arc: setLoad's law, on a circumference ────────────────────────────────
// `pathLength="100"` makes the dash offset a PERCENTAGE, so everything below works
// in the same numbers setLoad works in and the two devices stay comparable.
// Re-anchor from where the eye last saw the arc and then glide — never
// snap-then-glide on every poll, which is most of what read as jumpy from the sofa.
// ⭐ A RUNNING arc never closes, and this is the ring law surviving contact with a
// real fraction. Some numerators legitimately reach 100 before their station ends —
// a recording act whose quiescence deadline has passed is done and waiting to be
// collected — and drawn faithfully that is a closed grey ring on a station that has
// not resolved: the one shape this panel reserves for saturation, and the shape the
// tick is supposed to earn. Four percent of arc is the whole cost, and what it buys
// is that a closed ring means exactly one thing.
const RUN_ARC_MAX = 96;

function arcPct(a) {
  const v = parseFloat(getComputedStyle(a).strokeDashoffset);
  return Number.isFinite(v) ? 100 - v : 0;
}

function setArc(node, seg, glide, nowS) {
  const a = node.querySelector(".n-arc");
  if (node.dataset.st !== "run") {
    // Resolved, skipped or not yet started: the stylesheet owns the arc. Clearing
    // the inline offset rather than setting a terminal one is what lets the resolve
    // transition start from wherever the arc had actually got to — the node's
    // version of the bar finish Daniel asked for on 2026-08-23.
    a.style.transition = "";
    a.style.strokeDashoffset = "";
    a.dataset.live = "";
    return;
  }
  if (seg?.fill == null) {                 // working, no honest numerator: it orbits
    node.setAttribute("data-indet", "");
    a.style.transition = "";
    a.style.strokeDashoffset = "";
    a.dataset.live = "";
    return;
  }
  node.removeAttribute("data-indet");
  const truth = Math.max(0, Math.min(RUN_ARC_MAX, seg.fill));
  const shown = arcPct(a);
  const live = a.dataset.live === "1";
  // ⭐ THE ARC ALWAYS TRAVELS. It used to re-anchor only within CATCHUP_MAX and hard-set
  // anything larger with `transition: none` — and a transcribe job reports in chunks far
  // bigger than nine points, so the circle snapped on nearly every poll. Daniel saw it:
  // *"'Transcribes' circles jump on update, dont animate smoothly. Those CI tiles that
  // actually show progress rather than 'just' a circle spinner - these can get the
  // slowest animations of the whole bunch. The animation can catch up to the true state
  // with a duration of 3s."*
  //
  // So there is no snap branch left. The arc departs from wherever it is actually drawn
  // and walks to the freshest target, and the only thing CATCHUP_MAX still decides is
  // whether a BACKWARD move is followed: progress that reverses a point because two
  // polls disagree is stutter, not information, so small reversals are held. A large
  // reversal is a real reshape and is walked, backwards, like anything else.
  const backward = truth < shown;
  const start = live ? (backward && shown - truth <= CATCHUP_MAX ? truth : shown) : truth;
  a.style.transition = "none";
  a.style.strokeDashoffset = String(100 - (live ? start : truth));
  a.dataset.live = "1";
  const cap = Math.min(RUN_ARC_MAX, seg.cap ?? 100);
  // Predict past the last reported value when there is an eta to predict toward,
  // otherwise simply arrive at the truth.
  const to = glide && seg.eta > nowS && cap > truth ? cap : truth;
  if (live && glide && to !== start) {
    void node.offsetWidth;
    // ⭐ At least ARC_CATCHUP_S, however near the deadline. The old duration was
    // `eta - now` alone, which made a late-arriving chunk sprint to catch up — the
    // opposite of what a progress reading should do. Arriving a little late is the
    // trade Daniel asked for explicitly.
    const secs = Math.max(ARC_CATCHUP_S, Math.round(seg.eta - nowS) || 0);
    a.style.transition = `stroke-dashoffset ${secs}s linear`;
    a.style.strokeDashoffset = String(100 - to);
  }
}


// The cleanup rows (ADR-0079): estate-gc's per-host receipts, relayed through
// /api/host's `gc`. Three FIXED slots (the storage ring's precedent): a host
// with no receipt says "no run yet" instead of vanishing — on day one that is
// all three, and the first Monday is what fills the column. States in the
// order a three-metre reader needs them: held (red, the receipt's own reason —
// the collector refused and said why), overdue (red — a weekly clock more than
// a day late means the timer or the unit died; the receipt's age is the rot
// detector), ok (space back + when + what went). A dry-run receipt says so
// rather than pretending space moved.
// weekly cadence + a day of slack — the gc_* rows' 200h leash in
// control/watchpi/gatus/config.yaml is this number's twin: one decision,
// two files, move them together.
const GC_OVERDUE_S = 8 * 86400;

// How long "we have not updated in a while" takes to become visible, then loud.
// Daniel's numbers, 2026-08-23. Display-only: no pager reads these — days behind is
// the accepted state (ADR-0073), so this is the wall saying how many, not an alarm.
const UPDATE_WARN_S = 7 * 86400;
const UPDATE_BAD_S = 14 * 86400;

// ── the update chip, and the press's menu ──────────────────────────────────
// ⭐ THE ESTATE'S ONE STANDING CONTROL LIVES IN THE SHELF (Daniel, 2026-08-23), on the tile
// that carries the press's state — fact and action are one thing, and the shelf never hides.
// Until 2026-11-15 two taps on the tile started the old press. The rebuilt press is three
// parts (ADR-0102), so ONE tap opens a menu with a row per part, and two taps on a row
// start that part: the first arms the row for five seconds and says so (Daniel, 2026-11-14
// and 2026-11-15, [[pi-consolidation]] #35 and #36). The menu is on every hub seat.
//
// `updateBase` is what the last host poll computed for the tile, and one painter draws it.
let updateBase = null;

function paintUpdateChip() {
  if (updateBase != null) shelfSet("update", updateBase);
}

// ── the chip: where the press stands ────────────────────────────────────────
// ⭐ BETWEEN THE PARTS THE CHIP SAYS WHERE THE PRESS STANDS (Daniel, 2026-11-15, [[pi-consolidation]]
// #36; ADR-0102's amendment of that day), and every word of it is the entry's — `d.press`,
// which the press's parts write (hosts/msa2/press/feed.py): what is prepared, what is staged,
// a hold, the part in flight, when the estate last went live on an update. One line while
// the state costs nothing. Yellow while an update is staged, which keeps `main` closed. Red,
// grown in place, while the press is held: the box, the reason and the way to lift it.
//
// ⭐ The AGE is still the reading once it is old (Daniel, 2026-08-23: yellow after 7 days
// without an update, red after 14). That hue is the one rule here that is the page's own —
// and the red waits until the rebuilt press has taken an update live once, which the entry
// says by naming the run that went live (`stands.live.run`): until then no press can run, by
// his own rule, and a red tile would be the wall alarming at a decision (2026-11-15, *"7.
// sure. not important."*). Nothing pages on this; Gatus and ntfy own paging.
//
// ⭐ An entry that is missing, or that says it could not read what it is made from, is NOT
// "nothing to say": the tile says it was not read, in the warn hue, and still opens the menu,
// which says why.
//
// The note says `tap for the menu` in every state but the held one, whose two lines are the
// reason and the command: hue is severity on this panel, so the words are the tile's only
// way to say that it is a control. They come FIRST in the note, ahead of whatever else it
// says: a neighbour that turns red grows to three tiles' width and squeezes this one from
// 289 px to 219, and what is cut then is the note's end (measured 2026-11-15; `check.py`'s
// `chipsqueezed`).
const PRESS_HINT = "tap for the menu";

// Where a run in flight is, in the tile's few words: the part's own headline where it gives
// one — boxes that work side by side are counted there — or the name of the station it
// stands at.
function pressAt(run) {
  if (run.headline) return String(run.headline);
  const acts = Array.isArray(run.acts) ? run.acts : [];
  const at = acts.find((a) => a.id === run.point) ?? acts.find((a) => a.st === "on");
  return at?.name ?? run.point ?? "starting";
}

// ⭐ WHAT A PREPARED UPDATE MOVES, AS THE WALL SAYS IT (Daniel, 2026-11-16, [[pi-consolidation]]
// #34): one count, the press's own — `stands.prepared.moves`, every flake input and every pin
// together, each once — with the pins a rule held where they stand counted beside it
// (`held`). The page forms the words and judges nothing: a count the entry does not carry —
// an update prepared before runs counted — is said as neither a number nor "nothing", and the
// tile then says only that an update is prepared.
//
// ⭐ AN UPDATE A HAND HOLDS IS NOT A MORNING WITH NOTHING NEW (Daniel, 2026-11-21,
// [[pi-consolidation]] #44). A line of the press's roster can hold the whole update back
// (hosts/msa2/press/roster.nix, `holds.update`): part 1 then prepares one that moves nothing
// while everything waits behind it. The entry says so by carrying the hand's reason
// (`stands.prepared.by_hand`), and the wall says `held by hand` where it would say `nothing
// to move`, which would be the wall telling of waiting updates that there are none. No hue
// goes with it: a hold is a decision, and the tile's age is what turns it yellow.
function pressByHand(prepared) {
  return typeof prepared?.by_hand === "string" && prepared.by_hand !== "";
}

function pressMoves(prepared) {
  if (pressByHand(prepared)) return "held by hand";
  const n = prepared?.moves;
  if (!Number.isInteger(n) || n < 0) return null;
  return n === 0 ? "nothing to move" : n === 1 ? "1 move" : `${n} moves`;
}

// The menu's line has room for both counts: ` · 12 moves, 4 held`. A hold is said only where
// there is one, and never without the count it stands beside.
function pressCounts(prepared) {
  if (pressByHand(prepared)) return " · moves nothing, held by hand";
  const moves = pressMoves(prepared);
  if (moves == null) return "";
  const held = Number.isInteger(prepared.held) && prepared.held > 0 ? `, ${prepared.held} held` : "";
  return ` · ${moves}${held}`;
}

function pressChip(P) {
  const tile = { name: "update everything", tap: true };
  if (P == null || P.unread) {
    return { ...tile, val: "not read", note: PRESS_HINT, cls: "warn" };
  }
  const s = P.stands ?? {};
  const run = P.run;
  if (s.hold) {
    return { ...tile, age: agoStr(s.hold.at), val: `held · ${s.hold.box ?? "?"}`,
             note: [s.hold.why, s.hold.lift ? `to lift, on msa2: ${s.hold.lift}` : null]
               .filter(Boolean).join(" · "),
             cls: "bad" };
  }
  if (run?.outcome === "running") {
    return { ...tile, age: agoStr(run.started), val: `part ${run.part} · ${pressAt(run)}`,
             note: PRESS_HINT, cls: "" };
  }
  if (s.staged) {
    return { ...tile, age: agoStr(s.staged.at), val: "staged",
             note: `${PRESS_HINT} · main closed`, cls: "warn" };
  }
  const liveAge = s.live?.at ? ageSeconds(s.live.at) : null;
  const cls = liveAge == null ? "warn"
    : liveAge >= UPDATE_BAD_S && s.live.run ? "bad"
    : liveAge >= UPDATE_WARN_S ? "warn" : "";
  const prepared = s.prepared;
  const what = !prepared ? "none prepared"
    : s.live?.run && prepared.run === s.live.run ? "up to date"
    : pressMoves(prepared) ?? "prepared";
  // ⭐ THE BIG READING EXPLAINS THE HUE. Once the tile has aged, the age becomes the reading
  // and what is prepared steps down into the note; the age chip stands down rather than say
  // the same thing twice. A tile that said "prepared" in yellow would be hue and text
  // disagreeing on a panel where hue IS severity.
  if (cls) {
    return { ...tile, age: "",
             val: liveAge == null ? "never" : agoStr(s.live.at).replace(" ago", ""),
             note: `${PRESS_HINT} · ${what}`, cls };
  }
  // When the update was prepared is the menu's to say, one tap away: at rest the tile says
  // that one is, and how long ago the estate last took one.
  return { ...tile, age: agoStr(s.live.at), val: what, note: PRESS_HINT, cls: "" };
}

// ── the menu: one row per part ──────────────────────────────────────────────
// ⭐ THE PAGE JUDGES NOTHING HERE. Every word on a row is the press's own: `d.press` is the
// entry its parts write (hosts/msa2/press/feed.py), relayed whole by hoststats — whether a
// part would start, why not, what it would act on, when it last ran and how that ended. A
// second tap asks the part itself, through the hub's one route, and what comes back —
// started, or the part's own reason — is shown on the row that was tapped. The reason a row
// shows BEFORE a tap and the answer AFTER it come from the same check (ADR-0102's amendment
// of 2026-11-15), so this file holds no rule about when a part may run.
//
// An entry the feed does not carry is NOT "no press running": the menu says it was not read
// and offers nothing to tap.
const PRESS_PARTS = { 1: "prepare", 2: "stage", 3: "go live" };
const PRESS_ARM_MS = 5000;        // Daniel's five seconds
const PRESS_SAID_MS = 6000;       // how long a tap's answer stays on its row
const PRESS_IDLE_MS = 30_000;     // an untouched menu closes itself, as the off sheet's question does
let pressEntry = null;            // the feed's `press`, as of the last host poll
let pressSheet = null;
let pressArmed = { part: 0, until: 0, update: null };
let pressSaid = null;             // a tap's answer, on its row: { part, state, words, bad, busy, until }
let pressTouched = 0;

// A moment as the wall says it: `today 07:45`, `yesterday 20:31`, `mon 07:45`, `9 nov 00:27`.
// ⭐ ON THE WALL'S CLOCK (`TZ`), like every other time on this page, and never the browser's.
// The wall's own box runs in UTC: the first cut of this asked the browser for its local time,
// which read right on every desk and an hour early on the wall — and a day early there for
// the hour after midnight (read on the wall itself, 2026-11-15, [[pi-consolidation]] #35).
// `check.py` runs the menu in a browser set to a zone far from the wall's for that reason.
function pressWhen(iso, nowMs) {
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return "?";
  const hm = fmtT(t / 1000);
  // Which calendar day a moment falls on, on the wall's clock, as a count of days.
  const day = (ms) => Date.parse(`${wallDay(ms / 1000)}T00:00:00Z`) / 86400000;
  const days = Math.round(day(nowMs) - day(t));
  if (days === 0) return `today ${hm}`;
  if (days === 1) return `yesterday ${hm}`;
  const word = (opts) => new Date(t).toLocaleDateString("en-GB", { ...opts, timeZone: TZ }).toLowerCase();
  if (days > 1 && days < 7) return `${word({ weekday: "short" })} ${hm}`;
  return `${word({ day: "numeric" })} ${word({ month: "short" })} ${hm}`;
}

function pressMenuOpen() {
  return !!pressSheet && !pressSheet.classList.contains("hidden");
}

function paintPressMenu() {
  if (!pressMenuOpen()) return;
  const now = Date.now();
  const P = pressEntry;
  // Plain writes: the menu is a control, and this panel spends motion only on activity.
  const put = (el, text) => { if (el && el.textContent !== text) el.textContent = text; };
  const prepared = P?.stands?.prepared;
  put(pressSheet.querySelector(".pmsub"),
    P == null ? "the press's entry was not read — nothing can be started from here"
    : P.unread ? `not read — ${P.unread}`
    : prepared ? `the update prepared ${pressWhen(prepared.at, now)}${pressCounts(prepared)}`
    : "nothing is prepared");
  if (pressSaid && now >= pressSaid.until) pressSaid = null;
  const armed = now < pressArmed.until ? pressArmed.part : 0;
  for (const row of pressSheet.querySelectorAll(".pmrow")) {
    const n = Number(row.dataset.part);
    const part = (P?.parts ?? []).find((x) => x?.part === n) ?? null;
    const live = part?.live === true;
    const said = pressSaid?.part === n ? pressSaid : null;
    const isArmed = armed === n && live && !said;
    row.className = `pmrow ${live ? "live" : "off"}${isArmed ? " armed" : ""}${said?.bad ? " bad" : ""}`;
    // A row that would not start takes no tap, and neither does one whose start is being asked.
    row.disabled = !live || !!said?.busy;
    put(row.querySelector(".pmname"), PRESS_PARTS[n]);
    put(row.querySelector(".pmdoes"), part?.does ?? "");
    put(row.querySelector(".pmacts"),
      said?.words ?? (part == null ? "not read" : live ? (part.acts_on ?? "") : (part.why ?? "not now")));
    put(row.querySelector(".pmlast"), part?.last?.at
      ? `last ran ${pressWhen(part.last.at, now)} · ${part.last.outcome ?? "?"}`
      : part == null ? "" : "has not run yet");
    put(row.querySelector(".pmstate"),
      said?.state ?? (isArmed ? `tap again to start part ${n}` : live ? "ready · tap twice" : "not now"));
  }
}

// The second tap: ask the part. 202 is a start; 409 is the part's own no, in its own words;
// anything else is a start that could not be asked, which is a fault and is said as one.
// Part 2 is started on the update its row showed when the first tap armed it (Daniel,
// 2026-11-15): that run's name goes with the start, so a run of part 1 between the look and
// the tap cannot change what is staged — the part takes that update or refuses it.
const PRESS_RUN = /^[0-9]{8}T[0-9]{6}Z$/;
async function startPart(n, update) {
  pressArmed = { part: 0, until: 0, update: null };
  if (n === 2 && !PRESS_RUN.test(update ?? "")) {
    pressSaid = { part: n, state: "not started", words: "the row named no update to stage",
                  bad: true, busy: false, until: Date.now() + PRESS_SAID_MS };
    paintPressMenu();
    setTimeout(paintPressMenu, PRESS_SAID_MS + 200);
    return;
  }
  pressSaid = { part: n, state: "starting…", words: null, bad: false, busy: true,
                until: Date.now() + 30_000 };
  paintPressMenu();
  let said;
  try {
    const path = n === 2 ? `/api/press/2/start/${update}` : `/api/press/${n}/start`;
    const r = await fetch(path, { method: "POST", cache: "no-store" });
    const body = await r.json().catch(() => ({}));
    said = r.status === 202
      ? { state: "started ✓", words: "the part takes it from here", bad: false }
      : r.status === 409
        ? { state: "not now", words: String(body.error ?? "it gave no reason").slice(0, 140), bad: false }
        : { state: "not started", bad: true,
            words: String(body.error ?? `the hub answered ${r.status}`).slice(0, 140) };
  } catch {
    said = { state: "unreachable", words: "the hub did not answer", bad: true };
  }
  pressSaid = { part: n, busy: false, until: Date.now() + PRESS_SAID_MS, ...said };
  paintPressMenu();
  setTimeout(paintPressMenu, PRESS_SAID_MS + 200);
}

function touchPressMenu() {
  pressTouched = Date.now();
  setTimeout(() => {
    if (pressMenuOpen() && Date.now() - pressTouched >= PRESS_IDLE_MS) closePressMenu();
  }, PRESS_IDLE_MS + 100);
}

function openPressMenu() {
  if (!pressSheet) {
    pressSheet = document.createElement("div");
    pressSheet.className = "presssheet hidden";
    pressSheet.id = "press-sheet";
    pressSheet.setAttribute("role", "dialog");
    pressSheet.setAttribute("aria-modal", "true");
    pressSheet.setAttribute("aria-labelledby", "press-title");
    pressSheet.innerHTML = '<div class="presscard"><div class="pmhead"><h2 id="press-title">the press</h2>'
      + '<span class="pmsub"></span></div><div class="pmrows">'
      + [1, 2, 3].map((n) => `<button type="button" class="pmrow off" data-part="${n}" disabled>`
        + `<span class="pmnum">${n}</span><span class="pmbody"><b class="pmname"></b>`
        + '<span class="pmdoes"></span><span class="pmacts"></span><span class="pmlast"></span></span>'
        + '<span class="pmstate"></span></button>').join("")
      + '</div><div class="pmfoot"><button type="button" id="press-close">close</button></div></div>';
    document.body.appendChild(pressSheet);
    pressSheet.addEventListener("click", (e) => {
      touchPressMenu();
      if (e.target === pressSheet || e.target.id === "press-close") { closePressMenu(); return; }
      const row = e.target.closest?.(".pmrow");
      if (!row || row.disabled) return;
      const n = Number(row.dataset.part);
      // The entry decides whether a row takes a tap, not the button's own `disabled`: a row
      // the page had failed to disable must still arm nothing and ask nothing.
      const part = (pressEntry?.parts ?? []).find((x) => x?.part === n);
      if (part?.live !== true) return;
      if (pressSaid?.part === n) return;          // its last answer is still on the row
      if (pressArmed.part === n && Date.now() < pressArmed.until) {
        startPart(n, pressArmed.update);
        return;
      }
      // One row is armed at a time: arming another lets the first go. The update the row
      // names now is the one its start will name.
      pressArmed = { part: n, until: Date.now() + PRESS_ARM_MS, update: part.update ?? null };
      paintPressMenu();
      setTimeout(paintPressMenu, PRESS_ARM_MS + 200);
    });
  }
  pressSheet.classList.remove("hidden");
  touchPressMenu();
  paintPressMenu();
}

function closePressMenu() {
  pressArmed = { part: 0, until: 0, update: null };
  pressSheet?.classList.add("hidden");
}

// Delegated, because syncList replaces the tile's node whenever the shelf reflows —
// a listener bound to the element itself would survive exactly until the first
// subsystem went red and the row reordered around it.
function wireUpdatePress() {
  $("shelf").addEventListener("click", (e) => {
    const chip = e.target.closest?.('.chip[data-key="update"]');
    if (chip?.classList.contains("tap")) openPressMenu();
  });
  $("shelf").addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const chip = e.target.closest?.('.chip[data-key="update"]');
    if (!chip?.classList.contains("tap")) return;
    e.preventDefault();          // Space would scroll the column out from under it
    openPressMenu();
  });
  addEventListener("keydown", (e) => { if (e.key === "Escape") closePressMenu(); });
  // A dark wall's touches land on its cover: an armed row under it could not be seen or
  // let go, so the menu closes with the screen (the off sheet's rule, wall.js).
  hubWall.onChange(() => { if (!hubWall.mayAsk()) closePressMenu(); });
}


// --- the storage ring. One ring in the band: the WORST fill of the three pools —
// msa2 root / nas tank / kopia backups — with the caption naming the winner, host
// first, because the pools live on three different machines and "tank is filling
// up" means nothing without knowing that is the nas. tank renders POOL truth
// relayed from nas (nas_pool, written by nas itself — statvfs through the NFS
// pseudo-root sees only the root dataset: the "0 / 5.55T" bug). kopia_box may be
// a cached answer: that disk only changes during the backup window, so last-known
// + age is honest while the box sleeps.
function renderStorage(d) {
  // Fixed slot order, so a missing source stays VISIBLE as `name ?` — the merged
  // ring can only speak for pools it can actually read, and silence is how gaps
  // would hide.
  const slots = { root: null, tank: null, backups: null };

  const r = d.disks?.root;
  if (r?.used_pct != null) {
    slots.root = { pct: r.used_pct,
      abs: `msa2 root · ${gib(r.used_b)} / ${gib(r.total_b)} GB` };
  }

  const np = d.nas_pool;
  if (np?.root) {
    const total = np.root.used_b + np.root.avail_b;
    if (total) slots.tank = { pct: (100 * np.root.used_b) / total,
      abs: `nas tank · ${tib(np.root.used_b)} / ${tib(total)} TB` };
  }

  const kb = d.kopia_box;
  if (kb?.root) {
    const total = kb.root.used_b + kb.root.avail_b;
    if (total) slots.backups = { pct: (100 * kb.root.used_b) / total,
      abs: `kopia backups · ${tib(kb.root.used_b)} / ${tib(total)} TB` };
  }

  const pools = Object.values(slots).filter(Boolean);
  if (pools.length) {
    const worst = pools.reduce((a, b) => (b.pct > a.pct ? b : a));
    setDial("storage", { pct: worst.pct, val: worst.pct.toFixed(0), suf: "%",
      abs: worst.abs, warn: 80, crit: 92 });
  } else {
    setDial("storage", { pct: null, val: "–", abs: "no data yet", warn: 80, crit: 92 });
  }

  // Until 2026-08-04 this line held the full pool roll + dataset breakdown + the
  // asleep note; Daniel reclaimed the room the same evening — the band ring IS the
  // storage instrument. What survives is the FAULT channel: a pool the collector
  // cannot see is named here, hot, because the worst-of ring is only honest about
  // pools it can read. Healthy = no line at all (presence is signal). All-gaps
  // needs no line either — the ring itself reads "no data yet".
  //
  // The /tank NFS canary lives here too since the host-facts line went (the second
  // reclaim, same evening): a frozen mount is a red fault — and the sharper
  // diagnosis, so it REPLACES the tank read gap it inevitably causes rather than
  // doubling it. Only an explicit alive:false is a freeze; an absent probe is not.
  // ⭐ These are FAULTS with nobody on them, so since 2026-08-22 they go to
  // `attention` rather than to a notes line under a card that no longer exists.
  // That is also where they belong by the section's own rule — a pool the collector
  // cannot see means the worst-of ring above is only honest about the pools it CAN
  // read, and nothing else on the panel would say so.
  const frozen = d.tank?.alive === false;
  const gaps = Object.entries(slots).filter(([, p]) => !p).map(([n]) => n)
    .filter((n) => !(frozen && n === "tank"));
  const faults = [];
  if (frozen) {
    faults.push({ label: "storage", value: "tank frozen — nas down?", cls: "bad" });
  }
  if (gaps.length && pools.length) {
    faults.push({ label: "storage", cls: "warn",
      value: `unreadable: ${gaps.join(", ")}`, note: "the ring speaks only for the rest" });
  }
  return faults;
}


// Fetch and render are SEPARATE catches in every poll (hub-wall-render-freeze):
// only a failed fetch is "unreachable"; a throw past it is the page's own and
// says so, instead of borrowing the dead-pod face while the DOM sits frozen.
async function pollHost() {
  let d;
  try {
    d = await getJSON("/api/host");
    markUp("host");
  } catch {
    markStale(["set-msa2"], "host-age", "unreachable");
    markStale(["zone"], "work-age", "unreachable");
    markDown("host");
    return;
  }
  lastHost = d;
  try {
    renderHost(d);
  } catch (err) {
    renderFault(err, [["set-msa2"], "host-age"], [["zone"], "work-age"]);
  }
}

// ⭐ TWO CLOCKS. The data clock is the poll above — 5/30/60 s, demand-gated, and the
// only thing that costs the estate anything. This is the VIEW half: the same payload
// re-rendered every second, so everything derived from time (age chips, `13s of ~11s`,
// a queued strip's elapsed) advances continuously instead of sitting frozen for a poll
// and then jumping. It fetches nothing, so it creates no demand.
//
// Re-rendering at 1 Hz is only safe because setLoad re-anchors from the drawn position:
// before that, every one of these would have been a snap.
let lastHost = null;

function renderHost(d, tick = false) {
  // The band has no keyed list, so nothing else would ever enrol it. Guarded inside
  // arriveArea, so the 1 Hz tick re-calling this is free.
  const band = $("band");
  if (band) arriveArea(band);
  // ~3x the fast lane's ~5s beat, plus the demand gate's wake-up cycle.
  setAge(["set-msa2"], "host-age", d.collected_at, 30);

  // Thermal load reads on its own scale: 30 °C is cold, 85 °C is the ceiling.
  const t = d.temp_c;
  setDial("cpu", { pct: d.cpu_pct ?? null, val: d.cpu_pct != null ? d.cpu_pct.toFixed(0) : "–", suf: "%" });
  setDial("ram", { pct: d.mem?.used_pct ?? null, val: d.mem ? d.mem.used_pct.toFixed(0) : "–", suf: "%",
    abs: d.mem ? `${gib((d.mem.total_kb - d.mem.available_kb) * 1024)} / ${gib(d.mem.total_kb * 1024)} GB` : "" });
  setDial("temp", { pct: t != null ? ((t - 30) / 55) * 100 : null,
    val: t != null ? t.toFixed(0) : "–", suf: "°", abs: t != null ? "of 85 °C" : "" });

  renderPing(d.netlat);

  const storageFaults = renderStorage(d);
  // The heavy lane's own clock (hoststats v4): collected_at stamps every fast
  // tick now, so it can no longer vouch for disk/pool/backup truth — without
  // this check a dead heavy refresh would hide behind a fresh timestamp
  // (the replacement-signal rule; the omada inventory_at precedent).
  const heavyAge = ageSeconds(d.heavy_at);
  const heavyStale = heavyAge == null || heavyAge > 180;
  $("dial-storage").classList.toggle("stale", heavyStale);
  // The model is pure; its clocks ride the mem record, saved back each poll
  // so they survive the ETag self-reload.
  // The settle clocks are anchored at POLL time. A tick render re-reads them and
  // must not write: forgeModel's stamps are all first-write-wins, so saving on a tick
  // would be a no-op today — but it would also make every one of them a lie the day
  // someone adds an unguarded write, and it writes sessionStorage 60x a minute for
  // nothing.
  const mem = loadMem();
  const model = forgeModel(d, mem);
  if (!tick) saveMem(mem);
  setAge(["zone"], "work-age", d.collected_at, 30);

  // The card's own area, directly under the zone it sits beneath on the wall.
  renderGpu(d);

  // The press band first: it owns the top of the zone while a part's walk is on it, and the
  // spine verdict below is a function of where a run in flight stands.
  renderPressBand(d);
  pressOffAt = pressOff(d.press);
  // A failed read of the estate, captioned again from this entry: the watch-tower's box may have
  // begun or ended its reboot since the estate's last poll, and the bound runs by the second.
  paintEstateAge();

  // The rebuilt press's own entry, for its menu: kept as the feed has it — absent stays
  // absent, which the menu says as "not read" — and an open menu is drawn again from it.
  pressEntry = d.press ?? null;
  paintPressMenu();

  // Every long-running thing becomes ONE lane list, whatever produced it. Pipelines
  // arrive as stations. A running timer has no numerator at all, so it gets NO track
  // rather than a bar pretending to measure something.
  const jobs = jobRows(d);
  const lanes = (model.mode === "live" ? model.strips : []).map(laneFromStrip);
  // The landed LAP survives the relayout: for ~10 minutes after a change settles the
  // zone keeps one quiet row saying so. It could have been dropped — the shelf's
  // `estate` chip carries the applied sha continuously — but the lap answers a
  // different question ("did the thing I just merged arrive?") and it is the reason
  // the zone was allowed to have a third state at all.
  if (model.mode === "landed" && model.landedLine) {
    lanes.push({ key: "landed", host: "estate", job: model.landedLine,
                 note: "", cls: "done", fin: true, kind: "none" });
  }
  // The timer rows: msa2's own units by construction (its timer grid, its kopia
  // services), so the host is a fact here and not a guess. A running timer with no
  // numerator gets NO track rather than a bar pretending to measure something. Each one
  // that learns to report joins the contract lanes below instead, and this loop shrinks:
  // kestra's flows left it on 2026-10-06. The backups' row stays, with acts: the page's one
  // row for many units (Daniel, 2026-10-06), measured by their own words (ADR-0081's
  // amendment of 2026-12-02).
  // A row whose run has ENDED arrives with its lap (`fin`): the same key, so the lane
  // completes in place, receded and green or red, its note the verdict and the minute.
  // The backups' row is the one with stations (`acts`, jobRows): a backup's own word measures
  // it ([[kopia-backup-progress]]).
  const nowS = Date.now() / 1000;
  for (const r of jobs.running) {
    lanes.push({ key: r.key, host: "msa2", job: r.label,
                 ...(r.acts ? { kind: "cells", cells: actCells(r.acts, nowS) } : { kind: "none" }),
                 note: r.note ?? r.impact ?? "",
                 ...(r.fin ? { cls: r.cls, fin: true } : {}) });
  }
  // …and everything that already speaks the contract (ADR-0081), with no code here
  // that knows what any of it is.
  lanes.push(...contractLanes(d, Date.now() / 1000));
  // A finished lane is not load: the hot-box read asks whether anything RUNNING claims
  // the dials, and a lap on its way out claims nothing ([[hub-finished-lap]]).
  renderWorkLanes(lanes, hotAndEmpty(d, lanes.filter((w) => !w.fin).length));
  renderNextPane(jobs.queue);
  // Storage faults join the delivery exceptions in ONE list: attention is a
  // section, not a per-subsystem noticeboard, and a reader scanning it should not
  // have to know which collector produced which row.
  renderAttentionPane([...storageFaults, ...model.exceptions]);
  renderMinePane(d, model);
  renderHostShelf(d, model);
  renderBuild(d);
  // A press transition changes the spine's caption, and the estate poll is 60 s —
  // without this the wall would hold a stale verdict for a whole minute after the run
  // entered or left the outage span.
  repaintSpineVerdict();
}

// ---------------------------------------------------------------- network (omada)
//
// The WAN trace (a 30-min canvas history of the line) lived here until
// 2026-08-11 — Daniel: "Remove the WAN Graph. Keep all of the rest." The band's
// wan/ping/jitter dials carry the line's now-numbers; overnight history is
// Gatus's job. What remains of this card is the controller inventory.

async function pollOmada() {
  let d;
  try {
    d = await getJSON("/api/omada");
    markUp("omada");
  } catch {
    markStale(["set-internet"], "net-age", "unreachable");
    markDown("omada");
    return;
  }
  try {
    setAge(["set-internet"], "net-age", d.collected_at, 360);

    const wan = d.wan ?? {};
    // A stale baseline (speedtest.timer dead >3 days) stops driving the rings
    // rather than mislead — the dials go blank and show raw Mbps instead.
    const st = d.speedtest;
    const refFresh = st?.measured_at && ageSeconds(st.measured_at) < 3 * 86400;
    const refD = refFresh ? st.ref_down_bps : null;
    const refU = refFresh ? st.ref_up_bps : null;

    const wanDial = (id, bps, ref) => {
      const pct = (bps != null && ref) ? (100 * bps) / ref : null;
      setDial(id, {
        pct,
        val: bps == null ? "–" : pct != null ? pct.toFixed(0) : mbps(bps),
        suf: bps == null ? "" : pct != null ? "%" : "M",
        abs: bps != null ? `${mbps(bps)} Mbps` : "no reading",
      });
    };
    wanDial("wan-down", wan.down_bps, refD);
    wanDial("wan-up", wan.up_bps, refU);

    // The LAN ring. The controller's own sum of per-client activity, against the
    // 1 Gbit/s wire — a real, static ceiling, which is what makes it a legal ring.
    const lanBps = (d.clients?.activity_bps_sum ?? null);
    setDial("lan", {
      pct: lanBps == null ? null : (100 * lanBps) / LAN_CEILING_BPS,
      val: lanBps == null ? "–" : mbps(lanBps), suf: lanBps == null ? "" : "M",
      abs: "of 1 Gbit/s",
    });

    // The whole controller card collapses to ONE shelf line: clients, and the top
    // talker as the culprit Daniel asked to keep ("the top network user is also nice
    // to have as a culprit"). The hardware table and the four-way client breakdown
    // are DELIBERATELY DROPPED from home — detail behind a healthy subsystem belongs
    // on the status page ([[hub-status-page]]), which is where they land.
    const o = d.overview ?? {};
    const invAge = ageSeconds(d.inventory_at ?? d.collected_at);
    const top = (d.clients?.top_talkers ?? [])[0];
    const down = (d.devices ?? []).filter((dev) => !dev.connected);
    // The snapshot's own fault list, finally READ (hoststats' "feeds" pattern): on
    // 2026-08-31 the WAN dials showed "–" for 12 h while the reason sat unrendered
    // in this very payload. A down device still outranks it — reality before
    // telemetry health.
    const deg = d.degraded ?? [];
    shelfSet("network", {
      name: "network",
      age: agoStr(d.inventory_at ?? d.collected_at),
      val: `${o.clients_total ?? "–"} clients`,
      note: down.length
        ? `${down.length} device${down.length === 1 ? "" : "s"} down: ${down.map((x) => x.name ?? x.model ?? "?").join(", ")}`
        : deg.length ? String(deg[0]).slice(0, 34)
        : top ? `top: ${top.name ?? top.ip} · ${mbps((top.activity_bps ?? 0) * 8)} Mbps`
              : "quiet",
      // The controller half has its OWN clock — it is refetched far less often than
      // the WAN rate, because the OC200 is a small ARM box. One timestamp over both
      // would have quietly claimed these rows were as fresh as the dials.
      cls: down.length ? "bad" : deg.length ? "warn"
        : (invAge == null || invAge > 900) ? "stale" : "",
    });
  } catch (err) {
    renderFault(err, [["set-internet"], "net-age"]);
  }
}

// ══════════════════════════════════════════════════════════════════════════════
// THE COLUMN — the ordered page ([[hub-wall-layout]], 2026-08-22)
//
// The band and the spine never move. Everything below them is a column read
// top-down and ordered by what the first look wants:
//
//   attention  — wrong, and nobody is on it
//   in flight  — the press band, then one lane per running thing
//   what stands — the shelf: one line per subsystem, and it grows when it hurts
//   waiting on you — where the bottleneck is Daniel, not the estate
//   expected load  — what is about to take something from a box
//
// The wall is a touchscreen, so anything past the 1080 fold is one SWIPE away.
// Nothing folds, nothing sheds, nothing is counted-and-dropped: the height budget
// this replaces measured `panel.scrollHeight > panel.clientHeight`, which can
// never drop below equality once the shelf is pinned, so a sub-pixel read as
// "over" forever and it silently shed four of five work lanes.
// ══════════════════════════════════════════════════════════════════════════════

// ── the gpu vram meter ────────────────────────────────────────────────────────
// What is in the card's memory and who put it there (ADR-0083 §5, Daniel 2026-09-06).
//
// ⭐ ABSENT MEANS ASLEEP. The card sleeps ~97 % of the time and that is the wanted
// state, so an empty area is the green signal — the same absence law the in-flight
// zone runs on. The one thing that may NOT be absent is a failed read: `unread` draws
// a line, because otherwise a dead collector and a quiet card look identical from the
// sofa. (hoststats also puts that failure in `degraded`, so it reaches `attention`.)
//
// Nothing here can wake the card: every number below comes from a payload hoststats
// built out of power/runtime_status and /proc/<pid>/fdinfo, never the driver's sysfs.
const GPU_GLIDE_MS = 3000;   // a determinate reading is the slowest thing on the wall
// Percentage points. A reversal smaller than this is allocator churn between two
// polls, not a freed model — hold it and let the truth catch up. A real unload is
// tens of points and is walked like any other move.
const GPU_HOLD_BACK = 3;

function setSeg(el, pct, glide) {
  const want = Math.max(0, Math.min(100, pct));
  const drawn = parseFloat(el.style.width) || 0;
  if (drawn > want && drawn - want < GPU_HOLD_BACK) return;
  // Re-aiming mid-flight is what makes this "depart from where the eye last saw it":
  // changing the target of a running transition restarts it from the CURRENT computed
  // width, so there is no snap-then-glide and no branch that hard-sets a value.
  el.style.transition = glide ? `width ${GPU_GLIDE_MS}ms var(--out)` : "none";
  el.style.width = `${want}%`;
}

function renderGpu(d) {
  const g = d.gpu;
  const sec = $("gpu");
  if (!sec) return;
  // A payload from before hoststats/v6 has no `gpu` key at all. Absent is asleep's
  // shape, and an old collector is not a claim about the card — the staleness of the
  // whole payload is already `work-age`'s job.
  const state = g?.state ?? "asleep";
  sec.classList.toggle("hidden", state === "asleep");
  if (state === "asleep") { setText($("gpu-count"), ""); releaseShow = false; paintRelease(); return; }

  const glide = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  const total = g.vram_total_b ?? 0;
  const used = g.vram_used_b ?? 0;
  const holders = Array.isArray(g.holders) ? g.holders : [];
  const named = holders.reduce((a, h) => a + (h.vram_b ?? 0), 0);

  setText($("gpu-count"), total
    ? `${gib(used)} / ${gib(total)} GB`
    : (state === "unread" ? "unread" : ""));
  const aw = g.awake_s ?? 0;
  setText($("gpu-age"), aw
    ? `awake ${aw < 90 ? `${aw}s` : aw < 5400 ? `${Math.round(aw / 60)}m` : `${Math.round(aw / 3600)}h`}`
    : "");

  // The bar: one segment per holder, then the used-but-unattributed remainder. Keyed
  // like every other list here — a replaced node can only appear, never move, so it
  // could never transition.
  const segs = holders.map((h) => ({ key: `h:${h.pid}`, pct: total ? (h.vram_b / total) * 100 : 0 }));
  const rest = Math.max(0, used - named);
  if (total && rest > 0) segs.push({ key: "rest", pct: (rest / total) * 100, rest: true });
  syncList($("gpu-bar"), segs, {
    key: (s) => s.key,
    create: () => {
      const el = document.createElement("i");
      el.className = "gseg";
      return el;
    },
    update: (el, s) => {
      el.className = `gseg${s.rest ? " rest" : ""}`;
      setSeg(el, s.pct, glide);
    },
  });

  // The card's temperature and load, BESIDE the bar (Daniel, 2026-09-13: *"While the GPU
  // memory bar is active I would like to see the GPU temperature and usage percentage next to
  // the vram bar."*). hoststats reads both only while something holds the card — a read of an
  // awake card nobody holds would keep it awake — so an unheld or refused read arrives as null
  // and draws "–", never 0. The two readings stay in the row whenever the area is open, so
  // the bar never changes width because a holder came or went.
  //
  // Temperature is graded against the card's OWN critical limit (`temp_crit_c`, the driver's
  // cached value) on the ring rule's 70 / 90 — from 30 °C, the same floor the host's thermal
  // dial uses. Load is never graded: a card at 100 % is doing its job, and the design law
  // forbids a severity colour on anything that is good when full.
  const t = g.temp_c, crit = g.temp_crit_c, busy = g.busy_pct;
  const tEl = $("gpu-temp"), bEl = $("gpu-busy");
  if (tEl && bEl) {
    tweenReading(tEl.querySelector(".gval"), t != null ? t.toFixed(0) : "–");
    tweenReading(bEl.querySelector(".gval"), busy != null ? String(busy) : "–");
    const frac = t != null && crit != null && crit > 30 ? ((t - 30) / (crit - 30)) * 100 : null;
    tEl.classList.toggle("warn", frac != null && frac >= 70 && frac < 90);
    tEl.classList.toggle("crit", frac != null && frac >= 90);
  }

  syncList($("gpu-holders"), holders.map((h) => ({ ...h, key: `h:${h.pid}` })), {
    key: (h) => h.key,
    create: () => {
      const el = document.createElement("div");
      el.className = "gwho";
      el.innerHTML = '<span class="gwhoname"></span><span class="gwhosize"></span>';
      return el;
    },
    update: (el, h) => {
      setText(el.querySelector(".gwhoname"), h.who ?? `pid ${h.pid}`);
      setText(el.querySelector(".gwhosize"), `${gib(h.vram_b)} GB`);
    },
  });

  // The card queue (hoststats `gpu.queue`, [[gpu-work-on-the-wall]]): one job has the card at a
  // time, in arrival order, and a job behind it WAITS — minutes, or hours behind a transcribe,
  // by decision. The head of the queue is the holder already named above, so the line names
  // only the ones waiting, oldest first, each with how long it has waited. The duration is
  // derived here from the ticket's arrival time on every render, never shipped as text.
  const waiting = Array.isArray(g.queue) ? g.queue.slice(1) : [];
  const qEl = $("gpu-queue");
  if (qEl) {
    const nowS = Date.now() / 1000;
    qEl.classList.toggle("hidden", !waiting.length);
    setText(qEl, waiting.length
      ? `waiting · ${waiting.map((w) => `${w.who ?? "?"}${w.at != null ? ` ${fmtDur(nowS - w.at)}` : ""}`).join(" · ")}`
      : "");
  }

  // The two states that are NOT a bar. Both are lines rather than silence: an empty
  // area here means asleep, so a card that is awake with nothing on it, or one that
  // could not be read at all, has to say so in words.
  let note = sec.querySelector(".gnote");
  const text = state === "unread"
    ? "the card could not be read — this is not 'asleep'"
    : state === "error"
      ? "wake failed (runtime_status=error) — see hosts/msa2/dgpu.md rules 3-4"
      : (!holders.length ? "awake, nothing holding it" : "");
  if (text && !note) {
    note = document.createElement("p");
    note.className = "gnote";
    $("gpu-holders").after(note);
  } else if (!text && note) { note.remove(); note = null; }
  if (note) {
    note.className = `gnote${state === "unread" || state === "error" ? " bad" : ""}`;
    setText(note, text);
  }

  releaseShow = imagegenInPlay(holders, g.queue);
  paintRelease();
}

// ── ending imagegen's session from the wall ([[imagegen-wall-release]]) ──────
// The gpu area's one control. imagegen is the card's one SESSION-shaped consumer (ADR-0088): it
// holds the card while Daniel works, up to six hours past his last prompt. While it holds the card
// or waits for it, two taps end the session — ComfyUI stops, whatever it is rendering, and the card
// goes back (Daniel, 2026-09-27: "button pressed - shutdown imagegen"). The POST reaches a one-verb
// daemon on msa2 through a socket only this page's container can see
// (hosts/msa2/imagegen-control.nix). The two taps of a row in the press's menu: the first arms for 5 s and
// says so, only a second tap inside the window fires, and the verdict stands on the button for
// a few seconds before the polls take over — the area closing is the card going back to sleep.
const RELEASE_HOLDER = "imagegen-engine";   // hoststats names a holder by its container
const RELEASE_TICKET = "imagegen";          // the card queue names a ticket by its `who`
let releaseShow = false;
let releaseArmedUntil = 0;
let releaseUi = null;                       // a tap's own label, layered over the 5 s repaint

function imagegenInPlay(holders, queue) {
  return holders.some((h) => h.who === RELEASE_HOLDER)
    || (Array.isArray(queue) && queue.some((t) => t.who === RELEASE_TICKET));
}

function paintRelease() {
  const el = $("gpu-release");
  if (!el) return;
  if (releaseUi && Date.now() >= releaseUi.until) releaseUi = null;
  // A tap in flight, or its verdict, keeps the button on screen even when a poll that lands
  // meanwhile no longer shows imagegen: an answer that vanishes mid-sentence is no answer.
  el.classList.toggle("hidden", !releaseShow && releaseUi == null);
  const ui = releaseUi ?? { val: "end imagegen", note: "tap twice to give the card back" };
  setText(el.querySelector(".gactval"), ui.val);
  setText(el.querySelector(".gactnote"), ui.note);
  el.classList.toggle("armed", Boolean(ui.armed));
  el.classList.toggle("warn", ui.cls === "warn");
  el.disabled = Boolean(ui.busy);
}

function setReleaseUi(ui, ms) {
  releaseUi = { ...ui, until: Date.now() + ms };
  paintRelease();
  setTimeout(paintRelease, ms + 200);
}

async function onReleaseTap() {
  if (releaseUi?.busy) return;
  if (Date.now() > releaseArmedUntil) {
    releaseArmedUntil = Date.now() + 5000;
    setReleaseUi({ val: "really?", note: "tap again to end imagegen now", armed: true }, 5200);
    return;
  }
  releaseArmedUntil = 0;
  setReleaseUi({ val: "ending…", note: "", busy: true }, 30_000);
  let ui;
  try {
    const r = await fetch("/api/imagegen/release", { method: "POST", cache: "no-store" });
    const body = await r.json().catch(() => ({}));
    ui = r.status === 202
      ? { val: "ended ✓", note: "the card goes back" }
      : { val: "refused", note: String(body.error ?? `${r.status}`).slice(0, 60), cls: "warn" };
  } catch {
    ui = { val: "unreachable", note: "the hub did not answer", cls: "warn" };
  }
  setReleaseUi(ui, 4000);
}

// ── the shelf ─────────────────────────────────────────────────────────────────
// TWO pollers write it (host owns five chips, omada owns `network`), so it is
// accumulated rather than rebuilt: a poller must never blank another's chip just
// by running. Fixed order, so a chip that loses its data greys in place instead
// of the row reflowing around a hole.
const SHELF_ORDER = ["estate", "forge", "update", "backups", "cleanup", "network"];
const SHELF = new Map();

function shelfSet(key, chip) {
  if (chip == null) SHELF.delete(key); else SHELF.set(key, { key, ...chip });
  paintShelf();
}

function paintShelf() {
  const rows = SHELF_ORDER.map((k) => SHELF.get(k)).filter(Boolean);
  syncList($("shelf"), rows, {
    pace: PACE.tile,
    key: (r) => r.key,
    create: () => {
      const el = document.createElement("div");
      el.className = "chip";
      el.innerHTML = '<div class="chipname"><span class="chipwho"></span>'
        + '<span class="chipage"></span></div><div class="chipval"></div>'
        + '<div class="chipnote"></div>';
      return el;
    },
    update: (el, r) => {
      // `tap` is the shelf's one interactive chip (the update control). Role and
      // tabindex go on ONLY that one: a row of seven focusable divs would make the
      // shelf a tab stop maze, and a screen reader would announce six buttons that
      // do nothing.
      el.className = `chip ${r.cls ?? ""}${r.tap ? " tap" : ""}`;
      if (r.tap) {
        el.setAttribute("role", "button");
        el.setAttribute("tabindex", "0");
        el.setAttribute("aria-label", "update everything — tap for the press's menu");
      } else {
        el.removeAttribute("role");
        el.removeAttribute("tabindex");
        el.removeAttribute("aria-label");
      }
      setText(el.querySelector(".chipwho"), r.name);
      setText(el.querySelector(".chipage"), r.age ?? "");
      setText(el.querySelector(".chipval"), r.val ?? "");
      setText(el.querySelector(".chipnote"), r.note ?? "");
    },
  });
}

// ── the spine, grouped and named ──────────────────────────────────────────────
// 61 unlabelled dashes are a texture. Eight engraved words make the same row a
// map: WHICH group went red is legible before anyone reads the verdict. Group
// widths are proportional to tooth counts, so every tooth stays the same size.
function renderSpineGroups(rows) {
  const byGroup = new Map();
  for (const r of rows) {
    const g = r.group || "—";
    if (!byGroup.has(g)) byGroup.set(g, []);
    byGroup.get(g).push(r);
  }
  const groups = [...byGroup].map(([name, checks]) => ({
    name, checks, bad: checks.some((c) => c.ok === false),
  }));
  syncList($("spinegroups"), groups, {
    key: (g) => g.name,
    create: () => {
      const el = document.createElement("div");
      el.innerHTML = '<div class="teeth"></div><span class="sglabel"></span>';
      return el;
    },
    update: (el, g) => {
      el.className = `sgroup${g.bad ? " bad" : ""}`;
      // Proportional flex, so a group of nine is three times a group of three and
      // every tooth on the row keeps one width.
      el.style.flex = `${g.checks.length} 1 0`;
      setText(el.querySelector(".sglabel"), g.name);
      const box = el.querySelector(".teeth");
      while (box.children.length > g.checks.length) box.lastChild.remove();
      while (box.children.length < g.checks.length) {
        box.appendChild(document.createElement("span"));
      }
      g.checks.forEach((c, i) => {
        box.children[i].className = `tooth ${c.ok === null ? "unknown" : c.ok ? "" : "down"}`;
        box.children[i].title = c.key;
      });
    },
  });
}

// ── in flight: one lane per running thing ─────────────────────────────────────
// The pipe/bar device applied to EVERY long-running job rather than to CI alone.
// The label names the HOST first, because "which box is busy" is half the
// question Daniel asks the wall. A lane's track is a segmented walk (stations), a
// single bar (counted work) or a sweep (honest ignorance) — never a ring: a full
// bar is a walk COMPLETE, which is good, and a full ring is always bad.
function renderWorkLanes(lanes, blindNote) {
  const zone = $("zone");
  // ⭐ No `pressLive` term any more. The press band used to live INSIDE this section, so
  // the zone had to stay open to hold it; now it is its own area and sibling, and keeping
  // the term would leave an empty "in flight" header standing open for the whole of every
  // press run.
  zone.classList.toggle("hidden", !lanes.length && !blindNote);
  // Running and finished, counted apart: a lap is not running work, and "3 running" over
  // two laps was the header counting them as if it were ([[hub-finished-lap]]).
  const fin = lanes.filter((w) => w.fin).length;
  const run = lanes.length - fin;
  setText($("zone-count"),
    [run && `${run} running`, fin && `${fin} done`].filter(Boolean).join(" · "));

  const glide = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  const nowS = Date.now() / 1000;
  syncList($("work"), lanes, {
    pace: PACE.tile,
    key: (w) => w.key,
    create: () => {
      const el = document.createElement("div");
      el.className = "wrow";
      el.innerHTML = '<span class="wwho"><span class="whost"></span><span class="wjob"></span></span>'
        + '<span class="wnote"></span><span class="wtrack"></span>';
      return el;
    },
    update: (el, w) => {
      el.className = `wrow ${w.cls ?? ""}`;
      setText(el.querySelector(".whost"), w.host);
      setText(el.querySelector(".wjob"), w.job);
      setText(el.querySelector(".wnote"), w.note ?? "");
      const track = el.querySelector(".wtrack");
      const sig = w.kind === "cells" ? w.cells.map((c) => c.name).join("|") : w.kind;
      if (track.dataset.sig !== sig) {
        track.dataset.sig = sig;
        track.textContent = "";
        if (w.kind === "cells") {
          w.cells.forEach((_, i) => {
            const cell = document.createElement("span");
            cell.className = `cistage${i ? "" : " nolink"}`;
            // Flat rail: h=2, y=1 is scale-free, so the link fits whatever `--d`
            // the lane is drawn at without a geometry constant in this file.
            cell.appendChild(makeLink(2, 1, 1));
            cell.appendChild(makeNode());
            const name = document.createElement("b");
            name.className = "ciname";
            cell.appendChild(name);
            track.appendChild(cell);
          });
        } else if (w.kind === "bar") {
          const bar = document.createElement("span");
          bar.className = "wbar";
          bar.appendChild(document.createElement("i"));
          track.appendChild(bar);
        } else if (w.kind === "print") {
          // The print face's track: the bar, and beside it the percent and the time left
          // as the gpu meter's figures (printFace).
          const bar = document.createElement("span");
          bar.className = "wbar";
          bar.appendChild(document.createElement("i"));
          const figs = document.createElement("span");
          figs.className = "gvitals";
          figs.innerHTML = '<span class="gvital wpct"><span class="gval">–</span><span class="gsuf">%</span></span>'
            + '<span class="gvital wleft"><span class="gval">–</span><span class="gsuf">left</span></span>';
          track.append(bar, figs);
        }
      }
      if (w.kind === "cells") {
        w.cells.forEach((c, i) => {
          const cell = track.children[i];
          const st = c.st === "rest" ? "wait" : c.st;
          const ns = c.warn ? "warn" : nodeState(st);
          // A `par` node claims no rail (parallel work); the ordered station after a
          // parallel block keeps its link, walked once that station is reached.
          cell.className = `cistage ${st}${i && !c.par ? "" : " nolink"}`
            + `${c.par ? " par" : ""}`
            + `${i && !c.par && reached(ns) ? " walked" : ""}`;
          setText(cell.querySelector(".ciname"), c.name);
          const node = cell.querySelector(".node");
          setNode(node, ns);
          setArc(node, c, glide, nowS);
        });
      } else if (w.kind === "bar") {
        setLoad(track.querySelector(".wbar i"), w.bar, glide, nowS);
      } else if (w.kind === "print") {
        setLoad(track.querySelector(".wbar i"), w.bar, glide, nowS);
        tweenReading(track.querySelector(".wpct .gval"), w.pct);
        setText(track.querySelector(".wleft .gval"), w.left);
      }
      // A print's camera still, at the row's right; any other lane has none to draw.
      paintStill(el, w.kind === "print" ? w.still : null, nowS);
    },
  });

  // The hot-and-empty read: if a human joins "cpu 96%" to "these jobs are
  // running", then a hot dial over an EMPTY board is the wall lying by omission.
  let blind = $("work").parentElement.querySelector(".blind");
  if (blindNote && !blind) {
    blind = document.createElement("p");
    blind.className = "blind";
    $("work").before(blind);
  } else if (!blindNote && blind) { blind.remove(); blind = null; }
  if (blind) setText(blind, blindNote);
}

// A running timer/flow has no numerator at all — it is honest ignorance, so it
// gets no track and the row simply states itself. A pipeline strip already
// carries stations, so it becomes a `cells` lane verbatim.
function laneFromStrip(s) {
  // The strip declares its own host — CI on nixci's nix-tagged runner, the recording
  // and obsidianai walks on msa2's containers, the landing on the estate as a whole.
  // A hardcoded "nixci" here put transcription on the build box, which is exactly the
  // question the host label exists to answer.
  return { key: `ci|${s.key}`, host: s.host ?? "nixci", job: s.label, note: s.note,
           cls: s.cls ?? "", fin: !!s.fin, kind: "cells", cells: s.cells };
}

// ── attention ─────────────────────────────────────────────────────────────────
// Not capped, unlike the column it came from: the page scrolls now, and a
// silently-dropped fault is exactly the failure the height budget used to cause.
function renderAttentionPane(exceptions) {
  const rows = exceptions.map((r) => ({ key: `${r.label}|${r.value}`, ...r }));
  $("pane-att").classList.toggle("hidden", rows.length === 0);
  setText($("att-count"), rows.length ? String(rows.length) : "");
  syncList($("attlist"), rows, {
    key: (r) => r.key,
    create: () => {
      const el = document.createElement("div");
      el.innerHTML = '<span class="mineref"></span><span class="minewhat"></span>'
        + '<span class="minenote"></span>';
      return el;
    },
    update: (el, r) => {
      el.className = `minerow ${r.cls ?? ""}`;
      setText(el.querySelector(".mineref"), r.label ?? "");
      setText(el.querySelector(".minewhat"), r.value ?? "");
      setText(el.querySelector(".minenote"), r.note ?? "");
    },
  });
}

// ── waiting on you ────────────────────────────────────────────────────────────
// In flight where the ESTATE is not the bottleneck — Daniel is. Open MRs are work
// that is not finished (his framing, 2026-08-22: "these count as inflight items
// for me, where not the estate is busy but I am"), and a red press is a decision
// waiting rather than a fault nobody has picked up.
function renderMinePane(d, m) {
  const rows = [];
  const mrs = m.forge?.mrs?.open ?? null;
  if (mrs) {
    rows.push({ key: "mrs", ref: "forge", what: `${mrs} MR${mrs === 1 ? "" : "s"} open`,
      note: m.forge?.gate_typical_s ? `gate ~${fmtDur(m.forge.gate_typical_s)}` : "on the forge" });
  }
  $("pane-mine").classList.toggle("hidden", rows.length === 0);
  setText($("mine-count"), rows.length ? String(rows.length) : "");
  syncList($("minelist"), rows, {
    key: (r) => r.key,
    create: () => {
      const el = document.createElement("div");
      el.innerHTML = '<span class="mineref"></span><span class="minewhat"></span>'
        + '<span class="minenote"></span>';
      return el;
    },
    update: (el, r) => {
      el.className = `minerow ${r.cls ?? ""}`;
      setText(el.querySelector(".mineref"), r.ref);
      setText(el.querySelector(".minewhat"), r.what);
      setText(el.querySelector(".minenote"), r.note ?? "");
    },
  });
}

// ── expected load ─────────────────────────────────────────────────────────────
// Not "upcoming timers" — upcoming COST: what will land on a box in the next hour
// and take something from it. Uncapped for the same reason attention is.
function renderNextPane(queue) {
  const today = dayOf(Date.now() / 1000);
  let day = today;
  const rows = [];
  for (const r of queue) {
    const d2 = dayOf(r.at);
    // Even a one-hour window crosses midnight (23:30 backups at 00:05), and "00:05"
    // under "23:30" reads as rows out of order. The daybreak is a keyed row of its
    // own: a separator that rides inside a sibling cannot be reconciled.
    //
    // The label NAMES the day rather than saying "tomorrow" unconditionally. The old
    // hardcode was right in the only case the live wall produces — one turn, forward —
    // and wrong in every other: a queue spanning two turns printed "tomorrow" twice,
    // and a row whose epoch had fallen into the past printed "tomorrow" for yesterday.
    // Caught in the `idle` fixture, whose timer epochs are stale by construction.
    if (d2 !== day) rows.push({ key: `brk|${d2}`, daybreak: dayLabel(r.at) });
    day = d2;
    rows.push({ key: `${r.at}|${r.label}`, ...r });
  }
  $("pane-next").classList.toggle("hidden", rows.length === 0);
  setText($("next-window"), rows.length ? "next 60 min" : "");
  syncList($("nextlist"), rows, {
    key: (r) => r.key,
    create: (r) => {
      const el = document.createElement("div");
      if (!r.daybreak) {
        el.innerHTML = '<span class="when"></span><span class="what"></span>'
          + '<span class="impact"></span>';
      }
      return el;
    },
    update: (el, r) => {
      if (r.daybreak) { el.className = "daybreak"; el.textContent = r.daybreak; return; }
      el.className = `jobrow${r.raw ? " raw" : ""}`;
      setText(el.querySelector(".when"), r.when ?? fmtT(r.at));
      setText(el.querySelector(".what"), r.label);
      setText(el.querySelector(".impact"), r.impact ?? "");
    },
  });
}

// ── the build marker ──────────────────────────────────────────────────────────
// The page's own identity, and a DETECTOR rather than a caption: `estate` is the
// rev msa2 has applied, `page` is a hash of the three files this page is actually
// made of. They are different KINDS of thing on purpose — a rev substituted at
// build time would need flake plumbing that does not exist, and the hash answers
// the sharper question anyway ("is the thing in front of me what the pod serves").
// It is also the fix for a silent failure measured 2026-08-22: nginx serves these
// files with nix-store mtimes, so the ETag reduces to "1-<hex size>" and an edit
// that preserves byte count would never have triggered a reload at all.
let pageHash = null;
function renderBuild(d) {
  const el = $("build");
  const estate = shortSha(d.deploy?.applied) ?? "?";
  setText(el, `page ${pageHash ?? "…"} · estate ${estate}`);
  // Deliberately NOT hue-coded against each other: they are not comparable values.
  // What earns the warn colour is the page's own files having moved under it — see
  // pollVersion, which reloads on exactly that.
  el.classList.toggle("stale", pageHash === "?");
}

// A stable 32-bit hash of a string, printed base-36. Not a checksum with any
// security meaning — it only has to change when the bytes do.
function hash32(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(36).padStart(6, "0").slice(-6);
}

// ── the press band ────────────────────────────────────────────────────────────
//
// ⭐ ONE PART'S WALK (Daniel, 2026-11-15, [[pi-consolidation]] #36 — ADR-0102's amendment of
// that day on what the wall shows of a press). The rebuilt press is three parts, started on
// different days, and the band draws the walk of one of them: that part's own stations, the
// boxes among them by name, under three teeth for the three products of the update it
// carries. There is no valley. The stations that keep the services off are one named span,
// and while a run stands in it the span says when the services are expected back.
//
// ⭐ The stations are the PART's, and so is every word. `d.press` is the press's entry on the
// host feed (hosts/msa2/press/feed.py), relayed whole. `run.acts` is a walk the press's own
// walk.py made and moved: an act carries `st` (wait, on, done, bad or skip), `since` as a
// number, `k` of `n` where it counts, `typical_s` where a usual length is known, its words
// `name`, `ph` and `say`, `box` where it is a box, `down` where it keeps the services off,
// `blind` where it takes the hub with it, `wall` where it takes the wall's own screen, `watch`
// where it takes the watch-tower, and its one line — `did`, `doing`, `failed` or `will`. This file keeps no list of stations, of boxes, or of the words a part ends with:
// a copy of the old press's list lived here until 2026-10-31, and a station the copy lacked
// hid the whole band ([[press-band-hidden-at-landing-bar]]).

// How long the calm face may last once the hub goes away under a station that said it would
// take it. Measured on the old press, from the hub going dark at msa2's reboot to its first
// fresh payload: 2m27s on 2026-10-31, about 3m30s on 2026-10-08, and 2m43s and 5m46s on
// 2026-08-30, the last a reboot that carried more. Twice the middle of those would be about
// 6 min, a thin margin over the worst, and a late alarm costs little: hosts_msa2 pages by
// itself. So the bound stays at 1.7 x the worst, and the elapsed counter is on screen the
// whole time.
const BLIND_BOUND_S = 600;
const BLIND_KEY = "press-blind";

// The moment this page loaded, in seconds on the epoch as a station's `since` is: the wall's
// calm line before its own box's reboot is said only by a page that was up when that station
// began (`dark`, in pressModel).
const PAGE_LOADED_S = (performance.timeOrigin || Date.now()) / 1000;

// How old the run's word may be before the band says so, at any station. The zone's own age
// chip goes stale at the same 30 s, and the blind latch below speaks from 20 s.
const PRESS_QUIET_S = 30;

// The three products of an update, in the press's order: the keys of a run's `update`.
const PRESS_PRODUCTS = ["prepared", "staged", "live"];

// An ISO moment of the entry as epoch seconds, or null: every time in the entry is one, but
// for a station's `since`, which is a number as every lane's is.
const pressEpoch = (iso) => {
  const t = typeof iso === "string" ? Date.parse(iso) : NaN;
  return Number.isFinite(t) ? t / 1000 : null;
};

// A run's stations, where it has any. A run with none draws nothing — one from before runs
// walked, or one whose walk the entry would not take as its own, since a walk rides its
// status under its run's name ([[hub-press-band-phantom]]: the old band once opened on
// another run's record).
const pressActs = (run) => (Array.isArray(run?.acts) && run.acts.length ? run.acts : null);

// ⭐ The services are off at this moment: a station that says it keeps them off is running.
// Returns that station. It is asked of the entry and not of the band, so the spine's verdict
// and the attention pane read it whether or not a band is drawn — and it holds at every
// station that says so, wherever it stands in its part's walk. Only a run in flight has a
// station that is running: one that stopped, crashed or died has had each turned bad, by
// walk.py's `stop` and by the entry itself (feed.py), so no ending is asked about here.
function pressOff(P) {
  return (pressActs(P?.run) ?? []).find((a) => a.st === "on" && a.down) ?? null;
}

// ⭐ The watch-tower away on purpose. The reboot of the box Gatus runs on takes the spine's own
// read with it for about a minute, so while such a station runs — `watch`, in a run whose word
// is fresh — a failing read of the estate is the press's doing, said in the station's words.
// Time-boxed by the blind window's bound, from the station's own start: past it, a station
// with no start to time, a station that ended, or a word gone stale, and it is the alarm again
// (Daniel, 2026-11-25, D2 of [[pi-consolidation]] #59; [[press-boxes-after-msa2]]). Asked of
// the host feed's entry, which moves every 5 s, never of the estate's 60 s poll.
function pressWatch(d, now) {
  const age = ageSeconds(d?.collected_at);
  if (age == null || age > PRESS_QUIET_S) return null;
  const a = (pressActs(d.press?.run) ?? []).find((x) => x.st === "on" && x.watch);
  if (!a || typeof a.since !== "number") return null;
  const s = Math.max(0, now - a.since);
  return { act: a, s, overdue: s > BLIND_BOUND_S };
}

// ⭐ WHICH RUN THE BAND DRAWS, and for how long — the one judgement here that is the page's.
//
//   1. The run a hold carries. A part that stopped and left the estate in between — half
//      staged, or held at a box — needs a hand, and ADR-0081 gives such a failure no lap: its
//      walk is the picture of the hold, red at the station, and it STAYS until the hold is
//      lifted. Part 1 may run during a hold, started by a hand; the hold carries its own run so
//      that no run of part 1, however long, takes the picture's place.
//   2. With no hold: the part in flight. Parts 2 and 3 at once. Part 1 once it has run a
//      minute: it runs unattended and usually ends in seconds — the page's own bar for what
//      counts as load (LOAD_MIN_S). Until then the chip alone says it is running.
//   3. With neither: the run that ended last, for the three minutes every finished lane gets
//      (DONE_LAP_S), on the payload's clock. Parts 2 and 3 always. Part 1 when it ran a
//      minute — or when it did not end prepared, which holds its red however short the run
//      was and leaves the rest to the chip and to its Gatus row.
//
// Whether a run ended well is the press's own word (`run.ok`), and one that does not say so
// did not: no ending is spelled here. A run that ended and names no moment for it — one that
// died — has no three minutes to time and draws nothing: part 1's row and the menu say what
// became of it.
function pressPick(d, now) {
  const P = d.press;
  if (!P) return null;
  const hold = P.stands?.hold;
  if (hold && pressActs(hold.run)) return { run: hold.run, how: "held", hold, failed: true };
  const run = P.run;
  if (!pressActs(run)) return null;
  const at = payloadClock(d, now);
  const began = pressEpoch(run.started);
  if (run.outcome === "running") {
    return run.part !== 1 || (began != null && at - began >= LOAD_MIN_S)
      ? { run, how: "flying", failed: false } : null;
  }
  const ended = pressEpoch(run.ended);
  if (ended == null || !inLap(ended, at)) return null;
  const failed = run.ok !== true;
  return run.part !== 1 || failed || (began != null && ended - began >= LOAD_MIN_S)
    ? { run, how: "ended", failed } : null;
}

// ⭐ The latch. A station that takes the hub's own box takes the whole wall's feed with it,
// at the biggest moment of the biggest job. This stamps the expectation into sessionStorage
// BEFORE the fetches start failing, and only ever from an OBSERVED station that says `blind`:
// a hub that dies at any other moment says so through the band's own age read instead. The
// calm face is time-boxed by BLIND_BOUND_S, because an expected absence that could swallow
// a genuine death of msa2 would be strictly worse than saying nothing.
function armBlindLatch(blind) {
  try {
    if (blind) {
      if (!sessionStorage.getItem(BLIND_KEY)) {
        sessionStorage.setItem(BLIND_KEY, String(Math.round(Date.now() / 1000)));
      }
    } else sessionStorage.removeItem(BLIND_KEY);
  } catch { /* private mode: the latch is an optimisation, never a requirement */ }
}
function blindSince() {
  try {
    const v = Number(sessionStorage.getItem(BLIND_KEY));
    return Number.isFinite(v) && v > 0 ? v : null;
  } catch { return null; }
}

// A station's own length, finer than the page's fmtDur: a reboot of 1m 52s is not "1m".
function pressDur(s) {
  const t = Math.max(0, Math.round(s));
  if (t < 60) return `${t}s`;
  const two = (n) => String(n).padStart(2, "0");
  if (t < 3600) return `${Math.floor(t / 60)}m ${two(t % 60)}s`;
  return `${Math.floor(t / 3600)}h ${two(Math.floor((t % 3600) / 60))}m`;
}

// The one line under a station's name: how long it took once it is done, with what it did;
// its count or what it is doing while it runs; why, once it is bad; and what it will take
// away while it is still ahead. Each is the station's own word.
function pressFact(a) {
  switch (a.st) {
    case "done":
      return [a.did, typeof a.took_s === "number" ? pressDur(a.took_s) : null]
        .filter(Boolean).join(" · ");
    case "on": return a.k != null && a.n > 0 ? `${a.k} of ${a.n}` : a.doing ?? "";
    case "bad": return a.failed ?? "failed";
    case "skip": return "passed over";
    default: return a.will ?? "";
  }
}

// ⭐ When the services are expected back, as a moment. It is what is left of the station that
// keeps them off and is running, by its usual length, and the usual length of every such
// station still ahead. ONE of them without a usual length and nothing is said: a guess here
// would be worse than no number (Daniel on the stills, 2026-11-15: "keep it"). A station
// that has outrun its usual length has nothing left, so the moment then moves with the clock.
function pressBack(acts, now) {
  const off = acts.filter((a) => a.down && (a.st === "on" || a.st === "wait" || !a.st));
  if (!off.some((a) => a.st === "on")) return null;
  let left = 0;
  for (const a of off) {
    if (!(a.typical_s > 0)) return null;
    if (a.st !== "on") left += a.typical_s;
    else if (typeof a.since !== "number") return null;
    else left += Math.max(0, a.typical_s - (now - a.since));
  }
  return now + left;
}

function pressModel(d, now) {
  const pick = pressPick(d, now);
  if (!pick) return null;
  const { run, how, hold, failed } = pick;
  const acts = run.acts;
  const busy = how === "flying";
  const held = how === "held";

  // Where the run stands on its own walk. A point the walk does not list leaves it at the
  // first station that is running or went bad, so a station nobody told the walk about
  // cannot hide the band.
  let idx = acts.findIndex((a) => a.id === run.point);
  if (idx < 0) idx = acts.findIndex((a) => a.st === "on" || a.st === "bad");
  const act = acts[idx] ?? null;
  const on = acts.filter((a) => a.st === "on");

  // The span the services are off in says when they are expected back, on the wall's clock.
  const back = pressBack(acts, now);
  const offPh = back == null ? null : on.find((a) => a.down)?.ph ?? null;

  let lastPh = null;
  const cells = acts.map((a, i) => {
    const newphase = a.ph !== lastPh;
    lastPh = a.ph;
    const st = !a.st || a.st === "wait" ? "todo" : a.st;
    return { key: a.id, name: a.name, newphase, first: i === 0, st, box: !!a.box,
             ph: newphase && a.ph === offPh ? `${a.ph} · back ~${fmtT(back)}` : a.ph,
             walked: st !== "todo", fill: actFill(a, now)?.fill ?? null, fact: pressFact(a) };
  });

  // The update this run carries, and its three products, each a tooth: made, being made,
  // not made, or not yet. The run names its update, so the band never guesses which one it
  // is drawing.
  const u = run.update ?? {};
  const teeth = PRESS_PRODUCTS.map((word, i) => {
    const n = i + 1;
    const st = n < run.part ? "ok" : n > run.part ? "todo" : busy ? "on" : failed ? "bad" : "ok";
    const when = st === "on" ? "running"
      : st === "bad" ? (held ? "held" : String(run.outcome ?? ""))
      : st === "ok" && typeof u[word] === "string" ? pressWhen(u[word], now * 1000) : "";
    return { key: word, st, word: `${n} · ${word}`, when };
  });

  const ahead = acts.filter((a, i) => i > idx && (a.st === "wait" || !a.st));
  const say = ahead.slice(0, 3).map((a) => a.say ?? a.name);
  const next = held ? "nothing — the press is held here"
    : !busy ? (failed ? "nothing — the run stopped here" : "nothing — this part is done")
    : say.length > 1 ? `${say.slice(0, -1).join(", ")}, then ${say[say.length - 1]}`
    : say[0] ?? (on.length > 1 ? "nothing more — the part ends when these are done"
                               : "nothing more — the part ends here");

  // The line under the walk is the part's own sentence where it gives one. Without one: what
  // each running station is called; the reasons a run gave for not making its product; or
  // the word it ended with.
  const words = run.detail
    ?? (busy ? on.map((a) => a.say ?? a.name).join(" · ")
      : held ? hold.why
      : failed ? ((run.why ?? []).join(" · ")
                  || acts.filter((a) => a.st === "bad")
                       .map((a) => `${a.name}: ${a.failed ?? "failed"}`).join(" · "))
      : run.outcome);

  const beganS = pressEpoch(run.started);
  const endedS = pressEpoch(run.ended);
  const sinceS = busy && act?.st === "on" && typeof act.since === "number" ? act.since : null;
  const took = beganS == null ? "?" : fmtDur(Math.max(0, (busy ? now : endedS ?? now) - beganS));

  // Two ways the run's word stops coming, and the band says which. The latch: a station the
  // run announced as blind, timed from the moment this page saw it. The age read: no word at
  // any other station, timed off the payload's own stamp. After msa2 returns it serves its
  // last payload for a minute and a half, and both of these keep speaking until a fresh one.
  const blind = busy ? on.find((a) => a.blind) ?? null : null;
  armBlindLatch(!!blind);
  const armed = blindSince();
  const age = ageSeconds(d.collected_at);
  const blindS = armed && age > 20 ? Math.max(0, now - armed) : null;
  const quietS = !armed && age > PRESS_QUIET_S ? age : null;
  const overdue = (blindS ?? quietS ?? 0) > BLIND_BOUND_S;
  const at = act?.name ?? run.point ?? "?";
  // ⭐ The wall's own screen going dark. The reboot of the box the wall's kiosk runs on takes
  // this page with it, so no latch could speak across it and nothing is timed: the press
  // waits a beat before it sends that reboot (hosts/msa2/press/live.py), and ON THE WALL the
  // band spends it on a calm line over the dimmed walk — the wall's last frame says what is
  // about to happen, and the kiosk that comes back loads afresh. A workstation keeps the
  // station's own line: its screen stays lit (Daniel, 2026-11-25, D2 of [[pi-consolidation]]
  // #59; [[press-boxes-after-msa2]]). Only a page that was up before the station began says
  // it: a kiosk that comes back while the press has not yet read wallbee back — it asks every
  // 15 s — would say "goes dark" over a wall that is lit again. The hub's own absence speaks
  // first: it is msa2's.
  const dark = busy && hubWall.isWall()
    ? on.find((a) => a.wall && typeof a.since === "number" && PAGE_LOADED_S < a.since) ?? null
    : null;
  const away = blindS != null
    ? (overdue
      ? `${blind?.name ?? "msa2"} has not come back in ${fmtDur(blindS)} — expected ~${fmtDur(BLIND_BOUND_S / 2)}`
      : `${blind?.say ?? "msa2 rebooting"} — the wall is blind until it is back · ${fmtDur(blindS)}`)
    : quietS != null
      ? (overdue
        ? `no word from msa2 for ${fmtDur(quietS)}, last at ${at} — no press explains this`
        : `no word from msa2 for ${fmtDur(quietS)} — this is the run as it last stood`)
      : dark
        ? `${dark.say ?? dark.name} — this wall goes dark and comes back by itself in about a minute`
        : "";

  return {
    what: `press · part ${run.part} of 3 · ${PRESS_PARTS[run.part] ?? "?"}`,
    station: busy ? pressAt(run)
      : held ? `held at ${hold.box ?? at}`
      : failed ? String(run.outcome ?? "failed") : `${run.outcome} ✓`,
    verdict: busy ? "" : failed ? "red" : "green",
    elapsed: held ? `since ${pressWhen(hold.at ?? run.ended, now * 1000)}`
      : sinceS != null ? `${took} · here ${fmtDur(Math.max(0, now - sinceS))}` : took,
    update: typeof u.prepared === "string" ? `the update prepared ${pressWhen(u.prepared, now * 1000)}`
      : busy && run.part === 1 ? "preparing an update" : "",
    teeth, cells, next,
    now: words ? String(words) : "",
    lift: held ? String(hold.lift ?? "") : "",
    away, overdue,
  };
}

function renderPressBand(d) {
  const band = $("pressband");
  const p = pressModel(d, Date.now() / 1000);
  // ⭐ The tallest thing on the page that opens and closes, so it gets the sequence
  // rather than a bare class toggle: a band this tall vanishing in one 0.5 s fold is the
  // snap Daniel reported. setArea still uses `.hidden` as the mechanism — every :has()
  // rule reading it is untouched — it just arrives as the last beat.
  setArea(band, !!p, PRESS_FOLD_MS);
  if (!p) return;

  // `away`, NOT `blind`: renderWorkLanes OWNS `.blind` inside this same zone and
  // removes any it finds when the hot-and-empty read clears — which would delete
  // this whole band from the DOM and throw on the next render.
  band.classList.toggle("away", !!p.away);
  band.classList.toggle("overdue", !!p.overdue);
  band.dataset.verdict = p.verdict;

  setText($("p-what"), p.what);
  setText($("p-station"), p.station);
  setText($("p-elapsed"), p.elapsed);
  setText($("p-update"), p.update);

  syncList($("p-parts"), p.teeth, {
    key: (c) => c.key,
    create: () => {
      const el = document.createElement("span");
      el.className = "ppart";
      // No inline style attribute anywhere: the pod CSP is `style-src 'self'`, which
      // drops parsed style="" outright. Classes and CSSOM only.
      el.innerHTML = '<i class="pptooth"></i><b class="ppword"></b><span class="ppwhen"></span>';
      return el;
    },
    update: (el, c) => {
      el.className = `ppart ${c.st}`;
      setText(el.querySelector(".ppword"), c.word);
      setText(el.querySelector(".ppwhen"), c.when);
    },
  });

  syncList($("p-ladder"), p.cells, {
    key: (c) => c.key,
    create: () => {
      const el = document.createElement("span");
      el.className = "pstage";
      // A flat link is scale-free, as a lane's is: the node's size is the stylesheet's
      // alone (`--nd` on `.pladder`) and no geometry is written from here.
      el.appendChild(makeLink(2, 1, 1));
      el.appendChild(makeNode());
      const name = document.createElement("b");
      name.className = "pname";
      el.appendChild(name);
      const fact = document.createElement("i");
      fact.className = "pfact";
      el.appendChild(fact);
      return el;
    },
    update: (el, c) => {
      el.className = `pstage ${c.st}${c.newphase ? " newphase" : ""}${c.first ? " nolink" : ""}`
        + `${c.walked && !c.first ? " walked" : ""}${c.box ? " box" : ""}`;
      if (c.newphase) el.dataset.ph = c.ph; else el.removeAttribute("data-ph");
      setText(el.querySelector(".pname"), c.name);
      setText(el.querySelector(".pfact"), c.fact);
      const node = el.querySelector(".node");
      setNode(node, nodeState(c.st));
      setArc(node, c, false, 0);
    },
  });

  setText($("p-now"), p.now || "—");
  setText($("p-next"), p.next);
  // A held press prints the command that lifts it, as the estate's off sheet prints its own:
  // a hold is lifted by hand, by someone who has read why it is there.
  $("p-note-k").classList.toggle("hidden", !p.lift);
  $("p-note").classList.toggle("hidden", !p.lift);
  setText($("p-note"), p.lift);

  let bl = band.querySelector(".pblind");
  if (p.away && !bl) {
    bl = document.createElement("p");
    bl.className = "pblind";
    band.querySelector(".psay").after(bl);
  } else if (!p.away && bl) { bl.remove(); bl = null; }
  if (bl) setText(bl, p.away);
}

// ── the shelf's host half ─────────────────────────────────────────────────────
// Six chips off one payload. Each is ONE LINE while it is healthy and grows in
// place when it is not — which is strictly more visible than the old columns,
// where the cleanup rows fell below the 1080 fold the moment CI ran.
function renderHostShelf(d, m) {
  const dep = d.deploy ?? {};
  const gc = d.gc ?? {};
  // The OLDEST receipt, kept as its ISO stamp: `agoStr` takes an ISO, and handing it
  // seconds converted it twice (`Date.parse(<number>)`), which is where the NaN came in.
  const gcAts = Object.values(gc).map((g) => g?.at).filter((t) => ageSeconds(t) != null);
  const gcOldest = gcAts.length
    ? gcAts.reduce((a, b) => (Date.parse(b) < Date.parse(a) ? b : a)) : null;
  const jobs = d.backups?.jobs ?? {};
  const stamped = Object.entries(jobs).filter(([, t]) => t != null);
  const hostAge = agoStr(d.collected_at);

  shelfSet("estate", {
    name: "estate", age: hostAge,
    val: dep.quarantined ? "quarantined" : m.inStepMain === false ? "behind" : "in step",
    // "fallback": the poke converges hosts in seconds after a deploy FF (ADR-0008
    // amendment) — this timer is only the net under it. The bare word "pull" read as
    // "next convergence" and cost a false alarm on 2026-08-13.
    note: [shortSha(dep.applied) ?? "?",
           m.nextPull ? `fallback pull ${fmtT(m.nextPull)}` : null].filter(Boolean).join(" · "),
    cls: dep.quarantined ? "bad" : "",
  });

  const mrs = m.forge?.mrs;
  shelfSet("forge", {
    name: "forge", age: hostAge,
    val: mrs ? `${mrs.open} MR${mrs.open === 1 ? "" : "s"}` : "no MR data",
    note: m.forge?.gate_typical_s
      ? `gate median ~${fmtDur(m.forge.gate_typical_s)}` : "open on the forge",
    cls: mrs ? "" : "warn",
  });

  // ── update everything: the shelf's one CONTROL, and where the press stands ───
  // The tile is the press's entry, drawn (`pressChip`, above). It read the OLD press's
  // record — `update_press`, a run's verdict and its age — until 2026-11-15, when that
  // press's units went and the record stopped moving.
  updateBase = pressChip(d.press ?? null);
  paintUpdateChip();

  if (stamped.length) {
    const [svc, t] = stamped.reduce((a, b) => (b[1] < a[1] ? b : a));
    const iso = new Date(t * 1000).toISOString();
    const h = ageSeconds(iso) / 3600;
    const missing = Object.entries(jobs).filter(([, x]) => x == null).map(([n2]) => n2);
    // The 26h dead-man shape (the backups_nightly heartbeat): one silent night runs
    // hot, two go bad. Gatus stays the pager; this is the wall's read of the night.
    shelfSet("backups", { name: "backups", age: agoStr(iso),
      val: `all ${Object.keys(jobs).length}`,
      note: missing.length ? `no stamp yet: ${missing.join(", ")}` : `oldest ${svc}`,
      cls: h >= 50 ? "bad" : (h >= 26 || missing.length) ? "warn" : "" });
  } else {
    // Day one: stamps accrue from the next nightly window. No hue — severity would be
    // a lie when there is nothing to age, and the heartbeat guards real misses.
    shelfSet("backups", { name: "backups", val: `${Object.keys(jobs).length || "no"} jobs`,
      note: "no stamps yet — they accrue from the next nightly window" });
  }

  const freed = Object.values(gc).reduce((a, g) => a + (g?.freed_b ?? 0), 0);
  const held = Object.entries(gc).filter(([, g]) => g && g.status !== "ok").map(([h2]) => h2);
  shelfSet("cleanup", { name: "cleanup",
    age: gcOldest ? agoStr(gcOldest) : "?",
    val: held.length ? `held · ${held.join(", ")}` : `${gib(freed)} GB`,
    note: `${Object.keys(gc).length} hosts reporting`,
    cls: held.length ? "bad" : "" });
}

// A hot box with an EMPTY board is the wall lying by omission: if a human joins
// "cpu 96%" to "these jobs are running", then absence has to mean absence. Say it
// instead — this is also how a producer that quietly stopped reporting surfaces.
function hotAndEmpty(d, laneCount) {
  if (laneCount) return "";
  const hot = [];
  if ((d.cpu_pct ?? 0) >= 85) hot.push("cpu");
  if ((d.mem?.used_pct ?? 0) >= 90) hot.push("memory");
  return hot.length
    ? `msa2 ${hot.join(" + ")} busy — nothing on the board claims it` : "";
}

// ── the spine verdict, which two clocks share ────────────────────────────────
// The estate poll is 60 s, but the verdict's WORDING depends on the press, which
// moves on the 5 s host poll. Keep the last estate read so a press transition can
// repaint the caption without refetching anything.
let lastEstate = null;
// The station that keeps the services off right now, as of the last host poll, or null.
let pressOffAt = null;

// ⭐ A VERDICT THAT SCALES TO 61/61. Naming every down check was right for the two or
// three this estate usually loses and catastrophic at scale: 61 names is 10 wrapped
// lines of 11px uppercase, which is a texture, not a reading — the exact failure 61
// unlabelled dashes had before the groups were named. Measured during Daniel's msa2
// reboot rounds, 2026-08-23.
//
// So the wording follows the count. Few down: NAME them, because at three metres a red
// tooth is not identifiable and the name is the only way to know which. Many down: the
// teeth and their reddened group labels already say WHICH — what a human needs then is
// the shape of the damage, biggest corner first. `all in deploy` rather than
// `deploy 5` when one group holds it all: the count is already in "5 down".
const NAME_DOWN_UPTO = 4;

function downShape(down) {
  const by = new Map();
  for (const r of down) {
    const g = r.group || "—";
    by.set(g, (by.get(g) ?? 0) + 1);
  }
  const groups = [...by].sort((a, b) => b[1] - a[1]);
  if (groups.length === 1) return `all in ${groups[0][0]}`;
  const top = groups.slice(0, 3).map(([g, n]) => `${g} ${n}`).join(" · ");
  return groups.length > 3 ? `${top} · +${groups.length - 3} more` : top;
}

function paintSpineVerdict(knownCount, down) {
  const verdict = $("spine-verdict");
  // ⭐ The press stops every service ON PURPOSE, so Gatus reddens on purpose — the old
  // press's own note called it "a red storm (accepted)". A wall that screams through the
  // expected half of its biggest job teaches you to ignore it, so while a part in flight
  // stands at a station that says it keeps the services off, the verdict EXPLAINS the reds
  // instead of alarming at them, in that station's own words. Nothing is hidden: every red
  // tooth still shows, and at any other station reds alarm normally. It rests on what a
  // station says of itself and no longer on its place in one ladder, so a snapshot before
  // the span and the minutes of turning green after it are covered by the stations that
  // say so ([[press-own-waits-read-as-faults]]). It ends with the run: a part that is gone
  // is told as ended by the press's entry, and the reds alarm again.
  const expected = pressOffAt != null && down.length > 0;
  verdict.classList.toggle("bad", down.length > 0 && !expected);
  setText(verdict, expected
    ? `${down.length} down · expected — the press: ${pressOffAt.say ?? pressOffAt.name}`
    : down.length
      ? `${down.length} down · ${down.length <= NAME_DOWN_UPTO
            ? down.map((r) => r.name).join(", ") : downShape(down)}`
      : `${knownCount} checks · all green`);
}

function repaintSpineVerdict() {
  if (!lastEstate) return;
  const known = lastEstate.filter((r) => r.ok !== null);
  paintSpineVerdict(known.length, known.filter((r) => !r.ok));
}

// The LAN wire's ceiling. Static and real, which is exactly what makes it ringable.
const LAN_CEILING_BPS = 1e9;

// ---------------------------------------------------------------- offline + self-reload

const upState = { host: true, omada: true, estate: true };
function markUp(k) { upState[k] = true; refreshBanner(); }
function markDown(k) { upState[k] = false; refreshBanner(); }
function refreshBanner() {
  $("offline").classList.toggle("hidden", Object.values(upState).some(Boolean));
}

// The always-on wall must pick up merged PRs by itself.
//
// ⭐ Watch EVERY file the page is made of, not just its HTML. This polled only `/`
// until 2026-08-03, which meant a PR touching app.js or app.css and NOT index.html
// never reached the always-on wall at all — the panel just kept running last week's
// script until something unrelated happened to change the markup. Found the hard way:
// the demand gate's page half landed, and the wall went on polling through the night
// on the old code, with nothing anywhere saying so.
//
// ⭐⭐ And watch the CONTENT, not the ETag — changed 2026-08-22, from a measurement.
// nginx serves this pod's files out of the nix store, where every mtime is zeroed, so
// `last-modified` is permanently `Thu, 01 Jan 1970 00:00:01` and nginx's default ETag
// (`"<hex mtime>-<hex length>"`) collapses to `"1-<hex length>"`. The reload trigger
// was therefore the file's BYTE COUNT alone: any edit that happened to preserve length
// would never have reached the wall, and — exactly like the 2026-08-03 miss — nothing
// anywhere would have said so. Hashing what we fetched has no such blind spot.
//
// The cost is four GETs instead of four HEADs every five minutes — the four files whole
// (`wc -c` them) — on a 1 Gbit LAN, against a whole class of silent staleness. None of them are /api/*
// routes, so this still costs no demand and keeps no collector awake. wall.js is one of
// the parts: every page loads it, and a change to it must reach the wall like any other
// (check.py's static pass reds a page script whose list does not name it).
const WATCHED = ["/", "/app.js", "/app.css", "/wall.js"];
const pageParts = new Map();
async function pollVersion() {
  let changed = false;
  for (const url of WATCHED) {
    try {
      const text = await (await fetch(url, { cache: "no-store" })).text();
      const h = hash32(text);
      if (pageParts.has(url) && pageParts.get(url) !== h) changed = true;
      pageParts.set(url, h);
    } catch { /* offline banner already covers this */ }
  }
  // One hash over all four parts IS the page's identity, and it is what the build
  // marker prints — so "which version am I looking at" and "has it moved" are the
  // same number, answered from the same bytes, rather than two claims that can drift.
  pageHash = WATCHED.every((u) => pageParts.has(u))
    ? hash32(WATCHED.map((u) => pageParts.get(u)).join("|")) : "?";
  if (changed) location.reload();
  else if (lastHost) renderBuild(lastHost);
}

// ---------------------------------------------------------------- asking, and not
//
// ⭐⭐ These polls are not just reads — since 2026-08-02 they are the DEMAND SIGNAL.
// The pod's nginx records each /api/* request, and the collectors on msa2 run only
// while their feed has been asked for recently (hosts/msa2/hub-demand.nix). So a page
// that stops asking is a host that stops collecting: no OC200 poll, no SNMP sample, no
// GitHub read, nothing. Pausing here is the whole saving.
//
// TWO reasons to stop asking. `document.hidden` — a phone in a pocket, a backgrounded
// desktop tab: instant, exact, and it needs no clock. And the wall's screen switched off:
// powering an output down does NOT set `document.hidden` — the compositor does it and the
// page has no idea — so the wall asks its own box, and a wall that is dark asks the estate
// for nothing. Both live in wall.js, which every page loads: `hubWall.mayAsk()` is the one
// question every page's polls ask.
//
// ⭐ THE SECOND REASON IS THE SCREEN'S REAL STATE, NEVER A CLOCK. Until 2026-08-22 it was
// a quiet window, 00:30–06:25 Berlin, the same two numbers hand-copied into wallpi's night
// blanking in another repo; it went when the wall became a panel that was on or unplugged.
// A wall walked up to at 03:00 and touched shows live numbers, and a wall left lit
// overnight collects all night: a bill, not a fault.
//
// `pollVersion` sits outside all of this: it fetches the page's own files, none of them
// /api/* routes, and it is how a merged PR reaches the wall unattended — a dark one too.

function shouldPoll() {
  return hubWall.mayAsk();
}

// Back from not asking — a phone unlocked, the wall woken, the box's first answer in:
// ask at once, instead of waiting out an interval that never started. (wall.js calls it
// on the screen going dark too, when it asks nothing.)
function resumePolls() {
  if (shouldPoll()) { pollHost(); pollOmada(); pollEstate(); }
}

// One driver per feed. Each checks demand itself rather than being started and stopped,
// so there is exactly one place that decides — and a resumed page polls IMMEDIATELY
// instead of waiting out an interval it never started.
function drive(fn, everyMs) {
  let last = 0;
  const tick = () => {
    if (!shouldPoll()) return;
    const now = Date.now();
    if (now - last < everyMs - 500) return;
    last = now;
    fn();
  };
  tick();
  return setInterval(tick, Math.min(everyMs, 5_000));
}

// ---------------------------------------------------------------- cadences

// The old renderer's per-key session clocks, superseded by forgeMem — cleared
// once so a wall that self-reloads across this deploy carries no dead keys.
try {
  sessionStorage.removeItem("appliedSha");
  sessionStorage.removeItem("applyAt");
} catch { /* private mode */ }

buildDials();
tickClock();
setInterval(tickClock, 1000);
// The view clock. Gated on the same demand question as the pollers — when nobody is
// looking there is nothing to keep smooth — and it re-renders only what is already in
// hand, so a failure here is the page's own and says so.
setInterval(() => {
  if (!lastHost || !shouldPoll()) return;
  try { renderHost(lastHost, true); } catch (err) {
    renderFault(err, [["set-msa2"], "host-age"], [["zone"], "work-age"]);
  }
}, 1000);

wireUpdatePress();
hubWall.onChange(resumePolls);
$("gpu-release")?.addEventListener("click", onReleaseTap);   // a <button>: Enter and Space are native
drive(pollHost, 5_000);
drive(pollOmada, 30_000);
drive(pollEstate, 60_000);
pollVersion();
setInterval(pollVersion, 300_000);

// Coming back to the page (unlocking a phone) must not show a minute of stale panel
// while an interval runs down.
addEventListener("visibilitychange", resumePolls);

