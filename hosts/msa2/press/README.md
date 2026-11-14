# The press — how the estate takes an update

The press is the estate's way of updating itself: msa2 works out what an update moves and
builds every box's system from it, every box then stages that system, and at the end each
box is backed up and rebooted onto it. It is being built again, in three parts, for the
boxes the estate has now ([ADR-0102](../../../docs/adr/0102-the-press-in-three-parts.md)),
and this folder is its home. So far it holds the first piece of part 1: a run that builds
all six boxes' systems on msa2 and keeps a record of what it built.

**No press runs until all three parts are built** (Daniel, 2026-11-10). The old press is
[`../update-press/`](../update-press/) with its unit `manamesh-update`; it cannot land
forgebee or wallbee and is not to be pressed. It shares nothing with what is here.

## What is built

| Part | What it does | State |
|---|---|---|
| 1 · Download and build | msa2 reads the four repos, decides what moves, builds each box's system and keeps the run as a prepared update | builds every box's system from its repo's `main`, started by hand ([[press-builds-every-box]]). Still to come: each box's own view ([[press-box-view]]), the timer, the wall's menu and a Gatus row ([[press-on-its-timer]]), and what moves ([[press-one-revision-per-input]], [[press-download-and-build]]) |
| 2 · Stage | the prepared update is merged and every box stages it | not built ([[press-stage]]) |
| 3 · Back up and reboot | every box is backed up and rebooted onto it, in order | not built ([[press-backup-and-reboot]]) |

## A run of part 1

    systemctl start manamesh-press-prepare        # on msa2, as root; waits for the run
    journalctl -u manamesh-press-prepare -f       # what it is doing

Nothing else starts it: it has no timer yet and the wall does not know it. A run:

1. **reads each repo's `main`** into a bare copy of its own on msa2, with a token that
   cannot write. A forge that does not answer is waited for, 16 tries 30 seconds apart —
   the bound the hosts' own pulls wait
   ([`forge-retry.sh`](../../../modules/deploy-pull/forge-retry.sh));
2. **builds each box's system** at exactly the commit it read, one `nix build` per box, in
   the press's order: nas, kopia, msa2, nixci, wallbee, forgebee;
3. **writes its record** after every step, and at the end deletes the runs older than
   seven days.

It touches no other box and writes to no repo: its four tokens are `read_repository`
deploy tokens, and each of the two minted for it was proven to be refused a push.

A repo it cannot read and a box that will not build are each named in the record. The
other repos and boxes are still done, and the unit still ends clean: nothing is broken on
msa2 that day, and a failed unit would page through `hosts_msa2`. **A hand starts the
run, so the hand reads the record** — there is no row for it until part 1 has its timer.

## Where a run is kept, and how to read it

    /var/lib/manamesh-press/
      runs/<run>/record.json     the run's record
      runs/<run>/systems/<box>   the system built for that box — a link into the store
      runs/<run>/logs/<box>.log  what nix said while it built
      repos/<repo>.git           msa2's bare copy of that repo

A run is named by its start in UTC, `20261115T064500Z`, since a day can hold several.

    cd /var/lib/manamesh-press/runs
    jq '{id, outcome, why}' "$(ls | tail -1)"/record.json              # the newest run
    jq -r '.boxes | to_entries[] | "\(.key)\t\(.value.state)\t\(.value.system)"' <run>/record.json
    jq '.repos | map_values({base, commit, read})' <run>/record.json

A record whose `outcome` is `prepared` is a **prepared update**: one commit per repo, one
system path per box, which is what the later parts take.

- `base` is the tip of `main` as the run read it, and `commit` is what it built. The two
  are the same for now. Once part 1 decides what moves, `commit` is a commit of its own on
  top of `base`, kept on msa2 and pushed nowhere.
- **A commit and its system paths hold for that `base` alone.** A repo's `main` moves many
  times a day, and part 2 then puts the same moves onto the new tip, which gives another
  commit and other paths. A prepared update is therefore known by its run and by what it
  moves, never by a commit (Daniel, 2026-11-14).
- `inputs` is what the commit's `flake.lock` holds each of the repo's own inputs at: the
  revision, the branch the flake asks for, where it comes from.
- The same commit gives the same system path on msa2 and on the box, so a box's own
  system can be held against the record: `readlink -f /run/current-system` on a box that
  runs its repo's `main`.

How a run ends is the record's `outcome`:

| `outcome` | What happened | The unit |
|---|---|---|
| `prepared` | every repo read, every system built | ends clean |
| `not prepared` | a repo was not read or a system did not build; `why` names each | ends clean |
| `crashed` | the program met something it has no name for; `why` holds it | fails |
| `stopped` | it was told to stop — `systemctl stop`, or the unit's six hours ran out | fails |
| `died` | it ended without a word: killed, or msa2 went down under it. The **next** start writes this, when it finds the record still `running` | — |
| `running` | it is running now — or it died and no run has started since | — |

A start while a run is in flight is refused by name, writes nothing and ends clean.

## What is kept

A run is kept seven days; then its folder goes, and with it the links that kept its six
systems from msa2's weekly collection ([`estate-gc`](../../../modules/estate-gc.nix), Monday
night). Two runs stay whatever their age: the one that just ended, and the newest one that
is prepared — so msa2's store never loses the last set of systems that built. Whether a
later part may still take a run older than seven days is that part's rule.

What a box needs only to build its own system — its build tools — is not kept by these
links and can still go on a Monday: that is [[press-box-view]].

## The roster

[`roster.nix`](roster.nix) is the one list of the press's repos and boxes, in the press's
order. The program is handed it as a file and names none of them; the later parts read the
same list. A box that joins is an entry there, with its repo's entry and that repo's
read-only token when the repo is new — a file of its own under `secrets/hosts/`, so adding
it is a plain encrypt ([`.sops.yaml`](../../../.sops.yaml)).

| Repo | Read with | Where the token lives |
|---|---|---|
| `architecture/manamesh` (the forge) | `msa2-deploy-pull`, msa2's own pull pair | `secrets/hosts/msa2-forge.yaml` |
| `manamesh/nixci` (msa2's GitLab) | `msa2-nixcache-pull`, the cache builder's pair | `secrets/hosts/msa2-nixcache-nixci.yaml` |
| `manamesh/forgebee` (msa2's GitLab) | `msa2-press-read`, deploy token 8 | `secrets/hosts/msa2-press-forgebee.yaml` |
| `architecture/wallbee` (the forge) | `msa2-press-read`, deploy token 18 | `secrets/hosts/msa2-press-wallbee.yaml` |

## What it cannot see

- **Whether msa2 holds what a box needs.** A box trusts cache.nixos.org's key alone and
  passes over what msa2 built itself, so a built system does not show that the box will
  find its packages on msa2 ([[press-box-view]]).
- **A build that is slow.** Nothing watches the build but the unit's six hours. The
  estate's download watchdog, [`manamesh-follow`](../../../modules/follow/follow.py), calls
  a unit stalled when it received under 1 MiB in ten minutes, which is every compile — it
  would stop a healthy build, so the build runs without it. A download from a cache that
  dies is ended by Nix itself after five minutes, five times over; an image that a build
  fetches and that only trickles has no signal of its own.
- **A run nobody started.** There is no timer, so there is nothing to be late against.

The program's suite ([`test_prepare.py`](test_prepare.py)) fires every ending above once,
with real git and a stand-in for `nix`. It runs where msa2's system is built, so a broken
ending fails the forge's gate.
