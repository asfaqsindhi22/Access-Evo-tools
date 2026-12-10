import builtins
import hashlib
from pathlib import Path

import openpyxl
import pytest

from lca.tracker.run import NoVisitsError, report_filename, run_tracker
from tests.fixtures.make_fixtures import STANDARD_EMS, TITLE, make_ems, standard_day

VENDOR = Path(__file__).parents[1] / "lca" / "tracker" / "vendor" / "build_tracker.py"


def test_vendor_hash_unchanged():
    h = hashlib.sha256(VENDOR.read_bytes()).hexdigest()
    assert h == "73fc14e641f322ba791ac189d3821a1f7e7ac5e9f3d43f0beb459f59ec9ec72b"


def test_report_filename_single_day():
    assert report_filename(TITLE) == "Visit_Time_Tracker_Report_for_08-12-2026.xlsx"


def test_report_filename_range():
    t = "EMS Analysis 01/11/2026 to 07/11/2026"
    assert report_filename(t) == "Visit_Time_Tracker_Report_for_01-11-2026_to_07-11-2026.xlsx"


def test_report_filename_no_date():
    with pytest.raises(ValueError):
        report_filename("EMS Analysis")


def test_run_tracker_counts(tmp_path):
    ems, cp = standard_day(tmp_path)
    out = tmp_path / "out"
    r = run_tracker(ems, cp, out, None)
    assert r.calls_checked == 4
    assert r.below_minimum == 2
    assert r.long_calls == 1
    assert r.no_reason == 1
    assert r.out_path.exists() and r.out_path.parent == out
    assert r.out_path.name == "Visit_Time_Tracker_Report_for_08-12-2026.xlsx"
    names = openpyxl.load_workbook(r.out_path, read_only=True).sheetnames
    for s in ["Carers to Call", "Dashboard", "Settings"]:
        assert s in names
    assert sum(r.reasons.values()) == r.below_minimum


def test_counts_match_raw_export(tmp_path):
    ems, cp = standard_day(tmp_path)
    r = run_tracker(ems, cp, tmp_path / "out", None)
    raw_below = sum(1 for row in STANDARD_EMS if round(row["em"] * 60) < 20)
    assert raw_below == r.below_minimum


def test_previous_tracker_carries_settings(tmp_path):
    ems, cp = standard_day(tmp_path)
    first = run_tracker(ems, cp, tmp_path / "out1", None)
    wb = openpyxl.load_workbook(first.out_path)
    wb["Settings"]["B5"] = None
    wb.save(first.out_path)
    second = run_tracker(ems, cp, tmp_path / "out2", first.out_path)
    assert second.calls_checked == 4


def test_empty_ems_reports_no_visits(tmp_path):
    ems = make_ems(tmp_path / "ems.xlsx", TITLE, [])
    out = tmp_path / "out"
    with pytest.raises(NoVisitsError):
        run_tracker(ems, None, out, None)
    assert not out.exists() or list(out.iterdir()) == []


def test_output_locked_uses_suffix(tmp_path, monkeypatch):
    ems, cp = standard_day(tmp_path)
    out = tmp_path / "out"
    target = str(out / "Visit_Time_Tracker_Report_for_08-12-2026.xlsx")
    real_open = builtins.open

    def fake_open(file, mode="r", *a, **k):
        if str(file) == target and "a" in mode:
            raise PermissionError("locked")
        return real_open(file, mode, *a, **k)

    monkeypatch.setattr(builtins, "open", fake_open)
    r = run_tracker(ems, cp, out, None)
    assert r.out_path.name == "Visit_Time_Tracker_Report_for_08-12-2026_(2).xlsx"
    assert r.renamed_because_locked is True


def _day(tmp_path, ddmmyyyy):
    rows = [dict(r, date=ddmmyyyy) for r in STANDARD_EMS]
    title = f"EMS Analysis - Detail - {ddmmyyyy} to {ddmmyyyy}"
    return make_ems(tmp_path / f"ems_{ddmmyyyy.replace('/', '')}.xlsx", title, rows)


def _history_dates(path):
    ws = openpyxl.load_workbook(path, read_only=True)["History - Carers"]
    out = set()
    for r in ws.iter_rows(min_row=2, max_col=1, values_only=True):
        if r[0]:
            out.add(r[0].date() if hasattr(r[0], "date") else r[0])
    return {d.strftime("%d/%m") for d in out}


def test_older_reports_add_their_history(tmp_path):
    """Ash attaches earlier reports made outside the app: their History is merged in (no duplicates)."""
    a = run_tracker(_day(tmp_path, "06/12/2026"), None, tmp_path / "a", None)
    b = run_tracker(_day(tmp_path, "07/12/2026"), None, tmp_path / "b", None)
    c = run_tracker(_day(tmp_path, "08/12/2026"), None, tmp_path / "c", b.out_path, history=[a.out_path, b.out_path])
    assert _history_dates(c.out_path) == {"06/12", "07/12", "08/12"}


def test_pick_previous_prefers_newest_report(tmp_path):
    from lca.tracker.run import pick_previous
    a = run_tracker(_day(tmp_path, "06/12/2026"), None, tmp_path / "a", None)
    b = run_tracker(_day(tmp_path, "07/12/2026"), None, tmp_path / "b", None)
    prev, hist = pick_previous([a.out_path, b.out_path], last=None)
    assert prev == b.out_path and hist == [a.out_path]
    prev, hist = pick_previous([a.out_path], last=b.out_path)
    assert prev == b.out_path and hist == [a.out_path]


def test_not_a_tracker_is_refused(tmp_path):
    from lca.tracker.run import NotATrackerError, pick_previous
    other = tmp_path / "x.xlsx"
    wb = openpyxl.Workbook(); wb.active.title = "Sheet1"; wb.save(other)
    with pytest.raises(NotATrackerError):
        pick_previous([other], last=None)
