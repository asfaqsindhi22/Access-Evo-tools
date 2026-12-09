"""Runs Ash's existing Visit Time Tracker program (copied unchanged in vendor/)
and gathers the counts for the result card."""
import collections
import re
from dataclasses import dataclass, field
from pathlib import Path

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


def run_tracker(ems_path: Path, cp_csv: Path | None, out_dir: Path, prev_tracker: Path | None) -> TrackerResult:
    title, _raw, visits = bt.read_ems(str(ems_path))
    if not visits:
        raise NoVisitsError("No visits in the EMS export")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path, renamed = _free_path(out_dir, report_filename(title))

    captured = []
    original = bt.process

    def capturing(*a, **k):
        result = original(*a, **k)
        captured.append(result)
        return result

    bt.process = capturing
    try:
        info = bt.build(str(ems_path), str(cp_csv) if cp_csv else None, str(out_path),
                        str(prev_tracker) if prev_tracker else None)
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
    )
