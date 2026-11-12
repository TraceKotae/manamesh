# Setup-key values for wiring into each host's NetBird agent. Sensitive; surfaced
# via `tofu output -raw setup_key_<host>`. Interim per ADR-0009 — these move into
# sops in Phase 3 (the host reads NB_SETUP_KEY from a sops secret, not from here).
#
# "Read on the applier" below means: on the box that applies this root — forgebee since
# 2026-11-11 (README, «The applier») — `ssh daniel@forgebee sudo manamesh-tofu output -raw
# setup_key_<name>`, REDIRECTED into a scratchpad file and never printed. The state these
# values live in is one line holding every key: it is read by field, never by line.
output "setup_key_msa2" {
  value     = netbird_setup_key.msa2.key
  sensitive = true
}
output "setup_key_nas" {
  value     = netbird_setup_key.nas.key
  sensitive = true
}
output "setup_key_kopia" {
  value     = netbird_setup_key.kopia.key
  sensitive = true
}
# nixci — the dedicated CI host (ADR-0057 in prep). Read on the applier (`sudo manamesh-tofu
# output -raw setup_key_nixci`) after the identity applies, then into the nixci repo's
# secrets/nixci.yaml (sops) — the box self-updates it onto disk.
output "setup_key_nixci" {
  value     = netbird_setup_key.nixci.key
  sensitive = true
}
# wallpi — the Pi-5 wall-display host (ADR-0062). Read on the applier (`sudo manamesh-tofu
# output -raw setup_key_wallpi`) after the identity applies, then into the wallpi
# repo's secrets/wallpi.yaml (sops) — the box self-updates it onto disk.
output "setup_key_wallpi" {
  value     = netbird_setup_key.wallpi.key
  sensitive = true
}
# buildpi — the native aarch64 builder Pi (ADR-0077). Read on the applier
# (`ssh daniel@forgebee sudo manamesh-tofu output -raw setup_key_buildpi`) after the key
# applies, then into the buildpi repo's secrets/buildpi.yaml (sops) — consumed once at
# the ex-githubpi hardware's fresh enrollment as peer `buildpi`.
output "setup_key_buildpi" {
  value     = netbird_setup_key.buildpi.key
  sensitive = true
}
# probepi — the printers' Pi 3 on VLAN 31 (ADR-0093). Read on the applier
# (`ssh daniel@forgebee sudo manamesh-tofu output -raw setup_key_probepi`, redirected into a
# scratchpad file, never printed) after the key applies, then into the probepi repo's
# secrets/probepi.yaml (sops) — consumed once at its first boot as peer `probepi`.
output "setup_key_probepi" {
  value     = netbird_setup_key.probepi.key
  sensitive = true
}

# route36pi — the Pi 3 on VLAN 36 ([[pi-consolidation]]). Read on the applier
# (`ssh daniel@forgebee sudo manamesh-tofu output -raw setup_key_route36pi`, redirected into a
# scratchpad file, never printed) after the key applies, then into the route36pi repo's
# secrets/route36pi.yaml (sops) — consumed once at its first boot as peer `route36pi`.
output "setup_key_route36pi" {
  value     = netbird_setup_key.route36pi.key
  sensitive = true
}

# forgebee and wallbee — the two Beelinks ([[beelinks-on-mesh]]). Read on the applier
# (`ssh daniel@forgebee sudo manamesh-tofu output -raw setup_key_<box>`, redirected into a
# scratchpad file, never printed) after the keys apply, then into each box repo's
# secrets/<box>.yaml (sops) — consumed once at its first boot as peer `<box>`.
output "setup_key_forgebee" {
  value     = netbird_setup_key.forgebee.key
  sensitive = true
}
output "setup_key_wallbee" {
  value     = netbird_setup_key.wallbee.key
  sensitive = true
}

output "setup_key_admin_nixmain" {
  value     = netbird_setup_key.admin_nixmain.key
  sensitive = true
}
# watchpi (ADR-0076) — read on the applier (`sudo manamesh-tofu output -raw
# setup_key_watchpi`) after the key applies; consumed once at the Pi 3's enrollment.
output "setup_key_watchpi" {
  value     = netbird_setup_key.watchpi.key
  sensitive = true
}

output "setup_key_hello" {
  value     = netbird_setup_key.hello.key
  sensitive = true
}

output "setup_key_meshcanary" {
  value     = netbird_setup_key.meshcanary.key
  sensitive = true
}

output "setup_key_gitlab" {
  value     = netbird_setup_key.gitlab.key
  sensitive = true
}

output "setup_key_gitlab_runner" {
  value     = netbird_setup_key.gitlab_runner.key
  sensitive = true
}

output "setup_key_nextcloud" {
  value     = netbird_setup_key.nextcloud.key
  sensitive = true
}

output "setup_key_whisper" {
  value     = netbird_setup_key.whisper.key
  sensitive = true
}

output "setup_key_craig" {
  value     = netbird_setup_key.craig.key
  sensitive = true
}

output "setup_key_claude" {
  value     = netbird_setup_key.claude.key
  sensitive = true
}

# claude-usage — Read on the applier (`sudo manamesh-tofu output -raw setup_key_claude_usage`) after the
# identity applies. Was placed into app/claude-usage/secrets.yaml for the pod deploy; since the
# 2026-08-26 lane-1 migration the peer identity lives in the container's state dir and the key is
# spent — only a fresh enrollment reads this output again (netbird/setup-keys.tf).
output "setup_key_claude_usage" {
  value     = netbird_setup_key.claude_usage.key
  sensitive = true
}

# exit — the Mullvad exit-node pod (ADR-0037). Read on the applier (`sudo manamesh-tofu output -raw
# setup_key_exit`) after the identity applies, then placed into app/exit/secrets.yaml (sops) for the
# pod deploy.
output "setup_key_exit" {
  value     = netbird_setup_key.exit.key
  sensitive = true
}

# kestra — workflow orchestration (ADR-0041; replaces n8n). Read on the applier (`sudo manamesh-tofu output -raw
# setup_key_kestra`) after the identity applies, then placed into app/kestra/secrets.yaml (sops) for the
# pod deploy.
output "setup_key_kestra" {
  value     = netbird_setup_key.kestra.key
  sensitive = true
}

output "setup_key_dndlog" {
  value     = netbird_setup_key.dndlog.key
  sensitive = true
}

output "setup_key_vault" {
  value     = netbird_setup_key.vault.key
  sensitive = true
}

output "setup_key_livekit" {
  value     = netbird_setup_key.livekit.key
  sensitive = true
}

output "setup_key_matrix" {
  value     = netbird_setup_key.matrix.key
  sensitive = true
}
output "setup_key_obsidianai" {
  value     = netbird_setup_key.obsidianai.key
  sensitive = true
}

# The shared single-identity key (ADR-0052 amendment) — replaced the two per-world keys.
output "setup_key_foundryvtt" {
  value     = netbird_setup_key.foundryvtt.key
  sensitive = true
}

output "setup_key_robin_mainpc" {
  value     = netbird_setup_key.robin_mainpc.key
  sensitive = true
}
output "setup_key_robin_ipad" {
  value     = netbird_setup_key.robin_ipad.key
  sensitive = true
}
output "setup_key_robin_pixel6" {
  value     = netbird_setup_key.robin_pixel6.key
  sensitive = true
}
output "setup_key_daniel_pixel6" {
  value     = netbird_setup_key.daniel_pixel6.key
  sensitive = true
}

output "setup_key_kira_mainpc" {
  value     = netbird_setup_key.kira_mainpc.key
  sensitive = true
}

# sven — the third friend (2026-07-03, the minecraft audience). Read on the applier
# (`sudo manamesh-tofu output -raw setup_key_sven_mainpc`), handed over out-of-band.
output "setup_key_sven_mainpc" {
  value     = netbird_setup_key.sven_mainpc.key
  sensitive = true
}

# mum — the fourth friend (2026-07-11, the Nextcloud audience). Read on the applier
# (`sudo manamesh-tofu output -raw setup_key_mum_<phone|megbook>`), handed over out-of-band.
output "setup_key_mum_phone" {
  value     = netbird_setup_key.mum_phone.key
  sensitive = true
}
output "setup_key_mum_megbook" {
  value     = netbird_setup_key.mum_megbook.key
  sensitive = true
}

output "setup_key_me_winmain" {
  value     = netbird_setup_key.me_winmain.key
  sensitive = true
}

output "setup_key_me_nixsurfer" {
  value     = netbird_setup_key.me_nixsurfer.key
  sensitive = true
}

# milo — the fifth friend (2026-09-12, the D&D table audience). Read on the applier
# (`sudo manamesh-tofu output -raw setup_key_milo_laptop`), handed over out-of-band.
output "setup_key_milo_laptop" {
  value     = netbird_setup_key.milo_laptop.key
  sensitive = true
}

# jonas — the sixth friend (2026-10-25, the D&D sites audience). Read on the applier
# (`sudo manamesh-tofu output -raw setup_key_jonas_mainpc`), handed over out-of-band.
output "setup_key_jonas_mainpc" {
  value     = netbird_setup_key.jonas_mainpc.key
  sensitive = true
}

# ntfy — Phase 9 (ADR-0033). Read on the applier (`sudo manamesh-tofu output -raw setup_key_ntfy`)
# after the identity applies, then placed into app/ntfy/secrets.yaml (sops) for the pod deploy.
output "setup_key_ntfy" {
  value     = netbird_setup_key.ntfy.key
  sensitive = true
}

# status — Phase 9 (ADR-0033, Increment 4). Read on the applier (`sudo manamesh-tofu output -raw
# setup_key_status`) after the identity applies, then into app/status/secrets.yaml (sops).
output "setup_key_status" {
  value     = netbird_setup_key.status.key
  sensitive = true
}

# vaultwarden — the password manager. Read on the applier (`sudo manamesh-tofu output -raw
# setup_key_vaultwarden`) after the identity applies, then into app/vaultwarden/secrets.yaml (sops).
output "setup_key_vaultwarden" {
  value     = netbird_setup_key.vaultwarden.key
  sensitive = true
}

# jellyfin — the media server. Read on the applier (`sudo manamesh-tofu output -raw setup_key_jellyfin`)
# after the identity applies, then into app/jellyfin/secrets.yaml (sops).
output "setup_key_jellyfin" {
  value     = netbird_setup_key.jellyfin.key
  sensitive = true
}

# ytqueue — the YouTube download portal (ADR-0042). Read on the applier (`sudo manamesh-tofu output -raw
# setup_key_ytqueue`) after the identity applies, then into app/ytqueue/secrets.yaml (sops).
output "setup_key_ytqueue" {
  value     = netbird_setup_key.ytqueue.key
  sensitive = true
}

# tts — the text-to-speech job portal (ADR-0043). Read on the applier (`sudo manamesh-tofu output -raw
# setup_key_tts`) after the identity applies, then into app/tts/secrets.yaml (sops).
output "setup_key_tts" {
  value     = netbird_setup_key.tts.key
  sensitive = true
}

# games — the games dashboard (ADR-0045). Revoked and never used (setup-keys.tf): a re-mint is read
# on the applier (`sudo manamesh-tofu output -raw setup_key_games`).
output "setup_key_games" {
  value     = netbird_setup_key.games.key
  sensitive = true
}

# factorio — the Factorio server (ADR-0045). Read on the applier (`sudo manamesh-tofu output -raw
# setup_key_factorio`) after the identity applies, then into app/factorio/secrets.yaml (sops).
output "setup_key_factorio" {
  value     = netbird_setup_key.factorio.key
  sensitive = true
}

# minecraft — the Minecraft server (ADR-0045 cycle 2). Read on the applier (`sudo manamesh-tofu output
# -raw setup_key_minecraft`) after the identity applies, then into app/minecraft/secrets.yaml (sops).
output "setup_key_minecraft" {
  value     = netbird_setup_key.minecraft.key
  sensitive = true
}

# hub — the wall/desk dashboard pod (ADR-0062 context). Read on the applier (`sudo manamesh-tofu
# output -raw setup_key_hub`) after the identity applies, then into app/hub/secrets.yaml (sops).
output "setup_key_hub" {
  value     = netbird_setup_key.hub.key
  sensitive = true
}

# forge — the architecture-forge pod, on forgebee since 2026-11-09 (ADR-0070). Read on the applier
# (`sudo manamesh-tofu output -raw setup_key_forge`) after the identity applies, then into the forge
# box's repo (forgebee's secrets/forge.yaml, sops) for the pod deploy — never a manamesh sops file.
output "setup_key_forge" {
  value     = netbird_setup_key.forge.key
  sensitive = true
}

# manyfold — the 3D-model library ([[manyfold-library]]). Read on the applier (`sudo manamesh-tofu
# output -raw setup_key_manyfold`) after the identity applies, then into app/manyfold/secrets.yaml
# (sops).
output "setup_key_manyfold" {
  value     = netbird_setup_key.manyfold.key
  sensitive = true
}

# imagegen — ComfyUI on the card ([[imagegen-pod]]). Read on the applier (`sudo manamesh-tofu output
# -raw setup_key_imagegen`) after the identity applies, then into app/imagegen/secrets.yaml (sops).
output "setup_key_imagegen" {
  value     = netbird_setup_key.imagegen.key
  sensitive = true
}

# authentik — the sign-in service ([[authentik-setup]]). Read on the applier (`sudo manamesh-tofu output
# -raw setup_key_authentik`) after the identity applies, then into app/authentik/secrets.yaml (sops).
output "setup_key_authentik" {
  value     = netbird_setup_key.authentik.key
  sensitive = true
}

# silverbullet — Markdown pages written together ([[silverbullet-setup]]). Read on the applier (`sudo
# manamesh-tofu output -raw setup_key_silverbullet`) after the identity applies, then into
# app/silverbullet/secrets.yaml (sops).
output "setup_key_silverbullet" {
  value     = netbird_setup_key.silverbullet.key
  sensitive = true
}

# silverbullet-sync — the worker that keeps a vault repo and its SilverBullet twin equal
# ([[silverbullet-sync]]). Read on the applier (`sudo manamesh-tofu output -raw setup_key_silverbullet_sync`)
# after the identity applies, then into app/silverbullet-sync/secrets.yaml (sops).
output "setup_key_silverbullet_sync" {
  value     = netbird_setup_key.silverbullet_sync.key
  sensitive = true
}

# gatus-trial — TEMPORARY, the second Gatus on wallbee ([[watchtower-on-beelink]]). Read on the applier
# (`sudo manamesh-tofu output -raw setup_key_gatus_trial`, redirected into a file) after the identity
# applies, then into wallbee's repo (secrets/gatus-trial.yaml, sops) — never a manamesh sops file.
output "setup_key_gatus_trial" {
  value     = netbird_setup_key.gatus_trial.key
  sensitive = true
}
