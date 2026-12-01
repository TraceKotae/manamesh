# Groups (ADR-0013). Referenced by ID from setup keys (auto_groups) and policies
# (sources/destinations). Membership is seeded by setup keys at peer registration —
# EXCEPT capability groups with an explicit `peers` list (e.g. acc_gitlab), whose members
# are managed declaratively below (auto_groups can't reach an already-enrolled peer).
#
# EVERY group carries `lifecycle { create_before_destroy = true }` (blanket, 2026-07-25):
# NetBird refuses to delete a group that anything still references ("group has been linked
# to policy: …"), and tofu's DEFAULT ordering runs a removed group's destroy BEFORE the
# update that de-references it (update-vs-delete has no ordering rule upstream —
# terraform#32136) — the #595 foundry cleanup deadlocked the Pi's 5-min reconcile for ~42h
# exactly this way. CBD inverts that edge (referrers update first, destroy after) and is
# the ONE lifecycle flag recorded in STATE, so it still governs a group already deleted
# from config. Two rules follow:
#   - a NEW group copies the lifecycle line (and gets one reconcile tick to record it
#     before it may be removed again);
#   - NEVER add CBD and remove the group in the same PR — a destroy obeys the flag
#     recorded at the LAST apply, not the one in the diff (service-offboarding.md §3).
#
# Every `peers` list is wrapped in `sort([...])` (2026-07-25): the NetBird API returns group
# members sorted by peer id (xid ⇒ creation order), while an author-ordered list renders a
# PERMANENT reorder diff — the reconcile ran "diff detected → apply(no-op)" on every 5-min
# tick forever, and the daily drift plan exit-2-failed on pure noise. sort() makes the
# rendered value match the API order for good; keep writing entries in logical order with
# their comments (the sort is render-time only).

# --- Identity groups: what a peer IS (exactly one per peer) ---
resource "netbird_group" "host_msa2" {
  name = "host_msa2"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "host_nas" {
  name = "host_nas"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "host_kopia" {
  name = "host_kopia"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "host_nixci" { # dedicated CI host (standalone repo manamesh/nixci on msa2's GitLab — ADR-0070 §4; ADR-0057)
  name = "host_nixci"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "host_probepi" { # Pi-3 printers' peer on the smart-home Wi-Fi, VLAN 31 (standalone repo architecture/probepi on the forge; ADR-0093)
  name = "host_probepi"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "host_forgebee" { # Beelink MINI-S13 that takes over the forge from forgepi (standalone repo manamesh/forgebee on msa2's GitLab, ADR-0070 §4; [[forge-beelink]])
  name = "host_forgebee"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "host_wallbee" { # Beelink MINI-S13 that takes over the wall from wallpi and Gatus from watchpi (standalone repo architecture/wallbee on the forge; [[pi-consolidation]])
  name = "host_wallbee"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "hosts" { # aggregate; every host_* also joins it
  name = "hosts"
  lifecycle { create_before_destroy = true }
}

resource "netbird_group" "frd_me_nixmain" { # admin workstation identity
  name = "frd_me_nixmain"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "frd_me_watchpi" { # watch-tower Pi (Gatus, and the terraform runner until forgebee took that over on 2026-11-11; NOT admin — off the deploy/host-SSH path). Renamed in place from frd_me_rpi5 at the retire step (ADR-0076 decision 6; provider updates name without replace, verified v0.0.9 source)
  name = "frd_me_watchpi"
  lifecycle { create_before_destroy = true }
}
moved {
  from = netbird_group.frd_me_rpi5
  to   = netbird_group.frd_me_watchpi
}

# Friend machines (ADR-0013): one identity group per HUMAN DEVICE — the unit of
# per-machine revocation. Identity ONLY, never a policy source: capability is granted by
# appending the enrolled peer to acc_<svc>.peers (new-user-onboarding.md, PR-2), so these
# stay attribute-less (no `peers`) and never fight their key's seed on reconcile.
# First friend: Robin, three devices (2026-06-11), Nextcloud audience.
resource "netbird_group" "frd_robin_mainpc" { # Robin's Windows PC
  name = "frd_robin_mainpc"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "frd_robin_ipad" { # Robin's iPad
  name = "frd_robin_ipad"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "frd_robin_pixel6" { # Robin's Pixel 6 (Android)
  name = "frd_robin_pixel6"
  lifecycle { create_before_destroy = true }
}
# Daniel's Pixel 6 (2026-06-12) — same model as Robin's: the controlled twin for the
# oriole Android-DNS investigation, and his personal mobile access after. NOTE: Pixel 6s
# enroll as the board codename "oriole" — the peer is RENAMED to daniel-pixel6 right at
# enrollment (runtime act) so the by-name peer lookups stay unique.
resource "netbird_group" "frd_me_pixel6" {
  name = "frd_me_pixel6"
  lifecycle { create_before_destroy = true }
}
# Daniel's Pixel 11 Pro (2026-12-01, [[pixel11pro-on-mesh]]) — the Pixel 6's successor, a device
# of its own (new-user-onboarding.md §7). Identity only, like every frd_* group: its grants land by
# the peer's name once it has enrolled with its setup key. It reports its codename "grizzly" as
# its hostname; the peer is renamed daniel-pixel11pro at enrollment, as the Pixel 6's was.
resource "netbird_group" "frd_me_pixel11pro" {
  name = "frd_me_pixel11pro"
  lifecycle { create_before_destroy = true }
}
# kira-* — the SECOND FRIEND (2026-06-13). Her first PC, DESKTOP-EXAMPLE2 (frd_kira_mainpc),
# left the mesh on 2026-11-13 when it passed to someone else ([[kira-new-pc]]): its grants,
# lookup, group, key and output in one change, the peer deleted after it applied. Her new PC:
# identity only, like every frd_* group — a regular player's seat at the D&D table (acc_dndlog +
# acc_foundryvtt + acc_livekit, ADR-0028) lands declaratively in PR-2 once the PC has enrolled and
# its peer name is known; until then the device is INERT.
resource "netbird_group" "frd_kira_newmainpc" { # Kira's new PC
  name = "frd_kira_newmainpc"
  lifecycle { create_before_destroy = true }
}

# sven-* — the THIRD FRIEND (2026-07-03; new-user-onboarding.md): the minecraft audience
# (ADR-0045 cycle 2 gate). Identity only, like every frd_* group.
resource "netbird_group" "frd_sven_mainpc" { # Sven's Windows PC
  name = "frd_sven_mainpc"
  lifecycle { create_before_destroy = true }
}

# mum-* — the FOURTH FRIEND (2026-07-11; new-user-onboarding.md): Daniel's mum Margaret, the
# Nextcloud audience — her Android phone and her laptop. Identity only, like every frd_* group —
# capability lands declaratively in PR-2 (acc_nextcloud.peers) once a device enrolls.
# NOTE: the mesh slug is "mum" but her Nextcloud account uid is "margaret" — group slug ≠ account
# uid (the robin→roberta precedent; the slug is just the per-machine revocation unit).
resource "netbird_group" "frd_mum_phone" { # Margaret's Android phone
  name = "frd_mum_phone"
  lifecycle { create_before_destroy = true }
}
# megbook — her laptop (HP OmniBook 7 17, 2026-10-21), the Yoga's successor. A replacement machine is
# a fresh device (new-user-onboarding.md §7), so it has an identity of its own; the Yoga's,
# frd_mum_laptop, went with the Yoga's decommission ([[meglaptop-decommission]]).
resource "netbird_group" "frd_mum_megbook" { # Margaret's HP OmniBook ("megbook")
  name = "frd_mum_megbook"
  lifecycle { create_before_destroy = true }
}
# Daniel's OWN PC, Windows side ("WinMain"), 2026-06-14 — the dual-boot twin of nixmain
# (NixOS = the admin workstation): same physical host, separate OS install, so a separate
# peer that is offline whenever Daniel is booted into NixOS. Identity only like every frd_*
# group; capability lands declaratively in PR-2 (acc_* .peers) once "winmain" is enrolled.
# Deliberately NOT admin — host-SSH stays confined to the hardened NixOS side (least
# privilege, new-user-onboarding.md).
resource "netbird_group" "frd_me_winmain" { # Daniel's Windows PC ("WinMain"), nixmain's dual-boot twin
  name = "frd_me_winmain"
  lifecycle { create_before_destroy = true }
}
# Daniel's NixOS laptop, mesh peer "nixsurfer" (2026-06-21) — a SEPARATE physical machine from the
# nixmain/WinMain dual-boot desktop, so it can be online ALONGSIDE them. It REPLACED the Arch install
# "archsurfer" via an in-place OS rebuild on the same hardware (fresh OS = fresh WireGuard identity =
# a new peer; the WinMain-vs-nixmain precedent). Friend contract like every personal device (frd_me_*):
# identity ONLY at enrolment, and admin was WITHHELD then — since 2026-09-20 this peer is the estate's
# SECOND admin station and is named in admin.peers below (ADR-0089), and since 2026-10-02 it holds
# every group nixmain holds (that ADR's amendment). Capability is the acc_* .peers appends below
# (granted in PR-2, the approval gate).
resource "netbird_group" "frd_me_nixsurfer" { # Daniel's NixOS laptop (was archsurfer/Arch)
  name = "frd_me_nixsurfer"
  lifecycle { create_before_destroy = true }
}

# milo-* — the FIFTH FRIEND (2026-09-12; new-user-onboarding.md): one laptop, the D&D
# table audience (acc_foundryvtt + acc_livekit, ADR-0028). Identity only, like every frd_*
# group — capability lands declaratively in PR-2 (both acc_* .peers) once the laptop has
# enrolled and its peer name is known; until then the device is INERT.
resource "netbird_group" "frd_milo_laptop" { # Milo's laptop
  name = "frd_milo_laptop"
  lifecycle { create_before_destroy = true }
}

# jonas-* — the SIXTH FRIEND (2026-10-25; new-user-onboarding.md): one PC, a player's seat at the
# D&D table (acc_dndlog + acc_foundryvtt + acc_livekit, ADR-0028). Identity only, like every
# frd_* group — capability lands declaratively in PR-2 (the three acc_* .peers) once the PC has
# enrolled and its peer name is known; until then the device is INERT.
resource "netbird_group" "frd_jonas_mainpc" { # Jonas's PC
  name = "frd_jonas_mainpc"
  lifecycle { create_before_destroy = true }
}

# yuki-* — the SEVENTH FRIEND (2026-11-13; new-user-onboarding.md): one Windows PC, a player's seat
# at the D&D table (acc_dndlog + acc_foundryvtt + acc_livekit, ADR-0028). Identity only, like every
# frd_* group — capability lands declaratively in PR-2 (the three acc_* .peers) once the PC has
# enrolled and its peer name is known; until then the device is INERT.
resource "netbird_group" "frd_yuki_mainpc" { # Yuki's Windows PC
  name = "frd_yuki_mainpc"
  lifecycle { create_before_destroy = true }
}

# --- Capability groups: what a peer MAY REACH (policy sources; suffix = target) ---
resource "netbird_group" "srv_acc_nas_nfs" { # -> host_nas:2049
  name = "srv_acc_nas_nfs"
  lifecycle { create_before_destroy = true }
}
# srv_acc_kopia -> host_kopia:51515 — the kopia repo's clients. Seeded by the msa2, nas and forgepi
# setup keys until forgebee, the forge's box from 2026-11, enrolled without it (auto_groups are not
# retroactive): DECLARED membership since then, the srv_acc_gitlab lesson — the three members the
# applier's state recorded at its 19:14Z write of 2026-11-09, and forgebee ([[forge-on-beelink]]).
# forgepi left with its retirement ([[forgepi-retired]]). wallbee joined on 2026-11-12 for the
# watch-tower's mesh identity, the one source it snapshots ([[watchtower-identity-backup]]) — its
# host peer only: Gatus's pod, under the `watchpi` peer, reaches no kopia.
data "netbird_peer" "forgebee" { name = "forgebee" } # host peer; enrolled 2026-11-09 ([[beelinks-on-mesh]])
resource "netbird_group" "srv_acc_kopia" {
  name = "srv_acc_kopia"
  peers = sort([
    data.netbird_peer.msa2.id,     # the orchestrator's own snapshots (data source in dns.tf)
    data.netbird_peer.nas.id,      # the NAS-resident client (data source in dns.tf)
    data.netbird_peer.forgebee.id, # the forge's snapshots, root@forgebee:/var/lib/gitlab
    data.netbird_peer.wallbee.id,  # the watch-tower's identity, root@wallbee (data source below, at srv_acc_forge)
  ])
  lifecycle { create_before_destroy = true }
}
# admin — who may SSH the estate (admin_tcp, policies.tf). DECLARED membership since 2026-09-20
# (ADR-0089). nixmain was a member only because its one-off setup key seeded it, and a setup key
# never reaches a peer that is ALREADY enrolled — so nixsurfer could not have joined that way.
# ⚠ A `peers` list makes tofu own the WHOLE membership: read the LIVE list before editing this
# (measured 2026-09-20 via GET /api/groups: nixmain alone, peers_count=1), because a member the
# list omits is stripped on the next reconcile — the srv_acc_whisper lesson, recorded below.
# An admin station holds every group the other one holds (ADR-0089, amended 2026-10-02): a peer
# added here also joins each group `grep -n 'data.netbird_peer.nixmain.id' groups.tf` lists, and a
# peer removed here leaves them all. acc_exit stays closed to both. No gate job checks this.
resource "netbird_group" "admin" { # -> hosts:22
  name = "admin"
  peers = sort([
    data.netbird_peer.nixmain.id,
    # The second admin station (ADR-0089): the Linux seat for estate work while NixMain is booted
    # into Windows. Its admin SSH key lives inside a YubiKey-opened credential store on the Surface
    # (nixsurfer's own ADR-0022), so this membership grants the mesh PATH only — the login still
    # needs a key that does not exist on that disk until Daniel touches the key.
    data.netbird_peer.me_nixsurfer.id,
  ])
  lifecycle { create_before_destroy = true }
}
# acc_gitlab -> scar_gitlab:443 (GitLab web/API/registry). DECLARATIVE membership (the
# Phase-5.2 decision the policies/dns comments deferred): already-enrolled peers join here,
# since auto_groups only seed at enrollment. `peers` is optional+computed in provider 0.0.9,
# so this manages ONLY acc_gitlab; setup-key-seeded groups (which omit `peers`) are untouched.
data "netbird_peer" "nixmain" { name = "nixmain" }
resource "netbird_group" "acc_gitlab" {
  name = "acc_gitlab"
  peers = sort([
    data.netbird_peer.nixmain.id,      # admin workstation (use + administer)
    data.netbird_peer.robin_mainpc.id,  # Robin's PC — Developer on pirate-campaign + descent-into-avernus (hosts/msa2/gitlab-users.nix)
    data.netbird_peer.me_winmain.id,   # Daniel's WinMain (his GitLab account, from the Windows desktop)
    data.netbird_peer.me_nixsurfer.id, # Daniel's nixsurfer laptop (his GitLab account, from NixOS)
  ])
  lifecycle { create_before_destroy = true }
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
# RE-ENROLLED 2026-08-24 after a factory reset. A wipe means a fresh WireGuard identity,
# so it came back as a NEW peer (100.94.150.6 -> 100.94.224.8) — but the DEVICE changed
# and the access did not: this by-name lookup is what carried all 11 acc_* grants across,
# and the swap needed NO config change at all. One reconcile added the new id to every
# acc_*.peers AND stripped the old peer, because those lists are declarative. Procedure
# (and the applier-stop that keeps Robin's "oriole" safe meanwhile): new-user-onboarding.md §7.
data "netbird_peer" "daniel_pixel6" { name = "daniel-pixel6" }
# Daniel's Pixel 11 Pro — enrolled 2026-12-01 with its one-off key (frd_me_pixel11pro, inert at
# enrollment and tied to no NetBird user). It came up as the peer "Pixel 11 Pro" — its hostname is the
# codename "grizzly" — and it was renamed by id to daniel-pixel11pro under an applier hold, so this
# lookup stays unique ([[pixel11pro-on-mesh]]). It holds the Pixel 6's grants but acc_kestra, at
# Daniel's word: "same scopes as the pixel 6 but without kestra".
data "netbird_peer" "daniel_pixel11pro" { name = "daniel-pixel11pro" }
# Kira's first PC ("DESKTOP-EXAMPLE2", enrolled 2026-06-13) left the mesh on 2026-11-13 when it
# passed to someone else ([[kira-new-pc]]): lookup, group, key and grants in one change, the peer
# deleted after it applied (new-user-onboarding.md §7).
# Her new PC — enrolled 2026-11-13 (PR-2 of [[kira-new-pc]]), a regular player's seat at the D&D table.
# Peer name is the device-reported hostname, exact case (the GitHubPi lesson): the Windows PC came up
# as "Kira-PC", unique on the mesh by name, case and dns_label, inert at enrollment (All +
# frd_kira_newmainpc only) and passing acc_baseline (Win11 10.0.26300.9974 / NB 0.83.1), verified via
# the peers API. The one-off key read used_times 1, last used 15 ms after the peer's last_login — spent
# by this enrollment and nobody else's.
data "netbird_peer" "kira_newmainpc" { name = "Kira-PC" }

# Sven's Windows PC — enrolled live 2026-07-03 (new-user-onboarding.md §3; the frd-sven-mainpc
# key). Peer name = the machine hostname, exact case (the GitHubPi lesson).
data "netbird_peer" "sven_mainpc" { name = "SVStation" }
# Daniel's WinMain — the Windows side of his dual-boot PC, enrolled 2026-06-14 as "WinMain"
# (100.94.194.89; in frd_me_winmain only at enrollment, inert). PR-2 of its onboarding grants the
# audience Daniel chose (no admin, no n8n/craig). WinMain and nixmain (the NixOS side) are separate
# peers that never run at once. No *-users.nix half: WinMain is Daniel's own device and his app
# accounts already exist — this is mesh reach only.
data "netbird_peer" "me_winmain" { name = "WinMain" }
# Daniel's NixOS laptop — enrolled 2026-06-21 as "nixsurfer" (100.94.87.62; it replaced the Arch
# "archsurfer" install on the same machine via an OS rebuild). A SEPARATE physical machine from the
# nixmain/WinMain dual-boot desktop, so it can be online alongside them. Granted the same audience
# archsurfer had: nextcloud, gitlab, matrix, livekit. No *-users.nix half — Daniel's own device,
# his app accounts already exist, so this is mesh reach only (the WinMain precedent).
data "netbird_peer" "me_nixsurfer" { name = "nixsurfer" }
# Fourth friend, Daniel's mum Margaret — enrolled 2026-07-11 (PR-2 of her onboarding), the
# Nextcloud audience. Peer names are the device-reported hostnames, exact case (the GitHubPi
# lesson): the Android phone came up as "android-example", unique on the mesh, inert (All + frd_mum_phone
# only) and passing acc_baseline at enrollment (Android 15 / NB 0.71.0), verified via the peers API.
# The Yoga ("meglaptop"), her laptop until megbook's handover, left the mesh with its decommission
# ([[meglaptop-decommission]]): lookup, group, key and grants in one change, the peer deleted after it
# applied (new-user-onboarding.md §7).
data "netbird_peer" "mum_phone" { name = "android-example" }
# Her new laptop megbook (HP OmniBook 7 17), enrolled 2026-10-21 20:04:53Z with the one-off key
# mum_megbook ([[megbook-install]]): the peer is its hostname "megbook", unique on the mesh by name and
# dns_label, inert at enrollment (All + frd_mum_megbook only) and passing acc_baseline (NixOS 26.05,
# kernel 6.18.56 / NB 0.71.4), verified via the peers API. Its key read used_times 1, last used 0.26 s
# after the peer's last_login — spent by this enrollment and nobody else's.
data "netbird_peer" "mum_megbook" { name = "megbook" }
# Fifth friend Milo — enrolled 2026-09-12 (PR-2 of his onboarding), the D&D table audience.
# Peer name is the device-reported hostname, exact case (the GitHubPi lesson): the Windows laptop
# came up as "MiloLaptop", unique on the mesh by name, case and dns_label, inert at enrollment
# (All + frd_milo_laptop only) and passing acc_baseline (Win11 10.0.26200.9168 / NB 0.78.1),
# verified via the peers API. His one-off key read used_times 1 at the same second as the peer's
# last_login — spent by this enrollment and nobody else's.
data "netbird_peer" "milo_laptop" { name = "MiloLaptop" }
# Sixth friend Jonas — enrolled 2026-10-25 (PR-2 of his onboarding), a player's seat at the D&D table.
# Peer name is the device-reported hostname, exact case (the GitHubPi lesson): the Windows PC came up
# as "JonasPC", unique on the mesh by name, case and dns_label, inert at enrollment (All +
# frd_jonas_mainpc only) and passing acc_baseline (Win11 10.0.26200.9711 / NB 0.81.4), verified via the
# peers API. His one-off key read used_times 1 in the same second as the peer's last_login — spent by
# this enrollment and nobody else's.
data "netbird_peer" "jonas_mainpc" { name = "JonasPC" }
# Seventh friend Yuki — enrolled 2026-11-13 (PR-2 of the onboarding), a player's seat at the D&D table.
# Peer name is the device-reported hostname, exact case (the GitHubPi lesson): the Windows PC came up
# as "DESKTOP-EXAMPLE", unique on the mesh by name, case and dns_label, inert at enrollment (All +
# frd_yuki_mainpc only) and passing acc_baseline (Win11 10.0.26200.9974 / NB 0.83.1), verified via the
# peers API. The one-off key read used_times 1, last used 11 ms after the peer's last_login — spent by
# this enrollment and nobody else's.
data "netbird_peer" "yuki_mainpc" { name = "DESKTOP-EXAMPLE" }

resource "netbird_group" "acc_nextcloud" {
  name = "acc_nextcloud"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.robin_ipad.id,
    data.netbird_peer.robin_pixel6.id,
    data.netbird_peer.robin_mainpc.id,
    data.netbird_peer.daniel_pixel6.id,     # the oriole-DNS-debug twin + Daniel's mobile NC access
    data.netbird_peer.daniel_pixel11pro.id, # Daniel's Pixel 11 Pro (mobile NC access)
    data.netbird_peer.me_winmain.id,        # Daniel's WinMain (desktop Nextcloud access)
    data.netbird_peer.me_nixsurfer.id,      # Daniel's nixsurfer laptop (Nextcloud web/sync from NixOS)
    data.netbird_peer.mum_phone.id,         # mum's Android phone (Margaret)
    data.netbird_peer.mum_megbook.id,       # mum's NixOS laptop, megbook (Margaret)
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_gitlab -> scar_gitlab:443 (Phase 7 / ADR-0025) — SERVER-only GitLab reach for msa2: the
# monorepo mirror's `git push` and API reads against gitlab.manamesh.org (the same sidecar peer
# serves registry.manamesh.org by SNI; the `docker pull` of custom images at pod-deploy time that
# was this grant's other job retired 2026-09-04 — [[registry-machinery-retire]]). Declarative membership (msa2 enrolled long ago; auto_groups can't retag it) via the
# data source declared in dns.tf. Humans stay on acc_gitlab — never conflated (ADR-0013).
resource "netbird_group" "srv_acc_gitlab" {
  name = "srv_acc_gitlab"
  peers = sort([
    data.netbird_peer.msa2.id,
    # the obsidianai bot pod — clone/pull/push the vault repos over the mesh
    # (ADR-0030). Post-enrollment append: the setup key can't seed a peers-managed
    # group (the srv_acc_whisper lesson), so it lands here once the peer exists.
    data.netbird_peer.obsidianai.id,
    # the kestra worker — the taskmesh flow clones/pushes the task-hub repo on
    # gitlab.manamesh.org from the worker JVM (ADR-0044; the sidecar netns is what
    # reaches GitLab, the matrix-notify precedent). Post-enrollment append (the
    # srv_acc_matrix/srv_acc_tts pattern): the kestra key seeds only scar_kestra.
    data.netbird_peer.kestra.id,
    # forgebee's self-update — the box that hosts the forge since 2026-11-09: it pulls
    # manamesh/forgebee from msa2's GitLab over a read-only deploy token, and its flake reads
    # estate-lib's copy there (ADR-0070 §4: msa2 gates the forge box's config, and this grant is
    # that sentence's mesh half; ADR-0096; [[forgebee-updates-itself]]). Post-enrollment append:
    # the setup key can't seed a peers-managed group.
    data.netbird_peer.forgebee.id,
    # nixci: its runner's `forgebee-gate` lane — instance runner `nixci-runner`, tag `nix` —
    # long-polls msa2's GitLab for forgebee's gate jobs (ADR-0070 §4/§5 as revised 2026-08-08:
    # architecture gates on nixci), and its self-update pulls manamesh/nixci from there; nixci's
    # own gate runs on msa2's `nixci-gate` lane since 2026-11-14. Peers-managed append.
    data.netbird_peer.nixci.id,
    # the silverbullet-sync worker — fetches and pushes a vault repo and its SilverBullet twin,
    # git and Git LFS over HTTPS (ADR-0092). Post-enrollment append, the obsidianai lesson above:
    # its key seeds scar_silverbullet_sync alone.
    data.netbird_peer.silverbullet_sync.id,
    # the SilverBullet pod — its server commits and pushes a space whose folder is a clone of a
    # vault's twin repo, git and Git LFS over HTTPS (ADR-0091 decision 9,
    # [[silverbullet-gitlab-route]]). The grant is the SERVER's: the pod's nginx refuses a
    # writer's /.proxy to both names on GitLab's peer, and the gate takes those names from dns.tf
    # (app/silverbullet/proxy-refusal-check.nix). Post-enrollment append, the obsidianai lesson
    # above: its key seeds scar_silverbullet alone (data source in dns.tf).
    data.netbird_peer.silverbullet.id,
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_whisper -> scar_whisper:8000 — RE-ADDED 2026-06-13 by obsidianai (ADR-0030), the
# "future mesh consumer" the 2026-06-12 retirement anticipated. The dnd-worker peer that
# originally held this was retired with the watcher pod (ADR-0027 — pipeline jobs reach
# whisper via the local manamesh-ci docker alias, never the mesh); obsidianai is a pure
# mesh CLIENT and transcribes voice messages over this grant. Attribute-less, seeded
# solely by the obsidianai key's auto_groups (the srv_acc_livekit pattern — never
# half-manage via `peers`, or the reconcile strips the seed within ~5 min).
resource "netbird_group" "srv_acc_whisper" {
  name = "srv_acc_whisper"
  lifecycle { create_before_destroy = true }
}

# acc_craig -> scar_craig:443 (Phase 8) — GENERAL Craig access: the dashboard (Discord-OAuth
# login), the bot's DM download links (/rec/<id>?key=...) and manual cook/downloads. Mesh-only is
# the FEATURE (Daniel, 2026-06-11): the bot records on any Discord guild (pure egress), but only
# mesh members fetch recordings. Declarative membership like acc_nextcloud (auto_groups can't
# retag the already-enrolled nixmain); append friend peers as they land. Box/infra admin stays on
# admin -> hosts:22, never conflated (ADR-0013).
resource "netbird_group" "acc_craig" {
  name = "acc_craig"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.me_nixsurfer.id, # the second admin station (ADR-0089, amended 2026-10-02) — the dashboard and downloads, as on nixmain
  ])
  lifecycle { create_before_destroy = true }
}

# acc_dndlog -> scar_dndlog:443 (Phase 8 item 2, P4) — the PLAYER-facing campaign sites:
# dndlog.manamesh.org serves the avernus + pirates Quartz vaults (session notes, shared
# world wiki) path-routed under one name. Daniel-only at birth; PLAYERS join here as they
# onboard — one reviewed peer-append per person (the acc_nextcloud/Robin pattern, ADR-0002
# approval-as-code). Deliberately DISJOINT from acc_vault below: a dndlog member never
# implicitly sees the private vault.
resource "netbird_group" "acc_dndlog" {
  name = "acc_dndlog"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.me_winmain.id,       # Daniel's WinMain (DM reads the player campaign sites)
    data.netbird_peer.me_nixsurfer.id,     # the second admin station (ADR-0089, amended 2026-10-02) — reads the campaign sites the publish jobs write
    data.netbird_peer.sven_mainpc.id,    # Sven reads both campaign sites (2026-09-12, after his table seat)
    data.netbird_peer.milo_laptop.id,    # Milo reads both campaign sites (2026-09-12, after his table seat)
    data.netbird_peer.jonas_mainpc.id,       # Jonas reads both campaign sites (2026-10-25, with his table seat)
    data.netbird_peer.yuki_mainpc.id,       # Yuki reads both campaign sites (2026-11-13, with the table seat)
    data.netbird_peer.kira_newmainpc.id, # Kira reads both campaign sites (2026-11-13, her new PC)
    data.netbird_peer.robin_mainpc.id,      # Robin reads both campaign sites (2026-09-12): all three of her
    data.netbird_peer.robin_ipad.id,        #   devices, Daniel's choice — per person, like her nextcloud/livekit
    data.netbird_peer.robin_pixel6.id,      #   grants, not per seat like acc_foundryvtt
  ])
  lifecycle { create_before_destroy = true }
}

# acc_vault -> scar_vault:443 (Phase 8 item 2, P4) — Daniel's PRIVATE vault site:
# vault.manamesh.org serves avernus-dm-vault (DM prep, session analyses, table dynamics)
# and the meeting-minutes summaries. This group stays Daniel's devices ONLY — never
# players (the analyses discuss the table); the P4 gate proves an out-group peer
# connect-fails.
resource "netbird_group" "acc_vault" {
  name = "acc_vault"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.me_winmain.id,   # Daniel's WinMain (private vault — Daniel's devices only)
    data.netbird_peer.me_nixsurfer.id, # Daniel's nixsurfer laptop (the second admin station, ADR-0089 — its mesh identity opens only with his YubiKey)
  ])
  lifecycle { create_before_destroy = true }
}

# acc_vaultwarden -> scar_vaultwarden:443 (password manager) — Daniel's PRIVATE password vault: the
# Vaultwarden web vault + Bitwarden-client API. Daniel's devices ONLY (nixmain + daniel-pixel6 +
# daniel-pixel11pro + winmain + nixsurfer) — it holds EVERY credential he has, so this takes the acc_vault
# posture, NEVER friend-facing; friends are NEVER added here. The Pixel is in FROM BIRTH (a password
# manager must reach every device he logs in from — that is the whole point). Declarative membership
# (all peers enrolled long ago; auto_groups can't retag them) via the data sources declared above for
# acc_nextcloud. NOTE the name disambiguates from acc_vault (the private Quartz SITE, scar_vault) —
# distinct service, distinct group; do not conflate.
resource "netbird_group" "acc_vaultwarden" {
  name = "acc_vaultwarden"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.daniel_pixel6.id,     # the password vault on his phone (mobile autofill — the whole point)
    data.netbird_peer.daniel_pixel11pro.id, # the same on his Pixel 11 Pro
    data.netbird_peer.me_winmain.id,        # Daniel's WinMain (desktop password client)
    data.netbird_peer.me_nixsurfer.id,      # Daniel's nixsurfer laptop (password client from NixOS; archsurfer retired in #279)
  ])
  lifecycle { create_before_destroy = true }
}

# acc_jellyfin -> scar_jellyfin:443 (media server) — the Jellyfin web UI + the native clients'
# streaming/API, for Daniel's devices (nixmain + daniel-pixel6 + daniel-pixel11pro + winmain + nixsurfer, all in from birth:
# a media server is watched per-person from any device) and, since 2026-11-28, Robin's three — Daniel:
# "Robins phone and pc gets access to jellyfin and ytqueue", "Robins ipad joins ytqueue and jellyfin"
# ([[robin-media-exit-optin]]). A person is a reviewed peers-append here PLUS a Jellyfin account of
# their own, made in the app by root, its only administrator (ADR-0040's amendment of 2026-12-01;
# app/jellyfin/README.md «Access») — and their playback device must run NetBird. Declarative membership (all peers enrolled long ago; auto_groups can't retag them)
# via the data sources declared above for acc_nextcloud.
resource "netbird_group" "acc_jellyfin" {
  name = "acc_jellyfin"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.daniel_pixel6.id,     # Jellyfin on his phone (a key playback device)
    data.netbird_peer.daniel_pixel11pro.id, # the same on his Pixel 11 Pro
    data.netbird_peer.me_winmain.id,        # Daniel's WinMain (desktop client)
    data.netbird_peer.me_nixsurfer.id,      # Daniel's nixsurfer laptop (client from NixOS)
    data.netbird_peer.robin_pixel6.id,       # Robin's phone (peer "oriole")
    data.netbird_peer.robin_ipad.id,         # Robin's iPad
    data.netbird_peer.robin_mainpc.id,       # Robin's PC (RobinsPC)
  ])
  lifecycle { create_before_destroy = true }
}

# acc_ytqueue -> scar_ytqueue:443 (the YouTube download-job portal, ADR-0042) — the YTPTube queue UI +
# REST API (job submission), for Daniel's devices (nixmain + daniel-pixel6 + daniel-pixel11pro + winmain + nixsurfer) and,
# since 2026-11-28, Robin's three (Daniel; ADR-0042's amendment of that date, [[robin-media-exit-optin]]).
# YTPTube runs without a login here (YTP_DISABLE_AUTH), so the mesh (this group) IS the auth gate, and
# every member shares the one queue and history with the same rights — submit, cancel, remove records,
# edit presets and tasks; delete no file (app/ytqueue/README.md «Access»). Feeds jellyfin's libraries +
# nextcloud via the tank/media/<target>/ subtree. Declarative membership (all peers enrolled long ago;
# auto_groups can't retag them) via the data sources declared above for acc_nextcloud.
resource "netbird_group" "acc_ytqueue" {
  name = "acc_ytqueue"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.daniel_pixel6.id,     # queue a video from his phone (share-to-download)
    data.netbird_peer.daniel_pixel11pro.id, # the same from his Pixel 11 Pro
    data.netbird_peer.me_winmain.id,        # Daniel's WinMain (desktop submission)
    data.netbird_peer.me_nixsurfer.id,      # Daniel's nixsurfer laptop (submission from NixOS)
    data.netbird_peer.robin_pixel6.id,       # Robin's phone (peer "oriole")
    data.netbird_peer.robin_ipad.id,         # Robin's iPad
    data.netbird_peer.robin_mainpc.id,       # Robin's PC (RobinsPC)
  ])
  lifecycle { create_before_destroy = true }
}

# acc_kestra -> scar_kestra:443 (workflow orchestration, ADR-0041) — Daniel's PERSONAL automation engine:
# the Kestra UI / REST API / mesh-internal webhook triggers. Daniel's devices ONLY (nixmain + daniel-pixel6
# + nixsurfer) — Kestra holds his automation flows + secret references, so this takes the acc_vault posture
# (the acc_vaultwarden class), NEVER friend-facing; friends are NEVER added here. Replaces n8n
# (retired in parallel). Kestra's OUTBOUND mesh reach (to nextcloud/matrix/gitlab pods, per flow) is a
# separate, per-flow grant, added on demand (app/kestra/README.md "Access"). Declarative membership (all
# peers enrolled long ago; auto_groups can't retag them) via the data sources declared above for acc_nextcloud.
resource "netbird_group" "acc_kestra" {
  name = "acc_kestra"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.daniel_pixel6.id,
    data.netbird_peer.me_nixsurfer.id, # Daniel's nixsurfer laptop (Kestra UI/API from NixOS — his device; friends NEVER here)
  ])
  lifecycle { create_before_destroy = true }
}

# acc_livekit -> scar_livekit (Phase 8) — the estate A/V audience: everyone who joins a
# Foundry session's voice/video (and later Element/Synapse calls — same SFU, same group).
# THREE ports under one capability: 443 (wss signal via the pod nginx) + 7881/7882 (ICE
# tcp fallback / udp media mux, DIRECT to the sidecar — no nginx in the media path,
# ADR-0028). Robin joins with ALL devices from birth (she already passed the acc_baseline
# floors at Nextcloud onboarding): A/V is per-person, not per-seat — she may sit at the
# table from any of them.
resource "netbird_group" "acc_livekit" {
  name = "acc_livekit"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.daniel_pixel6.id,
    data.netbird_peer.daniel_pixel11pro.id, # Daniel's Pixel 11 Pro (calls through Element X)
    data.netbird_peer.robin_mainpc.id,
    data.netbird_peer.robin_ipad.id,
    data.netbird_peer.robin_pixel6.id,
    data.netbird_peer.me_winmain.id,       # Daniel's WinMain (at-the-table A/V)
    data.netbird_peer.me_nixsurfer.id,     # Daniel's nixsurfer laptop (at-the-table A/V from NixOS)
    data.netbird_peer.sven_mainpc.id,    # in-Foundry A/V for the third player (2026-09-12)
    data.netbird_peer.milo_laptop.id,    # in-Foundry A/V for the fourth player (2026-09-12)
    data.netbird_peer.jonas_mainpc.id,       # in-Foundry A/V for the fifth player (2026-10-25)
    data.netbird_peer.yuki_mainpc.id,       # in-Foundry A/V for the sixth player (2026-11-13)
    data.netbird_peer.kira_newmainpc.id, # in-Foundry A/V for Kira (2026-11-13, her new PC)
  ])
  lifecycle { create_before_destroy = true }
}

# acc_matrix -> scar_matrix:443 (Phase 8, ADR-0029) — the friends-only Matrix homeserver
# audience (synapse client API + the lk-jwt MatrixRTC token endpoint, one nginx, one port).
# Daniel-only at birth (ratified 2026-06-12); friends join per the Robin two-PR flow — a
# reviewed peer-append here PLUS their account entry in hosts/msa2/matrix-users.nix (the
# other half of the access matrix, the nextcloud-users precedent). CALLS are deliberately
# NOT this group's concern: A/V membership lives in acc_livekit above (per-person, shared
# with Foundry — ADR-0028), so a chat-only member without acc_livekit simply has no call
# path. Declarative membership like every acc_* group.
resource "netbird_group" "acc_matrix" {
  name = "acc_matrix"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.daniel_pixel6.id,
    data.netbird_peer.daniel_pixel11pro.id, # Daniel's Pixel 11 Pro (Element X)
    data.netbird_peer.me_winmain.id,        # Daniel's WinMain (desktop Matrix/Element client)
    data.netbird_peer.me_nixsurfer.id,      # Daniel's nixsurfer laptop (Matrix/Element client from NixOS)
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_livekit -> scar_livekit:443 (Phase 8, ADR-0029) — SERVER-side SFU reach for the
# matrix pod's lk-jwt-service: it calls the SFU's room-service API (room ensure/auto-create
# at token issue) over the same :443 the wss signal rides. Machine-to-machine; humans stay
# on acc_livekit, never conflated (ADR-0013). NO `peers` attribute on purpose: membership
# is seeded solely by the scar-matrix key's auto_groups at enrollment, and an
# attribute-less group never fights the seed on reconcile (the srv_acc_whisper lesson).
# If `peers` is ever added here, the matrix peer must be in the list or the next tick
# strips it.
resource "netbird_group" "srv_acc_livekit" {
  name = "srv_acc_livekit"
  lifecycle { create_before_destroy = true }
}

# srv_acc_matrix -> scar_matrix:443 (Phase 8, ADR-0030) — SERVER-side Matrix reach. TWO machine
# consumers, so DECLARATIVE peers (the acc_gitlab pattern), not attribute-less:
#   - obsidianai bot: long-polls /sync, downloads voice-message media, posts replies, and drives
#     the admin-API ephemeral-room lifecycle (a Synapse admin service account).
#   - kestra bot: workflow flows POST to / read estate rooms via the Synapse client API (ADR-0041,
#     the n8n successor; a NON-admin service account — no admin API). The HTTP task runs in-worker on
#     the mesh, NOT the exec sandbox (which is --network none), so the SIDECAR is what reaches Synapse.
# Both reach it behind the pod nginx on :443 (the same surface acc_matrix humans use); machine-to-
# machine, never conflated with the human acc_matrix audience (ADR-0013). NOTE obsidianai is ALSO
# seeded by its setup-key auto_groups — harmless ONLY because it is listed here too (the srv_acc_whisper
# lesson: an attribute-less group is stripped when `peers` OMITS an auto_groups member). kestra's
# setup-key seeds only scar_kestra, so this peers list is its sole srv_acc_matrix grant.
data "netbird_peer" "obsidianai" { name = "obsidianai" }
resource "netbird_group" "srv_acc_matrix" {
  name = "srv_acc_matrix"
  peers = sort([
    data.netbird_peer.obsidianai.id,
    data.netbird_peer.kestra.id, # kestra flows -> Synapse client API (ADR-0041; data source in dns.tf)
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_claude_usage -> scar_claude_usage:8080 — consumers of the usage meter. PEERS-MANAGED (the
# srv_acc_gitlab pattern): obsidianai is already enrolled and auto_groups only seed at registration,
# so its membership is declared here, NOT seeded by the claude-usage key. v1 consumer is obsidianai
# (its worker's usage gate + the !usage command GET /usage); the dnd transcription pipeline joins
# later (a one-line peers append). Machine-to-machine; humans never here (ADR-0013).
resource "netbird_group" "srv_acc_claude_usage" {
  name = "srv_acc_claude_usage"
  peers = sort([
    data.netbird_peer.obsidianai.id, # obsidianai worker gate + !usage -> claude-usage:8080
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_claude -> scar_claude:8200 — consumers of the LLM door. PEERS-MANAGED (the
# srv_acc_claude_usage pattern): the gitlab-runner peer is long enrolled, so its membership is
# declared here. The v1 consumer is the CI runner's FORWARDER ([[ci-reach-via-runner]],
# 2026-08-30): sidecar-less CI jobs call `claude:8200` on the manamesh-ci street, the runner pod
# answers there and carries the request here over the mesh — so what a job may reach is exactly
# this grant, and claude's compose no longer joins any docker street (ADR-0068 #2: policy =
# reachability). Machine-to-machine; humans never here (ADR-0013).
data "netbird_peer" "gitlab_runner" { name = "gitlab-runner" }

resource "netbird_group" "srv_acc_claude" {
  name = "srv_acc_claude"
  peers = sort([
    data.netbird_peer.gitlab_runner.id, # the CI forwarder (app/gitlab-runner ci-forward) -> claude:8200
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_tts -> scar_tts:8000 (ADR-0043) — SERVER-side reach for the TTS job portal. PEERS-MANAGED (the
# srv_acc_matrix/srv_acc_claude_usage pattern): the v1 consumer is the already-enrolled kestra worker, and
# auto_groups only seed at registration, so its membership is declared HERE — NOT seeded by the kestra key
# (which carries only scar_kestra). kestra flows POST jobs via io.kestra.plugin.core.http.Request from the
# WORKER netns (the matrix-notify precedent), so the sidecar is what reaches the portal. Machine-to-machine;
# humans never here (ADR-0013). Later TTS clients (audiobook producers, D&D narration) join with a
# one-line peers append. (kestra data source: dns.tf.)
resource "netbird_group" "srv_acc_tts" {
  name = "srv_acc_tts"
  peers = sort([
    data.netbird_peer.kestra.id,
    data.netbird_peer.obsidianai.id, # tts:8000 — the spoken morning report (ADR-0046) and answers read aloud (ADR-0087)
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_kestra -> scar_kestra:443 (ADR-0047) — SERVER-side reach INTO Kestra, for its mesh-internal
# WEBHOOK TRIGGERS. PEERS-MANAGED (the srv_acc_tts/srv_acc_matrix pattern): every consumer here is an
# already-enrolled peer, and auto_groups only seed at REGISTRATION, so membership is declared HERE —
# never seeded by a setup key (the srv_acc_whisper lesson, setup-keys.tf). Consumers ring Kestra
# DOORBELL flows: the GitLab server (edgewalk pipeline events, ADR-0047) and the nextcloud + ytqueue
# pods (media file events -> the media-rescan doorbell; ADR-0064, machinery in a follow-up PR — this
# grant lands first so the one un-testable-offline piece, pod->Kestra reachability, is PROVEN before
# anything is built on it, exactly like the gitlab grant was).
#
# ⭐ The GitLab *server* emits project webhooks, and it carries the pod's mesh identity on wt0
# (verified 2026-08-01: the `gitlab` container shares its sidecar's netns, 100.94.197.53). This is a
# DIFFERENT thing from a CI *job* container, which joins the manamesh-ci docker network with no
# sidecar and genuinely cannot reach the mesh — the distinction the archive flow's old comment
# conflated. Machine-to-machine; humans reach Kestra through acc_kestra (posture-gated) and never
# here (ADR-0013). (gitlab data source: dns.tf.)
resource "netbird_group" "srv_acc_kestra" {
  name = "srv_acc_kestra"
  peers = sort([
    data.netbird_peer.gitlab.id,    # edgewalk pipeline events -> the archive flow's webhook (ADR-0047)
    data.netbird_peer.nextcloud.id, # webhook_listeners file events -> the media-rescan doorbell (ADR-0064)
    data.netbird_peer.ytqueue.id,   # YTPTube download-completed events -> the media-rescan doorbell (ADR-0064)
  ])
  lifecycle { create_before_destroy = true }
}

# acc_foundryvtt -> scar_foundryvtt_{avernus,pirates}:443 (Phase 8, ADR-0028) — the game
# table: ONE audience, TWO destinations (the policy lists both scars), because players
# reach whichever world is currently enabled — the worlds swap, the people don't. Distinct
# from acc_livekit (A/V is per-person-all-devices; the game client is per-SEAT): Robin
# plays from her PC only. Split into per-world groups only if player sets ever diverge
# (the one-acc_dndlog precedent). nixsurfer's seat is one for CHECKING, not for play: Foundry
# has no Gatus row (ADR-0052), so a peer in this group is the only probe of the door, and an
# admin station holds every group the other holds (ADR-0089, amended 2026-10-02).
resource "netbird_group" "acc_foundryvtt" {
  name = "acc_foundryvtt"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.me_nixsurfer.id, # the second admin station — the in-group probe of the door, as nixmain was for Milo's seat
    data.netbird_peer.daniel_pixel6.id,
    data.netbird_peer.daniel_pixel11pro.id, # Daniel's Pixel 11 Pro
    data.netbird_peer.robin_mainpc.id,
    data.netbird_peer.me_winmain.id,       # Daniel's WinMain (DM's game client, per-seat)
    data.netbird_peer.sven_mainpc.id,    # third player at the table (2026-09-12; he was minecraft-only until then)
    data.netbird_peer.milo_laptop.id,    # fourth player at the table (2026-09-12, his only device)
    data.netbird_peer.jonas_mainpc.id,       # fifth player at the table (2026-10-25, his only device)
    data.netbird_peer.yuki_mainpc.id,       # sixth player at the table (2026-11-13, the only device)
    data.netbird_peer.kira_newmainpc.id, # Kira's seat at the table (2026-11-13, her new PC)
  ])
  lifecycle { create_before_destroy = true }
}

# acc_ntfy -> scar_ntfy:443 (Phase 9, ADR-0033) — the alert PUSH server. Daniel's devices
# ONLY (the two admin stations + daniel-pixel6 + daniel-pixel11pro): ntfy is his ops channel, never friend-facing
# (the acc_vault audience + posture). The Pi publishes alerts here too, but as a MACHINE via
# srv_acc_monitor -> scar_ntfy:443 (Increment 2), not in this human group. Declarative
# membership (all three enrolled long ago; auto_groups can't retag them). ntfy has no login, so
# a member can publish ANY topic — an alert to Daniel's phone included (the ⚠ on srv_acc_ntfy).
resource "netbird_group" "acc_ntfy" {
  name = "acc_ntfy"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.daniel_pixel6.id,
    data.netbird_peer.daniel_pixel11pro.id, # Daniel's Pixel 11 Pro — the pager (manamesh-alerts, manamesh-update)
    data.netbird_peer.me_nixsurfer.id,      # the second admin station (ADR-0089, amended 2026-10-02) — reads the alert and press topics, sends the builder poke
  ])
  lifecycle { create_before_destroy = true }
}

# acc_status -> scar_status:443 (Phase 9, ADR-0033, Increment 4) — the status DASHBOARD
# (status.manamesh.org, a thin nginx reverse-proxy to Gatus on the watch-tower — a lane-1 container since
# 2026-08-30). Daniel's devices ONLY (the ops audience, like acc_ntfy): the page exposes estate
# health, never friend-facing. The wall panel joined 2026-08-30 (Daniel's call): the hub's
# status.html frames this page for the kiosk (the app/games pairing, ADR-0062), and without this
# membership the frame could never load — the policy, not the CSP, was the missing half. The
# wall is Daniel's own display, so the audience is unchanged; it already passes acc_baseline as
# a member of acc_hub and acc_games. Declarative membership (every member was enrolled before
# it joined; auto_groups can't retag an enrolled peer).
resource "netbird_group" "acc_status" {
  name = "acc_status"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.daniel_pixel6.id,
    data.netbird_peer.daniel_pixel11pro.id, # Daniel's Pixel 11 Pro
    data.netbird_peer.me_nixsurfer.id,      # the second admin station (ADR-0089) — Gatus from the Surface
    data.netbird_peer.wallbee.id,           # the wall's box (ADR-0062's amendment of 2026-11-11, [[wall-on-watchtower-box]]) — renders status.manamesh.org in the hub's iframe
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_monitor -> [every H2S scar_]:443 (Phase 9, ADR-0033) — the watch-tower's PROBER reach.
# Gatus on watchpi (ADR-0076; enrolled 2026-08-20, mesh IP 100.94.182.150) black-box-checks each
# service's HTTPS surface (200 + cert-expiry) and PUBLISHES alerts to ntfy. Machine-to-machine
# (no posture). peers-MANAGED (auto_groups can't retag an enrolled peer — the acc_gitlab
# pattern), so the data source is declared here and the watch-tower is the lone member.
data "netbird_peer" "watchpi" { name = "watchpi" }
resource "netbird_group" "srv_acc_monitor" {
  name  = "srv_acc_monitor"
  peers = sort([data.netbird_peer.watchpi.id])
  lifecycle { create_before_destroy = true }
}

# acc_exit -> the Mullvad exit node (ADR-0037) — the DISTRIBUTION group for the 0.0.0.0/0 + ::/0
# routes (routes.tf, cycle C): its members are the devices that may OPT IN to route their internet
# traffic out through Mullvad (NetBird's per-device exit-node toggle; the routes' skip_auto_apply keeps
# the exit off until a device picks it — until 2026-11-28 the routes left it unset and NetBird switched
# the exit on by itself, routes.tf). NOT a service-access group — there is no scar_exit:443 surface;
# the only policy is the NetBird-minimum acc_exit -> scar_exit ICMP routing-peer reachability
# (policies.tf), posture-gated like every human grant. Daniel's personal devices only (his phones); adding more
# of his devices is a one-line peers append — friends are NEVER added here (personal egress obfuscation, the acc_vault
# posture); NEITHER is nixmain — the admin workstation must keep INDEPENDENT egress, since a down
# exit pod = no internet for an exit-USING device and the pod is on msa2 (so msa2-down kills both;
# app/exit/README.md "Availability"). Declarative membership (the phone enrolled long ago;
# auto_groups can't retag it).
resource "netbird_group" "acc_exit" {
  name = "acc_exit"
  peers = sort([
    data.netbird_peer.daniel_pixel6.id,     # pilot device (ADR-0037); opts in via the NetBird app
    data.netbird_peer.daniel_pixel11pro.id, # the pilot's successor (2026-12-01); opts in the same way
    # nixsurfer LEFT the exit on 2026-09-20 (ADR-0089): an admin station must not lose its internet
    # when msa2 is down, and the exit pod runs there. The pilot device is Daniel's phone — daniel-pixel6
    # until it retires ([[pixel6-retire]]), daniel-pixel11pro after.
  ])
  lifecycle { create_before_destroy = true }
}

# --- Service sidecar identities (scar_<svc>): one per pod, the policy DESTINATION ---
resource "netbird_group" "scar_hello" { # hello canary sidecar (minimal-pod reference + mesh/TLS heartbeat)
  name = "scar_hello"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "scar_meshcanary" { # mesh BROKERING canary (scratch sidecar on msa2, restarted ~5min by its reporter to force a fresh handshake — [[mesh-handshake-canary]], ADR-0072)
  name = "scar_meshcanary"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "scar_gitlab" { # GitLab omnibus pod (bundled nginx serves web + registry on :443)
  name = "scar_gitlab"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "scar_gitlab_runner" { # GitLab CI runner pod (image-build only, ADR-0017/0020); source-only -> scar_gitlab:443
  name = "scar_gitlab_runner"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "scar_nextcloud" { # Nextcloud pod sidecar (Phase 6) — nginx terminates the wildcard on :443; first loop-deployed service
  name = "scar_nextcloud"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "scar_whisper" { # whisper transcription pod (Phase 7) — S2S on :8000, first pipeline-built image
  name = "scar_whisper"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "scar_craig" { # Craig pod (Phase 8) — nginx terminates the wildcard on :443 (H2S); Discord egress + exporter stay pod-internal
  name = "scar_craig"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "scar_claude" { # Claude AI-service pod (Phase 8 item 2). Two inbound grants and nothing else: srv_acc_monitor_claude_tcp (Gatus, /health) and — since 2026-08-30 — srv_acc_claude_tcp (the CI runner's forwarder, [[ci-reach-via-runner]]): CI jobs call `claude:8200` on the manamesh-ci street and the RUNNER carries it here over the mesh, so the pod joins no docker street any more. Anthropic API traffic is plain egress.
  name = "scar_claude"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "scar_dndlog" { # dndlog lane-1 container (Phase 8 item 2, P4; ADR-0080) — nginx terminates the wildcard on :443, serves /var/lib/sites/dndlog RO (player-facing campaign Quartz sites + landing)
  name = "scar_dndlog"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "scar_vault" { # vault lane-1 container (Phase 8 item 2, P4; ADR-0080) — nginx terminates the wildcard on :443, serves /var/lib/sites/vault RO (Daniel-private: dm-vault + meetings)
  name = "scar_vault"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "scar_livekit" { # LiveKit SFU pod (Phase 8, ADR-0028) — nginx terminates the wildcard on :443 (wss signal); media is DIRECT to this sidecar on :7881 tcp / :7882 udp mux
  name = "scar_livekit"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "scar_matrix" { # Matrix pod (Phase 8, ADR-0029) — nginx terminates the wildcard on :443 (synapse client API + lk-jwt + well-knowns); federation is off IN the homeserver, not merely unexposed. The pod is also a mesh CLIENT of the SFU via srv_acc_livekit
  name = "scar_matrix"
  lifecycle { create_before_destroy = true }
}
# foundryvtt (Phase 8 ADR-0028; single identity since the ADR-0052 single-vhost cutover,
# 2026-07-23): ONE persistent sidecar peer (`foundryvtt`, nb-state in one volume shared by
# both instance pods) nginx-terminating the wildcard on :443 for foundryvtt.manamesh.org.
# Whichever world runs owns the peer — at most one, by `exclusiveInstances`. A stopped
# platform is an offline persistent peer whose A-record stays valid. (The former per-world
# identities foundry-avernus/foundry-pirates were verified replaced, then deleted.)
resource "netbird_group" "scar_foundryvtt" {
  name = "scar_foundryvtt"
  lifecycle { create_before_destroy = true }
}
# obsidianai bot pod (Phase 8, ADR-0030) — the policy DESTINATION of exactly ONE inbound grant:
# srv_acc_monitor -> scar_obsidianai:8100 (policies.tf srv_acc_monitor_obsidianai_tcp, Gatus's
# /api/health probe, 2026-07-22). Everything else is the bot reaching OUT (srv_acc_matrix ->
# scar_matrix:443, srv_acc_whisper -> scar_whisper:8000, srv_acc_gitlab -> scar_gitlab:443
# appended to that group's peers post-enrollment, and claude-usage / tts / ntfy by peers-managed
# membership). "Identity-only" was true until the probe landed and stale here until 2026-08-30.
# Anthropic API + web egress is plain through the sidecar netns. Persistent peer.
resource "netbird_group" "scar_obsidianai" {
  name = "scar_obsidianai"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "scar_ntfy" { # ntfy push-notification pod (Phase 9, ADR-0033) — nginx terminates the wildcard on :443 (H2S); Gatus on the Pi publishes alerts, Daniel's devices subscribe
  name = "scar_ntfy"
  lifecycle { create_before_destroy = true }
}
resource "netbird_group" "scar_status" { # status dashboard pod (Phase 9, ADR-0033, Increment 4) — nginx terminates the wildcard on :443 (H2S) + reverse-proxies Gatus on the watch-tower (scar_status -> frd_me_watchpi:8080)
  name = "scar_status"
  lifecycle { create_before_destroy = true }
}
# claude-usage — the Claude subscription-usage meter (the whisper/claude S2S class). Serves the
# account-wide 5h/7d usage % over the mesh (GET /usage) + a credential-health probe (GET /healthz)
# on :8080. Holds the lone user:profile OAuth login on /data (NOT sops — refresh tokens rotate +
# write back); the Anthropic usage API + OAuth refresh are plain egress through the sidecar netns
# (the claude/craig pattern). Identity-only group — the policy DESTINATION; the pod consumes nothing
# over the mesh. v1 consumer is obsidianai's usage gate (ADR-0030).
resource "netbird_group" "scar_claude_usage" {
  name = "scar_claude_usage"
  lifecycle { create_before_destroy = true }
}
# vaultwarden — the password-manager pod sidecar (the n8n H2S class). nginx terminates the wildcard on
# :443; Daniel-only password vault, mesh-only. NOT scar_vault (the private Quartz SITE) — distinct pod,
# distinct identity. SQLite backend, no DB container.
resource "netbird_group" "scar_vaultwarden" {
  name = "scar_vaultwarden"
  lifecycle { create_before_destroy = true }
}
# jellyfin — the media-server pod sidecar (the vaultwarden H2S class). nginx terminates the wildcard on
# :443; the media library of Daniel and Robin, mesh-only. Hardware transcode rides the host iGPU (ADR-0039) via
# /dev/dri — a HOST capability the app container opts into, never a mesh surface. SQLite backend, no DB.
resource "netbird_group" "scar_jellyfin" {
  name = "scar_jellyfin"
  lifecycle { create_before_destroy = true }
}
# exit — the Mullvad exit-node pod (ADR-0037). scar_exit has NO SERVICE PORT but plays a role no
# other scar_ does: it is the ROUTING PEER (routes.tf names it as the 0.0.0.0/0 + ::/0 route
# `peer`) and the DESTINATION of two ICMP grants — the routing-peer reachability grant
# (acc_exit -> scar_exit) and, since 2026-08-30, Gatus's liveness ping (srv_acc_monitor ->
# scar_exit, the exit's first signal). Nothing else reaches it, and the pod consumes nothing over
# the mesh — the egress sidecar runs a Mullvad WireGuard tunnel and forwards opted-in devices'
# traffic out, all inside the pod netns (the isolation boundary, ADR-0003). Attribute-less, seeded
# solely by the exit key's auto_groups (the scar_* convention). Persistent peer; identity survives
# pod down/up via the nb-state volume.
resource "netbird_group" "scar_exit" {
  name = "scar_exit"
  lifecycle { create_before_destroy = true }
}
# kestra — the workflow-orchestration pod sidecar (ADR-0041; the n8n H2S class it replaces). nginx
# terminates the wildcard on :443; Daniel-only automation engine, mesh-only. The pod also carries a
# NON-privileged rootless-podman execution sidecar (ADR-0041, extending ADR-0017) whose task containers
# never touch the mesh. Postgres backend. Kestra's per-flow OUTBOUND grants are appended on demand.
resource "netbird_group" "scar_kestra" {
  name = "scar_kestra"
  lifecycle { create_before_destroy = true }
}
# ytqueue — the YouTube download-portal pod sidecar (ADR-0042; the vaultwarden/jellyfin H2S class). nginx
# terminates the wildcard on :443 (the YTPTube queue UI + REST API); the download portal of Daniel and Robin, mesh-only.
# The pod also carries a bgutil POT-provider sidecar (yt-dlp Proof-of-Origin backstop) on 127.0.0.1:4416,
# pod-internal — never a mesh surface. Writes downloads to tank/media/<target>/ (NFS, gid 33) for jellyfin +
# nextcloud to consume; egress (yt-dlp -> googlevideo) is plain through the sidecar netns. Identity-only group
# — the policy DESTINATION; the pod consumes nothing over the mesh. SQLite/files backend, no DB container.
resource "netbird_group" "scar_ytqueue" {
  name = "scar_ytqueue"
  lifecycle { create_before_destroy = true }
}
# tts — the text-to-speech job-portal pod sidecar (ADR-0043; the whisper S2S class). S2S on :8000 (no
# nginx/DNS/TLS); srv_acc_tts -> scar_tts:8000 is the access boundary. The pod also carries a Chatterbox
# engine on 127.0.0.1:8004 (first-party pipeline-built image, pod-internal — never a mesh surface).
# Identity-only group — the policy DESTINATION; the pod consumes nothing over the mesh. SQLite queue + NVMe
# audio; permanent audio to tank/media/audiobooks (gid 33) for jellyfin/nextcloud to consume.
resource "netbird_group" "scar_tts" {
  name = "scar_tts"
  lifecycle { create_before_destroy = true }
}
# srv_acc_jellyfin -> scar_jellyfin:443 (ADR-0042 follow-up) — SERVER-side Jellyfin reach for the
# /Library/Refresh pokes: msa2's host-side units (the 5-min rescan timer — until ADR-0064 retires it —
# and the prune's eviction poke) plus the kestra worker, whose media-rescan flow becomes the ONE
# rescan path (ADR-0064, machinery in a follow-up PR; grant lands first, the srv_acc_kestra pattern).
# peers-MANAGED (the srv_acc_gitlab pattern): both enrolled long ago, so they join here declaratively
# (auto_groups can't retag them). Machine-to-machine; humans stay on acc_jellyfin (ADR-0013).
resource "netbird_group" "srv_acc_jellyfin" {
  name = "srv_acc_jellyfin"
  peers = sort([
    data.netbird_peer.msa2.id,   # host units: rescan timer (pre-ADR-0064) + ytqueue-prune eviction poke
    data.netbird_peer.kestra.id, # the media-rescan flow's worker-JVM POST /Library/Refresh (ADR-0064)
  ])
  lifecycle { create_before_destroy = true }
}

# ---- games platform (ADR-0045): the on-demand game-server tier ----

# scar_games -> the games DASHBOARD sidecar (app/games/, the ADR-0058 static page behind nginx) — the friend-facing
# start/stop surface of the runtime tier. Singleton identity group (policy destination).
resource "netbird_group" "scar_games" {
  name = "scar_games"
  lifecycle { create_before_destroy = true }
}

# scar_factorio -> the Factorio server sidecar (app/factorio/). Raw-protocol pod (no nginx): the
# game speaks UDP straight over the mesh; WireGuard is the transport encryption (ADR-0045).
resource "netbird_group" "scar_factorio" {
  name = "scar_factorio"
  lifecycle { create_before_destroy = true }
}

# scar_minecraft -> the Minecraft server sidecar (app/minecraft/, ADR-0045 cycle 2). Raw-protocol
# pod (no nginx): the game speaks TCP 25565 straight over the mesh; WireGuard is the transport
# encryption. RCON (25575) never appears in any policy — games-control reads it host-locally.
resource "netbird_group" "scar_minecraft" {
  name = "scar_minecraft"
  lifecycle { create_before_destroy = true }
}

# acc_games -> the ONE gaming capability group — a deliberate, recorded ADR-0013 deviation
# (ADR-0045): gaming is one audience and one grant, so this single group sources BOTH the dashboard
# policy (scar_games:443) and every game-port policy (scar_factorio:34197/udp,
# scar_minecraft:25565/tcp). Daniel's gaming-capable devices at birth; friends join by a reviewed
# peers-append here (the acc_jellyfin launch-then-share cadence) — declarative membership, no re-key.
resource "netbird_group" "acc_games" {
  name = "acc_games"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.me_winmain.id,    # Daniel's WinMain — the actual gaming boot
    data.netbird_peer.me_nixsurfer.id,  # Daniel's laptop (dashboard + light play)
    data.netbird_peer.robin_mainpc.id,   # Robin — first friend at the MC table (2026-07-03, cycle-2 gate)
    data.netbird_peer.sven_mainpc.id, # Sven — third friend at the MC table (2026-07-03, PR-2 = the ADR-0002 approval)
    data.netbird_peer.wallbee.id,       # the wall's box (ADR-0062's amendment of 2026-11-11, [[wall-on-watchtower-box]]) — renders games.manamesh.org in the hub's iframe
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_gamesctl -> host_msa2:8720 — consumers of the games-control daemon (ADR-0045): the runtime
# tier's ONE privileged surface (list/status/players/start/stop over a static allowlist of game
# units). PURELY peers-managed (the srv_acc_jellyfin pattern): the Phase-7 rule is a group is
# EITHER peers-managed OR auto_groups-fed, NEVER both — the initial cycle-1 shape put the games
# sidecar here via its setup key's auto_groups while tofu managed `peers`, and the 5-min reconcile
# promptly stripped the enrolled peer back out (dashboard deaf to the daemon until this fix).
# Members: the games dashboard sidecar + the watch-tower (Gatus pulls the tokenless /healthz probe) +
# kestra (the cycle-3 idle reaper's /v1/reap tick, every 10 min).
resource "netbird_group" "srv_acc_gamesctl" {
  name = "srv_acc_gamesctl"
  peers = sort([
    data.netbird_peer.watchpi.id, # the watch-tower (ADR-0076): Gatus pulls the tokenless /healthz
    data.netbird_peer.games.id,   # the dashboard sidecar (enrolled at the cycle-1 pod deploy; data source in dns.tf)
    data.netbird_peer.kestra.id,  # the reaper (ADR-0045 cycle 3): games-reaper.yaml POSTs /v1/reap
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_agendactl -> host_msa2:8721 — consumers of the agenda-control daemon (ADR-0067),
# the hub's write path: the wall closes a task in Todoist and the daemon rings taskmesh-sync.
# PURELY peers-managed (the srv_acc_gamesctl lesson: a group is EITHER peers-managed OR
# auto_groups-fed, NEVER both — mixing them let the 5-min reconcile strip the enrolled peer).
# Members: the hub pod's sidecar (the only caller of the close verb) + the Pi (Gatus pulls the
# tokenless /healthz). Deliberately NOT kestra — the daemon calls kestra, never the reverse.
resource "netbird_group" "srv_acc_agendactl" {
  name = "srv_acc_agendactl"
  peers = sort([
    data.netbird_peer.watchpi.id, # the watch-tower (ADR-0076): Gatus pulls the tokenless /healthz
    data.netbird_peer.hub.id,     # the hub pod's sidecar (data source in groups.tf/dns.tf)
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_updatectl -> host_msa2:8722 — consumers of the update-control daemon
# ([[update-one-press]] MR 3), the hub's update button: ONE verb, `systemctl start
# manamesh-update`. The srv_acc_agendactl shape verbatim — PURELY peers-managed (the
# srv_acc_gamesctl lesson), members = the hub pod's sidecar (the only presser) + the
# Pi (Gatus pulls the tokenless /healthz).
resource "netbird_group" "srv_acc_updatectl" {
  name = "srv_acc_updatectl"
  peers = sort([
    data.netbird_peer.watchpi.id, # the watch-tower (ADR-0076): Gatus pulls the tokenless /healthz
    data.netbird_peer.hub.id,
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_ntfy -> scar_ntfy:443 — MACHINE publishers of ntfy pushes (the srv_acc_monitor-for-the-Pi
# analogue, kept separate so a machine grant never rides the human acc_ntfy group). Members:
# kestra — the games reaper announces every autonomous stop (ADR-0045 cycle 3; game pods are
# deliberately unprobed, so this line IS their visibility); nas — the pi-watchdog reverse
# dead-man (2026-07-22, hosts/nas/pi-watchdog.nix: if Gatus goes dark, nas is the one path left
# that can still page the phone — ntfy lives on msa2, sharing nothing with the watch-tower).
# ntfy has no app-level auth: this mesh grant is the entire gate (app/ntfy/config/server.yml).
#
# ⭐ THE GROUP NOW CARRIES SUBSCRIBERS TOO (2026-08-09, [[deploy-event-poke]]). ntfy
# subscribe is an ordinary outbound GET to the same :443, so the existing
# srv_acc_ntfy_tcp rule covers listening as well as publishing — no second policy, and
# the RULE has not widened. msa2/nas/kopia join to RECEIVE the deploy poke; `forge` joins
# to SEND it. nas was already here as a publisher and simply gains a second reason.
# 2026-08-12 ([[hub-ci-poke]]): `gitlab` (msa2's pod) joins to SEND the CI poke —
# pipeline/job webhooks on the mirror + edgewalk publish to `manamesh-ci-poke`; msa2's
# host subscription gains a second topic (ci-poke.service, hosts/msa2/ci-stats.nix).
# `forge` publishes the same topic through its grant below. Same accepted consequence
# as the forge (the ⚠ block): one more trusted pod that could publish any topic.
#
# ⚠ ACCEPTED CONSEQUENCE, Daniel 2026-08-09: with no app-level auth, every member can
# publish ANY topic — so the forge could, in principle, post a convincing fake alert to
# the topics Daniel's phone subscribes to. Accepted because it is not a new class of
# trust (kestra has held exactly this since ADR-0045 cycle 3) and because the poke itself
# carries zero capability: spamming it only causes an early pull that still FF-verifies
# against a signed, gate-passed `deploy`. Narrowing it means giving ntfy real ACLs — the
# first app-level auth on that pod, and its own task if it is ever wanted.
resource "netbird_group" "srv_acc_ntfy" {
  name = "srv_acc_ntfy"
  peers = sort([
    data.netbird_peer.kestra.id,
    data.netbird_peer.nas.id,        # pi-watchdog publisher (peer declared in dns.tf) + poke subscriber
    data.netbird_peer.msa2.id,       # poke subscriber (deploy-event-poke)
    data.netbird_peer.kopia.id,      # poke subscriber — sleeps through pokes, converges on wake
    data.netbird_peer.forge.id,      # the POKE PUBLISHER: the forge webhook on `deploy` pushes + ci-poke pipeline/job events + wallbee-deploy pushes ([[wallbee-updates-itself]])
    data.netbird_peer.gitlab.id,     # CI-poke publisher: pipeline/job webhooks on the mirror + edgewalk ([[hub-ci-poke]]) + forgebee-deploy pushes ([[pi-deploy-poke]], [[forgebee-updates-itself]])
    data.netbird_peer.forgebee.id,   # poke subscriber (2026-11-10, [[forgebee-updates-itself]]): its self-update's poke listens on forgebee-deploy
    data.netbird_peer.wallbee.id,    # poke subscriber, the same ([[wallbee-updates-itself]]): its self-update's poke listens on wallbee-deploy, which the forge's hook on architecture/wallbee publishes; landed alone and first, so the subscription finds its door open (the peer is declared at srv_acc_forge, below)
    data.netbird_peer.obsidianai.id, # poke SUBSCRIBER (2026-08-27, [[recording-pipeline-pokes]]): its recording scanner listens on obsidianai-scan; the content repos' push-to-main hooks on msa2's GitLab (gitlab-users.nix) publish it
    # poke SUBSCRIBER ([[silverbullet-sync]], ADR-0092): its worker holds the silverbullet-sync
    # topic's stream open; the push hooks of a vault repo and its twin on msa2's GitLab publish it
    data.netbird_peer.silverbullet_sync.id,
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_nixcache -> host_msa2:5000 — consumers of the estate nix binary cache (ADR-0060):
# fleet machines whose root nix-daemon substitutes pre-built closures from msa2's harmonia.
# Machine-to-machine (the fetch is a background root operation with no human at the wheel —
# a posture-blocked fetch would just silently force a local build), so the srv_acc_ shape,
# NO posture check. peers-MANAGED (the srv_acc_jellyfin pattern; every member enrolled long
# ago). ⚠ FLEET-OWNED MACHINES ONLY, never friend devices: flake eval copies private repo
# SOURCE TREES into the store, and harmonia serves the whole store — this grant is read
# access to the estate's private repos (ADR-0060). New consumers join via
# docs/runbook-nixcache.md.
# Since ADR-0102 (decision 2, [[harmonia-store]]) every x86 box of the estate is a member: msa2's
# store feeds nas, kopia, forgebee and wallbee as it feeds nixci, each on cache.nixos.org's key
# alone. The two gate lanes on nixci take through nixci's own membership — their job containers
# leave that box as its host — and msa2's CI runner pod is a member for the lane nixci's own gate
# gets there.
# The nixci peer lookup (enrolled 2026-07-28, ADR-0057; hostname = peer name). Lives here —
# nixci has no DNS A-record of its own (nothing serves from it), this is purely the
# srv_acc_nixcache membership below.
data "netbird_peer" "nixci" { name = "nixci" }
# probepi — the printers' Pi 3 on VLAN 31 (ADR-0093; enrolled at its first boot). The lookup
# exists for its three peers-managed memberships: srv_acc_nixcache, srv_acc_pibuilder and
# srv_acc_forge; its host-class identity is auto_groups on its setup key (setup-keys.tf).
data "netbird_peer" "probepi" { name = "probepi" }

resource "netbird_group" "srv_acc_nixcache" {
  name = "srv_acc_nixcache"
  peers = sort([
    data.netbird_peer.me_nixsurfer.id, # the original motivation: Surface-kernel weeks become downloads (nixsurfer ADR-0020)
    data.netbird_peer.nixmain.id,      # admin verification path (never hairpin-probe from msa2 itself)
    data.netbird_peer.nixci.id,        # 2nd proving lane (2026-07-31): the UNATTENDED machinery — self-update substitutes its own closure, CI flake-checks hit msa2's warm store (closes the ADR-0057 lament)
    data.netbird_peer.probepi.id,      # prebuilt-lane consumer from its first landing (ADR-0093): the Pi 3 on VLAN 31 downloads its system here, over the relay
    data.netbird_peer.nas.id,          # ADR-0102: takes what msa2's store holds on cache.nixos.org's key alone, by address — its agent resolves no mesh name ([[harmonia-store]])
    data.netbird_peer.kopia.id,        # the same
    data.netbird_peer.forgebee.id,     # the same, from Wi-Fi 36
    data.netbird_peer.wallbee.id,      # the same
    # msa2's CI runner pod, for its nixci-gate lane (ADR-0102 decision 2 and its amendment of
    # 2026-11-14): the pod's forwarder carries that lane's jobs to the cache, and admits them by
    # their own network's subnet alone — never the CI street's, where every job of msa2's GitLab
    # runs (app/gitlab-runner/README.md, «nixci-gate»).
    data.netbird_peer.gitlab_runner.id,
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_pibuilder -> host_msa2:8732 — readers of the Pi lane's build manifest (ADR-0078), which
# msa2's cache builder serves for probepi since 2026-11-13 (ADR-0078's amendment): rev ->
# system-path state as read-only JSON (the kopia hubstats mold). Readers: probepi (its
# self-update looks up its own host+rev entry before fetching from harmonia) and the watch-tower —
# Gatus's pod on wallbee, on watchpi's identity — asserting the body (`nixcache-manifest`). msa2
# read buildpi's manifest here until buildpi retired, its seat with it ([[pi-consolidation]] #8).
# Machine-to-machine, no posture; peers-managed (the srv_acc_nixcache pattern — every member
# enrolled long ago). The manifest carries store paths and revs,
# nothing secret — but keep it fleet-only anyway: it names the estate's private repos.
resource "netbird_group" "srv_acc_pibuilder" {
  name = "srv_acc_pibuilder"
  peers = sort([
    data.netbird_peer.watchpi.id, # the watch-tower: Gatus's body assertions (the `nixcache-manifest` row)
    data.netbird_peer.probepi.id, # prebuilt-lane consumer (ADR-0093)
  ])
  lifecycle { create_before_destroy = true }
}

# ---- hub (ADR-0062 context): the wall/desk dashboard, hub.manamesh.org ----

# scar_hub -> the hub dashboard sidecar (app/hub/) — sidecar+nginx, no app: a static page
# over host file-contracts (/var/lib/{hoststats,omada-stats}/latest.json, RO bind-mounts)
# plus a reverse-proxy of the Gatus rollup. Singleton identity group (policy destination).
resource "netbird_group" "scar_hub" {
  name = "scar_hub"
  lifecycle { create_before_destroy = true }
}

# acc_hub -> who may open hub.manamesh.org: Daniel's seats + the wall's box. Deliberately
# Daniel-only (estate vitals + job board are an operator surface); friends' surface is
# games.manamesh.org. Peers-append to widen (phone/laptop) — declarative, no re-key.
resource "netbird_group" "acc_hub" {
  name = "acc_hub"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.me_nixsurfer.id, # the second admin station (ADR-0089) — tools/estate-sync.sh reads /api/host before every merge
    # wallbee, the wall's box since 2026-11-11 (ADR-0062's amendment of that date): its host holds
    # the wall's three doors — this one, acc_status and acc_games — alone since wallpi retired
    # ([[wall-on-watchtower-box]]).
    data.netbird_peer.wallbee.id,
  ])
  lifecycle { create_before_destroy = true }
}

# ---- forge (ADR-0070): the architecture forge, on forgebee since 2026-11-09 ----

# scar_forge -> the forge GitLab pod's sidecar on forgebee — the one pod whose compose
# lives in that box's repo, not app/ here (§4: the forge box's config is never gated by what
# the box hosts), while its mesh identity stays in THIS tofu root like every peer
# (netbird/ is the single access-control plane, ADR-0013). The omnibus bundled nginx
# terminates its OWN *.manamesh.org wildcard on :443 — the forge's box runs a second
# security.acme issuer (the ADR-0006 2026-08-08 amendment). Attribute-less, seeded
# solely by the scar-forge key (the scar_* convention).
resource "netbird_group" "scar_forge" {
  name = "scar_forge"
  lifecycle { create_before_destroy = true }
}

# acc_forge -> scar_forge:443 — who may open forge.manamesh.org: Daniel's dev seats ONLY
# (nixmain + WinMain + nixsurfer). Deliberately NO friends at birth: the forge hosts the
# architecture repos — the estate's control plane — an operator surface (the acc_hub
# posture), not a friend service; the friend dev audience stays on msa2's GitLab via
# acc_gitlab, never conflated. Machine consumers (runners, host self-updates) get their
# own srv_acc_ grants when the forge-runners/cutover tasks land — never this group
# (ADR-0013). Declarative membership (all three enrolled long ago; auto_groups can't
# retag them) via the data sources declared above for acc_nextcloud.
resource "netbird_group" "acc_forge" {
  name = "acc_forge"
  peers = sort([
    data.netbird_peer.nixmain.id,      # admin workstation (use + administer)
    data.netbird_peer.me_winmain.id,   # Daniel's WinMain (the forge from the Windows desktop)
    data.netbird_peer.me_nixsurfer.id, # Daniel's nixsurfer laptop (the forge from NixOS)
  ])
  lifecycle { create_before_destroy = true }
}

# srv_acc_forge -> scar_forge:443 — SERVER-side forge reach (ADR-0070 §5 as revised
# 2026-08-08, the forge-runners task): nixci's instance runner long-polls the forge's
# GitLab for jobs and clones over git-HTTPS — the SOLE architecture gate box; the
# msa2 forge-runner was not built. Machine-to-machine, so it mirrors srv_acc_gitlab:
# humans stay on acc_forge, never conflated (ADR-0013). Peers-MANAGED (all enrolled
# long ago; auto_groups can't retag them). Membership accretes; the rule never widens.
#
# Four members were PRE-STAGED before they consumed (2026-08-09, forge-manamesh-cutover
# step 1, while msa2/nas/kopia still pulled `deploy` from github.com and rpi5 still
# reconciled tofu from there): the grant landed FIRST and alone so the flip diff that
# followed was repoUrl + tokens only — and so mesh reach was proven before it became
# load-bearing (post-flip, a missing grant would block the deploy that fixes it).
# rpi5 needed its own membership rather than piggybacking srv_acc_monitor_tcp: that
# is the Gatus PROBE grant, and the control lane must not ride a monitoring policy.
# wallbee's host peer (enrolled 2026-11-09, [[beelinks-on-mesh]]), named here for its first
# peers-managed membership, the last line of the list below.
data "netbird_peer" "wallbee" { name = "wallbee" }
resource "netbird_group" "srv_acc_forge" {
  name = "srv_acc_forge"
  peers = sort([
    data.netbird_peer.msa2.id,    # pre-staged: deploy-pull joins the forge at cutover
    data.netbird_peer.nas.id,     # pre-staged: deploy-pull (forge-manamesh-cutover)
    data.netbird_peer.kopia.id,   # pre-staged: deploy-pull, the first host to flip
    data.netbird_peer.nixci.id,   # the architecture gate runner (ADR-0070 §5 revised)
    data.netbird_peer.probepi.id, # self-update reads architecture/probepi's tip (ADR-0093; per-project deploy token probepi-self-update)
    # forgebee, the box that hosts the forge: its applier pulls architecture/manamesh's `deploy`
    # through this door like every other puller, over a read-only deploy token of its own
    # ([[applier-on-forge]], ADR-0022). Pre-staged 2026-11-11, alone, before anything used it.
    data.netbird_peer.forgebee.id,
    # wallbee: its repo, architecture/wallbee, lives on the forge, and the box reads it there once
    # it updates itself ([[wall-on-watchtower-box]]). Pre-staged 2026-11-11, alone, before anything
    # uses it — and the first change the applier wrote from forgebee ([[applier-on-forge]]).
    data.netbird_peer.wallbee.id,
  ])
  lifecycle { create_before_destroy = true }
}

# ---- manyfold ([[manyfold-library]]): the 3D-model library, manyfold.manamesh.org ----

# scar_manyfold -> the Manyfold pod's sidecar (app/manyfold/, lane 2) — sidecar + manyfold-solo +
# nginx, nginx terminating the wildcard on :443. The model files live on tank/manyfold (NFS), the
# SQLite database on msa2 NVMe. Attribute-less, seeded solely by the scar-manyfold key (the scar_*
# convention) — the policy DESTINATION; the pod consumes nothing over the mesh.
resource "netbird_group" "scar_manyfold" {
  name = "scar_manyfold"
  lifecycle { create_before_destroy = true }
}

# acc_manyfold -> scar_manyfold:443 — who may open manyfold.manamesh.org: Daniel and Robin, all of
# each one's devices (Daniel, 2026-09-13; per person, the shape of her acc_nextcloud grant).
# Manyfold runs SINGLE-USER, with no login: whoever reaches it administers it — uploads, deletes
# (a deleted model's folder goes with it) and plugin uploads — so this group IS the whole gate,
# and a new member is an access decision. Opening it to anyone else makes multiuser a necessity
# first (Daniel, 2026-09-13). Declarative membership (all enrolled long ago; auto_groups can't
# retag them) via the data sources declared above for acc_nextcloud.
resource "netbird_group" "acc_manyfold" {
  name = "acc_manyfold"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.daniel_pixel6.id,     # Daniel's phone
    data.netbird_peer.daniel_pixel11pro.id, # Daniel's Pixel 11 Pro
    data.netbird_peer.me_winmain.id,        # Daniel's WinMain
    data.netbird_peer.me_nixsurfer.id,      # Daniel's nixsurfer laptop
    data.netbird_peer.robin_mainpc.id,       # Robin's PC (RobinsPC)
    data.netbird_peer.robin_ipad.id,         # Robin's iPad
    data.netbird_peer.robin_pixel6.id,       # Robin's phone (oriole)
  ])
  lifecycle { create_before_destroy = true }
}

# ---- imagegen ([[imagegen-pod]]): ComfyUI on msa2's card, imagegen.manamesh.org ----

# scar_imagegen -> the imagegen pod's sidecar (app/imagegen/, lane 2) — sidecar + nginx + the engine
# container, nginx terminating the wildcard on :443. Attribute-less, seeded solely by the
# scar-imagegen key (the scar_* convention) — the policy DESTINATION; the pod consumes nothing over
# the mesh.
resource "netbird_group" "scar_imagegen" {
  name = "scar_imagegen"
  lifecycle { create_before_destroy = true }
}

# acc_imagegen -> scar_imagegen:443 — who may open imagegen.manamesh.org: Daniel's own four devices
# and nobody else (Daniel, 2026-09-16: "Only me for the forseeable future. Its not meant as a service
# but for me." · "all "me" devices + nixsurfer") — acc_vaultwarden's audience. ComfyUI has NO login:
# whoever reaches it runs it, reads every picture and holds the card — so this group IS the whole
# gate (manyfold's posture), and a new member is an access decision. Declarative membership (all
# enrolled long ago; auto_groups can't retag them) via the data sources declared above for
# acc_nextcloud.
resource "netbird_group" "acc_imagegen" {
  name = "acc_imagegen"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.daniel_pixel6.id,     # Daniel's phone
    data.netbird_peer.daniel_pixel11pro.id, # Daniel's Pixel 11 Pro
    data.netbird_peer.me_winmain.id,        # Daniel's WinMain
    data.netbird_peer.me_nixsurfer.id,      # Daniel's nixsurfer laptop
  ])
  lifecycle { create_before_destroy = true }
}

# ---- authentik ([[authentik-setup]]): the estate's sign-in service, auth.manamesh.org ----

# scar_authentik -> the Authentik pod's sidecar (app/authentik/, lane 2) — sidecar + PostgreSQL + the
# server and worker + nginx, nginx terminating the wildcard on two doors: :443 for people and :8443 for
# the administrator. Attribute-less, seeded solely by the scar-authentik key (the scar_* convention) —
# the policy DESTINATION. The pod consumes nothing over the mesh: it gets no outbound grant at all, and
# no GitLab server may ever reach it or be reached by it (Daniel, 2026-09-27; ADR-0090).
resource "netbird_group" "scar_authentik" {
  name = "scar_authentik"
  lifecycle { create_before_destroy = true }
}

# acc_authentik -> scar_authentik:443 — who may open the sign-in page at auth.manamesh.org. COMPUTED: the
# union of the audience groups of the apps that take their accounts from Authentik — SilverBullet alone
# today ([[silverbullet-sso]]), so a device that joins or leaves acc_silverbullet gains or loses the
# sign-in page in the same apply, and nothing lists a device twice (Daniel, 2026-09-27: "adr compliant as
# recommended" — ADR-0013's one group per policy, the audiences composed; ADR-0090 §3). The next app's
# audience joins the concat. Reaching the page is not an account: a person still needs one, made by
# Daniel's link.
resource "netbird_group" "acc_authentik" {
  name  = "acc_authentik"
  peers = sort(distinct(concat(netbird_group.acc_silverbullet.peers)))
  lifecycle { create_before_destroy = true }
}

# acc_authentik_admin -> scar_authentik:8443 — the administrator's door, auth-admin.manamesh.org:8443,
# reachable only from the admin stations (Daniel, 2026-09-27: "good idea"). COMPUTED from `admin`, the
# first group in netbird/ whose members another group decides: a station that joins or leaves `admin`
# gains or loses this door in the same apply, and nothing lists the stations twice. The akadmin account
# signs in there with Daniel's hardware keys only, and its keys are bound to that name (ADR-0090).
resource "netbird_group" "acc_authentik_admin" {
  name  = "acc_authentik_admin"
  peers = sort(netbird_group.admin.peers)
  lifecycle { create_before_destroy = true }
}

# ---- silverbullet ([[silverbullet-setup]]): Markdown pages written together, silverbullet.manamesh.org ----

# scar_silverbullet -> the SilverBullet pod's sidecar (app/silverbullet/, lane 2) — sidecar +
# SilverBullet + nginx, nginx terminating the wildcard on :443. Attribute-less, seeded solely by the
# scar-silverbullet key (the scar_* convention) — the policy DESTINATION. Over the mesh the pod
# consumes two doors: Authentik's people's door, as srv_acc_authentik below, and GitLab on :443 for
# its twins' git, as a member of srv_acc_gitlab above ([[silverbullet-gitlab-route]]).
resource "netbird_group" "scar_silverbullet" {
  name = "scar_silverbullet"
  lifecycle { create_before_destroy = true }
}

# srv_acc_authentik -> scar_authentik:443 — the SERVERS of the apps that take their sign-ins from
# Authentik ([[silverbullet-sso]]): OpenID Connect's server-side half — the discovery document, the keys and
# the token exchange — runs from the app's own server to the issuer, auth.manamesh.org, the same people's
# door the app's users open. Machine-to-machine, never conflated with the human acc_authentik audience
# (ADR-0013). DECLARATIVE peers (the srv_acc_matrix pattern): the silverbullet peer enrolled long ago and
# its key seeds only scar_silverbullet. No GitLab server may ever be listed here — app/authentik/README.md's
# `forbids: [gitlab, forge]` makes tools/estate-graph.py red the path (ADR-0090 §2).
resource "netbird_group" "srv_acc_authentik" {
  name = "srv_acc_authentik"
  peers = sort([
    data.netbird_peer.silverbullet.id, # SilverBullet's server checks its people's sign-ins (data source in dns.tf)
  ])
  lifecycle { create_before_destroy = true }
}

# acc_silverbullet -> scar_silverbullet:443 — who may open silverbullet.manamesh.org: Daniel's own four
# devices until the people he writes with are named, each a member here and an account in the same MR.
# SilverBullet has its own login (ADR-0091), so reaching the page is not an account — but anyone with
# write access runs code in every other member's browser, so a new member is still an access decision.
# Declarative membership via the data sources declared above for acc_nextcloud.
resource "netbird_group" "acc_silverbullet" {
  name = "acc_silverbullet"
  peers = sort([
    data.netbird_peer.nixmain.id,
    data.netbird_peer.daniel_pixel6.id,     # Daniel's phone
    data.netbird_peer.daniel_pixel11pro.id, # Daniel's Pixel 11 Pro (and so Authentik's sign-in page)
    data.netbird_peer.me_winmain.id,        # Daniel's WinMain
    data.netbird_peer.me_nixsurfer.id,      # Daniel's nixsurfer laptop
  ])
  lifecycle { create_before_destroy = true }
}

# ---- silverbullet-sync ([[silverbullet-sync]]): keeps a vault repo and its SilverBullet twin equal ----

# scar_silverbullet_sync -> the silverbullet-sync pod's sidecar (app/silverbullet-sync/, lane 2) — the
# sidecar and one worker seat, and NO listener: nothing reaches this peer, so the group is no policy's
# destination and is the peer's identity alone (ADR-0013). Attribute-less, seeded solely by the
# scar-silverbullet-sync key. What the worker reaches — GitLab and ntfy, each on :443 — it has as a
# member of the peers-managed srv_acc_gitlab and srv_acc_ntfy above, appended after it enrolled (obsidianai's
# lines there are the mold). The group receives the mesh zone (dns.tf), so the pod resolves those two
# names without a pinned address.
data "netbird_peer" "silverbullet_sync" { name = "silverbullet-sync" } # the worker's sidecar, enrolled once its pod landed
resource "netbird_group" "scar_silverbullet_sync" {
  name = "scar_silverbullet_sync"
  lifecycle { create_before_destroy = true }
}

# ---- the printers ([[probepi-printing]]): routed from Daniel's seats through probepi (networks.tf) ----

# res_printer_<printer> -> one printer's host resource in the `printers` network. A NetBird resource must
# sit in a group, and a policy names that group as its destination: res_* is the group class of a network
# resource (ADR-0013's amendment of 2026-10-17) — one per printer, holding that printer alone and no
# peer, so each policy opens its own printer's ports and nothing more. Created once and never edited:
# the resource it holds is the provider's to read, and its update path cannot carry it (networks.tf).
resource "netbird_group" "res_printer_hp" {
  name = "res_printer_hp"
  lifecycle { create_before_destroy = true }
}

resource "netbird_group" "res_printer_a1" {
  name = "res_printer_a1"
  lifecycle { create_before_destroy = true }
}

resource "netbird_group" "res_printer_h2d" {
  name = "res_printer_h2d"
  lifecycle { create_before_destroy = true }
}

# acc_printers -> the printers' resources: the seats that print and scan through probepi. Daniel,
# 2026-10-17: *"NixMain, Nixsurfer, Robins PC"*, and WinMain with them. A member receives the routes of the
# printers a policy opens to it, on that policy's ports. nixsurfer first (session #2 of [[probepi]]);
# WinMain and NixMain in session #3 — NixMain also as the other admin station, which holds every group
# nixsurfer holds (ADR-0089's amendment). Robin's PC joins ahead of its setup, at Daniel's call (*"We can
# add her pc to the acl already. Just not actually get the printers running today."*); her seat is set
# up with her OK in a session of its own. Declarative membership via the data sources declared above for
# acc_nextcloud.
resource "netbird_group" "acc_printers" {
  name = "acc_printers"
  peers = sort([
    data.netbird_peer.me_nixsurfer.id, # Daniel's nixsurfer laptop
    data.netbird_peer.me_winmain.id,   # Daniel's WinMain — the Windows side of his desktop
    data.netbird_peer.nixmain.id,      # Daniel's NixMain — the NixOS side, the first admin station
    data.netbird_peer.robin_mainpc.id,  # Robin's PC (Windows) — her seat set up later, with her OK
  ])
  lifecycle { create_before_destroy = true }
}

# ---- the plugs ([[lan-power-plugs]], [[plugs-on-wallbee]]): routed from Daniel's two desks through wallbee (networks.tf) ----

# res_plug_<plug> -> one plug's host resource in the `plugs` network: the res_* class above, one per plug,
# holding that plug alone and no peer — created once and never edited (networks.tf).
resource "netbird_group" "res_plug_gear" {
  name = "res_plug_gear"
  lifecycle { create_before_destroy = true }
}

resource "netbird_group" "res_plug_estate" {
  name = "res_plug_estate"
  lifecycle { create_before_destroy = true }
}

# acc_plugs -> the plugs' resources: the seats that open the plugs' pages through wallbee. Daniel,
# 2026-10-29: *"nixmain and nixsurfer - no phone (pixel6)"*. A member receives both plugs' routes, on the
# policy's port. Declarative membership via the data sources declared above for acc_nextcloud.
resource "netbird_group" "acc_plugs" {
  name = "acc_plugs"
  peers = sort([
    data.netbird_peer.me_nixsurfer.id, # Daniel's nixsurfer laptop
    data.netbird_peer.nixmain.id,      # Daniel's NixMain — the first admin station
  ])
  lifecycle { create_before_destroy = true }
}
