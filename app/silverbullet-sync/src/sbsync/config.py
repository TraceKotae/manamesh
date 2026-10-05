"""The worker's settings: one JSON file, read at start, refused whole when any part of it is off.

The file is rendered by nix from `app/silverbullet-sync/config.nix` — its vaults from the one list,
`vaults.nix` — and the gate reads the same file through this loader, so a setting the worker would
refuse on msa2 fails in the gate first. A key this loader does not know is an error, never ignored: a
misspelled `twin_only` would otherwise send a twin's own files to the source without a word.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from . import fence as fencemod
from .sync import Side, Vault

_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


class ConfigError(Exception):
    pass


@dataclass
class Config:
    state_dir: str
    name: str
    email: str
    poke_url: str = ""                 # empty: no subscription, the hourly look alone
    sweep_seconds: int = 3600
    credential: dict | None = None
    vaults: list[Vault] = field(default_factory=list)
    # the loop asks nothing until every https host above is reached by a route of the pod's own
    # (route.py). Off by default: a workstation and the suite have no interface to wait for.
    wait_for_interface: bool = False
    # public addresses that must NOT accept a connection from this seat; the loop asks them before
    # every pass and syncs nothing while one answers (fence.py). Empty: nothing is asked.
    off_the_internet: list[tuple[str, int]] = field(default_factory=list)


def _only(raw: dict, where: str, allowed: set[str], required: set[str] = frozenset()) -> None:
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: expected an object")
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise ConfigError(f"{where}: unknown key(s) {', '.join(unknown)}")
    missing = sorted(required - set(raw))
    if missing:
        raise ConfigError(f"{where}: missing key(s) {', '.join(missing)}")


def _side(raw: dict, where: str, origin: str | None) -> Side:
    _only(raw, where, {"url", "branch", "label", "subdir"}, {"url"})
    url = raw["url"]
    if not isinstance(url, str) or not url:
        raise ConfigError(f"{where}: url must be a non-empty string")
    if origin is not None and not url.startswith(origin.rstrip("/") + "/"):
        # the token is offered to one origin only; a repo elsewhere would be fetched without it
        raise ConfigError(f"{where}: {url} is not under the credential's origin {origin}")
    subdir = raw.get("subdir", "").strip("/")
    if ".." in subdir.split("/"):
        raise ConfigError(f"{where}: subdir must stay inside the repository")
    return Side(url, raw.get("branch", "main"), raw.get("label", ""), subdir)


def _tree(page, where: str, vault: Vault) -> str:
    """The vault's tree page: a note inside the vault that both sides hold. A name the twin keeps
    for itself, a path that stays on one side, a dot path — which SilverBullet never lists and the
    drawing never reads — would each make it a page only one side sees."""
    parts = page.split("/") if isinstance(page, str) else []
    if (not parts or not page.endswith(".md")
            or any(not p or p == ".." or p.startswith(".") for p in parts)):
        raise ConfigError(f"{where}: a .md note inside the vault, by its path from the vault's root")
    private = [n for n in vault.twin_only if parts[0] == n] + [
        n for n in vault.source_only if page == n or page.startswith(n + "/")]
    if private:
        raise ConfigError(f"{where}: {page} lies under {private[0]}, which stays on one side")
    return page


def parse(raw: dict) -> Config:
    _only(raw, "config", {"state_dir", "identity", "poke_url", "sweep_seconds", "credential",
                          "vaults", "wait_for_interface", "off_the_internet"},
          {"state_dir", "identity"})
    _only(raw["identity"], "identity", {"name", "email"}, {"name", "email"})
    credential = raw.get("credential")
    origin = None
    if credential is not None:
        _only(credential, "credential", {"origin", "username", "token_env"},
              {"origin", "token_env"})
        origin = credential["origin"]
        if not origin.startswith("https://"):
            raise ConfigError("credential: origin must be an https:// address")
    sweep = raw.get("sweep_seconds", 3600)
    if not isinstance(sweep, int) or sweep < 60:
        raise ConfigError("sweep_seconds must be a whole number of at least 60")
    poke_url = raw.get("poke_url", "")
    if poke_url and not poke_url.startswith("https://"):
        raise ConfigError("poke_url must be an https:// address, or empty")
    wait_for_interface = raw.get("wait_for_interface", False)
    if not isinstance(wait_for_interface, bool):
        # "false" in quotes would read as true, and the wait would be on where it was switched off
        raise ConfigError("wait_for_interface must be true or false")
    try:
        off_the_internet = fencemod.parse(raw.get("off_the_internet", []))
    except ValueError as e:
        raise ConfigError(str(e)) from None
    vaults, seen = [], set()
    for i, v in enumerate(raw.get("vaults", [])):
        where = f"vaults[{i}]"
        _only(v, where, {"name", "source", "twin", "twin_only", "source_only", "tree"},
              {"name", "source", "twin"})
        if not isinstance(v["name"], str) or not _NAME.match(v["name"]):
            raise ConfigError(f"{where}: name must be lower-case letters, digits and dashes")
        if v["name"] in seen:
            raise ConfigError(f"{where}: the name {v['name']} is used twice")
        seen.add(v["name"])
        source = _side(v["source"], f"{where}.source", origin)
        twin = _side(v["twin"], f"{where}.twin", origin)
        if twin.subdir:
            raise ConfigError(f"{where}.twin: a twin's root is the vault; it takes no subdir")
        if source.url == twin.url:
            raise ConfigError(f"{where}: source and twin are the same repository")
        vault = Vault(v["name"], source, twin)
        for key in ("twin_only", "source_only"):
            if key in v:
                names = v[key]
                if not isinstance(names, list) or not all(
                        isinstance(n, str) and n and not n.startswith("/") for n in names):
                    raise ConfigError(f"{where}.{key}: a list of relative names")
                setattr(vault, key, [n.strip("/") for n in names])
        if any("/" in n for n in vault.twin_only):
            raise ConfigError(f"{where}.twin_only: top-level names only")
        if "tree" in v:
            vault.tree = _tree(v["tree"], f"{where}.tree", vault)
        vaults.append(vault)
    return Config(raw["state_dir"], raw["identity"]["name"], raw["identity"]["email"],
                  poke_url, sweep, credential, vaults, wait_for_interface, off_the_internet)


def load(path: str) -> Config:
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError) as e:
        raise ConfigError(f"{path}: {e}") from None
    return parse(raw)
