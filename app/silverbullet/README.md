---
consumes: [authentik, gitlab]
adr: [0091]
---

# app/silverbullet — SilverBullet, Markdown pages written together (mesh-only)

**SilverBullet** is where Daniel writes together with others: plain Markdown pages that several people
edit in the browser, on a phone too, and offline once the page is installed as an app. It runs at
`https://silverbullet.manamesh.org`, reachable only over the mesh
([ADR-0091](../../docs/adr/0091-silverbullet-pages-written-together.md)). Daniel's own notes stay in
Obsidian. A second space, **Research DE**, holds the notes of that vault, so they can be edited here
beside Obsidian and obsidianai ([[research-silverbullet]]).

## Who can reach it, and who can sign in

- **Reaching the page** is `acc_silverbullet` in `netbird/groups.tf` — Daniel's four devices for now. The
  group reaches the pod, so it reaches every space's name; who may open a space is its members (§The spaces).
- **Signing in** is through Authentik: *Sign in with manamesh* on SilverBullet's sign-in page, then the
  Authentik password and phone code at `auth.manamesh.org` ([[silverbullet-sso]]). SilverBullet's server
  checks the sign-in there itself, through one of the pod's two ways out onto the mesh: Authentik's
  people's door, `auth.manamesh.org:443` (`srv_acc_authentik` in `netbird/groups.tf`). The other is
  GitLab (§GitLab). Nothing but the sign-in page and
  `/.ping` answers without a sign-in. The local administrator `admin` stays, for recovery and for the
  accounts check; its password is `silverbullet_admin_password` in `app/silverbullet/secrets.yaml` and is
  handed to nobody.
- **A new person** is four entries in one MR (`new-user-onboarding.md` §5): an Authentik account, their name
  in Authentik's `silverbullet` group, their devices in `acc_silverbullet`, and their account in
  `hosts/msa2/silverbullet-users.nix` — and there their name in the `members` of each space they are to
  write in: an account that is no space's member opens none. Anyone with write access runs code in every
  other member's browser (SilverBullet's Space Lua) and can make the server fetch for them (§What a
  writer's script may fetch), so write access is an access decision, not a convenience.

## Accounts

**Every account is declared in `hosts/msa2/silverbullet-users.nix`** — the estate's users contract. The
`silverbullet-users` unit signs in as `admin` at every switch that changes it, at boot and hourly; creates a
declared account that is missing; turns accounts off and on from `enabled`; makes each space's members exactly
the enabled accounts its entry lists, each a writer — and **fails when an account or a space exists that no
entry declares**, one made in the Dashboard included, when anyone but `admin` is an administrator or has a
password, or when an account holds an API token. A failed run turns `hosts_msa2` red. The same unit makes and
asserts the spaces (§The spaces).

- A declared account signs in through Authentik only, and its **first sign-in binds it for good** to the
  Authentik account whose address it expects. SilverBullet compares the part before the @ exactly, so the
  address is written as in `50-accounts.yaml`. A binding cannot be changed: delete the account in the
  Dashboard and let the next run create it again.
- **Someone leaves:** `enabled = false` here, and `is_active: false` at Authentik. Turning them off here ends
  their SilverBullet sessions (seven days otherwise) and takes them out of the space; turning them off at
  Authentik alone does not end a session SilverBullet already gave them.
- **The sign-on itself** is written by the pod's setup seat into `authentication.json` at every start — the
  issuer, a fixed provider id and the client secret (`app/silverbullet/secrets-oidc.yaml`). SilverBullet reads
  the client secret from that file alone and never shows it back, not even to `admin`. A change made in the
  Dashboard's *Authentication* page lasts until the pod's next start. The check reds when the active provider
  is not the declared one.

## The spaces

Two spaces, each declared in `hosts/msa2/silverbullet-users.nix` beside the accounts. In both, visitors
without an account get nothing, no shell commands run, and every change is committed to the space's own
git history a short while after editing stops, under the editing account's name. Earlier versions of a
page are in the app's *Revisions*.

- **Notes**, at `/` of `silverbullet.manamesh.org`: pages written together, with no repository behind
  them (`/var/lib/silverbullet/spaces/<id>`).
- **Research DE**, at `https://sb-research.manamesh.org`, a hostname of its own: the notes of the
  Research DE vault. Its folder, `/var/lib/silverbullet/spaces/research-de`, is a clone of the
  vault's twin repo `silverbullet-twins/research-de-sb`, and SilverBullet's own Git sync commits, merges and
  pushes it (§GitLab). `silverbullet-sync` carries what it pushes into the vault's own repo, and what
  Obsidian and obsidianai push there back into the twin (`app/silverbullet-sync/README.md`). Daniel is
  its only member.

**What the Research space holds beside the vault's notes** is `Library/`, a name the twin keeps for
itself: `silverbullet-sync` never carries it into the vault's repo. Two libraries are installed there,
each a page of Space Lua with its files beside it, and all of it is served from the space — nothing is
loaded from outside when a page is viewed:

- **Diagrams**, upstream's own (`silverbulletmd/silverbullet-diagram`): a Mermaid block draws in the
  editor, and the vault's `construction-tree` is one. Its bundle, Mermaid 11.4.0, is
  `Library/silverbullet-diagram/mermaid.bundle.js` (2.4 MB), fetched once from esm.sh through the pod by
  the command *Mermaid: Download bundle for offline use*. Without that file every viewer's browser
  would load Mermaid from esm.sh itself.
- **Math**, a community library (`MrMugame/silverbullet-math`): KaTeX, with its fonts.

Daniel installed both on 2026-10-05 with the Library Manager, which fetches a library's page from GitHub
through the pod's `/.proxy`; *Library: Update All* fetches them again from their repositories' `main`.
A library is code that runs in the browser of everyone who opens the space, so installing or updating
one is trusting its repository that day. An installed page keeps the checksum of the page it came from
(`share.hash` in its header), and an update that finds the same page writes nothing: run once on
2026-10-06, it fetched both pages and left all 26 files as they were.

**A hostname no space is bound to is answered by Notes.** SilverBullet sends every name it does not know
to the space at `/` (2.11.1, `multi/registry.rs`). Measured on the live pod on 2026-10-05, before the
Research space existed: asked for as `sb-research.manamesh.org`, it answered as Notes. So `/.ping` does
not say which space a name leads to. The sign-in page does: it names the space it is for, and it needs
no login. The accounts unit asks every declared name that question, and so does the Pi's Gatus for a
space on a name of its own (§Failure signals):

```sh
curl -s https://sb-research.manamesh.org/.auth | grep -o 'data-space-name="[^"]*"'    # data-space-name="Research DE"
```

Both read the app's manifest until 2026-10-06. SilverBullet 2.12.0 gives the manifest only to someone
who is signed in — it answers 401 without a login, where 2.11.1 gave the space's name to anyone — so
what a check reads without a login is the sign-in page, on both releases
([[silverbullet-manifest-needs-login]]).

**How a space comes to be.** The `silverbullet-users` unit makes a declared space that is missing and
asserts one that is there (§Accounts says when it runs):

1. A space kept equal with a repository gets its folder first: a clone, made inside the server's seat
   (`docker exec silverbullet-app git clone …`), where git has the GitLab token and Git LFS. SilverBullet
   never clones; it adopts the clone it finds in a space's folder. A folder that is already there is
   never touched: the unit asserts that it is a repository whose root it is, from the declared address,
   on the declared branch, with Git LFS's hooks. (A repository that moved is the one exception, below.)
2. The space is created over that folder and bound to its hostname, and the name is asked which space
   answers there.
3. Its Git sync is connected with the server's credentials, by the Dashboard's own three steps — a
   draft, the connection check on it, apply — and looks at the repository by itself once an hour.

A hostname or a folder that differs from the entry is a FAIL and is never rewritten: which name leads to
which pages is declared by a person. The unit's verdicts for a space are in its journal beside the
accounts' (§Failure signals).

**When a twin moves** to another address — its project transferred to another group, or renamed — the
space follows through its declaration (ADR-0091 amended 2026-10-13; [[silverbullet-twins-own-group]]):

1. The landing that changes the twin's address in `app/silverbullet-sync/vaults.nix` gives the space's
   `sync` in `hosts/msa2/silverbullet-users.nix` one line more: `formerly`, the address its clone was
   made from.
2. The accounts unit finds the clone and its Git sync at that former address and moves the sync by the
   Dashboard's own three steps. The connection check comes first — the new address reached, a push
   tried without sending, its history the clone's own — and a check that fails leaves clone and sync
   where they were. The apply is what writes the new address into the clone's `origin`; the unit reads
   the clone again afterwards and fails if it was not moved.
3. The `formerly` line leaves with the next landing. Without it a clone at any address but the declared
   one is a FAIL, as before: only a move a person declared is followed.

On GitLab's side the project is moved first, by hand, and the landing follows at once: GitLab's transfer
is one API call as the project's Owner ([`app/gitlab/README.md`](../gitlab/README.md), the table of
hand-made objects). Measured on a scratch project on 2026-10-13, GitLab 19.4.2:

- the call answers with the old path and the move is done under a second later, so the read after it
  waits for the new one;
- the project keeps its id, its own members, `main`'s protection and its hooks, and loses every member
  it had through its old group;
- GitLab goes on answering the old address for whoever may reach the project at the new one — an
  `ls-remote`, a fetch, a push with its Git LFS upload, a fresh clone with its LFS files — and says on a
  push that the project moved. So the worker, the look and the space carry on through the minutes
  between the move and the landing.

What must not fall into those minutes is another landing or a reboot of msa2: its GitLab accounts unit
fails on a project path it does not find (`hosts/msa2/gitlab-users.nix`), which rolls a landing back.

Research's twin moved this way on 2026-10-13, from `campaigns` to `silverbullet-twins`: four minutes
between the transfer and msa2 on the new address, the look green at the old address in between, and no
row red. At the switch the accounts unit said `NOTE … is a clone of …, the address this repository had
before it moved to …` and `CONVERGED … Git sync leads to … -> connected`, and read the clone back at the
new address; a note and a PDF then crossed each way ([[silverbullet-twins-own-group]]'s Log).

**Never change a space's `origin` by hand.** SilverBullet keeps a fingerprint of a connection — its
address and branch — from the moment it was applied, and refuses to sync a clone that no longer matches
it (2.12.1, `multi/git_connection.rs`, `revisions/keys.rs`). Fired in the rig on 2026-10-13: thirty
seconds after `git remote set-url` in a space's clone, at its next commit, the space's own sync said
`error (UnsafeTransport)` — *Sync failed* in the Dashboard — though the address it had been given would
have taken the push. `checks.silverbullet-image` fires a whole move against every release, so one whose
apply stops moving the origin reds at the gate (§Image and updates).

**How a synced space hears that its repository has moved.** SilverBullet does not know until it fetches,
and by itself it fetches once an hour. So msa2 looks for it: the `silverbullet-spaces` unit asks GitLab
where the twin stands — from inside the server's seat, with the server's own credential — and compares
that with the space's repository. When the two differ it signs in as `admin` and calls the Dashboard's
own sync for the space, which waits and says what it did. The unit looks every five minutes, and at
once when `silverbullet-sync` has finished a pass that did something — a path unit on the file the
worker appends a line to, under its state folder on msa2's own disk. So a push by Obsidian or
obsidianai reaches the page without waiting for either clock. Measured on 2026-10-05 with a note pushed
to the vault's repo: `silverbullet-sync` had it on the twin 2.3 s later, msa2's look started four
milliseconds after the worker had closed its record, and the note stood in the space's folder 1.7 s
after that — four seconds from the push.

Nothing of `silverbullet-sync` reaches SilverBullet for this: no account, no token, no mesh route, and
its container reaches neither msa2 nor this pod. msa2 never reads the file it watches; it learns from
it only that it is time to look, and asks GitLab and the space itself for everything it then acts on.
That is the isolation ADR-0091's decision 10 rests on. It was measured from inside the worker's seat
before the unit was built, and the same probe is run again after every change to this path
([[silverbullet-research-space]]'s Log has each run). What the same look finds is the space's failure
signal (§Failure signals).

**A further space on a hostname of its own** is four entries, in three landings. The space comes
first — until a space is bound to a name, the name leads to Notes — and the Gatus row a landing after
the name's record: landed together on 2026-10-05, the row was red for ten minutes with "no such host",
because the Pi's resolver kept the answer it had got in the seconds before the record existed.

1. the space, in `hosts/msa2/silverbullet-users.nix`, and its name on nginx's two `server_name` lines
   (`config/nginx.conf`);
2. the name's record in `netbird/dns.tf`, on this pod's peer;
3. a Gatus row that asks the name which space answers (`control/watchpi/gatus/config.yaml`,
   `silverbullet-research` is the mold);
4. for a space kept equal with a vault: the vault's entry in `app/silverbullet-sync/vaults.nix`, with its
   twin repo made first (that file's header).

Nothing more is needed for the links into it: a synced space on a hostname of its own is handed to the
vault assistant by its declaration (`modules/silverbullet-vault-spaces.nix`), and from that landing on
an answer in the vault's room carries an `edit` link into the space behind every note it names
([`app/obsidianai/README.md`](../obsidianai/README.md), "Links to notes are built in code").

Signing in on such a name needs nothing at Authentik: SilverBullet sends every sign-in through the
primary name and back, and the one address Authentik accepts stays the primary's
(`app/authentik/blueprints/60-silverbullet.yaml`).

Accounts and spaces are kept in the data folder's JSON files, which the server reads at start and
overwrites on the next change, so a hand edit happens only with the pod stopped. What the Dashboard at
`/.dashboard` would set is declared instead; a change made there, as `admin`, lasts until the unit's next
run finds it.

## Shape

One pod on the Manyfold mold: the NetBird sidecar (peer `silverbullet`), a **setup** seat, SilverBullet,
and nginx on :443.

- **setup** runs before the server on every start. On an empty data folder it creates `admin` and the
  space, and writes the primary URL `https://silverbullet.manamesh.org` into `server.json` (the address
  sign-ins go through — required for single sign-on) with the Runtime API off. On every start it
  **refuses** unless the folder is multi-space, has users, and still names that primary URL, the client
  secret is present, and git-lfs runs (§Git LFS) — then the server does not start and
  `manamesh-pod-silverbullet.service` fails. Then it
  writes `authentication.json`, the sign-on through Authentik (§Accounts). SilverBullet never starts on an empty folder, whose
  setup page would take the first visitor as its administrator.
- **SilverBullet** listens on `127.0.0.1:3000` only, as uid 1700, read-only root, no capabilities.
- **nginx** terminates TLS, always sets `X-Forwarded-Proto` (the server believes it from anyone, so
  nobody else may reach the server), hides `X-Space-Path`, refuses `/.setup`, streams the live updates
  on `/.events` unbuffered, caps uploads at 100 MiB — and decides which of a writer's fetches the server
  is handed (next section).
- The image is the **slim** variant: the browser app is the same, without the experimental Runtime API
  and its Chromium.

## What a writer's script may fetch

A writer's scripts can fetch through the server (`/.proxy/<host>/…`), and the fetch leaves from inside
the pod. nginx hands the server such a request only when the host is **written plainly** — a name of
letters, digits, hyphens and dots, with an optional port — and never for:

- a target the server would fetch over plain http — `localhost`, `127.…`, any dotted IPv4,
  `host.docker.internal`. It reaches the pod's own loopback: the server itself, behind nginx's back.
- `gitlab.manamesh.org` and `registry.manamesh.org`. The pod reaches GitLab for its own git (§GitLab),
  and that route is the server's, not a writer's.
- an address with a `..` in its path, wherever it stands and however it is spelled: `/../`, `%2e%2e`,
  beside a backslash or an encoded slash, with a tab between the dots. Behind a plainly written host a
  `..` cannot change which host is fetched, and a browser resolves one before it sends, so a script
  loses nothing; it is refused so that no reader of the path is handed one to resolve (Daniel's call,
  ADR-0091; since 2026-10-06). Dots inside a name pass — `a...b`, `v1..v2` — and so does anything in
  the query. Every spelling it knows, and why, is the comment above the `map` in `config/nginx.conf`.

Everything else that begins with `/.proxy` is refused as well, with a 403: a host with an encoded byte,
a `user@`, a bracket, a bare number or a punycode label, and a `/.proxy` that is not at the front of the
request. A public host is written plainly, so libraries from GitHub, Mermaid and URI imports work as
before. Authentik's people's door stays reachable this way — a door every writer opens from their own
device (ADR-0091).

- **Why it reads the request as it was sent.** The first refusal was an nginx `location`. nginx compares
  a location with the path after tidying it — a `..` resolved, `%XX` decoded — and passes the request on
  untidied, and the server takes its host from the request as sent. So `/.proxy/127.0.0.1:3000/../.ping`
  walked past it, and so did the same address in full-width digits: measured on 2026-10-05 in a rig, the
  server fetched its own loopback for a signed-in writer. The refusal is now one `map` over the request
  as sent (`config/nginx.conf`); a host written plainly is one nginx and the server read alike.
- **A second `server` block needs both refusals** — the `if` at its top and the `/.proxy/` location; the
  `map` is shared. A space on its own hostname is the case, and the gate's test expects exactly one
  block today, so it fails until it is taught the second.
- **Check it** from a device that reaches the page, without a login: nginx answers 403 where the server
  would ask for a login with 401.

  ```sh
  curl -s -o /dev/null -w '%{http_code}\n' --path-as-is https://silverbullet.manamesh.org/.proxy/gitlab.manamesh.org/   # 403
  curl -s -o /dev/null -w '%{http_code}\n' --path-as-is https://silverbullet.manamesh.org/.proxy/127.0.0.1:3000/../.ping # 403
  curl -s -o /dev/null -w '%{http_code}\n' --path-as-is https://silverbullet.manamesh.org/.proxy/example.com/a/../b      # 403
  curl -s -o /dev/null -w '%{http_code}\n' --path-as-is https://silverbullet.manamesh.org/.proxy/example.com/           # 401
  ```

## What a member of a synced space reaches (file API)

A synced space's own git repository lives in a dot-folder inside the space's folder, and the file API
(`/.fs`) resolves a path by lexical containment alone: the server refuses an absolute path or a `..`
(`safe_path` — measured 2026-10-06 against every `..` spelling, all refused, so no member escapes the
space folder to another space or to server state), but it does **not** hide a dot-folder from a read or
a write by exact path — only from the listing. So, on a synced space:

- **A read member** reads the twin's whole `.git/` by path — history, objects, reflog, the remote URL —
  though `GET /.fs` lists none of it. The GitLab push token is not among it: it lives in the server
  seat's environment, not in `.git/config` (§GitLab).
- **A write member** can overwrite `.git/config` and `.gitattributes`, and the server seat's own Git
  sync (merge, checkout) then runs any git **merge or filter driver** placed there — as the seat's uid,
  the one that holds the push token. (A hook written through the file API lands non-executable and git
  ignores it; the config/attributes drivers are the vector.) So **write access to a synced space is
  code execution as the server seat** — which is why a member is an access decision (§Who can reach it).

**nginx refuses it** (since 2026-10-11, [[silverbullet-file-api-write-fence]]; the reach measured on a
rig from the pod's own 2.12.0 image, [[silverbullet-file-api-reach]]). The browser editor only ever
reads and writes a space's **content files** — a page, an attachment, `Library/`, `CONFIG.md` — so the
pod refuses every `/.fs` request whose path opens a **hidden (dot) segment**: `.git/…`, `.gitattributes`,
any dotfile, for a read and for a write alike (a dot-path read is an admin's, not a member's). It is read
from the request as it was sent — like the `/.proxy` refusal and for the same reason — because the server
resolves the path itself, decoding `%2e` to a dot and `%2f` to a separator once and no deeper (measured
2026-10-11; `config/nginx.conf`'s `$sb_fs` map records it). `checks.silverbullet-fs-refusal` fires every
shape at a real nginx on both nginx lines. A symlink is no way around it: the file API writes only regular
files, so a member cannot make one, and `core.symlinks=false` in the server seat's git settings
(`compose.yaml`, the `GIT_CONFIG_*` block) keeps a symlink **pushed** into the twin from checking out as
a real link that a dotless path (`link/config`) could indirect onto `.git`. The broader class — a direct push to the twin skips the
sync worker's guards — was put to Daniel on 2026-10-11 ([[silverbullet-twin-direct-push-guards]]): the
twins move to a GitLab group of their own, where the `campaigns` tokens are no members
([[silverbullet-twins-own-group]]).

**Since 2.12.1 the server refuses a dot segment too** (on msa2 since 2026-10-12, by press). Upstream
fixed it after the estate's report: a `/.fs` path with a segment that opens with a dot answers 404,
any method — read in the release's one commit and measured that day on the published image, the server
alone on one folder with no login, where 2.12.0 had read, written and deleted `.git/config`. On the pod
nginx answers first, 403, so the server's own refusal stands behind the one above and is never reached
through the front door; `checks.silverbullet-fs-refusal` holds nginx's, and nothing in the gate fires
the server's.

**An `.html` file from a space is shown and runs nothing** (ADR-0091 amended 2026-10-12;
[[silverbullet-html-file-runs-as-page]]). The server hands out a file by its extension's type, and an
`.html` or `.htm` file as a web page with nothing that stops its scripts (`handlers/fs.rs`,
`is_inline_file_content_type`; measured 2026-10-11 in the gate's rig): opened at `/.fs/<path>.html` by
someone signed in, its script ran on the space's origin, where the file API answers it as it answers
that member. Such a file gets into a space as any attachment does — a member's drop, or the vault's
repo: the Research vault holds a saved court ruling — and `silverbullet-sync` carries it, since it turns
away code SilverBullet runs unasked and this needs its address opened. So the pod's nginx sends such an
answer with `Content-Security-Policy: sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src
data:` (`config/nginx.conf`, `$sb_page_policy`): the page is shown where it is, in an origin of its own,
and runs no script, sends no form and loads nothing from anywhere — a saved page's own styles are kept,
its pictures and outside stylesheets are not fetched.

- **Which answers get it:** one that is a space's file — its request began with `/.fs/`, or the server
  marked it with `X-Permission`, which the file API sets on every file and the app's own pages never
  carry — and whose type a browser shows as a document that can carry script: HTML, and XHTML, XML and
  SVG, which the server sends as downloads today. Never the app's own pages, which are `text/html` too.
  Inside the app an `.html` file opens as text in an editor and was never the hole.
- **Two checks hold it.** `checks.silverbullet-page-policy` fires 36 shapes of answer at the config on
  both nginx lines, with two contrasts; `checks.silverbullet-code` opens an `.html` and an `.htm` file
  at the front in the client's own browser, twice each, and fails if a script ran — and opens them at a
  front without the policy's line, where the script must run.
- **A copy from before the rule.** The server's "not modified" answer names no type, so it carries no
  policy, and a browser that kept such a file from before 2026-10-12 goes on using that copy's headers
  until it fetches the file anew: one reload that bypasses the cache (Ctrl+Shift+R) on the file's
  address. A copy made since carries the policy with it.
- **Seeing it:** the file's address in the browser shows the page, and the console says *Blocked script
  execution in '…' because the document's frame is sandboxed and the 'allow-scripts' permission is not
  set* for each script it holds.

## Git LFS

A space can be synced with a git repository, and the estate's vault repos keep their PDFs and images in
Git LFS. So that such a space holds the files themselves and commits them as LFS pointers, the server
has **git-lfs**. The Research space is the first to use it: its repository's `.gitattributes` routes
PDFs, images and more to LFS ([[research-silverbullet]]). Notes has no remote and no `.gitattributes`, and
git calls git-lfs only for a file `.gitattributes` routes to it.

- **Where it comes from.** The vendor's image has git and no git-lfs, and the image is not changed.
  git-lfs is one statically linked file from the nix store (`git-lfs.nix`), bound read-only into the
  setup and server seats at `/usr/local/bin/git-lfs`. Why a bound file and not a layer on the image is
  that file's header and ADR-0091's 2026-10-04 amendment.
- **How it is switched on.** Four `GIT_CONFIG_*` settings in the server seat's environment
  (`compose.yaml`) — the ones `git lfs install` would write, which it cannot here: the root is read-only.
  With them SilverBullet's own commits store a routed file as a pointer; without them the same file is
  committed raw and nothing fails.
- **The hooks an LFS push needs** are per repo, and nothing here installs them: git-lfs writes its four
  hooks into a repo itself the first time its filter runs there. Measured in a rig on 2026-10-04 — after
  SilverBullet's first commit of a routed file, the space's repo had `pre-push`, `post-checkout`,
  `post-commit` and `post-merge`. Notes has none. A space's clone gets them when it is cloned, and the
  accounts unit fails on a clone that routes a file to LFS and has no `pre-push` hook.
- **How large a file can be.** SilverBullet ends each git command of a sync after a minute, and a file
  in Git LFS is downloaded inside its merge or uploaded inside its push (2.11.1, `revisions/git.rs`).
  Measured on msa2 on 2026-10-05: 10 MB took about five seconds inward and eight outward, so tens of
  megabytes cross and hundreds may not. A file that cannot cross shows as `behind` or `unpushed` on the
  space's row (§Failure signals); it is then carried once by hand from the seat —
  `docker exec silverbullet-app git -C /data/spaces/<folder> lfs pull`, or `… lfs push origin main` —
  after which SilverBullet's own sync has nothing left to transfer. The browser's own caps come first:
  a file pasted or dropped into a page may be 10 MiB.
- **Check it:** `docker logs silverbullet-setup` ends with the git-lfs version that answered at this
  start; `docker exec silverbullet-app git lfs version` and
  `docker exec silverbullet-app git config --show-origin --get filter.lfs.process` (the origin reads
  `command line:`, git's word for a setting from its environment).

## GitLab

A space that is synced with a vault's twin repo ([[research-silverbullet]]) is pushed by SilverBullet's
own server, so the server has an account on msa2's GitLab: **`silverbullet`**, a bot nobody signs in as,
declared in `hosts/msa2/gitlab-users.nix`. It is Maintainer on the twin repos listed in
`app/silverbullet-sync/vaults.nix` — `silverbullet-twins/research-de-sb` today — and on nothing else: it can push
a twin and has no access to a vault's own repo (ADR-0091, decision 9).

- **The route.** The pod reaches GitLab on `:443` as a member of `srv_acc_gitlab` (`netbird/groups.tf`),
  for git and Git LFS over HTTPS. It finds the name through the mesh zone, which it receives as a member
  of `srv_acc_authentik`.
- **The token** is the account's one credential: a personal access token with `write_repository` alone
  and no expiry, recorded in `app/gitlab/README.md`'s table, its value in
  `app/silverbullet/secrets-gitlab.yaml`. It is in the **server seat's** environment and nowhere else —
  not the setup seat's, not nginx's, no file under `/data`.
- **How git finds it.** One more `GIT_CONFIG_*` setting in the server seat (`compose.yaml`): a credential
  helper that answers from the environment, for `https://gitlab.manamesh.org` and for no other origin.
  git-lfs asks git. It is the helper silverbullet-sync runs.
- **Check it** on msa2: `docker exec silverbullet-app git ls-remote
  https://gitlab.manamesh.org/silverbullet-twins/research-de-sb.git` lists the twin's `main`, and
  `docker exec silverbullet-app git config --show-origin --get
  credential.https://gitlab.manamesh.org.helper` names the setting, its origin `command line:`.
- **Trying git in the seat by hand:** its `/tmp` is mounted `noexec`, so a clone made there gets
  git-lfs's hooks and cannot run them — git says each "was ignored because it's not set as executable".
  Upload a routed file with `git lfs push origin <branch>` before the `git push`. A space's own folder is
  under `/data`, which is not `noexec`. This is how the route was proven on 2026-10-05: a note and a PDF
  pushed to the twin's `main` from the seat, back in a fresh clone with the same checksum, and on
  research-de through silverbullet-sync 4.5 s later.
- **The Research space syncs through it, and every look at the space proves the route** (§The spaces):
  the `silverbullet-spaces` unit asks GitLab for the twin's head with this very credential, so a token
  GitLab refuses, a grant that is gone or an account that is blocked turns the row
  `services_silverbullet-spaces` red at the next look, as `route-refused` (§Failure signals). Fired on
  msa2 on 2026-10-05 with the account blocked for one landing: the row was red at the first look after
  it. SilverBullet's own word for it is one line in the pod's log after every commit — `WARN … Git sync
  failed for "/data/spaces/research-de": AuthFailed` — while it goes on answering its probes, and the
  accounts check still says `OK` for the sync: the row is the only thing that tells
  ([[silverbullet-route-failure-signal]]).
- **A new token:** revoke the old one and mint again (`app/gitlab/README.md`'s row has the call), then
  put the value into the sops file — a new value in an existing file needs a YubiKey touch
  (`docs/runbook-sops.md`). The file is in the pod's folder, so its landing restarts the pod.

## Failure signals

- **Gatus** `services_silverbullet` probes `/.ping` through nginx every two minutes — 200 with the body
  `OK` — and pages by email and ntfy.
- **Gatus** `services_silverbullet-research` asks `sb-research.manamesh.org` for its sign-in page every
  two minutes and wants the space's name in it: red when the name does not resolve, the door does not
  answer, another space answers there, or the page names no space (§The spaces).
- **docker's health mark** on `silverbullet-app` (the image's own check) turns `hosts_msa2` red
  (ADR-0033), as does a crash loop.
- **The accounts and spaces check** (`silverbullet-users`, and its hourly twin) failing turns `hosts_msa2`
  red (`1-failed-units`); its verdicts are in `journalctl -u silverbullet-users -u silverbullet-users-hourly`.
  The forge gate fires its verdicts on seeded inputs every pipeline (`--self-test`). A pod that does not
  answer within three minutes is a `DEFER` line, and the next run tries again; so is a repository whose
  server is away when a space's folder is first cloned or its sync first connected. A name that another
  space answers on is a FAIL that names that space; a name whose sign-in page names no space is a FAIL
  that says it was not read — the check could not look, which is neither a wrong binding nor fine. Before
  it landed the check was run whole against the pod's image in a rig (§Trying the image without docker):
  a first run, a second that found nothing to do, and each refusal — a space nobody declared, a paused
  sync, another hostname, a repository that does not exist, a folder that is no clone. It was run whole
  there again on 2026-10-06, against 2.11.1 and against 2.12.0, with the look beside it.
- **A synced space and its repository are not level** → the Gatus row `services_silverbullet-spaces`, pushed
  by msa2's `silverbullet-spaces` unit (`hosts/msa2/silverbullet-users.nix`, `silverbullet-users/watch.py`)
  every five minutes and after every pass of `silverbullet-sync` that did something. Red, with one token
  per finding — a vault's name, a kind and a number, never a file's name:

  | token | what it means |
  |---|---|
  | `<vault>:route-refused` | GitLab refuses the server's credential, or no longer knows the repository — at once |
  | `<vault>:route-away-Nm` | GitLab has not answered for N minutes — more than twenty, which is longer than it is away at a press |
  | `<vault>:behind-Nm` | the repository holds commits the space does not, for more than twenty minutes, though SilverBullet was told to sync at every look |
  | `<vault>:unpushed-Nm` | the space holds commits the repository does not, for more than twenty minutes |
  | `<vault>:uncommitted-Nm` | files changed in the space and were not committed for more than 75 minutes — longer than SilverBullet's own hourly sweep for what its auto-commit missed: its history has stopped |
  | `<vault>:conflict-open-Nm` | a merge has been waiting in the space for more than an hour |
  | `<vault>:sync-error-Nm` | the space's own sync status has said error for more than twenty minutes though the repository answers and the look has told it to sync: a push or a merge the server cannot make, which the Dashboard shows as "Sync failed" |
  | `<vault>:dashboard-unread-Nm` | the Dashboard could not be asked — the sign-in or the status — for more than twenty minutes, so the space's own sync status is unknown |
  | `<vault>:not-a-clone` | the space's folder is not there, or is no repository of its own |
  | `<vault>:unread-Nm` | the server's seat could not be asked for more than twenty minutes |

  A merge that has been open for less than an hour is not a finding: it is a clash waiting in the page,
  and while it waits SilverBullet neither commits, fetches nor pushes that space, so the unit says the
  one thing and none of its echoes. While the pod is stopped — the nightly backup, a landing — the unit
  pushes nothing, and the row's heartbeat (16 minutes) is the bound on that. Each look writes what it saw
  into the journal, heads cut short and no file named:

  ```sh
  journalctl -u silverbullet-spaces -n 12 -o cat       # the last looks: where the space and its repository stood
  systemctl start silverbullet-spaces                   # look now
  cat /run/silverbullet-spaces/state.json               # since when a condition has held (epoch seconds; null = it does not)
  docker exec silverbullet-app git -C /data/spaces/research-de status    # the space's own repository, as the server's user
  ```

  `git status` there counts against the clone's `origin/main`, which SilverBullet moves only when it
  has pushed itself — it fetches by address — so after pushes that came in from the vault it says
  `ahead N` on a space that is level. Read on 2026-10-06: `ahead 5`, with the space at the
  repository's head. The look's line in the journal is the one that asks GitLab. Since 2.12.0 the
  Dashboard counts the same way: it said "7 ahead" for a level space that day, and 0 after
  SilverBullet's own next sync.

  **A start of the pod can leave the space's own sync status in error** — *"Sync failed — check the
  space's git settings."* in the Dashboard, the row green. SilverBullet syncs a connected space once in
  its first second; when that comes before the pod has its mesh interface the attempt fails (`WARN …
  Git sync failed … Failed to connect to gitlab.manamesh.org:443` in the pod's log) and the server keeps
  that as the space's status until its next sync. It is a race, not every start: measured on
  2026-10-06, the starts of 10:38:38Z and 11:33:08Z failed and the start of 15:39:59Z did not. Since
  2026-10-11 the look reads that status at every look, as the administrator, and tells SilverBullet to
  sync when it says error, as it does when the repository has moved — so the message stands for at most
  five minutes, and the journal line says `its own sync failed — SilverBullet synced: idle`. A status
  still in error after the look has asked is `sync-error-Nm` above: that is a sync the server cannot
  make, not the start's race. The status has a third answer, `syncing`, for as long as a sync runs — a
  fifth of a second for a push refused in the gate's rig — and a look that arrives then reads no finding
  and forgets since when the status was in error, so the twenty minutes of `sync-error` start again at
  the next look that reads it. `unpushed` and `behind` count by themselves, so a push the repository
  refuses is on the row after twenty minutes whichever moment the looks arrive at. Fired in the gate against the server the recipe ships: a start with the
  repository away leaves `error (HostUnreachable)`, the look clears it on a level space, and a push the
  repository refuses holds `error (Other)` until it goes through (`checks.silverbullet-image`,
  §Image and updates; [[silverbullet-sync-failed-after-start]]). Nothing is lost while the message
  stands.

  **SilverBullet's auto-commit can miss a file.** On 2026-10-05 three of the twenty-six files of two
  library installs — written while a commit and its sync were running — stayed uncommitted, with no
  line in the pod's log. Touched from the seat (`docker exec silverbullet-app touch <file>`), they were
  committed thirty seconds later. SilverBullet sweeps for such files by itself once an hour, which is
  why `uncommitted` waits 75 minutes. Seen on msa2 on 2026-10-06, in Notes, on 2.12.0: an empty
  quick note the browser had saved at 12:36:56Z was committed at 13:33:08Z as `External | Periodic
  sweep`, and the server said why — `WARN … History sweep found 1 uncommitted change(s) the watcher
  never reported (…); committing`. That was two hours to the second after the server's start.

  Never run git as root on msa2 in a space's folder: a repository's own config names programs git runs.
  The forge gate fires the unit's verdicts on seeded inputs (`watch.py --self-test`) and runs the script
  whole against the server the recipe ships on every pipeline (`checks.silverbullet-image`, §Image and
  updates): level, behind and told to sync, a failed start's status cleared, a push the repository
  refused to the `sync-error` token and gone when it went through. Before it first landed it was run
  against the pod's image in a rig by hand: a clash left open and then saved clean, a repository that
  does not answer, a seat that cannot be asked — each to the token above.
- **A refusing setup seat** fails `manamesh-pod-silverbullet.service` (`1-failed-units` on `hosts_msa2`); its reason is
  the last line of `docker logs silverbullet-setup`. A git-lfs that does not run is one of its reasons, so it
  keeps Notes down too — chosen over a server that stays green while a space's history stops. Measured in a
  rig on 2026-10-04, with the settings set and no git-lfs to run: the server answers `/.ping` and its health
  check as before and skips every auto-commit in a space that routes a file to LFS, the pages' too, with
  one line in its log — `WARN … History auto-commit skipped: …`.
- **The gate** holds Git LFS before a change lands: `checks.silverbullet-git-lfs` takes the file msa2's unit
  binds and the settings from `compose.yaml`, commits through them, and fails when a seat does not bind the
  file, when the settings are missing or decide nothing, or when the file is not static (`git-lfs-check.nix`).
  The same check holds the GitLab credential: the count of the settings matches the lines, the token is
  named in the server seat alone, and the helper answers git for GitLab's origin and for no other.
- **The gate** holds the `/.proxy` refusal too: `checks.silverbullet-proxy-refusal` fires every shape at a
  real nginx with the config the pod mounts, on both nginx lines the estate runs, and takes the names to
  refuse from `netbird/dns.tf` for every mesh service this README's `consumes:` lists — a new grant for the
  pod, or a third name on GitLab's peer, is red until the refusal knows it (`proxy-refusal-check.nix`,
  `tools/proxy-refusal-test.sh`). It cannot see how a later SilverBullet reads a request: the rules are
  2.11.1's.
- **The gate runs the image itself** — `checks.silverbullet-image` and `checks.silverbullet-addresses`,
  §Image and updates — so a release that breaks the accounts check, the look or the addresses obsidianai
  writes into a space reds the press's merge request before the release reaches msa2.

## Trying the image without docker

The seats can be tried on a workstation that has nix and no docker — how git-lfs was proven before it
landed. The recipe's output is the vendor's image as a docker archive: build it with the flake's plain
package set (never a host's system on nixsurfer), unpack its layers into one folder in the order its
`manifest.json` lists them, and run that folder under bubblewrap the way the seats run:

```sh
bwrap --bind rootfs / --dev /dev --proc /proc --tmpfs /tmp --bind data /data \
  --ro-bind /nix/store/…-git-lfs-…/bin/git-lfs /usr/local/bin/git-lfs \
  --remount-ro / --unshare-user --uid 1700 --gid 1700 --unshare-net --clearenv \
  --setenv HOME / --setenv PATH /usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
  /bin/sh
```

The server runs there too, on the sandbox's own loopback: `/silverbullet setup /data --admin … --space …
--at /`, then `/silverbullet /data`. A file dropped into a space's folder is committed about half a minute
later as `External`. It is not docker: the bind into a read-only container and the seats' hardening were
proven in a throwaway container on msa2, from the pod's own image with `--network none`.

**The rig is code since 2026-10-11:** `tools/image-rig.sh`, which the gate's two image checks source
(§Image and updates). It needs no bubblewrap: the server in the image is a static binary, so it runs on
the build's loopback as it is, with the pod's own setup script and both seats' environments read out of
`compose.yaml`, `config/nginx.conf` ending TLS in front with a certificate made for the pod's names, and
a bare repository on disk as the twin. What it stands in for and what it swaps is in its header; the two
msa2 programs take the rig's port, seat and data folder from their bundle (`"port"`, `"seat": []`,
`"data_dir"`). By hand: `. app/silverbullet/tools/image-rig.sh; rig_up <image.tar> app/silverbullet/compose.yaml
app/silverbullet/config/nginx.conf <git-lfs> <work dir>` in a shell with git, curl, python3 (yaml),
openssl, nginx and jq on its PATH, then `rig_seat python3 hosts/msa2/silverbullet-users/check.py < bundle`
with a bundle `rig_bundle <file>` writes.

The accounts check runs there against the real server, with three more things in the sandbox: the store
(`--ro-bind /nix /nix`, for a Python and an nginx), an nginx that ends TLS on a port above 1024 with a
certificate made for the rig, and a bare repository as the "twin". The check takes the rig's port and
its seat from the bundle (`"port"`, and `"seat": []` — the sandbox is the seat), and curl takes the
rig's certificate from `CURL_CA_BUNDLE`. With the server's `primaryUrl` set, the Dashboard's API answers
only a request that names the primary host over https, which is why the rig needs the TLS front.

The look (`watch.py`) runs there the same way, from a bundle with the same `"port"` and `"seat": []`.
So does the Pi's Gatus, for a row that reads a page: its binary from the store, the rig's names in a
hosts file bound over `/etc/hosts`, the rig's certificate in `SSL_CERT_FILE`, and a config of the row's
own conditions with no `alerting:` block, so nothing can page. A rig that is to answer as the pod does
runs the pod's own files: the setup seat's script and both seats' environments read out of
`compose.yaml` (`$$` is compose's spelling of `$`), and `config/nginx.conf` with only its `listen` lines
and certificate paths changed. A third name on that nginx, bound to no space, shows what a lost binding
looks like: Notes answers there.

**A release against the data folder msa2 has.** The same rig runs on a copy of `/var/lib/silverbullet`:
tarred from msa2 while the synced space is level (`ssh root@msa2 'tar -C /var/lib/silverbullet -cf - .'`),
into a folder that lives in memory — on NixMain `/tmp` is one, `findmnt -T /tmp` says — and deleted when
the runs are over, because it holds the vault's notes, the accounts and the sign-on's client secret. One
value is changed in the copy: `admin`'s `passwordHash` in `users.json`, to the one a rig-made folder has,
so the accounts check signs in with the rig's password and the estate's never leaves msa2. The check is
given msa2's own declarations — the bundle its unit's script names (`systemctl show silverbullet-users -p
ExecStart --value`) — with the rig's `"port"`, `"seat": []` and password file. The rig has no network, so
the space's own sync finds no GitLab and the server says so once at its start. What such a run shows is
the release starting on the real folder, what it changes there, and the release before it starting on
what is left. Run on 2026-10-06 before 2.12.0 was moved: the check's sixteen lines were OK in both of its
runs, 2.12.0 changed one stored value — `admin`'s `lastLogin`, the check's own sign-in — and 2.11.1 started
on that folder again and passed the same.

## Backup and restore

`/var/lib/silverbullet` — users, sessions, the space and its history — is one Kopia source, backed up at
03:52 UTC with the pod stopped (`modules/backup-jobs.nix`). Browsers keep their offline copy and sync
when the pod is back. Restore: stop the pod, restore the source, start the pod.

## Image and updates

`app/silverbullet/image.nix` is held on 2.12.1 since 2026-11-29 (Daniel, at [[pi-consolidation]] #13),
and nothing moves it until [[silverbullet-3]] teaches the gate's checks 3.0: 3.0 runs scripts, styles and
plugs only from pages under `Library/`, and two of the checks below went red on it. Until then the recipe
tracked `*.*.*-slim`, so the press took every release, and what follows is how such a move is judged. A new release that
changes the data folder's shape under the setup seat's checks stops the pod rather than starting it on
something it does not recognise.

**Before a release lands, the gate runs it** ([[silverbullet-image-in-gate]], ADR-0091 amended
2026-10-11). Three flake checks take the recipe's own derivation as their input — so the press moving the
recipe reruns them in the MR it opens, with nothing copied and nothing to rewrite — and hold msa2's pod
unit to the same image by name at evaluation:

- `checks.silverbullet-image` (`image-check.nix`, `tools/image-check.sh`): the accounts check and the
  look, whole, against the server the image ships — an empty server converged to the declaration and
  found so, the look following a twin that moved, a failed start's status cleared, a refused push named
  on the row and cleared when it went through, and an LFS-routed file still a pointer in history after a
  merge. And a twin whose address changes (§The spaces, "When a twin moves"): the accounts check fails
  and changes nothing while no former address is declared, moves Git sync and the clone's origin with
  it once one is, the space and the twin then follow each other at the new address with a Git LFS file
  among it, and a new address that holds another repository's history is refused with nothing moved.
  Where a look's answer rests on the space's own sync status the scenario waits for that status
  first, bounded, and says what it read on the way: msa2 looks again five minutes later and a scenario
  looks once, and asked in the fifth of a second the server was still pushing, the look read no finding
  and the check failed — eight runs of eleven, until 2026-10-12 ([[silverbullet-image-check-race]]).
- `checks.silverbullet-addresses` (`address-check.nix`, `tools/address-check.py`): the addresses
  obsidianai writes into a space (`app/obsidianai/src/note_links.py` `space_url`, SilverBullet's own
  rule ported) opened in the client the image ships by a headless Chromium, signed in, for a space of
  awkward names — each must show the file it names, a name SilverBullet has no address for must get
  none, and a planted wrong expectation must be caught. A PDF's address is held and not opened:
  opening one ends headless Chromium in a build.
- `checks.silverbullet-code` (`code-check.nix`, `tools/code-check.py`): what the client the image
  ships runs out of a space's files, held against what `silverbullet-sync` turns away
  (`app/silverbullet-sync/README.md`, "Code from the vault"). The same rig and browser open a space
  with one file per spelling — a `space-lua` block, an inline `${…}`, a `space-style` block, a
  `*.plug.js` file, each also in the forms a reader of bytes could miss — and a file that ran and that
  the worker would have carried into a twin fails it. It also opens an `.html` and an `.htm` file at
  their own addresses, twice each, and fails if a script of theirs ran at the pod's front door (§What a
  member of a synced space reaches).
- `checks.silverbullet-fetch` (`fetch-check.nix`, `tools/fetch-check.py`): its sibling for what makes the
  client fetch an address or take a command out of a note, held against the same worker. The same rig
  and browser fill a space with one note per spelling — a `share` header, a `meta/library` or
  `meta/repository` tag, a `meta/template/…` tag with a `command`, a `uri:` link — and do what a member
  would: *Library: Update All* and *Update All Repositories*, *Share: Page* on each shared note, a click
  on each link, a look at the client's commands. A fetch is a request for `/.proxy/<host>/…` in the
  front's access log, and the build has no network, so nothing a note names leaves it. A note that
  fetched or gave a command and that the worker would have carried fails the check.
- `checks.silverbullet-page-policy` (`page-policy-check.nix`, `tools/page-policy-test.sh`): which of the
  pod's answers leave with the policy that shows a page and runs nothing — a space's `.html` file, and
  never the app's own pages. It needs no image: a fixture answers each shape, on both nginx lines.

A release that breaks any of it reds the press's merge request at `3-gate`, and the press stops with
nothing touched (`update-guide.md` §Vendor recipes). **After a release has landed, the press waits for
the look's row**: the recipe's `landingBar` is `services_silverbullet-spaces`, pushed every five minutes
from the boot that brings the move up, so the move is not green until the new release has signed the
look in, read a space's status, answered GitLab from the seat and synced — and a fresh red holds the
press at once at part 3's `green`, in the row's own words; the red Gatus writes itself while the pod is
stopped for the press, the row's heartbeat missed, is no verdict and is waited past
(`hosts/msa2/press/live.py`, THE LANDING BARS). What none of the four that run the image sees: a sign-in through Authentik, the mesh,
docker, and how the release treats a data folder that already has history (§Trying the image without
docker, the run on a copy of msa2's folder).

**A release moved by hand** — on a day nothing presses, or ahead of a press, as 2.12.0 was on 2026-10-06
([[silverbullet-manifest-needs-login]]) — is the recipe's three pin lines in one MR; the recipe's header
has the command that gives them. On msa2 it is a live switch: the pod is restarted on the new image, and a
setup seat that refuses the folder fails the switch, which msa2 then rolls back by itself. The accounts
check is not started by an image that moves alone — its unit restarts for its declarations and its script
— so it is started by hand afterwards, `systemctl start silverbullet-users-hourly`, or runs with the hour.
Before the MR the release is tried on a copy of the data folder (§Trying the image without docker).
Measured at that move: the pod was away for seven seconds, and of the data folder's stored settings one
value changed, `admin`'s `lastLogin`.

**After a release has moved, an open tab says so and takes the new client with two plain reloads, a few
seconds apart.** The page is served by its service worker from the browser's own cache. The worker asks
`/.ping` every five seconds, and once the server names another version (`X-Server-Version`) than the
page was built with, the page says *"A new version of SilverBullet client is available. A reload or two
is required to update."* What a reload then does was measured on the move to 2.12.1 (2026-10-12: Chrome
154 on NixMain under both names, Chrome 155 on Android, Chromium 154 in the rig):

- **The first reload** shows the old client and the message again. About two seconds after it the
  browser asks for `/service_worker.js` by itself, finds it changed and downloads the new client's
  files, some fifty of them. Left alone, the tabs had asked for nothing in the eleven minutes before.
- **A reload that comes inside that download is served by the old worker once more.** On the phone the
  second reload came four seconds after the first, and it took a third.
- **Once the new worker is installed, the next reload brings the new client** and the message is gone.
  Without that reload the new worker waits behind the open page and takes over by itself after five
  minutes, the browser's limit — seen to the second under both names; the open page goes on showing the
  message until it is reloaded.

So: reload, count to ten, reload. No hard reload, no sign-out and no `?resetClient=1` was needed on the
desktop or on the phone. A tab that is off the mesh — a phone whose screen went dark — shows no message
until it is back, because it cannot ask. Each name has a worker of its own, and so has each device. An
installed app was not looked at: nobody on the estate uses one.

**2026-10-06 was different, and why is not known.** On the move to 2.12.0, the release that changed how
sign-in works, Daniel's browser took the new client on the primary name, where he had signed out —
signing out removes the worker — and on `sb-research.manamesh.org` did not through five reloads: the
pod's log had no request for `/service_worker.js` from that name until a **hard reload** (Ctrl+Shift+R).
Four runs in the rig, that day's own pair of releases among them, and the live move of 2026-10-12 did not
bring that state back; the one condition not replayed is a session ended by a sign-out on the primary
name ([[silverbullet-client-stale-after-move]], closed — reopened if it recurs). A tab that keeps the
message through three reloads ten seconds apart is looked at before it is healed:

- the two blocks for the pod's names in `chrome://serviceworker-internals` — whether a worker is
  waiting, and which clients the active one has (a page's plug workers show there without an address);
- the pod's log, **within two days** — msa2's journal kept this container's lines for less:
  `TZ=UTC journalctl CONTAINER_NAME=silverbullet-nginx --since '<time>'` on msa2. The log names no
  host. The browser's own check for a new worker carries `Referer: https://<name>/service_worker.js`,
  and so does everything the worker fetches; a page's start carries none, and only the size of
  `/.config`'s answer tells the two names apart.

Then a hard reload fetches the new client. Upstream's own way out is `?resetClient=1` on any address of
the space: it wipes the browser's copy and its worker and syncs again, and edits that have not reached
the server are lost with it.

What this page cites from 2.11.1's source — `handlers/proxy.rs`, `handlers/fs.rs`, `multi/registry.rs`,
`revisions/git.rs` and `server-common/src/space/disk.rs` — is unchanged in 2.12.0: the same files,
compared one by one on 2026-10-06.

git-lfs is not in the image and has no pin: `git-lfs.nix` builds it from the package set, so it moves
with nixpkgs on every press. It is not in cache.nixos.org as a static file, so the gate and msa2 compile
it when the package set moves git-lfs or Go — about a minute.
