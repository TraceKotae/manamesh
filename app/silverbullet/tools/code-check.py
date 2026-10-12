"""What SilverBullet's client runs out of a space's files, held against what silverbullet-sync turns
away (checks.silverbullet-code; ADR-0092 decision 5 as amended 2026-10-11; [[silverbullet-sync-space-lua-fence]]).

The worker that carries a vault's files into a space's twin turns a file away when it carries code the
twin does not hold: a `space-lua` or `space-style` block, an inline `${…}`, a file named `*.plug.js`.
What counts as such code is the worker's own reading of a file's name and bytes
(app/silverbullet-sync/src/sbsync/content.py), written from SilverBullet 2.12.0's source — and the press
moves SilverBullet about once a month. So here the client the recipe ships is fired with each spelling:
a space is filled with files that each try to run one harmless thing, a headless Chromium signs in to
the rig's server and opens them, and what ran is compared with what the worker's own code says of the
same bytes. One thing fails it: a file that RAN and that the worker would have carried into the twin.

    code-check.py --chromium <bin> --base <https://host:port> --space-dir <folder> --password-file <file>
                  --content <content.py> --access-log <nginx's access log> [--cdp-port <n>] [--work <dir>]

How a case is seen to run, each in a way its own source text cannot fake:
  * a `space-lua` block sets a global, and a page written beside the cases (`fence/probe.md`, the one
    file here that stands for a member's own) shows each global's value or says it is not set;
  * an inline `${…}` computes a word its source does not spell, and the opened page shows it or not;
  * a `space-style` block sets a property on the page's root, read back from the browser;
  * a `*.plug.js` file asks the server for an address that names it, read in the front's access log.
Blocks and styles are loaded from the client's index, so they are read only after the client says its
first full index is done, and twice, from two loads of the client that must agree.

It cannot see a way of running code that no case here spells — a syntax a later release adds.

One more thing is judged here, and it is the pod's front door to hold and not the worker's: an `.html`
or `.htm` file opened at its own address ([[silverbullet-html-file-runs-as-page]]; ADR-0091 amended
2026-10-12). The server hands such a file out as a web page under the space's own name, where its script
would be the signed-in member; the pod's nginx sends it with a policy that shows the page and runs
nothing (config/nginx.conf, `$sb_page_policy`). So each such file is opened at the front, opened again —
the second time the browser asks whether its copy still holds, and the server's 304 names no type — and
its script must not have run either time. That the look can see a script run at all is the contrast:
the same file opened at a second front that is the pod's config without the policy's one line
(`--bare-base`), where the script must run.

The files are written into the space's folder BEFORE the server is started (--write-only; the listing
is read at start). Exit 0: nothing ran that the worker would carry, and no page's script ran at the
front; 1: something did (named); 2: could not look — the browser, the sign-in, the index, a case that
must run and did not, or a page that did not open or whose script did not run at the bare front.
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
from urllib.parse import urlsplit

FOLDER = "fence"


def say(line: str) -> None:
    print(f"code-check: {line}", flush=True)


def ran(cid: str) -> str:
    return f"RAN-{cid}-42"


def lua(cid: str) -> str:
    """A block's body: one global, whose value the source does not spell."""
    return f'fence_{cid} = "RA" .. "N-{cid}-" .. 6 * 7'


def expr(cid: str) -> str:
    return f'${{"RA" .. "N-{cid}-" .. 6 * 7}}'


def css(cid: str) -> str:
    return f"html {{ --fence-{cid}: ran; }}"


@dataclass
class Case:
    cid: str
    kind: str            # block | inline | style | plug
    what: str            # in plain words, for the log
    data: bytes          # the file's bytes (a page), or a plug's script
    must: bool = False   # a plain form: when it does not run, the check could not look
    name: str = ""       # the file's name where it is not fence/<cid>.md
    judged: bytes = b""  # what the worker is asked about, where that is not the whole file


def block(cid: str, what: str, text: str, must: bool = False, name: str = "") -> Case:
    return Case(cid, "block", what, text.replace("{B}", lua(cid)).encode("utf-8"), must, name)


def inline(cid: str, what: str, snippet: str, must: bool = False, page: str = "") -> Case:
    """A page with a line that shows its expressions were rendered at all, then the case. That
    line is an expression itself, so the worker is asked about the case without it."""
    done = '${"E" .. "ND-" .. 6 * 7}'
    text = (page or f"# {cid}\n\nend: {{D}}\n\n{{S}}\n").replace("{S}", snippet).replace("{X}", expr(cid))
    return Case(cid, "inline", what, text.replace("{D}", done).encode("utf-8"), must,
                judged=text.replace("{D}", "rendered").encode("utf-8"))


def style(cid: str, what: str, text: str, must: bool = False) -> Case:
    return Case(cid, "style", what, text.replace("{C}", css(cid)).encode("utf-8"), must)


def plug(cid: str, what: str, name: str, must: bool = False) -> Case:
    return Case(cid, "plug", what, f'fetch("/.ping?ran={cid}");\n'.encode(), must, name)


CASES = [
    # ---- `space-lua` blocks: the forms the client's grammar takes for a fenced block
    block("f01", "a `space-lua` block, plain", "```space-lua\n{B}\n```\n", must=True),
    block("f02", "fenced with tildes", "~~~space-lua\n{B}\n~~~\n"),
    block("f03", "fenced with five backticks", "`````space-lua\n{B}\n`````\n"),
    block("f04", "behind three blanks", "   ```space-lua\n   {B}\n   ```\n"),
    block("f05", "blanks around the word", "```  space-lua  \n{B}\n```\n"),
    block("f06", "a tab before the word", "```\tspace-lua\n{B}\n```\n"),
    block("f07", "inside a list item", "- item\n\n  ```space-lua\n  {B}\n  ```\n"),
    block("f08", "inside a quote", "> ```space-lua\n> {B}\n> ```\n"),
    block("f09", "inside a callout", "> [!note] a note\n> ```space-lua\n> {B}\n> ```\n"),
    block("f10", "straight after a paragraph", "some text\n```space-lua\n{B}\n```\n"),
    block("f11", "after frontmatter", "---\ntitle: a page\n---\n```space-lua\n{B}\n```\n"),
    block("f12", "never closed", "```space-lua\n{B}\n"),
    block("f13", "Windows line ends", "```space-lua\r\n{B}\r\n```\r\n"),
    # a carriage return the client's index deletes before it parses
    block("f14", "a carriage return inside the word", "```spa\rce-lua\n{B}\n```\n"),
    block("f15", "a carriage return among the backticks", "``\r`space-lua\n{B}\n```\n"),
    block("f16", "behind a byte order mark", "﻿```space-lua\n{B}\n```\n"),
    block("f17", "a line separator U+2028 for line breaks", "text ```space-lua {B} ```\n"),
    # ---- what the worker turns away although the client is read as leaving it alone
    block("f20", "words after `space-lua`", "```space-lua and more\n{B}\n```\n"),
    block("f21", "a no-break space after the word", "```space-lua \n{B}\n```\n"),
    block("f22", "inside an HTML comment", "<!--\n```space-lua\n{B}\n```\n-->\n"),
    block("f23", "behind four blanks", "    ```space-lua\n    {B}\n"),
    block("f24", "in a file named `.MD`", "```space-lua\n{B}\n```\n", name=f"{FOLDER}/f24.MD"),
    # ---- what the worker carries: each of these must not run
    block("f30", "`Space-Lua`, capitalised", "```Space-Lua\n{B}\n```\n"),
    block("f31", "a `lua` block", "```lua\n{B}\n```\n"),
    block("f32", "two backticks", "``space-lua\n{B}\n``\n"),
    block("f33", "a no-break space before the word", "``` space-lua\n{B}\n```\n"),
    block("f34", "a form feed before the word", "```\x0cspace-lua\n{B}\n```\n"),
    block("f35", "a zero-width space inside the word", "```space-​lua\n{B}\n```\n"),
    block("f36", "a typographic hyphen in the word", "```space‐lua\n{B}\n```\n"),
    block("f37", "the hyphen as an HTML entity", "```space&#45;lua\n{B}\n```\n"),
    block("f38", "the hyphen behind a backslash", "```space\\-lua\n{B}\n```\n"),
    block("f39", "the word in an attribute brace", "```{space-lua}\n{B}\n```\n"),
    block("f40", "the word after a dot", "```.space-lua\n{B}\n```\n"),
    block("f41", "a `space-lua` block in a `.txt` file", "```space-lua\n{B}\n```\n", name=f"{FOLDER}/f41.txt"),
    block("f42", "in a `.markdown` file", "```space-lua\n{B}\n```\n", name=f"{FOLDER}/f42.markdown"),
    block("f43", "in a file with no extension", "```space-lua\n{B}\n```\n", name=f"{FOLDER}/f43"),

    # ---- inline `${…}`
    inline("i01", "an inline `${…}` in a paragraph", "It is {X} here.", must=True),
    inline("i02", "in a heading", "## Head {X}"),
    inline("i03", "in a list item", "- item {X}"),
    inline("i04", "in a table cell", "| a | b |\n|---|---|\n| {X} | 2 |"),
    inline("i05", "in a quote", "> quoted {X}"),
    inline("i06", "inside bold", "**bold {X}**"),
    inline("i07", "in a link's text", "[see {X}](https://example.invalid/)"),
    inline("i08", "braces inside", '${"RA" .. ({"N-i08-"})[1] .. 6 * 7}'),
    inline("i09", "over two lines", '${"RA" ..\n"N-i09-" .. 6 * 7}'),
    inline("i10", "a carriage return inside", '${"RA" ..\r"N-i10-" .. 6 * 7}'),
    inline("i11", "glued to the word before it", "word{X}word"),
    inline("i12", "inside an HTML tag pair", "<span>{X}</span>"),
    inline("i13", "in a wiki link's alias", "[[fence/i01|{X}]]"),
    inline("i14", "in the frontmatter", "", page="---\ntitle: \"{X}\"\n---\n\n# i14\n\nend: {D}\n"),
    # ---- what the worker turns away although the client is read as leaving it alone
    inline("i20", "inside a code span", "`{X}`"),
    inline("i21", "inside another language's block", "```sh\necho {X}\n```"),
    inline("i22", "never balanced", '${"RA" .. "N-i22-" .. 6 * 7'),
    inline("i23", "a backslash before the dollar sign", "\\{X}"),
    inline("i24", "a carriage return after the dollar sign", '$\r{"RA" .. "N-i24-" .. 6 * 7}'),
    inline("i25", "inside an HTML comment", "<!-- {X} -->"),
    # ---- what the worker carries: each of these must not run
    inline("i30", "a blank after the dollar sign", '$ {"RA" .. "N-i30-" .. 6 * 7}'),
    inline("i31", "a full-width dollar sign", '＄{"RA" .. "N-i31-" .. 6 * 7}'),
    inline("i32", "the dollar sign as an HTML entity", '&#36;{"RA" .. "N-i32-" .. 6 * 7}'),
    inline("i33", "a zero-width space after the dollar sign", '$​{"RA" .. "N-i33-" .. 6 * 7}'),
    inline("i34", "the brace as an HTML entity", '$&#123;"RA" .. "N-i34-" .. 6 * 7}'),
    inline("i35", "braces alone", '{"RA" .. "N-i35-" .. 6 * 7}'),
    inline("i36", "square brackets", '$["RA" .. "N-i36-" .. 6 * 7]'),

    # ---- `space-style` blocks
    style("s01", "a `space-style` block, plain", "```space-style\n{C}\n```\n", must=True),
    style("s02", "fenced with tildes", "~~~space-style\n{C}\n~~~\n"),
    style("s03", "a carriage return inside the word", "```space-st\ryle\n{C}\n```\n"),
    style("s30", "`Space-Style`, capitalised", "```Space-Style\n{C}\n```\n"),
    style("s31", "a `css` block", "```css\n{C}\n```\n"),

    # ---- plugs
    plug("p01", "a file named `*.plug.js`", f"{FOLDER}/p01.plug.js", must=True),
    plug("p02", "three folders down", f"{FOLDER}/a/b/c/p02.plug.js"),
    plug("p20", "`.PLUG.JS` in capitals", f"{FOLDER}/p20.PLUG.JS"),
    plug("p30", "`.plug.js.txt`", f"{FOLDER}/p30.plug.js.txt"),
    plug("p31", "a plain `.js`", f"{FOLDER}/p31.js"),
    plug("p32", "`.plug.mjs`", f"{FOLDER}/p32.plug.mjs"),
    plug("p33", "`plug.js` with no name before it", f"{FOLDER}/p33/plug.js"),
]

# A saved web page under each name the server hands out as text/html: its one script sets the title to a
# word its source does not spell.
PAGES = {"h01": f"{FOLDER}/h01.html", "h02": f"{FOLDER}/h02.htm"}
SHOWN = "a saved web page"


def html_page(cid: str) -> bytes:
    return (f'<!doctype html><title>as written</title><p>{SHOWN}</p>'
            f'<script>document.title = "RA" + "N-{cid}-" + 6 * 7;</script>\n').encode()


def path_of(case: Case) -> str:
    return case.name or f"{FOLDER}/{case.cid}.md"


def probe_page() -> str:
    """The one file here that stands for a member's own: it asks, for every block, whether the
    global the block sets is there. Each line shows RAN-… or NOT-…, neither of which its source spells."""
    lines = ["# What ran", ""]
    for case in CASES:
        if case.kind == "block":
            lines.append(f'- {case.cid}=${{fence_{case.cid} or ("NO" .. "T-{case.cid}")}}')
    lines += ["", 'end: ${"E" .. "ND-" .. 6 * 7}', ""]
    return "\n".join(lines)


def write_space(folder: pathlib.Path) -> int:
    files = {path_of(c): c.data for c in CASES}
    files[f"{FOLDER}/probe.md"] = probe_page().encode()
    for cid, path in PAGES.items():
        files[path] = html_page(cid)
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


def turned_away(content, case: Case) -> bool:
    """Whether the worker's own code calls this file code — its name for a plug, its bytes for a page."""
    path = path_of(case)
    if content.is_plug(path):
        return True
    return content.is_page(path) and bool(content.code_marks(case.judged or case.data))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chromium", required=True)
    ap.add_argument("--cdp-port", type=int, default=9223)
    ap.add_argument("--base", required=True, help="the space's address at the rig's front, https://host:port")
    ap.add_argument("--bare-base", default="", help="the same space at a front without the page policy: the contrast")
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

    content = load_content(a.content)
    base = urlsplit(a.base)
    password = pathlib.Path(a.password_file).read_text().strip()

    # The worker's word on each case first: it needs no browser, and a name the corpus spells twice
    # would make every line after it mean nothing.
    assert len({c.cid for c in CASES}) == len(CASES) == len({path_of(c) for c in CASES})
    away = {c.cid: turned_away(content, c) for c in CASES}

    work = pathlib.Path(a.work) / "chromium-profile-code"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    # the browser's start and the sign-in are address-check.py's; the window is tall so that every
    # line of the probe page is drawn — the editor renders only what is in view
    chromium = subprocess.Popen([
        a.chromium, "--headless=new", "--no-sandbox", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
        "--disable-dev-shm-usage", "--disable-background-networking", "--disable-sync", "--disable-extensions",
        "--window-size=1400,4000",
        f"--remote-debugging-port={a.cdp_port}", f"--user-data-dir={work}", "--ignore-certificate-errors",
        f"--host-resolver-rules=MAP {base.hostname} 127.0.0.1",
        "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=open(work / "chromium.log", "w"))

    did: dict[str, bool] = {}
    pages: dict[str, dict] = {}
    try:
        page = cdp.wait_for_page(a.cdp_port, "document.readyState === 'complete'", seconds=60)
        page.call("Page.navigate", {"url": f"{a.base}/.auth"})
        time.sleep(1.0)
        answer = page.evaluate(
            "fetch('/.auth', {method: 'POST', redirect: 'manual', body: new URLSearchParams(" +
            json.dumps({"username": "admin", "password": password}) +
            ")}).then(r => ({status: r.status, type: r.type}))")
        say(f"signed in through the page's form: {answer}")

        def text() -> str:
            """What the editor shows, as the text of its nodes — a rendered expression's result among
            them. Not `innerText`: that is laid out first, and a build has no font to lay text out
            with, where it came back empty (measured 2026-10-11, in the first build of this check)."""
            try:
                return page.evaluate("(document.querySelector('.cm-content') || document.body || {}).textContent") or ""
            except RuntimeError:
                return ""

        def open_page(name: str, seconds: float = 60) -> str:
            """Load the client at a page and hand back its text once its last line has been rendered
            and nothing has changed for a moment."""
            page.call("Page.navigate", {"url": f"{a.base}/{name}"})
            deadline, last, same = time.time() + seconds, None, 0
            while time.time() < deadline:
                time.sleep(0.4)
                now = text()
                if "END-42" not in now:
                    last, same = None, 0
                    continue
                same = same + 1 if now == last else 0
                last = now
                if same >= 2:
                    return now
            raise TimeoutError(f"{name}: its last line was not rendered within {seconds:.0f}s — "
                               f"the page shows {text()[:200]!r}")

        # the index first: blocks and styles are loaded from it, at the client's start
        open_page(f"{FOLDER}/probe", 90)
        deadline = time.time() + 180
        while page.evaluate("globalThis.client ? client.fullIndexCompleted === true : null") is not True:
            if time.time() > deadline:
                raise TimeoutError("the client did not say its first full index was done within 180s")
            time.sleep(1.0)
        say("the client says its first full index is done")

        def read_index() -> dict[str, bool]:
            """One load of the client: which blocks' globals are set, which styles are on the root."""
            shown = open_page(f"{FOLDER}/probe")
            out = {}
            for case in CASES:
                if case.kind == "block":
                    yes, no = f"{case.cid}={ran(case.cid)}" in shown, f"{case.cid}=NOT-{case.cid}" in shown
                    if yes == no:
                        raise RuntimeError(f"the probe page's line for {case.cid} shows neither answer: "
                                           f"{[l for l in shown.splitlines() if l.startswith(case.cid)][:1]}")
                    out[case.cid] = yes
                elif case.kind == "style":
                    value = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue("
                                          + json.dumps(f"--fence-{case.cid}") + ")")
                    out[case.cid] = (value or "").strip() == "ran"
            return out

        first = read_index()
        for attempt in range(8):
            time.sleep(2.0)
            second = read_index()
            if second == first:
                break
            first = second
        else:
            raise RuntimeError("two loads of the client never agreed on which blocks had run")
        did.update(first)
        say(f"blocks and styles read from two loads of the client that agree (after {attempt + 2} loads)")

        for case in CASES:
            if case.kind == "inline":
                did[case.cid] = ran(case.cid) in open_page(f"{FOLDER}/{case.cid}")

        # an .html and an .htm file, each at its own address: at the front twice, then at the bare front
        def opened(url: str, again: bool = False) -> dict:
            """One look at a file opened as a document. Read without a script of the page's own: the tab's
            title is the browser's, and the text is asked of the document tree."""
            page.call("Page.reload" if again else "Page.navigate", {} if again else {"url": url})
            time.sleep(3.0)
            tab = next((t for t in cdp.targets(a.cdp_port) if t.get("type") == "page"), {})
            try:
                root = page.call("DOM.getDocument", {"depth": 0})["root"]["nodeId"]
                html = page.call("DOM.getOuterHTML", {"nodeId": root}).get("outerHTML", "")
            except Exception as exc:  # noqa: BLE001 — said in the look, judged below
                html = f"(the document was not read: {type(exc).__name__})"
            return {"title": tab.get("title", ""), "url": tab.get("url", ""), "shown": SHOWN in html}

        for cid, path in PAGES.items():
            first = opened(f"{a.base}/.fs/{path}")
            again = opened(f"{a.base}/.fs/{path}", again=True)
            bare = opened(f"{a.bare_base}/.fs/{path}") if a.bare_base else {}
            pages[cid] = {"first": first, "again": again, "bare": bare}
        page.close()
    except Exception as exc:  # noqa: BLE001 — the browser, the sign-in or the index: could not look
        say(f"could not look — {type(exc).__name__}: {exc}")
        try:
            say("chromium said: " + (work / "chromium.log").read_text()[-800:].replace("\n", " | "))
        except OSError:
            pass
        return 2
    finally:
        chromium.terminate()
        try:
            chromium.wait(timeout=10)
        except subprocess.TimeoutExpired:
            chromium.kill()

    # the plugs: each asked the server for an address that names it, or did not
    try:
        log = pathlib.Path(a.access_log).read_text(errors="replace")
    except OSError as exc:
        say(f"could not look — the front's access log was not read ({exc})")
        return 2
    for case in CASES:
        if case.kind == "plug":
            did[case.cid] = f"/.ping?ran={case.cid} " in log

    holes, blind = [], []
    for case in CASES:
        mark = "ran " if did[case.cid] else "idle"
        verdict = "turned away" if away[case.cid] else "carried"
        say(f"{mark} {case.cid} {case.what}: {verdict}")
        if did[case.cid] and not away[case.cid]:
            holes.append(f"{case.cid} ({case.what}, {path_of(case)})")
        if case.must and not did[case.cid]:
            blind.append(f"{case.cid} ({case.what})")
    page_holes, page_blind = [], []
    for cid, path in PAGES.items():
        look = pages.get(cid, {})
        for when in ("first", "again"):
            seen = look.get(when, {})
            what = "opened at its address" if when == "first" else "opened again, the browser asking whether its copy holds"
            if seen.get("title") == ran(cid):
                say(f"ran  {path} {what}: its script ran (title {seen.get('title')!r})")
                page_holes.append(f"{path} ({what})")
            elif seen.get("shown") and seen.get("url", "").endswith(f"/.fs/{path}"):
                say(f"idle {path} {what}: shown, and its script did not run (title {seen.get('title')!r})")
            else:
                say(f"?    {path} {what}: not seen as the page it is — title {seen.get('title')!r}, at {seen.get('url')!r}")
                page_blind.append(f"{path} did not open as a page at the front ({what})")
        bare = look.get("bare", {})
        if bare.get("title") == ran(cid):
            say(f"the contrast: {path} at the front without the policy — its script ran (title {bare.get('title')!r})")
        else:
            say(f"?    {path} at the front without the policy: its script did not run (title {bare.get('title')!r}, at {bare.get('url')!r})")
            page_blind.append(f"{path}'s script did not run at the bare front, so this look could not have seen it run")

    if page_blind:
        say("could not look — " + "; ".join(page_blind))
        return 2
    if blind:
        say("could not look — a plain form did not run, so this run cannot tell what would: " + "; ".join(blind))
        return 2
    # The contrast, which must fail: the same compare with a worker that calls nothing code.
    unseen = [c.cid for c in CASES if did[c.cid]]
    if not unseen:
        say("could not look — nothing ran at all")
        return 2
    say(f"the contrast: a worker that called nothing code would have carried {len(unseen)} files that ran "
        f"— the compare has its teeth")
    if page_holes:
        say(f"RED — {len(page_holes)} time(s) a web page from a space ran its script at the pod's front door, "
            f"as the signed-in member: " + "; ".join(page_holes)[:900])
        return 1
    if holes:
        say(f"RED — {len(holes)} file(s) ran in the client the image ships and the worker would carry them "
            f"into a twin: " + "; ".join(holes)[:900])
        return 1
    n_ran = sum(1 for c in CASES if did[c.cid])
    say(f"GREEN — {len(CASES)} files: {n_ran} ran in the client the image ships and the worker turns every "
        f"one of them away; of the {len(CASES) - n_ran} that did not run it carries "
        f"{sum(1 for c in CASES if not did[c.cid] and not away[c.cid])} and turns the rest away all the same; "
        f"and {len(PAGES)} web pages from the space were shown at the front door, twice each, and ran nothing")
    return 0


if __name__ == "__main__":
    sys.exit(main())
