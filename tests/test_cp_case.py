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


def test_part_of_a_name_never_picks_a_client(fake, page):
    """Review finding 1: 'Ann Smith' must not resolve to 'Joanne Smithers'."""
    fake.cases = [{"id": "601", "name": "Joanne Smithers"}]
    with pytest.raises(CaseNotFound):
        find_case(page, "Ann Smith", timeout_s=5)
    fake.cases = [{"id": "601", "name": "Alpha Smith"}]
    with pytest.raises(CaseNotFound):
        find_case(page, "Alpha", timeout_s=5)   # one partial match still isn't the client


def test_pasted_address_must_be_care_planning():
    """Review finding 4."""
    assert case_id_from_url("https://servicea023-appgrp33.peopleplanner.biz/x.aspx?id=1234") is None
    assert case_id_from_url("https://go.accessacloud.com/thing?id=1234") is None
    assert case_id_from_url("https://cloud6.mobizio.com/eoutcomeservice/branch?serviceId=340&id=9") is None
    assert case_id_from_url("https://cloud6.mobizio.com/case_data_group?caseId=55&serviceDataGroupId=3140") == "55"


def test_group_page_list_that_loads_late_is_still_seen(fake, page):
    """Review finding 2."""
    fake.key_contacts["501"] = [{"section": "nok", "name": "x", "type": "", "emergency": "", "details": ""}]
    fake.group_delay_ms = 1500
    assert submitted_forms(page, "501", 3140) == ["70501"]


def test_group_page_not_recognised_stops(fake, page):
    """Review finding 2: no Add button = not the Key Contacts page we know; never fall through to a new form."""
    from lca.cp.case import GroupPageUnknown
    fake.group_no_button = True
    with pytest.raises(GroupPageUnknown):
        submitted_forms(page, "502", 3140, timeout_s=3)
