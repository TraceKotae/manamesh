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
| ✅ | Inventory Profiles Next | sort buttons (player inv + containers) + **auto-replace of broken/depleted hotbar tools** | player ask (2026-07-05 sweep); official (blackd/Mirinimi, 31.6M dl); **pure client-side** (`server_side: unsupported` — the server never runs it); pins `neoforge-1.21.1-2.2.5` + libIPN `6.6.3` (IPN wants `[6.6.3,6.7)`); in-pack KFF 5.12.0 satisfies its `[5.7,)`; chosen over cpw's Inventory Sorter (server-side + both-sides-required + a modded-container dupe history — wrong fit next to Create inventories) and AutoSwap (feature-perfect but zero source repo) |
| ✅ | Sophisticated Storage | the intermediate storage tier: upgradeable barrels/chests/shulkers — wood→copper→…→netherite ladder, stack upgrades, Limited Barrels for bulk | player ask (2026-07-05); P3pp3rF1y = the Backpacks author (zero new trust surface); pin `1.21.1-1.5.66.1919`; **Core `1.4.65.2102` + Backpacks `3.25.67.1964` bumped lockstep** (one Core serves all three); block-local only → Refined Storage stays the endgame; watch Create #10067 (packager↔SS controller edge, open) — test one packager-on-controller setup |
| ✅ | Sophisticated Storage Create Integration | SS containers become REAL Create mounted storage: **working airship cargo** (contents persist in motion, upgrades apply on the moving contraption) | same author, official; pin `1.21.1-0.1.18.178`; create dep `[6.0.7,)` — satisfied by the 6.0.10 pin under the <6.1.0 Sable cap; without it, mounted modded storage loses >64-stack contents on disassembly (the Create #6600 class) |
| ✅ | Storage Drawers | the orthogonal mass-storage set: drawer walls for bulk single-item stock; compacting drawers (2/3-tier), controller + IO, framed variants | Daniel 2026-07-05; the ORIGINAL mod (Modrinth owner Texelsaur = jaquadro), MIT, **zero deps**; pin `1.21.1-13.11.4`; the Sable community's `sablecompat` ships physics tags for its blocks (proven on physics servers); **house rule: drawers are base furniture, NOT ship cargo** — Create doesn't mount them (#7986); cargo on ships = Sophisticated Storage via the Create Integration |
| ✅ | Better Days | **asymmetric day/night length**: days 2x vanilla (`daySpeed=0.5`), nights untouched (`nightSpeed=1.0`) | player ask (2026-07-05, pack 0.14.0); official wendall911 upload (the maintained Hourglass fork; NOT bl4ckscor3 — disambiguated), LGPL, `1.21.1-3.3.6.3-NEOFORGE`; jar-requires WhiteNoise but **bundles it jar-in-jar** (nothing extra); `side=both` per metadata but server-authoritative — drives NeoForge's own variable-day-time API (PR #1318), a mod-less client still syncs (once-per-second sun nudge only); config = **host file** `config/betterdays-common.toml` (boot-time read, NO hot reload): `[time] speedMethod="RATIO"/daySpeed=0.5/nightSpeed=1.0` + `[sleep] enableSleepFeature=false` (**vanilla sleep kept** — the mod's sleep-acceleration voting would silently replace bed-skip + ignore playersSleepingPercentage; least-surprise call); README explicitly lists Enhanced Celestials compatible (blood moons key off nights, which stay bit-identical); Create/Sable/Lithium/DH clean (never touches tick rate — only the time-of-day increment); phantoms scale correctly on long days (PR #1318 counts day-ticks); ⭐ removal nuance: NeoForge PERSISTS dayTimePerTick in level data → after ever removing the mod, run `/neoforge day speed set default` once; incompatible-with: stevesrealisticsleep, immersive-snow (neither in pack — the latter was the historical config-clobber culprit, code-blocked in 3.3.x) |
| ✅ | Distant Horizons | LOD renderer — see hundreds of chunks (client-side, per-friend optional) | player request (2026-07-03, "see farther"); official (jeseibel team), **3.1.2-b** NF 1.21.1 pinned (⚠ 3.1.0-b crashed dedicated servers — never pin below 3.1.1); v1 = **client-only optional** (packwiz `side=client` + `optional`, default on — distant terrain fills in as you explore, zero server risk); **server-side DH SHIPPED (pack 0.10.0, 2026-07-05)**: `side=both`, same jar+protocol both sides, FEATURES-mode distant generation + LOD streaming (unexplored-terrain vistas are mainline since DH 2.3.0), bandwidth-capped; ops + pregen ritual in `app/minecraft/README.md`, LOD sqlite kopia-excluded (`hosts/kopia/kopia.nix`); SSRD skipped (Sodium-locked — contraptions just don't render beyond vanilla RD, cosmetic); watch ModernFix #448 (DH-pregen crash report, open) at the perf tier; view-distance stays 10 (a 10→16 bump costs ~2.5× for a fraction of DH's range) |

## Create addons (add LAST, one at a time — highest Sable-collision risk)

| Status | Mod | Role | Notes |
|---|---|---|---|
| ✅ | Create: Slice & Dice | automates Farmer's Delight cutting/cooking with Create machines | 1.21.1 NeoForge confirmed (official multi-loader); requires Kotlin for Forge |
| ✅ | Create: Diesel Generators | late-game oil → fuel arc: oil scanner + pumpjacks over seed-derived oil chunks, distillation, diesel engines | player request (2026-07-03); official (GeorgeVI), MIT; **shipped Sable compat + fixed Aeronautics engine bugs** (engines on airships = a supported case); oil is seed-computed, NOT worldgen → retrofit-safe; requires Create only |
| ✅ | Create: Enchantment Industry (+ Create: Dragons Plus lib) | enchanting automation — disenchanting, XP fluid, printing; the "magic × Create" arc | **content batch** (approved 2026-07-05); the ORIGINAL DragonsPlus team owns 1.21.1 (fork history untangled — no port ambiguity on NeoForge); pins CEI `2.4.2` + Dragons Plus `1.11.2b`, both create `[6.0.10,)`; **declares an optional `sable` dep** (first-party physics compat); Sable XP-dupe + Aeronautics grindstone/XP-hatch bugs fixed 2026-04 in this exact line |
| ✅ | Create: Bells & Whistles | decorative/train-adjacent building blocks | **content batch**; Aes Efficio org (a0a7 = sudolev), pin `v0.4.7-1.21.1`, create `[6.0.2,6.1.0)` exact-fit; zero physics surface, zero deps; oldest build in the queue but the least that can go wrong (repo active 2026-06 — expect an update) |
| ✅ | Create Jetpack | brass-age personal flight: copper-backtank AIR pressure (no FE anywhere), hover mode — the movement-QOL ask | **kinetics batch** (player ask 2026-07-05); official (possible_triangle), pin `5.1.2` — **compiled against exactly Create 6.0.10** (repo `libs.versions.toml`: `6.0.10-251`); jar hard-requires KFF `[5.8,)` — satisfied in-pack (⚠ Modrinth metadata omits this dep, packwiz won't auto-pull it); never 5.1.1 (server-side crash, fixed in 5.1.2); clean Sable/Aero tracker record — contrast Create Stuff 'N Additions' jetpack (needs an UNOFFICIAL Sable patch → out by the supply-chain rule); known wart #180: fast descents bank fall damage — hover down or Feather Falling |
| ✅ | Create: Connected | the QoL backbone: parity mechanical parts | **kinetics batch** (deepest kinetics touch); Lysine/hlysine, pin `1.3.2-mc1.21.1`, create `[6.0.10,)`; **bundles sable-companion 1.6.0** — the Sable team's own compat shim, first-party physics compat by construction; Sable silo-dupe + redstone-link bugs fixed upstream within days (2026-05) |
| ✅ | Create Central Kitchen | FD food processing in Create pipelines, pies/sauces/liquids | **IN (Daniel 2026-07-05)** — content batch; `2.5.0` is a real RELEASE from the original DragonsPlus team (create `[6.0.10,)`); rides Dragons Plus (lands with CEI); Farmer's Delight in-pack = the value condition met |
| ✅ | Create: Food | pure food-content breadth on the FD+Create pair — 1000+ foods, display plates, handcrafting | **IN (Daniel 2026-07-05)** — content batch; official average_anime (`create-food`, source-linked, 2.6.0 released 2026-06-24, repo pushed 2026-07-03), no hard deps (optional create `[6.0.0,6.1.0)` + FD, both in-pack), **zero worldgen**; item-count bloat tunable via its hide-items config |
| ✅ | Create Big Cannons (+ Ritchie's Projectile Lib) | ship-to-ship + siege artillery: built cannons, munitions, recoil physics | **IN (Daniel 2026-07-05)** — kinetics batch; rbasamoyai/realRobotix, pins CBC `5.11.7` + RPL `2.1.2` (same team, 75KB pure lib), create `[6.0.7,6.1.0)`; **zero worldgen** (nethersteel = a crafted compacting chain, not an ore); **deep first-party Sable/Aero support** (optional deps `sable [2.0.0,)` + `aeronautics [1.3.0,)` — our exact versions; recoil on physics ships, shots inherit ship velocity, ships `data/sable/` tags + a `compat.sableCompat` toggle; the April-2026 cannon-on-airship crash era is closed/fixed); **grief knob: `damageRestriction` stays mod-default `ALL_DAMAGE` (Daniel 2026-07-05) — `KEEP` in `serverconfig/createbigcannons-server.toml` is the one-line regret switch**; ⭐ open CBC#953: repeated shell explosions ON a ship deck "sometimes" crash the server — track patch releases (author cadence days-to-weeks) |
| ❌ | Create: Copycats+ | copycat block shapes for building | **HELD (Daniel, 2026-07-05)** — author-confirmed fine on Create 6.0.10 (3.0.4), BUT Sable #869 is "won't fix": `stacked_half_layer`/slice copycats on an assembled ship can hard-crash the world **unloadable**, and the Copycats weight-compat fix is merged-but-unreleased. A no-restart world doesn't take world-load crash risk; re-propose the moment a release ships the Sable weight compat |
| ❌ | Create: Power Loader | contraption chunkloading (farms/ships keep running unattended) | deferred (Daniel 2026-07-05): the reaper stops the empty server anyway — the headline case doesn't exist on this estate; 2.0.5 verified good otherwise (Lysine, first-party sable-companion, Aeronautics crash + ghost-chunk-trail fixed in 2.0.4/2.0.5; open edges #76/#80). Add the first time a remote farm/airship freezing actually bites someone |
| ❌ | Create: Tweaked Controllers | gamepad/joystick contraption control (airship cockpits) | verified clean (getItemFromBlock, `1.2.7`, create `[6.0.0,)`) but everyone's on keyboard (Daniel 2026-07-05) |
| ❌ | Create: Steam 'n' Rails | trains expansion | **official team skipped 1.21.1**; only unofficial community ports exist — mod supply-chain risk we don't take |

## Magic tier — the standalone-magic survey (Daniel's ask, 2026-07-05; both picks taken)

The ask: a LARGE standalone (non-Create-integrated) magic mod, retrofittable into the progressed
world. Retrofit physics used: the world is pregenerated to ~r2000, so mod worldgen appears only
in FRONTIER chunks — acceptable when progression has alternate acquisition paths; `add_spawns`
biome modifiers fire in EXISTING chunks, and chest-loot GLMs fire at chest-OPEN time (every
still-unopened chest in explored chunks yields modded loot). Ten candidates jar-scanned
(worldgen inventories from `data/`, acquisition paths from in-jar recipes/GLMs, not wikis). The
two picks split niches — ritual/automation vs combat/adventure — and share GeckoLib + Curios.

| Status | Mod | Role | Notes |
|---|---|---|---|
| ✅ | Occultism | ritual/summoning magic: pentacles, spirit familiars, tiered demon workers (Foliot→Djinni→Afrit→Marid), spirit storage; Modonomicon-guided | **content batch**; klikli-dev (hyper-active — 126 NF-1.21.1 releases), pin `1.21.1-neoforge-1.223.0`; **RETROFIT-CLEAN, textbook** — every worldgen element has an in-jar vanilla bootstrap: datura seeds = 2% grass-break GLM (existing chunks), plain oak sapling → otherworld sapling in spirit fire, andesite→otherstone (54 spirit-fire conversions), silver/iesnium via tag-driven spirit miners + trades; NO structures, NO added spawns; deps Curios (≥9.5.1!) + GeckoLib + SmartBrainLib + Modonomicon; optional `create [6.0.0,)` awareness; Sable dupe #1604 fixed; ⭐ **house rule: NO storage-actuator wormhole while on a ship sublevel** (open #1621 = world-freeze) |
| ✅ | Iron's Spells 'n Spellbooks | combat/adventure magic: 15+ spell schools, spell-gear rarity chase, 3 structure bosses (Dead King has per-player loot) | **content batch**; iron431 (a build released 2026-07-04), pins `1.21.1-3.16.2` + irons_lib `1.21.1-2.1.0`; **retrofit-clean core**: scroll forge crafted from vanilla (polished deepslate + crying obsidian), ink brews up from vanilla metals, loot GLMs inject into every vanilla chest table (unopened chests in explored chunks feed progression) + renewable trial-chamber vaults + evoker/mob drops, necromancers spawn in EXISTING chunks (w18 overworld-wide); its 9 structures + mithril ore = frontier content (**reward, not gate** — airship destinations); the most Aeronautics-field-tested magic mod on record (5 Sable/Aero fixes shipped: #1153/#1175/#1167/#1194/#1154); ⭐ open #1142: ray/teleport spells at/from MOVING ships misbehave — every spell is individually toggleable in `irons_spellbooks-server.toml` (disable Blink/Teleport if it gripes); mithril = the one frontier-only item (mid-late tier; a 5-line Occultism miner-recipe datapack closes it if it ever bites); deps GeckoLib + player-animator + Curios + irons_lib |

Survey record (so it isn't re-litigated): **Ars Nouveau = runner-up, deliberately not taken** —
retrofit needs exactly one frontier archwood trip (its dungeon-loot GLM covers source/wilden
bootstrap), BUT two OPEN starbuncle-vs-Sable crash/OOM issues (#2193/#2176) target exactly this
pack's architecture (8G heap, ships), and its worker-mob endgame duplicates Create's logistics
role. **No official NF 1.21.1 exists** (any 1.21.1 jar = unofficial port = supply-chain DQ):
Botania (still 1.20.1; porting branch unreleased — its floral-fertilizer design would have been
retrofit-perfect), Blood Magic, Hex Casting, Mana and Artifice, Wizards Reborn, Embers
Rekindled. **Eidolon: Repraised** = fork without documented original-author blessing (original
repo dead + ARR) — the Steam 'n' Rails rule. **Mahou Tsukai** = author-official and literally
zero-worldgen, but closed-source (no source repo anywhere) — fails the rule as written.
**Malum** (runewood + soulstone have NO bootstrap → the whole mod is dark until a frontier
expedition; + open ore-rarity issue #472) and **Forbidden & Arcanus** (arcane-crystal backbone =
recurring frontier mining, GLM loot covers only trinkets) = retrofit-degraded, not taken.
**Theurgy** (klikli-dev, same author as Occultism, integrates with it) = recorded companion
option, NOT taken for now: retrofit-perfect (sal ammoniac accumulates from plain water) and its
tag-driven ore-transmutation loop would fix frontier-ore scarcity pack-wide — an ordinary PR away.
Honorable mentions kept on file: Nature's Aura (Ellpeck, retrofit-clean, mid-size), Hexerei
(mid-size witchcraft; brooms fit the sky aesthetic).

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

## Post-launch sweep — 2026-07-05 (player asks: inventory QOL, storage, movement, "all the good Create addons")

Five parallel live-verification passes (Modrinth API + the jars' own `neoforge.mods.toml` + issue
trackers; every pin re-fetched from the API before landing). The ✅/🟡/❌ outcomes are in the tier
tables above; this section records the survey-wide verdicts so rejections don't get re-litigated
from scratch:

- **Sable-compat signal worth knowing**: the Sable team publishes a `sable-companion` shim for
  addon authors (jar-in-jar). An addon *bundling* it, or declaring an optional `sable` dep, has
  first-party physics compat by construction (Connected, Power Loader, Diesel Generators, CEI all
  do). A third-party "Create Aeronautics: Compatibility" patch-mod ecosystem also exists for mods
  that DON'T — anything needing one of those unofficial patches is out by the supply-chain rule.
- **Inventory niche rejects**: cpw's Inventory Sorter (CurseForge-only, server-side +
  both-sides-required, documented modded-container dupe history #45/#121/#170; the Modrinth
  `inventorysorter` is a knockoff, `inventory-sorter-configurable` a fork, kyrptonaught's has no
  NF-1.21.1 build); AutoSwap (feature-perfect, but no source repo anywhere); Stack Refill
  (trusted author, but server-side where IPN covers the ask client-side); Client Sort /
  Inventory Essentials / Nemo's (all legit — redundant next to IPN).
- **Storage rejects**: Functional Storage (two OPEN Create-contraption duplication bugs — Create
  #6047 + FS #470: a contraption picking up a drawer dupes it — a standing dupe hole on a physics
  server; also beta-channel + Titanium dep); Tom's Simple Storage (healthy, but it's 80% of
  Refined Storage's appeal → deflates the endgame by design intent); Iron Chests (no official
  NF-1.21.1 build in ANY lineage); Expanded Storage (archived; continuations are forks).
- **Movement rejects**: Iron Jetpacks / Simply Jetpacks (FE-only — this pack has no FE generation,
  deliberately); Create Stuff 'N Additions (its jetpack is on record misbehaving on Sable
  sublevels without an unofficial patch); Flight Ring class (creative flight trivializes
  airships).
- **Addon-sweep outs** (beyond the table): Garnished (68 baked worldgen files — frontier-only
  content on a progressed world), Create: Structures (dead) + Structures Arise (pure structure
  worldgen), Ballast 0.1.0 (NF cap `<21.1.227` — won't even load on 21.1.235; watch for a fixed
  release), Propulsion Simulated (uncredentialed third-party port of a VS2-only mod + platinum
  ore worldgen — the Steam 'n' Rails rule, twice), Vintage Improvements (no 1.21.1),
  CreateBetterFps / Create LazyTick (perf mixins into the same Create internals Sable patches —
  physics risk for marginal gain), Trimmed + Copper & Zinc (no source repos), Contraption
  Terminals (hard-requires Tom's Storage, rejected above).
- **HOLD, re-check ~monthly** (both authors active, fixes plausibly imminent): Create Deco (open
  talrey/CreateDeco#277 — installing it makes Aeronautics propellers INVISIBLE) and Create:
  Interiors (open aesefficio/CreateInteriorsMod#58 — chairs can't be sat on in contraptions under
  Create 6.0.10; a community datapack workaround exists in-thread if wanted sooner).
- **Tinkers' Construct (player ask 2026-07-05): OUT — no official 1.21.1 exists and none is
  coming**: SlimeKnights' official releases stop at 1.20.1 and the repo has NO 1.21 branch even
  started (checked live — unlike Botania/Blood Magic, which at least have WIP porting branches);
  every "Tinkers 1.21.1" in the wild is a third-party port = the Steam 'n' Rails rule. If the
  itch is MODULAR TOOLS: the living same-niche alternative is **Silent Gear** `4.2.1.1`
  (SilentChaos512, canonical, NF-1.21.1 release line current 2026-05) — UNVETTED (real worldgen:
  nether crimson iron, End azure silver, wild flax — retrofit paths + Sable coexistence TBD
  before any yes). If the itch is THE SMELTERY: ore-processing is already Create's
  crushing/washing arc — a second ore-doubling system would fight the pack's core loop.
- **Bench + explicit rejections (Daniel 2026-07-05)**: Create Ore Excavation `1.6.8` and
  Create Sifting `2.2.2` + Mechanical Extruder `2.2.1-6.0.10` **REJECTED** (all verified-viable —
  pins recorded here so a re-proposal starts warm; oierbravo's pair shares `mechanicals-lib`,
  Ore Excavation's veins are seed-computed/retrofit-safe). Create: Food **promoted IN** (row
  above). Still bench: Hypertubes `0.4.0-SABLE-COMPAT` (explicit Sable build, beta channel),
  Escalated `1.3.1` (optional-sable), Numismatics `1.0.20` (IThundxr — official despite the
  S'n'R team skipping 1.21.1), Create Mechanical Spawner `1.21.1-1.3.1-6.0.10` (oierbravo, built
  FOR 6.0.10 exactly, + mechanicals-lib; beta channel is this project's normal style).
- **Fighting (2026-07-05 gap-check)**: Create Big Cannons `5.11.7` + RPL `2.1.2` **approved IN**
  (Daniel 2026-07-05, `ALL_DAMAGE` confirmed) — full evidence + the grief-knob decision live in
  the Create-addons row above.
- **Magic (2026-07-05 gap-check)**: **nothing credible exists beyond Enchantment Industry** on
  NF 1.21.1 / Create 6.0.x — every candidate fails supply-chain (create-ars-nouveau,
  createalchemy: no source), is dead/micro (EI-Plus, createtippedarrows), or bridges to a magic
  mod with baked worldgen (create-wizardry→Iron's Spells, occult-engineering→Occultism).
  **Daniel 2026-07-05: all magic×Create gap picks REJECTED** (incl. the one defensible adjacent
  pick, Create: Enchantable Machinery `3.6.0` — cotrin8672, worldgen-free, recorded for
  re-proposal). The ask was answered by the standalone-magic survey instead → **the Magic tier
  section above (Occultism + Iron's Spells both IN)**.

## Required libraries (dependency resolution, 2026-07-03 sweep)

Hard dependencies declared by the ✅ mods' NF-1.21.1 builds — pack members automatically
(packwiz pulls them in; listed so the pack's true size is visible). All verified canonical.

| Library | Required by | Author |
|---|---|---|
| Kotlin for Forge (≥5.8; 5.12.0) | Slice & Dice | thedarkcolour |
| Balm | Waystones | BlayTheNinth (same author) |
| Sophisticated Core | Sophisticated Backpacks | P3pp3rF1y (same author) |
| Curios API | L_Ender's Cataclysm; now also Occultism (**floor ≥9.5.1 — check/bump the pack's pin at batch authoring**) + Iron's Spells (≥9.0.5) | TheIllusiveC4 |
| Lionfish-API | L_Ender's Cataclysm | mcl_ender (same author) |
| Lithostitched | Terralith 2.6.2, Tectonic | Apollo (Tectonic's author) |
| CorgiLib | Enhanced Celestials | CorgiTaco (same author) |
| Data Anchor | Enhanced Celestials | CorgiTaco (same author) |
| libIPN (6.6.3, client-side) | Inventory Profiles Next | blackd (same author) |
| Create: Dragons Plus (1.11.2b) | Enchantment Industry + Central Kitchen | DragonsPlusMinecraft (same team) |
| Ritchie's Projectile Lib (2.1.2) | Create Big Cannons | rbasamoyai (same team) |
| GeckoLib (≥4.7.5.1 — one copy serves both) | Occultism (≥4.5.5) + Iron's Spells (≥4.7.5.1) | canonical upload; exact pin at batch authoring |
| SmartBrainLib (≥1.14.5) | Occultism | Tslat |
| Modonomicon (≥1.117.2) | Occultism | klikli-dev (same author) |
| player-animator (≥2.0.1+1.21.1) | Iron's Spells | KosmX; mixins player rendering — smoke-test with Sable seats |
| irons_lib (1.21.1-2.1.0) | Iron's Spells | iron431 (same author) |

Create bundles Flywheel/Ponder/Registrate jar-in-jar; Sable embeds Veil — nothing extra to add.

## Performance tier (server-side; friends unaffected)

| Status | Mod | Role |
|---|---|---|
| ✅ | Lithium | optimizes the game-logic tick (mob AI, block ticks, collisions) — no behavior change; official CaffeineMC NeoForge build **0.15.4** (must be ≥ 0.14.7 — Create declares older Lithium crash-incompatible; the Radium/Canary forks are unofficial, avoid) |
| ✅ | ModernFix | broad-spectrum: faster startup, lower memory, fixes known modded leaks/stalls |
| ✅ | FerriteCore | RAM footprint reduction (dedupes blockstate/model data); slug `ferrite-core` (bare `ferritecore` doesn't resolve) |
| ✅ | Spark | profiler — for the day someone builds a 4,000-block flying factory |
| ✅ | BlueMap | 3D browser map of the world → **map.manamesh.org** | player request (2026-07-03); official (BlueColored), **5.7-neoforge** pinned (the 1.21.1 line is final-but-frozen — matches our frozen stack), MIT, `side=server`; **external-static mode**: tiles + live-player JSON written to a shared host dir served by the games nginx → the map works while the server SLEEPS (browse → get hyped → click start); tiles are regenerable cache, deliberately outside the backup; ⭐ **Dynmap disqualified — no NeoForge build has ever existed** (the real fallback is squaremap, official 2D); moving contraptions are entities → invisible on the map (by design; static factories render with real textures); `create-bluemap` train-marker addon = third-party, out by the official-only rule |
| ✅ | Chunky | world pregeneration | **re-added on the anticipated revisit** (Daniel, 2026-07-03): Distant Horizons makes ungenerated terrain visibly empty, and pregen removes the chunk-streaming bottleneck at flight speed; canonical pop4959 upload, 1.4.23 NF 1.21.1, `side=server` (op tool — clients never download it); inert until `/chunky` commands; ⭐ 2026-07-05 correction (DH-server cycle): `/dh pregen` (FEATURES mode) self-generates LODs WITHOUT persisting chunks — Chunky is NOT needed for vistas, and the DH wiki discourages Chunky-driven LOD building (hole risk; disable DH if Chunky runs). Chunky stays for real-chunk pregen only (e.g. if INTERNAL_SERVER mode is ever wanted) |

## Recipe gaps — filled by the server datapack, not mods (2026-07-05 →)

Policy: when players hit a "this material isn't farmable" wall and the mechanic exists in the
Create ecosystem as a tiny addon, prefer a **server-datapack recipe** over the mod — zero new
supply-chain surface, zero client downloads (recipes sync at login, JEI lists them), and
`app/minecraft/datapacks/manamesh/` is the recipes-as-code home (ro-mounted into
`world/datapacks/`).

| Gap | Verdict | Fill |
|---|---|---|
| **Calcite generator** (player ask 2026-07-05) | ❌ createzac ("Create: Zinc And Calcite") REJECTED — Forge-only, 1.20.1-only (no NeoForge 1.21.1 build exists), dormant since 2024-06, no source repo, ARR | ✅ datapack `manamesh:milling/limestone_to_calcite` (`create:milling`, 250 ticks, 1:1) riding **base Create's renewable limestone**: flowing lava + honey → limestone (verified in Create 1.21.1 source, `AllFluids.java` FluidInteractionRegistry; source lava → obsidian). Full chain: honey farm + lava → limestone generator → drill → millstone/crushing wheels → calcite. In-pack alternates for context: Occultism can crush calcite→dust→crystallize back (round-trip, tier-3 spirit), Terralith surface-calcite biomes minable via Nature's Compass — the datapack makes it Create-native as asked |

## Shaders tier — client-side opt-in (the biggest player ask; added 2026-07-05, pack 0.13.0)

The most client-side tier in the pack: `side = "client"` everywhere (the server's installer
never downloads any of it and actively deletes leftovers — the CLI force-accept trap only
exists for `side=both` optionals like DH, structurally not for these), and the two mods are
`[option] optional = true, default = false` — **explicit opt-in via the installer's checkbox
dialog**, choice persisted per-instance in `.minecraft/packwiz.json`, survives pack bumps.

**The off-switch ladder (per player, zero server involvement):** K key / Shader Packs menu
(instant, Iris ships shaders-OFF until a pack is picked; state lives in the player's own
`iris.properties`, which we deliberately do NOT ship — shipping it would clobber player choice
on every pack change) → untick both optionals in the "Optional mods…" dialog (jars deleted at
next launch) → PR removes the tier for everyone.

| Status | Mod/Pack | Role |
|---|---|---|
| ✅ | Sodium **0.8.12-beta.2** (`7XOIgnrf`) | renderer; official CaffeineMC org upload. ⭐ **Beta-channel is forced, not chosen**: Sable 2.0.3's jar declares Sodium `(,0.8.12-alpha.2)` **incompatible** ("Sable supports Sodium 0.8.12-alpha.2+mc1.21.1 and above" — its ship sub-level renderer mixes into Sodium 0.8 internals), so the stable 0.6.13 + Iris 1.8.12 pair FML-refuses to launch with this pack. Satisfies Create's own `sodium [0.6.9,)` optional-dep floor. `pin = true` |
| ✅ | Iris **1.8.14-beta.1** (`KduFYu4t`) | shader loader; official IrisShaders team. Released as Sodium 0.8's matched pair ("Updates to Sodium 0.8"); sable#1239 (closed): Iris 1.8.12-release + Sodium 0.8 = crash, "update to beta version of Iris". DH support is native to the whole NeoForge 1.8 line (since 1.8.0-beta.1: "Support for Distant Horizons 2.2"); our DH 3.1.2-b only breaks Iris ≤ 1.7.4. `pin = true` |
| ✅ | Complementary Reimagined **r5.8.1** (`yCCduG44`) | the mainstream default: cleanest Create issue record of all candidates (everything closed), best DH support in class (r5.8: DH gets "shadows and proper water reflections"). License §1.2 permits modpack inclusion via Modrinth systems; visible-credit clause only triggers if *enabled by default* — ours isn't |
| ✅ | Super Duper Vanilla **1.3.8** (`KB0sOLSc`) | the potato option: stylized-vanilla, cheap; DH support "completed" in 1.3.8 (DH shadows deliberately removed by the author). Open #52: contraption shading quirk (cosmetic). ⭐ generic `superDuperVanilla.zip` filename is identical across ALL its versions |
| ✅ | Photon **v1.3b** (`gUv7fBPN`) | the high-end option: first-party DH + semi-realistic pipeline. Open #300: invisible fluids with Create (known, cosmetic-ish); friendliest license (explicit modpack-redistribution grant) |
| ❌ | Bliss 2.1.2 | DH-aware and atmospheric, but TWO open June-2026 issues directly against this pack: #637 "Rendering issues with Create mod" + #635 "…with glass physicalized by **Create Aeronautics**" — re-check ~monthly |
| ❌ | Complementary Unbound | sibling redundancy (same codebase/changelog as Reimagined; Reimagined's vanilla-true look fits the pack better) |
| ❌ | Shrimple / Rethinking Voxels / Soft Voxels Lite | dormant beta (1.5 y) / DH only on a dev branch, release is beta / no 1.21.1 build exists |
| ⛔ | **Iris & Oculus Flywheel Compat** + **Colorwheel** | compat addons on the never-add list now: both predate the Sodium-0.8/Sable-2.x stack; Iris maintainer calls the approach "brute force… almost always breaks on a Create or Iris update"; Create maintainer traces black/invisible-cog reports to it ("I just recommend not using shaders with Create"); Sable dev blames it for a crash on the new stack (sable#1078). When players ask why hulls are flat-shaded, the answer is "upstream, wait" — NOT these |

**How contraptions actually render under shaders** (bytecode-verified in Create 6.0.10's
embedded Flywheel 1.0.6): both accelerated Flywheel backends report `unsupported` while a
shaderpack is active → automatic fallback to vanilla block-entity rendering. Correct visuals,
no invisible cogs (those reports trace to the ⛔ addons), but kinetic-dense scenes lose
Flywheel's FPS gains — expect drops near big factories with shaders on. Toggling shaders off
re-picks the accelerated backend live. Native Flywheel-under-shaders is deferred upstream to
Iris's "Aperture" rewrite (Flywheel#252).

**Known cosmetic issues on physics ships** (all open upstream at our exact versions, June
2026; Aeronautics' Modrinth page officially lists "visual issues when used with Iris Shaders"):
ship hulls lose directional face shading (Simulated#1251), very large ships can ghost
(sable#1130), filled balloons cast a wrong shadow blob under Complementary — player fix:
disable the shaderpack's realtime shadows (Simulated#1228), Ponder scenes glitch under
Complementary (Simulated#1270). Nothing crashes; nothing touches world state.

**DH pairing notes**: shaders render onto the streamed LODs only with DH-aware packs (all
three curated ones are). If a player reports broken sky over LODs: DH Transparency =
"Complete", render quality ≥ Medium. The old DH↔Iris version matrix is gone — current rule is
Iris ≥ 1.7 (NeoForge: any 1.8.x) + shaderpack with DH support.

**Coupling / update rule (the render quad)**: Sable's Sodium floor + Sodium↔Iris channel
pairing means **sodium and iris move together, and only compatibly with sable** — all
`pin = true`; a future Sable bump re-checks its Sodium range first. ⭐ **Watch item: leave
beta-channel** the moment CaffeineMC cuts a Sodium 0.8.x *release* for 1.21.1 + IrisShaders
its paired Iris release (check alongside the ~monthly sweep; also re-check sable#1251/#1130/
#1228, Photon#300, SDV#52 then).

**Traps recorded**: shader mods stay `side=client` FOREVER (a `both` optional would be
force-enabled on the headless server); never add `-g` to the friends' Prism hook (headless CLI
force-enables every client optional and would reset opt-outs); the optional dialog's **Cancel
aborts the launch** (players click OK); a player's hand-dropped shaderpack is never touched
unless it collides with a pack-managed filename.

## Assembly order (the plan of record)

1. Baseline: Create + Sable + Aeronautics alone on the dedicated server → physics verified.
2. Large tier + worldgen → **then** world creation.
3. Utility tier (safe to add post-creation).
4. Create addons, one at a time (Slice & Dice, then Diesel Generators), physics re-verified after each.
5. Performance tier last (so a regression is attributable).
6. **Post-launch additions (2026-07-05 →)**: non-kinetic QOL batched in one PR (pack 0.9.0:
   IPN+libIPN, Sophisticated Storage + Create Integration + Core/Backpacks lockstep, Storage
   Drawers); server-side Distant Horizons as its own ops-touching PR (0.10.0); then the full
   approved toolbelt in **TWO batches** (Daniel 2026-07-05 — grouped merges so live testing =
   two sessions, not eight): **content batch, pack 0.11.0** (CEI + Dragons Plus, Central
   Kitchen, Create: Food, Bells & Whistles, Occultism + libs, Iron's Spells + libs — zero
   kinetics surface) → test session 1 (boot/mspt/recipes/books), then **kinetics batch, pack
   0.12.0** (Create Jetpack, Connected, Big Cannons + RPL) → test session 2 (the physics
   shakedown). One-at-a-time remains the rule for future kinetics-heavy adds.
7. **Shaders tier (pack 0.13.0)**: pure client-side opt-in (default=false optionals) — needs no
   server test session at all; the first player who ticks the boxes IS the test, and their K
   key is the rollback.
