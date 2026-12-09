import datetime as dt

from lca.evo.care_planning import FETCH_JS, fetch_all, rows_to_csv, visits_query_url, FIELD_MAP
from lca.tracker.vendor.build_tracker import read_cp


def _row(**over):
    r = {FIELD_MAP["Visit ID"]: 1, FIELD_MAP["Branch"]: "Coventry Branch",
         FIELD_MAP["Planned Start"]: "2026-12-08T09:00:00.000Z", FIELD_MAP["Planned End"]: "2026-12-08T09:30:00.000Z",
         FIELD_MAP["Service User"]: "Test, Alpha", FIELD_MAP["Carer"]: "Carer, Bravo", FIELD_MAP["Status"]: "Completed",
         FIELD_MAP["Check In"]: "2026-12-08T09:01:00.000Z", FIELD_MAP["Check Out"]: "2026-12-08T09:25:00.000Z",
         FIELD_MAP["Note"]: "ok", "isDeleted": False}
    r.update(over)
    return r


def test_query_url_end_is_exclusive_next_day():
    u = visits_query_url(dt.date(2026, 12, 8), dt.date(2026, 12, 8), 0)
    assert u.startswith("/rest/v3/visits/_lite?start=0&limit=500&column=startDateTime&direction=0&mql=")
    assert "startDateTime>=2026-12-08T00:00:00.000Z" in u
    assert "startDateTime<2026-12-09T00:00:00.000Z" in u


def test_fetch_js_uses_getitem():
    assert "localStorage.getItem('key')" in FETCH_JS
    assert "localStorage.key" not in FETCH_JS
    assert "X-Client-Type" in FETCH_JS


def test_drops_deleted_and_preston(tmp_path):
    rows = [_row(isDeleted=True), _row(**{FIELD_MAP["Branch"]: "Preston Branch"}), _row()]
    assert rows_to_csv(rows, tmp_path / "n.csv") == 1
    assert rows_to_csv(rows, tmp_path / "m.csv", include_preston=True) == 2


def test_cp_csv_unicode_roundtrip(tmp_path):
    rows = [_row(**{FIELD_MAP["Service User"]: "O'Brien, Zoë", FIELD_MAP["Note"]: "Left early – client asked"})]
    p = tmp_path / "n.csv"
    rows_to_csv(rows, p)
    back = read_cp(str(p))
    assert back[0]["su"] == "O'Brien, Zoë"
    assert back[0]["note"] == "Left early – client asked"


def test_fetch_all_pages():
    calls = []

    class FakePage:
        def evaluate(self, js, url):
            calls.append(url)
            n = [500, 500, 3][len(calls) - 1]
            return {"results": [{"i": i} for i in range(n)]}

    rows = fetch_all(FakePage(), dt.date(2026, 12, 8), dt.date(2026, 12, 8))
    assert len(rows) == 1003 and len(calls) == 3
    assert ["start=0&" in calls[0], "start=500&" in calls[1], "start=1000&" in calls[2]] == [True] * 3


def test_rows_without_planned_start_skipped(tmp_path):
    rows = [_row(**{FIELD_MAP["Planned Start"]: None}), _row()]
    p = tmp_path / "n.csv"
    assert rows_to_csv(rows, p) == 1
    assert len(read_cp(str(p))) == 1


def test_service_user_falls_back_to_case_name(tmp_path):
    r = _row()
    del r[FIELD_MAP["Service User"]]
    r["customerCase"] = {"customerName": "Test, Golf"}
    p = tmp_path / "n.csv"
    rows_to_csv([r], p)
    assert read_cp(str(p))[0]["su"] == "Test, Golf"


def test_object_values_use_their_name(tmp_path):
    r = _row(**{FIELD_MAP["Carer"]: {"id": 5, "fullName": "Carer, Hotel"}})
    p = tmp_path / "n.csv"
    rows_to_csv([r], p)
    assert read_cp(str(p))[0]["carer"] == "Carer, Hotel"


def test_field_map_matches_real_keys():
    assert FIELD_MAP["Service User"] == "customer" and FIELD_MAP["Carer"] == "assignee"
