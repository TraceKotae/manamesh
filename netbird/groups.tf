# Groups (ADR-0013). Referenced by ID from setup keys (auto_groups) and policies
# (sources/destinations). Membership is seeded by setup keys at peer registration —
# EXCEPT capability groups with an explicit `peers` list (e.g. acc_gitlab), whose members
# are managed declaratively below (auto_groups can't reach an already-enrolled peer).

# --- Identity groups: what a peer IS (exactly one per peer) ---
resource "netbird_group" "host_msa2" { name = "host_msa2" }
resource "netbird_group" "host_nas" { name = "host_nas" }
resource "netbird_group" "host_kopia" { name = "host_kopia" }
resource "netbird_group" "hosts" { name = "hosts" } # aggregate; every host_* also joins it

resource "netbird_group" "frd_me_nixmain" { name = "frd_me_nixmain" } # admin workstation identity
resource "netbird_group" "frd_me_rpi5" { name = "frd_me_rpi5" }       # Pi control node (terraform runner; NOT admin — off the deploy/host-SSH path)
resource "netbird_group" "frd_me_reaper" { name = "frd_me_reaper" }   # reaper Pi — break-glass kill switch (ADR-0026); control-class like rpi5, NOT admin

# Friend machines (ADR-0013): one identity group per HUMAN DEVICE — the unit of
# per-machine revocation. Identity ONLY, never a policy source: capability is granted by
# appending the enrolled peer to acc_<svc>.peers (new-user-onboarding.md, PR-2), so these
# stay attribute-less (no `peers`) and never fight their key's seed on reconcile.
# First friend: Robin, three devices (2026-06-11), Nextcloud audience.
resource "netbird_group" "frd_robin_mainpc" { name = "frd_robin_mainpc" } # Robin's Windows PC
resource "netbird_group" "frd_robin_ipad" { name = "frd_robin_ipad" }     # Robin's iPad
resource "netbird_group" "frd_robin_pixel6" { name = "frd_robin_pixel6" } # Robin's Pixel 6 (Android)
# Daniel's Pixel 6 (2026-06-12) — same model as Robin's: the controlled twin for the
# oriole Android-DNS investigation, and his personal mobile access after. NOTE: Pixel 6s
# enroll as the board codename "oriole" — the peer is RENAMED to daniel-pixel6 right at
# enrollment (runtime act) so the by-name peer lookups stay unique.
resource "netbird_group" "frd_me_pixel6" { name = "frd_me_pixel6" }

# --- Capability groups: what a peer MAY REACH (policy sources; suffix = target) ---
resource "netbird_group" "srv_acc_nas_nfs" { name = "srv_acc_nas_nfs" } # -> host_nas:2049
resource "netbird_group" "srv_acc_kopia" { name = "srv_acc_kopia" }     # -> host_kopia:51515
resource "netbird_group" "admin" { name = "admin" }                     # -> hosts:22
# srv_acc_hosts_ssh -> hosts:22 (ADR-0026) — the reaper's ONLY capability; machine-class
# SSH whose real privilege is bounded on the hosts (forced command = poweroff,
# modules/reaper-target.nix). NO `peers` attribute on purpose: membership is seeded
# solely by the reaper key's auto_groups at enrollment, and an attribute-less group
# never fights the seed on reconcile (the srv_acc_whisper lesson). If `peers` is ever
# added here, the reaper must be in the list or the next tick strips it.
resource "netbird_group" "srv_acc_hosts_ssh" { name = "srv_acc_hosts_ssh" }
# acc_gitlab -> scar_gitlab:443 (GitLab web/API/registry). DECLARATIVE membership (the
# Phase-5.2 decision the policies/dns comments deferred): already-enrolled peers join here,
# since auto_groups only seed at enrollment. `peers` is optional+computed in provider 0.0.9,
# so this manages ONLY acc_gitlab; setup-key-seeded groups (which omit `peers`) are untouched.
data "netbird_peer" "nixmain" { name = "nixmain" }
resource "netbird_group" "acc_gitlab" {
  name  = "acc_gitlab"
  peers = [data.netbird_peer.nixmain.id] # regular GitLab access; append dev peers here
}

# acc_nextcloud -> scar_nextcloud:443 (Phase 6). GENERAL/web access: the Nextcloud web UI, sync
# clients, and WebDAV/CalDAV/CardDAV. The Nextcloud *application admin* user logs in here too — that
# is an app role, NOT box admin; box/infra admin stays on the separate admin -> hosts:22 grant
# (ADR-0013), never conflated. Declarative membership like acc_gitlab (auto_groups can't retag the
# already-enrolled nixmain); append friend peers here as they land.
#
# Robin's peers (first friend, PR-2 of new-user-onboarding.md, 2026-06-11) — looked up by
# the names the devices enrolled under (peer name = device hostname: "oriole" is the
# Pixel 6's Android codename). By-name lookups must stay UNIQUE on the mesh: if a second
# "iPad" ever enrolls, rename one (runtime act) and update the lookup. All three passed
# the acc_baseline floors at enrollment (iPadOS 26.5/NB 0.70.4, Android 16/0.71.0,
# Win11/0.72.3).
data "netbird_peer" "robin_ipad" { name = "iPad" }
data "netbird_peer" "robin_pixel6" { name = "oriole" }
data "netbird_peer" "robin_mainpc" { name = "RobinsPC" }
# Daniel's Pixel 6 — renamed from its second-"oriole" enrollment name at registration
# (2026-06-12, the codename-collision protocol in the frd_me_pixel6 comment above).
data "netbird_peer" "daniel_pixel6" { name = "daniel-pixel6" }

resource "netbird_group" "acc_nextcloud" {
  name = "acc_nextcloud"
  peers = [
    data.netbird_peer.nixmain.id,
    data.netbird_peer.robin_ipad.id,
    data.netbird_peer.robin_pixel6.id,
    data.netbird_peer.robin_mainpc.id,
    data.netbird_peer.daniel_pixel6.id, # the oriole-DNS-debug twin + Daniel's mobile NC access
  ]
}

# srv_acc_gitlab -> scar_gitlab:443 (Phase 7 / ADR-0025) — SERVER-only GitLab reach for hosts that
# consume the build pipeline's outputs. msa2 needs it twice over: `docker pull` of custom images
# from registry.manamesh.org at pod-deploy time, and the gitlab-mirror unit's `git push` of the
# monorepo to gitlab.manamesh.org (one sidecar peer serves both names by SNI, so ONE grant covers
# both). Declarative membership (msa2 enrolled long ago; auto_groups can't retag it) via the
# data source declared in dns.tf. Humans stay on acc_gitlab — never conflated (ADR-0013).
resource "netbird_group" "srv_acc_gitlab" {
  name  = "srv_acc_gitlab"
  peers = [data.netbird_peer.msa2.id]
}

# srv_acc_whisper -> scar_whisper:8000 (Phase 7) — SERVER-only access to the whisper
# transcription API (S2S: no nginx/DNS/TLS — WireGuard is the encryption, this policy the
# boundary). Membership is DECLARATIVE: a `peers`-managed group fully owns its member
# list, so a worker's auto_groups seed (which lands in the same list at enrollment) must
# be codified here or a reconcile tick may see it as drift and strip it. The setup key
# keeps srv_acc_whisper in auto_groups anyway: on a DR re-enrollment the seed restores
# access instantly and the by-NAME data lookup self-heals the new peer id next tick.
# nixmain (the Phase-7 gate tester / debug path) was removed at gate close — consumers
# only.
data "netbird_peer" "dnd_worker" { name = "dnd-worker" }
resource "netbird_group" "srv_acc_whisper" {
  name  = "srv_acc_whisper"
  peers = [data.netbird_peer.dnd_worker.id]
}

# acc_craig -> scar_craig:443 (Phase 8) — GENERAL Craig access: the dashboard (Discord-OAuth
# login), the bot's DM download links (/rec/<id>?key=...) and manual cook/downloads. Mesh-only is
# the FEATURE (Daniel, 2026-06-11): the bot records on any Discord guild (pure egress), but only
# mesh members fetch recordings. Declarative membership like acc_nextcloud (auto_groups can't
# retag the already-enrolled nixmain); append friend peers as they land. Box/infra admin stays on
# admin -> hosts:22, never conflated (ADR-0013).
resource "netbird_group" "acc_craig" {
  name  = "acc_craig"
  peers = [data.netbird_peer.nixmain.id]
}

# acc_dndlog -> scar_dndlog:443 (Phase 8 item 2, P4) — the PLAYER-facing campaign sites:
# dndlog.manamesh.org serves the avernus + pirates Quartz vaults (session notes, shared
# world wiki) path-routed under one name. Daniel-only at birth; PLAYERS join here as they
# onboard — one reviewed peer-append per person (the acc_nextcloud/Robin pattern, ADR-0002
# approval-as-code). Deliberately DISJOINT from acc_vault below: a dndlog member never
# implicitly sees the private vault.
resource "netbird_group" "acc_dndlog" {
  name  = "acc_dndlog"
  peers = [data.netbird_peer.nixmain.id]
}

# acc_vault -> scar_vault:443 (Phase 8 item 2, P4) — Daniel's PRIVATE vault site:
# vault.manamesh.org serves avernus-dm-vault (DM prep, session analyses, table dynamics)
# and the meeting-minutes summaries. This group stays Daniel's devices ONLY — never
# players (the analyses discuss the table); the P4 gate proves an out-group peer
# connect-fails.
resource "netbird_group" "acc_vault" {
  name  = "acc_vault"
  peers = [data.netbird_peer.nixmain.id]
}

# --- Service sidecar identities (scar_<svc>): one per pod, the policy DESTINATION ---
resource "netbird_group" "scar_hello" { name = "scar_hello" }                 # hello canary sidecar (minimal-pod reference + mesh/TLS heartbeat)
resource "netbird_group" "scar_gitlab" { name = "scar_gitlab" }               # GitLab omnibus pod (bundled nginx serves web + registry on :443)
resource "netbird_group" "scar_gitlab_runner" { name = "scar_gitlab_runner" } # GitLab CI runner pod (image-build only, ADR-0017/0020); source-only -> scar_gitlab:443
resource "netbird_group" "scar_nextcloud" { name = "scar_nextcloud" }         # Nextcloud pod sidecar (Phase 6) — nginx terminates the wildcard on :443; first loop-deployed service
resource "netbird_group" "scar_whisper" { name = "scar_whisper" }             # whisper transcription pod (Phase 7) — S2S on :8000, first pipeline-built image
resource "netbird_group" "scar_dnd_worker" { name = "scar_dnd_worker" }       # D&D transcription worker pod (Phase 7) — SOURCE-ONLY whisper consumer (gitlab-runner precedent); no inbound policy
resource "netbird_group" "scar_craig" { name = "scar_craig" }                 # Craig pod (Phase 8) — nginx terminates the wildcard on :443 (H2S); Discord egress + exporter stay pod-internal
resource "netbird_group" "scar_claude" { name = "scar_claude" }               # Claude AI-service pod (Phase 8 item 2) — IDENTITY-ONLY, no inbound mesh policy: its consumers are sidecar-less CI jobs on the local manamesh-ci docker network (the #22 trick); a srv_acc_claude policy gets added when a real MESH consumer exists. Anthropic API traffic is plain egress.
resource "netbird_group" "scar_dndlog" { name = "scar_dndlog" }               # dndlog pod (Phase 8 item 2, P4) — nginx terminates the wildcard on :443, serves /var/lib/sites/dndlog RO (player-facing campaign Quartz sites + landing)
resource "netbird_group" "scar_vault" { name = "scar_vault" }                 # vault pod (Phase 8 item 2, P4) — nginx terminates the wildcard on :443, serves /var/lib/sites/vault RO (Daniel-private: dm-vault + meetings)
