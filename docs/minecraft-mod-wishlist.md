# Minecraft modpack wishlist (ADR-0045, the `minecraft` pod)

**v1 FINAL (Daniel, 2026-07-03)** — the list below is the cycle-2 build input: every ✅ goes in,
everything else stays out; post-launch changes are ordinary PRs here. The pack is authored as
code (packwiz → `.mrpack`) in the MC cycle, and **packwiz resolution is the final verification**
of every pin below.

## Hard constraints (set by the star of the show)

- **Minecraft 1.21.1 · NeoForge · Create 6.x + Sable** — pinned by Create Aeronautics (1.3.0,
  2026-06). Everything on this list must exist for that stack.
- **Sable is intrusive** (upstream's own wording: "prone to many compatibility issues with other
  mods") → assembly is phased, one tier at a time, physics re-verified after each.
- **Worldgen is locked before world creation** (Terralith/Tectonic, and ideally the structure
  mods, must be present at first generation — retrofits leave chunk-border scars).
- Client notes: Iris shaders have known visual issues with Aeronautics; avoid Sodium/Embeddium
  during initial bring-up.

Status: ✅ locked · 🟡 proposed (awaiting Daniel) · 🔍 candidate, availability unverified ·
❌ dropped

## The star of the show

| Status | Mod | Role |
|---|---|---|
| ✅ | Create (6.x) | the automation backbone |
| ✅ | Sable | Aeronautics' physics/moving-structures prereq |
| ✅ | Create Aeronautics | airships, planes, physics contraptions — the reason this pack exists |

## Large / overhaul tier

| Status | Mod | Role | Notes |
|---|---|---|---|
| ✅ | L_Ender's Cataclysm | "go there, kill that boss" dungeon bosses | overworld/nether/end dungeons, trophy drops |
| ✅ | Twilight Forest | progression-boss adventure dimension | boss-gated regions; the genre-definer |
| ✅ | Terralith | biome/terrain overhaul | ~vanilla blocks → lowest Sable-compat risk; airship scenery |
| ✅ | Tectonic | dramatic terrain shapes | stacks with Terralith |
| ✅ | Refined Storage | the digital-storage endgame | chosen over AE2 (simpler, no channels); Create 6's own stock network covers early/mid logistics |
| ✅ | Enhanced Celestials | Blood Moons — SPECIAL nights get hard | player request (2026-07-03): raised spawn cap + no sleeping through, recurring lunar events (frequency server-tunable); verified NeoForge 1.21.1 (6.0.2.x); normal nights stay normal |

## Utility tier

| Status | Mod | Role | Notes |
|---|---|---|---|
| ✅ | Xaero's Minimap + World Map | maps/waypoints | client-side; friends opt in/out freely |
| ✅ | JEI | recipe viewer | non-negotiable in a Create pack |
| ✅ | Jade | block/entity info overlay | "what am I looking at" |
| ✅ | Sophisticated Backpacks | portable storage | upgrade system integrates with everything |
| ✅ | Farmer's Delight | farming + cooking | the uncontested pick; addon candidates below |
| ✅ | Waystones | teleport network | the canonical one (Blay09) |
| ✅ | Mouse Tweaks | mouse-driven inventory ops (drag-distribute, wheel-move) | client-only QOL |
| ✅ | AppleSkin | shows hunger/saturation values of food | makes FD dishes legible |
| ✅ | Nature's Compass | biome-locating compass | player request; verified 1.21.1 NeoForge (official, 3.0.3); pairs well with Terralith |
| ✅ | GraveStone Mod (henkelmax) | death tombstone — grave holds your items, break it to recover | player request (2026-07-03); verified NeoForge 1.21.1 (actively maintained); the simple one — Corail Tombstone's perk/soul RPG system deliberately not taken |

## Create addons (add LAST, one at a time — highest Sable-collision risk)

| Status | Mod | Role | Notes |
|---|---|---|---|
| ✅ | Create: Slice & Dice | automates Farmer's Delight cutting/cooking with Create machines | 1.21.1 NeoForge confirmed (official multi-loader) |
| ❌ | Create Central Kitchen | FD food processing in Create pipelines, pies/sauces/liquids | deferred — Slice & Dice covers FD automation for now; 1.21.1 port was unverified anyway |
| ❌ | Create: Connected | small mechanical parity parts | cut at v1 finalization (never verified green); a post-launch PR candidate |
| ❌ | Create: Copycats+ | copycat block shapes for building | cut at v1 finalization (never verified green); a post-launch PR candidate |
| ❌ | Create: Steam 'n' Rails | trains expansion | **official team skipped 1.21.1**; only unofficial community ports exist — mod supply-chain risk we don't take |

## Horror tier — considered and REJECTED (Daniel, 2026-07-03)

The YouTube horror scene (Man From The Fog, Cave Dweller and the dweller-likes, From The Fog /
Herobrine, Sound Physics Remastered as the ambience multiplier) was discussed and deliberately
left out — **fear in this pack stays scheduled or located** (Blood Moons via Enhanced Celestials;
Cataclysm dungeons; Twilight bosses), never ambient: always-on stalkers tax the outdoor
night-building that IS the Create loop, the dweller ecosystem is 1.20.1-era with a knockoff/
reupload economy (the Steam 'n' Rails supply-chain rule), and they're tuned for solo streamers,
not a 5-friend co-op. Re-proposing any of these is an ordinary PR here, not a re-litigation.

## Performance tier (server-side; friends unaffected)

| Status | Mod | Role |
|---|---|---|
| ✅ | Lithium | optimizes the game-logic tick (mob AI, block ticks, collisions) — no behavior change; official NeoForge 1.21.1 builds verified (0.15.x) |
| ✅ | ModernFix | broad-spectrum: faster startup, lower memory, fixes known modded leaks/stalls |
| ✅ | FerriteCore | RAM footprint reduction (dedupes blockstate/model data) |
| ✅ | Spark | profiler — for the day someone builds a 4,000-block flying factory |
| ❌ | Chunky | world pregeneration | dropped (travel gen-lag accepted); revisit if Terralith gen hitches annoy |

## Assembly order (the plan of record)

1. Baseline: Create + Sable + Aeronautics alone on the dedicated server → physics verified.
2. Large tier + worldgen → **then** world creation.
3. Utility tier (safe to add post-creation).
4. Create addons, one at a time, physics re-verified after each.
5. Performance tier last (so a regression is attributable).
