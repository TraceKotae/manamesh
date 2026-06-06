# Default-deny (ADR-0013): adopt NetBird's built-in allow-all "Default" policy into
# Terraform and DISABLE it, so ONLY our explicit policies grant access. The import
# block adopts the pre-existing policy once (no-op on later plans); keeping it
# managed means it can never be silently re-enabled out-of-band.

data "netbird_group" "all" {
  name = "All" # NetBird's built-in group containing every peer
}

import {
  to = netbird_policy.default
  id = "d8i0g4bl0ubs73875vc0" # the account's built-in Default policy
}

resource "netbird_policy" "default" {
  name        = "Default"
  description = "This is a default rule that allows connections between all the resources"
  enabled     = false # <-- default-deny: the built-in allow-all is OFF
  rule {
    name          = "Default"
    description   = "This is a default rule that allows connections between all the resources"
    action        = "accept"
    protocol      = "all"
    bidirectional = true
    sources       = [data.netbird_group.all.id]
    destinations  = [data.netbird_group.all.id]
  }
}
