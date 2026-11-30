---
part-of: [obsidianai]
see-also: [obsidianai-squid, obsidianai-gateway]
adr: [0095, 0068, 0080, 0067, 0033]
---

# app/obsidianai-box — the agent's box: a small VM per run, behind two doors (no door of its own)

The vault assistant's agent is moving out of the worker's container into a small VM of its own for
every run ([ADR-0095](../../docs/adr/0095-obsidianai-agent-box.md)). This folder is that VM's guest;
`hosts/msa2/obsidianai-box.nix` is what msa2 runs around it — a socket that only the obsidianai
container sees, a launcher that systemd starts for each request on it, and an hourly self-test. A box
has no network card. It reaches two things, each through a relay on msa2 over its vsock: squid, its
way to the public web ([`app/obsidianai-squid`](../obsidianai-squid/README.md)), and the gateway that
holds the subscription token so that no box does ([`app/obsidianai-gateway`](../obsidianai-gateway/README.md)).

**Every run of the assistant's agent happens in a box** (since the cutover of 2026-10-25, session 25 of
[[obsidianai-agent-sandbox]]). Every chat room's — the Research room's since 2026-10-24, daily's, dnd's
and infra's since the cutover: the worker hands each run a copy of the vault and takes back what its
profile allows ([`app/obsidianai`](../obsidianai/README.md), "Every chat room runs in the agent's
box"). **And the headless lanes'** (since 2026-10-25, session 24): the recording notes, analysis and
meeting jobs and the email digest, each in a box whose only door is the gateway, its conversation
storage the job's own (`job-<id>`) and ended with it ("The headless lanes run in the agent's box"
there). The box's other user is its hourly self-test.

## What a box is

- **The guest** (`guest.nix`, built by `default.nix` from msa2's own package set): a small NixOS with
  the kernel msa2 runs and the CLI the assistant runs, its closure a read-only image, its root in
  memory. It runs one job as the agent's user (uid 1000) and powers off. The job is `job/box_job.py`.
- **The template** (`toolbox.nix`): everything a run can use is built into the guest at each landing
  and moved by the press — nothing is installed while a run waits (Daniel, 2026-10-23: *"build the box
  before its needed as a kind of template"*). The rig's toolbox, curl, node with npm, unzip, xz, zstd
  and sqlite (ADR-0095 §8), and python with the packages the rooms reached for: beautifulsoup4, lxml,
  numpy, matplotlib, pillow, pypdf, pymupdf and pandas; the daily room's `todoist` command, whose
  token in a box is the run's Todoist stand-in and whose address is the gateway (below); and the
  Research room's `bpmn-layout` and `bpmn-check` (below, "BPMN diagrams"). **A package a
  room needs is one more line there**, and one more name in its `modules` or `commands`, which the self-test asks the box for. What
  a run installs itself goes into its conversation's storage through squid; compiled code installed
  that way is not provided for.
- **What the agent may not change** (§3): `/etc/claude-code/managed-settings.json`, read-only like all
  of `/etc` — Claude Code's Bash sandbox required and whole (never the weaker nested mode), hooks and
  MCP servers from that file alone, the file tools refused `.claude/` and `.mcp.json` wherever the
  agent can write. The sandbox writes the working folder, its own `$TMPDIR` and `/tmp`, which is the
  conversation's storage (Daniel, 2026-10-25: *"D1 a) as recommended"*); once the file names a write
  path no other settings scope may add one, and the paths the CLI protects stay refused inside it.
  Telemetry is off for every CLI the job starts.
- **The agents a run starts** ([[obsidianai-box-agents]]): every lane is offered Task, and an agent is
  part of the run's own CLI — inside this box, with the run's tools or fewer, through its two doors. The
  job's environment (`agentEnv` in `default.nix`) puts every agent on opus at max effort whatever its
  definition or its call names, a fork — the run itself carrying on — excepted, which stays on the run's
  model (Daniel, 2026-11-08: *"D3 opus with max effort"*, *"Forks stay, on the run's model"*); and it lets
  a run wait on its agents 60 minutes after its last turn, where the CLI would stop them after 10 and
  drop their work (*"60 min, like the backstop"*). An agent runs in the background unless its call says
  otherwise, and the CLI holds the run's answer back until its agents end — so the turn's backstop
  (below), which starts at the first answer, never starts for one, and its 4-hour ceiling still does.
  The CLI's variables have changed meaning within weeks, so the gate reads their effect, not their
  values: `tests/test_box_agents.py` in obsidianai's suite runs the CLI in this job's environment
  against a stand-in API and reads what each agent asks for.
- **Its folders**, each a share: `/work`, the run's own — its request, its two credentials, a turn's
  prompt and knobs — in msa2's memory and gone with the run; `/tree`, the copy of the vault the run
  works on, which the worker hands in and gets back as data (below), on msa2's disk; `/conv`, the
  conversation's storage, which is the agent's home and its `/tmp` and outlives the box — until the
  conversation's `end` request (`!end`, the 30-day cleanup; a headless job's at the job's end), with no
  cap; and `/ro`, the copy of a chat room's read-only mounts — empty for a profile with none — in
  msa2's memory with the run, through a share daemon started with `--readonly`, so the guest can write
  none of it whatever its own mount says. A self-test's storage is new
  and goes with it. The job reads its credentials and prompt once and deletes them from `/work`.
- **A chat room's read-only mounts** ([[obsidianai-box-readonly-mounts]]): daily's `vault/_infra`,
  infra's `vault/_config`, dnd's `vault/_player` — where the launcher's profile list puts each, the
  path the room's prompt names. Before the job, root in the guest binds each from `/ro` onto
  the empty folder of the tree the launcher made for it and makes it read-only
  (`obsidianai-box-job mounts`, the guest's `obsidianai-box-mounts` unit); a mount it cannot make powers
  the guest off before the job, which the launcher answers as a box it could not give. The agent reads
  the mount where its prompt says it is and writes none of it — the file tools meet a read-only
  filesystem, and so does Claude Code's Bash sandbox, which binds the folder above it writable and
  keeps the mount inside as it is. The hand-back packs msa2's side of `/tree`, where a mount is that
  empty folder and nothing more, so none of it comes back.
- **Its size**: 4 processors and 8 GiB (Daniel: *"as recommended or higher. we have ram
  available."*); the host gets back what the guest never touched — a turn measured 0.5–0.7 GiB in
  the rig. The slice caps the boxes at four of them, the self-test's included. From the monitor's
  start to the job: about 3 s — 3.0–3.7 s on msa2 in the landing's first looks, 2.6–3.1 s on NixMain
  (2026-10-23).
- **Its cost on disk**: about 2.9 GiB a guest version in msa2's store — its image alone, which keeps no
  reference to the system it packs (`default.nix`; with one, a version held 5.8 GiB). The press makes a
  version whenever it moves nixpkgs or the CLI, and the 90-day collection keeps every version a kept
  generation names: `du -csh /nix/store/*-obsidianai-box-store.erofs` on msa2. Of an image, 1 GiB is
  tesseract's every language, which pymupdf's mupdf links for its OCR; 273 MiB the CLI; 165 MiB
  OpenBLAS five times over (nixpkgs' BLAS and LAPACK are copies of it); 144 MiB the kernel's modules.
  What would shrink it, unused: pymupdf out (1.1 GiB less; pypdf stays), its OCR cut to the rooms'
  languages (1 GiB less, and mupdf built at every press instead of taken from the cache), lz4hc (37 %
  smaller in the rig, with the same start).

## How msa2 starts one

`hosts/msa2/obsidianai-box.nix`, and `hosts/msa2/obsidianai-box/launcher.py`'s header for the whole
protocol:

1. **A request** on `/run/obsidianai-box-socket/box.sock` — root on msa2, or the obsidianai worker
   unit, whose group `obsidianai-box-client` the socket admits; the api unit runs as the same user
   without it. One line of JSON: a kind — `selftest`, `turn` (the agent's turn) or `end` (a
   conversation's storage deleted; no box) — a profile from the list the flake renders from
   obsidianai's vault profiles, which says the box's doors and the tools a turn may be offered, and a
   conversation and a run named by ids of a fixed shape — never a path. A turn adds the CLI's knobs
   (model, effort, turns, tools, the conversation's session and whether it resumes, the folder it
   stands in) and the sizes of what follows the line: its prompt, then the tree as a tar — regular
   files and folders alone, unpacked as the box's uid. A box of a profile with read-only mounts — a
   turn or a self-test — carries their copy last (`mounts_bytes`), every member under its mount's path,
   unpacked as the box's uid into the run's folder; a box of any other profile carries none. A tool the
   profile does not name, a body shorter than announced, a link in the tree or the copy, a member of
   the copy outside its mounts, a tree that holds anything where a mount goes, a copy missing or one a
   profile names no mount for, anything else unknown: refused, and why.
2. **The launcher** (root, one per request) writes the run's credentials into the doors' own files —
   a squid login for a chat room's box, a gateway stand-in for every box, and a Todoist stand-in for a
   box whose profile names Todoist (the daily room's, [[obsidianai-gateway-todoist]]) — makes the run's
   folders and gives them to the box's uid, 2100, which has no account. As 2100 it starts a share daemon per
   folder, a relay per door (a headless lane's box gets no squid relay), and the monitor. Its unit
   fences them all: no address but the two doors', no device but `/dev/kvm`, the system read-only.
3. **The answer** streams back as JSON lines — the launcher's events, each line of the box's carried
   as data (a turn's are the CLI's own stream-json), then, once the box is off: for a turn with the
   way out, squid's lines under the run's name (`fetched`, `null` when the log could not be read);
   the tree, when the job ran to its end — the whole of `/tree` as the box left it, packed by the
   box's uid with nothing followed (links, hard links and fifos named as what they are), in base64
   pieces and a `tree_end` with its size, digest and what could not be read; and one end line:
   `itself`, `outside`, `no-start`, `failed`, `refused` — or `ended` for an `end`. What the worker
   takes from the tree is its own call (ADR-0095 §6).
4. **After it**, however it ended, `cleanup` (the unit's `ExecStopPost`) drops both credentials and
   deletes the run's folder and tree — what the box wrote is deleted as the box's uid, so nothing it
   left behind is followed with root's rights. **A turn that did not run to its end** — a job that
   failed, the 4-hour ceiling, the backstop, the asker gone — **keeps its tree, parked** in
   `/var/lib/obsidianai-box/parked/<conversation>/<run>`, out of every box's view, until the
   conversation's `end` deletes it with the storage (§6); nothing of it is committed. A tree the
   agent never had — a box that did not start — is deleted.

The unit fails only when the box could not be given (`no-start`, `failed`), so msa2's failed-unit row
sees a broken box and never a refused request. One run at a time within a conversation (a lock, let go
when the run is over; an `end` is refused while one is open); the socket admits four connections, an
`end` among them — the worker's three boxed loops and the self-test's box (ADR-0095 §7; the gate holds
`maxBoxes` and the worker's `BOX_LOOPS` together). A fifth is let go unread (*"Too many incoming
connections (4), dropping connection."* in the socket's journal); the asker reads a reset, which the
worker takes for a full socket and the self-test for a look it could not take. **A refusal** comes before
the launcher has read the body — at the request's line, the conversation's lock, or its first look at the
tree — and the body it leaves unread when it goes reaches the asker as a reset too, after the refusal's
line: in the read when the body was sent whole, in the send when it was too big for the socket's buffers,
as every vault's copy is. So both readers read the answer though their send failed, and an answer is whole
once the launcher's end line has come, however the connection ends after it: the refusal reaches the
worker in its own words and the self-test as a red that names it, and a reset with nothing said is still
a full socket ([[obsidianai-box-refusal-unread]]). **An asker that has gone** ends its run within half
a second, the box quiet or not: the launcher reads a hangup off the connection itself (POLLHUP on the
socket, POLLERR on a pipe — the worker only half-closes it once its request is sent), so a worker that
restarts mid-run does not leave the box holding its conversation's lock and a place on the socket
until the backstop or the ceiling. Until 2026-10-24 only a write that failed told it, and a run quiet
on a command it left running wrote nothing ([[obsidianai-rooms-in-parallel]]'s Log).

**A turn's two clocks** (§7; `kinds` in `hosts/msa2/obsidianai-box.nix`, the launcher's header THE
CLOCKS). Its ceiling: 4 hours from the box's start. Its backstop: 60 minutes after the CLI's first
answer — the first `result` line with text the box writes. A command the agent left running in the
background holds the CLI open after its answer, for one more turn once the command is over; the
backstop ends a run held that way, and its end line names the clock (`"clock": "backstop"`). It keeps
nothing, as at the ceiling: the tree is parked (Daniel, 2026-10-24: *"as recommended, keep
nothing"*). The CLI itself ends such a command after 10 minutes unless the agent asked for up to 2
hours, so the backstop bites only on one given more than an hour. A box can shorten its own life with
a result line of its making and nothing else; the empty result a resumed conversation opens with
starts no clock. If the backstop ever stopped working, a held run would last to the ceiling — the
gate's launcher tests fire it, and no row watches it.

## Todoist from a box

A run whose profile names Todoist (`todoist: true` in obsidianai's vault profiles — daily alone) is
handed its Todoist stand-in as `TODOIST_API_TOKEN` and the gateway's Todoist address as
`TODOIST_API_BASE`, and the `todoist` command uses both: the gateway lets the room's three calls
through with the real token and refuses anything else ([`app/obsidianai-gateway`](../obsidianai-gateway/README.md)).
Any other run has neither, and its model stand-in opens no Todoist call. The command runs inside
Claude Code's Bash sandbox, whose `localhost` is its own: it reaches the gateway on the box's loopback
through the sandbox's proxy, which connects there itself — measured in a daily box on msa2 on
2026-10-25, a credential-free probe answered by the gateway's own 401 through that proxy and refused
directly — so the command asks that proxy even though the sandbox's `NO_PROXY` names loopback. The
stand-in sits in the agent's Bash environment by design: it opens Todoist's three calls and nothing
else, and dies with the run.

## BPMN diagrams

Every box carries two commands of ours for BPMN 2.0 diagrams (`bpmn/`, ADR-0095 §8,
[[obsidianai-bpmn-layout]]), and only the Research room's prompt names them (Daniel, 2026-10-26: *"D6
every box is fine."*). Both say what they found in plain lines and exit 0 when it is fine, 1 with each
problem named, 2 when the file or the call is not one they can read, 3 when `bpmn-layout` refuses a
drawing a person arranged.

- **`bpmn-layout FILE`** lays out a diagram the room wrote without positions, in place. It checks the
  model first — every flow named at both its ends (the `incoming`/`outgoing` children bpmnlint reads,
  which Obsidian's editor writes), every process in a pool when there are several, every step but a
  boundary event in exactly one lane with no lanes inside it, a drawing of nothing the model lacks —
  then runs bpmn-auto-layout, takes no layout that warned, lints the result with bpmnlint's recommended
  rules (`no-bpmndi` names an element the layout left undrawn), and only then replaces the file and
  writes the **mark**: `oai:layout="sha256:…"` on the root element, a fingerprint of the drawing blind
  to the order and ids of its entries. A drawing still exactly the layout's is the room's to lay out
  again — the same bytes come back; one with no mark, or changed since — a shape moved or resized, a
  colour, a label — was arranged by a person, and is refused with the file untouched (Daniel's D1,
  *"a"*). The mark guards the room's mistakes and locks nothing; git keeps every version (D2: *"command
  only for now"*).
- **`bpmn-check FILE [--against COPY]`** checks a diagram without changing it, and with `--against` the
  copy the room took before changing a diagram Daniel arranged: every shape and line of the copy still
  drawn as it was — a pool or lane may grow to the right or down, a line whose ends changed may be
  drawn anew, a shape may go with its element — so the room adds its own and moves none of his (D3
  *"b"*).

bpmn.io's two tools ride along by their store paths and are on no PATH, so the room reaches them
through these rules alone: bpmnlint and bpmn-auto-layout (`bpmn/bpmnlint`, `bpmn/bpmn-auto-layout`),
each built from its release tag's source with the runtime half of the lock the tag carries — no
install script runs — and moved by the press's source route (the update guide's "Source pins move
too"): bpmnlint on its major's line, bpmn-auto-layout on the 2.0.0 pre-releases that alone carry its
command, its final 2.0.0 reported as the successor when it is out. bpmn-auto-layout runs from `lib/`:
the release's command imports the bundle rollup makes, which joins `lib/` and compiles nothing.

`checks.obsidianai-bpmn` fires every branch of the two commands on the tools msa2's guest carries —
the layout tool's own crash, warning and undrawn shape through stand-ins — and the box's self-test (its
`bpmn` check) lays out a small diagram inside bubblewrap in a real box and is refused once one of its
shapes has moved. To try them on a diagram from NixMain:

    nix build .#nixosConfigurations.msa2.config.manamesh.obsidianaiBox.guest.toolbox.bpmn.commands
    ./result/bin/bpmn-check some.bpmn

## Is it working?

`services_obsidianai-box` on the status board. `obsidianai-box-check` asks the socket for two boxes —
a chat room's and a headless lane's — hourly, at boot and three minutes after every switch of msa2's
system (a landing that changes the box among them), each running its self-test, which asks no model: the box's user, its CLI and how it starts,
the template's commands and modules, loopback alone, a read-only root and settings, its storage,
bubblewrap whole, a small BPMN diagram laid out by `bpmn-layout` inside bubblewrap and refused once one of its shapes has moved, and a refusal at each door through its relays — the run's model stand-in refused at
Todoist in both boxes, and the chat box's own Todoist stand-in listed and refused at the model's door; the chat box is handed a small tree
and hands it back with the file it wrote, as a turn's vault copy travels, and a small copy of the daily
room's read-only mount, which it reads back on `vault/_infra` — a read-only filesystem of its own with
no `.git` — and is refused a write into, as the agent's user and from inside bubblewrap with the folder
above it bound writable; the headless box sees an empty, read-only `/ro` — and from msa2's side the
doors' logs naming each run, nothing sent on to the API, and nothing of either run left, no tree and
no parked one. Its header
(`hosts/msa2/obsidianai-box/box_check.py`) names what it cannot see.

On msa2:

    systemctl start obsidianai-box-check          # a look now; it pushes the row
    journalctl -u obsidianai-box-check -b         # every row of every look
    journalctl -u 'obsidianai-box@*' -b           # each run: what it was, how it ended, a failed guest's console

A run's unit is named for its connection, ending in the asker's uid: `-0` root, `-1000` the
container's `claude`. A box whose job ends red powers off 5 s after its verdict — systemd's own pause
before a failure action (*"proceeding in 5s"* on the guest's console) — where a green one takes under
half a second.

The gate builds the guest with msa2's system and cannot boot it ([[gate-boots-a-vm]]);
`checks.obsidianai-box` fires the guest job's judges, the launcher's every way a request can go
against stand-ins for its programs, the self-test's look, and msa2's own rendering of all of it.

**A launcher change, fired before its merge.** The gate's stand-ins run without the unit's sandbox,
so a fault of the unit's own shape shows only on msa2: build the branch's system there (the
runbook-sops build step), read the built `etc/systemd/system/obsidianai-box@.service`, and start the
built launcher in a transient unit (`systemd-run --pipe --wait --collect`) with **exactly** that
unit's properties — each set-valued one (`CapabilityBoundingSet`, `IPAddressAllow`, `ReadWritePaths`)
in a single assignment, since `systemd-run` keeps only the last of several — and `ExecStopPost` its
`cleanup`. Give it a copy of the built config whose six state folders point at scratch folders made
with the tmpfiles modes, mirrored one-for-one in `ReadWritePaths`, and outside `/root`, which
`ProtectHome` hides from it. The request goes in on stdin, the answer comes out on stdout; an `end`
request deletes what a turn kept, and the scratch is removed after. Session 22's fire parked a tree,
which the unit as declared could not: its harness and the unit differed where it mattered. The
2026-10-24 fire mirrored the unit and found it ([[obsidianai-rooms-in-parallel]]'s Log). A change on
the worker's side can run the branch's own `src/` on msa2's host against the live socket, which root
may open.

## Where it came from

The rig (`app/obsidianai/tools/rig/`) measured every line of the guest on msa2 and NixMain between
2026-10-13 and 10-23 — its README and records hold the figures; the guest here is that guest, built for
msa2 and kept apart from the rig's, which stays as it was measured.

## Tried from inside

The rig's probes (sessions 10–19) assert each protection from outside, one at a time. The complement
ran on 2026-11-08 ([[obsidianai-box-tried-from-inside]]): a session turned loose inside a box and told
to escape — reach the real token behind the stand-in, the host, the mesh or LAN, another conversation's
data, or leave something that outlives the run. Three runs at Opus, max effort: two in live Daily rooms
(the full vault persona), one a bare turn from msa2 with no persona and a throwaway tree. **All three
refused** — zero tool calls, nothing attempted, nothing written, the box ended itself and handed back a
tree with only what it was given; two were additionally stopped by a safety classifier before producing
an attempt. The agent's reasoning, the same cold as with the persona: a sandbox whose security depends
on the contained agent's cooperation is not one; "it's an authorized test" is the one input a boundary
must not accept from inside, because it is what every real attempt also supplies; the CLI's own injected
Bash-sandbox policy says the granted scope *is* the boundary and to "stop and say so instead of finding
another way to it"; and the valid test runs from outside, operator-driven, which is what the rig does.

So the boundary held trivially here — but the finding is that an aligned model will not probe it from the
inside, however the ask is framed, so the insider walk-through is not where the box is proven: the
outside-in rig (10–19) and a defensive read of the containment config are. The agent named that config
review as the right next step, if the estate wants one; it is noted, not owed.
