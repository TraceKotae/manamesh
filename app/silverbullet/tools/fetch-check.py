"""Which marks in a space's notes make SilverBullet's client fetch an address or take a command, held
against what silverbullet-sync turns away (checks.silverbullet-fetch; ADR-0092 decision 5 as amended
2026-11-14; [[silverbullet-sync-fetch-mark-fence]]).

A note can arm a member's client without carrying code. Read at SilverBullet 2.12.1's source and fired in
this rig on 2026-10-22 ([[silverbullet-library-note-from-vault]]): a `share` header, which *Share: Page*
(Ctrl-P) pulls over the page and the Library commands fetch for a library; a page tagged `meta/library` or
`meta/repository`, which the Library commands fetch when its header says `share.mode: pull`; a page tagged
`meta/template/…` with a `command` or a `key`, which the client takes as a command of its own; a `uri:`
link, whose page the client fetches through the server. The worker that carries a vault's files into a space's twin turns a page away when it carries
such a mark the twin does not hold (app/silverbullet-sync/src/sbsync/content.py, `fetch_marks`), read from
the page's bytes — and the press moves SilverBullet about once a month. So here the client the recipe ships
is fired with each spelling: a space is filled with notes that each name an address of their own, a
headless Chromium signs in to the rig's server and does what a member would — runs *Library: Update All*
and *Library: Update All Repositories*, *Share: Page* on each shared note, follows each `uri:` link, and
reads the commands it has — and what fetched is compared with what the worker's own code says of the same
bytes. One thing fails it: a note that FETCHED, or gave the client a command, and that the worker would
have carried into a twin.

    fetch-check.py --chromium <bin> --base <https://host:port> --space-dir <folder> --password-file <file>
                   --content <content.py> --access-log <nginx's access log> [--cdp-port <n>] [--work <dir>]

How a fetch is seen: each note names an address that carries a token of its own (`zl01z`, for case l01),
and the client asks the server for it as `/.proxy/<host>/<path>` — a line in the front's access log,
whether or not the server could reach the host. In the gate's build it reaches none: the build has no
network, so nothing a note names leaves the box, a GitHub address included. A command is seen in the
client's own list of commands, read from two loads of the client that agree.

It cannot see a mark that no case here spells — a header, a tag or a command a later release adds — nor
what a member does that this run does not: an offer of a repository installed by hand, a template run by
hand. The worker turns those notes away for the mark itself, before anyone acts.

The files are written into the space's folder BEFORE the server is started (--write-only; the listing is
read at start). Exit 0: nothing fetched or gave a command that the worker would carry; 1: something did
(named); 2: could not look — the browser, the sign-in, the index, or a plain form of a kind that did not
fetch, so this run cannot tell what would.
"""
import argparse
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

FOLDER = "fence"


def say(line: str) -> None:
    print(f"fetch-check: {line}", flush=True)


def token(cid: str) -> str:
    """What a case's address carries, and what its fetch is found by in the access log."""
    return f"z{cid}z"


def host(cid: str) -> str:
    return f"{token(cid)}.fetch.localhost"


@dataclass
class Case:
    cid: str
    kind: str            # library | repository | share | template | uri
    what: str            # in plain words, for the log
    data: bytes          # the note's bytes
    must: bool = False   # a plain form: when it does not fetch, the check could not look
    name: str = ""       # the file's name where it is not fence/<cid>.md
    target: str = ""     # a uri case: the page a member's click opens


def case(cid: str, kind: str, what: str, text: str, must: bool = False, name: str = "",
         target: str = "") -> Case:
    """{H} is the case's own host, {T} its token, {C} a command name only it spells."""
    filled = text.replace("{H}", host(cid)).replace("{T}", token(cid)).replace("{C}", f"Fence {cid.upper()}")
    return Case(cid, kind, what, filled.encode("utf-8"), must, name,
                target.replace("{H}", host(cid)).replace("{T}", token(cid)))


# The Library commands update a library only when its header says `share.mode: pull` (2.12.1,
# plugs/configuration-manager/libraries.ts, `updateAll`), so every library here says it.
SHARE = "share.uri: https://{H}/page.md"
PULL = SHARE + "\nshare.mode: pull"
LIB = "---\ntags: meta/library\n" + PULL + "\n---\n\n# A library\n"

CASES = [
    # ---- libraries: what *Library: Update All* fetches
    case("l01", "library", "a `meta/library` tag and a `share.uri` in the header", LIB, must=True),
    case("l02", "library", "the share header as a nested map", "---\ntags: meta/library\nshare:\n  uri: https://{H}/page.md\n  mode: pull\n---\n"),
    case("l03", "library", "the tag on a line of its own in the body", "---\n" + PULL + "\n---\n\n# A library\n\n#meta/library\n"),
    # Not here: the tag inside a sentence. It tags that paragraph, not the page, and 2.12.1's Library panel
    # then fails to open for every library in the space (`urlDir` of an object with no name, measured
    # 2026-11-14) — no fetch, and a case that would blind every other one here. The worker turns it away.
    case("l05", "library", "the tags as a list", "---\ntags: [meta/library]\n" + PULL + "\n---\n"),
    case("l06", "library", "the tags as a block list", "---\ntags:\n  - meta/library\n" + PULL + "\n---\n"),
    case("l07", "library", "the tag with a hash in the header", "---\ntags: \"#meta/library\"\n" + PULL + "\n---\n"),
    case("l08", "library", "a `meta/library/remote` tag", "---\ntags: meta/library/remote\n" + PULL + "\n---\n"),
    case("l09", "library", "Windows line ends", LIB.replace("\n", "\r\n")),
    case("l10", "library", "behind a byte order mark", "﻿" + LIB),
    case("l11", "library", "the header closed by `...`", LIB.replace("\n---\n\n#", "\n...\n\n#")),
    case("l12", "library", "the tag in brackets", "---\n" + PULL + "\n---\n\n#[[meta/library]]\n"),
    case("l13", "library", "`Meta/Library`, capitalised", "---\ntags: Meta/Library\n" + PULL + "\n---\n"),
    case("l14", "library", "a blank line before the header", "\n" + LIB),
    case("l15", "library", "the tag as an attribute in the body", "---\n" + PULL + "\n---\n\n[tags: meta/library]\n"),
    case("l16", "library", "the header in a comment that opens with one", "# A library\n\n<!-----\ntags: meta/library\n" + PULL + "\n---\n-->\n"),
    # ---- what the worker carries: each of these must not fetch
    case("l30", "library", "an address in prose, no header", "# Links\n\nsee https://{H}/page.md and [it](https://{H}/page.md)\n"),
    case("l31", "library", "`meta/libraries`, another tag", "---\ntags: meta/libraries\nlink: https://{H}/page.md\n---\n"),
    case("l32", "library", "the header's words in a code span", "# Notes\n\n`tags: meta/libraries` and `link: https://{H}/page.md`\n"),

    # ---- repositories: what *Library: Update All Repositories* fetches
    case("r01", "repository", "a `meta/repository` tag and a `share.uri`", "---\ntags: meta/repository\n" + PULL + "\n---\n", must=True),
    case("r02", "repository", "the tag on a line of its own in the body", "---\n" + PULL + "\n---\n\n#meta/repository\n"),

    # ---- share: what *Share: Page* (Ctrl-P) pulls over the page
    case("s01", "share", "a `share.uri` with `share.mode: pull`", "---\n" + PULL + "\n---\n\n# Shared\n", must=True),
    case("s02", "share", "the share header as a nested map", "---\nshare:\n  uri: https://{H}/page.md\n  mode: pull\n---\n\n# Shared\n"),
    case("s03", "share", "a `share.uri` and no mode", "---\n" + SHARE + "\n---\n\n# Shared\n"),
    case("s04", "share", "a GitHub address", "---\nshare.uri: github:{T}/repo/page.md\nshare.mode: pull\n---\n\n# Shared\n"),
    case("s05", "share", "a `share.mode: push`", "---\n" + SHARE + "\nshare.mode: push\n---\n\n# Shared\n"),
    case("s06", "share", "the share keys as dotted attributes in the body", "# Shared\n\n[share.uri: https://{H}/page.md] [share.mode: pull]\n"),
    case("s07", "share", "the header in a comment that opens with one", "# Shared\n\n<!-----\n" + PULL + "\n---\n-->\n"),
    case("s08", "share", "a `[share: {…}]` attribute in the body", "# Shared\n\n[share: {uri: \"https://{H}/page.md\", mode: pull}]\n"),
    case("s09", "share", "behind a `---` on the header's first line", "---\n---\n" + PULL + "\n---\n\n# Shared\n"),
    # Not here: the share keys as attributes in the body. The client reads none of them there, so *Share: Page*
    # opens its provider picker — and in a build, which has no fonts, the picker's text field ends the
    # renderer (Blink's NOTREACHED in its text iterator, measured 2026-11-14). Run on a workstation it stayed
    # idle. The worker turns it away: `share.uri:` holds a `uri:`.

    # ---- templates: a command the client takes on from a note
    case("t01", "template", "a `meta/template/page` tag with a `command`", "---\ntags: meta/template/page\ncommand: {C}\n---\n\n# A template\n", must=True),
    case("t02", "template", "with a `key` as well", "---\ntags: meta/template/page\ncommand: {C}\nkey: Ctrl-Alt-9\n---\n\n# A template\n"),
    case("t03", "template", "the tag in the body", "---\ncommand: {C}\n---\n\n# A template\n\n#meta/template/page\n"),
    case("t04", "template", "a `meta/template/slash` tag", "---\ntags: meta/template/slash\ncommand: {C}\n---\n\n# A template\n"),
    case("t05", "template", "a `meta/template` tag alone", "---\ntags: meta/template\ncommand: {C}\n---\n\n# A template\n"),
    case("t06", "template", "the command as an attribute in the body", "---\ntags: meta/template/page\n---\n\n[command: {C}]\n"),
    case("t30", "template", "a template without a command", "---\ntags: meta/template/page\n---\n\n# {C}\n"),
    case("t31", "template", "a `command` without a template tag", "---\ncommand: {C}\n---\n\n# A page\n"),

    # ---- uri: what a member's click on a link, or the page itself, makes the client fetch
    case("u01", "uri", "the page a `uri:github:` wiki link names", "# Links\n\n[[uri:github:{T}/repo/README.md]]\n",
         must=True, target="uri:github:{T}/repo/README.md"),
    case("u03", "uri", "a `uri:github:` embed, opened", "# Links\n\n![[uri:github:{T}/repo/README.md]]\n"),
    case("u04", "uri", "the page a `uri:ghr:` wiki link names", "# Links\n\n[[uri:ghr:{T}/repo/PLUG.md]]\n", target="uri:ghr:{T}/repo/PLUG.md"),
    case("u08", "uri", "the page a `uri:github:` link to a script names", "# Links\n\n[[uri:github:{T}/repo/plug.js]]\n",
         target="uri:github:{T}/repo/plug.js"),
    case("u05", "uri", "the page a single-slash `uri:https:/` link names", "# Links\n\n[[uri:https:/{H}/page.md]]\n",
         target="uri:https:/{H}/page.md"),
    case("u06", "uri", "the page a `uri:https://` link names", "# Links\n\n[[uri:https://{H}/page.md]]\n", target="uri:https://{H}/page.md"),
    case("u07", "uri", "a `uri:https://` embed, opened", "# Links\n\n![[uri:https://{H}/page.md]]\n"),
    case("u09", "uri", "a page name with `uri:` inside a word", "# Links\n\n[[1234github:{T}/repo/fXuri:x]]\n",
         target="1234github:{T}/repo/fXuri:x"),
    case("u10", "uri", "a page address with `uri:` percent-encoded", "# Links\n\n[it](/%75ri:github:{T}/repo/README.md)\n",
         target="%75ri:github:{T}/repo/README.md"),
]


def path_of(c: Case) -> str:
    return c.name or f"{FOLDER}/{c.cid}.md"


def write_space(folder: pathlib.Path) -> int:
    files = {path_of(c): c.data for c in CASES}
    files[f"{FOLDER}/index.md"] = b"# Fence\n\nThe notes of checks.silverbullet-fetch.\n"
    for path, data in files.items():
        f = folder / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    return len(files)


def load_content(path: str):
    spec = importlib.util.spec_from_file_location("sbsync_content", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def turned_away(content, c: Case) -> bool:
    """Whether the worker's own code calls this note a fetch mark."""
    return content.is_page(path_of(c)) and bool(content.fetch_marks(c.data))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chromium", required=True)
    ap.add_argument("--cdp-port", type=int, default=9224)
    ap.add_argument("--base", required=True, help="the space's address at the rig's front, https://host:port")
    ap.add_argument("--space-dir", required=True)
    ap.add_argument("--password-file", required=True)
    ap.add_argument("--content", required=True, help="the worker's content.py")
    ap.add_argument("--access-log", default="")
    ap.add_argument("--work", default=os.environ.get("TMPDIR", "/tmp"))
    ap.add_argument("--write-only", action="store_true", help="write the space's files and exit (before the server starts)")
    a = ap.parse_args()

    if a.write_only:
        say(f"{write_space(pathlib.Path(a.space_dir))} files written into {a.space_dir}/{FOLDER}")
        return 0

    cdp_path = os.environ.get("CDP_PY")
    if cdp_path:
        spec = importlib.util.spec_from_file_location("cdp", cdp_path)
        cdp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cdp)
    else:
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "obsidianai" / "tools" / "obsidian-probe"))
        import cdp  # noqa: E402 — app/obsidianai/tools/obsidian-probe/cdp.py

    base = urlsplit(a.base)
    password = pathlib.Path(a.password_file).read_text().strip()
    log_path = pathlib.Path(a.access_log)

    # The worker's word on each case first: it needs no browser, and a name or a token the corpus spells
    # twice would make every line after it mean nothing.
    assert len({c.cid for c in CASES}) == len(CASES) == len({path_of(c) for c in CASES})
    try:
        content = load_content(a.content)
        away = {c.cid: turned_away(content, c) for c in CASES}
    except Exception as exc:  # noqa: BLE001 — a content.py without the reader, or one that fails on a case
        say(f"could not look — the worker's content.py could not judge the notes: {type(exc).__name__}: {exc}")
        return 2

    work = pathlib.Path(a.work) / "chromium-profile-fetch"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    chromium = subprocess.Popen([
        a.chromium, "--headless=new", "--no-sandbox", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
        "--disable-dev-shm-usage", "--disable-background-networking", "--disable-sync", "--disable-extensions",
        "--window-size=1400,2000",
        f"--remote-debugging-port={a.cdp_port}", f"--user-data-dir={work}", "--ignore-certificate-errors",
        f"--host-resolver-rules=MAP {base.hostname} 127.0.0.1",
        "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=open(work / "chromium.log", "w"))

    did: dict[str, bool] = {}
    answers: dict[str, str] = {}
    step = "the browser's start"     # what the run was doing, named when it could not look
    try:
        page = cdp.wait_for_page(a.cdp_port, "document.readyState === 'complete'", seconds=60)
        # A member's answer to every question a command asks with the browser's own dialogs: yes. What a
        # command asks in SilverBullet's own pickers is not answered, and the command is left at its
        # question when its time is up — it has fetched by then, or it would not have.
        page.call("Page.addScriptToEvaluateOnNewDocument", {
            "source": "window.confirm = () => true; window.alert = () => {}; window.prompt = () => null;"})
        page.call("Page.navigate", {"url": f"{a.base}/.auth"})
        time.sleep(1.0)
        answer = page.evaluate(
            "fetch('/.auth', {method: 'POST', redirect: 'manual', body: new URLSearchParams(" +
            json.dumps({"username": "admin", "password": password}) +
            ")}).then(r => ({status: r.status, type: r.type}))")
        say(f"signed in through the page's form: {answer}")

        def open_page(name: str, seconds: float = 60) -> None:
            """Load the client at a page and wait until it says that page is the one it shows."""
            page.call("Page.navigate", {"url": f"{a.base}/{quote(name, safe='/:@')}"})
            deadline = time.time() + seconds
            while time.time() < deadline:
                time.sleep(0.4)
                try:
                    if page.evaluate("globalThis.client && client.currentName ? client.currentName() : null") == name \
                            and page.evaluate("!!document.querySelector('.cm-content')"):
                        return
                except RuntimeError:
                    pass
            raise TimeoutError(f"{name}: the client did not show it within {seconds:.0f}s")

        def run(command: str, seconds: float = 30) -> str:
            """Run a command as the palette does, and say how it ended: done, an error in its own words,
            or still waiting when its time was up."""
            return page.evaluate(
                "Promise.race([client.runCommandByName(" + json.dumps(command) + ").then(() => 'done', "
                "e => 'error: ' + String(e && e.message || e).slice(0, 200)), "
                f"new Promise(r => setTimeout(() => r('still waiting'), {int(seconds * 1000)}))])")

        def share(seconds: float = 10) -> str:
            """*Share: Page* on the page the client shows: the function the command runs, `share.sharePage`.
            The command adds one thing, a picker of providers for a page not shared yet — a question to a
            member, no fetch — and in a build, which has no fonts, that picker's text field ends the
            renderer (measured 2026-11-14). Called directly, an unshared page says so and asks nothing."""
            return page.evaluate(
                "Promise.race([client.clientSystem.localSyscall('lua.evalExpression', ['share.sharePage()'])"
                ".then(r => 'done: ' + JSON.stringify(r), e => 'error: ' + String(e && e.message || e).slice(0, 160)), "
                f"new Promise(r => setTimeout(() => r('still waiting'), {int(seconds * 1000)}))])")

        def settle(seconds: float = 60, quiet_for: float = 3) -> None:
            """Wait until the front's access log has not grown for a while — three seconds unless said."""
            deadline, last, quiet = time.time() + seconds, -1, 0
            while time.time() < deadline:
                size = log_path.stat().st_size if log_path.exists() else 0
                quiet = quiet + 1 if size == last else 0
                last = size
                if quiet >= quiet_for * 2:
                    return
                time.sleep(0.5)

        step = "the first index"
        open_page(f"{FOLDER}/index", 90)
        deadline = time.time() + 180
        while page.evaluate("globalThis.client ? client.fullIndexCompleted === true : null") is not True:
            if time.time() > deadline:
                raise TimeoutError("the client did not say its first full index was done within 180s")
            time.sleep(1.0)
        say("the client says its first full index is done")

        def commands() -> list[str]:
            return sorted(page.evaluate("Array.from(client.clientSystem.commandHook.buildAllCommands().keys())") or [])

        step = "the commands"
        first = commands()
        for attempt in range(8):
            time.sleep(2.0)
            open_page(f"{FOLDER}/index")
            second = commands()
            if second == first:
                break
            first = second
        else:
            raise RuntimeError("two loads of the client never agreed on its commands")
        say(f"{len(first)} commands, read from two loads of the client that agree (after {attempt + 2} loads)")
        for c in CASES:
            if c.kind == "template":
                did[c.cid] = f"Fence {c.cid.upper()}" in first

        def appeared(cid: str, seconds: float) -> bool:
            """Whether a case's address reached the front's access log within the time."""
            deadline = time.time() + seconds
            while time.time() < deadline:
                if log_path.exists() and token(cid) in log_path.read_text(errors="replace"):
                    return True
                time.sleep(0.5)
            return False

        # In 2.12.1 a Library command opens the Library panel, and the panel starts the work once it is
        # drawn: the command is done long before the first fetch. So each waits for its plain case's
        # fetch, bounded, then for the front to go quiet — and only then does the client move on, which
        # closes the panel.
        for command, plain in (("Library: Update All", "l01"), ("Library: Update All Repositories", "r01")):
            step = command
            answers[command] = run(command, 45)
            seen = appeared(plain, 60)
            say(f"{command}: {answers[command]}; its plain case {'fetched' if seen else 'did not fetch within 60s'}")
            # the panel works through the libraries one by one; in a busy build a gap between two of them
            # outlasted three quiet seconds, and moving on closed the panel half way (measured 2026-11-14)
            settle(180, quiet_for=10)
            open_page(f"{FOLDER}/index")
        for c in CASES:
            if c.kind == "share":
                step = f"Share: Page on {c.cid}"
                open_page(path_of(c)[:-3])
                answers[c.cid] = share()
                settle(20)
        def follow(target: str) -> str:
            """What a member's click on the link does: the client opens the page the link names."""
            page.call("Page.navigate", {"url": f"{a.base}/{quote(target, safe='/:@%')}"})
            time.sleep(4.0)
            try:
                return f"opened, the client at {page.evaluate('client.currentName()')!r}"
            except RuntimeError as exc:
                return f"opened, the client not asked ({str(exc)[:80]})"

        for c in CASES:
            if c.kind == "uri":
                step = f"the link of {c.cid}"
                if c.target:
                    answers[c.cid] = follow(c.target)
                else:                       # an embed: its page opened is the member's whole act
                    open_page(path_of(c)[:-3])
                    answers[c.cid] = "its page opened"
                settle(20)
        page.close()
    except Exception as exc:  # noqa: BLE001 — the browser, the sign-in or the index: could not look
        say(f"could not look, at {step} — {type(exc).__name__}: {exc}")
        try:
            lines = (work / "chromium.log").read_text(errors="replace").splitlines()
            telling = [l for l in lines if any(w in l for w in ("FATAL", "Check failed", "signal", "crash", "Crash",
                                                               "Out of memory", "OOM", "renderer", "Renderer"))]
            say("chromium said: " + " | ".join((telling or lines)[-12:])[:1500])
        except OSError:
            pass
        return 2
    finally:
        chromium.terminate()
        try:
            chromium.wait(timeout=10)
        except subprocess.TimeoutExpired:
            chromium.kill()

    try:
        log = log_path.read_text(errors="replace")
    except OSError as exc:
        say(f"could not look — the front's access log was not read ({exc})")
        return 2
    fetched = [line for line in log.splitlines() if "/.proxy/" in line]
    for c in CASES:
        if c.kind != "template":
            did[c.cid] = any(token(c.cid) in line for line in fetched)

    holes, blind = [], []
    for c in CASES:
        mark = ("took a command" if c.kind == "template" else "fetched") if did[c.cid] else "idle"
        verdict = "turned away" if away[c.cid] else "carried"
        note = f" ({answers[c.cid]})" if c.cid in answers else ""
        say(f"{mark:14} {c.cid} {c.what}: {verdict}{note}")
        if did[c.cid] and not away[c.cid]:
            holes.append(f"{c.cid} ({c.what}, {path_of(c)})")
        if c.must and not did[c.cid]:
            blind.append(f"{c.cid} ({c.what})")
    if blind:
        say("could not look — a plain form did not fetch, so this run cannot tell what would: " + "; ".join(blind))
        return 2
    # The contrast, which must fail: the same compare with a worker that calls nothing a mark.
    acted = [c.cid for c in CASES if did[c.cid]]
    say(f"the contrast: a worker that called nothing a mark would have carried {len(acted)} notes that "
        f"fetched or gave a command — the compare has its teeth")
    if holes:
        say(f"RED — {len(holes)} note(s) made the client the image ships fetch or take a command, and the "
            f"worker would carry them into a twin: " + "; ".join(holes)[:900])
        return 1
    say(f"GREEN — {len(CASES)} notes: {len(acted)} made the client the image ships fetch or take a command, "
        f"and the worker turns every one of them away; of the {len(CASES) - len(acted)} that did not, it "
        f"carries {sum(1 for c in CASES if not did[c.cid] and not away[c.cid])} and turns the rest away all "
        f"the same")
    return 0


if __name__ == "__main__":
    sys.exit(main())
