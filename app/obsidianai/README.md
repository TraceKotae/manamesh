---
consumes: [matrix, whisper, gitlab, claude-usage, tts, ntfy]
---

# app/obsidianai — the agentic Matrix→Claude-Code vault assistant

Phase 8's last service line (ADR-0030, `docs/plan-phase8-obsidianai.md`): the
bee1-era personal assistant, faithfully re-platformed onto the estate. Daniel
chats — text and **voice** — into Matrix and an agent drives its **own** Claude
Code CLI over his Obsidian vaults (read/write `[[wikilinked]]` notes, guarded
web research, plan mode, Todoist), commits, and the existing Quartz pipeline
publishes the result.

## Class — a lane-1 container, a mesh CLIENT with one probe door

Since 2026-08-30 an **nspawn NixOS container** (`container.nix`, ADR-0080,
[[service-shape-migrate-obsidianai]]) — no image, no sidecar container, no registry, no
CI lane, no npm pin. Inside one netns: `obsidianai-api` (FastAPI + the Matrix bot, the backend
on loopback `:8101`, the probe on `:8100`),
`obsidianai-worker` (the three serial job lanes: the `claude` CLI, whisper and speech), the NetBird client
(the SAME peer `obsidianai` the pod carried — identity seeded from its volume, never
re-enrolled) and resolved. **No nginx, no DNS record, no TLS.** Exactly ONE inbound grant —
`srv_acc_monitor -> scar_obsidianai:8100` (`netbird/policies.tf`,
`srv_acc_monitor_obsidianai_tcp`): Gatus probes `/api/health` on the peer's mesh IP, and
`:8100` is open on `wt0` only (ADR-0068 #2 — no cable door).
**The mesh's port answers `/api/health` and nothing else** (since 2026-10-25,
[[obsidianai-api-door-closed]]). One server listens on two sockets: the backend's — every route
the worker uses, the docs and the schema — bound to `127.0.0.1:8101`, and the probe's on `:8100`,
whose app has that one route. A connection reaches the backend only when the kernel accepted it on
the backend's socket; every other one reaches the probe. `main.py` refuses a backend address that
is not loopback before it binds anything, `tests/test_api_door.py` walks every route the backend
registers and finds each refused at the probe (and the real server on two real sockets), and
`obsidianai-invariants` holds the two ports, the worker's URL and the firewall together.
Everything else is outbound —
the bot reaches out: to `scar_matrix:443` (client API + media; an ended workspace's room it has msa2
delete, below),
`scar_whisper:8000`, `scar_gitlab:443` — and, since 2026-08-27, `scar_ntfy:443` via
`srv_acc_ntfy`, for the recording scanner's subscription on the `obsidianai-scan` topic
([[recording-pipeline-pokes]]: a push to a content repo's `main` wakes the scan instead of
the next full hour). `matrix.manamesh.org` / `gitlab.manamesh.org` / `ntfy.manamesh.org`
are `networking.hosts` entries in the container (no mesh DNS for the public names,
ADR-0025 — the pod's `extra_hosts`, moved); TLS still verifies the names against the
wildcard. The two units are TIED (`units-tie.nix`, proven by `tests/obsidianai-unit-tie.nix`):
if either dies, both restart, worker after api — the api's startup sweep is what reaps a
job the worker died inside. **A stop is not a death, and a boxed answer caught by one is not run
again:** since every run moved into a box (2026-10-25, ADR-0095) a landing's stop kills the
worker but not the run, which is gone with its box, so the worker cannot report it — instead
the api's startup sweep *fails* a caught `ask_claude` job outright, never requeuing it, and the
bot posts a "restarted, please resend" notice in that job's own room (the ephemeral chat room,
not the orchestrator room) with the ⏳ and the ack redacted, so the message is sent again by hand
([[obsidianai-landing-reruns-boxed-answer]]). Before the cutover the agent ran inside the worker's
own unit, so the stop raised into the lane loop and the worker failed the job itself; the outcome is
the same, the mechanism moved. Daniel keeps it that way (2026-10-03: *"i dont want a restarting job
to amass token usage"*; reaffirmed 2026-11-08 for boxed answers). A spoken answer caught the same
way is left `processing`, so the sweep requeues it and it is rewritten and rendered again. Measured
on the landing of 2026-10-03, with one of each in flight: both units
were down for six seconds. The api orders after the container's netbird unit, so a stop
takes the api down while the mesh still carries its last Matrix sends, and its shutdown is bounded
at 20 s — a mid-job stop once outlived nspawn's 90 s and quarantined a good landing
([[obsidianai-stop-hangs-on-matrix]]).

**The enqueue poke** (`worker/recording_scan.py`, ADR-0038 amendment 2026-08-27):
the git-as-queue scanner no longer sleeps to the next full hour — it holds a
`GET …/obsidianai-scan/json` stream open and scans the moment a message arrives;
the hourly grid tick remains as the reconciler. The message is never read (a poke
carries zero capability — `modules/deploy-poke.nix`), `since=<last message id>`
replays anything published inside a reconnect gap, and seen ids never trigger
twice. The subscription publishes its own state to `/data/recording-scan/poke.json`
(schema `scan-poke/v1`: `connected`, `connected_since`, `last_poke`, `failures`,
`last_error`, rewritten on every keepalive so `updated` is a liveness stamp); msa2's
`recording-stats` reads it host-side and is the dead-man for the whole
hook → ntfy → subscriber chain: a job-file minutes old that nothing heard about or
enqueued becomes a named `degraded` note on the wall — the hourly fallback would
otherwise make a dead fast path look like a slow day. Knobs:
`RECORDING_SCAN_POKE_URL` (empty = grid only), `RECORDING_SCAN_POKE_STATE`.

Unlike `app/claude` (single-shot, no-tools, sonnet-floored, FIFO — a *pipeline*
door), obsidianai is **agentic**: tools, `--resume` sessions, plan mode, opus at
the assistant's discretion. The two pods share one OAuth token but never one
runtime (ADR-0030).

## The runtime loop

A standing **orchestrator room** per chat profile, which Daniel messages — **daily**,
**dnd**, **infra** and **research_de** (the table below) — each with its own Matrix Space:

```
orchestrator room msg ─▶ create_room job ─▶ Claude extracts {title,context}
        │                      bot creates a PRIVATE ephemeral
        │                      room in that profile's Space ─▶ ask_claude job
        ▼
ephemeral room msg ─▶ ask_claude (resume that room's Claude Code session)
        ├─ voice? download mxc ─▶ whisper ─▶ anti-halluc + Haiku echo "🎤 …"
        ├─ pre-flight `git ls-remote`; `git pull --ff-only`; pull the ro mounts' mirrors
        ├─ build context (turn 1: search-extract + FTS5 notes; resume: changed paths)
        ├─ run Claude Code in the agent's box (a small VM per run, app/obsidianai-box): a copy of the
        │    clone and of its ro mounts, cwd=the copy's vault/, --tools (the room's set), --resume, plan mode, opus
        ├─ worker takes back what the profile allows, commits + pushes (main moved → put on top, pushed again; a real conflict → ai/conflict-*; unreachable → kept, retried); reindex FTS5
        ├─ reply with 📝/✏️ [[note]] + 🔗 published-url footers
        └─ !tts on? speak_reply (speech lane) ─▶ Opus rewrites the answer for listening
                 ─▶ tts portal, the room's model for its language (Higgs by default) ─▶ 🔊 voice message after the text
```

**Three worker lanes behind one SQLite job queue** drive it (ADR-0055, ADR-0087;
`src/worker/lanes.py`): the transcription lane (`transcribe`+`create_room` — whisper echo,
workspace creation; never usage-gated) keeps draining while the usage-gated claude lane
runs everything else, so a voice message transcribes even mid-way through a
multi-hour recording job; the speech lane (`speak_reply`, never usage-gated, its one Opus turn
included) holds a render that waits for the card, so no answer and no new workspace waits behind it (on the card
itself a render and a transcription still take turns — all GPU work is sequential). **The claude
lane is several loops, split by vault** (since 2026-10-24, ADR-0095 §7; `src/worker/lane_loop.py`):
every vault's agent runs in the agent's box since the cutover (2026-10-25), and the boxed vaults get
three loops of their own; the container's loop runs no agent any more — it asks the box to delete
ended conversations' storage (below), and fails by name a job of a vault no profile names. **Up to
three runs at once, one at a time per repository** (since 2026-10-29, session 33 of
[[obsidianai-agent-sandbox]]; Daniel: *"repo"*): a job whose repository has a run open waits behind
it — another room's of the same vault, or a headless lane's that writes the same repository, as the
morning briefing writes daily's obsidianbuddy and the DM analysis dnd's avernus-dm-vault — and no
other does (a voice render of the last answer holds nothing), so every run starts from what the one
before it wrote. The api reads each vault's repository from the profiles (`VaultProfile.repository`)
and checks and picks in one statement; the worker holds the repository for the whole job
(`lane_loop.repository_held`) and logs an error naming both jobs should it ever wait there. A run that
answered and stays open on a command it left running holds its repository up to the 60-minute
backstop, and any run up to the 4-hour ceiling. **A room's message held behind another conversation's
run is told so in its room**, once, by a line naming that run — the room by its title, linked, or the
lane by its name — which goes with the ⏳ when the answer comes (`src/bot/waiting.py`; Daniel,
2026-10-29: *"I actually think we can remove them however once we get an answer? similar how the ack
emojis are handled."*). The line's event is kept in the job's payload beside the ⏳'s, so a restart of
the backend does not tell a message twice. It names the run open when the message was held, not the
queue ahead (*"no i dont think i need the entire queue."*). A profile's clone is its own: the profiles
file refuses two naming one.
A headless lane's jobs share one conversation (`rec-<vault>`), so the loops run each lane one job at a
time, in its order — the briefing's assembly after its email section. The launcher's socket admits those three
and the self-test's box (`maxBoxes`), and the gate holds the two together; a turn that still meets a full
socket — systemd lets a fifth connection go unread — asks again for up to two minutes
(`src/worker/claude/box.py`, `BoxBusy`); a request the launcher refuses is never taken for one: its
reason ends the job, read even when the refusal broke the send. A lane whose thread has
died stops the worker's heartbeat, so the Gatus row `obsidianai` goes red rather than its rooms
waiting in silence, and so does a lane whose looks at the queue have all failed for two minutes: the
api or the usage gate raising before the claim. Its next answer starts the heartbeat again. An empty
queue, a paused gate and a long run are not failed looks (`src/worker/lane_loop.py`, `LaneLooks`). Offline-tolerant: messages queue when the worker is
down, drain FIFO per lane. The 30-day ephemeral-room cleanup and `!end` (close
the room, delete the conversation's storage in the box — its CLI transcript with it, below) are
kept verbatim. The worker commits and pushes — Claude is told not to.

**A workspace ends when its room is closed** (since 2026-12-02, [[obsidianai-room-delete-refused]];
two steps since 2026-12-04, [[obsidianai-ended-room-in-client]]). Synapse's admin API answers on its
pod's loopback alone (ADR-0029), so the bot does not call it: it asks msa2 on a socket bound read-only
into this container, which the api unit's group alone may open (`src/bot/room_delete.py`), and msa2
closes the room inside Synapse's pod as `@svc-admin` — a room the bot made that is neither a Space nor a
main room, and nothing else (`hosts/msa2/matrix-room-delete.nix`). The close is Synapse's delete without
its purge: every member leaves at once in their own name, so `!end` does not kick, and the room and its
events stay a day, so each of Daniel's devices hears its leave at its next fetch and drops the room from
its list; msa2's own `matrix-room-wipe`, daily at 10:15 UTC, purges each closed room a day after its
close. A device that does not fetch within that day keeps the room until the app's cache is cleared —
as every device did for each room deleted until 2026-12-04, when the purge came in the same call
(ADR-0030's amendment of that date). Only once the room is closed do the conversation and its storage
go; a room that stands keeps its workspace open and says why in it — `!end` can be sent again, and the
30-day cleanup asks again the next day and says so in the main room. Until then the bot sent its own DELETE through
`matrix.manamesh.org`, whose nginx has never routed the admin API: every room an ended workspace left
stayed on the server, and those the cleanup closed still had Daniel in them, looking open and
answering nothing.

**Every chat room runs in the agent's box** ([ADR-0095](../../docs/adr/0095-obsidianai-agent-box.md);
`box_paths` in each profile — the Research room since 2026-10-24, daily, dnd and infra since the
cutover of 2026-10-25, session 25 of [[obsidianai-agent-sandbox]], every room open before it ended
first). For each message the worker
pulls its clone as before, then hands a small VM of its own on msa2
([`app/obsidianai-box`](../obsidianai-box/README.md)) a **copy** of the repository: no `.git` — a
Research run's copy holds the focused case and every case's main note alone (the isolation's own rules
decide, not what git left on the disk) and the tree page as drawn for the run — and the message's
files. The CLI runs there with the
room's tools, the template's python (pypdf, PyMuPDF, pandas …) and the public web through squid, on
a stand-in for the token; its prompt's WEB & DOWNLOADS is the box's own (`prompts/_web_box.md`):
WebFetch for a page, curl for a file, no domain list to authorize. Its Bash runs in Claude Code's
sandbox, which writes the working folder, its own `$TMPDIR` and `/tmp` — the conversation's storage,
where the rooms kept their scratch files in the container (Daniel, 2026-10-25: *"D1 a) as
recommended"*). The copy has no git history, and the prompt says so: git does not work there, a reply
lists what was committed, and older history is out of the agent's reach (*"D2 a) as recommended"*;
`src/tests/test_prompt.py` holds every boxed room's prompt to it). The copy comes back as data, and the worker takes from it **only regular
files under `vault/` and the root `CLAUDE.md`** — never a link, a nested `.git`, `.claude/`,
`.mcp.json`, anything under `.obsidian/`, the tree page, or a file of a case the run was not shown —
(`src/worker/claude/handback.py`), and lands them as a commit on the main the run was shown, which
git's three-way merge puts onto main (`land_run` in `src/worker/vault/git_ops.py`). Runs of one
repository take turns, so main moves under a run only by an edit from elsewhere — Daniel's Obsidian or
SilverBullet, silverbullet-sync's tree commits — and a run whose changes touch the same lines goes to
an `ai/conflict-*` branch of its own and the reply says so, as a push that lost its race always has;
one put on top says that too (`ℹ️ … on top of N change(s) made elsewhere`). **Work on a conflict
branch is followed up** (session 33): the job's result names it (`parked`), the room's next turn is
told — a `<previous_turn_not_landed>` block before its message, and `_base.md` has the agent say so
and make the changes again only when Daniel asks — and the morning briefing lists every vault's open
branches, each with a link to its merge request form (`docs/runbook-briefing.md`). A clone keeps no
copy of a branch GitLab holds, so one in a clone is a branch whose push failed. Everything a boxed run
does to the clone — the sync, the case isolation, the tree page, the prompt, the copy, the landing —
happens under the clone's lock; the run itself does not. What a run left that was not taken is named in the reply
(`⚠️ Not taken from this run: …`); its fetches come from squid's log (`🌐 Fetched:`, `⛔ Refused:` for
squid's own refusals; https shows the host, or the URL a WebFetch named). A run that did not finish
commits nothing; its copy stays parked on msa2 until the room ends. **An answer the run stays open
after** (since 2026-10-24, session 23 of [[obsidianai-agent-sandbox]]): a command the agent left
running in the background holds the CLI open after its answer, for one more turn once the command is
over. The worker reads the box's answer as it comes, and when the CLI is still running 10 s after an
answer, that answer goes into the room at once — through the api's `POST /jobs/<id>/answer`, under a
line that says a command still runs and the rest comes when the run ends; the ⏳ goes, the
conversation keeps it, and a room whose answers are read aloud hears it. The reply at the run's end
carries what came after it, with the commit and the fetched lines. A run whose CLI leaves after its
answer — nearly every run — posts one reply, as before. The box's backstop ends a run still held an
hour after its first answer, and keeps nothing of it (`app/obsidianai-box`, "A turn's two clocks");
the room is told so, and the next message continues the conversation. The conversation's own storage —
the CLI's home with its transcript, and its `/tmp` — lives on msa2 too: `!end` and the 30-day
cleanup leave a mark in `/data/box-ends/`, and the claude lane's container loop asks the box to delete
that storage between its runs (`src/box_ends.py`; the api unit may not open the box's socket). **`!endall`**
in a main room closes every open workspace of its vault the way `!end` closes one — `!endall` alone
says how many, `!endall <that number>` does it.

**The headless lanes run in the agent's box** (since 2026-10-25, [[obsidianai-headless-in-boxes]]):
the recording notes, the DM's analysis, the meeting minutes and the email digest. Each job's agent runs
in a box of its own whose only door is the gateway — no web, no mesh, no secret — with storage of its
own (`job-<id>`) deleted when the job ends, however the run went: its end is marked in
`/data/box-ends/` before the run and the mark taken away once the box has ended it, so a worker that
dies mid-job — a landing's restart — leaves the mark, which the container's loop ends as it ends
`!end`'s, and never the storage. The worker keeps the pull, the guards and git, and hands
the box a copy of the clone without `.git` and the job's input as data: the transcript, read here from
the read-only mirror the job names — refused when the path leaves that mirror — or the day's mail,
fetched here and never written to the clone's disk. The email digest's copy holds only the day's
section folder and `CLAUDE.md`, none of the vault's notes (Daniel, 2026-10-25). Of what comes back only
the lane's `box_paths` are taken — the roots its handler writes (`vault`, `vault/session-analysis`,
`briefing`), and the handler refuses a profile that names more — and **anything else the run left
fails the job by name** (*"… wrote outside …"*, as the diff-scope guard said), since a headless job
has no reply to name it in. What is taken lands whole or not at all, one commit on the main the run
was shown with the job-file's move to `done/` in it (and the briefing's next job-file), past a content
repository's ignore-all `.gitignore` as before; a job that fails stays pending, so the scanner retries
it and escalates after three. The briefing's spoken script is a one-turn call in the worker
(ADR-0095 §1).

**A session note links every mention of what it links** (since 2026-11-14,
[[session-notes-link-every-mention]], ADR-0038's amendment of that day): the notes agent links an
entity once, where the note first names it, and before the landing the worker links every other
mention of the names those links use, in the same commit (`src/mention_links.py`, called from
`handlers/recording.py`). It links nothing the agent did not: a link's names are its file's name and
its text, only a name with a capital letter spreads, and a name two files share links neither. Every
link it writes — and every link with a folder the note had — carries its text, so a page reads the
same under Quartz v4 and v5. A pass that fails lands the note with the agent's links alone, and the
journal says so (`Could not link the mentions of …`); a good one logs `Linked <note>: N mention(s) linked`.

**A session note carries its title line** (since 2026-11-30, [[session-notes-title-line]], ADR-0038's
amendment of that day): after the links, the worker writes the note's `title:` line —
`2026-11-28 · Of Sisters and Sister Ships`, the date first because the players' explorer sorts a
folder's pages by title — and drops a title heading of the agent's own, so the players' page shows one
title (`src/page_titles.py`, the analyses' titling too). The title is the agent's own `title:` line, else
the heading the note opens with, else its filename past the date; a note run again keeps its title. A
title that fails lands the note without the line, and the journal says so (`Could not title …`); a good
one logs `Titled <note>: '<title>'`. The older notes were titled by the same code, run by hand
(2026-11-30: pirate-campaign !18, descent-into-avernus !13); a note written before then, folded in
later, takes it the same way, from the content repo's root:
`python3 -c 'import sys; sys.path.insert(0, "<manamesh>/app/obsidianai/src"); from page_titles import session_note_title, titled; p = sys.argv[1]; t = open(p, encoding="utf-8").read(); open(p, "wb").write(titled(t.encode(), session_note_title(p, t)))' vault/Sessions/<note>.md`.

**The DM's analysis waits for its session's notes and is named for the session** (since 2026-11-15,
[[dm-analysis-filenames]], ADR-0038's amendment of that day). The scanner holds an analysis job-file
while the session's notes job-file is still in the content repo's `pending/` — `notes_from` on the
`dm_analysis` profile names, per campaign, the profile that scans that repo — at most a day from the
analysis job-file's landing. A hold creates no job, so it is never a failed attempt and never pages;
the journal logs `holding <file> — its notes are still pending …` each scan, and the notes' landing
pokes the scan that releases it. Released, the job carries the title of the one session note holding
its `recording_id` (the note's filename past `Session_<date>_`), and the journal says `titled …` or
why it runs `untitled`. The handler names the pair `<date>_<kind>_<Title>_<code>.md`
(`<date>_<kind>_<code>.md` untitled), writes the `title:` line the DM site shows
(`2026-11-13 · DM analysis · Wyrmageddon the Unsquished`), drops a title heading of the agent's own
and deletes every other file of the recording in its analysis dir in the same commit. A run that did
not write both files, or wrote another file of the recording, fails its job, and nothing of it lands.

**A chat room's read-only mounts go into its box** (since 2026-10-25, [[obsidianai-box-readonly-mounts]]):
daily's `_infra`, infra's `_config` and dnd's `_player` — the second repository a room reads beside its
notes — reach every box of that room read-only, at the path its prompt names, so moving those rooms
into the box was only a switch (the cutover, 2026-10-25). With each run the
worker hands in a copy of each mirror as the run's sync left it: the mirror's tracked files as its
sparse checkout keeps them — never its `.git`, never a secrets file, even one left on the disk, never
`.claude/` or `.mcp.json` (`export_mounts` in `src/worker/claude/handback.py`; Daniel, 2026-10-25:
*"D1 a as recommended"*). The launcher shares the copy through a daemon that refuses every write, and
the guest mounts each, read-only, on the empty folder of the tree at its path (`vault/_infra` …); none
of it comes back with the tree. The paths are the profile list the launcher reads, and it refuses a
copy that does not match; the gate holds the worker to the same paths. A mirror that cannot be read
leaves its folder empty for that run, and the reply says so (`⚠️ Empty in this run …`).

**What each run may use.** A run is offered exactly the tools its vault profile names (`tools` in
`config/vault-profiles.yaml` — Daniel's sets, pinned in `src/tests/test_runner_tools.py`): the chat
rooms get Bash, the file tools, the web and agents; the recording lanes Bash, the file tools and
agents; the email briefing the file tools and agents; the one-turn calls (a room's title, search terms,
the voice echo, an answer's listening version, the briefing's spoken script) nothing. `--tools` does the limiting; `--allowedTools`, which the
runner passed until 2026-09-16, restricts nothing under its `bypassPermissions`, so until then every
lane was offered every tool. Each run fails when the CLI's init event names other tools than it
asked for, and the gate's `obsidianai-tests` asks the CLI the worker runs, logged out, for every
lane's offer, so a claude-code bump that changes the flag reds there. Bash is offered whole — the
flag names tools, not commands — and in the box it runs in Claude Code's own sandbox: a chat room's
one way out is squid, and a headless lane's box has none but the model's door (above).

**Agents** (since 2026-11-08, [[obsidianai-box-agents]]). Every lane is also offered Task, the tool that
starts agents — Claude Code's subagents: Explore, Plan, general-purpose, or a fork of the run itself —
named as the CLI's init event names it (the API offers it as Agent; Daniel: *"D1 all"*). An agent is
part of the run's own CLI, inside its box, with the run's tools or fewer, and may start agents of its
own. Every agent runs on opus at max effort, whatever its definition or its call names, a fork excepted,
which stays on the run's own model (*"D3 opus with max effort"*, *"Forks stay, on the run's model"*); the
box's guest sets that, and the run's own effort with it, so every lane runs at max — the gate holds both
(`src/tests/test_box_agents.py`, the real CLI against a stand-in API). **No agent's text reaches the
room**: the reply carries the run's own words and one line for each agent the run started, where it
started it — `🤖 Explore — <its task>`, and `(stopped before it finished)` when it was (*"D2 a"*); an
agent's words go to the run, which answers from them. An agent runs in the background unless its call
says otherwise, and the CLI holds the run's whole answer back until its agents have ended — so a run that
starts one answers once, at its end, and the box's backstop never starts for it; the CLI stops an agent
still running 60 minutes after the run's last turn (*"60 min, like the backstop"*), and every run keeps
the 4-hour ceiling.

**PDFs** (since 2026-09-24, [[obsidianai-research-room]]). The CLI reads a short PDF whole and a
long one only by page range, which it renders with poppler's `pdftoppm` — without it every
page-range Read fails with "pdftoppm is not installed" (measured). So the agent's box carries
`poppler-utils` (`app/obsidianai-box/toolbox.nix`), and the box's hourly self-test reds one without
its `pdftoppm` and `pdftotext`; the worker carries none since the cutover. The same package's
`pdftotext` makes a PDF searchable: the research_de room keeps each law in `vault/laws/` as its
official PDF plus a `.txt` copy that Grep reads. The copy is `.txt` on purpose — the index reads
only `.md`, and a whole law as a note would take the first-turn context's 50 000 characters
(`worker/vault/context.py`) on nearly every question. The site serves both: the publish job
fetches `vault/`'s LFS files before it builds ([[publish-lfs-pointers]]).

**BPMN diagrams** (since 2026-10-26, [[obsidianai-bpmn-layout]]; research_de's prompt alone names
them). The room draws a process of `process-book/` as a BPMN 2.0 file beside its note, which shows it
with the Obsidian plugin's `bpmn` block; it writes the model without positions and runs `bpmn-layout`,
which draws, lints and marks it, and a diagram Daniel arranged it changes only by adding shapes of its
own, checked with `bpmn-check --against` the copy it took first. The commands, their rules and the mark
are the box's README, "BPMN diagrams". The site shows the block as text until it learns BPMN
([[bpmn-on-the-sites]]).

**The construction tree** (since 2026-09-25, [[obsidianai-research-tree]],
[[obsidianai-research-tree-from-notes]]; research_de only — Daniel: *"Its the only repo that
needs this"*). The Research vault maps its research as forks and candidate constructions, and
`vault/construction-tree.md` is drawn whole from the notes themselves, never by hand (Daniel:
*"everything on construction-tree be generated by machinery"*). **Two programs draw it and one
commits it** (since 2026-10-04, [[research-tree-follows-main]]): silverbullet-sync commits the
page after every change to the vault's `main`, whoever made it — for a vault whose entry in its
list names the page (`app/silverbullet-sync/README.md`, "The tree page") — and this worker draws
it into its clone before each run, so the agent reads a page that matches the notes it was handed
even when that worker is behind. This worker never commits it: it puts the page back to what the
last commit holds before it pulls and again before it commits, so a run's commit carries neither
the drawing nor anything the agent wrote on the page. The drawing is one file both run,
`worker/vault/tree.py`, which silverbullet-sync's image carries (ADR-0092 decision 12); the
clone's side — reading the vault for it, and the case isolation below — is `worker/vault/cases.py`.
A **case** is its folder (`cases/<slug>/`, or
`archive/<date>-<slug>/` once declined) plus the frontmatter of its `case-<slug>.md`: `state`,
`under` (its fork note) and `option`, a `decision` when declined, `focus: true` on the one case
Daniel is working on; a **fork** is the frontmatter of its analysis note: `fork` (the question),
`options`, `state`, a `decision` when closed, `under` a case or `cross-cutting: true`, and the
candidates nobody has researched yet (`unexamined`, `unplaced`). The page shows which branch is
being worked on, a Mermaid flowchart (GitLab, Obsidian, the site), a text tree with each case's
files (a plain snapshot, the agent's context) and a wikilinked index. It never refuses: a note it
cannot place, broken frontmatter, a link that leads nowhere, a declined case still in `cases/`, a
decision that quotes no words of Daniel's, a second focus — each is drawn where it sits as a ⚠
line. No text of a note brings a line break onto the page: a question written as a folded or
block scalar is drawn on its one line. A missing vault or a bug in the drawing costs the run
nothing but the page — the agent then reads it as `main` had it — and the reply says
`⚠️ The construction tree was not redrawn: <why>.`

**Cases kept apart** (since 2026-09-25, [[obsidianai-research-case-isolation]]; research_de only,
`isolate_cases`). Daniel: *"The entire point of having the cases is keeping their contexts fully
seperate."* Before each run the worker sets its clone's non-cone sparse-checkout
(`vault/cases.py` `isolation_patterns`): every case's main note and the case marked `focus: true`
stay on disk, every other case's files stay in git only — so no Grep, Read or first-turn context
block reaches them by accident (the context reads notes from the clone, so a search hit on a
hidden note finds nothing). With no case focused, only the main notes are there. The vault's
`CLAUDE.md` forbids fetching the hidden files from history; that — `git show` is still a Bash
call away — is the part a rule holds, not the disk. The tree page reads the clone through git, so
it still draws every case, and the commit stages with `git add --sparse` (a plain `add .` exits 1
on a file written where the checkout leaves nothing). A checkout that cannot be set refuses the
run. The isolation is set after the sync, and that order matters: fetching the vault's LFS files
writes every one of them, a hidden case's included, and the isolation takes them off the disk
again — which git only does for a file it knows is unchanged, so `set_sparse` refreshes the
index first (2026-10-03: without it, a PDF that reached the clone while its case was hidden
stayed on the agent's disk). What git still leaves there is a file that really is modified — a
run that died after writing into another case — and it leaves it without failing
([[obsidianai-isolation-left-files]]).

**A vault's own `CLAUDE.md`.** Claude Code loads `CLAUDE.md` from the agent's cwd and every
folder above it, `@`-imports included, on every run and again on a resume (measured on
2.1.280, [[obsidianai-research-tree]]); the init event's `memory_paths` stays empty, so the
auto-memory check does not trip. The research repo keeps one at its root — outside the
published vault, beside the Quartz config — holding the vault's rules and importing the tree,
so they reach every run, which the first turn's context never guaranteed. `_base.md`'s trust
section names it as the one vault file that is instructions (Daniel's, changed only when he
asks); a `CLAUDE.md` inside a read-only mount stays data. Every room's prompt also carries
DECISIONS: only Daniel's own words settle a question, quoted with the date.

**Which of the two a rule goes into** (since 2026-10-06,
[[obsidianai-research-prompt-new-direction]]). A room's prompt is handed to a conversation
once, inside its first turn's text (`handlers/ask_claude.py` `_build_prompt`; a later turn
resumes the session and is given the message and the names of the notes changed last, no
prompt). So a changed prompt reaches only the conversations opened after it has landed: a
workspace room opened before keeps the prompt it was opened with until `!end` or its 30-day
cleanup. The vault's `CLAUDE.md` reaches every run,
an open conversation's next message included, and the room changes it when Daniel asks — a
prompt changes only by a landing of this repo. The Research prompt is therefore a short frame
— the role, the language, how the laws are kept — and says that `CLAUDE.md` has the last word
on the vault's subject and on its structure: what the subject is, and the rules Daniel still
tunes, live there.

**When it writes** (since 2026-10-28, [[obsidianai-write-when-told]]). A chat room answers in the
chat, and Daniel lets it know when something needs to be written down — "write this into the
vault", or an edit as plain as "fix the typos in X"; the agent then condenses what the room has
worked out into the notes it belongs in, without asking first (Daniel: *"i dont write into the
vault in every turn and daniel will let me know if something needs to be written down"*). What he
has not clearly closed goes in as open, his position quoted, and the reply names it. The rule is
`_base.md`'s `VAULT WRITES`, so every chat room carries it and no headless lane sees it (they load
their prompts without `_base.md`); `tests/test_prompt.py` holds every room's prompt to it. No code
enforces it — no program can tell a request to write from a mention of writing, in text or in a
voice message — so a stray write shows in the room itself: each reply lists every file its run
committed. Two things still land unasked: a file sent in the chat, moved to `attachments/` as it
arrives ([[obsidianai-uploads-wait-in-room]] keeps it in the room instead), and the Research room's
laws and court rulings, fetched as an answer needs them. Its first month, read back against Daniel's
words ([[obsidianai-write-rule-week-readback]]): of the writes whose ask could still be read, one came
without a word to write — a choice he stated, recorded as a decision note — and none he did not want
(Daniel, 2026-12-01); and a file he had put at a vault's root himself and named in the room was moved
into `attachments/` as an upload is, which no prompt asks for. Plan mode starts on `!plan` alone; the
first turn's search-term call no longer starts it.

**What holds the tree in place** (read 2026-10-06 for Daniel's question — *"Rotating it out
fully would be a mistake."*). Three layers hold it, not equally. This repo's code draws the
page and keeps the cases apart, and the gate pins both switches to the Research profile
(`tests/test_tree.py`), so neither a prompt nor the room can take them away. The vault's
`CLAUDE.md` holds the forms of a fork and a case and, since that day, what the tree is for: a
question with more than one workable answer is a fork, the assistant proposes it, and Daniel
says when it opens. The room's prompt holds two sentences — the structure is in `CLAUDE.md`,
the page is never edited — and no rule of the tree's own, at his call (*"keep the promts
relatively open"*). What nothing holds: the drawing checks the forks and cases that exist,
never whether a question reached the tree — a note that is neither a fork nor in a case's
folder is drawn nowhere, all of `process-book/` among them — and the tree reaches a run through
the one `@vault/construction-tree.md` line at the end of `CLAUDE.md`, which no code looks for
([[obsidianai-tree-import-guard]]).

**How long a run may go, and how it ends** (since 2026-09-24, [[obsidianai-long-runs]]). Every
run — the chat rooms, the recording lanes, the briefing — gets the same two limits: 500 turns and
4 hours (`worker/claude/runner.py`; no profile sets its own, Daniel's call). They are there to catch a
run that loops or hangs; a long answer runs to its end. The chat rooms had 25 turns and 30 minutes
until then, and on 2026-09-24 two deck-building answers stopped at the 25 — a press had moved the
`opus` alias to Opus 5.5, which makes about one tool call per turn — and their progress notes were
posted as if they were the answer. A reply is every text block the run wrote, the CLI's "say what
you're doing" progress notes included (Daniel: *"i prefer to see everything"*). A run that does not
end in success — its turn limit, its timeout, an error result, or no result line at all — fails by
name (`ClaudeStopped`): a chat room gets *Sorry, I ran into an error:* with the reason on the first
line and everything the run wrote under it (its latest 16 000 characters, because one Matrix event
has to stay under Synapse's 64 KiB), and a recording job goes back to its scanner, which retries and
escalates, instead of being archived as done with half its work. A long run holds its loop while it
works: in the box's three loops a fourth job waits for a free one — the briefing and the recordings
among them. The
worker logs each run's limits (`turns=… timeout=…`) and the model the alias resolved to (`model
claude-…`), so the next model a press brings shows in `journalctl -M obsidianai -u obsidianai-worker`.

**No memory but the vault.** Claude Code's auto-memory is off for every run (since 2026-09-16,
Daniel's call): the runner sets `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`, which beats any settings file,
and a run fails when its init event names a memory directory — the gate checks the same on the
worker's CLI. The container removes any `memory/` directory under `~/.claude/projects` at start;
the notes the daily room had kept there were deleted, not migrated.

**No telemetry.** No run reports how Claude Code is used, or its errors, to Datadog (since
2026-12-04, Daniel's call, [[claude-code-telemetry]]): the container's managed settings,
`/etc/claude-code/managed-settings.json` (`modules/claude-code-settings.nix`), and the worker unit's
environment each set `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`, which the runner hands on in its
list of variables, so either alone holds — a hand run in `machinectl shell` takes the file's. A run
fails when its init event does not say `analytics_disabled: true`, the box's runs included, whose job
sets the same switch; `checks.claude-code-settings` holds both layers, and the gate reads the worker's
real CLI both ways (`tests/test_runner_tools.py`).

**The command list.** Every new workspace room opens with the `!` commands that work in it,
and `!help` shows the list in any room, the main rooms included (since 2026-09-15). The table in
`src/bot/help.py` is the one home of which commands exist and in which rooms;
`tests/test_help.py` fails the gate when a command the bot matches is missing from it, when a
listed one no longer exists, or when the table and the dispatcher disagree about a room kind.

### It never answers itself

Everything the bot posts comes back to it through sync: its text, the briefing's voice message,
an answer read aloud. Two things keep that from looping, and `tests/test_no_echo.py` holds both
in the gate. **Every inbound handler drops an event whose sender is the bot's own account** — the
test drives each callback `start()` registers, so a handler added later is checked too (or fails
until the test knows its event type). **The job graph only runs forward**: a message makes
`create_room` or `transcribe`, those make `ask_claude`, a read-aloud room's `ask_claude` makes
`speak_reply`, and `speak_reply`, the briefing's jobs and the recording jobs make nothing. The guard
is by **account, not by content**: output a future feature posts as `@obsidianai` (a generated image,
say) is ignored like the rest, and the same output posted by any other account stops at the next
check.

### It acts for Daniel alone

**Every inbound handler acts only on an event from `MATRIX_OWNER_ID`** — Daniel's account, the one
its rooms invite at PL 100 (since 2026-10-25, [[obsidianai-api-door-closed]]; Daniel: the bot takes
commands from his account alone). A message, a voice note, a file or a `!` command from any other
account does nothing — no job, no reply, no download — and leaves one line in the api's journal,
`Dropped an event from <account> in <room>: the bot acts for @daniel:matrix.manamesh.org alone`; the
bot's own events stop at the same check without one. `tests/test_no_echo.py` drives every callback
`start()` registers with another account's events, a `!help` among them, so a handler added later is
held too. The rooms are private and nobody else was in them when the check landed — what it closes
is a member nobody meant, not one anybody uses.

### Answers read aloud (`!tts`, since 2026-09-15, ADR-0087)

With `!tts on` in a workspace, each answer arrives as text first, as always, and then as a
voice message reading it. In a main room `!tts on`/`off` sets the default for workspaces opened
afterwards (the `!model` shape: `spawn_tts:<vault>` in `worker_state`, `conversations.tts` per
room, kept by `!new`).

**Which model reads it** (since 2026-11-06, ADR-0087's amendment, [[obsidianai-tts-model-commands]]):
`!tts-eng <model>` and `!tts-ger <model>` choose the model that reads a room's English and its German
answers — `higgs`, the card and the default, or `kokoro`, the CPU at about ten times realtime.
`src/tts_models.py` is the one list of models and their voices, so another model is a line there
once the portal routes to it. They are scoped like `!tts` (in a main room `spawn_tts_model_en:<vault>`
and `spawn_tts_model_de:<vault>`, in a workspace `conversations.tts_model_en` / `tts_model_de` from
migration 007, kept by `!new`; alone they show the setting), and they never switch reading on or off —
that stays `!tts on` / `!tts off`. Kokoro has no German voice: `!tts-ger kokoro` reads German in
`af_heart`, mangled, and that is accepted (Daniel). A Kokoro render needs no card and still waits behind
any render ahead of it, in the speech lane and in the portal's one worker — by his call, no lane of its own.

- **What is read:** a version of the answer written for listening, never its footers (since
  2026-10-03, ADR-0087's amendment). Before the render, one Opus turn that is offered no tools
  rewrites the answer (`listening_version` in `src/worker/handlers/speak_reply.py`). Its prompt,
  `src/worker/claude/prompts/spoken_answer.md`, is short on purpose: it says the output goes
  straight into a text-to-speech system and asks for everything the answer says, every figure
  as it is. The speech ends on how many files the run changed ("3 files changed."), the count
  the router passes with the job. An answer with nothing speakable posts no audio.
- **When the rewrite fails**, the answer is read as written: `src/worker/speech.py` drops code
  blocks, reads `[[wikilinks]]` as note names and tables row by row, and strips links, emphasis
  and emoji. One line under the voice message says so: `🔈 Read as written: the listening
  version failed — <reason>`.
- **Nothing checks that a rewrite kept every fact.** The room's text is the record, and the job
  row keeps what was spoken beside it (`spoken`, and `read`: which of the two texts it was).
- **Which voice:** the language of what is spoken decides — by a count of words each language
  gives away; a tie is English — and with it the model (above) and that model's voice for it: on
  higgs `pick_de_prose_04` for German and `boson_mabel` for English (ADR-0085 §2), on kokoro
  `af_heart` for both.
- **How:** `speak_reply` sends the portal the room's model for that language — the router puts
  both of the room's models on the job when the answer is posted — with `format: opus` and
  `target: ephemeral`, drops the audio in `/data/speech-replies/`, and the backend posts it
  (MSC3245) and deletes the file; one a crash or a failed post leaves there goes after 30 days
  (State, below). A model it does not know fails the job by name. A Higgs render
  takes its turn on the card with whisper's jobs, so a long transcribe delays it, and it delays a
  transcription — a voice message's too — the same way.
- **When it fails:** the room gets `🔇 Couldn't read that answer aloud: <reason>`; the text is
  untouched. The wait ends at 21 600 s, the portal's own ceiling for a render. A poll or the
  audio fetch that loses its connection is tried five more times over 30 s before the job fails,
  and the submit never is, since sent twice it renders twice (`POLL_RETRY` in
  `src/worker/tts_client.py`, since 2026-11-03: until then one dropped poll lost the voice message
  of a render the portal went on to finish).
- **On the wall:** the message's strip ends in two stations, `rewrite` and `speak`. `speak` is
  filled with the render's pieces as the engine counts them ([[hub-oai-speak-stage]]). Two facts
  make that exact rather than guessed: `speak_reply` carries the message that started its chain,
  like `transcribe` and `ask_claude` do, and its render is named `speak_reply-<job id>` at the
  portal (`RENDER_FILENAME`). hosts/msa2/hoststats reads both, and its gate checks its copy of
  that name against this file. `rewrite` is the model turn before it, read from the job's own
  record ([[hub-oai-listening-stage]]): the handler writes when the rewrite began and ended, and
  which text the job went on to read, to `/data/speech-rewrites.json`
  (`src/worker/rewrite_record.py`, best effort — a write that fails is logged and the speech goes
  on). An answer read as written ticks `rewrite` in yellow; it happened four times in October,
  each a rewrite the model refused. hoststats' gate writes a record through that module and reads
  it back.

### Repository / room map

| Room (Space) | Repo | Access | Publishes |
|---|---|---|---|
| **daily** | `campaigns/obsidianbuddy` (new, seeded) | rw | `vault.manamesh.org/buddy/` |
| **daily** | `manamesh/manamesh` (the monorepo mirror) | **ro** mount → `obsidianbuddy/vault/_infra/` — sparse, secret-excluded, never pushes/publishes (ADR-0034) | (none — config cross-reference) |
| **dnd** | `campaigns/avernus-dm-vault` (live) | rw — `vault/content/`,`vault/plans/`,`vault/scenes/`,`vault/brainstorms/` | `vault.manamesh.org/avernus-dm/` |
| **dnd** | `campaigns/descent-into-avernus` (live) | **ro** mount → `avernus-dm-vault/vault/_player/` | (players: `dndlog/avernus/`) |
| **infra** | `campaigns/manamesh-vault` (new) | rw — infra brainstorms & architecture notes | `vault.manamesh.org/infra/` |
| **infra** | `manamesh/manamesh` (the monorepo mirror) | **ro** mount → `manamesh-vault/vault/_config/` — sparse, secret-excluded, never pushes/publishes (ADR-0034) | (none — config cross-reference) |
| **research_de** ("Research DE") | `campaigns/research-de` (new 2026-09-24) | rw — research notes: their sources + a process book (described in the repo's `CLAUDE.md`); `vault/laws/` holds the laws as PDFs + `.txt` copies (§PDFs above); its rules in the repo's `CLAUDE.md`, its construction tree drawn for each run and committed by silverbullet-sync (§The construction tree) | `vault.manamesh.org/research-de/` |

The worker clones/pulls/pushes the vaults itself (faithful to the original; not
via CI). Each push to a repo's `main` touching `vault/**` triggers the existing
publish job — obsidianai's edits auto-publish with no new machinery. **Pirates
is out of scope**: the recording pipeline's `session-analysis/` in the DM vault
already covers it, and that subtree is disjoint from obsidianai's prep subtrees.

### The vault inside the repo (`content_subdir`, since 2026-09-04)

Every vault repo keeps the publish stub, the Quartz theme and the pipeline queues
(`recording-jobs/`, `briefing/`) at the root and the notes under **`vault/`** — the
tree the publish job builds. The chat profiles declare `content_subdir: vault`
(`config/vault-profiles.yaml`), and that one field is where the agent **stands**
(Claude Code's cwd), where uploads are staged (`vault/attachments/unprocessed/`),
what the FTS index covers, what the read-only mounts hang off (`vault/_infra`,
`vault/_player`, `vault/_config` — `.git/info/exclude`d by their clone-relative
path), and what the reply footers' `📁 Location` and `🔗` links are relative to.
A rendered profile without it is rejected at load. Before this the agent stood at
the clone root while its prompts named vault-root folders, and it grew a second
tree beside the published one for three months (root `hobbies/`, `attachments/`,
`_plans/` in obsidianbuddy; root `_plans/` in manamesh-vault — measured 2026-09-04,
migrated by hand into `vault/` the same day). Anything the agent still writes
beside the vault shows in the footer as `⚠️ … outside the vault (not published)`.
The headless recording lanes leave the field unset: their handlers spell `vault/`
themselves and name the transcript at a mount at the root, which reaches their box as a copy at
that path.

### Links to notes are built in code (since 2026-10-03)

Three things link into a published vault site: the reply footer's `🔗` line, the morning
briefing's ping, and what the agent itself writes in an answer. All three are built by
`src/note_links.py`, and the agent is given no address rule (Daniel, 2026-10-03: *"yes in
code is better. […] I dont think too much of that should be visibile in the prompt at all
actually."*) — its prompt says only that the vault is a website and that a note is mentioned
as a `[[wikilink]]`.

- **A note's address** is the one Quartz v5 gives it: the path below `vault/` in lowercase,
  a dash for every space, `.md` dropped. `vault/Briefing/2026-10-03.md` is
  `…/buddy/briefing/2026-10-03`. The path as written opens a redirect page, and a path with a
  space in it opens nothing. Since Quartz 5.1 the path is read in NFC first: a name written with
  a letter and a combining accent has the address of the name written with the one letter.
- **A `[[wikilink]]` in an answer** becomes a link to the page of the note Obsidian itself
  would open for it (since 2026-10-09; Daniel, 2026-10-03: *"id rather have this rock solid"*).
  The worker looks among the files git tracks under `vault/`, after the run's commit — so a
  note the run just made is found, and so is a case the sparse checkout keeps off the disk —
  by Obsidian's own rule:
  - a name finds the file of that name, in any case: a note without its `.md`, any other file
    with its extension;
  - a path from the vault's root finds that file, whatever else shares its name;
  - a name several notes share finds the one on the shortest path — `[[2026-07-05]]` is
    `journal/2026-07-05.md` before `Briefing/2026-07-05.md` — and the end of a path finds the
    file whose path ends that way;
  - **two candidates on paths of one length get no link.** Obsidian settles those by the order
    the files appeared in while it ran, which no list of files carries (Daniel, 2026-10-09, to
    leaving that class unlinked: *"as proposed"*).

  Where Obsidian opens nothing, the site's own reading of the link is kept — a dash typed for
  a space, a folder's name for its index note — so nothing that linked before stopped linking
  (Daniel, 2026-10-09). Since Quartz 5.1 that reading also finds a note named like its folder
  below the root, when no file claims the name: `[[Folder-Note]]` is
  `Deep/Folder Note/Folder Note.md`. A name with no file stays as written: no link is made to a page that is
  not there. `[[note#heading]]` links the note, `[[note|shown]]` keeps its text, and an embed
  (`![[…]]`) and anything in code are left alone.
- **An address the agent typed out** under `vault.manamesh.org` is rewritten to the page's
  own. A conversation opened before the change keeps its old instruction to write the link
  itself until it ends, because the prompt is given once, on the first turn.

The footer's list of changed notes is read from git with every path as it is on disk
(`git diff --name-status -z --no-renames`, `worker/vault/git_ops.py`): a note with an umlaut
in its name gets its link like any other, and a renamed note shows as its old path deleted
and its new one created. Git's plain listing quotes such a name, and until 2026-10-03 the
quoted form was read as a path outside the vault — the footer said "outside the vault (not
published)" and gave no link.

**A second link, into the vault's SilverBullet space** (since 2026-10-09). A vault that a
SilverBullet space shows — Research DE is the first, [[research-silverbullet]] — gets an
`edit` link behind every note an answer names, and behind every changed note in the footer:
`[example-page](…/research-de/legal/example-page) ([edit](https://sb-research.manamesh.org/legal/example-page))`.
The note's name opens the site, where it is read; `edit` opens the same note in the space,
where it is written (Daniel, 2026-10-06, which link an answer shows: *"both"*; 2026-10-09, how
the two stand: *"5. A"*). The lookup answers with the file, not with an address, so both
addresses are built from one answer.

- **Which space** is written in no file of obsidianai. The units' `SILVERBULLET_SPACES` is
  rendered at build time from the spaces' own declaration (`hosts/msa2/silverbullet-users.nix`,
  through the option in `modules/silverbullet-vault-spaces.nix`): every synced space on a
  hostname of its own, by the address of the vault repo it shows and the folder of that repo
  that is its root. A profile finds its space by its `git_url` and the folder its notes are in.
  So a further vault's space brings its links with its declaration, and the gate holds that
  each declared space is found by a chat profile (`tests/test_vault_profiles.py`, fired red on
  2026-10-09 with a repo no profile has, a space rooted in another folder, an `http` address
  and an empty list).
- **The address** is SilverBullet's own (2.12.0, `client/navigator.ts`, `plug-api/lib/ref.ts`):
  the space's address, then the file's path as it is written, `.md` dropped, any other
  extension kept, percent-encoded; the root's index page is the space's address alone. No
  lowercase and no dash: `Folder/Deep Note.md` is `…/Folder/Deep%20Note`.
- **A file SilverBullet cannot open gets the site's link alone**: a name with `@ # | < > $` in
  it, a note whose name ends in a dot and letters or digits (`Note v2.1.md`, which it reads as
  a file of another kind), an extension it does not take for one. The port was run beside
  SilverBullet's own functions on 2026-10-09 — `plug-api/lib/ref.ts` of the 2.12.0 source, on
  143 paths — and agreed on every one: 126 it opens by the address built here, 17 its own
  address does not lead back to either. The same day the pod's own image, in a rig with a
  headless browser, opened all 67 notes of a scratch space of awkward names at the addresses
  built here, and every address of a real answer in the Research room.
- **An answer that is read aloud carries none of them.** A link's text is what is read, so the
  speech job takes the `edit` links out before the answer is rewritten for listening or read
  as written (`worker/handlers/speak_reply.py`).

**What the space's link cannot promise.** A note the run has just made is in the space about
four seconds after its push (measured 2026-10-05: through silverbullet-sync to the twin, and
from there into the space), and a link followed before that — or to a file the sync is holding
back — finds no such page there. And nothing in the gate runs SilverBullet yet, so a press that
moves it could change its address rule unseen: [[silverbullet-image-in-gate]] is where that
check belongs (Daniel, 2026-10-09, to going without it until then: *"6. accept is ok"*).

**Obsidian's rule was measured, not read.** Its source is closed, and how it chooses among
several notes of one name is documented nowhere. `tools/obsidian-probe/` starts Obsidian on a
scratch vault of awkward names, in a throwaway profile, and asks its own resolver
(`app.metadataCache.getLinkpathDest`) for every link from every linking note. The answers of
Obsidian 1.13.7, taken on 2026-10-09, are `src/tests/obsidian_links.json`, and the suite holds
the lookup to every one of them. What the measurement showed beside the rule:

- a vault built in the reverse order, and a second start on the same vault, gave the same
  answers — on a vault it has just opened, Obsidian's choice follows from the files' paths;
- two notes of one path length that were created while Obsidian ran kept the order they were
  made in until a restart. That is why such a pair gets no link here;
- the root outranks the linking note's own folder, a path's ending is matched as plain text
  (`ne/Case One` finds `Cases/One/Case One.md`), and so is the linking note's folder (from a note
  in `B/`, a candidate under `Briefing/` counts as a neighbour);
- in reading view a link written with a path shows the path: `[[Folder/Deep Note]]` reads
  "Folder/Deep Note".

Asking again, on a station that has Obsidian and a desktop — it opens a window, and neither
reads nor changes the settings and vaults of whoever runs it:

```sh
python3 app/obsidianai/tools/obsidian-probe/obsidian_probe.py <a new, empty folder> answers.json
```

`--reverse` builds the vault backwards, `--reuse` starts again on the folder a run left, `--live`
creates the two same-length notes in the running app. Obsidian is a workstation program and no
press moves it, so nothing reds when a later version resolves otherwise: the table names the
version it was measured on, and `obsidian --version` on the station names the one in use.

**The address rule and the fallback are Quartz's, written a second time**, and a press moves
Quartz. The gate holds them together on every rebuild: `checks.quartz-fixture` publishes a
vault of awkward names, and `app/quartz/links-check.py` compares this file's answers with the
pages Quartz made, and each link with Quartz's own by the relation declared for it — the same
page, a page only Obsidian's rule finds, one only Quartz links, another page. A Quartz that
starts or stops resolving one of them reds there, in either direction. The same step runs the
comparison on a copy of the file that does not lowercase, on a copy whose lookup is the site's
alone, and with no relation declared, and each of those it must refuse by name.

**What it does not reach: a link written inside a note.** Obsidian, the site and a SilverBullet
space each resolve a note's own links by their own rule. They agree wherever one note answers
to the name and part where several share it — the site links no page there — and for a nested
note named like its folder. [[note-links-read-differently]] has the count and what is open.

**What it cannot see.** A folder the vault's `quartz.config.yaml` tells Quartz to leave out
(`ignorePatterns`: `private`, `templates`) is not modelled, so a link into one would open
nothing; no vault has such a folder (2026-10-03). And when an answer's links cannot be built
at all — the clone could not be listed — the answer is posted as the agent wrote it, and the
worker's journal says `The links of an answer in vault <id> were not built`; nothing pages.

### A push that does not land: three answers

`worker/vault/git_ops.py`, for every writer — a chat run, a recording job, the briefing, the
scanner, the worker's start:

- **It lost a race** (`! [rejected]` — someone pushed `main` first). The work is put on top of
  the forge's new `main` and pushed again, three times at most; the reply says
  `ℹ️ Pushed to main, on top of N change(s) made elsewhere while I worked.` Until 2026-10-03
  every lost race parked the whole run on a branch for a human to merge, conflict or not
  ([[obsidianai-push-rebase]]) — and a recording job whose push lost was run again from the
  start.
- **It cannot go there, or GitLab itself refused it.** When both sides changed the same lines,
  when `main` moved again after the third rebase, or when GitLab says no on its own
  (`! [remote rejected]` — a hook, a protected branch; never retried), the work is parked on
  `ai/conflict-<stamp>` and local `main` goes back to the forge's. The reply names why — the
  notes that clash, or GitLab's own words — and the branch. Once GitLab holds the branch the clone
  drops its own copy, so a conflict branch in a clone is one whose push failed (a run's commit main
  never held is kept there when GitLab is gone). A chat room's next turn is told what did not land,
  and the morning briefing lists every open one until it is merged or deleted on GitLab
  (session 33 of [[obsidianai-agent-sandbox]]).
- **It never reached GitLab.** The commit stays on local `main`, the reply says so, and the next
  request — or the worker's next start — pushes it (`origin/main..HEAD` is the clone's own
  record; `pull()` fetches into that ref, a successful push moves it).

The rebase is computed in git's object store (`merge-tree`, `commit-tree`) and the clone's files
move once, at the end (`reset --keep`). So a conflict is an answer and not a state: nothing on
disk has changed, there is no half-done rebase for a restart to leave behind, only the files
someone else changed are rewritten, and a case the isolation hides stays hidden. A clone with
uncommitted files is not moved at all and takes the branch. If the rebase itself fails, the work
takes the branch too and the reply carries git's reason — the failure signal of this path.
`pull()` uses the same helper for commits an unreachable GitLab stranded.

A sync that fails before a chat run says so as well:
`⚠️ The vault could not be synced before this run (<git's last line>), so I worked from the notes
as they were here.` The run still goes on; before 2026-10-03 only the journal knew.

A clone found parked on a conflict branch is put back on `main` at the next pull. Where the
third answer comes from, measured 2026-09-04: a message that arrived as gitlab went down for a
press took the conflict-branch path, whose own push failed the same way; the job died between
`checkout -b` and `checkout main`, the next request found the note already written and
reported success with nothing pushed. Measured again 2026-09-06 ([[obsidianai-recording-clone-heal]]): two
recordings landing at once had the meetings push refused, the conflict-branch return to
`main` reset the clone **without** the LFS smudge skip, git-lfs asked for a credential the
worker has none of and the reset died halfway — a stranded commit on a dirty tree; every
later pull raised (git refuses to rebase over local changes, and the abort had nothing to
abort), and the recording handler logged that and ran anyway, reporting "already done" for
job-files the stale tree could not see and blaming the agent for the debris. Now: the
return to `main` skips the smudge and cleans; a dirty tree with stranded commits parks them
on a local `ai/stranded-<stamp>` and resets hard + `clean -fd`; a recording job whose vault
could not be synced **fails** and says so (the scanner retries), and sweeps leftover dirt
once before the agent runs.
Escalation counts a job-file's failures only since its CURRENT landing (the scanner
passes `landed_at`, the file's last commit in its scan clone; the backend scopes the
count): a re-ingested session starts a fresh attempt budget — under the all-time count
the two sessions whose three failures were the wedge's were refused forever
(2026-09-06, [[meetings-retranscribe]]).

### LFS files come through one door (since 2026-10-03)

No git command the worker runs downloads an LFS file: `_run_git` sets `GIT_LFS_SKIP_SMUDGE`
for every one of them, so a pull, a reset or a rebase writes pointer text where an LFS file
changed. The content is then fetched by `git lfs pull <url with the token>` — in the vaults
that want it (the chat vaults; the recording vaults keep their pointers), and a fetch that
fails fails the pull by name instead of warning.

Why: the token rides only on the URL a git command is handed. The download git-lfs starts
inside a checkout asks GitLab on its own, through origin's clean URL, and on these private
repos gets no credential — the move dies halfway (`smudge filter lfs failed`) and so does
every move after it. That was the 2026-09-06 wedge on the meetings vault, patched there one
call site at a time. It waited in every vault: until 2026-10-03 the worker had committed
every LFS file of the chat vaults itself (count them in a clone:
`git log --diff-filter=A --format=%an -- '*.pdf' '*.png' '*.jpg' | sort | uniq -c`), so its
clones never had to fetch one, and the first PDF pushed from Obsidian or by SilverBullet's
worker would have stopped that vault's clone from syncing for good. The gate fires it: the
suite builds a vault whose origin cannot serve LFS, has someone else push a PDF, and proves
both that the old move dies there and that the pull now takes the file
(`test_git_ops.py`, "real LFS"; git-lfs is in the gate's test environment for it, and the
check fails without it rather than skipping).

What it does not do: a PDF someone else pushed while a run was in flight is a pointer on the
box from that run's rebased push until the next pull fetches it; nothing reads it in between.

## Deliberate ADR-0030 exceptions

1. **Shared OAuth token** — the same `claude setup-token` the `app/claude` pod
   uses (`config.sops.placeholder."claude_code_oauth_token"`), amending
   ADR-0027 to "the token lives only in the estate's AI pods, never in a CI
   variable, git, or the Nix store".
2. **Co-writes `avernus-dm-vault`** with the recording pipeline — the subtree split
   (`session-analysis/` vs the prep subtrees) keeps them apart, and a push that
   loses the race is put on top of the other's (since 2026-10-03); a genuine
   same-file race surfaces as an `ai/conflict-*` branch, never a clobber.
3. **Bot rooms are unencrypted** (the bot has no olm) — exactly the use
   ADR-0029's E2EE-default-off protects.

## Secrets it needs (sops INSIDE the container — `secrets-container.yaml`)

Eight values, decrypted inside the container by its own age identity (the vaultwarden
shape; `container.nix` has the why) and rendered as one env file both units read. The
plaintext never exists on msa2. Rotation = re-encrypt this file (`docs/runbook-sops.md`);
`restartUnits` restarts both units by itself.

- `CLAUDE_CODE_OAUTH_TOKEN` — the SHARED subscription token (also app/claude — its own
  container envelope holds its own copy — and the agent box's gateway, a third); passed through to
  the `claude` subprocess. Renewal ~2027-06: re-encrypt all three files (`runbook.md`). The measurement rig
  ([`tools/rig/`](tools/rig/README.md), "Rules") reads a copy into memory on msa2 only while one of
  its sessions runs, and takes it off again; none is there since 2026-10-22.
- `OBSIDIANAI_GITLAB_TOKEN` — the vault **write** token. Injected into the git
  remote URL **at call time** (`worker/vault/git_ops.py`), never embedded in the
  YAML `git_url` and never persisted into a clone's `.git/config`; scrubbed from
  any git stderr by `sanitize_git_error`.
- `OBSIDIANAI_INFRA_GITLAB_TOKEN` — the **read-only** token for the `infra`
  profile (`read_repository` + Reporter on `manamesh/manamesh`); selected
  per-profile via `git_token_env` and injected at call time exactly like the
  write token (ADR-0034). Cannot push; the agent subprocess never sees it.
- `MATRIX_ACCESS_TOKEN` — the bot's static Matrix login, minted out-of-band by `@svc-admin`'s
  admin login for `@obsidianai` (runbook §Secrets); never password login. The account holds no
  admin right since 2026-12-03 (ADR-0030's amendment of that date): its rooms and Spaces need none,
  and msa2 closes its ended rooms and wipes them a day later.
- No Todoist token since the cutover (2026-10-25): the daily room's box reaches Todoist through the
  gateway, whose copy is the only one ([`app/obsidianai-gateway`](../obsidianai-gateway/README.md)).
- `MAILMESH_CLIENT_ID_B64` / `MAILMESH_CLIENT_SECRET_B64` / `MAILMESH_DIGEST_REFRESH_TOKEN_B64`
  (optional, base64) — the `email_digest` handler's gmail.readonly credential (ADR-0046).
  ⚠ The client id+secret are ALSO kestra's (`app/mailmesh/secrets.yaml`, a permanent pod):
  encrypted twice for good — a rotation edits both files. The digest refresh token lives
  ONLY here.
- No setup key any more: the mesh identity was seeded from the pod's volume once and lives
  in the container tree (`container.nix`'s epitaph has the fallback).

**The agent's box** ([ADR-0095](../../docs/adr/0095-obsidianai-agent-box.md), Accepted: a small VM
per run, behind squid and a gateway that holds the token) is where every room's and lane's run
happens since the cutover of 2026-10-25 ([[obsidianai-agent-sandbox]]): the two doors —
[`app/obsidianai-squid`](../obsidianai-squid/README.md) and
[`app/obsidianai-gateway`](../obsidianai-gateway/README.md) — and the box itself,
[`app/obsidianai-box`](../obsidianai-box/README.md): a socket bound into this container, which the
worker unit's group may ask for a box on, and an hourly self-test. The rig that measured it two ways,
a small VM and a hardened docker container, is [`tools/rig/`](tools/rig/README.md): a measurement by
hand, and nothing this service runs. Until the cutover the agent ran in this container, as the
worker's user, behind `safe-curl` (an SSRF guard: one URL, GET only, a domain allowlist and every
address that is not globally routable refused — [[obsidianai-safe-curl-one-url]]) and the `!allow`
commands that kept its list; squid refuses the same addresses for every tool in one place now, with
no list to keep (ADR-0095 §4), and the old way left the worker with the second landing of the cutover
([[obsidianai-box-cutover]]).

## Build & ops

- **No image.** `app.nix` is the one definition of the Python env and the app root, built from
  the images' package set (`imagePkgs`, `flake.nix`), not the hosts': a NixOS release bump of
  msa2 moves the container's system and leaves the app's python and libraries where they are,
  until the images' own move onto the new release ([[obsidianai-app-images-pin]]);
  `container.nix` runs it and `flake.nix`'s `obsidianai-tests` check runs the
  hermetic suite against that SAME env in the forge gate (`cd src && PYTHONPATH=.:worker
  pytest tests/`). The CLI is `pkgs.claude-code` from the unstable overlay (ADR-0019) — its
  print-mode flags are the contract, and it moves on every press, and with it the model behind
  the `opus` alias (the worker's `model …` log line); `machinectl shell
  claude@obsidianai` + `claude --version` is the drift check. `obsidianai-invariants` pins
  the declaration (pod retired, secrets in-container, `:8100` on wt0 only and the probe's, the
  backend on loopback alone, the tie, uid 1000 lockstep).
- **Logs**: the api's access log keeps only a request that failed, a status of 400 or more
  (`main.failed_requests_only`, `tests/test_access_log.py`; [[obsidianai-api-access-log]]). The
  worker's six loops each ask it for a pending job every 2 s, and a line for every request was
  260,000 lines and 60 MB a day, more than the rest of msa2's journal. So a working worker shows in
  its heartbeat, the `worker_online` Gatus reads, and not in a line per poll.
- **State**: the SQLite job/conversation/FTS5 DB, audio/attachments and the vault clones on
  `/var/lib/obsidianai` (msa2 NVMe, uid 1000 on both sides of the bind, never NFS —
  ADR-0014), mounted as `/data` exactly as the pod had it; the CLI `--resume` session files
  in the container's own `/home/claude/.claude` (carried over from the pod's volume once);
  the netbird identity in the container tree (`/var/lib/netbird-obsidianai`). The audio it
  drops — a voice message saved to transcribe (`/data/audio`), a briefing dropped for its post
  (`/data/briefing-audio`), an answer read aloud whose post never came (`/data/speech-replies`)
  — goes 30 days after it was written, by the container's own tmpfiles rules and daily clean
  (`container.nix`; `tests/test_audio_ages_out.py` holds each folder the code names to a rule,
  [[audio-ages-out]]). The copies posted to a room live in Matrix, a year after anyone last
  opened them (ADR-0053); the portal keeps its own for 30 days (`app/tts/README.md`). The speech
  lane's record of its rewrites for the wall, `/data/speech-rewrites.json`, keeps an hour of them
  and drops the rest at each write (`src/worker/rewrite_record.py`).
- **Backup**: state is **Kopia-exempt** — it is reconstructible (the vaults are
  the durable record, in git; CLI sessions are ephemeral by design). The vault
  *content* is backed up as the `campaigns/*` repos already are
  (whisper/livekit precedent, onboarding §10).
- **Diagnostics / recovery / token renewals / co-write coordination / the kill
  switch**: see `runbook.md` (written at close-out, P5) and
  ADR-0030.

<!-- graph:begin -->
## Estate graph

- Consumed by: [dnd-pipeline](../../docs/dnd-pipeline/README.md) (git)
- Components: [obsidianai-box](../obsidianai-box/README.md), [obsidianai-gateway](../obsidianai-gateway/README.md), [obsidianai-squid](../obsidianai-squid/README.md)
<!-- graph:end -->
