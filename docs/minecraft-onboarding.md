# Minecraft onboarding — the netbird + MC ritual (ADR-0045 cycle 2)

How a friend gets from zero to standing on the server. Four parts: **mesh** (Daniel), **client**
(the friend, ~10 minutes), **whitelist** (Daniel, one PR), **join**. Written to be handed to the
friend directly — the Daniel-only steps are marked.

What the friend needs up front: a Minecraft **Java Edition** account, a PC that runs modded MC
(8 GB RAM helps — the pack is physics-heavy), and ~15 minutes.

## 1. Mesh membership (Daniel)

1. Friend's device gets a NetBird peer the usual way (`docs/declarative-services.md` /
   ADR-0002/0013). ⚠ Current netbird clients default to `app.netbird.io`, which fails enrollment
   — always pass `--management-url https://api.netbird.io:443` (the Kira lesson).
2. Append the new peer to **`acc_games`** in `netbird/groups.tf` (peers-managed — a reviewed
   one-line PR; no re-key). That grants the dashboard (`games.manamesh.org`), the game ports,
   and mesh-DNS resolution of the `games.`/`factorio.`/`minecraft.` names.
3. After the Pi reconciles (~5 min post-merge), the friend can open
   [games.manamesh.org](https://games.manamesh.org) — if that loads, the mesh part is done.

## 2. Client install (the friend)

The pack is served from the estate — **you never hunt mods manually**, and your client
self-updates on every launch to exactly what the server runs.

1. Install [Prism Launcher](https://prismlauncher.org/) and sign in with your Microsoft account.
   **No Java install needed**: Prism manages Java per instance and auto-downloads **Java 21**
   (what MC 1.21.1 needs) on first launch — if it asks, accept. Never point the instance at a
   system Java 8/17 you happen to have.
2. Create an instance: **Minecraft 1.21.1**, then under *Mod loader* pick **NeoForge 21.1.235**.
3. Download `packwiz-installer-bootstrap.jar` (from the official
   [packwiz-installer-bootstrap releases](https://github.com/packwiz/packwiz-installer-bootstrap/releases))
   and drop it into the instance's **minecraft folder** (Prism: right-click instance → *Folder*).
4. Instance → *Edit* → *Settings* → *Custom commands* → **Pre-launch command**:

   ```
   "$INST_JAVA" -jar packwiz-installer-bootstrap.jar https://games.manamesh.org/pack/pack.toml
   ```

5. Launch. First launch downloads the pack (hash-verified, from official mod CDNs); every later
   launch re-syncs in seconds. When Daniel merges a pack change, you just restart the game.

**Windows note**: the steps are identical — Prism substitutes `$INST_JAVA` itself on every
platform, so the pre-launch command above is copy-paste verbatim on Windows too. There is no
zip to download and no re-import ritual: the URL *is* the pack, and your client self-syncs to
whatever the server runs on every launch.

Client notes (from `docs/minecraft-mod-wishlist.md`): **shaders are built into the pack as an
opt-in** (pack 0.13.0) — when the installer shows its *"Select optional mods"* dialog, tick
**both Sodium and Iris** (or neither; they only work as a pair) and click **OK — Cancel aborts
the launch**. Shaders start OFF even with both ticked: in-game, *Options → Video Settings →
Shader Packs* lists three pre-installed packs (Complementary Reimagined = the default pick,
Super Duper Vanilla = for weaker PCs, Photon = high-end); **K** toggles shaders anytime. Ship
hulls may look flat-shaded and balloons can cast odd shadows — known upstream, cosmetic only;
if anything's worse than that, press K (or untick both mods via the *"Optional mods…"* button
during the launch countdown). Do NOT add Embeddium/Oculus or any "Flywheel compat" addon
yourself — they crash this pack. Other client extras (minimap etc.) install automatically.

## 3. Whitelist (Daniel)

Add the friend's **exact MC username** to `WHITELIST` in `app/minecraft/compose.yaml`
(comma-separated) and merge. `online-mode=true` means the name maps to a real Mojang UUID — a
typo'd or impostor name simply can't log in.

⚠ A compose change bounces the pod at the next deploy — if the server is mid-session, time the
merge (or stop the server first from the dashboard).

## 4. Join

1. [games.manamesh.org](https://games.manamesh.org) → **Start minecraft** (if the tile says
   `stopped`). Boot takes ~1 min; the tile lags status by up to ~30 s.
2. Multiplayer → Direct connect → **`minecraft.manamesh.org`** (default port).
3. Play. When everyone leaves, the reaper stops the server after ~20–30 min idle — nothing to
   do; next session starts from the dashboard again.

## Batch onboarding session (Daniel's runbook)

Onboarding several friends at once is ONE merge, not N: collect every MC username first, then:

1. **Already-meshed friends** (e.g. foundryvtt users): one-line peers-append each to `acc_games`
   in `netbird/groups.tf` — their existing gaming-capable peer, no re-key, no client change.
2. **New-to-mesh friends**: the full NetBird ritual first (invite → client install with
   `--management-url https://api.netbird.io:443` → device appears → approve), then the same
   peers-append. Windows clients: if the connection fails with a firewall `WSAEACCES`, allow the
   NetBird client through Windows Defender Firewall (the Robin-onboarding finding).
3. **One PR**: all the peers-appends + every new name added to `WHITELIST` in
   `app/minecraft/compose.yaml` (comma-separated). ⚠ the whitelist change bounces the server at
   deploy — merge before anyone is mid-session (~10 min to live: CI + deploy + Pi reconcile).
   **Workstation-less variant** (e.g. mid-session from Windows): the whitelist edit works from
   the GitHub **web UI** — open `app/minecraft/compose.yaml` → ✏ edit →
   `WHITELIST: TraceKotae,Name1,Name2` (exact MC names, commas, no spaces) → propose change →
   open PR → merge when checks are green. CI gates it and the deploy loop applies it like any
   other merge.
4. Everyone does **part 2** (client install) in parallel while the PR lands, then part 4 (join).
   The dashboard + map work the moment the mesh grant applies — nice waiting-room material.

## Troubleshooting

- **"Not whitelisted"** — part 3 hasn't landed (or username typo; capitalization matters).
- **Can't resolve `minecraft.manamesh.org` / dashboard unreachable** — the device isn't on the
  mesh or not in `acc_games` (part 1); check the NetBird client is connected.
- **Laggy but TPS is fine** — the peer is probably riding a relay: `netbird status` on your
  device and look at the connection type. Co-op tolerates it; it usually self-heals.
- **Version mismatch on join** — your client didn't re-sync: restart the game (the pre-launch
  hook runs the sync). Server and pack only ever move together via PRs.
- **Mods folder looks wrong / broken install** — delete the instance's `mods/` folder and
  relaunch; packwiz-installer rebuilds it from the manifest.

## How this stays true (the mechanism, for future readers)

One packwiz manifest in git (`app/minecraft/pack/`) is consumed by BOTH sides: the server
(itzg runs packwiz-installer at every pod start) and every client (the pre-launch hook above,
against the games pod's `/pack/`). Version skew is structurally impossible for anyone who has
restarted their game since the last merge. Details: `app/minecraft/README.md`.
