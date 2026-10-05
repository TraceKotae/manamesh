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
its twin `campaigns/research-de-sb`. Since 2026-10-05 the SilverBullet space *Research DE* is a
clone of that twin (`app/silverbullet/README.md`, "The spaces"), so the twin has two writers: this
worker, and SilverBullet's own Git sync, which pushes as the account `silverbullet`
([[research-silverbullet]]).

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
- a vault file under a name the twin keeps for itself.

When a PDF changed on both sides and the copy that would keep the vault repo's version cannot
cross, the PDF itself is turned away with it: the twin's version never replaces one that has
nowhere to go.

A whole pass is refused, and nothing pushed, when a side's branch was rewritten or is gone, or when
the pass would leave either side with no file at all.

## Shape

One pod, two seats in one network namespace: the NetBird sidecar (peer `silverbullet-sync`) and the
**worker**, as uid 1800 with a read-only root and no capabilities. Nothing listens. The image is
built from the package set — Python with PyYAML, git, git-lfs, a certificate bundle
(`image.nix`, `app.nix`).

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
  written, 2026-10-05; without `pid` docker refuses the list.)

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
- **Beside the mesh** it has what every pod has: the internet, through docker's egress, which the
  sidecar needs. The LAN, the other workloads on msa2 and msa2's own ports do not answer it,
  and since 2026-10-05 neither does a mesh address it asks for by any way but the pod's own
  interface (ADR-0068 amendment #4). The worker itself uses none of the internet: read on msa2
  that day, its one open connection was the stream to ntfy over the mesh, every connection to
  a public address was the NetBird agent's, and its resolver is the agent's. So its seat is to
  be kept off the internet — Daniel's call of 2026-10-05, shown to be possible with a rule on
  the worker's uid inside the pod's own namespace — and is not yet:
  [[sync-worker-seat-off-the-internet]] is the change, and until it lands the seat reaches
  what every pod reaches.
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
```

- `verdict` is what the Gatus row is pushed from: one token per finding (the list is under
  "Failure signals"), and an empty line when there is none. It names a vault and a count; which
  file and why is in the two files below.
- `status.json`: `updated` is the loop's sign of life, rewritten about once a minute. `poke`
  is the stream — `connected`, when the last message came. `route` is the wait before the first
  pass ("Reach"): `ready`, the seconds it `waited`, and `why` — what was still missing at the last
  look, as `default-route:<host>`, `unresolved:<host>`, `no-route:<host>` or `no-answer:<host>`;
  while it waits, `awaited_since` says since when. Each vault has its last pass
  (`trigger`, `verdict`, `reason`, `held`, `refused`); `failing_since` and `failing_passes` while
  its passes keep failing; `missed`, the count of pushes the hourly look found that no message
  had announced; `late`, the count of those whose message came within the minute after; and
  `tree_fault`, why its tree page was not drawn, empty when it was.
- A record line is one pass: `to_source` and `to_twin` (the files it wrote to each side), `held`,
  `refused` (path and why), `seen` (who committed to each side since the last pass, and how many
  merge commits), and `notes`.
- `check` asks every configured repo for its branches with the worker's own credential and opens
  the stream once; `check <url>` asks one repo. It never prints the token, only whether it is set.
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
