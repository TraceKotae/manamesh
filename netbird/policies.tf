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
    destinations  = [netbird_group.hosts.id, netbird_group.frd_me_rpi5.id]
  }
}

# admin -> hello:443 — lets nixmain (admin) curl the throwaway hello pod for the
# Phase 5.1 end-to-end TLS proof. A TEST grant via the admin group (NOT the real
# acc_<svc> pattern) so it needs no re-key of the already-enrolled admin peer;
# remove it with the hello pod. How *existing* peers reach *real* services
# (declaratively via netbird_group.peers vs. re-key) is settled in Phase 5.2.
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
