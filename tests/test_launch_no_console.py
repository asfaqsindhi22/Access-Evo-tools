"""The desktop shortcut starts the app with pythonw.exe: no console, so
sys.stdout and sys.stderr are None. The app must still start and answer."""
import json
import os
import subprocess
import sys
import time
import urllib.request

from lca import paths

LAUNCH = ("import sys; sys.stdout = None; sys.stderr = None; "
          "from lca.__main__ import main; main([])")


def test_starts_without_console(tmp_path):
    env = dict(os.environ, BROWSER="true" if os.name != "nt" else "")
    proc = subprocess.Popen([sys.executable, "-c", LAUNCH], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        info_file = paths.app_data_dir() / "instance.json"
        deadline = time.monotonic() + 30
        info = None
        while time.monotonic() < deadline and proc.poll() is None:
            if info_file.exists():
                info = json.loads(info_file.read_text())
                try:
                    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/api/ping",
                                                 headers={"X-LCA-Token": info["token"]})
                    if json.loads(opener.open(req, timeout=2).read())["app"] == "lca":
                        break
                except OSError:
                    pass
            time.sleep(0.3)
        assert proc.poll() is None, "app exited instead of starting"
        assert info is not None
        req = urllib.request.Request(f"http://127.0.0.1:{info['port']}/api/quit", method="POST",
                                     headers={"X-LCA-Token": info["token"]})
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5)
        proc.wait(timeout=15)
        assert proc.returncode == 0
    finally:
        if proc.poll() is None:
            proc.kill()


def test_startup_failure_is_logged(tmp_path, monkeypatch):
    from lca import __main__ as m
    monkeypatch.setattr(m, "free_port", lambda: (_ for _ in ()).throw(OSError("no ports")))
    monkeypatch.setattr(m, "show_error", lambda text: None)
    assert m.main([]) == 1
    log = (paths.app_data_dir() / "logs" / "app.log").read_text()
    assert "OSError" in log
