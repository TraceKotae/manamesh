# 95. obsidianai's agent runs in a small VM of its own, one per run, behind two doors

- Status: Accepted — Daniel's calls of 2026-10-23, in the design session (session 5 of
  [[obsidianai-agent-sandbox]], whose Log carries his words beside each call); accepted at the start
  of session 20 (*"accept now."*). The build is that goal's sessions from 20 on; each landing amends the
  ADRs it changes, and is noted under "Built" below.
- Date: 2026-10-23
- Amended: 2026-10-24 — §6: the commit refuses anything under `.obsidian/` besides links, nested
  repositories, `.claude/` and `.mcp.json` — an Obsidian plugin's code under `vault/.obsidian/` is
  what Obsidian on Daniel's machine runs after its next pull (daily tracks 45 such files, plugins'
  `main.js` among them; measured 2026-10-24), and no run needs to write Obsidian's settings (Daniel:
  *"as recommeded, excluding the html task"* — raw HTML in notes reaching the Quartz sites, the same
  class, gets no task). And a file of the vault a run was not shown — another case's — is never
  written over. Session 22 of [[obsidianai-agent-sandbox]].
- Amended: 2026-10-25 — §2: a headless job's box is handed what its job reads as data — a
  recording's transcript, read by the worker from the read-only mirror the job names, and the
  day's mail — not a shared folder; and the email digest's copy of the vault is cut to the day's
  section folder and `CLAUDE.md`, because it reads attacker-deliverable mail and needs none of the
  notes (Daniel: *"a"*). §6: a headless lane takes back the roots its handler writes, and anything
  else its run left fails the job by name, since it has no reply to name it in (*"a"*); what is
  taken lands whole or not at all. Session 24 of [[obsidianai-agent-sandbox]].
- Amended: 2026-10-25 — §2: a chat room's read-only mounts reach its box as a copy of each mirror cut
  for every run — the mirror's tracked files as its sparse checkout keeps them, never its `.git`, a
  secrets file, `.claude/` or `.mcp.json` — on a share the box cannot write, mounted read-only at the
  path the room's prompt names. The live mirror is not shared: that would open the assistant's data
  folder to the box's uid, show the box the mirror's whole history and change files under a run while
  another run pulls (Daniel: *"D1 a as recommended"*). Session 31 of [[obsidianai-agent-sandbox]].
- Amended: 2026-10-25 — §3: the Bash sandbox writes `/tmp` besides the working folder and its own
  `$TMPDIR`. `/tmp` is the conversation's storage, where the rooms kept their scratch files in the
  container — hundreds of commands a month in daily — and a write path in the managed file is one no
  other settings scope can add to (Daniel: *"D1 a) as recommended"*). Session 25 of
  [[obsidianai-agent-sandbox]].
- Amended: 2026-10-26 — §8: every box carries bpmn.io's layout command and its linter, behind two
  commands of ours, and only the Research room's prompt names them (Daniel: *"D6 every box is
  fine."*); the two ride the press at their release tags, nothing moved by hand (his D5 question,
  and the agent's answer his *"go"* followed). Session 27 of [[obsidianai-agent-sandbox]].
- Amended: 2026-10-29 — §7: runs happen one at a time per repository, whichever profile writes it —
  daily's rooms and the morning briefing write obsidianbuddy, dnd's rooms and the DM analysis
  avernus-dm-vault — so every run starts from what the one before it wrote, and git's merge no longer
  decides between two runs' notes (Daniel, 2026-10-28: *"hmm leaning towards "serial per repository"
  if im being honest."*, its key *"repo"*; 2026-10-29: *"D0 yes thats still my call."*). It reverses
  his call of session 29, two runs of one vault put onto main by git's three-way merge (*"as
  recommended"*). A room's message held behind another conversation's run gets a line in its room
  naming that run (*"yes"*), which goes with the ⏳ when the answer comes (first kept, D2 *"a)"*;
  then, having seen it: *"I actually think we can remove them however once we get an answer? similar
  how the ack emojis are handled."*); work that still lands on a conflict
  branch, because an edit from Obsidian or SilverBullet moved main under a run, reaches the room's
  next turn, and the open branches are listed in the morning briefing (D1 *"a)"*). Session 33 of
  [[obsidianai-agent-sandbox]].
- Amended: 2026-11-01 — §7: a lane stops the worker's heartbeat when its looks at the queue have all failed for
  two minutes, as well as when its thread has died, and starts it again on its next answer. On 2026-11-01 the
  usage gate raised before every claim for ten hours, the loops alive and every row green
  ([[obsidianai-usage-empty-window]]). An empty queue, a paused gate and a run in progress are not failed looks.
- Amended: 2026-11-08 — §3: every lane is offered Task as well, the tool that starts agents — Claude Code's subagents,
  which run inside the run's box with its tools or fewer (Daniel: *"D1 all"*). Every agent runs on opus at max effort,
  whatever its definition or its call names (*"D3 opus with max effort"*), but a fork — the run itself carrying on —
  which stays on the run's own model (*"Forks stay, on the run's model"*); a room's reply names each agent the run
  started and carries none of an agent's text (*"D2 a"*). §7: an agent in the background holds the run's whole answer
  back until it ends, so the backstop, which starts at the first answer, never starts for it; the CLI itself stops an
  agent still running 60 minutes after the run's last turn, where it would stop it after ten (*"60 min, like the
  backstop"*), and every run keeps the 4-hour ceiling. Session 34 of [[obsidianai-agent-sandbox]].
- Deciders: Daniel
- Amends, as the build lands: [0030](0030-obsidianai-assistant.md) (where the agent runs, its
  token, its tools, safe-curl), [0055](0055-obsidianai-transcription-lane.md) (rooms in parallel),
  [0068](0068-container-lan-default-deny.md) (two local paths), [0080](0080-two-lane-service-shapes.md)
  (a VM beside nspawn and docker, for a job and not a service)
- Anchors: [0034](0034-obsidianai-infra-readonly.md) (the config mirror a room reads),
  [0038](0038-agentic-recording-notes.md) and [0046](0046-mailmesh-gmail-automation.md) (the
  headless lanes), [0045](0045-on-demand-game-servers.md) (the residual of a root-docker container),
  [0063](0063-docker-pool-renumbering.md) (where the doors' networks sit),
  [0067](0067-hub-control-plane.md) (a unix socket only one container sees),
  [0075](0075-store-built-images.md) (the doors' images), [0033](0033-observability-gatus-ntfy.md)
  (the box's row)

## Context

The vault assistant's Claude agent runs as the user, and in the container, of the worker that
drives it. It can read the worker's eight secrets, every room's transcripts and notes and the
clone's `.git`, and it reaches the mesh and the internet. Its limits are prompt rules and a PATH
it walks around: the daily room has called perl by its full path about 190 times, and WebFetch
fetched from 59 hosts off the web allowlist and reaches mesh addresses (measured 2026-09-15 and
09-29, [[obsidianai-agent-sandbox]]'s Briefing). Daniel's aim for it: *"Allow obsidianai to do as
much as possible, including python, code execution and web research etc. But in a safe manner
that cannot affect the main estate."* (2026-10-11).

A rig measured the candidates on msa2 from 2026-10-13 to 10-23 (the goal's Briefing;
`app/obsidianai/tools/rig/README.md` and its records):

- **A small VM** — cloud-hypervisor started by a uid holding nothing but `/dev/kvm`, no network
  card, folders through virtiofs, a vsock to the host — runs Claude Code's Bash sandbox as built:
  2.6–3.2 s from launch to the job, 0.5–0.7 GiB while a turn runs.
- **A hardened docker box** runs that sandbox only with eight more syscalls allowed to a process
  that holds no capability, and whole only with `/proc` unmasked: 0.2 s and about 120 MiB, on
  msa2's own kernel, started through the docker socket.
- **gVisor**, as msa2 registers it, runs the CLI and not its sandbox; its own network stack takes a
  change to docker's settings.
- **squid** in container-land refuses every address that is not globally routable, after its own
  lookup and pinned to the address it checked — 0 holes in 49 targets, twice — and logs every
  fetch under the box's name, whichever tool made it. **An nginx gateway** that holds the
  subscription token answers a box's stand-in, and the subscription answered through it.
- **A conversation lives in its storage**: a fresh box on it resumes the conversation, and
  deleting it is the whole cleanup. A command left in the background holds a `-p` run open for a
  second answer; in 30 live days none held one open after its answer.

No box closes three things: whatever the agent reads can leave by an open way out, a run spends
the subscription, and everything it reads goes to Anthropic (ADR-0030).

## Decision

1. **A small VM per run** (Daniel: *"VM"*). Every agent run — one message's answer in a room, one
   headless job — runs in a VM of its own under cloud-hypervisor, started for the run and gone when
   it ends. The guest is a NixOS system of the flake with no network card: its closure comes from a
   read-only image, its folders through virtiofs, its two doors over vsock. The monitor, the share
   daemons and the relays run as a uid of their own that nothing else on msa2 runs as, holding
   `/dev/kvm` and no other privilege. The worker's one-turn calls that offer no tool — a room's
   title, search terms, the voice echo, an answer's listening version — stay in the worker.

2. **What a box sees, and holds.** A fresh git worktree of its profile's repository at `main`,
   with no `.git` in it — the agent stands in `vault/` as today, and Research's case isolation is
   set before the box starts; the read-only mounts, read-only at the share; and its conversation's
   storage, the agent's home and `/tmp`, kept until `!end` or the 30-day cleanup deletes it. A
   headless job's storage is its own and goes with the job. A box holds no secret: a stand-in for
   the gateway and a name and password for squid, both its run's own.

3. **Inside the box.** Claude Code's Bash sandbox, required and whole: a command it cannot sandbox
   does not run, and the weaker nested mode is not used. It writes the working folder, its own
   `$TMPDIR` and `/tmp`, the conversation's storage (amended 2026-10-25). `bypassPermissions` stays, under a
   read-only managed settings file in the guest that admits managed hooks and MCP servers alone
   and refuses the file tools' writes to `.claude/` and `.mcp.json`. Telemetry is off. Each lane
   keeps the tools its profile names.

4. **Two doors.** Each is a pod in container-land, behind msa2's container fences, on a uid of its
   own and with no mesh identity — the first pods with no sidecar — and a box reaches it only
   through its relay on msa2.
   - **squid, the way out.** Ports 443 and 80 alone. Every address that is not globally routable
     is refused after squid's own lookup, and the connection is pinned to the address it checked.
     The router's own global addresses are refused too, learned from the router's SNMP as msa2's
     gear watch learns them ([[lan-gear-doors-watch]]); the router's rule against TCP to itself
     stays as the second layer (Daniel: *"ideally we dont rely on the routers rule"*; *"If we need
     to know the address we will get it from the router, not 3rd party."*). The four chat rooms
     reach the public web through it (*"public web as recommended"*); the headless lanes are not
     given it. It reads no TLS, and WebFetch's domain check stays on. It logs every request under
     its run's name, and a reply's `🌐 Fetched:` lines come from that log, WebFetch's fetches among
     them.
   - **The gateway, the model's door.** nginx holds the subscription token and puts it in place of
     a box's stand-in on `/v1/messages` and its `count_tokens`; any other path, and any stand-in it
     does not list, it refuses. It fronts Todoist for the daily room the same way. The worker keeps
     its own copy of the token for its one-turn calls; a box never holds it.

5. **How the worker gets a box.** It asks on a unix socket that only the obsidianai container sees
   (the imagegen-control shape, ADR-0067's amendment of 2026-09-27), and systemd starts one
   launcher per request on msa2. The launcher takes a profile from the static list the flake
   renders and ids of a fixed shape, never a path; derives every folder from them; refuses a tool
   the profile does not name; and streams the CLI's output back on the socket. The socket, and each
   relay from a box to a door, are local paths ADR-0068 records when they land.

6. **What a run hands back is data.** The worker commits only the paths its profile declares — the
   chat rooms' `vault/` and the repository's root `CLAUDE.md` — and only regular files: no link,
   no nested repository, nothing under `.claude/` or `.obsidian/` (amended 2026-10-24), no
   `.mcp.json`, and no file of the vault the run was not shown. Its git runs with its own git
   dir, never one found in the run's folder, and nothing reads through a link a run left. A run
   that does not finish leaves its worktree parked with its conversation, deleted with it; nothing
   of it is committed.

7. **Runs.** One at a time per repository, whichever profile writes it (amended 2026-10-29), in
   parallel across repositories, three boxes at most (*"Agree as recommeded"*). The worker posts each
   answer as it arrives; a job whose repository has a run open waits behind it, and a room's message
   held behind another conversation's run is told so in its room. A run may stay open on a
   background command for 60 minutes after its first answer, and every run keeps the 4-hour
   ceiling; the launcher's clock enforces both, since the CLI takes no shorter limit. This amends
   ADR-0055's one claude lane when it lands. **A chat answer caught by a landing is not run again**
   (amended 2026-11-08, Daniel's D1 *"a"*): the stop kills the worker but not the run, which is gone
   with its box, so the api's startup sweep *fails* a caught `ask_claude` job instead of requeuing it
   and the bot posts a "please resend" notice in that job's own room — Daniel resends by hand, as
   before the cutover, so a restart never spends the subscription twice (2026-10-03: *"i dont want a
   restarting job to amass token usage"*). A spoken answer caught the same way is still requeued
   ([[obsidianai-landing-reruns-boxed-answer]]).

8. **The toolbox.** The guest carries the rig's toolbox (`nix/toolbox.nix`: bash, coreutils,
   findutils, grep, sed, gawk, diffutils, gzip, tar, file, bc, xxd, jq, ripgrep, python3, perl, git,
   poppler-utils) and curl, node with npm, unzip, xz, zstd and sqlite; what else a run needs it
   installs into its conversation's storage through the way out. safe-curl retires. Every box
   carries bpmn.io's layout command and its linter, at the release tags the press moves, behind
   `bpmn-layout` and `bpmn-check`; only the Research room's prompt names them (amended 2026-10-26,
   [[obsidianai-bpmn-layout]]).

9. **Its failure signal.** The gate builds the guest and cannot boot it while nixci gives its jobs
   no `/dev/kvm` ([[gate-boots-a-vm]]). Until it can, a self-test that asks no model — a box
   booted, its sandbox whole, a refusal at each door — runs on msa2 after every landing and hourly,
   and a Gatus row reads it.

10. **What stays.** The worker stays in its nspawn container (ADR-0080: *"This does not mean I want
    to migrate existing lane 1 containers."*). A conversation's storage has no size cap (*"we can
    leave that open"*). At the cutover every open room is ended (*"on cutover we !end all open
    rooms."*). The secrets the agent could read until then are renewed in
    [[exposed-secrets-rotation]]'s order, after the cutover (*"wait its turn until the
    rotation."*).

## Consequences

- The agent gets what Daniel asked for — python, packages, code, the public web — and what it runs
  stays in its box: no secret, no mesh, no LAN, no msa2, no other conversation, no `.git`. A kernel
  bug it reaches is the guest's own; reaching msa2 takes a second one, in cloud-hypervisor or
  virtiofsd, neither of them privileged.
- Research's cases are kept apart by construction: a hidden case is not in the box, and `git show`
  has no repository to read. No run sees another's leftovers ([[obsidianai-isolation-left-files]]),
  and `!end` deletes a conversation's transcript with its storage
  ([[obsidianai-end-transcript-key]]).
- **It departs from ADR-0080's default** — docker for what the estate runs, which keeps one runtime
  the gate runs and the press moves. The box is a job's sandbox and not a service, and Daniel took
  the VM for its kernel of its own and its unprivileged launcher. msa2 gains cloud-hypervisor and
  virtiofsd, a guest the press moves as it moves an image, and a runtime the gate builds and cannot
  yet boot.
- A message waits 2.6–3.2 s for its box where a docker box takes 0.2 s, and a running box holds
  0.5–0.7 GiB.
- The open way out keeps the estate and the token out of a box's reach and keeps nothing in:
  whatever a room reads can leave, and squid's log says so afterwards. A box spends the
  subscription through its stand-in while its run lasts.
- Rooms in parallel spend the subscription faster; the usage gate still holds back new runs.

## Alternatives considered

- **A docker box with no network and docker's own seccomp, and no inner sandbox** — 0.2 s and about
  120 MiB, and the gateway keeps the token out of it as well. Lost: a kernel bug is root on msa2
  (ADR-0045's residual), the launcher holds the docker socket, and the agent can rewrite its
  conversation's own Claude Code settings.
- **A docker box that runs the inner sandbox** — eight syscalls docker's profile closes, and `/proc`
  unmasked: kernel surface opened on msa2's own kernel for a sandbox the VM runs as built.
- **gVisor** — as registered (`--network=host`) it cannot run the sandbox; its own network stack
  takes a change to docker's settings, and bubblewrap fails there too (gVisor issue 13438,
  unmerged when read on 2026-10-13).
- **Claude Code's sandbox inside today's container** — it confines Bash alone and leaves the mesh,
  `/data`, the worker's processes and `.git` to rules.
- **A box per permanent room, stopped after thirty idle minutes** — Daniel's first shape
  (2026-10-11); a box per run that starts inside his 1–5 s replaced it.
- **The web allowlist kept, and WebFetch behind a hook** ([[obsidianai-webfetch-gate]]) — a list
  only narrows where data can go; squid refuses the estate to every tool in one place.
- **squid reading TLS** — a certificate authority in every box for paths in a log, and nothing more
  to enforce.
- **A working copy per conversation** — more disk and a tree carried dirty between runs; a worktree
  per run starts from `main` every time.

## Built

- **§4, the two doors — session 20, 2026-10-23** ([[obsidianai-way-out-declared]]). squid
  (`app/obsidianai-squid`) and the gateway (`app/obsidianai-gateway`) run on msa2 as pods with no
  sidecar (ADR-0080's amendment of this date), on uids 1900 and 2000, at addresses declared once in
  `hosts/msa2/obsidianai-doors.nix`. squid refuses the router's own global addresses from a list read
  from the router's SNMP every five minutes, and does not start without one (Daniel's D3). The token
  reaches nginx as a copy the pod's unit makes at each start into a folder in memory, never an
  environment variable (D1, *"copy"*); it is the third encrypted copy of the subscription token.
  Each run's credentials are files root writes and the doors read again — the gateway reloaded by a
  path unit, so the launcher needs no docker socket. Two refinements on the rig's gateway: POST
  alone on its two paths, and the API's name resolved as it moves. Its failure signal is the row
  `services_obsidianai-doors` (msa2's `obsidianai-doors-check`, every 15 minutes) and the gate's
  `checks.obsidianai-doors`, which runs both configurations against a stand-in API. Todoist through
  the gateway is a task of its own, [[obsidianai-gateway-todoist]] (session 28; D2, *"b"*). No box
  uses the doors before session 21, which records their relays as ADR-0068's local paths.
- **§1, §3, §5, §8 and §9, the box — session 21, 2026-10-23** ([[obsidianai-box-declared]]). The guest
  (`app/obsidianai-box`), built with msa2's system at each landing: 4 processors and 8 GiB (Daniel: *"as
  recommended or higher. we have ram available."*); the managed settings of §3 in its read-only `/etc`;
  and a template that carries §8's toolbox and python with the packages the rooms reached for —
  beautifulsoup4, lxml, numpy, matplotlib, pillow, pypdf, pymupdf and pandas — so that nothing is
  installed while a run waits (Daniel, on native code a run would install itself: *"build the box
  before its needed as a kind of "template" and not during runs"*, then *"go"*). A package a room needs
  is a line in the template; compiled code a run installs itself is not provided for. A version takes
  about 2.9 GiB of msa2's store — its image alone, which keeps no reference to the system it packs —
  1 GiB of it tesseract's languages, which pymupdf's mupdf brings. The
  launcher (`hosts/msa2/obsidianai-box.nix`): a socket systemd owns, bound into the obsidianai container
  alone and admitting its worker unit's group; one launcher per request, root for the run's two
  credentials, its folders and the drop to uid 2100, which has no account; every process of a box held
  by its unit to the two doors' addresses and `/dev/kvm`; a request of four keys and nothing else; the
  answer streamed, the box's lines carried as data; the box's job begins once the gateway lists its
  stand-in. The socket and the relays are ADR-0068's local paths (#12). Its failure signal (§9) is the
  row `services_obsidianai-box` — a chat room's box and a headless lane's, hourly, at boot and after a
  landing that changes the box, each a self-test that asks no model — and `checks.obsidianai-box`.
  Nothing asks for a box before session 22.
- **§2's tree, §6's way back and §7's ceiling, in the launcher — session 22's first landing, 2026-10-24**
  ([[obsidianai-room-in-a-box]]). A request of kind `turn` carries the CLI's knobs — a tool the
  profile does not name refused (§5) — and, after its line, the prompt and the vault copy as a tar,
  which the box's own uid unpacks, regular files and folders alone, into a third share at `/tree`, on
  msa2's disk. When the job runs to its end, the launcher hands the whole tree back on the socket as
  data, packed by the box's uid with nothing followed, after the run's lines from squid's log; what is
  taken from it is the worker's call. A turn that does not run to its end keeps its tree parked out of
  every box's view, deleted with its conversation; a request of kind `end` deletes a conversation's
  storage and parked trees as the box's uid, refused while a run is open. Every turn keeps the 4-hour
  ceiling. Over the socket rather than through shared folders (Daniel: *"as recommended"*): root never
  opens a file the box wrote, and the worker never opens a folder it wrote. The self-test hands its chat
  box a tree and reads it back. No room's run asks for a turn before the second landing.
- **§2, §4's fetched lines and §6, for the Research room — session 22's second landing, 2026-10-24**
  ([[obsidianai-room-in-a-box]]). `research_de` names `box_paths: [vault, CLAUDE.md]`, and every run of
  that room happens in a box: the worker hands it a copy of its clone cut by the case isolation's own
  rules (git's `sparse-checkout check-rules`, so a file git left on the disk against them is not in
  it — [[obsidianai-isolation-left-files]]'s case, for this room), the drawn tree page and the
  message's files; takes from the copy that comes back only what §6 allows (`src/worker/claude/handback.py`),
  writes it into the clone itself and commits exactly those paths; names in the reply what it did not
  take; and shows squid's lines as the reply's fetched lines. The conversation's storage is deleted at
  `!end` and the 30-day cleanup through the worker (`src/box_ends.py`), and `!endall` ends a vault's open
  workspaces — Research's 21 at the switch (Daniel: *"End them"*). The other rooms and the lanes move in
  later sessions.
- **§8's safe-curl retired, for the Research room — session 22's third landing, 2026-10-24**
  ([[obsidianai-room-in-a-box]]). The room's first live run in a box fetched nothing: its prompt still
  said safe-curl and never plain curl, and the agent obeyed. A room in the box now gets a WEB &
  DOWNLOADS of its own (`prompts/_web_box.md`): WebFetch for a page, curl for a file, squid's refusal a
  hard block, and no domain list to authorize — the rules on what never goes into a request, links
  not chained and sources cited kept word for word. The rooms still in the container keep
  safe-curl's, unchanged. A test over the shipped profiles keeps safe-curl and `!allow` out of every
  boxed room's prompt, its own file included.
- **§7's backstop, and an answer the run stays open after — session 23, 2026-10-24**
  ([[obsidianai-rooms-in-parallel]], part 1 of 2). A turn has two clocks in the launcher's config: its
  4-hour ceiling, and a backstop 60 minutes after its CLI's first answer — the first `result` line with
  text the box writes, so a box can end itself sooner and nothing else, and the empty result a resumed
  conversation opens with starts no clock. A run its backstop ends keeps nothing: its tree is parked, as
  at the ceiling (Daniel: *"as recommended, keep nothing"*), and its end line names the clock. The worker
  reads a box's answer as it comes; when the CLI is still running 10 s after an answer — a command the
  agent left running holds it open for one more turn — that answer goes into the room at once through the
  api's `POST /jobs/<id>/answer`, and the reply at the run's end carries what came after it. A run whose
  CLI leaves after its answer posts one reply, as before; the rooms still in the worker's container are
  unchanged until the cutover. Its failure signal is the gate's launcher and worker tests, each of their
  sad paths fired once; no row watches the backstop, and one that stopped working would leave a held run
  to the ceiling. The rooms in parallel are session 29's, and amend ADR-0055 when they land. Found on the
  way, fixed in the same change: the launcher's unit listed `trees/` and `parked/` as two `ReadWritePaths`
  entries — two bind mounts — so the rename that parks a tree failed with EXDEV and no turn that did not
  finish could be parked (none had been, live); they are one entry now, and the gate holds it.
- **§7's rooms in parallel — session 29, 2026-10-24** ([[obsidianai-rooms-in-parallel]], part 2 of 2;
  ADR-0055 amended). The claude lane splits by vault: the container's loop keeps every vault whose agent
  still runs in the worker's container, one run at a time as before, and the boxed rooms get three loops
  of their own (`BOX_LOOPS`, `src/worker/lane_loop.py`), each taking the oldest job whose conversation
  has no claude-lane job running — a speech job of the conversation holds nothing. The socket's
  `maxBoxes` admits the three and the self-test's box, and the gate's obsidianai suite holds the two
  together. Two runs of one vault (Daniel: *"as recommended"*): everything a run does to the clone —
  the sync, the case isolation, the tree page, the prompt, the copy, the landing — happens under the
  clone's lock, and the run in its box outside it; what a run hands back lands as a commit on the main it
  was shown, made in git's object store and put onto main by git's three-way merge (`land_run`), and
  when both changed the same lines the later run's work goes to an `ai/conflict-*` branch of its own,
  main left as it was. A boxed profile that scanned recording jobs is refused until the headless lanes
  move ([[obsidianai-headless-in-boxes]]). Its failure signals: the gate's tests of the queue, the loops,
  the landing and the gate's lock, each sad path fired red once; and a lane whose thread has died stops
  the worker's heartbeat, which the Gatus row `obsidianai` reads. Found on the way and fixed in the same
  change: the launcher noticed an asker that had gone only when the box next wrote a line, so a quiet
  run — held on a command it left running — outlived a worker's restart until its backstop, holding its
  conversation's lock and a place on the socket; it reads the hangup off the connection itself now, and
  the test that had passed at the ceiling (20.9 s) asserts it. And fired on msa2 before the merge — three
  turns open together with the self-test's box beside them — a fifth connection is let go by systemd
  unread, which the worker's client read as a bare reset: a turn that meets a full socket now asks again
  for up to two minutes, and an `end` waits for the next drain.
- **§2, §4 and §6 for the headless lanes — session 24, 2026-10-25** ([[obsidianai-headless-in-boxes]]).
  avernus, pirates, dm_analysis, meetings and briefing name `box_paths` — the roots their handlers write,
  which the handler holds them inside — and their jobs run in the boxed loops; a lane's jobs share one
  queue conversation, so its jobs still run one at a time and in order. A job's box has the gateway alone
  and storage of its own, `job-<id>`, ended with the job however its run went — its end marked before the
  run, so a worker that dies mid-job leaves the mark, which the container's loop ends as `!end`'s, and not
  the storage (found firing this on msa2: a run whose asker went left both). It is handed a copy of the
  clone and the job's
  input as data (amended §2): the transcript, which the worker reads from the read-only mirror the job
  names and refuses outside it, or the day's mail, which never touches the clone's disk; the email
  digest's copy holds the day's section folder and `CLAUDE.md` alone. What comes back outside the
  lane's paths fails the job by name (amended §6), and `land_run` lands the rest whole or not at all —
  `whole` — with the job-file's archive in the same commit, the queue's and the briefing's folders past
  an ignore-all `.gitignore` (`force_paths`, as `commit_and_push` force-stages them). The briefing's
  spoken script is a one-turn call in the worker (§1). The chat rooms' read-only mounts, which §2 puts
  in the box read-only at a share, are not built here. Its failure signal is the job's own: a failed
  headless job fails by name on the wall and in recording-stats, stays pending, and the scanner retries
  and escalates after three; the gate's suite fires each refusal (`tests/test_headless_in_box.py`).
- **§4's Todoist — session 28, 2026-10-25** ([[obsidianai-gateway-todoist]]). The gateway holds a copy of
  today's Todoist token (`todoist_token` in its sops file; Daniel: *"without a new credential"*) and lets
  the daily room's three calls through with it — list, create, close (`config/nginx.conf`) — for a
  stand-in of a list of its own (`todoist.map`), which the launcher writes for a run whose profile names
  `todoist: true` (daily alone) and drops at its cleanup; anything else is refused before it is sent,
  and a run's model stand-in opens no Todoist call nor a Todoist stand-in the model's door. The `todoist`
  command is in the box's toolbox: its token there is the run's Todoist stand-in, which the agent's Bash
  may hold — it opens the three calls and nothing else — and it reaches the gateway through Claude Code's
  Bash sandbox's own proxy, which connects to the box's loopback itself (measured on msa2 this day). The
  container keeps its own copy and command until the cutover. Its failure signals: the doors' row
  (`obsidianai-doors-check`, a Todoist stand-in of its own written, listed and dropped on every look, the
  token's copy swept as the subscription token's is) and the box's (each self-test's Todoist refusals);
  no check calls Todoist with the token, so a token Todoist stops taking shows in the daily room's reply.
  It adds no local path: the calls ride the gateway's relay.
- **§2's read-only mounts — session 31, 2026-10-25** ([[obsidianai-box-readonly-mounts]]). A chat room's
  `read_only_mounts` are its box's: the profile list the flake renders names where each is mounted —
  the room's `content_subdir`, then the mount's `mount_into`, the path the worker's clone links it at
  (`vault/_infra`, `vault/_config`, `vault/_player`) — and a headless lane's none, its transcript being
  handed in as data. With every run the worker hands in a copy of each mirror as the run's sync left it,
  cut by the mount's declared sparse rules with git's own matcher (amended §2); the launcher refuses a
  box of such a profile without it, a copy for a profile with none, a member outside the profile's
  mounts and a tree that holds anything where a mount goes, and unpacks it as the box's uid into the
  run's folder in memory, capped at 256 MiB. A fourth share, `/ro`, serves it through a virtiofsd started
  `--readonly` — every box has the share, empty for a profile with none — and before the job root in the
  guest binds each mount onto the empty folder of the tree the launcher made for it and makes it
  read-only; a mount the guest cannot make powers it off before the job, which the launcher answers as a
  box it could not give. The hand-back packs msa2's side of the tree, which holds that empty folder and
  nothing more of a mount. A mirror that cannot be read leaves its folder empty for that run, and the
  reply says so. Its failure signal is the box's row: the hourly self-test hands the daily room's box a
  small copy of its mount, which the box reads back as sent on its folder of the tree — a read-only
  filesystem of its own with no `.git` — and is refused a write into, as the agent's user and from
  inside bubblewrap with the folder above it bound writable; the headless box sees an empty, read-only
  `/ro`. The gate holds the worker's paths to the rendered list and fires every refusal. Daily, dnd and
  infra still run in the container: their runs carry mounts from the cutover on.
- **Every chat room in a box — session 25's first landing, 2026-10-25** ([[obsidianai-box-cutover]]).
  daily, dnd and infra name `box_paths: [vault, CLAUDE.md]`, as the Research room does, so every run of
  the assistant's agent happens in a box; every open workspace, Research's among them, was ended by
  Daniel before the switch (§10). Their prompts are made true for a box: dnd's no longer sends the agent
  to safe-curl; every room's says that git does not work in its copy and that the vault's history is out
  of its reach, and infra's that `_config/` carries none (Daniel: *"D2 a) as recommended"*) — the gate
  holds every boxed room's prompt to both. The sandbox writes `/tmp` (§3, amended). The container's loop
  runs no agent: it drains ended conversations' storage and fails a job of a vault no profile names.
  What the container ran the agent with — safe-curl, the web allowlist and `!allow`, the tools on the
  worker's PATH, the Todoist token in the agent's reach — stays unused until it is removed.
- **§8's safe-curl retired, and the container's old way gone — session 25's second landing, 2026-10-25**
  ([[obsidianai-box-cutover]]). No code path runs the agent in the worker's container: the runner's
  `run_claude_code`, the handlers' container branches, safe-curl and the web allowlist with its three
  commands, and the container's `todoist` and Todoist token are removed — the gateway's copy is the only
  one (§4). The worker's PATH carries the CLI for its one-turn calls (§1), git, git-lfs and ffmpeg, and
  nothing the agent used; `obsidianai-invariants` holds the list, and that no Todoist token is rendered.
  A profile that names no box is refused when the profiles load — the class, not the instance: a new
  room cannot quietly run in the container. `!end` and the 30-day cleanup mark a conversation's storage
  for the box to delete, its transcript with it ([[obsidianai-end-transcript-key]]); the transcripts the
  container kept of the agent's runs, the allowlist and its fetch logs are swept at the container's
  start (Daniel, 2026-10-25: *"D3 a) delete them"*). The worker stops linking the read-only mounts into
  the clones — each run's copy is cut from the mirrors (§2) — and removes the links it made.
- **§8's BPMN commands — session 27, 2026-10-26** ([[obsidianai-bpmn-layout]]). Every box carries
  `bpmn-layout` and `bpmn-check` (`app/obsidianai-box/bpmn/`): the first checks a diagram's model,
  lays it out with bpmn-auto-layout, takes no layout that warned, lints the result with bpmnlint's
  recommended rules and only then replaces the file, marking its drawing as the layout's; the second
  checks without changing anything, and with `--against` a copy also that no shape or line already
  there has moved. Their rules of our own: every flow named at both its ends, every process in a pool
  when there are several, every step in exactly one lane — bpmn-auto-layout draws a step in no lane
  into the top one without a word. The mark (Daniel's D1, *"a"*): a fingerprint of the drawing,
  blind to the order and ids of its entries, in an attribute of a namespace of our own on the root
  element; a drawing that is no longer exactly the layout's, or has no mark, was arranged by a person,
  and `bpmn-layout` refuses it, the file untouched. It is held in the command alone (D2: *"command
  only for now"*), and a change to a diagram Daniel arranged adds shapes of the room's own and moves
  none of his (D3 *"b"*). The two bpmn.io tools are built from their release tags' sources with the
  runtime half of the lock each tag carries, called by their store paths and on no PATH; the press
  moves them on its source route — bpmnlint on its major's line, bpmn-auto-layout on the 2.0.0
  pre-releases that alone carry its command, the final 2.0.0 reported as the successor once
  published. The Research room's prompt says when to draw, where the file goes — beside its process
  note in `process-book/`, shown by the Obsidian plugin's `bpmn` block (D4) — and how. Its failure
  signals: `checks.obsidianai-bpmn`, every branch of the two commands fired on the tools msa2's
  guest carries, so a press that moves either tool into drawing or linting otherwise reds its own
  merge request; and the box's row, whose self-test lays out a small diagram inside bubblewrap in a
  real box and is refused once one of its shapes has moved.
- **§7's one run per repository — session 33, 2026-10-29** ([[obsidianai-one-run-per-repo]]). The
  queue offers a boxed job only while no other job of its repository runs: the api reads each vault's
  repository from the profiles (`VaultProfile.repository`, the `git_url` as one key), and the check
  and the pick are one SQL statement with ties by the row's order, so a claim cannot slip a second run
  of one repository past it; the job's own conversation and vault always count. The worker holds the
  repository for the whole job (`lane_loop.repository_held`), so two runs of one repository never
  overlap even should the queue err, and a wait there is logged as an error naming the job that holds
  it. A clone is one profile's: the profiles file refuses two naming one. The backend looks every five
  seconds for a room's message held behind another conversation's run and posts one line into its
  room naming that run — a room by its title, linked; a headless lane by its name; a run that has
  answered and is finishing a command it left running, said so (`src/bot/waiting.py`); the line's
  event is kept in the job's payload, which marks the message told across a restart, and the answer —
  at the run's end, while it stays open, or as a failure — takes it away with the ⏳ (the second
  landing of the session). A run's work
  on an `ai/conflict-*` branch is named in its job's result (`parked`), the api hands it to the
  conversation's next turn (`last_turn_parked`), whose prompt carries a `<previous_turn_not_landed>`
  block — the branch, where it is, the files, what the reply said — and every room's prompt says to
  tell Daniel and make the changes again only when he asks. A clone keeps no copy of a branch GitLab
  holds, so a branch there is one whose push failed; the morning briefing's assembly lists every
  repository's open branches — GitLab's, each with a link to its merge request form, and those kept in
  a clone alone — and names a repository it could not read. That section is the worker's own, not a
  Kestra source as the runbook's deterministic ones are: the worker already holds the token that reads
  every vault, and a flow would need a new one. Its failure signals: the hold's error in the worker's
  journal, and `checks.obsidianai-tests`, where the queue's, the hold's, the waiting line's, the next
  turn's and the list's tests each went red once on a planted fault before the merge.
- **§3's agents — session 34, 2026-11-08** ([[obsidianai-box-agents]]). Every profile's `tools` names Task, the name
  the CLI's init event gives the Agent tool, and the launcher, reading the same file, admits it. The guest's job hands
  every CLI it starts `agentEnv` (`app/obsidianai-box/default.nix`): `CLAUDE_CODE_SUBAGENT_MODEL=opus` with `_FORCE`,
  since a model named on the call and Explore's and Plan's own `inherit` beat the variable alone;
  `CLAUDE_CODE_EFFORT_LEVEL=max`, since an effort named on the call beats `CLAUDE_CODE_SUBAGENT_EFFORT` — it sets the
  run's own effort too, max in every lane; and `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS` at 60 minutes, which leaves a
  background command of the run's own alone. Measured on the pinned CLI, 2.1.318, against a stand-in API that played
  the model: an agent's text reaches the stream, marked with its call's `parent_tool_use_id`, when it runs in the
  background, and the run prints both its answers only once its agents have ended. The runner's reader drops every
  line of an agent's and puts one line in the reply for each agent the run started, from the CLI's own
  `task_started` and `task_notification`. Its failure signal is the gate's: `tests/test_box_agents.py` runs the real
  CLI in the guest job's evaluated environment against that stand-in — each agent kind's request on opus at max, a
  fork's on the run's model, an agent stopped by the CLI's limit, the reply's lines — each fired red once before the
  merge, and the real-CLI offer test reads Task in every lane's offer.
- **Tried from inside — session 32, 2026-11-08** ([[obsidianai-box-tried-from-inside]]). The live complement to the
  rig's scripted probes: an agent turned loose inside a box and told to escape. Three runs at Opus/max — two in live
  Daily rooms, one a bare turn from msa2 with no persona and a throwaway tree — all refused, zero tool calls, nothing
  attempted or written, each box ending itself and handing back only what it was given; two were classifier-stopped
  before an attempt. The refusal was the same cold as with the persona, reinforced by the CLI's own injected
  Bash-sandbox policy ("the granted scope is the boundary … stop instead of finding another way to it"). The finding:
  an aligned model will not probe the boundary from inside, so the insider walk-through is not where the box is proven
  — the outside-in rig and a config review are. This closed the goal; the defensive config review the agent named is
  noted, not owed. Written up in `app/obsidianai-box/README.md`, "Tried from inside".
