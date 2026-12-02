# app/dnd-worker — the recording-pipeline tool image

This image carries the deterministic stages of the Craig→Quartz pipeline. CI
jobs run it on the `manamesh-pipeline` runner lane inside a campaign-repo
checkout:

    python -m app.cli {transcribe|land-enqueue}

**ADR-0038** retired the LLM stages (`notes`/`wikilink`/`analyze`/`finalize`) —
they ran the single-shot `app/claude` generate pod — onto **agentic Claude-Code
jobs on the obsidianai portal**. Only the transcript-producing + handoff stages
remain here; `transcribe` makes the transcript and `land-enqueue` lands it +
drops a job-file the portal consumes (see `ci/recording-transcribe.yml` for the
player `-recordings` repos and `ci/recording-meetings.yml` for meeting-minutes).

The image CMD is still the Phase-7 drop-folder watcher (`python -m app.main`), but
**that pod is retired** — it has no unit, no container and no mesh peer (the peer and its
setup key went together on 2026-06-12, ADR-0027), and its `compose.yaml` was deleted on
2026-08-29. Nothing runs the watcher; the CLI stages above are what this image is for.
**The image is a nix build** (`image.nix`, ADR-0075 — [[ci-tool-images-nix]], 2026-09-03):
python, `requests`, git and git-lfs from the package set at the flake pin, the code under
`app/` at `/app`, uid 1000 with `safe.directory = *` in `/etc/gitconfig` (the runner helper
clones as root) **and the `[filter "lfs"]` block `git lfs install` writes** — a store image
has to spell what apt's post-install did for free, and without it git-lfs 3.x declines every
`git lfs pull` with one "Skipping object checkout" line and exit 0: from 2026-09-03 to 09-06
whisper was handed 131-byte pointer files and every transcript came back empty
([[dnd-worker-lfs-filter]]). `gitrepo.lfs_pull` now refuses to hand on a pointer (the stage
fails by name), and `checks.dnd-worker-tests` asserts the config against git-lfs, red on an
empty one. `hosts/msa2/ci-images.nix` docker-loads it onto msa2's daemon as
`dnd-worker:ci` whenever a converge finds the daemon without it — the daemon the runner creates every job container on —
and the three templates name it with `pull_policy: never`. No registry, no Dockerfile,
nothing to bump: it moves with the press like every nix build, and rollback is the previous
generation's loader. The tests run pre-merge in `checks.dnd-worker-tests` on the same env
(they were a CI job on python 3.11 while the image shipped 3.14).

## The stage contract (the repo is the checkpoint store)

One CI job = one stage on a `session/<date>_<id>` branch. Every stage moves to
the branch TIP first (GitLab checks out the pipeline SHA; earlier stages have
pushed since), checks whether its artifact/commit already exists, does only
the missing work, and pushes `-o ci.skip` via `CAMPAIGNS_BOT_TOKEN` (the
runner's CI_JOB_TOKEN cannot push). A cancelled/retried job redoes at most the
one track or LLM call that was in flight.

| Stage | does | skip-when | commit subject |
|---|---|---|---|
| `transcribe` | targeted LFS pull (audio, never raw.dat; a track still a pointer afterwards fails the stage) → one whisper POST per track (a track that holds audio and comes back as 0.0 s with no speech fails the stage, before its checkpoint; an empty container of at most 4096 bytes is a recording nobody spoke in, and passes) → per-track JSON checkpoint → merge+corrections+collapse, one speaker turn per line | `transcripts/<s>/transcript.txt` committed; per track: its `tracks/<track>.json` | `transcribe(<s>): …` |
| `land-enqueue` | merge `session/*` → main (lands the transcript; "already merged" is decided by the branch tip being ON main, never by an MR's state — a re-created branch has its first run's merged MR under the same name), then drop the agentic job-file(s) into the portal's git-as-queue: `recording_notes` (or `recording_meeting` for meetings) into the content repo, and — per `config.ANALYSIS_MODES` — `recording_analysis` into the DM vault. A job-file's push that a moved main turned away (git's `! [rejected]`: obsidianai's notes, a chat edit or a hand push landed between the clone and the push) is made again on a fresh clone of that main, three times at most, and only that job-file's; GitLab's own refusal (`! [remote rejected]`) and a push that never reached GitLab fail the stage at once | job-file already present (unchanged ⇒ no push) | `enqueue(<s>): <kind> job` |

The LLM work then happens on the obsidianai portal: its scanner polls each
content repo's `recording-jobs/pending/`, runs the agent in a clone of the
vault, and commits the result — which fires the content repo's own publish CI.

"Stage commit on this run" is bounded by the session's **ingest commit**
(`session <s>: …`): a deliberate re-ingest (delete the remote branch, drop the
folder again) starts a fresh window, while committed transcripts still
short-circuit transcription — delete `transcripts/<s>/` on main first to force
a re-transcribe.

Environment (set by the template + per-repo stub + GitLab): `CI_COMMIT_BRANCH`
(the job id), `CAMPAIGN` (avernus|pirates|meetings — selects content-repo
routing), `CAMPAIGNS_BOT_TOKEN` (group CI var, masked), `WHISPER_URL`
(manamesh-ci alias).

## Code shape

- `app/whisperclient.py` — **generic** estate-service client (zero D&D imports):
  long-poll POST, retry semantics.
- `app/transcribe.py` — the D&D layer: whisper parameter contract,
  corrections, 5-pass repetition collapse, chronological per-speaker merge
  with one speaker turn per line.
  Pure functions ported **verbatim** from the old worker; `test_transcribe.py`
  is the old suite, acting as the compatibility oracle. The parameter contract
  departs from the old worker in one field: `language` is **not sent** since
  2026-09-09 ([[whisper-language-auto]]) — the token is whisper's OUTPUT language
  and made English speech come back translated; whisper now detects the language
  once per file from the first 30 s of speech. The prompt, VAD and the
  `verbose_json` stamps the merge interleaves by are unchanged. **Two pure
  functions depart too — `apply_corrections`** since 2026-09-12
  ([[dnd-corrections-boundaries]]): see below; and **`merge_transcripts`** since
  2026-11-14 ([[transcript-one-turn-per-line]]), which starts every speaker turn on
  a line of its own. Three of the five passes join their pieces with spaces, so
  every transcript before it is one line; the line break goes in after the last
  pass, which leaves each pass its old input — the words are the old worker's,
  measured on the 2026-11-13 and 2026-10-25 checkpoints, whose re-merge equals the
  committed transcript with each line break read as a space.

### The corrections map

`app/corrections.json` fixes the campaign's invented names, which whisper
mangles reliably and in many shapes. It holds two blocks, and the file's own
`_readme` key says the same thing to whoever opens it to add a rule:

- **`transcription_corrections`** — a misheard form → the canonical name,
  matched as a **whole word**, with a trailing `-s` / `'s` kept and carried onto
  the correction (`Krakans Kajüte` → `Krakkans Kajüte`, the genitive the engine
  writes).
- **`word_ending_corrections`** — a word *ending* in the key → the canonical
  name, for a name the engine mangles only at the front. `kulani` → `Hokulani`
  is the whole family in one line: whisper wrote that name thirteen ways across
  the bake-off corpus (okulani, hukulani, rukulani, bokulani, …), and an unseen
  fourteenth is already covered.

All keys are tried in **one pass, longest first**, so no rule can rewrite
another rule's output and the order of the file carries no meaning. Until
2026-09-12 the map was applied as a plain substring replace, once per rule:
`Bael` → `Bel` turned `Baelfeuer` into `Belfeuer`, `kulani` → `Hokulani` could
not be written at all (it made `HoHokulani`), and `Thora` → `Toran` produced
`Torann` if it happened to sit above `Thoran` → `Toran` in the file. Measured on
the golden record, the new matching lifted end-to-end name accuracy from 55 % to
88 % (99 name occurrences, whisper on the card) and changed no correct text.
Each block is its own pass, whole words first, so a split name (`Pente Silea`) is
taken whole before an ending sees its tail. A key of several words matches them
joined by spaces or hyphens alike — `Tuk Tun` takes "Tuk-Tun" too, which it missed
until 2026-11-15 — so write a phrase with spaces and never add its hyphenated twin:
`test_no_two_keys_are_one_when_a_hyphen_reads_as_a_space` refuses the pair. "Longest first" holds for the
whole-word block only: in the endings block the shortest ending that fits wins,
because the matcher's leading `\w*` is greedy — it matters only if one ending is
the tail of another, which `test_no_ending_is_the_tail_of_another` refuses.

**A rule acts on the next transcription.** A committed transcript keeps the forms
of the day it was merged: the 2026-03-29 transcripts still hold Kasrak, Khazrak
and Kassrak, which the map has fixed since 2026-09-12. A re-merge from the
session's checkpoints (`transcripts/<s>/tracks/*.json`) would apply today's map.

**A word whisper got wrong that is no name** has no rule; it is corrected by hand on the
`-recordings` repo's main, in the transcript and in its track's checkpoint together — the
track's `text` and the segment's, timings kept — or a re-merge brings the misheard word back.
Merged again, the checkpoints then give the corrected transcript byte for byte. A branch that is
not `session/*` runs no pipeline. The first: "Nega-Viper", heard as a slur, on 2026-11-29
(pirate-campaign-recordings !4, at Daniel's word).

**Adding a rule.** Never add a form that is an ordinary word in either language
or another real name — the map cannot tell *the player said the name* from *the
player said the word*, and a wrong rule damages correct text everywhere it
appears. That is why `Silos` → `Zilos` and `Polly` → `Holly` came out
(2026-09-12, Daniel): between them they rescued one name occurrence in 99 while
standing to rewrite an ordinary noun and an ordinary name. `kraken`, `bale` and
`estrella` are observed manglings that stay out of the map for the same reason.
**Two exceptions are real names, each Daniel's call.** `Becker` → `Becca`
(2026-09-12), the pirates' Captain Becca Quinn: Becker is a real surname, but
whisper writes her name that way over and over, and the misspelling had already
given her NPC page the wrong name — the notes agent reuses an existing entity's
name exactly. When the call was made, every Becker in the transcripts was her: 18
in the pirates transcripts, none in Avernus or meetings. `Sariel` → `Zariel`
(2026-11-14): Sariel is an archangel's name, but every Sariel in the transcripts
was Avernus' Zariel — 15, on 2026-03-29 and 2026-04-03, none in the pirates or
meetings. Recount either name with
`git grep -o -w -i <name> origin/main -- 'transcripts/*/transcript.txt' | wc -l` in
`campaigns/pirate-campaign-recordings`, `descent-into-avernus-recordings` and
`meeting-minutes` — `-o`, because `-c` counts lines, not names. The accepted
price: a real Becker or Sariel spoken in any transcript, meetings included,
becomes Becca or Zariel. **Four more since 2026-11-15, two of them ordinary
words** — every one, in each session's checkpoints merged again under that day's
map, was the campaign's name ([[misheard-names-second-round]]): `Serial` →
`Zariel` (English; 10, all Avernus), `Ammen` → `Amn` (German, *Amme*'s plural; 6,
all Avernus), `Blaster` → `Bluster` (English; 34 in the pirates' sessions and 2
more in the two without checkpoints, every one the helmsman, whom whisper never
wrote Bluster) and `Asem`, `Azeem` → `Asim` (given names; one each, Avernus and a
meeting). Their price is the same: the word or the name becomes the campaign's.
`test_transcribe.py` holds the invariants — no rule damages a canonical name,
corrections are idempotent, ordinary words survive — and `checks.dnd-worker-tests`
runs them on every merge. The measurement is repeatable offline with
`app/whisper/tools/bakeoff/name-forms.py`, which imports this very function.
- `app/gitrepo.py` / `app/glapi.py` — checkpoint-git plumbing and the MR
  create/merge door. Writes embed the bot token in the URL: the runner's
  `url.<job-token>.insteadOf` rewrite (gitlab-runner 19) silently replaces
  any clean host URL — credential helpers never get asked — and CI_JOB_TOKEN
  cannot push. Confined to the throwaway job container; the CI variable is
  masked in logs.
- `app/cli.py` — the stage entrypoints wiring it all together.
- `app/main.py` — the Phase-7 drop-folder watcher (unchanged; retires P3.4).

## The legacy folder contract (watcher pod, until P3.4)

`DATA_DIR` (`/data` ← `/var/lib/dnd-worker` on msa2): a Craig-cooked session
folder appearing in `Inbox/` is the job; `transcript.txt` is written into the
folder, which then moves to `Processed/` (`Failed/` + error.log on give-up;
`mv` back to retry). Quiescence-gated pickup, checkpoint-per-stage resume.
Superseded by recording-ingest (hosts/msa2) + this pipeline: sessions now land
in campaign repos as `session/*` branches, audio as LFS.

## Backup (ADR-0011 / onboarding §10)

`/var/lib/dnd-worker` holds transient Phase-7 gate-test data — **exempt**, and
the pod retires at P3.4. The durable artifacts (audio, transcripts, notes)
live in the campaign repos on /tank/gitlab under the existing GitLab Kopia
coverage; /tank/recordings is a staging window (app/craig README).

<!-- graph:begin -->
## Estate graph

- Consumed by: [dnd-pipeline](../../docs/dnd-pipeline/README.md) (ci)
<!-- graph:end -->
