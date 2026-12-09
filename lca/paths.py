"""Where the app keeps its private data, temp work files and outputs."""
import os
from pathlib import Path

APP_NAME = "LocalCareAssistant"


def app_data_dir() -> Path:
    override = os.environ.get("LCA_DATA_DIR")
    if override:
        d = Path(override)
    else:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        d = Path(base) / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def work_root() -> Path:
    return app_data_dir() / "work"


def output_root() -> Path:
    override = os.environ.get("LCA_OUTPUT_DIR")
    return Path(override) if override else Path.home() / "Documents" / "Local Care Assistant"


def output_dir(task: str) -> Path:
    d = output_root() / task
    d.mkdir(parents=True, exist_ok=True)
    return d
