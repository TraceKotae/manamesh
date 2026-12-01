# New-User Onboarding (friend devices)

**Read this before onboarding any human device.** Companion to `new-service-onboarding.md`: that recipe adds services; this one adds the people who reach them. Owned by ADR-0002/0013 (+ the 2026-06-11 ADR-0002 amendment); first worked example: Robin, three devices, Nextcloud. For the cross-service model — the access matrix, the shared `*-users.nix` contract, and per-service drivers — see `docs/declarative-services.md`.

## 0. The model — peers, not logins
A friend is a set of **machines** (peers), never a NetBird *user* (setup keys only, no SSO/login — ADR-0013). Each machine gets:
- an **identity group** `frd_<owner>_<machine>` — the unit of per-machine revocation, never a policy source;
- a **one-off setup key** — registers exactly one device, then spent: least blast radius, tamper-evident (a failed/duplicate enrollment means someone else used it);
- capability via the service's **`acc_<svc>.peers` list** — granted *after* enrollment, by PR.

**Approval-as-code** (ADR-0002 amendment): between enrollment and the PR-2 merge the device is **inert** — default-deny gives it zero reach and `frd_*` is in no DNS distribution group. The reviewed PR-2 merge IS the manual approval. The NetBird account-wide peer-approval toggle stays OFF (account-global — it would gate every sidecar enrollment too); device hygiene is enforced by posture instead (§4).

## 1. PR-1 — mint identity (`netbird/`)
Per device:
- `groups.tf`: `resource "netbird_group" "frd_<owner>_<machine>"` — attribute-less (no `peers`), so it never fights its key's seed on reconcile.
- `setup-keys.tf`: one-off key, `ephemeral = false` (phones sit offline daily — must not auto-remove), `usage_limit = 1`, `auto_groups = [the frd group ONLY]`. **Never seed `acc_*` via auto_groups** — those are `peers`-managed; the reconcile strips un-codified seeds within ~5 min (the srv_acc_whisper lesson).
- `outputs.tf`: sensitive `setup_key_<owner>_<machine>` output.

Merge → gate → the applier (forgebee) reconciles within ~30 min → the keys exist (`sudo systemctl start manamesh-reconcile` on forgebee kicks it immediately).

## 2. Read the keys + deliver out-of-band
On the applier (the canonical state — forgebee): `ssh daniel@forgebee 'sudo manamesh-tofu output -raw setup_key_<owner>_<machine>'`, redirected into a scratchpad file, never printed. Hand each key to the friend over an existing trusted channel (in person / Signal — never email). A key is spent at first use and expires unused after 1 y; delivery is the trust boundary the one-off type bounds.

## 3. Friend installs + enrolls (per OS)
Only the client's **setup key** path is used — no login, ever (ADR-0013).
- ⚠️ **Pin the management URL: append `--management-url https://api.netbird.io:443` to every `netbird up …`** (and set it in the mobile apps' Advanced field). The estate's account lives on `api.netbird.io`, but a **current netbird client (≥ ~0.72) defaults to `app.netbird.io`** — that host serves the dashboard and does **not** negotiate the gRPC `h2` ALPN, so enrollment hangs and then fails with `authentication handshake failed … missing selected ALPN property` → `Management Service … context deadline exceeded` (`%ProgramData%\netbird\client.log`). A plain `Test-NetConnection api.netbird.io -Port 443` still passes — TCP/DNS are fine, it's the TLS/gRPC layer — which makes it look like a firewall when it isn't. Confirmed live on Kira's Win11/0.72.4 (2026-06-13); Robin's older client defaulted to `api.` and never hit it. If the wrong URL is already cached, `netbird up -m https://api.netbird.io:443 --setup-key <KEY>` re-pins it (stubborn: stop the service, delete `%ProgramData%\netbird\config.json`, restart, retry).
- **Windows / macOS / Linux:** install from netbird.io/download, then enroll via **CLI** — desktop GUIs have no setup-key field. Windows: PowerShell **as Administrator**, `netbird up --setup-key <KEY>` (if not on PATH: `& "C:\Program Files\NetBird\netbird.exe" up --setup-key <KEY>`); macOS/Linux: `sudo netbird up --setup-key <KEY>`. ⚠️ The GUI's **"Pre-shared key" field is NOT the setup key** — it's an optional WireGuard PSK and rejects a setup key as "invalid token" (live-confirmed on Windows, 2026-06-11); leave it empty. Don't use the GUI's SSO/browser login either — friends have no IdP user (ADR-0013). After the one CLI enrollment the GUI connect/disconnect works normally; the key is never needed again.
- **Android / iOS:** install the NetBird app (Play Store / App Store) → Settings/Advanced → enter the **setup key** → connect. Recommend Android's *Always-on VPN* for the NetBird profile. One VPN at a time: NetBird occupies the device's single VPN slot. *(Menu naming drifts between app releases — verify on the first device and update this line if it moved.)*
  - **Android: disconnect → reconnect once after enrolling** (and after any later capability grant). The client applies DNS only at tunnel establishment, and the first connect after a fresh install can race the network map — observed live (first friend, 2026-06-12): the VPN session came up with `DnsAddresses: [ ]` (mesh names dead in every browser, raw mesh IPs fine) and stayed that way until a manual reconnect populated the resolver (`100.94.255.254`).
  - **Android: Private DNS must be Off** (Settings → Network & Internet → Private DNS) — a DoT hostname bypasses the VPN resolver entirely and is fundamentally incompatible with split-horizon names (NetBird-documented). "Automatic" tested OK on stock Pixels, but Off is the support answer.
  - **Android debug tool of record:** USB debugging + `adb shell dumpsys connectivity`, find the `ni{VPN CONNECTED … io.netbird.client}` block — `Routes:` proves the tunnel, `DnsAddresses:` proves (or convicts) DNS. Settles client-vs-settings-vs-mesh in one read.
  - **Never the app's login button.** The app opens on a sign-in that enrolls the phone as a peer of the NetBird user who signs in: tied to that user, in `All` alone, and logged out every day by the account's peer login expiration (86400 s) until someone signs in again — measured on Daniel's Pixel 11 Pro, NetBird 0.80.0, 2026-12-01 ([[pixel11pro-on-mesh]]). A setup-key peer is tied to no user and never expires. If the app has been signed in, clear its storage (Android Settings → Apps → NetBird → Storage) before entering the key, so the phone enrolls under a fresh identity; then delete the signed-in peer by id.
- **Windows: a hardened or third-party firewall can silently refuse outbound to the mesh** — symptom: browser hangs with no error while `curl.exe -v` shows `connect … failed: Bad access` (WSAEACCES) in milliseconds, DNS resolving fine (first friend, 2026-06-12). Fix scoped, not broad: allow outbound to `100.94.0.0/16` (`New-NetFirewallRule -DisplayName "manamesh outbound" -Direction Outbound -RemoteAddress 100.94.0.0/16 -Action Allow`, or the equivalent in the third-party suite).
- The device's **hostname becomes the peer name** — PR-2 looks the peer up by that exact name, so make sure it is unique on the mesh (rename the device first if it's a generic default; Pixel 6s enroll as the board codename `oriole`, and a Pixel 11 Pro with its key came up as `Pixel 11 Pro`, its hostname `grizzly` — rename the peer at registration, by id, see `netbird/groups.tf`).
- Services need the NetBird client *connected* to work; that is expected, not a bug to support away.
- **Open a service as `https://<name>.manamesh.org`, never `http://`.** Every service's policy opens tcp/443
  alone, and NetBird drops what a policy does not open without answering, so an `http://` address — a typed
  one, an old bookmark, a browser that does not upgrade — hangs until the browser gives up, with no error
  to read. Measured 2026-11-28 ([[robin-media-exit-optin]]): from nixmain `https://ytqueue.manamesh.org`
  answered 200 in 0.12 s and `http://` timed out, its SYNs counted by the sidecar's final DROP; Daniel's
  phone "did not respond" over `http://` and loaded over `https://`.

Check: the peer appears in the peers API with its `frd_*` group attached (and nothing else but `All`).

## 4. PR-2 — grant capability (the approval gate)
- `groups.tf`: `data "netbird_peer" "<owner>_<machine>" { name = "<actual peer name>" }` + append `.id` to each granted `acc_<svc>.peers` list.
- DNS rides along: `acc_<svc>` is already in the zone's `distribution_groups`, so resolution and reachability land together at merge. (Friends then resolve *all* zone names — accepted name-enumeration, see `dns.tf`.)
- Posture: human `acc_*` policies carry the `acc_baseline` floor (`posture-checks.tf`) — a non-EOL OS, or the policy refuses the peer even in-group, and silently: it stays connected and receives no peers (`netbird/README.md` §The posture floor). Floors are tightened from peer-reported versions, not guesses.

## 5. App account
- **Nextcloud — DECLARATIVE:** add the person to the user list in `hosts/msa2/nextcloud-users.nix` (uid, email, displayName, groups, `enabled`) — ideally in the same PR as their `acc_<svc>.peers` append, so one PR answers both halves of the access matrix (reach + account). On the next switch the `nextcloud-users` unit creates the account with a random throwaway password and sends the `occ user:welcome` invite; the user sets their own password from the link. **No account secret ever exists in git or sops**; display name and password are user-owned after creation. Revoke = `enabled = false` (declarative); `occ user:delete` destroys data and stays a deliberate human act.
- **GitLab — DECLARATIVE:** add the person to `hosts/msa2/gitlab-users.nix` (username, email, name, `enabled`, and their **memberships** `[{group|project, access}]` — GitLab's account≠access split), ideally in the same PR as their `acc_gitlab.peers` append. On the next switch the `gitlab-users` unit creates the account with a random throwaway password and fires `send_reset_password_instructions` (the set-your-own-password invite); **no account secret in git or sops**, name + password user-owned after creation. Memberships are asserted to the declared level every run — additive, undeclared ones left alone. Revoke = `enabled = false` (⇒ `state: blocked`, the reversible kill switch); user deletion destroys data and stays a deliberate human act.
- **Jellyfin — in the app:** root, its only administrator, makes the person an account of their own in the dashboard — a name and a password, Jellyfin's defaults for everything else — after their devices join `acc_jellyfin` (`app/jellyfin/README.md` «Access»). They change the password in their profile; nobody can reset their own, so root sets a forgotten one. Revoke = disable the account in the dashboard, which keeps its history.
- **Craig:** Discord OAuth — nothing to provision.
- **The D&D table's session notes:** a new player's Discord username and character go into the
  campaign's player rosters — the notes turn a username into a character only through them;
  where they are and how: `docs/dnd-pipeline/README.md`, «Operating notes».
- **SilverBullet — DECLARATIVE, through Authentik:** the person needs an Authentik account (`app/authentik/blueprints/50-accounts.yaml`, then Daniel's link — `app/authentik/README.md` §Accounts), their name in the `silverbullet` group (`60-silverbullet.yaml`), their devices in `acc_silverbullet` (which also opens the Authentik sign-in page, `acc_authentik` being computed from it) and their SilverBullet account in `hosts/msa2/silverbullet-users.nix` with the **same address, character for character**, their name added there to the `members` of each space they are to write in (an account that is no space's member opens none; a space's members are an access decision — `app/silverbullet/README.md`) — one MR. They sign in with their Authentik password and phone code; there is no SilverBullet password. Revoke = `enabled = false` in both files: SilverBullet's own session outlives Authentik's.

## 6. Verify — the gate
1. Each device resolves `<svc>.manamesh.org` (split-horizon) and loads it with **browser-trusted TLS** (LE wildcard, no warnings).
2. An out-group peer still **fails to connect** — access is the policy, not reachability (test both, ADR-0013).
3. The peers API shows the expected groups and sane client/OS versions (posture actually passing, not vacuously).

## 7. Lifecycle
- **Grant another service:** append the peer to that `acc_<svc>.peers` — a one-line PR, live within ~30 min. No re-key: declarative membership supersedes ADR-0013's "re-key to change tier" for friend capability.
- **Revoke one machine:** remove it from every `acc_*.peers` list (merge = access gone within ~30 min); then delete the peer (runtime act — same class as registration, ADR-0018) and drop its `frd_*` group + key + output in a cleanup PR.
- **Re-imaged / reset device, identity and access KEPT:** a wipe gives the device a fresh WireGuard identity, so it enrolls as a **new peer** — but the `data "netbird_peer"` lookups are **by name**, so giving the new peer the old name carries every `acc_*` grant across with **no PR and no config change**. Do NOT "revoke as above" first — that is the retire path below, and it throws away exactly what you are trying to keep. Measured live 2026-08-24 (Daniel's Pixel 6, 11 grants, zero diff):
  1. **Hold the applier before anything else:** `sudo manamesh-applier hold <why>` on forgebee (its README, «Stopping it: the hold»). A reset device re-enrolls under its default hostname, which may collide with a peer that already exists (a Pixel 6 comes back as `oriole` — *Robin's* peer name). While two peers share a name, that by-name lookup is ambiguous and a reconcile can write the WRONG id into her `acc_*` lists.
  2. The one-off key is spent, so re-mint it: `sudo manamesh-tofu apply -replace=netbird_setup_key.<x> -auto-approve` — run the `plan -replace=…` first and confirm it is **1 to add, 1 to destroy and nothing else**. Read the new value with `output -raw` (§2).
  3. **Park the old peer under another name** (`<name>-retired`) via the API — renamed, *not* deleted. It is the rollback until the new device is proven, and its name has to be free for step 5.
  4. Enroll (§3). The device lands **inert** — `All` + its `frd_*` group only — so the client reporting *0 of 0 peers* and no mesh DNS is CORRECT at this point, not a failed enrollment.
  5. Rename the new peer to the old name **by peer id, never by name** — the name is ambiguous right now, which is the whole reason for step 1. Guard the call on the target's groups being exactly `All,frd_*`.
  6. Release the hold and kick one reconcile (`sudo manamesh-applier release`, then `sudo systemctl start manamesh-reconcile`): it adds the new id to every `acc_*.peers` **and** strips the old peer in the same apply.
  7. Reconnect the client once (the Android DNS rule in §3), prove a mesh name loads, and only **then** delete the parked peer — guarded on name + `connected=false` + no `acc_*` groups.
- **Lost or retired device (access ends):** revoke as above, then delete the peer and drop its `frd_*` group + key + output in a cleanup PR. If the same *person* is getting a replacement machine instead, that is a fresh device: new `frd_*` group, new key, new PR-2.
  - **The revoke and the cleanup can be one change** — the lookup, every grant, the group, the key and its output — because tofu destroys the `frd_*` group with its peer still in it, leaving the peer in `All` alone; then delete the peer by id, refusing unless it still carries its name, reads offline and is in `All` alone (measured twice: meglaptop 2026-10-24, Kira's first PC 2026-11-13). A replacement's new identity can ride in that same change, so a machine that has passed to someone else loses its reach before the new one enrolls ([[kira-new-pc]]).
- **Friend leaves:** all their machines, same steps.

## Hard rules
- Friend keys: **one-off, one device, identity group only** — capability never rides `auto_groups` for friends.
- `frd_*` is never a policy source; friend capability is **declarative `acc_*.peers` only**.
- Posture stays on human `acc_*` policies, never on `srv_acc_*` (ADR-0013).
- No NetBird dashboard config — peer delete/rename are the only sanctioned runtime acts; everything else is the repo.
