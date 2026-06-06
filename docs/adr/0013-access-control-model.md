# 13. Access-control model: group taxonomy, policy structure, setup-key membership

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel

## Context

Access on the mesh is managed entirely through NetBird groups and policies (ADR-0002), and NetBird policy sources/destinations are **groups only** — *"individual peers cannot be directly targeted, they must be assigned to groups first."* All devices, including friends', run under one account and register via **setup keys, never logins**. We want a consistent, self-documenting, fully-declarative scheme covering the two dominant traffic classes — **server-to-server** (e.g. a Python worker calling Whisper) and **human-to-server** (e.g. a friend joining FoundryVTT) — that is cheap to evolve as ports/services change.

## Decision

### Two kinds of group

**Identity groups** — *what a peer is* (used as policy **destinations**). Auto-assigned to the peer by its setup key.
- `host_msa2`, `host_nas`, `host_kopia`, and `hosts` (all three).
- `svc_<name>` — one **singleton group per service sidecar** (`svc_foundryvtt`, `svc_whisper`, `svc_nextcloud`, …). This is how a sidecar is "targeted directly" while keeping policies free of dynamic peer IDs.

**Capability groups** — *what a peer may reach* (used as policy **sources**). Assigned to consumer peers by their setup key.
- `srv_acc_<svc>` — server-to-server access only.
- `acc_<svc>` — human access (or mixed human + server).
- `admin` — special; SSH to all hosts.
- **Group names carry the service only — no port, no protocol.**

### Policies

- **One policy per (capability, protocol).** Same-protocol ports bundle into that policy's rule; different protocols are different policies. (`443` TCP+UDP → two policies; `445,555,444,111` TCP → one policy.)
- **Name = `<capability-group>_<proto>`** — e.g. `acc_foundryvtt_tcp`, `acc_foundryvtt_udp`, `srv_acc_kopia_tcp`. Protocol is in the name because a shared port across TCP/UDP would otherwise collide.
- Each policy: `source = <capability group>`, `destination = <identity group(s)>`, `bidirectional = false` (one-way: consumer → service), `action = accept`.
- **Default-deny:** the built-in allow-all policy is disabled; only these explicit policies grant access.
- **Posture checks** (Business tier, per-policy) attach to human-facing `acc_` / `admin` policies; `srv_acc_` policies use none or server-appropriate checks. A *mixed* `acc_` (humans + servers) cannot carry human-only posture without blocking the servers — if posture differentiation is needed there, split into `acc_<svc>` (humans) + `srv_acc_<svc>` (servers) pointing at the same destination.
- **`admin`:** policy `admin_tcp`, `source = admin` → `destination = hosts`, `tcp [22]`, strict posture. (NetBird's `netbird-ssh` is deliberately **not** used — not production-ready / too fiddly to be a worthwhile admin tool yet.)

### Membership is declarative, via setup keys

Terraform owns **groups + setup keys (`auto_groups`) + policies**; peers register dynamically into their groups via the key they used. Examples:

| Peer | setup-key `auto_groups` |
|---|---|
| Foundry sidecar | `svc_foundryvtt` |
| Python worker | `svc_pyworker`, `srv_acc_whisper` |
| msa2 host | `host_msa2`, `hosts`, `srv_acc_nas_nfs`, `srv_acc_kopia` |
| Admin laptop | `admin`, `acc_foundryvtt`, `acc_nextcloud`, … |
| Friend (tier) | `acc_foundryvtt`, `acc_nextcloud` |

`auto_groups` seed only at **registration** and are not retroactive, so access is granted via **capability/tier setup keys** — change a device's tier by re-keying, not by mutating a key in place. This keeps the whole model in Terraform without chasing dynamic peer IDs.

### Worked examples

```
group acc_foundryvtt          policy acc_foundryvtt_tcp:  acc_foundryvtt → svc_foundryvtt   tcp [443]      one-way, posture
                              policy acc_foundryvtt_udp:  acc_foundryvtt → svc_foundryvtt   udp [443]      one-way, posture
group srv_acc_whisper         policy srv_acc_whisper_tcp: srv_acc_whisper → svc_whisper      tcp [<port>]   one-way
group srv_acc_kopia           policy srv_acc_kopia_tcp:   srv_acc_kopia (msa2,nas) → host_kopia  tcp [51515] one-way
group srv_acc_nas_nfs         policy srv_acc_nas_nfs_tcp: srv_acc_nas_nfs (msa2) → host_nas   tcp [2049]    one-way
group admin                   policy admin_tcp:           admin → hosts                      tcp [22]      one-way, posture: strict
```

## Consequences

- **Self-documenting both ways:** a peer's group list reads as "is X; may reach Y, Z"; a policy name reads as "who → on which protocol."
- **Cheap to evolve:** adding a port edits one rule; adding a protocol adds one policy; neither renames a group nor re-tags peers.
- **Per-audience posture** falls out of the `srv_acc_` / `acc_` split.
- `svc_<name>` singleton groups are a small amount of boilerplate, accepted because they keep policies referencing only static objects (no dynamic peer IDs) — better for pure-Terraform GitOps.
- Changing a registered device's access tier requires a re-key (auto_groups are not retroactive). Accepted; capability/tier keys make this routine.
- This ADR governs **overlay** access (the 100.x mesh). The underlay UDP/51820 firewall rule (ADR-0004) is separate.

## Alternatives considered

- **Port/protocol in the group name** (the prior convention) — rejected: a port change churns the group name and forces re-tagging every peer/key that referenced it.
- **One policy mixing protocols** (NetBird allows multi-rule policies) — rejected in favour of one-policy-per-protocol for clearer naming/management, and because same-port-different-protocol needs distinct policies regardless.
- **Targeting peers directly in policies** — not supported by NetBird (groups only); and would require dynamic peer IDs in Terraform even if it were.
- **`netbird-ssh` for admin** — rejected: not production-ready / too fiddly today; plain `tcp/22` over the mesh instead.
