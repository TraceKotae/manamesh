# 13. Access-control model: group taxonomy, policy structure, setup-key membership

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel

## Context

Access on the mesh is managed entirely through NetBird groups and policies (ADR-0002), and NetBird policy sources/destinations are **groups only** — *"individual peers cannot be directly targeted, they must be assigned to groups first."* All devices, including friends', run under one account and register via **setup keys, never logins**. We want a consistent, self-documenting, fully-declarative scheme covering the two dominant traffic classes — **server-to-server** (e.g. a Python worker calling Whisper) and **human-to-server** (e.g. a friend joining FoundryVTT) — that is cheap to evolve as ports/services change.

## Decision

### Two kinds of group

**Identity groups** — *what a peer is.* Exactly one per peer, auto-assigned by its setup key.

| Prefix | For | Used as | Examples |
|---|---|---|---|
| `host_<machine>` | physical server hosts | policy **destination** | `host_msa2`, `host_nas`, `host_kopia` |
| `scar_<service>` | service **sidecar** peers (one singleton group per sidecar) | policy **destination** | `scar_whisper`, `scar_foundryvtt` |
| `frd_<owner>_<machine>` | human machines (self + friends) | identity / per-machine revocation | `frd_me_nixmain`, `frd_jonas_jonaspchostname` |

Plus `hosts` — a convenience aggregate every `host_*` machine also joins, so "all servers" rules (e.g. `admin`) don't need editing when a host is added.

**Capability groups** — *what a peer may reach* (the groups that grant access to a target group:port). Used as policy **sources**; the suffix names the target.

| Prefix | For | Examples |
|---|---|---|
| `acc_<target>` | human access (or mixed human + server) | `acc_foundryvtt`, `acc_nextcloud` |
| `srv_acc_<target>` | server-to-server access only | `srv_acc_whisper`, `srv_acc_kopia` |
| `admin` | SSH to all hosts (special) | `admin` |

Group names carry the target **service only — no port, no protocol.** `frd_*` groups are identity/labelling (and the unit of per-machine revocation); access is always granted through `acc_*` / `srv_acc_*`, never by naming a `frd_*`/`host_*` group as a policy source.

### Policies

- **One policy per (capability, protocol).** Same-protocol ports bundle into that policy's rule; different protocols are different policies. (`443` TCP+UDP → two policies; `445,555,444,111` TCP → one policy.)
- **Name = `<capability-group>_<proto>`** — e.g. `acc_foundryvtt_tcp`, `acc_foundryvtt_udp`, `srv_acc_kopia_tcp`. Protocol is in the name because a shared port across TCP/UDP would otherwise collide.
- Each policy: `source = <capability group>`, `destination = <identity group(s)>` (`scar_*` / `host_*` / `hosts`), `bidirectional = false` (one-way: consumer → service), `action = accept`.
- **Default-deny:** the built-in allow-all policy is disabled; only these explicit policies grant access.
- **Posture checks** (Business tier, per-policy) attach to human-facing `acc_` / `admin` policies; `srv_acc_` policies use none or server-appropriate checks. A *mixed* `acc_` (humans + servers) cannot carry human-only posture without blocking the servers — if posture differentiation is needed there, split into `acc_<target>` (humans) + `srv_acc_<target>` (servers) pointing at the same destination.
- **`admin`:** policy `admin_tcp`, `source = admin` → `destination = hosts`, `tcp [22]`, strict posture. (NetBird's `netbird-ssh` is deliberately **not** used — not production-ready / too fiddly to be a worthwhile admin tool yet.)

### Membership is declarative, via setup keys

Terraform owns **groups + setup keys (`auto_groups`) + policies**; peers register dynamically into their groups via the key they used. Each key assigns one identity group + any capability groups:

| Peer | setup-key `auto_groups` |
|---|---|
| Foundry sidecar | `scar_foundryvtt` |
| Python worker | `scar_pyworker`, `srv_acc_whisper` |
| msa2 host | `host_msa2`, `hosts`, `srv_acc_nas_nfs`, `srv_acc_kopia` |
| nixmain (your laptop) | `frd_me_nixmain`, `admin`, `acc_foundryvtt`, `acc_nextcloud` |
| Jonas's PC | `frd_jonas_jonaspchostname`, `acc_foundryvtt` |

`auto_groups` seed only at **registration** and are not retroactive, so access is granted via **capability/tier setup keys** — change a device's tier by re-keying, not by mutating a key in place. This keeps the whole model in Terraform without chasing dynamic peer IDs.

### Worked examples

```
group acc_foundryvtt          policy acc_foundryvtt_tcp:  acc_foundryvtt → scar_foundryvtt   tcp [443]      one-way, posture
                              policy acc_foundryvtt_udp:  acc_foundryvtt → scar_foundryvtt   udp [443]      one-way, posture
group srv_acc_whisper         policy srv_acc_whisper_tcp: srv_acc_whisper → scar_whisper      tcp [<port>]   one-way
group srv_acc_kopia           policy srv_acc_kopia_tcp:   srv_acc_kopia (msa2,nas) → host_kopia  tcp [51515] one-way
group srv_acc_nas_nfs         policy srv_acc_nas_nfs_tcp: srv_acc_nas_nfs (msa2) → host_nas   tcp [2049]    one-way
group admin                   policy admin_tcp:           admin → hosts                       tcp [22]      one-way, posture: strict
```

## Consequences

- **Self-documenting both ways:** a peer's groups read as "is `host_msa2` / `scar_whisper` / `frd_jonas_*`; may reach Y, Z"; a policy name reads as "who → on which protocol."
- **Cheap to evolve:** adding a port edits one rule; adding a protocol adds one policy; neither renames a group nor re-tags peers.
- **Per-audience posture** falls out of the `srv_acc_` / `acc_` split; **per-machine revocation** falls out of `frd_<owner>_<machine>` (kill one friend's machine without touching others).
- `scar_<name>` singleton groups are a little boilerplate, accepted because they keep policies referencing only static objects (no dynamic peer IDs) — better for pure-Terraform GitOps.
- Changing a registered device's access tier requires a re-key (auto_groups are not retroactive). Accepted; capability/tier keys make this routine.
- **Setup keys are one-off** — each registers exactly one peer, then is spent: least blast radius if a key's decrypted form leaks, and tamper-evident (a failed enrollment signals misuse). NetBird's recommended pattern for fixed machines. Cost: a state-wipe reinstall must re-mint the key (`tofu taint` + apply + redeploy) — rare, since normal rebuilds keep the peer identity in `/var/lib/netbird` and never re-enroll. (Volatile peers like service sidecars may instead use reusable keys — decided per service.)
- This ADR governs **overlay** access (the 100.x mesh). The underlay UDP/51820 firewall rule (ADR-0004) is separate.

## Alternatives considered

- **Port/protocol in the group name** (the prior convention) — rejected: a port change churns the group name and forces re-tagging every peer/key that referenced it.
- **One policy mixing protocols** (NetBird allows multi-rule policies) — rejected in favour of one-policy-per-protocol for clearer naming/management, and because same-port-different-protocol needs distinct policies regardless.
- **Targeting peers directly in policies** — not supported by NetBird (groups only); and would require dynamic peer IDs in Terraform even if it were.
- **`netbird-ssh` for admin** — rejected: not production-ready / too fiddly today; plain `tcp/22` over the mesh instead.

*(Amended 2026-10-17 — **a third kind of destination: `res_<name>`, the group of a NetBird
network resource, and a policy per resource where resources open different ports.** A NetBird
Network routes a host or a subnet behind a routing peer as a *resource*; a resource must sit in
a group, and a policy names that group as its destination, as it names a `scar_*` or a
`host_*`. `res_<name>` is that group: it holds its one resource and no peer, it is a
destination only, and it is never edited in place (`netbird/networks.tf`). Where one audience
reaches several resources on different ports, each resource has a policy of its own,
`<capability>_<resource>_<proto>` — `acc_printers_hp_tcp`, `acc_printers_a1_tcp` — so no
resource opens another's ports; one policy per (capability, protocol) still holds wherever the
ports are the same. First use: the printers behind probepi (ADR-0093's amendment). Daniel,
2026-10-17: *"2. ok"*, to the agent's proposal.)*
