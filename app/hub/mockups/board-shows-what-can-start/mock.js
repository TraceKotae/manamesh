// app/hub/mockups/board-shows-what-can-start/mock.js — a MOCKUP, deleted once the plan view ships.
// The plan view as Daniel settled it on 2026-11-25: the band's open tile, the open tasks over time,
// and the plan as order. window.MOCK comes from data.py through serve.py. Query: ?hist=30|60|90|180
// picks the chart's window, ?focus=<goal> shows that goal's waits as a finger on it would.
"use strict";
const M = window.MOCK;
const $ = (id) => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";
const DAY = 86400000;
const TZ = "Europe/Berlin";

function el(tag, attrs, parent) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}
function txt(tag, attrs, s, parent) { const e = el(tag, attrs, parent); e.textContent = s; return e; }
const ms = (iso) => Date.parse(iso + "T00:00:00Z");
const fmtDay = (t) => new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const fmtLong = (t) => new Date(t).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const signed = (d) => `${d >= 0 ? "+" : "−"}${Math.abs(d)}`;
const TODAY = ms(M.today);

function niceStep(max, n) {
  const raw = max / n, p = 10 ** Math.floor(Math.log10(raw)), f = raw / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
}

function tick() {
  const now = new Date();
  const t = new Intl.DateTimeFormat("de-DE", { hour: "2-digit", minute: "2-digit", second: "2-digit",
                                               hour12: false, timeZone: TZ }).format(now);
  $("clock").textContent = t.slice(0, 5);
  $("date").textContent = now.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: TZ });
  $("minute-fill").style.width = `${(Number(t.slice(6, 8)) / 60) * 100}%`;   // CSSOM: the CSP drops style=""
}

const H = M.history;
const H0 = ms(H.days[0]);
const idxOf = (t) => Math.round((t - H0) / DAY);
const openAt = (t) => { const i = idxOf(t); return i >= 0 && i < H.open.length ? H.open[i] : null; };
const closedAt = (t) => { const i = idxOf(t); return i >= 0 && i < H.closed.length ? H.closed[i] : 0; };

const tip = $("tip");
function showTip(html, x, y) {
  tip.innerHTML = html;                        // every value in it went through esc()
  tip.classList.remove("hidden");
  const r = tip.getBoundingClientRect();
  let left = x + 16, top = y + 14;
  if (left + r.width > innerWidth - 8) left = x - r.width - 16;
  if (top + r.height > innerHeight - 8) top = y - r.height - 14;
  tip.style.left = `${left}px`; tip.style.top = `${top}px`;
}
const hideTip = () => tip.classList.add("hidden");

let histRange = 90;

// ---------------------------------------------------------------- the band's open tile
function renderTile() {
  const t = M.tallies;
  $("n-open").textContent = H.open[H.open.length - 1];
  $("n-ready").textContent = t.ready; $("n-waiting").textContent = t.waiting;
  $("n-arcs").textContent = t.arcs; $("n-landed").textContent = t.landed;
  const svg = $("ospark"); svg.textContent = "";
  const w = 110, h = 20, start = Math.max(0, H.open.length - histRange);
  const vals = H.open.slice(start), max = Math.max(...vals);
  const x = (i) => (i / (vals.length - 1)) * w, y = (v) => h - (v / max) * h;
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  const pts = vals.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`);
  el("path", { class: "sp-area", d: `M0,${h} L${pts.join(" L")} L${w},${h} Z` }, svg);
  el("polyline", { class: "sp-line", points: pts.join(" ") }, svg);
  el("circle", { class: "sp-dot", cx: w, cy: y(vals[vals.length - 1]), r: 3 }, svg);
  const d = vals[vals.length - 1] - vals[0];
  $("l-open").textContent = `open · ${signed(d)} ${start === 0 ? `since ${fmtDay(H0)}` : `in ${histRange} d`}`;
}

// ---------------------------------------------------------------- the open tasks over time
// One axis per chart: the open tasks (a stock) and the tasks finished (a flow) never share a scale,
// so the bars stand on a strip of their own beneath the line.
function renderHistory() {
  const box = $("hist"); box.textContent = "";
  const W = box.clientWidth, range = histRange;
  const padL = 40, padR = 78, top = 10, lineH = 200, gap = 34, barH = 54, axisH = 24;
  const Ht = top + lineH + gap + barH + axisH;
  const svg = el("svg", { viewBox: `0 0 ${W} ${Ht}`, height: Ht, role: "img",
                          "aria-label": "open tasks per day, and tasks finished per day or week" }, box);
  const t0 = TODAY - (range - 1) * DAY, t1 = TODAY;
  const x = (t) => padL + ((t - t0) / (t1 - t0)) * (W - padL - padR);
  const vis = [];
  for (let t = Math.max(t0, H0); t <= t1; t += DAY) vis.push({ t, v: openAt(t) });
  const vmax = Math.max(...vis.map((p) => p.v));
  const step = niceStep(vmax, 5), ymax = Math.ceil((vmax * 1.06) / step) * step;
  const yL = (v) => top + lineH - (v / ymax) * lineH;
  const by0 = top + lineH + gap + barH;

  if (t0 < H0) {   // before the queue existed: a recessed well, said in words — never a line at zero
    el("rect", { class: "h-void", x: padL, y: top, width: x(H0) - padL, height: by0 - top, rx: 6 }, svg);
    txt("text", { class: "h-voidl", x: (padL + x(H0)) / 2, y: top + lineH / 2, "text-anchor": "middle" },
        `the queue opened ${fmtDay(H0)}`, svg);
  }
  for (let v = 0; v <= ymax; v += step) {
    el("line", { class: v ? "ax-grid" : "ax-base", x1: padL, x2: W - padR, y1: yL(v), y2: yL(v) }, svg);
    txt("text", { class: "ax-lab end", x: padL - 8, y: yL(v) + 3.5 }, String(v), svg);
  }
  const pts = vis.map((p) => `${x(p.t).toFixed(1)},${yL(p.v).toFixed(1)}`);
  el("path", { class: "h-area", d: `M${x(vis[0].t)},${yL(0)} L${pts.join(" L")} L${x(t1)},${yL(0)} Z` }, svg);
  el("polyline", { class: "h-line", points: pts.join(" ") }, svg);
  const last = vis[vis.length - 1];
  el("circle", { class: "h-dot", cx: x(last.t), cy: yL(last.v), r: 4.5 }, svg);
  txt("text", { class: "h-endn", x: x(last.t) + 12, y: yL(last.v) + 4 }, String(last.v), svg);
  txt("text", { class: "h-endl", x: x(last.t) + 12, y: yL(last.v) + 19 }, "open", svg);

  // finished: per day to 60 days, per Monday week beyond, this week's bar over its days so far
  const weekly = range > 60, bins = [];
  if (weekly) {
    const dow = (new Date(t0).getUTCDay() + 6) % 7;
    for (let s = t0 - dow * DAY; s <= t1; s += 7 * DAY) {
      let n = 0;
      for (let t = s; t < s + 7 * DAY && t <= t1; t += DAY) n += closedAt(t);
      bins.push({ s, e: s + 7 * DAY, n, part: s + 7 * DAY > t1 + DAY, clipped: s < t0 });
    }
  } else {
    for (let t = Math.max(t0, H0); t <= t1; t += DAY) bins.push({ s: t, e: t + DAY, n: closedAt(t), part: false });
  }
  const bmax = Math.max(1, ...bins.map((b) => b.n));
  const yB = (v) => by0 - (v / bmax) * barH;
  el("line", { class: "ax-base", x1: padL, x2: W - padR, y1: by0, y2: by0 }, svg);
  txt("text", { class: "ax-cap", x: padL, y: by0 - barH - 12 }, weekly ? "finished per week" : "finished per day", svg);
  const cp = el("clipPath", { id: "clipbars" }, el("defs", {}, svg));
  el("rect", { x: padL, y: by0 - barH - 30, width: W - padL - padR + 14, height: barH + 30 }, cp);
  const gb = el("g", { "clip-path": "url(#clipbars)" }, svg);
  const tallest = bins.reduce((a, b) => (b.n > a.n && !b.clipped ? b : a), { n: -1 });
  const latest = [...bins].reverse().find((b) => b.n > 0);
  for (const b of bins) {
    if (!b.n) continue;
    const slot = x(b.e) - x(b.s), bw = Math.min(24, Math.max(2, slot - 2));
    const cx = weekly ? (x(b.s) + x(Math.min(b.e, t1 + DAY))) / 2 : x(b.s);
    const h = by0 - yB(b.n), r = Math.min(4, bw / 2, h), x0 = cx - bw / 2;
    // a 4 px rounded data end, square at the baseline
    el("path", { class: `h-bar${b.part ? " part" : ""}`,
                 d: `M${x0},${by0} V${by0 - h + r} Q${x0},${by0 - h} ${x0 + r},${by0 - h} H${x0 + bw - r} Q${x0 + bw},${by0 - h} ${x0 + bw},${by0 - h + r} V${by0} Z` }, gb);
    if (b === tallest || b === latest) txt("text", { class: "b-lab", x: cx, y: by0 - h - 5 }, String(b.n), gb);
  }
  for (let t = t0; t <= t1; t += DAY) {
    const d = new Date(t);
    if (!(range > 90 ? d.getUTCDate() === 1 : d.getUTCDay() === 1)) continue;
    el("line", { class: "ax-grid", x1: x(t), x2: x(t), y1: by0, y2: by0 + 5 }, svg);
    txt("text", { class: "ax-lab mid", x: x(t), y: by0 + 17 }, fmtDay(t), svg);
  }

  // the crosshair finds the day; one readout for both
  const xl = el("line", { class: "xhair hidden", y1: top, y2: by0 }, svg);
  const xd = el("circle", { class: "xdot hidden", r: 4.5 }, svg);
  const hit = el("rect", { class: "hit", x: padL, y: top, width: W - padL - padR, height: by0 - top }, svg);
  const move = (ev) => {
    const r = svg.getBoundingClientRect();
    const px = ((ev.clientX - r.left) / r.width) * W;
    let t = t0 + Math.round(((px - padL) / (W - padL - padR)) * (t1 - t0) / DAY) * DAY;
    t = Math.min(t1, Math.max(Math.max(t0, H0), t));
    const v = openAt(t);
    xl.setAttribute("x1", x(t)); xl.setAttribute("x2", x(t)); xl.classList.remove("hidden");
    xd.setAttribute("cx", x(t)); xd.setAttribute("cy", yL(v)); xd.classList.remove("hidden");
    const b = bins.find((q) => t >= q.s && t < q.e);
    const fin = weekly ? `${b ? b.n : 0} finished that week${b && b.part ? " so far" : ""}` : `${closedAt(t)} finished that day`;
    showTip(`<div class="tk">${esc(fmtLong(t))}</div><div class="tv">${v} open</div><div class="tl">${esc(fin)}</div>`,
            ev.clientX, ev.clientY);
  };
  hit.addEventListener("pointermove", move);
  hit.addEventListener("pointerdown", move);
  hit.addEventListener("pointerleave", () => { xl.classList.add("hidden"); xd.classList.add("hidden"); hideTip(); });

  const d = last.v - vis[0].v;
  const fin = bins.filter((b) => !b.clipped).reduce((a, b) => a + b.n, 0);
  $("hist-sum").textContent = `${last.v} open · ${signed(d)} ${t0 < H0 ? `since ${fmtDay(H0)}` : `in ${range} d`} · ${fin} finished`;
}

// ---------------------------------------------------------------- the plan, as order
// Columns are order, not time: a session sits one column after the session before it in its goal and
// after anything it waits on, so its column counts the sessions in front of it. No dates, no window.
const WHY = { ready: "can start now", run: "running", queued: "after the session before it" };
function renderPlan() {
  const box = $("plan"); box.textContent = "";
  const lanes = M.plan.lanes;
  const labs = document.createElement("div"); labs.className = "plabs"; box.appendChild(labs);
  const plotWrap = document.createElement("div"); plotWrap.className = "plotwrap"; box.appendChild(plotWrap);
  const head = document.createElement("div"); head.className = "plabhead"; labs.appendChild(head);
  const rowH = 46, axisH = 30, bh = 18;
  const firstBlocked = lanes.findIndex((L) => L.state === "blocked");
  const ys = [], labEls = []; let yAcc = axisH;
  lanes.forEach((L, i) => {
    if (i === firstBlocked) {
      const g = document.createElement("div"); g.className = "pgroup"; g.textContent = "waiting on other work";
      labs.appendChild(g); yAcc += 26;
    }
    ys.push(yAcc); yAcc += rowH;
    const lab = document.createElement("div");
    lab.className = `plab${L.state === "blocked" ? " blocked" : ""}`;
    const s0 = L.sessions[0];
    const topl = document.createElement("div"); topl.className = "ptop";
    const slug = document.createElement("span"); slug.className = "pslug"; slug.textContent = L.goal; topl.appendChild(slug);
    if (L.unblocks.length) {
      const w = document.createElement("span"); w.className = "pwaits";
      w.textContent = `${L.unblocks.length} wait${L.unblocks.length > 1 ? "" : "s"} on it`;
      w.title = L.unblocks.join(", ");
      topl.appendChild(w);
    }
    lab.appendChild(topl);
    const nx = document.createElement("div"); nx.className = "pnext";
    const waits = L.state === "blocked" ? `waits on ${s0.waits.join(", ")} · ` : "";
    nx.innerHTML = `${esc(waits)}<b>#${s0.n} ${esc(s0.title)}</b>`;
    lab.appendChild(nx);
    labs.appendChild(lab); labEls.push(lab);
  });
  const Ht = yAcc;
  const N = Math.max(1, ...lanes.flatMap((L) => L.sessions.map((s) => s.end ?? 0)));
  const colW = Math.max(46, (plotWrap.clientWidth - 8) / N);
  const W = Math.ceil(colW * N) + 8;
  const svg = el("svg", { viewBox: `0 0 ${W} ${Ht}`, width: W, height: Ht, role: "img",
                          "aria-label": "the plan: what can start now, and what waits on what" }, plotWrap);
  const x = (k) => 1 + k * colW;

  for (let k = 1; k < N; k++) el("line", { class: "colg", x1: x(k), x2: x(k), y1: axisH - 4, y2: Ht }, svg);
  el("rect", { class: "nowcol", x: 1, y: axisH - 4, width: colW, height: Ht - axisH + 4 }, svg);
  txt("text", { class: "now-l", x: 8, y: 16 }, "now", svg);
  for (let k = 5; k < N; k += 5) txt("text", { class: "ax-lab mid", x: x(k) + colW / 2, y: 16 }, `${k} ahead`, svg);
  lanes.forEach((L, i) => el("line", { class: "rowline", x1: 0, x2: W, y1: ys[i], y2: ys[i] }, svg));

  const geo = {}, laneGs = [];
  const edgeBase = el("g", { class: "edges" }, svg);
  lanes.forEach((L, li) => {
    const g = el("g", { class: "lane" }, svg); laneGs.push(g);
    const yc = ys[li] + rowH / 2;
    L.sessions.forEach((s, si) => {
      if (s.start === null) return;           // waits on work no session holds: named, never placed
      const x0 = x(s.start) + 3, w = colW - 6;
      geo[`${li}:${si}`] = { x0, x1: x0 + w, y: yc };
      const hitR = el("rect", { class: "bar-hit", x: x0 - 3, y: ys[li] + 3, width: colW, height: rowH - 6 }, g);
      const r = el("rect", { class: `bar ${s.state}`, x: x0, y: yc - bh / 2, width: w, height: bh, rx: 4 }, g);
      txt("text", { class: `bar-n${["blocked", "queued", "readyif"].includes(s.state) ? " out" : ""}`,
                    x: x0 + 7, y: yc + 3.5 }, `#${s.n}`, g);
      const show = (ev) => {
        r.classList.add("hot"); focusLane(li);
        const why = s.state === "blocked" ? `waits on ${s.waits.join(", ")}`
                  : s.state === "readyif" ? `can start once: ${[s.pre, ...s.after_.map((a) => `${a} is done`)].filter(Boolean).join("; ")}`
                  : WHY[s.state] + (s.after_.length ? ` · planned after ${s.after_.join(", ")}` : "");
        const ahead = s.start === 0 ? "nothing stands in front of it"
                    : `${s.start} session${s.start > 1 ? "s" : ""} stand in front of it`;
        showTip(`<div class="tk">${esc(L.goal)} · ${esc(s.kind || "session")}</div>`
              + `<div class="tv">#${s.n} ${esc(s.title)}</div><div class="tl">${esc(why)}</div>`
              + `<div class="tm">${esc(ahead)}</div>`
              + (s.tasks.length ? `<div class="tm">${esc(s.tasks.join(", "))}</div>` : ""), ev.clientX, ev.clientY);
      };
      hitR.addEventListener("pointermove", show); hitR.addEventListener("pointerdown", show);
      hitR.addEventListener("pointerleave", () => { r.classList.remove("hot"); hideTip(); focusLane(null); });
    });
  });

  // "this is blocked by that": every hard wait faint; the goal under the finger brightens its own
  const edgePath = (e) => {
    const a = geo[`${e.from[0]}:${e.from[1]}`], b = geo[`${e.to[0]}:${e.to[1]}`];
    if (!a || !b) return null;
    const xm = (a.x1 + b.x0) / 2;
    return { d: `M${a.x1},${a.y} H${xm} V${b.y} H${b.x0}`, cx: b.x0, cy: b.y };
  };
  for (const e of M.plan.edges) {
    if (e.soft) continue;
    const p = edgePath(e); if (p) el("path", { class: "edge base", d: p.d }, edgeBase);
  }
  const edgeHot = el("g", {}, svg);
  const near = (li, k) => li !== null && (k === li || M.plan.edges.some((e) =>
    (e.from[0] === li && e.to[0] === k) || (e.to[0] === li && e.from[0] === k)));
  function focusLane(li) {
    edgeHot.textContent = "";
    laneGs.forEach((g, k) => g.classList.toggle("dim", li !== null && !near(li, k)));
    labEls.forEach((e, k) => e.classList.toggle("dim", li !== null && !near(li, k)));
    edgeBase.classList.toggle("dim", li !== null);
    if (li === null) return;
    for (const e of M.plan.edges) {
      if (e.from[0] !== li && e.to[0] !== li) continue;
      const p = edgePath(e); if (!p) continue;
      el("path", { class: `edge${e.soft ? " soft" : ""}`, d: p.d }, edgeHot);
      el("circle", { class: "edge-end", cx: p.cx, cy: p.cy, r: 2.5 }, edgeHot);
    }
  }
  labEls.forEach((lab, li) => {
    lab.addEventListener("pointerenter", () => focusLane(li));
    lab.addEventListener("pointerleave", () => focusLane(null));
  });
  window.focusGoal = (slug) => { const k = lanes.findIndex((L) => L.goal === slug); if (k >= 0) focusLane(k); };

  const total = lanes.reduce((a, L) => a + L.sessions.length, 0);
  const ready = lanes.filter((L) => L.sessions[0].state === "ready").length;
  const readyif = lanes.filter((L) => L.sessions[0].state === "readyif").length;
  $("plan-sum").textContent = `${ready} can start now · ${readyif} once a precondition holds · `
    + `${lanes.length - ready - readyif} waiting · ${total} sessions in ${lanes.length} goals`;
  const ns = M.plan.no_sessions;
  $("plan-note").innerHTML =
    `<div class="keys">${keyHTML("ready", "can start now")}${keyHTML("readyif", "can start once its precondition holds")}`
    + `${keyHTML("queued", "after the session before it")}${keyHTML("blocked", "waits on other work")}</div>`
    + `<p>Columns are <b>order, not time</b>: each session sits one column after the session before it in its goal and after `
    + `anything it waits on, so its column counts the sessions standing in front of it — never a date. `
    + `A precondition written in prose cannot be read, so an outlined bar may still have to wait. `
    + `${ns.length} goals have no sessions yet and are not drawn: ${esc(ns.join(", "))}.</p>`;
}
function keyHTML(st, words) {
  const box = st === "blocked" || st === "readyif"
    ? `<rect class="bar ${st}" x="1" y="1" width="24" height="8" rx="3"/>`
    : `<rect class="bar ${st}" x="0" y="0" width="26" height="10" rx="3"/>`;
  return `<span class="key"><svg viewBox="0 0 26 10" aria-hidden="true">${box}</svg>${esc(words)}</span>`;
}

// ---------------------------------------------------------------- wiring
function renderAll() { renderTile(); renderHistory(); renderPlan(); }
function pickRange(days) {
  histRange = days;
  for (const c of $("hist-range").children) c.classList.toggle("current", Number(c.dataset.days) === days);
}
$("hist-range").addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-days]"); if (!b) return;
  pickRange(Number(b.dataset.days)); renderAll();
});
const qs = new URLSearchParams(location.search);
if ([30, 60, 90, 180].includes(Number(qs.get("hist")))) pickRange(Number(qs.get("hist")));
tick(); setInterval(tick, 1000);
renderAll();
if (qs.get("focus")) window.focusGoal(qs.get("focus"));
let rz; addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(renderAll, 120); });
