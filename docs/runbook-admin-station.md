# Admin stations — operating them, adding one, losing one

An **admin station** is a machine Daniel can run the estate from: it can log into every box,
edit the encrypted secrets, and merge to the forge — and since a forge merge deploys the
estate, that last one makes it as powerful as the estate itself. There are two, both NixOS:
**nixmain**, the desktop, and **nixsurfer**, the Surface, which exists so that estate work is
still possible while nixmain is booted into Windows (ADR-0089). Neither machine's disk is
encrypted, so what actually guards the estate is a **YubiKey Daniel carries**: the keys that
open secrets live on it, and on nixsurfer even the SSH key and forge tokens sit in a store
that only a touch opens (nixsurfer's own ADR-0022).

There are two YubiKeys — one carried, one in the drawer — and either opens everything.
Holding one *is* the credential: the age slots are PIN-never and touch-always, so there is no
PIN to type and none to lock out. The FIDO2 side of the key does have a PIN, but that belongs
to Daniel's browser passkeys and nothing here uses it.

## What each station can do

| | nixmain | nixsurfer |
|---|---|---|
| root SSH to msa2 / nas / kopia | yes | yes (ADR-0089) |
| `daniel@` the five standalone boxes | yes | not yet — each box repo takes the key in its own landing |
| decrypt/edit sops secrets | yes, with a YubiKey | yes, with a YubiKey |
| merge on both GitLabs | yes | yes |
| reads the hub + Gatus (`estate-sync.sh`) | yes | yes (ADR-0089) |
| routes through the Mullvad exit | no, deliberately | no, deliberately (ADR-0037) |

Neither admin station may join `acc_exit`: the exit pod runs on msa2, so an msa2-down
incident would take an admin station's internet away exactly when it is needed to fix msa2.

## Day to day

**Secrets.** Plug a YubiKey in and run sops; it blinks and waits for a touch, and the blink
window is short — miss it and sops fails with *"no master key was able to decrypt"*, which
reads exactly like a broken setup but is not. Just run it again and touch the key.

- on nixmain: `nix develop --command sops <file>` — `age-plugin-yubikey` is not on its PATH,
  so a bare `sops` fails with *executable file not found*.
- on nixsurfer: plain `sops <file>` — the plugin is a system package there (ADR-0022).
- follow [`runbook-sops.md`](runbook-sops.md) for any edit, and check the recipient set after
  writing: no gate catches a wrong-recipient encryption, the box only fails at activation.

**The forge and GitLab.** Each station holds its own tokens (`glab-workstation-<host>`, scopes
`api` + `write_repository`), and git routes by remote host through
`!glab auth git-credential`. `glab` itself defaults to one host, so inside a clone of another
one, set it once per clone:

```sh
glab config set host forge.manamesh.org     # writes THIS clone's .git/glab-cli/config.yml
```

It is per-clone and lives inside `.git`, so a fresh clone needs it again.

**SSH.** `root@msa2|nas|kopia`; `daniel@nixci|forgepi|watchpi|buildpi|wallpi` (those five still
take only nixmain's key). Bare peer names resolve over NetBird DNS — `getent hosts msa2`.
SSH is for verification, not mutation: let the reconcile loops converge, and close root
sessions afterwards.

## Adding an admin station

The order matters, because each step is what makes the next one provable.

1. **On the machine:** `services.pcscd.enable = true` plus `sops`, `age`, `age-plugin-yubikey`
   and `yubikey-manager` in its own config repo. ⚠️ After that switch, **unplug and replug the
   YubiKey**: udev rules apply at device-add, so a key that was already plugged in keeps its
   pre-switch ownership and pcscd — which runs unprivileged — cannot open it. The symptom is
   `LIBUSB_ERROR_ACCESS` in pcscd's journal, with `age-plugin-yubikey --list` printing nothing
   and exiting 0.
2. **Identities:** with each key in turn, `age-plugin-yubikey --identity` and append its
   `AGE-PLUGIN-YUBIKEY-…` line to `~/.config/sops/age/keys.txt` (0600). The identity lines are
   pointers, not secrets. Then **test-decrypt a real file with each key** — ADR-0009 asks for
   it, and it is the only proof that the slot, the plugin and the recipient set agree.
3. **An SSH key** for the machine (`ssh-keygen -t ed25519`, no passphrase — what guards it is
   the machine, see the store above), and its public half into `modules/base.nix` for the flake
   hosts, plus each standalone box's own repo, one landing at a time.
4. **Mesh reach:** add the peer to `admin`'s `peers` list in `netbird/groups.tf`, and to
   `acc_hub` and `acc_status`. ⚠️ **Read the live membership first** — a declared `peers` list
   makes Terraform own the whole group, and a member the list omits is stripped on the next
   reconcile.
5. **Forge tokens**, minted by Daniel in the browser and pasted at `glab auth login`'s hidden
   prompt on the machine itself. Never through an agent: a token that reaches a transcript has
   to be rotated.

## Losing a station

A lost or stolen admin station costs a revocation, not a re-key, and that is by design — no
admin station is a sops recipient, so no manamesh secret was ever readable on its disk.

1. Remove its peer from `admin`, `acc_hub`, `acc_status` and its `frd_me_*` group in
   `netbird/groups.tf`, and merge. The mesh reconcile applies it within ~30 minutes; to cut it
   off *now*, delete the peer in the NetBird dashboard — break-glass, and the next reconcile
   re-asserts the declared state (ADR-0022).
2. Delete its key line from `modules/base.nix` and from each standalone box's repo.
3. Revoke its two forge tokens on each GitLab.
4. Nothing else. Its YubiKey-opened store is ciphertext without the key, and the estate's
   secrets never had a copy there.

## Losing a YubiKey

The other key opens everything — both are recipients of every secret (`.sops.yaml`). Enroll a
replacement from the surviving key, then remove the lost one from `.sops.yaml` and re-key every
file (`sops updatekeys`, and the five box repos too). If **both** are gone, the offline
break-glass key is the way back in; it is the only path, so treat it as the real backstop
(ADR-0009).

A key lost while it still opens the estate is an emergency, not a chore: until its identity is
out of `.sops.yaml` and every file re-keyed, whoever holds it can read every secret the estate
has.
