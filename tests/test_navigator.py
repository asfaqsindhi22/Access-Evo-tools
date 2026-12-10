import datetime as dt
import json

import openpyxl
import pytest

from lca import paths
from lca.evo import selectors as sel
from lca.evo import session as S
from lca.evo.ems import export_ems
from lca.evo.probe import probe
from lca.evo.care_planning import FIELD_MAP
from lca.evo.session import pull_care_planning
from lca.privacy import TaskRun
from tests.fake_evo_server import FakeEvo
from tests.fixtures.make_fixtures import STANDARD_EMS, TITLE, make_ems

D = dt.date(2026, 12, 8)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    ems = make_ems(tmp_path / "ems_sample.xlsx", TITLE, STANDARD_EMS)
    row = {FIELD_MAP["Visit ID"]: 1, FIELD_MAP["Branch"]: "Coventry Branch",
           FIELD_MAP["Planned Start"]: "2026-12-08T09:00:00.000Z", FIELD_MAP["Planned End"]: "2026-12-08T09:30:00.000Z",
           FIELD_MAP["Service User"]: "Test, Alpha", FIELD_MAP["Carer"]: "Carer, Bravo", FIELD_MAP["Status"]: "Completed",
           FIELD_MAP["Check In"]: "", FIELD_MAP["Check Out"]: "", FIELD_MAP["Note"]: "ok", "isDeleted": False}
    f = FakeEvo(ems, cp_rows=[row], auto_signin=0,
                cases=[{"id": "5501", "name": "Alpha Casename"}, {"id": "5502", "name": "Bravo Casename"}])
    monkeypatch.setenv("LCA_EVO_BASE", f.base)
    monkeypatch.setenv("LCA_CP_BASE", f.base + "/cp.html")
    monkeypatch.setenv("LCA_PP_MARK", "/pp.html")   # stands in for peopleplanner.biz
    monkeypatch.setenv("LCA_POSTBACK_WAIT", "0.6")
    yield f
    f.close()


@pytest.fixture
def ctx(fake):
    c = S.open_session(headless=True)
    yield c
    S.close_session(c)


def test_signin_waits_until_signed_in(fake, ctx):
    fake.auto_signin = 3
    S.wait_for_signin(ctx, timeout_s=20)
    assert S.signed_in_page(ctx) is not None


def test_signin_timeout_cleans_up(fake, ctx):
    fake.auto_signin = -1
    with pytest.raises(S.SignInTimeout):
        with TaskRun("t", "testing") as run:
            (run.work_dir / "x.csv").write_text("x")
            S.wait_for_signin(ctx, timeout_s=3)
    assert list(paths.work_root().iterdir()) == []
    rec = json.loads(next((paths.app_data_dir() / "run-records").glob("*.json")).read_text())
    assert rec["error_type"] == "SignInTimeout"


def test_signin_never_fills_password(fake, ctx):
    fake.auto_signin = 1
    S.wait_for_signin(ctx, timeout_s=20)
    page = S.signed_in_page(ctx)
    assert page.locator("input[type=password]").input_value() == ""


def test_export_ems_downloads_xlsx(fake, ctx, tmp_path):
    S.wait_for_signin(ctx, timeout_s=20)
    dest = tmp_path / "dl"
    dest.mkdir()
    p = export_ems(ctx, D, D, "All except Preston", dest)
    assert p.exists() and p.parent == dest
    assert openpyxl.load_workbook(p).active["A1"].value == TITLE


def test_export_sets_controls_in_order(fake, ctx, tmp_path):
    S.wait_for_signin(ctx, timeout_s=20)
    dest = tmp_path / "dl"
    dest.mkdir()
    export_ems(ctx, D, D, "Coventry Branch", dest)
    frame = S.find_ems_frame(ctx)
    assert frame.evaluate("window.lcaPostbacks()") == ["Type", "Branch", "Area", "By", "Start", "End"]


def test_pull_care_planning_writes_csv(fake, ctx, tmp_path):
    S.wait_for_signin(ctx, timeout_s=20)
    n = pull_care_planning(ctx, D, D, tmp_path / "notes.csv")
    assert n == 1 and (tmp_path / "notes.csv").exists()


def test_probe_returns_no_values(fake, ctx):
    S.wait_for_signin(ctx, timeout_s=20)
    out = json.dumps(probe(ctx))
    assert "Alpha" not in out and "Bravo" not in out and "fake-token" not in out
    res = json.loads(out)
    steps = {s["step"]: s["ok"] for s in res["steps"]}
    assert steps == {"signed_in": True, "launcher_menu": True, "people_planner": True, "ems_frame": True, "ems_controls": True,
                     "care_planning_rest": True, "cp_cases": True, "cp_key_contacts_form": True}
    names = {c["name"] for c in res["ems_controls"]}
    assert {"ddlType", "ddlBranch", "btnExport"} <= names
    assert FIELD_MAP["Service User"] in res["cp_keys"]
    assert "People Planner" in res["launcher_menu"]


def test_session_expired_mid_run_says_signin_needed(fake, ctx, tmp_path, monkeypatch):
    monkeypatch.setenv("LCA_ACTION_TIMEOUT_MS", "3000")
    S.wait_for_signin(ctx, timeout_s=20)
    ctx.set_default_timeout(3000)
    fake.auto_signin = -1  # the fake must not sign itself back in on reload
    S.signed_in_page(ctx).evaluate("localStorage.removeItem('signedin')")  # Access logs Ash out
    dest = tmp_path / "dl"
    dest.mkdir()
    with pytest.raises(S.SignInTimeout):
        export_ems(ctx, D, D, "All except Preston", dest)


def test_downloads_stay_in_work_folder(fake, tmp_path):
    dl = tmp_path / "pw-downloads"
    c = S.open_session(headless=True, downloads_dir=dl)
    try:
        S.wait_for_signin(c, timeout_s=20)
        dest = tmp_path / "dest"
        dest.mkdir()
        export_ems(c, D, D, "All except Preston", dest)
        assert dl.is_dir() and any(dl.iterdir())
    finally:
        S.close_session(c)


def test_profile_survives_close(fake):
    c = S.open_session(headless=True)
    S.wait_for_signin(c, timeout_s=20)
    S.close_session(c)
    fake.auto_signin = -1  # only a kept profile can still be signed in
    c2 = S.open_session(headless=True)
    try:
        S.wait_for_signin(c2, timeout_s=5)
    finally:
        S.close_session(c2)


def test_allowed_request_passes_and_blocked_listed_once(fake, ctx):
    from lca.evo import netlock
    S.wait_for_signin(ctx, timeout_s=20)
    page = S.signed_in_page(ctx)
    page.evaluate("""() => { for (let i = 0; i < 2; i++) { const s = document.createElement('script');
        s.src = 'http://blocked.invalid/a.js?x=' + i; document.body.appendChild(s); } }""")
    page.wait_for_timeout(1500)
    assert netlock.blocked(ctx) == ["blocked.invalid"]


def test_manual_confirm_continues_when_launcher_not_found(fake, ctx):
    import threading
    fake.auto_signin = -1          # the app can't see a launcher: like the real Access page today
    ev = threading.Event()
    ev.set()                       # Ash clicked "I've signed in"
    S.wait_for_signin(ctx, timeout_s=10, confirmed=ev)


def test_waiting_messages(fake, ctx):
    fake.auto_signin = -1
    msgs = []
    with pytest.raises(S.SignInTimeout):
        S.wait_for_signin(ctx, timeout_s=3, progress=msgs.append, remind_every_s=1)
    assert any(m.startswith("Still waiting for you to sign in") for m in msgs)


def test_signin_waits_when_start_page_blocked(fake, ctx, monkeypatch):
    monkeypatch.setenv("LCA_EVO_BASE", "http://blocked.invalid")
    with pytest.raises(S.SignInTimeout):
        S.wait_for_signin(ctx, timeout_s=3)


def test_all_windows_closed_is_browser_closed():
    class Ctx:
        pages = []
        def new_page(self):
            raise S.PlaywrightError("Target page, context or browser has been closed")
    with pytest.raises(S.BrowserClosed):
        S.wait_for_signin(Ctx(), timeout_s=3)


def test_export_when_people_planner_opens_inside_workspace(fake, ctx, tmp_path):
    fake.pp_inline = True
    S.wait_for_signin(ctx, timeout_s=20)
    dest = tmp_path / "dl"
    dest.mkdir()
    p = export_ems(ctx, D, D, "All except Preston", dest)
    assert openpyxl.load_workbook(p).active["A1"].value == TITLE


def test_launcher_is_the_real_access_button(fake, ctx):
    S.wait_for_signin(ctx, timeout_s=20)
    page = S.signed_in_page(ctx)
    assert page.locator("button[aria-label='Access Button']").count() == 1
    assert S._is_signed_in(page)


def test_probe_reports_launcher_menu_and_failed_step(fake, ctx, monkeypatch):
    from lca.evo import selectors as sel
    S.wait_for_signin(ctx, timeout_s=20)
    monkeypatch.setattr(sel, "PEOPLE_PLANNER", "No Such Product")
    ctx.set_default_timeout(3000)
    res = probe(ctx)
    assert "People Planner" in res["launcher_menu"] and "Products" in res["launcher_menu"]
    pp = [s for s in res["steps"] if s["step"] == "people_planner"][0]
    assert pp["ok"] is False and pp["failed_at"] == "people_planner:menu_item"
    assert "after_people_planner" in res


@pytest.mark.parametrize("delay", [0, 1.5])
def test_myevo_popup_is_skipped_not_accepted(fake, ctx, tmp_path, delay):
    """Access shows 'Set up your MyEvo' over the page after sign-in (seen on Ash's laptop, 10/12/2026).
    The app must close it with 'Skip for now' or the close button, never 'Add Evo Spaces'."""
    fake.popup = delay
    S.wait_for_signin(ctx, timeout_s=20)
    dest = tmp_path / "dl"
    dest.mkdir()
    out = export_ems(ctx, D, D, "All except Preston", dest)
    assert out.exists()
    home = S.signed_in_page(ctx)
    assert home.evaluate("() => !window.addedSpaces")


def test_people_planner_address_is_learned_then_opened_directly(fake, ctx, monkeypatch):
    """Like Care Planning, People Planner opens straight from its address once the app has seen it."""
    from lca import settings
    S.wait_for_signin(ctx, timeout_s=20)
    first = S.open_people_planner(ctx)            # menu route the first time
    assert first.url.endswith("/pp.html")
    assert settings.load_settings()["people_planner_url"] == fake.base + "/pp.html"
    first.close() if hasattr(first, "close") else None
    ctx._lca_pp = None
    monkeypatch.setattr(sel, "PEOPLE_PLANNER", "No Such Product")   # the menu route would fail now
    again = S.open_people_planner(ctx)
    assert again.url == fake.base + "/pp.html"


def test_wrong_saved_address_falls_back_to_menu(fake, ctx, monkeypatch):
    from lca import settings
    monkeypatch.setattr(sel, "PP_DIRECT_READY_MS", 3000)
    settings.save_settings({"people_planner_url": fake.base + "/gone.html"})
    S.wait_for_signin(ctx, timeout_s=20)
    pp = S.open_people_planner(ctx)
    assert pp.url.endswith("/pp.html")
    assert settings.load_settings()["people_planner_url"] == fake.base + "/pp.html"


def test_saved_address_keeps_no_query_string(fake, ctx):
    from lca.evo.session import _address_to_save
    assert _address_to_save("https://pp.accessacloud.com/app/Home.aspx?token=abc#x") == "https://pp.accessacloud.com/app/Home.aspx"
    assert _address_to_save("https://evil.example.com/a") is None
    assert _address_to_save("about:blank") is None


def test_slow_dashboard_is_not_called_signed_out(fake, ctx):
    """After a reload the real dashboard takes seconds to draw the Access Button (probe 10/12/2026):
    that must not be reported as 'signed out'."""
    S.wait_for_signin(ctx, timeout_s=20)
    fake.auto_signin = -1   # stay signed in; no instant re-draw
    fake.home_delay = 4
    assert S.still_signed_in(ctx) is True


def test_signed_out_page_is_still_detected(fake, ctx):
    S.wait_for_signin(ctx, timeout_s=20)
    fake.auto_signin = -1
    S.signed_in_page(ctx).evaluate("localStorage.removeItem('signedin')")
    assert S.still_signed_in(ctx) is False


def test_people_planner_waits_through_its_sign_in_page(fake, ctx, tmp_path):
    """Real People Planner goes through identity.accessacloud.com before landing on peopleplanner.biz
    (probe 10/12/2026): wait for the real page, and never save the sign-in page as its address."""
    from lca import settings
    S.wait_for_signin(ctx, timeout_s=20)
    pp = S.open_people_planner(ctx)
    assert pp.url.endswith("/pp.html")
    assert settings.load_settings()["people_planner_url"] == fake.base + "/pp.html"


def test_care_planning_opens_from_menu_when_its_address_asks_to_sign_in(fake, ctx, tmp_path, monkeypatch):
    """Ash had to open Care Planning from the Access Button himself (10/12/2026): its own address
    stops at a sign-in page, the menu signs it in through Access."""
    monkeypatch.setattr(sel, "CP_DIRECT_GRACE_S", 3)
    fake.cp_direct_ok = False
    S.wait_for_signin(ctx, timeout_s=20)
    page = S.open_care_planning(ctx, timeout_s=40)
    assert page.evaluate("() => localStorage.getItem('key')") == "fake-token"
    n = pull_care_planning(ctx, D, D, tmp_path / "cp.csv")
    assert n == 1


def test_people_planner_site_is_allowed_through_the_lock():
    from lca.evo.netlock import is_allowed
    assert is_allowed("servicea1-appgrp33.peopleplanner.biz")
    assert not is_allowed("peopleplanner.biz.evil.example")


def test_probe_reports_cp_structure(fake, ctx):
    S.wait_for_signin(ctx, timeout_s=20)
    res = probe(ctx)
    out = json.dumps(res)
    assert res["cp_case_links"] == 2
    assert any(i["type"] == "search" for i in res["cp_case_search"])
    kc = res["cp_key_contacts"]
    assert kc["missing_ids"] == []
    assert all(kc["add_row_found"].values()) and set(kc["add_row_found"]) == {"nok", "medical", "other"}
    assert all(kc["type_options_match"].values())
    assert {"tag": "a", "id": "Table_1_1"}.items() <= next(c for c in kc["add_row_candidates"]["nok"] if c["tag"] == "a").items()
    assert fake.submissions == 0
    assert res["cp_key_contacts_group"] == {"recognised": True, "edit_links": 0}
    assert "Casename" not in out and "5501" not in out and "5502" not in out


def test_probe_reports_mismatched_types(fake, ctx, monkeypatch):
    from lca.cp import key_contacts as kc
    monkeypatch.setitem(kc.TYPES, "medical", ["GP"])
    S.wait_for_signin(ctx, timeout_s=20)
    res = probe(ctx)
    assert res["cp_key_contacts"]["type_options_match"] == {"nok": True, "medical": False, "other": True}
    assert [s["ok"] for s in res["steps"] if s["step"] == "cp_key_contacts_form"] == [False]
