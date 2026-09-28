"""SilverBullet's accounts, declared and asserted (ADR-0091; hosts/msa2/silverbullet-users.nix).

Runs ON msa2 as root: `python3 check.py < bundle.json`. stdin is the bundle the unit built from the repo:
{"users": {name: {"email", "fullName", "enabled"}}, "space": <name>, "provider_id": <uuid>,
"issuer": <url>, "password_file": <path>, "address": <the pod's address>}. It signs in as the local
administrator `admin` through the pod's nginx — the name silverbullet.manamesh.org resolved to the pod's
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
  5. converges the space's members to the declared, enabled accounts, each a writer, and asserts it.

Exit 0 = every line OK/CONVERGED/NOTE, or a DEFER; exit 1 = at least one FAIL; exit 2 = arguments refused.

`--self-test` (no SilverBullet — the forge gate runs it, ci/forge-gate.yml `silverbullet-users`): fires
every branch of the pure verdicts below on seeded inputs and exits 1 naming any that misbehaves.
"""

import json
import os
import subprocess
import sys
import tempfile
import time

HOST = "silverbullet.manamesh.org"
READY_BUDGET = 180  # seconds; the unit's start timeout is 300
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


def wanted_members(declared: dict) -> dict:
    return {n: {"role": "write"} for n, d in sorted(declared.items()) if d["enabled"]}


def members_verdict(members: dict, declared: dict) -> tuple[str, str]:
    held = {n: (m or {}).get("role", "write") for n, m in (members or {}).items()}
    want = {n: "write" for n in wanted_members(declared)}
    if held == want:
        return "OK", f"the space's members are the declared, enabled accounts, each a writer ({sorted(want)})"
    return "FAIL", f"the space's members are {held}, not {want}"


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

    expect("members: the enabled, declared writers", wanted_members(dec), {"daniel": {"role": "write"}})
    expect("members: as declared -> OK", members_verdict({"daniel": {"role": "write"}}, dec)[0], "OK")
    expect("members: none -> FAIL", members_verdict({}, dec)[0], "FAIL")
    expect("members: a reader -> FAIL", members_verdict({"daniel": {"role": "read"}}, dec)[0], "FAIL")
    expect("members: a turned-off one kept -> FAIL", members_verdict({"daniel": {}, "gone": {}}, dec)[0], "FAIL")

    print(f"self-test: {len(bad) and 'FAIL' or 'OK'} — {len(bad)} failure(s) {bad}", flush=True)
    return 1 if bad else 0


# ---- the live part --------------------------------------------------------------------------------

class Api:
    """curl through the pod's nginx as a browser would: the pod's name, TLS, a cookie jar of its own."""

    def __init__(self, address: str, jar: str):
        self.base = [
            "curl", "-sS", "--max-time", "30", "--resolve", f"{HOST}:443:{address}",
            "-b", jar, "-c", jar, "-o", "-", "-w", "\n%{http_code}",
        ]

    def call(self, method: str, path: str, body=None) -> tuple[int, object]:
        args = self.base + ["-X", method, f"https://{HOST}{path}"]
        data = None
        if body is not None:
            args += ["-H", "Content-Type: application/json", "--data-binary", "@-"]
            data = json.dumps(body)
        r = subprocess.run(args, input=data, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"curl {method} {path} exited {r.returncode}: {r.stderr.strip()[:200]}")
        text, _, code = r.stdout.rpartition("\n")
        try:
            parsed = json.loads(text) if text.strip() else None
        except ValueError:
            parsed = text[:200]
        return int(code), parsed

    def ok(self, method: str, path: str, body=None):
        code, parsed = self.call(method, path, body)
        if code != 200 or (isinstance(parsed, dict) and parsed.get("status") == "error"):
            raise RuntimeError(f"{method} {path} -> {code} {str(parsed)[:200]}")
        return parsed


def main(bundle: dict) -> None:
    declared, space = bundle["users"], bundle["space"]
    provider_id, issuer = bundle["provider_id"], bundle["issuer"]
    with tempfile.TemporaryDirectory() as tmp:
        api = Api(bundle["address"], os.path.join(tmp, "jar"))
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

        spaces = api.ok("GET", "/.dashboard/api/admin/spaces")
        ids = [sid for sid, s in spaces.items() if s.get("name") == space]
        if len(ids) != 1:
            say("FAIL", f"the space {space!r} is not exactly one space ({ids}) — members not checked")
            return
        members = spaces[ids[0]].get("members") or {}
        if members_verdict(members, declared)[0] != "OK":
            api.ok("PATCH", f"/.dashboard/api/admin/spaces/{ids[0]}", {"members": wanted_members(declared)})
            say("CONVERGED", f"the space {space!r}: members {sorted(members)} -> {sorted(wanted_members(declared))}")
            members = api.ok("GET", "/.dashboard/api/admin/spaces")[ids[0]].get("members") or {}
        say(*members_verdict(members, declared))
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
