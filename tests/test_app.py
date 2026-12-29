import json
import openpyxl
import shutil
import time

import pytest
from fastapi.testclient import TestClient

from lca import app as appmod, jobs
from lca.evo.session import SignInTimeout
from lca.tasks import visit_time_tracker as vtt
from tests.fixtures.make_fixtures import STANDARD_CP, TITLE, STANDARD_EMS, make_cp_csv, make_ems

SIGNIN_MSG = "Sign-in needed: please sign in to Access in the browser window, then run again"


@pytest.fixture
def client():
    return TestClient(appmod.app, base_url="http://127.0.0.1")


@pytest.fixture
def stub_nav(monkeypatch):
    class Ctx: pass
    monkeypatch.setattr(vtt, "open_session", lambda **k: Ctx())
    monkeypatch.setattr(vtt, "close_session", lambda ctx: None)
    monkeypatch.setattr(vtt, "wait_for_signin", lambda ctx, timeout_s, **k: None)
    monkeypatch.setattr(vtt, "prefetch_care_planning", lambda ctx: None)

    def pull(ctx, start, end, dest):
        make_cp_csv(dest, STANDARD_CP)
        return len(STANDARD_CP)
    monkeypatch.setattr(vtt, "pull_care_planning", pull)

    def export(ctx, start, end, branch, dest):
        return make_ems(dest / "EMSAnalysis.xlsx", TITLE, STANDARD_EMS)
    monkeypatch.setattr(vtt, "export_ems", export)


def _wait(client, job_id, timeout=60):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        s = client.get(f"/api/jobs/{job_id}").json()
        if s["state"] != "running":
            return s
        time.sleep(0.2)
    raise AssertionError("job did not finish")


def test_index_served_no_external_urls(client):
    r = client.get("/")
    assert r.status_code == 200 and "<html" in r.text.lower()
    import re
    urls = re.findall(r"https?://[^\s\"'<>)]+", r.text)
    assert all(u.startswith("http://127.0.0.1") for u in urls)


def test_tracker_job_with_upload_completes(client, stub_nav, tmp_path):
    ems = make_ems(tmp_path / "e.xlsx", TITLE, STANDARD_EMS)
    with open(ems, "rb") as fh:
        r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "All except Preston"},
                        files={"ems": ("e.xlsx", fh, "application/octet-stream")})
    assert r.status_code == 200
    s = _wait(client, r.json()["job_id"])
    assert s["state"] == "done", s
    assert s["result"]["calls_checked"] == 4
    assert s["result"]["file_name"] == "Visit_Time_Tracker_Report_for_08-12-2026.xlsx"
    text = " ".join(s["messages"]) + str(s["result"])
    for name in ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot"]:
        assert name not in text


def test_tracker_job_downloads_when_no_upload(client, stub_nav):
    r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "All except Preston"})
    s = _wait(client, r.json()["job_id"])
    assert s["state"] == "done", s
    assert s["result"]["below_minimum"] == 2


def test_second_job_rejected_while_running(client, monkeypatch):
    monkeypatch.setattr(vtt, "run", lambda run, **k: time.sleep(1.5) or {})
    r1 = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "x"})
    r2 = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "x"})
    assert r1.status_code == 200 and r2.status_code == 409
    _wait(client, r1.json()["job_id"])


def test_failure_message_is_friendly(client, stub_nav, monkeypatch):
    def boom(ctx, timeout_s, **k):
        raise SignInTimeout()
    monkeypatch.setattr(vtt, "wait_for_signin", boom)
    r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "x"})
    s = _wait(client, r.json()["job_id"])
    assert s["state"] == "failed" and s["error"] == SIGNIN_MSG


def test_unknown_error_message_hides_text(client, stub_nav, monkeypatch):
    def boom(ctx, start, end, dest):
        raise RuntimeError("Test, Alpha broke it")
    monkeypatch.setattr(vtt, "pull_care_planning", boom)
    r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "x"})
    s = _wait(client, r.json()["job_id"])
    assert s["error"] == "Something went wrong (RuntimeError). The work folder has been emptied."


def test_no_visits_message(client, stub_nav, monkeypatch, tmp_path):
    monkeypatch.setattr(vtt, "export_ems", lambda ctx, s, e, b, dest: make_ems(dest / "E.xlsx", TITLE, []))
    r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "Coventry"})
    s = _wait(client, r.json()["job_id"])
    assert s["error"] == "No visits found for 08/12/2026 on Coventry"


def test_server_binds_localhost_only():
    import lca.__main__ as m
    assert m.HOST == "127.0.0.1"


def test_probe_job_returns_structure(client, monkeypatch):
    from lca.tasks import probe_task
    class Ctx: pass
    monkeypatch.setattr(probe_task, "open_session", lambda **k: Ctx())
    monkeypatch.setattr(probe_task, "close_session", lambda ctx: None)
    monkeypatch.setattr(probe_task, "wait_for_signin", lambda ctx, timeout_s, **k: None)
    monkeypatch.setattr(probe_task, "probe", lambda ctx: {"frames": []})
    r = client.post("/api/probe")
    s = _wait(client, r.json()["job_id"])
    assert s["state"] == "done" and s["result"] == {"frames": []}


def test_failed_run_still_records_data_read(client, stub_nav, monkeypatch):
    def boom(ctx, start, end, dest):
        raise RuntimeError("x")
    monkeypatch.setattr(vtt, "pull_care_planning", boom)
    r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "x"})
    _wait(client, r.json()["job_id"])
    import json
    from lca import paths
    rec = json.loads(sorted((paths.app_data_dir() / "run-records").glob("*.json"))[-1].read_text())
    assert {"client names", "carer names", "visit times"} <= set(rec["data_types_read"])


def test_second_run_same_dates_uses_saved_files(client, stub_nav, monkeypatch):
    r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "x"})
    assert _wait(client, r.json()["job_id"])["state"] == "done"
    def no_access(**k):
        raise AssertionError("Access should not be opened")
    monkeypatch.setattr(vtt, "open_session", no_access)
    r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "x"})
    s = _wait(client, r.json()["job_id"])
    assert s["state"] == "done", s
    assert any(m.startswith("Using files saved on ") for m in s["messages"])


def test_fresh_forces_download(client, stub_nav, monkeypatch):
    r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "x"})
    _wait(client, r.json()["job_id"])
    opened = []
    class Ctx: pass
    monkeypatch.setattr(vtt, "open_session", lambda **k: opened.append(1) or Ctx())
    r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "x", "fresh": "true"})
    assert _wait(client, r.json()["job_id"])["state"] == "done"
    assert opened == [1]


def test_upload_replaces_saved_ems(client, stub_nav, tmp_path):
    from lca import archive
    import datetime as dt
    r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "x"})
    _wait(client, r.json()["job_id"])
    ems = make_ems(tmp_path / "up.xlsx", "Uploaded 08/12/2026", STANDARD_EMS)
    with open(ems, "rb") as fh:
        r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "x"},
                        files={"ems": ("up.xlsx", fh, "application/octet-stream")})
    assert _wait(client, r.json()["job_id"])["state"] == "done"
    import openpyxl
    saved = archive.saved("visit-time-tracker", dt.date(2026, 12, 8), dt.date(2026, 12, 8))
    assert openpyxl.load_workbook(saved[0]).active["A1"].value == "Uploaded 08/12/2026"


def test_job_status_lists_blocked(client, stub_nav, monkeypatch):
    class Ctx:
        _lca_blocked = {"cdn.example.net", "a.example.com"}
    monkeypatch.setattr(vtt, "open_session", lambda **k: Ctx())
    r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "x"})
    s = _wait(client, r.json()["job_id"])
    assert s["blocked_hosts"] == ["a.example.com", "cdn.example.net"]


def test_allow_host_persists(client):
    from lca import settings
    from lca.evo import netlock
    r = client.post("/api/allow-host", json={"host": "SSO.Example.org"})
    assert r.status_code == 200
    assert r.json()["message"] == "Allowed sso.example.org. If the Access window shows an error, click Try again there."
    assert "sso.example.org" in settings.load_settings()["extra_allowed_hosts"]
    assert netlock.is_allowed("sso.example.org")
    client.post("/api/allow-host", json={"host": "sso.example.org"})
    assert settings.load_settings()["extra_allowed_hosts"].count("sso.example.org") == 1


def test_allow_host_rejects_bad_name(client):
    for bad in ["", "http://x.com/a", "a b", "x" * 254, "../etc"]:
        assert client.post("/api/allow-host", json={"host": bad}).status_code == 400


def test_signed_in_button_releases_wait(client, stub_nav, monkeypatch):
    seen = {}
    def wait(ctx, timeout_s, confirmed=None, progress=None):
        assert confirmed is not None
        assert confirmed.wait(10), "button never pressed"
        seen["ok"] = True
    monkeypatch.setattr(vtt, "wait_for_signin", wait)
    r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "x", "fresh": "true"})
    job = r.json()["job_id"]
    time.sleep(0.5)
    assert client.post(f"/api/jobs/{job}/signed-in").status_code == 200
    s = _wait(client, job)
    assert s["state"] == "done" and seen["ok"]


def test_browser_closed_message_says_leave_open():
    from lca.jobs import friendly
    from lca.evo.session import BrowserClosed
    assert "leave the Access window open" in friendly(BrowserClosed())


def test_people_planner_address_setting(client):
    bad = client.put("/api/settings", json={"people_planner_url": "https://evil.example.com/pp"})
    assert bad.status_code == 400
    ok = client.put("/api/settings", json={"people_planner_url": "https://x.accessacloud.com/pp/Home.aspx?t=1"})
    assert ok.status_code == 200
    assert client.get("/api/settings").json()["people_planner_url"] == "https://x.accessacloud.com/pp/Home.aspx"
    assert client.put("/api/settings", json={"people_planner_url": ""}).status_code == 200
    assert client.get("/api/settings").json()["people_planner_url"] is None


def test_tracker_job_merges_attached_previous_reports(client, stub_nav, tmp_path):
    from lca.tracker.run import run_tracker
    from tests.test_tracker import _day, _history_dates
    older = run_tracker(_day(tmp_path, "06/12/2026"), None, tmp_path / "old", None).out_path
    ems = make_ems(tmp_path / "e.xlsx", TITLE, STANDARD_EMS)
    with open(ems, "rb") as fh, open(older, "rb") as ph:
        r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "All except Preston"},
                        files=[("ems", ("e.xlsx", fh, "application/octet-stream")),
                               ("prev", ("old.xlsx", ph, "application/octet-stream"))])
    s = _wait(client, r.json()["job_id"])
    assert s["state"] == "done", s
    assert s["result"]["previous_reports_used"] == 1
    assert _history_dates(s["result"]["out_path"]) == {"06/12", "08/12"}


def test_tracker_job_refuses_a_file_that_is_not_a_tracker(client, stub_nav, tmp_path):
    other = tmp_path / "x.xlsx"
    wb = openpyxl.Workbook(); wb.save(other)
    ems = make_ems(tmp_path / "e.xlsx", TITLE, STANDARD_EMS)
    with open(ems, "rb") as fh, open(other, "rb") as ph:
        r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "All except Preston"},
                        files=[("ems", ("e.xlsx", fh, "application/octet-stream")),
                               ("prev", ("x.xlsx", ph, "application/octet-stream"))])
    s = _wait(client, r.json()["job_id"])
    assert s["state"] == "failed"
    assert "isn't a Visit Time Tracker report" in s["error"]


KC = [{"section": "nok", "name": "Bravo Smith", "type": "Son", "details": "07700", "emergency": True},
      {"section": "medical", "name": "Dr Charlie", "type": "GP", "details": ""}]


@pytest.fixture
def stub_kc(monkeypatch):
    from lca.cp.key_contacts import SaveResult
    from lca.tasks import key_contacts_task as kct
    class Ctx:
        def new_page(self):
            return "page"
    seen = {}
    monkeypatch.setattr(kct, "open_session", lambda **k: Ctx())
    monkeypatch.setattr(kct, "close_session", lambda ctx: None)
    monkeypatch.setattr(kct, "wait_for_signin", lambda ctx, timeout_s, **k: None)
    monkeypatch.setattr(kct, "open_care_planning", lambda ctx, **k: "page")
    def find(page, name, **k):
        seen["find"] = name
        return "501"
    monkeypatch.setattr(kct, "find_case", find)
    def save(page, case_id, contacts):
        seen["save"] = (case_id, contacts)
        return SaveResult(2, 0, False)
    monkeypatch.setattr(kct, "save_key_contacts", save)
    return seen


def test_key_contacts_api_rejects_bad_type(client, stub_kc):
    r = client.post("/api/key-contacts", json={"client": "Alpha Smith", "case_url": "",
                                               "contacts": [{"section": "nok", "name": "X", "type": "Cousin"}]})
    assert r.status_code == 400 and "row 1" in r.text
    assert "save" not in stub_kc


def test_key_contacts_job_completes(client, stub_kc):
    r = client.post("/api/key-contacts", json={"client": "Alpha Smith", "case_url": "", "contacts": KC})
    s = _wait(client, r.json()["job_id"])
    assert s["state"] == "done", s
    assert s["result"] == {"client": "A.S.", "added": 2, "already_there": 0, "edited_existing": False}
    blob = json.dumps(s)
    assert "Alpha" not in blob and "Smith" not in blob
    assert stub_kc["find"] == "Alpha Smith"
    case_id, contacts = stub_kc["save"]
    assert case_id == "501" and [c.name for c in contacts] == ["Bravo Smith", "Dr Charlie"] and contacts[0].emergency
    from lca import paths
    rec = json.loads(sorted((paths.app_data_dir() / "run-records").glob("*.json"))[-1].read_text())
    assert "contacts" in rec["data_types_read"]
    assert "Alpha" not in json.dumps(rec)
    assert client.get("/api/checklist", params={"client": "alpha smith"}).json()["contacts"][0]["name"] == "Bravo Smith"


def test_key_contacts_uses_pasted_address(client, stub_kc):
    r = client.post("/api/key-contacts", json={"client": "Alpha Smith", "contacts": KC,
                                               "case_url": "https://cloud6.mobizio.com/eoutcomeservice/branch/case_dashboard?id=777"})
    _wait(client, r.json()["job_id"])
    assert "find" not in stub_kc and stub_kc["save"][0] == "777"


def test_key_contacts_friendly_messages(client, stub_kc, monkeypatch):
    from lca.cp.case import CaseAmbiguous
    from lca.tasks import key_contacts_task as kct
    def amb(page, name, **k):
        raise CaseAmbiguous(3)
    monkeypatch.setattr(kct, "find_case", amb)
    r = client.post("/api/key-contacts", json={"client": "Alpha Smith", "case_url": "", "contacts": KC})
    s = _wait(client, r.json()["job_id"])
    assert s["state"] == "failed" and s["error"].startswith("3 clients match")


def test_checklist_put_and_get(client):
    r = client.put("/api/checklist", json={"client": "Alpha Smith", "contacts": KC})
    assert r.status_code == 200
    assert client.get("/api/checklist", params={"client": "Alpha Smith"}).json()["contacts"] == r.json()["contacts"]
    bad = client.put("/api/checklist", json={"client": "Alpha Smith", "contacts": [{"section": "nok", "name": "", "type": "Son"}]})
    assert bad.status_code == 400 and "row 1" in bad.text
    assert client.put("/api/checklist", json={"client": " ", "contacts": KC}).status_code == 400


def test_checklist_rejects_wrong_shape(client):
    r = client.put("/api/checklist", json={"client": "A B", "contacts": [{"section": "nok"}]})
    assert r.status_code == 400


def test_blocked_sites_show_while_waiting_for_signin(client, stub_nav, monkeypatch):
    """The page must list blocked sites while the Access window is still open, not only at the end."""
    import threading
    class Ctx:
        _lca_blocked = {"cdn.example.net"}
    monkeypatch.setattr(vtt, "open_session", lambda **k: Ctx())
    gate = threading.Event()
    monkeypatch.setattr(vtt, "wait_for_signin", lambda ctx, timeout_s, **k: gate.wait(20))
    r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "x"})
    job_id = r.json()["job_id"]
    try:
        seen = []
        for _ in range(50):
            s = client.get(f"/api/jobs/{job_id}").json()
            seen = s["blocked_hosts"]
            if seen:
                break
            time.sleep(0.1)
        assert s["state"] == "running" and seen == ["cdn.example.net"]
        client.post("/api/allow-host", json={"host": "cdn.example.net"})
        assert client.get(f"/api/jobs/{job_id}").json()["blocked_hosts"] == []
    finally:
        gate.set()
        _wait(client, job_id)


def _tracker_result(client, tmp_path):
    ems = make_ems(tmp_path / "ems.xlsx", TITLE, STANDARD_EMS)
    with open(ems, "rb") as fh:
        r = client.post("/api/tracker", data={"start": "2026-12-08", "end": "2026-12-08", "branch": "All except Preston"},
                        files={"ems": ("ems.xlsx", fh.read())})
    job_id = r.json()["job_id"]
    return job_id, _wait(client, job_id)["result"]


def test_teach_a_reason_then_rebuild_uses_it(client, stub_nav, tmp_path):
    job_id, res = _tracker_result(client, tmp_path)
    item = res["review"][0]
    assert "names" not in item                     # the page gets initials only
    assert "No reason found in notes" in res["categories"]
    r = client.post("/api/reasons", json={"id": item["id"], "phrase": item["words"] + " with extra words",
                                          "reason": "Power cut / no water", "valid": "Check"})
    assert r.status_code == 200, r.text
    lessons = client.get("/api/reasons").json()["lessons"]
    assert [x["reason"] for x in lessons] == ["Power cut / no water"]
    assert lessons[0]["wrong"] == item["reason"]
    assert client.delete("/api/reasons/" + lessons[0]["id"]).json()["lessons"] == []


def test_teaching_matches_an_existing_reason_whatever_the_capitals(client, stub_nav, tmp_path):
    job_id, res = _tracker_result(client, tmp_path)
    client.post("/api/reasons", json={"id": res["review"][0]["id"],
                                      "phrase": "wanted to watch her programme", "reason": "SERVICE USER REFUSED CARE"})
    assert client.get("/api/reasons").json()["lessons"][0]["reason"] == "Service user refused care"


def test_teaching_refuses_too_few_words_and_old_jobs(client, stub_nav, tmp_path):
    job_id, res = _tracker_result(client, tmp_path)
    i = res["review"][0]["id"]
    assert client.post("/api/reasons", json={"id": i, "phrase": "she was", "reason": "x"}).status_code == 400
    assert client.post("/api/reasons", json={"id": "nope", "phrase": "watch her programme", "reason": "x"}).status_code == 404
