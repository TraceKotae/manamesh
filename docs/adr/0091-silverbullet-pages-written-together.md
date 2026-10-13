# 91. SilverBullet: Markdown pages written together, behind its own login

- Status: Accepted — designed 2026-09-26/27 ([[silverbullet-setup]]'s Log), shaped by Daniel's calls of
  2026-09-28 when [[silverbullet-together]] was planned (*"1. ok as recommended 2. yes, make sure to not
  echo the admin password into the transcript. 3. as you think - size is really no matter here,
  compatibility and usablility is. 4. as recommended"*); the build is session 1 of that goal.
- Date: 2026-09-28
- Deciders: Daniel
- Amended: 2026-09-28 — **no plain-http `/.proxy`** (Daniel: *"1 now"*): nginx refuses the targets
  SilverBullet fetches over plain http, which reach msa2's own ports (Consequences).
- Amended: 2026-09-28 — **the pod's one outbound mesh rule is Authentik's people's door** (decision 6;
  session 2 of [[silverbullet-together]], Daniel's go): `srv_acc_authentik -> scar_authentik:443`, for
  OpenID Connect's server-side half.
- Amended: 2026-09-28 — **people sign in through Authentik, and every account is declared** (decision 4;
  session 2 of [[silverbullet-together]], Daniel: *"1. ok 2. ok 3. ok"*). The setup seat writes the sign-on
  into `authentication.json` at every start, with the server stopped — skipping upstream's draft → test →
  activate gate in the Dashboard on purpose: the test needs a person's sign-in inside `admin`'s browser
  session, `admin` is handed to nobody, and `admin` is also the way back in if the sign-on is wrong. Accounts
  are declared in `hosts/msa2/silverbullet-users.nix`, and one nobody declared fails the check.
- Amended: 2026-10-04 — **git-lfs is bound into the seats, and the image stays the vendor's** (decision 8;
  session 2 of [[research-silverbullet]]). The route had been a layer on the image — a departure from
  decision 1 that Daniel had accepted on 2026-09-29 (*"yes to all"*); read and measured for the build, a
  bound file needs no departure, and he took it: *"mount is ok"*, and to the setup seat refusing to start
  the server without git-lfs: *"2. yes"*.
- Amended: 2026-10-05 — **the server pushes a twin itself: a GitLab account of its own, a second route
  out, and the `/.proxy` refusal rebuilt** (decisions 6 and 9, Consequences; session 6 of
  [[research-silverbullet]]). Daniel's calls: the account over a project access token (*"1. yes, declared
  bot is good"*); GitLab's two names refused to a writer's `/.proxy` and no other estate name, where the
  agent had proposed all of them (*"3. i think the two gitlab names only might be the better choice?"*);
  and the refusal rebuilt in the same landing, once the agent had found the one of 2026-09-28 walked past
  (*"nginx as per your recommendation."*). The token is in the server seat's environment alone, read by
  git through a helper that answers for GitLab's origin only.
- Amended: 2026-10-05 — **spaces are declared with the accounts, and the second one is a vault's notes on
  a hostname of its own** (decision 5, Consequences; session 7 of [[research-silverbullet]]). Daniel's
  calls of 2026-09-29 for the space — *"lets go with sb-research.manamesh.org (sb meaning silverbullet)"*,
  *"Research DE"*, *"only me for now"* — and of 2026-10-05 for the session that built it (*"1. yes"*).
  The same day he answered the two points of the `/.proxy` rebuild that had been the agent's choices:
  *"refuse .. everywhere and keept the gate taking the names from netbird"* (Consequences).
- Amended: 2026-10-05 — **msa2 tells a synced space when its repository has moved, and nobody is given a
  token** (decision 10, Consequences; the same session). Daniel's call of 2026-09-29 had been that
  silverbullet-sync tells SilverBullet itself, with a token of a SilverBullet account (*"2b it is."*). Read
  at 2.11.1 for the build, that token could not be narrowed to the one call, and the agent proposed
  msa2's host instead. He asked how the worker would then reach the host — *"I dont think a route in
  between them should exist?"* — and, told that none does: *"Call 2 - host as recommended provided the
  isolation remains as described."*
- Amended: 2026-10-06 — **a `..` is refused wherever it stands in the path of a `/.proxy` address**
  (Consequences; session 13 of [[research-silverbullet]], [[silverbullet-route-calls-left-open]]).
  Daniel's call of 2026-10-05 (*"refuse .. everywhere"*), built a day later. What counts as one was the
  agent's reading, put to him before the build: a `..` that is a whole segment of the path, however it
  is spelled, and the query left alone. He answered with what the refusal is for — *"inside of all
  silverbullet sites (just research as the pilot right now) in order to avoid malicious scripts going
  places they should not"* — and to the reading with the rest of the plan: *"The rest sounds good to me."*
  **Wider than that reading, the agent's choices in the build and his to overrule:** two dots count as
  standing by themselves beside anything that is not a letter, a digit, `-`, `_`, `~` or a dot, not only
  beside a slash; and a single encoded dot, the escapes `%32`, `%45`, `%65` and an encoded tab or line
  break are refused anywhere in the path, because the server decodes the path before a URL reader parses
  it, so a `..` has more spellings than `%2e%2e`.
- Amended: 2026-10-09 — **the vault assistant's answers link into a synced space, and it holds the
  space's address alone** (session 15 of [[research-silverbullet]], [[obsidianai-silverbullet-links]];
  Daniel, 2026-10-06, which link an answer shows: *"both"*; 2026-10-09, how the two stand: *"5. A"* — the
  note's name opens the published site, a short `edit` behind it the note's page in the space). Which
  space shows which vault is one option, `manamesh.silverbullet.vaultSpaces`
  (`modules/silverbullet-vault-spaces.nix`), set from the spaces' declaration and read by the
  assistant's container, so a space's hostname is typed once. A link is text in a room message: the
  assistant gets no account, no token and no route at SilverBullet, as the sync worker has none
  (decision 10).
- Amended: 2026-10-11 — **the file API refuses a hidden path, on a read as on a write, and no symlink
  materializes in a space** (Consequences; session 20 of [[research-silverbullet]],
  [[silverbullet-file-api-write-fence]], from the reach [[silverbullet-file-api-reach]] measured in
  session 14). Daniel's calls: refuse every dot-path, not only `.git`/`.gitattributes` (*"wider as
  proposed. We only want the actual content files to be editable."*); reads too (*"yes reads too. If
  these files need a read its an admin task, not a user task."*); and `core.symlinks=false` in the same
  MR, with a task for the broader direct-push class (*"4. as recommended. if you create a task put it
  into the goal as well."* — [[silverbullet-twin-direct-push-guards]]).
- Amended: 2026-10-11 — **the recipe's image runs in the gate and carries a landing bar, and the look
  heals a failed sync status** (decision 10, Consequences; session 17 of [[research-silverbullet]],
  [[silverbullet-image-in-gate]], [[silverbullet-sync-failed-after-start]]). Daniel's calls: a gate
  check that runs the release before it lands, placed after 2.12.0 was met on msa2 (2026-10-06: *"4. ok
  as suggested"*), a landing bar on the recipe (*"yes"*), the failed-start status folded into the same
  session (*"sync failed -> session 17 ok."*), and the standing check of obsidianai's addresses in the
  same gate job (2026-10-09: *"6. accept is ok"*); the session's design — a nix check on the recipe's own
  derivation rather than a CI job in the image, the look as the cure rather than a seat that waits for
  its interface, the look's row as the bar, Chromium for the addresses — laid out to him on 2026-10-11
  and taken with *"go ahead. you are free to restart containers."*
- Anchors: [0080](0080-two-lane-service-shapes.md) (lane 2, and its 2026-09-27 amendment),
  [0075](0075-store-built-images.md) (the store-built image),
  [0088](0088-imagegen-comfyui-session-on-the-card.md) (§3, the vendor's image verbatim with read-only binds),
  [0013](0013-access-control-model.md) (capability groups),
  [0068](0068-container-lan-default-deny.md) (no LAN path from a container),
  [0090](0090-authentik-sign-in-service.md) (the sign-in service its people will use),
  [0033](0033-observability-gatus-ntfy.md) (the failure signals),
  [0011](0011-backups-kopia.md) (backup-by-default),
  [0014](0014-storage-layout.md) (data on NVMe)
- Amended: 2026-10-12 — **a web page from a space is shown and runs nothing** ([[silverbullet-html-file-runs-as-page]]; Daniel: *"inert sounds good"*, over a download). The file API hands out an `.html` or `.htm` file as a web page under the space's own name, with nothing that stops its scripts, so a saved web page that reaches a space — a member's drop, or the vault's repo — ran as whoever opened its address. Like the two refusals of 2026-10-06 and 2026-10-11 it is held at the pod's front door, the one place every such file passes whoever put it there: nginx sends an answer that is a space's file, of a type a browser shows as a document that can carry script, with `Content-Security-Policy: sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:` (`app/silverbullet/config/nginx.conf`, `$sb_page_policy`). **A space's file is told two ways and either is enough** — the request began with `/.fs/`, or the server marked its answer with `X-Permission` — because the app's own pages are `text/html` too and must never get the policy; the type alone cannot decide. `text/javascript` and `text/css` are left alone: the client starts a plug as a worker from the file API. **Known limit:** the server's 304 names no type and so carries no policy; a browser that kept a copy of such a file from before the rule uses that copy's headers until it fetches the file anew. Held by `checks.silverbullet-page-policy` (the shapes of answer, both nginx lines, two contrasts) and by `checks.silverbullet-code`, which opens such files in the client's own browser and fails if a script ran.
- Amended: 2026-10-13 — **a space follows a repository that moved, when the declaration names the address
  it had** (decision 5; session 22 of [[research-silverbullet]], [[silverbullet-twins-own-group]]). Decision
  5 has a folder that is there never changed, and the accounts check failed on a clone or a Git sync that
  led anywhere but the declared address — which rolled back the landing that changes a twin's address.
  Daniel, to the one exception: *"ADR 91 exception: ok"*. A space's `sync` may name the address its
  repository had (`formerly`), for the one landing that moves it; the check then moves Git sync from that
  address to the declared one by the Dashboard's own draft, connection check and apply, and from no
  other. Read at 2.12.1's source and fired in the gate's rig before anything was built on it: the apply
  itself writes the new address into the clone's origin and keeps a fingerprint of the connection, and a
  clone whose origin was changed by hand is refused at its next sync (`UnsafeTransport`). So the check
  never rewrites an origin: the server does, behind its own connection check, and the unit reads the
  clone again afterwards. `checks.silverbullet-image` holds the move against every release.

## Context

Daniel wants somewhere to write together with others — pages several people edit, in the browser, on a
phone too, offline when needed. His own notes stay in Obsidian (*"its mainly about collaboration.
Obsidian works really well for me."*). SilverBullet is that: a small Rust server holding spaces of plain
Markdown pages; the app runs in the browser, keeps a full copy of the space and works offline once
installed over HTTPS. Since 2.10 one server holds many spaces, with accounts, spaces and access set in a
web Dashboard and kept as JSON in its data folder; since 2.11 it signs people in over OIDC.

Read at the source, tag `2.11.1` (1340f73, 2026-09-22 — the newest on 2026-09-28):

- An empty data folder opens an unauthenticated setup wizard at `/.setup/`; `silverbullet setup` does the
  same by script and refuses once `users.json` exists; a non-dot file in an empty data folder boots the
  deprecated single-space mode instead, silently (`bin/silverbullet/src/boot.rs`).
- The server trusts `X-Forwarded-Proto` from anyone and marks its cookies Secure by it
  (`auth/cookie.rs`); `/.ping` answers without a login and names the data path (`handlers/control.rs`).
- Anyone with write access to a space runs code in every other member's browser (Space Lua), and
  `/.proxy` fetches any address the server can reach, for any writer (`handlers/proxy.rs`).
- SSO needs a primary URL — the one address sign-ins go through — and once it is set, the admin API
  refuses any request carrying an `Authorization` header (`multi/dispatch.rs`): scripted administration
  signs in by cookie, as a person would.

## Decision

1. **Lane 2, the slim image.** A pod on the Manyfold mold: the NetBird sidecar (peer `silverbullet`), a
   setup seat, SilverBullet, nginx. The image is a `pullImage` recipe tracking `*.*.*-slim`, moved by the
   press. nixpkgs 26.05's module ships 2.6.1 — five minors behind, older than multi-space — and its unit
   has no git, so the server keeps no history: no big advantage for lane 1 (ADR-0080's amendment). Slim
   because the browser app is the same in both images; the default one adds only Chromium for the Runtime
   API, experimental upstream, for scripted access, and a server-side browser running a space's code
   (Daniel: size no matter, *"compatibility and usablility"* is — the agent's call on that ground).
2. **Hardened seats.** SilverBullet listens on `127.0.0.1:3000` only, so nginx is the one way in and the
   forwarded-proto trust has nobody else to believe; nginx always sets it, hides `X-Space-Path`, refuses
   `/.setup`, streams `/.events` unbuffered and caps uploads at 100 MiB. The setup and server seats run as
   uid **1700** (the 100-step convention: authentik 1600), read-only root, no capabilities,
   no-new-privileges — measured on a rig on msa2 before the landing: the server runs, is healthy by the
   image's own check and commits its history with no passwd entry for its uid.
3. **Never an unguarded first start.** The setup seat runs before the server on every start of the pod:
   on an empty data folder it makes the local administrator `admin` and the one space at `/`, and writes
   the primary URL (`https://silverbullet.manamesh.org`) and the Runtime API off into `server.json`; on
   every start it refuses — the server never starts, Gatus reds — unless the folder is multi-space, has
   users, and still names that primary URL. The primary URL is set from the first start (Daniel), since
   SSO needs it; the cost is the admin API's cookie-only rule above.
4. **One local administrator, for recovery.** `admin`'s password lives in `app/silverbullet/secrets.yaml`
   and is handed to nobody; it is on `silverbullet setup`'s command line for the one run that creates the
   account (Daniel: *"yes"*, with the password never echoed into a transcript). Once the account exists
   the setup never runs again, so changing the secret changes nothing — the password is changed in the
   Dashboard, and the secret updated to match. People sign in through Authentik — amended 2026-09-28:
   single sign-on written by the setup seat at every start, a fixed provider id, the client secret from
   sops; each person's account declared in `hosts/msa2/silverbullet-users.nix` and bound at their first
   sign-in to the Authentik account whose address it expects. `admin` is the only account with a password,
   and the check that declares the others signs in as it.
5. **One space, closed to visitors.** The space at `/` gives visitors without an account nothing, runs
   no shell, and keeps its history locally (upstream's managed revisions); Kopia is its off-box copy. Any
   further space gets its own hostname, upstream's hardened profile for a group not fully trusted.
   Amended 2026-10-05 — **spaces are declared, and the second one is a vault's notes.** Every space is an
   entry in `hosts/msa2/silverbullet-users.nix` beside the accounts; the accounts unit makes a declared
   space that is missing and fails on one nobody declared, as it does for accounts. *Research DE* is
   bound to `sb-research.manamesh.org` and has Daniel as its only member. Its folder is a clone of the
   vault's twin repo ([ADR-0092](0092-silverbullet-sync-vault-and-twin.md)), which SilverBullet's own Git
   sync commits and pushes (decision 9). Read at 2.11.1 and fired in a rig with the pod's image before
   anything was built: SilverBullet never clones, it adopts the clone it finds in a space's folder; a
   space is created over an existing folder through the Dashboard's API; and Git sync is switched on only
   by the Dashboard's own draft, connection check and apply. So the unit makes the clone — inside the
   server's seat, where git has the token and Git LFS, and neither leaves it — creates the space over it,
   and connects its sync with the server's credentials. A folder that is there is never changed, and a
   space whose hostname or folder differs from its entry is a failure, never rewritten: which name leads
   to which pages is a person's decision. *(Amended 2026-10-13: a repository that moved is followed, when
   the declaration names the address it had — the header's entry of that day.)* The name is one more `server_name` on the pod's one nginx
   block, so the `/.proxy` refusals of Consequences hold for it with no second copy.
6. **Who reaches it.** `acc_silverbullet -> scar_silverbullet:443`, Daniel's four devices until the people
   he writes with are named — each a member of the group and an account in the same MR. Reaching the page
   is not an account, but write access runs code in the others' browsers, so a member is an access
   decision. The pod has two outbound mesh rules. `srv_acc_authentik -> scar_authentik:443` (amended
   2026-09-28): SilverBullet's server fetches the issuer's discovery document and keys and exchanges the
   sign-in code at `auth.manamesh.org` — the people's door, by that name, because Authentik builds the
   issuer from the request's host. The group receives the mesh zone so the pod can resolve it. And
   `srv_acc_gitlab -> scar_gitlab:443` (amended 2026-10-05): the server's own git and Git LFS for a space
   it syncs with a twin (decision 9).
7. **Watched and backed up.** Gatus probes `/.ping` on the people's name; docker's health mark on the
   server reds `hosts_msa2` (ADR-0033); a refusing setup seat fails the pod's unit, which reds too.
   `/var/lib/silverbullet` is one Kopia source at 03:52 UTC with the pod stopped.
8. **Git LFS is a file bound in, not a layer** (amended 2026-10-04). A space synced with a repo that keeps
   files in Git LFS needs git-lfs, which the vendor's image lacks. The image is not changed: git-lfs is one
   statically linked file from the nix store, bound read-only into the setup and server seats, and the
   LFS filter is switched on by `GIT_CONFIG_*` settings in the server seat's environment. The setup seat
   refuses to start the server when git-lfs does not run. Why not a layer, with what was read and measured
   on 2026-10-04:
   - nixpkgs' image builders take over only `Env` from a base image (ADR-0075 §Config overlay is
     Env-only; `buildImage` does the same), so a layered recipe restates the vendor's config by hand —
     entrypoint, health check, port, working directory — and upstream changed that config at three of its
     last five minors: 2.7 dropped the declared volume, 2.10 changed the entrypoint and the health check,
     2.11 the entrypoint again. Each would have held the press until someone restated it.
   - The two guards for a restated config — the gate's parity check and the press's hold on drift — compare
     everything but `Env`, and this image's labels carry its version, commit and build time. A layered image
     built for the comparison differed from its base in the labels alone, which is every release.
   - Both routes were run on the image's own files, as the pod's user with a read-only root: each commits a
     routed file as a pointer, gives it back in a fresh clone and reaches GitLab's LFS endpoint over HTTPS
     with the image's own certificates. The layer works; what separates them is that upkeep.
   A static file because nixpkgs links git-lfs against the store's glibc, which the Alpine image does not
   hold; with cgo off it is the shape upstream ships for Linux. The mold is imagegen's (ADR-0088 §3).
9. **SilverBullet pushes a twin itself, as a GitLab account of its own** (amended 2026-10-05). A space
   whose folder is a clone of a vault's twin repo ([ADR-0092](0092-silverbullet-sync-vault-and-twin.md)) is
   committed and pushed by SilverBullet's own Git sync, which runs git in the server's environment. Its
   GitLab identity is a declared account: `silverbullet` in `hosts/msa2/gitlab-users.nix`, a bot nobody
   signs in as, Maintainer on the twins of `app/silverbullet-sync/vaults.nix` — a twin's `main` takes a push
   from nothing less — and on nothing else: not on a vault's own repo, which only silverbullet-sync carries
   a twin's edits into, and not on the monorepo mirror, since a twin has no pipeline. Its one credential is
   a personal access token with `write_repository` alone and no expiry. A project access token on the one
   twin was the alternative — narrower by construction, and Daniel's own login could mint it — but every
   further vault would need a token of its own and a credential helper that picks between them, where one
   account's access grows with the list of vaults.
   The pod reaches GitLab as a member of `srv_acc_gitlab`, on `:443`: git and Git LFS over HTTPS. GitLab
   serves git on the mesh on that port alone, which rules out SilverBullet's deploy-key mode — SSH — and
   leaves its server-credentials mode. The route is the server's own and never a writer's: nginx refuses
   a `/.proxy` fetch to either name on GitLab's peer (Consequences).
   The token's value is in a sops file of its own (`app/silverbullet/secrets-gitlab.yaml`) and reaches the
   server seat's environment alone — not the setup seat's, not nginx's, no URL, no command line and no
   file under `/data`. git reads it through a credential helper set in the seat's `GIT_CONFIG_*` lines,
   which answers for `https://gitlab.manamesh.org` and for no other origin, and git-lfs asks git: the
   helper silverbullet-sync runs (ADR-0092 decision 7). `checks.silverbullet-git-lfs` holds the count of
   those settings to the lines — git ignores a setting past the count without a word — keeps the token
   out of every other seat, and asks the helper for that origin and for others. The route has no failure
   signal of its own while no space syncs through it; the first space brings one (decision 10). That a
   token GitLab refuses turns it red was fired on msa2 on 2026-10-05, with the account blocked for one
   landing: the space's row was red at the first look after it ([[silverbullet-route-failure-signal]]).
10. **msa2 tells a synced space when its repository has moved, and nobody is given a token** (amended
    2026-10-05). SilverBullet does not know that its repository has moved until it fetches — it compares
    its own head with what it last fetched — and by itself it fetches once an hour, the interval Daniel
    chose as a safety net (*"I prefer to react instead of poll at an intervall."*). His call of 2026-09-29
    for the reaction was that silverbullet-sync, which makes most of those pushes, tells SilverBullet
    with an API token of a SilverBullet account of its own. Read at 2.11.1 when it came to be built:
    - an account's token has no scope and no expiry, and a member is a reader or a writer with nothing
      between; the member's "sync now" needs a writer. The token would have been a full writer of the
      space, in the worker's seat;
    - that call answers at once and is dropped without a word while a sync is already running, where the
      Dashboard's own sync for a space, which only the administrator may call, waits and says what it did;
    - the account would have been the space's second member, and what a member of a synced space can
      reach on the server is a question nobody has answered ([[silverbullet-file-api-reach]]);
    - it needs an exception to "no account holds an API token" (decision 4) and a mesh route from the
      worker's pod to this one.
    So the worker is given nothing. msa2's `silverbullet-spaces` unit asks GitLab where the twin stands
    — `git ls-remote`, run inside the server's seat with the server's own credential (decision 9) —
    compares that with the space's repository, and when the two differ signs in as `admin`, as the
    accounts check does, and calls the Dashboard's sync for the space. It looks every five minutes, and
    at once when silverbullet-sync has finished a pass that did something: a path unit on the file the
    worker appends a line to, under its state folder on msa2's own disk.
    **The isolation this rests on, Daniel's condition:** nothing is sent from the worker; its container
    reaches neither msa2 — a container calls its own host on the mesh's port and nowhere else (ADR-0068
    #3) — nor this pod, on the bridge or over the mesh; msa2 never reads the file it watches, and asks
    GitLab and the space for everything it acts on, so a worker that was taken over could cause looks
    and decide nothing about them; the unit listens on nothing and no mesh policy was added. Measured
    from inside the worker's seat on 2026-10-05, before the unit was built: GitLab and ntfy answer, and
    neither msa2's addresses nor this pod's do. The same probe is run again after every change to this
    path, and has to give the same answers ([[silverbullet-research-space]]'s Log has each run).
    **The same look is the space's failure signal** (decision 7's missing half for a synced space): the
    Gatus row `services_silverbullet-spaces`, red when GitLab refuses the credential, when it has not
    answered for more than twenty minutes, when the space has been behind its repository or ahead of it
    for more than twenty, when files have stayed uncommitted for more than 75 — longer than SilverBullet's
    own hourly sweep, since its auto-commit was seen to miss files on the space's first day — when a
    merge has been left open for more than an hour, when the folder is no repository, and when the seat
    could not be asked for more than twenty. It reads the work's own state — the
    two repositories — and never a log. git is run for it inside the seat as the server's user, never
    as root on msa2: a repository's own config names programs git runs.
    **The look also reads the space's own sync status, and heals it** (amended 2026-10-11). The server
    tries one sync in its first second, and a start that comes before the pod has its interface fails
    and stays the space's status — "Sync failed" in the Dashboard, the row green, for up to an hour
    while the space is level ([[silverbullet-sync-failed-after-start]]; measured 2026-10-06, a race the
    sidecar wins or loses by a few hundred milliseconds). So the look signs in as `admin` at every look,
    reads `sync.state`, and tells SilverBullet to sync when it says error, as it does when the repository
    has moved; a status still in error after the look has asked — a push or a merge the server cannot
    make — is the row's `sync-error-Nm`, and a Dashboard that could not be asked for twenty minutes its
    `dashboard-unread-Nm`. The seat waiting for the pod's interface before the server starts was the
    other way and is not built: it would mend the race alone, and the look mends every failed first
    sync, a GitLab that is away when the pod starts included.

## Consequences

- **The recipe's image runs in the gate before it lands, and the press waits for the look's row after**
  (amended 2026-10-11, [[silverbullet-image-in-gate]]). The press takes every release, and the two
  programs msa2 runs against the Dashboard rest on how one release behaves: 2.12.0 answered the app's
  manifest with 401 where 2.11.1 named the space, and would have been met on msa2 after the reboot.
  Two flake checks take the recipe's own derivation as their input — `checks.silverbullet-image`
  runs the accounts check and the look whole against the server the image ships, on the build's
  loopback with the pod's own setup script, nginx config and git settings in front of a bare twin;
  `checks.silverbullet-addresses` opens the addresses obsidianai builds into a space in the client the
  image ships, in a headless Chromium — so the press moving the recipe reruns them in its own merge
  request, with nothing copied and nothing to rewrite, and a release that breaks either stops the
  press at its gate with nothing touched. This is the Authentik mold's purpose in a different shape:
  Authentik's walk is a CI job in the image with a lockstep copy, because its image carries python and
  needs PostgreSQL; SilverBullet's image carries a static server and no python, and the pod's unit is
  held to the recipe's image by name at evaluation instead. The recipe's `landingBar` is
  `services_silverbullet-spaces`: after the landing the press waits for the look's row to go green on
  the new release, and a fresh red fails it in the row's own words (ADR-0065's 2026-09-28 amendment).
  What the checks cannot see: a sign-in through Authentik, the mesh, docker, and a release on a data
  folder that already has history, which stays the hand rig's question before a hand move.

- A writer's `/.proxy` reaches what the pod reaches. Measured from inside the pod at landing
  (2026-09-28): the internet and the pod's own loopback answer; the LAN gateway, a mesh peer (Authentik)
  and the NAS do not (ADR-0068, and no outbound mesh rule). msa2's own SSH port answers — the host-side
  half ADR-0068 records as open — which `/.proxy`, speaking only HTTP(S), cannot use; msa2's other
  non-loopback listeners are rpcbind, LLMNR and the Nix cache, the last refused by the host firewall.
  Amended 2026-09-28 (Daniel: *"1 now"*): nginx refuses `/.proxy` to every target SilverBullet would
  fetch over plain http — `localhost`, `127.*`, any dotted IPv4, `host.docker.internal` — so a writer's
  script cannot hand the host's doors arbitrary bytes; named targets start with a TLS handshake, and
  libraries, Mermaid and URI imports keep working. The class — containers reaching their host — is
  [[container-host-door-deny]], closed 2026-09-29 (ADR-0068 #3): a container reaches msa2 on the mesh's port
  only, so a plain-http target no longer reaches the host's doors; the refusal stays for the pod's own
  loopback — the server itself, behind nginx's back. Since the sign-in path (amended 2026-09-28) Authentik's people's door is
  on that list too — a door every writer can already open from their own device.
- **The refusal of 2026-09-28 could be walked past, and was rebuilt** (amended 2026-10-05). It was an
  nginx `location`, which nginx compares with the path after decoding it and resolving `.` and `..` — and
  then passes the request on as it was sent, where the server takes its host from the first segment
  behind `/.proxy/`. Measured on 2026-10-05, in a rig with the pod's image, nginx 1.31.6 and a signed-in
  writer: `/.proxy/127.0.0.1:3000/../.ping`, and the same address with `127` in full-width digits, both
  passed nginx, and the server fetched its own loopback — the answer came back with the data folder's
  path, which nginx hides. Nothing was open to anyone but Daniel: his four devices are the only ones that
  reach the page. Since 2026-10-05 the verdict is read from the request as it was sent. nginx hands the
  server a `/.proxy` request only when its host is written plainly — letters, digits and hyphens in labels
  joined by dots, the last label starting with a letter, an optional port — so that nginx and the server
  read the same host whatever comes behind it; and never for a target the server would fetch over plain
  http, nor for a name on GitLab's peer, which the pod reaches since the same day (decision 9). GitLab's
  two names and no other estate name was Daniel's call; Authentik's door stays as the bullet above has it.
  A name outside the list cannot stand in for one on it: the server checks the certificate, the estate's
  wildcard covers only names under `manamesh.org`, and which of those lead to GitLab's peer is read from
  `netbird/dns.tf`. What is refused beside the names is whatever a second reader could take differently —
  an encoded byte in the host, a `user@`, a bracket, a bare number, a punycode label, a `/.proxy` that is
  not at the front — which costs a writer's script nothing it could use: a public host is written plainly.
  `checks.silverbullet-proxy-refusal` fires every shape at a real nginx with the pod's own config, on both
  nginx lines the estate runs; requires the old refusal to let the walk-arounds through, so the test
  keeps seeing the hole; and takes the names to refuse from `netbird/dns.tf` for every mesh service the
  pod's front door lists, so a new grant for the pod or a third name on GitLab's peer is red until the
  refusal knows it. What it cannot see is how a later SilverBullet reads a request: the rules are
  2.11.1's, read at its source and measured in the rig, and a release that fetched a new class of target
  over plain http would pass it. A second `server` block — a space on its own hostname — needs the same
  two refusals, and the test fails until it is taught the block. Two points of this rebuild were the
  agent's choices, and Daniel answered both on 2026-10-05 (*"refuse .. everywhere and keept the gate
  taking the names from netbird"*): the gate keeps taking the names from `netbird/dns.tf`, and a `..` is
  to be refused wherever it stands in a `/.proxy` address.
- **A `..` is refused wherever it stands in the path of a `/.proxy` address** (amended 2026-10-06; until
  then one behind a plainly written host was passed on as sent). Such a `..` never changed which host is
  fetched, and a browser resolves one before it sends, so the refusal costs a writer's script nothing;
  it is there so that no reader of the path — the server's today, a later release's, the host that is
  fetched — is handed one to resolve. Two more lines of the `map` carry it. The first refuses two dots
  that stand by themselves: no letter, digit, dot, `-`, `_` or `~` directly before or after them, an
  escape counting as none of those. That covers every way a `..` can be a segment without a list of what
  a reader takes for a slash or for the path's end; dots inside a name — `a...b`, `v1..v2` — pass, and
  so does the query, where nobody resolves one. The second refuses a spelling that hides one, and rests
  on how the server reads a path: 2.12.0 decodes it once and hands the result to a URL reader that takes
  `%2e` for a dot and deletes tabs and line breaks (`handlers/proxy.rs`, axum's `Path`, the `url` crate —
  read on 2026-10-06, not fired). So an encoded dot is refused at any depth of encoding, with the escapes
  `%2e` can be made of and an encoded tab or line break. An escape that is not one never reaches the
  `map`: nginx answers 400, which the check holds on both nginx lines. The check fires each spelling and
  each thing that must pass, and was red three ways before it merged: without the first line, without
  the second, and with the first reaching into the query. The limit named above stands for the second
  line alone — a release whose reader found a dot in a new spelling would pass the check.
- **Notes answers on every hostname no space is bound to** (amended 2026-10-05). A request for a host the
  server does not know falls to the spaces bound by path on the primary name (2.11.1,
  `multi/registry.rs`). Measured on the live pod on 2026-10-05, before the second space existed: asked for
  as `sb-research.manamesh.org`, it answered as Notes. A name therefore leads to its space only while the
  binding stands, and `/.ping` cannot tell which space answered. The accounts unit asks each declared name
  for its sign-in page, which names the space it is for without a login, and fails when another answers
  or the page names none; the Pi's Gatus asks a space's own hostname the same. Both read the app's
  manifest until 2026-10-06 (amended that day): 2.12.0 answers the manifest with 401 to anyone who is not
  signed in, where 2.11.1 gave the space's name — measured in a rig with both images — and a press that
  took 2.12 would have ended red on a SilverBullet that works ([[silverbullet-manifest-needs-login]]).
  What a check may read without a login is upstream's to change again; the sign-in page's attribute is
  one its own server tests hold, and a page that stops naming the space turns both red — the accounts
  check in words that say it could not look, never as a binding that is wrong.
- **What the host's part costs** (amended 2026-10-05, decision 10). `admin`'s password is read by one
  more unit on msa2, which signs in whenever a space is not level — a handful of times a day, each a
  session that is ended again. The Dashboard's sync and status calls are in no upstream document; a
  release that moves them leaves a space behind, which is the row's red after twenty minutes, never a
  quiet pass. And the path unit rests on silverbullet-sync appending a line to a vault's record for
  every pass that pushed: if it stopped, a push would wait for the next five-minute look.
- **A sync's git commands are each ended after a minute** (2.11.1, `revisions/git.rs`; decision 10's
  reading). Fetch, merge and push run under that one bound, and a file in Git LFS is transferred inside
  them. A file whose transfer takes longer cannot cross by SilverBullet's own sync and shows as
  `behind` or `unpushed` on the row. Measured on msa2 on 2026-10-05: 10 MB took about five seconds
  inward and eight outward, so the bound is far from a vault's PDFs and near for a recording
  ([[silverbullet-twin-writes]] has what is then done by hand).
- SilverBullet's own session outlives an account turned off at Authentik (it never asks Authentik again
  after a sign-in): taking someone's access away means both — `enabled = false` in the declaration ends their
  SilverBullet sessions, which is why it is declared here too.
- A person's account binds at their first sign-in for good; an Authentik account that is replaced (a new
  subject) cannot take it over — the SilverBullet account is deleted and declared again.
- The admin API cannot be driven by token while the primary URL is set; a check that declares accounts
  signs in by cookie as `admin`.
- Upstream moves fast (a minor about monthly). The press takes each release; the setup seat's refusal is
  the guard against a release that changes the data folder's shape under it.
- git-lfs moves with nixpkgs and is compiled by the gate and by msa2 whenever the package set moves it or
  Go (decision 8) — about a minute, since no cache holds the static file. A git-lfs that does not run keeps
  the whole pod down, Notes included: the setup seat's refusal, chosen over a server that stays green while
  a space's history stops — measured 2026-10-04, with the settings set and no git-lfs to run, the server
  answers its probes as before and skips every auto-commit in a space that routes a file to LFS, behind one
  WARN line. A release that ships git-lfs in the image makes the bound file a shadow at
  `/usr/local/bin`, ahead of the image's own on its PATH, until it is taken out.
- **What the file API serves a member of a synced space** (measured 2026-10-06 on a rig from the pod's
  own 2.12.0 image, [[silverbullet-file-api-reach]]). `/.fs` enforces lexical containment only —
  `safe_path` refuses an absolute path or a `..` (every spelling fired, all refused), so no member
  escapes the space folder — but it does not gate a dot-folder on a read or a write by exact path, only
  on the listing. A read member thus reads the space's whole `.git/` (history, objects, reflog, remote
  URL; not the push token, which is in the seat's environment, not `.git/config`). A write member can
  overwrite `.git/config` and `.gitattributes`, and the server seat's own sync then runs the git
  merge/filter driver placed there as uid 1700 — the seat that holds the push token (a hook lands
  non-executable and is ignored; the drivers are the vector). So write access to a synced space is code
  execution as the server seat: a member is an access decision (decision 6). **Since 2026-10-11 the pod's
  nginx refuses every `/.fs` request that opens a hidden (dot) segment** — `.git/…`, `.gitattributes`, any
  dotfile — on a read as on a write, the editor needing only content files (a dot-path read is an admin's,
  not a member's). It is read from the request as sent, decoding `%2e`→`.` and `%2f`→`/` once and no
  deeper, as the server does (axum 0.8.9, measured 2026-10-11); `checks.silverbullet-fs-refusal` fires
  every shape at a real nginx. And `core.symlinks=false` in the server seat keeps a symlink pushed into
  the twin from checking out as a real link that a dotless path could indirect onto `.git` (the file API
  writes only regular files, so a member cannot make one; `checks.silverbullet-git-lfs` fires the checkout
  through the setting). Nil exposure before it — Daniel was the only member. The broader class a direct
  push to the twin bypasses the worker's guards is [[silverbullet-twin-direct-push-guards]];
  [[silverbullet-file-api-write-fence]], measured [[silverbullet-file-api-reach]].
