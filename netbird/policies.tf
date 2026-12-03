# Explicit allow policies (ADR-0013): one per (capability, protocol), one-way
# (bidirectional = false), action accept. These are also what cause the host
# triangle to PEER under default-deny — NetBird only connects two peers that have
# an allowing policy between them, so the Phase 2 gate (Direct on :51820) rides on
# them: msa2->nas (nfs), msa2->kopia & nas->kopia (kopia).
#
# DEFAULT-DENY: NetBird ships an enabled allow-all "Default" policy. It MUST be
# disabled or the model is moot — handled at apply time (see README); these
# explicit policies are the only intended grants.

resource "netbird_policy" "srv_acc_nas_nfs_tcp" {
  name    = "srv_acc_nas_nfs_tcp"
  enabled = true
  rule {
    name          = "nfs"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["2049"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_nas_nfs.id]
    destinations  = [netbird_group.host_nas.id]
  }
}

# msa2 -> nas:22 — the Phase-9 backup orchestrator (hosts/msa2/backups.nix) triggers the
# nas-resident Kopia snapshot over SSH. host_msa2 is the ONLY source (reuses the per-host
# group msa2 already joins — no new group, no re-enrollment). Real privilege is bounded ON
# the NAS by a forced command (run exactly one snapshot unit; hosts/nas/backups.nix), the
# shape the retired reaper's user set (ADR-0011/0026). Machine-to-machine.
resource "netbird_policy" "srv_acc_nas_ssh_tcp" {
  name        = "srv_acc_nas_ssh_tcp"
  description = "msa2 -> nas:22 under a forced command: the nas-resident kopia snapshot trigger (hosts/nas/backups.nix) and the press's reboot lane (modules/reboot-trigger.nix)"
  enabled     = true
  rule {
    name          = "nas-backup-trigger-ssh"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["22"]
    bidirectional = false
    sources       = [netbird_group.host_msa2.id]
    destinations  = [netbird_group.host_nas.id]
  }
}

# msa2 -> forgebee:22 — the same trigger for the forge's snapshot on the box that hosts it since
# 2026-11 ([[forge-on-beelink]]): forgebee's `kopiatrigger` forced command runs exactly one snapshot
# unit (forgebee repo modules/kopia-backup.nix). The press's reboot lane will take the same door
# ([[forge-beelink]] #4). Machine-to-machine, no posture check.
resource "netbird_policy" "srv_acc_forgebee_ssh_tcp" {
  name    = "srv_acc_forgebee_ssh_tcp"
  enabled = true
  rule {
    name          = "forgebee-backup-trigger-ssh"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["22"]
    bidirectional = false
    sources       = [netbird_group.host_msa2.id]
    destinations  = [netbird_group.host_forgebee.id]
  }
}

# msa2 -> wallbee:22 — the same trigger for the snapshot of the watch-tower's mesh identity, which
# Gatus's pod on wallbee carries since the cutover of 2026-11-12 ([[watchtower-identity-backup]]):
# wallbee's `kopiatrigger` forced command runs exactly one snapshot unit (wallbee repo
# modules/kopia-backup.nix), and its sshd refuses root and every password. Machine-to-machine, no
# posture check.
resource "netbird_policy" "srv_acc_wallbee_ssh_tcp" {
  name    = "srv_acc_wallbee_ssh_tcp"
  enabled = true
  rule {
    name          = "wallbee-backup-trigger-ssh"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["22"]
    bidirectional = false
    sources       = [netbird_group.host_msa2.id]
    destinations  = [netbird_group.host_wallbee.id]
  }
}

# forgebee -> hosts:22 — the estate's ordered shutdown (ADR-0026's amendment of 2026-11-14,
# [[fleet-off-button]]): forgebee's run logs into each box in control/estate-off/order.json as
# `estate-off`, whose one forced command is that box's poweroff, and probes port 22 to see it go
# dark. It replaces the retired reaper's srv_acc_hosts_ssh (removed 2026-11-08). The door alone
# does nothing: a box takes the run's key only once it carries estate-lib's estate-off module.
# Machine-to-machine, no posture check.
resource "netbird_policy" "srv_acc_estate_off_ssh_tcp" {
  name    = "srv_acc_estate_off_ssh_tcp"
  enabled = true
  rule {
    name          = "estate-off-shutdown-ssh"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["22"]
    bidirectional = false
    sources       = [netbird_group.host_forgebee.id]
    destinations  = [netbird_group.hosts.id]
  }
}

# wallbee -> forgebee:22 — the wall's button starts the estate's shutdown on forgebee (ADR-0026's
# amendment of 2026-11-14): wallbee logs in as forgebee's `estate-off-start`, whose one forced
# command starts the run's unit (forgebee repo modules/estate-off.nix). Machine-to-machine, no
# posture check.
resource "netbird_policy" "srv_acc_estate_off_start_tcp" {
  name    = "srv_acc_estate_off_start_tcp"
  enabled = true
  rule {
    name          = "estate-off-start-ssh"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["22"]
    bidirectional = false
    sources       = [netbird_group.host_wallbee.id]
    destinations  = [netbird_group.host_forgebee.id]
  }
}

resource "netbird_policy" "srv_acc_kopia_tcp" {
  name    = "srv_acc_kopia_tcp"
  enabled = true
  rule {
    name          = "kopia"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["51515"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_kopia.id]
    destinations  = [netbird_group.host_kopia.id]
  }
}

# msa2 -> kopia:8731 — hoststats polls the backup box's tank usage for the hub
# dashboard's storage card (hosts/kopia/hubstats.nix: read-only JSON, no secrets;
# msa2 caches the last answer so the row survives the box's future idle-shutdown
# sleep). host_msa2 as the source reuses the per-host group msa2 already joins —
# the srv_acc_nas_ssh precedent: no new group, no re-enrollment. Machine-to-machine.
resource "netbird_policy" "srv_acc_kopia_stats_tcp" {
  name    = "srv_acc_kopia_stats_tcp"
  enabled = true
  rule {
    name          = "kopia-hubstats"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8731"]
    bidirectional = false
    sources       = [netbird_group.host_msa2.id]
    destinations  = [netbird_group.host_kopia.id]
  }
}

# msa2 -> kopia:22 — the one-press update job's reboot lane, wave 5.7
# ([[update-one-press]] MR 2, ADR-0073). The nas backup-trigger's shape verbatim:
# host_msa2 as the only source, real privilege bounded ON kopia by a forced command
# that answers exactly `status` / `reboot` (modules/reboot-trigger.nix). The nas twin
# needs no new grant — srv_acc_nas_ssh_tcp above already opens msa2 -> nas:22.
resource "netbird_policy" "srv_acc_kopia_ssh_tcp" {
  name    = "srv_acc_kopia_ssh_tcp"
  enabled = true
  rule {
    name          = "kopia-reboot-trigger-ssh"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["22"]
    bidirectional = false
    sources       = [netbird_group.host_msa2.id]
    destinations  = [netbird_group.host_kopia.id]
  }
}

# msa2 -> nixci:22 — the press's reboot lane onto nixci, which joins the press's one order
# right after msa2 (ADR-0101, [[press-one-order]]). kopia's lane above verbatim: host_msa2 the
# only source, the privilege bounded ON nixci by a forced command that answers exactly
# `status` / `reboot`. nixci's sshd opens on wt0 alone, refuses root and takes keys only
# (nixci repo configuration.nix), so this lets msa2 reach that one user and nothing else.
resource "netbird_policy" "srv_acc_nixci_ssh_tcp" {
  name    = "srv_acc_nixci_ssh_tcp"
  enabled = true
  rule {
    name          = "nixci-reboot-trigger-ssh"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["22"]
    bidirectional = false
    sources       = [netbird_group.host_msa2.id]
    destinations  = [netbird_group.host_nixci.id]
  }
}

# msa2 -> probepi:22 — the press's reboot lane onto probepi, which joins the press's order after
# nixci (ADR-0102's amendment of 2026-11-28, [[probepi-in-the-press]]). nixci's lane above verbatim:
# host_msa2 the only source, the privilege bounded ON probepi by a forced command that answers
# exactly `status` / `reboot` (probepi repo modules/press-lane.nix). probepi's sshd takes keys only
# and its LAN side nothing but the mesh's port (its configuration.nix), so this lets msa2 reach that
# one user and nothing else. Relayed like every path to VLAN 31 (ADR-0093 #5).
resource "netbird_policy" "srv_acc_probepi_ssh_tcp" {
  name    = "srv_acc_probepi_ssh_tcp"
  enabled = true
  rule {
    name          = "probepi-reboot-trigger-ssh"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["22"]
    bidirectional = false
    sources       = [netbird_group.host_msa2.id]
    destinations  = [netbird_group.host_probepi.id]
  }
}

# msa2 -> kestra:443 — the kestra-stats collector polls running executions and
# the schedule for the hub's jobs card (hosts/msa2/kestra-stats.nix): read-only
# API queries under the same basicAuth the UI uses; auth above L4 as always,
# this only opens the path. host_msa2 as the source (per-host-group precedent);
# machine-to-machine, so NO posture check.
resource "netbird_policy" "srv_acc_kestra_stats_tcp" {
  name    = "srv_acc_kestra_stats_tcp"
  enabled = true
  rule {
    name          = "kestra-stats-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.host_msa2.id]
    destinations  = [netbird_group.scar_kestra.id]
  }
}

# admin -> :22 SSH. Source is the admin group (nixmain, plus nixsurfer since 2026-09-20 — ADR-0089).
# Destinations: the infra hosts
# (msa2/nas/kopia) — the control Pi (watchpi) too, for commissioning/maintenance, until it retired —
# frd_me_nixsurfer so nixmain can SSH Daniel's other personal NixOS workstation (the laptop),
# plus frd_mum_megbook so nixmain can SSH mum's NixOS laptop, megbook, for remote troubleshooting
# (2026-10-21, [[megbook-install]]; friend device, but the same nixmain-SSH-a-NixOS-box capability —
# the Yoga, meglaptop, had it from 2026-07-11 until its decommission, [[meglaptop-decommission]]).
# One-way; this only opens the mesh path — login is still gated by each destination's own sshd
# + authorized_keys (the laptops need services.openssh + nixmain's pubkey, in their own configs).
resource "netbird_policy" "admin_tcp" {
  name    = "admin_tcp"
  enabled = true
  # source_posture_checks = [netbird_posture_check.admin_strict.id]  # Phase 3
  rule {
    name          = "ssh"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["22"]
    bidirectional = false
    sources       = [netbird_group.admin.id]
    destinations = [
      netbird_group.hosts.id,            # msa2/nas/kopia infra
      netbird_group.frd_me_nixsurfer.id, # Daniel's NixOS laptop (personal workstation)
      netbird_group.frd_mum_megbook.id,  # mum's NixOS laptop (megbook) — remote troubleshooting
    ]
  }
}

# admin -> hello:443 — admin (nixmain) reaches the hello mesh/TLS canary. hello is a
# trivial probe, not a real service, so it rides the admin group rather than a dedicated
# acc_<svc> (it has no per-user audience). The "existing peer reaches a real service"
# question this once flagged is now settled: acc_gitlab uses declarative
# netbird_group.peers (groups.tf), no re-key.
resource "netbird_policy" "admin_hello_tcp" {
  name    = "admin_hello_tcp"
  enabled = true
  rule {
    name          = "hello-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.admin.id]
    destinations  = [netbird_group.scar_hello.id]
  }
}

# acc_gitlab -> scar_gitlab:443 — REGULAR GitLab access (web, API, git-over-HTTPS, registry)
# for members of acc_gitlab (declarative; nixmain now, dev peers later). GitLab *admin* is
# separate and unchanged: the existing admin -> hosts:22 grant covers SSHing msa2 to run
# gitlab-ctl / gitlab-rails console / docker exec. nixmain holds both (use + administer).
resource "netbird_policy" "acc_gitlab_tcp" {
  name    = "acc_gitlab_tcp"
  enabled = true
  # Human-facing policy => the acc_baseline hygiene floor applies to its SOURCES
  # (posture-checks.tf), like every other acc_*_tcp. Added with the declarative-accounts work
  # (Phase 8): nixmain/linux already passes it, and it becomes friend-facing with the first
  # acc_gitlab.peers grant (the account half lands in hosts/msa2/gitlab-users.nix).
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "gitlab-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_gitlab.id]
    destinations  = [netbird_group.scar_gitlab.id]
  }
}

# scar_gitlab_runner -> scar_gitlab:443 — the CI runner agent reaches the GitLab coordinator
# over the mesh (register + poll jobs). Machine-to-machine, so NO posture check. The runner is
# image-build ONLY (ADR-0020): no hosts:22, no deploy key. Its other grant is srv_acc_claude
# (below, 2026-08-30): the runner's forwarder carries its JOBS' claude calls over the mesh —
# jobs themselves get no sidecar, and reach the registry via LOCAL docker networking.
resource "netbird_policy" "gitlab_runner_tcp" {
  name    = "gitlab_runner_tcp"
  enabled = true
  rule {
    name          = "runner-to-gitlab"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.scar_gitlab_runner.id]
    destinations  = [netbird_group.scar_gitlab.id]
  }
}

# srv_acc_gitlab -> scar_gitlab:443 — server-side GitLab reach (Phase 7 / ADR-0025): msa2 pushes
# the monorepo mirror to gitlab.manamesh.org and reads the mirror's API (the same sidecar also
# serves registry.manamesh.org by SNI — the deploy-time image pull that once rode this grant
# retired 2026-09-04, [[registry-machinery-retire]]; the vhost stays live, unused). Machine-to-
# machine, so NO posture check; one-way like every grant here. Auth happens above L4 (project
# access tokens) — this only opens the path.
resource "netbird_policy" "srv_acc_gitlab_tcp" {
  name    = "srv_acc_gitlab_tcp"
  enabled = true
  rule {
    name          = "gitlab-server-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_gitlab.id]
    destinations  = [netbird_group.scar_gitlab.id]
  }
}

# srv_acc_whisper -> scar_whisper:8000 — RE-ADDED 2026-06-13 by obsidianai (ADR-0030), the
# mesh consumer the 2026-06-12 retirement anticipated. The bot POSTs voice-message audio to
# the whisper S2S server (the dnd-worker's old path, now obsidianai's). Machine-to-machine,
# so NO posture check; one-way like every grant. Auth is above L4 (the internal whisper has
# none) — this only opens the path.
resource "netbird_policy" "srv_acc_whisper_tcp" {
  name    = "srv_acc_whisper_tcp"
  enabled = true
  rule {
    name          = "whisper-s2s"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8000"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_whisper.id]
    destinations  = [netbird_group.scar_whisper.id]
  }
}

# srv_acc_claude_usage -> scar_claude_usage:8080 — consumers query the Claude usage meter (obsidianai's
# worker gate + the !usage command GET /usage; the dnd pipeline later). Machine-to-machine, so NO
# posture check; one-way like every grant. The meter is read-only and mesh-gated (no token above L4) —
# this only opens the path. The whisper S2S precedent.
resource "netbird_policy" "srv_acc_claude_usage_tcp" {
  name    = "srv_acc_claude_usage_tcp"
  enabled = true
  rule {
    name          = "claude-usage-s2s"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8080"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_claude_usage.id]
    destinations  = [netbird_group.scar_claude_usage.id]
  }
}

# srv_acc_claude -> scar_claude:8200 — the CI runner's forwarder reaches the LLM door
# ([[ci-reach-via-runner]], 2026-08-30). Until then claude's consumers were sidecar-less CI jobs on
# the manamesh-ci docker street — a local path no policy named; ADR-0068 #2 closed that class and
# this grant is its replacement: a job calls `claude:8200`, the runner pod answers on the street and
# carries the request here over the mesh. Machine-to-machine, NO posture check, one-way. The door
# is unauthenticated above L4 (the claude pod's own posture), so THIS is the whole access list for
# /v1/generate — keep it to the runner.
resource "netbird_policy" "srv_acc_claude_tcp" {
  name    = "srv_acc_claude_tcp"
  enabled = true
  rule {
    name          = "claude-s2s"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8200"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_claude.id]
    destinations  = [netbird_group.scar_claude.id]
  }
}

# srv_acc_tts -> scar_tts:8000 (ADR-0043) — the kestra worker and obsidianai (the briefing, ADR-0046, and
# answers read aloud, ADR-0087) POST TTS jobs to the portal's mesh IP (later: audiobooks).
# Machine-to-machine, so NO posture check; one-way like every grant. Auth is above L4 (the portal API
# is mesh-gated, no token) — this only opens the path. The
# whisper S2S precedent on :8000 (the portal's mesh port); the co-located Chatterbox engine on :8004 is
# loopback-only inside the pod netns, never a destination here.
resource "netbird_policy" "srv_acc_tts_tcp" {
  name    = "srv_acc_tts_tcp"
  enabled = true
  rule {
    name          = "tts-s2s"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8000"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_tts.id]
    destinations  = [netbird_group.scar_tts.id]
  }
}

# acc_nextcloud -> scar_nextcloud:443 — GENERAL Nextcloud access (web UI, sync clients,
# WebDAV/CalDAV/CardDAV) for members of acc_nextcloud (declarative; nixmain now, friends later). The
# Nextcloud *application admin* user enters here too — an app role, NOT box admin. Box/infra admin
# (occ, pod lifecycle, docker exec on msa2) stays on the separate admin -> hosts:22 grant (admin_tcp
# above) — the two access paths are deliberately disjoint (Phase 6 / ADR-0013).
resource "netbird_policy" "acc_nextcloud_tcp" {
  name    = "acc_nextcloud_tcp"
  enabled = true
  # Human-facing policy => the acc_baseline hygiene floor applies to its SOURCES
  # (posture-checks.tf): client/OS floors gate admission alongside group membership.
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "nextcloud-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_nextcloud.id]
    destinations  = [netbird_group.scar_nextcloud.id]
  }
}

# acc_vaultwarden -> scar_vaultwarden:443 — the Vaultwarden web vault + Bitwarden-client API (sync,
# attachments, the same-port WebSocket live-sync), for Daniel's devices ONLY (it holds every credential
# he has; the acc_vault posture, never friends). Human-facing => the acc_baseline hygiene
# floor applies to its SOURCES (posture-checks.tf). This one rule is the vault's entire INBOUND mesh
# surface; outbound (favicon fetch, SMTP) is plain egress through the sidecar netns, and push is OFF so
# there is no push.bitwarden.com path.
resource "netbird_policy" "acc_vaultwarden_tcp" {
  name                  = "acc_vaultwarden_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "vaultwarden-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_vaultwarden.id]
    destinations  = [netbird_group.scar_vaultwarden.id]
  }
}

# acc_kestra -> scar_kestra:443 — the Kestra UI / REST API / mesh-internal webhook triggers, for Daniel's
# devices ONLY (it holds his automation flows + secret references; the acc_vault posture, never friends).
# Human-facing => the acc_baseline hygiene floor applies to its SOURCES (posture-checks.tf). The Kestra
# basic-auth login is an app role, NOT box admin (admin -> hosts:22 stays separate, ADR-0013). This one
# rule is Kestra's entire INBOUND mesh surface; its per-flow outbound reach is a separate grant, added on
# demand (app/kestra/README.md). Webhook triggers are mesh-internal only — never public.
resource "netbird_policy" "acc_kestra_tcp" {
  name                  = "acc_kestra_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "kestra-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_kestra.id]
    destinations  = [netbird_group.scar_kestra.id]
  }
}

# srv_acc_kestra -> scar_kestra:443 (ADR-0047) — GitLab POSTs edgewalk PIPELINE EVENTS to Kestra's
# mesh-internal webhook trigger, so a successful build is archived within seconds instead of waiting
# for the once-daily backstop poll. Machine-to-machine, so NO posture check; one-way like every grant.
#
# This is the SECOND rule on Kestra's inbound surface — acc_kestra_tcp above stays Daniel's devices
# only, and the note there that it is "Kestra's entire INBOUND mesh surface" is superseded by this
# pair. It does NOT make anything public: the webhook stays mesh-internal (kestra-nginx never leaves
# the mesh) and the only source is ONE server peer. Auth above L4 is the webhook KEY in the URL path
# (sops edgewalk_webhook_key) — this rule only opens the path, exactly like srv_acc_tts.
#
# Verified BEFORE this grant existed (2026-08-01): gitlab -> kestra was http=000 / no connect on both
# the DNS name and the raw mesh IP, while gitlab -> its own mesh IP answered — i.e. the path was
# blocked by default-deny alone, not by netns isolation.
resource "netbird_policy" "srv_acc_kestra_tcp" {
  name    = "srv_acc_kestra_tcp"
  enabled = true
  rule {
    name          = "kestra-webhook-s2s"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_kestra.id]
    destinations  = [netbird_group.scar_kestra.id]
  }
}

# acc_jellyfin -> scar_jellyfin:443 — the Jellyfin web UI + the native clients' API (streaming,
# transcode-on-demand, the same-port WebSocket for real-time), for Daniel's devices and, since
# 2026-11-28, Robin's three (acc_jellyfin in groups.tf; each friend one reviewed peer + a Jellyfin account).
# Human-facing => the acc_baseline hygiene floor applies to its SOURCES (posture-checks.tf). This one
# rule is Jellyfin's entire INBOUND mesh surface; hardware transcode rides the host iGPU (ADR-0039), not
# the mesh. The Pi's Gatus prober gets its own grant in cycle 3 (srv_acc_gatus_tcp), once the name exists.
resource "netbird_policy" "acc_jellyfin_tcp" {
  name                  = "acc_jellyfin_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "jellyfin-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_jellyfin.id]
    destinations  = [netbird_group.scar_jellyfin.id]
  }
}

# acc_ytqueue -> scar_ytqueue:443 — the YouTube download portal (ADR-0042): the YTPTube queue UI + REST API
# (job submission), behind the pod's nginx. Daniel's devices and, since 2026-11-28, Robin's three (ADR-0042's
# amendment of that date; no app login, so the group is the gate). Human-facing => the acc_baseline hygiene floor applies to its SOURCES
# (posture-checks.tf). This one rule is ytqueue's entire INBOUND mesh surface; the bgutil POT provider is
# pod-internal (127.0.0.1:4416) and yt-dlp's egress is plain through the sidecar netns. The Pi's Gatus prober
# joins srv_acc_monitor_tcp's destinations in cycle 3, once the name exists.
resource "netbird_policy" "acc_ytqueue_tcp" {
  name                  = "acc_ytqueue_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "ytqueue-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_ytqueue.id]
    destinations  = [netbird_group.scar_ytqueue.id]
  }
}

# acc_craig -> scar_craig:443 — GENERAL Craig access (dashboard via Discord OAuth, the bot's DM
# download links, manual cooks) for mesh members (Phase 8). The bot needs NO inbound: Discord is
# egress via the sidecar netns, and the exporter consumes postgres + the cook API inside the pod
# — this one rule is craig's entire mesh surface.
resource "netbird_policy" "acc_craig_tcp" {
  name    = "acc_craig_tcp"
  enabled = true
  rule {
    name          = "craig-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_craig.id]
    destinations  = [netbird_group.scar_craig.id]
  }
}

# acc_dndlog -> scar_dndlog:443 — the player-facing campaign sites (Phase 8 item 2, P4):
# dndlog.manamesh.org, path-routed Quartz vaults (/avernus/, /pirates/) + the landing page.
# Human-facing => the acc_baseline hygiene floor applies (the nextcloud pattern). Content
# privacy note: only the campaign repos' vault/ trees render here — recordings/ and
# transcripts/ never leave the repos, and everything DM-private lives behind acc_vault.
resource "netbird_policy" "acc_dndlog_tcp" {
  name                  = "acc_dndlog_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "dndlog-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_dndlog.id]
    destinations  = [netbird_group.scar_dndlog.id]
  }
}

# acc_vault -> scar_vault:443 — Daniel's private vault site (Phase 8 item 2, P4):
# vault.manamesh.org (/avernus-dm/, /meetings/). Same human-facing posture floor; the
# audience boundary is the acc_vault membership itself (Daniel's devices only — the
# session analyses discuss the table and must never be player-reachable).
resource "netbird_policy" "acc_vault_tcp" {
  name                  = "acc_vault_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "vault-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_vault.id]
    destinations  = [netbird_group.scar_vault.id]
  }
}

# acc_livekit -> scar_livekit — the estate A/V SFU (Phase 8, ADR-0028). ONE capability,
# TWO protocols, THREE ports: tcp 443 is the wss SIGNAL path (through the pod's nginx,
# the only TLS terminator — ADR-0012) and tcp 7881 the ICE-over-TCP fallback; udp 7882
# is the MEDIA single-port mux, DIRECT to the sidecar's mesh IP — there is deliberately
# no nginx in the media path: SRTP rides WireGuard (ADR-0004), nothing to TLS-terminate.
# First udp policy and first multi-port list in the estate. Human-facing => the
# acc_baseline floor applies to both (the nextcloud pattern).
resource "netbird_policy" "acc_livekit_tcp" {
  name                  = "acc_livekit_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "livekit-signal-and-ice-tcp"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443", "7881"]
    bidirectional = false
    sources       = [netbird_group.acc_livekit.id]
    destinations  = [netbird_group.scar_livekit.id]
  }
}

resource "netbird_policy" "acc_livekit_udp" {
  name                  = "acc_livekit_udp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "livekit-media-udp"
    action        = "accept"
    protocol      = "udp"
    ports         = ["7882"]
    bidirectional = false
    sources       = [netbird_group.acc_livekit.id]
    destinations  = [netbird_group.scar_livekit.id]
  }
}

# acc_matrix -> scar_matrix:443 — GENERAL Matrix access (Phase 8, ADR-0029): the synapse
# client API, the lk-jwt MatrixRTC token endpoint (/livekit/jwt) and the two well-knowns,
# all behind the pod's nginx on one port. Human-facing => the acc_baseline hygiene floor
# applies (the nextcloud pattern). There is deliberately NO federation port anywhere on
# the mesh — federation is disabled inside the homeserver (client+openid listener
# resources only, empty federation whitelist), not merely left unexposed.
resource "netbird_policy" "acc_matrix_tcp" {
  name                  = "acc_matrix_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "matrix-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_matrix.id]
    destinations  = [netbird_group.scar_matrix.id]
  }
}

# srv_acc_livekit -> scar_livekit:443 — the matrix pod's lk-jwt-service reaches the SFU's
# HTTPS surface (room-service API: it ensures the LiveKit room exists when issuing a join
# token — ADR-0029). Machine-to-machine, so NO posture check; one-way like every grant.
# Control-plane only: call MEDIA never flows here — participants are humans in acc_livekit
# (tcp 7881 / udp 7882 above). Auth above L4 is the matrix-scoped LIVEKIT_KEYS pair.
resource "netbird_policy" "srv_acc_livekit_tcp" {
  name    = "srv_acc_livekit_tcp"
  enabled = true
  rule {
    name          = "lkjwt-to-sfu"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_livekit.id]
    destinations  = [netbird_group.scar_livekit.id]
  }
}

# srv_acc_matrix -> scar_matrix:443 — the obsidianai + kestra bots reach the synapse client API (Phase 8,
# ADR-0030/0041): obsidianai does /sync long-poll, voice-message media download, reply sends and its rooms'
# creation; kestra POSTs to / reads estate rooms from workflow flows. Neither is a Synapse admin, and nginx
# routes no admin API: msa2 deletes obsidianai's ended rooms inside the pod (ADR-0030). All behind the pod
# nginx on :443, the same surface acc_matrix humans use. Machine-to-machine, so NO posture check; one-way
# like every grant. Auth above L4 is each bot's own minted access token.
resource "netbird_policy" "srv_acc_matrix_tcp" {
  name    = "srv_acc_matrix_tcp"
  enabled = true
  rule {
    name          = "consumers-to-synapse"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_matrix.id]
    destinations  = [netbird_group.scar_matrix.id]
  }
}

# acc_foundryvtt -> scar_foundryvtt_{avernus,pirates}:443 — the game table (Phase 8,
# ADR-0028). ONE policy, TWO destinations (the admin_tcp multi-destination precedent):
# players hold one capability and reach whichever world is currently enabled — at most
# one pod RUNS (maxEnabledInstances=1), so the second destination is an offline peer,
# not a parallel grant. Pure HTTPS/WS on :443 (A/V rides acc_livekit, never this
# policy). Human-facing => the acc_baseline floor applies.
resource "netbird_policy" "acc_foundryvtt_tcp" {
  name                  = "acc_foundryvtt_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "foundry-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_foundryvtt.id]
    destinations = [
      # ONE destination since the single-vhost cutover (ADR-0052 amendment): both worlds
      # serve foundryvtt.manamesh.org from the one shared peer, never concurrently.
      netbird_group.scar_foundryvtt.id,
    ]
  }
}

# acc_ntfy -> scar_ntfy:443 — the alert push server (Phase 9, ADR-0033): ntfy's HTTP API
# (publish + the subscribe stream) behind the pod's nginx. Human-facing => the acc_baseline
# hygiene floor applies to its SOURCES (the n8n/vault pattern). Daniel's devices subscribe;
# the Pi PUBLISHES via the separate machine grant srv_acc_monitor -> scar_ntfy:443 (Increment
# 2), never this human group. This one rule is ntfy's entire inbound mesh surface.
resource "netbird_policy" "acc_ntfy_tcp" {
  name                  = "acc_ntfy_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "ntfy-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_ntfy.id]
    destinations  = [netbird_group.scar_ntfy.id]
  }
}

# srv_acc_monitor -> [every H2S scar_]:443 (Phase 9, ADR-0033) — Gatus on the watch-tower
# (peer `watchpi`) black-box-probes each service's HTTPS surface and publishes alerts to ntfy.
# Machine-to-machine, so NO posture check; one-way. ONE policy, many destinations (the
# acc_foundryvtt multi-destination precedent). Both foundry worlds are reachable here, but only
# the ENABLED world is in the Gatus config — so a flipped-off world never reads as "down".
# New H2S services join this destinations list (new-service-onboarding.md §9).
resource "netbird_policy" "srv_acc_monitor_tcp" {
  name    = "srv_acc_monitor_tcp"
  enabled = true
  rule {
    name          = "monitor-probe-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_monitor.id]
    destinations = [
      netbird_group.scar_hello.id,
      netbird_group.scar_gitlab.id,
      netbird_group.scar_nextcloud.id,
      netbird_group.scar_craig.id,
      netbird_group.scar_dndlog.id,
      netbird_group.scar_vault.id,
      netbird_group.scar_livekit.id,
      netbird_group.scar_matrix.id,
      # foundry scars removed 2026-07-23: deliberately unprobed since ADR-0052 (manual-start
      # worlds left Gatus) — these were dead grants once the foundry-pirates endpoint went.
      netbird_group.scar_ntfy.id,
      netbird_group.scar_vaultwarden.id,  # the password vault's HTTPS surface (200 on /alive + cert-expiry)
      netbird_group.scar_jellyfin.id,     # the media server's HTTPS surface (200 on /health + cert-expiry)
      netbird_group.scar_kestra.id,       # the orchestrator's HTTPS surface (200 on /ping + cert-expiry; ADR-0041)
      netbird_group.scar_ytqueue.id,      # the download portal's HTTPS surface (200 on /api/ping + cert-expiry; ADR-0042)
      netbird_group.scar_hub.id,          # the wall/desk dashboard's HTTPS surface (200 on / + cert-expiry; ADR-0062)
      netbird_group.scar_forge.id,        # the architecture forge's HTTPS surface (ADR-0070) — its cert comes from the forge box's OWN issuer, so its probe carries its own cert-expiry condition
      netbird_group.scar_manyfold.id,     # the 3D-model library's HTTPS surface (200 on /health; ADR-0086)
      netbird_group.scar_imagegen.id,     # ComfyUI's door (200 on /_session/healthz, which never starts a session; ADR-0088)
      netbird_group.scar_authentik.id,    # the sign-in service's PEOPLE'S door (200 on /-/health/ready/; ADR-0090) — :443 only, never its :8443
      netbird_group.scar_silverbullet.id, # pages written together (200 on /.ping, which answers without a login; ADR-0091)
    ]
  }
}

# srv_acc_monitor -> scar_claude_usage:8080 — Gatus on the Pi probes the usage meter's /healthz (200
# when the OAuth credential is valid; 503 once it has expired -> reauth needed), feeding the existing
# email + ntfy alert (ADR-0033). A DEDICATED policy rather than widening the shared :443
# srv_acc_monitor_tcp above — the meter is S2S on :8080, not an H2S :443 surface. Machine-to-machine,
# so NO posture check; one-way.
resource "netbird_policy" "srv_acc_monitor_claude_usage_tcp" {
  name    = "srv_acc_monitor_claude_usage_tcp"
  enabled = true
  rule {
    name          = "monitor-probe-claude-usage"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8080"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_monitor.id]
    destinations  = [netbird_group.scar_claude_usage.id]
  }
}

# srv_acc_monitor -> scar_claude:8200 — Gatus on the Pi probes the LLM door's /health. Closes a real
# gap found 2026-07-19: of 24 Gatus endpoints NONE watched claude-api, so the estate's actual Claude
# service could have died silently while the only Claude-shaped alert reachable was about the usage
# METER's credential — which is exactly why a meter expiry read as "the Claude pod is down".
# The claude-usage precedent verbatim: a DEDICATED policy, not a widening of the shared :443
# srv_acc_monitor_tcp — claude-api is S2S on :8200 (the app listens 0.0.0.0:8200 inside the sidecar
# netns; nothing is published on the host). Machine-to-machine, so NO posture check; one-way.
# This was the FIRST inbound mesh grant to scar_claude (2026-07-19); srv_acc_claude_tcp — the CI
# runner's forwarder — is the second, since 2026-08-30, and the two together are the door's whole
# access list. Read-only: /health takes no input and returns no prompt content.
resource "netbird_policy" "srv_acc_monitor_claude_tcp" {
  name    = "srv_acc_monitor_claude_tcp"
  enabled = true
  rule {
    name          = "monitor-probe-claude"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8200"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_monitor.id]
    destinations  = [netbird_group.scar_claude.id]
  }
}

# srv_acc_monitor -> scar_whisper:8000 — Gatus probes whisper's /health (2026-07-21 "make failure
# visible" sweep: whisper had NO probe at all — a dead transcription pod was invisible until a
# pipeline job failed). The claude-usage precedent verbatim: a DEDICATED policy, not a widening of
# the shared :443 srv_acc_monitor_tcp — whisper is S2S on :8000. Machine-to-machine, so NO posture
# check; one-way. Read-only: /health takes no input and returns status/busy/queue_depth only.
resource "netbird_policy" "srv_acc_monitor_whisper_tcp" {
  name    = "srv_acc_monitor_whisper_tcp"
  enabled = true
  rule {
    name          = "monitor-probe-whisper"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8000"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_monitor.id]
    destinations  = [netbird_group.scar_whisper.id]
  }
}

# srv_acc_monitor -> scar_tts:8000 — Gatus probes the tts portal's /health (same sweep: the pod's
# ONLY health signal was the msa2-side services_tts-lane push; now the portal itself answers, and
# its worker_alive field lets the probe assert FUNCTION, not just liveness). Same dedicated-policy
# shape: S2S on :8000, machine-to-machine, no posture check, one-way, read-only surface.
resource "netbird_policy" "srv_acc_monitor_tts_tcp" {
  name    = "srv_acc_monitor_tts_tcp"
  enabled = true
  rule {
    name          = "monitor-probe-tts"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8000"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_monitor.id]
    destinations  = [netbird_group.scar_tts.id]
  }
}

# srv_acc_monitor -> scar_obsidianai:8100 — Gatus probes the assistant's /api/health (2026-07-22
# hygiene round: obsidianai had NO probe — a dead pod or a wedged agentic worker was invisible
# until a Matrix message went unanswered). The claude-usage precedent verbatim: a DEDICATED
# policy, not a widening of the shared :443 srv_acc_monitor_tcp — the API is S2S on :8100 inside
# the sidecar netns, nothing published on the host. Machine-to-machine, so NO posture check;
# one-way. Read-only: /api/health takes no input and returns status/worker_online/pending_jobs
# only. This is the FIRST inbound mesh grant to scar_obsidianai (bot + worker are in-pod).
resource "netbird_policy" "srv_acc_monitor_obsidianai_tcp" {
  name    = "srv_acc_monitor_obsidianai_tcp"
  enabled = true
  rule {
    name          = "monitor-probe-obsidianai"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8100"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_monitor.id]
    destinations  = [netbird_group.scar_obsidianai.id]
  }
}

# srv_acc_jellyfin -> scar_jellyfin:443 (ADR-0042 follow-up) — SERVER-side Jellyfin reach for msa2's host-side
# ytqueue->Jellyfin rescan timer: it POSTs /Library/Refresh so ytqueue downloads (+ NC uploads) appear without
# a manual scan. Machine-to-machine, so NO posture check; one-way like every grant. Auth above L4 is a Jellyfin
# API key (sops). Humans stay on acc_jellyfin, never conflated (ADR-0013).
resource "netbird_policy" "srv_acc_jellyfin_tcp" {
  name    = "srv_acc_jellyfin_tcp"
  enabled = true
  rule {
    name          = "jellyfin-rescan-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_jellyfin.id]
    destinations  = [netbird_group.scar_jellyfin.id]
  }
}

# hosts -> frd_me_watchpi:8080 (Phase 9, ADR-0033, Increment 3) — the host-health publishers on
# msa2 + nas POST their zpool/disk/failed-unit status to Gatus's push API on the watch-tower (the
# dead-man's-switch receiver). Source is the `hosts` aggregate (msa2 + nas; kopia too — harmless,
# and forward-covers a future backups_nightly push). Machine-to-machine, NO posture; one-way. Auth
# above L4 is the GATUS_PUSH_TOKEN bearer (sops). This is the only inbound grant the watch-tower
# has; admin -> watchpi:22 left when the Pi retired ([[pi-consolidation]] #3).
# 2026-07-02 (ADR-0044): + scar_kestra — the taskmesh flow's final task POSTs success/failure to
# the same push API (the services_taskmesh heartbeat DMS), from the kestra worker/sidecar netns.
# 2026-08-12 (ADR-0072): + scar_meshcanary — the brokering canary's probe TARGET is Gatus's
# unauthenticated /health on the same port: reaching it over a freshly restarted tunnel IS the
# check. No separate policy — the canary needs exactly this one destination.
resource "netbird_policy" "srv_acc_gatus_tcp" {
  name    = "srv_acc_gatus_tcp"
  enabled = true
  rule {
    name          = "host-health-push"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8080"]
    bidirectional = false
    sources = [
      netbird_group.hosts.id,
      netbird_group.scar_status.id,     # the status pod reverse-proxies the Gatus dashboard (Increment 4)
      netbird_group.scar_kestra.id,     # the taskmesh heartbeat push (ADR-0044)
      netbird_group.scar_hub.id,        # the hub dashboard's estate-rollup card proxies /api/estate -> Gatus (ADR-0062)
      netbird_group.scar_meshcanary.id, # the brokering canary probes /health over a fresh tunnel (ADR-0072)
    ]
    destinations = [netbird_group.frd_me_watchpi.id]
  }
}

# acc_status -> scar_status:443 (Phase 9, ADR-0033, Increment 4) — the status.manamesh.org
# dashboard. Human-facing => the acc_baseline hygiene floor applies (the n8n/ntfy pattern). The
# page is a thin nginx reverse-proxy to Gatus on the Pi; this rule is its entire inbound surface.
resource "netbird_policy" "acc_status_tcp" {
  name                  = "acc_status_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "status-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_status.id]
    destinations  = [netbird_group.scar_status.id]
  }
}

# acc_exit -> scar_exit (ICMP) (ADR-0037) — the NetBird-MINIMUM policy that lets a distribution-group
# device USE the exit node: a route is only usable by peers that have an allowing policy to the
# routing peer, and ICMP (source -> routing peer) is the documented minimum
# (docs.netbird.io/how-to/configuring-default-routes-for-internet-traffic). The forwarded internet
# traffic itself is NOT gated here — the route (routes.tf, cycle C) carries no access_control_groups,
# so an opted-in device's egress is unfiltered BY DESIGN (it IS an exit node). Human source => the
# acc_baseline hygiene floor applies (every acc_* grant), so a device below baseline fails CLOSED
# (can't use the exit). One-way; posture-gated.
resource "netbird_policy" "acc_exit_icmp" {
  name                  = "acc_exit_icmp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "exit-routing-peer-reachability"
    action        = "accept"
    protocol      = "icmp"
    bidirectional = false
    sources       = [netbird_group.acc_exit.id]
    destinations  = [netbird_group.scar_exit.id]
  }
}

# srv_acc_monitor -> scar_exit (ICMP) — Gatus on the watch-tower pings the exit's routing peer: the
# exit's FIRST signal of any kind (2026-08-30, session 7 of estate-nix-native). The peer has no port
# to GET — it forwards other devices' traffic — so a dead pod, a dropped peer or a stopped msa2 were
# invisible until an opted-in device had no internet, and nothing read the pod's own tunnel
# healthcheck. A dedicated policy, not a widening of the :443 srv_acc_monitor_tcp (that rule is
# tcp; this is icmp, the acc_exit_icmp shape). LIVENESS only — the Mullvad tunnel's state is the
# container's own watchdog, landing with the lane-1 migration. Machine-to-machine, so NO posture
# check; one-way.
resource "netbird_policy" "srv_acc_monitor_exit_icmp" {
  name    = "srv_acc_monitor_exit_icmp"
  enabled = true
  rule {
    name          = "monitor-probe-exit"
    action        = "accept"
    protocol      = "icmp"
    bidirectional = false
    sources       = [netbird_group.srv_acc_monitor.id]
    destinations  = [netbird_group.scar_exit.id]
  }
}

# ---- games platform (ADR-0045) ----

# acc_games -> scar_games:443 + scar_minecraft:25565 — the games dashboard (ADR-0058 static page behind nginx)
# AND the Minecraft game protocol (raw TCP over the mesh — the factorio-udp analogue, ADR-0045
# cycle 2; MC RCON 25575 is deliberately ABSENT — read host-locally by games-control only).
# Human-facing => the acc_baseline hygiene floor applies to the SOURCES (posture-checks.tf). The
# dashboard's own calls to the games-control daemon leave via its sidecar under
# srv_acc_gamesctl_tcp below — never through this rule. One-group trade (ADR-0045): ports bundle
# across destinations within the rule, so 443 is nominally open toward the minecraft sidecar and
# 25565 toward the dashboard — neither listens there; harmless, accepted and recorded.
resource "netbird_policy" "acc_games_tcp" {
  name                  = "acc_games_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "games-dashboard-and-minecraft-tcp"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443", "25565"]
    bidirectional = false
    sources       = [netbird_group.acc_games.id]
    destinations  = [netbird_group.scar_games.id, netbird_group.scar_minecraft.id]
  }
}

# acc_games -> scar_factorio:34197/udp — the Factorio game protocol itself, raw UDP over the mesh
# (the ADR-0045 human-facing raw-protocol pod variant; the LiveKit udp-7882 precedent). RCON (27015)
# is deliberately ABSENT here — player counts are read host-locally by games-control, never over the
# mesh. One-group trade (ADR-0045): future same-protocol game ports bundle into these acc_games
# policies per ADR-0013, nominally opening each port toward every scar destination in the rule —
# harmless (non-listening ports), accepted and recorded.
resource "netbird_policy" "acc_games_udp" {
  name                  = "acc_games_udp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "factorio-game-udp"
    action        = "accept"
    protocol      = "udp"
    ports         = ["34197"]
    bidirectional = false
    sources       = [netbird_group.acc_games.id]
    destinations  = [netbird_group.scar_factorio.id]
  }
}

# srv_acc_gamesctl -> host_msa2:8720 — the games-control daemon (ADR-0045): wt0-bound HTTP, bearer
# token on the action verbs, tokenless /healthz for the Pi's Gatus probe. Machine-to-machine
# (dashboard sidecar + Pi today, kestra in cycle 3), so no posture — the srv_acc_ shape (ADR-0013).
resource "netbird_policy" "srv_acc_gamesctl_tcp" {
  name    = "srv_acc_gamesctl_tcp"
  enabled = true
  rule {
    name          = "games-control-api"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8720"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_gamesctl.id]
    destinations  = [netbird_group.host_msa2.id]
  }
}

# srv_acc_agendactl -> host_msa2:8721 — the agenda-control daemon (ADR-0067): wt0-bound HTTP,
# bearer token on the close verb, tokenless /healthz for the Pi's Gatus probe. Machine-to-machine
# (hub sidecar + Pi), so no posture — the srv_acc_ shape (ADR-0013). This is the hub's ONLY
# write path; the pod holds a bearer for one verb and never a SaaS credential.
resource "netbird_policy" "srv_acc_agendactl_tcp" {
  name    = "srv_acc_agendactl_tcp"
  enabled = true
  rule {
    name          = "agenda-control-api"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8721"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_agendactl.id]
    destinations  = [netbird_group.host_msa2.id]
  }
}

# The update button ([[update-one-press]] MR 3): hub nginx (bearer injected
# server-side) + the Pi's tokenless /healthz pull -> update-control on msa2's wt0.
resource "netbird_policy" "srv_acc_updatectl_tcp" {
  name    = "srv_acc_updatectl_tcp"
  enabled = true
  rule {
    name          = "update-control-api"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8722"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_updatectl.id]
    destinations  = [netbird_group.host_msa2.id]
  }
}

# srv_acc_ntfy -> scar_ntfy:443 — machine-published ntfy pushes (first: kestra's games-reaper
# announcing autonomous stops, ADR-0045 cycle 3). Machine-to-machine, no posture (ADR-0013);
# the human subscription path stays acc_ntfy above.
resource "netbird_policy" "srv_acc_ntfy_tcp" {
  name    = "srv_acc_ntfy_tcp"
  enabled = true
  rule {
    name          = "ntfy-machine-publish"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_ntfy.id]
    destinations  = [netbird_group.scar_ntfy.id]
  }
}

# srv_acc_nixcache -> host_msa2:5000 — the estate nix binary cache (ADR-0060): harmonia on
# the msa2 HOST (wt0-bound via the interface-scoped firewall, the games-control shape —
# no scar_, it must serve /nix/store + the nix DB and be fed by the host builder).
# Machine-to-machine, so no posture — the srv_acc_ shape (ADR-0013). Integrity is the
# narinfo ed25519 signature (trusted-public-keys on the consumer), NOT transport TLS —
# plain HTTP over the WireGuard mesh, the no-third-party-TLS stance.
resource "netbird_policy" "srv_acc_nixcache_tcp" {
  name    = "srv_acc_nixcache_tcp"
  enabled = true
  rule {
    name          = "nixcache-substituter"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["5000"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_nixcache.id]
    destinations  = [netbird_group.host_msa2.id]
  }
}

# srv_acc_monitor -> host_msa2:5000 — Gatus on the Pi probes harmonia's /nix-cache-info
# (the claude-usage precedent verbatim: a DEDICATED policy, not a widening of the shared
# :443 srv_acc_monitor_tcp — the cache is S2S on :5000, and its destination is host_msa2,
# not a scar_). Watches SERVING only; builder staleness is deliberately unwatched v1
# (KNOWN-DEFERRED). Machine-to-machine, so NO posture check; one-way.
resource "netbird_policy" "srv_acc_monitor_nixcache_tcp" {
  name    = "srv_acc_monitor_nixcache_tcp"
  enabled = true
  rule {
    name          = "monitor-probe-nixcache"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["5000"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_monitor.id]
    destinations  = [netbird_group.host_msa2.id]
  }
}

# srv_acc_pibuilder -> host_msa2:8732 — the Pi lane's build manifest (ADR-0078): read-only JSON on
# msa2's wt0, the cache builder's since 2026-11-13 (ADR-0078's amendment of that date; Daniel, on
# the new door: "ok") — the kopia hubstats mold: stdlib server, wt0-only firewall on the box, this
# policy as the reachability boundary. Carries rev -> system-path for probepi and the all_ok/stale
# rollups Gatus asserts on. buildpi's own manifest, the lane's other door, left with it
# ([[pi-consolidation]] #8). Machine-to-machine, no posture; one-way. Membership rationale lives
# on the group (groups.tf).
resource "netbird_policy" "srv_acc_pibuilder_tcp" {
  name    = "srv_acc_pibuilder_tcp"
  enabled = true
  rule {
    name          = "pibuilder-manifest"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8732"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_pibuilder.id]
    destinations  = [netbird_group.host_msa2.id]
  }
}

# msa2 -> probepi:8733 — each Pi's own booted-vs-current facts, read-only JSON on
# its wt0 ([[pi-kernel-lag-visibility]], ADR-0078). The kopia hubstats mold for the third
# time (8731 kopia, 8732 the Pi lane's manifest, 8733 here): the box writes what only IT can
# know — which system it BOOTED versus which one it has switched to — and msa2's hoststats
# polls it live-or-cached onto /api/host for the wall. Gatus cannot carry this: its push
# API is `?success=&error=`, a verdict channel, and a rev is not a verdict.
#
# host_msa2 as the sole source reuses the group msa2 already joins — the
# srv_acc_kopia_stats precedent: no new group, no re-enrollment. Destinations are the
# per-host groups; wallpi's, watchpi's and buildpi's left when those boxes retired — the watch-tower's
# identity, which Gatus's pod carries, serves no facts ([[watchtower-on-beelink]]).
# Machine-to-machine, no posture, one-way. The payload is store paths, revs and two
# booleans: nothing secret, but fleet-only anyway — it names the estate's private repos.
# probepi's port also serves what the 3D printers report to it (/bambu/latest.json, since
# 2026-10-22, [[probepi-wall]]): job names and progress, never an access code — and, since
# 2026-10-23, a grayscale still from a printer's camera while it prints, a picture from inside the
# house, beside the report ([[printer-camera-on-wall]], ADR-0093's amendment #4). msa2 fetching
# them is the whole of the printers' way to the wall — probepi gets no way to msa2 for them (Daniel);
# what it does reach on msa2 is read-only and carries no printer data: harmonia's :5000 and, since
# 2026-11-13, the cache builder's manifest on :8732 (srv_acc_pibuilder_tcp).
resource "netbird_policy" "srv_acc_pihealth_tcp" {
  name    = "srv_acc_pihealth_tcp"
  enabled = true
  rule {
    name          = "pi-health-facts"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8733"]
    bidirectional = false
    sources       = [netbird_group.host_msa2.id]
    destinations = [
      netbird_group.host_probepi.id, # the printers' Pi 3 (ADR-0093) — over the relay
    ]
  }
}

# msa2 -> probepi:8734 — the 3D printers' cameras, live ([[printer-camera-relay]], ADR-0093's
# amendment #7). probepi hands msa2 a camera as the printer sends it, for as long as msa2 holds the
# line — the H2D's H.264, the A1's JPEGs, in colour: moving pictures from inside the house — so a
# policy of its own rather than a second port on srv_acc_pihealth_tcp, whose name says facts (the
# srv_acc_nixci_facts_tcp reason). host_msa2 as the sole source and probepi's own group as the
# destination; machine-to-machine, no posture, one-way — msa2 asks, probepi never reaches msa2
# (Daniel, amendment #2). Over the relay, like every path to probepi (ADR-0093 #5): ciphertext only.
resource "netbird_policy" "srv_acc_probepi_cams_tcp" {
  name    = "srv_acc_probepi_cams_tcp"
  enabled = true
  rule {
    name          = "printer-cameras-live"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8734"]
    bidirectional = false
    sources       = [netbird_group.host_msa2.id]
    destinations  = [netbird_group.host_probepi.id]
  }
}

# msa2 -> nixci:8733 — nixci's LAN-side firewall as netfilter holds it, read-only JSON on its
# wt0 (nixci repo modules/lan-facts.nix), for msa2's lan-accept-reporter, which walks every
# estate box's table with the gate's rule (hosts/msa2/lan-accept-reporter.nix, ADR-0068 #9).
# The mold of srv_acc_pihealth_tcp above, on its port: the box writes what only it can read,
# and msa2 judges it; nixci served nothing before, and its Gatus push is a verdict. A policy
# of its own rather than a fifth destination there, so neither name says less than it grants.
# host_msa2 as the sole source, the per-host group as the destination; machine-to-machine,
# no posture, one-way. The payload is firewall rules: nothing secret.
resource "netbird_policy" "srv_acc_nixci_facts_tcp" {
  name    = "srv_acc_nixci_facts_tcp"
  enabled = true
  rule {
    name          = "nixci-lan-facts"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8733"]
    bidirectional = false
    sources       = [netbird_group.host_msa2.id]
    destinations  = [netbird_group.host_nixci.id]
  }
}

# msa2 -> forgebee:8733 — forgebee's LAN-side firewall as netfilter holds it, served read-only on
# its wt0 by nixci's lan-facts module (forgebee repo modules/lan-facts.nix), for msa2's
# lan-accept-reporter (ADR-0068 #9) — srv_acc_nixci_facts_tcp's shape and reasons, for the box
# that runs the forge's docker since 2026-11 ([[forge-on-beelink]]). Firewall rules: nothing secret.
resource "netbird_policy" "srv_acc_forgebee_facts_tcp" {
  name    = "srv_acc_forgebee_facts_tcp"
  enabled = true
  rule {
    name          = "forgebee-lan-facts"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8733"]
    bidirectional = false
    sources       = [netbird_group.host_msa2.id]
    destinations  = [netbird_group.host_forgebee.id]
  }
}

# msa2 -> forgebee:8736 — how far the forge's backup is, while it runs ([[kopia-backup-progress]],
# ADR-0011's amendment of 2026-12-02 and its addition of 2026-12-03). forgebee's own unit takes the
# forge's snapshot and writes its step and kopia's progress in RAM; forgebee serves them read-only on its
# wt0 — the job's state whole and the last 4 KiB of kopia's log, nothing else (forgebee repo
# modules/kopia-progress-server.py) — and msa2's hoststats reads them while kopia-backup-forge waits on
# that unit, for the wall's backup row. The kopia hubstats mold, a policy of its own rather than a second
# port on srv_acc_forgebee_facts_tcp, whose name says the firewall's facts (the srv_acc_nixci_facts_tcp
# reason; Daniel, 2026-12-03: "D1 A"). host_msa2 as the sole source, forgebee's group as the
# destination; machine-to-machine, no posture, one-way — msa2 asks, forgebee never reaches msa2 for it.
# Counts, paths and kopia's own warnings: nothing secret. hoststats' suite holds its port to this one.
resource "netbird_policy" "srv_acc_forgebee_backup_tcp" {
  name    = "srv_acc_forgebee_backup_tcp"
  enabled = true
  rule {
    name          = "forgebee-backup-progress"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8736"]
    bidirectional = false
    sources       = [netbird_group.host_msa2.id]
    destinations  = [netbird_group.host_forgebee.id]
  }
}

# msa2 -> wallbee:8733 — wallbee's LAN-side firewall as netfilter holds it, served read-only on its
# wt0 by nixci's lan-facts module (wallbee repo modules/lan-facts.nix), for msa2's
# lan-accept-reporter (ADR-0068 #9) — srv_acc_nixci_facts_tcp's shape and reasons, for the box that
# takes the wall and Gatus over ([[wallbee-updates-itself]]). Landed before the box serves anything
# there, so msa2's first read finds the door open. Firewall rules: nothing secret.
resource "netbird_policy" "srv_acc_wallbee_facts_tcp" {
  name    = "srv_acc_wallbee_facts_tcp"
  enabled = true
  rule {
    name          = "wallbee-lan-facts"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8733"]
    bidirectional = false
    sources       = [netbird_group.host_msa2.id]
    destinations  = [netbird_group.host_wallbee.id]
  }
}

# acc_hub -> scar_hub:443 — hub.manamesh.org, the wall/desk dashboard (ADR-0062 context).
# Human-facing => the acc_baseline hygiene floor applies. This rule is the pod's entire
# inbound surface: its data cards are host FILE-contracts (RO bind-mounts, no mesh hops);
# the only upstream it dials is the Gatus rollup (source-listed on srv_acc_gatus_tcp).
resource "netbird_policy" "acc_hub_tcp" {
  name                  = "acc_hub_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "hub-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_hub.id]
    destinations  = [netbird_group.scar_hub.id]
  }
}

# acc_forge -> scar_forge:443 — forge.manamesh.org, the architecture forge on forgebee
# (ADR-0070): GitLab web/API/git-over-HTTPS behind the omnibus bundled nginx. Daniel's
# dev seats only — the estate's control plane lives here, so the audience is the
# operator's (the acc_hub posture); the friend dev audience stays on acc_gitlab. Human-
# facing => the acc_baseline hygiene floor applies to its SOURCES (posture-checks.tf).
# Forge *box* admin is separate and unchanged (ADR-0013): host_forgebee is in `hosts`,
# so the existing admin -> hosts:22 grant covers SSHing forgebee for gitlab-ctl /
# gitlab-rails console. Machine reach (runners, self-updates) arrives as its own
# srv_acc_ grant with the forge-runners task, never by widening this rule.
resource "netbird_policy" "acc_forge_tcp" {
  name                  = "acc_forge_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "forge-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_forge.id]
    destinations  = [netbird_group.scar_forge.id]
  }
}

# srv_acc_forge -> scar_forge:443 — server-side forge reach (ADR-0070 §5 / the
# forge-runners task): nixci's gate runner long-polls for jobs and clones over
# git-HTTPS (the SOLE architecture gate box — the msa2 forge-runner was not built,
# §5 as revised 2026-08-08), and from 2026-08-09 the deploy-pull hosts + rpi5 sit in
# the source group pre-staged for the cutover. Machine-to-machine => NO posture check
# (the srv_acc_gitlab precedent); one-way like every grant here. Auth happens above L4
# (deploy tokens, runner tokens); this only opens the path. Membership grew once, in
# groups.tf — the RULE itself has never widened.
resource "netbird_policy" "srv_acc_forge_tcp" {
  name    = "srv_acc_forge_tcp"
  enabled = true
  rule {
    name          = "forge-server-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_forge.id]
    destinations  = [netbird_group.scar_forge.id]
  }
}

# scar_forge -> scar_gitlab:443 — the forge pod pushes its own mirror to msa2's GitLab
# (ADR-0070 §8, the forge-train-and-bots swap). This is the FIRST rule anywhere with
# scar_forge as a SOURCE: until now the forge has only ever been reached, and ADR-0025's
# mirror ran the other way round — msa2 pushing what it had deployed, under
# srv_acc_gitlab. Native push-mirroring inverts the direction, so the forge needs its own
# one-way grant rather than inheriting one. Pod-to-pod, so NO posture check (the
# scar_gitlab_runner -> scar_gitlab precedent directly above this file's gitlab section);
# auth is above L4 (a project access token on manamesh/manamesh), and this only opens the
# path.
#
# LANDS FIRST AND ALONE, before anything uses it — the srv_acc_forge pattern from the
# cutover (groups.tf): mesh reach gets proven while it is not yet load-bearing, so the
# swap that follows is mirror config only. Nothing changes for the running ADR-0025 unit;
# the two mirrors must NOT both write manamesh/manamesh:main (the unit pushes deployed-
# HEAD, the forge would push merged-HEAD, and the unit fails LOUDLY on the resulting
# non-fast-forward — gitlab-mirror.nix:57), so the unit is deleted before the real target
# is switched on.
resource "netbird_policy" "forge_mirror_tcp" {
  name    = "forge_mirror_tcp"
  enabled = true
  rule {
    name          = "forge-to-gitlab"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.scar_forge.id]
    destinations  = [netbird_group.scar_gitlab.id]
  }
}

# acc_manyfold -> scar_manyfold:443 — manyfold.manamesh.org, the 3D-model library
# ([[manyfold-library]]): Manyfold's web UI, and the model links a slicer opens, behind the pod's
# nginx. Daniel's and Robin's devices. Manyfold runs single-user, so this rule and its group are the
# service's whole access control (groups.tf). Human-facing => the acc_baseline hygiene floor applies
# to its SOURCES (posture-checks.tf). This one rule is the pod's entire INBOUND mesh surface — the
# app's own port and its Redis get no rule, so default-deny refuses them (measured from a member,
# IPv4 and IPv6, 2026-09-13). The Pi's Gatus prober reaches the same :443 through srv_acc_monitor_tcp.
resource "netbird_policy" "acc_manyfold_tcp" {
  name                  = "acc_manyfold_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "manyfold-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_manyfold.id]
    destinations  = [netbird_group.scar_manyfold.id]
  }
}

# acc_imagegen -> scar_imagegen:443 — imagegen.manamesh.org, ComfyUI on msa2's card
# ([[imagegen-pod]]): the web UI behind the pod's nginx, for Daniel's four devices. ComfyUI has no
# login, so this rule and its group are the service's whole access control (groups.tf).
# Human-facing => the acc_baseline hygiene floor applies to its SOURCES (posture-checks.tf). This
# one rule is the pod's entire INBOUND mesh surface — the engine's own port gets no rule, so
# default-deny refuses it. The Pi's Gatus prober joins through srv_acc_monitor_tcp once the name
# exists (the rollout's third landing).
resource "netbird_policy" "acc_imagegen_tcp" {
  name                  = "acc_imagegen_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "imagegen-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_imagegen.id]
    destinations  = [netbird_group.scar_imagegen.id]
  }
}

# acc_authentik -> scar_authentik:443 — auth.manamesh.org, the people's door of the sign-in service
# ([[authentik-setup]]): the sign-in page and the user interface behind the pod's nginx. Human-facing
# => the acc_baseline hygiene floor applies to its SOURCES (posture-checks.tf). The administrator never
# signs in here — the flows behind this door refuse akadmin (ADR-0090). The Pi's Gatus prober joins
# through srv_acc_monitor_tcp once the name exists (the rollout's third landing).
resource "netbird_policy" "acc_authentik_tcp" {
  name                  = "acc_authentik_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "authentik-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_authentik.id]
    destinations  = [netbird_group.scar_authentik.id]
  }
}

# acc_authentik_admin -> scar_authentik:8443 — auth-admin.manamesh.org:8443, the administrator's door
# ([[authentik-setup]]): the only place akadmin can sign in, with Daniel's hardware keys. Its sources are
# the admin stations alone (acc_authentik_admin is computed from `admin`, groups.tf). Human-facing =>
# acc_baseline. The monitor never gets this port: Gatus reads the people's door only. Together with the
# rule above this is the pod's entire INBOUND mesh surface — PostgreSQL and Authentik's own listeners
# sit on loopback and get no rule.
resource "netbird_policy" "acc_authentik_admin_tcp" {
  name                  = "acc_authentik_admin_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "authentik-admin-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["8443"]
    bidirectional = false
    sources       = [netbird_group.acc_authentik_admin.id]
    destinations  = [netbird_group.scar_authentik.id]
  }
}

# srv_acc_authentik -> scar_authentik:443 — the apps' servers reach the issuer at auth.manamesh.org
# ([[silverbullet-sso]]): OpenID Connect's discovery, keys and token exchange, behind the pod nginx's
# people's door (the issuer is built from the request's host, and nginx answers that name alone).
# Machine-to-machine, so NO posture check; one-way like every grant — Authentik still reaches nothing on
# the mesh. Never :8443: an app's server has no business at the administrator's door. Auth above L4 is
# the app's client secret.
resource "netbird_policy" "srv_acc_authentik_tcp" {
  name    = "srv_acc_authentik_tcp"
  enabled = true
  rule {
    name          = "apps-to-issuer"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.srv_acc_authentik.id]
    destinations  = [netbird_group.scar_authentik.id]
  }
}

# acc_silverbullet -> scar_silverbullet:443 — silverbullet.manamesh.org, Markdown pages written together
# ([[silverbullet-setup]]): the app and its live updates behind the pod's nginx. Human-facing => the
# acc_baseline hygiene floor applies to its SOURCES (posture-checks.tf). This one rule is the pod's
# entire INBOUND mesh surface — SilverBullet itself listens on loopback and gets no rule. The Pi's Gatus
# prober joins through srv_acc_monitor_tcp once the name exists (the rollout's third landing).
resource "netbird_policy" "acc_silverbullet_tcp" {
  name                  = "acc_silverbullet_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "silverbullet-https"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["443"]
    bidirectional = false
    sources       = [netbird_group.acc_silverbullet.id]
    destinations  = [netbird_group.scar_silverbullet.id]
  }
}

# ---- the printers ([[probepi-printing]], ADR-0093's amendment): each printer's own ports, nothing else on 31 ----

# acc_printers -> res_printer_hp: the HP OfficeJet Pro 9120e through probepi — IPP over TLS on 631
# (driverless printing) and eSCL over HTTPS on 443 (scanning), which also serves the printer's own admin
# page. Plain HTTP (80), raw printing (9100) and HP's 3910 answer on the printer and stay shut (Daniel,
# 2026-10-17: *"as locked down as possible first"*). Human-facing => the acc_baseline floor.
resource "netbird_policy" "acc_printers_hp_tcp" {
  name                  = "acc_printers_hp_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "printer-hp-ipps-escl"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["631", "443"]
    bidirectional = false
    sources       = [netbird_group.acc_printers.id]
    destinations  = [netbird_group.res_printer_hp.id]
  }
}

# acc_printers -> res_printer_a1: the Bambu A1, in LAN-only mode, through probepi — MQTT over TLS on 8883
# (Bambu Studio's status), FTPS on 990 (a job's upload), the camera on 6000, and FTPS's data connections
# on 2024–2027. The A1 hands each concurrent data connection the lowest free port from 2024 (measured from
# probepi 2026-10-17: twenty transfers in a row took 2024, four at once 2024–2027), so the range is how many
# transfers may run at once — one for each of four seats; a fifth at once is refused at its data
# connection. And 3000 and 3002, where Bambu Studio adds a printer it does not know yet: on Linux its add
# step opens 3000 before anything else (measured from nixsurfer 2026-10-17 — one SYN to :3000, the dialog at
# "connecting" while probepi dropped it); on Windows the same version, 2.8.2.61, opens the A1's TLS port
# 3002 instead (measured on WinMain the same night — one SYN to :3002 from bambu-studio, the dialog at
# "connecting" again). Ports and ranges are exclusive in a rule, so the single ports are ranges of one.
resource "netbird_policy" "acc_printers_a1_tcp" {
  name                  = "acc_printers_a1_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "printer-a1-mqtt-ftps-camera"
    action        = "accept"
    protocol      = "tcp"
    bidirectional = false
    sources       = [netbird_group.acc_printers.id]
    destinations  = [netbird_group.res_printer_a1.id]
    port_ranges = [
      { start = 8883, end = 8883 },
      { start = 990, end = 990 },
      { start = 6000, end = 6000 },
      { start = 2024, end = 2027 },
      { start = 3000, end = 3000 },
      { start = 3002, end = 3002 },
    ]
  }
}

# acc_printers -> res_printer_h2d: the Bambu H2D, in LAN-only mode since 2026-10-18 (Daniel), through probepi.
# Measured from probepi in LAN-only mode (2026-10-18 11:31Z) it answers 8883 (MQTT over TLS), 990 (FTPS),
# 3000 and 3002 (where Bambu Studio adds a printer it does not know yet, as on the A1), 322 (RTSP over TLS,
# the camera of Bambu's X1 class) and 6000 (the A1's camera protocol), and refuses the rest of what was
# tried. Its FTPS data connections are not the A1's: extended passive mode on a port drawn from 50000–50100
# — nine listings, in a row and four at once, took 50001–50074 at random (12:24Z), Bambu's documented range.
resource "netbird_policy" "acc_printers_h2d_tcp" {
  name                  = "acc_printers_h2d_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "printer-h2d-mqtt-ftps-camera"
    action        = "accept"
    protocol      = "tcp"
    bidirectional = false
    sources       = [netbird_group.acc_printers.id]
    destinations  = [netbird_group.res_printer_h2d.id]
    port_ranges = [
      { start = 8883, end = 8883 },
      { start = 990, end = 990 },
      { start = 50000, end = 50100 },
      { start = 322, end = 322 },
      { start = 6000, end = 6000 },
      { start = 3000, end = 3000 },
      { start = 3002, end = 3002 },
    ]
  }
}

# ---- the plugs ([[lan-power-plugs]], ADR-0004's amendments #8 and #9): both plugs' pages, nothing else on 36 ----

# acc_plugs -> res_plug_gear + res_plug_estate: the two Shelly plugs' pages through wallbee — HTTP on 80,
# the page and the calls it makes back to the plug (Daniel, 2026-10-29: *"4. ok port 80"*), each call
# behind the plug's own password. The two open the same port, so one policy (ADR-0013's amendment: one per
# capability and protocol where the ports are the same). plug-gear's page can switch off the network that
# carries it — then only its button or its own timer brings it back (control/lan); both plugs on both
# seats at Daniel's *"3. a"*. Human-facing => the acc_baseline floor.
resource "netbird_policy" "acc_plugs_tcp" {
  name                  = "acc_plugs_tcp"
  enabled               = true
  source_posture_checks = [netbird_posture_check.acc_baseline.id]
  rule {
    name          = "plugs-http"
    action        = "accept"
    protocol      = "tcp"
    ports         = ["80"]
    bidirectional = false
    sources       = [netbird_group.acc_plugs.id]
    destinations  = [netbird_group.res_plug_gear.id, netbird_group.res_plug_estate.id]
  }
}
