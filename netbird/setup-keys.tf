# Per-peer setup keys (ADR-0013). ONE-OFF: each key registers exactly one peer and
# is then spent — least blast radius if a key ever leaks, and tamper-evident (a
# failed enrollment means someone else used it). NetBird's recommended pattern for a
# fixed set of named machines.
#
# Trade-off (accepted): a disaster-recovery reinstall (NetBird state wiped) must
# re-mint the key — `tofu taint netbird_setup_key.<h> && tofu apply`, refresh the sops
# secret, redeploy. Rare for persistent servers, and normal rebuilds/reboots do NOT
# re-enroll (identity persists in /var/lib/netbird), so a living host never needs the
# key again.
#
# auto_groups seed at registration and are NOT retroactive — change tier by re-keying.
# Each key's `key` value is exported (sensitively) for the host config / sops.

locals {
  key_expiry = 365 * 24 * 3600 # 1 year; bounds only the UNUSED window (spent at first use)
}

resource "netbird_setup_key" "msa2" {
  name           = "host-msa2"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.host_msa2.id,
    netbird_group.hosts.id,
    netbird_group.srv_acc_nas_nfs.id, # mounts nas NFS
    netbird_group.srv_acc_kopia.id,   # drives backups -> kopia
  ]
}

resource "netbird_setup_key" "nas" {
  name           = "host-nas"
  type           = "one-off"
  ephemeral      = false
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.host_nas.id,
    netbird_group.hosts.id,
    netbird_group.srv_acc_kopia.id, # nas-resident kopia client -> kopia (Nextcloud bulk)
  ]
}

resource "netbird_setup_key" "kopia" {
  name           = "host-kopia"
  type           = "one-off"
  ephemeral      = false
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.host_kopia.id,
    netbird_group.hosts.id,
  ]
}

# nixci — the dedicated CI host (Beelink Mini S; standalone repo manamesh/nixci on
# msa2's GitLab since 2026-08-08 — ADR-0070 §4, the forge-nixci-repo move; the nixsurfer
# pattern gone headless). Runs both GitLab architecture gate runners (ADR-0070 §5);
# it ran ALL manamesh GitHub Actions until the exit (ADR-0057, superseding the msa2
# ADR-0024 fast-lane — those runners retired 2026-08-10, nixci-github-runner-retire).
# Host-class peer: host_nixci + hosts — inherits admin -> hosts:22 and the
# hosts -> watchpi:8080 Gatus-push route with zero policy changes. srv_acc_* grew with the
# estate lanes: nixcache (2026-07-31), gitlab + forge (forge-runners, 2026-08-08) — the
# GitLab gate runners and the box's own self-update ride the mesh to gitlab/forge on :443.
# Source-of-truth for the key value -> the NIXCI repo's
# secrets/nixci.yaml (sops key `netbird-setup-key`), not a manamesh sops file.
resource "netbird_setup_key" "nixci" {
  name           = "host-nixci"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.host_nixci.id,
    netbird_group.hosts.id,
  ]
}

# wallpi — the Pi-5 wall-display host (standalone repo TraceKotae/wallpi; the nixci
# pattern on aarch64, ADR-0062). Host-class peer: host_wallpi + hosts — inherits
# admin -> hosts:22, the mesh DNS zone and the hosts -> watchpi:8080 Gatus-push route
# with zero policy changes; deliberately NO srv_acc_* (the dashboard reads vhosts
# over their own acc_* policies, granted in the kiosk phase). Source-of-truth for
# the key value -> the WALLPI repo's secrets/wallpi.yaml (sops key
# `netbird-setup-key`), not a manamesh sops file.
resource "netbird_setup_key" "wallpi" {
  name           = "host-wallpi"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.host_wallpi.id,
    netbird_group.hosts.id,
  ]
}

# forgepi — the Pi-5 architecture-forge host (standalone repo manamesh/forgepi on msa2's
# GitLab, never on the box itself; ADR-0070 §4). Host-class peer: host_forgepi + hosts —
# inherits admin -> hosts:22, the mesh DNS zone and the hosts -> watchpi:8080 Gatus-push
# route with zero policy changes. PLUS srv_acc_kopia (the nas shape): the box joins the
# orchestrated backup window (ADR-0070 §10), and auto_groups are not retroactive — the
# tier must ride the key at mint time. Deliberately NOT srv_acc_gitlab: that group is
# peers-MANAGED, so self-update's reach to scar_gitlab:443 lands as a post-enrollment
# peers append (the srv_acc_whisper lesson), never an auto_groups seed. Source-of-truth
# for the key value -> the FORGEPI repo's secrets/forgepi.yaml (sops key
# `netbird-setup-key`), not a manamesh sops file.
resource "netbird_setup_key" "forgepi" {
  name           = "host-forgepi"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.host_forgepi.id,
    netbird_group.hosts.id,
    netbird_group.srv_acc_kopia.id, # forgepi-resident kopia client -> kopia (GitLab data; ADR-0070 §10)
  ]
}

# buildpi — the Pi-5 native aarch64 builder on the ex-githubpi hardware (standalone repo
# architecture/buildpi on the forge; ADR-0077). Host-class peer: host_buildpi + hosts —
# inherits admin -> hosts:22, the mesh DNS zone and the hosts -> watchpi:8080 Gatus-push
# route with zero policy changes. srv_acc_nixcache and srv_acc_forge are BOTH
# peers-MANAGED (the srv_acc_whisper lesson: auto_groups can't retag enrolled peers, and
# those two accrete members post-enrollment by data-source lookup) — the memberships land
# in the follow-up MR once the peer exists. Source-of-truth for the key value -> the
# BUILDPI repo's secrets/buildpi.yaml (sops key `netbird-setup-key`), not a manamesh
# sops file.
resource "netbird_setup_key" "buildpi" {
  name           = "host-buildpi"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.host_buildpi.id,
    netbird_group.hosts.id,
  ]
}

# probepi — the Pi 3 on the smart-home Wi-Fi (VLAN 31), the printers' peer (standalone repo
# architecture/probepi on the forge; ADR-0093). Host-class like buildpi: host_probepi + hosts
# brings admin -> hosts:22, the mesh DNS zone and hosts -> watchpi:8080
# with zero policy changes — and as a SOURCE `hosts` reaches nothing else. srv_acc_forge,
# srv_acc_nixcache and srv_acc_pibuilder are peers-MANAGED, so those memberships land in the
# follow-up MR once the peer exists. The key value's home is the PROBEPI repo's
# secrets/probepi.yaml (sops key `netbird-setup-key`), not a manamesh sops file.
resource "netbird_setup_key" "probepi" {
  name           = "host-probepi"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.host_probepi.id,
    netbird_group.hosts.id,
  ]
}

# route36pi — the Pi 3 on the house Wi-Fi (VLAN 36), the reaper's old board, which takes over
# the route to the power plugs from buildpi ([[pi-consolidation]], [[plugs-on-pi3]]; standalone
# repo architecture/route36pi on the forge). Host-class like probepi: host_route36pi + hosts
# brings admin -> hosts:22, the mesh DNS zone and hosts -> watchpi:8080 with zero policy
# changes. srv_acc_forge and srv_acc_nixcache are peers-MANAGED, so those memberships land in
# the follow-up MR once the peer exists. The key value's home is the ROUTE36PI repo's
# secrets/route36pi.yaml (sops key `netbird-setup-key`), not a manamesh sops file.
resource "netbird_setup_key" "route36pi" {
  name           = "host-route36pi"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.host_route36pi.id,
    netbird_group.hosts.id,
  ]
}

# forgebee and wallbee — the two Beelink MINI-S13s ([[beelinks-on-mesh]]): forgebee takes the
# forge over from forgepi ([[forge-on-beelink]]; its repo manamesh/forgebee on msa2's GitLab,
# ADR-0070 §4), wallbee the wall from wallpi and Gatus from watchpi ([[wall-on-watchtower-box]],
# [[watchtower-on-beelink]]; its repo architecture/wallbee on the forge). Host-class like nixci:
# host_<box> + hosts brings admin -> hosts:22, the mesh DNS zone and hosts -> watchpi:8080 with
# zero policy changes, and nothing else — each box's service session adds its own grants. These
# are the HOSTS' identities: the forge-sidecar's and the watch-tower's move over on their own. The
# key values' homes are the box repos' secrets/<box>.yaml (sops key `netbird-setup-key`).
resource "netbird_setup_key" "forgebee" {
  name           = "host-forgebee"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.host_forgebee.id,
    netbird_group.hosts.id,
  ]
}

resource "netbird_setup_key" "wallbee" {
  name           = "host-wallbee"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.host_wallbee.id,
    netbird_group.hosts.id,
  ]
}

resource "netbird_setup_key" "admin_nixmain" {
  name           = "admin-nixmain"
  type           = "one-off"
  ephemeral      = false
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.frd_me_nixmain.id,
    netbird_group.admin.id,
  ]
}

# watchpi — the watch-tower Pi 3 (ADR-0076): mainline NixOS, took Gatus + the tofu
# reconciles off githubpi ([[gatus-tofu-to-pi3]]). Enrolled 2026-08-20 into the control
# group (then frd_me_rpi5, renamed frd_me_watchpi in place at the retire step — policies
# bind the id, not the name). NOT admin, never hosts:22.
resource "netbird_setup_key" "watchpi" {
  name           = "control-watchpi"
  type           = "one-off"
  ephemeral      = false
  expiry_seconds = local.key_expiry
  usage_limit    = 1
  auto_groups = [
    netbird_group.frd_me_watchpi.id,
  ]
}

# hello — the minimal-pod reference + a live mesh/TLS canary (kept ON deliberately; GitLab
# is the monolith exception, so hello stays the standard sidecar+nginx+wildcard example).
# Persistent peer so its mesh IP is stable for the hello.manamesh.org DNS record.
resource "netbird_setup_key" "hello" {
  name           = "scar-hello"
  type           = "one-off"
  ephemeral      = false
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_hello.id,
  ]
}

# meshcanary — the mesh BROKERING canary ([[mesh-handshake-canary]], ADR-0072): a scratch
# sidecar-only pod on msa2 whose reporter restarts it every ~5 min and asserts a FRESH
# connection to Gatus on the Pi still brokers. Exists because established-tunnels-green was
# blind to the 2026-08-11/12 signal outage (restarted peers unbrokerable, zero reds).
# Persistent identity (nb-state volume survives the restarts) — the bounce is the probe, so
# the peer must NOT auto-remove during its brief offline windows; one-off key like every
# other sidecar (a restart re-connects, it never re-enrolls).
resource "netbird_setup_key" "meshcanary" {
  name           = "scar-meshcanary"
  type           = "one-off"
  ephemeral      = false # brief offline windows every tick are the probe working, not a dead peer
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_meshcanary.id,
  ]
}

# gitlab — Phase 5.2 image-build + registry engine (ADR-0017/0020). Omnibus pod;
# persistent peer so its mesh IP stays stable for the gitlab + registry DNS records.
resource "netbird_setup_key" "gitlab" {
  name           = "scar-gitlab"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_gitlab.id,
  ]
}

# gitlab-runner — Phase 5.2b CI runner (ADR-0017/0020). SOURCE-ONLY peer: the runner agent
# reaches scar_gitlab:443 over the mesh to register + pull jobs; build JOBS get no sidecar and
# push to the registry via LOCAL docker networking, not the mesh. No hosts:22, no deploy key —
# the deliberate blast-radius cut (ADR-0018/0020). Persistent peer.
resource "netbird_setup_key" "gitlab_runner" {
  name           = "scar-gitlab-runner"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_gitlab_runner.id,
  ]
}

# nextcloud — Phase 6, the FIRST service deployed entirely through the GitOps loop. Persistent peer
# so its mesh IP stays stable for the nextcloud.manamesh.org DNS record (added in cycle 3, once the
# sidecar has enrolled). Source-of-truth for NB_SETUP_KEY -> sops app/nextcloud/secrets.yaml.
resource "netbird_setup_key" "nextcloud" {
  name           = "scar-nextcloud"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_nextcloud.id,
  ]
}

# vaultwarden — the password manager (app/vaultwarden/). H2S pod like n8n; persistent peer so its mesh
# IP stays stable for the vaultwarden.manamesh.org DNS record (added once the sidecar enrolls).
# Source-of-truth for NB_SETUP_KEY -> sops app/vaultwarden/secrets.yaml.
resource "netbird_setup_key" "vaultwarden" {
  name           = "scar-vaultwarden"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_vaultwarden.id,
  ]
}

# jellyfin — the media server (app/jellyfin/). H2S pod like vaultwarden; persistent peer so its mesh
# IP stays stable for the jellyfin.manamesh.org DNS record (added once the sidecar enrolls, cycle 3).
# Hardware transcode rides the HOST iGPU (ADR-0039) via /dev/dri — not a mesh concern. Source-of-truth
# for NB_SETUP_KEY -> sops app/jellyfin/secrets.yaml.
resource "netbird_setup_key" "jellyfin" {
  name           = "scar-jellyfin"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_jellyfin.id,
  ]
}

# ytqueue — the YouTube download-job portal (app/ytqueue/, ADR-0042). H2S pod like vaultwarden/jellyfin;
# persistent peer so its mesh IP stays stable for the ytqueue.manamesh.org DNS record (added once the sidecar
# enrolls, cycle 3). Source-of-truth for NB_SETUP_KEY -> sops app/ytqueue/secrets.yaml.
resource "netbird_setup_key" "ytqueue" {
  name           = "scar-ytqueue"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_ytqueue.id,
  ]
}

# kestra — workflow orchestration (app/kestra/, ADR-0041; replaces the retired n8n). Persistent peer so its
# mesh IP stays stable for the kestra.manamesh.org DNS record (added once the sidecar enrolls, cycle 3).
# Source-of-truth for NB_SETUP_KEY -> sops app/kestra/secrets.yaml.
resource "netbird_setup_key" "kestra" {
  name           = "scar-kestra"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_kestra.id,
  ]
}

# ntfy — Phase 9 (ADR-0033): the alert push-notification pod. H2S like n8n; persistent peer
# so its mesh IP stays stable for the ntfy.manamesh.org DNS record (added once the sidecar
# enrolls). Source-of-truth for NB_SETUP_KEY -> sops app/ntfy/secrets.yaml.
resource "netbird_setup_key" "ntfy" {
  name           = "scar-ntfy"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_ntfy.id,
  ]
}

# status — Phase 9 (ADR-0033, Increment 4): the status.manamesh.org dashboard pod (nginx
# reverse-proxy to Gatus on the Pi). H2S like ntfy; persistent peer so its mesh IP stays stable
# for the DNS record. Source-of-truth for NB_SETUP_KEY -> sops app/status/secrets.yaml.
resource "netbird_setup_key" "status" {
  name           = "scar-status"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_status.id,
  ]
}

# whisper — Phase 7, the FIRST pipeline-built custom service (ADR-0017/0025). S2S: no DNS
# record, so the stable mesh IP matters only to its consumers' WHISPER_URL env (workers).
# Persistent peer; identity survives pod down/up via the nb-state volume. Source-of-truth
# for NB_SETUP_KEY -> sops app/whisper/secrets.yaml.
resource "netbird_setup_key" "whisper" {
  name           = "scar-whisper"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_whisper.id,
  ]
}

# tts — the text-to-speech job portal (app/tts/, ADR-0043). S2S like whisper: no DNS record, so the stable
# mesh IP matters only to its consumers (the kestra flow's TTS_URL env). Persistent peer; identity survives
# pod down/up via the nb-state volume. auto_groups seed ONLY scar_tts — the consumer grant (srv_acc_tts) is
# peers-managed on the already-enrolled kestra peer, NOT seeded here (the srv_acc_whisper lesson).
# Source-of-truth for NB_SETUP_KEY -> sops app/tts/secrets.yaml.
resource "netbird_setup_key" "tts" {
  name           = "scar-tts"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_tts.id,
  ]
}

# (dnd-worker's key RETIRED 2026-06-12 with its peer — ADR-0027.)

# craig — Phase 8. H2S pod (the hello/nextcloud class): inbound is acc_craig -> :443 only;
# Discord traffic is plain egress through the sidecar netns, and the exporter never leaves
# the pod (postgres + cook API on 127.0.0.1; the rec dir and the recordings share are
# bind-mounts). scar_craig is its only group — the pod consumes nothing over the mesh.
# Persistent peer; identity survives pod down/up via the nb-state volume. Source-of-truth
# for NB_SETUP_KEY -> sops app/craig/secrets.yaml.
resource "netbird_setup_key" "craig" {
  name           = "scar-craig"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_craig.id,
  ]
}

# claude — Phase 8 item 2. The Claude AI-service pod (whisper's S2S class). It consumes
# nothing itself over the mesh (Anthropic API is plain egress through the sidecar netns,
# like craig's Discord traffic). Inbound, exactly two grants (policies.tf):
# srv_acc_monitor_claude_tcp (Gatus, /health, since 2026-07-19) and srv_acc_claude_tcp (the
# CI runner's forwarder, since 2026-08-30 — [[ci-reach-via-runner]]). Its consumers are
# sidecar-less GitLab CI jobs, which call `claude:8200` on the LOCAL manamesh-ci street and
# are carried here by THEIR RUNNER over the mesh; the pod itself joins no docker street
# (ADR-0068 #2). groups.tf's scar_claude comment is the current statement of this group's
# reachability. SPENT, kept as the enrolment record (2026-08-30,
# [[service-shape-migrate-claude]]): claude is a lane-1 nspawn container now, and its
# identity was SEEDED from the pod's nb-state volume into
# /var/lib/nixos-containers/claude/var/lib/netbird-claude/ — no key is consumed on a
# restart. If that dir is ever lost: taint this key, apply, hand the container the new key
# once, then re-pin the mesh IP in the Gatus row and the runner's forwarder.
resource "netbird_setup_key" "claude" {
  name           = "scar-claude"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_claude.id,
  ]
}

# claude-usage — the Claude subscription-usage meter (S2S, the whisper/claude class). scar_claude_usage
# is its only group: consumers reach it inbound (srv_acc_claude_usage -> :8080) and it consumes nothing
# over the mesh — the Anthropic usage API + OAuth refresh are plain egress through the sidecar netns
# (the claude pattern). The user:profile OAuth credential lives on /data (seeded once by `claude auth
# login`), NOT in this key. Persistent peer.
# SPENT, kept as the enrollment record (2026-08-26, [[service-shape-migrate-claude-usage]]):
# claude-usage is a lane-1 nspawn container now, and its identity was SEEDED from the pod's
# nb-state volume into /var/lib/nixos-containers/claudeusage/var/lib/netbird-claude-usage/
# config.json — so this resource, the group, the policies and the Gatus row did not move (the
# dndlog/vault record). app/claude-usage/secrets.yaml is gone with the pod. A lost identity
# means a fresh enrollment: taint this key, apply, hand the container the new key once.
resource "netbird_setup_key" "claude_usage" {
  name           = "scar-claude-usage"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_claude_usage.id,
  ]
}

# exit — the Mullvad exit-node pod (ADR-0037). The sidecar is the ROUTING PEER; scar_exit is its only
# group (no service port — ICMP reaches it from acc_exit's devices and from Gatus, nothing else; it
# consumes nothing over the mesh: the egress sidecar's Mullvad WireGuard handshake + the forwarded
# devices' traffic are plain egress through the netns). Persistent peer; identity survives pod
# down/up via the nb-state volume. Source-of-truth for NB_SETUP_KEY -> sops app/exit/secrets.yaml.
resource "netbird_setup_key" "exit" {
  name           = "scar-exit"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_exit.id,
  ]
}

# dndlog + vault — Phase 8 item 2, P4: the two static sites, BOTH lane-1 nspawn
# containers since 2026-08-23 (ADR-0080). Persistent peers so the dndlog./vault.manamesh.org
# A-records (cycle B) stay stable. Both keys are one-off and SPENT — they exist only as the
# record of the enrollment, and each peer carried its identity into its container by seeding
# config.json from the pod's nb-state volume, so neither migration touched this file's
# resources, the groups, the policies or the A-records. Both sops copies are deleted with
# their pods. If either identity is ever lost, the fallback is a NEW one-off key here plus a
# fresh enrolment — the A-record follows the new peer via tofu.
resource "netbird_setup_key" "dndlog" {
  name           = "scar-dndlog"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_dndlog.id,
  ]
}

resource "netbird_setup_key" "vault" {
  name           = "scar-vault"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_vault.id,
  ]
}

# livekit — Phase 8 (ADR-0028): the estate A/V SFU (one pod for every Foundry world,
# later Element/Synapse). H2S-with-a-twist: inbound is acc_livekit -> :443 (wss signal
# via nginx) PLUS :7881/:7882 media DIRECT to this sidecar's mesh IP — which the server
# advertises as rtc.node_ip, so the peer's stable identity matters twice over (DNS
# record AND every ICE candidate). Persistent peer; identity survives pod down/up via
# the nb-state volume. Source-of-truth for NB_SETUP_KEY -> sops app/livekit/secrets.yaml.
resource "netbird_setup_key" "livekit" {
  name           = "scar-livekit"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_livekit.id,
  ]
}

# matrix — Phase 8 (ADR-0029): the friends-only Synapse homeserver pod (H2S: acc_matrix ->
# :443 is the entire inbound surface; federation is off inside the homeserver). TWO
# auto_groups: the scar identity PLUS srv_acc_livekit — the pod's lk-jwt-service is a mesh
# CLIENT of the SFU (room-service calls at token issue), and key-seeded membership is the
# codified path for an attribute-less srv_acc group (the srv_acc_whisper lesson; never
# half-manage via `peers`). Persistent peer; identity survives pod down/up via the
# nb-state volume, and its stable mesh IP matters twice: the matrix.manamesh.org A-record
# AND the extra_hosts pin lk-jwt uses to reach livekit.manamesh.org (pods have no mesh
# DNS). Source-of-truth for NB_SETUP_KEY -> sops app/matrix/secrets.yaml.
resource "netbird_setup_key" "matrix" {
  name           = "scar-matrix"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_matrix.id,
    netbird_group.srv_acc_livekit.id, # lk-jwt -> scar_livekit:443 (room-service; ADR-0029)
  ]
}

# obsidianai — Phase 8 (ADR-0030): the agentic Matrix->Claude-Code vault assistant bot.
# A mesh-CLIENT pod (the dnd-worker shape) with ONE inbound grant since 2026-07-22 — Gatus's
# srv_acc_monitor -> scar_obsidianai:8100 probe (policies.tf); "identity-only" stood here,
# stale, until 2026-08-30. It CONSUMES three pods. TWO grants are attribute-less srv_acc groups
# seeded right here (the matrix-key precedent — key-seeded membership is the codified path):
# srv_acc_matrix (synapse client+admin API) + srv_acc_whisper (voice transcription). The
# THIRD, srv_acc_gitlab (vault-repo clone/push), is peers-MANAGED, so it is NOT seeded here
# — it lands as a post-enrollment append to srv_acc_gitlab.peers (the Robin PR-2 pattern), or
# the reconcile strips an auto_groups seed within ~5 min (the srv_acc_whisper lesson).
# Persistent peer; identity survives pod down/up via the nb-state volume. Source-of-truth
# for NB_SETUP_KEY -> sops app/obsidianai/secrets.yaml.
resource "netbird_setup_key" "obsidianai" {
  name           = "scar-obsidianai"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_obsidianai.id,
    netbird_group.srv_acc_matrix.id,  # bot -> scar_matrix:443 (synapse client+admin API)
    netbird_group.srv_acc_whisper.id, # bot -> scar_whisper:8000 (voice transcription)
  ]
}

# foundryvtt — ONE shared identity for both world pods since the single-vhost cutover
# (ADR-0052 amendment, 2026-07-23; replaced the two per-world keys, spent + removed after
# the enrolled peer verified). Whichever world starts owns the peer — never both, by
# exclusiveInstances. Persistent: the platform sits offline for weeks between sessions
# and must not auto-remove (the A-record + restarts depend on the stable identity in the
# shared foundryvtt-nb-state volume).
# Source-of-truth for NB_SETUP_KEY -> sops app/foundryvtt/secrets.yaml (foundryvtt_nb_setup_key).
resource "netbird_setup_key" "foundryvtt" {
  name           = "scar-foundryvtt"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_foundryvtt.id,
  ]
}

# robin-* — the FIRST FRIEND's devices (2026-06-11; new-user-onboarding.md). One-off like
# every fixed machine (one key = one device, then spent — ADR-0013) and PERSISTENT
# (phones/tablets sit offline daily; must not auto-remove). auto_groups carry the frd_*
# identity ONLY — deliberately NO acc_nextcloud: that group is peers-MANAGED, so an
# auto_groups seed there is un-codified drift the reconcile strips within ~5 min (the
# srv_acc_whisper lesson). Until the PR-2 merge appends the enrolled peer to
# acc_nextcloud.peers, the device is INERT (default-deny + no DNS distribution) — that
# reviewed merge IS the manual-approval gate (ADR-0002 amendment 2026-06-11). Key values
# are read on the applier (`sudo manamesh-tofu output -raw setup_key_robin_<machine>`)
# and handed over out-of-band.
resource "netbird_setup_key" "robin_mainpc" {
  name           = "frd-robin-mainpc"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.frd_robin_mainpc.id,
  ]
}

resource "netbird_setup_key" "robin_ipad" {
  name           = "frd-robin-ipad"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.frd_robin_ipad.id,
  ]
}

resource "netbird_setup_key" "daniel_pixel6" {
  # Daniel's own Pixel 6 (the oriole-DNS-debug twin; identity-only like every
  # friend-class device, acc_* membership lands declaratively post-enrollment).
  name           = "frd-me-pixel6"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.frd_me_pixel6.id,
  ]
}

resource "netbird_setup_key" "robin_pixel6" {
  name           = "frd-robin-pixel6"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.frd_robin_pixel6.id,
  ]
}

# kira-* — the SECOND FRIEND (2026-06-13; new-user-onboarding.md). One device, the
# FoundryVTT + dndlog audience. Same contract as the robin-* keys above: one-off (one key =
# one device, then spent — ADR-0013) and PERSISTENT (a desktop that sits offline must not
# auto-remove). auto_groups carry the frd_* identity ONLY — deliberately NO acc_*: those
# groups are peers-managed, so an auto_groups seed there is un-codified drift the reconcile
# strips within ~5 min (the srv_acc_whisper lesson). Until the PR-2 merge appends the
# enrolled peer to acc_foundryvtt.peers + acc_dndlog.peers the device is INERT (default-deny
# + no DNS distribution) — that reviewed merge IS the manual-approval gate (ADR-0002
# amendment). Value is read on the applier
# (`sudo manamesh-tofu output -raw setup_key_kira_mainpc`) and handed over out-of-band.
resource "netbird_setup_key" "kira_mainpc" {
  name           = "frd-kira-mainpc"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.frd_kira_mainpc.id,
  ]
}

# sven-* — the THIRD FRIEND (2026-07-03; new-user-onboarding.md). One device, the minecraft
# audience (ADR-0045 cycle 2). Same contract as the robin-/kira-* keys: one-off (one key = one
# device, then spent — ADR-0013) and PERSISTENT (a desktop that sits offline must not
# auto-remove). auto_groups carry the frd_* identity ONLY — acc_games is peers-managed, so a
# seed there would be stripped by the reconcile within ~5 min (the srv_acc_whisper lesson; also
# the cycle-1 srv_acc_gamesctl re-lesson). Until the PR-2 merge appends the enrolled peer to
# acc_games.peers the device is INERT (default-deny + no DNS distribution) — that reviewed merge
# IS the manual-approval gate (ADR-0002 amendment). Value read on the applier
# (`sudo manamesh-tofu output -raw setup_key_sven_mainpc`) and handed over out-of-band.
resource "netbird_setup_key" "sven_mainpc" {
  name           = "frd-sven-mainpc"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.frd_sven_mainpc.id,
  ]
}

# mum-* — the FOURTH FRIEND (2026-07-11; new-user-onboarding.md): Daniel's mum Margaret, the
# Nextcloud audience — her Android phone and her laptop. Same contract as the
# robin-/kira-/sven-* keys: one-off (one key = one device, then spent — ADR-0013) and PERSISTENT
# (a phone/laptop sits offline daily; must not auto-remove). auto_groups carry the frd_* identity
# ONLY — acc_nextcloud is peers-managed, so a seed there is un-codified drift the reconcile strips
# within ~5 min (the srv_acc_whisper lesson). Until the PR-2 merge appends the enrolled peers to
# acc_nextcloud.peers the devices are INERT (default-deny + no DNS distribution) — that reviewed
# merge IS the manual-approval gate (ADR-0002 amendment). Values are read on the applier
# (`sudo manamesh-tofu output -raw setup_key_mum_<phone|megbook>`) and handed over out-of-band.
resource "netbird_setup_key" "mum_phone" {
  name           = "frd-mum-phone"
  type           = "one-off"
  ephemeral      = false # persistent peer (a phone sits offline daily; must not auto-remove)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.frd_mum_phone.id,
  ]
}

# megbook — her laptop, the Yoga's successor (2026-10-21, [[meglaptop-omnibook]]): a fresh device by
# new-user-onboarding.md §7, on mum_phone's contract — its own frd_ group only. The Yoga's key,
# mum_laptop, went with its decommission ([[meglaptop-decommission]]).
resource "netbird_setup_key" "mum_megbook" {
  name           = "frd-mum-megbook"
  type           = "one-off"
  ephemeral      = false # persistent peer (a laptop is frequently asleep/offline; must not auto-remove)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.frd_mum_megbook.id,
  ]
}

# winmain — Daniel's OWN PC, Windows side (2026-06-14; new-user-onboarding.md). The dual-boot
# twin of nixmain (NixOS = the admin workstation): same physical host, separate OS install, so a
# SEPARATE peer/WireGuard identity that is offline whenever Daniel is booted into NixOS. Onboarded
# with the FRIEND contract, NOT the admin_nixmain key: one-off (one key = one device, then spent —
# ADR-0013) and PERSISTENT (must not auto-remove while offline). auto_groups carry the frd_*
# identity ONLY — admin is deliberately WITHHELD (host-SSH stays on the hardened NixOS side), and
# acc_* are peers-managed, so an auto_groups seed there is drift the reconcile strips within ~5 min
# (the srv_acc_whisper lesson). Until PR-2 appends the enrolled peer to acc_{nextcloud,gitlab,
# dndlog,vault,matrix,livekit,foundryvtt}.peers the device is INERT (default-deny + no DNS
# distribution) — that reviewed merge IS the approval gate (ADR-0002 amendment). Value is read on
# the applier (`sudo manamesh-tofu output -raw setup_key_me_winmain`) and carried across the reboot.
resource "netbird_setup_key" "me_winmain" {
  name           = "frd-me-winmain"
  type           = "one-off"
  ephemeral      = false # persistent peer (offline whenever Daniel is booted into NixOS)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.frd_me_winmain.id,
  ]
}

# nixsurfer — Daniel's laptop after the Arch -> NixOS rebuild (2026-06-21; new-user-onboarding.md). A
# FRESH OS install on the SAME physical machine as the spent-key "archsurfer" laptop, so a NEW peer
# identity ("nixsurfer"), not a re-enroll. Same FRIEND contract as me_laptop (one-off, one device then
# spent — ADR-0013) and PERSISTENT (a laptop is frequently asleep/offline; must not auto-remove).
# auto_groups carry the frd_* identity ONLY — admin is not seeded here, and could not be: a setup key
# never reaches a peer that is already enrolled, so nixsurfer joined admin declaratively in groups.tf
# on 2026-09-20 (ADR-0089). The rest of the original note stands: host-SSH used to stay on the nixmain
# side), and acc_* are peers-managed, so an auto_groups seed there is drift the reconcile strips within
# ~5 min (the srv_acc_whisper lesson). Until PR-2 appends the enrolled peer to
# acc_{nextcloud,gitlab,matrix,livekit}.peers — and retires the archsurfer identity + grants — the
# device is INERT (default-deny + no DNS distribution); that reviewed merge IS the approval gate
# (ADR-0002 amendment). Value is read on the applier
# (`sudo manamesh-tofu output -raw setup_key_me_nixsurfer`) and delivered out-of-band.
resource "netbird_setup_key" "me_nixsurfer" {
  name           = "frd-me-nixsurfer"
  type           = "one-off"
  ephemeral      = false # persistent peer (a laptop is frequently asleep/offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.frd_me_nixsurfer.id,
  ]
}

# milo-* — the FIFTH FRIEND (2026-09-12; new-user-onboarding.md): one laptop, the D&D table
# audience. Same contract as the robin-/kira-/sven-/mum-* keys: one-off (one key = one device,
# then spent — ADR-0013) and PERSISTENT (a laptop is frequently asleep/offline; must not
# auto-remove). auto_groups carry the frd_* identity ONLY — acc_foundryvtt and acc_livekit are
# peers-managed, so a seed there is un-codified drift the reconcile strips within ~5 min (the
# srv_acc_whisper lesson). Until the PR-2 merge appends the enrolled peer to those two lists the
# device is INERT (default-deny + no DNS distribution) — that reviewed merge IS the manual-approval
# gate (ADR-0002 amendment). Value read on the applier
# (`sudo manamesh-tofu output -raw setup_key_milo_laptop`) and handed over out-of-band.
resource "netbird_setup_key" "milo_laptop" {
  name           = "frd-milo-laptop"
  type           = "one-off"
  ephemeral      = false # persistent peer (a laptop is frequently asleep/offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.frd_milo_laptop.id,
  ]
}

# jonas-* — the SIXTH FRIEND (2026-10-25; new-user-onboarding.md): one PC, the D&D sites audience.
# Same contract as the kira-/sven-/milo-* keys: one-off (one key = one device, then spent —
# ADR-0013) and PERSISTENT (a desktop that sits offline must not auto-remove). auto_groups carry
# the frd_* identity ONLY — every acc_* group is peers-managed, so a seed there is un-codified
# drift the reconcile strips within ~5 min (the srv_acc_whisper lesson). Until the PR-2 merge
# appends the enrolled peer to its acc_* lists the device is INERT (default-deny + no DNS
# distribution) — that reviewed merge IS the manual-approval gate (ADR-0002 amendment). Value
# read on the applier (`sudo manamesh-tofu output -raw setup_key_jonas_mainpc`) and handed over
# out-of-band.
resource "netbird_setup_key" "jonas_mainpc" {
  name           = "frd-jonas-mainpc"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.frd_jonas_mainpc.id,
  ]
}

# games — the games dashboard (app/games/, ADR-0045). H2S pod like vaultwarden; persistent peer so
# its mesh IP stays stable for the games.manamesh.org DNS record (added once the sidecar enrolls).
# ALSO a games-control consumer (the dashboard's buttons call the daemon on host_msa2:8720) — but
# that membership is PEERS-MANAGED on srv_acc_gamesctl (groups.tf), NOT granted here: the Phase-7
# rule (a group is either peers-managed or auto_groups-fed, never both) — the original auto_groups
# grant was stripped by the very next reconcile because tofu owned that group's peers list. That
# cleanup replaced the key on 2026-07-03, after its predecessor had enrolled the live peer, so this
# one was never used, and the old break-glass key may open it in the history: it is revoked
# ([[exposed-secrets-rotation]], ADR-0009's 2026-10-30 amendment). A re-mint takes `revoked` out
# first. The identity lives in the container now (app/games/container.nix).
resource "netbird_setup_key" "games" {
  name           = "scar-games"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  revoked        = true
  auto_groups = [
    netbird_group.scar_games.id,
  ]
}

# factorio — the Factorio server (app/factorio/, ADR-0045). Raw-protocol pod (app + sidecar, NO
# nginx); persistent peer so its mesh IP stays stable for the factorio.manamesh.org DNS record
# (added once the sidecar enrolls). The pod is MANUAL-START (autoStart=false): the unit exists but
# only the dashboard/reaper start it — the peer being offline most of the time is by design (and
# ephemeral=false keeps it from being reaped). Source-of-truth -> sops app/factorio/secrets.yaml.
resource "netbird_setup_key" "factorio" {
  name           = "scar-factorio"
  type           = "one-off"
  ephemeral      = false # persistent peer; offline-while-stopped is the DESIGNED idle state
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_factorio.id,
  ]
}

# minecraft — the Minecraft server (app/minecraft/, ADR-0045 cycle 2). Raw-protocol pod (app +
# sidecar, NO nginx); persistent peer so its mesh IP stays stable for the minecraft.manamesh.org
# DNS record (added once the sidecar enrolls, the factorio two-step). MANUAL-START pod
# (autoStart=false): offline-while-stopped is the designed idle state (ephemeral=false keeps it
# from being reaped). Membership by auto_groups ONLY (scar_minecraft is auto_groups-fed; the
# Phase-7 rule). Source-of-truth for NB_SETUP_KEY -> sops app/minecraft/secrets.yaml.
resource "netbird_setup_key" "minecraft" {
  name           = "scar-minecraft"
  type           = "one-off"
  ephemeral      = false # persistent peer; offline-while-stopped is the DESIGNED idle state
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_minecraft.id,
  ]
}

# hub — the wall/desk dashboard pod's sidecar (app/hub/). One-off and SPENT after the pod's
# first enrollment. Source-of-truth for NB_SETUP_KEY -> sops app/hub/secrets.yaml.
resource "netbird_setup_key" "hub" {
  name           = "scar-hub"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_hub.id,
  ]
}

# forge — the architecture-forge GitLab pod ON FORGEPI (ADR-0070; the estate's second
# omnibus). The one pod whose compose lives in the FORGEPI repo, not app/ here (§4:
# forgepi's config is never gated by what forgepi hosts) — but its mesh identity stays in
# this tofu root like every peer (ADR-0013). H2S shape: persistent peer so its mesh IP
# stays stable for the forge.manamesh.org DNS record (added once the sidecar enrolls, the
# standard two-step). auto_groups seed ONLY scar_forge — acc_forge is peers-managed and
# human-only anyway (the srv_acc_whisper lesson). Source-of-truth for NB_SETUP_KEY ->
# the FORGEPI repo's secrets/forgepi.yaml (sops), not a manamesh sops file.
resource "netbird_setup_key" "forge" {
  name           = "scar-forge"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_forge.id,
  ]
}

# manyfold — the 3D-model library pod's sidecar (app/manyfold/, [[manyfold-library]]). H2S:
# persistent peer so its mesh IP stays stable for the manyfold.manamesh.org DNS record (added once
# the sidecar enrolls, the standard two-step). One-off, spent at the first enrollment.
# Source-of-truth for NB_SETUP_KEY -> sops app/manyfold/secrets.yaml.
resource "netbird_setup_key" "manyfold" {
  name           = "scar-manyfold"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_manyfold.id,
  ]
}

# imagegen — the ComfyUI pod's sidecar (app/imagegen/, [[imagegen-pod]]). H2S: persistent peer so
# its mesh IP stays stable for the imagegen.manamesh.org DNS record (added once the sidecar enrolls,
# the standard two-step). One-off, spent at the first enrollment.
# Source-of-truth for NB_SETUP_KEY -> sops app/imagegen/secrets.yaml.
resource "netbird_setup_key" "imagegen" {
  name           = "scar-imagegen"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_imagegen.id,
  ]
}

# authentik — the sign-in service pod's sidecar (app/authentik/, [[authentik-setup]]). H2S: persistent
# peer so its mesh IP stays stable for the auth.manamesh.org and auth-admin.manamesh.org DNS records
# (added once the sidecar enrolls, the standard two-step). One-off, spent at the first enrollment.
# Source-of-truth for NB_SETUP_KEY -> sops app/authentik/secrets.yaml.
resource "netbird_setup_key" "authentik" {
  name           = "scar-authentik"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_authentik.id,
  ]
}

# silverbullet — the SilverBullet pod's sidecar (app/silverbullet/, [[silverbullet-setup]]). H2S:
# persistent peer so its mesh IP stays stable for the silverbullet.manamesh.org DNS record (added once
# the sidecar enrolls, the standard two-step). One-off, spent at the first enrollment.
# Source-of-truth for NB_SETUP_KEY -> sops app/silverbullet/secrets.yaml.
resource "netbird_setup_key" "silverbullet" {
  name           = "scar-silverbullet"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_silverbullet.id,
  ]
}

# silverbullet-sync — the worker's sidecar (app/silverbullet-sync/, [[silverbullet-sync]]). No door and no
# DNS record of its own; a persistent peer all the same, because its identity lives in the pod's nb-state
# volume and must not be removed while the pod is down. One-off, spent at the first enrollment. It seeds
# scar_silverbullet_sync alone: srv_acc_gitlab and srv_acc_ntfy are peers-managed, and the reconcile
# strips a seed into either within minutes (the srv_acc_whisper lesson) — the peer joins them by a
# declared append once it exists.
# Source-of-truth for NB_SETUP_KEY -> sops app/silverbullet-sync/secrets.yaml.
resource "netbird_setup_key" "silverbullet_sync" {
  name           = "scar-silverbullet-sync"
  type           = "one-off"
  ephemeral      = false # persistent peer (must not auto-remove when offline)
  expiry_seconds = local.key_expiry
  usage_limit    = 1 # one-off -> 1; set explicitly (provider 0.0.9 mis-plans the computed default)
  auto_groups = [
    netbird_group.scar_silverbullet_sync.id,
  ]
}
