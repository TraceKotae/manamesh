# tools/ — the repo's own tools

These are the small programs this repository carries for working on itself: the task
board, a check of whether the estate has caught up with the repo, and the checks the
forge's gate runs on every change. Each entry says what the tool answers, how it answers,
and what it cannot see — read that last part before trusting a quiet result. The commands
an agent runs on the estate's own boxes are listed at the end.

Every tool here refuses an argument it does not take: it prints its usage and exits 2
before reading anything, so a typo never runs a different check than the one asked for.
The gate keeps this note in step with the directory: a tool with no entry here, or an
entry whose tool is gone, is red (`reflint.sh`, check 6). An entry is a level-three
heading that names the tool's path in backticks.

## In this directory

### `tools/tasks.sh` — the task queue

What work exists and what comes next: the board, the next session of each goal, the brief
a session starts from, and whether every task file is valid. The format it reads, and the
full list of its commands, is the task law: `docs/tasks/README.md`
("The tool").

- **Answers:** `lint` prints `tasks: OK — …`, or one `lint:` line per problem and exits 1;
  warnings are printed and never fail it. `new` and `close` stamp dates in UTC.
- **Cannot see:** whether anything is landing — task state is file state. `list --live`,
  and `lint` outside CI, append the `estate-sync.sh` hint for that.
- **Runs in the gate:** `tasks-lint`, on every pipeline. A flake check also compares the
  wall's board page with `tasks.sh list`, so the two cannot quietly disagree.
- Plain bash and POSIX awk; no flake needed.

### `tools/estate-sync.sh` — has the estate caught up with the repo?

Asked before merging: is a change already landing somewhere? A hint for the session,
never a gate — nothing reads its exit code.

- **Answers:** one `OK: estate in sync — …` line; or `WARN:` lines — `main` ≠ `deploy`
  (the gate is pending or red), a host still converging, staged (a reboot owed) or
  quarantined (a landing rolled back), a press or a Pi round running; or `UNKNOWN:`
  lines — the forge or the hub could not be read, `jq` is missing, or a host has no live
  deploy state. **UNKNOWN is not OK.** It always exits 0: the verdict is the printed line.
- **Reads:** the forge's `main` and `deploy` tips (`git ls-remote origin`) and the hub's
  `https://hub.manamesh.org/api/host`.
- **Cannot see:** the Pis. They land from their own repos through the Pi lane
  (ADR-0078); their facts are at the hub's `/api/host.pis`.

### `tools/reflint.sh` — do the repo's pointers still point at something?

A renamed file breaks every pointer to it without a sound; this finds them. Six checks:
relative markdown links resolve (task records in `docs/tasks/done/` and ADR bodies are
history, and skipped); the ADR index in [`docs/adr/README.md`](../docs/adr/README.md)
matches the directory both ways; task `adr:` anchors name real ADRs; backtick paths in
CLAUDE.md exist (the deliberate exceptions are
[`ci/reflint-waivers.txt`](../ci/reflint-waivers.txt), where a waiver nothing needs any
more is itself an error); CLAUDE.md stays under its line budget and carries no date; and
this note matches its directory both ways.

- **Answers:** `reflint: OK`, or one `reflint:` line per problem and exit 1.
- **Run:** `tools/reflint.sh`; `--root DIR` runs checks 1, 4, 5 and 6 against DIR.
- **Runs in the gate:** `ref-lint`, which also runs it against the seeded
  `ci/reflint-fixture/` and requires every seeded fault to be named.
- **Cannot see:** a file named in prose without a link, a path outside CLAUDE.md that is
  not a link, and `[[wikilinks]]`.
- Plain bash, grep and sed; no flake needed.

### `tools/sops-recipients.py` — who can open each secret?

Every file `.sops.yaml` governs must list exactly the recipients its rule declares:
correct ciphertext with the wrong recipients passes every other check and fails only when
the box that needs it activates. It reads public keys only, so it needs no YubiKey.

- **Answers:** `sops recipient lint: OK — …`, or one line per violation and exit 1 — a
  governed file that is not ciphertext, ciphertext no rule governs, a recipient set that
  differs from its rule (named key by key), and anything it cannot model, which it
  refuses rather than passes. Exit 2 when `yq` is missing.
- **Run** after every sops edit ([`docs/runbook-sops.md`](../docs/runbook-sops.md)):
  `nix shell --inputs-from . nixpkgs#python3 nixpkgs#yq-go --command python3 tools/sops-recipients.py`
- **Runs in the gate:** `sops-guard` — its `--self-test`, the repo, and the seeded
  `ci/sops-recipient-fixture/`.
- **Cannot see:** the five box repos' secrets; each repo would need its own copy. And a
  recipient listed twice: it compares sets, so a file re-keyed twice passes.
  `sops-rekey.sh` below is what refuses to write one.

### `tools/sops-rekey.sh` — a key leaves: every file that lists it is re-keyed

When a key that can open secrets is lost, exposed or retired, taking its name off the
list is not enough: a file's values are encrypted with a data key the leaving key has
already held. This gives every tracked sops file that lists the leaving key a new data
key and the new recipient list, one decrypt — one YubiKey touch — per file.

- **Run** from inside the repo being re-keyed, once its `.sops.yaml` says the new
  recipients: `tools/sops-rekey.sh --replace OLD=NEW --rm KEY`. `--list` first: it says
  what would be done and decrypts nothing. The procedure is "When a recipient leaves" in
  [`docs/runbook-sops.md`](../docs/runbook-sops.md).
- **Answers:** one line per file, then `No tracked sops file lists a key that leaves.`
  and exit 0; or the files that still do, and exit 1 — run it again, finished files are
  skipped. A result that is not exactly what was asked for is `REFUSED` and never written.
- **Runs in the gate:** `sops-guard` runs its `--self-test` — the pass on a seeded repo
  with throwaway keys, each refusal, and the contrast with `sops updatekeys`.
- **Cannot see:** whether the files now match `.sops.yaml` — `sops-recipients.py`
  answers that; a sops file that is not YAML, which makes it refuse the run by name; and
  the history, where every earlier version still opens with the key that left.
- Works in any repo, the five box repos included; needs `sops`, `age` and `git`.

### `tools/breakglass-ceremony.sh` — the break-glass key, made and used offline

The break-glass key is the spare for both YubiKeys: one line of text that opens every
secret, kept only on paper and metal. The few times it touches a machine — the day it is
made, the day a copy is tested, the day it is needed — go through this script, so the key
is never typed into a command by hand.

- **Run** on the offline stick, where it is `breakglass` on the PATH: `make`,
  `drill FILE`, `with-key COMMAND…`. The procedure is
  [`docs/runbook-breakglass.md`](../docs/runbook-breakglass.md).
- **Answers:** `make` ends on the key's public half, the only thing that leaves the
  machine; `drill` prints `OK. The copy opens FILE.` or `FAILED` with the reason, never a
  value.
- **Refuses,** with no override: a machine that has a network address or a default route,
  one whose addresses it cannot read, and any run whose input or output is not a terminal.
- **Runs in the gate:** `sops-guard` runs its `--self-test` — every check and refusal on
  a throwaway key.
- **Cannot see:** where the paper and metal are kept, or whether an old copy was destroyed.

### `tools/breakglass-stick.nix` — the offline stick the ceremony runs on

A live image built from this repo's own nixpkgs pin: it runs from memory, mounts no disk,
asks for no network address, and carries `age`, `sops` and the ceremony script. It holds
no secret, so it is not kept: it is built the day it is needed.

- **Run:** `nix build -f tools/breakglass-stick.nix`, then write `result/iso/*.iso` to a
  USB stick with `dd`. `--arg drillFile ./path/to/a/secrets.yaml` puts one sops file
  aboard for `breakglass drill`.
- **Answers:** an image, or a build error; the build runs shellcheck over the script.
  `nix eval -f tools/breakglass-stick.nix config.networking.useDHCP` reads a setting back.
- **Has no gate.** Nothing reds when the image stops building; the day it is needed is
  the day that shows.

### `tools/estate-graph.py` — who uses what

Docs declare what they depend on in their frontmatter (`consumes:`, `part-of:`,
`see-also:`, `adr:`, `forbids:`). This checks that every declaration resolves and that
the mesh edges agree with the policies in `netbird/`, both ways, and it keeps the reverse
lists ("Consumed by", "Components", "Related") in each referenced front door. The law is
"The estate graph" in [`docs/README.md`](../docs/README.md).

- **Answers:** `OK: estate-graph — …`, or `ERROR:` lines and exit 1. `--write`
  regenerates the generated blocks in place; `--self-test` proves its walk's own rules.
- **Run:** `nix shell --inputs-from . nixpkgs#python3 --command python3 tools/estate-graph.py`
- **Runs in the gate:** `estate-graph` — the self-test, the repo, and the seeded
  `ci/estate-graph-fixture/`.
- **Cannot see:** services that run on a host with no folder of their own, and links in
  prose — only declared edges count.

## Elsewhere — commands an agent runs on the estate's boxes

- **`manamesh-safe-stop reboot|poweroff`** — the one way to take a flake host (msa2, nas,
  kopia) down: it stops the box's services cleanly, then reboots or powers off
  ([`modules/safe-stop.nix`](../modules/safe-stop.nix)), in the runbook's order — msa2's
  pods stop before nas goes down
  ([`docs/runbook-reboot-round.md`](../docs/runbook-reboot-round.md)). The Pis have no
  such command.
- **`systemctl start --wait manamesh-stop-pods.service`** — stops every service and takes
  nothing down, so it can be drilled on a live box
  ([`modules/stop-pods.nix`](../modules/stop-pods.nix)). Start the unit, not the binary:
  the binary gets its list of services from the unit and refuses to run without it.
- **`kopia-mesh`** — the backup repository by hand, on msa2 and nas
  ([`modules/kopia-client.nix`](../modules/kopia-client.nix),
  [`docs/runbook-backups.md`](../docs/runbook-backups.md)).
