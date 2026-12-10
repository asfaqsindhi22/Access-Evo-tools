import os

import pytest
from playwright.sync_api import sync_playwright

from lca.cp import selectors as cs
from lca.cp.case import CaseAmbiguous, CaseNotFound, case_id_from_url, find_case, submitted_forms
from tests.fake_evo_server import FakeEvo


@pytest.fixture
def fake(tmp_path, monkeypatch):
    f = FakeEvo(tmp_path / "none.xlsx", cases=[{"id": "501", "name": "Alpha Smith"}, {"id": "502", "name": "Bravo Jones"}])
    monkeypatch.setenv("LCA_CP_BASE", f.base + "/cp.html")
    yield f
    f.close()


@pytest.fixture
def page():
    with sync_playwright() as p:
        kw = {"executable_path": os.environ["LCA_CHROMIUM_PATH"]} if os.environ.get("LCA_CHROMIUM_PATH") else {}
        b = p.chromium.launch(**kw)
        yield b.new_page()
        b.close()


def test_case_id_from_url():
    assert case_id_from_url("https://cloud6.mobizio.com/eoutcomeservice/branch/case_dashboard?caseId=4821&x=1") == "4821"
    assert case_id_from_url("https://cloud6.mobizio.com/eoutcomeservice/branch/case_dashboard?id=4821") == "4821"
    assert case_id_from_url("  /case_data_group?serviceDataGroupId=3140&caseId=77 ") == "77"
    assert case_id_from_url("no id here") is None
    assert case_id_from_url("https://cloud6.mobizio.com/new_case_form?formId=9187") is None


def test_urls_use_care_planning_origin(fake):
    assert cs.cases_url() == fake.base + "/eoutcomeservice/branch?serviceId=340"
    assert cs.group_url("5", 3140) == fake.base + "/case_data_group?caseId=5&serviceDataGroupId=3140"
    assert cs.new_form_url("5", 3140, 9187) == fake.base + "/new_case_form?caseId=5&serviceDataGroupId=3140&formId=9187"
    assert cs.edit_url("70005") == fake.base + "/edit_submitted_form?submittedFormId=70005"


def test_find_case_one_match(fake, page):
    assert find_case(page, "alpha  smith") == "501"


def test_find_case_none_raises(fake, page):
    with pytest.raises(CaseNotFound):
        find_case(page, "Zulu", timeout_s=5)


def test_find_case_several_raises_with_count(fake, page):
    fake.cases = [{"id": "501", "name": "Alpha Smith"}, {"id": "503", "name": "Alpha Smithson"}]
    assert find_case(page, "Alpha Smith") == "501"
    with pytest.raises(CaseAmbiguous) as e:
        find_case(page, "Alpha")
    assert e.value.count == 2


def test_find_case_words_in_any_order(fake, page):
    fake.cases = [{"id": "501", "name": "Smith, Alpha"}]
    assert find_case(page, "Alpha Smith") == "501"


def test_submitted_forms(fake, page):
    fake.key_contacts["501"] = [{"section": "nok", "name": "x", "type": "", "emergency": "", "details": ""}]
    assert submitted_forms(page, "501", 3140) == ["70501"]
    assert submitted_forms(page, "502", 3140) == []
