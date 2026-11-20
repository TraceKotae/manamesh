// app/quartz/plugins/link-text/index.js — a link written with a folder and no text of its own is shown by
// its note's name: [[NPC/Mad Maggie]] reads "Mad Maggie" ([[quartz-v5-campaign-sites]]; app/quartz/README.md,
// "Link text"). Daniel, 2026-11-20, to this plugin until Quartz fixes it: "as recommended".
//
// Quartz shortens such a link itself — `prettyLinks` (configuration.links, on by default), which cuts a
// link's text to its last part — but only a link it does not count as having a text of its own, and it
// counts every link whose text differs from its href. By then the href is percent-encoded, so a space or a
// non-ASCII letter in the name makes the two differ, and the link keeps its folder
// (quartz/plugins/builtins/links.ts). Reported, with the fix this plugin does meanwhile, as
// jackyzha0/quartz#2643: a link whose text is its href decoded has no text of its own.
//
// It runs on the HTML just before Quartz's links built-in (its order, 55, below the built-in's 60), and
// makes the cut prettyLinks would make, with prettyLinks' own function: a link whose only child is its
// href decoded gets that text's last part (path.posix.basename). Quartz then counts it as a link with a
// text of its own ("alias" among its classes), which nothing a reader sees depends on. Left as they are: a
// link with its own text, one Quartz already shortens (its text equals its href), one to a heading on the
// page (`#…`), and one to another site.
//
// When #2643's fix is on Quartz's v5 branch and the press has moved Quartz, the links this plugin would
// change are already shortened: it changes nothing more, and goes ([[quartz-v5-upstream-reports]]).
import path from "node:path"

// As Quartz's links built-in decides: a URL with a scheme (`x:y`, not `../x:y`), or an href that does not
// decode, names no page of the site.
const external = (href) => /^[a-z][a-z0-9+.-]*:/i.test(href) || href.startsWith("//")

function decoded(href) {
  try {
    return decodeURI(href)
  } catch {
    return null
  }
}

/** The links below `node` that need it, given their note's name; returns how many. */
export function showNames(node) {
  let changed = 0
  const walk = (n) => {
    if (n.type === "element" && n.tagName === "a" && typeof n.properties?.href === "string"
        && n.children?.length === 1 && n.children[0].type === "text") {
      const href = n.properties.href
      const value = n.children[0].value
      if (value !== href && !value.startsWith("#") && !href.startsWith("#") && !external(href) && value === decoded(href)) {
        const name = path.posix.basename(value)
        if (name && name !== value) {
          n.children[0].value = name
          changed++
        }
      }
    }
    for (const c of n.children ?? []) walk(c)
  }
  walk(node)
  return changed
}

export default function LinkText() {
  return {
    name: "LinkText",
    htmlPlugins() {
      return [() => (tree) => void showNames(tree)]
    },
  }
}
