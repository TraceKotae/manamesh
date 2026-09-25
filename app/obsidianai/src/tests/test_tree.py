"""The construction tree the worker draws (worker/vault/tree.py, [[obsidianai-research-tree]]).

Only research_de names one (Daniel: "Its the only repo that needs this"). The drawing is
the worker's: rebuilt from the outline on every redraw, so nothing written inside the
block survives, and it never refuses — every problem is drawn where it sits."""
import os
from pathlib import Path

import pytest

from handlers import ask_claude
from vault import tree
from vault_profiles import VaultProfile, load_profiles

_SRC = Path(__file__).resolve().parent.parent

OUTLINE = """## Tree

- Fork: Shed permit or not? — open · analysis: [[garden-layout]]
  - no permit
    - lawn-meadow — active → [[case-lawn-meadow]]
    - seeds-only — unexamined
  - permit
    - raised-beds — active → [[case-raised-beds]]
      - Fork: season end via Mulch or Dig? — open

## Unplaced

- compost (three-bin model) — unexamined

## Cross-cutting forks

- Fork: material: wood, stone or steel? — open
"""

HEADER = "# Construction tree\n\nThe map.\n\n"


def _write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    _write(root, "legal/garden-layout.md", "# Layout\n")
    _write(root, "cases/lawn-meadow/case-lawn-meadow.md",
           "# Case\n\n## Kill risks\n\n- [ ] one\n- [ ] two\n- [x] done\n\n## Notes\n- [ ] not a risk\n")
    _write(root, "cases/raised-beds/case-raised-beds.md",
           "# Case\n\n## Kill risks — check these first\n\n- [ ] a\n")
    _write(root, "construction-tree.md",
           HEADER + tree.TREE_BEGIN + "\nhand-drawn\n" + tree.TREE_END + "\n\n" + OUTLINE)
    return root


def _block(root: Path) -> str:
    text = (root / "construction-tree.md").read_text()
    return text[text.index(tree.TREE_BEGIN):text.index(tree.TREE_END)]


def test_the_research_outline_draws_both_views(vault):
    assert tree.redraw(vault / "construction-tree.md", vault) is True
    block = _block(vault)
    assert "```mermaid\nflowchart TD" in block and "```text" in block
    assert "hand-drawn" not in block
    assert "⚠" not in block
    assert '-- "no permit" -->' in block and '-- "permit" -->' in block
    assert 'subgraph g1["Unplaced"]' in block
    text = block.split("```text\n", 1)[1]
    assert "◇ Shed permit or not?" in text
    assert "│   ├── ● lawn-meadow" in text
    assert "active · 2 kill risks open" in text          # only the Kill risks section counts
    assert "active · 1 kill risk open" in text
    assert "open · analysis: garden-layout" in text
    assert "open · no analysis note" in text
    assert "Unplaced\n└── ○ compost (three-bin model)" in text


def test_a_redraw_is_stable_and_keeps_everything_outside_the_block(vault):
    path = vault / "construction-tree.md"
    tree.redraw(path, vault)
    first = path.read_text()
    assert tree.redraw(path, vault) is False
    assert path.read_text() == first
    assert first.startswith(HEADER) and first.endswith(OUTLINE)


def test_whatever_is_written_inside_the_block_is_replaced(vault):
    path = vault / "construction-tree.md"
    tree.redraw(path, vault)
    drawn = path.read_text()
    path.write_text(drawn.replace("◇ Shed permit or not?", "◇ Shed permit: we have one!"))
    assert tree.redraw(path, vault) is True
    assert path.read_text() == drawn


def test_drift_is_drawn_where_it_sits_never_dropped(vault):
    _write(vault, "decisions/2026-10-02-permit.md", "# Permit\n\nWe go with a permit.\n")
    _write(vault, "cases/herb-spiral/case-herb-spiral.md", "# Case\n")
    outline = OUTLINE.replace(
        "- Fork: Shed permit or not? — open",
        "- Fork: Shed permit or not? — closed → [[2026-10-02-permit]]",
    ).replace(
        "lawn-meadow — active → [[case-lawn-meadow]]",
        "lawn-meadow — declined → [[2026-10-02-permit]]",
    ).replace(
        "seeds-only — unexamined",
        "seeds-only — maybe\n    - a thought without a state",
    ) + "Some prose under the forks.\n"
    _write(vault, "construction-tree.md",
           HEADER + tree.TREE_BEGIN + "\n" + tree.TREE_END + "\n\n" + outline)
    tree.redraw(vault / "construction-tree.md", vault)
    text = _block(vault).split("```text\n", 1)[1]
    assert "⚠ [[2026-10-02-permit]] quotes no words of Daniel's — still a proposal" in text
    assert "⚠ declined, but cases/lawn-meadow/ is still there" in text
    assert "⚠ seeds-only — maybe" in text                 # an unknown state
    assert "⚠ a thought without a state" in text                # an option not under a fork
    assert "⚠ Some prose under the forks." in text
    assert "cases/herb-spiral/" in text and "no node names this case" in text
    assert ":::problem" in _block(vault)


def test_a_decision_quoting_daniel_settles_the_fork(vault):
    _write(vault, "decisions/2026-10-02-permit.md",
           '# Permit\n\nDaniel, 2026-10-02: "we go with a permit"\n')
    _write(vault, "construction-tree.md",
           HEADER + tree.TREE_BEGIN + "\n" + tree.TREE_END + "\n\n" + OUTLINE.replace(
               "- Fork: Shed permit or not? — open",
               "- Fork: Shed permit or not? — closed → [[2026-10-02-permit]]"))
    tree.redraw(vault / "construction-tree.md", vault)
    text = _block(vault).split("```text\n", 1)[1]
    assert "◆ Shed permit or not?" in text
    assert "closed → 2026-10-02-permit · analysis: garden-layout" in text
    assert "still a proposal" not in text


def test_links_that_lead_nowhere_are_drawn(vault):
    _write(vault, "construction-tree.md",
           HEADER + tree.TREE_BEGIN + "\n" + tree.TREE_END + "\n\n" + OUTLINE.replace(
               "[[case-raised-beds]]", "[[case-raised-bed]]").replace(
               "[[garden-layout]]", "[[layout]]"))
    tree.redraw(vault / "construction-tree.md", vault)
    text = _block(vault).split("```text\n", 1)[1]
    assert "⚠ case note [[case-raised-bed]] not found" in text
    assert "⚠ analysis note [[layout]] not found" in text
    assert "cases/raised-beds/" in text                        # now named by no node


def test_mermaid_labels_cannot_break_the_block(vault):
    _write(vault, "construction-tree.md",
           HEADER + tree.TREE_BEGIN + "\n" + tree.TREE_END + "\n\n"
           + '## Tree\n\n- a "quoted" <b>name</b> — unexamined\n')
    tree.redraw(vault / "construction-tree.md", vault)
    mermaid = _block(vault).split("```mermaid\n", 1)[1].split("```", 1)[0]
    line = next(l for l in mermaid.splitlines() if "quoted" in l)
    assert line.count('"') == 2                                  # only the label's own quotes
    assert "#quot;quoted#quot; #lt;b#gt;name#lt;/b#gt;" in line


@pytest.mark.parametrize("content, reason", [
    (None, "construction-tree.md is missing"),
    ("# Construction tree\n\n## Tree\n", "has no <!-- tree:begin -->"),
    (tree.TREE_END + "\n" + tree.TREE_BEGIN + "\n", "has no <!-- tree:begin -->"),
])
def test_no_file_or_no_markers_is_a_reason_not_a_guess(tmp_path, content, reason):
    path = tmp_path / "construction-tree.md"
    if content is not None:
        path.write_text(content)
    with pytest.raises(tree.TreeNotDrawn, match=reason):
        tree.redraw(path, tmp_path)
    if content is not None:
        assert path.read_text() == content


# --- the handler -----------------------------------------------------------------------

def _profile(tmp_path, **overrides):
    base = dict(id="research_de", display_name="Research", git_url="https://x/y.git",
                worker_vault_path=tmp_path, index_path=tmp_path / "index",
                system_prompt_file="research_de.md", content_subdir="vault")
    return VaultProfile(**{**base, **overrides})


def test_the_handler_draws_only_for_a_profile_that_names_a_tree(tmp_path, vault):
    assert ask_claude._redraw_tree(_profile(tmp_path)) is None
    assert "hand-drawn" in _block(vault)                         # no field, no drawing
    assert ask_claude._redraw_tree(
        _profile(tmp_path, construction_tree="construction-tree.md")) is None
    assert "hand-drawn" not in _block(vault)


def test_the_handler_says_why_a_tree_was_not_drawn(tmp_path, vault, monkeypatch):
    prof = _profile(tmp_path, construction_tree="missing.md")
    assert ask_claude._redraw_tree(prof) == (
        "⚠️ The construction tree was not redrawn: missing.md is missing.")

    def broken(*_):
        raise ZeroDivisionError("a bug")
    monkeypatch.setattr(ask_claude, "redraw", broken)
    note = ask_claude._redraw_tree(_profile(tmp_path, construction_tree="construction-tree.md"))
    assert note == "⚠️ The construction tree was not redrawn: ZeroDivisionError: a bug."


@pytest.mark.parametrize("bad", ["/abs.md", "../up.md", "tree.txt"])
def test_a_construction_tree_is_a_note_inside_the_vault(tmp_path, bad):
    with pytest.raises(ValueError, match="construction_tree"):
        _profile(tmp_path, construction_tree=bad)


def test_only_research_draws_a_tree():
    shipped = Path(os.environ.get("OBSIDIANAI_PROFILES_YAML")
                   or _SRC.parent / "config" / "vault-profiles.yaml")
    drawn = {p.id: p.construction_tree for p in load_profiles(shipped) if p.construction_tree}
    assert drawn == {"research_de": "construction-tree.md"}
