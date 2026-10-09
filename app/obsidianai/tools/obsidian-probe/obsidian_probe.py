"""Ask Obsidian's own resolver where a link leads — for every link and linking note of
obsidian_cases.py, on a scratch vault, in a throwaway profile.

    obsidian_probe.py WORKDIR OUT.json [--reverse] [--reuse] [--profile-from DIR] [--live] [--port N]

WORKDIR gets `vault/` (built here, in the listed order or reversed) and `config/` (the profile:
XDG_CONFIG_HOME, so the user's own Obsidian settings and vault list are never opened). Obsidian is
started with a debugging port, asked `app.metadataCache.getFirstLinkpathDest(link, source)` for
every pair, and stopped.

  --reuse            start again on the WORKDIR a run left: the same vault, the same profile
  --profile-from D   copy the profile of an earlier run (it may hold a newer Obsidian the app
                     downloaded for itself); without it the profile is new and updates are off
  --live             after the questions, create two same-named notes of one path length while
                     Obsidian runs — the later alphabet first — and ask which one the name opens
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cdp                      # noqa: E402
from obsidian_cases import FILES, LINKS, SOURCES   # noqa: E402

SHOW = "Show.md"     # one more note, read back in reading view: what a link's text looks like
SHOW_LINKS = ["[[Folder/Deep Note]]", "[[Folder/Deep Note|shown text]]", "[[Deep Note]]", "[[Sub/Nested/Nested]]"]
LIVE = ["Zz9/Live.md", "Aa9/Live.md"]      # created in this order, in a running Obsidian

ASK = """
(() => {
  const links = %s, sources = %s, mc = app.metadataCache, out = {};
  for (const s of sources) {
    out[s] = {};
    for (const l of links) {
      const row = {};
      try { const f = mc.getFirstLinkpathDest(l, s); row.first = f ? f.path : null; }
      catch (e) { row.error = String(e); }
      try { if (mc.getLinkpathDest) row.all = mc.getLinkpathDest(l, s).map(f => f.path); }
      catch (e) { row.all_error = String(e); }
      out[s][l] = row;
    }
  }
  return {
    files: app.vault.getFiles().map(f => f.path).sort(),
    ua: navigator.userAgent,
    newLinkFormat: app.vault.getConfig ? app.vault.getConfig("newLinkFormat") : null,
    out,
  };
})()
"""

RENDER = """
(async () => {
  await app.workspace.openLinkText(%s, "", false, {state: {mode: "preview"}});
  await new Promise(r => setTimeout(r, 2500));
  const view = document.querySelector(".workspace-leaf.mod-active .markdown-preview-view")
            || document.querySelector(".markdown-preview-view");
  return view ? [...view.querySelectorAll("a.internal-link")].map(a => ({
    text: a.innerText, href: a.getAttribute("data-href"), unresolved: a.classList.contains("is-unresolved"),
  })) : null;
})()
"""

MAKE_LIVE = """
(async () => {
  for (const p of %s) {
    const folder = p.split("/").slice(0, -1).join("/");
    if (!app.vault.getAbstractFileByPath(folder)) await app.vault.createFolder(folder);
    await app.vault.create(p, "# " + p + "\\n");
    await new Promise(r => setTimeout(r, 400));
  }
  await new Promise(r => setTimeout(r, 1500));
  return true;
})()
"""

ASK_LIVE = """
(() => {
  const f = app.metadataCache.getFirstLinkpathDest("Live", "");
  return {first: f ? f.path : null, all: app.metadataCache.getLinkpathDest("Live", "").map(f => f.path)};
})()
"""


def build_vault(vault: Path, reverse: bool) -> None:
    order = list(reversed(FILES)) if reverse else list(FILES)
    for rel in order:
        path = vault / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if rel.endswith(".md"):
            path.write_text(f"# {rel}\n\nThe note at {rel}.\n", encoding="utf-8")
        else:
            path.write_bytes(b"scratch " + rel.encode())
        time.sleep(0.02)                 # distinct creation times, in the order built
    (vault / SHOW).write_text("\n\n".join(SHOW_LINKS) + "\n", encoding="utf-8")


def main(argv: list[str]) -> int:
    work, out = Path(argv[1]).resolve(), Path(argv[2]).resolve()
    reverse, reuse, live = "--reverse" in argv, "--reuse" in argv, "--live" in argv
    port = int(argv[argv.index("--port") + 1]) if "--port" in argv else 9333
    profile_from = Path(argv[argv.index("--profile-from") + 1]).resolve() if "--profile-from" in argv else None
    vault, config = work / "vault", work / "config"
    vaults = {"vaults": {"5c0a7c4f00000001": {"path": str(vault), "ts": int(time.time() * 1000), "open": True}}}
    if reuse:
        if not (vault.is_dir() and config.is_dir()):
            print(f"{work} holds no earlier run to start again", file=sys.stderr)
            return 2
    else:
        if vault.exists() or config.exists():
            print(f"{work} is not empty — give a fresh directory", file=sys.stderr)
            return 2
        build_vault(vault, reverse)
        if profile_from:
            shutil.copytree(profile_from, config, symlinks=True)
            for stale in (config / "obsidian").glob("Singleton*"):
                stale.unlink()
            (config / "obsidian" / "DevToolsActivePort").unlink(missing_ok=True)
        else:
            (config / "obsidian").mkdir(parents=True)
            vaults["updateDisabled"] = True          # no download of a newer app into this profile
        (config / "obsidian" / "obsidian.json").write_text(json.dumps(vaults))

    env = dict(os.environ, XDG_CONFIG_HOME=str(config))
    # A shell that carries LD_LIBRARY_PATH (an agent's did, naming an alsa built for a newer glibc
    # than electron's) stops Obsidian at its first library; the app needs none of it.
    env.pop("LD_LIBRARY_PATH", None)
    log = open(work / "obsidian.log", "ab")
    proc = subprocess.Popen(["obsidian", f"--remote-debugging-port={port}"], env=env,
                            stdout=log, stderr=log, start_new_session=True)
    try:
        page = cdp.wait_for_page(port, "typeof app !== 'undefined' && !!app.vault && !!app.metadataCache "
                                       "&& !!app.workspace && app.workspace.layoutReady === true", 120)
        on_disk = sorted(str(p.relative_to(vault)) for p in vault.rglob("*")
                         if p.is_file() and not any(part.startswith(".") for part in p.relative_to(vault).parts))
        deadline = time.time() + 60
        while True:
            have = page.evaluate("app.vault.getFiles().map(f => f.path).sort()")
            if len(have) >= len(on_disk) or time.time() > deadline:
                break
            time.sleep(1)
        time.sleep(3)                    # the caches behind the listing
        answer = page.evaluate(ASK % (json.dumps(LINKS), json.dumps(SOURCES)))
        answer["live_at_start"] = page.evaluate(ASK_LIVE)
        try:
            answer["rendered"] = page.evaluate(RENDER % json.dumps(SHOW[:-3]))
        except Exception as err:         # noqa: BLE001 — the look of a link is a side question
            answer["rendered_error"] = str(err)[:400]
        if live:
            page.evaluate(MAKE_LIVE % json.dumps(LIVE))
            answer["live_created_in_order"] = LIVE
            answer["live_after_creating"] = page.evaluate(ASK_LIVE)
        answer["built"] = "started again" if reuse else ("reversed" if reverse else "as listed")
        answer["expected_files"] = on_disk
        out.write_text(json.dumps(answer, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"asked {len(LINKS)} links from {len(SOURCES)} places; Obsidian lists {len(answer['files'])} of "
              f"{len(on_disk)} files; {answer['ua'].split('obsidian/')[1].split()[0]}; built {answer['built']}; "
              f"Live at start {answer['live_at_start']['first']}"
              + (f", after creating {answer['live_after_creating']['all']}" if live else ""))
        return 0
    finally:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=15)
        except Exception:                # noqa: BLE001
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except Exception:            # noqa: BLE001
                pass
        log.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
