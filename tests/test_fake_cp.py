"""The fake Care Planning cases list and Key Contacts form behave like the real ones."""
import os

import pytest
from playwright.sync_api import sync_playwright

from tests.fake_evo_server import FakeEvo


@pytest.fixture
def fake(tmp_path):
    f = FakeEvo(tmp_path / "none.xlsx", cases=[{"id": "501", "name": "Alpha Smith"}, {"id": "502", "name": "Bravo Jones"}])
    yield f
    f.close()


@pytest.fixture
def page():
    with sync_playwright() as p:
        kw = {"executable_path": os.environ["LCA_CHROMIUM_PATH"]} if os.environ.get("LCA_CHROMIUM_PATH") else {}
        b = p.chromium.launch(**kw)
        pg = b.new_page()
        yield pg
        b.close()


def _add_row(page, anchor):
    page.click(f"a#{anchor}")
    page.wait_for_selector(f"img#{anchor}_showAddRowRequestImage", state="hidden")


def test_fake_form_adds_rows_and_saves(fake, page):
    page.goto(fake.base + "/new_case_form?caseId=501&serviceDataGroupId=3140&formId=9187")
    assert page.locator("#form_component_3_3 option").first.inner_text() == "Select"
    page.fill("#form_component_2_2", "First Person")
    page.select_option("#form_component_3_3", label="Sister")
    _add_row(page, "Table_1_1")
    assert page.locator("#form_component_2_10").count() == 1
    page.fill("#form_component_2_10", "Second Person")
    page.select_option("#form_component_3_11", label="Friend")
    page.click("#btnSubmitDynamicForm")
    page.wait_for_url("**serviceDataGroupId=3140**")
    rows = fake.key_contacts["501"]
    assert [r["name"] for r in rows if r["section"] == "nok"] == ["First Person", "Second Person"]
    assert fake.submissions == 1


def test_fake_edit_link_after_save(fake, page):
    page.goto(fake.base + "/case_data_group?caseId=501&serviceDataGroupId=3140")
    assert page.locator("a[href*='submittedFormId=']").count() == 0
    page.goto(fake.base + "/new_case_form?caseId=501&serviceDataGroupId=3140&formId=9187")
    page.fill("#form_component_9_7", "Dr Test")
    page.click("#btnSubmitDynamicForm")
    page.wait_for_url("**serviceDataGroupId=3140**")
    links = page.locator("a[href*='submittedFormId=']")
    assert links.count() == 1
    links.first.click()
    assert page.input_value("#form_component_9_7") == "Dr Test"


def test_fake_reject_submit_stays_on_form(fake, page):
    fake.reject_submit = True
    page.goto(fake.base + "/new_case_form?caseId=501&serviceDataGroupId=3140&formId=9187")
    page.fill("#form_component_2_2", "X")
    page.click("#btnSubmitDynamicForm")
    page.wait_for_load_state()
    assert "serviceDataGroupId=3140" not in page.url or "formId=" in page.url or "submit_form" in page.url
    assert "501" not in fake.key_contacts


def test_fake_cases_list_filters(fake, page):
    page.goto(fake.base + "/eoutcomeservice/branch?serviceId=340")
    page.fill("#casesTable_filter input[type=search]", "bravo")
    page.wait_for_function("document.querySelectorAll(\"a[href*='case_dashboard?id=']\").length === 1")
    assert page.locator("a[href*='case_dashboard?id=']").first.get_attribute("href").endswith("id=502")
