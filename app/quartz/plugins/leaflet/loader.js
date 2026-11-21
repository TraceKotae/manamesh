// app/quartz/plugins/leaflet/loader.js — runs in the reader's browser on every page of a site that turns
// the map plugin on (index.js), and loads Leaflet and Font Awesome — from the site itself, at
// static/plugins/leaflet/ — only where a page has a map. Quartz fires "nav" on every page load, with the
// single-page router or without it, after this module has run; `window.quartzStaticUrl` is the site's
// static/ address, whatever sub-path the site is served under.
//
// The drawing is the v4 plugin's (the avernus repo's quartz-plugins/leaflet.ts): the image laid out as
// Obsidian's Leaflet plugin lays it out — unprojected at one below the highest zoom — the box as tall as
// the image's shape makes it, each marker its type's Font Awesome icon in its colour, a marker's note in
// its popup, and the lines.
let leaflet // Leaflet's script and the two stylesheets, loaded once per page load

function stylesheet(href) {
  const have = [...document.querySelectorAll('link[rel="stylesheet"]')].find((l) => l.href === href)
  if (have?.sheet) return Promise.resolve()
  return new Promise((resolve, reject) => {
    const link = have ?? document.createElement("link")
    link.addEventListener("load", resolve)
    link.addEventListener("error", () => reject(new Error(`${href} did not load`)))
    if (!have) {
      link.rel = "stylesheet"
      link.href = href
      document.head.appendChild(link)
    }
  })
}

function script(src) {
  return new Promise((resolve, reject) => {
    const s = document.createElement("script")
    s.src = src
    s.onload = resolve
    s.onerror = () => reject(new Error(`${src} did not load`))
    document.head.appendChild(s)
  })
}

// As the plugin does at build time: the reason, in place of the map.
function problem(block, reason) {
  block.dataset.leafletState = "failed"
  const p = document.createElement("p")
  p.className = "leaflet-problem"
  p.textContent = `Map: ${reason}`
  const canvas = block.querySelector(".leaflet-map-canvas")
  if (canvas) canvas.replaceWith(p)
  else block.prepend(p)
}

function icon(L, type) {
  const box = document.createElement("div")
  box.style.color = type.color
  const i = document.createElement("i")
  i.className = `fas fa-${type.icon}`
  box.appendChild(i)
  return L.divIcon({ className: "leaflet-fa-marker", html: box.outerHTML, iconSize: [28, 28], iconAnchor: [14, 28], popupAnchor: [0, -28] })
}

function drawOne(L, block) {
  let config
  try {
    config = JSON.parse(block.dataset.leafletConfig)
  } catch (e) {
    problem(block, `its settings are unreadable (${e.message})`)
    return
  }
  const target = block.querySelector(".leaflet-map-canvas")
  const source = block.querySelector("img.leaflet-map-image")
  if (!target || !source) {
    problem(block, "the page lacks the map's parts")
    return
  }
  const links = [...block.querySelectorAll(".leaflet-map-links > a")]
  const maxZoom = config.maxZoom ?? 5
  const map = L.map(target, {
    crs: L.CRS.Simple,
    minZoom: config.minZoom ?? -3,
    maxZoom,
    zoomDelta: config.zoomDelta ?? 0.5,
    zoomSnap: config.zoomDelta ?? 0.5,
  })
  window.addCleanup?.(() => map.remove())
  if (config.darkMode) target.style.filter = "invert(1) hue-rotate(180deg)"

  const img = new Image()
  img.onload = () => {
    const w = img.naturalWidth
    const h = img.naturalHeight
    // Obsidian's Leaflet plugin unprojects the image at one below the highest zoom: the markers it saved
    // in data.json are in that frame.
    const bounds = config.bounds
      ? L.latLngBounds(config.bounds)
      : L.latLngBounds(map.unproject([0, h], maxZoom - 1), map.unproject([w, 0], maxZoom - 1))
    target.style.height = Math.round(target.clientWidth / (w / h)) + "px"
    map.invalidateSize()
    L.imageOverlay(img.src, bounds).addTo(map)
    map.fitBounds(bounds)
    if (config.defaultZoom != null) map.setZoom(config.defaultZoom)
    for (const m of config.markers ?? []) {
      const type = config.types?.[m.type] ?? config.types?.default ?? { icon: "map-marker", color: "#dddddd" }
      const marker = L.marker([m.lat, m.lng], { icon: icon(L, type), title: m.label || undefined }).addTo(map)
      const link = m.link >= 0 ? links[m.link] : undefined
      if (link) marker.bindPopup(() => link.cloneNode(true))
      else if (m.label) marker.bindPopup(document.createTextNode(m.label))
    }
    for (const s of config.shapes ?? []) {
      const draw = s.kind === "polygon" ? L.polygon : L.polyline
      draw(s.points, { color: s.color, weight: 3, opacity: 0.8 }).addTo(map)
    }
    // Whether the markers' icons have their font: an icon without it is an empty box, and nothing else on
    // the page would say so. The family is read from the icon itself, so it holds for any Font Awesome.
    // Missing says why: no face of that family and weight, or the error its load ended in.
    const glyph = target.querySelector(".leaflet-fa-marker i")
    const icons = glyph
      ? document.fonts.load(`${getComputedStyle(glyph).fontWeight} 24px ${getComputedStyle(glyph).fontFamily}`)
          .then((f) => (f.length > 0 ? "loaded" : "missing: no face"), (e) => `missing: ${e?.name ?? e}`)
      : Promise.resolve("none")
    icons.then((state) => {
      block.dataset.leafletIcons = state
      block.dataset.leafletState = "drawn"
    })
  }
  img.onerror = () => problem(block, `its image did not load (${source.getAttribute("src")})`)
  img.src = source.src
}

async function draw() {
  const blocks = [...document.querySelectorAll(".leaflet-map[data-leaflet-config]:not([data-leaflet-state])")]
  if (blocks.length === 0) return
  for (const b of blocks) b.dataset.leafletState = "drawing"
  const base = window.quartzStaticUrl
  if (!base) {
    for (const b of blocks) problem(b, "the page does not say where the site's files are")
    return
  }
  try {
    leaflet ??= Promise.all([
      stylesheet(new URL("plugins/leaflet/leaflet/leaflet.css", base).href),
      stylesheet(new URL("plugins/leaflet/fontawesome/css/all.min.css", base).href),
      window.L ? Promise.resolve() : script(new URL("plugins/leaflet/leaflet/leaflet.js", base).href),
    ])
    await leaflet
    if (!window.L) throw new Error("it defined no L")
  } catch (e) {
    leaflet = undefined
    for (const b of blocks) problem(b, `Leaflet did not load (${e.message})`)
    return
  }
  for (const block of blocks) {
    try {
      drawOne(window.L, block)
    } catch (e) {
      problem(block, e.message ?? String(e))
    }
  }
}

document.addEventListener("nav", () => void draw())
document.addEventListener("render", () => void draw())
