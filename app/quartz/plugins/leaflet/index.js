// app/quartz/plugins/leaflet/index.js — maps on a Quartz v5 site ([[quartz-v5-campaign-sites]]): the
// `leaflet` block of Obsidian's Leaflet plugin (valentine195's obsidian-leaflet-plugin), drawn in the
// reader's browser by Leaflet, which the site itself serves. The front door is app/quartz/README.md, "Maps".
//
// A note shows a map — an image in the vault — with the plugin's block:
//
//     ```leaflet
//     id: sword-coast-map
//     image: [[Sword-Coast-Map_HighRes.jpg]]
//     ```
//
// Its markers, their types and the lines drawn on it are where the Obsidian plugin keeps them: in the
// vault's .obsidian/plugins/obsidian-leaflet-plugin/data.json, under the block's id. Here, at build time,
// the block becomes a container that carries the map's settings, markers and lines, the image as an <img>
// and each marker's note as an <a> — so Quartz's own link pass gives both their addresses on the site, as
// it does every image and link (quartz/plugins/builtins/links.ts), and no rule for an address is written
// twice. loader.js draws the map in the browser with Leaflet and Font Awesome from ./assets/
// (app/quartz/image.nix), which Quartz copies into the site at static/plugins/leaflet/.
//
// A port of the v4 plugin the avernus repo carried (quartz-plugins/leaflet.ts): the same coordinates,
// marker icons, lines, popups and sizing. What changed: nothing comes from a CDN, the map's image and a
// marker's note are found as Obsidian finds them, and a map that cannot be drawn says why on the page.
//
// The block is read as the Obsidian plugin reads it (its 6.0.5, the postprocessor in its main.js): links
// set aside, the rest as YAML, else one `key: value` per line; an `id` is required, and of several images
// (layers) the first is drawn. The keys the site draws, each meaning what it means there:
//   id                 the map's name in data.json, whose markers and lines it draws — required
//   image              a [[link]] to an image in the vault, found from the note as Obsidian finds it, or a
//                      path from the vault's root; never a web address, which the reader's browser would
//                      fetch from somebody else
//   height, width      the map's box (500px, 100%); a number is pixels — the height then follows the
//                      image's shape, as it did under v4
//   minZoom, maxZoom, defaultZoom, zoomDelta   Leaflet's zoom levels (-3, 5, fit the image, 0.5)
//   bounds             [[lat, lng], [lat, lng]] — where the image lies, instead of its own size
//   darkMode           true inverts the image's colours
// Any other key is one of the Obsidian plugin's the site does not draw — the publish job's log names it on
// a line beginning "leaflet:", and the map is drawn without it. A block whose map cannot be drawn — no id,
// no image, an image the vault does not have, a value of the wrong kind — shows why in the map's place, as
// a BPMN block does (Daniel, 2026-11-14: "3. a"), and the site still publishes.
import fs from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import YAML from "yaml"

const here = path.dirname(fileURLToPath(import.meta.url))
const DRAWN = ["id", "image", "height", "width", "minZoom", "maxZoom", "defaultZoom", "zoomDelta", "bounds", "darkMode"]
const NUMBERS = ["minZoom", "maxZoom", "defaultZoom", "zoomDelta"]
const DATA = path.join(".obsidian", "plugins", "obsidian-leaflet-plugin", "data.json")

// What the browser needs, read once: a file missing here is a plugin that cannot work, so it fails to load
// — which Quartz reports with its ✗ and the publish refuses (app/quartz/publish.sh).
const ASSETS = path.join(here, "assets")
for (const f of ["leaflet/leaflet.js", "leaflet/leaflet.css", "leaflet/images", "fontawesome/css/all.min.css", "fontawesome/webfonts/fa-solid-900.woff2"]) {
  if (!fs.existsSync(path.join(ASSETS, f))) {
    throw new Error(`Leaflet is not beside the map plugin: ${path.join(ASSETS, f)} is missing`)
  }
}
const LOADER = fs.readFileSync(path.join(here, "loader.js"), "utf8")
const STYLE = fs.readFileSync(path.join(here, "map.css"), "utf8")

class Problem extends Error {}

/** The block's settings as the Obsidian plugin reads them: its links set aside while the rest is read as
 * YAML — or, when that fails, one `key: value` per line — then put back. A key given on several lines
 * (`image:` for layers) keeps every value. */
function readBlock(src) {
  const links = src.match(/(?:\[.*\]\(|\[\[)[^[\]]*(?:\)|\]\])/g) ?? []
  let text = src
  links.forEach((l, i) => (text = text.replace(l, `LEAFLET_INTERNAL_LINK_${i}`)))
  const back = (v) => {
    if (typeof v === "string") return v.replace(/LEAFLET_INTERNAL_LINK_(\d+)/g, (_, i) => links[Number(i)])
    if (Array.isArray(v)) return v.map(back)
    return v
  }
  const repeated = {}
  for (const line of text.split("\n")) {
    const m = line.match(/^([A-Za-z]+):\s?(.*)$/)
    if (m) (repeated[m[1]] ??= []).push(m[2].trim())
  }
  let block
  try {
    block = YAML.parse(text)
  } catch {
    block = null
  }
  if (block === null || typeof block !== "object" || Array.isArray(block)) {
    block = {}
    for (const [k, vs] of Object.entries(repeated)) {
      let v = vs[vs.length - 1]
      try {
        v = YAML.parse(v)
      } catch {
        // the line stays text, as the Obsidian plugin's own fallback keeps it
      }
      block[k] = v
    }
  }
  for (const k of Object.keys(block)) block[k] = back(block[k])
  if ((repeated.image ?? []).length > 1) block.image = repeated.image.map(back)
  return block
}

/** A vault file by Obsidian's own rule — the BPMN plugin's lookup (plugins/bpmn/index.js, `findDiagram`),
 * measured for obsidianai (app/obsidianai/src/note_links.py, `Notes.candidates`): a [[link]] is a name in
 * any case, a note without its extension, from the vault's root; a path from the root that names a file is
 * that file; else every file whose path ends in the link, the shortest path first — two of one length only
 * a running Obsidian tells apart, so the site names both instead of guessing. Returns null when nothing
 * fits. */
function findFile(files, link) {
  link = link.replace(/^\/+/, "")
  const lower = link.toLowerCase()
  const name = lower.split("/").at(-1)
  const named = files.filter((f) => {
    const base = f.split("/").at(-1).toLowerCase()
    return base === name || base === name + ".md"
  })
  const exact = named.find((f) => [lower, lower + ".md"].includes(f.toLowerCase()))
  if (exact) return exact
  const ending = named
    .filter((f) => f.toLowerCase().endsWith(lower) || f.toLowerCase().endsWith(lower + ".md"))
    .sort((a, b) => a.length - b.length || a.localeCompare(b))
  if (ending.length === 0) return null
  if (ending.length > 1 && ending[0].length === ending[1].length) {
    throw new Problem(`${link} fits more than one file (${ending.filter((f) => f.length === ending[0].length).join(", ")}) — write its path`)
  }
  return ending[0]
}

/** The text a [[link]] or a Markdown link points at, without its shown text. */
function linkTarget(value) {
  const wiki = value.match(/^\[\[([^\]|]+)(?:\|[^\]]*)?\]\]$/)
  if (wiki) return wiki[1].trim()
  const md = value.match(/^\[[^\]]*\]\(([^)]+)\)$/)
  if (md) {
    try {
      return decodeURI(md[1].trim())
    } catch {
      return md[1].trim()
    }
  }
  return value.trim()
}

const isWeb = (s) => /^[a-z][a-z0-9+.-]*:/i.test(s)

/** A CSS length the box takes: a number is pixels. */
function length(key, v, fallback) {
  if (v === undefined || v === null) return fallback
  if (typeof v === "number" && Number.isFinite(v) && v > 0) return `${v}px`
  if (typeof v === "string" && /^\d+(\.\d+)?(px|%|em|rem|vh|vw)$/.test(v.trim())) return v.trim()
  throw new Problem(`${key} is a length like 500px or 100%, not ${JSON.stringify(v)}`)
}

/** The Obsidian plugin's markers, marker types and lines for the map with this id. */
let vaultData // { data } | { missing: true } | { problem }, read once per build
function readData(dir) {
  if (vaultData) return vaultData
  const file = path.join(dir, DATA)
  let text
  try {
    text = fs.readFileSync(file, "utf8")
  } catch (e) {
    return (vaultData = e.code === "ENOENT" ? { missing: true } : { problem: `${DATA} could not be read (${e.code ?? e.message})` })
  }
  try {
    return (vaultData = { data: JSON.parse(text) })
  } catch (e) {
    return (vaultData = { problem: `${DATA} is not JSON (${String(e.message).split("\n")[0]})` })
  }
}

function markerTypes(data) {
  const types = {}
  const add = (t) => {
    if (!t || typeof t !== "object") return
    types[t.type || "default"] = { icon: String(t.iconName || "map-marker"), color: String(t.color || "#dddddd") }
  }
  add(data?.defaultMarker)
  for (const t of Array.isArray(data?.markerIcons) ? data.markerIcons : []) add(t)
  types.default ??= { icon: "map-marker", color: "#dddddd" }
  return types
}

const text = (value) => ({ type: "text", value })
const el = (tagName, properties, children = []) => ({ type: "element", tagName, properties, children })
// A node remark-rehype turns into the element its data names (mdast-util-to-hast's hName, hProperties,
// hChildren), so the container needs no raw HTML and no later step to parse it.
const node = (properties, children) => ({ type: "leafletMap", data: { hName: "div", hProperties: properties, hChildren: children } })

function problemNode(problem) {
  return node({ className: ["leaflet-map", "leaflet-unread"] }, [el("p", { className: ["leaflet-problem"] }, [text(`Map: ${problem}`)])])
}

function mapNode(ctx, code, note, notes) {
  const block = readBlock(code.value ?? "")
  if (block.id === undefined || block.id === null || String(block.id).trim() === "") {
    throw new Problem("it has no id — the Obsidian plugin draws no map without one")
  }
  const id = String(block.id).trim()
  let images = block.image
  if (images === undefined || images === null || images === "") throw new Problem(`${id} names no image (image:)`)
  images = (Array.isArray(images) ? images.flat(Infinity) : [images]).map(String)
  const target = linkTarget(images[0])
  if (isWeb(target)) throw new Problem(`${id}'s image is a web address (${target}) — the site draws an image from the vault`)
  const image = target.includes("[[") ? null : findFile(ctx.allFiles, target)
  if (!image) throw new Problem(`no file in the vault is called ${target}`)
  if (image.toLowerCase().endsWith(".md")) throw new Problem(`${target} names ${image}, which is a note, not an image`)
  for (const k of NUMBERS) {
    if (block[k] === undefined || block[k] === null) continue
    const n = typeof block[k] === "number" ? block[k] : Number(block[k])
    if (!Number.isFinite(n)) throw new Problem(`${k} is a number, not ${JSON.stringify(block[k])}`)
    block[k] = n
  }
  if (block.darkMode !== undefined && typeof block.darkMode !== "boolean") {
    if (block.darkMode === "true" || block.darkMode === "false") block.darkMode = block.darkMode === "true"
    else throw new Problem(`darkMode is true or false, not ${JSON.stringify(block.darkMode)}`)
  }
  let bounds
  if (block.bounds !== undefined && block.bounds !== null) {
    const ok = Array.isArray(block.bounds) && block.bounds.length === 2
      && block.bounds.every((p) => Array.isArray(p) && p.length === 2 && p.every((x) => Number.isFinite(Number(x))))
    if (!ok) throw new Problem(`bounds is [[lat, lng], [lat, lng]], not ${JSON.stringify(block.bounds)}`)
    bounds = block.bounds.map((p) => p.map(Number))
  }
  const config = {
    id,
    height: length("height", block.height, "500px"),
    width: length("width", block.width, "100%"),
    minZoom: block.minZoom,
    maxZoom: block.maxZoom,
    defaultZoom: block.defaultZoom,
    zoomDelta: block.zoomDelta,
    bounds,
    darkMode: block.darkMode === true,
    types: {},
    markers: [],
    shapes: [],
  }

  const unread = Object.keys(block).filter((k) => !DRAWN.includes(k))
  if (images.length > 1) unread.push(`${images.length - 1} more image(s) — layers`)
  const vault = readData(ctx.argv.directory)
  if (vault.problem) throw new Problem(vault.problem)
  const links = []
  if (vault.missing) {
    notes.push(`${id}: no markers — the vault has no ${DATA}, where the Obsidian plugin keeps them`)
  } else {
    config.types = markerTypes(vault.data)
    const entry = (Array.isArray(vault.data.mapMarkers) ? vault.data.mapMarkers : []).find((m) => m?.id === id)
    if (!entry) notes.push(`${id}: no markers — ${DATA} has no map of that id`)
    for (const m of Array.isArray(entry?.markers) ? entry.markers : []) {
      const loc = Array.isArray(m?.loc) ? m.loc.map(Number) : []
      if (loc.length < 2 || !loc.slice(0, 2).every(Number.isFinite)) {
        notes.push(`${id}: a marker without a place (${JSON.stringify(m?.loc)}) is not drawn`)
        continue
      }
      const label = String(m.description || m.link || "")
      const marker = { lat: loc[0], lng: loc[1], type: config.types[m.type] ? m.type : "default", label, link: -1 }
      if (m.link && m.command) {
        notes.push(`${id}: the marker ${label} runs an Obsidian command, which the site cannot — it shows its text`)
      } else if (m.link) {
        const raw = String(m.link)
        let href = null
        if (isWeb(raw)) {
          href = raw
        } else {
          const [name, anchor] = raw.split("#")
          let file = null
          let why = `${raw}, which the vault does not have`
          try {
            file = findFile(ctx.allFiles, name.replace(/\.md$/i, ""))
          } catch (e) {
            if (!(e instanceof Problem)) throw e
            why = e.message
          }
          if (file) href = encodeURI(file.replace(/\.md$/i, "")) + (anchor ? "#" + encodeURIComponent(anchor) : "")
          else notes.push(`${id}: the marker ${label} links ${why} — it shows its text`)
        }
        if (href) {
          marker.link = links.length
          links.push(el("a", { href, dataNoPopover: "true" }, [text(label || raw)]))
        }
      }
      if (m.type && !config.types[m.type]) notes.push(`${id}: the marker type ${m.type} is not in ${DATA} — drawn as the default`)
      config.markers.push(marker)
    }
    for (const s of Array.isArray(entry?.shapes) ? entry.shapes : []) {
      const points = (Array.isArray(s?.vertices) ? s.vertices : []).map((v) => [Number(v?.lat), Number(v?.lng)])
      if (points.length < 2 || !points.every((p) => p.every(Number.isFinite))) continue
      const kind = s.type === "polygon" || s.type === "rectangle" ? "polygon" : "polyline"
      if (kind === "polyline" && s.type && s.type !== "polyline") notes.push(`${id}: a ${s.type} is drawn as a line`)
      config.shapes.push({ kind, color: String(s.color || "#3388ff"), points })
    }
    if (Array.isArray(entry?.overlays) && entry.overlays.length) unread.push(`${entry.overlays.length} overlay(s)`)
  }
  if (unread.length) notes.push(`${id}: the site does not draw ${unread.join(", ")}`)

  const name = path.posix.basename(image)
  return node({ className: ["leaflet-map"], dataLeafletConfig: JSON.stringify(config) }, [
    el("div", { className: ["leaflet-map-canvas"], style: `height: ${config.height}; width: ${config.width}` }),
    // A path from the vault's root, which Quartz's link pass turns into the image's address from this page.
    el("img", { className: ["leaflet-map-image"], src: encodeURI(image), alt: name }),
    el("div", { className: ["leaflet-map-links"] }, links),
  ])
}

/** Replaces every `leaflet` code block below `parent`, wherever it stands — in a list, a quote, a callout. */
function replaceBlocks(parent, replace) {
  if (!Array.isArray(parent.children)) return
  parent.children.forEach((child, i) => {
    if (child.type === "code" && typeof child.lang === "string" && child.lang.toLowerCase() === "leaflet") {
      parent.children[i] = replace(child)
    } else {
      replaceBlocks(child, replace)
    }
  })
}

export default function Leaflet() {
  return {
    name: "Leaflet",
    markdownPlugins(ctx) {
      return [
        () => (tree, file) => {
          const note = String(file.data.relativePath ?? file.path ?? "")
          replaceBlocks(tree, (code) => {
            const notes = []
            try {
              return mapNode(ctx, code, note, notes)
            } catch (e) {
              if (!(e instanceof Problem)) throw e
              notes.length = 0
              console.log(`leaflet: ${note}: ${e.message}`)
              return problemNode(e.message)
            } finally {
              for (const n of notes) console.log(`leaflet: ${note}: ${n}`)
            }
          })
        },
      ]
    },
    externalResources() {
      return {
        css: [{ content: STYLE, inline: true }],
        js: [{ script: LOADER, loadTime: "afterDOMReady", contentType: "inline", moduleType: "module" }],
        assets: [{ from: ASSETS, to: "leaflet" }],
      }
    },
  }
}
