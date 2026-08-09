// app/hub — the home screen's whole runtime (ADR-0058 mold: vanilla, no framework).
// Three pollers patch the DOM in place: /api/host 10s, /api/omada 30s, /api/estate 60s.
// Staleness is per-instrument and payload-driven: each source carries collected_at, and
// everything it feeds greys itself past ~3x its writer's cadence (hoststats 30s, omada
// ~2min, gatus live) — so "the page is up but a collector is stuck" is visible, not
// silently stale. Built for an always-on kiosk: the offline banner covers a dead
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

// Canvas cannot read CSS custom properties, so the trace pulls the palette out of
// :root once — app.css stays the single source of truth for colour.
const CSS = getComputedStyle(document.documentElement);
const C = {
  ink: CSS.getPropertyValue("--ink-2").trim(),
  dim: CSS.getPropertyValue("--dim").trim(),
  rule: CSS.getPropertyValue("--rule").trim(),
  warn: CSS.getPropertyValue("--warn").trim(),
  alarm: CSS.getPropertyValue("--alarm").trim(),
};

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
  fig.querySelector(".val").textContent = val;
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
  try {
    const eps = await getJSON("/api/estate");
    const rows = eps.map((e) => ({
      key: e.key || e.name || "?",
      name: e.name || e.key || "?",
      group: e.group || "",
      ok: (e.results && e.results.length) ? e.results[e.results.length - 1].success : null,
    }));

    let group = null;
    $("teeth").innerHTML = rows.map((r) => {
      const fresh = group !== null && r.group !== group;
      group = r.group;
      const cls = r.ok === null ? "unknown" : r.ok ? "" : "down";
      return `<span class="tooth ${cls}${fresh ? " newgroup" : ""}" title="${esc(r.key)}"></span>`;
    }).join("");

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
    markUp("estate");
  } catch {
    markStale(["spine"], "estate-age", "unreachable");
    markDown("estate");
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
// workload that caused it"). Duplication by construction, besides: ≥50% is the
// exact threshold the containers card already colours hot, so the row repeated
// what that card was saying one column over while spending the shared column
// budget the queue draws from. Load pressure is the containers card's job. The
// on-demand lanes the rule stood in for (whisper, kokoro) are owed probes that
// name the work instead — queued as docs/tasks/hub-lane-probes.md.
const TIMERS = {
  // major — can slow the box / pauses services; these render.
  "nix-gc.timer": { label: "nix store cleanup", impact: "frees old generations", major: true },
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
  "health-publisher.timer": {},
  "gitlab-mirror-watch.timer": {},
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
// and all ("0 0-2,5-23" is the hourly sync shape). The train's own crons stay
// out by the same test (5,35 and */5 — and the strip is their instrument).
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

// -> { running, queuedCi, queue } — everything that renders is load-relevant;
// classification happened above. `queuedCi` is CI waiting for the serial
// runner: its own shelf, because waiting is not activity.
function jobRows(d, pipe) {
  const now = Date.now() / 1000;
  const timers = (d.timers ?? []).filter((t) => t.unit);
  const running = [];
  const queuedCi = [];
  const queue = [];

  // "how long has this been going, and how long does it usually take" — the two
  // halves of "should I wait for it". Minutes only: nobody reads seconds from the
  // sofa. NB `asMin` takes a DURATION; the file's other helper, `mins`, takes an
  // epoch — two functions of the same name would be a trap worth avoiding.
  const asMin = (s) => Math.max(0, Math.round(s / 60));
  function jobProgress(j) {
    if (!j.since) return "";
    return j.typical_s
      ? `${asMin(now - j.since)}m of ~${asMin(j.typical_s)}m`
      : `${asMin(now - j.since)}m`;
  }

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

  // Not timer-driven, but very much running jobs when active:
  if (d.units?.deploy_apply === "active") running.push({ label: "deploy APPLY" });
  for (const j of d.kestra_jobs?.running ?? []) {
    running.push({ label: `kestra: ${j.flow ?? j.id ?? "?"}` });
  }
  // CI (2026-08-02, Daniel: "include github and gitlab ci runs in the jobs
  // category"). Both systems gate a change reaching the estate, and both were
  // invisible here. Queued runs used to ride the running list disguised by a
  // small tag; since 2026-08-04 (Daniel: "see all queued github jobs") they are
  // their own shelf — nixci is one serial runner, so queue DEPTH is the honest
  // bottleneck signal, and a waiting run must not pulse (motion = activity).
  // GitLab reports the JOB name where it has one — "build-whisper" says which
  // service is rebuilding, which a pipeline number does not.
  for (const r of d.ci?.github?.running ?? []) {
    // The gate run renders on the pipe (the gate station pulses), not here —
    // one fact, one instrument. Branch runs and other workflows are plain work.
    if (r.name === "flake-check" && r.branch === "main") continue;
    const label = `${r.name} · ${r.branch ?? "?"}`;
    if (r.queued) {
      queuedCi.push({ label, impact: r.since ? `${asMin(now - r.since)}m` : "" });
    } else {
      running.push({ label, impact: "github" });
    }
  }
  for (const p of d.ci?.gitlab ?? []) {
    for (const j of p.jobs ?? []) {
      // "4m" says a build is happening; "4m of ~11m" says whether to wait for it.
      // The norm is that job name's median recent duration (ci-stats fetches it only
      // while something runs). Without one — a job that has never yet passed — the
      // elapsed time stands alone rather than inventing an estimate.
      running.push({ label: `gitlab: ${j.name ?? "?"}`,
        impact: jobProgress(j) || p.project });
    }
    // A pipeline between jobs (or one whose jobs list failed to read) still shows,
    // rather than a build vanishing from the wall for the gap between its stages.
    if (!(p.jobs ?? []).length) {
      for (const pl of p.running ?? []) {
        running.push({ label: `gitlab: pipeline #${pl.iid ?? "?"}`, impact: p.project });
      }
    }
  }
  if (d.nixci?.ci_job_running) running.push({ label: "CI job (nixci)" });

  for (const j of d.kestra_jobs?.next ?? []) {
    if (subHourly(j.cron)) continue; // minute-cadence plumbing out, hourly+ in
    if (j.at && j.at < now + SCHED_WINDOW_S) {
      queue.push({ at: j.at, label: `kestra: ${j.flow ?? "?"}`, impact: j.impact ?? "" });
    }
  }

  // The train's cargo, named (Daniel 2026-08-04): the hopper counts them, these
  // rows say WHAT waits. Only the first carries a time — the next tick that can
  // merge takes exactly one PR — the rest ride behind as "then", because their
  // times are the train's to decide, never this card's to invent.
  // A STOPPED train schedules nothing — the strip's red feeder says why.
  const qprs = d.ci?.github?.prs?.queue_prs ?? [];
  if (qprs.length && !d.kestra_jobs?.train?.stop) {
    // A tick during a soak is a tick the train skips: the first row's time is
    // floored past the active soak's end — the tick that verifies the landing
    // is the first that can merge the next PR (same-tick chase → merge).
    const soak = pipe?.seg?.soak;
    const from = soak?.st === "on" && soak.eta ? Math.max(now, soak.eta) : now;
    const nextRun = nextTrainRun(!!d.kestra_jobs?.train?.draining, from);
    if (nextRun && nextRun < now + SCHED_WINDOW_S) {
      qprs.forEach((p, i) => queue.push({
        at: nextRun, when: i ? "then" : undefined,
        label: `train: #${p.n} ${trainTitle(p.title)}`, impact: p.lane ?? "" }));
      const rest = (d.ci.github.prs.queue ?? qprs.length) - qprs.length;
      if (rest > 0) {
        queue.push({ at: nextRun, when: "then", label: `train: +${rest} more`, impact: "" });
      }
    }
  }

  queue.sort((a, b) => a.at - b.at);
  return { running, queuedCi, queue };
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
  const schedReserve = Math.min(all.queue.length, SCHED_FLOOR);
  const shownQ = all.queuedCi.slice(0, Math.max(0, pool - schedReserve));
  const qHidden = all.queuedCi.length - shownQ.length;
  const schedCap = Math.max(schedReserve,
    pool - shownQ.length - (qHidden > 0 ? 1 : 0));
  const sched = all.queue.slice(0, schedCap);
  const schedHidden = all.queue.length - sched.length;

  // A section only exists while it has rows — no empty labelled shelves.
  $("queued-legend").classList.toggle("hidden", all.queuedCi.length === 0);
  $("jobs-queued").innerHTML = shownQ.map((r) => `
    <div class="jobrow queued">
      <span class="when"><span class="qdot"></span></span>
      <span class="what">${esc(r.label)}</span>
      <span class="impact">${esc(r.impact ?? "")}</span>
    </div>`).join("") + (qHidden > 0 ? moreRow(`+${qHidden} more queued`) : "");

  $("running-legend").classList.toggle("hidden", all.running.length === 0);
  $("jobs-running").innerHTML = shownRun.map((r) => `
    <div class="jobrow running">
      <span class="when"><span class="pulse"></span></span>
      <span class="what">${esc(r.label)}</span>
      <span class="impact">${esc(r.impact ?? "")}</span>
    </div>`).join("") + (runHidden > 0 ? moreRow(`+${runHidden} more running`) : "");

  // Even a one-hour window can cross midnight (23:30 backups at 00:05), and
  // "00:05" under "23:30" reads as rows out of order. Mark the turn.
  const today = dayOf(Date.now() / 1000);
  let day = today;
  $("sched-legend").classList.toggle("hidden", all.queue.length === 0);
  $("jobs-sched").innerHTML = sched.map((r) => {
    const d2 = dayOf(r.at);
    const brk = d2 !== day ? `<div class="daybreak">tomorrow</div>` : "";
    day = d2;
    return `${brk}
    <div class="jobrow${r.raw ? " raw" : ""}">
      <span class="when">${r.when ? esc(r.when) : fmtT(r.at)}</span>
      <span class="what">${esc(r.label)}</span>
      <span class="impact">${esc(r.impact)}</span>
    </div>`;
  }).join("") + (schedHidden > 0 ? moreRow(`+${schedHidden} more this hour`) : "");
}

// --- the pipe: the walk every change takes, hand-merged or train-merged.
//
// Five stations, engraved in index.html the way a dial's scale is: merge (the
// feeder — the train's queue and its stop flag), gate (flake-check on main;
// `deploy` fast-forwards only after it passes), pull (the hosts' 5-min timer),
// apply (deploy-apply on the box), soak (the train's verification clock). The
// payload only LIGHTS stations — done / on (pulsing) / bad — so the card never
// invents a state string for who merged: a hand-merge walks the same stations
// as a train merge and renders as the same object with a different name on the
// change line. The stop flag is a fact about the FEEDER, never about the walk —
// a hand-merge keeps moving while the train is off, and the pipe shows both at
// once, which the old three-row card could not.
//
// ⭐ Built with createElement + CSSOM, never innerHTML carrying `style="…"`: the pod's
// CSP is `style-src 'self'` with no 'unsafe-inline', which DROPS parsed inline style
// attributes. That is exactly how the agenda strip shipped visibly broken (#769) —
// element.style.* writes are not covered by style-src, which is why the dial arcs and
// the minute bar were always fine.

// Renovate/pin-bot titles are written for a changelog, not a wall: strip the
// conventional-commit prefix and compress the boilerplate so the part that identifies
// the update survives the column ("chore(deps): update ghcr.io/x/ytptube docker tag to
// v2.6.4" -> "ghcr.io/x/ytptube → v2.6.4"). CSS ellipsis handles whatever is still long.
function trainTitle(t) {
  return String(t ?? "")
    .replace(/^\w+\([^)]*\):\s*/, "")
    .replace(/^update\s+/, "")
    .replace(/\s+docker (tag|digest) to\s+/, " → ")
    .replace(/\s+(?:to|→)\s+(?=v?\d|sha256|[0-9a-f]{7,})/, " → ");
}

const shortSha = (s) => (typeof s === "string" && s.length >= 7 ? s.slice(0, 7) : null);
const mins = (fromEpoch) => Math.max(0, Math.round(Date.now() / 1000 - fromEpoch) / 60);

function delivRow(box, { label, value, note = "", cls = "", pulse = false }) {
  const row = document.createElement("div");
  row.className = "delivrow" + (cls ? ` ${cls}` : "");
  const l = document.createElement("span");
  l.className = "dlabel";
  l.textContent = label;
  const v = document.createElement("span");
  v.className = "dval";
  if (pulse) v.appendChild(document.createElement("i")).className = "pulse inline";
  v.appendChild(document.createTextNode(value));
  const n = document.createElement("span");
  n.className = "dnote";
  n.textContent = note;
  row.append(l, v, n);
  box.appendChild(row);
  return row;
}

// Exceptions are capped, because a wall panel that prints eight problems has
// stopped being readable at three metres.
const EXCEPTION_CAP = 3;

const STATIONS = ["merge", "gate", "pull", "apply", "soak"];
const LANDED_WARM_S = 30 * 60;   // a fresh landing keeps the drawer open this long
const DEFAULT_SOAK_S = 5 * 60;   // a hand-merge's settle window (the t1 class — flat 5 since ADR-0069)

// When did this box last SWALLOW a change? The train's KV drops foreign/inflight
// the moment its chase verifies — long before anything a human calls the soak is
// over (2026-08-04, Daniel: the drawer folded mid-soak and read as "nothing going
// on") — so the renderer keeps its own clock: stamp every change of the applied
// sha, in sessionStorage so it survives the ETag self-reload. A FRESH session
// returns null for the sha it first sees — a rebooted wall must not invent a soak.
function appliedChangedAt(applied) {
  if (!applied) return null;
  try {
    const rec = JSON.parse(sessionStorage.getItem("appliedSha") || "null");
    // A BASELINE stamp (the sha this session first woke to) never becomes a
    // settle clock — without the flag, poll two read poll one's stamp as a
    // change and every reboot invented a fresh soak (found by the `waiting`
    // preview scenario, 2026-08-04). Only a sha that CHANGES mid-session
    // starts the clock; pre-flag records were real changes and stay honoured.
    if (rec && rec.sha === applied) return rec.baseline ? null : rec.at;
    sessionStorage.setItem("appliedSha", JSON.stringify(
      { sha: applied, at: Date.now() / 1000, baseline: !rec }));
    return rec ? Date.now() / 1000 : null;
  } catch { return null; }
}

// The train's clock, mirrored DISPLAY-ONLY from update-train.yaml (the flow is
// the truth; this only names the next tick that can merge — the ci-stats BOTS
// mirror precedent): anchors :05/:35, a 5-min grid while the draining flag is
// up, and with triggers dark 03-04 and MERGE_WINDOW_UTC 07-02, no tick with an
// UTC hour in 03-06 can merge.
function nextTrainRun(draining, fromS) {
  const t = new Date(fromS * 1000);
  t.setUTCSeconds(0, 0);
  for (let i = 0; i < 26 * 60; i++) {
    t.setUTCMinutes(t.getUTCMinutes() + 1);
    if (t.getUTCHours() >= 3 && t.getUTCHours() < 7) continue;
    const m = t.getUTCMinutes();
    if (draining ? m % 5 === 0 : m === 5 || m === 35) return t.getTime() / 1000;
  }
  return null;
}

// When did KEY's condition become true, by our own watching? The applied-sha
// stamp's little sibling: hoststats says "applying", never since when — so the
// renderer clocks the flip itself, and forgets it the moment the state drops.
function flagSince(key, active) {
  try {
    if (!active) { sessionStorage.removeItem(key); return null; }
    const at = Number(sessionStorage.getItem(key));
    if (at) return at;
    const now = Date.now() / 1000;
    sessionStorage.setItem(key, String(now));
    return now;
  } catch { return null; }
}

// Previous poll's REAL deploy_apply state — the landing replay must not step
// backward to "pulling" when the wall actually watched the unit apply.
let prevApplying = false;

// -> { seg: {station: {st: rest|wait|done|on|bad, note?, fill?}}, change, exceptions }
// One model for every state the walk can be in. Full-sha comparison only —
// never hand-expand or match on a short sha (a staged-watcher once looped
// forever on a guessed long form).
function pipelineModel(d) {
  const gh = d.ci?.github;
  const train = d.kestra_jobs?.train;
  const dep = d.deploy ?? {};
  const prs = gh?.prs;
  const applying = d.units?.deploy_apply === "active";
  const applyLitLastPoll = prevApplying;
  prevApplying = applying;
  const applySince = flagSince("applyAt", applying);   // clears the moment it ends
  const nextPull = (d.timers ?? []).find((t) => t.unit === "manamesh-deploy-pull.timer")?.next;
  const pullNote = nextPull ? `pull ${fmtT(nextPull)}` : "no timer";

  const seg = {};
  for (const s of STATIONS) seg[s] = { st: "rest" };

  const unverified = gh?.unverified ?? 0;
  const failMain = (gh?.failing ?? []).filter((f) => f.branch === "main");
  const inStep = dep.applied && gh?.deploy_sha ? dep.applied === gh.deploy_sha : null;
  const inflight = train?.inflight ?? null;
  const foreign = !inflight ? train?.foreign ?? null : null;
  // The hopper: the train's queue depth by label (ci-stats `prs.queue` —
  // pin/t0/plain-t1, the exact label half of update-train.yaml's eligible()).
  // Until the collector ships that field, prs.bot is the same approximation
  // the old card called "queued".
  const queue = prs ? prs.queue ?? prs.bot ?? null : null;
  const landed = (train?.landed ?? []).at(-1) ?? null;
  const landedAge = landed?.at != null ? Date.now() / 1000 - landed.at : null;

  // Is anything on the walk? CI + deploy state alone can say so — the pipe does
  // not need the train's say-so to see a hand-merge moving.
  const walking = !!(inflight || foreign || unverified > 0 || inStep === false || applying);
  // The estate just swallowed a change: soak first (the train's own clock when
  // it merged; the default class for a hand-merge), then the warm lap to 30 min.
  const changedAt = appliedChangedAt(dep.applied);
  const settleAge = changedAt != null ? Date.now() / 1000 - changedAt : null;
  const landedFresh = !!landed && landedAge != null
    && landedAge < (landed.min ?? 13) * 60;
  const settling = !walking && (landedFresh
    || (settleAge != null && settleAge < DEFAULT_SOAK_S));
  const warm = !walking && !settling
    && ((landedAge != null && landedAge < LANDED_WARM_S)
      || (settleAge != null && settleAge < LANDED_WARM_S));

  // merge — the feeder.
  if (!train) seg.merge = { st: "rest", note: "train no data" };
  else if (train.stop) seg.merge = { st: "bad", note: "train stopped · clear the KV flag" };
  else if (walking) seg.merge = { st: "done" };

  // gate — flake-check on main; a red main run is a red gate.
  if (failMain.length) {
    seg.gate = { st: "bad", note: `${failMain[0].name} failed` +
      (failMain.length > 1 ? ` +${failMain.length - 1}` : "") };
  } else if (unverified > 0) {
    const run = (gh?.running ?? []).find((r) => r.branch === "main" && r.name === "flake-check");
    // The load: elapsed of the measured median (ci-stats `gate_typical_s`), the
    // GitLab "4m of ~11m" answer for the gate. Soft 10 min until three greens
    // exist; capped short of full — only a green FF fills this wagon.
    const el = run && !run.queued && run.since ? Date.now() / 1000 - run.since : null;
    const typ = gh?.gate_typical_s;
    seg.gate = { st: "on",
      fill: el != null ? Math.min(95, (el / (typ || 600)) * 100) : 0,
      eta: el != null ? run.since + (typ || 600) : undefined, cap: 95,
      note: `${unverified} at gate · ` + (run
        ? (run.queued ? "queued"
          : `${Math.floor(el / 60)}${typ ? ` of ~${Math.round(typ / 60)}` : ""} min`)
        : "waiting") };
  } else if (walking) seg.gate = { st: "done" };

  // pull + apply — the hosts' half, off deploy-pull's own state files.
  if (dep.quarantined) {
    if (walking) seg.pull = { st: "done" };
    seg.apply = { st: "bad",
      note: `quarantined ${shortSha(dep.quarantined)} · journalctl deploy-apply` };
  } else if (applying) {
    seg.pull = { st: "done" };
    // hoststats ships the STATE, not since when — the renderer's own flag clock
    // fills against ~20 s (Daniel 2026-08-04: apply is fast on this box; the
    // old 4 min was invented), capped at 90: the apply wagon never claims
    // done, only deploy-apply exiting does. No elapsed in the note — the wall
    // speaks minutes, and apply is over before one.
    const applyS = applySince != null ? Date.now() / 1000 - applySince : 0;
    seg.apply = { st: "on", fill: Math.min(90, (applyS / 20) * 100),
      eta: applySince != null ? applySince + 20 : undefined, cap: 90,
      note: "applying now" };
  } else if (walking && inStep === false) {
    // The load is the wait for the hosts' own 5-min timer — a full wagon IS the
    // pull firing, so the fraction is (interval - remaining) / interval.
    seg.pull = { st: "on", note: pullNote,
      eta: nextPull || undefined, cap: 95,
      fill: nextPull
        ? Math.max(0, Math.min(95, (1 - (nextPull - Date.now() / 1000) / 300) * 100))
        : 0 };
  } else if (walking && inStep === true && unverified === 0) {
    // Done only for the LEAD change. "In step with deploy" while something
    // sits at the gate means a NEWER merge just landed: pull and apply belong
    // to it now and stay empty until the FF hands it to the hosts (Daniel
    // 2026-08-04: a hand-merge during a soak left the old walk's full carts
    // standing — and even a pure walk's gate phase rendered them done).
    seg.pull = { st: "done" };
    seg.apply = { st: "done" };
  }

  // soak — the train's verification clock. An inflight PR states its class; a
  // hand-merge shows elapsed alone rather than an invented denominator.
  if (walking && inStep === true && !dep.quarantined && !applying) {
    if (inflight) {
      const soakMin = inflight.soak_min || 5;
      const m = inflight.at ? mins(inflight.at) : 0;
      seg.soak = { st: "on", fill: Math.min(100, (m / soakMin) * 100),
        eta: inflight.at ? inflight.at + soakMin * 60 : undefined, cap: 100,
        note: `soak ${Math.floor(m)} / ${soakMin} min` };
    } else if (foreign && foreign.at) {
      // A hand-merge soaks at the flow's own foreign class (update-train.yaml:
      // SOAKS["t1"] = 5, ADR-0069) — the denominator is the train's, never
      // invented here.
      // ⭐ But the KV stamp is the PREVIOUS landing's until the next tick
      // rewrites it (≤5 min): a newer merge that just applied must not inherit
      // the old clock — it arrived reading 15/13 (Daniel 2026-08-04). The
      // settle clock knows when THIS box swallowed the change; the later of
      // the two starts the soak. A fresh session (changedAt null) keeps the
      // KV stamp and self-corrects at the next tick.
      const at = changedAt != null ? Math.max(foreign.at, changedAt) : foreign.at;
      const m = mins(at);
      seg.soak = { st: "on", fill: Math.min(100, (m / 5) * 100),
        eta: at + 5 * 60, cap: 100,
        note: `soak ${Math.floor(m)} / 5 min` };
    }
  }

  // The feeder refills while cargo waits (Daniel 2026-08-04: "the merge can
  // progress until the next item merges"): fill is the walked part of the tick
  // interval — 5 min draining, 30 min anchors, clamped to zero across the
  // 03-06 UTC gap — and the note is the only place the wall says WHEN. The
  // state is `wait`, not `on`: nothing is moving, so nothing pulses.
  const waitSeg = () => {
    const next = nextTrainRun(!!train?.draining, Date.now() / 1000);
    if (!next) return { st: "rest" };
    const iv = train?.draining ? 300 : 1800;
    return { st: "wait", eta: next, cap: 95,
      fill: Math.max(0, Math.min(95, (1 - (next - Date.now() / 1000) / iv) * 100)),
      note: `next train ${fmtT(next)}` };
  };

  // The change line: WHO is on the walk, and the loudest station's reading.
  // Identity is an attribute here, never a state of its own. Among red
  // stations the FURTHEST-ALONG one speaks — a quarantine is more concrete
  // damage than a stopped feeder, and the labels name the rest in red anyway.
  const worst = STATIONS.map((s) => seg[s]).reverse().find((x) => x.st === "bad");
  const active = STATIONS.map((s) => seg[s]).find((x) => x.st === "on");
  let what;
  let cls = "";
  let note = worst?.note ??
    (inflight && seg.soak.st === "on" ? seg.soak.note : active?.note) ?? "";
  if (inflight) {
    what = `#${inflight.pr} ${trainTitle(inflight.title)}`;
  } else if (foreign) {
    what = `${shortSha(gh?.main_sha) ?? "hand-merge"} · hand-merged`;
  } else if (walking) {
    what = shortSha(gh?.main_sha) ?? "change in flight";
  } else if (settling) {
    // The walk is done but the soak is NOT — the one state the first drawer
    // folded on. Stations done, soak filling against the honest denominator.
    for (const st of ["merge", "gate", "pull", "apply"]) seg[st] = { st: "done" };
    const m = landedFresh ? landedAge : settleAge;
    const M = landedFresh ? (landed.min ?? 5) * 60 : DEFAULT_SOAK_S;
    seg.soak = { st: "on", fill: Math.min(100, (100 * m) / M),
      eta: Date.now() / 1000 - m + M, cap: 100,
      note: `soak ${Math.floor(m / 60)} / ${Math.round(M / 60)} min` };
    // worst/active were derived before this branch reshaped the segments, so
    // the note is taken explicitly — an empty note here shipped once.
    note = seg.soak.note;
    what = landedFresh ? `#${landed.pr} ${trainTitle(landed.title)}`
      : `${shortSha(dep.applied) ?? "?"} · landed`;
  } else if (warm) {
    // Soaked and verified — the full bar is the reading, for the rest of the lap.
    for (const s of STATIONS) if (seg[s].st === "rest") seg[s] = { st: "done" };
    what = landedAge != null && landedAge < LANDED_WARM_S && landed
      ? `landed ${fmtT(landed.at)} · #${landed.pr} ${trainTitle(landed.title)}`
      : `landed ${fmtT(changedAt)} · ${shortSha(dep.applied) ?? "?"}`;
    cls = "rest";
    if ((queue ?? 0) > 0 && !train?.stop) seg.merge = waitSeg();
    note = seg.merge.st === "wait" && seg.merge.note
      ? `${seg.merge.note} · ${shortSha(dep.applied) ?? "?"}`
      : note || `${shortSha(dep.applied) ?? "?"} · ${pullNote}`;
  } else if (train?.stop) {
    what = "train stopped";
    note = "clear the KV flag";
  } else {
    // The hopper carries the queue depth now; the line keeps only what is
    // Daniel-actionable — and with cargo waiting, WHEN the next tick takes it.
    what = `idle${prs?.waiting ? ` · ${prs.waiting} waits on you` : ""}`;
    cls = "rest";
    if ((queue ?? 0) > 0 && !train?.stop) seg.merge = waitSeg();
    note = seg.merge.st === "wait" && seg.merge.note
      ? `${seg.merge.note} · ${shortSha(dep.applied) ?? "?"}`
      : note || `${shortSha(dep.applied) ?? "?"} · ${pullNote}`;
  }

  // The landing replay (Daniel 2026-08-04, twice: pull moves bytes and apply
  // finishes in seconds — both read as teleports). A LADDER off the settle
  // clock's stamp: for 10 s the pull cart completes in view, then apply
  // carries ~30 s while a quarantine would still surface and win; soak takes
  // the strip only after (the monotone pass rests everything behind the
  // lead). A poll that watched the real deploy_apply unit skips the pull
  // beat — the walk never steps backward. Fresh sessions have no stamp and
  // skip the replay, as ever.
  if (!dep.quarantined && !applying && settleAge != null && settleAge < 40
      && seg.apply.st === "done") {
    if (settleAge < 10 && !applyLitLastPoll) {
      seg.pull = { st: "on", fill: (settleAge / 10) * 95, cap: 95,
        eta: changedAt + 10, note: "pulling" };
    } else {
      const s = Math.max(0, settleAge - 10);
      seg.apply = { st: "on", fill: (s / 30) * 90, cap: 90,
        eta: changedAt + 40, note: "applying" };
    }
    if (!worst) note = seg.pull.st === "on" ? seg.pull.note : seg.apply.note;
    // Any soak lit here is the SAME walker (the replay needs unverified ===
    // 0, so a true second-walker overlap cannot coincide) — it yields and
    // resumes after. The monotone pass's soak exception is for the genuine
    // old walker behind a new merge, never for this.
    if (seg.soak.st === "on") seg.soak = { st: "rest" };
  }

  // ⭐ The strip reads as ONE walk (Daniel 2026-08-04: "all earlier carts must
  // be finished, all higher carts must be empty" — a systemic pass, not a rule
  // per cart): left of the lead active cart everything is done, right of it
  // everything rests. Exactly two exceptions — `bad` always stays (severity
  // outranks tidiness) and an `on` soak may ride behind the lead (the second
  // walker of the double-occupancy law). This is what makes the warm lap
  // yield the moment the feeder boards the next run: the landed full bar was
  // reading "complete" around a part-filled merge.
  const lead = STATIONS.findIndex((s) => ["on", "wait"].includes(seg[s].st));
  if (lead >= 0) {
    for (let i = 0; i < lead; i++) {
      if (seg[STATIONS[i]].st !== "bad") seg[STATIONS[i]] = { st: "done" };
    }
    for (let i = lead + 1; i < STATIONS.length; i++) {
      const st = seg[STATIONS[i]].st;
      if (st === "bad") continue;
      if (STATIONS[i] === "soak" && st === "on") continue;
      seg[STATIONS[i]] = { st: "rest" };
    }
  }

  const exceptions = exceptionRows(d, train, { ...gh, gitlab: d.ci?.gitlab });
  // The drawer's spring, and the rule is Daniel's verbatim: if something,
  // ANYTHING is running — a soak included — this is never collapsed. Walking,
  // settling, warm, a stopped or draining train, or a non-empty hopper
  // (mergeable PRs waiting IS pending work) all hold it open. Faults light
  // the activity column's attention section instead — quarantine is already
  // a red wagon here via the walk itself.
  const busy = walking || settling || warm || !!train?.stop || !!train?.draining
    || (queue ?? 0) > 0;
  const ledger = [
    train?.stop ? "train stopped" : "idle",
    queue != null ? `${queue} queued` : null,
    prs?.waiting ? `${prs.waiting} waits on you` : null,
    `${shortSha(dep.applied) ?? "?"} · ${pullNote}`,
  ].filter(Boolean).join(" · ");

  return { seg, queue, busy, ledger, change: { what, note, cls, bad: !!worst },
    exceptions };
}

// Everything that is only true when something is wrong, worst first — the cap below
// keeps the head of this list, so the order IS the priority. A quarantined sha is
// NOT here: it is the apply station gone red, not a fact beside the walk.
function exceptionRows(d, train, gh) {
  const rows = [];
  const dep = d.deploy ?? {};
  // ADR-0061 §1 — a build-input landing owes a pin/<svc>. Until it arrives the repo
  // says one image and the pod runs another, and nothing else on this panel says so.
  for (const w of train?.await_pins ?? []) {
    rows.push({ label: "pins", value: `awaiting pin/${w.svc}`, cls: "warn",
      note: w.since ? `${Math.floor(mins(w.since))} min` : "" });
  }
  // Only failed builds: a green one is the resting state and shows nothing, while a
  // running one is already pulsing in the workload card above.
  for (const p of gh?.gitlab ?? []) {
    if (p.degraded) {
      rows.push({ label: "builds", value: `${p.project} unreadable`, cls: "warn",
        note: String(p.degraded).slice(0, 22) });
    } else if (p.last && !["success", "manual"].includes(p.last.status)) {
      rows.push({ label: "builds", cls: "bad",
        value: `${p.project} #${p.last.iid} ${p.last.status}`,
        note: p.last.at ? agoStr(new Date(p.last.at * 1000).toISOString()) : "" });
    }
  }
  if (dep.staged) {
    // ADR-0021 reboot debt: deliberately NOT a failure (deploy_<host> stays green),
    // so it needs its own aging signal — red once it is a day old. Last because it is
    // the one thing here that is a deliberate state rather than a fault.
    const h = dep.staged_since ? Math.floor(mins(dep.staged_since) / 60) : null;
    rows.push({ label: "reboot", value: "staged for reboot",
      cls: h != null && h >= 24 ? "bad" : "warn", note: h != null ? `${h} h` : "" });
  }
  return rows;
}

function renderPipeline(m) {
  const hop = $("queue-n").parentElement;
  hop.className = `hopper${m.queue ? "" : " none"}`;
  $("queue-n").textContent = m.queue ?? "–";
  // HTML wagons: the load bar inside each wagon is a plain div, sized by
  // percentage — done/bad fill the wagon, an active or waiting one carries its
  // own fraction (soak class, gate median, pull timer, tick countdown); only
  // `on` pulses, because only `on` is something actually moving.
  // ⭐ Re-anchor, then GLIDE (Daniel 2026-08-04: a bar that only moves on the
  // poll "is not moving but polling" — no speed to read). Each load is set to
  // NOW's truth instantly, then where the model names an endpoint (`eta`) CSS
  // carries it to its cap arriving exactly when the clock does — the minute
  // bar's own set → reflow → transition trick, re-anchored every poll so a
  // reshaped denominator just snaps and glides again. Inline transitions
  // bypass the house motion media query, so the viewer's choice is honoured
  // here in JS instead.
  const glide = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  const nowS = Date.now() / 1000;
  for (const s of STATIONS) {
    const seg = m.seg[s];
    const st = seg.st;
    const el = $(`seg-${s}`);
    el.className = `wagon${st === "rest" ? "" : ` ${st}`}`;
    const f = el.querySelector(".wfill");
    const live = st === "on" || st === "wait";
    const width = st === "done" || st === "bad" ? 100
      : live ? (seg.fill != null
        ? Math.max(0, Math.min(100, seg.fill)) : (st === "on" ? 100 : 0))
        : 0;
    f.style.transition = "none";
    f.style.width = `${width}%`;
    if (glide && live && seg.eta > nowS && (seg.cap ?? 100) > width) {
      void f.offsetWidth;
      f.style.transition = `width ${Math.round(seg.eta - nowS)}s linear`;
      f.style.width = `${seg.cap ?? 100}%`;
    }
  }
  // The locomotive is under steam exactly while the walk or its soak moves.
  const anyOn = STATIONS.some((s) => m.seg[s].st === "on");
  const allDone = STATIONS.every((s) => m.seg[s].st === "done");
  $("train-row").className = `train${anyOn || allDone ? " steam" : ""}`;

  const line = $("pipe-what").parentElement;
  line.className = `pipefact${m.change.bad ? " bad" : ""}`;
  $("pipe-what").className = `dval${m.change.cls ? ` ${m.change.cls}` : ""}`;
  $("pipe-what").textContent = m.change.what;
  $("pipe-note").textContent = m.change.note;
}

// Attention lives in the activity column: the delivery's standing debts, capped,
// counted, self-erasing.
function renderAttention(exceptions) {
  $("att-legend").classList.toggle("hidden", exceptions.length === 0);
  const box = $("pipe-exceptions");
  box.textContent = "";
  for (const r of exceptions.slice(0, EXCEPTION_CAP)) delivRow(box, r);
  if (exceptions.length > EXCEPTION_CAP) {
    delivRow(box, { label: "", value: `+${exceptions.length - EXCEPTION_CAP} more`,
      cls: "warn" });
  }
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

async function pollHost() {
  try {
    const d = await getJSON("/api/host");
    setAge(["set-msa2", "card-host"], "host-age", d.collected_at, 90);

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
    const model = pipelineModel(d);
    setAge(["card-work", "card-activity"], "work-age", d.collected_at, 90);
    renderPipeline(model);
    renderAttention(model.exceptions);
    const work = jobRows(d, model);
    renderJobs(work, Math.min(model.exceptions.length, EXCEPTION_CAP + 1));
    // The train drawer: closed only while NOTHING moves on the walk — the
    // lists live in the activity column and no longer hold it open. The
    // ledger keeps the resting facts (and staleness) a visible home.
    $("card-work").classList.toggle("collapsed", !model.busy);
    // An open strip is bought from the grid below it — one containers row
    // and the trace's minimum. CSS trims off this one class.
    document.body.classList.toggle("work-open", model.busy);
    $("work-ledger").textContent = model.ledger;

    const c = d.containers ?? {};
    $("cont-count").innerHTML = c.total != null
      ? `${c.total} up${c.unhealthy ? ` · <span class="bad">${c.unhealthy} unhealthy</span>` : ""}` : "";
    $("cont-table").querySelector("tbody").innerHTML = (c.top ?? []).slice(0, 6).map((x) => {
      const cpu = x.cpu_pct ?? 0;
      const mem = x.mem_mb >= 1024 ? `${(x.mem_mb / 1024).toFixed(1)} G` : `${(x.mem_mb ?? 0).toFixed(0)} M`;
      return `<tr>
        <td class="name"><span class="dot ${esc(x.health)}"></span>${esc(x.name)}</td>
        <td class="num ${cpu >= 100 ? "bad" : cpu >= 50 ? "hot" : "lead"}">${cpu.toFixed(0)}%</td>
        <td class="num">${esc(mem)}</td></tr>`;
    }).join("");
    markUp("host");
  } catch {
    markStale(["set-msa2", "card-host"], "host-age", "unreachable");
    markStale(["card-work", "card-activity"], "work-age", "unreachable");
    markDown("host");
  }
}

// ---------------------------------------------------------------- network (omada)

// Client-side ring buffer for the trace — the wall tab is always-on, so history
// accumulates for free (resets on reload; the collector's 2-min cadence sets the grain).
const spark = { down: [], up: [], max: 60 };
let lastRefs = { d: null, u: null };

// Each direction is drawn as a fraction of ITS OWN capacity, because choking is
// per direction and this line's ~12 Mbit upload would otherwise be a flat stripe
// under the ~99 Mbit download scale. The dashed rule IS the capacity ceiling, so a
// curve touching it means the same thing as a closed ring. Without a baseline
// (first 24 h) both fall back to a shared peak and no ceiling is drawn.
function drawTrace(refD, refU) {
  const cv = $("spark");
  const w = cv.clientWidth, h = cv.clientHeight;
  if (!w || !h) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  if (cv.width !== Math.round(w * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const ctx = cv.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  const peak = Math.max(...spark.down, ...spark.up, 1e6);
  const fracs = (arr, ref) => arr.map((v) => (ref ? v / ref : v / peak));
  // The x-axis spans the history we actually have, not the buffer we could fill —
  // otherwise the ten minutes after every ETag reload draw a stub against 90% empty
  // canvas. The window label says how much history that is.
  const n = spark.down.length;
  const x = (i) => (n > 1 ? (i / (n - 1)) * w : 0);
  // Headroom above the ceiling so an over-capacity burst is visibly over it, not
  // clipped flat against the top edge.
  const FMAX = 1.14;
  const y = (f) => h - 3 - (Math.min(f, FMAX) / FMAX) * (h - 7);
  const span = (n - 1) * 30;                      // the omada poll cadence, in seconds
  $("trace-window").textContent = n < 2 ? "collecting"
    : span < 90 ? `last ${span} sec` : `last ${Math.round(span / 60)} min`;

  // the ceiling — a full ring, drawn flat
  if (refD && refU) {
    ctx.strokeStyle = C.dim; ctx.globalAlpha = .45;
    ctx.lineWidth = 1; ctx.setLineDash([3, 4]);
    ctx.beginPath(); ctx.moveTo(0, y(1)); ctx.lineTo(w, y(1)); ctx.stroke();
    ctx.setLineDash([]); ctx.globalAlpha = 1;
  }
  if (spark.down.length < 2) return;

  // Colour per segment, so a period of saturation stays legible in the history
  // instead of being flattened into one average-coloured line.
  const stroke = (f, width, dimmed) => {
    for (let i = 1; i < f.length; i++) {
      const m = Math.max(f[i - 1], f[i]);
      ctx.strokeStyle = m >= 0.9 ? C.alarm : m >= 0.7 ? C.warn : (dimmed ? C.dim : C.ink);
      ctx.lineWidth = width; ctx.lineJoin = "round";
      ctx.beginPath(); ctx.moveTo(x(i - 1), y(f[i - 1])); ctx.lineTo(x(i), y(f[i])); ctx.stroke();
    }
  };

  const fd = fracs(spark.down, refD);
  ctx.beginPath();
  ctx.moveTo(x(0), h);
  fd.forEach((f, i) => ctx.lineTo(x(i), y(f)));
  ctx.lineTo(x(fd.length - 1), h);
  ctx.closePath();
  ctx.fillStyle = C.ink; ctx.globalAlpha = .07; ctx.fill(); ctx.globalAlpha = 1;

  stroke(fracs(spark.up, refU), 1.5, true);
  stroke(fd, 2.5, false);
}

async function pollOmada() {
  try {
    const d = await getJSON("/api/omada");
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
    lastRefs = { d: refD, u: refU };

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

    // `samples: 0` means every sample in the window was contended and the collector
    // fell back to the best single measurement — say so instead of "avg of 0".
    $("wan-ref").textContent = refD && refU
      ? (st.samples ? `ceiling ${mbps(refD)} / ${mbps(refU)} Mbps · 14-day mean of ${st.samples}`
        : `ceiling ${mbps(refD)} / ${mbps(refU)} Mbps · provisional`)
      : "no baseline yet";

    if (wan.down_bps != null) {
      spark.down.push(wan.down_bps); spark.up.push(wan.up_bps);
      if (spark.down.length > spark.max) { spark.down.shift(); spark.up.shift(); }
    }
    drawTrace(refD, refU);

    const o = d.overview ?? {};
    $("net-facts").textContent = [
      `${o.clients_total ?? "–"} total`, `${o.clients_wireless ?? "–"} wifi`,
      `${o.clients_wired ?? "–"} wired`, `${o.poe_watts ?? "–"} W poe`,
      `${(o.ports_total ?? 0) - (o.ports_available ?? 0)}/${o.ports_total ?? "–"} ports`,
    ].join(" · ");

    $("net-talkers").querySelector("tbody").innerHTML =
      (d.clients?.top_talkers ?? []).slice(0, 4).map((t) => `
        <tr><td class="name">${esc(t.name ?? t.ip)}</td>
        <td class="num lead">${mbps((t.activity_bps ?? 0) * 8)} Mbps</td></tr>`).join("")
      || `<tr><td class="name">quiet</td><td class="num"></td></tr>`;

    // Unnamed Omada devices carry their MAC as `name` — the model is the useful
    // label, so fall back to it rather than print a MAC on the wall.
    $("net-devices").querySelector("tbody").innerHTML = (d.devices ?? []).map((dev) => {
      const label = (!dev.name || MACISH.test(dev.name) || dev.name === dev.mac)
        ? String(dev.model ?? "?").replace(/\s+v[\d.]+$/i, "") : dev.name;
      // Two columns, not three: the middle cell only ever held the gateway's
      // temperature, and that reading is gone — it was the sole return on elevating the
      // Open API app above Viewer, and the token is the only remote door into the
      // network gear (guards at the top of hosts/msa2/omada-stats/omada_stats.py).
      return `<tr>
        <td class="name"><span class="tag">${esc(dev.type ?? "")}</span>${esc(label)}</td>
        <td class="num ${dev.connected ? "lead" : "bad"}">${dev.connected ? `${dev.cpu_pct ?? 0}%` : "down"}</td>
      </tr>`;
    }).join("");
    markUp("omada");
  } catch {
    markStale(["set-internet", "card-net"], "net-age", "unreachable");
    markDown("omada");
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

// ---------------------------------------------------------------- the train button
//
// The panel's second control (ADR-0069, the agenda-close mold). POST /api/train/start ->
// hub nginx appends the webhook key server-side -> kestra runs train-start: Renovate
// discovers at the button, the drain flag rises, the train lands the batch serially.
// The real feedback loop is the activity card itself — train-start appears under
// "running now" via kestra_jobs within a poll or two, and the pipe walks every landing —
// so the note only bridges the first seconds. Locked for 60 s after a press: a double
// press is harmless end to end (dispatches queue, the flag raise is idempotent), the
// lockout just keeps the wall from inviting one.
let trainLock = null;

async function startTrain() {
  const btn = $("train-start-btn"), note = $("train-note");
  if (btn.disabled) return;
  btn.disabled = true;
  note.classList.remove("bad");
  note.textContent = "starting session…";
  try {
    const r = await fetch("/api/train/start", { method: "POST", cache: "no-store" });
    if (!r.ok) throw new Error(`train-start -> ${r.status}`);
    note.textContent = "session started — watch running now";
    clearTimeout(trainLock);
    trainLock = setTimeout(() => { btn.disabled = false; note.textContent = ""; }, 60_000);
  } catch {
    // Loud, like a failed close: a silently dead button is worse than none.
    note.classList.add("bad");
    note.textContent = "failed — press again, or start it from kestra";
    clearTimeout(trainLock);
    trainLock = setTimeout(() => { btn.disabled = false; }, 5_000);
  }
}

$("train-start-btn").addEventListener("click", startTrain);

// ---------------------------------------------------------------- cadences

buildDials();
tickClock();
setInterval(tickClock, 1000);

drive(pollHost, 10_000);
drive(pollOmada, 30_000);
drive(pollEstate, 60_000);
pollVersion();
setInterval(pollVersion, 300_000);

// Coming back to the page (unlocking a phone, waking the wall) must not show a minute
// of stale panel while an interval runs down.
addEventListener("visibilitychange", () => {
  if (!document.hidden && shouldPoll()) { pollHost(); pollOmada(); pollEstate(); }
});

// The trace is the only thing that needs redrawing on a resize (canvas pixels, not
// layout) — everything else is CSS. Keep the refs it was last drawn with.
addEventListener("resize", () => drawTrace(lastRefs.d, lastRefs.u), { passive: true });
