// app/quartz/folder-redirects.mjs — `folder-redirects <built site> </slug>`: an old folder address opens
// its folder page ([[quartz-v5-campaign-sites]]; app/quartz/README.md, "Addresses"). Daniel, 2026-11-20,
// to a redirect page in every old folder, on every v5 site: "as recommended".
//
// Quartz v5 writes every address in lowercase, and where a page's old address had a capital its
// alias-redirects plugin writes a redirect page at the old one (`NPC/Mad-Maggie.html`) — for a page, never
// for a folder. So the old folder (`NPC/`, which those redirect pages make) has no index, and the sites'
// nginx answers it 403 (measured 2026-11-20 on vault.manamesh.org/buddy/Briefing/). This writes one: in each
// folder of the built site that has no index.html and whose address in Quartz's form is a folder with a
// page, a redirect page to that page, of the shape alias-redirects writes. Quartz's form of an old folder's
// name is that name in NFC, without <>:"|* and in lowercase: alias-redirects made it with every other
// change of Quartz's own (`slugifyPath` in @quartz-community/utils) but those. The address is
// root-relative with the site's sub-path, as the publish's library addresses are, so it holds however the
// folder was asked for.
//
// Exit 0 and a line saying how many it wrote; 2 when it could not run.
import fs from "node:fs"
import path from "node:path"

const [site, prefix, ...rest] = process.argv.slice(2)
if (!site || rest.length || !/^\/[a-z0-9][a-z0-9-]*$/.test(prefix ?? "")) {
  console.error("usage: folder-redirects <built site> </slug>")
  process.exit(2)
}
if (!fs.existsSync(site) || !fs.statSync(site).isDirectory()) {
  console.error(`folder-redirects: ${site} is not a directory — nothing read`)
  process.exit(2)
}

const quartzForm = (rel) => rel.split("/").map((s) => s.normalize("NFC").replace(/[<>:"|*]/g, "").toLowerCase()).join("/")
const escape = (s) => s.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;")
// alias-redirects' own page (its redirectHtml), so an old folder answers as an old page does.
const page = (title, url) => `<!DOCTYPE html>
<html lang="en-us">
<head>
<title>${escape(title)}</title>
<link rel="canonical" href="${escape(url)}">
<meta name="robots" content="noindex">
<meta charset="utf-8">
<meta http-equiv="refresh" content="0; url=${escape(url)}">
</head>
</html>
`

let wrote = 0
function walk(rel) {
  for (const e of fs.readdirSync(path.join(site, rel), { withFileTypes: true })) {
    if (!e.isDirectory()) continue
    const sub = rel ? `${rel}/${e.name}` : e.name
    if (sub === "static") continue
    walk(sub)
    const index = path.join(site, sub, "index.html")
    if (fs.existsSync(index)) continue
    const target = quartzForm(sub)
    if (target === sub || !fs.existsSync(path.join(site, target, "index.html"))) continue
    fs.writeFileSync(index, page(target, `${prefix}/${target.split("/").map(encodeURIComponent).join("/")}/`))
    wrote++
  }
}
walk("")
console.log(`folder-redirects: ${wrote} old folder address(es) given a redirect page to the folder's page`)
