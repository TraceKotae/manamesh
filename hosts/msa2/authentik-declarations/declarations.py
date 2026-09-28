"""Authentik's declarations, applied and asserted (ADR-0090; hosts/msa2/authentik-declarations.nix).

Runs INSIDE the authentik-worker container — `docker exec -i authentik-worker python -c "$(cat this)" BUDGET
[--mail-login] < bundle.json` — with the container's own environment, so it reaches the database and Mailgun
exactly as the worker does. stdin is the bundle the unit built from the repo: {"blueprints": {file: yaml},
"akadmin_keys": [...]}. An argument it does not know is a refusal (exit 2), never something to drop.

What it does, in order, one line per verdict (OK / CONVERGED / NOTE / FAIL / DEFER):
  1. waits for the server's own readiness (server up, database answering, Django ready — so migrations
     are done) and then for Authentik's own blueprints to be applied (ours point at some of them), at
     most BUDGET seconds in all; past that it DEFERS with exit 0: a not-ready server is the Gatus row's to
     report, and a failed unit at switch time would roll a migrated database back under an older image
     (the nextcloud-ready posture);
  2. reads every blueprint, then validates and applies each, in file-name order — a file that cannot be
     read, a failed validate OR a failed apply fails the run (upstream's `ak apply_blueprint` exits 0 on
     a failed apply, and nothing in Authentik reports one). It calls the importer directly, not through
     `ak shell`: that shell's handlers write an audit event for every object saved, and an apply saves
     every declared object. An account the run created is a NOTE (it has no password until a link sets
     one). Then it asserts the class the blueprints close: every sign-in, sign-up or recovery flow is the
     estate's or refuses a visitor — proven by planning each one as a visitor would — and of the
     estate's own, the one a visitor may start, the reset, asks for the mail AND the phone code before it
     writes a password or signs anyone in, neither skippable, and its sign-in ends the person's other
     sessions (read from its bindings as applied);
  3. converges and asserts what blueprints cannot declare: avatars from initials only (the default asks
     Gravatar), impersonation off, the instance's base URL naming the people's door, people unable to change
     their own address (an app's mapping sends it as verified), apps closed until a binding opens them
     (`core_default_app_access`);
  4. asserts the doors' invariants: the setup page closed, akadmin with no usable password (converged
     once — the bootstrap hash is of a password nobody keeps) and no mail address (converged once — admin
     notices are mailed to it, and Authentik mails reset links and nothing else), exactly the declared
     hardware keys and no other device (a red line names each key by its id AND its name in Authentik), no
     API token or app password on any account (upstream has no switch for them, and a token skips the
     second factor), every person's second factor a phone code, akadmin the only administrator, every
     account one a blueprint declares — read from the same files it applies — or a flow walk's throwaway
     account while it is young (a NOTE), and the way in without a key able to run: `ak
     create_recovery_key` asks the worker's user name, and uid 1600 has none in the image unless compose
     gives it one;
  5. reds a downgrade: the database has run a newer Authentik than this image (upstream only warns);
  6. with --mail-login (the hourly run only), logs in to Mailgun with the worker's own mail settings —
     STARTTLS and the SMTP login, no mail sent — and reds when it cannot: nobody asks for a reset until the
     day they need one, so the path is asked every hour instead. Never at a switch or at boot, where an SMTP
     hiccup would fail activation and roll a landing back (the users contract's rule,
     hosts/msa2/nextcloud-users.nix).

Exit 0 = every line OK/CONVERGED/NOTE, or a DEFER; exit 1 = at least one FAIL; exit 2 = arguments refused.

`--self-test` (no Authentik, no Django — the forge gate runs it on every pipeline, ci/forge-gate.yml
`authentik-declarations`): fires every branch of the pure verdicts below on seeded inputs and exits 1
naming any that misbehaves. The rest of the check runs only inside the worker, where no gate can watch.
"""

import json
import smtplib
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone


# ---- the pure verdicts (fired by --self-test) --------------------------------------------------------
# app/authentik/tools/flow-walk.py's throwaway accounts: a walk takes under a minute and deletes them at
# the end, so one older than the grace did not clean up — that one reds like any undeclared account.
WALK_PREFIX = "flow-walk-"
WALK_GRACE = timedelta(minutes=10)


def declared_usernames(entries) -> tuple[set[str], list[str]]:
    """The accounts the blueprints declare: (model, identifiers) of each user entry -> the usernames, and
    what could not be read — a user entry not identified by a plain username leaves every account
    unchecked rather than guessed."""
    names, unread = set(), []
    for model, identifiers in entries:
        if model != "authentik_core.user":
            continue
        username = identifiers.get("username") if isinstance(identifiers, dict) else None
        if isinstance(username, str) and username:
            names.add(username)
        else:
            unread.append(f"a user entry identified by {identifiers!r}")
    return names, unread


def key_verdict(held: dict, declared: set) -> tuple[str, str]:
    """akadmin's hardware keys — credential id -> the name Authentik shows for it — against the declared
    ids. The red line names each undeclared key by both, so it says which physical key it is."""
    if set(held) == declared:
        return "OK", f"akadmin holds exactly the {len(declared)} declared hardware key(s)"
    extra = ", ".join(f"{cid} ({held[cid]!r})" for cid in sorted(set(held) - declared)) or "none"
    missing = ", ".join(sorted(declared - set(held))) or "none"
    return "FAIL", f"akadmin's hardware keys differ from the declaration — undeclared: {extra}; missing: {missing}"


def account_verdicts(accounts, declared: set, unread: list, now_: datetime) -> list[tuple[str, str]]:
    """Every account but akadmin's, as (username, joined) — the anonymous user and Authentik's own
    service accounts already left out — against the usernames the blueprints declare (Daniel,
    2026-09-27: "3. ok")."""
    if unread:
        return [("FAIL", f"the declared accounts could not be read ({'; '.join(unread)}) — no account checked")]
    extra = [(name, joined) for name, joined in accounts if name not in declared]
    walking = sorted(n for n, joined in extra if n.startswith(WALK_PREFIX) and now_ - joined <= WALK_GRACE)
    undeclared = sorted(n for n, _ in extra if n not in walking)
    verdicts = []
    if walking:
        verdicts.append(("NOTE", f"a flow walk's throwaway accounts, deleted when the walk ends: {walking}"))
    if undeclared:
        verdicts.append(("FAIL", f"accounts no blueprint declares: {undeclared} — declare them in "
                                 "app/authentik/blueprints/50-accounts.yaml, or delete them at the admin door"))
    else:
        verdicts.append(("OK", f"every account is declared ({len(declared)} in the blueprints, and akadmin)"))
    return verdicts


def breakglass_verdict(whoami) -> tuple[str, str]:
    """The way in without a key, `ak create_recovery_key`, stamps the key with its caller's name —
    `whoami` is that call (getpass.getuser()), asked in the worker's own environment. The seats run as
    uid 1600, which has no name inside the image, so without a USER the break-glass fails before it makes
    anything — found so on 2026-09-27, the first day it was needed."""
    try:
        return "OK", f"the break-glass key can be made (the worker answers to {whoami()!r})"
    except (OSError, KeyError) as exc:
        return "FAIL", ("the break-glass key cannot be made — `ak create_recovery_key` asks the worker's "
                        f"user name and it has none ({type(exc).__name__}: {exc}); compose sets USER")


def mail_verdict(login) -> tuple[str, str]:
    """A reset mail leaves through Mailgun with the worker's own settings — `login` opens that connection
    (STARTTLS and the SMTP login, no mail sent) and returns whom it logged in as, and where. A reset is asked
    for on the day someone needs it, and nobody else sends through this login, so a dead credential would be
    found by the person locked out: the path is asked every hour instead (the break-glass's reason)."""
    try:
        who = login()
    except Exception as exc:  # noqa: BLE001 — any failure to log in means no reset mail goes out
        return "FAIL", (f"a reset mail cannot be sent — Mailgun's login failed ({type(exc).__name__}: {exc}); "
                        "a link from the admin door still works (app/authentik/README.md §Accounts)")
    return "OK", f"a reset mail can be sent (Mailgun accepts {who})"


def reset_verdict(steps: list[dict]) -> tuple[str, str]:
    """The reset (10-people.yaml) as its stages in plan order, each {"kind": mail|code|write|login|other,
    "guarded": whether a policy on its binding could leave it out, plus the mail's "activates", the code's
    "not_configured" and "classes", and the sign-in's "ends_others"}. A forgotten password is reset by the
    mail AND the phone code (Daniel, 2026-09-27): both must come before any password is written or anyone is
    signed in, neither skippable; the code must be the phone code alone and refuse a person with none on
    record; the mail must never turn an account on; and its sign-in ends the person's other sessions."""
    def ok_mail(s):
        return s["kind"] == "mail" and not s["guarded"]

    def ok_code(s):
        return (s["kind"] == "code" and not s["guarded"] and s.get("not_configured") == "deny"
                and s.get("classes") == ["totp"])

    problems = []
    sensitive = [i for i, s in enumerate(steps) if s["kind"] in ("write", "login")]
    if not any(s["kind"] == "write" for s in steps):
        problems.append("it writes no password")
    mail_at = next((i for i, s in enumerate(steps) if ok_mail(s)), None)
    code_at = next((i for i, s in enumerate(steps) if ok_code(s)), None)
    for i in sensitive:
        if mail_at is None or mail_at > i:
            problems.append(f"{steps[i]['kind']} at step {i + 1} comes before an unskippable mail")
        if code_at is None or code_at > i:
            problems.append(f"{steps[i]['kind']} at step {i + 1} comes before an unskippable phone code "
                            "(TOTP only, refusing a person with none)")
    if any(s["kind"] == "mail" and s.get("activates") for s in steps):
        problems.append("its mail turns accounts on")
    if any(s["kind"] == "login" and not s.get("ends_others") for s in steps):
        problems.append("its sign-in keeps the person's other sessions")
    if problems:
        return "FAIL", "the reset does not hold — " + "; ".join(problems)
    return "OK", ("the reset asks for the mail and the phone code before any password is written, and its "
                  "sign-in ends the person's other sessions")


def parse_args(args: list[str]) -> tuple[int, bool]:
    """BUDGET [--mail-login] -> (budget, whether to log in to Mailgun). Anything else raises: an argument
    this script does not know is a refusal, never something to drop."""
    if not args:
        return 600, False
    budget, *flags = args
    if not budget.isdigit() or set(flags) - {"--mail-login"} or len(flags) != len(set(flags)):
        raise ValueError(f"arguments {args!r} — expected BUDGET [--mail-login]")
    return int(budget), "--mail-login" in flags


def self_test() -> int:
    """Every branch of the pure verdicts, on seeded inputs."""
    now_ = datetime(2026, 9, 27, 20, 0, tzinfo=timezone.utc)
    young, old = now_ - timedelta(minutes=2), now_ - timedelta(hours=2)
    keys = {"id-a": "carried", "id-b": "drawer"}

    def nameless():
        raise OSError("No username set in the environment")

    def raises(exc):
        def login():
            raise exc
        return login

    def refused_args(args):
        try:
            parse_args(args)
        except ValueError:
            return True
        return False

    def levels(verdicts):
        return [v for v, _ in verdicts]

    def says(verdicts, *words):
        return all(any(w in text for _, text in verdicts) for w in words)

    # the reset as 10-people.yaml declares it, and each way it could go wrong
    def step(kind, guarded=False, **facts):
        return {"kind": kind, "guarded": guarded, **facts}

    ident, refuse = step("other"), step("other", guarded=True)
    mail, code = step("mail", activates=False), step("code", not_configured="deny", classes=["totp"])
    prompt, write, login = step("other"), step("write"), step("login", ends_others=True)
    reset = [ident, refuse, mail, code, prompt, write, login]

    def reset_fails(steps, *words):
        v = reset_verdict(steps)
        return v[0] == "FAIL" and all(w in v[1] for w in words)

    accounts = [("daniel", old)]
    cases = [
        ("user entries declare their usernames, other entries none",
         declared_usernames([("authentik_core.user", {"username": "daniel"}),
                             ("authentik_flows.flow", {"slug": "manamesh-sign-in"})]) == ({"daniel"}, [])),
        ("a user entry without a plain username is unread, never skipped",
         declared_usernames([("authentik_core.user", {"pk": 7})])[1] != []),
        ("the declared keys, held -> OK", key_verdict(keys, {"id-a", "id-b"})[0] == "OK"),
        ("no key declared and none held -> OK", key_verdict({}, set())[0] == "OK"),
        ("an undeclared key -> FAIL naming its id and its name",
         key_verdict(keys, {"id-a"}) == ("FAIL", "akadmin's hardware keys differ from the declaration — "
                                                  "undeclared: id-b ('drawer'); missing: none")),
        ("a declared key not held -> FAIL naming it",
         key_verdict({}, {"id-a"}) == ("FAIL", "akadmin's hardware keys differ from the declaration — "
                                               "undeclared: none; missing: id-a")),
        ("every account declared -> OK",
         levels(account_verdicts(accounts, {"daniel"}, [], now_)) == ["OK"]),
        ("a declared account not yet made -> still OK (the apply makes it)",
         levels(account_verdicts([], {"daniel"}, [], now_)) == ["OK"]),
        ("an undeclared account -> FAIL naming it",
         (lambda v: levels(v) == ["FAIL"] and says(v, "'mallory'"))(
             account_verdicts(accounts + [("mallory", old)], {"daniel"}, [], now_))),
        ("a young flow walk account -> NOTE, and still OK",
         (lambda v: levels(v) == ["NOTE", "OK"] and says(v, "flow-walk-x1"))(
             account_verdicts(accounts + [("flow-walk-x1", young)], {"daniel"}, [], now_))),
        ("an old flow walk account -> FAIL: the walk did not clean up",
         (lambda v: levels(v) == ["FAIL"] and says(v, "flow-walk-x1"))(
             account_verdicts(accounts + [("flow-walk-x1", old)], {"daniel"}, [], now_))),
        ("a young walk and an undeclared account -> NOTE and FAIL, each named",
         (lambda v: levels(v) == ["NOTE", "FAIL"] and says(v, "flow-walk-x1", "'mallory'"))(
             account_verdicts(accounts + [("flow-walk-x1", young), ("mallory", old)], {"daniel"}, [], now_))),
        ("declarations that could not be read -> FAIL, no account checked",
         (lambda v: levels(v) == ["FAIL"] and says(v, "no account checked"))(
             account_verdicts(accounts, {"daniel"}, ["50-accounts.yaml unread"], now_))),
        ("the worker has a user name -> the break-glass can be made",
         breakglass_verdict(lambda: "authentik") == ("OK", "the break-glass key can be made "
                                                           "(the worker answers to 'authentik')")),
        ("the worker has no user name -> FAIL naming why",
         (lambda v: v[0] == "FAIL" and "No username set" in v[1])(breakglass_verdict(nameless))),
        ("Mailgun takes the login -> a reset mail can be sent, naming whom",
         mail_verdict(lambda: "authentik@mg.manamesh.org at smtp.eu.mailgun.org:587") == (
             "OK", "a reset mail can be sent (Mailgun accepts authentik@mg.manamesh.org at smtp.eu.mailgun.org:587)")),
        ("Mailgun refuses the login -> FAIL naming the refusal",
         (lambda v: v[0] == "FAIL" and "SMTPAuthenticationError" in v[1])(mail_verdict(raises(
             smtplib.SMTPAuthenticationError(535, b"5.7.0 Mailgun is not loving your login or password"))))),
        ("Mailgun does not answer -> FAIL, never fine",
         (lambda v: v[0] == "FAIL" and "TimeoutError" in v[1])(mail_verdict(raises(TimeoutError("timed out"))))),
        ("no login or no TLS configured -> FAIL naming it",
         (lambda v: v[0] == "FAIL" and "no SMTP login" in v[1])(mail_verdict(raises(
             ValueError("no SMTP login is configured"))))),
        ("no arguments -> the default budget, no Mailgun login", parse_args([]) == (600, False)),
        ("BUDGET alone -> no Mailgun login (the switch-time run)", parse_args(["600"]) == (600, False)),
        ("BUDGET --mail-login -> the Mailgun login (the hourly run)", parse_args(["600", "--mail-login"]) == (600, True)),
        ("the reset as declared: mail, code, then the password -> OK", reset_verdict(reset)[0] == "OK"),
        ("the code after the mail, before it -> still OK: both precede the write",
         reset_verdict([ident, code, mail, prompt, write, login])[0] == "OK"),
        ("no phone code -> FAIL", reset_fails([ident, mail, prompt, write, login], "phone code")),
        ("the code after the password write -> FAIL naming the write",
         reset_fails([ident, mail, prompt, write, code, login], "write at step 4", "phone code")),
        ("a code that lets a person with none through -> FAIL",
         reset_fails([ident, mail, step("code", not_configured="skip", classes=["totp"]), write, login],
                     "phone code")),
        ("a code that takes a mailed code too -> FAIL: the mail alone would reset",
         reset_fails([ident, mail, step("code", not_configured="deny", classes=["email", "totp"]), write,
                      login], "phone code")),
        ("a code a policy could leave out -> FAIL",
         reset_fails([ident, mail, step("code", guarded=True, not_configured="deny", classes=["totp"]),
                      write, login], "phone code")),
        ("a mail a policy could leave out -> FAIL",
         reset_fails([ident, step("mail", guarded=True, activates=False), code, write, login], "mail")),
        ("a sign-in before the mail -> FAIL naming the login",
         reset_fails([ident, login, mail, code, write], "login at step 2")),
        ("no password written -> FAIL: it resets nothing",
         reset_fails([ident, mail, code, login], "writes no password")),
        ("a mail that turns accounts on -> FAIL",
         reset_fails([ident, step("mail", activates=True), code, write, login], "turns accounts on")),
        ("a sign-in that keeps the person's other sessions -> FAIL",
         reset_fails([ident, mail, code, prompt, write, step("login", ends_others=False)], "other sessions")),
        ("no stages at all -> FAIL, never fine", reset_fails([], "writes no password")),
        ("an unknown argument -> refused", refused_args(["600", "--mail"])),
        ("a budget that is not a number -> refused", refused_args(["--mail-login"])),
        ("a flag given twice -> refused", refused_args(["600", "--mail-login", "--mail-login"])),
    ]
    failed = [what for what, ok in cases if not ok]
    for what, ok in cases:
        print(f"{'PASS' if ok else 'FAIL'} {what}", flush=True)
    print(f"self-test: {len(cases) - len(failed)} of {len(cases)} passed", flush=True)
    return 1 if failed else 0


if sys.argv[1:] == ["--self-test"]:
    sys.exit(self_test())

try:
    BUDGET, MAIL_LOGIN = parse_args(sys.argv[1:])
except ValueError as exc:
    print(f"FAIL {exc}", flush=True)
    sys.exit(2)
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
from authentik.flows.models import Flow, FlowDesignation, FlowStageBinding, Stage  # noqa: E402
from authentik.flows.planner import FlowPlanner  # noqa: E402
from authentik.policies.models import PolicyBinding  # noqa: E402
from authentik.stages.authenticator import devices_for_user  # noqa: E402
from authentik.stages.authenticator_totp.models import TOTPDevice  # noqa: E402
from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage  # noqa: E402
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice  # noqa: E402
from authentik.stages.email.models import EmailStage  # noqa: E402
from authentik.stages.user_login.models import UserLoginStage  # noqa: E402
from authentik.stages.user_write.models import UserWriteStage  # noqa: E402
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


def reset_steps(flow: Flow) -> list[dict]:
    """The reset's stages in plan order, as reset_verdict reads them. A binding carrying an enabled policy
    could leave its stage out of a plan, so it counts as skippable whatever the policy says."""
    steps = []
    for binding in FlowStageBinding.objects.filter(target=flow).order_by("order"):
        stage = Stage.objects.filter(pk=binding.stage_id).select_subclasses().first()
        guarded = PolicyBinding.objects.filter(target__pbm_uuid=binding.pbm_uuid, enabled=True).exists()
        s = {"kind": "other", "guarded": guarded}
        if isinstance(stage, EmailStage):
            s.update(kind="mail", activates=stage.activate_user_on_success)
        elif isinstance(stage, AuthenticatorValidateStage):
            s.update(kind="code", not_configured=stage.not_configured_action, classes=sorted(stage.device_classes))
        elif isinstance(stage, UserWriteStage):
            s["kind"] = "write"
        elif isinstance(stage, UserLoginStage):
            s.update(kind="login", ends_others=stage.terminate_other_sessions)
        steps.append(s)
    return steps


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
        # Every file is read first: the accounts it declares come from the file itself — the list that
        # is applied is the list that is checked — and knowing which existed before tells a new one.
        # Only a user entry's identifiers are resolved here: a binding's `!KeyOf` resolves only after its
        # target is applied.
        importers, user_entries, accounts_unread = {}, [], []
        for name in sorted(blueprints):
            try:
                importer = Importer.from_string(blueprints[name])
                for entry in importer.blueprint.iter_entries():
                    model = entry.get_model(importer.blueprint)
                    if model == "authentik_core.user":
                        user_entries.append((model, entry.get_identifiers(importer.blueprint)))
            except Exception as exc:  # noqa: BLE001 — a file that cannot be read is a FAIL, never a crash
                say("FAIL", f"blueprint {name} cannot be read — {type(exc).__name__}: {exc}")
                accounts_unread.append(f"{name} could not be read")
                continue
            importers[name] = importer
        declared_accounts, unread = declared_usernames(user_entries)
        accounts_unread += unread
        existed = set(User.objects.filter(username__in=declared_accounts).values_list("username", flat=True))
        for name, importer in importers.items():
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
        for username in sorted(declared_accounts - existed):
            if User.objects.filter(username=username).exists():
                say("NOTE", f"account {username} created — no password until a link sets one "
                            "(app/authentik/README.md §Accounts)")

        # Every door into an account that is not the estate's own is closed (10-people.yaml): a flow can
        # be run by its address at either door, so the class is proven, not the flows upstream ships
        # today — each is planned the way a visitor's first request plans it, and must be refused. A
        # release that adds one reds here until it is closed.
        ours = {"manamesh-sign-in", "manamesh-admin-sign-in", "manamesh-link", "manamesh-reset"}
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

        # The one of the estate's own a visitor may start: the reset, which must ask for the mail and the
        # phone code before it writes a password or signs anyone in (10-people.yaml).
        reset = Flow.objects.filter(slug="manamesh-reset").first()
        if reset is None:
            say("FAIL", "the reset flow manamesh-reset does not exist — 10-people.yaml declares it")
        else:
            say(*reset_verdict(reset_steps(reset)))

        # ---- 3. what blueprints cannot declare ---------------------------------------------------------
        # The base URL names the people's door. Nothing reads it at 2026.8.3, but upstream will require
        # one (tenants/apps.py), and a release that builds links from it must find an address people can
        # reach. Left unset, a restart backfills it from the embedded outpost's host — on msa2 that had
        # made it the admin door (measured 2026-09-28).
        # People never change their own address: SilverBullet's email mapping sends it as verified
        # (60-silverbullet.yaml), and an address a person could set would let them claim another's account
        # there before its first sign-in binds it. Upstream's default is off; this holds it off.
        tenant.refresh_from_db()
        wanted = {"avatars": "initials", "impersonation": False, "base_url": "https://auth.manamesh.org",
                  "default_user_change_email": False}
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
            say("OK", "system settings: avatars initials, impersonation off, base URL the people's door, "
                      "people cannot change their address, apps closed until bound")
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

            # Authentik mails resets and nothing else. Admin notices go out through the same mail settings to
            # the admins' addresses; upstream's rules name no recipient at 2026.8.3 (its own blueprint still
            # writes the field's old name — measured 2026-09-28), and a release that fixes that would mail
            # akadmin's bootstrap address, root@example.com, through Mailgun. An empty address is skipped
            # (events/models.py, NotificationTransport.send_email). The bootstrap sets it only at creation.
            if akadmin.email:
                was = akadmin.email
                akadmin.email = ""
                akadmin.save(update_fields=["email"])
                say("CONVERGED", f"akadmin's address {was!r} emptied — admin notices are mailed to nobody")
            akadmin.refresh_from_db()
            if akadmin.email:
                say("FAIL", f"akadmin has an address ({akadmin.email!r}) — admin notices would be mailed")
            else:
                say("OK", "akadmin has no address — admin notices are mailed to nobody")

            declared = set(BUNDLE.get("akadmin_keys") or [])
            held, other = {}, []
            for device in devices_for_user(akadmin, confirmed=None):
                if isinstance(device, WebAuthnDevice):
                    held[device.credential_id] = device.name
                else:
                    other.append(f"{type(device).__name__} {device.name!r}")
            if other:
                say("FAIL", f"akadmin holds devices that are not hardware keys: {', '.join(other)}")
            say(*key_verdict(held, declared))

            recovery = Token.objects.filter(user=akadmin, intent="recovery").exclude(
                expiring=True, expires__lt=now()
            )
            if recovery.exists():
                say("NOTE", f"akadmin holds {recovery.count()} unexpired recovery key(s) — `ak create_recovery_key`, root on msa2")

        # The way in without a key must work on the day it is needed: asked here, in the environment every
        # `docker exec` into the worker inherits, because nobody runs the break-glass until then.
        from getpass import getuser

        say(*breakglass_verdict(getuser))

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

        # Every account is one a blueprint declares (Daniel, 2026-09-27: "3. ok"): an account here opens
        # every app that trusts Authentik, so one made by hand in the admin UI reds until it is declared
        # or deleted. akadmin is the bootstrap's; the anonymous user and Authentik's own service accounts
        # (ACCOUNTS leaves those out) are nobody's.
        people = accounts.exclude_anonymous().exclude(username="akadmin")
        for verdict in account_verdicts(
            [(u.username, u.date_joined) for u in people], declared_accounts, accounts_unread, now()
        ):
            say(*verdict)

        # ---- 5. downgrade -----------------------------------------------------------------------------
        running = Version(authentik_version())
        seen = [Version(v.version) for v in VersionHistory.objects.all()]
        if not seen:
            say("FAIL", "authentik_version_history is empty — unread, not fine")
        elif max(seen) > running:
            say("FAIL", f"DOWNGRADE: the database has run {max(seen)}, this image is {running} — restore, never switch")
        else:
            say("OK", f"no downgrade: running {running}, newest seen {max(seen)}")


# ---- 6. the reset mail's way out (the hourly run only) -------------------------------------------------
def mailgun_login() -> str:
    """Open the connection a reset's send opens — the same backend, built from the same global settings
    (stages/email/tasks.py builds `EmailStage(use_global_settings=True)`) — then close it: no mail sent."""
    from authentik.lib.config import CONFIG
    from authentik.stages.email.models import EmailStage

    user, host, port = CONFIG.get("email.username"), CONFIG.get("email.host"), CONFIG.get_int("email.port")
    # Django opens the connection without a login when either is empty, and would log in in the clear
    # without TLS — both would pass an open() while a send fails or leaks, so neither is a login here.
    if not (user and CONFIG.get("email.password")):
        raise ValueError("no SMTP login is configured (AUTHENTIK_EMAIL__USERNAME and __PASSWORD)")
    if not (CONFIG.get_bool("email.use_tls", False) or CONFIG.get_bool("email.use_ssl", False)):
        raise ValueError("neither STARTTLS nor TLS is configured — the login would go in the clear")
    backend = EmailStage(use_global_settings=True).backend
    try:
        backend.open()  # connect, STARTTLS, log in — raises on any failure (fail_silently is off)
    finally:
        backend.close()  # also drops a half-open connection
    return f"{user} at {host}:{port}"


if MAIL_LOGIN:
    say(*mail_verdict(mailgun_login))

if FAILED:
    print(f"authentik-declarations: {len(FAILED)} failure(s)", flush=True)
    sys.exit(1)
print("authentik-declarations: converged", flush=True)
