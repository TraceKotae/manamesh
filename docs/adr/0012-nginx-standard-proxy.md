# 12. nginx is the standard reverse proxy and TLS terminator

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel
- Amended: 2026-06-09 — **monolith exception** for vendored bundled nginx (GitLab omnibus); see Decision.
- Amended: 2026-09-17 — **every estate nginx makes browsers re-check a page before reusing it**; see Decision. Proposed by the agent in the change that shipped it, for Daniel's call at merge ([[stale-page-shell]]).
- Amended: 2026-12-02 — **every estate nginx refuses a path written to be read two ways**; see Decision. The rule is Daniel's choice of 2026-11-30 (*"a"*), the plain backslash and imagegen's excuse his calls of 2026-12-02 (*"yes"*, *"yes as recommended"*) ([[nginx-ambiguous-paths-refused]]).

## Context

Several places call for HTTP reverse-proxying / TLS termination — the per-service pods (ADR-0003), in-house TLS (ADR-0006), and potentially future ingress or aggregation needs. Without a standard, each would invite its own choice (Caddy, Traefik, HAProxy, …), fragmenting config knowledge and the security surface.

## Decision

**Wherever a reverse proxy or TLS terminator is needed, use nginx.** No other proxy (Caddy, Traefik, HAProxy, …) is introduced unless a concrete need arises that nginx genuinely cannot meet — which would be its own ADR.

**Monolith exception — vendored bundled nginx (added 2026-06-09, Phase 5.2).** A few large applications ship their own bundled nginx that is impractical to unbundle (canonical case: **GitLab omnibus**, which packages nginx + Postgres + Redis + Gitaly + registry as one image). For these, the *bundled* nginx terminates the in-house `*.manamesh.org` wildcard (mounted read-only, ADR-0006) — it is **still nginx, still on our hardware, still the only TLS terminator for that pod**; we simply do not stand a *second*, separate nginx in front of it. The rule holds (nginx is the only proxy / TLS terminator); the only deviation is that the nginx is vendored inside the app image rather than a distinct sidecar container. Normal services keep the standard pattern (a separate nginx terminating the wildcard) — `app/hello` is the reference; GitLab is the first and (so far) only exception. A bundled component that is *not* nginx (e.g. an app shipping Apache/Caddy) would need its own ADR.

**Pages are always re-checked (added 2026-09-17).** Every estate nginx loads one http-level rule, [`modules/nginx-page-revalidate/page-revalidate.conf`](../../modules/nginx-page-revalidate/page-revalidate.conf). That covers each lane-2 nginx seat (mounted into `conf.d`) and each lane-1 container's `services.nginx` (included from `appendHttpConfig`). A page leaves with `Cache-Control: no-cache` and an `Expires` in the past, whatever the app sent, unless the app already forbids reuse (`no-store`, `no-cache`, `max-age=0`). "A page" means a navigation or any `text/html` response. When the app already forbids reuse, its header passes untouched. Fingerprinted assets, API calls and media keep the app's own caching. The reason: every image moves by press (ADR-0073), and a new image can rename the scripts its page loads. A browser that reuses an old page without asking then requests files that no longer exist, and the app never starts. That happened to ytqueue on 2026-09-17: YTPTube 2.6.7 had sent its page with a one-year lifetime. The rule, its build-time proof on both nginx lines, and the eval-time refusals that keep every seat on it live in [`modules/nginx-page-revalidate.nix`](../../modules/nginx-page-revalidate.nix).

**Paths read two ways are refused (added 2026-12-02).** nginx picks a location after decoding `%XX`, resolving `.` and `..` and merging `//`, and then hands the request on as it was sent, so a path can mean one thing to nginx and another to the program behind it. On 2026-11-30 three doors fell to that — Synapse's admin API behind Matrix's door, the model gateway's two paths, SilverBullet's setup wizard — and each was fixed on its own and keeps its own check ([[nginx-path-rules-estate]]). Under them, every estate nginx now answers 400, before a location is chosen, to a request whose path as sent (up to its query) holds:

- a `.` or `..` segment, each dot written plainly or as `%2e`, between slashes or backslashes written plainly or encoded;
- a backslash, plainly or as `%5c` — a browser never sends one, and a program that parses an address the way browsers do reads it as a slash;
- an encoded slash, `%2f`.

The rule is one file, [`modules/nginx-ambiguous-paths/refuse-ambiguous-paths.conf`](../../modules/nginx-ambiguous-paths/refuse-ambiguous-paths.conf), and it is the **first line of every server block**: a lane-2 server opens with `include refuse-ambiguous-paths.conf;`, which nginx reads beside its main config, where the seat mounts it; a lane-1 virtual host opens its extraConfig with the file's store path. It cannot load once per nginx as the page rule does, because nginx takes neither `if` nor `return` at http level (measured on 1.30.8, 2026-12-02). A door is excused from one shape only where its own clients are measured to send it, and only in [`modules/nginx-ambiguous-paths.nix`](../../modules/nginx-ambiguous-paths.nix), with the measurement: imagegen, from the encoded slash — ComfyUI's page puts a workflow's folder into one segment as `%2F`. Not refused: `//`, a letter or digit written as `%XX`, upper or lower case, and double encoding. Where one of those matters, the door's own exact rule refuses it, as the gateway's does. GitLab's bundled nginx keeps GitLab's own rules (Daniel, 2026-11-30: *"in as a read - without edits"*). The rule's proof on both nginx lines and the eval-time refusals that keep every server on it live in the module.

## Consequences

- One proxy to understand, configure, harden, and patch; every service's proxy config follows one mental model.
- Certificates come from `security.acme` (ADR-0006) and are mounted into nginx; nginx does **not** perform ACME itself, keeping issuance declarative and out of the containers.
- We forgo Caddy's automatic-HTTPS convenience and Traefik's dynamic Docker discovery; for a small, declaratively-defined service set, explicit nginx config is acceptable and more transparent.
- (2026-09-17) Every page visit costs one conditional request, the usual price of "re-check the page, cache the fingerprinted files". The rule cannot reach a page a browser already holds as fresh: a browser that cached a page before the rule keeps it until the page is reloaded once. A restored tab or a back/forward step may also show a stored page without asking, even under `no-cache`. A location that needs another policy declares its own `expires`, as hub and games already do.
- (2026-12-02) A client that sends a refused shape gets a 400 for it. msa2's logs held none but ComfyUI's encoded slash, which its door is excused from: about 1.17 million requests, read 2026-12-02 — the pods' from 2026-11-20, the lane-1 containers' from late October — where every other hit was the walk-arounds fired on 2026-11-30. A rare client those logs did not hold shows as a 400 for its path in its door's log. Every server block carries one more line, and the gate refuses a new one without it. The per-door refusals stay and are proven alone, with the rule's file empty in their harnesses; the rule is proven by a test of its own.

## Alternatives considered

- **Caddy** — automatic ACME is convenient, but duplicates the cert role we centralised in `security.acme` and adds a second proxy idiom.
- **Traefik** — strong for dynamic/auto-discovered fleets; unneeded for a fixed, declarative set and heavier to reason about.
- **Per-service ad-hoc choice** — rejected: fragments knowledge and the attack surface.
- (page caching, 2026-09-17) **Fix each app's headers where they are wrong** — rejected: the press moves every app, six estate pages were measured reusable without asking that day, and nothing would catch the next one.
- (page caching) **`no-store` on every page** — not chosen: it would also close the restored-tab gap, but it drops pages from the back/forward cache and gives up cheap revalidation; `no-cache` is the conventional page policy. `no-store` stays wherever an app already sends it.
- (page caching) **`Clear-Site-Data: "cache"` on a 404 for a missing script**, to heal a browser that already holds a stale page — not adopted: it needs a header line in every server block (nginx drops inherited `add_header` in any block that sets its own), and the only affected browsers found were Daniel's, which one reload heals.
- (ambiguous paths, 2026-12-02) **Fix each door alone** — what 2026-11-30 did, and those fixes stay; alone they leave the next door written to fall the same way, with nothing red.
- (ambiguous paths) **One http-level include, like the page rule** — not possible: nginx refuses `if` and `return` at http level, so a refusal needs a line in each server.
- (ambiguous paths) **Refuse `//` and letters written as `%XX` too** — not chosen, with the rule (Daniel, 2026-11-30): the gateway's exact rule refuses both on the one door where they mattered, and `//` was measured twice, on the static sites, from NixMain.
