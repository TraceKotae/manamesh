"""Walk both doors' flows in-process with a throwaway account, then delete everything it made.

A dev tool (never read by the running stack): run it after anything that could change how signing in
works — an upstream line move, a blueprint edit — from msa2, as root:

    docker exec -i -e AUTHENTIK_LOG_LEVEL=warning authentik-worker \\
        python -c "$(cat app/authentik/tools/flow-walk.py)"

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
    phone code, then signs the person in; it is spent once used; the new password + code sign in.

Every account and device it creates is deleted at the end, pass or fail. The declarations check reds any
account no blueprint declares, but reads these (`flow-walk-*`) as a note while they are younger than ten
minutes — one older than that means a walk did not clean up, and it reds.
"""

import base64
import json
from importlib import import_module
import secrets
import sys
import time
from urllib.parse import parse_qs, quote, urlparse

from authentik.root.setup import setup

setup()
import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.contrib.auth.models import AnonymousUser  # noqa: E402
from django.test import Client, RequestFactory  # noqa: E402

from authentik.brands.models import Brand  # noqa: E402
from authentik.core.models import User, default_token_duration  # noqa: E402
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
with tenant:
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
    finally:
        for d in made_devices:
            type(d).objects.filter(pk=d.pk).delete()
        for u in made_users:
            User.objects.filter(pk=u.pk).delete()
        left = User.objects.filter(username__startswith="flow-walk-").count()
        check(left == 0, "cleanup: no flow-walk account left", f"{left} left")

print(f"flow-walk: {len(FAILED)} failure(s)" if FAILED else "flow-walk: every door behaves", flush=True)
sys.exit(1 if FAILED else 0)
