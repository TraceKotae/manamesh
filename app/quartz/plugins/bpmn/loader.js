// app/quartz/plugins/bpmn/loader.js — runs in the reader's browser on every page of a site that turns
// the BPMN plugin on (index.js), and loads the viewer — from the site itself, at static/plugins/bpmn/ —
// only where a page has a diagram. Quartz fires "nav" on every page load, with the single-page router
// or without it, after this module has run; `window.quartzStaticUrl` is the site's static/ address,
// whatever sub-path the site is served under.
let viewer // the viewer module, imported once per page load

function stylesheet(href) {
  if ([...document.querySelectorAll('link[rel="stylesheet"]')].some((l) => l.href === href)) return
  const link = document.createElement("link")
  link.rel = "stylesheet"
  link.href = href
  document.head.appendChild(link)
}

// As Obsidian does when a diagram cannot be drawn: the reason, in place of the canvas.
function problem(block, reason) {
  block.dataset.bpmnState = "failed"
  const p = document.createElement("p")
  p.className = "bpmn-problem"
  p.textContent = `BPMN diagram ${block.dataset.bpmnName ?? ""}: ${reason}`
  const canvas = block.querySelector(".bpmn-canvas")
  if (canvas) canvas.replaceWith(p)
  else block.prepend(p)
}

function xmlOf(block) {
  const bytes = Uint8Array.from(atob(block.dataset.bpmnXml), (c) => c.charCodeAt(0))
  return new TextDecoder().decode(bytes)
}

function button(label, title, action) {
  const b = document.createElement("button")
  b.type = "button"
  b.textContent = label
  b.title = title
  b.setAttribute("aria-label", title)
  b.addEventListener("click", action)
  return b
}

async function draw() {
  const blocks = [...document.querySelectorAll(".bpmn-diagram[data-bpmn-xml]:not([data-bpmn-state])")]
  if (blocks.length === 0) return
  for (const b of blocks) b.dataset.bpmnState = "drawing"
  const base = window.quartzStaticUrl
  if (!base) {
    for (const b of blocks) problem(b, "the page does not say where the site's files are")
    return
  }
  for (const css of ["diagram-js.css", "bpmn-js.css"]) stylesheet(new URL(`plugins/bpmn/${css}`, base).href)
  let mod
  try {
    viewer ??= import(new URL("plugins/bpmn/bpmn-viewer.js", base).href)
    mod = await viewer
  } catch (e) {
    viewer = undefined
    for (const b of blocks) problem(b, `the viewer did not load (${e.message})`)
    return
  }
  for (const block of blocks) {
    const panzoom = block.dataset.bpmnPanzoom !== "false"
    const Viewer = panzoom ? mod.NavigatedViewer : mod.Viewer
    const bpmn = new Viewer({ container: block.querySelector(".bpmn-canvas") })
    window.addCleanup?.(() => bpmn.destroy())
    try {
      await bpmn.importXML(xmlOf(block))
    } catch (e) {
      bpmn.destroy()
      const warnings = Array.isArray(e.warnings) ? e.warnings.map(String) : []
      problem(block, [...warnings, e.message ?? String(e)].join(" "))
      continue
    }
    const canvas = bpmn.get("canvas")
    const fit = () => canvas.zoom("fit-viewport")
    if (block.dataset.bpmnZoom !== undefined) {
      canvas.zoom(Number(block.dataset.bpmnZoom), { x: Number(block.dataset.bpmnX), y: Number(block.dataset.bpmnY) })
    } else {
      fit()
    }
    if (panzoom && block.dataset.bpmnShowzoom !== "false") {
      const zoomScroll = bpmn.get("zoomScroll")
      block.querySelector(".bpmn-bar")?.prepend(
        button("Fit", "Fit the diagram in", fit),
        button("-", "Zoom out", () => zoomScroll.stepZoom(-0.5)),
        button("+", "Zoom in", () => zoomScroll.stepZoom(0.5)),
      )
    }
    block.dataset.bpmnState = "drawn"
  }
}

document.addEventListener("nav", () => void draw())
document.addEventListener("render", () => void draw())
