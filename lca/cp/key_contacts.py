"""Fills and saves a client's Key Contacts Form (formId 9187, data group 3140).

Each client has ONE Key Contacts Form; a second new one would replace the first.
So an existing form is opened for editing and only new people are added, one per row.
Rows already on the form are never changed. Problems name sections or row numbers, never people.
"""
import time
from dataclasses import dataclass

from lca.cp import selectors as cs
from lca.cp.case import submitted_forms
from lca.cp.formfill import FormNotSaved, FormProblems, field_ids, set_fields, submit

SECTIONS = ("nok", "medical", "other")
TYPES: dict[str, list[str]] = {
    "nok": "Mother|Father|Sister|Brother|Husband|Wife|Daughter|Son|Niece|Nephew|Friend|Granddaughter|Grandson|Family|Other".split("|"),
    "medical": "GP|Nurse|Pharmacist|Key Holder|Other".split("|"),
    "other": "Gas|Electric|Water|Benefit Inquiry|Care Quality Commission|Other".split("|"),
}
FIRST_ROW: dict[str, list[str]] = {
    "nok": ["2_2", "3_3", "4_4", "26_5"],
    "medical": ["9_7", "10_8", "27_9"],
    "other": ["21_11", "22_12", "28_13"],
}
ADD_ROW_WAIT_S = 20


class SeveralForms(Exception):
    def __init__(self, count: int):
        super().__init__(f"{count} Key Contacts forms")
        self.count = count


@dataclass
class Contact:
    section: str
    name: str
    type: str
    details: str = ""
    emergency: bool = False


@dataclass
class SaveResult:
    added: int
    already_there: int
    edited_existing: bool


def _norm(name: str) -> str:
    return " ".join((name or "").lower().split())


def validate(contacts: list[Contact]) -> list[str]:
    problems = []
    for i, c in enumerate(contacts, 1):
        if c.section not in SECTIONS:
            problems.append(f"row {i}: unknown section")
        elif not _norm(c.name):
            problems.append(f"row {i}: name missing")
        elif c.type.strip().lower() not in [t.lower() for t in TYPES[c.section]]:
            problems.append(f"row {i}: type not in list")
    return problems


def _table(section: str) -> str:
    return cs.ADD_ROW[section] + "_Table"


def _col(cid: str) -> str:
    return cid.split("_")[0]


def _rows(page, section: str) -> list[list[str]]:
    """The table's rows as lists of component ids, in the order name, type, [emergency], details."""
    cols = [_col(c) for c in FIRST_ROW[section]]
    ids = [c for c in field_ids(page, _table(section)) if _col(c) in cols]
    rows, cur = [], {}
    for cid in ids:
        col = _col(cid)
        if col in cur:
            rows.append(cur); cur = {}
        cur[col] = cid
        if len(cur) == len(cols):
            rows.append(cur); cur = {}
    if cur:
        rows.append(cur)
    return [[r.get(c, "") for c in cols] for r in rows]


def _value(page, cid: str) -> str:
    return page.evaluate(
        "cid => { const e = document.getElementById('textarea_form_component_' + cid) || document.getElementById('form_component_' + cid);"
        " return e ? e.value : ''; }", cid)


def _is_blank(page, row: list[str]) -> bool:
    """A row is free only if nothing at all is in it (an unset Emergency default doesn't count)."""
    return page.evaluate("""ids => ids.every((cid, i) => {
        const e = document.getElementById('textarea_form_component_' + cid) || document.getElementById('form_component_' + cid);
        if (!e) return true;
        if (e.tagName === 'SELECT') return i === 2 && ids.length === 4 ? true
            : (e.value === '' || (e.options[e.selectedIndex] || {}).text === 'Select');
        return !e.value.trim(); })""", row)


def _names_on_form(page) -> dict[str, set[str]]:
    return {s: {_norm(_value(page, r[0])) for r in _rows(page, s)} - {""} for s in SECTIONS}


def _add_row(page, section: str) -> list[str]:
    before = len(_rows(page, section))
    anchor = cs.ADD_ROW[section]
    page.locator(anchor).first.click()
    spinner = page.locator(anchor + "_showAddRowRequestImage")
    end = time.monotonic() + ADD_ROW_WAIT_S
    while time.monotonic() < end:
        busy = spinner.count() and spinner.first.is_visible()
        rows = _rows(page, section)
        if not busy and len(rows) > before:
            return rows[-1]
        page.wait_for_timeout(200)
    raise FormProblems([f"{section}: could not add a row"])


def _fill_row(page, section: str, row: list[str], c: Contact) -> None:
    ops = [("S", row[0], c.name.strip()), ("S", row[1], c.type.strip())]
    if section == "nok":
        ops.append(("S", row[2], "Yes" if c.emergency else "No"))
    if c.details:
        ops.append(("S", row[-1], c.details))
    try:
        set_fields(page, ops)
    except FormProblems as e:
        msgs = []
        for p in e.problems:
            kind = p.split()[0]
            msgs.append(f"{section}: type not on the form" if kind == "NOOPT" else f"{section}: field not found")
        raise FormProblems(list(dict.fromkeys(msgs))) from None


def save_key_contacts(page, case_id: str, contacts: list[Contact]) -> SaveResult:
    problems = validate(contacts)
    if problems:
        raise FormProblems(problems)
    existing = submitted_forms(page, case_id, cs.GROUP_KEY_CONTACTS)
    if len(existing) > 1:
        raise SeveralForms(len(existing))
    page.goto(cs.edit_url(existing[0]) if existing else cs.new_form_url(case_id, cs.GROUP_KEY_CONTACTS, cs.FORM_KEY_CONTACTS))
    page.locator(cs.SUBMIT).first.wait_for(state="visible", timeout=30000)

    added = already = 0
    new_names: dict[str, set[str]] = {s: set() for s in SECTIONS}
    for section in SECTIONS:
        todo = [c for c in contacts if c.section == section]
        if not todo:
            continue
        rows = _rows(page, section)
        if not rows:
            raise FormProblems([f"{section}: table not found"])
        names = {_norm(_value(page, r[0])) for r in rows} - {""}
        free = [r for r in rows if _is_blank(page, r)]
        for c in todo:
            if _norm(c.name) in names:
                already += 1
                continue
            row = free.pop(0) if free else _add_row(page, section)
            _fill_row(page, section, row, c)
            names.add(_norm(c.name))
            new_names[section].add(_norm(c.name))
            added += 1
    if added:
        submit(page, cs.GROUP_KEY_CONTACTS)
        _confirm_saved(page, case_id, new_names)
    return SaveResult(added=added, already_there=already, edited_existing=bool(existing))


def _confirm_saved(page, case_id: str, new_names: dict[str, set[str]]) -> None:
    """Back on the list is not enough: reopen the one saved form and check every added person is on it."""
    try:
        ids = submitted_forms(page, case_id, cs.GROUP_KEY_CONTACTS)
    except Exception:
        raise FormNotSaved("could not check the saved form") from None
    if len(ids) != 1:
        raise FormNotSaved("saved form not found")
    page.goto(cs.edit_url(ids[0]))
    page.locator(cs.SUBMIT).first.wait_for(state="visible", timeout=30000)
    on_form = _names_on_form(page)
    if any(not want <= on_form[s] for s, want in new_names.items()):
        raise FormNotSaved("added people not on the saved form")
