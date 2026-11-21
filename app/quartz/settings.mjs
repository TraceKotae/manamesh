// app/quartz/settings.mjs — the publish's settings step for Quartz v5 (app/quartz/README.md, "Settings").
//
//   node settings.mjs <tree> --base-url <host/slug> [--title <title>]
//   node settings.mjs <tree> --no-analytics          (installed as `quartz-no-analytics <tree>`)
//
// Edits <tree>/quartz.config.yaml in place with Quartz's own `yaml` package, as a document, so the
// file's comments survive. The publish lays the repo's settings (or upstream's defaults, for a repo
// that ships none) over the tree first; this step then changes only what the estate owns:
//   * the site's address (`baseUrl`), and the title when the repo ships no settings;
//   * fonts served by the site itself: the theme's `fontOrigin` and that of Quartz's built-in fonts
//     (`configuration.fonts`) set to `local`, and a refusal when the settings name a font family the
//     image does not carry (the families are passed in QUARTZ_SITE_FONTS by the publish — site-libs.nix);
//   * analytics off whatever the settings say (Daniel, 2026-10-02: "lets do it in settings - v5
//     proof") — the job of `quartz-no-analytics`, the name the v4 image's tool has too.
// Exit 0 = written; 2 = refused, with nothing written: no settings file, settings that do not
// parse as a YAML map with a `configuration` map, an argument this step does not take, a
// `configuration.fonts` that is neither a map nor true or false, or a font the site cannot serve.
import fs from "node:fs"
import path from "node:path"
import { createRequire } from "node:module"

const argv = process.argv.slice(2)
const name = argv.includes("--no-analytics") ? "quartz-no-analytics" : "quartz-settings"
function refuse(msg) {
  console.error(`${name}: ${msg} — nothing written`)
  process.exit(2)
}

if (argv.length < 2 && name === "quartz-settings") refuse("usage: quartz-settings <tree> --base-url <host/slug> [--title <title>]")
const tree = argv[0]
if (!tree || tree.startsWith("--")) refuse(`usage: ${name} <tree> …`)
const opts = { baseUrl: null, title: null, noAnalytics: false }
for (let i = 1; i < argv.length; i++) {
  const a = argv[i]
  if (a === "--no-analytics") opts.noAnalytics = true
  else if (a === "--base-url" && argv[i + 1]) opts.baseUrl = argv[++i]
  else if (a === "--title" && argv[i + 1] !== undefined) opts.title = argv[++i]
  else refuse(`an argument this step does not take: ${a}`)
}

const file = path.join(tree, "quartz.config.yaml")
if (!fs.existsSync(file)) refuse(`${file} is missing`)
const YAML = createRequire(path.join(path.resolve(tree), "package.json"))("yaml")
const doc = YAML.parseDocument(fs.readFileSync(file, "utf8"))
if (doc.errors.length) refuse(`${file} does not parse: ${doc.errors[0].message.split("\n")[0]}`)
if (!YAML.isMap(doc.contents) || !YAML.isMap(doc.get("configuration")))
  refuse(`${file} has no \`configuration\` map`)

if (opts.noAnalytics) {
  doc.setIn(["configuration", "analytics"], null)
  fs.writeFileSync(file, doc.toString())
  console.log(`quartz-no-analytics: analytics switched off in ${file}`)
  process.exit(0)
}

if (!opts.baseUrl || !/^[a-z0-9.-]+\/[a-z0-9-]+$/.test(opts.baseUrl))
  refuse(`--base-url wants <host>/<slug>, got ${JSON.stringify(opts.baseUrl)}`)
doc.setIn(["configuration", "baseUrl"], opts.baseUrl)
if (opts.title !== null) doc.setIn(["configuration", "pageTitle"], opts.title)

// Fonts: the site serves its own. Two switches default to Google Fonts: the theme's `fontOrigin`, which
// Quartz's <Head> reads, and that of Quartz's built-in fonts, `configuration.fonts` — the fonts plugin
// until Quartz's head of 2026-11-21, whose entry Quartz now warns about, and the publish refuses. Their
// "selfHosted" downloads from Google at build time; `local` loads nothing, and the site's own @font-face
// rules (custom.scss) supply the files. Quartz reads `fonts: true`, an empty `fonts:` and none at all as
// the built-in on with its defaults, so each becomes a map that says `local`; `fonts: false` turns it off,
// which loads nothing either, and is left. Anything else Quartz reads as its defaults too — refused.
doc.setIn(["configuration", "theme", "fontOrigin"], "local")
const carried = (process.env.QUARTZ_SITE_FONTS || "").split(",").map((s) => s.trim()).filter(Boolean)
const family = (spec) => (spec && typeof spec === "object" ? spec.name : spec)
const named = []
const typography = doc.getIn(["configuration", "theme", "typography"])
if (YAML.isMap(typography)) for (const pair of typography.items) named.push(family(YAML.isNode(pair.value) ? pair.value.toJSON() : pair.value))
const fonts = doc.getIn(["configuration", "fonts"])
if (fonts === undefined || fonts === null || fonts === true) {
  doc.setIn(["configuration", "fonts"], doc.createNode({ fontOrigin: "local" }))
} else if (YAML.isMap(fonts)) {
  fonts.set("fontOrigin", "local")
  const o = fonts.toJSON()
  for (const role of ["title", "header", "body", "code", "interface", "h1", "h2", "h3", "h4", "h5", "h6"]) if (o[role]) named.push(family(o[role]))
} else if (fonts !== false) {
  refuse(`\`configuration.fonts\` is ${JSON.stringify(YAML.isNode(fonts) ? fonts.toJSON() : fonts)} — Quartz takes a map, true or false there, and reads anything else as its defaults, which load fonts from Google`)
}
const missing = [...new Set(named.filter(Boolean))].filter((f) => !carried.includes(f))
if (carried.length === 0) refuse("QUARTZ_SITE_FONTS is empty — the fonts the image carries are unknown")
if (missing.length) refuse(`the settings name font(s) the site cannot serve: ${missing.join(", ")} (the image carries: ${carried.join(", ")})`)

fs.writeFileSync(file, doc.toString())
console.log(`quartz-settings: ${file} — baseUrl ${opts.baseUrl}${opts.title !== null ? `, title ${JSON.stringify(opts.title)}` : ""}, fonts from the site (${carried.join(", ")})`)
