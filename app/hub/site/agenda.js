// app/hub/site/agenda.js — the agenda page's whole runtime (ADR-0058 mold: vanilla).
//
// One poller, /api/agenda every 60 s — and 2, 4 and 8 s after the fetch that starts a view
// (`viewAgenda`, below) — plus a 1 s clock and a 30 s re-layout of the strip (the window is
// rolling, so blocks slide leftwards even when the data has not changed).
//
// ALL time reasoning lives here, on purpose. The collector ships epochs and Todoist's
// `due` string verbatim and does no timezone work at all, because only the page knows
// Europe/Berlin — estate hosts (the wall's box included) run UTC, so the browser's own zone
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
// One task's place against now: "overdue", "today", "later" — or "none", for no date.
function dueState(t, now, today) {
  if (!t.due) return "none";
  if (t.due_at) return t.due_at < now ? "overdue" : dayKey(t.due_at) === today ? "today" : "later";
  const k = String(t.due).slice(0, 10);
  return k < today ? "overdue" : k === today ? "today" : "later";
}

function classifyTasks(d) {
  const now = Date.now() / 1000;
  const today = dayKey(now);
  const out = { overdue: [], today: [], rest: [] };
  for (const t of d?.tasks ?? []) {
    const s = dueState(t, now, today);
    (s === "overdue" ? out.overdue : s === "today" ? out.today : out.rest).push(t);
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

// ---------------------------------------------------------------- which list
//
// The list shows what is due unless a project's button is pressed. `due` is the wall's
// resting read; every Todoist project with an open task gets a button beside it, because
// a task that is not due yet is on no other part of this page (Daniel, 2026-10-06: every
// project but the archived ones, and none while it is empty).
//
// The choice lives in memory and nowhere else, on purpose: a reload, a deploy and the
// wall's own return home all come back to `due`, so the panel never rests on a list
// somebody tapped an hour ago.
let view = "due";
const DUE_ROWS = 12;

const openProjects = (d) => (d?.projects ?? []).filter((p) => p.open > 0);

let viewsDrawn = "";
function renderViews(nDue) {
  const ps = openProjects(snap);
  // One button is not a choice: with no project to switch to — none has an open task,
  // or the feed could not read them — the row stays empty and the list is `due`.
  const chips = ps.length
    ? [{ id: "due", name: "due", n: nDue }, ...ps.map((p) => ({ id: p.id, name: p.name, n: p.open }))]
    : [];
  const html = chips.map((c) => `
    <button class="viewchip${c.id === view ? " current" : ""}" type="button"
            data-view="${esc(c.id)}" aria-pressed="${c.id === view}">
      <span class="viewname">${esc(c.name)}</span><span class="viewn">${esc(c.n)}</span>
    </button>`).join("");
  // Rewritten only when it changed: the page re-renders every 30 s, and replacing a
  // button between a finger's down and its up swallows the tap.
  if (html !== viewsDrawn) {
    $("views").innerHTML = html;
    viewsDrawn = html;
  }
}

// A day further out than today, kept as short as the when-column is wide: "tomorrow",
// then "8 Oct", and "8 Oct 27" once it is another year.
//
// A day key is a calendar date, so its arithmetic is done at noon UTC — the same date in
// Berlin summer and winter, and a day that is 23 or 25 hours long there cannot shift it.
function dayLabel(t, now) {
  const k = t.due_at ? dayKey(t.due_at) : String(t.due).slice(0, 10);
  const today = dayKey(now);
  const noon = (key) => Date.parse(`${key}T12:00:00Z`);
  if (k === new Date(noon(today) + 86400e3).toISOString().slice(0, 10)) return "tomorrow";
  const opts = { day: "numeric", month: "short", timeZone: TZ };
  if (k.slice(0, 4) !== today.slice(0, 4)) opts.year = "2-digit";
  return new Date(noon(k)).toLocaleDateString("en-GB", opts);
}

// A project's rows in the order they come due, undated ones last. The feed already
// orders them by Todoist's date string; this re-sorts with what only the page knows —
// the Berlin day — so a task timed just after midnight lands on its own day, and within
// a day the timed ones lead. The sort is stable, so undated rows keep the feed's order,
// which is the project's manual one.
function projectRows(p, now, today) {
  const key = (t) => !t.due ? [1, "", 0]
    : t.due_at ? [0, dayKey(t.due_at), t.due_at]
      : [0, String(t.due).slice(0, 10), Number.MAX_SAFE_INTEGER];
  return p.tasks.map((t) => ({ t, k: key(t), state: dueState(t, now, today) }))
    .sort((a, b) => a.k[0] - b.k[0] || (a.k[1] > b.k[1]) - (a.k[1] < b.k[1]) || a.k[2] - b.k[2]);
}

// One row, the same in every list — so the ✓ and the red of an overdue task mean the
// same thing wherever the task is read.
function taskRow(t, state, now) {
  const over = state === "overdue";
  const when = over ? "overdue"
    : state === "today" ? (t.due_at ? hhmm(t.due_at) : "today")
      : state === "later" ? dayLabel(t, now) : "no date";
  return `
    <div class="task${over ? " over" : ""}${t.priority === 4 ? " p4" : ""}${closing.has(t.id) ? " done" : ""}"
         data-id="${esc(t.id)}">
      <span class="taskwhen">${esc(when)}</span>
      <span class="taskwhat">${esc(t.title)}</span>
      <button class="tick" type="button" data-close="${esc(t.id)}"
              aria-label="mark done: ${esc(t.title)}">✓</button>
    </div>`;
}

function renderTasks() {
  const c = classifyTasks(snap);
  $("n-overdue").textContent = c.overdue.length;
  $("tally-overdue").classList.toggle("bad", c.overdue.length > 0);
  $("n-today").textContent = c.today.length;
  $("n-free").textContent = freeHoursToday().toFixed(1);

  const now = Date.now() / 1000;
  // A project that emptied, or a feed that could not read the projects this time, has no
  // list to show — the view goes back to `due` rather than drawing a blank.
  const proj = openProjects(snap).find((p) => p.id === view);
  if (!proj) view = "due";
  renderViews(c.overdue.length + c.today.length);

  let rows, shown, tail = "";
  if (proj) {
    // A project is shown whole: this page scrolls, and the rows past the fold are the
    // ones the due list could never show. What the FEED left out it says by count.
    rows = projectRows(proj, now, dayKey(now)).map((r) => taskRow(r.t, r.state, now));
    shown = rows.length;
    if (proj.open > shown) tail = `+${proj.open - shown} more in Todoist`;
  } else {
    // Overdue first — it is the only part of this page that is genuinely a problem.
    rows = [...c.overdue.map((t) => taskRow(t, "overdue", now)),
      ...c.today.map((t) => taskRow(t, "today", now))];
    shown = Math.min(rows.length, DUE_ROWS);
    // The resting list stays short enough to read from across the room, and says how
    // many rows that cost. Until 2026-10-06 it dropped them without a word.
    if (rows.length > shown) tail = `+${rows.length - shown} more`;
  }
  $("tasklist").innerHTML =
    (rows.slice(0, shown).join("") || `<div class="taskempty">nothing due · clear</div>`)
    + (tail ? `<div class="taskmore">${esc(tail)}</div>` : "");
}

$("views").addEventListener("click", (e) => {
  const chip = e.target.closest("[data-view]");
  if (!chip || !snap) return;
  view = chip.getAttribute("data-view");
  renderTasks();
});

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
//
// id -> null while the POST is in flight, then { seen, n }: the snapshot the page was
// showing when Todoist took the close, and how many newer ones it has fetched since.
const closing = new Map();

async function closeTask(id, row) {
  if (!id || closing.has(id)) return;
  closing.set(id, null);
  row?.classList.add("done");
  try {
    const r = await fetch(`/api/tasks/${encodeURIComponent(id)}/close`,
      { method: "POST", cache: "no-store" });
    if (!r.ok) throw new Error(`close -> ${r.status}`);
    // Do NOT re-poll immediately: Todoist has it, but our own 5-min collector has not
    // re-read it yet, so an early refresh would resurrect the row we just struck. The
    // next scheduled poll (or the one after) drops it for real.
    closing.set(id, { seen: snap?.collected_at ?? null, n: 0 });
  } catch {
    closing.delete(id);
    row?.classList.remove("done");
    row?.classList.add("failed");
    setTimeout(() => row?.classList.remove("failed"), 4000);
  }
}

// A struck row is let go once the page has fetched TWO newer snapshots since Todoist took
// the close. The first may have been written just before the tap and only fetched after
// it; the second was written after that fetch, and the collector leaves five minutes
// between two runs, so it has read Todoist since the close. From then on the feed is the
// truth again: the task is gone — or it is a recurring one, back with its next date, or
// something reopened it, and a row struck for good would hide both. In the due list a
// closed task simply leaves; in a project's list a recurring one never does.
// Counted in snapshots rather than seconds: the wall's clock was a Pi's until 2026-11-11, and a
// snapshot needs no clock at all.
function settleClosed() {
  for (const [id, c] of closing) {
    if (!c || c.seen === snap.collected_at) continue;
    c.seen = snap.collected_at;
    c.n += 1;
    if (c.n >= 2) closing.delete(id);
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
    settleClosed();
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

// The fetch that starts a view — the page opening, the wall waking, the tab coming back — is
// the one that wakes the collector on msa2 (its demand byte fires agenda-stats.path), and it is
// answered with the snapshot from the last time anyone looked, before that run has begun. The
// run takes under two seconds (1.16–1.57 s, all thirteen in msa2's journal from 2026-11-15 to
// -23), so the page looks again 2, 4 and 8 s later and stops at the first snapshot other than the
// one the view started on; left to the minute's poll, a tapped agenda showed the day a minute
// late ([[agenda-fresh-on-open]]). A snapshot younger than the gate's minimum wakes no run, and
// three looks find nothing new: three skips on msa2, then the minute's poll as before. Told
// apart by snapshot, never by clock — the closes' rule (settleClosed). A newer view supersedes
// the looks of an older one.
const FOLLOW_MS = [2_000, 2_000, 4_000];
let viewGen = 0;
async function viewAgenda() {
  if (!hubWall.mayAsk()) return;
  const gen = ++viewGen;
  await pollAgenda();
  const seen = snap?.collected_at ?? null;
  for (const ms of FOLLOW_MS) {
    await new Promise((r) => setTimeout(r, ms));
    if (gen !== viewGen || !hubWall.mayAsk()) return;
    await pollAgenda();
    if ((snap?.collected_at ?? null) !== seen) return;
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
// meant a change to agenda.js alone never reached the wall. wall.js is one of them on
// every page (check.py's static pass reds a list without it).
const WATCHED = [location.pathname, "/agenda.js", "/app.css", "/wall.js"];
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

// ---------------------------------------------------------------- cadences
//
// ⭐⭐ This poll is the DEMAND SIGNAL for the whole agenda feed — the clearest case in
// the estate, because /api/agenda is fetched by this page and nothing else. The pod's
// nginx records the request and a systemd .path unit on msa2 fires the collector on
// it, so opening this page fetches the day — shown by the looks after the opening fetch
// (viewAgenda) — and closing it stops every Google and Todoist call dead
// (hosts/msa2/{hub-demand,agenda-stats}.nix).
//
// Which means: DO NOT poll while nobody can see it. A backgrounded tab, or the wall with
// its screen switched off, would keep a calendar collector running against two external
// APIs for a page nobody is looking at — `hubWall.mayAsk()` (wall.js) answers both, and
// on the wall it waits for the box's first answer, so a page that loads dark asks nothing.
const pollIfAsked = () => { if (hubWall.mayAsk()) pollAgenda(); };
tickClock();
setInterval(tickClock, 1000);
viewAgenda(); pollVersion();
setInterval(pollIfAsked, 60_000);
// Coming back to the page, or the wall waking, starts a view: a fetch at once rather than up
// to a minute later, and the looks after it.
addEventListener("visibilitychange", viewAgenda);
hubWall.onChange(viewAgenda);
// The window is rolling, so the layout ages even when the payload does not.
setInterval(renderAll, 30_000);
setInterval(pollVersion, 300_000);
addEventListener("resize", renderStrip, { passive: true });
