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
   repo's secrets (nixci, forgebee) from here silently re-encrypts them to THIS repo's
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
   at the gate. In another repo, point it at that repo: `--root <its clone>` reads that
   repo's `.sops.yaml` and files the same way (all five box repos, 2026-10-03). Treat any
   extra or missing key it names as re-encrypt before anything else happens.
7. **A touch has fifteen seconds, and a missed one reads like a wrong key.** A decrypt whose
   touch does not come ends in `yubikey plugin: Failed to decrypt YubiKey stanza` for the key
   that is plugged in — beside `Could not open YubiKey` for the one that is not — and exit 128.
   Nothing is wrong: run it again. When the person is not sitting at the key, say when it will
   blink and run the decrypt in a loop that stops at the first success (2026-11-11: four
   windows ran out before one was touched).

## Editing this repo's secrets

From the repo root: `nix develop --command sops <path>` — CWD is already right, the
creation rules match by path. Steps 3–6 still apply.

One value can be set with no editor and no plaintext file, and without reaching any process's
arguments:

    read -rs value
    printf '%s' "$value" | jq -Rs . | nix develop --command sops set --value-stdin <path> '["NAME"]'

`sops set` wants a JSON string, which `jq -Rs .` makes: a raw value is refused with exit 7 and
the file left alone, and so is a run that cannot open the file. The data key and the recipients
stay byte for byte as they were, so every recipient still opens it (fired 2026-10-30, sops 3.13.3).

## When a reader moves to a copy it already has

A value encrypted twice — a container's own file and a host's (`new-service-onboarding.md`, the
lane-1 secret) — can change readers with no edit at all: the change points the new reader at the
copy it can open, and the dry activation proves the copies equal before the merge. Build and
dry-activate it on the host («Before a re-key is merged», its step 3): sops-nix renders the new
reader's file in a new generation under `/run/secrets.d/`, and its hash goes against the live copy
where the old reader holds it — inside a container, `systemd-run -M <name> --wait --pipe -q
--collect` running `sha256sum` on the file — compared on the box, printing EQUAL or DIFFER and never
a hash. A copy nothing has read back since it was written is the case this proves: vaultwarden's
two, one made from the other in August, were EQUAL on 2026-11-25, so its move needed no YubiKey.

## Editing another repo's secrets

`cd` into that repo, use ITS devShell if it has one (age-plugin-yubikey must be in
PATH), pass `--config` explicitly, and run the recipient check against THAT repo's
`.sops.yaml` when done. Never edit foreign secrets from this repo's directory — that is
the mistake that opened [[sops-recipient-guard]]. ⚠ The box repos' own gates do not
run the recipient check yet ([[sops-recipient-guard-box-repos]]), so run this repo's
against them by hand (step 6, `--root`): nothing else will.

## When a recipient changes

Who can open a file is a list inside the file. Editing `.sops.yaml` changes nothing until
the files are re-keyed, and the two ways of doing that are not interchangeable.

**A recipient is added** — a new host, a new container. `sops updatekeys <file>` gives the
newcomer a copy of the file's data key. One touch per file.

**A recipient leaves** — a key lost, exposed or retired. `updatekeys` is the wrong tool
here: it takes the name off the list and keeps the data key, which the leaving key has
already held (measured 2026-10-01 on sops 3.13.3: after `updatekeys` the data key and every
value's ciphertext were unchanged). The file needs `sops rotate`, which makes a new data
key, and [`tools/sops-rekey.sh`](../tools/sops-rekey.sh) runs that over every tracked file
that lists the leaving key:

    # .sops.yaml first: the leaving key out, its replacement in
    tools/sops-rekey.sh --list --replace <old>=<new> --rm <other>   # what it would do
    tools/sops-rekey.sh --replace <old>=<new> --rm <other>          # one touch per file

Run it in your own terminal. It names each file as it asks for the touch, retries a missed
one, and never writes a file before the new version has been checked. After an
interruption, run the same command again: finished files are skipped. A bare `sops rotate`
run twice with the same flags lists the new key twice, and the recipient check does not
see that. In another repo, `cd` there first — it re-keys the repo it is run in.

A re-key does not reach the history. Every earlier version of a file still opens with the
key that left, in every clone, so when that key was exposed the values themselves need
new values. (The one time this was weighed, only NetBird's API token moved: ADR-0009's
2026-10-30 amendment.)

A key kept inside a sops file is exposed with that file. Each container key in
`secrets/hosts/msa2-*-ctr.yaml` is one, and it opens that container's `secrets-container.yaml`,
so a value written there stays readable to whoever could open the old file until the
container's key is replaced too. Replacing one takes two landings: `<svc>-age-seed` does not
run again on a new value, so a key and its re-key in one landing would restart the container
on the stale key, with its service down (read from the unit, not fired yet).

### What a re-key restarts

More than its diff suggests. A pod's `secrets.yaml` is part of the pod's store source, so
new ciphertext restarts every running pod whose file changed, although no value did; and a
container that decrypts its own file restarts when that file changes. Since 2026-12-01 a file
also restarts every running pod and host daemon that reads a value from it outside its own
folder ([[lane2-sops-binds]]): `app/matrix/secrets.yaml` restarts livekit too, the five
folders kestra reads from restart kestra, `app/hub/secrets.yaml` restarts update-control and
agenda-control, the games' three files restart games-control, and the cache's key file
restarts harmonia. `systemctl show` does not list a unit's triggers; `systemctl cat <unit>`
names a store file under `X-Restart-Triggers=`, and that file lists them (read 2026-12-01).
Re-keying every
file therefore restarts every running pod and those containers on msa2 in one landing —
on 2026-10-01 the dry activation listed fifteen pods, six containers and
`foundryvtt-smoke-start`, and nothing on nas or kopia. No reboot. Pick the moment, and
look at the hub for a recording or a job in flight first.

In a box repo the landing is the box's ordinary one: a Pi switches and reboots once
(tryboot), and nixci switches without a reboot — on 2026-10-03 the dry activations of all
five re-keyed systems listed a dbus reload and nothing else.

### Before a re-key is merged

On a branch nothing is at risk: git still holds every file as it was. The risk is the
landing — a host that cannot open its files rolls back and quarantines, the applier on
forgebee fails its next tick, and wallbee's next fetch of Gatus's config fails on the secrets it
re-reads, while the running pod keeps the values it started with. So every reader opens the new
files before the merge:

1. **The files.** The recipient check (step 6 above) is green, and
   `tools/sops-rekey.sh --list …` finds nothing left.
2. **Each YubiKey, alone.** `sops decrypt <file> > /dev/null` with one key plugged in at a
   time. Use `secrets/nixmain-store.yaml` and `secrets/nixsurfer-store.yaml`: no machine
   reads those two, so no other step proves them. The re-key itself never reads a new
   file back — it decrypts the old one — so a YubiKey's copy in a new file is proven only
   here. To be sure the decrypt came from the key you mean, give sops that key alone:
   `SOPS_AGE_KEY_FILE` pointing at a file that holds only what `age-plugin-yubikey
   --identity` prints with that key plugged in (a pointer to the key, not a secret).
3. **Each flake host** builds the branch and dry-activates it. sops-nix decrypts for real
   in a dry activation — it renders a new generation under `/run/secrets.d/` and leaves
   `/run/secrets` pointing at the live one — so this proves the host opens every file it
   reads, lists what would restart, and comparing the two generations proves that no value
   changed. ⚠ **The exit code is not the verdict.** `dry-activate` exits 0 when sops-nix
   cannot decrypt — fired on wallpi on 2026-10-03 with a copy that lacked wallpi's own
   entry: it printed `failed to decrypt … 0 successful groups required, got 0` and
   `Activation script snippet 'setupSecrets' failed (1)`, wrote no new generation, and
   exited 0. The verdict is that no such line was printed and that a new generation
   appeared whose files equal the live ones, name by name and byte by byte:

       src=$(nix flake metadata --json . | jq -r .path)
       nix copy --no-check-sigs --to ssh://root@<host> "$src"
       ssh root@<host> nix build --no-link --print-out-paths \
         "path:$src#nixosConfigurations.<host>.config.system.build.toplevel"
       ssh root@<host> <that toplevel>/bin/switch-to-configuration dry-activate
       # then, on the host: cmp every file of the new generation against the live one,
       # printing names only

   The source is copied and the host builds it, because a station cannot hold msa2's
   images.
4. **Each container that decrypts its own file** dry-activates its new system from the
   inside. Its system path is `SYSTEM_PATH` in the new toplevel's
   `etc/nixos-containers/<name>.conf`:

       systemd-run -M <name> --wait --pipe -q --collect <SYSTEM_PATH>/bin/switch-to-configuration dry-activate

   `--collect` matters: without it, a command that exits non-zero leaves a failed unit
   inside the container, and msa2's health sweep counts it as a fault. Any other look
   inside a container is the same — give the probe its own `PATH` and end it on `true`.

5. **wallbee** opens the three files Gatus reads through the pod's own program: as root, a
   scratch bare clone in `/run` takes the branch as its `deploy` (the fetch's own lazy
   credential helper and deploy token), and `gatus-secrets-env CLONE OUT` writes an env file
   whose hash must equal the live `/run/gatus-pod/gatus.env` — the files open with the box's key
   and no value changed. Fired both ways on 2026-11-13 against `main`: the box's key EQUAL, a
   throwaway key refused by name. After the landing its next fetch re-reads them and restarts
   the pod only when a value changed (`modules/gatus-pod.nix` in wallbee's repo); watchpi did
   this step until it retired. **forgebee**, the applier since
   2026-11-11, opens the two it reads — `secrets/netbird-token.yaml` and
   `secrets/cloudflare-tofu.yaml` — the same way, with its own key at the same path and the
   `sops` on `manamesh-tofu`'s PATH (`netbird/README.md`, «How the provider moves», step 2). Its
   reconcile opens both on every tick, so after the landing one kicked tick that passes is the
   proof (2026-11-11: both boxes opened the re-keyed files before the merge, and the files as
   they were on main refused forgebee): `sudo systemctl start manamesh-reconcile` waits for the
   tick and fails with it, and `sudo manamesh-applier status` names a pass recorded after the
   start — a tick that changes nothing writes no line of its own.
6. **Each box with its own repo** — nixci and probepi (wallpi, watchpi and buildpi until they retired), when
   their repo is re-keyed — proves itself the way a flake host does, except that msa2
   builds its system and the box only downloads it. The branch's tree goes to msa2
   (`git archive <branch> | ssh root@msa2 'tar -x -C <dir>'`, so the station evaluates
   nothing), msa2 builds `path:<dir>#nixosConfigurations.<box>.config.system.build.toplevel`,
   and the box fetches that system from the estate cache, which serves whatever is in msa2's
   store: `sudo nix-store --realise <toplevel> --max-jobs 0` with
   `http://nixcache.manamesh.org:5000` and its key as extra substituter — the Pi
   self-update's own command; nixci has both in its settings. Then the dry activation and
   the comparison, as root on the box (`daniel@<box>`, passwordless sudo). On 2026-10-03
   msa2 built each of the five in 6–66 s (15–21 small derivations), and each box rendered
   every secret equal to its live one.
7. **The break-glass copy**, when that key changed: the drill in
   [`runbook-breakglass.md`](runbook-breakglass.md).
