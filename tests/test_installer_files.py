import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_iss_no_admin():
    iss = (ROOT / "installer" / "LocalCareAssistant.iss").read_text()
    assert "PrivilegesRequired=lowest" in iss
    assert "{localappdata}\\Programs\\LocalCareAssistant" in iss


def test_iss_keeps_documents_and_empties_work_on_uninstall():
    iss = (ROOT / "installer" / "LocalCareAssistant.iss").read_text()
    assert "Documents" not in iss.split("[UninstallDelete]")[1].split("[")[0]
    assert "LocalCareAssistant\\work" in iss


def test_launcher_uses_pythonw_and_bundled_browsers():
    vbs = (ROOT / "installer" / "launch.vbs").read_text()
    assert "pythonw.exe" in vbs and "-m lca" in vbs and "PLAYWRIGHT_BROWSERS_PATH" in vbs


def test_selftest_exits_zero():
    r = subprocess.run([sys.executable, "-m", "lca", "--selftest"], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "selftest ok" in r.stdout


def test_uninstall_removes_archive():
    iss = (ROOT / "installer" / "LocalCareAssistant.iss").read_text()
    section = iss.split("[UninstallDelete]")[1].split("\n[")[0]
    assert "LocalCareAssistant\\archive" in section


def test_uninstall_removes_clients():
    iss = (ROOT / "installer" / "LocalCareAssistant.iss").read_text()
    section = iss.split("[UninstallDelete]")[1].split("\n[")[0]
    assert "LocalCareAssistant\\clients" in section


def test_update_stops_every_process_from_the_app_folder_and_waits():
    """Ash's update failed with 'DeleteFile failed; code 5' on python3.dll (14/12/2026): a process
    from the old install still held it. Stop all of them, not only pythonw, and wait for them to exit."""
    iss = (ROOT / "installer" / "LocalCareAssistant.iss").read_text()
    code = iss.split("[Code]")[1]
    assert "Get-Process pythonw" not in code
    assert "Wait-Process" in code and "StartsWith" in code


def test_uninstall_removes_learned_reasons():
    iss = (ROOT / "installer" / "LocalCareAssistant.iss").read_text()
    section = iss.split("[UninstallDelete]")[1].split("\n[")[0]
    assert "LocalCareAssistant\\reason_lessons.json" in section
