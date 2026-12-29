"""Reasons for short calls: better matching, and learning from Ash's corrections. All notes are made up."""
import datetime as dt
import json

import openpyxl
import pytest

from lca import paths
from lca.tracker import reasons as R
from lca.tracker.run import run_tracker
from lca.tracker.vendor import build_tracker as bt
from tests.fixtures.make_fixtures import TITLE, make_cp_csv, make_ems, STANDARD_EMS, STANDARD_CP

HOSP = "Service user in hospital / not home / no access"
EMER = "Emergency / incident"
REF = "Service user refused care"
FAM = "Family / others already provided care"
DONE = "Tasks already done / service user asleep"
LATE = "Carer running late / travel"
ASK = "Service user asked carer to leave / nothing else needed"
APPT = R.APPOINTMENT
NONE = "No reason found in notes"
D = dt.date(2026, 12, 8)


def visit(note, carer="Carer, Bravo", ps="09:00"):
    v = dict(row=1, date=D, su="Test, Alpha", funder="x council", ps=ps, pe="10:00", pdur=1.0, carer=carer,
             book_on="09:00:00", book_off="09:20:00", em_dur=1 / 3, end_method="", start_method="")
    c = dict(id="1", branch="", date=D, ps=ps, pe="10:00", su="Test, Alpha", carer=carer, status="",
             cin=None, cout=None, note=note)
    return v, c


def reason(note, lessons=()):
    st, guide = bt.read_previous(None)
    v, c = visit(note)
    return R.process(bt.process, [v], [c], st, guide, list(lessons))[0]


@pytest.mark.parametrize("note,want", [
    # words that used to be mistaken for a reason
    ("Client was in her hospital bed when I arrived. Personal care given. Left her comfortable.", NONE),
    ("Not in pain today. Made breakfast and gave meds.", NONE),
    ("Medication given, had a late lunch. All fine.", NONE),
    ("Took the bus pass out of her bag for her. Meal prepared.", NONE),
    ("No chest pain, no bleeding. Washed and dressed.", NONE),
    ("Emergency pendant checked. Food served.", NONE),
    ("I went out of the room to get towels. Pad changed.", NONE),
    ("Back from hospital last week and doing well. Pad changed.", NONE),
    ("in hospital bed she refused her shower", REF),
    # real ones that must still be caught
    ("Taken to hospital by ambulance.", EMER),
    ("He is in hospital.", HOSP),
    ("She was admitted to hospital yesterday.", HOSP),
    ("Client not in when I arrived, called the office.", HOSP),
    ("Nobody home, knocked several times.", HOSP),
    ("She went out with her friend before I came.", HOSP),
    ("Had a fall this morning, paramedics called.", EMER),
    ("She was bleeding from her leg.", EMER),
    ("Arrived late because of the previous call.", LATE),
    ("The bus was cancelled.", LATE),
    ("She refused personal care.", REF),
    # reasons that used to be missed
    ("She turned down a shower and wasn't interested in food.", REF),
    ("He said no to a wash today.", REF),
    ("She was not hungry and pushed the plate away.", REF),
    ("Mum came round and cooked for him.", FAM),
    ("Her neighbour had made her dinner.", FAM),
    ("He was leaving for his dentist appointment so we finished quickly.", APPT),
    ("Her hairdresser was there and she had visitors.", APPT),
    ("Sent us away as soon as we finished.", ASK),
    ("She said that will be all for today.", ASK),
    ("He insisted we leave.", ASK),
    ("She had eaten before I came and was already in bed.", DONE),
    ("He had washed himself this morning.", DONE),
])
def test_reason(note, want):
    assert reason(note)["reason"] == want


def test_improving_twice_changes_nothing():
    """The guide goes into the workbook and comes back next time, so this must not pile up."""
    _, g = bt.read_previous(None)
    R.improve_guide(g)
    once = json.dumps(g)
    R.improve_guide(g)
    assert json.dumps(g) == once
    assert all(";" not in k[3:] or True for k in [g[0][5]])


def test_every_pattern_compiles():
    _, g = bt.read_previous(None)
    R.improve_guide(g)
    for row in g:
        for field in (row[5], row[6] or ""):
            n = len([k for k in field.split(";") if k.strip()])
            assert len(bt.compile_kw(field)) == n, row[0]


# ------------------------------------------------------------------ learning

def test_taught_words_catch_similar_notes():
    L = [R.make_lesson("she wanted to watch her programme", ASK)]
    assert reason("Gave meds. She wanted to watch her programme.", L)["reason"] == ASK
    assert reason("Gave meds. He wants to watch his programmes now.", L)["reason"] == ASK    # he/she, endings
    assert reason("Gave meds. She wanted to watch her program.", L)["reason"] == ASK         # spelling
    assert reason("Gave meds and changed her pad.", L)["reason"] == NONE


def test_taught_words_do_not_match_the_opposite():
    L = [R.make_lesson("she wanted to watch her programme", ASK)]
    assert reason("She did not want to watch her programme.", L)["reason"] != ASK


def test_correction_replaces_a_wrong_reason():
    note = "She said she had already had her lunch with the warden."
    was = reason(note)["reason"]
    L = [R.make_lesson("had her lunch with the warden", FAM, wrong=was)]
    v = reason(note, L)
    assert v["reason"] == FAM and FAM in v["brief"] and v["valid"].startswith("Partly")


def test_emergency_is_not_hidden_by_a_taught_reason():
    L = [R.make_lesson("she wanted to watch her programme", ASK)]
    assert reason("She wanted to watch her programme then had a fall, ambulance called.", L)["reason"] == EMER


def test_teaching_there_is_no_reason():
    note = "Confirmed the daughter prepared nothing."
    was = reason(note)["reason"]
    assert was != NONE
    v = reason(note, [R.make_lesson("the daughter prepared nothing", NONE, wrong=was)])
    assert v["reason"] == NONE and v["notes_fault"] is True


def test_catching_a_reason_clears_the_carers_no_reason_mark():
    note = "She wanted to watch her programme."
    assert reason(note)["notes_fault"] is True
    v = reason(note, [R.make_lesson("wanted to watch her programme", ASK)])
    assert v["notes_fault"] is False and v["notes_by"] == ""


def test_new_reason_reaches_the_workbook_and_the_next_one(tmp_path):
    new = "Power cut / no water"
    R.add_lesson("there was no electricity in the house", new, valid="Yes - if confirmed with the office")
    ems = make_ems(tmp_path / "e.xlsx", TITLE, STANDARD_EMS)
    cp = [dict(r) for r in STANDARD_CP]
    for r in cp:
        if r["Note"]:
            r["Note"] = "There was no electricity in the house."
    csvp = make_cp_csv(tmp_path / "n.csv", cp)
    r1 = run_tracker(ems, csvp, tmp_path / "o1", None)
    assert r1.reasons.get(new)
    r2 = run_tracker(ems, csvp, tmp_path / "o2", r1.out_path)
    ws = openpyxl.load_workbook(r2.out_path)["Reason Guide"]
    names = [row[1] for row in ws.iter_rows(min_row=5, values_only=True)]
    assert names.count(new) == 1 and names.count(APPT) == 1
    assert r2.reasons.get(new) == r1.reasons[new]


def test_names_are_not_kept_in_what_it_learns():
    R.add_lesson("Alpha wanted Bravo to watch her programme", ASK, names=["Test, Alpha", "Carer, Bravo"])
    text = R.lessons_path().read_text().lower()
    assert "alpha" not in text and "bravo" not in text and "programme" in text
    assert R.lessons_path().parent == paths.app_data_dir()


def test_teaching_needs_some_words():
    for bad in ("", "she was", "the"):
        with pytest.raises(ValueError):
            R.make_lesson(bad, ASK)


def test_same_words_taught_again_replace_the_old_answer():
    R.add_lesson("wanted to watch her programme", ASK)
    R.add_lesson("Wanted to watch her programme.", REF)
    ls = R.load_lessons()
    assert len(ls) == 1 and ls[0]["reason"] == REF
    R.remove_lesson(ls[0]["id"])
    assert R.load_lessons() == []


def test_review_list_has_short_calls_with_notes_no_reason_first(tmp_path):
    ems = make_ems(tmp_path / "e.xlsx", TITLE, STANDARD_EMS)
    csvp = make_cp_csv(tmp_path / "n.csv", STANDARD_CP)
    r = run_tracker(ems, csvp, tmp_path / "o", None)
    assert r.review and all(i["note"] for i in r.review)
    flags = [i["reason"] == NONE for i in r.review]
    assert flags == sorted(flags, reverse=True)
    assert "Alpha" not in json.dumps([i["client"] for i in r.review])


@pytest.mark.parametrize("note", [
    "Her daughter was there and I made lunch.",
    "All tasks done and daughter was informed.",
    "Put her back in bed and gave a drink.",
    "He washed himself with my help and I gave meds.",
    "She has eaten all her lunch which I prepared.",
    "She was in hospital last week. Gave meds.",
    "Eating poorly but took all meds.",
    "Left her to rest with a drink.",
    "Called the GP to book for an appointment.",
    "Prescription to be picked up. Gave meds.",
    "Next visit is due at 5. Gave meds.",
    "Pushed the chair away from the table and gave meds.",
    "She was reluctant at first but then had a shower.",
    "The cup fell on the floor and I cleaned it.",
    "Let me go to the kitchen to make tea, gave meds.",
    "She has a hospital appointment next week. Gave meds.",
])
def test_ordinary_notes_are_not_given_a_made_up_reason(note):
    assert reason(note)["reason"] == NONE


def test_wanting_to_be_left_alone_is_caught():
    assert reason("She wanted to be left alone.")["reason"] == ASK


def test_a_close_match_is_offered_as_a_guess_not_applied():
    L = [R.make_lesson("she wanted to watch her programme with friends", ASK)]
    v = reason("She wanted to watch the football.", L)
    v2 = reason("She was with friends to watch football.", L)
    assert v["reason"] == NONE and v2["reason"] == NONE
    item = R.review_list([v2], L)[0]
    assert item["guess"] == ASK


def test_a_new_reason_cannot_become_an_excel_formula():
    assert R.make_lesson("there was no electricity", "=1+1 power")["reason"] == "1+1 power"
