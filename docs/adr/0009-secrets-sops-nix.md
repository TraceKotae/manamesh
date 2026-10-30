# 9. Secrets via sops-nix, with Yubikey-backed admin & recovery keys

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel
- Amended: 2026-06-06 — break-glass air-gapped (not a password manager); reuse the existing YubiKey recipients; dropped the dangling `old/cockpit/SECRETS.md` reference; service secrets co-located in `app/<svc>/secrets.yaml` (recipient policy stays central in `.sops.yaml`)
- Amended: 2026-07-22 — the stated CI guard is now real: the `sops-guard` job in `.github/workflows/flake-check.yml` rejects any file at a sops-managed path that is not sops ciphertext, and the deploy fast-forward requires it
- Amended: 2026-10-01 — the break-glass key is replaced after it was exposed, and from now on touches a machine on an offline stick only; no machine is in the admin set (NixMain's host key leaves); a recipient that leaves is removed with a new data key, not with `updatekeys` — its section at the end
- Amended: 2026-10-30 — the values the old break-glass key could open stay as they are, an accepted risk, save NetBird's API token — the last section

## Context

Declarative hosts (NixOS) and Terraform need secrets: DB passwords, the Cloudflare DNS-01 token (ADR-0006), NetBird setup keys and the API token (ADR-0002), etc. Secrets must live in the monorepo (GitOps) **encrypted**, decrypt **unattended** on each host (the pull-based deploy has no human in the loop — ADR-0008), and be **recoverable** by the admin without a plaintext master key sitting on disk. Daniel has 2× Yubikey 5.

## Decision

Use **sops-nix** with **age**, with two kinds of recipient on every secret:

- **Host keys (unattended decryption).** Each host's SSH ed25519 host key (converted via `ssh-to-age`) is a recipient; the host decrypts at activation/boot with no intervention. This is what makes the pull model work.
- **Yubikey identities (admin + recovery).** **Both** Yubikey 5s are enrolled as **`age-plugin-yubikey`** (PIV) identities and added as recipients. The private keys never leave the hardware and require a physical touch to decrypt. Two keys give redundancy — one in daily use, one stored offline / off-site.
- **Break-glass key.** A vanilla `age` keypair, generated offline and kept **air-gapped** (paper / metal stamp), is also a recipient — the last resort if both Yubikeys are lost. It is **not** kept in a daily-reachable password manager: per the malware-key-theft threat model, the recovery path must be unreachable by software on a running machine.

**Reuse the existing YubiKey recipients — do not regenerate.** Both YubiKey 5s are physical and already enrolled with `age-plugin-yubikey` (PIV) identities — recipients `age1yubikey1qv08ychwt0rsjwqpdke26dv0k4mwxnrrmfp8mmkxd5kt62sjc378sf7yza2` and `age1yubikey1q2fku27rd49ywqyyh7ec28fms4lx5we8wzjhp9hr4er4mhgtnfgxua9j6dr`. Reusing them gives immediate two-key redundancy without needing both keys physically present; before relying on them, **verify the currently-connected key can decrypt a test secret** (re-enroll a slot only if it turns out wiped). The break-glass recipient `age1p7atw2crfsxvp7nty8wa5qmek6m2vuvtqes3wkaprmwznraxaucqrfzhmw` is reused **only if** its private key is confirmed air-gapped and in hand — otherwise generate a fresh break-glass age key and air-gap it. Only the per-host SSH→age keys are newly minted (one per fresh box).

Any single recipient can decrypt, so hosts use their own key while the admin (or recovery) uses a Yubikey. `.sops.yaml` creation rules list, per path, the relevant host pubkeys + both Yubikey pubkeys + the break-glass pubkey; `sops updatekeys` re-encrypts when the recipient set changes. Secrets that CI/Terraform need (e.g. the NetBird API token) are decrypted on the self-hosted runner the same way.

**Placement (co-located).** A service's encrypted secrets live **in its own folder** — `app/<svc>/secrets.yaml` (ADR-0016) — so everything for a service stays together. Host/shared-infra secrets (Cloudflare DNS-01 token, NetBird API token, deploy SSH key) are **not** a service's, so they stay central under `hosts/<host>/` or `secrets/`. The **recipient policy stays central**: one root `.sops.yaml` whose path rules (`app/.*/secrets\.ya?ml`, `hosts/.*`, …) map each path to its recipients — the security-critical "who decrypts what" matrix is auditable in one file even though the ciphertext is distributed. A pre-commit / CI guard rejects any secrets-path file missing sops metadata, so co-location can't leak a plaintext (raw `.env` for local testing is gitignored).

## Consequences

- Encrypted-at-rest in git; no plaintext secret is ever committed.
- **Recovery is hardware-bound and simple:** plug in a Yubikey and touch it. No exfiltratable master-key file; the only on-paper key is the deliberately-offline break-glass key.
- Hosts decrypt unattended, so pull-based deploys and reboots need no human.
- Touch-to-decrypt adds friction to *editing* secrets — intended (the human-in-the-loop gate). A PIV PIN policy of `once` avoids re-prompting the PIN every operation within a session.
- **Operational caveat:** rotating a host's SSH key invalidates its recipient — re-run `sops updatekeys` (and redeploy) or that host can't decrypt at boot. Since 2026-09-26 that caveat has a tooth in this repo: the forge gate's `sops-guard` asserts every governed file's recipient set against `.sops.yaml` (`tools/sops-recipients.py`), so a forgotten `updatekeys` — or an edit made from the wrong working directory — reds at the gate instead of at the box's activation ([[sops-recipient-guard]]). The five box repos do not have it yet.
- A small toolchain dependency: `sops`, `age`, `age-plugin-yubikey`, `ssh-to-age` (all in nixpkgs).

## Alternatives considered

- **agenix** — simpler, age-only. Comparable, but sops-nix gives multi-format secrets (YAML/JSON/env/binary), partial-file encryption, and the multi-recipient + Yubikey recovery model we want.
- **Yubikey OpenPGP applet + sops PGP** — also well-supported; rejected in favour of the all-age path (age-plugin-yubikey) so there's one key ecosystem rather than age-for-hosts + GPG-for-humans.
- **A single offline age key file as recovery** (previous draft) — superseded: a hardware-bound Yubikey can't be copied off the device, and two of them remove the single point of failure.
- **Plaintext in a private repo / out-of-band** — rejected: defeats GitOps and leaks on any repo exposure.

## Amendment 2026-10-01 — the break-glass key replaced; no machine in the admin set

**What happened.** The break-glass key named in the Decision was typed into NixMain during
the June key ceremony. The ceremony read it at a hidden prompt, and then a hand-typed format
check put the whole key on a command line; the shell history kept it on an unencrypted disk
from June until 2026-09-17. Nothing shows that it was read, and nothing could show it. The
key no longer met this ADR's own condition — "confirmed air-gapped" — so it is replaced.

**Daniel's call, 2026-10-01:** full rotation, as proposed. His words are in
`docs/tasks/resecure-manamesh.md`'s Log (in `done/` once the goal closes). What changes:

1. **A new break-glass key.** Its public half is `&breakglass` in `.sops.yaml`; the recipient
   quoted in the Decision above is retired and leaves every file. The old paper and metal
   copies are destroyed last: after the five box repos have followed, and after a copy of
   the new key has opened a re-keyed file.
2. **The break-glass key touches a machine on an offline stick only** — the day it is made,
   the day a copy is tested, the day it is needed. The stick is built from this repo
   (`tools/breakglass-stick.nix`): it runs from memory, asks for no network address, and its
   script (`tools/breakglass-ceremony.sh`) refuses a machine that has one. No step is a
   command typed by hand. A key typed anywhere else counts as exposed and is replaced. The
   procedure is `docs/runbook-breakglass.md`.
3. **No machine is in the admin set.** NixMain's SSH host key was a recipient of all but two
   files from the first `.sops.yaml` on, with no decision behind it. It sits on a disk that
   Windows can read, and nothing on NixMain used it. The admin set is what the Decision
   always said: the two YubiKeys and the break-glass key.
4. **A recipient that leaves takes the data key with it.** `sops updatekeys` hands the same
   data key to the new recipient list, and the leaving key has already held it (measured on
   sops 3.13.3: after `updatekeys` the data key and every value's ciphertext were
   unchanged). A recipient that leaves is removed with `sops rotate`, which makes a new data
   key — `tools/sops-rekey.sh` runs it over every file that lists the leaving key.
   `updatekeys` stays right for a recipient that is added.

**What this does not do.** Every earlier version of every file still opens with the old
break-glass key through the git history, in every clone. The secrets themselves get new
values in the sessions that follow.

## Amendment 2026-10-30 — the old key's values stay, save NetBird's API token

**Daniel's call, 2026-10-30:** *"lets rotate netbird only."* The section above ends by saying
the secrets get new values in the sessions that follow; that now holds for one secret. His
words are in `docs/tasks/resecure-manamesh.md`'s Log (in `done/` once the goal closes).

**This is an accepted risk, not a finding that nothing happened.** Nothing shows the old key
was read, and a read of a local file would leave no trace. Only code running as `daniel` on
NixMain, or an administrator on Windows, could have read it, and either could also read
NixMain's admin key, which stays as well. Changing every value is about a hundred credentials,
and for several the wrong order stops backups, Pi landings or the gates.

**Why NetBird's token is the exception.** It works from anywhere and has the Admin role, so it
can put a new machine on the mesh, which is the one thing the admin key cannot do from outside.
The one setup key still unspent, `scar-games`, goes with it (Daniel: *"D2 yes"*): the old key may
open it in the history, nothing uses it, and a peer using it could reach nothing.

**What stays readable** to a holder of the old key and a copy of a repo's history, for good:
every value written before that repo's re-key and not changed since. That includes the six
container keys in `secrets/hosts/msa2-*-ctr.yaml`, and through them today's
`secrets-container.yaml` files, whatever is written there next. It also includes both
stations' store recovery keys.

**What changing that would take,** credential by credential, is in
`docs/tasks/done/exposed-secrets-rotation.md`'s Log.
