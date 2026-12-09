import os
from pathlib import Path
from lca import paths, settings

def test_defaults_when_no_file():
    assert settings.load_settings() == settings.DEFAULTS

def test_save_then_load_roundtrip():
    settings.save_settings({"branch": "Coventry"})
    s = settings.load_settings()
    assert s["branch"] == "Coventry"
    assert s["last_tracker"] is None and s["signin_timeout_s"] == 600

def test_output_dir_created():
    d = paths.output_dir("Visit Time Tracker")
    assert d.is_dir()
    assert d.parent == Path(os.environ["LCA_OUTPUT_DIR"])

def test_corrupt_settings_falls_back():
    f = paths.app_data_dir() / "settings.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("{not json")
    assert settings.load_settings() == settings.DEFAULTS

def test_work_root_under_app_data():
    assert paths.work_root() == paths.app_data_dir() / "work"
