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

// All human-facing times render in Berlin, explicitly: estate hosts (wallpi
// included) run Etc/UTC by convention, so the browser's own zone is UTC on the
// wall — new Date() alone would show a clock two hours wrong to the human in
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
const MACISH = /^([0-9a-f]{2}[:-]){5}[0-9a-f]{2}$/i;

// Clamped at zero: msa2 stamps collected_at from its own clock, so a second or two of
// NTP skew against the browser would otherwise render an age of "-2s".
function ageSeconds(iso) {
  return iso ? Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000)) : null;
}

function agoStr(iso) {
  const s = ageSeconds(iso);
  if (s == null) return "?";
  return s < 90 ? `${s}s ago` : s < 5400 ? `${Math.round(s / 60)}m ago` : `${Math.round(s / 3600)}h ago`;
}

// Grey every instrument a source feeds once its payload outlives ~3x the writer's cadence.
function setAge(ids, ageId, iso, staleAfterS) {
  const age = ageSeconds(iso);
  const el = $(ageId);
  const stale = age == null || age > staleAfterS;
  for (const id of ids) $(id).classList.toggle("stale", stale);
  el.classList.toggle("bad", stale);
  el.textContent = age == null ? "no data" : age < 90 ? `${age}s` : `${Math.round(age / 60)}m old`;
}

function markStale(ids, ageId, why) {
  for (const id of ids) $(id).classList.add("stale");
  $(ageId).textContent = why;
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
function syncList(box, items, { key, create, update }) {
  const want = new Set(items.map(key));
  for (const el of [...box.children]) {
    if (!want.has(el.dataset.key)) el.remove();
  }
  items.forEach((item, i) => {
    const k = key(item);
    let el = [...box.children].find((c) => c.dataset.key === k);
    const fresh = !el;
    if (fresh) { el = create(item); el.dataset.key = k; }
    // Reorder only when the order actually changed — an unconditional insertBefore
    // moves the node, and a moved node restarts its transitions.
    if (box.children[i] !== el) box.insertBefore(el, box.children[i] ?? null);
    update(el, item, fresh);
  });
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
  arc.style.strokeDashoffset = 100 - Math.max(0, Math.min(100, known ? pct : 0));
  // The reading travels with its own ring instead of arriving 0.9 s ahead of it. Both
  // endpoints are numbers the collector supplied and the middle is the needle in
  // transit — but the severity classes above already switched on the TRUE value, so a
  // threshold crossing is never late.
  tweenReading(fig.querySelector(".val"), val);
  fig.querySelector(".suf").textContent = suf;
  fig.querySelector(".dabs").textContent = abs;

  // The range mark: a faint tick further round the same ring. The GAP between the arc
  // and the tick IS the spread — one instrument carrying two facts, rather than a
  // second ring for something that has no capacity of its own.
  const el = fig.querySelector(".mark");
  if (el) {
    const show = mark != null && Number.isFinite(mark) && known;
    el.style.opacity = show ? "" : "0";
    if (show) el.style.strokeDashoffset = 100 - Math.max(0, Math.min(100, mark));
  }
}

// A reading walks to its new value over the same 0.9 s the arc takes. Non-numeric
// readings (the em-dash of a blank dial) swap instantly: there is nothing to travel.
const tweens = new Map();
function tweenReading(el, val) {
  const to = Number(val);
  const from = parseFloat(el.textContent);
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
    const k = Math.min(1, (t - t0) / 900);
    el.textContent = (from + (to - from) * ease(k)).toFixed(dp);
    if (k < 1) tweens.set(el, requestAnimationFrame(step));
    else el.textContent = val;          // land on the collector's own string
  };
  tweens.set(el, requestAnimationFrame(step));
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
  $("clock").textContent = t.slice(0, 5);
  $("date").textContent = now.toLocaleDateString("en-GB",
    { weekday: "long", day: "numeric", month: "long", timeZone: TZ });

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

async function pollEstate() {
  let eps;
  try {
    eps = await getJSON("/api/estate");
    markUp("estate");
  } catch {
    markStale(["spine"], "estate-age", "unreachable");
    markDown("estate");
    return;
  }
  try {
    const rows = eps.map((e) => ({
      key: e.key || e.name || "?",
      name: e.name || e.key || "?",
      group: e.group || "",
      ok: (e.results && e.results.length) ? e.results[e.results.length - 1].success : null,
    }));

    let group = null;
    for (const r of rows) {
      r.newgroup = group !== null && r.group !== group;
      group = r.group;
    }
    // A tooth that flips green->red now GROWS (height transitions, app.css) instead of
    // being replaced by a different node that was always red.
    syncList($("teeth"), rows, {
      key: (r) => r.key,
      create: () => document.createElement("span"),
      update: (el, r) => {
        const cls = r.ok === null ? "unknown" : r.ok ? "" : "down";
        el.className = `tooth ${cls}${r.newgroup ? " newgroup" : ""}`;
        el.title = r.key;
      },
    });

    const known = rows.filter((r) => r.ok !== null);
    const down = known.filter((r) => !r.ok);
    const verdict = $("spine-verdict");
    verdict.classList.toggle("down", down.length > 0);
    verdict.textContent = down.length
      ? `${down.length} down · ${down.map((r) => r.name).join(", ")}`
      : `${known.length} checks · all green`;

    $("spine").classList.remove("stale");
    $("estate-age").textContent = "";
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
// NOWHERE (the map below classifies it away), and the queue keeps only major
// jobs + daily-or-rarer kestra flows — WINDOWED to the next hour since
// 2026-08-04 (round 4): the day belongs to the agenda page; this card answers
// what is about to touch the box. A timer the map doesn't know still
// surfaces raw as major (self-surfacing, never silently hidden).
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
  // major — can slow the box / pauses services; these render.
  "estate-gc.timer": { label: "estate cleanup", impact: "frees old generations + images", major: true },
  "fstrim.timer": { label: "SSD trim", impact: "brief I/O load", major: true },
  "speedtest.timer": { label: "WAN speed baseline", impact: "line saturated ~1 min", major: true },
  "nixcache-build.timer": { label: "nixcache builder", major: true, runningOnly: true },
  // known-routine plumbing — classified so it renders NOWHERE (neither queue
  // nor running); an unlisted unit is NOT plumbing and surfaces as major.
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

// A kestra trigger joins the queue at hourly-or-rarer cadence (Daniel
// 2026-08-04: "everything thats 60min+ gets a row" — taskmesh-sync entered
// running-now unannounced under the old sub-DAILY rule). An hour is an event;
// minutes are plumbing: only the MINUTE field decides — a wildcard/step/list
// there means more than once an hour, out; a fixed minute is in, hour ranges
// and all ("0 0-2,5-23" is the hourly sync shape).
// Unknown/missing cron stays visible (self-surfacing). Running executions are
// NOT filtered — real work shows regardless of its schedule.
function subHourly(cron) {
  if (!cron) return false;
  const f = String(cron).trim().split(/\s+/);
  if (f.length < 2) return false;
  return /[*/,-]/.test(f[0]);
}

const fmtT = (s) => new Date(s * 1000).toLocaleTimeString("de-DE",
  { hour: "2-digit", minute: "2-digit", timeZone: TZ });

// The schedule's window. One hour, not the day: the agenda page owns the day,
// and a wall card listing tomorrow 05:05 at noon was schedule cosplay.
const SCHED_WINDOW_S = 3600;

// -> { running, queue } — everything that renders is load-relevant;
// classification happened above. Pipelines render NOWHERE here since the strip
// redesign — running AND queued, they are the in-flight zone's whole subject
// (one fact, one instrument), and deploy APPLY is its landing strip.
function jobRows(d) {
  const now = Date.now() / 1000;
  const timers = (d.timers ?? []).filter((t) => t.unit);
  const running = [];
  const queue = [];

  // Minutes only: nobody reads seconds from the sofa. NB `asMin` takes a
  // DURATION; the file's other helper, `mins`, takes an epoch — two functions
  // of the same name would be a trap worth avoiding.
  const asMin = (s) => Math.max(0, Math.round(s / 60));

  // Backups collapse into ONE row either way. While any snapshot runs, name
  // the actual services (kopia_active); the rest of the day it's one queued
  // line for the whole window.
  const kopia = (d.kopia_active ?? []).filter(
    (u) => u.endsWith(".service") && u !== "kopia-connect.service");
  const backupTimers = timers.filter((t) => t.unit.startsWith("kopia-backup-"));
  if (kopia.length || backupTimers.some((t) => t.running)) {
    const names = kopia.map((u) => u.replace("kopia-backup-", "").replace(".service", ""));
    running.push({ label: `backup: ${names.join(", ") || "…"}` });
  } else if (backupTimers.length) {
    const at = Math.min(...backupTimers.map((t) => t.next).filter(Boolean));
    if (Number.isFinite(at) && at < now + SCHED_WINDOW_S) {
      queue.push({ at, label: `nightly backups · ${backupTimers.length} services`,
        impact: "services pause briefly" });
    }
  }

  for (const t of timers) {
    if (t.unit.startsWith("kopia-backup-")) continue;
    const k = TIMERS[t.unit];
    if (k && !k.major) continue; // known-routine plumbing: renders nowhere
    const row = { label: k ? k.label : t.unit.replace(/\.timer$/, ""),
      impact: k?.impact ?? "", raw: !k };
    if (t.running) running.push(row);
    else if (!k?.runningOnly && t.next && t.next < now + SCHED_WINDOW_S) {
      queue.push({ ...row, at: t.next });
    }
  }

  // Not timer-driven, but very much running work when active. The CI rows that
  // used to join them (2026-08-02) render on the zone's pipes now; kestra flows
  // are the box's own work and stay.
  for (const j of d.kestra_jobs?.running ?? []) {
    running.push({ label: `kestra: ${j.flow ?? j.id ?? "?"}` });
  }

  for (const j of d.kestra_jobs?.next ?? []) {
    if (subHourly(j.cron)) continue; // minute-cadence plumbing out, hourly+ in
    if (j.at && j.at < now + SCHED_WINDOW_S) {
      queue.push({ at: j.at, label: `kestra: ${j.flow ?? "?"}`, impact: j.impact ?? "" });
    }
  }

  queue.sort((a, b) => a.at - b.at);
  return { running, queue };
}

// The column is one budget again, measured on a 1080p wall with the harness:
// running is capped, attention is capped, and under pressure the schedule
// yields first, then the queue — whatever is cut is COUNTED, never dropped.
const COLUMN_ROWS = 16;
const RUNNING_CAP = 6;
const SCHED_FLOOR = 3;

const dayOf = (s) => new Date(s * 1000).toLocaleDateString("en-GB", { timeZone: TZ });

const moreRow = (label) => `
    <div class="jobrow more"><span class="when"></span>
      <span class="what">${esc(label)}</span>
      <span class="impact"></span></div>`;

function renderJobs(all, attRows) {
  const shownRun = all.running.slice(0, RUNNING_CAP);
  const runHidden = all.running.length - shownRun.length;
  const pool = Math.max(0, COLUMN_ROWS - attRows
    - shownRun.length - (runHidden > 0 ? 1 : 0));
  const sched = all.queue.slice(0, Math.max(SCHED_FLOOR, pool));
  const schedHidden = all.queue.length - sched.length;

  // A section only exists while it has rows — no empty labelled shelves.
  $("running-legend").classList.toggle("hidden", all.running.length === 0);
  const runRows = shownRun.map((r) => ({ key: r.label, ...r }));
  if (runHidden > 0) runRows.push({ key: "\u0000more", more: `+${runHidden} more running` });
  syncList($("jobs-running"), runRows, {
    key: (r) => r.key,
    create: () => {
      const el = document.createElement("div");
      el.innerHTML = '<span class="when"><span class="pulse"></span></span>'
        + '<span class="what"></span><span class="impact"></span>';
      return el;
    },
    update: (el, r) => {
      el.className = r.more ? "jobrow more" : "jobrow running";
      el.querySelector(".what").textContent = r.more ?? r.label;
      el.querySelector(".impact").textContent = r.more ? "" : (r.impact ?? "");
      el.querySelector(".pulse").classList.toggle("hidden", !!r.more);
    },
  });

  // Even a one-hour window can cross midnight (23:30 backups at 00:05), and
  // "00:05" under "23:30" reads as rows out of order. Mark the turn.
  const today = dayOf(Date.now() / 1000);
  let day = today;
  $("sched-legend").classList.toggle("hidden", all.queue.length === 0);
  // The daybreak is a row in its own right here rather than markup glued in front of
  // the next one — a reconciler needs every child to be keyed, and a separator that
  // rides inside a sibling cannot be.
  const schedRows = [];
  for (const r of sched) {
    const d2 = dayOf(r.at);
    if (d2 !== day) schedRows.push({ key: `brk|${d2}`, daybreak: "tomorrow" });
    day = d2;
    schedRows.push({ key: `${r.at}|${r.label}`, ...r });
  }
  if (schedHidden > 0) {
    schedRows.push({ key: "\u0000more", more: `+${schedHidden} more this hour` });
  }
  syncList($("jobs-sched"), schedRows, {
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
      el.className = `jobrow${r.more ? " more" : r.raw ? " raw" : ""}`;
      el.querySelector(".when").textContent = r.more ? "" : (r.when ?? fmtT(r.at));
      el.querySelector(".what").textContent = r.more ?? r.label;
      el.querySelector(".impact").textContent = r.more ? "" : (r.impact ?? "");
    },
  });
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
//     (serialized one job per stage, ci/forge-gate.yml, so the cells ARE the
//     gates), MR checks, image builds. Queued pipelines
//     draw quiet in place (waiting for nixci's serial slots is a fact worth
//     seeing, not motion) — nothing live is ever hidden.
//   * The LANDING is its own strip — gate ✓ · estate · soak — because after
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

// The delivery row, split into a build half and an update half so syncList can keep
// the node across polls. The label is the key: it is the row's identity on every card
// that uses this shape (estate/forge, the press ladder, the builder targets, the gc
// hosts), and those labels are already unique within their box.
function buildDelivRow() {
  const row = document.createElement("div");
  const l = document.createElement("span");
  l.className = "dlabel";
  const v = document.createElement("span");
  v.className = "dval";
  const n = document.createElement("span");
  n.className = "dnote";
  row.append(l, v, n);
  return row;
}

function fillDelivRow(row, { label, value, note = "", cls = "", pulse = false }) {
  row.className = "delivrow" + (cls ? ` ${cls}` : "");
  row.querySelector(".dlabel").textContent = label;
  const v = row.querySelector(".dval");
  v.textContent = "";
  if (pulse) v.appendChild(document.createElement("i")).className = "pulse inline";
  v.appendChild(document.createTextNode(value));
  row.querySelector(".dnote").textContent = note;
  return row;
}

// -> the rows a card wants, reconciled into it. Callers collect an array instead of
// clearing the box and appending, so a value that changes now transitions in place.
function syncDelivRows(box, rows) {
  syncList(box, rows, {
    key: (r) => String(r.key ?? r.label),
    create: buildDelivRow,
    update: (el, r) => fillDelivRow(el, r),
  });
}

// Exceptions are capped, because a wall panel that prints eight problems has
// stopped being readable at three metres.
const EXCEPTION_CAP = 3;

// The landed line's lap after a verified landing — cut from 30 min on 2026-08-11
// (Daniel, the day the zone shipped: "soak should be over by now and the train
// should disappear"). The applied sha keeps its permanent home on the ledger.
const LANDED_WARM_S = 10 * 60;
const DEFAULT_SOAK_S = 5 * 60;   // the flat landing soak (ADR-0069)
// A finished pipeline holds its ✓/red lap this long ([[hub-ci-done-strips]]) —
// long enough to be seen from the sofa, short enough that the zone stays "now".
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
//   pipes:    pipeline id -> stage names last seen on its LIVE walk, so a done lap
//             can complete the engraved cells in place ([[hub-ci-done-strips]])
//   done:     pipeline id -> epoch this session first saw it FINISHED (the lap clock)
function loadMem() {
  try {
    const m = JSON.parse(sessionStorage.getItem("forgeMem") || "{}");
    return { seen: m.seen || {}, baseline: m.baseline ?? null,
             behindAt: m.behindAt ?? null,
             pipes: m.pipes || {}, done: m.done || {} };
  } catch {
    return { seen: {}, baseline: null, behindAt: null, pipes: {}, done: {} };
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

// Serial gate stages run 5-20 s each: the wall speaks seconds below 90 and
// minutes above, rather than flooring an 8-second job to "0m".
const fmtDur = (s) => (s < 90 ? `${Math.max(0, Math.round(s))}s`
  : `${Math.floor(s / 60)}m`);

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

  // Collector stages -> a strip's cells. An active cell fills against its own
  // job's norm and glides to the norm's endpoint; without one it pulses full
  // ("active, progress unknown" — the house convention). Queued work waits.
  const cells = (stages) => (stages ?? []).map((s) => {
    const j = s.job;
    const c = { name: s.name, st: s.st };
    if (s.st === "on" && j?.typical_s && j.since) {
      c.fill = Math.min(95, ((now - j.since) / j.typical_s) * 100);
      c.eta = j.since + j.typical_s;
      c.cap = 95;
    }
    return c;
  });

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
    if (st.length) bits.push(`${Math.min(doneN + 1, st.length)}/${st.length}`);
    return bits.join(" · ");
  };

  const pipeStrip = (r, label) => {
    const queued = QUEUED.includes(r.status);
    // Remember the walk's engraved stations while we can see them: the done lap
    // completes THESE cells in place once the pipeline finishes.
    if (r.id != null && r.stages?.length) {
      mem.pipes[r.id] = r.stages.map((s) => s.name);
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
    strips.push(pipeStrip(gatePipe, `gate · ${shortSha(gatePipe.sha ?? main) ?? "main"}`));
  } else if (gateRed) {
    const f = forge.failing[0];
    strips.push({ key: "gate-red", cls: "bad",
      label: `gate · ${shortSha(f.sha ?? main) ?? "main"}`,
      cells: [{ name: "gate", st: "bad" }],
      note: `failed #${f.iid}` });
  } else if (unverified > 0) {
    strips.push({ key: "gate-wait", label: `gate · ${shortSha(main) ?? "main"}`,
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

  // -- done laps ([[hub-ci-done-strips]]): ci-stats v4 ships `recent` — finished
  // pipelines, already judged (no canceled, no buried reds, never the gate ref).
  // Same strip key as the live walk, so the persistent DOM node completes IN
  // PLACE: cells the session watched fill to a whispered green, the note flips to
  // the verdict. The lap clock is OURS (first-seen-finished), not the collector's
  // — a wall waking mid-window must still grant a full lap.
  const liveIds = new Set(rows.flatMap((p) => (p.running ?? []).map((r) => r.id)));
  for (const p of rows) {
    for (const r of p.recent ?? []) {
      if (r.id == null || liveIds.has(r.id)) continue;
      if (mem.done[r.id] == null) mem.done[r.id] = now;
      if (now - mem.done[r.id] > DONE_LAP_S) continue;
      const ok = r.status === "success";
      const names = mem.pipes[r.id] ?? [];
      strips.push({ key: `p${r.id}`, label: `${p.project} · ${refPretty(r)}`,
        cls: ok ? "done" : "bad",
        cells: ok
          ? (names.length ? names : ["done"]).map((n) => ({ name: n, st: "ok" }))
          : [{ name: "failed", st: "bad" }],
        note: ok ? `✓ passed · ${fmtT(r.at)}`
          : `failed #${r.iid ?? "?"} · ${fmtT(r.at)}` });
    }
  }
  // The lap clocks and remembered walks would otherwise grow one key per pipeline
  // forever — sessionStorage is small and the ids never recur.
  for (const [id, at] of Object.entries(mem.done)) {
    if (now - at > 2 * DONE_LAP_S) { delete mem.done[id]; delete mem.pipes[id]; }
  }
  for (const id of Object.keys(mem.pipes)) {
    if (!liveIds.has(Number(id)) && mem.done[id] == null) delete mem.pipes[id];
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
    const cells = (s.acts ?? []).map((a) => {
      const c = { name: a.name, st: a.st };
      if (a.st === "on") {
        // ⭐ These fills may reach 100, unlike the CI cells' 95 cap — different
        // denominators. A CI cell fills against a NORM (median duration: past it
        // the job is slower, not done, and 100 would lie), but k/n is counted
        // work and `eta` here is a KNOWN deadline (the quiescence gate): past
        // either, the wait/work genuinely is complete and the act is only
        // waiting to be collected — full + pulsing, not parked at 95
        // (Daniel 2026-08-12: "bars that should show completed stop just short").
        if (a.k != null && a.n) {
          c.fill = Math.min(100, (a.k / a.n) * 100);
        } else if (a.since != null && a.eta > a.since) {
          c.fill = Math.max(0, Math.min(100, (100 * (now - a.since)) / (a.eta - a.since)));
          c.eta = a.eta;
          c.cap = 100;
        }
      }
      return c;
    });
    const cur = (s.acts ?? []).find((a) => a.st !== "done") ?? null;
    // The session's DATE is for humans; its hash tail is an id and ids are not
    // for the wall (Daniel 2026-08-12) — the strip key keeps the full identity.
    const bits = [s.session.slice(0, 10)];
    if (cur?.st === "bad") bits.push(`${cur.name} failed`);
    else if (cur?.k != null && cur.n) bits.push(`track ${cur.k}/${cur.n}`);
    else if (cur?.st === "on") {
      bits.push(cur.name + (cur.since != null ? ` ${fmtDur(now - cur.since)}` : ""));
    } else if (cur?.st === "wait" && cur.since != null) {
      bits.push(`${cur.name} queued ${fmtDur(now - cur.since)}`);
      // The notes act is claude-lane work: a parked one under an active usage
      // gate names the gate (Daniel 2026-08-12: "did we account for that?"),
      // so a budget hold never reads as a stuck scanner.
      if (cur.name === "notes") bits.push(...gateNote(d.obsidianai?.gate, now));
    }
    strips.push({ key: `rec-${s.session}`,
      cls: cur?.st === "bad" ? "bad" : cur?.st === "wait" ? "queued" : "",
      label: `rec · ${s.channel ?? s.repo ?? "?"}`, cells,
      note: bits.join(" · ") });
  }

  // -- obsidianai's bots ([[obsidianai-wall-card]]): one strip per open message
  // job, and the walks DIFFER by kind — a voice message is transcribe → reply
  // (two chained db jobs, joined collector-side), a text message is reply
  // alone, digests/briefings their own single station. Same pipe device, no
  // fills: these stages have no honest numerator (a Claude reply has no
  // denominator), so an active cell pulses full and the note carries elapsed.
  // A pending job draws quiet — the usage-gated lane parking is a fact.
  for (const j of d.obsidianai?.jobs ?? []) {
    const cur = (j.acts ?? []).find((a) => a.st !== "done") ?? null;
    const bits = [j.kind];
    if (cur?.st === "on") {
      bits.push(cur.name + (cur.since != null ? ` ${fmtDur(now - cur.since)}` : ""));
    } else if (cur?.st === "wait") {
      bits.push(`queued${cur.since != null ? ` ${fmtDur(now - cur.since)}` : ""}`);
      if (j.lane === "claude") bits.push(...gateNote(d.obsidianai?.gate, now));
    }
    // The label speaks HUMAN identity, never a kind slug and never an id
    // (Daniel 2026-08-12): the Matrix room's title when the conversation has
    // one, the vault when it is a named one, the service name otherwise.
    const who = j.room ?? (j.vault && j.vault !== "daily" ? j.vault : "obsidianai");
    strips.push({ key: `oai-${j.id}`,
      cls: cur?.st === "wait" ? "queued" : "",
      label: `oai · ${who.slice(0, 26)}`,
      cells: (j.acts ?? []).map((a) => ({ name: a.name, st: a.st })),
      note: bits.join(" · ") });
  }

  // -- the landing strip: gate ✓ · estate · soak — the delivery tail of the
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
    soak = { fill: Math.min(100, (100 * settleAge) / DEFAULT_SOAK_S),
      eta: mem.seen[applied] + DEFAULT_SOAK_S,
      note: `soak ${Math.floor(settleAge / 60)} / ${DEFAULT_SOAK_S / 60} min` };
    landingLabel = `${shortSha(applied) ?? "?"} · landed`;
  }
  const behindLong = behindPull && mem.behindAt != null
    && now - mem.behindAt > PULL_OVERDUE_S;
  if (dep.quarantined || applying || behindPull || soak) {
    const estate = dep.quarantined ? { name: "estate", st: "bad" }
      : soak ? { name: "estate", st: "done" }
      : { name: "estate", st: "on" };
    const soakCell = !soak ? { name: "soak", st: "wait" }
      : { name: "soak", st: "on", fill: soak.fill, eta: soak.eta, cap: 100 };
    strips.push({ key: "landing",
      cls: dep.quarantined ? "bad" : behindLong ? "warn" : "",
      label: dep.quarantined
        ? `${shortSha(dep.quarantined) ?? "?"} · quarantined`
        : landingLabel ?? `${shortSha(deploySha ?? applied) ?? "?"} · landing`,
      cells: [{ name: "gate", st: "done" }, estate, soakCell],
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
  for (const noteStr of d.degraded ?? []) {
    out.push({ label: "feeds", value: String(noteStr).slice(0, 34), cls: "warn" });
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

  // ⭐ Re-anchor from where the EYE last saw it, not from the payload. Hard-setting the
  // bar to truth on every render is a snap-then-glide — twelve times a minute at the
  // 5 s poll, and once a second now that the view clock re-renders — and that snap is
  // most of what reads as "jumpy" from the sofa. Within CATCHUP_MAX the bar stays where
  // it is drawn and the transition is merely re-aimed, so it WALKS to the new value.
  // Backwards drift is held rather than followed: progress that reverses a percent
  // because two polls disagree is stutter, not information. A gap too large to be drift
  // still snaps — that is a real reshape and pretending otherwise would be the lie.
  const shown = live ? renderedPct(f) : truth;
  const start = (live && f.dataset.live === "1" && Math.abs(shown - truth) <= CATCHUP_MAX)
    ? Math.max(shown, truth) : truth;

  f.style.transition = "none";
  f.style.width = `${start}%`;
  f.dataset.live = live ? "1" : "";
  if (glide && live && seg.eta > nowS && (seg.cap ?? 100) > start) {
    void f.offsetWidth;
    // The duration shrinks as the deadline nears, so the bar keeps arriving at the same
    // ABSOLUTE moment however often this is re-aimed.
    f.style.transition = `width ${Math.max(1, Math.round(seg.eta - nowS))}s linear`;
    f.style.width = `${seg.cap ?? 100}%`;
  }
}

function buildStrip(key) {
  const el = document.createElement("div");
  el.className = "strip";
  el.dataset.key = key;
  const label = document.createElement("span");
  label.className = "plabel";
  const cellsBox = document.createElement("div");
  cellsBox.className = "cistrip";
  const note = document.createElement("span");
  note.className = "cinote";
  el.append(label, cellsBox, note);
  return el;
}

// ⭐ Persistent, KEYED DOM. A strip and its cells are created once and updated
// in place: re-inserting a node kills its running width transition — the first
// cell renderer rebuilt everything per poll on detached nodes, and the browser
// skipped the transition on insert, so every bar spawned at its glide TARGET
// ("renovate at almost complete while reading 1/6 min"). Rebuild a strip's
// cells only when its stage NAMES change; reorder only when order changed.
function renderStrips(strips) {
  const glide = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  const nowS = Date.now() / 1000;
  syncList($("strips"), strips, { key: (s) => s.key, create: (s) => buildStrip(s.key),
    update: (el, s) => {
    el.className = `strip${s.cls ? ` ${s.cls}` : ""}`;
    el.querySelector(".plabel").textContent = s.label;
    el.querySelector(".cinote").textContent = s.note;
    const cellsBox = el.querySelector(".cistrip");
    const sig = s.cells.map((c) => c.name).join("|");
    if (el.dataset.sig !== sig) {
      el.dataset.sig = sig;
      cellsBox.textContent = "";
      for (const c of s.cells) {
        const cell = document.createElement("span");
        cell.className = "cistage";
        const body = document.createElement("span");
        body.className = "cibody";
        body.appendChild(document.createElement("i"));
        const name = document.createElement("b");
        name.className = "ciname";
        cell.append(body, name);
        cellsBox.appendChild(cell);
      }
    }
    s.cells.forEach((c, j) => {
      const cell = cellsBox.children[j];
      const st = c.st === "rest" ? "wait" : c.st;
      // `indet` = active with no fill to claim: the sweep, not a full bar.
      cell.className = `cistage ${st}${st === "on" && c.fill == null ? " indet" : ""}`;
      cell.querySelector(".ciname").textContent = c.name;
      setLoad(cell.querySelector("i"), c, glide, nowS);
    });
  } });
}

function renderForge(m) {
  const card = $("card-forge");
  card.classList.toggle("hidden", m.mode === "hidden");
  card.classList.toggle("landed", m.mode === "landed");
  $("forge-line").textContent = m.landedLine;
  renderStrips(m.mode === "live" ? m.strips : []);
}

// The ledger: the delivery system at rest — the standing facts the zone must
// not keep a strip open for. Always rendered, so staleness always has a home.
function renderLedger(d, m) {
  const dep = d.deploy ?? {};
  const rows = [];
  rows.push({ label: "estate",
    value: `${shortSha(dep.applied) ?? "?"} applied`,
    note: [
      m.inStepMain == null ? null : m.inStepMain ? "in step" : "behind",
      // "fallback": the poke converges hosts in seconds after a deploy FF (ADR-0008
      // amendment 2026-08-09) — this timer is only the net under it. The bare word
      // "pull" here read as "next convergence" and cost a false alarm (2026-08-13).
      m.nextPull ? `fallback pull ${fmtT(m.nextPull)}` : null,
    ].filter(Boolean).join(" · "),
    cls: dep.quarantined ? "bad" : "" });
  const mrs = m.forge?.mrs;
  rows.push({ label: "forge",
    value: mrs ? `${mrs.open} MR${mrs.open === 1 ? "" : "s"} open` : "no MR data",
    note: m.forge?.gate_typical_s
      ? `gate ~${Math.max(1, Math.round(m.forge.gate_typical_s / 60))}m` : "",
    cls: mrs ? "" : "warn" });
  syncDelivRows($("ledger-rows"), rows);
}

// ---------------------------------------------------------------- the update press
//
// [[update-one-press]] MR 3 — the wall half of the button. State is /api/host's
// update_press relay (the run's OWN state file, so the wall shows exactly what the
// run says about itself); liveness is the units relay (a run parked at 5.8-reboot has
// a null verdict but no active unit — still "running" to a human, msa2 is mid-reboot).
// The POST carries no credential: nginx injects the bearer server-side and the daemon
// answers 409 while a run is in flight, so a double-tap cannot stack runs.
function renderUpdate(d) {
  const box = $("update-rows");
  const note = $("update-note");
  const btn = $("update-press");
  const up = d.update_press;
  const units = d.units ?? {};
  const busy = ["active", "activating"].includes(units.update_press)
    || ["active", "activating"].includes(units.update_press_resume)
    || (up != null && up.verdict == null && up.point != null);
  const rows = [];
  if (up == null) {
    note.textContent = "no run recorded on this generation";
  } else if (busy) {
    // The live ladder: the state file's points in write order, the current one last.
    const pts = Object.entries(up.points ?? {});
    for (const [pt, detail] of pts) {
      const cur = pt === up.point;
      rows.push({ label: pt,
        value: cur ? String(detail).slice(0, 80) : "✓",
        cls: cur && up.verdict === "red" ? "bad" : "", pulse: cur && up.verdict == null });
    }
    note.textContent = `run started ${agoStr(up.started)} — expect a red storm (accepted)`;
  } else {
    const cls = up.verdict === "green" ? "" : up.verdict === "cancelled" ? "warn" : "bad";
    rows.push({ label: "last run",
      value: `${up.verdict} · ${up.point ?? "?"}`,
      note: agoStr(up.updated), cls });
    note.textContent = String(up.detail ?? "").slice(0, 90) || " ";
  }
  syncDelivRows(box, rows);
  btn.classList.toggle("hidden", busy);
}

// ---------------------------------------------------------------- the Pi builder
//
// ADR-0078 — the Pi lane's wall half: buildpi evals + builds every aarch64 box's
// system and the boxes download, so this section answers "is anything stuck" at a
// glance. Data is /api/host's `pibuilder` relay of buildpi's OWN manifest — live,
// or msa2's cache with its age while the builder is dark (reboot, heavy build).
// The card renders what the manifest says and never re-judges it: red here is the
// manifest's own failed/stale verdict, and the paging copy of that verdict is the
// Gatus `pibuilder` row's.
function renderBuilder(d) {
  const box = $("builder-rows");
  const note = $("builder-note");
  const pb = d.pibuilder;
  const rev = (r) => (r ? String(r).slice(0, 8) : "?");
  const rows = [];
  if (pb == null) {
    syncDelivRows(box, rows);
    note.textContent = "no builder state (unreachable, no cache)";
    return;
  }
  for (const [name, t] of Object.entries(pb.targets ?? {})) {
    let value; let cls = ""; let pulse = false;
    if (t.building) {
      // progress (ADR-0078, buildpi's 60s sidecar) is what separates a slow
      // build from a stuck one — show it verbatim when present.
      value = t.progress
        ? `building ${rev(t.wanted_rev)}: ${String(t.progress).slice(0, 60)}`
        : `building ${rev(t.wanted_rev)}…`;
      pulse = true;
    }
    else if (t.last_error) { value = String(t.last_error).slice(0, 70); cls = "bad"; }
    else if (t.stale) { value = `stale — wants ${rev(t.wanted_rev)}, has ${rev(t.built_rev)}`; cls = "bad"; }
    else if (t.built_rev && !t.served) { value = `built ${rev(t.built_rev)} — awaiting serve`; }
    else if (t.built_rev) { value = `served ${rev(t.built_rev)}`; }
    else { value = "no build yet"; }
    rows.push({ label: name, value, cls, pulse });
  }
  syncDelivRows(box, rows);
  note.textContent = pb.live
    ? `builder state ${agoStr(pb.collected_at ?? pb.fetched_at)}`
    : `builder dark — cached ${agoStr(pb.fetched_at)}`;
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
function renderGc(d) {
  const box = $("gc-rows");
  const rows = [];
  const gc = d.gc ?? {};
  const when = (iso) => {
    const s = ageSeconds(iso);
    return s == null ? "?" : s >= 2 * 86400 ? `${Math.round(s / 86400)}d ago` : agoStr(iso);
  };
  for (const host of ["msa2", "nas", "kopia"]) {
    const g = gc[host];
    if (!g) { rows.push({ label: host, value: "no run yet" }); continue; }
    const ageS = ageSeconds(g.at);
    let value; let cls = ""; let note = when(g.at);
    if (g.status !== "ok") {
      value = `held — ${String(g.reason ?? "see receipt").slice(0, 60)}`; cls = "bad";
    } else if (ageS == null || ageS > GC_OVERDUE_S) {
      value = `overdue — last run ${when(g.at)}`; cls = "bad"; note = "timer dead?";
    } else {
      const parts = [];
      if (g.gens_deleted) parts.push(`${g.gens_deleted} gens`);
      if (g.images_deleted) parts.push(`${g.images_deleted} images`);
      value = `${g.dry_run ? "dry-run — would free" : "freed"} ${gib(g.freed_b ?? 0)} GB`;
      note = [when(g.at), parts.join(" + ")].filter(Boolean).join(" · ");
    }
    rows.push({ label: host, value, cls, note });
  }
  syncDelivRows(box, rows);
}

// Two-tap confirm, self-disarming: the first tap arms for 5 s and says so; only a
// second tap inside the window fires. The verdict (202 pressed / 409 refused, with
// the daemon's reason) shows on the button itself, then the label resets — the
// ladder above takes over as the run's real narration within one 5 s poll.
let pressArmedUntil = 0;

function wireUpdatePress() {
  const btn = $("update-press");
  btn.addEventListener("click", async () => {
    if (Date.now() > pressArmedUntil) {
      pressArmedUntil = Date.now() + 5000;
      btn.textContent = "really? tap again";
      btn.classList.add("armed");
      setTimeout(() => {
        if (Date.now() > pressArmedUntil) {
          btn.textContent = "press update";
          btn.classList.remove("armed");
        }
      }, 5200);
      return;
    }
    pressArmedUntil = 0;
    btn.classList.remove("armed");
    btn.disabled = true;
    btn.textContent = "pressing…";
    let label;
    try {
      const r = await fetch("/api/update/press", { method: "POST", cache: "no-store" });
      const body = await r.json().catch(() => ({}));
      label = r.status === 202 ? "pressed ✓" : String(body.error ?? `refused (${r.status})`).slice(0, 60);
    } catch {
      label = "unreachable";
    }
    btn.textContent = label;
    setTimeout(() => { btn.textContent = "press update"; btn.disabled = false; }, 4000);
  });
}

// Attention lives in the activity column: the delivery's standing debts, capped,
// counted, self-erasing.
function renderAttention(exceptions) {
  $("att-legend").classList.toggle("hidden", exceptions.length === 0);
  // Keyed by label+value: an exception's label alone is not unique (two hosts can
  // both be `reboot`), and a row whose value changed IS a different fact.
  const rows = exceptions.slice(0, EXCEPTION_CAP)
    .map((r) => ({ ...r, key: `${r.label}|${r.value}` }));
  if (exceptions.length > EXCEPTION_CAP) {
    rows.push({ key: "more", label: "",
      value: `+${exceptions.length - EXCEPTION_CAP} more`, cls: "warn" });
  }
  syncDelivRows($("pipe-exceptions"), rows);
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
  const frozen = d.tank?.alive === false;
  const gaps = Object.entries(slots).filter(([, p]) => !p).map(([n]) => n)
    .filter((n) => !(frozen && n === "tank"));
  const bits = [];
  if (frozen) bits.push(`<span class="bad">${esc("tank frozen — nas down?")}</span>`);
  if (gaps.length && pools.length) {
    bits.push(`<span class="hot">${esc(`storage · ${gaps.map((n) => `${n} ?`).join(" · ")}`)}</span>`);
  }
  const el = $("disk-notes");
  el.classList.toggle("hidden", !bits.length);
  el.innerHTML = bits.join("  —  ") || "&nbsp;";
}

// --- the backups line. ONE fact, the oldest last-success across the nightly kopia
// jobs (Daniel's 2026-08-04 shape: one date, never a table). Stamps are touched by
// the job units themselves on a clean window (hosts/msa2/backups.nix) and ship as
// per-job epochs; null = no stamp yet, which is a brand-new job or a fresh stamp
// dir — visible either way, never silently absent. Hue follows the 26h dead-man
// shape (the backups_nightly heartbeat): one silent night runs hot, two go bad.
// Gatus stays the pager; this line is the wall's read of the same night.
function renderBackups(d) {
  const el = $("backup-note");
  const jobs = d.backups?.jobs ?? {};
  const stamped = Object.entries(jobs).filter(([, t]) => t != null);
  const missing = Object.entries(jobs).filter(([, t]) => t == null).map(([n]) => n);
  if (!Object.keys(jobs).length) { el.innerHTML = "&nbsp;"; return; }
  if (!stamped.length) {
    // Day one: stamps accrue from the next nightly window. No hue — severity would
    // be a lie when there is nothing to age, and the heartbeat guards real misses.
    el.innerHTML = esc("backups · no stamps yet · records accrue from the next nightly window");
    return;
  }
  const [svc, t] = stamped.reduce((a, b) => (b[1] < a[1] ? b : a));
  const iso = new Date(t * 1000).toISOString();
  const h = ageSeconds(iso) / 3600;
  const cls = h >= 50 ? "bad" : h >= 26 ? "hot" : "";
  let html = `<span${cls ? ` class="${cls}"` : ""}>${esc(`backups · oldest ${svc} · ${agoStr(iso)}`)}</span>`;
  if (missing.length) html += ` <span class="hot">${esc(`· no stamp yet: ${missing.join(", ")}`)}</span>`;
  el.innerHTML = html;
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
    markStale(["set-msa2", "card-ledger"], "host-age", "unreachable");
    markStale(["card-forge", "card-activity"], "work-age", "unreachable");
    markDown("host");
    return;
  }
  lastHost = d;
  try {
    renderHost(d);
  } catch (err) {
    renderFault(err, [["set-msa2", "card-ledger"], "host-age"],
      [["card-forge", "card-activity"], "work-age"]);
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
  // ~3x the fast lane's ~5s beat, plus the demand gate's wake-up cycle.
  setAge(["set-msa2", "card-ledger"], "host-age", d.collected_at, 30);

  // Thermal load reads on its own scale: 30 °C is cold, 85 °C is the ceiling.
  const t = d.temp_c;
  setDial("cpu", { pct: d.cpu_pct ?? null, val: d.cpu_pct != null ? d.cpu_pct.toFixed(0) : "–", suf: "%" });
  setDial("ram", { pct: d.mem?.used_pct ?? null, val: d.mem ? d.mem.used_pct.toFixed(0) : "–", suf: "%",
    abs: d.mem ? `${gib((d.mem.total_kb - d.mem.available_kb) * 1024)} / ${gib(d.mem.total_kb * 1024)} GB` : "" });
  setDial("temp", { pct: t != null ? ((t - 30) / 55) * 100 : null,
    val: t != null ? t.toFixed(0) : "–", suf: "°", abs: t != null ? "of 85 °C" : "" });

  renderPing(d.netlat);

  renderStorage(d);
  renderBackups(d);
  // The heavy lane's own clock (hoststats v4): collected_at stamps every fast
  // tick now, so it can no longer vouch for disk/pool/backup truth — without
  // this check a dead heavy refresh would hide behind a fresh timestamp
  // (the replacement-signal rule; the omada inventory_at precedent).
  const heavyAge = ageSeconds(d.heavy_at);
  const heavyStale = heavyAge == null || heavyAge > 180;
  $("dial-storage").classList.toggle("stale", heavyStale);
  $("backup-note").classList.toggle("stale", heavyStale);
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
  setAge(["card-forge", "card-activity"], "work-age", d.collected_at, 30);
  renderForge(model);
  renderLedger(d, model);
  renderUpdate(d);
  renderBuilder(d);
  renderGc(d);
  renderAttention(model.exceptions);
  const work = jobRows(d);
  renderJobs(work, Math.min(model.exceptions.length, EXCEPTION_CAP + 1));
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
    markStale(["set-internet", "card-net"], "net-age", "unreachable");
    markStale(["net-facts", "net-talkers", "net-devices"], "inv-age", "unreachable");
    markDown("omada");
    return;
  }
  try {
    setAge(["set-internet", "card-net"], "net-age", d.collected_at, 360);

    // TWO clocks in one payload. The WAN rate is SNMP against the gateway and keeps
    // the 2-min beat; the controller half (client counts, talkers, hardware) is
    // refetched only every `inventoryMaxAge` because the OC200 is a small ARM box
    // that a handshake costs ~60 ms. Those rows therefore grey on their own age —
    // one timestamp over both would have quietly claimed the device rows were as
    // fresh as the dials. `?? collected_at` covers the minutes after a deploy, when
    // the file on disk still predates the split.
    setAge(["net-facts", "net-talkers", "net-devices"], "inv-age",
      d.inventory_at ?? d.collected_at, 900);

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

    const o = d.overview ?? {};
    $("net-facts").textContent = [
      `${o.clients_total ?? "–"} total`, `${o.clients_wireless ?? "–"} wifi`,
      `${o.clients_wired ?? "–"} wired`, `${o.poe_watts ?? "–"} W poe`,
      `${(o.ports_total ?? 0) - (o.ports_available ?? 0)}/${o.ports_total ?? "–"} ports`,
    ].join(" · ");

    const talkers = (d.clients?.top_talkers ?? []).slice(0, 4)
      .map((t) => ({ key: String(t.ip ?? t.name), name: t.name ?? t.ip,
                     rate: `${mbps((t.activity_bps ?? 0) * 8)} Mbps` }));
    // Presence is signal: a quiet line keeps ONE row saying so rather than an empty
    // table that reads as a dead feed.
    if (!talkers.length) talkers.push({ key: "\u0000quiet", name: "quiet", rate: "" });
    syncList($("net-talkers").querySelector("tbody"), talkers, {
      key: (t) => t.key,
      create: () => {
        const tr = document.createElement("tr");
        tr.innerHTML = '<td class="name"></td><td class="num lead"></td>';
        return tr;
      },
      update: (tr, t) => {
        tr.querySelector(".name").textContent = t.name;
        const n = tr.querySelector(".num");
        n.className = t.rate ? "num lead" : "num";
        n.textContent = t.rate;
      },
    });

    // Two columns, not three: the middle cell only ever held the gateway's temperature,
    // and that reading is gone — it was the sole return on elevating the Open API app
    // above Viewer, and the token is the only remote door into the network gear
    // (guards at the top of hosts/msa2/omada-stats/omada_stats.py).
    syncList($("net-devices").querySelector("tbody"), d.devices ?? [], {
      key: (dev) => String(dev.mac ?? dev.ip ?? dev.name),
      create: () => {
        const tr = document.createElement("tr");
        tr.innerHTML = '<td class="name"><span class="tag"></span><span class="dev"></span></td>'
          + '<td class="num"></td>';
        return tr;
      },
      update: (tr, dev) => {
        // Unnamed Omada devices carry their MAC as `name` — the model is the useful
        // label, so fall back to it rather than print a MAC on the wall.
        const label = (!dev.name || MACISH.test(dev.name) || dev.name === dev.mac)
          ? String(dev.model ?? "?").replace(/\s+v[\d.]+$/i, "") : dev.name;
        tr.querySelector(".tag").textContent = dev.type ?? "";
        tr.querySelector(".dev").textContent = label;
        const n = tr.querySelector(".num");
        n.className = `num ${dev.connected ? "lead" : "bad"}`;
        n.textContent = dev.connected ? `${dev.cpu_pct ?? 0}%` : "down";
      },
    });
  } catch (err) {
    renderFault(err, [["set-internet", "card-net"], "net-age"],
      [["net-facts", "net-talkers", "net-devices"], "inv-age"]);
  }
}

// ---------------------------------------------------------------- offline + self-reload

const upState = { host: true, omada: true, estate: true };
function markUp(k) { upState[k] = true; refreshBanner(); }
function markDown(k) { upState[k] = false; refreshBanner(); }
function refreshBanner() {
  $("offline").classList.toggle("hidden", Object.values(upState).some(Boolean));
}

// The always-on wall must pick up merged PRs by itself: poll index.html's ETag and
// reload when it changes (nginx serves `expires -1`, so this is one tiny 304 usually).
// ⭐ Watch EVERY file the page is made of, not just its HTML. This polled only `/`
// until 2026-08-03, which meant a PR touching app.js or app.css and NOT index.html
// never reached the always-on wall at all — the panel just kept running last week's
// script until something unrelated happened to change the markup. Found the hard way:
// the demand gate's page half landed, and the wall went on polling through the night
// on the old code, with nothing anywhere saying so.
//
// None of these are /api/* routes, so this costs no demand and keeps no collector
// awake — three cheap HEADs every five minutes, almost always 304.
const WATCHED = ["/", "/app.js", "/app.css"];
const pageTags = new Map();
async function pollVersion() {
  for (const url of WATCHED) {
    try {
      const r = await fetch(url, { method: "HEAD", cache: "no-store" });
      const tag = r.headers.get("etag");
      if (!tag) continue;
      if (pageTags.has(url) && pageTags.get(url) !== tag) { location.reload(); return; }
      pageTags.set(url, tag);
    } catch { /* offline banner already covers this */ }
  }
}

// ---------------------------------------------------------------- the wall marker
//
// wallpi's kiosk URL carries `?wall=1`. Home has no idle timer — it IS the resting page
// the others return to — but it is where the kiosk starts, so this is where the marker
// gets stashed. sessionStorage, so it survives navigation to /agenda.html within that
// tab and dies with the session; a desktop viewer never sets it and is never affected.
if (new URLSearchParams(location.search).get("wall") === "1") {
  try { sessionStorage.setItem("wall", "1"); } catch { /* private mode: just skip */ }
}

// ---------------------------------------------------------------- the parked cursor
//
// The wall has no mouse: labwc draws a pointer at session start and, with nothing to
// move it, it sits on the clock until someone touches the panel — and it is back after
// every reboot. Hide it until a real mouse moves. `pointerType` is the whole trick:
// touch events must NOT reveal it, or the first tap would restore it permanently.
// (Compositor-side this wants labwc's HideCursor at startup; this covers the browser
// surface, which on the kiosk is the entire screen.)
document.documentElement.classList.add("nocursor");
addEventListener("pointermove", (e) => {
  if (e.pointerType === "mouse") document.documentElement.classList.remove("nocursor");
}, { passive: true });

// ---------------------------------------------------------------- asking, and not
//
// ⭐⭐ These polls are not just reads — since 2026-08-02 they are the DEMAND SIGNAL.
// The pod's nginx records each /api/* request, and the collectors on msa2 run only
// while their feed has been asked for recently (hosts/msa2/hub-demand.nix). So a page
// that stops asking is a host that stops collecting: no OC200 poll, no SNMP sample, no
// GitHub read, nothing. Pausing here is the whole saving.
//
// Two reasons to stop asking, and they are deliberately different:
//
//   * `document.hidden` — a phone in a pocket, a backgrounded desktop tab. Instant,
//     exact, and by far the common case away from the wall.
//   * the QUIET WINDOW — the wall itself. wlopm blanking the panel does NOT set
//     `document.hidden` (the compositor powers the output down; the page has no idea),
//     so without this the always-on kiosk would keep every collector awake all night
//     showing a black screen to an empty room. Scoped to the `?wall=1` marker, because
//     a phone checked at 02:00 must still update.
//
// The clock keeps ticking either way — it is the panel's proof of life, and it costs
// the estate nothing. `pollVersion` keeps running too: it hits `/`, which is NOT a
// demand route, and it is how a merged PR reaches the wall unattended.
// 00:30–06:25 Berlin. The panel blanks 00:30 and wakes 06:30, and the window ends
// FIVE MINUTES EARLY on purpose: the collectors need a cycle to produce anything, so
// asking from 06:25 means the wall lights up on fresh readings instead of on a grey
// panel that fills in over the next minute and a half.
const QUIET = { fromMin: 0 * 60 + 30, toMin: 6 * 60 + 25 };

// Mirrors wallpi's DPMS window (TraceKotae/wallpi, modules/kiosk.nix). A mismatch
// costs a little collection at the edges and nothing else, which is why the number is
// duplicated rather than plumbed across two repos.
function inQuietWindow(now = new Date()) {
  const hhmm = new Intl.DateTimeFormat("en-GB", {
    hour: "2-digit", minute: "2-digit", hour12: false, timeZone: TZ,
  }).format(now);
  const mins = Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5));
  return QUIET.fromMin < QUIET.toMin
    ? mins >= QUIET.fromMin && mins < QUIET.toMin
    : mins >= QUIET.fromMin || mins < QUIET.toMin;      // window crossing midnight
}

function isWall() {
  try { return sessionStorage.getItem("wall") === "1"; } catch { return false; }
}

function shouldPoll() {
  if (document.hidden) return false;
  return !(isWall() && inQuietWindow());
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
    renderFault(err, [["set-msa2", "card-ledger"], "host-age"],
      [["card-forge", "card-activity"], "work-age"]);
  }
}, 1000);

wireUpdatePress();
drive(pollHost, 5_000);
drive(pollOmada, 30_000);
drive(pollEstate, 60_000);
pollVersion();
setInterval(pollVersion, 300_000);

// Coming back to the page (unlocking a phone, waking the wall) must not show a minute
// of stale panel while an interval runs down.
addEventListener("visibilitychange", () => {
  if (!document.hidden && shouldPoll()) { pollHost(); pollOmada(); pollEstate(); }
});

