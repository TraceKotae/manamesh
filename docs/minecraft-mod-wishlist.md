# Minecraft modpack wishlist (ADR-0045, the `minecraft` pod)

**v1 FINAL (Daniel, 2026-07-03; + Diesel Generators added same day on the oil/fuel ask)** — the
list below is the cycle-2 build input: every ✅ goes in, everything else stays out; post-launch
changes are ordinary PRs here. The pack is authored as code (packwiz) in the MC cycle.
**Supply-chain sweep 2026-07-03**: every ✅ verified canonical LIVE (author identity, official
NF-1.21.1 builds, impostor checks, dependency resolution) — the pins below carry the sweep's
results, and packwiz re-verifies them at resolution.

## Hard constraints (set by the star of the show)

- **Minecraft 1.21.1 · NeoForge · Create 6.x + Sable** — pinned by Create Aeronautics (1.3.0,
  2026-06). Everything on this list must exist for that stack.
- **Sable is intrusive** (upstream's own wording: "prone to many compatibility issues with other
  mods") → assembly is phased, one tier at a time, physics re-verified after each.
- **Worldgen is locked before world creation** (Terralith/Tectonic, and ideally the structure
  mods, must be present at first generation — retrofits leave chunk-border scars).
- Client notes: Iris shaders have known visual issues with Aeronautics; avoid Sodium/Embeddium
  during initial bring-up.
- **Exact pins (2026-07-03 sweep, from the jars' own dependency ranges)**: Create **6.0.10**
  (Aeronautics 1.3.0 needs ≥ 6.0.10, Sable's Create integration caps < 6.1.0) · Sable **2.0.3** ·
  Create Aeronautics **1.3.0** · NeoForge **21.1.235** (floor 21.1.228). Don't let Create drift
  to 6.1.x without re-checking Sable. Worldgen mods (Terralith/Tectonic) are pinned **for the
  world's lifetime** — later updates seam chunk borders.
- **Never add**: ScalableLux, Radium, Palladium — declared incompatible by Sable/Create
  (Radium/Canary are also unofficial Lithium forks, doubly out).

Status: ✅ locked · 🟡 proposed (awaiting Daniel) · 🔍 candidate, availability unverified ·
❌ dropped

## The star of the show

| Status | Mod | Role |
|---|---|---|
| ✅ | Create (6.0.10 exact) | the automation backbone |
| ✅ | Sable (2.0.3) | Aeronautics' physics/moving-structures prereq |
| ✅ | Create Aeronautics (1.3.0, 2026-06-13) | airships, planes, physics contraptions — the reason this pack exists |

## Large / overhaul tier

| Status | Mod | Role | Notes |
|---|---|---|---|
| ✅ | L_Ender's Cataclysm | "go there, kill that boss" dungeon bosses | overworld/nether/end dungeons, trophy drops; requires Curios + Lionfish-API |
| ✅ | Twilight Forest | progression-boss adventure dimension | boss-gated regions; the genre-definer; ⭐ official distribution = **CurseForge** (NOT on Modrinth — the Modrinth "unofficial" upload is a stale third-party port; packwiz sources CF) |
| ✅ | Terralith | biome/terrain overhaul | ~vanilla blocks → lowest Sable-compat risk; airship scenery; 2.6.2 requires Lithostitched; world-lifetime pin |
| ✅ | Tectonic | dramatic terrain shapes | stacks with Terralith; requires Lithostitched; world-lifetime pin |
| ✅ | Refined Storage | the digital-storage endgame | chosen over AE2 (simpler, no channels); on 1.21.1 this is the **RS2 rewrite** (2.0.9 — stable line since 2025-09); Create 6's own stock network covers early/mid logistics |
| ✅ | Enhanced Celestials | Blood Moons — SPECIAL nights get hard | player request (2026-07-03): raised spawn cap + no sleeping through, recurring lunar events (frequency server-tunable); verified 6.0.2.5 NF 1.21.1; requires CorgiLib + Data Anchor; normal nights stay normal |

## Utility tier

| Status | Mod | Role | Notes |
|---|---|---|---|
| ✅ | Xaero's Minimap + World Map | maps/waypoints | client-side; friends opt in/out freely |
| ✅ | JEI | recipe viewer | non-negotiable in a Create pack; NF 1.21.1 is **beta-channel only** (mezz's convention) — pin exact |
| ✅ | Jade | block/entity info overlay | "what am I looking at" |
| ✅ | Sophisticated Backpacks | portable storage | upgrade system integrates with everything; requires Sophisticated Core (same author); ours = P3pp3rF1y's official upload (an unofficial third-party Fabric reupload exists — avoid) |
| ✅ | Farmer's Delight | farming + cooking | the uncontested pick; addon candidates below |
| ✅ | Waystones | teleport network | the canonical one (Blay09); requires Balm (same author) |
| ✅ | Mouse Tweaks | mouse-driven inventory ops (drag-distribute, wheel-move) | client-only QOL |
| ✅ | AppleSkin | shows hunger/saturation values of food | makes FD dishes legible |
| ✅ | Nature's Compass | biome-locating compass | player request; official (Chaosyr); **pin 3.4.0** — 3.0.3 was outdated at the 2026-07-03 sweep; pairs well with Terralith |
| ✅ | GraveStone Mod (henkelmax) | death tombstone — grave holds your items, break it to recover | player request (2026-07-03); verified NeoForge 1.21.1 (actively maintained); slug `gravestone-mod`; the simple one — Corail Tombstone's perk/soul RPG system deliberately not taken |
| ✅ | Distant Horizons | LOD renderer — see hundreds of chunks (client-side, per-friend optional) | player request (2026-07-03, "see farther"); official (jeseibel team), **3.1.2-b** NF 1.21.1 pinned (⚠ 3.1.0-b crashed dedicated servers — never pin below 3.1.1); v1 = **client-only optional** (packwiz `side=client` + `optional`, default on — distant terrain fills in as you explore, zero server risk); **server-side DH** (server-generated 500+ chunk vistas, `/dh pregen`, bandwidth caps, both-sides version pin, gVisor sqlite smoke, backup growth) = a deliberate **post-launch cycle**; SSRD skipped (Sodium-locked — contraptions just don't render beyond vanilla RD, cosmetic); watch ModernFix #448 (DH-pregen crash report, open) at the perf tier; view-distance stays 10 (a 10→16 bump costs ~2.5× for a fraction of DH's range) |

## Create addons (add LAST, one at a time — highest Sable-collision risk)

| Status | Mod | Role | Notes |
|---|---|---|---|
| ✅ | Create: Slice & Dice | automates Farmer's Delight cutting/cooking with Create machines | 1.21.1 NeoForge confirmed (official multi-loader); requires Kotlin for Forge |
| ✅ | Create: Diesel Generators | late-game oil → fuel arc: oil scanner + pumpjacks over seed-derived oil chunks, distillation, diesel engines | player request (2026-07-03); official (GeorgeVI), MIT; **shipped Sable compat + fixed Aeronautics engine bugs** (engines on airships = a supported case); oil is seed-computed, NOT worldgen → retrofit-safe; requires Create only |
| ❌ | Create Central Kitchen | FD food processing in Create pipelines, pies/sauces/liquids | deferred — Slice & Dice covers FD automation for now; 1.21.1 port was unverified anyway |
| ❌ | Create: Connected | small mechanical parity parts | cut at v1 finalization; 2026-07-03 sweep: official 1.21.1 builds DO exist — stays a post-launch PR candidate |
| ❌ | Create: Copycats+ | copycat block shapes for building | cut at v1 finalization; 2026-07-03 sweep: official 1.21.1 builds DO exist — stays a post-launch PR candidate |
| ❌ | Create: Steam 'n' Rails | trains expansion | **official team skipped 1.21.1**; only unofficial community ports exist — mod supply-chain risk we don't take |

## Horror tier — considered and REJECTED (Daniel, 2026-07-03)

The YouTube horror scene (Man From The Fog, Cave Dweller and the dweller-likes, From The Fog /
Herobrine, Sound Physics Remastered as the ambience multiplier) was discussed and deliberately
left out — **fear in this pack stays scheduled or located** (Blood Moons via Enhanced Celestials;
Cataclysm dungeons; Twilight bosses), never ambient: always-on stalkers tax the outdoor
night-building that IS the Create loop, the dweller ecosystem is 1.20.1-era with a knockoff/
reupload economy (the Steam 'n' Rails supply-chain rule), and they're tuned for solo streamers,
not a 5-friend co-op. Re-proposing any of these is an ordinary PR here, not a re-litigation.

## Oil / industrial tier — surveyed on Daniel's ask (2026-07-03)

Daniel wanted a late-game oil/fuel arc ("fun to have, better include now than when the server is
live"). Survey of the Create-6 / NF-1.21.1 addon landscape, official-uploads-only bar:

- **Create: Diesel Generators — IN** (row in the Create-addons table): the only candidate
  combining current official builds, shipped Sable compat plus fixed Aeronautics-specific engine
  bugs, MIT, and seed-computed oil (no worldgen — retrofit-safe).
- **Create: TFMG — out**: canonical and the fullest industry arc (steel, refineries, real oil
  fields), but **zero** Sable/Aeronautics compat with open contraption-crash issues, and heavy
  ore/oil worldgen (a pre-world-only decision). Wrong citizen for a physics pack; re-proposal is
  an ordinary PR here.
- **Destroy (petrochemistry) — out**: no official NeoForge 1.21.1 exists — the Steam 'n' Rails
  supply-chain rule. The author's libraries ARE already ported, so an official port may land;
  re-check then.
- **Create: New Age / Crafts & Additions — out**: electricity arcs, not oil (New Age also adds
  thorium/magnetite worldgen). CC&A noted as the strongest native Aeronautics integration in the
  survey if an FE bridge is ever wanted.

## Required libraries (dependency resolution, 2026-07-03 sweep)

Hard dependencies declared by the ✅ mods' NF-1.21.1 builds — pack members automatically
(packwiz pulls them in; listed so the pack's true size is visible). All verified canonical.

| Library | Required by | Author |
|---|---|---|
| Kotlin for Forge (≥5.8; 5.12.0) | Slice & Dice | thedarkcolour |
| Balm | Waystones | BlayTheNinth (same author) |
| Sophisticated Core | Sophisticated Backpacks | P3pp3rF1y (same author) |
| Curios API | L_Ender's Cataclysm | TheIllusiveC4 |
| Lionfish-API | L_Ender's Cataclysm | mcl_ender (same author) |
| Lithostitched | Terralith 2.6.2, Tectonic | Apollo (Tectonic's author) |
| CorgiLib | Enhanced Celestials | CorgiTaco (same author) |
| Data Anchor | Enhanced Celestials | CorgiTaco (same author) |

Create bundles Flywheel/Ponder/Registrate jar-in-jar; Sable embeds Veil — nothing extra to add.

## Performance tier (server-side; friends unaffected)

| Status | Mod | Role |
|---|---|---|
| ✅ | Lithium | optimizes the game-logic tick (mob AI, block ticks, collisions) — no behavior change; official CaffeineMC NeoForge build **0.15.4** (must be ≥ 0.14.7 — Create declares older Lithium crash-incompatible; the Radium/Canary forks are unofficial, avoid) |
| ✅ | ModernFix | broad-spectrum: faster startup, lower memory, fixes known modded leaks/stalls |
| ✅ | FerriteCore | RAM footprint reduction (dedupes blockstate/model data); slug `ferrite-core` (bare `ferritecore` doesn't resolve) |
| ✅ | Spark | profiler — for the day someone builds a 4,000-block flying factory |
| ✅ | BlueMap | 3D browser map of the world → **map.manamesh.org** | player request (2026-07-03); official (BlueColored), **5.7-neoforge** pinned (the 1.21.1 line is final-but-frozen — matches our frozen stack), MIT, `side=server`; **external-static mode**: tiles + live-player JSON written to a shared host dir served by the games nginx → the map works while the server SLEEPS (browse → get hyped → click start); tiles are regenerable cache, deliberately outside the backup; ⭐ **Dynmap disqualified — no NeoForge build has ever existed** (the real fallback is squaremap, official 2D); moving contraptions are entities → invisible on the map (by design; static factories render with real textures); `create-bluemap` train-marker addon = third-party, out by the official-only rule |
| ✅ | Chunky | world pregeneration | **re-added on the anticipated revisit** (Daniel, 2026-07-03): Distant Horizons makes ungenerated terrain visibly empty, and pregen removes the chunk-streaming bottleneck at flight speed; canonical pop4959 upload, 1.4.23 NF 1.21.1, `side=server` (op tool — clients never download it); inert until `/chunky` commands; ⭐ pregen does NOT fill client-only DH vistas (clients must visit) — its full payoff pairs with the post-launch server-side-DH cycle (pregen the LAUNCH world once, then `/dh pregen` over it) |

## Assembly order (the plan of record)

1. Baseline: Create + Sable + Aeronautics alone on the dedicated server → physics verified.
2. Large tier + worldgen → **then** world creation.
3. Utility tier (safe to add post-creation).
4. Create addons, one at a time (Slice & Dice, then Diesel Generators), physics re-verified after each.
5. Performance tier last (so a regression is attributable).
