"""Local archive of downloaded source files (design §9): kept on this laptop only,
so a re-run of the same dates needs no download."""
import datetime as dt
import shutil
import time
from pathlib import Path

from . import paths

EMS_NAME = "EMSAnalysis.xlsx"
NOTES_NAME = "CarePlanningNotes.csv"


def folder(task: str, start: dt.date, end: dt.date) -> Path:
    return paths.app_data_dir() / "archive" / task / f"{start:%Y-%m-%d}_{end:%Y-%m-%d}"


def saved(task: str, start: dt.date, end: dt.date) -> tuple[Path, Path] | None:
    d = folder(task, start, end)
    ems, notes = d / EMS_NAME, d / NOTES_NAME
    return (ems, notes) if ems.exists() and notes.exists() else None


def saved_at(task: str, start: dt.date, end: dt.date) -> str | None:
    got = saved(task, start, end)
    if not got:
        return None
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(min(p.stat().st_mtime for p in got)))


def store(task: str, start: dt.date, end: dt.date, ems: Path, notes: Path) -> tuple[Path, Path]:
    d = folder(task, start, end)
    d.mkdir(parents=True, exist_ok=True)
    out = (d / EMS_NAME, d / NOTES_NAME)
    for src, dst in zip((ems, notes), out):
        if Path(src).resolve() != dst.resolve():
            tmp = dst.with_suffix(dst.suffix + ".part")
            shutil.copyfile(src, tmp)
            tmp.replace(dst)
    return out
