"""SilverBullet's accounts and spaces, declared and asserted (ADR-0091; hosts/msa2/silverbullet-users.nix).

Runs ON msa2 as root: `python3 check.py < bundle.json`. stdin is the bundle the unit built from the repo:
{"users": {name: {"email", "fullName", "enabled"}}, "spaces": {name: {"binding", "members", and for a
space kept equal with a repository: "folder", "sync": {"url", "branch", "pullIntervalSecs", and when that
repository has moved, "formerly": the address it had}}},
"provider_id": <uuid>, "issuer": <url>, "password_file": <path>, "address": <the pod's address>,
"seat": <the command that runs a program inside the server's seat>}; a rig adds "port" (the TLS front's,
where the pod's is 443) and "data_dir" (the data folder, where the pod's is /data). It signs in as the local
administrator `admin` through the pod's nginx — the name silverbullet.manamesh.org led to the pod's
docker address, so the request is the one a browser makes — with curl's own cookie jar in a temp dir, and
the password handed to curl on stdin, never on a command line. An argument it does not know is a refusal
(exit 2), never something to drop.

What it does, one line per verdict (OK / CONVERGED / NOTE / FAIL / DEFER):
  1. waits up to READY_BUDGET for /.ping, then signs in as `admin`; a pod that does not answer is a DEFER
     with exit 0 (the backup job stops it nightly, and a pod that is down is the Gatus row's to report);
  2. asserts the single sign-on the setup seat wrote: enabled, active, the declared provider id and issuer;
  3. creates each declared account missing — signing in through Authentik, bound at the first sign-in to
     the person whose address it expects — (a NOTE), and converges each one's `disabled` from `enabled`;
  4. asserts: every account is `admin` or declared — an account no entry declares reds, whoever made it
     (Daniel, 2026-09-28: SilverBullet's access is declared, like Authentik's); `admin` is the only
     administrator and the only one with a password; every declared account signs in through the declared
     provider and expects the declared address; nobody holds an API token (a token skips Authentik);
  5. asserts: every space is declared — one made in the Dashboard reds like an account made there;
  6. for each declared space, in this order:
       a. one kept equal with a repository has its folder made first: a clone of that repository, made
          INSIDE the server's seat (`seat`), where git has the GitLab token and Git LFS — SilverBullet
          itself never clones, it adopts the clone it finds (2.11.1; measured in a rig, 2026-10-05). A
          folder that is there is never touched: it is asserted — a repository whose root it is, the
          declared origin and branch, and Git LFS's hooks when it routes a file to LFS. One origin beside
          the declared one is no failure: the address the declaration names as the repository's former
          one (`formerly`) — a repository that moved, which step d follows;
       b. the space is created when missing (a NOTE) and asserted: its binding and folder, closed to
          visitors, no shell, not read-only, running. A binding or folder that differs is a FAIL, never
          rewritten: which hostname leads to which folder is a person's decision;
       c. its hostname is asked, without a login, which space answers there — Notes answers on every
          hostname no space is bound to, so only the name the sign-in page gives proves the binding (the
          app's manifest gave it too until 2.12.0, which hands that to nobody who is not signed in). A
          page that names no space is a FAIL of its own wording: the check could not look;
       d. Git sync is connected when it never was, when its interval differs, or when it leads to the
          repository's declared former address — the Dashboard's own draft, check and apply, with the
          server's credentials — and asserted. A sync someone paused, or one that leads anywhere else,
          is a FAIL. A MOVE IS THE SERVER'S TO MAKE, never this script's: its apply writes the new
          address into the clone's origin and keeps a fingerprint of the connection, and it refuses
          every later sync of a clone whose origin was changed any other way (2.12.1,
          multi/git_connection.rs `configure`, revisions/keys.rs `checked_envs_for_mode`). Its check
          comes first — the new address reached, pushed to in a dry run, its history the clone's own —
          and a check that fails leaves clone and sync where they were. After the apply the clone is
          read again: an origin the server did not move is a FAIL;
       e. its members are converged to the declared, enabled accounts, each a writer, and asserted.

Exit 0 = every line OK/CONVERGED/NOTE, or a DEFER; exit 1 = at least one FAIL; exit 2 = arguments refused.

`--self-test` (no SilverBullet — the forge gate runs it, ci/forge-gate.yml `silverbullet-users`): fires
every branch of the pure verdicts below on seeded inputs and exits 1 naming any that misbehaves.
"""

import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time

HOST = "silverbullet.manamesh.org"
READY_BUDGET = 180  # seconds; the unit's start timeout allows for it, a clone and a connection check
FAILED, DEFERRED = [], []


def say(verdict: str, line: str) -> None:
    print(f"{verdict} {line}", flush=True)
    if verdict == "FAIL":
        FAILED.append(line)
    if verdict == "DEFER":
        DEFERRED.append(line)


# ---- the pure verdicts (fired by --self-test) --------------------------------------------------------

def sso_verdict(status: dict, provider_id: str, issuer: str) -> tuple[str, str]:
    """GET /.dashboard/api/admin/authentication -> is the declared provider the one signing people in."""
    active = status.get("active") or {}
    if not status.get("enabled") or not active:
        return "FAIL", "single sign-on is not enabled — the setup seat writes it at every start (app/silverbullet/compose.yaml)"
    if active.get("providerId") != provider_id or active.get("issuer") != issuer:
        return "FAIL", (f"single sign-on names provider {active.get('providerId')!r} at {active.get('issuer')!r}, "
                        f"not the declared {provider_id!r} at {issuer!r}")
    return "OK", f"single sign-on through {issuer} (provider {provider_id})"


def account_plan(listed: dict, declared: dict) -> tuple[list[str], dict[str, bool]]:
    """-> (declared accounts to create, name -> the `disabled` value to set) for what differs."""
    create = sorted(n for n in declared if n not in listed)
    toggle = {n: not d["enabled"] for n, d in declared.items()
              if n in listed and bool(listed[n].get("disabled")) != (not d["enabled"])}
    return create, toggle


def account_verdicts(listed: dict, declared: dict, provider_id: str) -> list[tuple[str, str]]:
    """Every account against the declaration, as GET /.dashboard/api/admin/users lists them."""
    out = []
    undeclared = sorted(n for n in listed if n != "admin" and n not in declared)
    if undeclared:
        out.append(("FAIL", f"accounts no entry declares: {undeclared} — declare them in "
                            "hosts/msa2/silverbullet-users.nix, or delete them in the Dashboard as admin"))
    else:
        out.append(("OK", f"every account is declared ({len(declared)} declared, and admin)"))
    admins = sorted(n for n, u in listed.items() if u.get("admin"))
    out.append(("OK", "admin is the only administrator") if admins == ["admin"] else
               ("FAIL", f"administrators: {admins} — admin alone may be one"))
    local = sorted(n for n, u in listed.items() if u.get("loginMethod") != "sso")
    out.append(("OK", "admin is the only account with a password") if local == ["admin"] else
               ("FAIL", f"accounts with a password: {local} — only admin may have one; people sign in through Authentik"))
    wrong = []
    for name, d in sorted(declared.items()):
        sso = (listed.get(name) or {}).get("sso") or {}
        if name in listed and (sso.get("providerId") != provider_id or sso.get("expectedEmail") != d["email"]):
            wrong.append(f"{name} (provider {sso.get('providerId')!r}, expects {sso.get('expectedEmail')!r})")
    out.append(("FAIL", f"accounts that do not sign in as declared: {wrong} — the binding cannot be changed; "
                        "delete the account in the Dashboard and let the next run create it") if wrong else
               ("OK", "every declared account signs in through the declared provider, expecting the declared address"))
    tokens = sorted(n for n, u in listed.items() if u.get("tokens"))
    out.append(("FAIL", f"API tokens held by {tokens} — a token skips Authentik; revoke them in the Dashboard")
               if tokens else ("OK", "no API token on any account"))
    return out


def wanted_members(space: dict, users: dict) -> dict:
    """A space's members as the server takes them: its declared members that are enabled accounts."""
    return {n: {"role": "write"} for n in sorted(space["members"]) if users[n]["enabled"]}


def members_verdict(name: str, members: dict, space: dict, users: dict) -> tuple[str, str]:
    held = {n: (m or {}).get("role", "write") for n, m in (members or {}).items()}
    want = {n: "write" for n in wanted_members(space, users)}
    if held == want:
        return "OK", f"{name!r}: its members are the declared, enabled accounts, each a writer ({sorted(want)})"
    return "FAIL", f"{name!r}: its members are {held}, not {want}"


def spaces_found(listed: dict, declared: dict) -> tuple[list[tuple[str, str]], dict[str, str], list[str]]:
    """Every space against the declaration, as GET /.dashboard/api/admin/spaces lists them, by name:
    -> (verdicts, name -> id for each declared space that is there once, the declared ones missing)."""
    by_name: dict[str, list[str]] = {}
    for sid, s in listed.items():
        by_name.setdefault(s.get("name"), []).append(sid)
    out, ids, missing = [], {}, []
    undeclared = sorted(str(n) for n in by_name if n not in declared)
    if undeclared:
        out.append(("FAIL", f"spaces no entry declares: {undeclared} — declare them in "
                            "hosts/msa2/silverbullet-users.nix, or delete them in the Dashboard as admin"))
    else:
        out.append(("OK", f"every space is declared ({len(declared)} declared)"))
    for name in sorted(declared):
        held = by_name.get(name, [])
        if len(held) > 1:
            out.append(("FAIL", f"{name!r} is {len(held)} spaces ({sorted(held)}) — one name, one space"))
        elif held:
            ids[name] = held[0]
        else:
            missing.append(name)
    return out, ids, missing


def space_verdict(name: str, listed: dict, declared: dict) -> tuple[str, str]:
    """One space as listed against its entry. Nothing here is converged: a binding or a folder that
    differs decides which hostname leads to which pages, and that is declared by a person."""
    wrong = []
    if listed.get("binding") != declared["binding"]:
        wrong.append(f"binding {listed.get('binding')!r}, declared {declared['binding']!r}")
    if "folder" in declared and listed.get("folder") != declared["folder"]:
        wrong.append(f"folder {listed.get('folder')!r}, declared {declared['folder']!r}")
    if "sync" in declared and listed.get("revisions") != "managed":
        wrong.append(f"history {listed.get('revisions')!r} — Git sync needs it managed")
    if listed.get("access") != "none":
        wrong.append(f"open to visitors ({listed.get('access')!r})")
    if listed.get("readOnly"):
        wrong.append("read-only")
    if (listed.get("shell") or {}).get("enabled"):
        wrong.append("shell commands on")
    state = listed.get("status") or {}
    if state.get("state") != "running":
        wrong.append(f"not running ({state.get('state')!r}: {state.get('reason', 'no reason given')})")
    if wrong:
        return "FAIL", f"{name!r} is not as declared: " + "; ".join(wrong)
    return "OK", f"{name!r}: bound to {declared['binding']}, closed to visitors, no shell, running"


# Where the sign-in page says which space it is for: an attribute of its own, its value HTML-escaped
# (upstream's client/.client/auth.html; the server's own tests hold it — handlers/auth.rs, the same at
# 2.11.1 and 2.12.0).
SPACE_NAME = re.compile(r'data-space-name="([^"]*)"')


def binding_verdict(name: str, where: str, code: int, page) -> tuple[str, str]:
    """A declared name's sign-in page, as anyone gets it -> does the declared space answer there. Three
    answers: the declared space; another space; and a page that names none — which is this check unable
    to look, and is said as that, never as a binding that is wrong and never as fine."""
    named = SPACE_NAME.search(page) if isinstance(page, str) else None
    if code != 200 or named is None:
        return "FAIL", (f"{name!r}: which space answers at {where} was not read — its sign-in page (/.auth) "
                        f"answered {code}" + ("" if named else " and names no space"))
    answered = html.unescape(named.group(1))
    if answered == name:
        return "OK", f"{name!r}: {where} answers as it"
    return "FAIL", (f"{name!r}: {where} answers as {answered!r}, not as it — a hostname no space is bound to "
                    "is answered by the space at /")


def space_body(name: str, declared: dict, users: dict) -> dict:
    """What creates a declared space that is missing. One kept equal with a repository is made over
    the clone that is already in its folder, so it gets no first page of the server's own."""
    body = {"name": name, "binding": declared["binding"], "revisions": "managed", "access": "none",
            "members": wanted_members(declared, users)}
    if "folder" in declared:
        body["folder"] = declared["folder"]
    if "sync" in declared:
        body["seedIndex"] = False
    return body


def clone_plan(name: str, facts: dict, declared: dict, data_dir: str = "/data") -> tuple[str, str]:
    """A synced space's folder, as the seat reports it (`clone_facts`) -> ("ok" | "clone" | "move" |
    "fail", line). A folder that is there is never changed here: whatever is wrong with it is said, and a
    person looks. `move` is a clone right in everything but its origin, which is the address the
    declaration names as the repository's former one: Git sync's own apply moves it (`ensure_sync`)."""
    path = f"{data_dir}/{declared['folder']}"
    sync = declared["sync"]
    if facts.get("exists") != "yes" or (facts.get("empty") == "yes" and facts.get("repo") != "yes"):
        return "clone", f"{name!r}: no folder at {path} yet"
    if facts.get("repo") != "yes":
        return "fail", f"{name!r}: {path} holds files and is not a repository — nothing was changed"
    wrong = []
    if facts.get("toplevel") != path:
        wrong.append(f"its repository's root is {facts.get('toplevel')!r}: SilverBullet syncs only a space "
                     "whose folder is the root")
    moved = bool(sync.get("formerly")) and facts.get("origin") == sync["formerly"] != sync["url"]
    if facts.get("origin") != sync["url"] and not moved:
        wrong.append(f"its origin is {facts.get('origin')!r}, declared {sync['url']!r}")
    if facts.get("branch") != sync["branch"]:
        wrong.append(f"it is on {facts.get('branch')!r}, declared {sync['branch']!r}")
    if facts.get("lfs") == "yes" and facts.get("hooks") != "yes":
        wrong.append("it routes files to Git LFS and has no pre-push hook: a push would upload no file")
    if wrong:
        return "fail", f"{name!r}: the clone at {path} is not as declared — " + "; ".join(wrong)
    if moved:
        return "move", (f"{name!r}: {path} is a clone of {sync['formerly']}, the address this repository had "
                        f"before it moved to {sync['url']}")
    return "ok", (f"{name!r}: {path} is a clone of {sync['url']} on {sync['branch']}"
                  + (", with Git LFS's hooks" if facts.get("lfs") == "yes" else ""))


def clone_failure(stderr: str) -> tuple[str, str]:
    """git's words for a clone that failed -> DEFER when the repository's server was away, else FAIL."""
    words = stderr.strip().splitlines()
    first = (words[0] if words else "git said nothing")[:200]
    away = ("could not resolve host", "failed to connect", "timed out", "connection refused",
            "operation too slow", "returned error: 502", "returned error: 503", "returned error: 504")
    if any(a in stderr.lower() for a in away):
        return "DEFER", f"the repository's server did not answer ({first}) — no folder made; the next run tries again"
    return "FAIL", f"the clone failed ({first}) — no folder made"


def sync_plan(name: str, status: dict, sync: dict) -> tuple[str, str]:
    """GET /.dashboard/api/admin/spaces/<id>/git against the declaration -> ("ok" | "connect" | "fail", line).
    Only a sync that was never connected, whose interval differs, or that leads to the repository's
    declared former address is connected here."""
    if status.get("paused"):
        return "fail", f"{name!r}: Git sync is paused — resume it in the Dashboard, or say here why it rests"
    mode = status.get("credentialMode")
    if mode == "off":
        return "connect", f"{name!r}: Git sync was never connected"
    if mode != "manual":
        return "fail", f"{name!r}: Git sync runs in mode {mode!r} — the declared one is the server's credentials"
    moved = (bool(sync.get("formerly")) and status.get("remoteUrl") == sync["formerly"] != sync["url"]
             and status.get("branch") == sync["branch"])
    if (status.get("remoteUrl") != sync["url"] or status.get("branch") != sync["branch"]) and not moved:
        return "fail", (f"{name!r}: Git sync leads to {status.get('remoteUrl')!r} on {status.get('branch')!r}, "
                        f"declared {sync['url']!r} on {sync['branch']!r}")
    if not status.get("enabled"):
        return "fail", f"{name!r}: Git sync is connected and not enabled"
    if moved:
        return "connect", (f"{name!r}: Git sync leads to {sync['formerly']!r}, the address this repository had "
                           f"before it moved to {sync['url']!r}")
    if status.get("pullIntervalSecs") != sync["pullIntervalSecs"]:
        return "connect", (f"{name!r}: Git sync looks every {status.get('pullIntervalSecs')} s, declared "
                           f"{sync['pullIntervalSecs']} s")
    return "ok", (f"{name!r}: Git sync with {sync['url']} on {sync['branch']}, the server's credentials, "
                  f"its own look every {sync['pullIntervalSecs']} s")


def connection_verdict(name: str, test: dict) -> tuple[str, str]:
    """The Dashboard's connection check on a draft -> ("apply" | "defer" | "fail", line)."""
    test = test or {}
    kind = test.get("kind")
    if kind == "unreachable":
        return "defer", f"{name!r}: the repository's server did not answer the connection check — not connected; the next run tries again"
    if kind not in ("ok", "behind") or not test.get("reachable"):
        return "fail", f"{name!r}: the connection check answered {kind!r} ({str(test.get('message'))[:200]})"
    if test.get("unrelated"):
        return "fail", f"{name!r}: the folder's history and the repository's are unrelated — it is not a clone of it"
    if not test.get("writable"):
        return "fail", f"{name!r}: the repository can be read and not pushed ({str(test.get('message'))[:200]})"
    return "apply", f"{name!r}: the connection check passed ({kind}, {test.get('behind', 0)} behind, {test.get('ahead', 0)} ahead)"


def self_test() -> int:
    bad = []

    def expect(name, got, want):
        ok = got == want
        print(f"{'PASS' if ok else 'FAIL'} {name}" + ("" if ok else f" — got {got!r}, want {want!r}"), flush=True)
        if not ok:
            bad.append(name)

    pid, iss = "p-1", "https://i/"
    dec = {"daniel": {"email": "d@x", "fullName": "D", "enabled": True},
           "gone": {"email": "g@x", "fullName": "G", "enabled": False}}
    sso = lambda email: {"loginMethod": "sso", "sso": {"providerId": pid, "expectedEmail": email}}  # noqa: E731
    good = {"admin": {"admin": True, "loginMethod": "local"},
            "daniel": {**sso("d@x"), "disabled": False}, "gone": {**sso("g@x"), "disabled": True}}

    expect("sso: enabled and declared -> OK", sso_verdict({"enabled": True, "active": {"providerId": pid, "issuer": iss}}, pid, iss)[0], "OK")
    expect("sso: disabled -> FAIL", sso_verdict({"enabled": False, "active": {"providerId": pid, "issuer": iss}}, pid, iss)[0], "FAIL")
    expect("sso: none active -> FAIL", sso_verdict({"enabled": True, "active": None}, pid, iss)[0], "FAIL")
    expect("sso: another provider -> FAIL", sso_verdict({"enabled": True, "active": {"providerId": "p-2", "issuer": iss}}, pid, iss)[0], "FAIL")
    expect("sso: another issuer -> FAIL", sso_verdict({"enabled": True, "active": {"providerId": pid, "issuer": "https://i"}}, pid, iss)[0], "FAIL")

    expect("plan: nothing to do", account_plan(good, dec), ([], {}))
    expect("plan: a missing account is created", account_plan({"admin": good["admin"]}, dec), (["daniel", "gone"], {}))
    expect("plan: a turned-off entry disables", account_plan({**good, "gone": {**good["gone"], "disabled": False}}, dec), ([], {"gone": True}))
    expect("plan: a turned-on entry enables", account_plan({**good, "daniel": {**good["daniel"], "disabled": True}}, dec), ([], {"daniel": False}))

    verdicts = lambda listed: [v for v, _ in account_verdicts(listed, dec, pid)]  # noqa: E731
    expect("accounts: all as declared -> all OK", verdicts(good), ["OK"] * 5)
    expect("accounts: an undeclared one -> FAIL first", verdicts({**good, "eve": sso("e@x")})[0], "FAIL")
    expect("accounts: a second admin -> FAIL", verdicts({**good, "daniel": {**good["daniel"], "admin": True}})[1], "FAIL")
    expect("accounts: a password on a person -> FAIL", verdicts({**good, "daniel": {"loginMethod": "local"}})[2], "FAIL")
    expect("accounts: another provider -> FAIL", verdicts({**good, "daniel": {"loginMethod": "sso", "sso": {"providerId": "p-2", "expectedEmail": "d@x"}}})[3], "FAIL")
    expect("accounts: another address -> FAIL", verdicts({**good, "daniel": sso("D@x")})[3], "FAIL")
    expect("accounts: a token -> FAIL", verdicts({**good, "admin": {**good["admin"], "tokens": {"t": {}}}})[4], "FAIL")

    plain = {"binding": {"prefix": ""}, "members": ["daniel", "gone"]}
    twin = {"url": "https://g/x-sb.git", "branch": "main", "pullIntervalSecs": 3600}
    synced = {"binding": {"host": "sb-x.example"}, "members": ["daniel"], "folder": "spaces/x", "sync": twin}
    spaces = {"Notes": plain, "X": synced}

    expect("members: the enabled, declared writers", wanted_members(plain, dec), {"daniel": {"role": "write"}})
    member = lambda held: members_verdict("Notes", held, plain, dec)[0]  # noqa: E731
    expect("members: as declared -> OK", member({"daniel": {"role": "write"}}), "OK")
    expect("members: none -> FAIL", member({}), "FAIL")
    expect("members: a reader -> FAIL", member({"daniel": {"role": "read"}}), "FAIL")
    expect("members: a turned-off one kept -> FAIL", member({"daniel": {}, "gone": {}}), "FAIL")
    expect("members: an account of another space -> FAIL", members_verdict("X", {"daniel": {}, "gone": {}}, synced, {**dec, "gone": {**dec["gone"], "enabled": True}})[0], "FAIL")

    as_listed = lambda d, **over: {  # noqa: E731
        "name": "?", "binding": d["binding"], "folder": d.get("folder", "spaces/some-id"), "revisions": "managed",
        "access": "none", "readOnly": False, "shell": {"enabled": False}, "status": {"state": "running"}, **over}
    both = {"id-n": {**as_listed(plain), "name": "Notes"}, "id-x": {**as_listed(synced), "name": "X"}}
    found = spaces_found(both, spaces)
    expect("spaces: both there -> OK, both ids, none missing", ([v for v, _ in found[0]], found[1], found[2]), (["OK"], {"Notes": "id-n", "X": "id-x"}, []))
    found = spaces_found({"id-n": both["id-n"]}, spaces)
    expect("spaces: a declared one missing -> to create", (found[1], found[2]), ({"Notes": "id-n"}, ["X"]))
    expect("spaces: one nobody declared -> FAIL", spaces_found({**both, "id-e": {"name": "Eve's"}}, spaces)[0][0][0], "FAIL")
    found = spaces_found({**both, "id-2": {"name": "X"}}, spaces)
    expect("spaces: one name twice -> FAIL, and no id for it", ([v for v, _ in found[0]], found[1]), (["OK", "FAIL"], {"Notes": "id-n"}))

    one = lambda **over: space_verdict("X", as_listed(synced, **over), synced)[0]  # noqa: E731
    expect("space: as declared -> OK", one(), "OK")
    expect("space: Notes, whose folder nobody declared -> OK", space_verdict("Notes", as_listed(plain), plain)[0], "OK")
    expect("space: another hostname -> FAIL", one(binding={"host": "elsewhere.example"}), "FAIL")
    expect("space: bound to a path where a hostname is declared -> FAIL", one(binding={"prefix": ""}), "FAIL")
    expect("space: another folder -> FAIL", one(folder="spaces/y"), "FAIL")
    expect("space: history not managed -> FAIL", one(revisions="disabled"), "FAIL")
    expect("space: open to visitors -> FAIL", one(access="read"), "FAIL")
    expect("space: read-only -> FAIL", one(readOnly=True), "FAIL")
    expect("space: shell on -> FAIL", one(shell={"enabled": True}), "FAIL")
    expect("space: errored -> FAIL", one(status={"state": "errored", "reason": "space folder does not exist"}), "FAIL")
    expect("space: no status -> FAIL", one(status=None), "FAIL")

    signin = lambda n: (f'<title>Login to {n}</title>\n<div\n  id="root"\n  data-space-name="{n}"\n'  # noqa: E731
                        '  data-encryption-salt="c2FsdA=="\n></div>')
    bound = lambda code, page: binding_verdict("X & Y", "https://sb-x.example/", code, page)  # noqa: E731
    unread = lambda v: (v[0], "was not read" in v[1])  # noqa: E731
    expect("binding: the declared space answers, its name escaped in the page -> OK", bound(200, signin("X &amp; Y"))[0], "OK")
    expect("binding: another space answers -> FAIL, and names it",
           (lambda v: (v[0], "answers as 'Notes'" in v[1]))(bound(200, signin("Notes"))), ("FAIL", True))
    expect("binding: a nameless space answers -> FAIL as another space", unread(bound(200, signin(""))), ("FAIL", False))
    expect("binding: a page that names the space in its title alone -> FAIL as not read",
           unread(bound(200, "<title>Login to X &amp; Y</title>")), ("FAIL", True))
    expect("binding: a login asked for, as 2.12 answers for the manifest -> FAIL as not read", unread(bound(401, "Unauthorized")), ("FAIL", True))
    expect("binding: sent elsewhere -> FAIL as not read", unread(bound(302, "")), ("FAIL", True))
    expect("binding: the right page under another status -> FAIL as not read", unread(bound(503, signin("X &amp; Y"))), ("FAIL", True))
    expect("binding: nothing came back -> FAIL as not read", unread(bound(200, None)), ("FAIL", True))

    expect("create: a synced space is made over its folder, with no first page", space_body("X", synced, dec),
           {"name": "X", "binding": {"host": "sb-x.example"}, "revisions": "managed", "access": "none",
            "members": {"daniel": {"role": "write"}}, "folder": "spaces/x", "seedIndex": False})
    expect("create: a plain space names no folder", sorted(space_body("Notes", plain, dec)),
           ["access", "binding", "members", "name", "revisions"])

    clone = {"exists": "yes", "empty": "no", "repo": "yes", "toplevel": "/data/spaces/x",
             "origin": "https://g/x-sb.git", "branch": "main", "lfs": "yes", "hooks": "yes"}
    plan = lambda **over: clone_plan("X", {**clone, **over}, synced)[0]  # noqa: E731
    expect("clone: as declared -> ok", plan(), "ok")
    expect("clone: no folder -> clone", clone_plan("X", {"exists": "no"}, synced)[0], "clone")
    expect("clone: an empty folder -> clone", clone_plan("X", {"exists": "yes", "empty": "yes", "repo": "no"}, synced)[0], "clone")
    expect("clone: files and no repository -> fail", clone_plan("X", {"exists": "yes", "empty": "no", "repo": "no"}, synced)[0], "fail")
    expect("clone: nothing read back -> clone is NOT ok", clone_plan("X", {}, synced)[0], "clone")
    expect("clone: inside a larger repository -> fail", plan(toplevel="/data"), "fail")
    expect("clone: another origin -> fail", plan(origin="https://g/other.git"), "fail")
    expect("clone: another branch -> fail", plan(branch="side"), "fail")
    expect("clone: a detached head -> fail", plan(branch=""), "fail")
    expect("clone: LFS routed and no hook -> fail", plan(hooks="no"), "fail")
    expect("clone: no LFS, no hook -> ok", plan(lfs="no", hooks="no"), "ok")
    # a repository that moved: the declaration names the address it had, and only that one is followed
    there = {**twin, "url": "https://g/twins/x-sb.git", "formerly": "https://g/x-sb.git"}
    moved = {**synced, "sync": there}
    mplan = lambda **over: clone_plan("X", {**clone, **over}, moved)[0]  # noqa: E731
    expect("clone: at the declared former address -> move", mplan(), "move")
    expect("clone: at the new address, a former one declared -> ok", mplan(origin="https://g/twins/x-sb.git"), "ok")
    expect("clone: at a third address, a former one declared -> fail", mplan(origin="https://g/other.git"), "fail")
    expect("clone: at the former address on another branch -> fail", mplan(branch="side"), "fail")
    expect("clone: at the former address without its LFS hook -> fail", mplan(hooks="no"), "fail")
    expect("clone: at an old address no declaration names -> fail",
           clone_plan("X", clone, {**synced, "sync": {**twin, "url": "https://g/twins/x-sb.git"}})[0], "fail")
    expect("clone: the former address declared as the present one -> ok, nothing to move",
           clone_plan("X", clone, {**synced, "sync": {**twin, "formerly": twin["url"]}})[0], "ok")

    expect("clone failed: the server away -> DEFER", clone_failure("fatal: unable to access 'https://g/': Failed to connect to g port 443 after 3 ms")[0], "DEFER")
    expect("clone failed: a name that does not resolve -> DEFER", clone_failure("fatal: unable to access 'https://g/': Could not resolve host: g")[0], "DEFER")
    expect("clone failed: a connection nobody answers -> DEFER", clone_failure("error: RPC failed; curl 28 Operation too slow. Less than 1 bytes/sec transferred the last 60 seconds")[0], "DEFER")
    expect("clone failed: GitLab starting -> DEFER", clone_failure("fatal: unable to access 'https://g/': The requested URL returned error: 502")[0], "DEFER")
    expect("clone failed: refused -> FAIL", clone_failure("remote: HTTP Basic: Access denied\nfatal: Authentication failed for 'https://g/'")[0], "FAIL")
    expect("clone failed: no such repository -> FAIL", clone_failure("remote: The project you were looking for could not be found")[0], "FAIL")
    expect("clone failed: git silent -> FAIL", clone_failure("")[0], "FAIL")

    live = {"credentialMode": "manual", "enabled": True, "paused": False, "remoteUrl": "https://g/x-sb.git",
            "branch": "main", "pullIntervalSecs": 3600}
    syn = lambda **over: sync_plan("X", {**live, **over}, twin)[0]  # noqa: E731
    expect("sync: as declared -> ok", syn(), "ok")
    expect("sync: never connected -> connect", syn(credentialMode="off", enabled=False), "connect")
    expect("sync: another interval -> connect", syn(pullIntervalSecs=300), "connect")
    expect("sync: paused -> fail", syn(paused=True), "fail")
    expect("sync: paused and never connected -> fail", syn(paused=True, credentialMode="off"), "fail")
    expect("sync: a deploy key -> fail", syn(credentialMode="key"), "fail")
    expect("sync: another repository -> fail", syn(remoteUrl="https://g/other.git"), "fail")
    expect("sync: another branch -> fail", syn(branch="side"), "fail")
    expect("sync: connected and not enabled -> fail", syn(enabled=False), "fail")
    expect("sync: nothing read back -> fail", sync_plan("X", {}, twin)[0], "fail")
    msyn = lambda **over: sync_plan("X", {**live, **over}, there)[0]  # noqa: E731
    expect("sync: at the declared former address -> connect", msyn(), "connect")
    expect("sync: at the new address, a former one declared -> ok", msyn(remoteUrl="https://g/twins/x-sb.git"), "ok")
    expect("sync: at a third address, a former one declared -> fail", msyn(remoteUrl="https://g/other.git"), "fail")
    expect("sync: at the former address and paused -> fail", msyn(paused=True), "fail")
    expect("sync: at the former address and not enabled -> fail", msyn(enabled=False), "fail")
    expect("sync: at the former address on another branch -> fail", msyn(branch="side"), "fail")
    expect("sync: at the former address with a deploy key -> fail", msyn(credentialMode="key"), "fail")
    expect("sync: at an old address no declaration names -> fail",
           sync_plan("X", live, {**twin, "url": "https://g/twins/x-sb.git"})[0], "fail")
    expect("sync: the move's line names both addresses",
           (lambda line: "https://g/x-sb.git" in line and "https://g/twins/x-sb.git" in line)(sync_plan("X", live, there)[1]), True)

    checked = {"kind": "ok", "reachable": True, "writable": True, "unrelated": False, "ahead": 0, "behind": 0}
    con = lambda **over: connection_verdict("X", {**checked, **over})[0]  # noqa: E731
    expect("connection: ok -> apply", con(), "apply")
    expect("connection: behind -> apply", con(kind="behind", behind=2), "apply")
    expect("connection: the server away -> defer", con(kind="unreachable", reachable=False), "defer")
    expect("connection: refused -> fail", con(kind="authFailed", reachable=False), "fail")
    expect("connection: no such repository -> fail", con(kind="notFound", reachable=False), "fail")
    expect("connection: an empty repository -> fail", con(kind="emptyRepo"), "fail")
    expect("connection: unrelated histories -> fail", con(kind="behind", unrelated=True), "fail")
    expect("connection: read and not pushed -> fail", con(writable=False), "fail")
    expect("connection: a kind this does not know -> fail", con(kind="somethingNew"), "fail")
    expect("connection: no result -> fail", connection_verdict("X", None)[0], "fail")

    print(f"self-test: {len(bad) and 'FAIL' or 'OK'} — {len(bad)} failure(s) {bad}", flush=True)
    return 1 if bad else 0


# ---- the live part --------------------------------------------------------------------------------

class Api:
    """curl through the pod's nginx as a browser would: a name, TLS, a cookie jar of its own. `port` is
    443; a rig on a workstation, which cannot listen there, names its own."""

    def __init__(self, address: str, jar: str, port: int = 443):
        self.target = f"{address}:{port}"
        self.jar = jar

    def _curl(self, method: str, path: str, host: str, jar: bool, body=None, timeout: int = 30) -> tuple[int, str]:
        args = ["curl", "-sS", "--max-time", str(timeout), "--connect-to", f"{host}:443:{self.target}",
                "-o", "-", "-w", "\n%{http_code}", "-X", method, f"https://{host}{path}"]
        if jar:
            args += ["-b", self.jar, "-c", self.jar]
        data = None
        if body is not None:
            args += ["-H", "Content-Type: application/json", "--data-binary", "@-"]
            data = json.dumps(body)
        r = subprocess.run(args, input=data, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"curl {method} {path} exited {r.returncode}: {r.stderr.strip()[:200]}")
        text, _, code = r.stdout.rpartition("\n")
        return int(code), text

    def call(self, method: str, path: str, body=None, host: str = HOST, timeout: int = 30) -> tuple[int, object]:
        # the administrator's session is the primary name's alone
        code, text = self._curl(method, path, host, host == HOST, body, timeout)
        try:
            parsed = json.loads(text) if text.strip() else None
        except ValueError:
            parsed = text[:200]
        return code, parsed

    def page(self, path: str, host: str) -> tuple[int, str]:
        """A page as anyone gets it: no cookie on any name, the primary one included, and the whole body
        — `call` keeps 200 characters of an answer that is not JSON."""
        return self._curl("GET", path, host, False)

    def ok(self, method: str, path: str, body=None, timeout: int = 30):
        code, parsed = self.call(method, path, body, timeout=timeout)
        if code != 200 or (isinstance(parsed, dict) and parsed.get("status") == "error"):
            raise RuntimeError(f"{method} {path} -> {code} {str(parsed)[:300]}")
        return parsed


# What the seat is asked about a synced space's folder: one `key=value` line each, read by clone_plan.
CLONE_FACTS = r"""
d=$1
[ -e "$d" ] || { echo exists=no; exit 0; }
echo exists=yes
if [ -z "$(ls -A "$d" 2>/dev/null)" ]; then echo empty=yes; else echo empty=no; fi
git -C "$d" rev-parse --git-dir >/dev/null 2>&1 || { echo repo=no; exit 0; }
echo repo=yes
echo "toplevel=$(git -C "$d" rev-parse --show-toplevel 2>/dev/null)"
echo "origin=$(git -C "$d" remote get-url origin 2>/dev/null)"
echo "branch=$(git -C "$d" symbolic-ref --short HEAD 2>/dev/null)"
if grep -qs 'filter=lfs' "$d/.gitattributes"; then echo lfs=yes; else echo lfs=no; fi
if [ -x "$d/.git/hooks/pre-push" ]; then echo hooks=yes; else echo hooks=no; fi
"""

# The clone: made beside its place and moved there whole, so a clone that dies half-way is never the
# folder a space is then created over. git gives up a connection that carries nothing for a minute
# (curl's low-speed rule, silverbullet-sync's setting): a pod's first connection after a start can be
# made before its own mesh interface is there and is then answered by nobody ([[container-mesh-as-host]]).
CLONE = r"""
d=$1; url=$2; branch=$3; tmp="$d.cloning"
rm -rf "$tmp"
mkdir -p "$(dirname "$d")"
git -c http.lowSpeedLimit=1 -c http.lowSpeedTime=60 clone --quiet --branch "$branch" "$url" "$tmp" \
  || { rc=$?; rm -rf "$tmp"; exit "$rc"; }
if [ -d "$d" ]; then rmdir "$d" || { rm -rf "$tmp"; exit 70; }; fi
mv "$tmp" "$d"
"""


def in_seat(seat: list, script: str, *args: str, timeout: int = 600) -> subprocess.CompletedProcess:
    """Run a script inside the server's seat — its user, its git, its environment (the GitLab token and
    Git LFS's settings never leave it)."""
    return subprocess.run([*seat, "sh", "-c", script, "sh", *args], capture_output=True, text=True, timeout=timeout)


def clone_facts(seat: list, path: str) -> dict:
    r = in_seat(seat, CLONE_FACTS, path, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(f"the seat could not be asked about {path}: exit {r.returncode}, {r.stderr.strip()[:200]}")
    return dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)


def ensure_clone(seat: list, name: str, declared: dict, data_dir: str = "/data") -> str:
    """-> "ok" when the space may be created over this folder; "move" when it may and the clone still
    names the repository's declared former address, which `ensure_sync` moves; "" when it may not."""
    path = f"{data_dir}/{declared['folder']}"
    sync = declared["sync"]
    plan, line = clone_plan(name, clone_facts(seat, path), declared, data_dir)
    if plan == "clone":
        r = in_seat(seat, CLONE, path, sync["url"], sync["branch"])
        if r.returncode != 0:
            verdict, why = clone_failure(r.stderr)
            say(verdict, f"{name!r}: {why}")
            return ""
        say("NOTE", f"{name!r}: {path} cloned from {sync['url']}")
        plan, line = clone_plan(name, clone_facts(seat, path), declared, data_dir)
        if plan == "clone":
            plan, line = "fail", f"{name!r}: the clone ran and {path} is still not there"
    if plan == "move":
        say("NOTE", f"{line} — nothing is changed here: Git sync's own check and apply move it")
        return "move"
    say("OK" if plan == "ok" else "FAIL", line)
    return "ok" if plan == "ok" else ""


def ensure_sync(api: Api, name: str, sid: str, sync: dict) -> str:
    """-> "ok" when Git sync is as declared at the end of it, "defer" when the repository's server did not
    answer the connection check, "fail" otherwise."""
    base = f"/.dashboard/api/admin/spaces/{sid}/git"
    plan, line = sync_plan(name, api.ok("GET", base), sync)
    if plan == "connect":
        # the Dashboard's own three steps (2.11.1): a draft, the connection check on it, apply
        draft = api.ok("POST", f"{base}/draft", {})
        draft = api.ok("PUT", f"{base}/draft/{draft['id']}", {
            "version": draft["version"], "url": sync["url"], "mode": "manual",
            "pullIntervalSecs": sync["pullIntervalSecs"]})
        draft = api.ok("POST", f"{base}/draft/{draft['id']}/test", {"version": draft["version"]}, timeout=660)
        step, why = connection_verdict(name, draft.get("test"))
        if step != "apply":
            api.call("DELETE", f"{base}/draft/{draft['id']}")
            say("DEFER" if step == "defer" else "FAIL", why)
            return "defer" if step == "defer" else "fail"
        api.ok("POST", f"{base}/draft/{draft['id']}/apply", {"version": draft["version"]}, timeout=120)
        say("CONVERGED", f"{line} -> connected ({why})")
        plan, line = sync_plan(name, api.ok("GET", base), sync)
        if plan == "connect":
            plan, line = "fail", f"{line} — after it was connected"
    say("OK" if plan == "ok" else "FAIL", line)
    return "ok" if plan == "ok" else "fail"


def answers_as(api: Api, name: str, declared: dict) -> tuple[str, str]:
    """Which space answers on the declared name, asked as anyone may ask it: the sign-in page."""
    host = declared["binding"].get("host", HOST)
    prefix = declared["binding"].get("prefix", "")
    code, page = api.page(prefix + "/.auth", host)
    return binding_verdict(name, f"https://{host}{prefix}/", code, page)


def main(bundle: dict) -> None:
    declared, spaces = bundle["users"], bundle["spaces"]
    provider_id, issuer = bundle["provider_id"], bundle["issuer"]
    data_dir = bundle.get("data_dir", "/data")
    with tempfile.TemporaryDirectory() as tmp:
        api = Api(bundle["address"], os.path.join(tmp, "jar"), bundle.get("port", 443))
        started = time.monotonic()
        while True:  # a switch that restarts the pod runs this right after: wait for it, bounded
            try:
                code, _ = api.call("GET", "/.ping")
            except RuntimeError as exc:
                code = f"no answer ({exc})"
            if code == 200:
                break
            if time.monotonic() - started >= READY_BUDGET:
                say("DEFER", f"SilverBullet did not answer /.ping within {READY_BUDGET} s ({code}) — nothing "
                             "applied or asserted; the next run converges")
                return
            time.sleep(5)
        with open(bundle["password_file"]) as f:
            password = f.read().strip()
        api.ok("POST", "/.dashboard/api/login", {"username": "admin", "password": password, "rememberMe": False})
        say("OK", "signed in as admin")

        say(*sso_verdict(api.ok("GET", "/.dashboard/api/admin/authentication"), provider_id, issuer))

        listed = api.ok("GET", "/.dashboard/api/admin/users")
        create, toggle = account_plan(listed, declared)
        for name in create:
            d = declared[name]
            api.ok("POST", "/.dashboard/api/admin/users", {
                "username": name, "loginMethod": "sso", "providerId": provider_id,
                "expectedEmail": d["email"], "fullName": d["fullName"], "email": d["email"], "admin": False})
            say("NOTE", f"account {name} created — bound to the Authentik account with {d['email']} at its first sign-in")
            if not d["enabled"]:
                toggle[name] = True
        for name, disabled in sorted(toggle.items()):
            api.ok("POST", f"/.dashboard/api/admin/users/{name}/disabled", {"disabled": disabled})
            say("CONVERGED", f"account {name} {'turned off (its sessions end)' if disabled else 'turned on'}")
        listed = api.ok("GET", "/.dashboard/api/admin/users")
        for verdict in account_verdicts(listed, declared, provider_id):
            say(*verdict)

        verdicts, ids, missing = spaces_found(api.ok("GET", "/.dashboard/api/admin/spaces"), spaces)
        for verdict in verdicts:
            say(*verdict)
        for name in sorted(spaces):
            d = spaces[name]
            clone = ensure_clone(bundle["seat"], name, d, data_dir) if "sync" in d else "ok"
            if not clone:
                continue  # no folder to stand on: the space is neither made nor asked
            if name in missing:
                ids[name] = api.ok("POST", "/.dashboard/api/admin/spaces", space_body(name, d, declared))["id"]
                say("NOTE", f"{name!r} created, bound to {d['binding']}"
                            + (f", over the clone in {d['folder']}" if "sync" in d else ""))
            if name not in ids:
                continue  # one name on several spaces: said above, and none of them is touched
            sid = ids[name]
            held = api.ok("GET", "/.dashboard/api/admin/spaces")[sid]  # the list carries each space's status
            verdict = space_verdict(name, held, d)
            say(*verdict)
            if verdict[0] != "OK":
                continue  # a space that is not the declared one is not converged further
            say(*answers_as(api, name, d))
            if "sync" in d:
                synced = ensure_sync(api, name, sid, d["sync"])
                if clone == "move" and synced == "ok":
                    # the server's apply moved the connection: the clone is read again, and one whose
                    # origin it left at the former address is a FAIL, never something this script mends
                    plan, line = clone_plan(name, clone_facts(bundle["seat"], f"{data_dir}/{d['folder']}"), d, data_dir)
                    if plan == "move":
                        line = f"{line} — Git sync leads to the new address and the clone's origin was not moved with it"
                    say("OK" if plan == "ok" else "FAIL", line)
            members = held.get("members") or {}
            if members_verdict(name, members, d, declared)[0] != "OK":
                api.ok("PATCH", f"/.dashboard/api/admin/spaces/{sid}", {"members": wanted_members(d, declared)})
                say("CONVERGED", f"{name!r}: members {sorted(members)} -> {sorted(wanted_members(d, declared))}")
                members = api.ok("GET", "/.dashboard/api/admin/spaces")[sid].get("members") or {}
            say(*members_verdict(name, members, d, declared))
        api.call("GET", "/.dashboard/api/logout")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--self-test"]:
        sys.exit(self_test())
    if args:
        print(f"silverbullet-users: refused — arguments {args!r}, expected none or --self-test", flush=True)
        sys.exit(2)
    try:
        main(json.load(sys.stdin))
    except Exception as exc:  # noqa: BLE001 — anything unforeseen is a FAIL line, never a silent pass
        say("FAIL", f"the run stopped — {type(exc).__name__}: {exc}")
    print(f"silverbullet-users: {'FAIL' if FAILED else 'deferred' if DEFERRED else 'converged'}", flush=True)
    sys.exit(1 if FAILED else 0)
