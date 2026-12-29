"""Privacy housekeeping for every run (Ash's care-screen-privacy rules).

- The whole work folder is emptied at the start of each run.
- The run's own folder is deleted at the end, even if the run fails.
- An end-of-run record is written that holds no values: only the purpose,
  the types of data read, what was saved, and whether the folder is empty.
"""
import datetime as dt
import json
import shutil
import threading
import time
from pathlib import Path

from . import paths

DATA_KINDS = {"client names", "carer names", "visit times", "care notes", "funder", "contacts"}


def _remove(p: Path) -> None:
    for attempt in range(2):
        try:
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p)
            else:
                p.unlink()
            return
        except FileNotFoundError:
            return
        except OSError:
            if attempt == 1:
                raise
            time.sleep(1)  # antivirus or Excel may hold a file briefly on Windows


def purge_work_root() -> int:
    root = paths.work_root()
    root.mkdir(parents=True, exist_ok=True)
    entries = list(root.iterdir())
    for e in entries:
        _remove(e)
    return len(entries)


class TaskRun:
    def __init__(self, task: str, purpose: str):
        self.task = task
        self.purpose = purpose
        self.messages: list[str] = []
        self.data_types_read: list[str] = []
        self.saved: list[str] = []
        self.page_text_read_from_client_screens = False
        self.work_dir: Path | None = None
        self.record_path: Path | None = None
        self.work_folder_empty = True
        self.blocked_hosts: list[str] = []
        self.live_blocked = None   # the open browser's blocked-host set, read while running
        self.signed_in_event = threading.Event()  # set when Ash clicks "I've signed in"  # host names only, set by tasks that open the browser

    def __enter__(self) -> "TaskRun":
        self.started = dt.datetime.now()
        purge_work_root()
        self.work_dir = paths.work_root() / f"{self.task}-{self.started:%Y%m%d-%H%M%S}"
        self.work_dir.mkdir(parents=True)
        return self

    def note_read(self, kind: str) -> None:
        if kind not in DATA_KINDS:
            raise ValueError(f"Unknown data type: {kind}")
        if kind not in self.data_types_read:
            self.data_types_read.append(kind)

    def note_saved(self, desc: str) -> None:
        self.saved.append(desc)

    def progress(self, msg: str) -> None:
        self.messages.append(msg)

    def __exit__(self, exc_type, exc, tb) -> bool:
        try:
            if self.work_dir is not None:
                _remove(self.work_dir)
            empty = not any(paths.work_root().iterdir())
        except OSError:
            empty = False
        self.work_folder_empty = empty
        rec = {
            "task": self.task,
            "purpose": self.purpose,
            "started": self.started.isoformat(timespec="seconds"),
            "finished": dt.datetime.now().isoformat(timespec="seconds"),
            "outcome": "failed" if exc_type else "ok",
            # Only the type: exception messages can contain names or other data.
            "error_type": exc_type.__name__ if exc_type else None,
            "data_types_read": self.data_types_read,
            "saved": self.saved,
            "work_folder_empty": empty,
            "page_text_read_from_client_screens": self.page_text_read_from_client_screens,
        }
        d = paths.app_data_dir() / "run-records"
        d.mkdir(parents=True, exist_ok=True)
        self.record_path = d / f"{self.task}-{self.started:%Y%m%d-%H%M%S-%f}.json"
        self.record_path.write_text(json.dumps(rec, indent=2), encoding="utf-8")
        return False
