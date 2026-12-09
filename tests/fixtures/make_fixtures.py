"""Builds made-up EMS exports and Care Planning CSVs for tests. No real people."""
import csv
import openpyxl

CP_COLUMNS = ["Visit ID", "Branch", "Planned Start", "Planned End", "Service User", "Carer",
              "Status", "Check In", "Check Out", "Note"]


def make_ems(path, title, rows):
    """rows: dicts with su, funder, date (dd/mm/yyyy), ps, pe, pdur (h), carer, book_on, book_off, em (h)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([title])
    ws.append(["Service User", "Funder", "", "Date", "Start", "End", "Hours"])
    for r in rows:
        line = [None] * 22
        line[0], line[1], line[3] = r["su"], r.get("funder", "Coventry City Council"), r["date"]
        line[4], line[5], line[6] = r["ps"], r["pe"], r["pdur"]
        line[13], line[14], line[17], line[20] = r["carer"], r.get("book_on"), r.get("book_off"), r.get("em")
        ws.append(line)
    wb.save(path)
    return path


def make_cp_csv(path, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CP_COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in CP_COLUMNS})
    return path


DAY = "08/12/2026"
TITLE = "EMS Analysis - Detail - 08/12/2026 to 08/12/2026"


def _call(su, carer, ps, pe, stayed_min):
    on_h, on_m = map(int, ps.split(":"))
    off = on_h * 60 + on_m + stayed_min
    return dict(su=su, date=DAY, ps=ps, pe=pe, pdur=0.5, carer=carer,
                book_on=f"{ps}:00", book_off=f"{off // 60:02d}:{off % 60:02d}:00", em=stayed_min / 60)


STANDARD_EMS = [
    _call("Test, Alpha", "Carer, Bravo", "08:00", "08:30", 30),
    _call("Test, Charlie", "Carer, Bravo", "09:00", "09:30", 12),
    _call("Test, Delta", "Carer, Echo", "10:00", "10:30", 12),
    _call("Test, Foxtrot", "Carer, Echo", "11:00", "11:30", 50),
]


def _cp(i, su, carer, h, note):
    return {"Visit ID": str(1000 + i), "Branch": "Coventry Branch",
            "Planned Start": f"2026-12-08T{h:02d}:00:00.000Z", "Planned End": f"2026-12-08T{h:02d}:30:00.000Z",
            "Service User": su, "Carer": carer, "Status": "Completed",
            "Check In": f"2026-12-08T{h:02d}:00:00.000Z", "Check Out": f"2026-12-08T{h:02d}:20:00.000Z",
            "Note": note}


STANDARD_CP = [
    _cp(1, "Test, Alpha", "Carer, Bravo", 8, "All care given as planned."),
    _cp(2, "Test, Charlie", "Carer, Bravo", 9, "Client asked me to leave early."),
    _cp(3, "Test, Delta", "Carer, Echo", 10, ""),
    _cp(4, "Test, Foxtrot", "Carer, Echo", 11, "All care given."),
]


def standard_day(tmp_path):
    ems = make_ems(tmp_path / "ems.xlsx", TITLE, STANDARD_EMS)
    cp = make_cp_csv(tmp_path / "notes.csv", STANDARD_CP)
    return ems, cp
