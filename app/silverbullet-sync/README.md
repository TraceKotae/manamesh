---
consumes: [gitlab, ntfy]
adr: [0092]
---

# app/silverbullet-sync — keeps a vault repo and its SilverBullet twin equal (no door)

A vault's notes live in a folder of its repository, `vault/`, and SilverBullet can only manage a
repository whose root is the notes. So a vault edited in SilverBullet has a second repository, its
**twin**, and **silverbullet-sync** is the worker that keeps the two equal: what is written on one
side reaches the other within seconds of the push, a PDF included. It never touches a file anyone
is typing in — it works on git's objects in a repository of its own — and when both sides changed
the same lines it shows the clash in the SilverBullet page and leaves the vault repo as it was
([ADR-0092](../../docs/adr/0092-silverbullet-sync-vault-and-twin.md)).

**It runs on msa2 and syncs one vault, Research DE:** `campaigns/research-de`'s `vault/` and
its twin `silverbullet-twins/research-de-sb` — in a group of its own since 2026-10-13: a twin beside
its vault could be pushed by that group's access tokens, past everything this worker turns away. Since
2026-10-05 the SilverBullet space *Research DE* is a clone of that twin
(`app/silverbullet/README.md`, "The spaces"), so the twin has two writers: this worker, and
SilverBullet's own Git sync, which pushes as the account `silverbullet` ([[research-silverbullet]]).

## What a pass does

A push to a vault's repo or to its twin wakes a pass, and once an hour the worker looks whether or
not it heard anything. A pass that failed — GitLab away, a push refused — is tried again by itself:
a minute later, then after two, five, and every ten. A pass fetches both sides and compares every
file three ways — the vault repo's, the twin's, and the one both last agreed on:

- a file changed on one side goes to the other;
- changed on both, its **lines are merged**;
- lines that clash become **markers in the twin's page**, where SilverBullet shows them. The vault
  repo keeps its own version until the page is saved clean, and the file is *held* until then;
- a file that cannot be merged by lines — a PDF, an image — keeps the twin's version under its
  name and gets the vault repo's beside it, as `<name>.conflicted-<8 hex>.<ext>`, on both sides;
- an edit beats a delete.

Each side gets at most one commit a pass, by `silverbullet-sync`, that names the commits it
carries and their authors. The twin's own names — `Library`, `CONFIG.md`, `.gitattributes` — never
reach the vault repo, and nothing beside `vault/` ever reaches the twin.

## The tree page

A vault may keep a **construction tree**: a note drawn whole from the vault's other notes — its
forks and cases — that nobody writes by hand (`app/obsidianai/README.md`, "The construction tree",
has what it shows). For a vault whose entry in `vaults.nix` names that note (`tree`), the worker
draws it in the same pass as the sync, so the page follows every change to the vault's `main`,
whoever made it and on whichever side. **Research DE names `construction-tree.md`**, since
2026-10-04 ([[research-tree-follows-main]]).

- It is drawn from what the vault repo will hold when the pass is done, and the **same page** goes
  to both sides in the pass's one commit each. A note held with a clash in the twin is therefore
  drawn as the vault repo has it.
- The page is the worker's own: it is never merged and never held, and whatever either side wrote
  on it — or a side deleting it — is answered by the drawing.
- A commit that carries files and the page is `sync: N files from <the other side>; <page>
  redrawn`; a commit of the page alone is `tree: <page> redrawn`.
- A pass that has drawn the page leaves the next one nothing to do: each push of the worker's
  wakes one more pass through the other repo's hook, and that pass draws the same bytes.
- **obsidianai draws the same page for its runs and never commits it.** The drawing is one file,
  `app/obsidianai/src/worker/vault/tree.py`, and this worker's package carries that very file
  (`app.nix`) — so the two cannot draw different pages. It needs PyYAML, the one package in the
  image beside Python's standard library. The page's name is written twice, in `vaults.nix` and
  in obsidianai's profile (`construction_tree`), and the gate fails when the two differ or when
  obsidianai draws a page no vault here names.
- A drawing that fails costs the pass only the page: both sides keep the one they have, the rest
  syncs, and the row turns red (`<vault>:tree-not-drawn`, below). A page that cannot be written
  to a side — a folder of its name is there — is turned away by name like any file.

## What it turns away

A file that cannot cross is turned away **alone** — the rest of the pass goes on — and the pass's
record names it and why:

- a twin page with a conflict-marker line the worker did not write — one line that opens or closes
  a conflict is enough, so a page half cleaned up is still turned away;
- an LFS pointer whose file the other side cannot give, or will not take;
- a file one side sends through Git LFS and the other stores itself;
- a file on one side where the other has a folder of that name;
- anything that is not a plain file: a link, a repository inside the repository;
- a vault file under a name the twin keeps for itself;
- a file bound for the twin that carries code the twin does not hold, or a mark that makes SilverBullet
  fetch an address ("Code from the vault").

When a PDF changed on both sides and the copy that would keep the vault repo's version cannot
cross, the PDF itself is turned away with it: the twin's version never replaces one that has
nowhere to go.

A whole pass is refused, and nothing pushed, when a side's branch was rewritten or is gone, or when
the pass would leave either side with no file at all.

## Code from the vault

SilverBullet runs code it finds in a space's files, in the browser of whoever opens the space, with
nobody asking it to. A vault's repo is written by obsidianai's agent, by Obsidian and by anyone who
pushes it, and this worker carries its files into the twin a space is a clone of. So **code reaches a
twin from SilverBullet alone**: a file the worker would write to the twin is turned away, like any
file that cannot cross, when it carries code the twin's own files do not already hold, byte for byte
(ADR-0092 decision 5, amended 2026-10-11; [[silverbullet-sync-space-lua-fence]]). Four things count:

| in the file | SilverBullet runs it | read at 2.12.0's source |
|---|---|---|
| a fenced block whose first line names exactly `space-lua` | when the client loads | `plugs/index/space_lua.ts` |
| an inline `${…}` | when its page is opened | `client/markdown_parser/parser.ts`, `LuaDirective` |
| a fenced block that names exactly `space-style` — CSS, put into the client's page | when the client loads | `plugs/index/space_style.ts` |
| a name ending in `.plug.js`, in any folder | when the client loads, as a worker | `client/space.ts`, `listPlugs` |

- **What still crosses.** A block or an expression written in SilverBullet goes to the vault's repo
  like any text, and is the twin's own from then on: the vault's edit of the prose around it comes
  back, a block moved to another page comes back, a plug under another name comes back. What the
  vault's side cannot do is bring code the twin does not hold, or change a byte of code it does.
  Nothing is asked of what goes to the vault's repo.
- **What a refusal looks like.** `<vault>:turned-away-N` on the row, and the pass's record names the
  file and the kind — *it carries a `space-lua` block the twin does not hold, and code reaches the
  twin only from SilverBullet*. Each side keeps its own version of that file, so an edit made to the
  same page in SilverBullet waits with it; the rest of the pass goes on. It ends when the code is
  gone from the vault's copy, or when the same code has been written in the space: then the twin
  holds it. A vault's tree page is asked like any file — it is drawn from the vault's notes, and a
  fork's question is the vault's words.
- **A vault that already holds such a note** — one about SilverBullet, with its blocks written out —
  has it turned away at its first pass and for as long as it stands. A path a twin is not to get is
  `source_only` in the vault's entry.
- **It errs to one side.** The worker does not parse Markdown; it finds code by its spelling in the
  bytes (`src/sbsync/content.py`, whose header says why). So it also turns away what SilverBullet
  leaves alone: a block inside an HTML comment or behind four blanks, `space-lua` with words after it,
  a `${…}` inside a code span or in another language's block — a shell line with `${HOME}`. The cure
  is the same as for code.
- **A carriage return is read both ways.** SilverBullet's index deletes every one before it parses,
  so `spa␍ce-lua` is the word again and its block runs; its editor takes one for a line break. A
  page is read both ways here, and an expression the vault spells with one is not the expression
  the twin holds.
- **What it is held to.** `checks.silverbullet-code` fills a space with one file per spelling and
  opens them in the client the image ships; a file that ran there and that this worker would have
  carried fails the gate (`app/silverbullet/tools/code-check.py`), at the press that moves
  SilverBullet. The suite's `test_code.py` holds the passes themselves.
- **Fired on msa2 on 2026-10-12**, in the Research space, with a scratch page that is gone again. A
  page with a `space-lua` block and a `${…}`, written in the space, was in the twin and in the vault's
  repo 40 s later — SilverBullet waits 30 s before it commits. The vault's edit of the prose beside
  the block was back in the twin 3 s after its push, and in the space's folder. The vault's change to
  the block, and a note with a block written on the vault's side, were both turned away in the words
  above, the twin unchanged; the row said `research-de:turned-away-2` at the reporter's next tick,
  four and a half minutes after the pass. With both undone the worker's own word was empty five
  seconds later and the row green at the tick after ([[silverbullet-sync-space-lua-fence]]'s Log).

**Fetch marks.** A note can arm a member's client without carrying code: something in it names an
address, and on a member's action SilverBullet fetches it through the pod and writes or runs what comes
back. The worker asks these as it asks code (ADR-0092 decision 5, amended 2026-11-14;
[[silverbullet-sync-fetch-mark-fence]]): a page bound for the twin crosses only when every such mark in it
is one the twin's own pages already hold, byte for byte. Measured on 2.12.1 in the gate's rig:

| in the note | what the client does with it, on which act of a member's |
|---|---|
| a `share` header — `share.uri`, dotted or nested, in the header, in a comment that opens with one, or as a `[share: {…}]` attribute | *Share: Page* (Ctrl-P) pulls the address over the page when it says `mode: pull`; a GitHub address (`github:…`) is fetched from GitHub |
| a `meta/library` tag — in the header, or on a line of tags in the body — with a `share.uri` and `mode: pull` | *Library: Update All* fetches the address, and installs what it names |
| a `meta/repository` tag with a `share.uri` and `mode: pull` | *Library: Update All Repositories* fetches it: its offers fill the Library Manager |
| a `meta/template/page` tag with a `command` — in the header or as a `[command: …]` attribute in the body | the client takes the command on, and a `key` with it; run, the template writes a page |
| a `uri:` reference — a wiki link, a Markdown link with no scheme (`/uri:…`, percent-encoded too), a link in a header or an attribute, an element's `data-ref` | a click opens the page it names, fetched through the server: `github:` and `ghr:` from GitHub; a single-slash `https:/` is asked for too, and the pod's front turns it away, its host being no plain name |

- **What a mark is.** Three stretches the client reads as YAML — the header, an HTML comment whose body
  opens with a `---` line (the client parses it as a header of its own and merges it into the page's
  attributes), a fenced data block — are each one mark, whole, when any word in them could be one of
  those keys or tags once YAML has read it; a backslash counts, since YAML spells words with escapes. Any
  other line that names one of the tags, or opens a `[share…` attribute, is a mark; so is, on a page with
  a template tag, every line that names a command or a key. And every line in which `uri:` stands — in
  any word, read as written, percent-decoded and with its character references decoded — is a mark,
  whole. So on a page armed in the space — *Share: Page* writes a header — the vault's side may edit the
  body and not the header.
- **What a refusal looks like.** As for code, `<vault>:turned-away-N` on the row, and its own words: *it
  carries a `share` header the twin does not hold, and a mark that makes SilverBullet fetch reaches the
  twin only from SilverBullet*.
- **It errs to one side,** as the code reader does: `share` in a header's title, a `uri:` key in another
  language's block, a template tag beside a `keywords:` line, `uri:https://…` — which 2.12.1 does not
  fetch — are turned away too. Read on 2026-11-14 across the six vaults' 528 notes, it would turn away
  one, none of them Research's: an example of a Kestra flow in manamesh-vault, whose YAML has a `uri:` key.
- **What it is held to.** `checks.silverbullet-fetch` fills a space with one note per spelling and does
  what a member would in the client the image ships — the two Library commands, *Share: Page*'s own
  function on each shared note, the page each link names opened, a look at the commands; a note that
  fetched or gave a command and
  that this worker would have carried fails the gate (`app/silverbullet/tools/fetch-check.py`). The
  suite's `test_fetch.py` holds the passes themselves.
- **Fired on msa2 on 2026-11-14**, in the Research space, with scratch notes that are gone again. Five notes
  pushed to the vault's repo, one per mark, were turned away four seconds later and a plain one beside
  them crossed; the row said `research-de:turned-away-5` at the reporter's next tick. A page with a share
  header written in the space reached the vault's repo with SilverBullet's commit; the vault's edit of its
  body was back in the twin three seconds later, and its change to the header was turned away. With the
  notes deleted on the vault's side the worker's word was empty three seconds later, the row green at the
  next tick, and both repositories held what they held before ([[silverbullet-sync-fetch-mark-fence]]'s
  Log).

**What it does not close:**

- a way of running code, or a mark that makes the client fetch, that neither the read nor the checks
  know — a syntax, a header or a command a later release adds;
- a push made straight to the twin, which never passes this worker: since the twins moved to a group of
  their own, only the two SilverBullet accounts and Daniel can make one ([[silverbullet-twins-own-group]]);
- text a member wrote where SilverBullet does not run it — an expression in a code span, a block in
  a comment — is the twin's own too, and a change beside it from the vault's side, the backticks
  taken away, would make it run;
- an `.html` file, which SilverBullet hands out as a web page under the space's own name when its
  address is opened — the pod's front door's to hold, not this worker's: since 2026-10-12 it sends such
  a file with a policy that shows the page and runs nothing (`app/silverbullet/README.md`, "What a
  member of a synced space reaches"; [[silverbullet-html-file-runs-as-page]]);
- what a library a member installed does with a note's text: Mermaid draws the vault's diagrams.

## Shape

One pod, three seats in one network namespace: the NetBird sidecar (peer `silverbullet-sync`), the
**worker**, as uid 1800 with a read-only root and no capabilities, and **`fence`**, which runs once
before the worker and installs the rules that keep the worker's seat on the mesh ("The fence").
Nothing listens. The image is built from the package set — Python with PyYAML, git, git-lfs, a
certificate bundle (`image.nix`, `app.nix`).

- **The worker's seat has no resolver.** GitLab's and ntfy's mesh addresses are pinned in the pod
  (`extra_hosts` on the sidecar in `compose.yaml` — every seat shares the sidecar's hosts file),
  and the image looks a name up in that file and nowhere else (`nsswitch.conf`, `hosts: files`,
  in `image.nix`). "The fence" says why, and what to do when a pin goes stale.

- **State** is `/var/lib/silverbullet-sync` on msa2's NVMe, `/data` in the seat: one bare
  repository per vault (`vaults/<name>.git`), `status.json`, and `records/<name>.jsonl`.
- **The settings** are `config.nix`, rendered to one JSON file the seat mounts read-only. The
  worker refuses the whole file on a key it does not know.
- **The list of vaults** is `vaults.nix`: each vault's two repos, named by their path on GitLab,
  and its tree page if it has one; nothing else spells them. Two files read it — `config.nix`,
  for the addresses the worker
  fetches and pushes, and `hosts/msa2/gitlab-users.nix`, for the account's access and the push
  hooks — so one entry gives a vault all three. Its header says what has to exist before a vault
  is added: the twin repo, with its `.gitattributes`.
- **The token** of its GitLab account is the seat's one secret, in its environment. git asks a
  credential helper that answers from there, for `gitlab.manamesh.org` only: no URL, command
  line or file under `/data` carries it.
- **The worker is not the seat's first process**: docker's own init is (`init: true` in
  `compose.yaml`). git and git-lfs start helpers and do not always wait for them, a helper that
  outlives its parent is handed to the seat's first process, and the worker collects none.
  Without the init they piled up as defunct processes — 149 in the 18.5 hours after one start,
  measured 2026-10-05 — against the seat's limit of 256 processes, after which git cannot be
  started at all. To read it on msa2: `docker top silverbullet-sync-worker -eo pid,stat,comm`
  lists the seat's processes — the init, the worker, and whatever git is running this second;
  a `Z` in the second column is a defunct one, and none should outlive a pass. (Run there as
  written, 2026-10-05; without `pid` docker refuses the list.) Read on 2026-10-06, nine and a
  half hours after a start and after passes that had carried notes and PDFs both ways: the init
  and the worker, none defunct, and the seat had never held more than 22 processes at once —
  `pids.peak` beside `pids.current` and `pids.max`, in
  `/sys/fs/cgroup/system.slice/docker-<the container's id>.scope/`.

## Reach

- **On the mesh** its peer holds two capabilities, `srv_acc_gitlab` and `srv_acc_ntfy`, and no other:
  GitLab and ntfy, each on `:443`, both through the relay (containers on one box never talk
  directly, ADR-0068). Its group, `scar_silverbullet_sync`, is no policy's destination, so
  nothing reaches the pod; the only listeners in it are the sidecar's own.
- **In GitLab** its account is Maintainer on both repos of every vault in `vaults.nix` — a vault's
  `main` takes a push from nothing less — and Reporter on the monorepo mirror
  `manamesh/manamesh`. The second is what gets its commits published: a vault repo's pipeline
  includes its jobs from that project, and GitLab reads an include as whoever pushed, so without
  it an edit that came from a twin would never reach the site. A repo it is not a member of
  answers "could not be found", and its token has no API scope.
- **What wakes it** is a push hook on each of those repos, asserted from the same list by
  `hosts/msa2/gitlab-users.nix`. The hook sends a fixed body, `{"poke":"push"}`, in place of
  GitLab's own message: that one carries the whole push — commit texts, file names, authors'
  addresses — and a topic on ntfy can be read for hours by every workload that reaches ntfy.
- **Of SilverBullet it reaches nothing**: no account, no token, no mesh route to its pod. The space
  that is a clone of a twin hears of this worker's pushes through msa2, which starts a look at the
  space the moment the worker has appended a pass to `records/<vault>.jsonl` — and never reads that
  file (`app/silverbullet/README.md`, "The spaces"; ADR-0091 decision 10).
- **Beside the mesh the worker reaches nothing** — not the internet, not loopback, not a
  resolver. The pod as a whole has what every pod has: the internet through docker's egress,
  which the sidecar needs, with the LAN, the other workloads on msa2 and msa2's own ports closed
  by the container fence (ADR-0068). The worker's seat is kept out of that by rules of the
  pod's own, keyed on its uid ("The fence", below).
- **After a start the worker asks nothing until its pod has an interface of its own.** It starts
  in the same second as the sidecar that makes the pod's mesh interface. Before its first pass it
  asks the kernel, for GitLab and for ntfy, which address a request to that host would be sent
  from — a route lookup that sends nothing — and waits as long as the answer is the address of
  the pod's default route, its bridge address. Once both hosts have a source of the pod's own it
  asks each to accept one connection, and then makes its first pass (`src/sbsync/route.py`;
  the switch is `wait_for_interface` in `config.nix`, and the suite fails when the pod's settings
  lose it). `status.json` has the wait as `route`.
  - A host with a route of its own that does not accept — GitLab away at a press, ntfy down —
    holds the first pass for half a minute and no longer: the passes and the stream have their
    own retries, and the hourly look syncs without the stream.
  - No route of its own — a name that does not resolve, no route at all, the default route's —
    is waited for as long as it takes, because a request made then leaves the way msa2 drops it.
    After twenty minutes the row says `no-interface-Nm` ("Failure signals").
  - A worker restarted alone into a namespace that already has the interface waits for nothing:
    measured 2026-10-05, 18:38:04Z, before this was built, its first pass went through in the
    second after its start.
  - **The wait that does not end**, fired on msa2 that evening: the pod's agent taken down and
    the worker restarted alone at 22:22Z. It asked nothing for 21 minutes — no request of its
    street in msa2's log — the row was red with `no-interface-21m` from 22:43:29Z, and two seconds
    after the agent was back the worker went on by itself.
  - **What a start costs now**, measured on msa2 the evening it landed, 2026-10-05, on three
    starts of the pod (the worker's own at 22:18:44Z, 22:20:27Z and 22:20:35Z): 1.1 seconds of
    waiting each time — first `default-route`, then `no-answer` while the agent had its
    interface and not yet its peers — and the first pass through two to three seconds after the
    worker had started. No request for GitLab's or ntfy's address was in msa2's log of dropped
    requests. What that log still shows at a start is three tries for `100.100.100.200:80` from
    the pod's bridge address. The streets of other pods show the same address there when their
    sidecars start, and the worker's code names no such host, so it is read as the NetBird
    agent's own — read, not measured.
  *What a start cost before, and why.* Until the sidecar has made the interface, a request for a
  mesh address leaves from the pod's bridge address, by the pod's default route. Since 2026-10-05
  msa2 drops it there (the container fence's fourth chain, ADR-0068 amendment #4), so the first
  pass's connection was never made and the retry, a minute after the pass had failed, carried
  it. How long the failing took was a race, measured on the three starts under that chain, each
  with the request to GitLab in msa2's kernel log as dropped in the seat's first second
  (`manamesh-mesh-deny: … SRC=172.16.16.2 DST=100.94.197.53 DPT=443`):
  - 15:53:58Z — the request's second try, a second later, met the pod's new route before the
    agent had a session for it and failed at once (`Failed to connect … after 1006 ms`); the
    retry went through at 15:55:31Z: **93 seconds**.
  - 16:21:01Z and 18:38:35Z — the agent was quicker, the second try and every one after it went
    out of the pod's interface with the bridge address on it, and the far side dropped them
    unanswered until the kernel gave up (`Failed to connect … after 134919 ms`, `… after 133838
    ms`); the retries went through at 16:24:47Z and 18:42:21Z: **3 minutes 46 seconds**, twice.
  Nothing was lost in any of them — every push made meanwhile is announced again when the
  stream opens — and the row stayed green.
  *Before the fence had that chain*, msa2 forwarded those first requests and they arrived as
  msa2, with msa2's grants. When the pod's interface took the route, the connection the first
  pass was using stayed open and was answered by nobody. git gives a connection up that has
  carried nothing for a minute (`http.lowSpeedTime`, set in `src/sbsync/git.py`); before it was
  told to, it waited out the worker's five-minute bound: measured twice on 2026-10-04, six and
  a half minutes from start to the first pass that went through (15:27:35Z → 15:34:15Z,
  16:38:22Z → 16:44:54Z). A third start that day was refused at once — 17:50:22Z, `Failed to
  connect … after 1 ms` — and the retry alone carried it, syncing again 61 s later.

## The fence

The worker's seat reaches the mesh and nothing else (Daniel, 2026-10-05; ADR-0092 decision 8). It
holds the token that writes both repos of a vault, and it reads what Obsidian, SilverBullet and
obsidianai's agent wrote. A worker that was taken over is to have no way out of the mesh — for
the notes, the PDFs or the token — and no way to fetch anything from outside it.

**What keeps it so** is a chain of firewall rules in the pod's own network namespace,
`WORKER-FENCE`, hung first in that namespace's OUTPUT chain for whatever uid 1800 sends
(`fence.nix` has each rule and its reason):

- to the mesh's address space, out of the pod's mesh interface — accepted. Both keys: the
  interface alone would carry the worker's packets to the internet on the day NetBird routes
  one through it;
- what the tunnel makes of such a packet — accepted too: UDP that carries the agent's mark
  (`0x1bd00`). The mesh interface is a WireGuard tunnel: a packet let into it comes out again
  encrypted, as a UDP packet for the peer's endpoint — for a relayed peer the agent's own proxy
  on loopback — and the kernel still counts that outer packet as the worker's. The worker cannot
  mark a packet itself; that needs a capability. **Without this rule the worker reaches nothing
  at all**: the fence first landed without it and cut the worker off from GitLab and ntfy for
  four minutes (2026-10-05, 22:52Z to 22:56Z);
- everything else — refused, at once: the internet, docker's bridge, loopback, and IPv6 but for
  what the tunnel wraps.

The sidecar shares the namespace and needs the internet for the mesh. It runs as root, and the
rules do not name it. The worker has no capability: it cannot change the rules, nor list them.

**Why loopback, and why the worker has no resolver.** The pod's resolver is the NetBird agent's,
listening on the pod's own mesh address, and it answers public names as well as the mesh's —
measured from inside the seat on 2026-10-05, `example.com` in 16 ms. A name that is asked is a
few bytes sent to a server of someone's choosing, so a fence that left the worker its resolver
would have left the token a way out. GitLab's and ntfy's addresses are therefore pinned in the
pod, as Kestra's pod pins the same two, and the worker's image looks names up in that file alone
("Shape"). **When GitLab's or ntfy's peer is enrolled anew, its mesh address changes**: the
worker's passes fail, the row says `failing-Nm` after twenty minutes, and the cure is the pin
in `compose.yaml` — `getent hosts gitlab.manamesh.org` on an admin station names the address.
The gate fails when the settings name a host that is not pinned, or one pinned outside the mesh.

**Who installs the rules:** the pod's `fence` seat — the sidecar's own image, for its iptables,
run once as root with `NET_ADMIN` and no other capability. It builds the chain in one
transaction, hangs it, reads both back, and ends well only when they read as written. The worker
is not started before it has (`depends_on` in `compose.yaml`); a seat that ends badly leaves
the worker unstarted and fails the pod's unit by name.

**The gap that seat leaves, and what stands in it.** It runs when the pod is brought up and at
no other time — and docker makes a pod's namespace anew whenever its sidecar is restarted
*alone*. Measured on msa2, 2026-10-05: the worker is then left in the old namespace with no
interface at all, which is closed; a restart of the worker's container after that puts it into
the new one, where nobody installed anything. So two more things look, from two sides:

- **the worker asks.** Before every pass, and first of all when it starts, it tries a
  connection to two public addresses, of two parties (`off_the_internet` in `config.nix`). While
  either accepts, it makes no pass — it runs no git and reads no repository — and the row says
  `fence-open`, at once. It asks again a minute later, and goes on by itself when neither does;
- **msa2 reads the rules**, every five minutes, in the namespace the worker's own process is in
  — never the sidecar's, which after such a restart is another one — and holds the listing to
  the very lines `fence.nix` wrote: `fence-not-hooked`, `fence-rules-differ`, `fence-unread`
  ("Failure signals").

An answer is proof that the seat is open. No answer is not proof of a fence — an uplink that is
down is as silent — which is why both look.

**The cure for every one of them is to restart the pod as a whole**:
`systemctl restart manamesh-pod-silverbullet-sync` on msa2. The seat runs again, in the namespace
the pod then has. Never restart the worker's container alone.

**As measured on msa2, 2026-10-05** ([[sync-worker-seat-off-the-internet]]'s Log has each). From
inside the seat, where before the fence every one of these had answered: both public addresses
refused in under a millisecond, the pod's resolver and docker's refused, `example.com` not found,
GitLab answering in 53 ms and ntfy in 21, a Git LFS object of 1 MB fetched with the right
checksum; the sidecar reaching the internet. A start of the pod behind the fence: the seat done
in 70 ms, the worker's first pass through one second after its start. The sidecar restarted
alone and the worker after it: `NOT SYNCING` in the worker's log, no pass, and the row red with
`fence-open,fence-not-hooked`; the pod's unit restarted, and green within the minute. And a
person's edit behind it, 2026-10-06: a note and a PDF pushed to the vault repo were on the twin
2.5 s later, a line and a second PDF pushed to the twin on the vault repo 2.8 s later, each PDF
with its checksum in the other side's LFS store.

**What the fence does not close.** The worker still writes both repos of every vault, which is
its job, and still reaches ntfy, where every peer that reaches ntfy can read a topic. The fence
takes away the way out of the mesh, not what the worker may do inside it.

**Trying the rules:** `fence-rig.sh` beside this file runs the seat's rendered script for real
in a rootless network namespace on an admin station — a pod, an internet and a mesh in miniature,
the mesh behind a real WireGuard tunnel with the agent's mark and a proxy on loopback, as the pod
has it for a relayed peer — and asks each kind of address as uid 1800 and as root, before and
after. It checks every row and says when one is wrong; its header says how to run it and what it
cannot show. Run it before a change to `fence.nix` lands: the gate holds the declaration, and
cannot fire a packet. Its first form had a plain cable where the tunnel is and passed the rules
that failed on msa2; run against those rules now, it fails on the two rows that broke.

## Reading how it is

On msa2, as root — the state folder is the worker's own, and these read what the worker wrote.
msa2 has no `jq` and no Python of its own; the seat has Python and neither `tail` nor `cat`. So
the files are read on the host and, where it helps, laid out by the seat's Python. Each line
below was run on msa2 as written:

```sh
docker exec silverbullet-sync-worker silverbullet-sync verdict   # anything to look at? an empty line = no
cat /var/lib/silverbullet-sync/status.json                  # the loop, the stream, every vault's last pass
tail -n 3 /var/lib/silverbullet-sync/records/<vault>.jsonl \
  | docker exec -i silverbullet-sync-worker python3 -m json.tool --json-lines   # what the last passes did
docker logs --tail 50 silverbullet-sync-worker             # one line per pass that did something
docker exec silverbullet-sync-worker silverbullet-sync check   # can it reach what it needs, right now?
docker logs silverbullet-sync-fence                          # what the fence seat installed and read back at the pod's last start
nsenter -t "$(docker inspect -f '{{.State.Pid}}' silverbullet-sync-worker)" -n iptables -S    # the rules where the worker is
docker start -a silverbullet-sync-fence                      # the seat again, by hand: 0, or 1 with what it wanted and what it read
```

- `verdict` is what the Gatus row is pushed from: one token per finding (the list is under
  "Failure signals"), and an empty line when there is none. It names a vault and a count; which
  file and why is in the two files below.
- `status.json`: `updated` is the loop's sign of life, rewritten about once a minute. `poke`
  is the stream — `connected`, when the last message came. `route` is the wait before the first
  pass ("Reach"): `ready`, the seconds it `waited`, and `why` — what was still missing at the last
  look, as `default-route:<host>`, `unresolved:<host>`, `no-route:<host>` or `no-answer:<host>`;
  while it waits, `awaited_since` says since when. `fence` is the last asking of the outside
  ("The fence"): when it `asked`, which address `answered` — none, when the seat is as it should
  be — and `open_since`, set while one does. Each vault has its last pass
  (`trigger`, `verdict`, `reason`, `held`, `refused`); `failing_since` and `failing_passes` while
  its passes keep failing; `missed`, the count of pushes the hourly look found that no message
  had announced; `late`, the count of those whose message came within the minute after; and
  `tree_fault`, why its tree page was not drawn, empty when it was.
- A record line is one pass: `to_source` and `to_twin` (the files it wrote to each side), `held`,
  `refused` (path and why), `seen` (who committed to each side since the last pass, and how many
  merge commits), and `notes`.
- `check` asks every configured repo for its branches with the worker's own credential and opens
  the stream once; `check <url>` asks one repo. It never prints the token, only whether it is set.
  Its last line is the fence's: `ok    off the internet: none of … accepted a connection`, or a
  `FAIL` that names the public address which did.
- The rules are read from the worker's namespace, by its own process — after a sidecar restarted
  alone the sidecar's namespace is another one. `ip6tables -S` there is the other family. Running
  the seat again by hand installs the same rules over themselves and changes nothing.
- A held file is not a fault: it is a conflict waiting in the SilverBullet page. Save the page
  without the marker lines and the next pass carries the result to the vault repo.
- A refused file stays refused, and named, until its cause is gone; nothing has to be reset.

## Failure signals

- **What a pass finds** → the Gatus row `services_silverbullet-sync`, pushed every five minutes by
  msa2's `silverbullet-sync-reporter` (`hosts/msa2/silverbullet-sync-reporter.nix`) from the
  worker's own `verdict` over `status.json`. Red, with one token per finding:

  | token | what it means |
  |---|---|
  | `<vault>:turned-away-N` | N files the last pass could not carry across ("What it turns away") |
  | `<vault>:pass-refused` | the last pass refused to run: a branch rewritten or gone, a side left empty |
  | `<vault>:failing-Nm` | passes have failed for N minutes — more than twenty, which is longer than GitLab is away at a press |
  | `<vault>:tree-not-drawn` | the last pass that got that far could not draw the vault's tree page ("The tree page"); the sync went on. Why is `tree_fault` in `status.json` and in the pass's record |
  | `<vault>:push-unheard` | the hourly look found a push no message had announced; stays for two hours, so a hook that stays broken stays red |
  | `loop-stalled-Nm` | the loop's stamp is older than twenty minutes |
  | `no-interface-Nm` | the loop has waited N minutes — more than twenty — for a route of its pod's own to GitLab and ntfy, and has asked nothing ("Reach"); which host and what is missing is `route.why` in `status.json` |
  | `fence-open` | a public address accepted a connection from the worker's seat at its last asking: no pass is made until none does ("The fence"). At once, with no grace |
  | `fence-not-hooked` | read by msa2 in the worker's namespace: the fence's chain does not hang first in OUTPUT for the worker's uid — it is not there, or a rule stands above it |
  | `fence-rules-differ` | it hangs there, and holds other rules than `fence.nix` wrote |
  | `fence-unread` | the worker runs and msa2 could not list the rules where it is |
  | `status-unread-…`, `status-schema` | the reporter could not read what the loop wrote |

  A held file is not a finding. A row with no push for 16 minutes is msa2 or the reporter itself.

  How a push comes to count as unheard: the hourly look first asks both repos where they stand.
  If a side has moved since the last pass and no message announced it, the look waits a minute
  for the message **before** it syncs — afterwards its own push to the other side would fire
  that side's hook, and a message does not say which repo sent it. A message that comes in that
  minute makes the push late, not lost, and is counted in `late` — unless ntfy took it more than
  two minutes earlier, which is a stream that was down. `missed`, `late` and the failing count
  live in the loop's memory: a restart of the seat sets them to zero, and a `push-unheard` with
  them.
- **The fence's rules, read from outside** → the same row, three tokens of the table above. The
  reporter enters the worker's own namespace and hands what `iptables -S` and `ip6tables -S`
  print there to the worker's `fence-verdict`, with the rules as `fence.nix` renders them. A
  worker that is not running is behind no fence and syncs nothing: nothing is said of the fence
  then, and the two signals below say that it is down.
- **The fence seat ends badly** — the rules could not be installed, or read back as something
  else — → the worker is never started, the pod's unit `manamesh-pod-silverbullet-sync` fails, and
  `hosts_msa2` turns red for a failed unit. `docker logs silverbullet-sync-fence` has the seat's
  own words: what it wanted and what it read.
- **The loop stops moving** → docker marks `silverbullet-sync-worker` unhealthy (the image's own
  check, `silverbullet-sync health`, reads `status.json`'s stamp and fails past twenty minutes),
  and `hosts_msa2` turns red (ADR-0033). A crash loop reds the same way. The row above says
  `loop-stalled` at the same age.
- **The gate** runs the worker's suite on throwaway repositories with real git and git-lfs
  (`checks.silverbullet-sync`, `check.nix`), against the package the image ships, and fails when a
  test is skipped or git-lfs is missing.

## Trying it without docker

The image can be run on a workstation that has nix and no docker, the way the seat runs it
(`app/silverbullet/README.md` has the same for SilverBullet). Build `image.nix` with the flake's
plain package set, run the stream script it gives into `tar -x`, unpack the layers `manifest.json`
lists into one folder, and:

```sh
bwrap --bind rootfs / --dev /dev --proc /proc --tmpfs /tmp --bind data /data \
  --ro-bind /nix/store/…-silverbullet-sync-config.json /etc/silverbullet-sync/config.json \
  --ro-bind /etc/resolv.conf /etc/resolv.conf --remount-ro / \
  --unshare-user --uid 1800 --gid 1800 --clearenv --setenv PATH /bin --setenv HOME /data/home \
  --setenv SSL_CERT_FILE /etc/ssl/certs/ca-bundle.crt silverbullet-sync check
```

Measured that way on nixsurfer, 2026-10-04, before anything ran on msa2: git 2.54.0, git-lfs 3.7.1
and Python 3.13.15 as uid 1800 on a read-only root; the stream on `ntfy.manamesh.org` answers 200
and a message published to the topic shows as `last_poke` within the second; GitLab answers the
worker's request, with no token in that sandbox, by refusing it. That is the station's network and
its place on the mesh, not the pod's.

The suite alone: `PYTHONPATH=src pytest src/tests` in a shell with pytest, PyYAML, git and
git-lfs; it loads the drawing from obsidianai's folder, where the gate takes it from the package.

## Backup (ADR-0011) — EXEMPT, deliberately

**No Kopia source.** Everything under `/var/lib/silverbullet-sync` can be made again from the two
repositories: the worker's bare repos are fetched copies, and its memory of what both sides last
agreed on is one ref whose loss costs a repeated conflict or a deleted file coming back, never an
edit (ADR-0092, decision 10). The vault and its twin are backed up with GitLab.

## Image and updates

`image.nix` has no pin: the worker's Python, PyYAML, git and git-lfs are nixpkgs' at the flake's
lock, so every press moves them, and the gate reruns the suite against the moved versions before
the press can land.
