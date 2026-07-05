"""Read-only Gmail client for the email_digest handler (ADR-0046 cycle 3).

Refetches the briefing message-ids the Kestra job file names, using the
gmail.READONLY refresh token — the scope split's whole point: this pod can
never modify, send, or trash mail; the modify token lives only in the Kestra
exec sandbox. Credentials arrive base64-encoded (the mailmesh sops
convention) via MAILMESH_{CLIENT_ID,CLIENT_SECRET,DIGEST_REFRESH_TOKEN}_B64.

Kept to what the handler needs: refresh-token -> access-token exchange,
messages.get(format=full), and best-effort text extraction from the MIME
tree (text/plain preferred, text/html stripped as the fallback). Retries
transient 429/5xx like the gmail-sort flow does.
"""
from __future__ import annotations

import base64
import html as html_mod
import logging
import os
import re
import time

import requests

logger = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"
API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"

# Staged bodies feed an LLM prompt, not an archive — cap each so one huge
# newsletter can't blow up the agent's context.
MAX_BODY_CHARS = 20_000

_RETRY_STATUSES = {429, 500, 502, 503, 504}


class MailmeshEnvError(RuntimeError):
    """The MAILMESH_*_B64 env vars are missing/empty (compose leaves them
    optional so a render gap degrades to a failing email job, not a dead pod)."""


def _b64_env(name: str) -> str:
    raw = os.environ.get(name, "").strip()
    if not raw:
        raise MailmeshEnvError(f"{name} is not set — cycle-3 wiring missing?")
    try:
        return base64.b64decode(raw).decode("utf-8").strip()
    except Exception as exc:  # noqa: BLE001 — one clear error either way
        raise MailmeshEnvError(f"{name} is not valid base64: {exc}") from exc


class GmailReadonly:
    def __init__(self, client_id: str, client_secret: str, refresh_token: str):
        self._client_id = client_id
        self._client_secret = client_secret
        self._refresh_token = refresh_token
        self._access_token: str | None = None
        self._token_expiry = 0.0
        self._session = requests.Session()

    @classmethod
    def from_env(cls) -> "GmailReadonly":
        return cls(
            _b64_env("MAILMESH_CLIENT_ID_B64"),
            _b64_env("MAILMESH_CLIENT_SECRET_B64"),
            _b64_env("MAILMESH_DIGEST_REFRESH_TOKEN_B64"),
        )

    # --- auth -------------------------------------------------------------

    def _token(self) -> str:
        if self._access_token and time.time() < self._token_expiry - 60:
            return self._access_token
        resp = self._session.post(
            TOKEN_URL,
            data={
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "refresh_token": self._refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        self._access_token = data["access_token"]
        self._token_expiry = time.time() + int(data.get("expires_in", 3600))
        return self._access_token

    # --- fetch ------------------------------------------------------------

    def get_message(self, message_id: str) -> dict:
        """messages.get format=full — the whole MIME tree, ids only ever come
        from our own manifest. Retries transient statuses briefly."""
        url = f"{API_BASE}/messages/{message_id}?format=full"
        for attempt in range(3):
            resp = self._session.get(
                url, headers={"Authorization": f"Bearer {self._token()}"}, timeout=30
            )
            if resp.status_code in _RETRY_STATUSES and attempt < 2:
                time.sleep(2 ** (attempt + 1))
                continue
            resp.raise_for_status()
            return resp.json()
        raise RuntimeError("unreachable")

    # --- MIME text extraction ----------------------------------------------

    @staticmethod
    def headers(msg: dict) -> dict:
        """Lower-cased header map from a format=full message."""
        return {
            h["name"].lower(): h.get("value", "")
            for h in msg.get("payload", {}).get("headers", [])
        }

    @classmethod
    def extract_text(cls, msg: dict) -> str:
        """Best-effort plain text of the body: walk the MIME tree, prefer
        text/plain, fall back to tag-stripped text/html. Truncated to
        MAX_BODY_CHARS — this feeds a summary, not an archive."""
        plains: list[str] = []
        htmls: list[str] = []

        def walk(part: dict) -> None:
            mime = part.get("mimeType", "")
            data = part.get("body", {}).get("data")
            if data:
                try:
                    text = base64.urlsafe_b64decode(data + "===").decode(
                        "utf-8", errors="replace"
                    )
                except Exception:  # noqa: BLE001 — skip an undecodable part
                    text = ""
                if text:
                    if mime.startswith("text/plain"):
                        plains.append(text)
                    elif mime.startswith("text/html"):
                        htmls.append(text)
            for sub in part.get("parts", []) or []:
                walk(sub)

        walk(msg.get("payload", {}))
        text = "\n".join(plains).strip()
        if not text and htmls:
            text = _strip_html("\n".join(htmls))
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        return text[:MAX_BODY_CHARS]


def _strip_html(markup: str) -> str:
    markup = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", markup)
    markup = re.sub(r"<[^>]+>", " ", markup)
    markup = html_mod.unescape(markup)
    markup = re.sub(r"[ \t]{2,}", " ", markup)
    return re.sub(r"\n{3,}", "\n\n", markup).strip()
