# Runbook — editing sops secrets without losing a host

Secrets in this estate are sops-encrypted files that only the intended machines (and
Daniel's YubiKey) can read. Editing them is trap-prone in ways no gate can catch: the
tool picks its configuration from your working directory rather than from the file you
are editing, two of its flags silently do nothing in the wrong position, and a failed
write can destroy the file it was replacing. This runbook is the procedure; a wrapper
that makes the traps impossible is queued (sops-edit-wrapper). The recipient set is no
longer one of the traps a gate cannot catch: since 2026-09-26 `sops-guard` asserts it on
every merge, and `tools/sops-recipients.py` is the same check by hand (step 6).

Baseline: run sops from the repo's devShell (`nix develop --command sops`) — it holds
`age-plugin-yubikey`. The operator's identities are the two YubiKey stubs in
`~/.config/sops/age/keys.txt` and nothing else — no age secret key is kept on disk, so
every decrypt costs a touch — and a key is never typed or pasted into a command line, not
even into a format check, because the shell writes its history to the plain disk
(leaked-age-key-scope). Secret **plaintext belongs only in the session scratchpad** —
never in the repo working tree, not even transiently. Two reasons, and neither depends
on where the checkout happens to sit: this is a git tree, so a stray `git add -A`
commits it (and the guards only catch the shapes they know), and a checkout may live
inside a cloud-synced directory — this repo's did until it moved out on 2026-08-31 —
where plaintext leaves the machine before you can delete it. `.gitignore` is a boundary
for neither.

## The traps, and the moves that avoid them

1. **`sops` picks `.sops.yaml` by CWD, not by the file's path.** Editing another
   repo's secrets (nixci, forgepi) from here silently re-encrypts them to THIS repo's
   recipients, dropping their host key — the box then fails at activation, nothing
   fails earlier. `cd` into the target repo AND pass `--config <path>`.
2. **The two global flags take opposite positions.** `--config` goes **before** the
   subcommand; `--filename-override` goes **after** it — each silently does nothing in
   the other's place. They answer different questions: CWD/`--config` picks *which*
   `.sops.yaml` loads, while the encrypted file's path picks *which* `creation_rule`
   inside it applies — so scratchpad plaintext (where plaintext must live) matches no
   rule at all without the override. That path is taken **relative to the directory
   holding the `.sops.yaml` that loaded**, never to your CWD, and the **first** matching
   rule wins (measured 2026-09-26, sops 3.13.3) — which is why a specific rule must sit
   *above* the catch-all, and why an override value is written as a repo-relative path.
3. **`sops … > "$TARGET"` truncates the target before sops runs.** A failing encrypt
   leaves a 0-byte secrets file, and `set -e` then skips any rollback written below
   it. Encrypt to a temp file and `mv` into place.
4. **Decrypt once; read every key from that plaintext.** A verify loop calling
   `--extract` per key costs one YubiKey touch per key.
5. **Write the secret last, after the code is committed.** A `git reset --hard`
   discards the secrets change and wastes every touch it cost.
6. **Verify the recipient set after every write.** `nix flake check` cannot see a
   wrong-recipient encryption; the target box only fails at activation. In this repo
   the check is one command, and it costs no touch — a recipient is a public key:

       nix shell --inputs-from . nixpkgs#python3 nixpkgs#yq-go --command \
         python3 tools/sops-recipients.py

   It compares every governed file against the rule `.sops.yaml` picks for it and names
   any key missing or extra. Run it before you commit; `sops-guard` runs the same check
   at the gate. Where it does not exist yet (another repo, below), read the recipients
   by eye — `yq '.sops.age[].recipient' <file>` — against that repo's `.sops.yaml`, and
   treat any extra or missing key as re-encrypt before anything else happens.

## Editing this repo's secrets

From the repo root: `nix develop --command sops <path>` — CWD is already right, the
creation rules match by path. Steps 3–6 still apply.

## Editing another repo's secrets

`cd` into that repo, use ITS devShell if it has one (age-plugin-yubikey must be in
PATH), pass `--config` explicitly, and run the recipient check against THAT repo's
`.sops.yaml` when done. Never edit foreign secrets from this repo's directory — that is
the mistake that opened [[sops-recipient-guard]]. ⚠ The five box repos have no recipient
check of their own yet ([[sops-recipient-guard-box-repos]]), so there the reading is by
eye and this rule is the only guard.
