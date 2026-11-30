// app/hub/site/board.js — the board page's whole runtime (ADR-0058 mold: vanilla).
//
// One poller, /api/board every 60 s — and 2, 4 and 8 s after the fetch that starts a view
// (`viewBoard`, below) — plus a 1 s clock. No spawn queue, no area queue,
// no syncList: the home screen's machinery exists because its data changes every ten
// seconds, and a task board changes when a merge lands. The only continuous motion on
// this page is a RUNNING session's orbiting arc, which app.css already owns.
//
// The chronicle (/api/board/closed, ~2.4 MB) is fetched LAZILY — the first time a
// [[wiki-link]] points at a closed task and never again. It logs demand to the same
// board.log the poll does, so following a link can never find the collector gated off.
"use strict";

const $ = (id) => document.getElementById(id);
const TZ = "Europe/Berlin";
const SVGNS = "http://www.w3.org/2000/svg";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

async function getJSON(url) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), 20000);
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

// "4 min" / "2 h" / "3 d" — the same vocabulary the home screen's `.age` uses.
function ago(sec) {
  if (sec === null) return "";
  if (sec < 90) return `${sec}s`;
  if (sec < 5400) return `${Math.round(sec / 60)} min`;
  if (sec < 172800) return `${Math.round(sec / 3600)} h`;
  return `${Math.round(sec / 86400)} d`;
}

// ---------------------------------------------------------------- clock
// Identical to agenda.js: all time reasoning lives on the page because only the page
// knows Europe/Berlin — every estate host, the wall's box included, runs UTC.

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

// ---------------------------------------------------------------- the status node
//
// Lifted from app.js verbatim, because it is the same object: the press ladder's
// stations, a CI lane's jobs and a goal's sessions are all "a step in an ordered walk
// with a verdict". app.css §the status node owns every state's look; `--d` sets size.
function makeNode(st) {
  const el = document.createElement("span");
  el.className = "node";
  const svg = document.createElementNS(SVGNS, "svg");
  svg.setAttribute("viewBox", "0 0 44 44");
  svg.setAttribute("aria-hidden", "true");
  // No style="" anywhere: the container sends `style-src 'self'`, which drops parsed
  // inline styles outright (#769).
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
  el.dataset.st = st;
  if (st === "run") el.dataset.indet = "";  // a session has no honest fraction
  return el;
}

function makeLink() {
  const s = document.createElementNS(SVGNS, "svg");
  s.setAttribute("class", "rlink");
  s.setAttribute("preserveAspectRatio", "none");
  s.setAttribute("aria-hidden", "true");
  s.setAttribute("viewBox", "0 0 100 2");
  s.innerHTML = '<line class="rl-base" x1="0" x2="100" y1="1" y2="1" pathLength="1"/>'
              + '<line class="rl-done" x1="0" x2="100" y1="1" y2="1" pathLength="1"/>';
  return s;
}

// The board's words in the node's vocabulary.
//   planned → engraved   running → an orbiting arc   done → a tick
//   dropped → SKIP, a third state that is not done — which is exactly what the board
//             law means by a dropped session, and what `tasks.sh` draws as ✗.
const SESSION_ST = { planned: "todo", running: "run", done: "ok", dropped: "skip" };
// A task's own status. `queued` is deliberately absent: it draws NO node at all.
const TASK_ST = { active: "run", blocked: "wait", dropped: "skip", done: "ok" };

// ⭐ THE WALK IS NOT A PREFIX. taskboard-schedule is #1 done, #2 planned, #3 done —
// session 3 was taken out of order once its precondition was met five times over. A
// rail filled from the left would draw that as "two done, one to go", which is a
// different arc. So each link is coloured from its OWN TWO ENDPOINTS: you arrived
// here, and you had left there. A hole in the middle stays a visible hole.
const settled = (st) => st === "done" || st === "dropped";
const reached = (st) => st !== "planned";

// ---------------------------------------------------------------- what can start
//
// ⭐ WHAT CAN START COMES FIRST (Daniel, [[board-shows-what-can-start]]'s Briefing): "ready means
// — work on this can start now". The collector says what every row waits on (`waits`,
// board_stats.py: its own open blockers, a `blocked-until` date still ahead (`until`) or `status:
// blocked`, else a goal above it that waits, named as `via`), and the page orders and dims by that
// alone — it decides nothing itself, the date included: from its day the collector says no wait,
// and the row is drawn as one that can start, nothing dimmed (Daniel, 2026-11-26).
// Inside every list what can start comes first and what waits sinks below it, each in the
// tool's own order, and every waiting row says what it waits on. No hue: waiting is a fact
// about the schedule, not a fault.
//
// ⚠ A payload from before the field — read in the minutes between a landing and the
// collector's first run on the new code — says nothing about what waits, and that is not
// "nothing waits". The page then draws the board it drew before, the tool's order and the
// `blocked by` line, and the band's ready and waiting read "–".
const knows = () => Boolean(snap?.counts && "waiting" in snap.counts);

// ⭐ ONE RULE FOR THE ARCS AND THE PLAN (Daniel, [[board-shows-what-can-start]] session 4). A goal's
// place is its next session's, as the collector's plan says it (`plan`, board/v4): it waits when
// it, a goal above it, or a task of that session waits on open work. quiet-hours-removed shows why:
// its own row waits on nothing, but its first session's task waits on pi-consolidation's work, so
// the board filed it under "once its precondition holds" while the plan drew it waiting.
//
// ⭐ A goal no session is planned for has a place of its own (Daniel, 2026-11-30,
// [[board-goals-without-sessions]]: "same group as plan"). The plan gives each a row (board/v6,
// `unplanned`) with what it waits on: one that waits goes with what waits, and one that waits on
// nothing sits under "no session planned" — never under "can start now", where it sat while the
// arcs gave it its own wait alone, 18 such goals on 2026-11-30 among 5 that could start. A feed
// from before board/v6 names those goals only, and a feed from before the plan names nothing: the
// page then keeps the rule it used before them — the goal's own wait, then its next session's
// precondition.
let laneIdx = { of: undefined, by: new Map(), bare: new Map() };
function planIndex() {
  if (laneIdx.of !== snap) {
    const lanes = Array.isArray(snap?.plan?.lanes) ? snap.plan.lanes : [];
    const rows = Array.isArray(snap?.plan?.unplanned) ? snap.plan.unplanned : [];
    laneIdx = { of: snap, by: new Map(lanes.map((l) => [l.goal, l])),
                bare: new Map(rows.filter((u) => u && typeof u === "object").map((u) => [u.goal, u])) };
  }
  return laneIdx;
}
const laneOf = (slug) => planIndex().by.get(slug) ?? null;
const bareOf = (slug) => planIndex().bare.get(slug) ?? null;
function startOf(g) {
  const lane = laneOf(g.slug);
  if (lane) return lane.state;
  const bare = bareOf(g.slug);
  if (bare) return bare.waits ? "waits" : "unplanned";
  if (g.waits) return "waits";
  const n = g.walk?.next;
  return n && n.status !== "running" && n.precondition ? "once" : "ready";
}
// What a goal waits on, as its arc says it: its next session's wait, which holds its own.
const goalWait = (g) => (startOf(g) === "waits"
  ? laneOf(g.slug)?.sessions?.[0]?.waits ?? bareOf(g.slug)?.waits ?? g.waits : null);
const waitOf = (n) => (n.walk ? goalWait(n) : n.waits);
const readyFirst = (ns) => (knows()
  ? [...ns.filter((n) => !waitOf(n)), ...ns.filter((n) => waitOf(n))] : ns);

// An arc's place: 0 can start now, or runs; 1 can start once its next session's precondition
// holds — prose, which nothing can read, so it may still have to wait — or once the work it is
// planned after is done; 2 has no session planned, so none can start, and waits on nothing — its
// sessions are designed when it is picked up; 3 waits on other work or a date.
const TIER_OF = { ready: 0, running: 0, once: 1, unplanned: 2, waits: 3 };
const tierOf = (g) => TIER_OF[startOf(g)] ?? 0;
const TIER_LABEL = [null, "once its precondition holds", "no session planned",
                    "waits on other work or a date"];
const byTier = (gs) => (knows() ? [0, 1, 2, 3].flatMap((k) => gs.filter((g) => tierOf(g) === k)) : gs);

// The day a row waits for, in the page's words — "Fri 27 Nov", the year only when it is not the
// year the board was read in — or as written, should it be no date a calendar has (the tool's
// lint refuses those at the gate, and the collector names one rather than pass it in silence).
function untilDay(iso) {
  const t = dayMs(iso);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso) || !Number.isFinite(t) || isoDay(t) !== iso) return iso;
  const year = iso.slice(0, 4);
  return year === String(snap?.collected_at ?? "").slice(0, 4) ? fmtLong(t) : `${fmtLong(t)} ${year}`;
}

// What a waiting row says beside it: what it waits on, the day it waits for, and the goal it
// waits through. A date needs no reason beside it (Daniel, 2026-11-26).
function waitLine(w) {
  const what = [w.on.length ? `on ${w.on.join(", ")}` : null,
                w.until ? `until ${untilDay(w.until)}` : null].filter(Boolean);
  const line = what.length ? `waits ${what.join(" · ")}` : "waits — blocked";
  return w.via ? `${line} · through ${w.via}` : line;
}

// ---------------------------------------------------------------- the arcs

function arcTrack(sessions) {
  const track = document.createElement("div");
  track.className = "bwalk";
  sessions.forEach((s, i) => {
    const cell = document.createElement("div");
    const walked = i > 0 && settled(sessions[i - 1].status) && reached(s.status);
    cell.className = `cistage${i ? "" : " nolink"}${walked ? " walked" : ""}`
                   + `${s.status === "running" ? " on" : ""}`;
    cell.appendChild(makeLink());
    cell.appendChild(makeNode(SESSION_ST[s.status] ?? "todo"));
    const name = document.createElement("span");
    name.className = "ciname";
    name.textContent = `#${s.n} ${s.title}`;
    cell.appendChild(name);
    track.appendChild(cell);
  });
  return track;
}

function arcBlock(goal, depth) {
  const box = document.createElement("section");
  const waits = knows() && goalWait(goal);
  box.className = `barc${depth ? " epic" : ""}${waits ? " waits" : ""}`;

  const head = document.createElement("div");
  head.className = "archead";
  head.innerHTML =
      `<a class="arcname" href="#${esc(goal.slug)}">${esc(goal.slug)}</a>`
    + `<span class="arcwhat">${esc(goal.desc)}</span>`
    + `<span class="arcmeta">${esc(goal.area)}</span>`;
  box.appendChild(head);
  if (waits) {
    const line = document.createElement("div");
    line.className = "arcwait";
    line.textContent = waitLine(waits);
    box.appendChild(line);
  }

  const w = goal.walk;
  if (w.total === 0) {
    // Intent before decomposition is a legitimate state, and the ABSENCE of a track is
    // the fact. An empty rail would read as a walk whose stations failed to load.
    const note = document.createElement("div");
    note.className = "arcnote intent";
    note.textContent = "no sessions yet — intent before decomposition";
    box.appendChild(note);
  } else {
    box.appendChild(arcTrack(goal.sessions));
    const note = document.createElement("div");
    note.className = "arcnote";
    const n = w.next;
    const bits = [`<b>${w.done}/${w.total} sessions</b>`];
    if (n) {
      bits.push(`${n.status === "running" ? "running" : "next"} `
              + `<b>#${n.n} ${esc(n.title)}</b>`);
      if (n.kind) bits.push(esc(n.kind));
      // "waiting on" is a hard wait's word now; a precondition is prose that may already hold.
      if (!knows() && n.precondition) bits.push(`waiting on ${esc(n.precondition)}`);
      else if (n.precondition && n.status !== "running") bits.push(`once ${esc(n.precondition)}`);
      // The work the plan has it after, which it does not wait on (a soft `after:`).
      const after = laneOf(goal.slug)?.sessions?.[0]?.after ?? [];
      if (after.length && n.status !== "running") bits.push(`after ${esc(after.join(", "))}`);
    } else {
      bits.push("every session settled");
    }
    note.innerHTML = bits.join(" · ");
    box.appendChild(note);
  }

  if (goal.children.length) {
    const kids = document.createElement("div");
    kids.className = "arckids";
    for (const c of readyFirst(goal.children)) {
      // A child carrying `walk` is an EPIC — a goal nested under a goal. It keeps a
      // goal's whole shape, track included, one indent in.
      kids.appendChild(c.walk ? arcBlock(c, depth + 1) : qrow(c, 0));
    }
    box.appendChild(kids);
  }
  return box;
}

// ---------------------------------------------------------------- the queue

function qrow(t, depth) {
  const row = document.createElement("a");
  const waits = knows() && t.waits;
  row.className = `qrow d${Math.min(depth, 3)}${waits ? " waits" : ""}`;
  row.href = `#${t.slug}`;

  const head = document.createElement("div");
  head.className = "qhead";
  // ⭐ A queued row draws NO mark: 78 of 79 live tasks are queued, so a glyph on every
  // row carries no information and costs the page its quiet.
  const st = TASK_ST[t.status];
  if (st) head.appendChild(makeNode(st));
  const slug = document.createElement("span");
  slug.className = "qslug";
  slug.textContent = t.slug;
  head.appendChild(slug);
  const area = document.createElement("span");
  area.className = "qarea";
  area.textContent = t.area;
  head.appendChild(area);
  row.appendChild(head);

  const desc = document.createElement("div");
  desc.className = "qdesc";
  desc.textContent = t.desc;
  row.appendChild(desc);

  // --dim, never --warn: hue is severity only, and waiting is a FACT, not a fault. A blocker
  // that has closed is satisfied, so the line names only what is still open.
  const line = waits ? waitLine(t.waits)
    : !knows() && t.blocked_by.length ? `blocked by ${t.blocked_by.join(", ")}` : null;
  if (line) {
    const b = document.createElement("div");
    b.className = "qblock";
    b.textContent = line;
    row.appendChild(b);
  }

  const out = document.createDocumentFragment();
  out.appendChild(row);
  for (const c of readyFirst(t.children)) out.appendChild(qrow(c, depth + 1));
  return out;
}

function fillList(id, rows) {
  const el = $(id);
  el.textContent = "";
  if (!rows.length) {
    const none = document.createElement("div");
    none.className = "qnone";
    none.textContent = "nothing here";
    el.appendChild(none);
    return;
  }
  for (const t of readyFirst(rows)) el.appendChild(qrow(t, 0));
}

// ---------------------------------------------------------------- the board render

let snap = null;

function renderBoard() {
  if (!snap) return;
  const c = snap.counts;
  const unread = snap.collected_at === null;

  // ⚠ "Could not look" is not "nothing there". The collector re-emits its LAST GOOD
  // payload with source.error set rather than an empty board; if it has never read one,
  // counts is null and the page says so instead of drawing an empty queue.
  const age = $("board-age");
  const secs = ageSeconds(snap.collected_at);
  age.textContent = unread ? "unread" : ago(secs);
  age.classList.toggle("bad", unread || (secs !== null && secs > 1800));

  // ⚠ Keyed on the SHA, never on the ref. The checkout deploy-pull maintains is
  // deliberately detached, so `ref` is null whenever the tree is parked on a sha that
  // is not the tracked branch's tip — and the first cut of this line, which required
  // BOTH, would then have printed nothing at all: a source line that vanishes exactly
  // when the source is interesting. A sha with no branch name says "detached", which
  // is the honest reading and visibly different from the normal one.
  const src = snap.source ?? {};
  const parts = [];
  if (src.short) {
    parts.push(src.ref ? `${src.ref} ${src.short}` : `detached ${src.short}`);
    const ca = ageSeconds(src.committed_at);
    if (ca !== null) parts.push(`committed ${ago(ca)} ago`);
  }
  if (src.error) parts.push(src.error);
  $("srcline").textContent = parts.length ? parts.join(" · ") : "source unread";
  $("srcline").classList.toggle("bad", Boolean(src.error));

  // Ready and waiting count TASKS (Daniel): a goal and a watch are rows, not work that starts.
  for (const [id, v] of [["n-ready", c?.ready],
                         ["n-waiting", c?.waiting], ["n-arcs", c?.goals],
                         ["n-closed", c?.closed]]) {
    $(id).textContent = v === undefined || v === null ? "–" : String(v);
  }
  renderOpenTile();
  const goals = byTier(snap.goals);

  // The in-flight sentence: the one running session, if there is one. `active` is the
  // board law's word for "being worked in a session" — not "landing".
  let running = null;
  const walkGoals = (gs) => {
    for (const g of gs) {
      const n = g.walk?.next;
      if (n && n.status === "running") running = { goal: g, s: n };
      walkGoals(g.children.filter((x) => x.walk));
    }
  };
  walkGoals(snap.goals);
  const now = $("flight-read"), next = $("flight-next");
  if (running) {
    now.textContent = running.goal.slug;
    now.classList.remove("free");
    next.innerHTML = `session <b>#${running.s.n} ${esc(running.s.title)}</b>`;
  } else {
    now.textContent = unread ? "board unread" : "nothing in flight";
    now.classList.add("free");
    // The first arc that can start now — never one that waits, or waits on its precondition.
    const nx = goals.filter((g) => !knows() || tierOf(g) === 0)
      .map((g) => g.walk?.next).find(Boolean);
    next.innerHTML = nx
      ? `next up <b>#${nx.n} ${esc(nx.title)}</b>`
      : "";
  }

  // The arcs in four groups, each in the tool's order, and a legend where each later one
  // starts — so an arc's place says why it is there.
  const arcs = $("arcs");
  arcs.textContent = "";
  let tier = 0;
  for (const g of goals) {
    const k = knows() ? tierOf(g) : 0;
    if (k !== tier) {
      tier = k;
      const label = document.createElement("h3");
      label.className = "sublegend btier";
      label.innerHTML = `${TIER_LABEL[k]} <span class="count">`
        + `${goals.filter((x) => tierOf(x) === k).length}</span>`;
      arcs.appendChild(label);
    }
    arcs.appendChild(arcBlock(g, 0));
  }
  $("arcs-count").textContent = snap.goals.length ? `${snap.goals.length} at the top` : "";
  $("arcs-wrap").classList.toggle("hidden", snap.goals.length === 0);

  fillList("q-front", snap.buckets.front);
  fillList("q-next", snap.buckets.next);
  fillList("q-later", snap.buckets.later);
  fillList("q-watches", snap.watches);
  $("c-front").textContent = c ? c.front : "";
  $("c-next").textContent = c ? c.next : "";
  $("c-later").textContent = c ? c.later : "";
  $("c-watches").textContent = c ? c.watches : "";
}

// ---------------------------------------------------------------- the plan view
//
// ⭐ TWO VIEWS, ONE SWITCH (Daniel, [[board-shows-what-can-start]]'s Briefing: "the switch"). The
// plan view draws how the queue moves — "a linechart, only caring about open tasks. closed tasks
// can be bars" (Daniel): the tasks open at the end of each day as a line, and the tasks finished
// beneath it on a strip of their own, because a stock and a flow never share a scale. Per day to
// 60 days, per Monday week beyond; 30, 60, 90 or 180 days, 90 first. The collector works the
// series out from the task files' own dates (`history`, board_stats.py) and the page draws it: it
// decides nothing about what was open when. A dropped task leaves the line and draws no bar.
//
// ⭐ The view and its window live in the URL, as the reader's task lives in the hash: the page
// reloads itself whenever one of its files changes (any merge lands one), and a view kept in a
// variable would drop back to the board on somebody else's merge. The band's `open` is the open
// count with its change over the same window, whichever view is showing.
//
// ⚠ A feed from before the field — read in the minutes between a landing and the collector's
// first run on the new code — has no history, and that is not "nothing was open": the chart says
// unread, and the band's trend reads "–".
const VIEWS = ["board", "plan"];
const WINDOWS = [30, 60, 90, 180];
const DAY = 86_400_000;

function viewState() {
  const q = new URLSearchParams(location.search);
  const view = q.get("view"), days = Number(q.get("days"));
  return { view: VIEWS.includes(view) ? view : "board", days: WINDOWS.includes(days) ? days : 90 };
}

// Replaced, never pushed: a switch is not a page to go back to.
function setViewState(view, days) {
  const q = new URLSearchParams(location.search);
  if (view === "board") q.delete("view"); else q.set("view", view);
  if (days === 90) q.delete("days"); else q.set("days", String(days));
  const s = q.toString();
  history.replaceState(history.state, "", `${location.pathname}${s ? `?${s}` : ""}${location.hash}`);
}

function paintSwitch() {
  const { view, days } = viewState();
  const mark = (c, on) => {
    c.classList.toggle("current", on);
    c.setAttribute("aria-pressed", String(on));
  };
  for (const c of $("board-views").querySelectorAll("[data-view]")) mark(c, c.dataset.view === view);
  for (const c of $("hist-range").querySelectorAll("[data-days]")) {
    mark(c, Number(c.dataset.days) === days);
  }
}

// A day is a calendar date — the files' own, which the tool writes in UTC — never a moment, so
// every one is UTC midnight here and a day is always 24 hours long.
const dayMs = (iso) => Date.parse(`${iso}T00:00:00Z`);
const isoDay = (t) => new Date(t).toISOString().slice(0, 10);
const fmtDay = (t) => new Date(t).toLocaleDateString("en-GB",
  { day: "numeric", month: "short", timeZone: "UTC" });
const fmtLong = (t) => new Date(t).toLocaleDateString("en-GB",
  { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
const signed = (d) => `${d > 0 ? "+" : d < 0 ? "−" : "±"}${Math.abs(d)}`;

// The collector's series, checked before a single mark is drawn from it: {from, to, open,
// finished, unplaced}, its days as times, or {unread: why}.
function series() {
  if (!snap || snap.collected_at === null) return { unread: "the board has not been read" };
  const h = snap.history;
  if (h === undefined || h === null) {
    return { unread: "this feed carries no history yet; the collector's next run adds it" };
  }
  const to = dayMs(h.to), from = h.from === null ? null : dayMs(h.from);
  const ok = Array.isArray(h.open) && Array.isArray(h.finished)
    && h.open.length === h.finished.length && Number.isFinite(to)
    && (h.open.length === 0 ? from === null
      : Number.isFinite(from) && Math.round((to - from) / DAY) + 1 === h.open.length);
  if (!ok) return { unread: "the feed's history does not add up" };
  return { from, to, open: h.open, finished: h.finished,
           unplaced: Array.isArray(h.unplaced) ? h.unplaced : [] };
}

// The window: the last DAYS days, today's among them, and the part of it the queue has existed for.
function windowOf(H, days) {
  const t1 = H.to, t0 = t1 - (days - 1) * DAY, s = Math.max(t0, H.from);
  return { t0, t1, s, i0: Math.round((s - H.from) / DAY), since: t0 < H.from };
}

// The change across the window, from its first day's end to today's.
function changeWords(H, w, days) {
  const d = H.open[H.open.length - 1] - H.open[w.i0];
  return `${signed(d)} ${w.since ? `since ${fmtDay(H.from)}` : `in ${days} d`}`;
}

function svgEl(tag, attrs, parent) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}
function svgText(attrs, s, parent) {
  const e = svgEl("text", attrs, parent);
  e.textContent = s;
  return e;
}

// The band's `open`: the tasks open now — the band's own count, which holds a task the line cannot
// place — its trend over the chart's window, and its change across it. No hue: a rising count is a
// fact about the queue, not a fault.
function renderOpenTile() {
  const c = snap?.counts;
  $("n-open").textContent = c?.tasks === undefined || c?.tasks === null ? "–" : String(c.tasks);
  const svg = $("open-spark"), trend = $("open-trend");
  svg.textContent = "";
  const H = series();
  if (H.unread || H.open.length === 0) {
    trend.textContent = " · –";
    return;
  }
  const { days } = viewState(), w = windowOf(H, days), vals = H.open.slice(w.i0);
  const wd = 110, ht = 20, max = Math.max(1, ...vals);
  const x = (i) => (vals.length > 1 ? (i / (vals.length - 1)) * wd : wd);
  const y = (v) => ht - (v / max) * ht;
  svg.setAttribute("viewBox", `0 0 ${wd} ${ht}`);
  const pts = vals.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`);
  svgEl("path", { class: "os-area", d: `M${x(0).toFixed(1)},${ht} L${pts.join(" L")} L${wd},${ht} Z` }, svg);
  svgEl("polyline", { class: "os-line", points: pts.join(" ") }, svg);
  svgEl("circle", { class: "os-dot", cx: wd, cy: y(vals[vals.length - 1]).toFixed(1), r: 3 }, svg);
  trend.textContent = ` · ${changeWords(H, w, days)}`;
}

const tip = $("hist-tip");
function showTip(html, cx, cy) {
  tip.innerHTML = html;                       // every value in it went through esc() or is a number
  tip.classList.remove("hidden");
  const r = tip.getBoundingClientRect();
  let left = cx + 16, top = cy + 14;
  if (left + r.width > innerWidth - 8) left = cx - r.width - 16;
  if (top + r.height > innerHeight - 8) top = cy - r.height - 14;
  tip.style.left = `${left}px`;               // CSSOM: the CSP drops style="" (#769)
  tip.style.top = `${top}px`;
}
const hideTip = () => tip.classList.add("hidden");

// A round step for the open axis — whole tasks, never 2.5 of one.
function niceStep(max, n) {
  if (!(max > 0)) return 1;
  const raw = max / n, p = 10 ** Math.floor(Math.log10(raw)), f = raw / p;
  return Math.max(1, (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 && p >= 10 ? 2.5 : f <= 5 ? 5 : 10) * p);
}

// What the chart was last drawn from: a minute's poll that brings nothing new leaves a finger's
// readout where it is.
let drawnKey = "";

function drawHistory(force = false) {
  if (!snap || $("plan-area").classList.contains("hidden")) return;
  const box = $("hist"), { days } = viewState();
  const key = JSON.stringify([snap.collected_at === null, snap.history ?? null, days,
                              box.clientWidth]);
  if (!force && key === drawnKey) return;
  drawnKey = key;
  hideTip();
  box.textContent = "";
  const note = $("hist-note"), sum = $("hist-sum"), H = series();
  note.textContent = "";
  note.classList.add("hidden");
  sum.textContent = "";
  if (H.unread) {
    box.innerHTML = `<p class="hc-unread">unread — ${esc(H.unread)}</p>`;
    return;
  }
  // ⚠ A task whose dates cannot place it is never dropped silently: the collector names it, and an
  // open one still counts in the band, so the line can end below the band's number.
  if (H.unplaced.length) {
    note.textContent = "not on the line — no date it can place: " + H.unplaced
      .map((u) => `${u.slug} (${u.live ? "open" : "closed"})`).join(", ");
    note.classList.remove("hidden");
  }
  if (H.open.length === 0) {
    box.innerHTML = '<p class="hc-unread">no task has a date the line can place</p>';
    return;
  }

  const W = box.clientWidth;
  const padL = 40, padR = 78, top = 10, lineH = 200, gap = 34, barH = 54, axisH = 24;
  const Ht = top + lineH + gap + barH + axisH;
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${Ht}`, height: Ht, role: "img",
                             "aria-label": "the tasks open at the end of each day, and the tasks "
                                         + "finished each day or week" }, box);
  const w = windowOf(H, days), { t0, t1, s } = w;
  const x = (t) => padL + ((t - t0) / (t1 - t0)) * (W - padL - padR);
  const at = (arr, t) => arr[Math.round((t - H.from) / DAY)];
  const vis = [];
  for (let t = s; t <= t1; t += DAY) vis.push({ t, v: at(H.open, t) });
  const vmax = Math.max(1, ...vis.map((p) => p.v));
  const step = niceStep(vmax, 5), ymax = Math.ceil((vmax * 1.06) / step) * step;
  const yL = (v) => top + lineH - (v / ymax) * lineH;
  const by0 = top + lineH + gap + barH;

  // Before the queue opened: a recessed well, said in words — never a line at zero.
  if (w.since) {
    const vx = x(H.from);
    svgEl("rect", { class: "hc-void", x: padL, y: top, width: Math.max(0, vx - padL),
                    height: by0 - top, rx: 6 }, svg);
    if (vx - padL >= 170) {
      svgText({ class: "hc-voidl", x: (padL + vx) / 2, y: top + lineH / 2, "text-anchor": "middle" },
              `the queue opened ${fmtDay(H.from)}`, svg);
    }
  }
  for (let v = 0; v <= ymax; v += step) {
    svgEl("line", { class: v ? "hc-grid" : "hc-base", x1: padL, x2: W - padR, y1: yL(v),
                    y2: yL(v) }, svg);
    svgText({ class: "hc-lab end", x: padL - 8, y: yL(v) + 3.5 }, String(v), svg);
  }
  const pts = vis.map((p) => `${x(p.t).toFixed(1)},${yL(p.v).toFixed(1)}`);
  svgEl("path", { class: "hc-area",
                  d: `M${x(s).toFixed(1)},${yL(0)} L${pts.join(" L")} L${x(t1).toFixed(1)},${yL(0)} Z` },
        svg);
  svgEl("polyline", { class: "hc-line", points: pts.join(" "), "data-from": isoDay(s),
                      "data-to": isoDay(t1) }, svg);
  const last = vis[vis.length - 1];
  svgEl("circle", { class: "hc-dot", cx: x(last.t), cy: yL(last.v), r: 4.5 }, svg);
  svgText({ class: "hc-endn", x: x(last.t) + 12, y: yL(last.v) + 4 }, String(last.v), svg);
  svgText({ class: "hc-endl", x: x(last.t) + 12, y: yL(last.v) + 19 }, "open", svg);

  // Finished: per day to 60 days, per Monday week beyond. A bin holds only the days inside the
  // window, and a week the window or today cuts short is drawn lighter and names its days.
  const weekly = days > 60, bins = [];
  if (weekly) {
    const dow = (new Date(s).getUTCDay() + 6) % 7;
    for (let wk = s - dow * DAY; wk <= t1; wk += 7 * DAY) {
      const a = Math.max(wk, s), b = Math.min(wk + 6 * DAY, t1);
      let n = 0;
      for (let t = a; t <= b; t += DAY) n += at(H.finished, t);
      bins.push({ a, b, n, part: b - a < 6 * DAY });
    }
  } else {
    for (let t = s; t <= t1; t += DAY) bins.push({ a: t, b: t, n: at(H.finished, t), part: false });
  }
  const bmax = Math.max(1, ...bins.map((b) => b.n));
  const yB = (v) => by0 - (v / bmax) * barH;
  svgEl("line", { class: "hc-base", x1: padL, x2: W - padR, y1: by0, y2: by0 }, svg);
  svgText({ class: "hc-cap", x: padL, y: by0 - barH - 12 },
          weekly ? "finished per week" : "finished per day", svg);
  const bw = Math.min(24, Math.max(2, x(t0 + (weekly ? 7 : 1) * DAY) - x(t0) - 2));
  const full = bins.filter((b) => !b.part);
  const tallest = full.reduce((m, b) => (b.n > m.n ? b : m), { n: 0 });
  const latest = [...bins].reverse().find((b) => b.n > 0);
  for (const b of bins) {
    if (!b.n) continue;
    const cx = x((b.a + b.b) / 2), h = by0 - yB(b.n), r = Math.min(4, bw / 2, h);
    const x0 = (cx - bw / 2).toFixed(1), x1 = (cx + bw / 2).toFixed(1);
    // a 4 px rounded data end, square at the baseline
    svgEl("path", { class: `hc-bar${b.part ? " part" : ""}`, "data-n": b.n,
                    "data-from": isoDay(b.a), "data-to": isoDay(b.b),
                    d: `M${x0},${by0} V${by0 - h + r} Q${x0},${by0 - h} ${+x0 + r},${by0 - h} `
                     + `H${+x1 - r} Q${x1},${by0 - h} ${x1},${by0 - h + r} V${by0} Z` }, svg);
    if (b === tallest || b === latest) {
      svgText({ class: "hc-blab", x: cx, y: by0 - h - 5 }, String(b.n), svg);
    }
  }
  // A tick on every Monday (the 1st of each month beyond 90 days), and a date under as many as
  // have room: on a phone every other one, so no two run into each other.
  let labelled = -Infinity;
  for (let t = t0; t <= t1; t += DAY) {
    const d = new Date(t);
    if (!(days > 90 ? d.getUTCDate() === 1 : d.getUTCDay() === 1)) continue;
    svgEl("line", { class: "hc-grid", x1: x(t), x2: x(t), y1: by0, y2: by0 + 5 }, svg);
    if (x(t) - labelled < 58) continue;
    svgText({ class: "hc-lab mid", x: x(t), y: by0 + 17 }, fmtDay(t), svg);
    labelled = x(t);
  }

  // The readout: the finger or the pointer finds the day, and one readout says both of its numbers.
  const xl = svgEl("line", { class: "hc-xhair hidden", y1: top, y2: by0 }, svg);
  const xd = svgEl("circle", { class: "hc-xdot hidden", r: 4.5 }, svg);
  const hit = svgEl("rect", { class: "hc-hit", x: padL, y: top, width: W - padL - padR,
                              height: by0 - top }, svg);
  const move = (ev) => {
    const r = svg.getBoundingClientRect();
    const px = ((ev.clientX - r.left) / r.width) * W;
    let t = t0 + Math.round(((px - padL) / (W - padL - padR)) * ((t1 - t0) / DAY)) * DAY;
    t = Math.min(t1, Math.max(s, t));
    const v = at(H.open, t);
    xl.setAttribute("x1", x(t));
    xl.setAttribute("x2", x(t));
    xd.setAttribute("cx", x(t));
    xd.setAttribute("cy", yL(v));
    xl.classList.remove("hidden");
    xd.classList.remove("hidden");
    const b = bins.find((q) => t >= q.a && t <= q.b);
    const fin = !weekly ? `${at(H.finished, t)} finished that day`
      : `${b ? b.n : 0} finished ${b && b.part ? `${fmtDay(b.a)} – ${fmtDay(b.b)}` : "that week"}`;
    showTip(`<div class="hc-tk">${esc(fmtLong(t))}</div><div class="hc-tv">${v} open</div>`
            + `<div class="hc-tl">${esc(fin)}</div>`, ev.clientX, ev.clientY);
  };
  hit.addEventListener("pointermove", move);
  hit.addEventListener("pointerdown", move);
  hit.addEventListener("pointerleave", () => {
    xl.classList.add("hidden");
    xd.classList.add("hidden");
    hideTip();
  });

  const fin = bins.reduce((a, b) => a + b.n, 0);
  sum.textContent = `${last.v} open · ${changeWords(H, w, days)} · ${fin} finished`;
}

// ---------------------------------------------------------------- the plan
//
// ⭐ ORDER, NEVER TIME (Daniel, [[board-shows-what-can-start]]'s Briefing: "it should show more a 'i
// can start this now' and 'this is blocked by that' rather than being an actual time prediction or
// 'deadline' tool"). One row per goal with a planned session, one column per step: a session sits
// one column after the session before it in its goal and after anything it waits on, so its column
// counts the steps in front of it — no dates, no durations, no window. The first column is *now*, and
// nothing that waits is drawn there: a wait the plan cannot place after other work — a date, work no
// session holds, a hand-set block — is one step in front of its session (Daniel, 2026-11-26). The
// collector places every session (`plan`, board_stats.py) and the page draws it: it decides no
// column, no state and no order of its own, and joins each session to its goal's row only for its
// title.
//
// Five looks, told apart by shape and weight, never by hue: can start now (solid), running (solid,
// brightest), once its precondition holds (outlined), after the session before it (dark), waits on
// other work or a date (dashed) — and from a date's day the session is drawn as if it had never
// waited (Daniel, 2026-11-26). Every wait between goals
// is a faint line; a finger or the pointer on a goal brightens its own and its soft `after:`, and
// dims every goal it shares none with. The goals
// others wait on come first with how many, then by name; what waits comes last, dimmed. A goal no
// session is planned for has a row and no bar (Daniel, 2026-11-30, [[board-goals-without-sessions]]:
// "Own group, before waits"): under a legend of its own between what can start and what waits, by his
// priority word, then by name, saying whether it has no sessions yet or every session settled and the
// open tasks it holds — and one that waits goes with what waits, saying what it waits on. A feed from
// before board/v6 names those goals only, and the plan names them beneath it as it did then. It
// dims with every goal a finger does not touch, and brightens nothing of its own: no wait between
// goals can reach a goal that has no session to hold it. A tap on a goal's name opens its
// file, as everywhere on the board.
//
// ⚠ A feed from before the field has no plan, which is not "nothing is planned": the plan says
// unread, and the arcs group by the rule the page used before it.
// app.css's .pl-head, .pl-group and .pl-lab, and the bars' height.
const PL_HEAD = 30, PL_GROUP = 26, PL_ROW = 46, PL_BAR = 18;
const PL_STATES = ["ready", "running", "once", "queued", "waits"];
const PL_WHY = { ready: "can start now", running: "running", queued: "after the session before it" };
const PL_KEYS = [["ready", "can start now"], ["running", "running"],
                 ["once", "can start once its precondition holds"],
                 ["queued", "after the session before it"], ["waits", "waits on other work or a date"]];
const PL_PRIORITIES = ["front", "next", "later"];

// The collector's plan, checked before a single bar is drawn from it and joined to each goal's own
// sessions for their titles — or {unread: why}. `named` is what a feed from before board/v6 says of
// the goals no session is planned for, and `bare` what a board/v6 feed does: never both.
function planModel() {
  if (!snap || snap.collected_at === null) return { unread: "the board has not been read" };
  const p = snap.plan;
  if (p === undefined || p === null) {
    return { unread: "this feed carries no plan yet; the collector's next run adds it" };
  }
  const goals = indexNodes(snap);
  const bad = { unread: "the feed's plan does not add up" };
  if (!Array.isArray(p.lanes) || !Array.isArray(p.edges) || !Array.isArray(p.unplanned)) return bad;
  const lanes = [];
  for (const l of p.lanes) {
    const g = goals.get(l?.goal);
    if (!g || !Array.isArray(l.sessions) || !l.sessions.length || !PL_STATES.includes(l.state)) {
      return bad;
    }
    const byN = new Map((g.sessions ?? []).map((s) => [s.n, s]));
    const sessions = [];
    for (const s of l.sessions) {
      const own = byN.get(s?.n);
      if (!own || !Number.isInteger(s.col) || s.col < 0 || !PL_STATES.includes(s.state)) return bad;
      sessions.push({ n: s.n, col: s.col, state: s.state, waits: s.waits ?? null,
                      after: Array.isArray(s.after) ? s.after : [], title: own.title,
                      kind: own.kind, precondition: own.precondition, tasks: own.tasks ?? [] });
    }
    lanes.push({ goal: l.goal, state: l.state, sessions,
                 unblocks: Array.isArray(l.unblocks) ? l.unblocks : [] });
  }
  const named = p.unplanned.filter((u) => typeof u === "string");
  if (named.length && named.length !== p.unplanned.length) return bad;
  const bare = [];
  for (const u of named.length ? [] : p.unplanned) {
    if (!goals.get(u?.goal) || !PL_PRIORITIES.includes(u.priority) || !Number.isInteger(u.tasks)
        || typeof u.settled !== "boolean" || !(u.waits === null || Array.isArray(u.waits?.on))) {
      return bad;
    }
    bare.push({ goal: u.goal, waits: u.waits, settled: u.settled, tasks: u.tasks,
                priority: u.priority });
  }
  return { lanes, edges: p.edges, named, bare };
}

// What a goal no session is planned for says beside its name: what it waits on, if anything, whether
// it has no sessions yet or every one it had has settled, and the open tasks it holds.
function bareLine(U) {
  const held = U.tasks === 0 ? "no open task" : `${U.tasks} open task${U.tasks === 1 ? "" : "s"}`;
  return [U.waits ? waitLine(U.waits) : null,
          U.settled ? "every session settled" : "no sessions yet", held].filter(Boolean).join(" · ");
}

// The readout under a finger: what the session is, why it sits where it does, and what it holds.
function planTip(L, s) {
  const once = [s.precondition, ...s.after.map((a) => `${a} is done`)].filter(Boolean).join("; ");
  const why = s.state === "waits" ? waitLine(s.waits)
    : s.state === "once" ? `can start once ${once}`
    : PL_WHY[s.state] + (s.state === "queued" && once ? ` · once ${once}` : "");
  const ahead = s.col === 0 ? "nothing stands in front of it"
    : `${s.col} step${s.col > 1 ? "s stand" : " stands"} in front of it`;
  return `<div class="hc-tk">${esc(L.goal)} · ${esc(s.kind || "session")}</div>`
       + `<div class="hc-tv">#${s.n} ${esc(s.title)}</div><div class="hc-tl">${esc(why)}</div>`
       + `<div class="pl-tm">${esc(ahead)}</div>`
       + (s.tasks.length ? `<div class="pl-tm">${esc(s.tasks.join(", "))}</div>` : "");
}

const plKey = (st, words) => `<span class="pl-key"><svg viewBox="0 0 26 10" aria-hidden="true">`
  + `<rect class="pl-bar s-${st}" x=".75" y=".75" width="24.5" height="8.5" rx="3"/></svg>`
  + `${esc(words)}</span>`;

// What the plan was last drawn from: a minute's poll that brings nothing new leaves a finger's
// readout where it is.
let planDrawn = "";

function drawPlan(force = false) {
  if (!snap || $("plan-area").classList.contains("hidden")) return;
  const box = $("pl-box"), M = planModel();
  const key = JSON.stringify([M, box.clientWidth]);
  if (!force && key === planDrawn) return;
  planDrawn = key;
  hideTip();
  box.textContent = "";
  const sum = $("pl-sum"), note = $("pl-note");
  sum.textContent = "";
  note.textContent = "";
  if (M.unread) {
    box.innerHTML = `<p class="hc-unread">unread — ${esc(M.unread)}</p>`;
    return;
  }
  // A feed from before board/v6 names the goals no session is planned for, beneath the plan.
  const named = M.named.length
    ? ` ${M.named.length === 1 ? "One goal has" : `${M.named.length} goals have`} no session `
      + `planned and ${M.named.length === 1 ? "is" : "are"} not drawn: `
      + M.named.map((g) => `<a class="pl-un" href="#${esc(g)}">${esc(g)}</a>`).join(", ") + "."
    : "";
  if (!M.lanes.length && !M.bare.length) {
    box.innerHTML = '<p class="hc-unread">no session is planned</p>';
    note.innerHTML = named ? `<p>${named.trim()}</p>` : "";
    return;
  }

  // The rows in the order they are drawn: the goals whose next session waits on nothing; the goals no
  // session is planned for that wait on nothing, under a legend of their own; then everything that
  // waits, under its legend — the goals with a planned session first, then those with none. The
  // collector's lanes and rows each come with what waits last.
  const free = M.bare.filter((U) => !U.waits), held = M.bare.filter((U) => U.waits);
  const firstWait = M.lanes.findIndex((L) => L.state === "waits");
  const cut = firstWait < 0 ? M.lanes.length : firstWait;
  const rows = [...M.lanes.slice(0, cut).map((L) => ({ L, waits: false })),
                ...free.map((U) => ({ U, waits: false })),
                ...M.lanes.slice(cut).map((L) => ({ L, waits: true })),
                ...held.map((U) => ({ U, waits: true }))];

  // The names, beside the rows they name: two columns that must line up, so every height here is
  // the stylesheet's too, and check.py measures that each name sits on its own row.
  const labs = document.createElement("div");
  labs.className = "pl-labs";
  const plot = document.createElement("div");
  plot.className = "pl-plot";
  box.append(labs, plot);
  const head = document.createElement("div");
  head.className = "pl-head";
  labs.appendChild(head);
  const ys = [], laneY = new Map(), labEls = [], bareEls = [];
  let y = PL_HEAD, legend = 0;
  for (const row of rows) {
    const tier = row.waits ? 3 : row.U ? 2 : 0;
    if (tier > legend) {
      const g = document.createElement("div");
      g.className = "pl-group";
      g.textContent = TIER_LABEL[tier];
      labs.appendChild(g);
      y += PL_GROUP;
      legend = tier;
    }
    ys.push(y);
    if (row.L) laneY.set(row.L, y);
    y += PL_ROW;
    const goal = row.L ? row.L.goal : row.U.goal;
    const lab = document.createElement("div");
    lab.className = `pl-lab${row.U ? " bare" : ""}${row.waits ? " waits" : ""}`;
    lab.dataset.goal = goal;
    const top = document.createElement("div");
    top.className = "pl-top";
    const a = document.createElement("a");
    a.className = "pl-slug";
    a.href = `#${goal}`;
    a.textContent = goal;
    top.appendChild(a);
    const nx = document.createElement("div");
    nx.className = "pl-next";
    if (row.L) {
      const L = row.L;
      if (L.unblocks.length) {
        const many = document.createElement("span");
        many.className = "pl-many";
        many.textContent = `${L.unblocks.length} wait${L.unblocks.length > 1 ? "" : "s"} on it`;
        top.appendChild(many);
      }
      const s0 = L.sessions[0];
      nx.innerHTML = (L.state === "waits" ? `${esc(waitLine(s0.waits))} · `
        : L.state === "running" ? "running " : "") + `<b>#${s0.n} ${esc(s0.title)}</b>`;
      labEls[M.lanes.indexOf(L)] = lab;
    } else {
      // Daniel's priority word where a lane says how many wait on it: no wait between goals reaches
      // a goal that has no session to hold one.
      const pr = document.createElement("span");
      pr.className = "pl-prio";
      pr.textContent = row.U.priority;
      top.appendChild(pr);
      nx.textContent = bareLine(row.U);
      bareEls.push(lab);
    }
    lab.append(top, nx);
    labs.appendChild(lab);
  }

  const Ht = y;
  const N = Math.max(1, ...M.lanes.flatMap((L) => L.sessions.map((s) => s.col + 1)));
  const colW = Math.min(96, Math.max(46, (plot.clientWidth - 8) / N));
  const W = Math.ceil(colW * N) + 8;
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${Ht}`, width: W, height: Ht, role: "img",
                             "aria-label": "the plan: every planned session in order — what can "
                                         + "start now, and what waits on what — and a row for "
                                         + "each goal with no session planned" }, plot);
  const x = (k) => 1 + k * colW;
  for (let k = 1; k < N; k++) {
    svgEl("line", { class: "pl-col", x1: x(k), x2: x(k), y1: PL_HEAD - 4, y2: Ht }, svg);
  }
  svgEl("rect", { class: "pl-now", x: 1, y: PL_HEAD - 4, width: colW,
                  height: Ht - PL_HEAD + 4 }, svg);
  svgText({ class: "pl-nowl", x: 8, y: 16 }, "now", svg);
  for (let k = 5; k < N; k += 5) {
    svgText({ class: "hc-lab mid", x: x(k) + colW / 2, y: 16 }, `${k} ahead`, svg);
  }
  ys.forEach((yy) => svgEl("line", { class: "pl-rule", x1: 0, x2: W, y1: yy, y2: yy }, svg));

  // Every wait between goals, faint, beneath the bars; the lines of the goal under a finger, bright,
  // above them.
  const base = svgEl("g", { class: "pl-edges" }, svg);
  const geo = new Map(), laneGs = [];
  M.lanes.forEach((L, li) => {
    const g = svgEl("g", { class: `pl-lane${L.state === "waits" ? " waits" : ""}`,
                           "data-goal": L.goal }, svg);
    laneGs.push(g);
    const ly = laneY.get(L), yc = ly + PL_ROW / 2;
    for (const s of L.sessions) {
      const x0 = x(s.col) + 3, w = colW - 6;
      geo.set(`${L.goal}#${s.n}`, { x0, x1: x0 + w, y: yc });
      const hit = svgEl("rect", { class: "pl-hit", x: x0 - 3, y: ly + 3, width: colW,
                                  height: PL_ROW - 6 }, g);
      const bar = svgEl("rect", { class: `pl-bar s-${s.state}`, x: x0, y: yc - PL_BAR / 2, width: w,
                                  height: PL_BAR, rx: 4, "data-goal": L.goal, "data-n": s.n }, g);
      svgText({ class: `pl-n${s.state === "ready" || s.state === "running" ? "" : " out"}`,
                x: x0 + 7, y: yc + 3.5 }, `#${s.n}`, g);
      const show = (ev) => {
        bar.classList.add("hot");
        focus(li);
        showTip(planTip(L, s), ev.clientX, ev.clientY);
      };
      hit.addEventListener("pointermove", show);
      hit.addEventListener("pointerdown", show);
      hit.addEventListener("pointerleave", () => {
        bar.classList.remove("hot");
        focus(null);
        hideTip();
      });
    }
  });
  const route = (e) => {
    const a = geo.get(`${e.from?.goal}#${e.from?.n}`), b = geo.get(`${e.to?.goal}#${e.to?.n}`);
    if (!a || !b) return null;
    const xm = (a.x1 + b.x0) / 2;
    return { d: `M${a.x1},${a.y} H${xm} V${b.y} H${b.x0}`, cx: b.x0, cy: b.y };
  };
  for (const e of M.edges) {
    const p = e.soft ? null : route(e);
    if (p) {
      svgEl("path", { class: "pl-edge", d: p.d, "data-from": `${e.from.goal}#${e.from.n}`,
                      "data-to": `${e.to.goal}#${e.to.n}` }, base);
    }
  }
  const hot = svgEl("g", { class: "pl-hot" }, svg);
  const at = new Map(M.lanes.map((L, i) => [L.goal, i]));
  const near = M.lanes.map(() => new Set());
  for (const e of M.edges) {
    const a = at.get(e.from?.goal), b = at.get(e.to?.goal);
    if (a !== undefined && b !== undefined) {
      near[a].add(b);
      near[b].add(a);
    }
  }
  function focus(li) {
    hot.textContent = "";
    const off = (k) => li !== null && k !== li && !near[li].has(k);
    laneGs.forEach((g, k) => g.classList.toggle("dim", off(k)));
    labEls.forEach((e, k) => e.classList.toggle("dim", off(k)));
    bareEls.forEach((e) => e.classList.toggle("dim", li !== null));
    base.classList.toggle("dim", li !== null);
    if (li === null) return;
    for (const e of M.edges) {
      if (e.from?.goal !== M.lanes[li].goal && e.to?.goal !== M.lanes[li].goal) continue;
      const p = route(e);
      if (!p) continue;
      svgEl("path", { class: `pl-edge on${e.soft ? " soft" : ""}`, d: p.d }, hot);
      svgEl("circle", { class: "pl-end", cx: p.cx, cy: p.cy, r: 2.5 }, hot);
    }
  }
  labEls.forEach((lab, li) => {
    lab.addEventListener("pointerenter", () => focus(li));
    lab.addEventListener("pointerleave", () => focus(null));
  });

  const n = (st) => M.lanes.filter((L) => L.state === st).length;
  const total = M.lanes.reduce((acc, L) => acc + L.sessions.length, 0);
  sum.textContent = [n("running") ? `${n("running")} running` : null, `${n("ready")} can start now`,
                     `${n("once")} once a precondition holds`,
                     free.length ? `${free.length} with no session planned` : null,
                     `${n("waits") + held.length} waiting`,
                     `${total} sessions in ${M.lanes.length} goals`].filter(Boolean).join(" · ");
  const keys = PL_KEYS.filter(([st]) => st !== "running" || n("running"));
  note.innerHTML = `<div class="pl-keys">${keys.map(([st, w]) => plKey(st, w)).join("")}</div>`
    + "<p>Columns are <b>order, not time</b>: each session sits one column after the session "
    + "before it in its goal and after anything it waits on, so its column counts the steps in "
    + "front of it, never days. A date, or a wait on work no session holds, is one step too, so "
    + "nothing that waits sits in <b>now</b>. A precondition written in prose cannot be read, so an "
    + "outlined bar may still have to wait."
    + (M.bare.length ? " A goal with <b>no session planned</b> has a row and no bar: its sessions "
      + "are designed when it is picked up." : "")
    + `${named}</p>`;
}

$("board-views").addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-view]");
  if (!b) return;
  setViewState(b.dataset.view, viewState().days);
  paintSwitch();
  setArea(false);
});
$("hist-range").addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-days]");
  if (!b) return;
  setViewState(viewState().view, Number(b.dataset.days));
  paintSwitch();
  renderOpenTile();
  drawHistory();
});
let resizeTimer = 0;
addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    drawHistory();
    drawPlan();
  }, 150);
});

// ---------------------------------------------------------------- markdown
//
// A renderer for exactly what the corpus contains, measured rather than guessed
// (2026-09-06, 89 live files): headings, bullets incl. nesting, ordered lists, inline
// code, bold, italic, wiki-links, md links, tables, fenced blocks, blockquotes. A
// renderer with holes is one nobody trusts, so all of it renders.

// The marks no text font can supply. IBM Plex has no emoji, so these would drop to
// tofu or to whatever the wall's fallback chain finds — and "icons are inline SVG,
// never font glyphs" is already the panel's rule. They are frequent enough to matter:
// ⭐ appears 34 times in the live queue and ⚠ 32.
const MARKS = {
  "⭐": '<svg class="mk" viewBox="0 0 16 16" aria-label="key point" role="img">'
          + '<path d="M8 1.6l1.9 3.9 4.3.6-3.1 3 .7 4.3L8 11.4 4.2 13.4l.7-4.3-3.1-3 4.3-.6z"/></svg>',
  "⚠": '<svg class="mk warn" viewBox="0 0 16 16" aria-label="warning" role="img">'
          + '<path d="M8 1.5l6.5 12h-13z"/><path class="mkc" d="M8 6v3.6M8 11.2v1"/></svg>',
  "✅": '<svg class="mk ok" viewBox="0 0 16 16" aria-label="done" role="img">'
          + '<circle cx="8" cy="8" r="7"/><path class="mkc" d="M4.6 8.2l2.2 2.2 4.6-5"/></svg>',
  "⬜": '<svg class="mk" viewBox="0 0 16 16" aria-label="not done" role="img">'
          + '<rect x="1.6" y="1.6" width="12.8" height="12.8" rx="2" fill="none"/></svg>',
  "❓": '<svg class="mk" viewBox="0 0 16 16" aria-label="open question" role="img">'
          + '<path class="mkc" d="M5.6 5.8a2.4 2.4 0 1 1 2.8 2.6v1.4"/><path class="mkc" d="M8.4 12.4v.9"/></svg>',
  "📌": '<svg class="mk" viewBox="0 0 16 16" aria-label="pinned" role="img">'
          + '<path d="M6 1.8h4l-.6 4 2.4 2.3H4.2L6.6 5.8z"/><path class="mkc" d="M8 8.1v6"/></svg>',
};
const MARK_RE = new RegExp(`[${Object.keys(MARKS).join("")}]\\uFE0F?`, "gu");

function inline(src) {
  // Code spans are lifted out FIRST and put back last: everything between backticks is
  // literal, and a `**` or a `[[` inside one must not be read as markup.
  const spans = [];
  let s = src.replace(/`([^`]+)`/g, (_, code) => {
    spans.push(code);
    // NUL as the fence: it cannot occur in a task file and esc() leaves it alone.
    // A readable placeholder cannot be used here — " 3 " is indistinguishable
    // from the literal " 3 " these files are full of ("part 1 of 2", "in 3 h").
    return `\u0000${spans.length - 1}\u0000`;
  });
  s = esc(s);
  s = s.replace(/\[\[([^\]]+)\]\]/g,
    (_, slug) => `<a class="wl" data-slug="${esc(slug)}" href="#${esc(slug)}">${esc(slug)}</a>`);
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, text, href) =>
    /^https?:\/\//.test(href)
      ? `<a class="ext" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${text}</a>`
      : `<span class="ext">${text}</span>`);
  s = s.replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>");
  s = s.replace(/(^|[\s(])\*([^*\n]+)\*/g, "$1<i>$2</i>");
  s = s.replace(MARK_RE, (m) => MARKS[m.replace("\uFE0F", "")] ?? m);
  return s.replace(/\u0000(\d+)\u0000/g,
    (_, i) => `<code>${esc(spans[Number(i)])}</code>`);
}

const HEAD_RE = /^(#{2,6})\s+(.*)$/;
const BULLET_RE = /^(\s*)[-*]\s+(.*)$/;
const ORDERED_RE = /^(\s*)\d+[.)]\s+(.*)$/;

// Returns { html, headings } — the section index is free, because the renderer has
// already parsed every heading it needs.
function renderMarkdown(md) {
  const lines = String(md ?? "").split("\n");
  const out = [];
  const headings = [];
  let i = 0;
  let para = [];
  const flushPara = () => {
    if (para.length) out.push(`<p>${inline(para.join(" "))}</p>`);
    para = [];
  };

  while (i < lines.length) {
    const line = lines[i];

    if (line.startsWith("```")) {
      flushPara();
      const body = [];
      i += 1;
      while (i < lines.length && !lines[i].startsWith("```")) body.push(lines[i++]);
      i += 1;
      // ⭐ --mono, whose fallback chain ends at DejaVu Sans Mono (which the wall's box
      // has — architecture/wallbee modules/kiosk.nix). That is the only reason the ASCII diagrams in these files stay ALIGNED:
      // in the proportional face their 231 box-drawing characters fall back per-glyph
      // into a diagram-shaped mess that still looks deliberate.
      out.push(`<pre><code>${esc(body.join("\n"))}</code></pre>`);
      continue;
    }

    const h = HEAD_RE.exec(line);
    if (h) {
      flushPara();
      const level = Math.min(h[1].length, 4);
      const text = h[2];
      const id = `s-${headings.length}`;
      headings.push({ id, level, text });
      out.push(`<h${level} id="${id}">${inline(text)}</h${level}>`);
      i += 1;
      continue;
    }

    if (line.startsWith(">")) {
      flushPara();
      const body = [];
      while (i < lines.length && lines[i].startsWith(">")) {
        body.push(lines[i].replace(/^>\s?/, ""));
        i += 1;
      }
      out.push(`<blockquote>${inline(body.join(" "))}</blockquote>`);
      continue;
    }

    if (line.trimStart().startsWith("|") && line.includes("|")) {
      flushPara();
      const rows = [];
      while (i < lines.length && lines[i].trimStart().startsWith("|")) {
        rows.push(lines[i].trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim()));
        i += 1;
      }
      // The second row of a markdown table is the alignment rule, not data.
      const sep = rows[1] && rows[1].every((c) => /^:?-{2,}:?$/.test(c));
      const head = rows[0];
      const body = rows.slice(sep ? 2 : 1);
      out.push('<div class="tw"><table>'
        + `<thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead>`
        + `<tbody>${body.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody>`
        + "</table></div>");
      continue;
    }

    if (BULLET_RE.test(line) || ORDERED_RE.test(line)) {
      flushPara();
      i = renderList(lines, i, out);
      continue;
    }

    if (line.trim() === "") {
      flushPara();
      i += 1;
      continue;
    }

    para.push(line.trim());
    i += 1;
  }
  flushPara();
  return { html: out.join("\n"), headings };
}

// Lists, with nesting by indent. A continuation line (an indented line that is not
// itself a bullet) belongs to the item above it — the queue's own Log entries wrap
// that way constantly, and joining them into the item is what keeps a three-line
// lesson one bullet instead of three.
function renderList(lines, start, out) {
  const first = BULLET_RE.exec(lines[start]) ?? ORDERED_RE.exec(lines[start]);
  const baseIndent = first[1].length;
  const ordered = !BULLET_RE.test(lines[start]);
  const items = [];
  let i = start;

  while (i < lines.length) {
    const line = lines[i];
    const m = BULLET_RE.exec(line) ?? ORDERED_RE.exec(line);
    if (m && m[1].length === baseIndent) {
      items.push({ text: [m[2]], sub: null });
      i += 1;
      continue;
    }
    if (m && m[1].length > baseIndent && items.length) {
      const sub = [];
      i = renderList(lines, i, sub);
      items[items.length - 1].sub = sub.join("");
      continue;
    }
    if (line.trim() !== "" && /^\s+/.test(line) && items.length) {
      items[items.length - 1].text.push(line.trim());
      i += 1;
      continue;
    }
    break;
  }

  const tag = ordered ? "ol" : "ul";
  out.push(`<${tag}>` + items.map((it) =>
    `<li>${inline(it.text.join(" "))}${it.sub ?? ""}</li>`).join("") + `</${tag}>`);
  return i;
}

// ---------------------------------------------------------------- the reader

// Every live node, flattened, so a slug resolves in one lookup whatever nests it.
function indexNodes(snapshot) {
  const by = new Map();
  const walk = (ns) => {
    for (const n of ns) {
      by.set(n.slug, n);
      walk(n.children);
    }
  };
  walk(snapshot.goals);
  walk(snapshot.buckets.front);
  walk(snapshot.buckets.next);
  walk(snapshot.buckets.later);
  walk(snapshot.watches);
  return by;
}

let closedSnap = null;
let closedPending = null;

// 2.4 MB, immutable in practice, and 76 of the 109 link targets are closed — so a dead
// link would be the common case, not the rare one. Fetched on the FIRST follow and
// never again: a wall that nobody follows a link on never pays for it at all.
function loadClosed() {
  if (closedSnap) return Promise.resolve(closedSnap);
  if (!closedPending) {
    closedPending = getJSON("/api/board/closed")
      .then((d) => { closedSnap = d; return d; })
      .catch(() => { closedPending = null; return null; });
  }
  return closedPending;
}

const FIELDS = ["status", "area", "type", "priority", "size", "parent", "adr", "opened"];

function showReader(slug) {
  if (!snap) return;
  const live = indexNodes(snap).get(slug);
  const body = live ? snap.bodies[slug] : null;

  if (live && body !== undefined && body !== null) {
    paintReader(slug, live, body, false);
    return;
  }
  // Not live — it is either closed, or it does not exist. Both must be answered, and
  // "loading" must be visible while the chronicle is on its way.
  paintLoading(slug);
  loadClosed().then((c) => {
    if (location.hash.slice(1) !== slug) return;   // navigated on while we waited
    const rec = c?.tasks?.[slug];
    if (rec) {
      paintReader(slug, { slug, title: rec.title, area: rec.area, type: rec.type,
                          status: "done", closed: rec.closed, sessions: rec.sessions },
                  rec.body, true);
    } else {
      paintMissing(slug, c === null);
    }
  });
}

// The task the reader shows, or null while the board does. Every fetch repaints the open task,
// because its body may have changed; a repaint of the task already shown leaves the reader where
// it is, and only opening another one starts it at the top. Until 2026-11-24 every repaint went to
// the top, so a long file jumped back to its first line at each minute's poll
// ([[board-fresh-on-open]]).
let shown = null;
function toTopFor(slug) {
  if (slug !== shown) scrollTop();
  shown = slug;
}

// Three areas and the switch: the reader over either view, or the view the URL names.
function setArea(reader) {
  const plan = viewState().view === "plan";
  $("board-views").classList.toggle("hidden", reader);
  $("board-area").classList.toggle("hidden", reader || plan);
  $("plan-area").classList.toggle("hidden", reader || !plan);
  $("reader-area").classList.toggle("hidden", !reader);
  if (!reader) shown = null;
  if (!reader && plan) {
    drawHistory();
    drawPlan();
  }
}

function paintLoading(slug) {
  setArea(true);
  $("r-slug").textContent = slug;
  $("r-title").textContent = "";
  $("r-fields").textContent = "";
  $("r-body").innerHTML = '<p class="rwait">reading the chronicle…</p>';
  $("r-nav").textContent = "";
  toTopFor(slug);
}

function paintMissing(slug, offline) {
  setArea(true);
  $("r-slug").textContent = slug;
  $("r-title").textContent = "";
  $("r-fields").textContent = "";
  $("r-body").innerHTML = offline
    ? '<p class="rwait">the chronicle could not be read — try again in a moment.</p>'
    : '<p class="rwait">no task file by that name, live or closed.</p>';
  $("r-nav").textContent = "";
}

function paintReader(slug, meta, body, isClosed) {
  setArea(true);
  $("r-slug").textContent = slug;
  $("r-title").textContent = meta.title ?? "";

  const fields = $("r-fields");
  fields.textContent = "";
  const add = (k, v) => {
    if (!v) return;
    const el = document.createElement("span");
    el.className = "rf";
    el.innerHTML = `<span class="rfk">${esc(k)}</span><span class="rfv">${esc(v)}</span>`;
    fields.appendChild(el);
  };
  if (isClosed) {
    add("status", "closed");
    add("closed", meta.closed);
    add("sessions", meta.sessions);
    add("area", meta.area);
    add("type", meta.type);
  } else {
    for (const k of FIELDS) add(k, meta[k]);
    if (meta.blocked_by?.length) add("blocked by", meta.blocked_by.join(", "));
    // only while it waits: from its day the date is gone from the wall, here too (Daniel)
    if (meta.waits?.until) add("waits until", untilDay(meta.waits.until));
  }

  const { html, headings } = renderMarkdown(body);
  $("r-body").innerHTML = html;

  // The file's own headings, which a 428-line document needs and which cost nothing:
  // the renderer already parsed them. 1828 px of 14 px text is ~230 characters a line,
  // which nobody reads — so the prose takes a measure and this takes the space beside.
  const nav = $("r-nav");
  nav.textContent = "";
  if (headings.length > 1) {
    const label = document.createElement("span");
    label.className = "rnavl";
    label.textContent = "sections";
    nav.appendChild(label);
    for (const h of headings) {
      const a = document.createElement("a");
      a.className = `rnavi${h.level > 2 ? " sub" : ""}`;
      a.href = `#${h.id}`;
      a.textContent = h.text;
      a.addEventListener("click", (ev) => {
        // The hash is the OPEN TASK's identity on this page; a heading jump must not
        // overwrite it, or the reload would come back to the board.
        ev.preventDefault();
        document.getElementById(h.id)?.scrollIntoView({ block: "start" });
      });
      nav.appendChild(a);
    }
  }

  // Desk only. The kiosk has no back button and no keyboard, so a cross-site link on
  // the wall is a one-way door out of the panel.
  if (!hubWall.isWall()) {
    const a = document.createElement("a");
    a.className = "rforge";
    a.href = `https://forge.manamesh.org/architecture/manamesh/-/blob/deploy/docs/tasks/`
           + `${isClosed ? "done/" : ""}${slug}.md`;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = "open on the forge";
    nav.appendChild(a);
  }
  toTopFor(slug);
}

function scrollTop() {
  document.querySelector(".panel")?.scrollTo?.({ top: 0 });
  window.scrollTo({ top: 0 });
}

// ⭐ The open task lives in the URL HASH, not in a JS variable. This page reloads
// itself whenever its own files change (any merge lands one), and a JS-only state
// would close the reader mid-sentence on somebody else's merge.
function applyHash() {
  const slug = decodeURIComponent(location.hash.slice(1));
  if (!slug || slug.startsWith("s-")) { setArea(false); return; }
  showReader(slug);
}

addEventListener("hashchange", applyHash);
$("rback").addEventListener("click", () => {
  // A hash of "" still leaves the "#", and re-clicking would not fire hashchange.
  history.pushState("", "", location.pathname + location.search);
  setArea(false);
});

// ---------------------------------------------------------------- poll

const upState = { board: true };
function refreshBanner() {
  $("offline").classList.toggle("hidden", Object.values(upState).some(Boolean));
}

async function pollBoard() {
  try {
    const d = await getJSON("/api/board");
    snap = d;
    upState.board = true;
    renderBoard();
    applyHash();
  } catch {
    upState.board = false;
  }
  refreshBanner();
}

// The fetch that starts a view — the page opening (a tap on the board button is a page load), the
// wall waking, the tab coming back — is the one that wakes the collector on msa2 (its demand byte
// fires board-stats.path), and it is answered with the board from the last time anyone looked,
// before that run has begun. The run takes about a quarter of a second (0.20–0.28 s in msa2's
// journal, 2026-11-23 to -24), so the page looks again 2, 4 and 8 s later and stops at the first
// snapshot other than the one the view started on; left to the minute's poll, a tapped board
// showed the last look's board for a minute ([[board-fresh-on-open]]). A fetch the gate turns
// away wakes no run (hosts/msa2/board-stats.nix says when), and three looks find nothing new:
// three skips on msa2, then the minute's poll as before. Told apart by snapshot, never by clock,
// and a newer view supersedes the looks of an older one — agenda.js's viewAgenda, the same shape.
const FOLLOW_MS = [2_000, 2_000, 4_000];
let viewGen = 0;
async function viewBoard() {
  if (!hubWall.mayAsk()) return;
  const gen = ++viewGen;
  await pollBoard();
  const seen = snap?.collected_at ?? null;
  for (const ms of FOLLOW_MS) {
    await new Promise((r) => setTimeout(r, ms));
    if (gen !== viewGen || !hubWall.mayAsk()) return;
    await pollBoard();
    if ((snap?.collected_at ?? null) !== seen) return;
  }
}

// Same rule as app.js and agenda.js: watch every file this page is made of. Polling
// only the HTML meant a change to board.js alone never reached the wall. wall.js is one
// of them on every page (check.py's static pass reds a list without it).
const WATCHED = [location.pathname, "/board.js", "/app.css", "/wall.js"];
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
// ⭐⭐ This poll is the DEMAND SIGNAL for the board feed — /api/board is fetched by this
// page and nothing else, so opening the page reads the queue — shown by the looks after the
// opening fetch (viewBoard) — and a closed page stops the collector dead. DO NOT poll while
// nobody can see it: a backgrounded tab, or the wall with its screen switched off, would
// keep re-reading every task file for nobody — `hubWall.mayAsk()` (wall.js) answers both.
const pollIfAsked = () => { if (hubWall.mayAsk()) pollBoard(); };
paintSwitch();
setArea(false);
tickClock();
setInterval(tickClock, 1000);
viewBoard(); pollVersion();
setInterval(pollIfAsked, 60_000);
// Coming back to the page, or the wall waking, starts a view: a fetch at once rather than up
// to a minute later, and the looks after it.
addEventListener("visibilitychange", viewBoard);
hubWall.onChange(viewBoard);
setInterval(pollVersion, 300_000);
