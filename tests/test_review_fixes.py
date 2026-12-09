"""Tests for the final-review fix pass. Each one failed before its fix."""
import json
import threading
import time
import tomllib
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient

from lca import app as appmod, jobs, paths
from lca.evo import session as S
from lca.privacy import TaskRun

ROOT = Path(__file__).parents[1]


# Critical 1: zoneinfo needs tzdata on Windows
def test_tzdata_is_a_dependency():
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    assert any(d.split(">")[0].split("=")[0].strip() == "tzdata" for d in deps)


# Important 2: browser profile must not keep page data; uninstall removes it
def test_clean_profile_keeps_cookies_only(tmp_path):
    prof = tmp_path / "profile"
    for rel in ["Default/Cache/data_0", "Default/Code Cache/js/x", "Default/IndexedDB/x/y", "Default/Local Storage/leveldb/1",
                "Default/Session Storage/1", "Default/Service Worker/x", "Default/History", "Default/Network/Cookies",
                "Default/Cookies", "Crashpad/reports/x.dmp", "Default/blob_storage/x", "Default/GPUCache/x"]:
        p = prof / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
    S.clean_profile(prof)
    left = sorted(str(p.relative_to(prof)).replace("\\", "/") for p in prof.rglob("*") if p.is_file())
    assert left == ["Default/Cookies", "Default/Network/Cookies"]


def test_uninstall_removes_browser_profile():
    iss = (ROOT / "installer" / "LocalCareAssistant.iss").read_text()
    section = iss.split("[UninstallDelete]")[1].split("\n[")[0]
    assert "LocalCareAssistant\\browser-profile" in section


# Important 1: downloads land in the given folder (inside the work folder)
def test_open_session_downloads_go_to_given_dir(tmp_path, monkeypatch):
    seen = {}

    class FakeChromium:
        def launch_persistent_context(self, user_data_dir, **kw):
            seen.update(kw)
            raise RuntimeError("stop")

    class FakePW:
        chromium = FakeChromium()
        def stop(self): pass

    class Starter:
        def start(self): return FakePW()

    monkeypatch.setattr(S, "sync_playwright", lambda: Starter())
    with pytest.raises(RuntimeError):
        S.open_session(headless=True, downloads_dir=tmp_path / "dl")
    assert Path(seen["downloads_path"]) == tmp_path / "dl"


# Important 5: host check and per-launch token on /api
@pytest.fixture
def tokened():
    appmod.configure(token="secret-token")
    yield TestClient(appmod.app, base_url="http://127.0.0.1")
    appmod.configure(token=None)


def test_api_rejects_missing_token(tokened):
    assert tokened.get("/api/settings").status_code == 403
    assert tokened.get("/api/settings", headers={"X-LCA-Token": "secret-token"}).status_code == 200


def test_api_rejects_foreign_host(tokened):
    r = tokened.get("/api/settings", headers={"X-LCA-Token": "secret-token", "Host": "evil.example"})
    assert r.status_code == 400


# Important 3: single instance; a second launch reuses the first
def test_second_launch_finds_running_instance():
    from lca import __main__ as m
    port = m.free_port()
    appmod.configure(token="tok123")
    server = uvicorn.Server(uvicorn.Config(appmod.app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    try:
        for _ in range(50):
            if server.started:
                break
            time.sleep(0.1)
        m.write_instance(port, "tok123")
        assert m.find_running() == f"http://127.0.0.1:{port}/?t=tok123"
    finally:
        server.should_exit = True
        t.join(5)
        appmod.configure(token=None)


def test_stale_instance_file_ignored():
    from lca import __main__ as m
    m.write_instance(m.free_port(), "tok")
    assert m.find_running() is None


def test_quit_endpoint_stops_server():
    client = TestClient(appmod.app, base_url="http://127.0.0.1")
    called = []
    appmod.on_quit(lambda: called.append(1))
    assert client.post("/api/quit").status_code == 200
    assert called == [1]


# Minor 2 (re-graded): leftovers from a crash are purged when the app starts
def test_startup_purges_work_folder():
    from lca import __main__ as m
    (paths.work_root() / "old").mkdir(parents=True)
    m.startup_cleanup()
    assert list(paths.work_root().iterdir()) == []


# Minor 1 (re-graded): never claim the folder was emptied when it was not
def test_failure_message_reflects_folder_state():
    assert jobs.friendly(RuntimeError("x"), work_folder_empty=False) == (
        "Something went wrong (RuntimeError). Some temporary files could not be deleted; "
        "they will be removed at the next run.")
    assert jobs.friendly(RuntimeError("x"), work_folder_empty=True) == (
        "Something went wrong (RuntimeError). The work folder has been emptied.")
