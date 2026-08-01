// app/hub — the home screen's whole runtime (ADR-0058 mold: vanilla, no framework).
// Three pollers patch the DOM in place: /api/host 10s, /api/omada 30s, /api/estate 60s.
// Staleness is per-card and payload-driven: each source carries collected_at, and a card
// greys itself past ~3x its writer's cadence (hoststats 30s, omada ~2min, gatus live) —
// so "the page is up but a collector is stuck" is visible, not silently stale.
// Built for an always-on kiosk: the offline banner covers a dead pod/mesh, and the page
// reloads itself when index.html's ETag changes (a merged PR reaches the wall untouched).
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

function humanUptime(s) {
  if (s == null) return "";
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return d > 0 ? `up ${d}d ${h}h` : h > 0 ? `up ${h}h ${m}m` : `up ${m}m`;
}

function ageSeconds(iso) {
  return iso ? Math.round((Date.now() - Date.parse(iso)) / 1000) : null;
}

function agoStr(iso) {
  const s = ageSeconds(iso);
  if (s == null) return "?";
  return s < 90 ? `${s}s ago` : s < 5400 ? `${Math.round(s / 60)}m ago` : `${Math.round(s / 3600)}h ago`;
}

// Grey the card + show the age once the payload outlives ~3x its writer's cadence.
function setAge(cardId, ageId, iso, staleAfterS) {
  const age = ageSeconds(iso);
  const el = $(ageId);
  const stale = age == null || age > staleAfterS;
  $(cardId).classList.toggle("stale", stale);
  el.classList.toggle("bad", stale);
  el.textContent = age == null ? "no data" : age < 90 ? `${age}s` : `${Math.round(age / 60)}m old`;
}

function bar(el, pct, warn = 75, crit = 90) {
  el.style.width = `${Math.max(0, Math.min(100, pct ?? 0))}%`;
  el.className = pct >= crit ? "crit" : pct >= warn ? "warn" : "";
}

function chip(label, state /* ok|busy|bad|dim */) {
  return `<span class="chip ${state}"><span class="dot"></span>${label}</span>`;
}

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

// ---------------------------------------------------------------- clock

function tickClock() {
  const now = new Date();
  const t = new Intl.DateTimeFormat("de-DE", {
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false, timeZone: TZ,
  }).format(now);
  $("clock").textContent = t.slice(0, 5);
  $("clock-sec").textContent = `:${t.slice(6, 8)}`;
  $("clock-date").textContent = now.toLocaleDateString(undefined,
    { weekday: "long", day: "numeric", month: "long", timeZone: TZ });
}
setInterval(tickClock, 1000);
tickClock();

// ---------------------------------------------------------------- estate (gatus)

async function pollEstate() {
  try {
    const eps = await getJSON("/api/estate");
    const results = eps.map((e) => ({
      key: e.key || e.name || "?",
      ok: (e.results && e.results.length) ? e.results[e.results.length - 1].success : null,
    }));
    const known = results.filter((r) => r.ok !== null);
    const reds = known.filter((r) => !r.ok);
    $("estate-total").textContent = known.length;
    $("estate-count").textContent = known.length - reds.length;
    $("estate-count").className = "big " + (reds.length ? "hasred" : "allgreen");
    $("estate-reds").innerHTML = reds.length
      ? reds.map((r) => chip(esc(r.key), "bad")).join("")
      : chip("all systems green", "ok");
    $("card-estate").classList.remove("stale");
    $("estate-age").textContent = "";
    markUp("estate");
  } catch {
    $("card-estate").classList.add("stale");
    $("estate-age").textContent = "unreachable";
    markDown("estate");
  }
}

// ---------------------------------------------------------------- msa2 (hoststats)

function jobChips(d) {
  const chips = [];
  const dep = (d.units?.deploy_apply === "active" || d.units?.deploy_pull === "active");
  chips.push(chip(dep ? "deploy running" : "deploy idle", dep ? "busy" : "dim"));
  // Belt + braces beside the hoststats/v2 collector fix: only backup SERVICE
  // units count as running (the timer units are active-waiting forever — the
  // "backup: craig.timer" that sat on the wall around the clock).
  const kopia = (d.kopia_active ?? []).filter(
    (u) => u.endsWith(".service") && u !== "kopia-connect.service");
  chips.push(chip(kopia.length
    ? `backup: ${esc(kopia.map((u) => u.replace("kopia-backup-", "").replace(".service", "")).join(", "))}`
    : "backups idle", kopia.length ? "busy" : "dim"));
  chips.push(chip(d.units?.nixcache_build === "active" ? "nix builder RUNNING" : "nix builder idle",
    d.units?.nixcache_build === "active" ? "busy" : "dim"));
  const oa = d.omada_age_s;
  chips.push(chip(oa == null ? "omada: no data" : `omada feed ${oa < 90 ? `${oa}s` : `${Math.round(oa / 60)}m`}`,
    oa == null || oa > 360 ? "bad" : "dim"));
  return chips.join("");
}

// --- upcoming schedule. The collector ships the FULL timer inventory
// (hoststats/v2); this page decides what a human at the wall cares about —
// so curation tweaks ride the ETag self-reload, never a host switch.
// Three tiers: PLUMBING collapses into one count line; KNOWN events carry an
// impact note; anything else surfaces raw (a new timer is visible by default —
// the stale-board philosophy — instead of silently hidden).
const PLUMBING = new Set([
  "hoststats.timer", "omada-stats.timer", "manamesh-deploy-pull.timer",
  "health-publisher.timer", "gitlab-mirror.timer", "recording-ingest.timer",
  "tts-lane-reporter.timer", "ytqueue-lane-reporter.timer",
  "ytqueue-jellyfin-rescan.timer", "nixcache-build.timer", "logrotate.timer",
  "systemd-tmpfiles-clean.timer", "backup-reporter.timer", "ytqueue-prune.timer",
  "edgewalk-ci-retention.timer", "acme-order-renew-manamesh.org.timer",
]);
const KNOWN = {
  "nix-gc.timer": { label: "nix store cleanup", impact: "frees old generations, some I/O" },
  "fstrim.timer": { label: "SSD trim", impact: "brief I/O load" },
};

function scheduleRows(timers) {
  const now = Date.now() / 1000;
  const live = (timers ?? []).filter((t) => t.unit && t.next && t.next < now + 26 * 3600);
  const backups = live.filter((t) => t.unit.startsWith("kopia-backup-"));
  const rest = live.filter((t) => !t.unit.startsWith("kopia-backup-"));
  const rows = [];
  if (backups.length) {
    const times = backups.map((t) => t.next);
    rows.push({
      at: Math.min(...times), until: Math.max(...times),
      label: `nightly backups · ${backups.length} services`,
      impact: "each service pauses briefly for its snapshot",
    });
  }
  let plumbing = 0;
  for (const t of rest) {
    if (PLUMBING.has(t.unit)) { plumbing++; continue; }
    const k = KNOWN[t.unit];
    rows.push({ at: t.next, label: k ? k.label : t.unit.replace(/\.timer$/, ""), impact: k?.impact ?? "", raw: !k });
  }
  rows.sort((a, b) => a.at - b.at);
  return { rows: rows.slice(0, 5), plumbing };
}

const fmtT = (s) => new Date(s * 1000).toLocaleTimeString("de-DE",
  { hour: "2-digit", minute: "2-digit", timeZone: TZ });

function rel(s) {
  const m = Math.round((s - Date.now() / 1000) / 60);
  if (m <= 0) return "now";
  return m < 60 ? `in ${m}m` : `in ${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
}

function renderSchedule(timers) {
  if (!timers) {
    $("host-sched").innerHTML = `<div class="schedrow dim"><span class="what">no schedule data</span></div>`;
    return;
  }
  const { rows, plumbing } = scheduleRows(timers);
  $("host-sched").innerHTML = rows.map((r) => `
    <div class="schedrow${r.raw ? " raw" : ""}">
      <span class="when">${fmtT(r.at)}${r.until && r.until > r.at ? `–${fmtT(r.until)}` : ""} <em>${rel(r.at)}</em></span>
      <span class="what">${esc(r.label)}</span>
      <span class="impact">${esc(r.impact)}</span>
    </div>`).join("")
    + (plumbing ? `<div class="schedrow dim">
      <span class="when"></span>
      <span class="what">+ ${plumbing} routine ticks</span>
      <span class="impact">collectors · deploy check · builder lane</span>
    </div>` : "");
}

// --- storage rows. tank renders POOL truth relayed from nas (nas_pool, written
// by nas itself — statvfs through the NFS pseudo-root sees only the root
// dataset: the "0 / 5.55T" bug). kopia_box may be a cached answer: that disk
// only changes during the backup window, so last-known + age is honest while
// the box sleeps.
function poolRow(p, valId, absId, barId) {
  const total = p.used_b + p.avail_b;
  const pct = total ? (100 * p.used_b) / total : null;
  $(valId).textContent = pct != null ? `${pct.toFixed(1)}%` : "–";
  $(absId).textContent = `${tib(p.used_b)} / ${tib(total)} TiB`;
  bar($(barId), pct, 80, 92);
}

function renderStorage(d) {
  $("disk-root").textContent = `${d.disks?.root?.used_pct ?? "–"}%`;
  $("disk-root-abs").textContent = d.disks?.root ? `${gib(d.disks.root.used_b)} / ${gib(d.disks.root.total_b)} GiB` : "";
  bar($("disk-root-bar"), d.disks?.root?.used_pct, 80, 92);

  const np = d.nas_pool;
  if (np?.root) {
    poolRow(np.root, "disk-tank", "disk-tank-abs", "disk-tank-bar");
    $("disk-tank-sets").textContent = (np.datasets ?? [])
      .filter((x) => x.used_b >= 2 ** 30)
      .sort((a, b) => b.used_b - a.used_b).slice(0, 3)
      .map((x) => `${x.name} ${x.used_b >= 0.995 * 2 ** 40 ? `${tib(x.used_b)}T` : `${gib(x.used_b)}G`}`)
      .join(" · ");
  } else {
    $("disk-tank").textContent = "–";
    $("disk-tank-abs").textContent = "pool stats pending";
    $("disk-tank-sets").textContent = "";
    bar($("disk-tank-bar"), 0, 80, 92);
  }

  const kb = d.kopia_box;
  if (kb?.root) {
    poolRow(kb.root, "disk-kopia", "disk-kopia-abs", "disk-kopia-bar");
    $("disk-kopia-note").textContent = kb.live
      ? `repo ${tib(kb.repo_used_b ?? 0)} TiB · ${humanUptime(kb.uptime_s)}`
      : `box asleep · data ${agoStr(kb.fetched_at)}`;
  } else {
    $("disk-kopia").textContent = "–";
    $("disk-kopia-abs").textContent = "no data yet";
    $("disk-kopia-note").textContent = "";
    bar($("disk-kopia-bar"), 0, 80, 92);
  }
}

async function pollHost() {
  try {
    const d = await getJSON("/api/host");
    setAge("card-host", "host-age", d.collected_at, 90);
    $("host-uptime").textContent = humanUptime(d.uptime_s);

    $("host-cpu").textContent = `${d.cpu_pct ?? "–"}%`;
    bar($("host-cpu-bar"), d.cpu_pct);
    $("host-ram").textContent = `${d.mem?.used_pct ?? "–"}%`;
    $("host-ram-abs").textContent = d.mem ? `${gib((d.mem.total_kb - d.mem.available_kb) * 1024)} / ${gib(d.mem.total_kb * 1024)} GiB` : "";
    bar($("host-ram-bar"), d.mem?.used_pct);
    const loadPct = d.cores ? (d.load?.[0] / d.cores) * 100 : 0;
    $("host-load").textContent = (d.load ?? []).join("  ");
    $("host-cores").textContent = d.cores ? `/ ${d.cores} cores` : "";
    bar($("host-load-bar"), loadPct);

    const facts = [];
    if (d.temp_c != null) facts.push(chip(`${d.temp_c} °C`, d.temp_c >= 85 ? "bad" : "dim"));
    facts.push(d.tank?.alive
      ? chip(`tank ok · ${d.tank.latency_ms}ms`, "ok")
      : chip("TANK FROZEN — nas down?", "bad"));
    $("host-facts").innerHTML = facts.join("");

    renderStorage(d);
    $("host-jobs").innerHTML = jobChips(d);
    renderSchedule(d.timers);

    const c = d.containers ?? {};
    $("cont-count").textContent = c.total != null
      ? `${c.total} up${c.unhealthy ? ` · ${c.unhealthy} UNHEALTHY` : ""}` : "";
    $("cont-table").querySelector("tbody").innerHTML = (c.top ?? []).slice(0, 6).map((t) => `
      <tr><td class="name"><span class="dot ${esc(t.health)}"></span>${esc(t.name)}</td>
      <td class="num">${t.cpu_pct?.toFixed(0)}%</td>
      <td class="num">${(t.mem_mb / 1024).toFixed(1)}G</td></tr>`).join("");
    markUp("host");
  } catch {
    $("card-host").classList.add("stale");
    $("host-age").textContent = "unreachable";
    markDown("host");
  }
}

// ---------------------------------------------------------------- network (omada)

// Client-side ring buffer for the sparkline — the wall tab is always-on, so history
// accumulates for free (resets on reload; the collector's 2-min cadence sets the grain).
const spark = { down: [], up: [], max: 60 };

function drawSpark() {
  const cv = $("spark"), ctx = cv.getContext("2d");
  ctx.clearRect(0, 0, cv.width, cv.height);
  if (spark.down.length < 2) return;
  const peak = Math.max(...spark.down, ...spark.up, 1e6);
  const line = (arr, color, width) => {
    ctx.beginPath();
    arr.forEach((v, i) => {
      const x = (i / (spark.max - 1)) * cv.width;
      const y = cv.height - 4 - (v / peak) * (cv.height - 8);
      i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    });
    ctx.strokeStyle = color; ctx.lineWidth = width; ctx.stroke();
  };
  line(spark.up, "#8595a8", 1.5);
  line(spark.down, "#58a6ff", 2.5);
}

async function pollOmada() {
  try {
    const d = await getJSON("/api/omada");
    setAge("card-net", "net-age", d.collected_at, 360);

    const wan = d.wan ?? {};
    $("wan-down").textContent = wan.down_bps != null ? mbps(wan.down_bps) : "–";
    $("wan-up").textContent = wan.up_bps != null ? mbps(wan.up_bps) : "–";
    if (wan.down_bps != null) {
      spark.down.push(wan.down_bps); spark.up.push(wan.up_bps);
      if (spark.down.length > spark.max) { spark.down.shift(); spark.up.shift(); }
      drawSpark();
    }

    $("net-clients").textContent = d.overview?.clients_total ?? d.clients?.total ?? "–";
    $("net-wifi").textContent = d.overview?.clients_wireless ?? "–";
    $("net-poe").textContent = d.overview?.poe_watts ?? "–";
    $("net-gwtemp").textContent = d.gateway?.temp_c ?? "–";

    $("net-devices").innerHTML = (d.devices ?? []).map((dev) =>
      chip(`${esc(dev.name ?? dev.model)}${dev.cpu_pct != null ? ` ${dev.cpu_pct}%` : ""}`,
        dev.connected ? "ok" : "bad")).join("");

    $("net-talkers").innerHTML = (d.clients?.top_talkers ?? []).map((t) =>
      `<div>${esc(t.name ?? t.ip)}<span>${mbps((t.activity_bps ?? 0) * 8)} Mbps</span></div>`).join("")
      || `<div><span class="sub">quiet</span></div>`;
    markUp("omada");
  } catch {
    $("card-net").classList.add("stale");
    $("net-age").textContent = "unreachable";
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
let pageTag = null;
async function pollVersion() {
  try {
    const r = await fetch("/", { method: "HEAD", cache: "no-store" });
    const tag = r.headers.get("etag");
    if (pageTag && tag && tag !== pageTag) location.reload();
    pageTag = tag ?? pageTag;
  } catch { /* offline banner already covers this */ }
}

// ---------------------------------------------------------------- cadences

pollHost(); pollOmada(); pollEstate(); pollVersion();
setInterval(pollHost, 10_000);
setInterval(pollOmada, 30_000);
setInterval(pollEstate, 60_000);
setInterval(pollVersion, 300_000);
