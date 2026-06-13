"""git_ops credential-scrubbing tests — the 2026-06-13 token-leak regression.

A timed-out read-only-mount clone left origin pointing at the AUTHED url, so the
next pull double-injected the token (`https://oauth2:T@oauth2:T@host`). The
anchored URL regex only scrubs the cred right after `https://`, so the second
copy leaked into the pod log. sanitize_git_error now scrubs the LITERAL token
value first, so no URL shape can leak it.

git_ops lives under worker/vault/, but the backend's src/vault/ shadows the
`vault` package under the test's src-first sys.path — so load the module by file
path to test it unambiguously.
"""
import importlib.util
from pathlib import Path

_GITOPS = Path(__file__).resolve().parents[1] / "worker" / "vault" / "git_ops.py"
_spec = importlib.util.spec_from_file_location("obsidianai_git_ops", _GITOPS)
git_ops = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(git_ops)
sanitize_git_error = git_ops.sanitize_git_error

_TOK = "glpat-SECRET123456789abcdef"


def test_scrubs_normal_token_url(monkeypatch):
    monkeypatch.setenv("OBSIDIANAI_GITLAB_TOKEN", _TOK)
    msg = f"fatal: unable to access 'https://oauth2:{_TOK}@gitlab.manamesh.org/x.git/'"
    out = sanitize_git_error(msg)
    assert _TOK not in out
    assert "***" in out


def test_scrubs_double_injected_token(monkeypatch):
    # The exact shape that leaked: the anchored regex collapses only the FIRST
    # `https://user:pass@`, so the literal-token pass must catch the second copy.
    monkeypatch.setenv("OBSIDIANAI_GITLAB_TOKEN", _TOK)
    msg = (
        "fatal: unable to access "
        f"'https://oauth2:{_TOK}@oauth2:{_TOK}@gitlab.manamesh.org/x.git/'"
    )
    assert _TOK not in sanitize_git_error(msg)


def test_scrubs_any_glpat_token_even_when_not_env(monkeypatch):
    # 2026-06-13 residual: a stale clone's origin held an OLD (rotated) token that
    # the env-token scrub (now the NEW token) missed. The glpat- regex catches any.
    monkeypatch.setenv("OBSIDIANAI_GITLAB_TOKEN", "glpat-CURRENTtokenvalue00")
    old = "glpat-OLDrevoked0123456789ab"
    msg = f"fatal: unable to access 'https://oauth2:{old}@gitlab.manamesh.org/x.git/'"
    assert old not in sanitize_git_error(msg)


def test_noop_without_token(monkeypatch):
    monkeypatch.delenv("OBSIDIANAI_GITLAB_TOKEN", raising=False)
    msg = "fatal: some unrelated git error with no credentials"
    assert sanitize_git_error(msg) == msg
