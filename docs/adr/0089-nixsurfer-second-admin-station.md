# 89. nixsurfer becomes the estate's second admin station

- Status: Accepted — decided by Daniel in the design session of 2026-09-16 and his go on the build
  of 2026-09-20; the build is [[nixsurfer-admin-mesh]].
- Date: 2026-09-20
- Deciders: Daniel
- Amended: 2026-10-02 — the two admin stations hold the same mesh groups: nixsurfer joined the
  four service groups it lacked; 2026-10-17 — SSH into nixsurfer is allowed (the Amendments at
  the end).
- Amends: [0013](0013-access-control-model.md) (`admin` gains a declared membership, and a second
  member), [0037](0037-mullvad-exit-node.md) (its keep-the-admin-machine-out-of-`acc_exit` rule now
  covers two machines)
- Anchors: [0009](0009-secrets-sops-nix.md) (the YubiKey admin set nixsurfer decrypts with, and
  does not join), [0070](0070-self-hosted-forge-for-architecture-repos.md) (a forge merge deploys,
  so a forge token is estate root), [0002](0002-netbird-hosted-business-as-code.md) (membership is
  Terraform, never the dashboard)

## Context

The estate has had exactly one admin machine, NixMain. It shares its hardware with Windows, and
while it is booted into Windows there is no Linux seat on the mesh from which the estate can be
worked on at all — no SSH to the hosts, no sops edit, no merge to the forge. Windows itself is not
trusted the way the two NixOS machines are, and Daniel closed the question of reaching in from it
on 2026-09-16: *"NO ssh into nixsufer, i will operate it directly."*

nixsurfer — the Surface — is the obvious second seat. It is already an enrolled mesh peer, it runs
NixOS, and it is always at hand. What it lacked was reach: it held no key any host trusted, no
forge token, and its `admin` membership had been withheld on purpose when it was enrolled as a
friend device (`netbird/setup-keys.tf`).

The objection to promoting it has always been its disk, which is not encrypted and stays that way
(a fleet-wide call — the same image runs on mum's meglaptop, where a boot passphrase is a lockout
waiting to happen). A machine that leaves the desk in a bag should not carry keys to the estate.
That objection is answered on the device side rather than here: nixsurfer's own ADR-0022 puts the
admin SSH key, the forge tokens, the mesh identity and the Nextcloud app passwords inside a LUKS2
store that only a YubiKey touch opens, mounted in place over the paths programs already use. This
ADR can therefore treat "nixsurfer" as a machine whose credentials do not exist until Daniel
touches a key he carries.

## Decision

1. **`admin` gets a declared `peers` list: NixMain and nixsurfer.** The group was attribute-less,
   and NixMain was in it only because its one-off setup key seeded it. A setup key never reaches a
   peer that is *already* enrolled, so nixsurfer could not have joined that way — the membership
   has to become declarative, which also means Terraform now owns it whole. The live list was read
   before the change (`GET /api/groups`, 2026-09-20: `admin` = `nixmain`, `peers_count=1`), because
   a member this list omits is stripped on the next reconcile — the `srv_acc_whisper` lesson.
2. **msa2, nas and kopia trust nixsurfer's key for root** (`modules/base.nix`). It is an ordinary
   ed25519 key, `daniel@nixsurfer`, `SHA256:cUFHGtXfNrferUk1xRLzPV9xQ3WheeE2DfaK221pFbg`, with no
   passphrase — because what guards it is the store it lives in, not a typed secret. No
   `ed25519-sk`, no `no-touch-required` option on any authorized_keys line: the gate is the one
   touch that opens the store, and the Surface's FIDO2 applet stays alone with Daniel's passkeys.
3. **nixsurfer joins `acc_hub` and `acc_status`.** This is not convenience. `tools/estate-sync.sh`
   — the check CLAUDE.md requires before every merge — reads the hub's `/api/host`, and an admin
   station that cannot reach it answers `UNKNOWN`, which the working agreements treat as *not OK*.
   Measured on 2026-09-20 from nixsurfer before this change: the forge half read fine and the hub
   half could not look. Gatus (`acc_status`) is the same argument for the outside view.
4. **nixsurfer leaves `acc_exit`.** The exit pod runs on msa2, so an msa2-down incident takes the
   exit with it; an admin station that routes through the exit loses its internet exactly when it
   is needed. ADR-0037's 2026-06-23 amendment already said this for NixMain — it now covers both.
   `daniel-pixel6` remains the pilot device.
5. **nixsurfer does not become a sops recipient.** `.sops.yaml` is unchanged: the admin set stays
   NixMain's host key, the two YubiKeys and the offline break-glass key. The Surface decrypts by
   holding a key whose PIV slots are PIN-never and touch-always (verified on both keys on
   2026-09-20, ADR-0009's required test decrypt). Nothing on its disk opens a manamesh secret.
   *(2026-10-01: NixMain's host key has since left the admin set, which is now the two
   YubiKeys and the break-glass key alone — ADR-0009's amendment of that day. nixsurfer's
   position is unchanged.)*
6. **The five standalone boxes are out of scope here** and follow in their own repos, one landing
   at a time ([[nixsurfer-admin-boxes]]). Until then `daniel@<box>` still means the NixMain key.

## Consequences

- **Two machines can now deploy the estate.** A forge merge fast-forwards `deploy` and the hosts
  converge, so a forge token is estate root and there are now two of them. That is the point of
  the change and the reason the token lives behind the touch rather than in a wallet.
- **Losing the Surface costs a revocation, not a re-key:** remove its peer, delete one line from
  `modules/base.nix` and the box repos, rotate two forge tokens. No manamesh secret is re-keyed,
  because none was ever readable there — which is exactly what decision 5 buys.
- **`admin` membership is now Terraform's.** Adding an admin machine means editing that list; a
  peer left out of it is removed from the group on the next reconcile, silently and correctly.
  The dashboard remains break-glass only (ADR-0022 of the mesh, auto-reverted).
- **The blind spot this closes is the one it was blind to.** `estate-sync.sh` from nixsurfer could
  not answer "is anything else landing?", so the first merge from this machine had to be gated on
  Daniel reading the wall. After this lands, the tool answers for itself.
- **The Surface's exit-node machinery becomes vestigial** — `useRoutingFeatures = "client"`, the
  loose reverse-path filter and the DNS-recovery-after-resume unit in its own repo all exist for
  an exit it no longer uses. Cleaning them up belongs to that repo, not this one.

## Alternatives considered

- **Reach the estate from Windows** — WSL 2, a VM, or an SSH hop into nixsurfer. Rejected by
  Daniel on 2026-09-16: Windows does not get the trust the NixOS machines have, and a standing
  door into the Surface is a door however it is gated. He operates the machine directly.
- **Seed `admin` from nixsurfer's setup key.** Impossible: setup-key `auto_groups` apply at
  enrolment and never reach an already-enrolled peer. This is why the group had to become
  declarative at all.
- **Give nixsurfer its own age identity in `.sops.yaml`.** Rejected: that puts an
  estate-opening key on an unencrypted disk, and it would mean re-keying every manamesh secret for
  a machine that can be lost. The YubiKey already decrypts everything; the Surface needs nothing.
- **Leave nixsurfer in `acc_exit` and accept the coupling.** Rejected on ADR-0037's own reasoning:
  the failure mode is precisely "msa2 is down and you cannot get online to fix it".
- **Wait for the credential store before granting any reach.** Considered and declined by
  sequencing instead: the key and tokens exist now and the store follows in the same day's work
  ([[nixsurfer-credential-store]]). The gap is real and bounded, and it is named here rather than
  left implicit — until that store lands, the Surface's disk holds an admin key in the clear.

## Amendment (2026-10-02): the two stations hold the same groups ([[nixsurfer-station-parity]])

Decision 3 gave nixsurfer the two operator pages a merge needs and left its other memberships
where its months as a personal laptop had put them. Four service groups NixMain holds stayed
closed to it: `acc_dndlog` (the campaign sites), `acc_ntfy` (the alert channel),
`acc_foundryvtt` (the game table) and `acc_craig` (the recording dashboard). It bit within two
weeks: a research session on 2026-10-01 could not read the two campaign sites from nixsurfer,
and the session of 2026-10-02 re-published them from it and could not open them, so their
proof was the job logs and the files on msa2.

Daniel, 2026-10-02, on the four: *"all four"*. On reach neither station has: *"no, getting
the groups on equal footing with nixmain is enough"*.

1. **An admin station holds every mesh group the other admin station holds.** nixsurfer joins
   the four. Which groups that means is asked of the file, never of a list written here:
   `grep -n 'data.netbird_peer.nixmain.id' netbird/groups.tf`.
2. **`acc_exit` stays closed to both** — decision 4, unchanged.
3. **Nothing wider.** What neither station reaches stays closed: a ping, Gatus on watchpi
   directly, msa2's control daemons, the server-to-server doors. And nixsurfer still cannot
   log into NixMain; that grant runs one way (Daniel: *"by design, not to be changed"*).
4. **Nothing enforces rule 1.** It is this section, the comment on `admin` in
   `netbird/groups.tf` and the command in `docs/runbook-admin-station.md`; a group that names
   one station and not the other passes the gate. The agent proposed leaving it at that and
   named a gate check as the enforcing version; Daniel: *"ok"*.

Two of the four cost something, and both costs are ones NixMain already carried. ntfy has no
login, so every member of `acc_ntfy` can publish any topic — an alert to Daniel's phone
included — and nixsurfer is now one more. `acc_foundryvtt` is a seat per device
([ADR-0028](0028-livekit-foundry-av-stack.md)); nixsurfer's is a seat for checking, not for
play — Foundry has no Gatus row, so a peer in the group is the only way to prove the door.

The runbook's steps for a new and for a lost station named three groups — `admin`, `acc_hub`,
`acc_status` — and were short from the day they were written: followed as written, a lost
Surface stayed in every other service group it held. Both steps now run the command instead.

## Amendment (2026-10-17): SSH into nixsurfer is allowed

Daniel, 2026-10-17: *"note: the idea of ssh being dissallowed on it is wrong"*. His words of
2026-09-16 above — *"NO ssh into nixsufer, i will operate it directly."* — closed the question of
reaching the estate from Windows through the Surface; read later as a rule against any SSH into
nixsurfer (session #4 of [[lan-topology-rework]]), they are not one, and the Alternatives' "a
standing door into the Surface is a door however it is gated" no longer holds. The door was
declared all along: `admin_tcp` opens port 22 on `frd_me_nixsurfer` to the `admin` group, one way,
so NixMain logs in as `daniel@nixsurfer` — measured 2026-10-17, direct over the LAN — while
nixsurfer still cannot log into NixMain.
