# Declarative services — accounts & access (one-stop reference)

How people and their access are managed **as code** across the estate. Two independent
declarative surfaces compose into one **access matrix**; this doc is the map. Owned by ADR-0002
(approval-as-code) + ADR-0013 (role split). The procedural "how to onboard a device" companion is
`new-user-onboarding.md`; this is the conceptual/reference half.

## The access matrix — two halves, one PR
A person reaches a service **iff BOTH** hold:
1. **Mesh reach** — their device (peer) is in the service's `acc_<svc>.peers` list (`netbird/`) **and** passes the `acc_baseline` posture floor. *Reachability.*
2. **App account** — they have an entry in `hosts/msa2/<svc>-users.nix`. *Identity inside the app.*

Reach without an account = a login page they can't log into; an account without reach = an app they can't connect to. Default-deny means neither is implicit. Grant both in **one PR** (the onboarding §5 rule). Machine-to-machine access (`srv_acc_*`) is the same mesh model minus accounts + posture (ADR-0013).

## Half 1 — App accounts (`hosts/msa2/<svc>-users.nix`)
Three services are declarative today — **Nextcloud**, **Matrix**, **GitLab** — sharing ONE contract (ported unit-to-unit), differing only in the driver and a few app-specific knobs.

### The shared contract
- **oneshot systemd unit**, `RemainAfterExit = true` — a changed user list ⇒ a changed unit ⇒ re-runs on the next `nixos-rebuild switch`. Ordered `after` docker + the service pod.
- **Pod down / not yet healthy ⇒ SKIP** (exit 0). A failed unit *at switch time* would trip the deploy-loop rollback (#42), so convergence waits for the next switch. (That holds for a switch to a *new* generation. A switch onto the generation already running — a prose-only sha, a post-reboot finalize — no longer rolls back or quarantines since 2026-09-14: the failed unit reds the host by name, ADR-0020's amendment.) Each unit waits (generous bound) for an *installed/healthy* app, then runs once.
- **Ensure-exists + ASSERT — nothing else.** Creates missing accounts; re-asserts email / enabled / role / (GitLab) memberships every run.
- **Passwords are NEVER managed.** Creation sets a random throwaway and fires a *set-your-own-password* invite; the human owns their password (and display name) thereafter. **No account secret ever lives in git or sops.**
- **`enabled = false` = the declarative kill switch** — non-destructive + reversible (disable / lock / block). **No auto-delete:** dropping a list entry does nothing; destroying an account is a deliberate human act.
- **Failure posture:** create/assert failures are **FATAL** (unit fails ⇒ deploy loop rolls back). The welcome/reset **mail is the only NON-fatal step** — an SMTP hiccup must never quarantine a deploy.
- **Role split (ADR-0013):** humans stay app-unprivileged; box/infra admin is the separate `admin → hosts:22` grant, never conflated. Each installer/admin account (`admin` / `root` / `@svc-admin`) is **adopted in place**, never recreated.

**The driver pattern:** each unit pipes a small driver script into the *container's own interpreter* — the declared user list travels in as JSON; no per-run secret is minted (credentials per the table below).

### Per-service specifics
| | **Nextcloud** (`nextcloud-users.nix`) | **Matrix** (`matrix-users.nix`, ADR-0029) | **GitLab** (`gitlab-users.nix`) |
|---|---|---|---|
| Driver | `docker exec -u 33 nextcloud-app php occ` | `docker exec -i matrix-synapse python3 -` (loopback admin API) | `docker exec -i gitlab gitlab-rails runner -` (plain model code) |
| Credentials | none (occ is local) | one sops `@svc-admin` principal (fresh login token/run) | **none** — the runner has full model access |
| Create | `user:add --password-from-env` | `PUT /_synapse/admin/v2/users` | `User.new` + `assign_personal_namespace` + `save!` |
| Welcome | `occ user:welcome` | Forgot-password (Mailgun) | `send_reset_password_instructions` |
| Kill switch (`enabled=false`) | `user:disable` | admin-API `locked: true` | `user.block` (`state: blocked`) |
| Email | `user:setting … email` (dupes OK) | threepid replace — **must be UNIQUE** (reset resolves by address) | `user.email =` if declared — **must be UNIQUE** (GitLab validation) |
| Readiness wait | `occ status .installed` (≤600s) | `/health` (≤300s) | container `healthy` (≤1200s — the slowest boot) |
| App-specific dimension | groups (additive) | — | **account ≠ access** (below) |

### GitLab's extra dimension — account ≠ access
GitLab is the only one where having an account ≠ having access, so its unit also asserts:
- **Memberships** per user — `[{group|project, access}]` (e.g. `campaigns = owner`), set to the declared level every run, **additive** (undeclared memberships are left alone; un-granting is manual, like deletion).
- **Instance asserts** (idempotent, on switch) — signups OFF, private default visibility, `default_projects_limit = 0`, Auto DevOps off. The surface where imperative GitLab quietly rots between rebuilds.
- **Instance-wide OAuth apps** — public/PKCE clients (e.g. the `glab` CLI) asserted with a **stable uid**, so a rebuild reproduces the same `client_id` and the local `glab config set client_id …` stays valid.
- **Non-admin lockdown** — `projects_limit = 0` + `can_create_group = false` for friends; opt out per user with `unrestricted = true` (e.g. `daniel`). Touches only personal-namespace projects + top-level group creation, never group-Owner rights.
- Stay on **plain `User` / `Member` / `ApplicationSetting` model calls** — service objects flake in the rails runner (the Phase-5.2b lesson); REST only if unavoidable (which would reintroduce a credential).

## Half 2 — Mesh reach (`netbird/`, ADR-0002/0013)
A friend is a set of **machines (peers)**, never a NetBird user (setup keys only — no SSO/login). Per device:
- **Identity** — a `frd_<owner>_<machine>` group: the unit of per-machine revocation, never a policy source.
- **Capability** — append the enrolled peer to the service's **`acc_<svc>.peers`** list (`groups.tf`). This is the policy *source* (declarative membership; `auto_groups` can't retag an already-enrolled peer).
- **Policy** — `acc_<svc>_tcp` (one per capability/protocol, one-way, under the default-deny estate): `acc_<svc> → scar_<svc>:<port>`.
- **Posture** — human `acc_*` policies carry the **`acc_baseline`** floor (a non-EOL OS; a refused peer stays connected and receives no peers — `netbird/README.md` §The posture floor). Machine policies (`srv_acc_*`) stay posture-free.
- **DNS** rides along — `acc_<svc>` sits in the zone's `distribution_groups`.

### The two-PR flow (the approval gate, ADR-0002 amendment)
- **PR-1** — mint identity (`frd_*` group + a one-off setup key). Deliver the key out-of-band; the friend enrols their device (CLI setup-key path, no login ever).
- **PR-2** — grant capability (append the peer to `acc_<svc>.peers`) **and** add the app account (`<svc>-users.nix`). The reviewed PR-2 merge **is** the manual approval; between enrolment and merge the device is inert (default-deny). Live within ~30 min of merge.

For an already-enrolled friend, another service is just the PR-2 half (a peer append + an account entry). Device-side steps + field lessons live in `new-user-onboarding.md`.

## Operations cheat-sheet
| Goal | Account half | Mesh half |
|---|---|---|
| Onboard a person to a service | add entry to `<svc>-users.nix` | enrol device (PR-1) → append peer to `acc_<svc>.peers` (PR-2) |
| Grant an existing friend another service | add entry to that `<svc>-users.nix` | append peer to that `acc_<svc>.peers` |
| **Revoke** (reversible) | `enabled = false` | remove peer from `acc_<svc>.peers` (reach gone within ~30 min) |
| Revoke one machine | — | remove that peer from every `acc_*.peers` |
| **Destroy** (deliberate, manual) | delete the account (`occ user:delete` / synapse deactivate / `User#destroy`) | delete the peer + drop its `frd_*` group/key |

## Deploy + verify
Everything here ships through the GitOps loop (ADR-0018/0020): merge → the gate advances `deploy` → msa2 pulls + `nixos-rebuild switch` within minutes (the `<svc>-users` unit converges), and forgebee, the mesh's applier, applies `netbird/` on its 30-minute tick — `sudo systemctl start manamesh-reconcile` there applies it at once (ADR-0022; `netbird/README.md`, «The applier»). **Always verify after a switch** (the deploy-loop rule): the unit is green, the account exists/blocks as declared, and the estate is healthy — the loop rolls back *activation* failures but cannot see *post-start* breakage.

## Map
- Accounts: `hosts/msa2/{nextcloud,matrix,gitlab}-users.nix`
- Mesh: `netbird/{groups,policies,posture-checks,dns}.tf`
- Procedure + field lessons: `new-user-onboarding.md` · adding a *service*: `new-service-onboarding.md` · removing one: `service-offboarding.md`
- Decisions: ADR-0002 (approval-as-code), ADR-0013 (role split + access model), ADR-0029 (Matrix accounts)
