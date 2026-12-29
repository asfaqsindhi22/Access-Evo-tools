"""Runs Ash's existing Visit Time Tracker program (copied unchanged in vendor/)
and gathers the counts for the result card."""
import collections
import datetime as dt

import openpyxl
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import reasons as rs
from .vendor import build_tracker as bt

MISSING_LOGS = {"No book-off", "No book-on", "No electronic log"}
NO_REASON = {"No reason found in notes", "No care notes written"}
BELOW = "Below minimum - reason needed"


class NoVisitsError(Exception):
    pass


@dataclass
class TrackerResult:
    out_path: Path
    calls_checked: int
    below_minimum: int
    missing_logs: int
    long_calls: int
    no_reason: int
    reasons: dict = field(default_factory=dict)
    cp_matched: int = 0
    renamed_because_locked: bool = False
    review: list = field(default_factory=list)
    categories: list = field(default_factory=list)


def report_filename(ems_title: str) -> str:
    dates = re.findall(r"(\d{2})/(\d{2})/(\d{4})", str(ems_title or ""))
    if not dates:
        raise ValueError("No date in EMS title")
    fmt = ["-".join(d) for d in dates[:2]]
    if len(fmt) == 1 or fmt[0] == fmt[1]:
        return f"Visit_Time_Tracker_Report_for_{fmt[0]}.xlsx"
    return f"Visit_Time_Tracker_Report_for_{fmt[0]}_to_{fmt[1]}.xlsx"


def _is_locked(path: Path) -> bool:
    existed = path.exists()
    try:
        with open(path, "a"):
            pass
    except PermissionError:
        return True
    if not existed:
        path.unlink(missing_ok=True)
    return False


def _free_path(out_dir: Path, name: str) -> tuple[Path, bool]:
    first = out_dir / name
    if not _is_locked(first):
        return first, False
    stem, suffix = first.stem, first.suffix
    n = 2
    while True:
        p = out_dir / f"{stem}_({n}){suffix}"
        if not _is_locked(p):
            return p, True
        n += 1


class NotATrackerError(Exception):
    """An attached 'previous report' is not a Visit Time Tracker workbook."""


def _latest_history_date(path: Path):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        if "History - Carers" not in wb.sheetnames and "Settings" not in wb.sheetnames:
            raise NotATrackerError(path.name)
        latest = None
        if "History - Carers" in wb.sheetnames:
            for (d,) in wb["History - Carers"].iter_rows(min_row=2, max_col=1, values_only=True):
                d = d.date() if hasattr(d, "date") else d
                if hasattr(d, "toordinal") and (latest is None or d > latest):
                    latest = d
        return latest
    finally:
        wb.close()


def pick_previous(uploads: list[Path], last: Path | None) -> tuple[Path | None, list[Path]]:
    """Which report carries Settings and the Reason Guide (the app's own last report, else the
    newest attached one), and which only add their History. Oldest history first."""
    dated = []
    for p in uploads:
        try:
            d = _latest_history_date(p)
        except NotATrackerError:
            raise
        except Exception:
            raise NotATrackerError(p.name) from None
        dated.append((d or dt.date.min, p))
    dated.sort(key=lambda x: x[0])
    ordered = [p for _, p in dated]
    if last is not None:
        return last, [p for p in ordered if p != last]
    if not ordered:
        return None, []
    return ordered[-1], ordered[:-1]


def run_tracker(ems_path: Path, cp_csv: Path | None, out_dir: Path, prev_tracker: Path | None,
                history: list[Path] = ()) -> TrackerResult:
    title, _raw, visits = bt.read_ems(str(ems_path))
    if not visits:
        raise NoVisitsError("No visits in the EMS export")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path, renamed = _free_path(out_dir, report_filename(title))

    captured = []
    categories = []
    original = bt.process
    lessons = rs.load_lessons()

    def capturing(visits, cp, st, guide):
        result = rs.process(original, visits, cp, st, guide, lessons)
        captured.append(result)
        categories[:] = [g[0] for g in guide] + [rs.NONE]
        return result

    bt.process = capturing
    try:
        info = bt.build(str(ems_path), str(cp_csv) if cp_csv else None, str(out_path),
                        str(prev_tracker) if prev_tracker else None,
                        [str(h) for h in history if h != prev_tracker])
    finally:
        bt.process = original

    vs = captured[-1]
    below = [v for v in vs if v["status"] == BELOW]
    return TrackerResult(
        out_path=out_path,
        calls_checked=sum(1 for v in vs if v["counted"]),
        below_minimum=len(below),
        missing_logs=sum(1 for v in vs if v["status"] in MISSING_LOGS),
        long_calls=sum(1 for v in vs if v.get("long_call")),
        no_reason=sum(1 for v in below if v.get("reason") in NO_REASON),
        reasons=dict(collections.Counter(v.get("reason", "") for v in below)),
        cp_matched=info.get("matched", 0),
        renamed_because_locked=renamed,
        review=rs.review_list(vs, lessons),
        categories=categories,
    )
