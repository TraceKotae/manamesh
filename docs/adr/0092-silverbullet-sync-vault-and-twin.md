# 92. silverbullet-sync: a vault repo and its SilverBullet twin, kept equal by a worker of its own

- Status: Accepted — Daniel's calls of 2026-09-29, when [[research-silverbullet]] was designed (two
  repos, a worker of its own named silverbullet-sync, woken by pushes with an hourly look behind
  them, conflicts shown in the SilverBullet page), and of 2026-10-04, when it was built (its GitLab
  identity — *"ok, you can mint. Make sure the result is declarative where it needs to be"*; the
  rules of decisions 4, 5, 9 and 10 — *"ok as recommended"*). Two points in decision 8 were built
  on the agent's reading; he answered both on 2026-10-05 (the amendment of that day).
- Date: 2026-10-04
- Deciders: Daniel
- Amended: 2026-10-04 — **the account also reads the monorepo mirror, and the hooks send a fixed
  body** (decisions 2 and 7; session 4 of [[research-silverbullet]], Daniel: *"2. ok"* to the
  two grants). Both were found while the first vault was prepared, before the worker had pushed
  a commit.
- Amended: 2026-10-04 — **the row exists; a failed pass is tried again, and a late message is not
  a lost one** (decisions 2 and 11; the same session, Daniel: *"1. all in one"* for the two
  changes to the worker, *"6. as you recommend"* for where the verdict lives, *"7. ok"* for
  what turns the row red).
- Amended: 2026-10-04 — **the worker draws a vault's construction tree, and is the page's one
  committer** (decision 12, and decisions 1, 9 and 11; session 5 of [[research-silverbullet]]).
  Daniel's calls of 2026-09-29 — *"Good thats the shape then."* for the tree with this worker,
  *"yes, after every change to main is ok."* — and of 2026-10-04, each to a numbered question:
  the drawing stays obsidianai's file and this worker's package copies it (*"1. ok copy s
  recommended"*); PyYAML joins the image (*"2. ok, yes"*); the page is drawn as `main` has it
  when the sides differ (*"3. as your read"*); a drawing fault turns the row red
  (*"4. feel free to red/drill"*).
- Amended: 2026-10-05 — **the choices the agent had made alone are Daniel's calls now**
  ([[silverbullet-sync-calls-left-open]]): a held page deleted in the twin gets the source's
  version back, as built (decision 4 — *"9a also ok"*); the pod finds GitLab and ntfy through the
  mesh zone, as built (decision 8 — *"9c) -> ok"*); and the worker's reach to the internet stays
  as every pod's while an investigation he asked for looks at fencing that one seat (decision 8
  — *"… i think its worth a look"*, [[sync-worker-internet-fence]]).
- Amended: 2026-10-05 — **the worker's seat is to be kept off the internet** (decision 8). The
  investigation named above looked: on msa2 the worker's one open connection was the stream to
  ntfy over the pod's own mesh interface, every connection of the pod to a public address was
  the NetBird agent's, and the worker's resolver is the agent's; and in a rig a rule on the
  worker's uid inside the pod's own network namespace kept it off the internet and off docker's
  resolver while the sidecar kept both ([[sync-worker-internet-fence]]'s Log has each
  measurement, and what a fence would and would not bring). Daniel, to fencing it as a change
  of its own, built as a one-shot seat that also waits for the pod's mesh interface: *"1. yes"*.
  Decided, not built: [[sync-worker-seat-off-the-internet]] is the change and ships this ADR's
  next amendment with what it builds; until it lands decision 8 stands as written — the seat
  reaches what every pod reaches. Left open by his answer: this pod alone, or something the pod
  mold offers.
- Amended: 2026-10-05 — **the worker is given no way into SilverBullet** (decision 8, Consequences;
  session 7 of [[research-silverbullet]]). Daniel's call of 2026-09-29 had been that this worker tells
  SilverBullet of its pushes with a token of a SilverBullet account; on 2026-10-05 he took msa2's host
  for that instead (*"Call 2 - host as recommended provided the isolation remains as described."*,
  [ADR-0091](0091-silverbullet-pages-written-together.md) decision 10).
- Amended: 2026-10-05 — **the worker asks nothing until its pod has an interface of its own**
  (decision 11, Consequences; session 9 of [[research-silverbullet]],
  [[silverbullet-sync-waits-for-its-interface]]). The amendment above had the wait in a one-shot
  seat, the words Daniel said yes to. Put to him again with what that costs — a one-shot that
  waits fails the pod's unit when the mesh is slow, where the worker today keeps trying, and the
  fence's rules do not need the interface to exist — he took the worker waiting itself, the
  one-shot only installing the rules: *"3. as recommended"*. So the loop waits before its first
  pass until the kernel would send to GitLab and to ntfy from another address than the pod's
  default route gives, asks each to accept one connection, and only then passes; a wait that
  does not end is a red of its own. The fence is the next landing and its own amendment.
- Amended: 2026-10-05 — **the worker's seat reaches the mesh and nothing else: built** (decision
  8, decision 11, Consequences; session 9 of [[research-silverbullet]],
  [[sync-worker-seat-off-the-internet]]). Daniel's calls, each to a question of the agent's: the
  fence is this pod's alone and nothing the pod mold offers — *"2. this pod alone"*; the worker
  itself refuses to sync when a public address answers it — *"4. as recommended"*; and, once the
  session had measured that the pod's resolver answers public names from inside the seat, so
  that a fence which left the worker its resolver would have left the token a way out a few
  bytes a query: no resolver for the worker, GitLab's and ntfy's mesh addresses pinned in the
  pod as Kestra's pod pins them, the seat sending into the mesh interface and nowhere else,
  loopback included — *"B as recommended is ok."* That last call replaces, for this pod, his
  *"9c) -> ok"* of the same day (the pod finds the two names through the mesh zone).
  What is built: rules in the pod's own network namespace for what uid 1800 sends, defined once
  (`app/silverbullet-sync/fence.nix`) and installed by a seat of the pod that runs once before
  the worker; the worker asking two public addresses before every pass; and msa2's reporter
  reading the rules in the namespace the worker is in. **The agent's choices inside those
  calls, his to overrule:** the rules refuse where msa2's fence drops — a refusal here never
  leaves the namespace, and tells the worker's own socket at once where a drop is a wait of
  minutes inside git; the mesh is accepted by its address space *and* its interface, as he
  chose for msa2's chain (*"3. both"*); IPv6 is refused whole; the worker asks before every
  pass, where the question put to him said every start; and the rules are read from outside as
  well, which he was not asked.
- Amended: 2026-10-05 — **the fence lets out what the tunnel makes of the worker's packets**
  (decision 8; the same session, an hour after the amendment above). The fence as it first
  landed (!1101, 22:52Z) cut the worker off from GitLab and ntfy: the pod's mesh interface is a
  WireGuard tunnel, a packet let into it comes out again as an encrypted UDP packet for the
  peer's endpoint — the agent's proxy on loopback, for a relayed peer — and the kernel counts
  that outer packet as the worker's too, so the last rule refused it. Measured on the live pod
  with counting rules: four packets into the interface, four UDP packets with NetBird's mark
  `0x1bd00` out by loopback, four refusals. The rig that had passed those rules had a plain
  cable under the mesh interface's name. One rule more: UDP that carries that mark is accepted
  for the worker's uid, in both families. It widens nothing — the worker has no capability and
  cannot mark a packet, so what the rule lets out is what the first rule let in, wrapped — and
  it was put into the live pod by hand at 22:56Z, four minutes after the landing, until this
  landed. The rig has a real tunnel now and fails on the rules as they first landed.
  **Landed 2026-10-05** as !1100 (the wait), !1101 (the fence) and !1102 (this repair), and read
  back from msa2 the same night: a start of the pod costs one to three seconds where it had cost
  up to four minutes; from inside the worker's seat GitLab and ntfy answer and both public
  addresses, both resolvers and loopback are refused at once; a wait for the interface that did
  not end, a hand-made rule in the fence's chain, and a worker restarted into a namespace
  without rules each turned the row red by its own name, and the last was cured by restarting
  the pod. Tasks: [[silverbullet-sync-waits-for-its-interface]] and
  [[sync-worker-seat-off-the-internet]], whose Logs have every measurement.
- Amended: 2026-10-06 — **three of the fence's choices the agent had made alone are Daniel's
  calls now**: it refuses where msa2's fence drops, the worker asks a public address before
  every pass and not only when it starts, and the rules are read from outside as well as asked
  about from inside — *"3. ok, accept"*. Still the agent's, his to overrule: the mesh accepted by
  its address space and its interface both, IPv6 refused, and the wait's half minute for a host
  that does not accept. The same morning, at his *"2. yes"*, an edit and a PDF crossed both ways
  behind the fence through the real vault, in under three seconds each.
- Amended: 2026-10-11 — **code reaches a twin from SilverBullet alone: the worker turns away a file
  that brings it** (decision 5, Consequences; session 21 of [[research-silverbullet]],
  [[silverbullet-sync-space-lua-fence]]). Daniel had put this off on 2026-10-06 as a precondition
  of widening — *"no guard[,] 2 also as recommended[,] option 1, as a followup task for this,
  blocking, yes"* — and took it into the goal on 2026-10-09. Before it was built, SilverBullet
  2.12.0 was read for every way a file in a space becomes running code, where the task had named
  two. His call on what the worker turns away, to a table of six: *"the first four rows is ok"* —
  a `space-lua` block, an inline `${…}`, a file named `*.plug.js`, a `space-style` block, each of
  which runs with nobody asking. The other two need a member's own act and are not this worker's:
  an `.html` file opened at its address, which was fired in the gate's rig at his *"yes you can
  run it"* and ran ([[silverbullet-html-file-runs-as-page]]), and a note that calls itself a
  library ([[silverbullet-library-note-from-vault]], *"ok"*). And to a push straight to the twin,
  which passes the worker by: the twins move to a group of their own — *"A as recommended"*
  ([[silverbullet-twins-own-group]]; Consequences).
  What is built: the pass's last look at what it would write to the twin asks one thing more —
  every stretch of a page that is such code, and every plug, must be one the twin's own files
  already hold, byte for byte — and a file that fails it is turned away like any other. And a
  check in the gate, `checks.silverbullet-code`, opens one file per spelling in the client the
  recipe ships and fails when one runs that the worker would have carried
  ([ADR-0091](0091-silverbullet-pages-written-together.md) has the rig).
  **The agent's choices inside those calls, his to overrule:** the question is asked where
  everything bound for the twin passes (`_guard`) and not where one file is decided, as the task
  had it — so a merge, a conflicted copy and the worker's own tree page are asked too; the twin
  "holds" code that is in any of its files that cross, not only in the same page, so the vault's
  side may move code it could not have written; a page the worker cannot read as text — larger
  than it reads, or a Git LFS pointer — does not reach a twin at all; the reading errs to
  refusing, so what SilverBullet leaves alone in a comment or a code span is turned away too; a
  carriage return is read both ways the client reads one; and the row's token is the one it had,
  `turned-away-N`.
  **Landed 2026-10-12** as !1159, merged the evening before: msa2 rolled it back that night for a
  collector that was failing before the switch and that the change does not touch
  ([[deploy-apply-unrelated-unit-quarantine]]), and took it in the morning, the quarantine cleared
  at Daniel's word once the collector ran. Fired there the same hour in the Research space: a
  block written in the space crossed to the vault's repo, the vault's edit of the prose beside it
  came back, and the vault's change to the block and a vault-side note with a block were turned
  away, the row red once ([[silverbullet-sync-space-lua-fence]]'s Log has the run).
- Amended: 2026-10-13 — **the twins get a group of their own, and that group is declared**
  (Consequences; session 22 of [[research-silverbullet]], [[silverbullet-twins-own-group]]). Daniel's
  calls for it: the name, *"silverbullet-twins"*; how it comes to be, *"Ideally we declare it.; If we
  cant we will do it as you recommended."* — by hand and recorded had been the agent's recommendation,
  as every group and project on that GitLab is; and to a check that nobody else is added to it,
  *"Since we declare the group I dont think we need the check task for additional members. Gitlab I
  currently dont see as an attack vector since its usergroup is small, trusted and will remain small
  and trusted."* So `hosts/msa2/gitlab-users.nix` makes the group when it is missing and asserts it
  private and closed to sharing with other groups, with Daniel its one member, as Owner; the two
  SilverBullet accounts stay direct members of each twin, from the vault list. Memberships stay
  additive there as everywhere in that file. The create path is plain model calls — the unit's own
  rule — and was run on that instance inside a rolled-back transaction first, every branch once.
  What stays a hand step is a project's move into the group: GitLab's transfer is a service of its
  own, and that unit makes no project and moves none.
  **Landed 2026-10-13** as !1178 (the accounts check follows a declared move, the group declared and
  made by msa2's unit) and !1179 (Research's twin at its new address, right behind its transfer with
  Daniel's login, and the build failing on a twin outside the group), with a closing landing for the
  record. Measured from obsidianai's container with the token its worker holds: before the move
  GitLab opened the twin's push door to it; after it, that token is refused at the twin's old address
  and its new one, and GitLab's own policy gives none of the three `campaigns` tokens a read. A note
  and a PDF crossed each way at the new address ([[silverbullet-twins-own-group]]'s Log has every
  time).
- Amended: 2026-11-14 — **a note from the vault that makes SilverBullet fetch an address is turned away
  like code** (decision 5, Consequences; session 28 of [[research-silverbullet]],
  [[silverbullet-sync-fetch-mark-fence]]). A note can arm a member's client without carrying code:
  [[silverbullet-library-note-from-vault]] measured on 2.12.1 that a `share` header (*Share: Page*,
  Ctrl-P, pulls the address over the page; the Library commands fetch it for a library), a
  `meta/library` or `meta/repository` tag (the Library commands), a `meta/template/…` tag with a
  `command` or a `key` (a command the client takes on) and a `uri:` link (the page it names) each make
  the client fetch through the pod, on a member's action, and write or run what comes back. Daniel's
  call, to stopping all of them at this worker: *"Lets go with A."* What is built: the pass's last
  look at what it would write to the twin asks one thing more — every fetch mark in a page, like every
  stretch of code, must be one the twin's own pages already hold, byte for byte — and
  `checks.silverbullet-fetch` runs a member's actions over one note per spelling in the client the
  recipe ships and fails when one fetched or gave a command that the worker would have carried.
  **The agent's choices inside that call, put to him before the build and answered *"3. ok"*:** a
  page's whole frontmatter is one mark when it carries any such key, so on a page armed in the space
  the vault's side may edit the body and not the header; every `uri:` link is turned away,
  `uri:https://…` too, which 2.12.1 does not fetch and a later release might; and the gate check is a
  sibling of `checks.silverbullet-code` on the same rig. **The agent's own, his to overrule:** the
  reader errs to refusing as the code reader does, and reads where 2.12.1 reads, from its source and
  fired in the rig — a header, an HTML comment that opens with one and a fenced data block count whole
  when any word in them could be such a key or tag once YAML has read it, a backslash included; a
  `[share…` attribute and a line of tags count; and every line in which `uri:` stands counts, in any
  word (2.12.1 writes its page pattern `uri:.+` unanchored), percent-decoded and with character
  references decoded (a Markdown link's target and a `data-ref` are) — a YAML key in another language's
  block among them (one note in manamesh-vault, which no twin has yet).
  **Landed 2026-11-14** as !1599, the fetch check GREEN in the gate's sandbox and RED there with the `uri:`
  rule taken out. Fired the same hour in the Research space: five vault notes, one per mark, turned away and a
  plain one carried, the row red once; a header written in the space crossed to the vault, the vault's edit of
  its body came back and its change to the header was turned away; all undone, the row green and both
  repositories as before ([[silverbullet-sync-fetch-mark-fence]]'s Log has the run).
- Anchors: [0080](0080-two-lane-service-shapes.md) (lane 2, the default),
  [0075](0075-store-built-images.md) (the image is a nix recipe),
  [0091](0091-silverbullet-pages-written-together.md) (the SilverBullet it serves),
  [0030](0030-obsidianai-assistant.md) (obsidianai, the other writer of a vault's `main`),
  [0013](0013-access-control-model.md) (identity and capability groups),
  [0068](0068-container-lan-default-deny.md) (what a container reaches besides the mesh),
  [0033](0033-observability-gatus-ntfy.md) (the failure signals),
  [0011](0011-backups-kopia.md) (backup, or an explicit exemption),
  [0014](0014-storage-layout.md) (state on NVMe)

## Context

Daniel wants to edit a vault in three places: in SilverBullet, in the browser and on his phone; in
Obsidian, through his own git checkout; and through obsidianai in Matrix — with the published site
showing the vault repo's `main` (*"a delay would be ok here"*). Research DE is the first
vault, the proof before every obsidianai vault gets the same.

A vault repo keeps its notes in a folder, `vault/`, beside files of its own: the assistant's
rules, the site's settings, the pipeline stub. SilverBullet manages only a space whose folder is
the root of its repository — a space nested in a larger repo has its history read and is never
committed or synced (2.11.1, `revisions/store.rs`). So SilverBullet gets a repo of its own whose
root is the vault, the **twin**, and something has to keep the two equal.

What that something stands between, read and measured for [[research-silverbullet]]'s Briefing:

- SilverBullet commits about thirty seconds after typing stops, fetches, **merges** and pushes;
  upstream calls its Git sync *"primarily a backup mechanism, it should not be considered for any
  type of collaboration"*. A clash it meets itself leaves markers in the page.
- obsidianai pulls before a run and pushes after it, and a push that loses the race for `main` is
  put on top and pushed again. A pointer whose LFS object is not on GitLab fails its next pull.
- A vault's PDFs and images are in Git LFS, routed by each repo's own `.gitattributes`.
- ntfy has dropped a webhook's delivery under a rate limit while GitLab's hook stayed green.

It is not a part of obsidianai, for three reasons: it has to keep running when obsidianai restarts
with a landing or waits on its usage gate; the assistant's agent runs as obsidianai's user and
must not reach the twin's token; and obsidianai is six job types already.

## Decision

1. **A worker of its own, in lane 2.** A pod on msa2 of two seats — the NetBird sidecar and the
   worker — whose image is built from the package set: Python's standard library and PyYAML (for
   decision 12 alone), git, git-lfs and a certificate bundle. Docker is ADR-0080's default and
   nothing here is a big advantage for a
   NixOS container. The worker runs as uid 1800 with a read-only root and no capabilities, and
   **listens on nothing**.
2. **Woken by pushes; one look an hour behind them.** Each repo of a vault gets a push webhook to
   one ntfy topic, and the worker holds that topic's stream open. The message is never read: it
   says only that something was pushed, and the pass asks the repos. It says nothing else
   either — the hook sends a fixed body (`custom_webhook_template`) in place of GitLab's push
   event, which names every commit, file and author of the push and would lie on the topic for
   hours, readable by every workload that reaches ntfy. Once an hour the worker
   looks at every vault whether or not it heard anything. A pass that look had to start, on a
   vault nothing was known to be waiting for, is counted as a push it never heard about. The look
   first asks both repos where they stand, and where a side has moved that no message announced
   it waits a minute for the message: a push made in the second before the look still has one on
   its way, and SilverBullet pushes every thirty seconds of typing. A message that comes then is
   late, not lost, unless ntfy took it more than two minutes earlier: that one was replayed after
   the stream had been down, which is the fault the count is there to show. **The wait comes
   before the look syncs, never after:** carrying the push across fires the other repo's hook,
   and since a message says nothing, that echo would excuse every push whose own hook is broken.
   A pass that failed is tried again by itself, after one minute, two, five and then every ten.
3. **A pass is git plumbing in the worker's own bare repository.** It fetches both sides and
   compares every file three ways: the source's, the twin's, and the one both last agreed on. It
   never checks a file out, so no filter runs and nobody's typing is interrupted. At most one
   commit goes to each side, pushed as a plain fast-forward — never forced, never a merge commit.
   The source is pushed first, and what the two sides then share moves into the agreed tree the
   moment that push lands; a twin push that loses a race is answered by running the pass again
   from the fetch. Renames are not detected: a rename is a delete and an add.
4. **When both sides changed a file.** Different lines are merged (`git merge-file`). Lines that
   clash become markers in the **twin's** copy, where SilverBullet shows them; the source keeps
   its own version and never receives a marker line, and the file is **held** until the twin's
   copy has none left — one opening or closing line is enough to keep it held, so a page half
   cleaned up is not resolved. The clean copy then answers the source's version the markers
   showed. A held page deleted or moved away in the twin is a delete against an edit, and the
   source's version goes back. A file that cannot be merged by lines — a PDF, an image, any LFS
   pointer, a text past the 32 MiB the worker reads — keeps the twin's version under its name
   and gets the source's beside it as `<name>.conflicted-<8 hex>.<ext>`, on both sides:
   SilverBullet's own naming for the same thing. An edit beats a delete.
5. **A file that cannot cross is turned away alone, and named.** The rest of the pass goes on. The
   cases: a twin page with a conflict-marker line the worker did not write; an LFS pointer whose
   object the other side cannot give, or will not take; a file one side routes through Git LFS
   and the other stores itself, either way round; a file on one side where the other has a
   folder; anything that is not a plain file — a link, a repository inside the repository; a
   source file under a name the twin keeps for itself (`Library`, `CONFIG.md`,
   `.gitattributes`). Files decided together are turned away together: a clash's conflicted
   copy that cannot cross takes the clash with it, so the twin's version never replaces a
   source's that has nowhere to go. A case the worker has no rule for is a refusal, never a
   guess. The pass as a whole is refused when a side's branch was rewritten or is gone, and when
   it would leave either side with no file at all.
   *Amended 2026-10-11 — one case more: a file bound for the twin that carries code the twin's
   own files do not already hold, byte for byte.* SilverBullet runs a `space-lua` block, an
   inline `${…}`, a `space-style` block and a file named `*.plug.js` in the browser of whoever
   opens the space, and the source is written by obsidianai's agent, by Obsidian and by anyone
   who pushes it: such code reaches a twin from SilverBullet alone. It is asked of everything a
   pass would write to the twin, the tree page included, and of nothing bound for the source —
   so code written in the space travels to the source and stays the twin's own, and the
   source's side may edit around it and may not add to it or change it. What counts is read
   from a file's name and bytes, and errs to refusing
   (`app/silverbullet-sync/README.md`, "Code from the vault").
   *Amended 2026-11-14 — and a file bound for the twin that carries a fetch mark the twin's own
   pages do not already hold, byte for byte:* a `share` header, a `meta/library` or
   `meta/repository` tag, a `meta/template/…` tag with a `command` or a `key`, a `uri:` link —
   each makes SilverBullet fetch an address on a member's action and write or run what comes
   back. It is asked the same way, of the same files; a page's whole frontmatter is one mark when
   it holds such a key, so the source's side may edit a page's body under a header the twin holds
   and may not change the header.
6. **An LFS object crosses before the commit that names it.** The worker fetches the object from
   the side that has it and uploads it to the other before it pushes; each side's own
   `.gitattributes` decides what must be a pointer there, and neither file crosses.
7. **Its GitLab identity is a declared account.** `silverbullet-sync` in
   `hosts/msa2/gitlab-users.nix`, a bot nobody signs in as, Maintainer on each repo it syncs —
   a vault's `main` is protected and takes a push from nothing less — and Reporter on the
   monorepo mirror `manamesh/manamesh`, because a vault repo's pipeline includes its jobs from
   there and GitLab resolves an include as the user who pushed: without it no commit of the
   worker's is ever published. The repos come from the worker's own list of vaults
   (`app/silverbullet-sync/vaults.nix`), which the hooks are asserted from too. Its one
   credential is a personal access token with `write_repository` alone and no expiry, a DB-side
   object like every token on that instance: minted once, recorded in `app/gitlab/README.md`, its
   value in the pod's sops file. git gets it from a credential helper that answers from the
   worker's environment, for `gitlab.manamesh.org` only, so no URL, command line or file carries it.
8. **Its mesh identity reaches two doors.** The group `scar_silverbullet_sync`, no policy's
   destination. The peer joins `srv_acc_gitlab` and `srv_acc_ntfy` — both on `:443` — by a
   declared append once it has enrolled, since both groups are peers-managed. The pod finds the
   two names through the mesh zone, its own group in the zone's list as the CI runner's is, where
   kestra's pod pins the addresses — the agent's choice when it was built, confirmed by Daniel on
   2026-10-05. "Reaches GitLab and ntfy and nothing else" is built as the mesh's two doors plus
   what every pod has: the internet through docker's egress, which the sidecar needs, with the
   LAN, the other workloads and msa2's own ports closed by ADR-0068's fence. A fence that kept
   one seat off the internet would be the estate's first; whether this seat gets one is an
   investigation Daniel asked for on 2026-10-05 ([[sync-worker-internet-fence]]), and the seat
   stays as built until it answers. *(Amended 2026-10-05: it answered the same day, and the
   answer is his — the seat is to be kept off the internet; see the header. Not built yet.)*
   *(Amended 2026-10-05, built — the header's last amendment. This decision now reads: the
   worker's seat reaches GitLab and ntfy on the mesh and nothing else. The pod's namespace
   holds a chain of rules for what uid 1800 sends — accepted to the mesh's address space out of
   the pod's mesh interface, and as the marked UDP packets the tunnel makes of those, refused
   everywhere else, loopback and IPv6 included — installed by
   a seat that runs once before the worker and reads them back. The sidecar, as root, keeps the
   internet it needs. The worker has no resolver: the pod's own is the agent's and answers
   public names, so the two hosts' mesh addresses are pinned in the pod and the image looks
   names up in that file alone, which replaces "through the mesh zone" above for this pod. The
   seat runs only when the pod is brought up, and docker makes the namespace anew when the
   sidecar restarts alone; against that the worker asks a public address before every pass and
   syncs nothing while one answers, and msa2 reads the rules where the worker is. It is the
   estate's first pod with rules of its own in its namespace, and this pod's alone.)*
   The two doors stay two: the worker has no account, no token
   and no route at SilverBullet (amended 2026-10-05). A space hears of the worker's pushes through
   msa2, which watches the file the worker appends its record of a pass to and never reads it
   (ADR-0091 decision 10).
9. **Its commits are the bot's and say whose work they carry.** One commit a side per pass,
   `sync: N files from <the other side>`, listing the other side's commits by their own authors
   and subjects, the files, and a `Synced-from:` trailer with the commit it was read at. A tree
   page drawn in the pass (decision 12) came from neither side: the subject ends `; <page>
   redrawn`, and a commit of the page alone is `tree: <page> redrawn`.
10. **Its memory is one ref, and may be lost.** `refs/sync/state` in the worker's repository: a
    commit whose tree is the agreed tree and whose message lists the held files. Without it every
    difference reads as both sides having changed, so losing it costs a repeated conflict or a
    deleted file coming back — never an edit. The state is therefore not backed up: an explicit
    exemption (ADR-0011), recorded in the service's README.
11. **What turns red.** docker's health mark on the worker — its own check, which reads the stamp
    the loop writes and fails when the loop has not moved for twenty minutes — turns `hosts_msa2`
    red, as does a crash loop. For everything a person should look at, the worker writes
    `status.json` and a record of every pass under its state folder, and msa2 pushes the Gatus
    row `services_silverbullet-sync` from the first every five minutes. It is red on a file
    turned away, a pass refused, passes failing for more than twenty minutes — longer than
    msa2's GitLab is away at a press, which is why a failed pass has to be tried again before its
    verdict means anything — a push never heard about, for two hours after it was found, a loop
    that stopped stamping, a tree page that could not be drawn (decision 12), a wait for the
    pod's own interface that has lasted more than twenty minutes (amended 2026-10-05,
    `no-interface-Nm`), a public address that answers the worker's seat (amended 2026-10-05,
    `fence-open`, at once), the fence's rules read by msa2 in the worker's namespace and found
    not hooked, different or unreadable (the same amendment), and a status that cannot be read.
    A held file is not a fault. The row
    names a vault and a count and never a file: its text travels on to ntfy and by mail. **The
    verdict is the worker's own command**, in the package the image carries and run by msa2's
    reporter from the store, where the estate's other pushed rows keep a checker beside their
    reporter: those read another program's files, and here the file's writer and its reader are
    one package with one suite.

12. **The worker draws a vault's construction tree, in the same pass, and nobody else commits
    it.** A vault's entry in the list may name a tree page: a note generated whole from the
    vault's other notes (obsidianai's `worker/vault/tree.py`). Until this decision obsidianai drew
    and committed it inside its own runs, so a case changed from SilverBullet or Obsidian left the
    page — and the site — stale until the next message in the room. Now the page is drawn in the
    pass that syncs, from what the source will hold when the pass is done, and the same page goes
    to both sides in the pass's one commit each. It is the worker's own file: never merged, never
    held, and whatever either side wrote on it is replaced. Where the sides differ — a note held
    with a clash in the twin — the page shows the source's version, because `main` is what the
    site shows. obsidianai keeps drawing the page into its clone before a run, so its agent reads
    a current one even when this worker is behind, and never commits it: two committers of one
    generated file would clash on it whenever a run's push is put on top of the other's, with no
    note changed. **The drawing is one file that both programs run.** It stays in obsidianai's
    folder and this worker's package copies it at build — a departure from "an app's folder holds
    what it ships", taken so that the two cannot draw different pages; the copies ADR-0079 keeps
    in step by hand were the alternative. The file reads the vault through what its caller hands
    it and imports nothing of either program, which the package's build asserts. A drawing that
    fails costs the pass only the page: the rest syncs, both sides keep the page they have, and
    the row is red until a pass draws it.

## Consequences

- Every commit the worker makes on a vault's `main` that touches `vault/` is a publish, on the
  pipeline runner's one slot, and SilverBullet commits as often as every thirty seconds of typing.
  How that reads on the runner is watched when the first space is live ([[silverbullet-twin-writes]]).
- A change to a fork or a case made in Obsidian or by obsidianai starts two publishes: the
  writer's own push, and seconds later the worker's commit of the redrawn page. Measured on
  2026-10-04, the worker's commit came 1.7 s after the push and GitLab cancelled the first
  pipeline for the second; a first publish that has got further by then runs to its end as
  well. A change made in SilverBullet starts one — the worker's commit carries the note and
  the page.
- A change to the drawing lands in both programs with one merge, and restarts both.
- A note that really holds a line beginning `<<<<<<< ` or `>>>>>>> ` — one that explains git, say —
  never flows from the twin to the source: it is turned away by name until the line is gone. The
  source may hold such a note, send it to the twin and go on editing it.
- While a file is held, the source's later edits to it do not reach the twin; the twin's page
  keeps showing the clash as it was, and the resolution is merged with those edits when it comes.
- A file renamed on one side and edited on the other ends up as both: the edit under the old
  name, the unedited text under the new one. Nothing is lost, and the duplicate is the sign.
- A Maintainer token for a repo can push anything to its `main`. It carries no API scope, and the
  account holds it for the repos declared and no others — narrower than the `campaigns` group
  tokens obsidianai and the recording pipeline write with. The same token can read the monorepo
  mirror, the code the estate already deploys, and cannot push it.
- A twin lives in the `campaigns` group beside its vault repo, so that group's access tokens
  reach it as they reach the vault repo — obsidianai's among them. Nothing is in their reach
  through the twin that is not through the vault repo itself. *(Amended 2026-10-11: one thing
  is. A push made straight to the twin reaches the space through SilverBullet's own sync and
  never passes this worker, so nothing the worker turns away is turned away there — a link
  ([[silverbullet-file-api-write-fence]]) and, since this day, code. Three ways were put to
  Daniel ([[silverbullet-twin-direct-push-guards]]) and he took the first: the twins move to a
  group of their own, where those tokens are no members — "A as recommended",
  [[silverbullet-twins-own-group]]. Until it has landed the worker's refusals hold for what the
  worker carries.)* *(Amended 2026-10-13: it has. A twin lives in the group `silverbullet-twins`,
  which `hosts/msa2/gitlab-users.nix` declares and whose one member is Daniel; the two SilverBullet
  accounts are each twin's own members, and the build fails on a twin of the vault list that lives
  anywhere else. Measured from obsidianai's seat with the token its worker holds: before the move
  GitLab opened the twin's push door to it, and a project moved into the group refused it at its
  old address and its new one.)*
- A member of `srv_acc_ntfy` can publish any topic, alerts included — the consequence Daniel
  accepted on 2026-08-09 for every member of that group (`netbird/groups.tf`).
- The worker's repository keeps every LFS object of both sides it has carried; it grows with the
  vault's attachments and is never pruned by this ADR.
- A twin has to be made with a `.gitattributes` that routes what its source's does. Until it has
  one, every pointer bound for it is turned away — loudly, and nothing else is held up.
- For the first minutes after every start of the pod the worker syncs nothing: its first pass
  begins over msa2's own mesh identity and its connection is answered by nobody once the pod's
  interface arrives ([[container-mesh-as-host]]). git gives such a connection up after a minute
  and the retry carries the pass; before git was told to, that took six and a half minutes.
  Pushes made meanwhile are announced again when the stream opens. The cure is the container
  fence's; the worker only stops waiting sooner. *(Amended 2026-10-05: the fence has that cure
  since ADR-0068 amendment #4 — a container's request for a mesh address is dropped unless it
  leaves by the container's own mesh interface, so the worker's first pass no longer begins as
  msa2. It begins as nothing: the connection is never made, and the retry carries the pass.
  `app/silverbullet-sync/README.md`, "Reach", has what a start costs now.)* *(Amended
  2026-10-05, the same day: the worker no longer makes that request. It waits for a route of its
  pod's own before its first pass — the header's amendment — so what a start costs is the time
  the interface and its peers take.)*
- The two hosts the worker asks are pinned by address in the pod (amended 2026-10-05). When
  GitLab's or ntfy's peer is enrolled anew its mesh address changes, the worker's passes fail,
  and the row says so after twenty minutes; the pin in `compose.yaml` is the cure. The gate
  holds that every host the settings name is pinned, and to an address in the mesh's space.
- A fenced pod is cured as a whole. Its fence is installed when the pod is brought up; a
  sidecar restarted alone leaves the worker without an interface, and a worker restarted alone
  after that is in a namespace without rules, where it refuses to sync and the row is red.
  `systemctl restart manamesh-pod-silverbullet-sync` puts both right (amended 2026-10-05).
- What the fence does not close (amended 2026-10-05): the worker writes both repos of every
  vault, and reaches ntfy, where every peer that reaches ntfy reads a topic. It takes away the
  way out of the mesh, not what the worker may do inside it.
- The worker's record of a pass has a second reader that reads nothing: msa2's path unit starts a
  look at the SilverBullet space the moment `records/<vault>.jsonl` is closed after a write. So a
  line has to be appended for every pass that pushed a twin — which the loop does for every pass
  that did or found anything. A change that stopped writing it would leave a push waiting for
  msa2's next five-minute look, and nothing else.
- The vaults are one list, `app/silverbullet-sync/vaults.nix`, read by the worker's settings and
  by the accounts unit; Research DE is its first entry, since 2026-10-04. With no entry the
  worker holds its stream and syncs nothing.
- A tree page has two names that must agree: the vault's entry in that list, and obsidianai's
  profile, which draws the page for its runs. The worker's suite reads both files as they ship
  and fails on a page obsidianai draws that no vault names, and on two names that differ.
  Research DE's is `construction-tree.md`, since 2026-10-04.
- **A space-lua block from the vault runs in a member's browser** (measured 2026-10-06,
  [[silverbullet-space-lua-from-vault]]). The worker carries vault content into the twin as-is, and
  SilverBullet runs every `space-lua` block (fenced and inline `${…}`) in the browser of whoever opens
  the space — so a block authored on the vault side, by obsidianai's agent or anyone who pushes the
  vault, runs in a member's browser. The file-API fence (ADR-0091, [[silverbullet-file-api-write-fence]])
  keeps that from reaching the server seat, but it is still code in a member's browser. Daniel's call
  (2026-10-06): no guard now — Research is single-member and its vault is his own — and a worker guard
  that turns away a vault-side `space-lua` block is [[silverbullet-sync-space-lua-fence]], a precondition
  of widening ([[silverbullet-twins-every-vault]]); it would amend decision 5. *(Amended
  2026-10-11: built — decision 5 as amended, for four kinds of code and not the two this entry
  names. What it leaves open is in `app/silverbullet-sync/README.md`, "Code from the vault":
  a push straight to the twin, an `.html` file, a note that calls itself a library, and a way of
  running code that a later release adds.)* *(Amended 2026-11-14: the note that calls itself a
  library is closed with its three kin — decision 5 as amended that day; what stays open is a mark
  or a way of running code that a later release adds, and the push straight to the twin, which the
  twins' own group answers.)*
