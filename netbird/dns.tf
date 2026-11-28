# netbird/dns.tf — split-horizon DNS for manamesh.org (ADR-0005).
#
# NetBird's embedded resolver answers these names for peers in the zone's
# distribution_groups ONLY; public Cloudflare DNS holds NO service A-records
# (ADR-0006 uses Cloudflare purely for DNS-01 cert issuance). Resolution is NOT
# the access boundary — the policies in policies.tf are. A peer that resolves a
# name it has no policy to reach simply fails to connect; nothing is exposed.
#
# A-record content is each peer's mesh IP, read declaratively from the
# netbird_peer data source — no hardcoded 100.x addresses. A peer must already be
# enrolled for its IP to exist, so a service's record is added AFTER its sidecar
# first joins the mesh (the host peers below have been enrolled since Phase 2).

# Host peers, looked up by peer name (= the NixOS hostname set at enrollment).
data "netbird_peer" "msa2" { name = "msa2" }
data "netbird_peer" "nas" { name = "nas" }
data "netbird_peer" "kopia" { name = "kopia" }

# One zone for the whole domain. distribution_groups is per-ZONE (not per-record),
# so every peer in these groups resolves every record here — including names it has
# no policy to reach. DECIDED at first-friend onboarding (2026-06-11): that mild
# name-enumeration leak is ACCEPTED — resolution is not the boundary (an allowing
# policy is; a resolvable name without one doesn't even connect), the leaked
# names/mesh-IPs are unreachable trivia, and per-audience zones would be a standing
# config tax. Friend-facing acc_* groups simply join this list as their services land.
resource "netbird_dns_zone" "manamesh" {
  name    = "manamesh.org"
  domain  = "manamesh.org"
  enabled = true
  distribution_groups = [
    netbird_group.admin.id,
    netbird_group.hosts.id,
    netbird_group.acc_gitlab.id,         # GitLab users resolve gitlab/registry.manamesh.org (trusted dev audience)
    netbird_group.scar_gitlab_runner.id, # the CI runner resolves gitlab.manamesh.org (coordinator); it has no A-record of its own
    netbird_group.scar_forge.id,         # the forge pod resolves gitlab.manamesh.org to push its own mirror (ADR-0070 §8) — same shape as the runner above
    netbird_group.acc_nextcloud.id,      # Nextcloud users resolve nextcloud.manamesh.org (Phase 6)
    netbird_group.acc_craig.id,          # Craig users resolve craig.manamesh.org (Phase 8) — dashboard + DM download links
    netbird_group.acc_dndlog.id,         # campaign-site readers resolve dndlog.manamesh.org (Phase 8 item 2, P4)
    netbird_group.acc_vault.id,          # Daniel resolves vault.manamesh.org (Phase 8 item 2, P4; private audience)
    netbird_group.acc_livekit.id,        # A/V participants resolve livekit.manamesh.org (Phase 8, ADR-0028)
    netbird_group.acc_matrix.id,         # Matrix users resolve matrix.manamesh.org (Phase 8, ADR-0029); call-capable members resolve the SFU via their acc_livekit membership above
    netbird_group.acc_foundryvtt.id,     # players resolve foundryvtt.manamesh.org (ADR-0052 single vhost)
    netbird_group.srv_acc_matrix.id,     # server consumers (obsidianai bot) resolve matrix.manamesh.org (ADR-0030; per-zone, so they resolve the whole zone)
    netbird_group.acc_ntfy.id,           # Daniel resolves ntfy.manamesh.org (Phase 9, ADR-0033; alert push server)
    netbird_group.srv_acc_monitor.id,    # the watch-tower (Gatus) resolves EVERY name it probes + ntfy to publish (Phase 9, ADR-0033)
    netbird_group.acc_status.id,         # Daniel resolves status.manamesh.org (Phase 9, ADR-0033, Increment 4; the dashboard)
    netbird_group.acc_vaultwarden.id,    # Daniel resolves vaultwarden.manamesh.org (the password manager; Daniel-only)
    netbird_group.acc_jellyfin.id,       # Daniel and Robin resolve jellyfin.manamesh.org (the media server, ADR-0040)
    netbird_group.acc_kestra.id,         # Daniel resolves kestra.manamesh.org (workflow orchestration, ADR-0041; Daniel-only)
    netbird_group.acc_hub.id,            # hub.manamesh.org resolvers (ADR-0062) — current members ride hosts/admin; this future-proofs phone/laptop appends
    netbird_group.acc_ytqueue.id,        # Daniel and Robin resolve ytqueue.manamesh.org (the YouTube download portal, ADR-0042)
    netbird_group.acc_exit.id,           # exit-node users resolve mesh names via the zone, NOT Mullvad (ADR-0037)
    netbird_group.acc_games.id,          # the gaming audience resolves games./factorio.manamesh.org (ADR-0045; friend-facing as friends join)
    netbird_group.srv_acc_nixcache.id,   # cache consumers resolve nixcache.manamesh.org (ADR-0060) — membership alone suffices, whatever other groups a fleet machine has
    netbird_group.acc_forge.id,          # Daniel's dev seats resolve forge.manamesh.org (ADR-0070; the A-record itself lands once the pod sidecar enrolls)
    netbird_group.acc_manyfold.id,       # Daniel's and Robin's devices resolve manyfold.manamesh.org (the 3D-model library, ADR-0086)
    netbird_group.acc_imagegen.id,       # Daniel's four devices resolve imagegen.manamesh.org (ComfyUI on the card, ADR-0088)
    netbird_group.acc_authentik.id,      # the sign-in service's people resolve auth.manamesh.org (ADR-0090); the admin stations resolve auth-admin through `admin`
    netbird_group.acc_silverbullet.id,   # Daniel's four devices resolve silverbullet.manamesh.org (pages written together, ADR-0091)
    netbird_group.srv_acc_authentik.id,  # the apps' servers resolve auth.manamesh.org, the issuer (OIDC's server side, [[silverbullet-sso]]) — and it is through this membership that the SilverBullet pod resolves gitlab.manamesh.org for its twins' git ([[silverbullet-gitlab-route]])
    # the silverbullet-sync worker resolves gitlab.manamesh.org and ntfy.manamesh.org, the two names it
    # calls ([[silverbullet-sync]]) — its own group, the runner's and the forge pod's shape above:
    # srv_acc_gitlab and srv_acc_ntfy give reach and do not carry the zone
    netbird_group.scar_silverbullet_sync.id,
  ]
}

# NO mesh-pushed resolver for acc_exit — DELIBERATE (ADR-0037, amended 2026-07-14). The original
# design pushed Mullvad's 194.242.2.x here as a primary udp/53 nameserver, believing it a PUBLIC
# resolver "reachable both through the tunnel and directly." That belief is FALSE: 194.242.2.x serves
# plain Do53 ONLY inside a Mullvad tunnel — publicly it is DoT/DoH-only (verified 2026-07-14: udp/53
# AND tcp/53 to 194.242.2.2 / .3 return nothing off-tunnel; only :853 DoT answers, with a valid cert).
# NetBird can push only plain udp/53, so a mesh-pushed Mullvad resolver is DEAD whenever a device has
# the exit toggled OFF. A lenient resolver (Android) silently falls back; systemd-resolved does NOT →
# dead DNS for every non-mesh name while off-exit, which is a laptop's normal state (this broke
# nixsurfer, the 2nd exit device, 2026-07-14). So exit-node DNS privacy is a CLIENT concern, NOT a
# mesh push: point the device's resolver at Mullvad DoT (tls://194.242.2.2#dns.mullvad.net; NOT on
# Android, whose Private DNS bypasses NetBird's resolver and stays Off — new-user-onboarding.md §3)
# — reachable on AND off exit, no dependency on the exit pod. The mesh
# does IP obfuscation; DoT does resolver privacy; the two are decoupled. acc_exit still resolves
# manamesh.org via the zone above (a separate construct, unaffected); off-exit, non-mesh names use the
# device's own resolver. Client recipe: app/exit/README.md "DNS". (If this is ever reconsidered: the
# ONLY mesh-declarative way that works off-exit is a DNS forwarder in the exit pod on its 100.x mesh
# IP + an acc_exit -> scar_exit udp/53 policy — but that makes the device's DNS depend on the exit pod
# being up, a worse SPOF than client DoT. Not worth it.)

# Named admin reach for the hosts (e.g. `ssh root@msa2.manamesh.org`), and the
# first proof of the zone + record + data-source pattern, independent of any pod.
resource "netbird_dns_record" "msa2" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "msa2.manamesh.org"
  type    = "A"
  content = data.netbird_peer.msa2.ip
}

resource "netbird_dns_record" "nas" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "nas.manamesh.org"
  type    = "A"
  content = data.netbird_peer.nas.ip
}

resource "netbird_dns_record" "kopia" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "kopia.manamesh.org"
  type    = "A"
  content = data.netbird_peer.kopia.ip
}

# hello — the minimal-pod reference + a live mesh/TLS canary (kept ON). Resolves for admin
# (nixmain) via the zone distribution and is reachable on :443 via admin_hello_tcp — a stable
# end-to-end DNS -> mesh -> nginx -> wildcard heartbeat, independent of any heavy app.
data "netbird_peer" "hello" { name = "hello" }

resource "netbird_dns_record" "hello" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "hello.manamesh.org"
  type    = "A"
  content = data.netbird_peer.hello.ip
}

# gitlab — the omnibus pod (Phase 5.2). Its sidecar enrolled in cycle 2 (peer `gitlab`), so
# the data-source lookup resolves. Two names, one peer: the bundled nginx routes gitlab. and
# registry. by SNI/Host on :443. Reachable via acc_gitlab -> scar_gitlab:443 (policies.tf).
data "netbird_peer" "gitlab" { name = "gitlab" }

resource "netbird_dns_record" "gitlab" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "gitlab.manamesh.org"
  type    = "A"
  content = data.netbird_peer.gitlab.ip
}

resource "netbird_dns_record" "gitlab_registry" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "registry.manamesh.org"
  type    = "A"
  content = data.netbird_peer.gitlab.ip
}

# nextcloud — Phase 6, the first service deployed entirely through the loop. Its sidecar enrolled in
# cycle 2 (peer `nextcloud`), so this data-source lookup resolves. Reachable on :443 via
# acc_nextcloud -> scar_nextcloud (policies.tf); resolution distributed to acc_nextcloud (zone above).
data "netbird_peer" "nextcloud" { name = "nextcloud" }

resource "netbird_dns_record" "nextcloud" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "nextcloud.manamesh.org"
  type    = "A"
  content = data.netbird_peer.nextcloud.ip
}

# vaultwarden — the password manager (Vaultwarden). Its sidecar enrolled at the Cycle-2 pod deploy
# (peer `vaultwarden`), so this lookup resolves. Reachable on :443 via acc_vaultwarden ->
# scar_vaultwarden (policies.tf); resolution distributed to acc_vaultwarden (zone above). NOT the
# `vault` record (the private Quartz SITE) — distinct peer, distinct name.
data "netbird_peer" "vaultwarden" { name = "vaultwarden" }

resource "netbird_dns_record" "vaultwarden" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "vaultwarden.manamesh.org"
  type    = "A"
  content = data.netbird_peer.vaultwarden.ip
}

# craig — Phase 8. Its sidecar enrolled in cycle C1 (peer `craig`), so this data-source
# lookup resolves. ONE name for both apps (the pod's nginx path-splits dashboard vs the
# download API); it is also the domain in the bot's DM download links (downloadDomain).
# Reachable on :443 via acc_craig -> scar_craig (policies.tf); resolution distributed to
# acc_craig (zone above).
data "netbird_peer" "craig" { name = "craig" }

resource "netbird_dns_record" "craig" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "craig.manamesh.org"
  type    = "A"
  content = data.netbird_peer.craig.ip
}

# jellyfin — the media server (ADR-0040). Its sidecar enrolled at the cycle-2 pod deploy (peer
# `jellyfin`), so this lookup resolves. Reachable on :443 via acc_jellyfin -> scar_jellyfin
# (policies.tf); resolution distributed to acc_jellyfin (zone above).
data "netbird_peer" "jellyfin" { name = "jellyfin" }

resource "netbird_dns_record" "jellyfin" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "jellyfin.manamesh.org"
  type    = "A"
  content = data.netbird_peer.jellyfin.ip
}

# kestra — workflow orchestration (ADR-0041), replacing the unused n8n. Its sidecar enrolled at the
# cycle-2 pod deploy (peer `kestra`), so this lookup resolves. Reachable on :443 via acc_kestra ->
# scar_kestra (policies.tf); resolution distributed to acc_kestra (zone above). Daniel-only.
data "netbird_peer" "kestra" { name = "kestra" }

resource "netbird_dns_record" "kestra" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "kestra.manamesh.org"
  type    = "A"
  content = data.netbird_peer.kestra.ip
}

# ytqueue — the YouTube download-job portal (ADR-0042). Its sidecar enrolled at the cycle-2 pod deploy
# (peer `ytqueue`), so this lookup resolves. Reachable on :443 via acc_ytqueue -> scar_ytqueue
# (policies.tf); resolution distributed to acc_ytqueue (zone above). Daniel's devices and Robin's.
data "netbird_peer" "ytqueue" { name = "ytqueue" }

resource "netbird_dns_record" "ytqueue" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "ytqueue.manamesh.org"
  type    = "A"
  content = data.netbird_peer.ytqueue.ip
}

# dndlog + vault — Phase 8 item 2, P4 cycle B: the site pods enrolled (P4.2 switch), so
# the lookups resolve. Single labels under the existing wildcard — no cert change.
# Path-routing carries every campaign under ONE name per audience: the policies
# (acc_dndlog/acc_vault -> :443) are the boundary, these records just name it.
data "netbird_peer" "dndlog" { name = "dndlog" }
data "netbird_peer" "vault" { name = "vault" }

resource "netbird_dns_record" "dndlog" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "dndlog.manamesh.org"
  type    = "A"
  content = data.netbird_peer.dndlog.ip
}

resource "netbird_dns_record" "vault" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "vault.manamesh.org"
  type    = "A"
  content = data.netbird_peer.vault.ip
}

# livekit — Phase 8 (ADR-0028). Its sidecar enrolled at the pod deploy (peer `livekit`),
# so this lookup resolves. The name serves DOUBLE duty: the wss signal URL in every
# avclient-livekit module config AND the address whose IP the server itself advertises
# as rtc.node_ip — both resolve to the same sidecar, :443 via nginx, :7881/:7882 direct
# (acc_livekit policies). Resolution distributed to acc_livekit (zone above).
data "netbird_peer" "livekit" { name = "livekit" }

resource "netbird_dns_record" "livekit" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "livekit.manamesh.org"
  type    = "A"
  content = data.netbird_peer.livekit.ip
}

# foundryvtt — ONE name on ONE shared sidecar identity since the single-vhost cutover
# (ADR-0052 amendment, 2026-07-23; peer enrolled at the #594 cutover deploy, verified
# serving BOTH worlds before this record landed). Whichever world is running owns the
# peer (exclusiveInstances guarantees never two); a stopped platform = offline
# persistent peer, record stays valid — DNS never flaps on a start, stop or world flip.
data "netbird_peer" "foundryvtt" { name = "foundryvtt" }

resource "netbird_dns_record" "foundryvtt" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "foundryvtt.manamesh.org"
  type    = "A"
  content = data.netbird_peer.foundryvtt.ip
}

# Legacy per-world names — SAME shared peer (Daniel 2026-07-23): the pod's nginx 301s
# them to foundryvtt.manamesh.org so pre-cutover bookmarks keep working. Alias records,
# not identities: reachability rides the existing acc_foundryvtt -> scar_foundryvtt:443
# grant (policies are IP-level, names are sugar), and the redirect answers exactly when
# a world is up — the same availability as the primary name.
resource "netbird_dns_record" "foundryvtt_legacy_pirates" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "pirates.manamesh.org"
  type    = "A"
  content = data.netbird_peer.foundryvtt.ip
}

resource "netbird_dns_record" "foundryvtt_legacy_avernus" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "avernus.manamesh.org"
  type    = "A"
  content = data.netbird_peer.foundryvtt.ip
}

# matrix — Phase 8 (ADR-0029). Its sidecar enrolled at the pod deploy (peer `matrix`),
# so this lookup resolves. ONE name carries the whole comms surface: synapse client
# API, the lk-jwt MatrixRTC token endpoint and both well-knowns ride :443 via the
# pod's nginx (acc_matrix policy) — and the name doubles as the homeserver's
# server_name, so user IDs are @x:matrix.manamesh.org (permanent). Resolution
# distributed to acc_matrix (zone above); callers resolve the SFU via acc_livekit.
data "netbird_peer" "matrix" { name = "matrix" }

resource "netbird_dns_record" "matrix" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "matrix.manamesh.org"
  type    = "A"
  content = data.netbird_peer.matrix.ip
}

# ntfy — Phase 9 (ADR-0033). Its sidecar enrolls at the pod deploy (peer `ntfy`), so this
# lookup resolves once it is up. Reachable on :443 via acc_ntfy -> scar_ntfy (policies.tf);
# resolution distributed to acc_ntfy (zone above). Gatus, the watch-tower, publishes to this name.
data "netbird_peer" "ntfy" { name = "ntfy" }

resource "netbird_dns_record" "ntfy" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "ntfy.manamesh.org"
  type    = "A"
  content = data.netbird_peer.ntfy.ip
}

# status — Phase 9 (ADR-0033, Increment 4). Its sidecar enrolls at the pod deploy (peer `status`),
# so this lookup resolves once it is up. Reachable on :443 via acc_status -> scar_status
# (policies.tf); resolution distributed to acc_status (zone above). nginx reverse-proxies Gatus.
data "netbird_peer" "status" { name = "status" }

resource "netbird_dns_record" "status" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "status.manamesh.org"
  type    = "A"
  content = data.netbird_peer.status.ip
}

# games — the games dashboard (ADR-0045 cycle 1). Its sidecar enrolled at the cycle-1 pod deploy
# (peer `games`), so this lookup resolves; the SAME data source feeds srv_acc_gamesctl's
# peers-managed membership (groups.tf). Reachable on :443 via acc_games -> scar_games
# (policies.tf); resolution distributed to acc_games (zone above).
data "netbird_peer" "games" { name = "games" }

resource "netbird_dns_record" "games" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "games.manamesh.org"
  type    = "A"
  content = data.netbird_peer.games.ip
}

# factorio — the Factorio server (ADR-0045 cycle 1). Its sidecar enrolled at the FIRST manual
# start (the manual-start class enrolls on first `up`, not at deploy); the persistent peer keeps
# this IP while the pod is stopped — offline-while-idle is the designed state, and an A-record to
# an offline peer is simply a connect-fail until someone starts it from the dashboard. Reachable
# on udp/34197 via acc_games -> scar_factorio (policies.tf).
data "netbird_peer" "factorio" { name = "factorio" }

resource "netbird_dns_record" "factorio" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "factorio.manamesh.org"
  type    = "A"
  content = data.netbird_peer.factorio.ip
}

# minecraft — the Minecraft server (ADR-0045 cycle 2). Its sidecar enrolled at the FIRST manual
# start (the manual-start class enrolls on first `up`, not at deploy — #431/#433's first start,
# 2026-07-03); the persistent peer keeps this IP while the pod is stopped — offline-while-idle
# is the designed state. Reachable on tcp/25565 via acc_games -> scar_minecraft (policies.tf);
# resolution distributed to acc_games (zone above).
data "netbird_peer" "minecraft" { name = "minecraft" }

resource "netbird_dns_record" "minecraft" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "minecraft.manamesh.org"
  type    = "A"
  content = data.netbird_peer.minecraft.ip
}

# map — the BlueMap world map (ADR-0045 cycle 2), served EXTERNAL-STATIC by the games pod's
# nginx (a second server_name on the SAME sidecar — no new peer): the MC pod renders into a
# shared host dir, so the map works while the (manual-start) server sleeps. Reachable on :443
# via the existing acc_games -> scar_games policy.
resource "netbird_dns_record" "map" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "map.manamesh.org"
  type    = "A"
  content = data.netbird_peer.games.ip
}

# nixcache — the estate nix binary cache on the msa2 HOST (ADR-0060; harmonia :5000, policy
# srv_acc_nixcache_tcp). A SERVICE name deliberately decoupled from the msa2 host record
# above: the substituter URL is the fleet-wide contract, so if the cache ever moves hosts
# only this record moves — no consumer edits. An S2S name is an ADR-0060-recorded deviation
# from the "H2S gets DNS" rule: laptop consumers ROAM, and off-mesh the name NXDOMAINs
# instantly (public DNS holds no service records) — the fastest possible "cache absent"
# signal, vs a raw mesh IP that would eat a connect-timeout on every foreign network.
resource "netbird_dns_record" "nixcache" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "nixcache.manamesh.org"
  type    = "A"
  content = data.netbird_peer.msa2.ip
}

# hub — the wall/desk dashboard (ADR-0062 context). Its sidecar enrolled at the PR-2b pod
# deploy (peer `hub`), so this lookup resolves. Reachable on :443 via acc_hub -> scar_hub
# (policies.tf); wallbee + nixmain already receive the zone via hosts/admin.
data "netbird_peer" "hub" { name = "hub" }

resource "netbird_dns_record" "hub" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "hub.manamesh.org"
  type    = "A"
  content = data.netbird_peer.hub.ip
}

# forge — the architecture forge on forgebee, on forgepi until 2026-11-09 (ADR-0070; the one pod
# living outside this monorepo, forgebee:app/forge). Its sidecar enrolled at the 2026-08-08 pod
# deploy (peer `forge`) and its state moved with the forge, so this lookup resolves. Reachable on :443 via acc_forge -> scar_forge
# (policies.tf); resolution distributed to acc_forge (zone above). TLS behind this name
# is issued on the forge's box — the ADR-0006 second issuer — so the Gatus probe on this name
# carries its own cert-expiry condition (the hello canary only proves msa2's copy).
data "netbird_peer" "forge" { name = "forge" }

resource "netbird_dns_record" "forge" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "forge.manamesh.org"
  type    = "A"
  content = data.netbird_peer.forge.ip
}

# manyfold — the 3D-model library (ADR-0086). Its sidecar enrolled at the pod landing (peer
# `manyfold`, 2026-09-13), so this lookup resolves. Reachable on :443 via acc_manyfold ->
# scar_manyfold (policies.tf); resolution distributed to acc_manyfold (zone above) — Daniel's and
# Robin's devices.
data "netbird_peer" "manyfold" { name = "manyfold" }

resource "netbird_dns_record" "manyfold" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "manyfold.manamesh.org"
  type    = "A"
  content = data.netbird_peer.manyfold.ip
}

# imagegen — ComfyUI on msa2's card (ADR-0088). Its sidecar enrolled at the pod landing (peer
# `imagegen`, 2026-09-17), so this lookup resolves. Reachable on :443 via acc_imagegen ->
# scar_imagegen (policies.tf); resolution distributed to acc_imagegen (zone above) — Daniel's own
# four devices.
data "netbird_peer" "imagegen" { name = "imagegen" }

resource "netbird_dns_record" "imagegen" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "imagegen.manamesh.org"
  type    = "A"
  content = data.netbird_peer.imagegen.ip
}

# authentik — the sign-in service (ADR-0090). Its sidecar enrolled at the pod landing (peer
# `authentik`), so this lookup resolves. TWO NAMES ON ONE PEER: the people's door (:443 via
# acc_authentik -> scar_authentik) and the administrator's (:8443 via acc_authentik_admin); nginx tells
# them apart by name and port (app/authentik/config/nginx.conf). Resolution distributed to acc_authentik
# (zone above); the admin stations resolve the zone through `admin` already.
data "netbird_peer" "authentik" { name = "authentik" }

resource "netbird_dns_record" "authentik" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "auth.manamesh.org"
  type    = "A"
  content = data.netbird_peer.authentik.ip
}

resource "netbird_dns_record" "authentik_admin" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "auth-admin.manamesh.org"
  type    = "A"
  content = data.netbird_peer.authentik.ip
}

# silverbullet — Markdown pages written together (ADR-0091). Its sidecar enrolled at the pod landing (peer
# `silverbullet`, 2026-09-28), so this lookup resolves. Reachable on :443 via acc_silverbullet ->
# scar_silverbullet (policies.tf); resolution distributed to acc_silverbullet (zone above).
data "netbird_peer" "silverbullet" { name = "silverbullet" }

resource "netbird_dns_record" "silverbullet" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "silverbullet.manamesh.org"
  type    = "A"
  content = data.netbird_peer.silverbullet.ip
}

# sb-research — the SilverBullet space "Research DE" on a hostname of its own (ADR-0091 decision 5;
# [[silverbullet-research-space]]; Daniel, 2026-09-29: "lets go with sb-research.manamesh.org (sb meaning
# silverbullet)"). A second name on the SAME peer and the same door: acc_silverbullet -> scar_silverbullet:443
# reaches it, the pod's nginx answers it on its one block, and SilverBullet decides by the name which space
# answers — the space is bound to this name in hosts/msa2/silverbullet-users.nix, which was landed FIRST:
# a name no space is bound to is answered by the space at /, Notes. Gatus asks this name which
# space answers (control/watchpi/gatus/config.yaml, `silverbullet-research`).
resource "netbird_dns_record" "sb_research" {
  zone_id = netbird_dns_zone.manamesh.id
  name    = "sb-research.manamesh.org"
  type    = "A"
  content = data.netbird_peer.silverbullet.ip
}
