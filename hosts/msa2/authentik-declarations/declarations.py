"""Authentik's declarations, applied and asserted (ADR-0090; hosts/msa2/authentik-declarations.nix).

Runs INSIDE the authentik-worker container — `docker exec -i authentik-worker python -c "$(cat this)" BUDGET
< bundle.json` — with the container's own environment, so it reaches the database exactly as the worker
does. stdin is the bundle the unit built from the repo: {"blueprints": {file: yaml}, "akadmin_keys": [...]}.

What it does, in order, one line per verdict (OK / CONVERGED / NOTE / FAIL / DEFER):
  1. waits for the server's own readiness (server up, database answering, Django ready — so migrations
     are done) and then for Authentik's own blueprints to be applied (ours point at some of them), at
     most BUDGET seconds in all; past that it DEFERS with exit 0: a not-ready server is the Gatus row's to
     report, and a failed unit at switch time would roll a migrated database back under an older image
     (the nextcloud-ready posture);
  2. validates and applies every blueprint, in file-name order — a failed validate OR a failed apply
     fails the run (upstream's `ak apply_blueprint` exits 0 on a failed apply, and nothing in Authentik
     reports one). It calls the importer directly, not through `ak shell`: that shell's handlers write an
     audit event for every object saved, and an apply saves every declared object. Then it asserts the
     class the blueprints close: every sign-in, sign-up or recovery flow is the estate's or refuses a
     visitor — proven by planning each one as a visitor would;
  3. converges and asserts what blueprints cannot declare: avatars from initials only (the default asks
     Gravatar), impersonation off, apps closed until a binding opens them (`core_default_app_access`);
  4. asserts the doors' invariants: the setup page closed, akadmin with no usable password (converged
     once — the bootstrap hash is of a password nobody keeps), exactly the declared hardware keys and no
     other device, no API token or app password on any account (upstream has no switch for them, and a
     token skips the second factor), every person's second factor a phone code, akadmin the only
     administrator;
  5. reds a downgrade: the database has run a newer Authentik than this image (upstream only warns).

Exit 0 = every line OK/CONVERGED/NOTE, or a DEFER; exit 1 = at least one FAIL.
"""

import json
import sys
import time
import urllib.request

BUDGET = int(sys.argv[1]) if len(sys.argv) > 1 else 600
BUNDLE = json.load(sys.stdin)
FAILED = []


def say(verdict: str, what: str) -> None:
    print(f"{verdict} {what}", flush=True)
    if verdict == "FAIL":
        FAILED.append(what)


# ---- 1. readiness ----------------------------------------------------------------------------------
def ready_within(budget: int) -> tuple[bool, str]:
    deadline = time.monotonic() + budget
    last = "no answer yet"
    while True:
        try:
            req = urllib.request.Request("http://127.0.0.1:9000/-/health/ready/")
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    return True, "200"
                last = f"HTTP {resp.status}"
        except Exception as exc:  # noqa: BLE001 — every failure here means "not ready yet"
            last = f"{type(exc).__name__}: {exc}"
        if time.monotonic() >= deadline:
            return False, last
        time.sleep(5)


STARTED = time.monotonic()
ok, why = ready_within(BUDGET)
if not ok:
    say("DEFER", f"the server was not ready within {BUDGET} s ({why}) — nothing applied or asserted")
    sys.exit(0)

# ---- Django, the way manage.py sets it up ------------------------------------------------------------
from authentik.root.setup import setup  # noqa: E402

setup()
import django  # noqa: E402

django.setup()

from importlib import import_module  # noqa: E402

from django.conf import settings  # noqa: E402
from django.contrib.auth.models import AnonymousUser  # noqa: E402
from django.test import RequestFactory  # noqa: E402
from django.utils.timezone import now  # noqa: E402
from packaging.version import Version  # noqa: E402

from authentik import authentik_version  # noqa: E402
from authentik.admin.models import VersionHistory  # noqa: E402
from authentik.blueprints.models import BlueprintInstance, BlueprintInstanceStatus  # noqa: E402
from authentik.blueprints.v1.importer import Importer  # noqa: E402
from authentik.core.apps import AppAccessWithoutBindings, Setup  # noqa: E402
from authentik.core.models import Token, User, UserTypes  # noqa: E402
from authentik.events.logs import capture_logs  # noqa: E402
from authentik.flows.exceptions import EmptyFlowException, FlowNonApplicableException  # noqa: E402
from authentik.flows.models import Flow, FlowDesignation  # noqa: E402
from authentik.flows.planner import FlowPlanner  # noqa: E402
from authentik.stages.authenticator import devices_for_user  # noqa: E402
from authentik.stages.authenticator_totp.models import TOTPDevice  # noqa: E402
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice  # noqa: E402
from authentik.tenants.models import Tenant  # noqa: E402

# everyone but the service accounts Authentik makes for itself (the embedded outpost holds a managed token)
ACCOUNTS = User.objects.exclude(type=UserTypes.INTERNAL_SERVICE_ACCOUNT)
LIVE_TOKEN_INTENTS = ["api", "app_password"]
DOOR_DESIGNATIONS = [
    FlowDesignation.AUTHENTICATION,
    FlowDesignation.ENROLLMENT,
    FlowDesignation.RECOVERY,
    FlowDesignation.UNRENOLLMENT,
]


def log_lines(logs) -> str:
    return "; ".join(f"{e.log_level}: {e.event} {e.attributes or ''}".strip() for e in logs) or "no log"


def visitor_request():
    """A first request from nobody in particular, as the planner sees one at the people's door."""
    req = RequestFactory().get("/", HTTP_HOST="auth.manamesh.org", secure=True)
    req.user = AnonymousUser()
    req.session = import_module(settings.SESSION_ENGINE).SessionStore()
    return req


def live_tokens(user: User):
    return (
        Token.objects.filter(user=user, intent__in=LIVE_TOKEN_INTENTS)
        .exclude(expiring=True, expires__lt=now())
    )


tenants = list(Tenant.objects.filter(ready=True))
if not tenants:
    say("FAIL", "no ready tenant — the database answered but holds no tenant")
for tenant in tenants:
    with tenant:
        # Upstream's own blueprints (default flows, the default brand, the bootstrap) are applied by the
        # worker after it starts; ours point at some of them, so they go first. Same budget, same DEFER.
        while True:
            pending = BlueprintInstance.objects.filter(
                enabled=True, status=BlueprintInstanceStatus.UNKNOWN
            ).count()
            if not pending:
                break
            if time.monotonic() - STARTED >= BUDGET:
                say("DEFER", f"{pending} of Authentik's own blueprints still unapplied after {BUDGET} s — nothing applied or asserted")
                sys.exit(0)
            time.sleep(5)
        for broken in BlueprintInstance.objects.filter(enabled=True, status=BlueprintInstanceStatus.ERROR):
            say("NOTE", f"Authentik's own blueprint {broken.path} is in error (its instance status)")

        # ---- 2. blueprints ----------------------------------------------------------------------------
        blueprints = BUNDLE.get("blueprints") or {}
        if not blueprints:
            say("FAIL", "the bundle carries no blueprint — an empty declaration is unread, not fine")
        for name in sorted(blueprints):
            importer = Importer.from_string(blueprints[name])
            valid, logs = importer.validate()
            if not valid:
                say("FAIL", f"blueprint {name} does not validate — {log_lines(logs)}")
                continue
            with capture_logs() as logs:
                applied = importer.apply()
            if not applied:
                say("FAIL", f"blueprint {name} validated but did not apply — {log_lines(logs)}")
                continue
            say("OK", f"blueprint {name} applied")

        # Every door into an account that is not the estate's own is closed (10-people.yaml): a flow can
        # be run by its address at either door, so the class is proven, not the flows upstream ships
        # today — each is planned the way a visitor's first request plans it, and must be refused. A
        # release that adds one reds here until it is closed.
        ours = {"manamesh-sign-in", "manamesh-admin-sign-in", "manamesh-link"}
        open_doors = []
        for flow in Flow.objects.filter(designation__in=DOOR_DESIGNATIONS).exclude(slug__in=ours):
            planner = FlowPlanner(flow)
            planner.use_cache = False  # a probe, never a plan anyone continues
            try:
                planner.plan(visitor_request())
                open_doors.append(flow.slug)
            except FlowNonApplicableException:
                pass  # refused: the door is closed
            except EmptyFlowException:
                pass  # no stage at all: a visitor gets an error page, never an account
            except Exception as exc:  # noqa: BLE001 — unread is never fine
                say("FAIL", f"could not plan {flow.slug} as a visitor: {type(exc).__name__}: {exc}")
        if open_doors:
            say("FAIL", f"flows a visitor can start that sign in, sign up or recover: {sorted(open_doors)}")
        else:
            say("OK", "every sign-in, sign-up or recovery flow is the estate's or refuses a visitor")

        # ---- 3. what blueprints cannot declare ---------------------------------------------------------
        tenant.refresh_from_db()
        wanted = {"avatars": "initials", "impersonation": False}
        drift = {k: getattr(tenant, k) for k, v in wanted.items() if getattr(tenant, k) != v}
        if drift:
            for key, value in wanted.items():
                setattr(tenant, key, value)
            tenant.save(update_fields=list(wanted))
            say("CONVERGED", f"system settings {drift} -> {wanted}")
        if AppAccessWithoutBindings.get(tenant=tenant) is not False:
            AppAccessWithoutBindings.set(False, tenant=tenant)
            say("CONVERGED", "core_default_app_access -> False (an app opens only through a binding)")
        tenant.refresh_from_db()
        if all(getattr(tenant, k) == v for k, v in wanted.items()) and (
            AppAccessWithoutBindings.get(tenant=tenant) is False
        ):
            say("OK", "system settings: avatars initials, impersonation off, apps closed until bound")
        else:
            say("FAIL", "system settings did not hold after converging")

        # ---- 4. the doors' invariants ------------------------------------------------------------------
        if Setup.get(tenant=tenant) is True:
            say("OK", "the setup page is closed")
        else:
            say("FAIL", "the setup page is OPEN — the first visitor could set akadmin's password")

        akadmin = User.objects.filter(username="akadmin").first()
        if akadmin is None:
            say("FAIL", "akadmin does not exist")
        else:
            if akadmin.has_usable_password():
                akadmin.set_unusable_password()
                akadmin.save(update_fields=["password"])
                say("CONVERGED", "akadmin's password made unusable (the bootstrap hash's password is kept by nobody)")
            akadmin.refresh_from_db()
            if akadmin.has_usable_password():
                say("FAIL", "akadmin holds a usable password")
            else:
                say("OK", "akadmin has no usable password")

            declared = set(BUNDLE.get("akadmin_keys") or [])
            held, other = set(), []
            for device in devices_for_user(akadmin, confirmed=None):
                if isinstance(device, WebAuthnDevice):
                    held.add(device.credential_id)
                else:
                    other.append(f"{type(device).__name__} {device.name!r}")
            if other:
                say("FAIL", f"akadmin holds devices that are not hardware keys: {', '.join(other)}")
            if held == declared:
                say("OK", f"akadmin holds exactly the {len(declared)} declared hardware key(s)")
            else:
                extra, missing = sorted(held - declared), sorted(declared - held)
                say("FAIL", f"akadmin's hardware keys differ from the declaration — undeclared {extra}, missing {missing}")

            recovery = Token.objects.filter(user=akadmin, intent="recovery").exclude(
                expiring=True, expires__lt=now()
            )
            if recovery.exists():
                say("NOTE", f"akadmin holds {recovery.count()} unexpired recovery key(s) — `ak create_recovery_key`, root on msa2")

        accounts = ACCOUNTS.all()
        tokened = sorted({t.user.username for u in accounts for t in live_tokens(u)})
        if tokened:
            say("FAIL", f"API tokens or app passwords held by {tokened} — they skip the second factor")
        else:
            say("OK", "no API token or app password on any account")

        # The phone code is the people's only second factor (Daniel, 2026-09-27). The code stage tries a
        # code against EVERY device a person holds, whatever classes it names (authenticator_validate/
        # challenge.py), so a backup code would pass a TOTP-only door — upstream's enrollment flows for
        # anything else are closed to people (10-people.yaml), and this is the witness that they stay so.
        other_devices = sorted(
            f"{u.username}: {type(d).__name__}"
            for u in accounts.exclude(username="akadmin")
            for d in devices_for_user(u, confirmed=None)
            if not isinstance(d, TOTPDevice)
        )
        if other_devices:
            say("FAIL", f"a person holds a second factor other than the phone code: {other_devices}")
        else:
            say("OK", "every person's second factor is a phone code")

        admins = sorted(u.username for u in accounts.filter(is_active=True) if u.is_superuser)
        if admins == ["akadmin"]:
            say("OK", "akadmin is the only administrator")
        else:
            say("FAIL", f"administrators are {admins}, not akadmin alone")

        # ---- 5. downgrade -----------------------------------------------------------------------------
        running = Version(authentik_version())
        seen = [Version(v.version) for v in VersionHistory.objects.all()]
        if not seen:
            say("FAIL", "authentik_version_history is empty — unread, not fine")
        elif max(seen) > running:
            say("FAIL", f"DOWNGRADE: the database has run {max(seen)}, this image is {running} — restore, never switch")
        else:
            say("OK", f"no downgrade: running {running}, newest seen {max(seen)}")

if FAILED:
    print(f"authentik-declarations: {len(FAILED)} failure(s)", flush=True)
    sys.exit(1)
print("authentik-declarations: converged", flush=True)
