"""App settings: paths and choices only, never client or carer data."""
import json
from . import paths

DEFAULTS = {"branch": "All except Preston", "last_tracker": None, "signin_timeout_s": 600,
            "extra_allowed_hosts": [], "people_planner_url": None}


def _file():
    return paths.app_data_dir() / "settings.json"


def load_settings() -> dict:
    s = dict(DEFAULTS)
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            s.update({k: v for k, v in data.items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return s


def save_settings(d: dict) -> None:
    s = load_settings()
    s.update({k: v for k, v in d.items() if k in DEFAULTS})
    _file().write_text(json.dumps(s, indent=2), encoding="utf-8")
