// app/quartz/plugins/bpmn/index.js — BPMN diagrams on a Quartz v5 site ([[bpmn-on-the-sites]]): the
// `bpmn` block of Obsidian's BPMN plugin (joleaf's `bpmn-plugin`), drawn in the reader's browser by the
// viewer the site itself serves. The front door is app/quartz/README.md, "BPMN diagrams".
//
// A note shows a diagram — a BPMN 2.0 file in the vault — with the plugin's block:
//
//     ```bpmn
//     url: [[my-process.bpmn]]
//     ```
//
// Here, at build time, the block becomes a container that carries the file's XML (base64: one token
// no later step can match or alter) and a link to the file; loader.js draws it in the browser with
// the viewer in ./viewer/ (app/quartz/bpmn-js/), which Quartz copies into the site at
// static/plugins/bpmn/ — so nothing on the page comes from anybody but the site.
//
// The block's keys are the Obsidian plugin's own, read in its 8.0.0 (BPMN_BLOCK_PARAMETERS,
// readParameters and renderBPMNBlock in its main.js), each meaning here what it means there:
//   url              required: a [[link]], resolved from the vault's root as Obsidian resolves one
//                    (getFirstLinkpathDest(link, "")); ./path from the note's folder; else a path
//                    from the vault's root
//   height           the canvas's height in px (400)
//   opendiagram      a link to the file under the canvas (true)
//   showzoom         zoom buttons (true) — only where the canvas pans and zooms
//   enablepanzoom    the canvas pans and zooms (true); false draws it fixed
//   zoom, x, y       a fixed zoom instead of fitting the diagram in; x and y are multiplied by 10
//   forcewhitebackground   read and allowed either way: the site's canvas is always white, because
//                    bpmn-js's licence keeps the bpmn.io mark in its corner visible
// A key the plugin does not know, a value of the wrong kind, a link that finds no file or two, is
// shown on the page in place of the diagram — as Obsidian shows its own — and the site still
// publishes (Daniel, 2026-11-14: "3. a"); the publish job's log names each, on a line that begins
// "bpmn:". A lone ![[x.bpmn]] embed is not drawn: the block is the one form ("4. a").
import fs from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import YAML from "yaml"

const here = path.dirname(fileURLToPath(import.meta.url))
const KEYS = ["url", "height", "opendiagram", "showzoom", "enablepanzoom", "zoom", "x", "y", "forcewhitebackground"]
const FLAGS = ["opendiagram", "showzoom", "enablepanzoom", "forcewhitebackground"]
const NUMBERS = ["height", "zoom", "x", "y"]
const DEFAULT_HEIGHT = 400 // the Obsidian plugin's default

// What the page and the browser need, read once: a file missing here is a plugin that cannot work, so
// it fails to load — which Quartz reports with its ✗ and the publish refuses (app/quartz/publish.sh).
const VIEWER = path.join(here, "viewer")
for (const f of ["bpmn-viewer.js", "bpmn-js.css", "diagram-js.css", "LICENSE"]) {
  if (!fs.existsSync(path.join(VIEWER, f))) {
    throw new Error(`the BPMN viewer is not beside the plugin: ${path.join(VIEWER, f)} is missing`)
  }
}
const LOADER = fs.readFileSync(path.join(here, "loader.js"), "utf8")
const STYLE = fs.readFileSync(path.join(here, "bpmn.css"), "utf8")

class Problem extends Error {}

/** The block's settings, as the Obsidian plugin reads them — YAML, a bare [[link]] quoted first —
 * and held to the keys and kinds it knows. */
function readBlock(src) {
  if (src.includes("[[") && !src.includes('"[[')) src = src.replace("[[", '"[[').replace("]]", ']]"')
  let block
  try {
    block = YAML.parse(src)
  } catch (e) {
    throw new Problem(`its settings are not YAML (${String(e.message).split("\n")[0]})`)
  }
  if (block === null || typeof block !== "object" || Array.isArray(block)) {
    throw new Problem("its settings are not a list of keys and values")
  }
  const unknown = Object.keys(block).filter((k) => !KEYS.includes(k))
  if (unknown.length) throw new Problem(`a setting the site does not know: ${unknown.join(", ")}`)
  for (const k of FLAGS) {
    if (k in block && typeof block[k] !== "boolean") {
      throw new Problem(`${k} is true or false, not ${JSON.stringify(block[k])}`)
    }
  }
  for (const k of NUMBERS) {
    if (!(k in block)) continue
    const v = block[k]
    const n = typeof v === "number" ? v : typeof v === "string" && v.trim() !== "" ? Number(v) : NaN
    if (!Number.isFinite(n)) throw new Problem(`${k} is a number, not ${JSON.stringify(v)}`)
    block[k] = n
  }
  if ("height" in block && block.height <= 0) throw new Problem(`height is more than 0, not ${block.height}`)
  if (typeof block.url !== "string" || block.url.trim() === "") throw new Problem("it names no file (url:)")
  block.url = block.url.trim()
  return block
}

/** The vault file a block's url names. A [[link]] by Obsidian's own rule as measured for obsidianai
 * (app/obsidianai/src/note_links.py, `Notes.candidates`), asked from the vault's root as the plugin
 * asks: a name in any case, a non-note with its extension; a path from the root that names a file is
 * that file; else every file whose path ends in the link, the shortest path first — two of one length
 * only a running Obsidian tells apart, so the site names both instead of guessing. */
function findDiagram(files, url, note) {
  let found
  if (url.startsWith("[[") && url.endsWith("]]")) {
    const link = url.slice(2, -2).replace(/^\/+/, "")
    const lower = link.toLowerCase()
    const name = lower.split("/").at(-1)
    const named = files.filter((f) => {
      const base = f.split("/").at(-1).toLowerCase()
      return base === name || base === name + ".md"
    })
    const exact = named.find((f) => [lower, lower + ".md"].includes(f.toLowerCase()))
    if (exact) {
      found = exact
    } else {
      const ending = named
        .filter((f) => f.toLowerCase().endsWith(lower) || f.toLowerCase().endsWith(lower + ".md"))
        .sort((a, b) => a.length - b.length || a.localeCompare(b))
      if (ending.length === 0) throw new Problem(`no file in the vault is called ${link}`)
      if (ending.length > 1 && ending[0].length === ending[1].length) {
        throw new Problem(`${link} fits more than one file (${ending.filter((f) => f.length === ending[0].length).join(", ")}) — write its path`)
      }
      found = ending[0]
    }
  } else {
    const dir = path.posix.dirname(note)
    const wanted = path.posix.normalize(url.startsWith("./") ? path.posix.join(dir === "." ? "" : dir, url.slice(2)) : url.replace(/^\/+/, ""))
    found = files.find((f) => f === wanted)
    if (!found) throw new Problem(`no file in the vault at ${wanted}`)
  }
  if (!found.toLowerCase().endsWith(".bpmn")) throw new Problem(`${url} names ${found}, which is not a .bpmn file`)
  return found
}

const text = (value) => ({ type: "text", value })
const el = (tagName, properties, children = []) => ({ type: "element", tagName, properties, children })
// A node remark-rehype turns into the element its data names (mdast-util-to-hast's hName, hProperties,
// hChildren), so the container needs no raw HTML and no later step to parse it.
const node = (properties, children) => ({ type: "bpmnDiagram", data: { hName: "div", hProperties: properties, hChildren: children } })

function problemNode(problem) {
  return node({ className: ["bpmn-diagram", "bpmn-unread"] }, [el("p", { className: ["bpmn-problem"] }, [text(`BPMN diagram: ${problem}`)])])
}

function diagramNode(ctx, code, note) {
  const block = readBlock(code.value ?? "")
  const fp = findDiagram(ctx.allFiles, block.url, note)
  let xml
  try {
    xml = fs.readFileSync(path.join(ctx.argv.directory, fp))
  } catch (e) {
    throw new Problem(`${fp} could not be read (${e.code ?? e.message})`)
  }
  const name = path.posix.basename(fp)
  const props = { className: ["bpmn-diagram"], dataBpmnName: name, dataBpmnXml: xml.toString("base64") }
  if ("zoom" in block) {
    props.dataBpmnZoom = String(block.zoom)
    props.dataBpmnX = String((block.x ?? 0) * 10)
    props.dataBpmnY = String((block.y ?? 0) * 10)
  }
  if (block.enablepanzoom === false) props.dataBpmnPanzoom = "false"
  if (block.showzoom === false) props.dataBpmnShowzoom = "false"
  const bar = []
  if (block.opendiagram !== false) {
    // A path from the vault's root, which Quartz's own link pass resolves to the file's address from
    // this page as it does every link (quartz/plugins/builtins/links.ts). No hover preview: the site
    // serves a .bpmn as a download, and a preview of one is an empty box.
    bar.push(el("a", { href: encodeURI(fp), className: ["bpmn-open"], dataNoPopover: "true" }, [text(name)]))
  }
  return node(props, [
    el("div", { className: ["bpmn-canvas"], style: `height: ${block.height ?? DEFAULT_HEIGHT}px` }),
    el("div", { className: ["bpmn-bar"] }, bar),
  ])
}

/** Replaces every `bpmn` code block below `parent`, wherever it stands — in a list, a quote, a callout. */
function replaceBlocks(parent, replace) {
  if (!Array.isArray(parent.children)) return
  parent.children.forEach((child, i) => {
    if (child.type === "code" && typeof child.lang === "string" && child.lang.toLowerCase() === "bpmn") {
      parent.children[i] = replace(child)
    } else {
      replaceBlocks(child, replace)
    }
  })
}

export default function Bpmn() {
  return {
    name: "Bpmn",
    markdownPlugins(ctx) {
      return [
        () => (tree, file) => {
          const note = String(file.data.relativePath ?? file.path ?? "")
          replaceBlocks(tree, (code) => {
            try {
              return diagramNode(ctx, code, note)
            } catch (e) {
              if (!(e instanceof Problem)) throw e
              console.log(`bpmn: ${note}: ${e.message}`)
              return problemNode(e.message)
            }
          })
        },
      ]
    },
    externalResources() {
      return {
        css: [{ content: STYLE, inline: true }],
        js: [{ script: LOADER, loadTime: "afterDOMReady", contentType: "inline", moduleType: "module" }],
        assets: [{ from: VIEWER, to: "bpmn" }],
      }
    },
  }
}
