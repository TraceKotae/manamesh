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
