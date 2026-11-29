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
PIN to type and none to lock out. The FIDO2 side of the key does have a PIN: it guards Daniel's
browser passkeys and, since 2026-09-27, akadmin's sign-in at Authentik's admin door, which asks for
the PIN and a touch every time (ADR-0090) — both keys are registered there.

## What each station can do

| | nixmain | nixsurfer |
|---|---|---|
| root SSH to msa2 / nas / kopia | yes | yes (ADR-0089) |
| `daniel@` the standalone boxes | yes | yes — each box repo took the key 2026-09-20; probepi's had it from its first commit (2026-10-17) |
| SSH into the other station | yes — `daniel@nixsurfer` (`admin_tcp`; ADR-0089's 2026-10-17 amendment) | no — one way, by design |
| decrypt/edit sops secrets | yes, with a YubiKey | yes, with a YubiKey |
| merge on both GitLabs | yes | yes |
| reads the hub + Gatus (`estate-sync.sh`) | yes | yes (ADR-0089) |
| opens every service page (`acc_*` groups) | yes | yes — the same groups as nixmain since 2026-10-02 (ADR-0089's amendment) |
| routes through the Mullvad exit | no, deliberately | no, deliberately (ADR-0037) |

Neither admin station may join `acc_exit`: the exit pod runs on msa2, so an msa2-down
incident would take an admin station's internet away exactly when it is needed to fix msa2.

The two stations hold the same mesh groups, so either one can open a service to check it
after changing it. What neither reaches — a ping, Gatus on watchpi directly, the control
daemons on msa2, the server-to-server doors — stays closed, and nixsurfer cannot log into
nixmain: that grant runs one way, by design (ADR-0089's amendment).

## Day to day

**Secrets.** Plug a YubiKey in and run sops; it blinks and waits for a touch, and the blink
window is short — miss it and sops fails with *"no master key was able to decrypt"*, which
reads exactly like a broken setup but is not. Just run it again and touch the key.

- on nixmain: `nix develop --command sops <file>` — `age-plugin-yubikey` is not on its PATH,
  so a bare `sops` fails with *executable file not found*.
- on nixsurfer: plain `sops <file>` — the plugin is a system package there (ADR-0022).
- follow [`runbook-sops.md`](runbook-sops.md) for any edit, and check the recipient set after
  writing. In this repo the gate checks it too; in the box repos nothing does, and a
  wrong-recipient encryption only fails when that box activates.

**The forge and GitLab.** Each station holds its own login on each GitLab, and git routes by
remote host through `!glab auth git-credential`. nixmain logs in to the forge with a token,
`glab-workstation-nixmain` (`api` + `write_repository`), kept in the keyring, and to msa2's
GitLab with glab's web login (OAuth, through the `manamesh glab CLI` app that
`hosts/msa2/gitlab-users.nix` declares): a two-hour access token that glab renews with a
refresh token kept in `~/.config/glab-cli/config.yml`. The keyring and that folder both live in
the store. It stays OAuth (Daniel, 2026-11-13). nixsurfer holds a token on each GitLab. `glab`
itself defaults to one host, so inside a clone of another one, set it once per clone:

```sh
glab config set host forge.manamesh.org     # writes THIS clone's .git/glab-cli/config.yml
```

It is per-clone and lives inside `.git`, so a fresh clone needs it again.

**Checking how git logs in** is reading its helpers, `git config --get-regexp '^credential'`,
and `glab auth status`, which masks the token. Never `git credential fill`: what it prints is
the credential itself, and since git 2.41 an OAuth login answers with an
`oauth_refresh_token=` line beside `password=`, so a filter on `password=` lets the refresh
token through — how one reached a session's transcript on 2026-11-13
(glab-refresh-token-leak).

**A login that reaches a transcript is rotated.** A token is revoked and a new one minted.
nixmain's web login to msa2's GitLab rotates with one renewal: that GitLab revokes a refresh
token in the same second it issues the next, and glab renews at its first call after the
`oauth2_expiry_date` in its config. The proof is a replay of the old value — kept in the
session's RAM scratch folder, never printed — answered `400 invalid_grant`. To end every glab
web login of the account at once instead, revoke `manamesh glab CLI` under Applications →
Authorized applications; glab then needs its web login again.

**SSH.** `root@msa2|nas|kopia`; `daniel@nixci|forgebee|wallbee|probepi` — all answer
from either station.
Bare peer names resolve over NetBird DNS — `getent hosts msa2`.
Each station's `~/.ssh` lives in its store and is kept by hand. nixmain pins every box's host key
in `known_hosts` and has no `config`; nixsurfer's `config` names the boxes — `root` for the flake
hosts, `daniel` for the standalone boxes, both with `id_ed25519_estate` — and its `known_hosts`
pins each box's ed25519 key. A box that joins goes into both, its key checked against its sops
recipient first (`ssh-keyscan -t ed25519 <box>` piped to `ssh-to-age`): nixsurfer lacked forgebee,
wallbee and probepi until 2026-11-29.
The boxes keep different clocks: msa2, nas and kopia run Europe/Berlin (`modules/base.nix`),
nixci, forgebee, wallbee and probepi UTC (each box repo's `configuration.nix`) — so prefix
`TZ=UTC` on every remote `journalctl --since`, whose times are read in the box's zone.
SSH is for verification, not mutation: let the reconcile loops converge, and close root
sessions afterwards. A login that ends while the box is switching can fail its update unless
its user lingers: on msa2, nas and kopia every account that can log in lingers and the build
checks it (`modules/base.nix`); on the standalone boxes it is each repo's to say.

**Trying an estate build on NixMain.** NixMain's desktop shell exports `LD_LIBRARY_PATH` with
a library of its own, newer system (`…-alsa-lib-…/lib`), and a program built from the estate's
release nixpkgs that picks it up dies on `GLIBC_2.4x' not found` — a python environment at
`import av`, a pinned chromium at start. Run such a program as `env -u LD_LIBRARY_PATH …`. It
is the workstation's shell and says nothing about the build.

**A session's scratch folder is in RAM.** An agent session keeps its working files under
`/tmp`, which is a tmpfs on both stations, so a reboot takes them — on NixMain that includes
every switch to Windows. What has to outlive the evening goes into the task's Log, into the
merge request that carries the work, or under `~/.local/state/`.

## nixsurfer's credential store

nixsurfer travels in a bag, so the things on it that open the estate do not sit on its disk.
They live in one encrypted file that a YubiKey touch opens after login, mounted straight over
the directories programs already use — so nothing changed its paths, and with the store closed
those paths are empty. Closed is the state after every reboot; there is no other way to close
it. nixmain has the same mechanism for a different reason (Windows shares its disk); this
section is written for nixsurfer, and nixmain differs only in names.

**What is inside:** `~/.ssh` (the admin key that is root on all eight boxes), `~/.config/glab-cli`
(both forge tokens), `~/.config/gh` (the GitHub CLI token — github.com deploys nothing on the
estate, but a merge to nixsurfer's or megbook's `main` updates that laptop),
`/var/lib/netbird-mesh` (the mesh identity), the Nextcloud app password and, since 2026-10-29,
KWallet (`~/.local/share/kwalletd`: Brave's cookie key and the Nextcloud desktop client's login —
nixsurfer's ADR-0028).
With it closed the tablet has **no mesh, no SSH and no forge** — that is the point, and it is why
the machine still updates itself: the update engine pulls github over HTTPS with a root-owned
deploy key that was never in the store (its ADR-0003).

**Opening it.** `nixsurfer-unlock` runs by itself at the top of the login terminal, ahead of the
update engine, and can be run by hand any time. With no key plugged in it prints one line and
stops — that is a normal tablet login, not a fault. With a key in, touch it when it blinks.

| exit | meaning |
|---|---|
| 0 | open — now, or it already was |
| 2 | no YubiKey attached; the store stayed closed |
| 1 | **refused** — a plain-disk mountpoint was not empty or could not be read, or systemd could not open it |

Exit 1 is the one to stop at. Each mountpoint is an empty, immutable directory (`chattr +i`,
root 0755), so a program writing there while the store was closed should have failed; if one is
not empty, something got through. Look at what is there, move anything wanted into the store,
empty the directory and `chattr +i` it again. The 0755 matters: `nixsurfer-unlock` runs as
`daniel` and refuses a mountpoint it cannot list, so a root-only 0700 one refuses forever.

**Creating one** (done once per station; every path below is that station's own name):

```sh
IMG=/var/lib/nixsurfer-store.img
sudo touch $IMG && sudo chmod 600 $IMG && sudo chattr +C $IMG && sudo fallocate -l 64M $IMG
KF=/run/nixsurfer-store.formatkey                       # a random formatting key, RAM only
sudo sh -c "umask 077; head -c 64 /dev/urandom > $KF"
sudo cryptsetup luksFormat --type luks2 --batch-mode --key-file $KF --label nixsurfer-store $IMG

# each YubiKey ALONE on the bus — `auto` refuses to choose between two. Two touches each.
sudo systemd-cryptenroll --unlock-key-file=$KF --fido2-device=auto \
  --fido2-with-client-pin=no --fido2-with-user-presence=yes --fido2-with-user-verification=no $IMG

# the recovery key: stdout is the key itself, stderr is the prose around it
( umask 077; sudo systemd-cryptenroll --unlock-key-file=$KF --recovery-key $IMG > /run/user/1000/rk )

# prove BOTH keys open it before destroying the formatting key — after this there is no way back
sudo systemd-cryptsetup attach nixsurfer-store $IMG - fido2-device=auto,headless=true
sudo mkfs.ext4 -L nixsurfer-store -m 0 /dev/mapper/nixsurfer-store
sudo systemd-cryptsetup detach nixsurfer-store
sudo systemd-cryptenroll --wipe-slot=0 $IMG && sudo shred -u $KF
```

`cryptsetup`, `mkfs.ext4` and `chattr` are not on a station's PATH — get them with
`nix shell nixpkgs#cryptsetup nixpkgs#e2fsprogs`. `chattr +C` (nodatacow) must be set while the
file is still zero-length or btrfs ignores it. `systemd-cryptenroll $IMG` with no action lists
the slots, which is how you check before the wipe: two `fido2` and one `recovery`.

The recovery key goes to `secrets/nixsurfer-store.yaml` in this repo — both YubiKeys and the
break-glass paper, **no host key**, because a host key would sit on the very disk the store
exists to protect (`.sops.yaml`). Put it there before rebooting: it is in RAM, and `/tmp` is a
tmpfs now too.

**Making `/tmp` a tmpfs, which a station wants so sops plaintext never touches the disk, needs
one rider**: send nix's build scratch elsewhere, or a local kernel build fills RAM. The trap is
which "elsewhere" — an explicitly-set `build-dir` is validated and the check walks **ancestors**,
so `/var/tmp` (1777) and *everything under it* are refused with `Path "/var/tmp" is
world-writable or a symlink`, and every build that must run a builder stops. Use a path that is
non-world-writable the whole way down (`/var/lib/nix-build`, created by a tmpfiles rule), and put
it in `nix.conf` — **not** as `TMPDIR` on the nix-daemon unit, because `root` builds in an
in-process store that never consults the daemon, and root is who an update engine builds as.
Measured on nixsurfer 2026-09-20, after it broke that machine's builds for an hour.

**Moving a directory in** (store open and mounted, the program using it stopped): `cp -a` it into
`/var/lib/nixsurfer-store/<name>`, then empty the plain directory and make it `root:root 0755`
and `chattr +i`. From then on the bind mount serves it.

### When it will not open

- **One YubiKey lost.** The other opens it. Plug the replacement in beside the survivor and
  `sudo systemd-cryptenroll --unlock-fido2-device=<survivor> --fido2-device=<new>` plus the
  `--fido2-with-…` flags above — paths from `systemd-cryptenroll --fido2-device=list`, because
  `auto` refuses to choose between two. Then wipe the lost key's slot.
- **Both lost.** The store's recovery key is in `secrets/nixsurfer-store.yaml`, and with both
  YubiKeys gone only the break-glass key opens it. That key is typed on the offline stick and
  nowhere else, so the recovery key is read off the stick's screen — "Using it" in
  [`runbook-breakglass.md`](runbook-breakglass.md) — never decrypted on a station.
  `sudo systemd-cryptsetup attach nixsurfer-store /var/lib/nixsurfer-store.img -` asks for the
  recovery key, then `sudo systemctl start nixsurfer-store.target` does the rest. Enroll new
  YubiKeys before anything else.
- **It says only "a dependency job failed", and the unlock adds that the unit logged nothing.**
  Something closed the volume *behind systemd's back* — `systemd-cryptsetup detach` rather than
  `systemctl stop`. That unit is `RemainAfterExit`, so it still reads `active` while
  `/dev/mapper` is empty, and systemd will not re-run what it believes is already done.
  Resync with `sudo systemctl stop 'systemd-cryptsetup@<name>\x2dstore.service'`, then unlock
  normally. **Always close the store through systemd**; the `systemd-cryptsetup attach` in the
  both-keys-lost path above is fine, but its `detach` twin is the trap.
- **The store file is gone.** Make a new one. NetBird re-enrolls with a fresh setup key, the
  forge tokens and app password are minted again — but the admin SSH key went with it, so the
  eight boxes need another trusted key first, which is what the *other* station is for.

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
4. **Mesh reach:** add the peer to `admin`'s `peers` list in `netbird/groups.tf`, and to every
   other group the stations are in — an admin station holds the same groups as the others
   (ADR-0089's amendment), and nothing in the gate checks it. The file says which groups:
   `grep -n 'data.netbird_peer.nixmain.id' netbird/groups.tf`. Never `acc_exit`. ⚠️ **Read the
   live membership first** — a declared `peers` list makes Terraform own the whole group, and a
   member the list omits is stripped on the next reconcile.
5. **Forge tokens**, minted by Daniel in the browser and pasted at `glab auth login`'s hidden
   prompt on the machine itself. Never through an agent: a token that reaches a transcript has
   to be rotated.
6. **The credential store**, last — it needs the SSH key and the tokens to exist before it
   can hold them. See the section above; its recovery key lands in this repo in the same
   session it is minted, because it lives in RAM until it does.

## Losing a station

A lost or stolen admin station costs a revocation, not a re-key, and that is by design — no
admin station is a sops recipient, so no manamesh secret is readable on its disk. (NixMain's
host key was one until 2026-10-01; it left with ADR-0009's amendment of that day.)

1. Remove its peer from **every** group that lists it in `netbird/groups.tf` — `admin`, every
   service group and the nix cache's — and merge. The file says which lines:
   `grep -n 'data.netbird_peer.me_nixsurfer.id' netbird/groups.tf` for the Surface,
   `'data.netbird_peer.nixmain.id'` for the desktop. This is "Revoke one machine" in
   [`new-user-onboarding.md`](../new-user-onboarding.md), which also has the cleanup that
   follows: deleting the peer and dropping its `frd_me_*` group, key and output. The mesh
   reconcile applies it within ~30 minutes; to cut it off *now*, delete the peer in the
   NetBird dashboard — break-glass, and the next reconcile re-asserts the declared state
   (this repo's ADR-0022, the mesh auto-reconcile — not nixsurfer's ADR-0022 above; the two
   repos number independently).
2. Delete its key line from `modules/base.nix` and from each standalone box's repo.
3. Revoke its logins on both GitLabs: a token under Access tokens, a glab web login (nixmain's
   on msa2's GitLab) by revoking `manamesh glab CLI` under Applications → Authorized
   applications.
4. If it held a GitHub CLI token — nixsurfer does, and nixmain has one too — revoke the GitHub
   CLI grant at github.com → Settings → Applications → Authorized OAuth Apps. The grant covers
   every machine at once, so log the surviving station's `gh` back in afterwards (on nixsurfer
   with `--insecure-storage`, which keeps the token inside the store — its ADR-0022 §9).
5. Nothing else. Its YubiKey-opened store is ciphertext without the key, and the estate's
   secrets never had a copy there. Its Obsidian vaults are not in the store: the desktop client
   keeps them on the plain disk (`~/NCRepoSync`, by Daniel's call — nixsurfer's ADR-0028), so
   whoever has the tablet can read them.

## Losing a YubiKey

The other key opens everything — both are recipients of every secret (`.sops.yaml`). Enroll a
replacement from the surviving key, then swap the lost one for it in `.sops.yaml` and re-key
every file with `tools/sops-rekey.sh --replace <lost>=<new>`, here and in every box repo
("When a recipient changes" in [`runbook-sops.md`](runbook-sops.md)). Not `sops updatekeys`:
that keeps the data key the lost YubiKey can still open. If **both** are gone, the offline
break-glass key is the way back in; it is the only path, so treat it as the real backstop
(ADR-0009, [`runbook-breakglass.md`](runbook-breakglass.md)).

A key lost while it still opens the estate is an emergency, not a chore: until its identity is
out of `.sops.yaml` and every file re-keyed, whoever holds it can read every secret the estate
has.

The lost key is also one of akadmin's two sign-in keys at Authentik's admin door — useless
without its PIN, but still one to retire. Sign in there with the other key, delete the lost one
under *Settings → MFA devices* (the row whose *last used* did not move), and only then drop its
id from `akadminKeys` in `hosts/msa2/authentik-declarations.nix`; a replacement is registered
there first and its id lands after — the other order fails the landing
([app/authentik/README.md](../app/authentik/README.md)). With both keys gone, the way in is a
recovery key Daniel creates as root on msa2.
