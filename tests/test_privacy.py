import json
import pytest
from lca import paths
from lca.privacy import TaskRun, purge_work_root


def _records():
    d = paths.app_data_dir() / "run-records"
    return [json.loads(p.read_text()) for p in sorted(d.glob("*.json"))]


def test_enter_purges_leftovers():
    old = paths.work_root() / "old-run"
    old.mkdir(parents=True)
    (old / "x.csv").write_text("data")
    with TaskRun("t", "testing") as run:
        assert not old.exists()
        assert run.work_dir.is_dir()


def test_exit_deletes_and_records_ok():
    with TaskRun("t", "testing") as run:
        (run.work_dir / "f.csv").write_text("x")
        run.note_read("visit times")
        run.note_saved("out.xlsx in Documents")
    assert list(paths.work_root().iterdir()) == []
    rec = _records()[-1]
    assert rec["outcome"] == "ok" and rec["work_folder_empty"] is True
    assert rec["data_types_read"] == ["visit times"]
    assert rec["saved"] == ["out.xlsx in Documents"]
    for k in ["task", "purpose", "started", "finished", "error_type", "page_text_read_from_client_screens"]:
        assert k in rec


def test_taskrun_failure_still_purges():
    with pytest.raises(RuntimeError):
        with TaskRun("t", "testing") as run:
            (run.work_dir / "f.csv").write_text("x")
            raise RuntimeError("Test, Alpha missing")
    assert list(paths.work_root().iterdir()) == []
    rec = _records()[-1]
    assert rec["outcome"] == "failed" and rec["error_type"] == "RuntimeError"
    files = list((paths.app_data_dir() / "run-records").glob("*.json"))
    assert all("Alpha" not in f.read_text() for f in files)


def test_note_read_rejects_unknown_kind():
    with TaskRun("t", "testing") as run:
        with pytest.raises(ValueError):
            run.note_read("whatever")


def test_purge_returns_count():
    (paths.work_root() / "a").mkdir(parents=True)
    (paths.work_root() / "b.txt").write_text("x")
    assert purge_work_root() == 2
    assert list(paths.work_root().iterdir()) == []
