"""Pulls Care Planning visits (cloud6.mobizio.com) through the app's own REST API,
inside Ash's signed-in browser tab, and writes the notes CSV the tracker reads."""
import csv
import datetime as dt
from pathlib import Path

CSV_COLUMNS = ["Visit ID", "Branch", "Planned Start", "Planned End", "Service User", "Carer",
               "Status", "Check In", "Check Out", "Note"]

# JSON field for each CSV column. Dotted paths reach into nested objects.
# Key names CONFIRMED by the probe on Ash's laptop, 09/12/2026.
FIELD_MAP = {
    "Visit ID": "id",
    "Branch": "branchName",
    "Planned Start": "startDateTime",
    "Planned End": "endDateTime",
    "Service User": "customer",
    "Carer": "assignee",
    "Status": "status",
    "Check In": "checkInDateTime",
    "Check Out": "checkOutDateTime",
    "Note": "note",
}

# Used when the main field is empty.
FIELD_FALLBACKS = {
    "Service User": ["customerCase.customerName"],
}

PAGE_SIZE = 500

# Runs inside the cloud6.mobizio.com page. Must use getItem('key'): localStorage.key
# is a built-in function and the call then fails with 401 invalid_token.
FETCH_JS = """async (url) => {
  const r = await fetch(url, {headers: {
    'Authorization': 'Bearer ' + localStorage.getItem('key'),
    'X-Client-Type': 'UI'}});
  if (!r.ok) { return {error: r.status}; }
  return await r.json();
}"""


class CarePlanningError(Exception):
    pass


def visits_query_url(start: dt.date, end: dt.date, offset: int) -> str:
    nxt = end + dt.timedelta(days=1)
    return (f"/rest/v3/visits/_lite?start={offset}&limit={PAGE_SIZE}&column=startDateTime&direction=0"
            f"&mql=startDateTime>={start:%Y-%m-%d}T00:00:00.000Z,startDateTime<{nxt:%Y-%m-%d}T00:00:00.000Z")


def fetch_all(page, start: dt.date, end: dt.date) -> list[dict]:
    rows: list[dict] = []
    offset = 0
    while True:
        data = page.evaluate(FETCH_JS, visits_query_url(start, end, offset))
        if not isinstance(data, dict) or "error" in data:
            code = data.get("error") if isinstance(data, dict) else "unknown"
            raise CarePlanningError(f"Care Planning returned {code}")
        batch = data.get("results") or []
        rows.extend(batch)
        if len(batch) < PAGE_SIZE:
            return rows
        offset += PAGE_SIZE


def _get(row: dict, dotted: str):
    cur = row
    for part in dotted.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    if isinstance(cur, dict):  # an object (e.g. a person): use its name
        for k in ("fullName", "name", "customerName", "displayName"):
            if cur.get(k):
                return cur[k]
        return None
    return cur


def field(row: dict, col: str):
    v = _get(row, FIELD_MAP[col])
    for alt in FIELD_FALLBACKS.get(col, []):
        if v not in (None, ""):
            break
        v = _get(row, alt)
    return v


def rows_to_csv(results: list[dict], path: Path, include_preston: bool = False) -> int:
    n = 0
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(CSV_COLUMNS)
        for r in results:
            if r.get("isDeleted") is True:
                continue
            branch = str(field(r, "Branch") or "")
            if not include_preston and branch.strip().lower().startswith("preston"):
                continue
            if not field(r, "Planned Start"):
                continue  # the tracker cannot place a visit with no planned start
            vals = []
            for col in CSV_COLUMNS:
                v = field(r, col)
                vals.append("" if v is None else str(v))  # timestamps kept exactly as the API gives them (UTC)
            w.writerow(vals)
            n += 1
    return n
