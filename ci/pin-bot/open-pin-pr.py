#!/usr/bin/env python3
"""Custom-image digest pin-bot (ADR-0031, supersedes ADR-0025's manual two-PR cadence).

Runs as a GitLab CI ``<svc>:pin`` job right after ``<svc>:build`` pushes
``registry.manamesh.org/manamesh/manamesh/<img>:<short-sha>``. For the service named
in ``$SVC`` it:

  1. reads the just-built image digest from msa2's GitLab registry API (``JOB-TOKEN``),
  2. rewrites the matching ``<img>:<tag>@sha256:<digest>`` pin line(s) in this
     checkout's compose / CI files,
  3. if anything changed, opens/updates a **forge** MR ``pin/<svc>`` against ``main``.

A human merges the MR; the existing GitOps loop (ADR-0018) deploys it. The bot never
deploys and never merges — ``main`` is protected + gated. A no-op (already pinned to
this digest) opens no MR.

**Two instances, one direction** (ADR-0070 §8, 2026-08-09). The job runs on msa2 because
only on-mesh CI can read the mesh-only registry, and it is msa2's build that triggers it.
The MR goes to the **forge**, because `manamesh/manamesh` on msa2 is now the forge's
push-mirror target: its `main` is force-updated from `architecture/manamesh`, so anything
merged there is overwritten unread. Authoring lives on the forge; msa2 only builds.

The GitHub App this bot used to authenticate as is gone, and so is the reason it existed:
GitHub suppresses workflow triggers on ``GITHUB_TOKEN`` pushes, so an App identity was the
only way a bot PR could trigger the gate. GitLab has no such rule — a project-access-token
MR fires the gate like any other — so the App, its JWT dance and the ``pyjwt[crypto]``
dependency all drop out. See ADR-0031's 2026-08-09 addendum.

Best-effort: the ``:pin`` jobs are ``allow_failure: true`` so a hiccup (or missing
credentials) never blocks the build that pushed the image — hand-pinning stays available
as the fallback.

Local dry-run (no forge creds needed):
    SVC=claude CI_COMMIT_SHORT_SHA=60e1bf40 PINBOT_GITLAB_TOKEN=<read_api> \\
        python3 ci/pin-bot/open-pin-pr.py --dry-run
    # or skip the registry too, to exercise the rewrite/no-op logic:
    SVC=claude CI_COMMIT_SHORT_SHA=60e1bf40 \\
        python3 ci/pin-bot/open-pin-pr.py --dry-run --digest sha256:<known>
"""

import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request

# The forge (architecture/manamesh on forgepi) — where the MR lands. Mesh-only; the job
# container resolves and reaches it from the `manamesh-ci` docker network.
FORGE_URL = os.environ.get("FORGE_URL", "https://forge.manamesh.org").rstrip("/")
FORGE_PROJECT = os.environ.get("FORGE_PROJECT", "architecture/manamesh")
REGISTRY = "registry.manamesh.org/manamesh/manamesh"

# Service -> {image: [files the image is pinned in]}. One MR per service. craig and
# craig-export are INDEPENDENT services: each pins only its own line in the shared
# app/craig/compose.yaml (repin()'s trailing-colon regex keeps `craig:` from matching
# `craig-export:`), so a craig-only or exporter-only change rebuilds+pins just that
# image — no cross-image coupling (ADR-0031; closes #344 Bug 2). This map is the single
# source of truth for pin locations.
PIN_MAP = {
    "claude": {"claude": ["app/claude/compose.yaml"]},
    "claude-usage": {"claude-usage": ["app/claude-usage/compose.yaml"]},
    "whisper": {"whisper": ["app/whisper/compose.yaml"]},
    "obsidianai": {"obsidianai": ["app/obsidianai/compose.yaml"]},
    "nextcloud": {"nextcloud": ["app/nextcloud/compose.yaml"]},
    "exit": {"exit": ["app/exit/compose.yaml"]},
    "dnd-worker": {"dnd-worker": ["ci/recording-pipeline.yml", "ci/recording-transcribe.yml", "ci/recording-meetings.yml", "app/dnd-worker/compose.yaml"]},
    "craig": {"craig": ["app/craig/compose.yaml"]},
    "craig-export": {"craig-export": ["app/craig/compose.yaml"]},
    # tts portal: ONE first-party image (the portal). The engine is upstream Kokoro, Renovate-pinned
    # (ADR-0043 amendment) — not pin-bot-managed.
    "tts-app": {"tts-app": ["app/tts/compose.yaml"]},
    # quartz-builder: CI-only image (no compose); its digest lives in the v5 publish template.
    "quartz-builder": {"quartz-builder": ["ci/quartz-publish-v5.yml"]},
}


def _api(url: str, headers: dict, data: bytes | None = None, method: str | None = None):
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode()
    return json.loads(body) if body else {}


# --- GitLab: resolve <img>:<tag> -> sha256 digest ------------------------------------

def registry_digest(img: str, tag: str) -> str:
    api = os.environ.get("CI_API_V4_URL", "https://gitlab.manamesh.org/api/v4").rstrip("/")
    proj = os.environ.get("CI_PROJECT_ID", "3")
    if os.environ.get("CI_JOB_TOKEN"):
        h = {"JOB-TOKEN": os.environ["CI_JOB_TOKEN"]}
    elif os.environ.get("PINBOT_GITLAB_TOKEN"):  # local dry-run: a read_api token
        h = {"PRIVATE-TOKEN": os.environ["PINBOT_GITLAB_TOKEN"]}
    else:
        sys.exit("pin-bot: no GitLab token (CI_JOB_TOKEN / PINBOT_GITLAB_TOKEN)")
    repos = _api(f"{api}/projects/{proj}/registry/repositories?per_page=100", h)
    rid = next((r["id"] for r in repos if r["path"].rsplit("/", 1)[-1] == img), None)
    if rid is None:
        sys.exit(f"pin-bot: no registry repository for image '{img}'")
    meta = _api(f"{api}/projects/{proj}/registry/repositories/{rid}/tags/{urllib.parse.quote(tag)}", h)
    digest = meta.get("digest", "")
    if not digest.startswith("sha256:"):
        sys.exit(f"pin-bot: no digest for {img}:{tag} (got {digest!r})")
    return digest


# --- rewrite the pin line(s) ---------------------------------------------------------

def repin(path: str, img: str, tag: str, digest: str) -> bool:
    """Repoint every ``<REGISTRY>/<img>:<anytag>@sha256:<any>`` in `path` to tag+digest.

    The trailing ``:`` in the pattern keeps ``craig`` from matching ``craig-export``.
    Returns True if the file changed.
    """
    with open(path) as f:
        text = f.read()
    pat = re.compile(rf"({re.escape(REGISTRY)}/{re.escape(img)}:)[^@\s]+@sha256:[0-9a-f]+")
    new = pat.sub(rf"\g<1>{tag}@{digest}", text)
    if new == text:
        return False
    with open(path, "w") as f:
        f.write(new)
    return True


# --- the forge: push the branch, open/refresh the MR ---------------------------------

def forge_push_url(token: str) -> str:
    """`git push` URL carrying the project access token. The token is a MASKED CI
    variable, so GitLab redacts it from the job log if git ever echoes this back."""
    scheme, _, rest = FORGE_URL.partition("://")
    return f"{scheme}://pinbot:{urllib.parse.quote(token, safe='')}@{rest}/{FORGE_PROJECT}.git"


def forge_open_or_get_mr(token: str, branch: str, title: str, body: str) -> str:
    h = {"PRIVATE-TOKEN": token, "Content-Type": "application/json"}
    proj = urllib.parse.quote(FORGE_PROJECT, safe="")
    q = urllib.parse.urlencode({"source_branch": branch, "target_branch": "main",
                                "state": "opened"})
    existing = _api(f"{FORGE_URL}/api/v4/projects/{proj}/merge_requests?{q}", h)
    if existing:  # force-push already refreshed it
        return existing[0]["web_url"]
    out = _api(f"{FORGE_URL}/api/v4/projects/{proj}/merge_requests", h,
               data=json.dumps({"source_branch": branch, "target_branch": "main",
                                "title": title, "description": body,
                                "remove_source_branch": True}).encode(),
               method="POST")
    return out["web_url"]


def _git(*args):
    subprocess.run(["git", *args], check=True)


def main():
    svc = os.environ["SVC"]
    if svc not in PIN_MAP:
        sys.exit(f"pin-bot: unknown SVC '{svc}' (known: {sorted(PIN_MAP)})")
    tag = os.environ["CI_COMMIT_SHORT_SHA"]
    dry = "--dry-run" in sys.argv
    override = next((a.split("=", 1)[1] if "=" in a else sys.argv[sys.argv.index("--digest") + 1]
                     for a in sys.argv if a.startswith("--digest")), None)

    changed, summary = False, []
    for img, files in PIN_MAP[svc].items():
        digest = override or registry_digest(img, tag)
        for path in files:
            if repin(path, img, tag, digest):
                changed = True
        summary.append(f"- `{img}` → `{tag}@{digest}`")

    if not changed:
        print(f"pin-bot: {svc} already pinned to {tag} — nothing to do")
        return
    if dry:
        print(f"pin-bot (dry-run): would open/update pin/{svc}:\n" + "\n".join(summary))
        subprocess.run(["git", "--no-pager", "diff"])
        return

    # Credentials are a prerequisite (ADR-0031); absent ⇒ clean skip (hand-pin fallback).
    token = os.environ.get("PINBOT_FORGE_TOKEN")
    if not token:
        print("pin-bot: WARNING PINBOT_FORGE_TOKEN not set — skipping MR (hand-pin remains the fallback)")
        return

    branch = f"pin/{svc}"
    _git("config", "user.name", "manamesh-pinbot")
    _git("config", "user.email", "pinbot@manamesh.org")
    _git("checkout", "-B", branch)
    _git("commit", "-am", f"chore(pin): {svc} → {tag}")
    _git("remote", "add", "forge", forge_push_url(token))
    _git("push", "-f", "forge", branch)
    body = (f"Automated digest pin (ADR-0031). Built by {os.environ.get('CI_PIPELINE_URL', 'CI')}.\n\n"
            + "\n".join(summary) + "\n\nMerge to roll out via the GitOps deploy loop.")
    print(f"pin-bot: {forge_open_or_get_mr(token, branch, f'chore(pin): {svc} images → {tag}', body)}")


if __name__ == "__main__":
    main()
