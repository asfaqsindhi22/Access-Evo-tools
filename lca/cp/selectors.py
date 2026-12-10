"""Care Planning addresses and page selectors, kept in one place.

Confirmed on the real Care Planning by Ash's Claude in Chrome walkthrough (10/12/2026).
"""
from urllib.parse import urlparse

from lca.evo.selectors import cp_url

SERVICE_ID = 340
GROUP_KEY_CONTACTS = 3140
FORM_KEY_CONTACTS = 9187

CASE_SEARCH = "#casesTable_filter input[type=search]"
CASE_PROCESSING = "#casesTable_processing"
CASE_LINK = "a[href*='case_dashboard?id='], a[href*='caseId=']"
SUBMIT = "#btnSubmitDynamicForm"
FORM = "form#formToSubmit"
ADD_FORM_BTN = "#addNewFormBtn"
EDIT_LINK = "a[href*='edit_submitted_form?submittedFormId=']"
# "+" anchors. The table is ADD_ROW[s] + "_Table"; the spinner is ADD_ROW[s] + "_showAddRowRequestImage".
ADD_ROW = {"nok": "#Table_1_1", "medical": "#Table_8_6", "other": "#Table_20_10"}


def origin() -> str:
    u = urlparse(cp_url())
    return f"{u.scheme}://{u.netloc}"


def cases_url() -> str:
    return f"{origin()}/eoutcomeservice/branch?serviceId={SERVICE_ID}"


def group_url(case_id: str, group: int) -> str:
    return f"{origin()}/case_data_group?caseId={case_id}&serviceDataGroupId={group}"


def new_form_url(case_id: str, group: int, form: int) -> str:
    return f"{origin()}/new_case_form?caseId={case_id}&serviceDataGroupId={group}&formId={form}"


def edit_url(submitted_id: str) -> str:
    return f"{origin()}/edit_submitted_form?submittedFormId={submitted_id}"
