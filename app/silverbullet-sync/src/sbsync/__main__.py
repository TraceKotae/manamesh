"""silverbullet-sync — the command.

  run      the loop: hold the stream, sync on every message, look once an hour
  once     one pass over every vault, now; its records on stdout; exit 1 unless all are clean
  check    can the worker reach what it needs? every repo it is given (or, with none given, every
           configured one) is asked for its branches with the worker's own credential, and the
           stream is opened once. Summoned by hand: it uses the reach it tests.
  health   is the loop alive? read from status.json; the container's health check
  verdict  is there anything a person should look at? read from status.json, or from the file
           given — msa2's reporter gives it the file, and needs no settings for that. Prints one
           token per finding, comma-separated, and nothing when there is none; always exits 0
  fence-verdict EXPECTED V4 V6
           are the fence's rules in place? EXPECTED is fence.nix's file, V4 and V6 are what
           `iptables -S` and `ip6tables -S` printed in the namespace the worker is in. msa2's
           reporter runs it; it reads no settings. Tokens as `verdict` prints them; exits 0
  config   read the settings and say what they are; exit 2 when they are refused
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
import urllib.request

from . import config as configmod
from . import fence as fencemod
from . import service as servicemod
from .git import GitError, Repo

DEFAULT_CONFIG = "/etc/silverbullet-sync/config.json"


def _load(path: str) -> configmod.Config:
    try:
        return configmod.load(path)
    except configmod.ConfigError as e:
        print(f"silverbullet-sync: settings refused: {e}", file=sys.stderr)
        raise SystemExit(2) from None


def cmd_run(cfg: configmod.Config) -> int:
    stop = threading.Event()

    def leave(signum, frame):
        # raised, not only set: a blocking read of the stream is otherwise retried after the
        # handler returns, and the container would be killed at the end of its grace period
        stop.set()
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, leave)
    signal.signal(signal.SIGINT, leave)
    servicemod.Service(cfg).run(stop)
    return 0


def cmd_once(cfg: configmod.Config) -> int:
    service = servicemod.Service(cfg)
    records = service.pass_all("hand")
    if service.fence and service.fence["open_since"]:
        print(f"no pass was made: {service.fence['answered']} accepted a connection from this "
              "seat, which is to reach the mesh and nothing else", file=sys.stderr)
        return 1
    for record in records:
        print(json.dumps(record.dump(), sort_keys=True))
    return 0 if all(r.clean for r in records) else 1


def cmd_check(cfg: configmod.Config, urls: list[str]) -> int:
    urls = urls or [side.url for v in cfg.vaults for side in (v.source, v.twin)]
    ok = True
    home = os.path.join(cfg.state_dir, "home")
    os.makedirs(home, exist_ok=True)
    probe = Repo(os.path.join(cfg.state_dir, "probe.git"), name=cfg.name, email=cfg.email,
                 home=home, credential=cfg.credential)
    probe.init()
    token_env = (cfg.credential or {}).get("token_env")
    if token_env:
        print(f"credential: {token_env} is {'set' if os.environ.get(token_env) else 'NOT SET'}")
        ok = ok and bool(os.environ.get(token_env))
    for url in urls:
        try:
            lines = probe.out("ls-remote", "--heads", url, timeout=60).splitlines()
            print(f"ok    {url}: {len(lines)} branch(es)")
        except GitError as e:
            ok = False
            print(f"FAIL  {url}: {e}")
    if cfg.poke_url:
        address = cfg.poke_url.rstrip("/") + "/json?poll=1"
        try:
            with urllib.request.urlopen(address, timeout=20) as response:
                response.read()
                print(f"ok    {cfg.poke_url}: the stream answers {response.status}")
        except Exception as e:                       # every way a URL can fail is a FAIL line
            ok = False
            print(f"FAIL  {cfg.poke_url}: {type(e).__name__}: {e}")
    if cfg.off_the_internet:
        hit = fencemod.answered(cfg.off_the_internet)
        if hit:
            ok = False
            print(f"FAIL  the seat is to be off the internet, and {hit} accepted a connection")
        else:
            asked = ", ".join(f"{a}:{p}" for a, p in cfg.off_the_internet)
            print(f"ok    off the internet: none of {asked} accepted a connection")
    if not urls and not cfg.poke_url:
        print("nothing to check: no repository given or configured, and no stream")
    return 0 if ok else 1


def cmd_fence_verdict(expected: str, listing4: str, listing6: str) -> int:
    def text(path: str) -> str:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return ""                    # a listing that is not there is one nobody could take
    with open(expected, encoding="utf-8") as fh:
        wanted = json.load(fh)
    print(",".join(fencemod.rules_verdict(wanted, text(listing4), text(listing6))))
    return 0


def cmd_health(cfg: configmod.Config) -> int:
    alive, why = servicemod.health(cfg.state_dir)
    print(why)
    return 0 if alive else 1


def cmd_verdict(status_path: str) -> int:
    print(",".join(servicemod.verdict(status_path)))
    return 0


def cmd_config(cfg: configmod.Config) -> int:
    print(f"state in {cfg.state_dir}; commits as {cfg.name} <{cfg.email}>")
    print(f"stream: {cfg.poke_url or 'off'}; a look every {cfg.sweep_seconds}s")
    if cfg.credential:
        print(f"credential for {cfg.credential['origin']} from ${cfg.credential['token_env']}")
    for v in cfg.vaults:
        print(f"vault {v.name}: {v.source.url} [{v.source.subdir or '/'}] <-> {v.twin.url}; "
              f"the twin's own: {', '.join(v.twin_only) or 'none'}"
              + (f"; draws {v.tree}" if v.tree else ""))
    if not cfg.vaults:
        print("no vault is configured: the worker holds its stream and syncs nothing")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="silverbullet-sync", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=os.environ.get("SILVERBULLET_SYNC_CONFIG",
                                                           DEFAULT_CONFIG))
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "once", "health", "config"):
        sub.add_parser(name)
    check = sub.add_parser("check")
    check.add_argument("urls", nargs="*")
    verdict = sub.add_parser("verdict")
    verdict.add_argument("status", nargs="?")
    fence = sub.add_parser("fence-verdict")
    for name in ("expected", "listing4", "listing6"):
        fence.add_argument(name)
    args = parser.parse_args(argv)
    if args.command == "verdict" and args.status:
        return cmd_verdict(args.status)          # a file was given: no settings are read
    if args.command == "fence-verdict":
        return cmd_fence_verdict(args.expected, args.listing4, args.listing6)
    cfg = _load(args.config)
    if args.command == "verdict":
        return cmd_verdict(os.path.join(cfg.state_dir, "status.json"))
    if args.command == "check":
        return cmd_check(cfg, args.urls)
    return {"run": cmd_run, "once": cmd_once, "health": cmd_health,
            "config": cmd_config}[args.command](cfg)


if __name__ == "__main__":
    sys.exit(main())
