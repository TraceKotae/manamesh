"""ask_claude handler: vault sync, read-only config mounts, and the run's way through the
agent's box — its reply's lines (the box itself: test_room_in_box.py; tool curation:
test_runner_tools.py).

Import note: ask_claude is a WORKER module that imports worker-only
``vault.context`` / ``vault.entities`` / ``vault.git_ops``. Under the test
path the backend's ``src/vault`` (empty __init__, has only ``indexer``) wins the
``vault`` package name, so those worker submodules aren't importable as
``vault.*`` — the same shadow that makes test_git_ops load by file path. We keep
``vault`` = the backend package (so the backend tests' ``vault.indexer`` still
resolves) and ADD lightweight stand-ins for the three worker submodules ask_claude
needs. The tests monkeypatch the git_ops calls they actually exercise, so the
stand-ins only need to make the import succeed.

Hermetic: no network, no clone, no subprocess (all monkeypatched).
"""
import sys
import types

import pytest

import vault  # noqa: F401 — pin `vault` to the backend pkg; we only ADD submodules


def _stub(name, **attrs):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules[name] = mod
    return mod


_stub(
    "vault.context",
    build_vault_context=lambda *a, **k: [],
    extract_search_terms_with_claude=lambda *a, **k: {},
    get_recent_notes=lambda *a, **k: [],
)
_stub(
    "vault.entities",
    build_entity_index_from_vault=lambda *a, **k: {},
    format_entity_index=lambda *a, **k: "",
)
_stub(
    "vault.git_ops",
    TOKEN_ENV="OBSIDIANAI_GITLAB_TOKEN",
    add_local_exclude=lambda *a, **k: None,
    check_remote=lambda *a, **k: True,
    commit_and_push=lambda *a, **k: None,
    ensure_vault=lambda *a, **k: None,
    get_changed_files=lambda *a, **k: [],
    has_uncommitted_changes=lambda *a, **k: False,
    has_unpushed_commits=lambda *a, **k: False,
    pull=lambda *a, **k: None,
    put_back=lambda *a, **k: None,
    set_sparse=lambda *a, **k: None,
    sparse_patterns=lambda exclude: ["/*"] + ["!" + e for e in exclude],
    short_reason=lambda exc: str(exc).strip().splitlines()[-1],
    reset_clean=lambda *a, **k: None,
    file_landed_at=lambda *a, **k: None,
    tracked_files=lambda *a, **k: [],
    head=lambda *a, **k: "base",
    land_run=lambda *a, **k: None,
)

from claude import runner  # noqa: E402 — the lifted Claude Code runner
from claude.handback import Sent, Taken  # noqa: E402
from handlers import ask_claude  # noqa: E402 — must follow the stub injection
from vault_profiles import VaultProfile  # noqa: E402


def _profile(**overrides):
    base = dict(
        id="infra",
        display_name="Infra",
        matrix_room_id="!r:matrix.manamesh.org",
        git_url="https://gitlab.manamesh.org/campaigns/manamesh-vault.git",
        worker_vault_path="/data/vaults/infra/work",
        index_path="/data/vaults/infra/index",
        system_prompt_file="infra.md",
    )
    base.update(overrides)
    return VaultProfile(**base)


def _writable(**overrides):
    return _profile(
        id="daily", display_name="Daily",
        git_url="https://gitlab.manamesh.org/campaigns/obsidianbuddy.git",
        worker_vault_path="/w", **overrides,
    )


def test_sync_vault_uses_pull(monkeypatch):
    rec = {}
    monkeypatch.setattr(ask_claude, "ensure_vault",
                        lambda *a, **k: rec.setdefault("ensure_called", True))
    monkeypatch.setattr(ask_claude, "pull",
                        lambda path, *a, **k: rec.update(pull_path=path))
    note = ask_claude._sync_vault(_writable(), "/w")
    assert rec["pull_path"] == "/w"          # the vault is pulled
    assert "ensure_called" not in rec        # no mounts -> ensure_vault not called
    assert note is None                      # a pull that worked adds nothing to the reply


def test_a_failed_sync_is_said_in_the_reply(monkeypatch):
    # Until 2026-10-03 a pull that failed was a journal line and the run went on with the
    # notes as they were, the room none the wiser. The run still goes on; the reply says so,
    # with git's own last line (Daniel: "it should say so, yes").
    def failing(path, *a, **k):
        raise RuntimeError("git merge --ff-only refs/remotes/origin/main failed (rc=128): "
                           "error: external filter failed\n"
                           "fatal: vault/laws/new.pdf: smudge filter lfs failed")
    monkeypatch.setattr(ask_claude, "pull", failing)
    note = ask_claude._sync_vault(_writable(), "/w")
    assert note.startswith("⚠️ The vault could not be synced before this run")
    assert "smudge filter lfs failed" in note and "as they were here" in note


def _copy(*_a, **_k):
    return ask_claude._Copy(b"", Sent(), "base")


def test_the_sync_line_reaches_the_reply_ahead_of_the_push_line(monkeypatch):
    monkeypatch.setattr(ask_claude, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(ask_claude, "_sync_vault", lambda profile, path: "⚠️ not synced (why)")
    monkeypatch.setattr(ask_claude, "_build_prompt",
                        lambda *a, **k: ("prompt", [], "sid", True, None))
    monkeypatch.setattr(ask_claude, "_copy_for_box", _copy)
    monkeypatch.setattr(ask_claude, "_run_in_box", lambda *a, **k: ("The answer.", [], Taken()))
    monkeypatch.setattr(ask_claude, "_land_box_run",
                        lambda *a, **k: ([], "ℹ️ Pushed to main, on top of 1 change(s).", None, None))
    client = types.SimpleNamespace(get_conversation=lambda conv_id: {"model": "opus"})
    job = {"id": "j1", "conversation_id": "c1", "payload": {"text": "hello"}}
    out = ask_claude.handle_ask_claude(
        job, client, types.SimpleNamespace(claude_code_path="claude", quartz_base_url=""),
        _writable())
    assert out["response_text"] == (
        "The answer.\n\n⚠️ not synced (why)\n\n"
        "ℹ️ Pushed to main, on top of 1 change(s).")


def test_the_tree_page_is_drawn_for_the_run_and_put_back_before_the_commit(monkeypatch):
    """silverbullet-sync commits the tree page; this worker draws it for the agent and takes
    the drawing off again ([[research-tree-follows-main]]). The order is the guarantee: put
    back before the pull (a run that died left its drawing), drawn after it, put back again
    before the commit — and a tree that could not be drawn is said in the reply."""
    order = []
    monkeypatch.setattr(ask_claude, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(ask_claude, "put_back", lambda path, rel: order.append(("put back", path, rel)))
    monkeypatch.setattr(ask_claude, "_sync_vault", lambda profile, path: order.append("pull"))
    monkeypatch.setattr(ask_claude, "redraw",
                        lambda path, root, git_repo: order.append(("draw", str(path), str(root))))
    monkeypatch.setattr(ask_claude, "_build_prompt",
                        lambda *a, **k: ("prompt", [], "sid", True, None))
    monkeypatch.setattr(ask_claude, "_copy_for_box", lambda *a: order.append("copy") or _copy())
    monkeypatch.setattr(ask_claude, "_run_in_box",
                        lambda *a, **k: order.append("run") or ("The answer.", [], Taken()))
    monkeypatch.setattr(ask_claude, "_land_box_run",
                        lambda *a, **k: order.append("commit") or ([], None, None, None))
    client = types.SimpleNamespace(get_conversation=lambda conv_id: {"model": "opus"})
    job = {"id": "j1", "conversation_id": "c1", "payload": {"text": "hello"}}
    config = types.SimpleNamespace(claude_code_path="claude", quartz_base_url="")
    profile = _writable(content_subdir="vault", construction_tree="construction-tree.md")

    out = ask_claude.handle_ask_claude(job, client, config, profile)
    back = ("put back", "/w", "vault/construction-tree.md")
    assert order == [back, "pull", ("draw", "/w/vault/construction-tree.md", "/w/vault"),
                     "copy", "run", back, "commit"]
    assert out["response_text"] == "The answer."

    def not_drawn(*_):
        raise ask_claude.TreeNotDrawn("the vault /w/vault is missing")
    monkeypatch.setattr(ask_claude, "redraw", not_drawn)
    out = ask_claude.handle_ask_claude(job, client, config, profile)
    assert out["response_text"] == (
        "The answer.\n\n⚠️ The construction tree was not redrawn: the vault /w/vault is missing.")

    # a profile that names no tree: nothing is drawn and nothing put back
    del order[:]
    ask_claude.handle_ask_claude(job, client, config, _writable())
    assert order == ["pull", "copy", "run", "commit"]

    # a page that could not be put back costs the run nothing
    def broken(*_):
        raise RuntimeError("git said no")
    monkeypatch.setattr(ask_claude, "put_back", broken)
    monkeypatch.setattr(ask_claude, "redraw", lambda *a: False)
    assert ask_claude.handle_ask_claude(job, client, config, profile)["response_text"] == "The answer."


def test_sync_vault_refreshes_config_mount(monkeypatch, tmp_path):
    """A profile with a config read_only_mount (the _config/_infra mount, ADR-0034):
    the mount refreshes via ensure_vault (clone-if-missing) with the least-privilege
    read token + sparse exclusion + single-branch main — the mirror the run's copy of the
    mount is cut from (`_copy_for_box`) — and nothing is linked into the clone."""
    calls = []
    monkeypatch.setattr(ask_claude, "ensure_vault",
                        lambda url, path, **k: calls.append((url, path, k)))
    monkeypatch.setattr(ask_claude, "pull", lambda *a, **k: None)

    work = tmp_path / "work"; (work / "vault").mkdir(parents=True)
    ro = tmp_path / "ro" / "manamesh-config"
    prof = _profile(
        id="daily",
        git_url="https://gitlab.manamesh.org/campaigns/obsidianbuddy.git",
        worker_vault_path=str(work),
        content_subdir="vault",
        read_only_mounts=[{
            "git_url": "https://gitlab.manamesh.org/manamesh/manamesh.git",
            "local_path": str(ro),
            "mount_into": "_infra",
            "git_token_env": "OBSIDIANAI_INFRA_GITLAB_TOKEN",
            "sparse_exclude": ["secrets/", ".sops.yaml", "secrets.yaml"],
            "latest_branch": False,
        }],
    )
    ask_claude._sync_vault(prof, str(work))

    assert len(calls) == 1                      # the vault used pull(), only the MOUNT used ensure_vault
    url, path, k = calls[0]
    assert url == "https://gitlab.manamesh.org/manamesh/manamesh.git"
    assert path == str(ro)
    assert k["token_env"] == "OBSIDIANAI_INFRA_GITLAB_TOKEN"
    assert k["sparse_exclude"] == ("secrets/", ".sops.yaml", "secrets.yaml")
    assert k["latest_branch"] is False
    # no link into the clone, where the agent stood until the cutover
    assert not (work / "vault" / "_infra").exists() and not (work / "_infra").exists()


# --- the vault inside the clone (2026-09-04): cwd, staging, reply paths ---------


def _vaulted(**overrides):
    base = dict(
        id="daily", display_name="Daily",
        git_url="https://gitlab.manamesh.org/campaigns/obsidianbuddy.git",
        worker_vault_path="/w", content_subdir="vault",
        quartz_render=True, quartz_slug="buddy",
    )
    base.update(overrides)
    return _profile(**base)


def test_content_change_strips_vault_and_flags_strays():
    prof = _vaulted()
    assert ask_claude._content_change(prof, {"action": "create", "path": "vault/journal/x.md"}) == \
        {"action": "create", "path": "journal/x.md"}
    stray = ask_claude._content_change(prof, {"action": "modify", "path": "quartz.config.yaml"})
    assert stray["outside_vault"] is True and stray["path"] == "quartz.config.yaml"


_SITES = types.SimpleNamespace(quartz_base_url="https://vault.manamesh.org", silverbullet_spaces={})


def test_link_notes_links_what_git_tracks_in_the_vault(monkeypatch):
    # The answer's links are built from the clone's tracked files below the vault — the
    # tree the publish job builds — so a file beside the vault is no note, and the
    # address is the page's own (note_links.py; the rules themselves: test_note_links.py).
    asked = []
    monkeypatch.setattr(ask_claude, "tracked_files", lambda path, under: asked.append((path, under)) or [
        "vault/hobbies/Bambu Lab.md", "vault/index.md", "quartz.config.yaml", "README.md",
    ])
    out = ask_claude._link_notes(
        "Done: [[Bambu Lab]], not [[README]], and "
        "https://vault.manamesh.org/buddy/Hobbies/Bambu-Lab too.", _SITES, _vaulted())
    assert out == ("Done: [Bambu Lab](https://vault.manamesh.org/buddy/hobbies/bambu-lab), not "
                   "[[README]], and https://vault.manamesh.org/buddy/hobbies/bambu-lab too.")
    assert asked == [("/w", "vault")]


def test_link_notes_adds_the_way_into_the_vaults_space(monkeypatch):
    # A vault that a SilverBullet space shows — the unit's SILVERBULLET_SPACES names it by its
    # repo — gets an `edit` link behind each note: the note's page in the space.
    monkeypatch.setattr(ask_claude, "tracked_files", lambda path, under: ["vault/hobbies/Bambu Lab.md"])
    prof = _vaulted()
    spaced = types.SimpleNamespace(
        quartz_base_url="https://vault.manamesh.org",
        silverbullet_spaces={prof.git_url: {"url": "https://sb-x.manamesh.org", "subdir": "vault"}})
    assert ask_claude._link_notes("Done: [[Bambu Lab]].", spaced, prof) == (
        "Done: [Bambu Lab](https://vault.manamesh.org/buddy/hobbies/bambu-lab)"
        " ([edit](https://sb-x.manamesh.org/hobbies/Bambu%20Lab)).")


def test_link_notes_leaves_a_vault_without_a_site_alone(monkeypatch):
    monkeypatch.setattr(ask_claude, "tracked_files",
                        lambda *a: pytest.fail("a vault with no site was listed"))
    text = "See [[Bambu Lab]] at https://vault.manamesh.org/buddy/Hobbies/Bambu-Lab."
    assert ask_claude._link_notes(text, _SITES, _writable()) == text            # publishes none
    assert ask_claude._link_notes(
        text, types.SimpleNamespace(quartz_base_url=""), _vaulted()) == text     # no base set


def test_link_notes_failing_costs_the_links_not_the_answer(monkeypatch, caplog):
    def boom(*a):
        raise RuntimeError("git ls-files timed out after 60s")
    monkeypatch.setattr(ask_claude, "tracked_files", boom)
    text = "See [[Bambu Lab]]."
    with caplog.at_level("ERROR"):
        assert ask_claude._link_notes(text, _SITES, _vaulted()) == text
    assert "links of an answer in vault daily were not built" in caplog.text


def test_a_landing_that_delivered_stranded_commits_says_so(monkeypatch):
    """No new edits this turn, but an earlier push GitLab never received left a
    commit behind: the run's landing still pushes, and the reply says what landed."""
    monkeypatch.setattr(ask_claude, "land_run", lambda *a, **k: (types.SimpleNamespace(
        success=True, pushed_pending=1, rebased=0, committed=False, conflict_branch=None, kept_branch=None,
        message="Pushed to main, including 1 earlier change(s) an unreachable GitLab had left behind",
        changes=[{"action": "create", "path": "vault/test.md"}],
    ), []))
    reindexed = {}
    api = types.SimpleNamespace(trigger_reindex=lambda **k: reindexed.setdefault("v", k["vault_id"]))
    changes, note, not_taken, parked = ask_claude._land_box_run(_vaulted(), _copy(), Taken(), "hi", None, api)
    assert changes == [{"action": "create", "path": "test.md"}]
    assert "earlier change" in note and reindexed["v"] == "daily" and not_taken is None and parked is None


def test_a_landing_on_top_of_someone_elses_work_says_so(monkeypatch):
    """main moved while the run worked: its work was put on top of it and landed
    ([[obsidianai-push-rebase]]). The reply says so; a landing that simply landed says nothing."""
    landed = dict(success=True, pushed_pending=0, committed=True, conflict_branch=None, kept_branch=None,
                  changes=[{"action": "create", "path": "vault/test.md"}])
    api = types.SimpleNamespace(trigger_reindex=lambda **k: None)
    monkeypatch.setattr(ask_claude, "land_run", lambda *a, **k: (types.SimpleNamespace(
        rebased=2, message="Pushed to main, on top of 2 change(s) made elsewhere while I worked",
        **landed), []))
    _changes, note, _, _parked = ask_claude._land_box_run(_vaulted(), _copy(), Taken(), "hi", None, api)
    assert note == "ℹ️ Pushed to main, on top of 2 change(s) made elsewhere while I worked."
    monkeypatch.setattr(ask_claude, "land_run", lambda *a, **k: (types.SimpleNamespace(
        rebased=0, message="Pushed to main", **landed), []))
    assert ask_claude._land_box_run(_vaulted(), _copy(), Taken(), "hi", None, api)[1] is None


def test_a_landing_gitlab_did_not_take_is_said(monkeypatch):
    monkeypatch.setattr(ask_claude, "land_run", lambda *a, **k: (types.SimpleNamespace(
        success=False, pushed_pending=0, rebased=0, committed=True, conflict_branch=None, kept_branch=None,
        message="I couldn't reach GitLab to save this (Could not connect to server). "
                "Your changes are committed here and will be pushed with the next request.",
        changes=[{"action": "create", "path": "vault/test.md"}],
    ), []))
    api = types.SimpleNamespace(trigger_reindex=lambda **k: pytest.fail("no reindex on a failed push"))
    changes, note, _, parked = ask_claude._land_box_run(_vaulted(), _copy(), Taken(), "hi", None, api)
    assert changes == [{"action": "create", "path": "test.md"}]
    assert note.startswith("I couldn't reach GitLab")
    assert parked is None              # committed here, and pushed with the next request: nothing waits


@pytest.mark.parametrize("on_gitlab", [True, False])
def test_a_landing_whose_work_waits_on_a_branch_hands_it_to_the_next_turn(monkeypatch, on_gitlab):
    """Work main could not take waits on a branch — GitLab's, or the clone's alone when its push
    failed — and the job's result names it, so the conversation's next turn is told
    ([[obsidianai-one-run-per-repo]]; the api's `last_turn_parked`)."""
    branch = "ai/conflict-20261029-101500-abc1234"
    said = f"I couldn't push to main: `vault/test.md` changed there while I worked. I've saved my changes to branch `{branch}`."
    monkeypatch.setattr(ask_claude, "land_run", lambda *a, **k: (types.SimpleNamespace(
        success=False, pushed_pending=0, rebased=0, committed=False,
        conflict_branch=branch if on_gitlab else None, kept_branch=None if on_gitlab else branch,
        message=said, changes=[{"action": "modify", "path": "vault/test.md"}],
    ), []))
    api = types.SimpleNamespace(trigger_reindex=lambda **k: pytest.fail("no reindex on a failed push"))
    changes, note, _, parked = ask_claude._land_box_run(_vaulted(), _copy(), Taken(), "hi", None, api)
    assert note == said
    assert parked == {"branch": branch, "on_gitlab": on_gitlab, "files": ["test.md"], "said": said}
    result = ask_claude._format_result("The answer.", changes, [], [], note, None, parked=parked)
    assert result["parked"] == parked
    assert "parked" not in ask_claude._format_result("The answer.", [], [], [], None, None)


# --- a stopped run ([[obsidianai-long-runs]]) ----------------------------------------


def test_a_stopped_run_fails_the_job_with_the_reason_first(monkeypatch):
    # The room sees everything the run wrote, under the reason (Daniel 2026-09-24: "i
    # prefer to see everything"); the reason is the first line, which the hub shows.
    monkeypatch.setattr(ask_claude, "check_remote", lambda *a, **k: True)
    monkeypatch.setattr(ask_claude, "_sync_vault", lambda profile, path: None)
    monkeypatch.setattr(ask_claude, "_build_prompt",
                        lambda *a, **k: ("prompt", [], "sid", True, None))
    monkeypatch.setattr(ask_claude, "_copy_for_box", _copy)

    def stopped(*a, **k):
        raise runner.ClaudeStopped(
            "Claude Code stopped at its 500-turn limit before finishing", "Still going.")

    monkeypatch.setattr(ask_claude, "_run_in_box", stopped)
    client = types.SimpleNamespace(get_conversation=lambda conv_id: {"model": "opus"})
    job = {"id": "j1", "conversation_id": "c1", "payload": {"text": "build a deck"}}
    with pytest.raises(RuntimeError) as failed:
        ask_claude.handle_ask_claude(
            job, client, types.SimpleNamespace(claude_code_path="claude"), _writable())
    message = str(failed.value)
    assert message.splitlines()[0] == \
        "Claude Code stopped at its 500-turn limit before finishing."
    assert message.endswith("Everything it wrote before it stopped:\n\nStill going.")


def test_a_stopped_runs_message_keeps_its_latest_writing_under_the_event_limit():
    # One Matrix event carries the failure; past Synapse's 64 KiB nothing arrives at all.
    long = "x" * (ask_claude.STOPPED_TEXT_CHARS + 500) + "END"
    message = ask_claude._stopped_message(runner.ClaudeStopped(
        "Claude Code timed out after 14400 s before finishing", long))
    assert message.splitlines()[0] == "Claude Code timed out after 14400 s before finishing."
    assert "[the first 503 characters are left out]" in message
    assert message.endswith("END")
    assert len(message) < ask_claude.STOPPED_TEXT_CHARS + 200
    assert ask_claude._stopped_message(runner.ClaudeStopped("Claude Code ended in x")) == \
        "Claude Code ended in x."


def test_only_plan_starts_plan_mode(monkeypatch):
    """A first turn's search-term call used to start plan mode by itself when it judged a task
    big — eight times in two months, once for a brief Daniel wanted with no other file changed (Daniel,
    2026-10-28: "remove the automatic start, keep !plan as is"). A verdict the model still gives
    changes nothing, and `!plan` (mode "plan") still plans."""
    monkeypatch.setattr(ask_claude, "extract_search_terms_with_claude",
                        lambda *a, **k: {"keywords": ["brief"], "needs_plan": True})
    monkeypatch.setattr(ask_claude, "build_vault_context", lambda *a, **k: [])
    config = types.SimpleNamespace(claude_code_path="claude", quartz_base_url="")
    for mode, planned in ((None, False), ("plan", True)):
        prompt, _, _, first, mode_out = ask_claude._build_prompt(
            "Write a status brief", None, config, _profile(), mode, None)
        assert first and mode_out == mode
        assert ("<plan_mode>" in prompt) is planned, mode
