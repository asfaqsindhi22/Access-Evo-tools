import os
import pytest

@pytest.fixture(autouse=True)
def _isolated_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("LCA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LCA_OUTPUT_DIR", str(tmp_path / "out"))
    if os.path.exists("/opt/pw-browsers/chromium") and not os.environ.get("LCA_CHROMIUM_PATH"):
        monkeypatch.setenv("LCA_CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    yield
