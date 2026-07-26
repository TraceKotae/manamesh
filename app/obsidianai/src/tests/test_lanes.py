"""Two serial worker lanes over the one SQLite queue (ADR-0055).

The transcription lane (transcribe + create_room) claims only its own job
types, so a voice message keeps transcribing while a multi-hour claude-lane
job (recording notes, a long chat turn) holds the other lane. Everything here
drives the type-filtered claim path: DB layer, the /jobs/pending endpoint's
`types` param, and the worker client's query-string encoding.

Hermetic: real aiosqlite on a tmp file via asyncio.run (the suite's
no-pytest-asyncio convention, close guaranteed — the 2026-07-22 CI hang), and
a stub session object for the API client (no network).
"""
import asyncio
import types as types_mod
from contextlib import asynccontextmanager

from api_client import Bee1Client
from db.database import Database

TRANSCRIBE_LANE = ["transcribe", "create_room"]


def _run(coro):
    return asyncio.run(coro)


@asynccontextmanager
async def _fresh_db(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    await db.init()
    try:
        yield db
    finally:
        await db.close()


# --- DB layer: type-filtered FIFO ---


def test_get_pending_job_filters_by_types(tmp_path):
    async def go():
        async with _fresh_db(tmp_path) as db:
            conv = await db.create_conversation()
            j_claude = await db.create_job(conv.id, "ask_claude", {"text": "hi"})
            j_voice = await db.create_job(
                conv.id, "transcribe", {"audio_filename": "a.ogg"}
            )
            j_room = await db.create_job(conv.id, "create_room", {"text": "x"})

            # No filter keeps the global FIFO: oldest job of any type.
            assert (await db.get_pending_job()).id == j_claude.id

            # The transcription lane sees only its own types — the older
            # ask_claude job does not block it — and is FIFO within the lane.
            assert (await db.get_pending_job(TRANSCRIBE_LANE)).id == j_voice.id
            await db.claim_job(j_voice.id)
            assert (await db.get_pending_job(TRANSCRIBE_LANE)).id == j_room.id

            # The claude lane never sees transcription-lane types.
            assert (
                await db.get_pending_job(["ask_claude", "recording_notes"])
            ).id == j_claude.id
    _run(go())


def test_empty_lane_gets_none_while_other_lane_has_work(tmp_path):
    async def go():
        async with _fresh_db(tmp_path) as db:
            conv = await db.create_conversation()
            await db.create_job(
                conv.id, "recording_notes", {"job_file": "x"}, vault_id="avernus"
            )
            assert await db.get_pending_job(TRANSCRIBE_LANE) is None
    _run(go())


# --- API endpoint: comma-separated `types` param ---


def _request_for(db):
    """Minimal stand-in for a FastAPI Request: the endpoint only reads
    request.app.state.db."""
    return types_mod.SimpleNamespace(
        app=types_mod.SimpleNamespace(
            state=types_mod.SimpleNamespace(db=db)
        )
    )


def test_pending_endpoint_filters_by_types_param(tmp_path):
    from api.router import get_pending_job as endpoint

    async def go():
        async with _fresh_db(tmp_path) as db:
            conv = await db.create_conversation()
            await db.create_job(conv.id, "ask_claude", {"text": "hi"})
            j_voice = await db.create_job(
                conv.id, "transcribe", {"audio_filename": "a.ogg"}
            )
            request = _request_for(db)

            resp = await endpoint(request, types="transcribe,create_room")
            assert resp.id == j_voice.id
            assert resp.type == "transcribe"

            # Omitted param keeps the unfiltered global FIFO.
            resp = await endpoint(request)
            assert resp.type == "ask_claude"

            # A lane with nothing pending gets the usual 204, even though
            # the other lane has work.
            await db.claim_job(j_voice.id)
            resp = await endpoint(request, types="transcribe,create_room")
            assert resp.status_code == 204
    _run(go())


# --- Worker client: query-string encoding ---


class _Resp:
    status_code = 204

    def raise_for_status(self):
        pass

    def json(self):  # pragma: no cover — 204 short-circuits before json()
        return None


class _Session:
    def __init__(self):
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        return _Resp()


def test_client_sends_types_as_comma_param():
    client = Bee1Client("http://bee1:8100")
    client.session = _Session()

    assert client.get_pending_job(("transcribe", "create_room")) is None
    assert client.get_pending_job() is None

    (url_lane, params_lane), (url_all, params_all) = client.session.calls
    assert url_lane.endswith("/jobs/pending")
    assert params_lane == {"types": "transcribe,create_room"}
    # No lane filter -> no param, so the backend keeps the global FIFO.
    assert url_all.endswith("/jobs/pending")
    assert params_all is None
