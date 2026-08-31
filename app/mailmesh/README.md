# Runbook — mailmesh Google credentials (mint, verify, rotate, revoke)

The one-time (and rotation) procedure behind ADR-0046. Produces: a Google OAuth **client id +
secret** and **three refresh tokens** (`gmail.modify` for the Kestra sort flow, `gmail.readonly` for
the obsidianai digest handler, `calendar.readonly` for the calendar-agenda briefing source — mint it
with the same helper, scope swapped; ⭐ the Calendar API must be ENABLED in the project first, else
the verify 403s). Everything here happens in a browser + a local terminal; the estate only
ever sees the results via sops (`app/mailmesh/secrets.yaml`).

> The **morning briefing** the digest token feeds (sections, assembler, TTS delivery, and the
> add-a-source recipe) has its own runbook: `docs/runbook-briefing.md`.

⭐ **Secret handling:** plaintext must never touch the repo working tree — not even gitignored
(`.gitignore` is a boundary for neither a commit nor a cloud sync); see
[the sops runbook](../../docs/runbook-sops.md). Run the helper somewhere else
(`/tmp`, the Claude session scratchpad) and hand the values to the estate session for sops-encryption
(a NEW sops file is encrypt-only → no YubiKey touch needed).

## 1. One-time Google Cloud setup (~10 min, browser)

All under <https://console.cloud.google.com> with `daniel@example.org`:

1. **Project**: create one (name/id: `mailmesh`). Everything below lives in it.
2. **Enable the Gmail API**: APIs & Services → Library → "Gmail API" → Enable.
3. **OAuth consent screen** (a.k.a. "Google Auth Platform" — console names drift; the goals don't):
   - User type / audience: **External**.
   - App name `mailmesh`, support + developer contact = your address. Skip branding, skip the scopes
     page (scopes are requested at mint time), no test users needed.
   - ⭐ **Publishing status: PUBLISH TO PRODUCTION** (Audience page → "Publish app"). This is the
     load-bearing click: a client left in *Testing* mints refresh tokens that self-destruct after
     **7 days**. Published-but-unverified is the intended end state for a personal single-user client
     — verification is for distribution, not for consenting to your own app.
4. **OAuth client**: APIs & Services → Credentials → Create credentials → OAuth client ID → type
   **Desktop app**, name `mailmesh-desktop`. Copy the **client id** and **client secret**.

Expected consent-time UX (both mints): a "Google hasn't verified this app" interstitial — click
**Advanced → Go to mailmesh (unsafe)**. That warning is the accepted cost of an unverified restricted
scope (`gmail.*`); it appears at consent only, never during flow runs. (The 100-user cap on unverified
apps is irrelevant at N=1.)

## 2. Mint the two refresh tokens (~5 min, terminal)

Save as `mint-gmail-token.py` in a **non-synced** dir and run it twice — it starts a loopback listener,
opens the consent URL, catches the redirect, swaps the code for tokens, and self-verifies with
`users.getProfile` so you know the token works before it goes anywhere near sops:

```python
#!/usr/bin/env python3
"""Mint a Gmail OAuth refresh token via the loopback flow (stdlib only).

usage: python3 mint-gmail-token.py CLIENT_ID CLIENT_SECRET modify|readonly
"""
import http.server, json, secrets, sys, urllib.parse, urllib.request, webbrowser

cid, csec, kind = sys.argv[1], sys.argv[2], sys.argv[3]
scope = {"modify": "https://www.googleapis.com/auth/gmail.modify",
         "readonly": "https://www.googleapis.com/auth/gmail.readonly"}[kind]
state, code = secrets.token_urlsafe(16), None

class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        global code
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        ok = q.get("state", [""])[0] == state and "code" in q
        if ok: code = q["code"][0]
        self.send_response(200); self.end_headers()
        self.wfile.write(b"mailmesh: token minted, close this tab." if ok else b"bad request")
    def log_message(self, *a): pass

srv = http.server.HTTPServer(("127.0.0.1", 0), H)
redirect = f"http://127.0.0.1:{srv.server_port}"
url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
    "client_id": cid, "redirect_uri": redirect, "response_type": "code",
    "scope": scope, "access_type": "offline", "prompt": "consent", "state": state})
print("consent URL (opening browser):\n" + url)
webbrowser.open(url)
while code is None: srv.handle_request()

tok = json.load(urllib.request.urlopen(urllib.request.Request(
    "https://oauth2.googleapis.com/token",
    data=urllib.parse.urlencode({"code": code, "client_id": cid, "client_secret": csec,
        "redirect_uri": redirect, "grant_type": "authorization_code"}).encode())))
prof = json.load(urllib.request.urlopen(urllib.request.Request(
    "https://gmail.googleapis.com/gmail/v1/users/me/profile",
    headers={"Authorization": "Bearer " + tok["access_token"]})))
print(f"\nverified: {prof['emailAddress']} ({prof['messagesTotal']} messages), scope={kind}")
print("\nREFRESH TOKEN (-> sops, base64):\n" + tok["refresh_token"])
```

```sh
python3 mint-gmail-token.py "$CLIENT_ID" "$CLIENT_SECRET" modify    # -> mailmesh_sort_refresh_token
python3 mint-gmail-token.py "$CLIENT_ID" "$CLIENT_SECRET" readonly  # -> mailmesh_digest_refresh_token
```

⭐ The `modify` consent screen lists broad permissions ("Read, compose, and send emails…") — that is
Google's wording for `gmail.modify`, the narrowest scope that can archive/re-label (no
label-write-only scope exists). The estate flow never sends; ADR-0046 documents where that bound is
enforced.

Notes: `prompt=consent` + `access_type=offline` force a refresh token on every mint; the second mint
does **not** invalidate the first (Google keeps up to 50 live refresh tokens per client-user). The
loopback `http://127.0.0.1:<port>` redirect needs no pre-registration on a Desktop client (the old
`oob` flow is dead — don't follow pre-2022 tutorials).

## 3. Into sops

Hand these five values to the estate session (scratchpad, plaintext): client id, client secret, both
refresh tokens, and (cycle 3) the `campaigns/obsidianbuddy` Maintainer project token for the digest
enqueue. They land **base64-encoded** in `app/mailmesh/secrets.yaml` as `mailmesh_google_client_id`,
`mailmesh_google_client_secret`, `mailmesh_sort_refresh_token`, `mailmesh_digest_refresh_token`,
`mailmesh_obsidianbuddy_token` (Kestra decodes `SECRET_*` natively; the obsidianai handler decodes its
own — one storage convention, ADR-0046). Consumer wiring: kestra's pod env in
`hosts/msa2/services.nix`; obsidianai reads its three from **its own container envelope**
(`app/obsidianai/secrets-container.yaml`, decrypted inside the lane-1 container, since
2026-08-30) — ⚠ so `mailmesh_google_client_id` + `_secret` are encrypted TWICE for good
(kestra here, obsidianai there): a rotation edits both files. `mailmesh_digest_refresh_token`
lives ONLY in obsidianai's envelope now (its key here is a stale copy nothing reads — drop it at
the next attended sops session).

## 4. Keeping it alive / killing it

- **Liveness**: every flow run refreshes an access token, which resets Google's 6-month
  refresh-token inactivity clock — no keepalive needed while the flows exist. If the flows are ever
  paused > ~5 months, expect a re-mint.
- **Failure signature**: `invalid_grant` on the token refresh = the refresh token is dead (revoked,
  6-month idle, or a Testing-mode client — see §1 step 3). The sort flow surfaces this via
  matrix-notify. Fix = re-run §2 for that scope, re-encrypt the one sops key, deploy.
- **Rotate**: mint a new token (§2), swap the sops value, deploy, then revoke the old grant (below).
  Zero-downtime; both tokens are valid during the swap.
- **Revoke everything** (kill switch): <https://myaccount.google.com/permissions> → `mailmesh` →
  Remove access. Both refresh tokens die instantly; the estate keeps only dead ciphertext. (Deleting
  the GCP OAuth client achieves the same from the other side.)
