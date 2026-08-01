// app/hub — the home screen's whole runtime (ADR-0058 mold: vanilla, no framework).
// Three pollers patch the DOM in place: /api/host 10s, /api/omada 30s, /api/estate 60s.
// Staleness is per-card and payload-driven: each source carries collected_at, and a card
// greys itself past ~3x its writer's cadence (hoststats 30s, omada ~2min, gatus live) —
// so "the page is up but a collector is stuck" is visible, not silently stale.
// Built for an always-on kiosk: the offline banner covers a dead pod/mesh, and the page
// reloads itself when index.html's ETag changes (a merged PR reaches the wall untouched).
"use strict";

const $ = (id) => document.getElementById(id);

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
  const p = (n) => String(n).padStart(2, "0");
  $("clock").textContent = `${p(now.getHours())}:${p(now.getMinutes())}`;
  $("clock-sec").textContent = `:${p(now.getSeconds())}`;
  $("clock-date").textContent = now.toLocaleDateString(undefined,
    { weekday: "long", day: "numeric", month: "long" });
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
  const kopia = d.kopia_active?.filter((u) => u !== "kopia-connect.service") ?? [];
  chips.push(chip(kopia.length ? `backup: ${esc(kopia[0].replace("kopia-backup-", "").replace(".service", ""))}` : "backups idle", kopia.length ? "busy" : "dim"));
  chips.push(chip(d.units?.nixcache_build === "active" ? "nix builder RUNNING" : "nix builder idle",
    d.units?.nixcache_build === "active" ? "busy" : "dim"));
  const oa = d.omada_age_s;
  chips.push(chip(oa == null ? "omada: no data" : `omada feed ${oa < 90 ? `${oa}s` : `${Math.round(oa / 60)}m`}`,
    oa == null || oa > 360 ? "bad" : "dim"));
  return chips.join("");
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

    $("disk-root").textContent = `${d.disks?.root?.used_pct ?? "–"}%`;
    $("disk-root-abs").textContent = d.disks?.root ? `${tib(d.disks.root.used_b)} / ${tib(d.disks.root.total_b)} TiB` : "";
    bar($("disk-root-bar"), d.disks?.root?.used_pct, 80, 92);
    $("disk-tank").textContent = d.tank?.used_pct != null ? `${d.tank.used_pct}%` : "–";
    $("disk-tank-abs").textContent = d.tank?.total_b ? `${tib(d.tank.used_b)} / ${tib(d.tank.total_b)} TiB` : "";
    bar($("disk-tank-bar"), d.tank?.used_pct, 80, 92);

    $("host-jobs").innerHTML = jobChips(d);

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
