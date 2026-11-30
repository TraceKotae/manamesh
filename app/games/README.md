# app/games — the games dashboard (ADR-0045, reshaped by ADR-0058)

A hand-rolled static page behind nginx at [games.manamesh.org](https://games.manamesh.org) —
the friend-facing self-serve surface of the games platform: live per-server status, player
names, per-pod load, Start/Stop buttons. OliveTin was retired by ADR-0058 (`site/` is the
whole UI: a handful of static files, no build step, no upstream, no update lane). A **lane-1
nspawn container** on msa2 since 2026-08-30 (ADR-0080, [[service-shape-migrate-games]]; a
docker pod — sidecar + nginx — before that).

## Shape

One container, one netns, three units — `container.nix` is the whole definition:

- **`nginx`** — `:443` terminates the wildcard (bind-mounted read-only from msa2's ACME store,
  read by a non-root inner nginx via the acme `group = "nginx"` pattern) and serves three
  things: the dashboard (`site/`, **straight from the nix store**), the BlueMap world map at
  `map.manamesh.org` (a read-only bind of `/var/lib/games/minecraft-map`, which the Minecraft
  pod writes as uid 846 — world-readable, measured), and the Minecraft pack manifest at
  `/pack/` (`../minecraft/pack`, **straight from the store** — see *Versions* below for what
  that does NOT mean). Its `/api/*` is an explicit two-route allow-list proxied to the
  games-control daemon (msa2 wt0 `:8720`) — the status list and the start/stop verbs, nothing
  else (`/v1/reap` is unreachable from browsers) — with the bearer stapled on server-side, so
  start/stop answers only a POST whose `Origin` is the page's own, `https://games.manamesh.org`
  (the hub's rule for its write routes, here since 2026-11-30): a page on another site, open on
  a device in `acc_games`, cannot start or stop a server through it.
  `:80` redirects — but note `acc_games` grants `:443` only (`netbird/policies.tf`), so plaintext
  never reaches this door over the mesh; the redirect is parity with the pod, not reach. The door
  is open on `wt0` only.
- **`netbird-games`** — the mesh peer `games`, the SAME identity the pod carried (seeded once
  from the pod's `nb-state` volume at the migration), so the mesh IP `100.94.12.149`, the
  `games.`/`map.` A-records and the peer's seat on `srv_acc_gamesctl` never moved.
- **`systemd-resolved`** — nspawn's host-resolv.conf gotcha, and what netbird's DNS wants.

Everything hangs off **`manamesh.games.enable`** (`hosts/msa2/games-control.nix`), exactly as
the game pods do: the one-line reclaim flip removes the dashboard with them and leaves only the
daemon's `/healthz` up. The container's tree (and the identity in it) survives an off flip.

`checks.games-invariants` (flake.nix) pins what must not drift: the pod and its setup key
retired while the daemon's host-side token stays; the same peer on `wt0`; both `/api` routes
aimed at the daemon by IP **with their named captures intact**; every POST-only route taking the
page's own origin alone; the bearer reaching nginx as an
`include` of an in-container sops path owned by nginx's user and never as a string in the
vhost; the strict CSP with `frame-ancestors` and `font-src`; the site and the pack served from
the store with no bind; the map's #446 rules; the wildcard read-only; the door on `wt0` only;
the NAT member; the cert reload reaching the container. Its sad path was forced once at the
migration (an nginx-owned line made root-owned → VIOLATED, by name).

### The one piece of real design — the bearer

The pod stapled `GAMES_TOKEN` onto its `/api` proxy by a feature of the vendor image's
entrypoint: `envsubst` over ONE template file, deliberately never over the main config, so
nginx's own `$variables` could not be eaten. `services.nginx` has no such trick and needs none.
The same one line — `proxy_set_header Authorization "Bearer …";` — is a **sops template
rendered inside the container** (the container decrypts `secrets-container.yaml` with its own
age identity, vaultwarden's shape), chowned to `nginx` (the NixOS unit's master, its `-t`
pre-start and its reload all run as uid 60), and the two `/api` locations `include` it by
path. The store holds the path and nothing else; nothing substitutes anything into nginx's
config, so the variables cannot be mangled; a rotated token re-renders the line and **reloads
nginx** through sops-nix's `reloadUnits` (the pod needed a hand restart). `tests/sops-in-container.nix`
S5 pins that an owner-set template is readable by its owner.

- **Zero privileges here**, still: no docker socket, no host state written; the browser never
  holds a credential; the daemon stays the sole authority on allowlist, license exclusivity
  (409) and the 60 s cooldown (429). The peer carries `srv_acc_gamesctl` for that one hop.
- **Auth = the mesh** (`acc_games`, posture-checked): no app-level users. Anyone in the group
  can start *and* stop — stops are always graceful saves; misuse is a social problem in a
  five-person friend group (ADR-0045).
- **Status is live**: the page polls `/api/servers` every 6 s and patches the DOM in place —
  a click flips the tile to `starting`/`stopping` optimistically and the next poll confirms.
  The daemon's **60 s per-server action cooldown** (429) still backstops spam-clicks, but the
  page mirrors it client-side (disabled button + countdown), so a well-behaved tab never
  even sends the doomed request. Same for the one-Foundry-license rule: the daemon 409s, the
  page pre-blocks with a "stop the other world first" note.
- **Per-pod load**: each row carries a `resources` block — the game's **app** container's
  cpu and memory measured against **its own cgroup ceiling** (`docker stats` + the
  `HostConfig` limits, sampled by a background thread in the daemon so the 6 s poll never
  pays the ~2 s that `docker stats --no-stream` costs). See §design for why the ceiling is
  the denominator and what `uncapped` means.

## Secrets

Three envelopes, and the token is in two of them **for good**:

- `secrets-container.yaml` — `games_control_token`, decrypted INSIDE the container by its own
  age identity (public half in `.sops.yaml` as `ctr_games`; private half in
  `secrets/hosts/msa2-games-ctr.yaml`, staged by `games-age-seed`). The dashboard's copy.
- `secrets.yaml` — the same `games_control_token`, host-decrypted for the **daemon**
  (`games-control.nix` reads it as `token_file`), plus `games_control_token_b64` for kestra's
  reaper flow. Both are permanent consumers, which is why this is a second encryption and
  not a move: **a rotation edits both files** (the obsidianai/kestra Google-pair precedent).
  The pod's `games_nb_setup_key` is retired: the identity is seeded.
- The token must stay free of literal `$` (nginx expands variables in a `proxy_set_header`
  value, rendered or not); ours is url-safe random.

## Signal

**Deliberately unprobed by Gatus** (the daemon's `/healthz` is probed instead): keeps the
off-mode flip a one-line PR with zero alert churn (ADR-0045). The lane-1 inner-unit sweep adds
what the pod never had: a failed inner `nginx` or `netbird-games` unit reds `hosts_msa2` with
`games-inner-N-failed`. Known limit, shared by every container: the sweep sees a unit that
STAYS failed, not one restarting forever. The cutover receipt was a read through the front
door from the session's workstation at every tick across the switch — `/api/servers`
answering `200` IS the token proof, since the daemon 403s a call without the bearer.

## Data & backup

Backup-exempt: fully git-reconstructible (config-only, no state). The map dir is the
Minecraft pod's regenerable cache, deliberately outside the backed-up minecraft tree.

## Versions

nginx and the mesh client are nixpkgs' at the flake pin and move with the press — no image,
no digest; the `nginx:alpine` seat and the netbird sidecar seat left the roster with the pod.
At the cutover that meant nginx **stable 1.30.4** where the vendor `alpine` tag had tracked
**mainline 1.31.3** — a branch change, not a regression (both current in their branch), recorded
so nobody reads the lower number as a downgrade.

⚠ **The Minecraft pack served at `/pack/` does NOT move with the press.** It is served from
the store because a container sees `/nix/store`, but the path changes only when a deliberate
pack PR merges — **minecraft takes no automated updates, mods included, by decision**
(`update-guide.md`'s moved-by-hand list; `app/minecraft/README.md`). This migration changed
where the manifest is served from, never how it moves: a merged pack PR changes the path, nginx
inside restarts at the converge, and friends' launchers see the new manifest on the next launch —
exactly as before, minus the env-file hop the pod needed to see a path outside its own app dir.

## Ops (from msa2)

```
systemctl -M games list-units --state=failed    # what hosts_msa2 reads
journalctl -M games -u nginx -n 20               # the dashboard's own log
systemctl -M games reload nginx                  # what the cert path unit runs on renewal
```

If the identity is ever lost (`/var/lib/nixos-containers/games/var/lib/netbird-games/config.json`),
the fallback is a fresh enrolment: taint the one-off key in `netbird/setup-keys.tf`, apply, hand
the container the new key once via `services.netbird.clients.games.login.setupKeyFile`. The
A-records follow the new peer via tofu; `srv_acc_gamesctl` is peers-managed on the peer's NAME
(`data.netbird_peer.games`), so it follows too.

## §design — the same instrument as the wall panel

This page is framed inside the hub at `hub.manamesh.org/games.html` **and** opened
standalone by friends on their own machines, so it belongs to the panel's language while
carrying none of its chrome. `app/hub/README.md` §design is the canon; the three rules that
bind here:

| rule | how it lands on this page |
| --- | --- |
| **ring = a fraction of capacity**, and a full ring is always bad | the only rings are a pod's cpu and memory against **its own cgroup ceiling**. Players are numerals, never a ring — a busy server is not an alarm. |
| **hue = severity** | ink → `--warn` ≥ 70 % → `--alarm` ≥ 90 % → full + red ≥ 100 %. Nothing else is coloured: the four per-game accent hues the old build carried are gone, and so is the browser-default blue on links. |
| **motion = activity** | a running server's dot pulses. Nothing else moves — the shimmer skeleton went with the redesign, because a loading animation is decoration. |

**A server's state is not a colour.** "Running" is not healthier than "stopped" — every
server here is on-demand and the reaper puts them back — so state reads as brightness plus
that pulse, and the only hue on the page comes from a pod pressing against its ceiling.

**The band is the load read, the cards are the control read.** Only *running* servers get a
dialset in the band, so the ordinary all-stopped estate shows a calm verdict line instead of
eight empty rings; the cards below list every *offered* server, always, because that is
where you press Start. A stopped card carries **last played** rather than a column of
em-dashes.

⭐⭐ That date comes from the **journal**, not from systemd, and the reason is a trap worth
remembering. `systemctl show -p InactiveEnterTimestamp` is the obvious source and returns
**empty** for these units: the game pods are `Type=oneshot` + `RemainAfterExit=yes` on the
default `CollectMode=inactive`, so once one goes inactive systemd garbage-collects its
*runtime* state — `InvocationID` and every timestamp come back blank while `LoadState`
still says `loaded`. A unit that a `.timer` holds a reference to keeps its timestamps,
which is exactly why the systemd idiom verifies fine against `hoststats.service` and then
ships a permanently empty field for the units that needed it. `journalctl -u <unit> -n 1
-o json` costs ~5 ms, is bounded with `--since` so a never-run server does not walk 4 GB of
journal, and — because journald is persistent here — survives a reboot, which the systemd
read never could have.

**Why the cgroup ceiling is the denominator.** `docker stats` reports CPU in cores, not as a
fraction of anything. Dividing by the pod's declared `cpus:`/`mem_limit:` is what makes a
closed ring mean *throttled* or *about to be OOM-killed* — the only thing a closed ring is
allowed to mean. Where a compose file declares no limit, the box itself is the real ceiling
and the caption says **`uncapped`**, because a 1 %-of-32-cores sliver would otherwise imply
a budget the container never had. Today only minecraft is capped on both axes (`cpus: "8.0"`,
`mem_limit: 12g`) and factorio on memory (`4g`); adding a limit to any pod sharpens its dial
automatically, with no change here.

**Typography is duplicated on purpose.** `site/fonts/` carries the same five IBM Plex
subsets as the hub (~86 KB, OFL 1.1 — `fonts/LICENSE.txt`), and `site/app.css` its own copy
of the tokens and the dial. The ADR-0058 mold has no build step and no shared asset
pipeline, so these are *siblings to keep in step by hand*, not one file included twice.
⭐ The vhost's CSP must carry **`font-src 'self'`** or `default-src 'none'` blocks all five
silently and the page falls back to DejaVu — it still renders, it just stops looking like
the instrument it belongs to (`checks.games-invariants` pins it).

⭐ The page runs its own **ETag self-reload**. The wall renders it in an iframe nobody ever
reloads, and the hub only reloads itself when *its* `index.html` changes — which a
games-only PR does not touch. It also hides the parked cursor for itself, for the same
reason: an iframe is a separate document and the hub's rule cannot reach into it.

### rebuilding the preview

Verify the way production runs it — real API shapes, real CSP. A tiny python server over
`site/` with fixture `/api/servers` payloads and the CSP **lifted verbatim out of
`container.nix`** (never retyped: a preview more permissive than the container is how the hub
shipped two broken pages), then headless `brave --headless=new --screenshot` at 1770×930
(the wall's framed viewport) and at phone width. Scenarios worth keeping: *quiet* (the
normal state), *live*, and *stress* — a pod over its quota, one near its memory limit, a
server whose RCON has not answered yet, and the Foundry license pre-block.

<!-- graph:begin -->
## Estate graph

- Components: [factorio](../factorio/README.md), [minecraft](../minecraft/README.md)
<!-- graph:end -->
