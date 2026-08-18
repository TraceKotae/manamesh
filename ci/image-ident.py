#!/usr/bin/env python3
"""image-ident — resolve what a digest bump REALLY is, and say so on the PR.

The scar this closes: a `:latest@sha256:…` bump shows only hex in the diff, but the
digest can be anything from a same-version rebuild to a major jump — netbird's
2026-07-20 "digest bump" was secretly 0.73.2 -> 0.74.7 across 26 pods, and the same
class struck again on #708 (0.75.0 -> 0.76.1 in digest clothing; this script's maiden
run is what caught it). update-guide.md step 2 says "resolve it against the registry";
this is that step, mechanized (ADR-0065 roadmap item 1).

Two resolution strategies, in order:
  1. Config identity (the version-parity path): every *_VERSION env var + the
     org.opencontainers.image.version label of the linux/amd64 config blob. Works for
     images that ship version metadata (kokoro does).
  2. docker.io tag reverse-lookup (hub.docker.com API): which version tags point at
     this digest right now. This is the ONLY signal netbird offers — its config blob
     carries zero VERSION envs and zero OCI labels, which is exactly why a netbird
     digest can never be proven version-invariant and why the jump was invisible to a
     human reading the diff.
Anything still unresolved is reported as unresolvable — the honest verdict IS the
signal (treat the MR as needing human review; invariance widens only on proof).

Registries: docker.io + ghcr.io (anonymous pull tokens). Others report unresolvable.

Modes:
  git diff … | ci/image-ident.py            # markdown report to stdout (local use)
  git diff … | ci/image-ident.py --mr N     # the same report, upserted as ONE sticky
                                            # NOTE (marker-keyed) on forge MR N; needs
                                            # IMAGE_IDENT_TOKEN, plus CI_API_V4_URL and
                                            # CI_PROJECT_ID when running in CI.
Resolution failures never exit non-zero in --mr mode (the note is informational, never a
gate); plumbing failures (cannot post the note) do — and the gate job carries
allow_failure so even that is a warning, never a merge verdict.

BOTH modes read the diff from stdin. The GitHub port fetched it from the API; the forge
port does not, because it does not have to — the runner has a checkout, so git produces
the diff locally. That also sidesteps a measured limit: CI_JOB_TOKEN answers 404 on
/merge_requests/:iid/changes and 401 on posting a note (2026-08-10), so the API is used
for exactly one thing here, and the credential it needs is only note-write.
"""

import json
import os
import re
import sys
import urllib.error
import urllib.request

MARKER = "<!-- image-ident -->"
ACCEPT = ",".join((
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
))
# `image:` (compose) and `FROM` (Dockerfile; optional stage alias) with a pinned digest.
LINE = re.compile(
    r"^([+-])\s*(?:image:\s*|FROM\s+)(\S+?)@(sha256:[0-9a-f]{64})\s*(?:AS\s+\S+\s*)?$",
    re.M | re.I,
)


def http_json(url, headers=None, accept_raw=False):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read()
    return body.decode() if accept_raw else json.loads(body)


def split_ref(ref):
    """'netbirdio/netbird:latest' -> ('docker.io', 'netbirdio/netbird')
    'ghcr.io/remsky/kokoro-fastapi-cpu:latest' -> ('ghcr.io', 'remsky/kokoro-fastapi-cpu')
    Bare names gain library/ on docker.io."""
    first = ref.split("/")[0]
    if "/" in ref and ("." in first or ":" in first):
        host, _, path = ref.partition("/")
    else:
        host, path = "docker.io", ref
    repo = path.rsplit(":", 1)[0] if ":" in path.split("/")[-1] else path
    if host == "docker.io" and "/" not in repo:
        repo = "library/" + repo
    return host, repo


def pull_token(host, repo):
    if host == "docker.io":
        url = ("https://auth.docker.io/token?service=registry.docker.io"
               "&scope=repository:%s:pull" % repo)
    elif host == "ghcr.io":
        url = "https://ghcr.io/token?service=ghcr.io&scope=repository:%s:pull" % repo
    else:
        return None
    return http_json(url)["token"]


def config_identity(host, repo, digest):
    """{'FOO_VERSION': …, '_oci_version': …} from the linux/amd64 config blob, or None."""
    try:
        reg = "https://registry-1.docker.io" if host == "docker.io" else "https://" + host
        h = {"Authorization": "Bearer " + pull_token(host, repo), "Accept": ACCEPT}
        man = http_json("%s/v2/%s/manifests/%s" % (reg, repo, digest), h)
        if "manifests" in man:
            sub = next((m["digest"] for m in man["manifests"]
                        if m.get("platform", {}).get("architecture") == "amd64"
                        and m.get("platform", {}).get("os") == "linux"), None)
            if sub is None:
                return None
            man = http_json("%s/v2/%s/manifests/%s" % (reg, repo, sub), h)
        cfg = http_json("%s/v2/%s/blobs/%s" % (reg, repo, man["config"]["digest"]), h)
        conf = cfg.get("config") or {}
        ident = {kv.split("=", 1)[0]: kv.split("=", 1)[1]
                 for kv in (conf.get("Env") or []) if "=" in kv}
        ident = {k: v for k, v in ident.items() if k.endswith("VERSION")}
        labels = conf.get("Labels") or {}
        for key, name in (("org.opencontainers.image.version", "_oci_version"),
                          ("org.opencontainers.image.revision", "_oci_revision"),
                          ("org.opencontainers.image.created", "_oci_created")):
            if labels.get(key):
                ident[name] = labels[key]
        return ident or None
    except Exception:
        return None


def hub_tags(repo, digests, max_pages=10):
    """docker.io only: {digest: [version tags]} via the Hub API (index digests)."""
    found = {d: [] for d in digests}
    url = "https://hub.docker.com/v2/repositories/%s/tags?page_size=100" % repo
    try:
        pages = 0
        while url and pages < max_pages:
            data = http_json(url)
            for t in data.get("results", []):
                if t.get("digest") in found and t["name"] != "latest":
                    found[t["digest"]].append(t["name"])
            if all(found.values()):
                break
            url = data.get("next")
            pages += 1
    except Exception:
        pass
    return found


def version_of(ident):
    """The displayable version claim of one identity dict, or None."""
    if not ident:
        return None
    vals = sorted({v for k, v in ident.items()
                   if k == "_oci_version" or k.endswith("VERSION")})
    return ", ".join(vals) if vals else None


def verdict(host, repo, old, new):
    a, b = config_identity(host, repo, old), config_identity(host, repo, new)
    va, vb = version_of(a), version_of(b)
    how = "config identity"
    if (va is None or vb is None) and host == "docker.io":
        tags = hub_tags(repo, [old, new])
        ta, tb = ", ".join(sorted(tags[old])), ", ".join(sorted(tags[new]))
        if ta or tb:
            va, vb = va or ta or None, vb or tb or None
            how = "hub tag reverse-lookup"
    if va and vb:
        if va == vb:
            return "✅ version-invariant: stays **%s** (%s)" % (va, how)
        return "⚠️ **%s → %s** (%s) — a version move in digest clothing; read the release notes" % (va, vb, how)
    missing = " / ".join(w for w, v in (("old", va), ("new", vb)) if not v)
    return "❓ unresolvable (%s side has no version signal) — needs human review; invariance is proven, never assumed" % missing


def scan(diff):
    """{(ref_base): {'-': set(digests), '+': set(digests)}} from a unified diff."""
    pairs = {}
    for sign, ref, digest in LINE.findall(diff):
        pairs.setdefault(ref, {"-": set(), "+": set()})[sign].add(digest)
    return pairs


def report(diff):
    rows = []
    for ref, sides in sorted(scan(diff).items()):
        gone, came = sides["-"] - sides["+"], sides["+"] - sides["-"]
        if not gone or not came:
            continue   # add-only / remove-only / reshuffle — nothing to compare
        host, repo = split_ref(ref)
        for old in sorted(gone):
            for new in sorted(came):
                v = (verdict(host, repo, old, new) if host in ("docker.io", "ghcr.io")
                     else "❓ unresolvable (registry %s unsupported)" % host)
                rows.append("| `%s` | `%s` | `%s` | %s |"
                            % (ref, old[7:19], new[7:19], v))
    if not rows:
        return None
    return "\n".join([
        MARKER,
        "**What these digest bumps really are** (`ci/image-ident.py`, ADR-0065):",
        "",
        "| image | old | new | verdict |",
        "|---|---|---|---|",
        *rows,
    ])


def forge(api, token, path, method="GET", body=None):
    """One project-scoped forge call. `api` already ends at /projects/:id, so a call site
    cannot accidentally address another project (house convention)."""
    req = urllib.request.Request(
        api + path, method=method,
        headers={"PRIVATE-TOKEN": token, "Content-Type": "application/json"},
        data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
    return json.loads(data) if data.strip() else {}


def main():
    body = report(sys.stdin.read())
    if "--mr" not in sys.argv:
        print(body if body else "no compared digest pairs found")
        return
    iid = int(sys.argv[sys.argv.index("--mr") + 1])
    if body is None:
        # Not silence-by-accident: the path filter fires on any compose/Dockerfile edit,
        # and most of those carry no compared digest pair at all. Say so in the log.
        print("no compared digest pairs in this diff — nothing to say")
        return
    api = "%s/projects/%s" % (os.environ.get("CI_API_V4_URL",
                                             "https://forge.manamesh.org/api/v4"),
                              os.environ.get("CI_PROJECT_ID", "1"))
    token = os.environ["IMAGE_IDENT_TOKEN"]
    # Marker-keyed upsert, the sticky-comment property carried over: a Renovate force-push
    # re-runs this job, and the verdict must REPLACE its predecessor rather than stack.
    existing = next((n for n in forge(api, token,
                                      "/merge_requests/%d/notes?per_page=100" % iid)
                     if MARKER in (n.get("body") or "")), None)
    if existing:
        forge(api, token, "/merge_requests/%d/notes/%d" % (iid, existing["id"]),
              method="PUT", body={"body": body})
    else:
        forge(api, token, "/merge_requests/%d/notes" % iid,
              method="POST", body={"body": body})
    print(body)


if __name__ == "__main__":
    main()
