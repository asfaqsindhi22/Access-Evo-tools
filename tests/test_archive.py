import datetime as dt
import time

from lca import archive, paths

D = dt.date(2026, 12, 8)


def _files(tmp_path):
    e = tmp_path / "e.xlsx"; e.write_bytes(b"ems")
    n = tmp_path / "n.csv"; n.write_text("notes")
    return e, n


def test_archive_reused_same_dates_only(tmp_path):
    assert archive.saved("vtt", D, D) is None
    archive.store("vtt", D, D, *_files(tmp_path))
    got = archive.saved("vtt", D, D)
    assert got and got[0].read_bytes() == b"ems" and got[1].read_text() == "notes"
    assert got[0].parent == paths.app_data_dir() / "archive" / "vtt" / "2026-12-08_2026-12-08"
    assert archive.saved("vtt", D, D + dt.timedelta(days=1)) is None


def test_saved_at_text(tmp_path):
    archive.store("vtt", D, D, *_files(tmp_path))
    assert archive.saved_at("vtt", D, D) == time.strftime("%d/%m/%Y %H:%M", time.localtime())


def test_store_replaces_previous(tmp_path):
    archive.store("vtt", D, D, *_files(tmp_path))
    e2 = tmp_path / "e2.xlsx"; e2.write_bytes(b"new")
    archive.store("vtt", D, D, e2, tmp_path / "n.csv")
    assert archive.saved("vtt", D, D)[0].read_bytes() == b"new"
