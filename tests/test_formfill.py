import datetime as dt
import os

import pytest
from playwright.sync_api import sync_playwright

from lca.cp import selectors as cs
from lca.cp.formfill import FormNotSaved, FormProblems, evo_date, field_ids, set_fields, submit
from tests.fake_evo_server import FakeEvo


@pytest.fixture
def fake(tmp_path, monkeypatch):
    f = FakeEvo(tmp_path / "none.xlsx", cases=[{"id": "501", "name": "Alpha Smith"}])
    monkeypatch.setenv("LCA_CP_BASE", f.base + "/cp.html")
    yield f
    f.close()


@pytest.fixture
def page(fake):
    with sync_playwright() as p:
        kw = {"executable_path": os.environ["LCA_CHROMIUM_PATH"]} if os.environ.get("LCA_CHROMIUM_PATH") else {}
        b = p.chromium.launch(**kw)
        pg = b.new_page()
        pg.goto(cs.new_form_url("501", 3140, 9187))
        yield pg
        b.close()


def test_evo_date():
    assert evo_date(dt.date(2026, 12, 9)) == "09/Dec/2026"


def test_field_ids_in_order(page):
    assert field_ids(page)[:8] == ["2_2", "3_3", "4_4", "26_5", "9_7", "10_8", "27_9", "21_11"]


def test_values_arrive_exactly(page):
    name, addr = "Zoë O'Brien \"Jo\" `${x}` \\n", "Flat 1\n2 High St"
    set_fields(page, [("S", "2_2", name), ("S", "26_5", addr)])
    assert page.input_value("#form_component_2_2") == name
    assert page.input_value("#textarea_form_component_26_5") == addr


def test_select_by_text_and_bad_option(page):
    set_fields(page, [("S", "3_3", "daughter")])
    assert page.locator("#form_component_3_3 option:checked").inner_text() == "Daughter"
    with pytest.raises(FormProblems) as e:
        set_fields(page, [("S", "3_3", "Cousin")])
    assert e.value.problems == ["NOOPT 3_3"]


def test_missing_field(page):
    with pytest.raises(FormProblems) as e:
        set_fields(page, [("S", "999_9", "x")])
    assert e.value.problems == ["MISSING 999_9"]
    assert "x" not in str(e.value)


def test_change_event_fires(page):
    page.evaluate("window.seen = []; document.getElementById('form_component_3_3').addEventListener('change', () => seen.push('c'))")
    set_fields(page, [("S", "3_3", "Son")])
    assert page.evaluate("seen") == ["c"]


def test_submit_without_redirect_raises(fake, page):
    fake.reject_submit = True
    page.fill("#form_component_2_2", "X")
    with pytest.raises(FormNotSaved):
        submit(page, 3140, timeout_s=3)


def test_submit_ok(fake, page):
    set_fields(page, [("S", "2_2", "X Y")])
    submit(page, 3140, timeout_s=10)
    assert fake.key_contacts["501"][0]["name"] == "X Y"


def test_staying_on_the_form_is_not_saved():
    from lca.cp.formfill import _back_on_group
    assert not _back_on_group("https://c/new_case_form?caseId=1&serviceDataGroupId=3140&formId=9187", 3140)
    assert not _back_on_group("https://c/edit_submitted_form?submittedFormId=9&serviceDataGroupId=3140", 3140)
    assert _back_on_group("https://c/case_data_group?caseId=1&serviceDataGroupId=3140", 3140)
