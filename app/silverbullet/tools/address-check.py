"""obsidianai's addresses into a SilverBullet space, opened in the client the recipe ships
(checks.silverbullet-addresses; ADR-0091; [[silverbullet-image-in-gate]], [[obsidianai-silverbullet-links]]).

An answer in a vault's room links each note it names into the vault's space, and the address is built in
Python by SilverBullet's own rule, ported (app/obsidianai/src/note_links.py, `space_url`). Nothing but
this holds the port to the server the recipe ships: here a headless Chromium signs in to the rig's
server, opens the address the port builds for each file of a space of awkward names, and the page's own
client says which file it shows (`client.currentPath()`) and what is in it — read until the text is
there, within the 45 s each address is given, since the client names the file first. A release that
reads addresses differently fails here, at the press's gate.

    address-check.py --chromium <bin> --cdp-port <n> --base <https://host:port> --space-dir <folder>
                     --password-file <file> --note-links <note_links.py> [--primary <host>] [--work <dir>]

The files are written into the space's folder BEFORE the server is started (the caller's job: the
listing is read at start), each holding its own path as its first line, so the page's text proves the
file and not only the address. Exit 0: every address opened its file and the contrast was refused;
1: an address opened another file or none (named); 2: could not look — the browser or the sign-in.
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
from urllib.parse import urlsplit, urlunsplit

HERE = pathlib.Path(__file__).resolve().parent

# The space: a path -> whether SilverBullet has an address for it (the port says None where it has not).
# Every one of these is a plain file; the awkwardness is in the name alone.
FILES = [
    "index.md",                       # the space's own address
    "Folder/Deep Note.md",            # a space, a folder
    "Folder/index.md",                # a folder's index is a page named index, not the folder
    "A/B/C/Deep.md",
    "Ümlaut Café.md",
    "日本語のノート.md",
    "Emoji 🎲 dice.md",
    "100% done.md",                   # a percent sign, which the address must escape
    "Q&A.md",
    "C++ notes.md",                   # a plus, which a form reader would take for a space
    "Question? mark.md",              # a question mark, which a URL reader would take for a query
    "Paren (one).md",
    "Bracket [two].md",
    "Quote's and \"double\".md",
    "Comma, semi; colon.md",
    "Tilde~Caret^Inside.md",
    "Trailing space .md",
    "UPPER case.MD",                  # not a page to SilverBullet: an attachment with the extension MD
    "doc.pdf",                        # an attachment: the address is the file itself — held, not opened
    "data.txt",
    "Folder/photo.PNG",
    "Hash#tag.md",                    # no address: # starts a header in SilverBullet's grammar
    "pipe|name.md",                   # no address: | starts an alias
    "notes.v1.md",                    # no address: SilverBullet reads it as a file with the extension v1
    ".hidden.md",                     # no address: a dot path is never a page
    "Folder/../up.md",                # no address: a .. segment
]
NO_ADDRESS = {"Hash#tag.md", "pipe|name.md", "notes.v1.md", ".hidden.md", "Folder/../up.md"}
# Held to the port's rule and not opened in the browser: opening a PDF in the client ends headless Chromium
# in the build, a valid PDF as much as one that only calls itself one (measured 2026-10-11, and by hand
# on 2026-10-09). The rule for a document's address is the same for every extension, and data.txt,
# photo.PNG and case.MD open.
NOT_OPENED = {"doc.pdf"}


def say(line: str) -> None:
    print(f"address-check: {line}", flush=True)


def write_space(folder: pathlib.Path) -> None:
    for path in FILES:
        if path in NO_ADDRESS and ("/../" in path or path.startswith(".")):
            continue  # not written: the file system would resolve or hide it; the port must still say None
        f = folder / path
        f.parent.mkdir(parents=True, exist_ok=True)
        if path.endswith(".pdf"):
            f.write_bytes(minimal_pdf(path))
        elif path.lower().endswith(".png"):
            f.write_bytes(b"\x89PNG\r\n\x1a\n" + path.encode() + os.urandom(300))
        else:
            f.write_text(f"{path}\n\nThe file at this path, as the rig wrote it.\n", encoding="utf-8")


def minimal_pdf(text: str) -> bytes:
    """A one-page PDF Chromium's viewer opens, with `text` in its one content stream."""
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for o in offsets:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def load_space_url(note_links: str):
    spec = importlib.util.spec_from_file_location("note_links", note_links)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.space_url


def with_port(url: str, port: int) -> str:
    """The address as obsidianai writes it, aimed at the rig's TLS front: the host keeps its name — the
    browser resolves every manamesh.org name to loopback — and gains the front's port."""
    u = urlsplit(url)
    return urlunsplit((u.scheme, f"{u.hostname}:{port}", u.path, u.query, u.fragment))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chromium", required=True)
    ap.add_argument("--cdp-port", type=int, default=9222)
    ap.add_argument("--base", required=True, help="the space's address at the rig's front, https://host:port")
    ap.add_argument("--space-dir", required=True)
    ap.add_argument("--password-file", required=True)
    ap.add_argument("--note-links", required=True)
    ap.add_argument("--work", default=os.environ.get("TMPDIR", "/tmp"))
    ap.add_argument("--write-only", action="store_true", help="write the space's files and exit (before the server starts)")
    a = ap.parse_args()

    folder = pathlib.Path(a.space_dir)
    if a.write_only:
        write_space(folder)
        say(f"{sum(1 for p in FILES if not (p in NO_ADDRESS and ('/../' in p or p.startswith('.'))))} files written into {folder}")
        return 0

    sys.path.insert(0, str(HERE.parent.parent / "obsidianai" / "tools" / "obsidian-probe"))
    cdp_path = os.environ.get("CDP_PY")
    if cdp_path:
        spec = importlib.util.spec_from_file_location("cdp", cdp_path)
        cdp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cdp)
    else:
        import cdp  # noqa: E402 — app/obsidianai/tools/obsidian-probe/cdp.py

    space_url = load_space_url(a.note_links)
    base = urlsplit(a.base)
    port = base.port
    space = urlunsplit((base.scheme, base.hostname, "", "", ""))  # the address as obsidianai knows it: no port
    password = pathlib.Path(a.password_file).read_text().strip()

    # The port's own refusals first: a name SilverBullet has no address for gets None, never a guess.
    bad = []
    plan = []
    for path in FILES:
        url = space_url(space, path)
        if path in NO_ADDRESS:
            if url is not None:
                bad.append(f"{path!r}: the port built {url!r}, and SilverBullet has no address for such a name")
            continue
        if url is None:
            bad.append(f"{path!r}: the port built no address, and SilverBullet opens this file")
            continue
        if path in NOT_OPENED:
            if url != f"{space}/{path}":
                bad.append(f"{path!r}: the port built {url!r}, and a document's address is the file itself")
            else:
                say(f"held {path!r} -> {url} (a document's address is the file itself; not opened: Chromium's viewer)")
            continue
        plan.append((path, url))
    for b in bad:
        say("FAIL " + b)

    work = pathlib.Path(a.work) / "chromium-profile"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    hosts = {base.hostname}
    chromium = subprocess.Popen([
        a.chromium, "--headless=new", "--no-sandbox", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
        "--disable-dev-shm-usage", "--disable-background-networking", "--disable-sync", "--disable-extensions",
        f"--remote-debugging-port={a.cdp_port}", f"--user-data-dir={work}", "--ignore-certificate-errors",
        "--host-resolver-rules=" + ", ".join(f"MAP {h} 127.0.0.1" for h in sorted(hosts)),
        "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=open(work / "chromium.log", "w"))
    def new_page():
        """A fresh tab: the browser's own HTTP door opens one, and the connection is to it."""
        import urllib.request
        req = urllib.request.Request(f"http://127.0.0.1:{a.cdp_port}/json/new?about:blank", method="PUT")
        with urllib.request.urlopen(req, timeout=10) as r:
            target = json.load(r)
        return cdp.CDP(target["webSocketDebuggerUrl"])

    try:
        page = cdp.wait_for_page(a.cdp_port, "document.readyState === 'complete'", seconds=60)
        signin = with_port(f"{space}/.auth", port)
        page.call("Page.navigate", {"url": signin})
        time.sleep(1.0)
        # the sign-in page's own form, posted from inside the page: the cookie is the browser's from then on
        answer = page.evaluate(
            "fetch('/.auth', {method: 'POST', redirect: 'manual', body: new URLSearchParams(" +
            json.dumps({"username": "admin", "password": password}) +
            ")}).then(r => ({status: r.status, type: r.type}))")
        say(f"signed in through the page's form: {answer}")

        results = []
        for path, url in plan:
            target = with_port(url, port)
            shown, text, died = None, None, None
            is_page = path.endswith(".md")
            deadline = time.time() + 45
            try:
                page.call("Page.navigate", {"url": target})
                while time.time() < deadline:
                    try:
                        shown = page.evaluate("globalThis.client && client.currentPath ? client.currentPath() : null")
                        if shown:
                            text = page.evaluate(
                                "globalThis.client && client.editorView && client.editorView.state ? "
                                "client.editorView.state.sliceDoc(0, 200) : null")
                            # The client names its page before the page's text is in the editor:
                            # on nixos-26.05 at 64ac961a (Chromium 158.0.8127.107), 2026-12-05,
                            # the text read empty a second after the right path, in 2 to 6 notes
                            # of every run and other notes each time. So a page's text is read
                            # again until it is there, within the deadline; another file, and a
                            # page that never shows its text, still fail.
                            if shown != path or not is_page or (text or "").startswith(path):
                                break
                    except RuntimeError:
                        pass
                    time.sleep(0.5)
            except (ConnectionError, OSError) as exc:
                died = f"the browser's tab died ({exc})"
                page = new_page()  # the look goes on in a new tab; the dead one is this address's failure
            waited = 45 - max(0.0, deadline - time.time())
            ok = died is None and shown == path and (not is_page or (text or "").startswith(path))
            results.append((path, url, shown, ok))
            mark = "ok  " if ok else "FAIL"
            say(f"{mark} {path!r} -> {url} -> shows {shown!r}" + ("" if ok else f" ({died or 'text starts ' + repr(str(text)[:60])}, after {waited:.0f}s)"))
            if not ok:
                bad.append(f"{path!r}: {url} opened {shown!r}" + (f" — {died}" if died else ""))

        # The contrast, which must fail: the first page's address with another file expected.
        if plan:
            path, url = plan[1]
            page.call("Page.navigate", {"url": with_port(url, port)})
            shown = None
            for _ in range(60):
                try:
                    shown = page.evaluate("globalThis.client && client.currentPath ? client.currentPath() : null")
                    if shown == path:
                        break
                except RuntimeError:
                    pass
                time.sleep(0.5)
            if shown == plan[0][0]:
                bad.append("the contrast did not fail: two addresses opened one file, or the compare lost its teeth")
            else:
                say(f"the contrast: {url} shows {shown!r}, not {plan[0][0]!r} — a wrong expectation is caught")
        page.close()
    except Exception as exc:  # noqa: BLE001 — the browser or the sign-in: could not look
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

    if bad:
        say(f"RED — {len(bad)} address(es) wrong: " + "; ".join(bad)[:800])
        return 1
    say(f"GREEN — {len(plan)} addresses opened the file they name in the client the image ships, "
        f"{len(NOT_OPENED)} held to the rule unopened, {len(NO_ADDRESS)} names rightly got none, the contrast was refused")
    return 0


if __name__ == "__main__":
    sys.exit(main())
