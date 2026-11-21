// app/quartz/site-probe.mjs — open a Quartz site's pages in headless Chromium and say who the PAGE asked
// for anything (app/quartz/README.md, "Served from the site"). The gate's test runs it on the fixture
// site in the build sandbox (no network); run by hand it reads a live site the same way.
//
//   node site-probe.mjs --chromium <path> --serve <site dir> --prefix </slug> --page <p>… [--expect <p>:<feature>…]
//   node site-probe.mjs --chromium <path> --url https://vault.manamesh.org/meetings --page <p>… [--expect …]
//
// What a page asked for is read from Chromium's own net log: a request whose initiator is the page
// (or that loads the page itself), and every preconnect a page's <link> made. Chromium's own
// background traffic — update checks, time sync — carries no page as initiator and is not counted,
// whatever host it goes to, so a Chromium update cannot turn this red. In the sandbox an outside
// request fails at DNS, and it is still in the log: a request the page MADE, not one that reached.
//
// Features (--expect page:feature), read from the page's DOM after it settled:
//   katex    the math was rendered (class="katex")       mermaid  a diagram was drawn (<svg id="mermaid…")
//   graph    the graph view drew its canvas (<canvas)    explorer / search  the sidebar pieces are there
//   bpmn     a BPMN diagram was drawn: the plugin marked its block drawn and the viewer drew shapes in it
//   bpmn-failed   a BPMN block shows why it could not be drawn, as the plugin does in its place
//   leaflet  a map was drawn: the plugin marked its block drawn, Leaflet laid the image out and put a
//            marker on it, and the marker's Font Awesome icon has its font (an icon drawn as a box would
//            pass every other test)
//   leaflet-failed   a map block shows why it could not be drawn, as the plugin does in its place
//
// Exit 0 = no page asked anybody but the site, and every expected feature is there; 1 = some page did,
// or a feature is missing (each named); 2 = could not look — a page did not answer 200, Chromium did not
// run, wrote no net log, or had no font of its own — never read as clean.
//
// Chromium needs a font of its own, as every reader's browser has: laying out a page while a web font
// loads, Blink stands one in for it, and with none at all it drops the web font's sources and fails it
// (Chromium 157: RemoteFontFaceSource::CreateLoadingFallbackFontData, CSSFontFace::GetFontData) — a font the
// site serves, missed at random. A build sandbox has no font; give it one (FONTCONFIG_FILE, as the gate's
// test does). Chromium says on every start that it found none, and the probe then reads nothing.
import fs from "node:fs"
import http from "node:http"
import path from "node:path"
import os from "node:os"
import { spawn } from "node:child_process"

// Chromium runs while this process keeps serving the site, so never a synchronous spawn: a blocked
// event loop answers none of the page's requests and the page never loads (measured, 2026-10-02).
function run(cmd, args, timeoutMs) {
  return new Promise((resolve) => {
    const child = spawn(cmd, args, { stdio: ["ignore", "pipe", "pipe"] })
    let stdout = "", stderr = "", error = null
    child.stdout.on("data", (d) => (stdout += d))
    child.stderr.on("data", (d) => (stderr += d))
    const timer = setTimeout(() => { error = new Error(`no answer in ${timeoutMs / 1000} s`); child.kill("SIGKILL") }, timeoutMs)
    child.on("error", (e) => (error = e))
    child.on("close", (status) => { clearTimeout(timer); resolve({ status, stdout, stderr, error }) })
  })
}

function usage(msg) {
  if (msg) console.error(`site-probe: ${msg}`)
  console.error("usage: site-probe.mjs --chromium <path> (--serve <dir> --prefix </slug> | --url <https://host/slug>) --page <p>… [--expect <p>:<feature>…]")
  process.exit(2)
}
const a = { pages: [], expect: [] }
const argv = process.argv.slice(2)
for (let i = 0; i < argv.length; i++) {
  const k = argv[i], v = argv[i + 1]
  if (v === undefined) usage(`${k} wants a value`)
  if (k === "--chromium") a.chromium = v
  else if (k === "--serve") a.serve = v
  else if (k === "--prefix") a.prefix = v
  else if (k === "--url") a.url = v.replace(/\/+$/, "")
  else if (k === "--page") a.pages.push(v)
  else if (k === "--expect") a.expect.push(v)
  else usage(`an argument this probe does not take: ${k}`)
  i++
}
if (!a.chromium || !a.pages.length || !!a.serve === !!a.url || (a.serve && !/^\/[a-z0-9-]+$/.test(a.prefix || ""))) usage()
const FEATURES = {
  katex: /class="katex/,
  mermaid: /<svg[^>]*id="mermaid/,
  graph: /<canvas/,
  explorer: /class="explorer/,
  search: /class="search/,
  bpmn: /data-bpmn-state="drawn"[\s\S]*?class="djs-element djs-shape/,
  "bpmn-failed": /data-bpmn-state="failed"[\s\S]*?class="bpmn-problem"/,
  leaflet: /data-leaflet-state="drawn"[^>]*?data-leaflet-icons="loaded"[\s\S]*?class="leaflet-image-layer[\s\S]*?class="leaflet-marker-icon/,
  "leaflet-failed": /data-leaflet-state="failed"[\s\S]*?class="leaflet-problem"/,
}
const expect = {}
for (const e of a.expect) {
  const [p, f] = e.split(":")
  if (!FEATURES[f] || !a.pages.includes(p)) usage(`--expect ${e}: want <one of the pages>:<${Object.keys(FEATURES).join("|")}>`)
  ;(expect[p] ??= []).push(f)
}

// The sites' nginx rule (app/vault/container.nix): try_files $uri $uri.html $uri/ =404, under the slug.
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
  ".json": "application/json", ".png": "image/png", ".svg": "image/svg+xml", ".ico": "image/x-icon", ".xml": "application/xml",
  ".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf", ".jpg": "image/jpeg", ".webp": "image/webp" }
function serve(root, prefix) {
  root = path.resolve(root)
  const server = http.createServer((req, res) => {
    let u
    try { u = decodeURIComponent(new URL(req.url, "http://x").pathname) } catch { res.writeHead(400); return res.end() }
    if (u !== prefix && !u.startsWith(prefix + "/")) { res.writeHead(404); return res.end() }
    const rel = u.slice(prefix.length) || "/"
    for (const c of [rel, rel + ".html", path.join(rel, "index.html")]) {
      const f = path.join(root, c)
      if (f.startsWith(root + path.sep) && fs.existsSync(f) && fs.statSync(f).isFile()) {
        res.writeHead(200, { "content-type": TYPES[path.extname(f)] ?? "application/octet-stream" })
        return fs.createReadStream(f).pipe(res)
      }
    }
    res.writeHead(404); res.end()
  })
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server)))
}

async function status(url) {
  try { return (await fetch(url, { redirect: "manual" })).status } catch (e) { return `unreachable (${e.cause?.code ?? e.message})` }
}

function pageRequests(netlogFile, siteHost) {
  const j = JSON.parse(fs.readFileSync(netlogFile, "utf8"))
  const type = Object.fromEntries(Object.entries(j.constants.logEventTypes).map(([k, v]) => [v, k]))
  let own = 0
  const outside = new Set()
  for (const e of j.events) {
    const p = e.params || {}
    if (typeof p.url !== "string" || !/^(https?|wss?):/.test(p.url)) continue
    const t = type[e.type]
    const byPage = (t === "URL_REQUEST_START_JOB" && (p.initiator !== "not an origin" || /^(main|sub) frame$/.test(p.request_type || "")))
      || (t === "HTTP_STREAM_JOB_CONTROLLER" && p.is_preconnect === true)
    if (!byPage) continue
    if (new URL(p.url).host === siteHost) own++
    else outside.add(p.url)
  }
  // The page's requests that failed, each with Chromium's own error code: a source that started a URL
  // request and logged a negative net_error.
  const urlOf = new Map(), failed = new Map()
  const names = Object.fromEntries(Object.entries(j.constants.netError || {}).map(([k, v]) => [v, k]))
  for (const e of j.events) {
    const p = e.params || {}
    if (type[e.type] === "URL_REQUEST_START_JOB" && typeof p.url === "string") urlOf.set(e.source.id, `${p.url} [load_flags ${p.load_flags}]`)
    if (typeof p.net_error === "number" && p.net_error < 0) failed.set(e.source.id, `${names[p.net_error] ?? p.net_error} (${type[e.type]})`)
  }
  const failures = [...failed].filter(([id]) => urlOf.has(id) && new URL(urlOf.get(id).split(" ")[0]).host === siteHost).map(([id, err]) => `${urlOf.get(id)}: ${err}`)
  return { own, outside: [...outside].sort(), failures }
}

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "site-probe-"))
let server = null
let base = a.url
if (a.serve) {
  server = await serve(a.serve, a.prefix)
  base = `http://127.0.0.1:${server.address().port}${a.prefix}`
}
const siteHost = new URL(base).host
let refused = false, unread = false
for (const page of a.pages) {
  const url = `${base}/${page}`
  const tag = page.replace(/[^a-z0-9]+/gi, "_") || "index"
  const st = await status(url)
  if (st !== 200) { console.log(`== ${page || "(index)"}: answered ${st}, want 200 — not read`); unread = true; continue }
  const netlog = path.join(tmp, `net-${tag}.json`)
  const r = await run(a.chromium, [
    "--headless=new", "--no-sandbox", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-dev-shm-usage",
    "--disable-background-networking", "--disable-component-update", "--disable-sync", "--disable-default-apps", "--no-pings",
    "--disable-domain-reliability", "--disable-breakpad", `--user-data-dir=${path.join(tmp, "profile-" + tag)}`,
    // Chromium preconnects to its search engine on its own (four times per page, measured on Chromium
    // 154 against the live site); these switches stop that and keep a page's own <link rel=preconnect> —
    // the network-prediction preference would have hidden both.
    "--disable-features=PreconnectToSearch,PreconnectToSearchNonGoogle,LoadingPredictorUseLocalPredictions",
    "--window-size=1400,1000", "--virtual-time-budget=20000", `--log-net-log=${netlog}`, "--net-log-capture-mode=Default",
    "--dump-dom", url,
  ], 120000)
  if (r.status !== 0 || !fs.existsSync(netlog) || fs.statSync(netlog).size === 0) {
    console.log(`== ${page || "(index)"}: Chromium ${r.error ? r.error.message : "exit " + r.status}, net log ${fs.existsSync(netlog) ? fs.statSync(netlog).size + " B" : "missing"} — not read`)
    if (r.stderr) console.log(r.stderr.split("\n").filter((l) => !/TextRunHarfBuzz|Fontconfig|dbus|DBus/.test(l)).slice(-4).join("\n"))
    unread = true
    continue
  }
  // No font of its own (the header): what this page's fonts did is chance, so nothing of it is read.
  if (/Could not find any font/.test(r.stderr || "")) {
    console.log(`== ${page || "(index)"}: Chromium has no font of its own, and a web font still loading when the page is laid out fails — give it one (FONTCONFIG_FILE) — not read`)
    unread = true
    continue
  }
  let req
  try { req = pageRequests(netlog, siteHost) } catch (e) { console.log(`== ${page || "(index)"}: net log unreadable (${e.message}) — not read`); unread = true; continue }
  const dom = r.stdout || ""
  const missing = (expect[page] || []).filter((f) => !FEATURES[f].test(dom))
  const have = (expect[page] || []).filter((f) => FEATURES[f].test(dom))
  console.log(`== ${page || "(index)"}: ${req.own} request(s) to the site, ${req.outside.length ? req.outside.length + " OUTSIDE" : "none outside"}` +
    `${have.length ? "; drawn: " + have.join(", ") : ""}${missing.length ? "; MISSING: " + missing.join(", ") : ""}`)
  for (const u of req.outside) console.log(`   ${u.length > 150 ? u.slice(0, 150) + "…" : u}`)
  // A missing map or diagram says how far its block got, so a miss is read from the log alone.
  if (missing.some((f) => /^(leaflet|bpmn)/.test(f))) {
    const states = [...dom.matchAll(/data-(leaflet|bpmn)-(state|icons)="([^"]*)"/g)].map((m) => `${m[1]}-${m[2]}=${m[3]}`)
    console.log(`   the page held: ${states.length ? states.join(" ") : "no block state"}; leaflet image layer ${/class="leaflet-image-layer/.test(dom) ? "yes" : "no"}, marker ${/class="leaflet-marker-icon/.test(dom) ? "yes" : "no"}`)
  }
  if (missing.length) for (const f of req.failures.slice(0, 8)) console.log(`   a request failed: ${f.length > 200 ? f.slice(0, 200) + "…" : f}`)
  if (req.outside.length || missing.length) refused = true
  if (req.own === 0) { console.log("   (the page itself was not seen in the net log — not read)"); unread = true }
}
if (server) server.close()
fs.rmSync(tmp, { recursive: true, force: true })
console.log(refused ? "site-probe: REFUSED — a page asked somebody else, or a feature is missing (above)"
  : unread ? "site-probe: could not read every page (above) — not a clean result"
  : `site-probe: every page asked only ${siteHost}, and every expected feature is drawn`)
process.exit(refused ? 1 : unread ? 2 : 0)
