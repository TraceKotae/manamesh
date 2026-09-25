"""pytest path shim for obsidianai's bare-import, dual-cwd layout.

The app uses BARE top-level imports (``from config import Settings``,
``from vault_profiles import VaultProfile``) and the worker adds its own
top-level package roots (``from claude.prompt import ...``,
``from vault.git_ops import ...``). In production entrypoint.sh runs each
process with ``PYTHONPATH=/app/worker:/app`` so both the backend root
(``src/``) and the worker root (``src/worker/``) are importable.

These tests cover PURE functions only — no network, no subprocess — but
their modules still import their siblings, so the same two roots must be
on ``sys.path``. We insert them here (idempotently) rather than relying
on a PYTHONPATH the test runner may or may not set, so a bare
``pytest tests/`` also works. The CI gate runs:

    cd app/obsidianai/src && PYTHONPATH=.:worker python -m pytest tests/ -q
"""
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent.parent          # app/obsidianai/src
_WORKER = _SRC / "worker"                               # app/obsidianai/src/worker

for _root in (_SRC, _WORKER):
    _p = str(_root)
    if _p not in sys.path:
        sys.path.insert(0, _p)

# The worker's vault/tree.py under the name ask_claude imports it by. Here the backend's
# src/vault wins the `vault` package name (test_ask_claude_readonly.py has the why), so
# the handler tests stub the worker's other vault.* modules; tree.py imports nothing of
# its siblings, so the real module is loaded by path instead — every test that imports
# ask_claude then draws with the code that ships.
import importlib.util as _ilu  # noqa: E402
import vault as _vault_pkg  # noqa: E402

if "vault.tree" not in sys.modules:
    _spec = _ilu.spec_from_file_location("vault.tree", _WORKER / "vault" / "tree.py")
    _tree = _ilu.module_from_spec(_spec)
    sys.modules["vault.tree"] = _tree
    _spec.loader.exec_module(_tree)
    _vault_pkg.tree = _tree
