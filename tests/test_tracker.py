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
