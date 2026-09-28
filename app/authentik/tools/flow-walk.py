"""Walk both doors' flows in-process with a throwaway account, then delete everything it made.

msa2 runs it as `authentik-flow-walk` (hosts/msa2/authentik-declarations.nix) whenever the pod comes up on
something new — at boot, where the press's version moves take effect, and at any switch that changes
Authentik's image, the blueprints or this file — never on a clock. Its verdict goes to Gatus as
`services_authentik-sign-in`, which pages on a red and is the recipe's landing bar: the press calls no
Authentik move green until this walk has passed on it (ADR-0090). By hand, from msa2 as root:
`systemctl restart authentik-flow-walk` pushes its verdict; this pushes nothing (a look, a rehearsal) —

    flock /run/authentik-worker.lock docker exec -i -e AUTHENTIK_LOG_LEVEL=warning authentik-worker \\
        python -c "$(cat app/authentik/tools/flow-walk.py)" [BUDGET]

(the lock keeps it apart from the declarations check, which reds akadmin's stand-in key below). BUDGET is
how long to wait for the server to be ready, in seconds; 0, the default, asks once. The last line is the
verdict — `flow-walk: every door behaves` (exit 0), `flow-walk: N failure(s)` (exit 1), `flow-walk: DEFER
— …` (not ready in time, nothing walked; exit 0) or `flow-walk: refused — …` (exit 2); a run with none of
them did not finish. FLOW_WALK_DRILL set to anything adds one failure on purpose: the row's red drill.

It drives Authentik's own flow executor through Django's test client inside the worker, with each door's
host exactly as nginx pins it (config/nginx.conf), so it exercises the brands, flows, stages and policies
the blueprints declare — not nginx, the Rust front or the mesh, which the landing proves from real peers.
What it proves, one PASS line each (a FAIL line and exit 1 otherwise):

  the people's door: password + phone code signs a person in; a wrong code does not; a person with no
    code on record is refused after the password; akadmin is refused;
  the admin door: a person is refused; akadmin is asked for a hardware key with user verification
    required (a stand-in key record is added for the question and removed at once) and nothing else;
  each door runs only its own sign-in: the people's flow refuses at the admin door and the admin's at
    the people's (nginx's refusal of the recovery key at the people's door is proven from a peer);
  upstream's closed doors: its own sign-in flow and backup-code enrollment refuse a visitor;
  the link: it cannot be started without one; a link made at the admin door sets a password, then a
    phone code, then signs the person in; it is spent once used; the new password + code sign in;
  the reset: the sign-in page offers it; a name nobody holds is told "sent" and nothing is sent; akadmin
    and a turned-off account are refused before any mail; a person — by name or by address — is mailed a
    link to the people's door; the link asks for the phone code before any password, a wrong code gets no
    further, the right one leads to a new password and a signed-in person, and the person's session on
    another device is ended; it is spent once used; a person with no phone code gets the mail and no
    further; the new password + code sign in; it refuses at the admin door;
  and no policy raises while it walks — a name nobody holds included.

Mail is captured in the walk's own process — the mail stage's hand-off is replaced — so nothing is ever sent.

Every account and device it creates is deleted at the end, pass or fail. The declarations check reds any
account no blueprint declares, but reads these (`flow-walk-*`) as a note while they are younger than ten
minutes — one older than that means a walk did not clean up, and it reds.
"""

import base64
import json
from importlib import import_module
import os
import re
import secrets
import sys
import time
from unittest import mock
from urllib.parse import parse_qs, quote, urlparse
import urllib.request


def parse_budget(args: list[str]) -> int:
    """[BUDGET] -> seconds to wait for the server. An argument this walk does not know is a refusal, never
    something to drop."""
    if not args:
        return 0
    if len(args) == 1 and args[0].isdigit():
        return int(args[0])
    raise ValueError(f"arguments {args!r} — expected [BUDGET]")


try:
    BUDGET = parse_budget(sys.argv[1:])
except ValueError as exc:
    print(f"flow-walk: refused — {exc}", flush=True)
    sys.exit(2)
STARTED = time.monotonic()

# Ready first, the declarations check's way: the server answering its own readiness means the database is up
# and the migrations are done — which after a version move is the new image migrating. Not ready in time is a
# DEFER: nothing was walked, so nothing may be said about the doors.
last = "no answer yet"
while True:
    try:
        with urllib.request.urlopen("http://127.0.0.1:9000/-/health/ready/", timeout=10) as resp:
            if resp.status == 200:
                break
            last = f"HTTP {resp.status}"
    except Exception as exc:  # noqa: BLE001 — every failure here means "not ready yet"
        last = f"{type(exc).__name__}: {exc}"
    if time.monotonic() - STARTED >= BUDGET:
        print(f"flow-walk: DEFER — the server was not ready within {BUDGET} s ({last}); nothing walked", flush=True)
        sys.exit(0)
    time.sleep(5)

from authentik.root.setup import setup  # noqa: E402

setup()
import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.contrib.auth.models import AnonymousUser  # noqa: E402
from django.test import Client, RequestFactory  # noqa: E402

from authentik.blueprints.models import BlueprintInstance, BlueprintInstanceStatus  # noqa: E402
from authentik.brands.models import Brand  # noqa: E402
from authentik.core.models import User, default_token_duration  # noqa: E402
from authentik.events.models import Event  # noqa: E402
from authentik.flows.exceptions import FlowNonApplicableException  # noqa: E402
from authentik.flows.models import FlowToken  # noqa: E402
from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER, FlowPlanner  # noqa: E402
from authentik.stages.authenticator.oath import TOTP  # noqa: E402
from authentik.stages.authenticator_static.models import AuthenticatorStaticStage  # noqa: E402
from authentik.stages.authenticator_totp.models import TOTPDevice  # noqa: E402
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice  # noqa: E402
from authentik.tenants.models import Tenant  # noqa: E402

PEOPLE = "auth.manamesh.org"
ADMIN = "auth-admin.manamesh.org:8443"
FAILED = []
SENT = []  # (to, subject, text body) of every mail a stage hands over — captured here, never sent


def capture(stage, *messages):
    """Stands in for the mail stage's hand-off to the worker (stages/email/stage.py imports send_mails)."""
    for m in messages:
        SENT.append((list(m.to), m.subject, m.body))


def policy_exceptions() -> int:
    return Event.objects.filter(action="policy_exception").count()


def mailed_link(body: str) -> str:
    found = re.search(r"https://\S+", body or "")
    return found.group(0) if found else ""


def check(ok: bool, what: str, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'} {what}" + (f" — {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        FAILED.append(what)


def client(host: str) -> Client:
    return Client(HTTP_HOST=host, HTTP_X_FORWARDED_PROTO="https")


def executor(c: Client, slug: str, query: str = "") -> str:
    return f"/api/v3/flows/executor/{slug}/?query={quote(query)}"


def follow(c: Client, r) -> dict:
    """Follow the executor's redirects as the browser does: it answers each step with a redirect to its
    own address, and a stage with nothing to show (the password write) redirects there again — Django's
    client would call that a loop."""
    for _ in range(10):
        if r.status_code not in (301, 302):
            return r.json()
        r = c.get(r["Location"], secure=True)
    raise RuntimeError("more than 10 redirects")


def start(c: Client, slug: str, query: str = "") -> dict:
    return follow(c, c.get(executor(c, slug, query), secure=True))


def answer(c: Client, slug: str, body: dict, query: str = "") -> dict:
    return follow(c, c.post(executor(c, slug, query), data=json.dumps(body),
                            content_type="application/json", secure=True))


def code_for(key: bytes, digits: int = 6, t_offset: int = 0) -> str:
    totp = TOTP(key, 30, 0, digits, 0)
    totp.time = time.time() + t_offset
    return str(totp.token()).zfill(digits)


def next_step() -> None:
    """A code is good once per 30 s step (the device remembers the last one) — wait for a fresh step."""
    time.sleep(31 - (time.time() % 30))


def sign_in(host: str, slug: str, username: str, password: str, code: str | None) -> tuple[dict, Client]:
    c = client(host)
    start(c, slug)
    r = answer(c, slug, {"component": "ak-stage-identification", "uid_field": username})
    if r.get("component") != "ak-stage-password":
        return r, c
    r = answer(c, slug, {"component": "ak-stage-password", "password": password})
    if code is None or r.get("component") != "ak-stage-authenticator-validate":
        return r, c
    return answer(c, slug, {"component": "ak-stage-authenticator-validate", "code": code}), c


def plain_request(host: str, user):
    """What the views hand the planner — Django's force_login would not do: Authentik needs its own
    session record to count a login, so a faked one reads as anonymous."""
    req = RequestFactory().get("/", HTTP_HOST=host, secure=True)
    req.user = user
    req.session = import_module(settings.SESSION_ENGINE).SessionStore()
    return req


def signed_in_as(c: Client) -> str | None:
    r = c.get("/api/v3/core/users/me/", secure=True)
    return r.json().get("user", {}).get("username") if r.status_code == 200 else None


made_users, made_devices = [], []
tenant = Tenant.objects.get(schema_name="public")
mail = mock.patch("authentik.stages.email.stage.send_mails", capture)
with tenant:
    # Authentik's own blueprints (default flows, the default brand) are applied by the worker after it starts,
    # and ours point at some of them: wait for them within the same budget, as the check does.
    while BlueprintInstance.objects.filter(enabled=True, status=BlueprintInstanceStatus.UNKNOWN).exists():
        if time.monotonic() - STARTED >= BUDGET:
            print(f"flow-walk: DEFER — Authentik's own blueprints still unapplied after {BUDGET} s; nothing walked",
                  flush=True)
            sys.exit(0)
        time.sleep(5)
    if os.environ.get("FLOW_WALK_DRILL"):
        check(False, f"drill: this walk fails on purpose (FLOW_WALK_DRILL={os.environ['FLOW_WALK_DRILL']!r})")
    raised_before = policy_exceptions()
    mail.start()
    try:
        akadmin = User.objects.get(username="akadmin")
        suffix = secrets.token_hex(4)
        password = secrets.token_urlsafe(18)

        # a person with a phone code on record
        alice = User.objects.create(username=f"flow-walk-{suffix}", name="flow walk")
        made_users.append(alice)
        alice.set_password(password)
        alice.save()
        dev = TOTPDevice.objects.create(user=alice, name="flow walk", confirmed=True, digits=6)
        made_devices.append(dev)

        # ---- the people's door ----
        r, c = sign_in(PEOPLE, "manamesh-sign-in", alice.username, password, code_for(dev.bin_key))
        check(r.get("component") == "xak-flow-redirect" and signed_in_as(c) == alice.username,
              "people's door: password + phone code signs a person in", json.dumps(r)[:300])
        next_step()
        r, c = sign_in(PEOPLE, "manamesh-sign-in", alice.username, password,
                       code_for(dev.bin_key, t_offset=-3600))
        check(r.get("component") == "ak-stage-authenticator-validate" and signed_in_as(c) is None,
              "people's door: a wrong code does not sign in", json.dumps(r)[:300])

        bob = User.objects.create(username=f"flow-walk-nocode-{suffix}", name="flow walk, no code")
        made_users.append(bob)
        bob.set_password(password)
        bob.save()
        r, c = sign_in(PEOPLE, "manamesh-sign-in", bob.username, password, None)
        check(r.get("component") == "ak-stage-access-denied" and signed_in_as(c) is None,
              "people's door: a person with no code on record is refused after the password",
              json.dumps(r)[:300])

        c = client(PEOPLE)
        start(c, "manamesh-sign-in")
        r = answer(c, "manamesh-sign-in", {"component": "ak-stage-identification", "uid_field": "akadmin"})
        check(r.get("component") == "ak-stage-access-denied",
              "people's door: akadmin is refused", json.dumps(r)[:300])

        # a name nobody holds meets the admin question as an unsaved stand-in (10-people.yaml, is-admin)
        raised = policy_exceptions()
        c = client(PEOPLE)
        start(c, "manamesh-sign-in")
        r = answer(c, "manamesh-sign-in",
                   {"component": "ak-stage-identification", "uid_field": f"flow-walk-nobody-{suffix}"})
        check(r.get("component") == "ak-stage-password" and policy_exceptions() == raised,
              "people's door: a name nobody holds is asked for a password like anyone, and no policy raises",
              f"{json.dumps(r)[:200]}; policy exceptions {raised} -> {policy_exceptions()}")

        # ---- the admin door ----
        c = client(ADMIN)
        start(c, "manamesh-admin-sign-in")
        r = answer(c, "manamesh-admin-sign-in",
                   {"component": "ak-stage-identification", "uid_field": alice.username})
        check(r.get("component") == "ak-stage-access-denied",
              "admin door: a person is refused", json.dumps(r)[:300])

        stand_in = WebAuthnDevice.objects.create(
            user=akadmin, name="flow-walk stand-in", credential_id=base64.urlsafe_b64encode(
                secrets.token_bytes(32)).decode().rstrip("="), public_key="stand-in", sign_count=0,
            rp_id="auth-admin.manamesh.org")
        made_devices.append(stand_in)
        c = client(ADMIN)
        start(c, "manamesh-admin-sign-in")
        r = answer(c, "manamesh-admin-sign-in", {"component": "ak-stage-identification", "uid_field": "akadmin"})
        classes = [d.get("device_class") for d in r.get("device_challenges", [])]
        uv = [d.get("challenge", {}).get("userVerification") for d in r.get("device_challenges", [])]
        check(r.get("component") == "ak-stage-authenticator-validate" and classes == ["webauthn"]
              and uv == ["required"],
              "admin door: akadmin is asked for a hardware key, verification required, and nothing else",
              json.dumps(r)[:400])
        stand_in.delete()
        made_devices.remove(stand_in)
        check(not WebAuthnDevice.objects.filter(user=akadmin, name="flow-walk stand-in").exists(),
              "admin door: the stand-in key record is gone")

        # ---- each sign-in runs at its own door only ----
        r = start(client(ADMIN), "manamesh-sign-in")
        check(r.get("component") == "ak-stage-access-denied",
              "doors: the people's sign-in refuses at the admin door", json.dumps(r)[:300])
        r = start(client(PEOPLE), "manamesh-admin-sign-in")
        check(r.get("component") == "ak-stage-access-denied",
              "doors: the admin's sign-in refuses at the people's door", json.dumps(r)[:300])

        # ---- upstream's closed doors ----
        for slug in ("default-authentication-flow", "default-source-enrollment"):
            c = client(PEOPLE)
            r = start(c, slug)
            check(r.get("component") == "ak-stage-access-denied",
                  f"closed: upstream's {slug} refuses a visitor", json.dumps(r)[:300])
        # what the enrollment view does for a person picking "backup codes" in their settings
        static_stage = AuthenticatorStaticStage.objects.get(name="default-authenticator-static-setup")
        try:
            FlowPlanner(static_stage.configure_flow).plan(
                plain_request(PEOPLE, alice), {PLAN_CONTEXT_PENDING_USER: alice})
            refused = False
        except FlowNonApplicableException:
            refused = True
        check(refused, "closed: a person cannot enroll backup codes")

        # ---- the link ----
        c = client(PEOPLE)
        r = start(c, "manamesh-link")
        check(r.get("component") == "ak-stage-access-denied",
              "link: cannot be started without one", json.dumps(r)[:300])

        carol = User.objects.create(username=f"flow-walk-new-{suffix}", name="flow walk, new person")
        made_users.append(carol)
        carol.set_unusable_password()
        carol.save()
        # what the admin API does for "Create recovery link" at the admin door (core/api/users.py
        # _create_recovery_link): that door's brand names the flow, the plan names the person
        brand = Brand.objects.get(domain=ADMIN)
        check(brand.flow_recovery is not None and brand.flow_recovery.slug == "manamesh-link",
              "link: the admin door's recovery flow is the link")
        planner = FlowPlanner(brand.flow_recovery)
        planner.allow_empty_flows = True
        plan = planner.plan(plain_request(ADMIN, AnonymousUser()), {PLAN_CONTEXT_PENDING_USER: carol})
        flow_token = FlowToken.objects.create(
            identifier=f"{carol.uid}-password-reset", user=carol, flow=brand.flow_recovery,
            _plan=FlowToken.pickle(plan), revoke_on_execution=True, expires=default_token_duration())
        token = flow_token.key

        new_password = secrets.token_urlsafe(18)
        c = client(PEOPLE)  # Daniel changes the host before sending it
        r = start(c, "manamesh-link", f"flow_token={token}")
        check(r.get("component") == "ak-stage-prompt", "link: opens at the people's door, asking for a password",
              json.dumps(r)[:300])
        r = answer(c, "manamesh-link", {"component": "ak-stage-prompt", "password": new_password,
                                        "password_repeat": new_password}, f"flow_token={token}")
        check(r.get("component") == "ak-stage-authenticator-totp", "link: then asks to set up the phone code",
              json.dumps(r)[:300])
        secret = parse_qs(urlparse(r.get("config_url", "")).query).get("secret", [""])[0]
        key = base64.b32decode(secret + "=" * (-len(secret) % 8))
        r = answer(c, "manamesh-link", {"component": "ak-stage-authenticator-totp", "code": code_for(key)},
                   f"flow_token={token}")
        made_devices.extend(TOTPDevice.objects.filter(user=carol))
        check(r.get("component") == "xak-flow-redirect" and signed_in_as(c) == carol.username,
              "link: sets the password and the code, then signs the person in", json.dumps(r)[:300])

        c = client(PEOPLE)
        r = start(c, "manamesh-link", f"flow_token={token}")
        check(r.get("component") == "ak-stage-access-denied", "link: spent once used", json.dumps(r)[:300])

        next_step()
        r, c = sign_in(PEOPLE, "manamesh-sign-in", carol.username, new_password, code_for(key))
        check(r.get("component") == "xak-flow-redirect" and signed_in_as(c) == carol.username,
              "link: the new password and phone code sign in at the people's door", json.dumps(r)[:300])

        # ---- the reset ----
        c = client(PEOPLE)
        r = start(c, "manamesh-sign-in")
        check("/if/flow/manamesh-reset/" in (r.get("recovery_url") or ""),
              "reset: the sign-in page offers it (\"Forgot username or password?\")", json.dumps(r)[:300])
        r = answer(c, "manamesh-sign-in", {"component": "ak-stage-identification", "uid_field": alice.username})
        check((r.get("recovery_url") or "") == f"https://{PEOPLE}/if/flow/manamesh-reset/",
              "reset: so does the password page (\"Forgot password?\")", json.dumps(r)[:300])
        r = start(client(ADMIN), "manamesh-reset")
        check(r.get("component") == "ak-stage-access-denied", "reset: refuses at the admin door",
              json.dumps(r)[:300])

        def ask_reset(uid: str) -> tuple[dict, list]:
            """Ask for a reset at the people's door: the answer, and the mails it handed over."""
            sent = len(SENT)
            c = client(PEOPLE)
            start(c, "manamesh-reset")
            r = answer(c, "manamesh-reset", {"component": "ak-stage-identification", "uid_field": uid})
            return r, SENT[sent:]

        def token_in(mails: list) -> str:
            return parse_qs(urlparse(mailed_link(mails[-1][2] if mails else "")).query).get("flow_token", [""])[0]

        r, mails = ask_reset(f"flow-walk-nobody-{suffix}")
        check(r.get("component") == "ak-stage-email" and not mails,
              "reset: a name nobody holds is told the mail was sent, and nothing is sent",
              f"{json.dumps(r)[:200]}; {len(mails)} mail(s)")
        r, mails = ask_reset("akadmin")
        check(r.get("component") == "ak-stage-access-denied" and not mails,
              "reset: akadmin is refused before any mail", f"{json.dumps(r)[:200]}; {len(mails)} mail(s)")
        off = User.objects.create(username=f"flow-walk-off-{suffix}", name="flow walk, turned off",
                                  email=f"flow-walk-off-{suffix}@example.invalid", is_active=False)
        made_users.append(off)
        r, mails = ask_reset(off.username)
        check(r.get("component") == "ak-stage-access-denied" and not mails,
              "reset: a turned-off account is refused before any mail", f"{json.dumps(r)[:200]}; {len(mails)} mail(s)")

        # a person with a phone code and an address, already signed in on another device
        dora = User.objects.create(username=f"flow-walk-reset-{suffix}", name="flow walk, reset",
                                   email=f"flow-walk-reset-{suffix}@example.invalid")
        made_users.append(dora)
        dora.set_password(password)
        dora.save()
        dora_dev = TOTPDevice.objects.create(user=dora, name="flow walk", confirmed=True, digits=6)
        made_devices.append(dora_dev)
        r, elsewhere = sign_in(PEOPLE, "manamesh-sign-in", dora.username, password, code_for(dora_dev.bin_key))
        check(signed_in_as(elsewhere) == dora.username,
              "reset: the person is signed in on another device first", json.dumps(r)[:200])

        r, mails = ask_reset(dora.email)
        check(r.get("component") == "ak-stage-email" and len(mails) == 1 and dora.email in mails[0][0][0],
              "reset: asked by address, the person is mailed", f"{json.dumps(r)[:200]}; {len(mails)} mail(s)")
        r, mails = ask_reset(dora.username)
        link = urlparse(mailed_link(mails[-1][2] if mails else ""))
        token = token_in(mails)
        check(r.get("component") == "ak-stage-email" and len(mails) == 1 and dora.email in mails[0][0][0]
              and link.netloc == PEOPLE and link.path == "/if/flow/manamesh-reset/" and token,
              "reset: asked by name, the person is mailed a link to the people's door",
              f"{json.dumps(r)[:200]}; {len(mails)} mail(s); link {link.scheme}://{link.netloc}{link.path}")

        next_step()  # the person's code is spent for the step the other device signed in on
        c = client(PEOPLE)  # the device the mail is opened on
        r = start(c, "manamesh-reset", f"flow_token={token}")
        check(r.get("component") == "ak-stage-consent",
              "reset: the link first asks to confirm — a mail scanner that only opens it spends nothing",
              json.dumps(r)[:300])
        r = answer(c, "manamesh-reset", {"component": "ak-stage-consent", "token": r.get("token", "")},
                   f"flow_token={token}")
        check(r.get("component") == "ak-stage-authenticator-validate",
              "reset: then the phone code, before any password", json.dumps(r)[:300])
        r = answer(c, "manamesh-reset", {"component": "ak-stage-authenticator-validate",
                                         "code": code_for(dora_dev.bin_key, t_offset=-3600)}, f"flow_token={token}")
        dora.refresh_from_db()
        check(r.get("component") == "ak-stage-authenticator-validate" and dora.check_password(password),
              "reset: a wrong code gets no further", json.dumps(r)[:300])
        time.sleep(3)  # a failed code shuts the device for a second, doubling per failure (authenticator/models.py)
        r = answer(c, "manamesh-reset", {"component": "ak-stage-authenticator-validate",
                                         "code": code_for(dora_dev.bin_key)}, f"flow_token={token}")
        check(r.get("component") == "ak-stage-prompt", "reset: the right code leads to a new password",
              json.dumps(r)[:300])
        new_password = secrets.token_urlsafe(18)
        r = answer(c, "manamesh-reset", {"component": "ak-stage-prompt", "password": new_password,
                                         "password_repeat": new_password}, f"flow_token={token}")
        dora.refresh_from_db()
        check(r.get("component") == "xak-flow-redirect" and signed_in_as(c) == dora.username
              and dora.check_password(new_password),
              "reset: the new password is written and the person signed in", json.dumps(r)[:300])
        check(signed_in_as(elsewhere) is None, "reset: the person's session on the other device is ended")
        r = start(client(PEOPLE), "manamesh-reset", f"flow_token={token}")
        check(r.get("component") == "ak-stage-identification",
              "reset: the link is spent once used — opening it again starts a new reset", json.dumps(r)[:300])
        next_step()
        r, c = sign_in(PEOPLE, "manamesh-sign-in", dora.username, new_password, code_for(dora_dev.bin_key))
        check(r.get("component") == "xak-flow-redirect" and signed_in_as(c) == dora.username,
              "reset: the new password and phone code sign in", json.dumps(r)[:300])

        # a person with no phone code on record: the mail, and no further
        bob.email = f"flow-walk-nocode-{suffix}@example.invalid"
        bob.save()
        r, mails = ask_reset(bob.username)
        token = token_in(mails)
        c = client(PEOPLE)
        r = start(c, "manamesh-reset", f"flow_token={token}")
        r = answer(c, "manamesh-reset", {"component": "ak-stage-consent", "token": r.get("token", "")},
                   f"flow_token={token}")
        bob.refresh_from_db()
        check(len(mails) == 1 and r.get("component") == "ak-stage-access-denied" and bob.check_password(password)
              and signed_in_as(c) is None,
              "reset: a person with no phone code gets the mail and no further", json.dumps(r)[:300])
    finally:
        mail.stop()
        for d in made_devices:
            type(d).objects.filter(pk=d.pk).delete()
        for u in made_users:
            User.objects.filter(pk=u.pk).delete()
        left = User.objects.filter(username__startswith="flow-walk-").count()
        check(left == 0, "cleanup: no flow-walk account left", f"{left} left")
        check(policy_exceptions() == raised_before, "no policy raised while the walk ran",
              f"policy exceptions {raised_before} -> {policy_exceptions()}")

print(f"flow-walk: {len(FAILED)} failure(s)" if FAILED else "flow-walk: every door behaves", flush=True)
sys.exit(1 if FAILED else 0)
