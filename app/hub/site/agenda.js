// app/hub/site/agenda.js — the agenda page's whole runtime (ADR-0058 mold: vanilla).
//
// One poller, /api/agenda every 60 s, plus a 1 s clock and a 30 s re-layout of the strip
// (the window is rolling, so blocks slide leftwards even when the data has not changed).
//
// ALL time reasoning lives here, on purpose. The collector ships epochs and Todoist's
// `due` string verbatim and does no timezone work at all, because only the page knows
// Europe/Berlin — estate hosts (the wall Pi included) run UTC, so the browser's own zone
// on the kiosk is UTC and every naive Date would render two hours wrong to the human
// standing in front of it. That is the same rule app.js follows.
"use strict";

const $ = (id) => document.getElementById(id);
const TZ = "Europe/Berlin";

// The strip starts slightly BEFORE now so an event already under way shows where it
// began, and the now-marker has somewhere visible to sit and creep.
const BACK_MIN = 30;
const SPAN_MIN = 12 * 60;      // the nominal window
const MAX_SPAN_MIN = 26 * 60;  // …stretched no further than this
const REACH_EVENTS = 3;        // …until it holds at least this many upcoming events

// A FIXED 12-hour window fails in the evening, which is exactly when a wall panel gets
// read. Caught on the first render against live data: at 20:05 the next twelve hours are
// almost entirely night, the first real event (08:00) sat 11 h 54 out — just past the
// right edge — and the strip was a blank trough. A fixed 06:00-24:00 day would have been
// equally dead. So the window is elastic: nominally 12 h, stretched until it reaches the
// next few events, capped at 26 h so the scale can never collapse into uselessness.
// The legend says what it actually spans, because a stretched axis that still claims
// "the next 12 hours" would be lying about the scale.
function stripWindow() {
  const now = Date.now() / 1000;
  const from = now - BACK_MIN * 60;
  let to = from + SPAN_MIN * 60;
  const upcoming = timed(snap).filter((e) => e.start > now).sort((a, b) => a.start - b.start);
  const reach = upcoming[REACH_EVENTS - 1] ?? upcoming[upcoming.length - 1];
  if (reach && reach.start + 3600 > to) {
    to = Math.min(reach.start + 3600, from + MAX_SPAN_MIN * 60);
  }
  return { from, to, now };
}

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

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

function ageSeconds(iso) {
  return iso ? Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000)) : null;
}

const hhmm = (epoch) => new Date(epoch * 1000).toLocaleTimeString("de-DE",
  { hour: "2-digit", minute: "2-digit", timeZone: TZ });

// "in 25 min" / "in 3 h 10" — a countdown reads better than a clock time for the NEXT
// thing, because the question at the wall is "how long have I got", not "what o'clock".
function inWords(sec) {
  const m = Math.round(sec / 60);
  if (m < 1) return "now";
  if (m < 60) return `in ${m} min`;
  const h = Math.floor(m / 60), r = m % 60;
  return r ? `in ${h} h ${r}` : `in ${h} h`;
}

// Berlin calendar day of an epoch, as YYYY-MM-DD — the join key for "is this today".
// Intl with an explicit timeZone is the only correct way to ask this from a UTC browser.
const dayKey = (epoch) => new Intl.DateTimeFormat("en-CA",
  { year: "numeric", month: "2-digit", day: "2-digit", timeZone: TZ })
  .format(new Date(epoch * 1000));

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

// ---------------------------------------------------------------- the day

let snap = null;

// Timed events only. All-day entries are NOT blocks: drawn across the strip a birthday
// would read as a full day of busy, and a genuinely empty day would look committed.
const timed = (d) => (d?.events ?? []).filter((e) => !e.all_day && e.end > e.start);
const allDay = (d) => (d?.events ?? []).filter((e) => e.all_day);

function renderStrip() {
  const el = $("daystrip");
  if (!snap) return;
  const { from, to, now } = stripWindow();
  const pct = (t) => ((t - from) / (to - from)) * 100;

  // Say what the axis actually covers — the window stretches, so a fixed caption would
  // misreport the scale on exactly the evenings the stretch exists for.
  const hours = Math.round((to - now) / 3600);
  $("strip-legend").firstChild.textContent =
    dayKey(to) === dayKey(now) ? `the next ${hours} hours`
      : `the next ${hours} hours — through to ${hhmm(to)} tomorrow`;

  // ⭐⭐ EVERY position here is set through the CSSOM (el.style.left = …), NEVER as a
  // `style="…"` attribute in an innerHTML string. The pod's CSP is `style-src 'self'`
  // with no 'unsafe-inline', which DROPS parsed inline style attributes — CSSOM writes
  // are unaffected. Built the first version with style attributes and it rendered
  // perfectly in local preview and collapsed every block onto the left edge on the wall,
  // because the local server sent no CSP. If you ever need a position here, assign it as
  // a property; do not reach for innerHTML.
  el.textContent = "";
  const add = (cls, styles, text) => {
    const d = document.createElement("div");
    d.className = cls;
    Object.assign(d.style, styles);
    if (text != null) d.textContent = text;
    el.appendChild(d);
    return d;
  };

  // Gridlines land on ROUND Berlin hours, never "every 2 h counted from now" — an axis
  // whose labels read 20:37, 22:37 is worse than no axis. Step widens with the window so
  // a stretched evening strip does not turn into a picket fence.
  const step = (to - from) > 16 * 3600 ? 3 : 2;
  for (let t = Math.ceil(from / 3600) * 3600; t < to; t += 3600) {
    const label = hhmm(t);
    if (Number(label.slice(0, 2)) % step !== 0) continue;
    const x = `${pct(t)}%`;
    add("hourtick", { left: x });
    add("hourlab", { left: x }, label);
  }

  const evs = timed(snap).filter((e) => e.end > from && e.start < to);
  for (const e of evs) {
    const l = clamp(pct(e.start), 0, 100);
    const r = clamp(pct(e.end), 0, 100);
    const w = Math.max(r - l, 1.2);              // a 10-minute block must still be visible
    const live = e.start <= now && e.end > now;
    // Below ~4% the block is narrow enough that it drops the start time and shrinks its
    // type to give the title the whole box (CSS `.tiny`). It does NOT drop the title —
    // that was the first version's mistake, and a half-hour meeting is ~3% on a 15 h
    // axis, so "short" is the common case rather than the edge one.
    const tiny = w < 4;
    const b = add(`block${live ? " live" : ""}${tiny ? " tiny" : ""}`,
      { left: `${l}%`, width: `${w}%` });
    b.title = e.title;
    const name = document.createElement("b");
    name.textContent = e.title;
    const at = document.createElement("i");
    at.textContent = hhmm(e.start);
    b.append(name, at);
  }

  const ad = allDay(snap).filter((e) => e.end > from && e.start < to);
  if (ad.length) {
    add("allday", {}, "all day · " + ad.map((e) => e.title).join(" · "));
  }
  if (!evs.length && !ad.length) {
    add("stripempty", {}, "nothing scheduled");
  }
  add("nowmark", { left: `${pct(now)}%` });
}

function renderNow() {
  const now = Date.now() / 1000;
  const evs = timed(snap);
  const live = evs.filter((e) => e.start <= now && e.end > now)
    .sort((a, b) => a.end - b.end)[0];
  const next = evs.filter((e) => e.start > now).sort((a, b) => a.start - b.start)[0];

  const nowEl = $("now-read");
  if (live) {
    nowEl.className = "rnow";
    nowEl.textContent = live.title;
  } else {
    // An empty now is the GOOD case, so it reads quiet rather than absent.
    nowEl.className = "rnow free";
    nowEl.textContent = next ? "free" : "free — nothing left today";
  }
  $("next-read").innerHTML = next
    ? `then <b>${esc(next.title)}</b> · ${esc(hhmm(next.start))} · ${esc(inWords(next.start - now))}`
    : (live ? `until ${esc(hhmm(live.end))}` : "");
}

function renderUpNext() {
  const now = Date.now() / 1000;
  const rows = timed(snap).filter((e) => e.end > now).sort((a, b) => a.start - b.start);
  const today = dayKey(now);
  let day = today;
  const html = rows.slice(0, 14).map((e) => {
    const k = dayKey(e.start);
    const brk = k !== day ? `<div class="daybreak">${k === dayKey(now + 86400) ? "tomorrow" : k}</div>` : "";
    day = k;
    const live = e.start <= now;
    return `${brk}<div class="task">
      <span class="taskwhen">${esc(live ? "now" : hhmm(e.start))}</span>
      <span class="taskwhat">${esc(e.title)}</span></div>`;
  }).join("");
  $("upnext").innerHTML = html || `<div class="taskempty">nothing scheduled</div>`;
}

// Todoist ships `due` verbatim: "2026-08-02" for a date-only task, a full datetime for a
// timed one. Overdue is therefore a DAY comparison for date-only tasks (a task due today
// at no particular time is not overdue at 09:00) and a moment comparison for timed ones.
function classifyTasks(d) {
  const now = Date.now() / 1000;
  const today = dayKey(now);
  const out = { overdue: [], today: [], rest: [] };
  for (const t of d?.tasks ?? []) {
    if (!t.due) { out.rest.push(t); continue; }
    if (t.due_at) {
      (t.due_at < now ? out.overdue : dayKey(t.due_at) === today ? out.today : out.rest).push(t);
    } else {
      const k = String(t.due).slice(0, 10);
      (k < today ? out.overdue : k === today ? out.today : out.rest).push(t);
    }
  }
  return out;
}

// Free hours left in the Berlin day: the tail of today minus what is committed in it.
// Numerals, never a ring — free time is GOOD at 100%, and a closed ring on this panel
// means trouble (README §design).
function freeHoursToday() {
  const now = Date.now() / 1000;
  // Midnight Berlin, found by walking forward to the first instant of the next day key.
  let end = now;
  const k = dayKey(now);
  // Cheap and exact enough: step in 15-min jumps to the day boundary (max 96 steps).
  for (let t = Math.ceil(now / 900) * 900; t < now + 86400 + 900; t += 900) {
    if (dayKey(t) !== k) { end = t; break; }
  }
  if (end <= now) return 0;
  let busy = 0;
  for (const e of timed(snap)) {
    const s = Math.max(e.start, now), f = Math.min(e.end, end);
    if (f > s) busy += f - s;
  }
  return Math.max(0, (end - now - busy) / 3600);
}

function renderTasks() {
  const c = classifyTasks(snap);
  $("n-overdue").textContent = c.overdue.length;
  $("tally-overdue").classList.toggle("bad", c.overdue.length > 0);
  $("n-today").textContent = c.today.length;
  $("n-free").textContent = freeHoursToday().toFixed(1);

  // Overdue first — it is the only part of this page that is genuinely a problem.
  const rows = [...c.overdue.map((t) => ({ ...t, over: true })), ...c.today];
  $("tasklist").innerHTML = rows.slice(0, 12).map((t) => `
    <div class="task${t.over ? " over" : ""}${t.priority === 4 ? " p4" : ""}${closing.has(t.id) ? " done" : ""}"
         data-id="${esc(t.id)}">
      <span class="taskwhen">${esc(t.over ? "overdue" : t.due_at ? hhmm(t.due_at) : "today")}</span>
      <span class="taskwhat">${esc(t.title)}</span>
      <button class="tick" type="button" data-close="${esc(t.id)}"
              aria-label="mark done: ${esc(t.title)}">✓</button>
    </div>`).join("") || `<div class="taskempty">nothing due · clear</div>`;
}

// ---------------------------------------------------------------- closing a task
//
// The one write on this panel (ADR-0067). POST /api/tasks/<id>/close -> hub nginx injects
// the bearer -> agenda-control on msa2 closes it in Todoist and rings taskmesh-sync after
// a minute of quiet. The browser never holds a credential and never talks to Todoist.
//
// OPTIMISTIC, because the truth takes minutes to come back: the close lands in Todoist at
// once, but the reconciler propagates todoist -> hub -> clickup, and only then does Reclaim
// drop the calendar block. Waiting for /api/agenda to reflect it would leave the row
// looking untouched for a whole poll cycle, which reads as a dead button. So the row
// strikes immediately and `closing` holds it struck across re-renders — and if the POST
// fails the row un-strikes and says so, because an optimistic UI that silently keeps a
// failed close is worse than no button at all.
const closing = new Set();

async function closeTask(id, row) {
  if (!id || closing.has(id)) return;
  closing.add(id);
  row?.classList.add("done");
  try {
    const r = await fetch(`/api/tasks/${encodeURIComponent(id)}/close`,
      { method: "POST", cache: "no-store" });
    if (!r.ok) throw new Error(`close -> ${r.status}`);
    // Do NOT re-poll immediately: Todoist has it, but our own 5-min collector has not
    // re-read it yet, so an early refresh would resurrect the row we just struck. The
    // next scheduled poll (or the one after) drops it for real.
  } catch {
    closing.delete(id);
    row?.classList.remove("done");
    row?.classList.add("failed");
    setTimeout(() => row?.classList.remove("failed"), 4000);
  }
}

// Delegated: rows are re-rendered on every poll, so per-row listeners would leak.
$("tasklist").addEventListener("click", (e) => {
  const btn = e.target.closest("[data-close]");
  if (btn) closeTask(btn.getAttribute("data-close"), btn.closest(".task"));
});

function renderAll() {
  if (!snap) return;
  renderNow();
  renderStrip();
  renderUpNext();
  renderTasks();
}

async function pollAgenda() {
  try {
    snap = await getJSON("/api/agenda");
    // 5 min writer; grey past ~3x that, the app.js staleness rule.
    const age = ageSeconds(snap.collected_at);
    const stale = age == null || age > 900;
    for (const id of ["card-upnext", "card-tasks", "strip-wrap"]) {
      $(id).classList.toggle("stale", stale);
    }
    const ageEl = $("agenda-age");
    ageEl.classList.toggle("bad", stale || (snap.degraded ?? []).length > 0);
    // A half-dead feed says WHICH half — the collector isolates its two sources, and a
    // wall that silently drops the task counts is worse than one that admits it.
    ageEl.textContent = (snap.degraded ?? []).length
      ? snap.degraded.map((d) => String(d).split(":")[0]).join(" + ") + " down"
      : age == null ? "no data" : age < 90 ? `${age}s` : `${Math.round(age / 60)}m old`;
    renderAll();
    markUp("agenda");
  } catch {
    for (const id of ["card-upnext", "card-tasks", "strip-wrap"]) $(id).classList.add("stale");
    $("agenda-age").textContent = "unreachable";
    $("agenda-age").classList.add("bad");
    markDown("agenda");
  }
}

// ---------------------------------------------------------------- offline + self-reload

const upState = { agenda: true };
function markUp(k) { upState[k] = true; refreshBanner(); }
function markDown(k) { upState[k] = false; refreshBanner(); }
function refreshBanner() {
  $("offline").classList.toggle("hidden", Object.values(upState).some(Boolean));
}

// Same rule as app.js: watch every file this page is made of. Polling only the HTML
// meant a change to agenda.js alone never reached the wall.
const WATCHED = [location.pathname, "/agenda.js", "/app.css"];
const pageTags = new Map();
async function pollVersion() {
  for (const url of WATCHED) {
    try {
      const r = await fetch(url, { method: "HEAD", cache: "no-store" });
      const tag = r.headers.get("etag");
      if (!tag) continue;
      if (pageTags.has(url) && pageTags.get(url) !== tag) { location.reload(); return; }
      pageTags.set(url, tag);
    } catch { /* the offline banner already covers this */ }
  }
}

// ---------------------------------------------------------------- the wall comes home
//
// The kiosk's resting page is the home screen (Daniel: the estate dashboard is what the
// wall is FOR). Any other page is something you walked up and opened, so after a long
// idle the panel returns by itself rather than sitting on a stale agenda all evening.
//
// Gated on the wall, NOT on every viewer: a desktop tab that yanks itself back to home
// after an hour is obnoxious. wallpi's kiosk URL carries `?wall=1`, stashed in
// sessionStorage so it survives navigation between hub pages within that tab.
const IDLE_HOME_MS = 60 * 60 * 1000;
if (new URLSearchParams(location.search).get("wall") === "1") {
  try { sessionStorage.setItem("wall", "1"); } catch { /* private mode: just skip */ }
}
let isWall = false;
try { isWall = sessionStorage.getItem("wall") === "1"; } catch { isWall = false; }

if (isWall) {
  let idleTimer = null;
  const goHome = () => { location.href = "/?wall=1"; };
  const resetIdle = () => {
    clearTimeout(idleTimer);
    idleTimer = setTimeout(goHome, IDLE_HOME_MS);
  };
  for (const ev of ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"]) {
    addEventListener(ev, resetIdle, { passive: true });
  }
  resetIdle();
}

// ---------------------------------------------------------------- the parked cursor
// Same trick as app.js: labwc parks a pointer at session start and nothing moves it.
// `pointerType` is the whole thing — touch must NOT reveal it, or the first tap on this
// page would restore the cursor permanently.
document.documentElement.classList.add("nocursor");
addEventListener("pointermove", (e) => {
  if (e.pointerType === "mouse") document.documentElement.classList.remove("nocursor");
}, { passive: true });

// ---------------------------------------------------------------- cadences
//
// ⭐⭐ This poll is the DEMAND SIGNAL for the whole agenda feed — the clearest case in
// the estate, because /api/agenda is fetched by this page and nothing else. The pod's
// nginx records the request and a systemd .path unit on msa2 fires the collector on
// it, so opening this page fetches the day in about a second, and closing it stops
// every Google and Todoist call dead (hosts/msa2/{hub-demand,agenda-stats}.nix).
//
// Which means: DO NOT poll while hidden. A backgrounded tab would keep a calendar
// collector running against two external APIs for a page nobody is looking at.
tickClock();
setInterval(tickClock, 1000);
pollAgenda(); pollVersion();
setInterval(() => { if (!document.hidden) pollAgenda(); }, 60_000);
// Coming back to the page refreshes it at once rather than up to a minute later.
addEventListener("visibilitychange", () => { if (!document.hidden) pollAgenda(); });
// The window is rolling, so the layout ages even when the payload does not.
setInterval(renderAll, 30_000);
setInterval(pollVersion, 300_000);
addEventListener("resize", renderStrip, { passive: true });
