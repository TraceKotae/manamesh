import logging

import requests

logger = logging.getLogger(__name__)


class Bee1Client:
    def __init__(self, base_url: str, timeout: int = 10) -> None:
        self.session = requests.Session()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    # --- Jobs ---

    def get_pending_job(
        self, types: tuple[str, ...] | None = None, *,
        vaults: tuple[str, ...] | None = None,
        not_vaults: tuple[str, ...] | None = None,
        free_conversations: bool = False,
    ) -> dict | None:
        """Oldest pending job, restricted to `types` when given — each worker
        lane polls with its own job-type set (ADR-0055) — and, for the claude
        lane's loops, to `vaults` or away from `not_vaults`, passing over a
        conversation whose run is still open (ADR-0095 §7)."""
        params = {}
        if types:
            params["types"] = ",".join(types)
        if vaults is not None:
            params["vaults"] = ",".join(vaults)
        if not_vaults:
            params["not_vaults"] = ",".join(not_vaults)
        if free_conversations:
            params["free_conversations"] = "true"
        params = params or None
        try:
            resp = self.session.get(
                f"{self.base_url}/jobs/pending",
                params=params,
                timeout=self.timeout,
            )
            if resp.status_code == 204:
                return None
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException:
            logger.exception("Failed to get pending job")
            return None

    def claim_job(self, job_id: str) -> bool:
        try:
            resp = self.session.post(
                f"{self.base_url}/jobs/{job_id}/claim", timeout=self.timeout
            )
            if resp.status_code == 409:
                logger.warning("Job %s already claimed", job_id)
                return False
            resp.raise_for_status()
            return True
        except requests.RequestException:
            logger.exception("Failed to claim job %s", job_id)
            return False

    def create_recording_job(
        self, vault_id: str, job_type: str, payload: dict
    ) -> dict:
        """Ask the backend to enqueue a recording job (it owns the conversation,
        dedup, and escalation). Returns the backend's
        {'status': 'created'|'exists'|'escalated', 'job_id'?, 'failed_attempts'}.
        On any transport failure returns {'status': 'error'} so the scanner
        simply skips this file and retries next cycle."""
        try:
            resp = self.session.post(
                f"{self.base_url}/jobs/recording",
                json={
                    "vault_id": vault_id,
                    "job_type": job_type,
                    "payload": payload,
                },
                timeout=self.timeout,
            )
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException:
            logger.exception(
                "Failed to enqueue recording job %s/%s", vault_id, job_type
            )
            return {"status": "error"}

    def complete_job(self, job_id: str, result: dict) -> None:
        try:
            resp = self.session.post(
                f"{self.base_url}/jobs/{job_id}/complete",
                json={"result": result},
                timeout=30,
            )
            resp.raise_for_status()
        except requests.RequestException:
            logger.exception("Failed to complete job %s", job_id)
            raise

    def fail_job(self, job_id: str, error: str) -> None:
        try:
            resp = self.session.post(
                f"{self.base_url}/jobs/{job_id}/fail",
                json={"error": error},
                timeout=self.timeout,
            )
            resp.raise_for_status()
        except requests.RequestException:
            logger.exception("Failed to report job %s failure", job_id)

    def post_answer(self, job_id: str, text: str) -> bool:
        """An answer of a run that stays open (ADR-0095 §7), into its job's room now. False when the
        answer did not reach the room — its text then comes with the job's end."""
        try:
            resp = self.session.post(
                f"{self.base_url}/jobs/{job_id}/answer",
                json={"text": text},
                timeout=30,
            )
            resp.raise_for_status()
            return bool(resp.json().get("posted"))
        except (requests.RequestException, ValueError):
            logger.exception("Failed to post an answer of job %s while its run stays open", job_id)
            return False

    # --- Conversations ---

    def get_conversation(self, conv_id: str) -> dict | None:
        try:
            resp = self.session.get(
                f"{self.base_url}/conversations/{conv_id}", timeout=self.timeout
            )
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException:
            logger.exception("Failed to get conversation %s", conv_id)
            return None

    # --- Messages ---

    def create_message(self, message: dict) -> dict | None:
        try:
            resp = self.session.post(
                f"{self.base_url}/messages",
                json=message,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException:
            logger.exception("Failed to create message")
            return None

    # --- Vault ---

    def search_vault(self, query: str, vault_id: str | None = None) -> list[dict]:
        """Search the FTS5 vault index. If `vault_id` is given, results
        are scoped to that vault; if omitted, the legacy global search
        is used (still works because phase 0's default behavior is
        cross-vault search when no vault_id filter is set)."""
        params = {"q": query}
        if vault_id is not None:
            params["vault_id"] = vault_id
        try:
            resp = self.session.get(
                f"{self.base_url}/vault/search",
                params=params,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException:
            logger.exception("Failed to search vault")
            return []

    def trigger_reindex(self, vault_id: str | None = None) -> None:
        """Trigger a reindex on bee1. If `vault_id` is given, only that
        vault is reindexed; otherwise all vaults."""
        params = {}
        if vault_id is not None:
            params["vault_id"] = vault_id
        try:
            resp = self.session.post(
                f"{self.base_url}/vault/reindex",
                params=params,
                timeout=60,
            )
            resp.raise_for_status()
        except requests.RequestException:
            logger.exception("Failed to trigger reindex")

    # --- Worker heartbeat ---

    def send_heartbeat(self) -> None:
        try:
            resp = self.session.post(
                f"{self.base_url}/worker/heartbeat", timeout=5
            )
            resp.raise_for_status()
        except requests.RequestException:
            logger.warning("Failed to send heartbeat")

    # --- Notifications ---

    def send_notification(
        self, message: str, vault_ids: list[str] | None = None
    ) -> None:
        """Send a text notification via the bee1 API — to all orchestrator
        rooms by default, or only to the named profiles' rooms (e.g.
        vault_ids=['daily'] for the morning briefing, ADR-0046)."""
        body: dict = {"message": message}
        if vault_ids is not None:
            body["vault_ids"] = vault_ids
        try:
            resp = self.session.post(
                f"{self.base_url}/notify", json=body, timeout=self.timeout,
            )
            resp.raise_for_status()
        except requests.RequestException:
            logger.warning("Failed to send notification: %s", message[:80])

    def send_audio_notification(
        self, file_path: str, description: str,
        vault_ids: list[str] | None = None,
    ) -> bool:
        """Have the bot post an audio file (m.audio) to orchestrator rooms —
        the spoken morning briefing (ADR-0046). file_path must be on the
        shared /data volume (worker and backend share the container FS).
        Returns False on any failure (callers treat audio as best-effort)."""
        body: dict = {"file_path": file_path, "description": description}
        if vault_ids is not None:
            body["vault_ids"] = vault_ids
        try:
            resp = self.session.post(
                f"{self.base_url}/notify-audio", json=body, timeout=60,
            )
            resp.raise_for_status()
            return bool(resp.json().get("ok"))
        except requests.RequestException:
            logger.warning("Failed to send audio notification: %s", file_path)
            return False
