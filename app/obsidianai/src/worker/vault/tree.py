"""The construction tree: a vault's outline of forks and candidates, drawn by the worker.

A profile that names `construction_tree` (research_de only — Daniel, 2026-09-25) keeps an
outline note whose drawing is never written by hand: after the vault is synced and again
before every commit, the worker redraws the block between TREE_BEGIN and TREE_END from
the outline under it — a Mermaid flowchart for GitLab, Obsidian and the site, and a text
tree for everywhere Mermaid does not render (a plain snapshot, the agent's context). The
block is rebuilt from scratch each time, so anything written inside it is replaced.

The outline's grammar (the vault's CLAUDE.md is its home for the agent):
  - Fork: <question>? — open | closed → [[decision]]      [ · analysis: [[note]] ]
    - <option>                                            (a plain line under a fork)
  - <candidate> — unexamined | active → [[case-<slug>]] | parked → [[case-<slug>]]
                | declined → [[decision]]

The drawing never refuses: a line it cannot read, a link that leads nowhere, a declined
case still in cases/, a case folder no node names, a decision that quotes no words of
Daniel's — each is drawn where it sits, as a ⚠ line, so the agent that reads the file and
Daniel who looks at it both see it. Only a missing file or missing markers stop a redraw,
and those come back as a reason for the reply to carry.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

TREE_BEGIN = "<!-- tree:begin -->"
TREE_END = "<!-- tree:end -->"
BLOCK_NOTE = (
    "<!-- Drawn from the outline below by the obsidianai worker after every run; "
    "anything written between the tree markers is replaced. -->"
)

_FORK = re.compile(
    r"^Fork:\s*(?P<label>.+?\?)\s+—\s+(?P<state>open|closed)"
    r"(?:\s+→\s+\[\[(?P<link>[^\]]+)\]\])?(?P<rest>(?:\s+·\s+.*)?)$"
)
_CANDIDATE = re.compile(
    r"^(?P<label>.+?)\s+—\s+(?P<state>unexamined|active|parked|declined)"
    r"(?:\s+→\s+\[\[(?P<link>[^\]]+)\]\])?(?P<rest>(?:\s+·\s+.*)?)$"
)
_ITEM = re.compile(r"^(?P<indent>[ \t]*)- (?P<text>.+?)\s*$")
_ANALYSIS = re.compile(r"^analysis:\s*\[\[(?P<link>[^\]]+)\]\]$")
_WIKILINK = re.compile(r"\[\[([^\]]+)\]\]")
# A decision settles only in Daniel's words (the vault's CLAUDE.md): `Daniel, 2026-10-02: "…"`.
_DANIEL_QUOTE = re.compile(r"Daniel, \d{4}-\d{2}-\d{2}: [\"“„]")
_OPEN_BOX = re.compile(r"^\s*- \[ \]")

_GLYPH = {
    ("fork", "open"): "◇", ("fork", "closed"): "◆",
    ("candidate", "active"): "●", ("candidate", "parked"): "◐",
    ("candidate", "unexamined"): "○", ("candidate", "declined"): "✕",
    ("unparsed", ""): "⚠",
}


@dataclass
class Node:
    kind: str                      # fork | option | candidate | unparsed
    label: str
    state: str = ""
    link: str | None = None
    detail: str = ""               # the state line: "open · analysis: …", "active · 4 kill risks open"
    problems: list[str] = field(default_factory=list)
    children: list["Node"] = field(default_factory=list)


@dataclass
class Group:
    heading: str                   # "" for the lines before any heading
    roots: list[Node] = field(default_factory=list)


class TreeNotDrawn(Exception):
    """The file or its markers are missing: nothing to draw into. str() is the reason."""


def _target(link: str) -> str:
    """[[a/b#c|d]] names the note b."""
    return link.split("|")[0].split("#")[0].strip().split("/")[-1].removesuffix(".md")


class _Vault:
    """What the checks look up: every note by name, and the case folders."""

    def __init__(self, root: Path):
        self.root = root
        self.notes: dict[str, list[str]] = {}
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for name in filenames:
                if name.endswith(".md"):
                    rel = os.path.relpath(os.path.join(dirpath, name), root)
                    self.notes.setdefault(name[:-3], []).append(rel.replace(os.sep, "/"))
        cases = root / "cases"
        self.case_folders = sorted(
            p.name for p in cases.iterdir() if p.is_dir() and not p.name.startswith(".")
        ) if cases.is_dir() else []

    def find(self, link: str) -> list[str]:
        return self.notes.get(_target(link), [])

    def read(self, rel: str) -> str:
        try:
            return (self.root / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return ""


def parse_outline(text: str) -> list[Group]:
    """The outline, as groups of node trees. Nothing is dropped: a line that is not a
    heading, a list item or blank becomes an unparsed node where it stands."""
    groups = [Group("")]
    stack: list[tuple[int, Node]] = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        if raw.startswith("## "):
            groups.append(Group(raw[3:].strip()))
            stack = []
            continue
        m = _ITEM.match(raw)
        if m:
            indent, node = len(m["indent"].expandtabs(4)), _classify(m["text"])
        else:
            indent, node = 0, Node("unparsed", raw.strip(), problems=["not a line of the outline"])
        while stack and stack[-1][0] >= indent:
            stack.pop()
        if stack:
            parent = stack[-1][1]
            if node.kind == "option" and parent.kind != "fork":
                node = Node("unparsed", node.label,
                            problems=["no state, and not an option under a fork"])
            parent.children.append(node)
        else:
            if node.kind == "option":
                node = Node("unparsed", node.label,
                            problems=["no state, and not an option under a fork"])
            groups[-1].roots.append(node)
        stack.append((indent, node))
    return [g for g in groups if g.roots]


def _classify(text: str) -> Node:
    m = _FORK.match(text)
    if m:
        node = Node("fork", m["label"], m["state"], m["link"])
    else:
        m = _CANDIDATE.match(text)
        if m:
            node = Node("candidate", m["label"], m["state"], m["link"])
        elif text.startswith("Fork:") or " — " in text:
            return Node("unparsed", text, problems=["a state this outline does not know"])
        else:
            return Node("option", text)
    for extra in filter(None, (p.strip() for p in m["rest"].split(" · "))):
        a = _ANALYSIS.match(extra)
        if a and node.kind == "fork":
            node.detail = a["link"]          # the analysis link, until check() writes the line
        else:
            node.problems.append(f"not understood: `· {extra}`")
    return node


def check(groups: list[Group], vault: _Vault) -> list[str]:
    """Fill every node's state line and problems; return the case folders no node names."""
    named_cases: set[str] = set()

    def decision(node: Node, verb: str) -> str:
        if not node.link:
            node.problems.append(f"{verb}, but names no decision")
            return verb
        name = _target(node.link)
        found = vault.find(node.link)
        if not found:
            node.problems.append(f"decision [[{name}]] not found")
        elif not any(p.startswith("decisions/") for p in found):
            node.problems.append(f"[[{name}]] is not in decisions/")
        elif not any(_DANIEL_QUOTE.search(vault.read(p)) for p in found):
            node.problems.append(f"[[{name}]] quotes no words of Daniel's — still a proposal")
        return f"{verb} → {name}"

    def visit(node: Node) -> None:
        if node.kind == "fork":
            analysis, node.detail = node.detail, node.state
            if node.state == "closed":
                node.detail = decision(node, "closed")
            elif node.link:
                node.problems.append("open, but links a decision")
            if analysis:
                node.detail += f" · analysis: {_target(analysis)}"
                if not vault.find(analysis):
                    node.problems.append(f"analysis note [[{_target(analysis)}]] not found")
            else:
                node.detail += " · no analysis note"
        elif node.kind == "candidate":
            node.detail = node.state
            if node.state in ("active", "parked"):
                _case(node, vault, named_cases)
            elif node.state == "declined":
                node.detail = decision(node, "declined")
                if (vault.root / "cases" / node.label).is_dir():
                    node.problems.append(f"declined, but cases/{node.label}/ is still there")
            elif node.link and not vault.find(node.link):
                node.problems.append(f"[[{_target(node.link)}]] not found")
        for child in node.children:
            visit(child)

    for group in groups:
        for root in group.roots:
            visit(root)
    return [c for c in vault.case_folders if c not in named_cases]


def _case(node: Node, vault: _Vault, named_cases: set[str]) -> None:
    if not node.link:
        node.problems.append(f"{node.state}, but links no case note")
        return
    name = _target(node.link)
    slug = name.removeprefix("case-")
    named_cases.add(slug)
    expected = f"cases/{slug}/{name}.md"
    found = vault.find(node.link)
    if not name.startswith("case-"):
        node.problems.append(f"[[{name}]] is not a case note (case-<slug>)")
    elif not found:
        node.problems.append(f"case note [[{name}]] not found")
    elif expected not in found:
        node.problems.append(f"[[{name}]] is not at {expected}")
    if expected in found:
        open_risks = _open_kill_risks(vault.read(expected))
        if open_risks is not None:
            node.detail += f" · {open_risks} kill risk{'s' if open_risks != 1 else ''} open"


def _open_kill_risks(text: str) -> int | None:
    """Unticked boxes under the case note's `## Kill risks` heading; None without one."""
    count, inside = None, False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line[3:].strip().lower().startswith("kill risks")
            if inside:
                count = 0
            continue
        if inside and _OPEN_BOX.match(line):
            count += 1
    return count


# --- drawing -------------------------------------------------------------------------

def _mermaid_text(s: str) -> str:
    s = _WIKILINK.sub(lambda m: _target(m[1]), s)
    return (s.replace("&", "#amp;").replace('"', "#quot;")
             .replace("<", "#lt;").replace(">", "#gt;"))


def draw_mermaid(groups: list[Group], orphans: list[str]) -> str:
    out = ["```mermaid", "flowchart TD"]
    counter = iter(range(1, 10_000))

    def node_line(node: Node) -> str:
        nid = f"n{next(counter)}"
        lines = [_mermaid_text(node.label)]
        if node.detail:
            lines.append(_mermaid_text(node.detail))
        lines += [f"⚠ {_mermaid_text(p)}" for p in node.problems]
        label = "<br/>".join(lines)
        if node.kind == "fork":
            shape = f'{{"{label}"}}'
        elif node.kind == "candidate":
            shape = f'("{label}")'
        else:
            shape = f'["{label}"]'
        css = node.state if node.kind == "candidate" else node.kind
        if node.problems:
            css = "problem"
        out.append(f"    {nid}{shape}:::{css}")
        return nid

    def walk(node: Node) -> str:
        nid = node_line(node)
        for child in node.children:
            if node.kind == "fork" and child.kind == "option":
                edge = _mermaid_text(child.label)
                if not child.children:              # an option nothing hangs under yet
                    out.append(f"    {nid} --> {node_line(child)}")
                for grandchild in child.children:
                    out.append(f'    {nid} -- "{edge}" --> {walk(grandchild)}')
            else:
                out.append(f"    {nid} --> {walk(child)}")
        return nid

    for i, group in enumerate(groups):
        if group.heading and group.heading.lower() != "tree":
            out.append(f'    subgraph g{i}["{_mermaid_text(group.heading)}"]')
        for root in group.roots:
            walk(root)
        if group.heading and group.heading.lower() != "tree":
            out.append("    end")
    if orphans:
        out.append('    subgraph gx["⚠ case folders not in the tree"]')
        for name in orphans:
            node_line(Node("unparsed", f"cases/{name}/", problems=["no node names this case"]))
        out.append("    end")
    out += [
        "    classDef fork fill:#fbf1dc,stroke:#9a6a12,stroke-width:2px,color:#3a2a08",
        "    classDef active fill:#e6f2ea,stroke:#2f7d4f,stroke-width:2px,color:#14311f",
        "    classDef parked fill:#ececee,stroke:#6b6f76,stroke-width:2px,color:#2b2d31",
        "    classDef unexamined fill:#f3f3f4,stroke:#7c8088,stroke-dasharray:5 4,color:#34373c",
        "    classDef declined fill:#f3f3f4,stroke:#b3261e,stroke-dasharray:5 4,color:#5a1510",
        "    classDef option fill:#ffffff,stroke:#b8b8b8,color:#2b2b2b",
        "    classDef unparsed fill:#fbe7e5,stroke:#b3261e,stroke-width:2px,color:#5a1510",
        "    classDef problem fill:#fbe7e5,stroke:#b3261e,stroke-width:3px,color:#5a1510",
        "```",
    ]
    return "\n".join(out)


def draw_text(groups: list[Group], orphans: list[str]) -> str:
    rows: list[tuple[str, str]] = []    # (left, right) — right aligned into one column

    def glyph(node: Node) -> str:
        g = _GLYPH.get((node.kind, node.state if node.kind != "unparsed" else ""))
        return f"{g} " if g else ""

    def walk(node: Node, prefix: str, connector: str, child_prefix: str) -> None:
        rows.append((f"{prefix}{connector}{glyph(node)}{_WIKILINK.sub(lambda m: _target(m[1]), node.label)}",
                     node.detail))
        more = child_prefix + ("│   " if node.children else "    ")
        for p in node.problems:
            rows.append((f"{more}⚠ {p}", ""))
        for i, child in enumerate(node.children):
            last = i == len(node.children) - 1
            walk(child, child_prefix, "└── " if last else "├── ",
                 child_prefix + ("    " if last else "│   "))

    for i, group in enumerate(groups):
        if i:
            rows.append(("", ""))
        if group.heading and group.heading.lower() != "tree":
            rows.append((group.heading, ""))
            for j, root in enumerate(group.roots):
                last = j == len(group.roots) - 1
                walk(root, "", "└── " if last else "├── ", "    " if last else "│   ")
        else:
            for root in group.roots:
                walk(root, "", "", "")
    if orphans:
        rows += [("", ""), ("⚠ case folders not in the tree", "")]
        for j, name in enumerate(orphans):
            rows.append((f"{'└── ' if j == len(orphans) - 1 else '├── '}cases/{name}/", "no node names this case"))
    width = max((len(left) for left, right in rows if right), default=0) + 3
    body = [(left.ljust(width) + right).rstrip() if right else left for left, right in rows]
    return "\n".join(["```text", *body, "```"])


def draw(outline: str, vault_root: Path) -> str:
    """The whole block between the markers, markers included."""
    groups = parse_outline(outline)
    orphans = check(groups, _Vault(vault_root))
    return "\n".join([
        TREE_BEGIN, BLOCK_NOTE, "",
        draw_mermaid(groups, orphans), "",
        draw_text(groups, orphans), "",
        TREE_END,
    ])


def redraw(path: Path, vault_root: Path) -> bool:
    """Redraw the tree file's block in place. Returns whether the file changed; raises
    TreeNotDrawn when there is nothing to draw into."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise TreeNotDrawn(f"{path.name} is missing") from None
    begin, end = text.find(TREE_BEGIN), text.find(TREE_END)
    if begin < 0 or end < 0 or end < begin:
        raise TreeNotDrawn(f"{path.name} has no {TREE_BEGIN} … {TREE_END} block")
    after = text[end + len(TREE_END):]
    new = text[:begin] + draw(after, vault_root) + after
    if new == text:
        return False
    path.write_text(new, encoding="utf-8")
    return True
