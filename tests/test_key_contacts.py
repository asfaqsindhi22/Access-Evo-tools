import os

import pytest
from playwright.sync_api import sync_playwright

from lca.cp.formfill import FormProblems
from lca.cp.key_contacts import Contact, save_key_contacts, validate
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
        yield b.new_page()
        b.close()


def _rows(fake, section):
    return [r for r in fake.key_contacts.get("501", []) if r["section"] == section]


def test_new_form_one_person_per_row(fake, page):
    contacts = [
        Contact("nok", "Alpha Daughter", "daughter", "07700 900001\n1 High St", emergency=True),
        Contact("nok", "Bravo Son", "Son", "07700 900002"),
        Contact("medical", "Dr Charlie", "GP", "Practice, 01234"),
        Contact("other", "Delta Council", "Other", "Social worker"),
    ]
    r = save_key_contacts(page, "501", contacts)
    assert (r.added, r.already_there, r.edited_existing) == (4, 0, False)
    nok = _rows(fake, "nok")
    assert [n["name"] for n in nok] == ["Alpha Daughter", "Bravo Son"]
    assert nok[0]["emergency"] == "Yes" and nok[1]["emergency"] == "No"
    assert nok[0]["type"] == "Daughter" and nok[0]["details"] == "07700 900001\n1 High St"
    assert len(_rows(fake, "medical")) == 1 and len(_rows(fake, "other")) == 1
    assert fake.submissions == 1


def test_existing_form_is_edited_not_replaced(fake, page):
    original = {"section": "nok", "name": "Alpha Daughter", "type": "Daughter", "emergency": "Yes", "details": "keep me"}
    fake.key_contacts["501"] = [dict(original), {"section": "medical", "name": "Dr Old", "type": "GP", "emergency": "", "details": "x"}]
    r = save_key_contacts(page, "501", [Contact("nok", "alpha  daughter", "Daughter", "new details"),
                                        Contact("nok", "Bravo Son", "Son", "07700")])
    assert (r.added, r.already_there, r.edited_existing) == (1, 1, True)
    nok = _rows(fake, "nok")
    assert nok[0] == original
    assert nok[1]["name"] == "Bravo Son"
    assert [m["name"] for m in _rows(fake, "medical")] == ["Dr Old"]
    assert fake.submissions == 1


def test_unknown_type_stops_before_submit(fake, page):
    contacts = [Contact("nok", "Echo Person", "Cousin")]
    assert validate(contacts) == ["row 1: type not in list"]
    with pytest.raises(FormProblems) as e:
        save_key_contacts(page, "501", contacts)
    assert "Echo" not in str(e.value)
    assert fake.submissions == 0


def test_live_list_differs_stops_before_submit(fake, page, monkeypatch):
    from lca.cp import key_contacts as kc
    monkeypatch.setitem(kc.TYPES, "medical", kc.TYPES["medical"] + ["Dentist"])
    with pytest.raises(FormProblems) as e:
        save_key_contacts(page, "501", [Contact("medical", "Foxtrot", "Dentist")])
    assert e.value.problems == ["medical: type not on the form"]
    assert fake.submissions == 0


def test_nothing_new_submits_nothing(fake, page):
    fake.key_contacts["501"] = [{"section": "nok", "name": "Alpha Daughter", "type": "Daughter", "emergency": "No", "details": ""}]
    r = save_key_contacts(page, "501", [Contact("nok", "Alpha Daughter", "Daughter")])
    assert (r.added, r.already_there) == (0, 1)
    assert fake.submissions == 0


def test_validate_problems_use_row_numbers():
    assert validate([Contact("nok", "", "Son"), Contact("pets", "A", "Son"), Contact("nok", "B", "Son")]) == [
        "row 1: name missing", "row 2: unknown section"]


def test_late_list_edits_existing_not_replaces(fake, page):
    """Review finding 2."""
    original = {"section": "nok", "name": "Alpha Daughter", "type": "Daughter", "emergency": "Yes", "details": "keep"}
    fake.key_contacts["501"] = [dict(original)]
    fake.group_delay_ms = 1500
    r = save_key_contacts(page, "501", [Contact("nok", "Bravo Son", "Son")])
    assert r.edited_existing and _rows(fake, "nok")[0] == original and len(_rows(fake, "nok")) == 2


def test_several_forms_stop(fake, page):
    """Review finding 5."""
    from lca.cp.key_contacts import SeveralForms
    fake.key_contacts["501"] = [{"section": "nok", "name": "A", "type": "Son", "emergency": "No", "details": ""}]
    fake.extra_forms = 1
    with pytest.raises(SeveralForms) as e:
        save_key_contacts(page, "501", [Contact("nok", "Bravo Son", "Son")])
    assert e.value.count == 2 and fake.submissions == 0


def test_save_that_did_not_stick_is_not_saved(fake, page):
    """Review finding 3: back on the group page but the people aren't on the form."""
    from lca.cp.formfill import FormNotSaved
    fake.drop_submit = True
    with pytest.raises(FormNotSaved):
        save_key_contacts(page, "501", [Contact("nok", "Bravo Son", "Son")])


def test_row_with_type_but_no_name_is_not_reused(fake, page):
    """Review finding 6."""
    kept = {"section": "medical", "name": "", "type": "Pharmacist", "emergency": "", "details": "Boots"}
    fake.key_contacts["501"] = [{"section": "nok", "name": "A", "type": "Son", "emergency": "No", "details": ""}]
    fake.key_contacts["501"].append(kept)
    # the fake drops nameless rows on save, so check the page instead: the nameless row must stay untouched
    from lca.cp import key_contacts as kc
    seen = {}
    real = kc.submit
    def spy(pg, group, **k):
        seen["types"] = pg.evaluate("() => [...document.querySelectorAll('#Table_8_6_Table select')].map(s => s.options[s.selectedIndex].text)")
        seen["names"] = pg.evaluate("() => [...document.querySelectorAll('#Table_8_6_Table input[type=text]')].map(i => i.value)")
        return real(pg, group, **k)
    kc.submit = spy
    try:
        save_key_contacts(page, "501", [Contact("medical", "Dr New", "GP")])
    finally:
        kc.submit = real
    assert seen["types"] == ["Pharmacist", "GP"] and seen["names"] == ["", "Dr New"]
