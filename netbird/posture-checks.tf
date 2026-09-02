# Posture checks (ADR-0013: human-facing acc_*/admin policies carry posture; first
# enforced with the first friend — ADR-0002 amendment 2026-06-11).
#
# acc_baseline is a device-HYGIENE floor, not identity: a peer must run a non-ancient
# NetBird client on a non-EOL OS before a human acc_* policy admits it, on top of group
# membership. Floors are deliberately permissive — any freshly-installed client passes;
# the point is excluding long-unpatched stragglers, not gatekeeping versions. Tighten
# with data, not guesses: enrolled peers report client + OS versions in the peers API,
# so a bump is a one-line PR informed by what the fleet actually runs.
#
# ALL FIVE OS floors are set explicitly: NetBird does not document the fate of a peer
# whose OS family has no configured floor, and acc_nextcloud's sources include nixmain
# (linux) — an unset family must never be able to lock the admin workstation out.
# Windows/linux compare KERNEL versions, android/ios/darwin marketing versions (so
# 10.0.19045 = Win10 22H2, the oldest non-EOL Windows line; any Win11 passes).
#
# geo_location_check is deliberately omitted: friends travel, and a country allowlist
# trades a rare stolen-key scenario for recurring lockouts — revocation is per-machine
# anyway (frd_* group + acc_*.peers removal). Machine policies (srv_acc_*) stay
# posture-free (ADR-0013); extend this check to acc_craig_tcp when it gains friend members
# (acc_gitlab_tcp already carries it as of the Phase-8 declarative-accounts work — added ahead
# of its first friend grant; nixmain already passes).
resource "netbird_posture_check" "acc_baseline" {
  name        = "acc_baseline"
  description = "Hygiene floor for human acc_* policies (machine srv_acc_* policies never carry it, ADR-0013): NetBird >= 0.60.0; Android >= 13, iOS >= 15, macOS >= 13, Linux kernel >= 5.15, Windows >= 10.0.19045 (Win10 22H2)"

  netbird_version_check {
    min_version = "0.60.0"
  }

  os_version_check {
    android_min_version        = "13"
    ios_min_version            = "15"
    darwin_min_version         = "13.0"
    linux_min_kernel_version   = "5.15.0"
    windows_min_kernel_version = "10.0.19045"
  }
}
