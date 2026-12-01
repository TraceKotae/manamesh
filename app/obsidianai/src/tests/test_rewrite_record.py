"""The rewrite's own record for the wall ([[hub-oai-listening-stage]], worker/rewrite_record.py):
one file the speech lane keeps, an entry per job, read by msa2's hoststats. What its reader
leans on: an entry is always its job's newest attempt, an old one ages out, the file is
replaced whole and never left half-written, and a file it cannot read starts again."""
import json

import rewrite_record


def _doc(path):
    with open(path) as fh:
        return json.load(fh)


def test_a_rewrite_begins_and_ends_under_its_job(tmp_path):
    path = tmp_path / "speech-rewrites.json"
    rewrite_record.began("j1", path=path, now=1000.0)
    assert _doc(path) == {"schema": "speech-rewrites/v1",
                          "rewrites": {"j1": {"began": 1000.0, "ended": None, "read": None}}}
    rewrite_record.ended("j1", rewrite_record.AS_WRITTEN, path=path, now=1012.5)
    assert _doc(path)["rewrites"]["j1"] == {"began": 1000.0, "ended": 1012.5, "read": "as written"}


def test_a_retry_begins_its_entry_again(tmp_path):
    # the reader holds `began` against the attempt's claim: an entry is the newest attempt's
    path = tmp_path / "speech-rewrites.json"
    rewrite_record.began("j1", path=path, now=1000.0)
    rewrite_record.ended("j1", rewrite_record.LISTENING, path=path, now=1010.0)
    rewrite_record.began("j1", path=path, now=1100.0)
    assert _doc(path)["rewrites"]["j1"] == {"began": 1100.0, "ended": None, "read": None}


def test_each_job_keeps_its_own_entry_for_an_hour(tmp_path):
    # a finished job stays on the wall's feed after the next one has begun
    path = tmp_path / "speech-rewrites.json"
    rewrite_record.began("old", path=path, now=1000.0)
    rewrite_record.began("j1", path=path, now=1000.0 + rewrite_record.KEEP_S - 5)
    assert set(_doc(path)["rewrites"]) == {"old", "j1"}
    rewrite_record.began("j2", path=path, now=1000.0 + rewrite_record.KEEP_S + 1)
    assert set(_doc(path)["rewrites"]) == {"j1", "j2"}


def test_the_file_is_replaced_whole(tmp_path):
    path = tmp_path / "speech-rewrites.json"
    rewrite_record.began("j1", path=path, now=1000.0)
    rewrite_record.ended("j1", rewrite_record.LISTENING, path=path, now=1001.0)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["speech-rewrites.json"]


def test_a_file_it_cannot_read_starts_again(tmp_path):
    path = tmp_path / "speech-rewrites.json"
    for bad in ("{half", "[]", '{"rewrites": "nope"}', '{"rewrites": {"x": {"began": "soon"}}}'):
        path.write_text(bad)
        rewrite_record.began("j1", path=path, now=1000.0)
        assert _doc(path)["rewrites"] == {"j1": {"began": 1000.0, "ended": None, "read": None}}


def test_an_end_without_its_beginning_is_kept_as_written(tmp_path):
    # began's write failed: the end still lands, without a `began` the reader could hold
    # against a claim — so the reader reads it as no entry, and the next write drops it
    path = tmp_path / "speech-rewrites.json"
    rewrite_record.ended("j1", rewrite_record.LISTENING, path=path, now=1000.0)
    assert _doc(path)["rewrites"]["j1"] == {"began": None, "ended": 1000.0, "read": "listening version"}
    rewrite_record.began("j2", path=path, now=1001.0)
    assert set(_doc(path)["rewrites"]) == {"j2"}


def test_a_write_that_fails_is_logged_and_swallowed(tmp_path, caplog):
    rewrite_record.began("j1", path=tmp_path / "missing" / "speech-rewrites.json", now=1000.0)
    assert "rewrite record for job j1 could not be written" in caplog.text
