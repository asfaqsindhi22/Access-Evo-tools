"""Build the Visit Time Tracker (Lite) from an Access People Planner EMS Analysis
export plus a Care Planning notes CSV.

Usage: python build_tracker.py EMS.xlsx [CarePlanningNotes.csv] OUT.xlsx [template_or_previous_tracker.xlsx]

Rules (minimum times, tolerance, long-shift limit, ignore list, last-minute cover list)
and the Reason Guide keywords are read from the previous tracker if given, so edits
made on those sheets carry forward to the next import.
"""
import csv, re, sys, datetime as dt, collections
from zoneinfo import ZoneInfo
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.formatting.rule import FormulaRule
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter as CL
from openpyxl.comments import Comment

LON = ZoneInfo("Europe/London")
NAVY = "1F3864"
F = lambda **k: Font(name="Arial", size=k.pop("size", 10), **k)
HDR_FONT = F(bold=True, color="FFFFFF")
HDR_FILL = PatternFill("solid", fgColor=NAVY)
INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")
WRAP_TOP = Alignment(wrap_text=True, vertical="top")
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
THIN = Side(style="thin", color="D9D9D9")

STATUS_STYLE = {  # fill, font colour (from the original tracker)
    "Below minimum - reason needed": ("F8CBAD", "9C0006"),
    "Not full - met minimum": ("EEF6E8", "375623"),
    "Full visit": ("E2EFDA", "375623"),
    "No book-off": ("E7E6E6", "3A3838"),
    "No book-on": ("E7E6E6", "3A3838"),
    "No electronic log": ("E7E6E6", "3A3838"),
    "Before rule start": ("F2F2F2", "808080"),
    "Long shift - not checked": ("F2F2F2", "808080"),
    "Excluded": ("F2F2F2", "808080"),
}
COUNTED = ["Full visit", "Not full - met minimum", "Below minimum - reason needed",
           "No book-off", "No book-on", "No electronic log"]
MISSING = ["No book-off", "No book-on", "No electronic log"]

# ---------------------------------------------------------------- defaults
DEFAULT_SETTINGS = dict(check_from=dt.datetime(2026, 10, 26), tolerance=1, other_pct=0.85, long_shift_hrs=2,
                        long_call_mins=15,
                        min_table={15: 10, 30: 20, 45: 35, 60: 50},
                        ignore=["Care, Plan Admin"],
                        cover=[],
                        call_min_calls=5, red_pct=0.5, red_noreason=5, amber_pct=0.25, amber_noreason=3,
                        call_log=[], briefing=dt.datetime(2026, 11, 10, 14, 0),
                        hist_carers=[], hist_clients=[])

# Category, applies to, what it means, valid under 26/10 guidance?, action, keywords
DEFAULT_GUIDE = [
    ("Emergency / incident", "Short, Long, Missing log",
     "Fall, ambulance, 999/111, service user unwell or another emergency during the call.",
     "Yes - if the notes describe what happened",
     "Check an incident/accident form was completed and the office was told.",
     "ambulance; paramedic; 999; 111; had a fall; fell; found on the floor; found her on the floor; found him on the floor; unresponsive; chest pain; seizure; bleeding; emergency; unwell; called the doctor", "fell asleep; falling asleep; risk of fall; prevent falls; no falls"),
    ("Service user in hospital / not home / no access", "Short, Missing log",
     "The service user was in hospital, out, did not answer, or the carer could not get in.",
     "Yes - if confirmed with the office",
     "Confirm with the office/family; cancel or adjust future calls if needed.",
     "hospital; admitted; not at home; not home; no answer; no response; not in the property; went out; day centre; day center; could not get in; couldn't get in; no access; not in", ""),
    ("Service user refused care", "Short, Missing log",
     "The service user refused or declined some or all of the care offered.",
     "Yes - if the notes say what was offered and refused",
     "Monitor. If refusals repeat, raise for a care plan review / capacity check.",
     "refused; refuse; refuses; declined; decline; did not want; didn't want; does not want; doesn't want; don't want; do not want; wouldn't let; would not let; not want", "anything else; nothing else; permission; to leave; allow me; allowed me; allow us; allowed us"),
    ("Family / others already provided care", "Short",
     "Family, a partner or another person had already done the tasks or was providing care.",
     "Partly - confirm with family",
     "Confirm with the family. If it keeps happening, review whether the call is still needed.",
     "family + already; daughter + already; son + already; wife + already; husband + already; partner + already; family + done; daughter + done; son + done; wife + done; husband + done; partner + done; family member; daughter + helped; son + helped; wife + helped; husband + helped; re:\\b(son|daughter|wife|husband|partner|granddaughter|grandson|family|niece|nephew)\\b.{0,25}\\b(served|made|prepared|gave|fed|feeds|feed|will sort|sorted|will do|did)\\b; re:\\b(breakfast|lunch|dinner|tea|meal|food)\\b.{0,15}\\b(fed|feed|made|given|served|prepared|done)\\s+by\\s+(her|his|their)\\b", ""),
    ("Extra care needs (continence / distress / skin)", "Long",
     "Extra personal care, distress or skin care made the call run over.",
     "Yes",
     "If it happens often, consider asking for a longer call / care plan review.",
     "soiled; incontinent; incontinence; pad was; wet bed; changed the bed; bed sheets; distressed; agitated; anxious; crying; confused; pressure sore; skin tear", "no signs; not distressed; dry and clean; clean and dry"),
    ("Waiting / liaising (office, GP, pharmacy)", "Long",
     "The carer was waiting for, or speaking to, the office, on-call, GP, pharmacy or district nurse.",
     "Yes",
     "Check the office/on-call log matches.",
     "waited; waiting; called the office; rang the office; called office; spoke to the office; on call; oncall; called gp; rang gp; pharmacy; district nurse", ""),
    ("Tasks already done / service user asleep", "Short",
     "The service user was asleep, or had already eaten / washed / taken medication.",
     "No - on its own",
     "Query the carer: what else was offered? Was the call time still used?",
     "asleep; sleeping; already had; already eaten; already taken; already done; already washed; already dressed; already changed; just eaten; had lunch just now; re:\\b(she|he|they)\\s+(had|has had|already had)\\s+(her|his|their)?\\s*(lunch|breakfast|dinner|tea|meal)\\b", ""),
    ("Carer running late / travel", "Short, Long, Missing log",
     "The carer arrived late, was delayed by travel, or the previous call over-ran.",
     "No - rota issue",
     "Check the rota and travel time between calls.",
     "running late; late; traffic; delayed; delay; bus; previous call; last call ran", "later; latest"),
    ("Service user asked carer to leave / nothing else needed", "Short, Missing log",
     "The only reason given is that the service user said the carer could leave or needed nothing else.",
     "No - 'client said I could leave' is not good enough (26/10/2026 guidance)",
     "Query the carer for a DETAILED reason, or remind them to stay the full time.",
     "asked us to leave; asked me to leave; asked to leave; said we can go; said we could go; said you can go; said i can go; said i could go; told us we can go; told me i can go; told us we could leave; said we can leave; said we could leave; asked us to go; asked me to go; told us to leave; told me to leave; told us to go; told me to go; wanted us to leave; permission to leave; gave us permission; gave me permission; happy for us to leave; happy for me to leave; nothing else; anything else; did not need anything; didn't need anything; said she was fine; said he was fine; said she is fine; said he is fine; re:\\b(permission|allowed|allow)\\b.{0,45}\\b(leave|go|left)\\b; re:\\b(told|said|asked|shouting|shouted|wanted|happy|fine|ok|okay|let)\\b.{0,45}\\b(we|us|me|i)\\b.{0,15}\\b(could|can|to|should|may|might)\\s+(now\\s+)?(leave|go)\\b; re:\\b(we|i)\\s+(were|was)\\s+(then\\s+)?(told|given|allowed|asked)\\b.{0,40}\\b(leave|go)\\b; re:\\b(shout\\w*|scream\\w*|yell\\w*|told|asked)\\b.{0,20}\\b(get|go)\\s+out\\b(?!\\s+of\\s+(bed|the\\s+bed|chair)); re:\\bany\\s?th\\w{2,5}\\s+else\\b.{0,50}\\b(no|nothing|fine|not)\\b; re:\\bnoth\\w{2,5}\\s+(else|more)\\b; re:\\b(son|daughter|wife|husband|partner|family|grandson|granddaughter)\\b.{0,40}\\b(will|would|was going to|is going to|gonna)\\b.{0,30}\\b(feed|give|do|sit|stay|look after|take care)\\b; re:\\bpermi\\w*\\b; re:\\b(no|nothing|not)\\b.{0,25}\\b(required|needed|require)\\b; re:\\b(don'?t|doesn'?t|do not|does not|didn'?t|did not)\\s+(need|want)\\s+any\\w*; re:\\b(you|u)\\s+(can|could|may)?\\s*(go|leave)\\b; re:\\bnoth\\w*\\s+(else\\s+|more\\s+)?to\\s+do\\b; re:\\b(doesn'?t|does not|don'?t|do not)\\s+like\\b.{0,30}\\bstay; re:\\b(wanna|want\\w*|wish\\w*)\\b.{0,30}\\b(alone|private|privacy|space|rest|sleep|spend time)\\b", ""),
]
# skip-words that earlier versions added by default and are now removed (dropped even from older trackers)
RETIRED_SKIP = {"Service user refused care": {"to go"}}

FIXED_CATS = [  # set by the import, not by keywords
    ("No reason found in notes", "Short, Long, Missing log",
     "Notes were written but give no reason for the time difference.", "No",
     "Query the carer for a reason.", "", ""),
    ("No care notes written", "Short, Long, Missing log",
     "The Care Planning visit has no notes.", "No",
     "Chase the carer to complete the notes.", "", ""),
    ("No Care Planning record", "Short, Long, Missing log",
     "No matching visit was found in Care Planning for this call.", "Check",
     "Check the visit in Care Planning (it may have been moved or re-timed).", "", ""),
]
NO_REASON_NEEDED = "Full visit - no reason needed"
MET_MIN = "Met minimum - no reason needed"

# ---------------------------------------------------------------- helpers
def norm(s):
    s = re.sub(r"\(.*?\)", " ", (s or "").lower())
    return " ".join(sorted(t for t in re.sub(r"[^a-z ]", " ", s).split() if t))

def call_type(su, funder):
    """Client type from the EMS export: Short term / Private / NHS CCG / Long term (council funded)."""
    f = str(funder or "").strip().lower()
    if "(st)" in str(su).lower() or f.endswith("- st") or f == "ccc- st":
        return "Short term"
    if "(p)" in str(su).lower() or not f or ("council" not in f and "ccg" not in f and "nhs" not in f and "icb" not in f):
        return "Private"
    if "ccg" in f or "nhs" in f or "icb" in f:
        return "NHS CCG"
    return "Long term"

def dstat(v):
    return f"{v['ctype']} - {v['status']}"

def hm_to_min(t):
    if t is None or t == "":
        return None
    if isinstance(t, dt.time):
        return t.hour * 60 + t.minute
    if isinstance(t, dt.datetime):
        return t.hour * 60 + t.minute
    m = re.match(r"(\d{1,2}):(\d{2})", str(t))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None

def hhmm(t):
    if t is None or t == "":
        return ""
    if isinstance(t, (dt.time, dt.datetime)):
        return t.strftime("%H:%M")
    return str(t)[:5]

def fmt_time(t):
    if t is None or t == "":
        return ""
    if isinstance(t, (dt.time, dt.datetime)):
        return t.strftime("%H:%M:%S")
    return str(t)

def to_num(x):
    if x is None or x == "":
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None

def sentences(note):
    note = re.sub(r"\s+", " ", (note or "").replace("\u2019", "'").replace("\u2018", "'")).strip()
    return [s.strip(" *-") for s in re.split(r"(?<=[.!?])\s+|\s\*\s*", note) if s.strip(" *-")]

def compile_kw(kws):
    pats = []
    for kw in [k.strip() for k in (kws or "").split(";") if k.strip()]:
        if kw.lower().startswith("re:"):          # advanced: a regular expression (no ';' inside)
            try:
                pats.append([re.compile(kw[3:].strip(), re.I)])
            except re.error:
                pass
            continue
        parts = [p.strip().lower() for p in kw.split("+") if p.strip()]
        pats.append([re.compile(r"(?<![a-z])" + re.escape(p) + r"(?![a-z])") for p in parts])
    return pats

def window(sent, m, before=45, after=75):
    """Part of the sentence around the keyword, cut at word boundaries."""
    a, b = max(0, m.start() - before), min(len(sent), m.end() + after)
    if a > 0:
        sp = sent.find(" ", a)
        a = sp + 1 if 0 <= sp < m.start() else a
    if b < len(sent):
        sp = sent.rfind(" ", m.end(), b)
        b = sp if sp > m.end() else b
    return ("..." if a > 0 else "") + sent[a:b].strip() + ("..." if b < len(sent) else "")

def snippet(s, n=140):
    s = s.strip()
    return s if len(s) <= n else s[: n - 3].rsplit(" ", 1)[0] + "..."

# ---------------------------------------------------------------- history (carried from tracker to tracker)
HC_HDR = ["Date", "Carer", "After briefing", "Calls checked", "Below minimum", "Below min - no valid reason",
          "Below min - client/family asked to leave", "Below min - other client-led reason", "Mins under minimum",
          "Sum % stayed", "Timed calls"]
HS_HDR = ["Date", "Service User", "Funder", "Calls checked", "Below minimum", "Asked to leave - service user",
          "Asked to leave - family", "Refused care", "Sum % stayed", "Timed calls", "Carers reporting asked-to-leave",
          "Latest asked-to-leave quote"]

def read_history(wb):
    hc, hs = [], []
    if "History - Carers" in wb.sheetnames:
        for r in wb["History - Carers"].iter_rows(min_row=2, max_col=len(HC_HDR), values_only=True):
            if r[0] and r[1]:
                hc.append(list(r))
    if "History - Clients" in wb.sheetnames:
        for r in wb["History - Clients"].iter_rows(min_row=2, max_col=len(HS_HDR), values_only=True):
            if r[0] and r[1]:
                hs.append(list(r))
    return hc, hs

def as_date(x):
    return x.date() if isinstance(x, dt.datetime) else x

# ---------------------------------------------------------------- read previous settings / guide
def read_previous(path):
    st = dict(DEFAULT_SETTINGS); guide = list(DEFAULT_GUIDE)
    if not path:
        return st, guide
    try:
        wb = openpyxl.load_workbook(path, data_only=True)
    except Exception:
        return st, guide
    if "Settings" in wb.sheetnames:
        ws = wb["Settings"]
        if str(ws["A12"].value or "").startswith("MINIMUM"):  # original tracker or this one
            v = ws["B5"].value
            st["check_from"] = v if isinstance(v, dt.datetime) else None
            st["tolerance"] = ws["B6"].value if ws["B6"].value is not None else 1
            st["other_pct"] = ws["B7"].value or 0.85
            st["long_shift_hrs"] = ws["B10"].value
            mt = {}
            for r in range(14, 26):
                a, b = ws.cell(r, 1).value, ws.cell(r, 2).value
                if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                    mt[int(round(a))] = b
            if mt:
                st["min_table"] = mt
            ign = [ws.cell(r, 1).value for r in range(30, 60) if ws.cell(r, 1).value]
            if ign:
                st["ignore"] = [str(x) for x in ign]
            if str(ws["D28"].value or "").startswith("Last-minute"):
                st["cover"] = [str(ws.cell(r, 4).value) for r in range(30, 60) if ws.cell(r, 4).value]
            if str(ws["A11"].value or "").startswith("Flag a LONG"):
                st["long_call_mins"] = ws["B11"].value or 15
            if str(ws["F4"].value or "").startswith("CARERS TO CALL"):
                for key, cell in [("call_min_calls", "G5"), ("red_pct", "G6"), ("red_noreason", "G7"),
                                  ("amber_pct", "G8"), ("amber_noreason", "G9")]:
                    if isinstance(ws[cell].value, (int, float)):
                        st[key] = ws[cell].value
    if "Settings" in wb.sheetnames and str(wb["Settings"]["F12"].value or "").startswith("Carer briefing"):
        v_ = wb["Settings"]["G12"].value
        st["briefing"] = v_ if isinstance(v_, dt.datetime) else None
    st["hist_carers"], st["hist_clients"] = read_history(wb)
    if "Call Log" in wb.sheetnames:
        ws = wb["Call Log"]
        if str(ws["A4"].value or "").startswith("Carer"):
            st["call_log"] = [(str(r[0]).strip(), r[1], r[2]) for r in ws.iter_rows(min_row=5, max_col=3, values_only=True)
                              if r[0] and (r[1] not in (None, "") or r[2] not in (None, ""))]
    if "Reason Guide" in wb.sheetnames:
        ws = wb["Reason Guide"]
        rows = []
        for r in ws.iter_rows(min_row=5, values_only=True):
            r = list(r) + [None] * 9
            if r[1] and r[7] and not str(r[7]).startswith("(set by"):
                rows.append((r[1], r[2] or "", r[3] or "", r[4] or "", r[5] or "", r[7] or "", r[8] or ""))
        if rows:
            defaults = {g[0]: g for g in DEFAULT_GUIDE}
            merged = []
            for r in rows:
                d = defaults.get(r[0])
                if d:
                    def union(a, b):
                        have = [k.strip() for k in str(a or "").split(";") if k.strip()]
                        low = {k.lower() for k in have}
                        return "; ".join(have + [k.strip() for k in str(b or "").split(";") if k.strip() and k.strip().lower() not in low])
                    retired = RETIRED_SKIP.get(r[0], set())
                    skip = "; ".join(k.strip() for k in str(r[6] if len(r) > 6 else "").split(";") if k.strip() and k.strip().lower() not in retired)
                    r = (r[0], r[1], r[2], r[3], r[4], union(r[5], d[5]), union(skip, d[6] if len(d) > 6 else ""))
                merged.append(r)
            guide = merged
    return st, guide

# ---------------------------------------------------------------- read EMS export
def read_ems(path):
    wb = openpyxl.load_workbook(path, read_only=True)
    ws = wb.active
    raw = [list(r) for r in ws.iter_rows(values_only=True)]
    title = raw[0][0] if raw and raw[0] else ""
    visits = []
    for i, r in enumerate(raw, start=1):
        r = (r + [None] * 22)[:22]
        d = r[3]
        if isinstance(d, (int, float)) and not isinstance(d, bool) and 30000 < d < 60000:
            d = dt.datetime(1899, 12, 30) + dt.timedelta(days=d)
        elif isinstance(d, str) and re.match(r"\d{2}/\d{2}/\d{4}", d):
            d = dt.datetime.strptime(d[:10], "%d/%m/%Y")
        if not isinstance(d, dt.datetime) or not r[0] or hm_to_min(r[4]) is None:
            continue
        visits.append(dict(row=i, date=d.date(), su=str(r[0]).strip(), funder=r[1] or "",
                           ps=hhmm(r[4]), pe=hhmm(r[5]), pdur=to_num(r[6]),
                           carer=str(r[13] or r[7] or "").strip(),
                           book_on=fmt_time(r[14]), book_off=fmt_time(r[17]),
                           em_dur=to_num(r[20]), end_method=str(r[11] or ""),
                           start_method=str(r[9] or "")))
    return title, raw, visits

# ---------------------------------------------------------------- read Care Planning CSV
def read_cp(path):
    if not path:
        return []
    out = []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            def loc(s):
                if not s:
                    return None
                s = s.replace("+0000", "+00:00")
                return dt.datetime.fromisoformat(s).astimezone(LON)
            ps, pe = loc(r["Planned Start"]), loc(r["Planned End"])
            out.append(dict(id=r["Visit ID"], branch=r.get("Branch", ""), date=ps.date(),
                            ps=ps.strftime("%H:%M"), pe=pe.strftime("%H:%M") if pe else "",
                            su=r["Service User"], carer=r["Carer"], status=r["Status"],
                            cin=loc(r["Check In"]), cout=loc(r["Check Out"]),
                            note=(r["Note"] or "").strip()))
    return out

# ---------------------------------------------------------------- core
def process(visits, cp, st, guide):
    mt = st["min_table"]
    tol = st["tolerance"] or 0
    long_lim = st["long_shift_hrs"]
    cover = {norm(c) for c in st["cover"]}
    ignore = set(st["ignore"])

    keycount = collections.Counter()
    for v in visits:
        if v["su"] not in ignore:
            keycount[(v["su"], v["date"], v["ps"], v["pe"])] += 1
    bykey = collections.defaultdict(list)
    for v in visits:
        bykey[(v["su"], v["date"], v["ps"], v["pe"])].append(v["carer"])

    # Care Planning index
    cp_exact = collections.defaultdict(list)
    cp_loose = collections.defaultdict(list)
    for c in cp:
        cp_exact[(c["date"], c["ps"], norm(c["su"]), norm(c["carer"]))].append(c)
        cp_loose[(c["date"], norm(c["su"]), norm(c["carer"]))].append(c)
    cp_by_call = collections.defaultdict(list)
    for c in cp:
        cp_by_call[(c["date"], c["ps"], norm(c["su"]))].append(c)

    # reason rules
    rules = []
    for prio, g in enumerate(guide):
        rules.append(dict(cat=g[0], applies=[a.strip().lower() for a in str(g[1]).split(",")],
                          valid=g[3], pats=compile_kw(g[5]), ign=compile_kw(g[6] if len(g) > 6 else ""), prio=prio))
    valid_of = {g[0]: g[3] for g in list(guide) + FIXED_CATS}
    valid_of[NO_REASON_NEEDED] = ""
    valid_of[MET_MIN] = ""

    used = set()
    for v in visits:
        p = round(v["pdur"] * 60) if v["pdur"] is not None else None
        v["pmins"] = p
        v["mins"] = round(v["em_dur"] * 60) if (v["book_on"] and v["book_off"] and v["em_dur"] is not None) else None
        v["min"] = (mt.get(round(p)) if p is not None and round(p) in mt else
                    (round(p * st["other_pct"]) if p is not None else None))
        k = v["mins"]
        if v["su"] in ignore:
            s = "Excluded"
        elif long_lim and p is not None and p > long_lim * 60:
            s = "Long shift - not checked"
        elif st["check_from"] and v["date"] < st["check_from"].date():
            s = "Before rule start"
        elif not v["book_on"] and not v["book_off"]:
            s = "No electronic log"
        elif not v["book_off"]:
            s = "No book-off"
        elif not v["book_on"]:
            s = "No book-on"
        elif k is None:
            s = "No electronic log"
        elif k >= p - tol:
            s = "Full visit"
        elif k >= v["min"]:
            s = "Not full - met minimum"
        else:
            s = "Below minimum - reason needed"
        v["status"] = s
        v["ctype"] = call_type(v["su"], v.get("funder"))
        v["counted"] = s in COUNTED
        v["short_full"] = max(0, round(p - k)) if (k is not None and p is not None and v["counted"]) else None
        v["under_min"] = max(0, round(v["min"] - k)) if (k is not None and v["min"] is not None and v["counted"]) else None
        v["pct"] = (k / p) if (k is not None and p) else None
        v["over"] = (k - p) if (k is not None and p is not None) else None
        v["long_call"] = bool(v["counted"] and v["over"] is not None and v["over"] >= st["long_call_mins"])
        n = keycount.get((v["su"], v["date"], v["ps"], v["pe"]), 0)
        v["type"] = "" if v["su"] in ignore else ("Single" if n <= 1 else ("Double-up" if n == 2 else f"Double-up ({n} carers)"))
        others = [c for c in bykey[(v["su"], v["date"], v["ps"], v["pe"])] if c != v["carer"]]
        v["paired"] = " & ".join(others) if n >= 2 else ""
        v["paired_list"] = others if n >= 2 else []
        v["cover"] = "Yes" if norm(v["carer"]) in cover else "No"
        # group used for filtering
        if not v["counted"]:
            g = "Not counted"
        elif s == "Below minimum - reason needed":
            g = "Below minimum"
        elif s in MISSING:
            g = "Missing book-on/off"
        elif v["long_call"]:
            g = "Long call"
        elif s == "Not full - met minimum":
            g = "Not full - met minimum"
        else:
            g = "Full visit"
        v["group"] = g
        v["needs_check"] = "Yes" if g in ("Below minimum", "Missing book-on/off") else "No"

        # ---- match Care Planning
        su_n, ca_n = norm(v["su"]), norm(v["carer"])
        cand = [c for c in cp_exact.get((v["date"], v["ps"], su_n, ca_n), []) if id(c) not in used]
        if not cand:
            loose = [c for c in cp_loose.get((v["date"], su_n, ca_n), []) if id(c) not in used]
            pm = hm_to_min(v["ps"])
            loose = [c for c in loose if abs(hm_to_min(c["ps"]) - pm) <= 90]
            loose.sort(key=lambda c: abs(hm_to_min(c["ps"]) - pm))
            cand = loose[:1]
        c = cand[0] if cand else None
        if c:
            used.add(id(c))
        v["cp"] = c
        note = c["note"] if c else ""
        v["note_src"] = ""
        if c and (not note or (len(note) < 80 and re.search(r"\b(refer|see|same as|check)\b", note, re.I))):
            for o in cp_by_call.get((v["date"], c["ps"], su_n), []):
                if o is not c and len(o["note"]) > len(note) and not re.search(r"^\W*(please )?(refer|see)\b", o["note"], re.I):
                    v["note_src"] = o["carer"]
                    note = o["note"]
                    break
        v["note"] = note

        v["own_note"] = c["note"] if c else ""
        v["kind"] = None if (not v["counted"] or g in ("Full visit", "Not full - met minimum")) else (
            "long" if g == "Long call" else ("missing log" if g == "Missing book-on/off" else "short"))

    WEAK = {"No reason found in notes", "No care notes written", "No Care Planning record"}

    def classify(c, note, kind):
        """Find the reason in the note. Strong reasons (emergency, hospital/no access) win wherever they are;
        otherwise the reason written LATEST in the note wins (carers write why they left at the end).
        Returns (category, evidence, other categories also mentioned)."""
        if not c:
            return "No Care Planning record", "", []
        if not note:
            return "No care notes written", "", []
        sents_ = sentences(note)
        found = []  # (order, pos, cat, evidence)
        for order, rule in enumerate(rules):
            if kind not in rule["applies"]:
                continue
            best = None
            for si, s_ in enumerate(sents_):
                low = s_.lower()
                if rule["ign"] and any(all(p_.search(low) for p_ in pat) for pat in rule["ign"]):
                    continue
                for pat in rule["pats"]:
                    if all(p_.search(low) for p_ in pat):
                        m_last = list(pat[0].finditer(low))[-1]
                        pos = (si, m_last.start())
                        if best is None or pos > best[0]:
                            best = (pos, window(s_, m_last))
            if best:
                found.append((order, best[0], rule["cat"], best[1]))
        if not found:
            return "No reason found in notes", "", []
        strong = [f for f in found if re.search(r"emergency|hospital", f[2], re.I)]
        pick = min(strong, key=lambda f: f[0]) if strong else max(found, key=lambda f: (f[1], -f[0]))
        also = [f[2] for f in sorted(found, key=lambda f: f[0]) if f[2] != pick[2]]
        return pick[2], pick[3], also

    groups = collections.defaultdict(list)
    for v in visits:
        groups[(v["su"], v["date"], v["ps"], v["pe"])].append(v)

    # ---- reason (own notes first, then cross-check the paired carer on double-ups)
    for v in visits:
        others = [o for o in groups[(v["su"], v["date"], v["ps"], v["pe"])] if o is not v] if v["type"].startswith("Double") else []
        v["paired_notes"] = ""
        if others:
            wrote = [o["carer"] for o in others if o["own_note"] and not re.search(r"^\W*(please )?(refer|see)\b", o["own_note"], re.I)]
            v["paired_notes"] = ("Yes - " + ", ".join(wrote)) if wrote else "No"
        if v["kind"] is None:
            v["reason"], v["ev"] = ("", "") if not v["counted"] else (
                (MET_MIN if v["status"] == "Not full - met minimum" else NO_REASON_NEEDED), "")
            v["also"] = []
            continue
        cat, ev, also = classify(v["cp"], v["note"], v["kind"])
        if cat in WEAK and others:
            for o in others:
                if not o["own_note"]:
                    continue
                ocat, oev, oalso = classify(o["cp"], o["own_note"], v["kind"])
                if ocat not in WEAK:
                    cat, ev, also = ocat, oev, oalso
                    v["note_src"] = o["carer"]
                    if not v["own_note"] or len(v["own_note"]) < 80:
                        v["note"] = o["own_note"]
                    break
        v["reason"], v["ev"] = cat, ev
        v["also"] = also

    # ---- who is responsible for "no reason in the notes"? (on double-ups only one carer writes the notes)
    REFER = re.compile(r"^\W*(please )?(refer|see)\b", re.I)
    wrote = lambda o: bool(o["own_note"]) and not (len(o["own_note"]) < 80 and REFER.search(o["own_note"]))
    for v in visits:
        v["notes_fault"] = False
        v["notes_by"] = ""
        if v["status"] != "Below minimum - reason needed" or v["reason"] not in ("No reason found in notes", "No care notes written"):
            continue
        if v["type"].startswith("Double"):
            grp = groups[(v["su"], v["date"], v["ps"], v["pe"])]
            writers = [o["carer"] for o in grp if wrote(o)]
            if not writers:
                v["notes_fault"] = True; v["notes_by"] = "Nobody wrote notes"
            elif v["carer"] in writers:
                v["notes_fault"] = True; v["notes_by"] = "This carer (no reason given)"
            else:
                v["notes_by"] = "Partner wrote the notes: " + " & ".join(writers)
        else:
            v["notes_fault"] = True; v["notes_by"] = "This carer (no reason given)"

    for v in visits:
        cat, ev = v["reason"], v["ev"]
        v["valid"] = valid_of.get(cat, "")
        if not str(v["valid"]).startswith("Yes"):
            ok = [a for a in (v.get("also") or []) if str(valid_of.get(a, "")).startswith("Yes")]
            if ok:
                v["valid"] = f"Yes - also recorded: {ok[0]}"
        if cat and cat not in (NO_REASON_NEEDED, MET_MIN):
            brief = cat + (": \"" + snippet(ev) + "\"" if ev else "")
            if v.get("also"):
                brief += " (also mentions: " + "; ".join(a.split(" / ")[0] if len(a) > 40 else a for a in v["also"][:2]) + ")"
            if v["note_src"] and cat not in WEAK:
                brief += f" (from paired carer {v['note_src']}'s notes)"
            if v["cover"] == "Yes":
                brief = "Last-minute cover call. " + brief
        elif cat in (NO_REASON_NEEDED, MET_MIN):
            brief = cat
        else:
            brief = ""
        v["brief"] = brief
    return visits

# ---------------------------------------------------------------- workbook writing
def hdr(ws, row, headers, widths=None, height=30):
    for i, h in enumerate(headers, 1):
        c = ws.cell(row, i, h)
        c.font, c.fill, c.alignment = HDR_FONT, HDR_FILL, CENTER
    ws.row_dimensions[row].height = height
    if widths:
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[CL(i)].width = w

def title(ws, text, sub=None):
    ws["A1"] = text
    ws["A1"].font = F(size=16, bold=True, color=NAVY)
    if sub:
        ws["A2"] = sub
        ws["A2"].font = F(italic=True, color="595959")

def status_cf(ws, rng, first_cell):
    for s, (fill, font) in STATUS_STYLE.items():
        ws.conditional_formatting.add(rng, FormulaRule(formula=[f'RIGHT({first_cell},{len(s)})="{s}"'],
                                      fill=PatternFill("solid", bgColor=fill), font=Font(color=font)))

def group_cf(ws, rng, first_cell):
    for s, fill, font in [("Below minimum", "F8CBAD", "9C0006"), ("Missing book-on/off", "E7E6E6", "3A3838"),
                          ("Long call", "DDEBF7", "1F4E78"), ("Not full - met minimum", "EEF6E8", "375623"),
                          ("Full visit", "E2EFDA", "375623")]:
        ws.conditional_formatting.add(rng, FormulaRule(formula=[f'{first_cell}="{s}"'],
                                      fill=PatternFill("solid", bgColor=fill), font=Font(color=font)))

def valid_cf(ws, rng, first_cell):
    ws.conditional_formatting.add(rng, FormulaRule(formula=[f'LEFT({first_cell},2)="No"'], font=Font(color="9C0006", bold=True)))
    ws.conditional_formatting.add(rng, FormulaRule(formula=[f'LEFT({first_cell},3)="Yes"'], font=Font(color="375623")))


def build(ems_path, cp_path, out_path, prev_path=None, hist_paths=()):
    st, guide = read_previous(prev_path)
    for hp in hist_paths or ():
        try:
            hc_, hs_ = read_history(openpyxl.load_workbook(hp, data_only=True))
            st["hist_carers"] += hc_; st["hist_clients"] += hs_
        except Exception as e:
            print("history read failed", hp, e)
    if prev_path is None:
        pass
    title_txt, raw, visits = read_ems(ems_path)
    cp = read_cp(cp_path)
    st["start_note"] = "Monitoring started Mon 26/10/2026. Earlier visits show as 'Before rule start' and aren't counted. Clear the cell to check every date."
    vd = [v["date"] for v in visits]
    if st["check_from"] and vd and max(vd) < st["check_from"].date():
        st["check_from"] = None
        st["start_note"] = (f"Left blank for this import because the data ({min(vd):%d/%m/%Y} to {max(vd):%d/%m/%Y}) is from before "
                            "the 26/10/2026 guidance - otherwise nothing would be checked. Set a date to skip earlier visits.")
    visits = process(visits, cp, st, guide)
    visits.sort(key=lambda v: (v["date"], v["su"], v["ps"], v["carer"]))
    for i, v in enumerate(visits, 1):
        v["ref"] = f"V{i:05d}"

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    names = ["How to Use", "Carers to Call", "Carers to Call (ST)", "Call Log", "Client Watch", "Carer Progress", "Dashboard", "Reasons & Calls", "Visits to Check", "Carer Summary", "Carer Check",
             "Care Notes", "Reason Guide", "Settings", "All Visits", "Access Import", "History - Carers", "History - Clients", "Lists"]
    S = {n: wb.create_sheet(n) for n in names}
    for ws in wb.worksheets:
        ws.sheet_properties.outlinePr = None
    for n, col in [("Carers to Call", "C00000"), ("Carers to Call (ST)", "ED7D31"), ("Call Log", "C00000"), ("Client Watch", "7030A0"), ("Carer Progress", "548235"), ("Dashboard", "1F3864"), ("Reasons & Calls", "C00000"), ("Visits to Check", "C00000"),
                   ("Carer Summary", "1F3864"), ("Carer Check", "1F3864"), ("Care Notes", "7030A0"), ("Reason Guide", "7030A0"),
                   ("Settings", "BF8F00"), ("All Visits", "808080"), ("Access Import", "808080")]:
        S[n].sheet_properties.tabColor = col

    counted = [v for v in visits if v["counted"]]
    N = len(visits)
    last = N + 1
    dates = sorted({v["date"] for v in visits})
    carers = sorted({v["carer"] for v in visits if v["carer"]}, key=str.lower)
    all_cats = [g[0] for g in guide] + [c[0] for c in FIXED_CATS]

    # ======================= Care Notes
    ws = S["Care Notes"]
    title(ws, "Care Notes - full Care Planning notes for every call",
          "One row per carer per call. Other sheets show a brief reason; click the Visit ref there to jump here.")
    H = ["Visit ref", "Date", "Service User", "Carer", "Planned start", "Planned end", "Mins stayed (EMS)",
         "Status", "Reason category", "Brief reason", "Care Planning visit ID", "CP check in", "CP check out",
         "Notes taken from", "Full care note"]
    hdr(ws, 4, H, [10, 11, 22, 22, 8, 8, 9, 20, 26, 40, 11, 8, 8, 16, 110])
    note_row = {}
    r = 5
    for v in visits:
        c = v["cp"]
        vals = [v["ref"], v["date"], v["su"], v["carer"], v["ps"], v["pe"], v["mins"], dstat(v),
                v["reason"], v["brief"], int(c["id"]) if c and str(c["id"]).isdigit() else (c["id"] if c else ""),
                c["cin"].strftime("%H:%M") if c and c["cin"] else "", c["cout"].strftime("%H:%M") if c and c["cout"] else "",
                ("Paired carer: " + v["note_src"]) if v["note_src"] else ("This carer" if c and v["note"] else ""),
                v["note"][:32000] if v["note"] else ("(no Care Planning record)" if not c else "(no notes written)")]
        for j, x in enumerate(vals, 1):
            cell = ws.cell(r, j, x)
        ws.cell(r, 2).number_format = "dd/mm/yyyy"
        ws.cell(r, 15).alignment = Alignment(wrap_text=True, vertical="top")
        note_row[v["ref"]] = r
        r += 1
    ws.freeze_panes = "B5"
    ws.auto_filter.ref = f"A4:O{max(5, r - 1)}"
    status_cf(ws, f"H5:H{max(5, r - 1)}", "$H5")

    # ======================= All Visits (values + one helper formula column)
    ws = S["All Visits"]
    AH = ["Visit ref", "Date", "Service User", "Carer", "Planned start", "Planned end", "Planned mins",
          "Book on", "Book off", "End method", "Mins stayed", "Minimum mins", "Mins short of full",
          "Mins under minimum", "% of visit stayed", "Call type", "Paired with", "Status", "Counted",
          "Check group", "Needs checking", "Reason category", "Reason valid? (26/10 guidance)", "Brief reason",
          "Last-minute cover", "Care Planning visit ID", "Care Notes row", "Export row", "Filter match (running)",
          "Double-up: other carer wrote notes?", "Carer Check match (running)"]
    hdr(ws, 1, AH, [9, 11, 22, 22, 8, 8, 8, 9, 9, 18, 8, 8, 8, 8, 8, 12, 20, 24, 7, 18, 8, 30, 22, 50, 8, 11, 8, 8, 9, 22, 9])
    RC = "'Reasons & Calls'!"
    for i, v in enumerate(visits, 2):
        vals = [v["ref"], v["date"], v["su"], v["carer"], v["ps"], v["pe"], v["pmins"], v["book_on"], v["book_off"],
                v["end_method"], v["mins"], v["min"], v["short_full"], v["under_min"], v["pct"], v["type"], v["paired"],
                dstat(v), 1 if v["counted"] else 0, v["group"], v["needs_check"], v["reason"], v["valid"],
                v["brief"], v["cover"], int(v["cp"]["id"]) if v["cp"] and str(v["cp"]["id"]).isdigit() else "",
                note_row[v["ref"]], v["row"]]
        for j, x in enumerate(vals, 1):
            ws.cell(i, j, x)
        ws.cell(i, 30, v["paired_notes"])
        ws.cell(i, 31, f"=N({'AE' + str(i-1) if i > 2 else '0'})+IF(AND($S{i}=1,$D{i}='Carer Check'!$C$3),1,0)")
        ws.cell(i, 2).number_format = "dd/mm/yyyy"
        ws.cell(i, 15).number_format = "0%"
        prev = f"AC{i-1}" if i > 2 else "0"
        ws.cell(i, 29, (f'=N({prev})+IF(AND($S{i}=1,'
                        f'OR({RC}$C$5="(All)",$V{i}={RC}$C$5),'
                        f'OR({RC}$C$6="(All)",$D{i}={RC}$C$6),'
                        f'OR({RC}$C$7="(All)",AND({RC}$C$7="Needs checking",$U{i}="Yes"),$T{i}={RC}$C$7),'
                        f'OR({RC}$C$8="(All)",$B{i}={RC}$C$8),'
                        f'OR({RC}$C$9="(All)",LEFT($P{i},6)=LEFT({RC}$C$9,6)),'
                        f'OR({RC}$C$10="(All)",$Y{i}={RC}$C$10)),1,0)'))
    ws.freeze_panes = "E2"
    ws.auto_filter.ref = f"A1:AB{last}"
    status_cf(ws, f"R2:R{last}", "$R2")
    group_cf(ws, f"T2:T{last}", "$T2")

    AV = lambda col: f"'All Visits'!${col}$2:${col}${last}"

    # ======================= Lists (hidden)
    ws = S["Lists"]
    ws["A1"], ws["B1"], ws["C1"], ws["D1"], ws["E1"], ws["F1"] = "Reason", "Carer", "Check group", "Date", "Call type", "Cover"
    for i, x in enumerate(["(All)"] + all_cats + [MET_MIN, NO_REASON_NEEDED], 2):
        ws.cell(i, 1, x)
    for i, x in enumerate(["(All)"] + carers, 2):
        ws.cell(i, 2, x)
    for i, x in enumerate(["(All)", "Needs checking", "Below minimum", "Missing book-on/off", "Long call",
                           "Not full - met minimum", "Full visit"], 2):
        ws.cell(i, 3, x)
    ws.cell(2, 4, "(All)")
    for i, d in enumerate(dates, 3):
        ws.cell(i, 4, d).number_format = "dd/mm/yyyy"
    for i, x in enumerate(["(All)", "Single", "Double-up"], 2):
        ws.cell(i, 5, x)
    for i, x in enumerate(["(All)", "Yes", "No"], 2):
        ws.cell(i, 6, x)
    ws["G1"] = "Carer (no All)"
    for i, x in enumerate(carers, 2):
        ws.cell(i, 7, x)
    ws.sheet_state = "hidden"
    LIST = {"reason": f"Lists!$A$2:$A${len(all_cats)+4}", "carer": f"Lists!$B$2:$B${len(carers)+2}",
            "group": "Lists!$C$2:$C$8", "date": f"Lists!$D$2:$D${len(dates)+2}", "type": "Lists!$E$2:$E$4",
            "cover": "Lists!$F$2:$F$4"}

    # ======================= Reasons & Calls (summary -> specific calls)
    ws = S["Reasons & Calls"]
    title(ws, "Reasons & Calls - from the summary down to the specific calls",
          "Pick from the yellow drop-downs. The reason table and the call list below both follow your choices.")
    labels = [("Reason", "reason"), ("Carer", "carer"), ("Check group", "group"), ("Date", "date"),
              ("Call type", "type"), ("Last-minute cover", "cover")]
    ws["B4"] = "Filters"; ws["B4"].font = F(bold=True, color=NAVY, size=11)
    for k, (lab, key) in enumerate(labels):
        rr = 5 + k
        ws.cell(rr, 2, lab).font = F(bold=True)
        c = ws.cell(rr, 3, "Needs checking" if key == "group" else "(All)")
        c.fill = INPUT_FILL; c.font = F(bold=True)
        c.border = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
        if key == "date":
            c.number_format = "dd/mm/yyyy"
        dv = DataValidation(type="list", formula1="=" + LIST[key], allow_blank=False)
        ws.add_data_validation(dv); dv.add(c)
    ws["E5"] = "How to use"; ws["E5"].font = F(bold=True, color=NAVY)
    tips = ["1. Look at the reason table (row 13) to see where the problems are.",
            "2. Pick a Reason / Carer / Date above - the table and the list update.",
            "3. Click a Visit ref in the list to read the full care note.",
            "'Needs checking' = below the minimum time or a missing book-on/off.",
            "Set every filter to (All) to see every counted call."]
    for k, t in enumerate(tips):
        ws.cell(6 + k, 5, t).font = F(color="595959")

    # reason summary table (follows carer/date/type/cover filters, not the reason filter)
    R0 = 13
    th = ["Reason category", "Below minimum", "Missing book-on/off", "Long call",
          "Total to look at", "Mins under minimum", "Valid reason? (26/10 guidance)"]
    for j, h in enumerate(th, 2):
        c = ws.cell(R0, j, h); c.font, c.fill, c.alignment = HDR_FONT, HDR_FILL, CENTER
    ws.row_dimensions[R0].height = 30
    crit = (f',{AV("D")},IF($C$6="(All)","*",$C$6)'
            f',{AV("P")},IF($C$9="(All)","*",IF($C$9="Single","Single","Double*"))'
            f',{AV("Y")},IF($C$10="(All)","*",$C$10)')
    datecrit_open = f'IF($C$8="(All)",'
    groups = ["Below minimum", "Missing book-on/off", "Long call"]
    rcats = all_cats
    for k, cat in enumerate(rcats):
        rr = R0 + 1 + k
        ws.cell(rr, 2, cat)
        for j, gname in enumerate(groups, 3):
            base = f'COUNTIFS({AV("V")},$B{rr},{AV("T")},"{gname}"{crit}'
            ws.cell(rr, j, f'={datecrit_open}{base}),{base},{AV("B")},$C$8))')
        ws.cell(rr, 6, f"=SUM(C{rr}:E{rr})")
        base = f'SUMIFS({AV("N")},{AV("V")},$B{rr},{AV("T")},"Below minimum"{crit}'
        ws.cell(rr, 7, f'={datecrit_open}{base}),{base},{AV("B")},$C$8))')
        ws.cell(rr, 8, next((g[3] for g in list(guide) + FIXED_CATS if g[0] == cat), ""))
        for j in range(2, 9):
            ws.cell(rr, j).border = Border(bottom=THIN)
    tr = R0 + 1 + len(rcats)
    ws.cell(tr, 2, "Total").font = F(bold=True)
    for j in range(3, 8):
        ws.cell(tr, j, f"=SUM({CL(j)}{R0+1}:{CL(j)}{tr-1})").font = F(bold=True)
    for rr in range(R0 + 1, tr + 1):
        for j in range(3, 8):
            ws.cell(rr, j).number_format = "#,##0;-#,##0;-"
    ws.cell(tr + 1, 2, "Calls that met the minimum time are not flagged and need no reason.").font = F(italic=True, color="595959")
    valid_cf(ws, f"H{R0+1}:H{tr-1}", f"$H{R0+1}")
    ws.conditional_formatting.add(f"B{R0+1}:H{tr-1}", FormulaRule(formula=[f'AND($C$5<>"(All)",$B{R0+1}=$C$5)'],
                                  fill=PatternFill("solid", bgColor="FFF2CC")))

    # call list
    L0 = tr + 3
    MAXL = 1500
    ws.cell(L0 - 1, 2, f'=TEXT(MAX({AV("AC")}),"#,##0")&" call(s) match your filters"&IF(MAX({AV("AC")})>{MAXL},'
                       f'" - showing the first {MAXL:,}. Narrow the filters to see the rest.","")').font = F(bold=True, color="C00000", size=11)
    LH = ["No.", "Visit ref (click for note)", "Date", "Carer", "Service User", "Call type", "Paired with",
          "Planned start", "Planned end", "Planned mins", "Minimum mins", "Mins stayed", "% stayed",
          "Mins under minimum", "Status", "Check group", "Reason category", "Brief reason", "Last-minute cover",
          "Valid reason?"]
    for j, h in enumerate(LH, 1):
        c = ws.cell(L0, j, h); c.font, c.fill, c.alignment = HDR_FONT, HDR_FILL, CENTER
    ws.row_dimensions[L0].height = 30
    srcmap = {3: "B", 4: "D", 5: "C", 6: "P", 7: "Q", 8: "E", 9: "F", 10: "G", 11: "L", 12: "K", 13: "O",
              14: "N", 15: "R", 16: "T", 17: "V", 18: "X", 19: "Y", 20: "W"}
    for n in range(1, MAXL + 1):
        rr = L0 + n
        # hidden helper in col V (22): row index within All Visits
        ws.cell(rr, 22, f'=IF({n}>MAX({AV("AC")}),"",IFERROR(MATCH({n-1},{AV("AC")},1),0)+1)')
        ws.cell(rr, 1, f'=IF($V{rr}="","",{n})')
        ws.cell(rr, 2, f'=IF($V{rr}="","",HYPERLINK("#\'Care Notes\'!O"&INDEX({AV("AA")},$V{rr}),INDEX({AV("A")},$V{rr})))')
        for j, col in srcmap.items():
            tx = '&""' if j in (4, 5, 6, 7, 8, 9, 15, 16, 17, 18, 19, 20) else ''
            ws.cell(rr, j, f'=IF($V{rr}="","",INDEX({AV(col)},$V{rr}){tx})')
        ws.cell(rr, 3).number_format = "dd/mm/yyyy"
        ws.cell(rr, 13).number_format = "0%"
        ws.cell(rr, 2).font = F(color="0563C1", underline="single")
    ws.column_dimensions["V"].hidden = True
    for j, w in enumerate([6, 11, 11, 22, 22, 11, 18, 8, 8, 8, 8, 8, 8, 9, 22, 16, 30, 60, 9, 22], 1):
        ws.column_dimensions[CL(j)].width = w
    ws.column_dimensions["B"].width = 34
    status_cf(ws, f"O{L0+1}:O{L0+MAXL}", f"$O{L0+1}")
    group_cf(ws, f"P{L0+1}:P{L0+MAXL}", f"$P{L0+1}")
    valid_cf(ws, f"T{L0+1}:T{L0+MAXL}", f"$T{L0+1}")
    ws.freeze_panes = "A4"

    # ======================= Visits to Check (static)
    ws = S["Visits to Check"]
    chk = [v for v in counted if v["group"] in ("Below minimum", "Missing book-on/off", "Long call")]
    chk.sort(key=lambda v: (["Below minimum", "Missing book-on/off", "Long call"].index(v["group"]), v["date"], v["carer"], v["ps"]))
    title(ws, "Visits to Check",
          f"{len(chk):,} call(s): every call below the minimum time, missing book-on/off, and long calls "
          f"({st['long_call_mins']}+ mins over). Use the filter arrows on row 4. Click a Visit ref to read the full note.")
    VH = ["No.", "Visit ref", "Date", "Carer", "Call type", "Paired with", "Service User", "Planned start",
          "Planned end", "Planned mins", "Minimum mins", "Book on", "Book off", "Mins stayed",
          "% of planned time stayed", "Mins under minimum", "Status", "Check group", "Reason category",
          "Brief reason", "Valid reason? (26/10 guidance)", "Last-minute cover", "End method (from export)",
          "Double-up: other carer wrote notes?", "Missing reason - whose notes?"]
    hdr(ws, 4, VH, [6, 9, 11, 22, 11, 18, 22, 8, 8, 8, 8, 9, 9, 8, 9, 9, 24, 16, 30, 60, 24, 9, 18, 22, 30])
    for i, v in enumerate(chk, 1):
        rr = 4 + i
        vals = [i, v["ref"], v["date"], v["carer"], v["type"], v["paired"], v["su"], v["ps"], v["pe"], v["pmins"],
                v["min"], v["book_on"], v["book_off"], v["mins"], v["pct"], v["under_min"], dstat(v), v["group"],
                v["reason"], v["brief"], v["valid"], v["cover"], v["end_method"], v["paired_notes"], v["notes_by"]]
        for j, x in enumerate(vals, 1):
            ws.cell(rr, j, x)
        ws.cell(rr, 3).number_format = "dd/mm/yyyy"
        ws.cell(rr, 15).number_format = "0%"
        c = ws.cell(rr, 2); c.hyperlink = f"#'Care Notes'!O{note_row[v['ref']]}"; c.font = F(color="0563C1", underline="single")
    lv = 4 + max(1, len(chk))
    ws.freeze_panes = "E5"
    ws.auto_filter.ref = f"A4:Y{lv}"
    status_cf(ws, f"Q5:Q{lv}", "$Q5"); group_cf(ws, f"R5:R{lv}", "$R5"); valid_cf(ws, f"U5:U{lv}", "$U5")
    ws.conditional_formatting.add(f"V5:V{lv}", FormulaRule(formula=['$V5="Yes"'], fill=PatternFill("solid", bgColor="FCE4D6"), font=Font(bold=True, color="C65911")))

    # ======================= Carer Summary (values worked out at import)
    ws = S["Carer Summary"]
    title(ws, "Carer Summary - worst first",
          "Ranked by calls below the minimum, then minutes under the minimum. LONG-TERM calls only (council funded; short term, Private and NHS CCG calls are not counted on this sheet). Carer name is highlighted when over 30% of their long-term calls are below the minimum.")
    def partner_text(vs):
        pc = collections.Counter()
        for v in vs:
            for o in v["paired_list"]:
                pc[o] += 1
        return "; ".join(f"{n} ({c})" for n, c in sorted(pc.items(), key=lambda x: (-x[1], x[0].lower())))

    per = collections.defaultdict(list)
    for v in counted:
        lst = per[v["carer"]]
        if v["ctype"] == "Long term":
            lst.append(v)
    rows = []
    for name, vs in per.items():
        below = [v for v in vs if v["status"] == "Below minimum - reason needed"]
        invalid = [v for v in below if str(v["valid"]).startswith("No")]
        rc = collections.Counter(v["reason"] for v in below)
        timed = [v for v in vs if v["pct"] is not None]
        rows.append(dict(name=name, n=len(vs),
                         single=sum(v["type"] == "Single" for v in vs), double=sum(v["type"].startswith("Double") for v in vs),
                         full=sum(v["status"] == "Full visit" for v in vs),
                         notfull=sum(v["status"] == "Not full - met minimum" for v in vs),
                         below=len(below), below_s=sum(v["type"] == "Single" for v in below),
                         below_d=sum(v["type"].startswith("Double") for v in below),
                         under=sum(v["under_min"] or 0 for v in below),
                         short=sum(v["short_full"] or 0 for v in vs),
                         planned=sum(v["pmins"] or 0 for v in timed),
                         avg=(sum(v["pct"] for v in timed) / len(timed)) if timed else None,
                         missing=sum(v["status"] in MISSING for v in vs),
                         long=sum(v["long_call"] for v in vs),
                         invalid=len(invalid),
                         top=(rc.most_common(1)[0][0] + f" ({rc.most_common(1)[0][1]})") if rc else "",
                         cover="Yes" if norm(name) in {norm(c) for c in st["cover"]} else "No",
                         partners=partner_text([v for v in vs if v["type"].startswith("Double")]),
                         partners_below=partner_text([v for v in below if v["type"].startswith("Double")]),
                         noreason=sum(v["notes_fault"] for v in below)))
    rows.sort(key=lambda d: (-d["below"], -d["under"], d["name"].lower()))
    CH = ["Rank", "Carer", "Calls checked", "Single calls", "Double-up calls", "Full visits",
          "Not full - met minimum", "Below minimum", "Below min - single", "Below min - double-up",
          "% of calls below minimum", "Mins under minimum", "Mins short of full", "% of planned time short",
          "Avg % of time stayed", "Missing book-on/off", "Long calls", "Below min with no valid reason",
          "Most common reason (below minimum)", "Last-minute cover",
          "Double-ups: paired with (number of calls)", "Below-min double-ups: paired with (number of calls)",
          "Below min - NO reason in their own notes"]
    hdr(ws, 4, CH, [6, 24, 8, 8, 8, 8, 9, 9, 9, 9, 10, 9, 9, 10, 9, 9, 8, 11, 44, 9, 50, 50, 12], height=42)
    for i, d in enumerate(rows, 1):
        rr = 4 + i
        vals = [i, d["name"], d["n"], d["single"], d["double"], d["full"], d["notfull"], d["below"], d["below_s"],
                d["below_d"], None, d["under"], d["short"], None, d["avg"], d["missing"], d["long"], d["invalid"],
                d["top"], d["cover"], d["partners"], d["partners_below"], d["noreason"]]
        for j, x in enumerate(vals, 1):
            ws.cell(rr, j, x)
        ws.cell(rr, 21).alignment = WRAP_TOP
        ws.cell(rr, 22).alignment = WRAP_TOP
        ws.cell(rr, 11, f"=IF(C{rr}=0,0,H{rr}/C{rr})").number_format = "0%"
        ws.cell(rr, 14, f"=IF({d['planned']}=0,0,M{rr}/{d['planned']})").number_format = "0%"
        ws.cell(rr, 15).number_format = "0%"
    lc = 4 + max(1, len(rows))
    ws.freeze_panes = "C5"
    ws.auto_filter.ref = f"A4:W{lc}"
    ws.conditional_formatting.add(f"B5:B{lc}", FormulaRule(formula=["AND($C5>0,$K5>0.3)"], fill=PatternFill("solid", bgColor="FFD966"), font=Font(bold=True)))
    ws.conditional_formatting.add(f"H5:H{lc}", FormulaRule(formula=["$H5>0"], fill=PatternFill("solid", bgColor="F8CBAD"), font=Font(color="9C0006", bold=True)))
    ws.conditional_formatting.add(f"T5:T{lc}", FormulaRule(formula=['$T5="Yes"'], fill=PatternFill("solid", bgColor="FCE4D6"), font=Font(bold=True, color="C65911")))
    ws.cell(lc + 2, 2, "Tip: to see every call for one carer, use the drop-down on 'Carer Check'.").font = F(italic=True, color="595959")

    # ======================= Carer Check (pick a carer -> all their calls)
    ws = S["Carer Check"]
    title(ws, "Carer Check - all calls for one carer")
    ws["A3"] = "Choose a carer:"; ws["A3"].font = F(bold=True, size=11)
    ws.merge_cells("C3:E3")
    c = ws["C3"]; c.value = rows[0]["name"] if rows else (carers[0] if carers else "")
    c.fill = INPUT_FILL; c.font = F(bold=True, size=11); c.border = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
    dv = DataValidation(type="list", formula1=f"=Lists!$G$2:$G${len(carers)+1}", allow_blank=False)
    ws.add_data_validation(dv); dv.add("C3")
    ws["A4"] = "Use the drop-down (carers A-Z). Every counted call for that carer is listed below; click a Visit ref to read the full note."
    ws["A4"].font = F(italic=True, color="595959")
    CS = "'Carer Summary'!"
    def cs(col):
        return f'IFERROR(INDEX({CS}${col}$5:${col}${lc},MATCH($C$3,{CS}$B$5:$B${lc},0)),0)'
    ws["H3"] = (f'=IF($C$3="","",{cs("C")}&" calls checked:  "&{cs("D")}&" single, "&{cs("E")}&" double-up   |   "'
                f'&{cs("H")}&" below minimum ("&{cs("L")}&" mins under)   |   "&{cs("P")}&" missing book-on/off   |   "&{cs("Q")}&" long calls")')
    ws["H4"] = f'=IF($C$3="","","Most common reason: "&IFERROR(INDEX({CS}$S$5:$S${lc},MATCH($C$3,{CS}$B$5:$B${lc},0))&"","")&"   |   Last-minute cover: "&IFERROR(INDEX({CS}$T$5:$T${lc},MATCH($C$3,{CS}$B$5:$B${lc},0))&"","")&"   |   Rank (worst first): "&IFERROR(INDEX({CS}$A$5:$A${lc},MATCH($C$3,{CS}$B$5:$B${lc},0)),"-")&" of {len(rows)}")'
    ws["H5"] = f'=IF($C$3="","","Double-ups paired with: "&IFERROR(INDEX({CS}$U$5:$U${lc},MATCH($C$3,{CS}$B$5:$B${lc},0))&"",""))'
    for a in ("H3", "H4", "H5"):
        ws[a].font = F(bold=True, color=NAVY)
    K0 = 7
    KH = ["No.", "Visit ref (click for note)", "Date", "Service User", "Call type", "Paired with", "Planned start",
          "Planned end", "Planned mins", "Minimum mins", "Book on", "Book off", "Mins stayed", "% of planned time stayed",
          "Mins short of planned", "Mins under minimum", "Status", "Reason category", "Brief reason",
          "Valid reason?", "Other carer wrote notes?", "End method (from export)"]
    for j, h in enumerate(KH, 1):
        cc = ws.cell(K0, j, h); cc.font, cc.fill, cc.alignment = HDR_FONT, HDR_FILL, CENTER
    ws.row_dimensions[K0].height = 30
    kmap = {3: ("B", ""), 4: ("C", '&""'), 5: ("P", '&""'), 6: ("Q", '&""'), 7: ("E", '&""'), 8: ("F", '&""'),
            9: ("G", ""), 10: ("L", ""), 11: ("H", '&""'), 12: ("I", '&""'), 13: ("K", ""), 14: ("O", ""),
            15: ("M", ""), 16: ("N", ""), 17: ("R", '&""'), 18: ("V", '&""'), 19: ("X", '&""'), 20: ("W", '&""'),
            21: ("AD", '&""'), 22: ("J", '&""')}
    MAXK = max(600, max((d["n"] for d in rows), default=0))
    for n in range(1, MAXK + 1):
        rr = K0 + n
        ws.cell(rr, 24, f'=IF({n}>MAX({AV("AE")}),"",IFERROR(MATCH({n-1},{AV("AE")},1),0)+1)')
        ws.cell(rr, 1, f'=IF($X{rr}="","",{n})')
        ws.cell(rr, 2, f'=IF($X{rr}="","",HYPERLINK("#\'Care Notes\'!O"&INDEX({AV("AA")},$X{rr}),INDEX({AV("A")},$X{rr})))')
        ws.cell(rr, 2).font = F(color="0563C1", underline="single")
        for j, (col, tx) in kmap.items():
            ws.cell(rr, j, f'=IF($X{rr}="","",INDEX({AV(col)},$X{rr}){tx})')
        ws.cell(rr, 3).number_format = "dd/mm/yyyy"
        ws.cell(rr, 14).number_format = "0%"
    ws.column_dimensions["X"].hidden = True
    for j, w in enumerate([6, 12, 11, 22, 11, 20, 8, 8, 8, 8, 9, 9, 8, 9, 9, 9, 24, 30, 60, 22, 20, 18], 1):
        ws.column_dimensions[CL(j)].width = w
    ws.column_dimensions["A"].width = 16
    status_cf(ws, f"Q{K0+1}:Q{K0+MAXK}", f"$Q{K0+1}")
    valid_cf(ws, f"T{K0+1}:T{K0+MAXK}", f"$T{K0+1}")
    ws.conditional_formatting.add(f"E{K0+1}:F{K0+MAXK}", FormulaRule(formula=[f'LEFT($E{K0+1},6)="Double"'], font=Font(color="7030A0", bold=True)))
    ws.freeze_panes = f"C{K0+1}"
    ws.auto_filter.ref = f"A{K0}:V{K0+MAXK}"

    # ======================= Carers to Call (main = not short term; separate sheet for short term "(ST)")
    p0, p1 = (dates[0], dates[-1]) if dates else (None, None)
    period = (f"{p0:%d/%m/%Y}" if p0 == p1 else f"{p0:%d/%m/%Y} to {p1:%d/%m/%Y}") if p0 else ""
    is_st = lambda v: bool(re.search(r"\(\s*st\s*\)", v["su"], re.I))
    cover_set = {norm(c) for c in st["cover"]}

    def carer_stats(vs_all):
        perx = collections.defaultdict(list)
        for v in vs_all:
            perx[v["carer"]].append(v)
        out = []
        for name, vs in perx.items():
            below = [v for v in vs if v["status"] == "Below minimum - reason needed"]
            invalid = [v for v in below if str(v["valid"]).startswith("No")]
            rc = collections.Counter(v["reason"] for v in below)
            timed = [v for v in vs if v["pct"] is not None]
            out.append(dict(name=name, n=len(vs), below=len(below), invalid=len(invalid),
                            noreason=sum(v["notes_fault"] for v in below),
                            partner_notes=sum(v["notes_by"].startswith("Partner") for v in below),
                            under=sum(v["under_min"] or 0 for v in below),
                            avg=(sum(v["pct"] for v in timed) / len(timed)) if timed else None,
                            missing=sum(v["status"] in MISSING for v in vs),
                            top=(rc.most_common(1)[0][0] + f" ({rc.most_common(1)[0][1]})") if rc else "",
                            cover="Yes" if norm(name) in cover_set else "No",
                            partners_below=partner_text([v for v in below if v["type"].startswith("Double")]),
                            visits=vs))
        return out

    def call_sheet(ws, subset, heading, scope_note):
        title(ws, heading,
              f"Period: {period}.  RED = call today, AMBER = call this week. Thresholds are on Settings (F4:G9).")
        ws["A3"] = (scope_note + " Sorted so carers who are NOT writing reasons in their own notes come first (double-ups are cross-checked: "
                    "if the partner wrote the notes, it is not counted against this carer). Only calls below the minimum WITHOUT a valid reason count towards the flag. "
                    "Last-minute cover carers are marked; take that into account. Read the notes on 'Carer Check' before calling.")
        ws["A3"].font = F(italic=True, color="595959")
        flagged = []
        for d in carer_stats(subset):
            if d["n"] < st["call_min_calls"] or d["n"] == 0:
                continue
            pct = d["below"] / d["n"]
            if pct >= st["red_pct"] and d["invalid"] >= st["red_noreason"]:
                lvl = "RED - call today"
            elif pct >= st["amber_pct"] and d["invalid"] >= st["amber_noreason"]:
                lvl = "AMBER - call this week"
            else:
                continue
            flagged.append((lvl, pct, d))
        flagged.sort(key=lambda x: (0 if x[0].startswith("RED") else 1, -x[2]["noreason"], -x[2]["invalid"], -x[2]["under"], x[2]["name"].lower()))

        def examples(d, k=3):
            bl = [v for v in d["visits"] if v["status"] == "Below minimum - reason needed" and not str(v["valid"]).startswith("Yes")]
            bl.sort(key=lambda v: (-(v["under_min"] or 0), v["date"], v["ps"]))
            return "\n".join(f"{v['date']:%a %d/%m} {v['ps']} {v['su']}: {v['pmins']}-min call, stayed {v['mins']} "
                             f"({v['under_min']} under min){' [double-up with ' + v['paired'] + ']' if v['paired'] else ''}"
                             for v in bl[:k])

        def talk(d, pct):
            name = d["name"].split(",")[-1].strip().split(" ")[0] if "," in d["name"] else d["name"]
            rc = collections.Counter(v["reason"] for v in d["visits"]
                                     if v["status"] == "Below minimum - reason needed" and not str(v["valid"]).startswith("Yes"))
            top = rc.most_common(1)[0][0] if rc else ""
            when = f"On {period}" if p0 == p1 else f"From {p0:%d/%m/%Y} to {p1:%d/%m/%Y}"
            t = (f"Hi {name}. {when} you were below the minimum time on {d['below']} of {d['n']} calls "
                 f"({pct:.0%}), {d['under']} minutes under in total. On {d['invalid']} of them the notes give no valid reason")
            if top == "Service user asked carer to leave / nothing else needed":
                t += " - mostly that the service user said you could leave"
            elif top == "No reason found in notes":
                t += " - the notes don't say why the call was short"
            elif top:
                t += f" - mostly '{top}'"
            t += (". Since 26/10 the minimum is 10 / 20 / 35 / 50 mins for 15 / 30 / 45 / 60-min calls, and 'client said I "
                  "could leave' is not a valid reason. Please stay the full time, or write a detailed reason in the notes.")
            if d["noreason"]:
                t += (f" On {d['noreason']} of your own short calls the notes gave no reason at all - from now on, write WHY the call was short "
                      "(what was offered, who asked you to leave and why).")
            if d["cover"] == "Yes":
                t += " (They covered calls at the last minute - take this into account.)"
            return t

        CH2 = ["Rank", "Priority", "Carer", "NO REASON in their own notes", "Partner wrote the notes (not counted against them)",
               "Calls checked", "Below minimum", "% below minimum",
               "Below min - no valid reason", "Mins under minimum", "Avg % of time stayed", "Missing book-on/off",
               "Most common reason", "Worst examples (no valid reason)", "Left early on double-ups with",
               "Last-minute cover", "What to say on the call"]
        hdr(ws, 5, CH2, [6, 20, 24, 11, 13, 8, 9, 9, 10, 9, 9, 9, 34, 62, 30, 9, 80], height=54)
        for i, (lvl, pct, d) in enumerate(flagged, 1):
            rr = 5 + i
            vals = [i, lvl, d["name"], d["noreason"], d["partner_notes"], d["n"], d["below"], pct, d["invalid"], d["under"],
                    d["avg"], d["missing"], d["top"], examples(d), d["partners_below"], d["cover"], talk(d, pct)]
            for j, x in enumerate(vals, 1):
                c = ws.cell(rr, j, x)
                c.alignment = WRAP_TOP
            ws.cell(rr, 8).number_format = "0%"; ws.cell(rr, 11).number_format = "0%"
        lfx = 5 + max(1, len(flagged))
        if not flagged:
            ws.cell(6, 3, "No carers meet the thresholds for this period.")
        ws.conditional_formatting.add(f"B6:B{lfx}", FormulaRule(formula=['LEFT($B6,3)="RED"'], fill=PatternFill("solid", bgColor="F8CBAD"), font=Font(bold=True, color="9C0006")))
        ws.conditional_formatting.add(f"B6:B{lfx}", FormulaRule(formula=['LEFT($B6,5)="AMBER"'], fill=PatternFill("solid", bgColor="FFE699"), font=Font(bold=True, color="7F6000")))
        ws.conditional_formatting.add(f"P6:P{lfx}", FormulaRule(formula=['$P6="Yes"'], fill=PatternFill("solid", bgColor="FCE4D6"), font=Font(bold=True, color="C65911")))
        ws.conditional_formatting.add(f"D6:D{lfx}", FormulaRule(formula=['$D6>=3'], fill=PatternFill("solid", bgColor="F8CBAD"), font=Font(bold=True, color="9C0006")))
        ws.conditional_formatting.add(f"D6:D{lfx}", FormulaRule(formula=['AND($D6>0,$D6<3)'], fill=PatternFill("solid", bgColor="FFE699"), font=Font(bold=True, color="7F6000")))
        ws.freeze_panes = "D6"
        ws.auto_filter.ref = f"A5:Q{lfx}"
        nred = sum(1 for f_ in flagged if f_[0].startswith("RED")); namb = len(flagged) - nred
        ws["A4"] = f"{nred} RED and {namb} AMBER carer(s) to call."
        ws["A4"].font = F(bold=True, color="C00000", size=11)

        # double-up pairs who both left early (within this subset)
        pairs = collections.defaultdict(lambda: [0, 0, set()])
        gmap = collections.defaultdict(list)
        for v in subset:
            if v["type"].startswith("Double"):
                gmap[(v["su"], v["date"], v["ps"], v["pe"])].append(v)
        for k, vs in gmap.items():
            bad = [v for v in vs if v["status"] == "Below minimum - reason needed" and not str(v["valid"]).startswith("Yes")]
            if len(bad) >= 2:
                names_ = tuple(sorted(v["carer"] for v in bad)[:2])
                pairs[names_][0] += 1
                pairs[names_][1] += max(v["under_min"] or 0 for v in bad)
                pairs[names_][2].add(k[0])
        plist = [x for x in sorted(pairs.items(), key=lambda x: (-x[1][0], -x[1][1])) if x[1][0] >= 3][:25]
        P0 = lfx + 3
        ws.cell(P0 - 1, 1, "Double-up pairs who both left early on the same calls (no valid reason, 3+ calls) - consider calling both").font = F(bold=True, color=NAVY, size=11)
        for j, h in enumerate(["Rank", "Carer 1", "Carer 2", "Calls together below min", "Mins under min", "Service users affected"], 1):
            c = ws.cell(P0, j, h); c.font, c.fill, c.alignment = HDR_FONT, HDR_FILL, CENTER
        if not plist:
            ws.cell(P0 + 1, 2, "None this period.")
        for i, (nm, (n_, m_, sus)) in enumerate(plist, 1):
            rr = P0 + i
            for j, x in enumerate([i, nm[0], nm[1], n_, m_, "; ".join(sorted(sus))], 1):
                c = ws.cell(rr, j, x); c.alignment = WRAP_TOP
        ws.row_dimensions[P0].height = 30
        ws._flagged_names = [d["name"] for _, _, d in flagged]
        return lfx

    main_vis = [v for v in counted if not is_st(v)]
    st_vis = [v for v in counted if is_st(v)]
    lf = call_sheet(S["Carers to Call"], main_vis,
                    "Carers to Call - not spending enough time with service users",
                    f"Long-term clients only ({len(main_vis):,} calls) - short-term '(ST)' clients are on the next sheet.")
    lf_st = call_sheet(S["Carers to Call (ST)"], st_vis,
                       "Carers to Call (ST) - short-term clients only",
                       f"Short-term '(ST)' clients only ({len(st_vis):,} calls). Figures here count only these calls.")

    # ======================= Call Log (carer, time coming to the office, comments)
    ws = S["Call Log"]
    title(ws, "Call Log - carers to see in the office",
          "Carers flagged RED / AMBER are listed for you. Add when they are coming to the office and any comments.")
    hdr(ws, 4, ["Carer", "Coming to the office (date & time)", "Comments"], [30, 22, 90])
    prev = {}
    for nm, tm, cm in st.get("call_log") or []:
        prev.setdefault(nm, (tm, cm))
    names_log = []
    for nm in getattr(S["Carers to Call"], "_flagged_names", []) + getattr(S["Carers to Call (ST)"], "_flagged_names", []):
        if nm not in names_log:
            names_log.append(nm)
    for nm in prev:
        if nm not in names_log:
            names_log.append(nm)
    for i in range(len(names_log) + 50):
        rr = 5 + i
        nm = names_log[i] if i < len(names_log) else None
        tm, cm = prev.get(nm, (None, None)) if nm else (None, None)
        ws.cell(rr, 1, nm)
        c = ws.cell(rr, 2, tm); c.fill = INPUT_FILL; c.number_format = "dd/mm/yyyy hh:mm"
        c = ws.cell(rr, 3, cm); c.fill = INPUT_FILL; c.alignment = WRAP_TOP
        if not nm:
            ws.cell(rr, 1).fill = INPUT_FILL
    dvl = DataValidation(type="list", formula1=f"=Lists!$G$2:$G${len(carers)+1}", allow_blank=True, showErrorMessage=False)
    ws.add_data_validation(dvl); dvl.add(f"A{5+len(names_log)}:A{5+len(names_log)+49}")
    ws.freeze_panes = "B5"
    ws.auto_filter.ref = f"A4:C{4+len(names_log)+50}"
    ws["E4"] = "Tip: type the date and time like 11/11/2026 14:00. Times and comments carry into the next tracker when you attach this file."
    ws["E4"].font = F(italic=True, color="595959")

    # ======================= history, Client Watch, Carer Progress
    FAM = re.compile(r"(?<![a-z])(son|daughter|wife|husband|partner|family|relative|grandson|granddaughter|niece|nephew|brother|sister|mother|father|mum|dad|next of kin)(?![a-z])", re.I)
    CLIENT_LED = ("asked carer to leave", "refused care", "already provided care", "hospital / not home")
    brief_dt = st.get("briefing")
    for v in visits:
        v.setdefault("asked", False); v.setdefault("asked_by", ""); v.setdefault("client_led", False); v.setdefault("after_brief", False)
    for v in counted:
        v["asked"] = v["status"] == "Below minimum - reason needed" and "asked carer to leave" in (v["reason"] or "").lower()
        v["asked_by"] = ("Family" if FAM.search(v.get("ev") or "") else "Service user") if v["asked"] else ""
        v["client_led"] = v["status"] == "Below minimum - reason needed" and any(k in (v["reason"] or "").lower() for k in CLIENT_LED)
        pm = hm_to_min(v["ps"]) or 0
        v["after_brief"] = bool(brief_dt and dt.datetime.combine(v["date"], dt.time(pm // 60, pm % 60)) >= brief_dt)

    today_dates = {v["date"] for v in visits}
    hc, seen_hc = [], set()
    for r in st.get("hist_carers", []):
        k = (as_date(r[0]), r[1], r[2])
        if as_date(r[0]) not in today_dates and k not in seen_hc:
            seen_hc.add(k); hc.append(list(r))
    hs, seen_hs = [], set()
    for r in st.get("hist_clients", []):
        k = (as_date(r[0]), r[1])
        if as_date(r[0]) not in today_dates and k not in seen_hs:
            seen_hs.add(k); hs.append(list(r))
    agg = collections.defaultdict(list)
    for v in counted:
        agg[(v["date"], v["carer"], "Yes" if v["after_brief"] else "No")].append(v)
    for (d_, c_, ab), vs in agg.items():
        bl = [v for v in vs if v["status"] == "Below minimum - reason needed"]
        tm = [v for v in vs if v["pct"] is not None]
        hc.append([d_, c_, ab, len(vs), len(bl), sum(str(v["valid"]).startswith("No") for v in bl),
                   sum(v["asked"] for v in vs), sum(v["client_led"] and not v["asked"] for v in vs),
                   sum(v["under_min"] or 0 for v in bl), round(sum(v["pct"] for v in tm), 4), len(tm)])
    agg = collections.defaultdict(list)
    for v in counted:
        agg[(v["date"], v["su"])].append(v)
    for (d_, su_), vs in agg.items():
        tm = [v for v in vs if v["pct"] is not None]
        ask = [v for v in vs if v["asked"]]
        q = next((v["ev"] for v in sorted(ask, key=lambda v: v["ps"], reverse=True) if v.get("ev")), "")
        hs.append([d_, su_, vs[0].get("funder", ""), len(vs), sum(v["status"] == "Below minimum - reason needed" for v in vs),
                   sum(v["asked_by"] == "Service user" for v in vs), sum(v["asked_by"] == "Family" for v in vs),
                   sum(v["status"] == "Below minimum - reason needed" and "refused" in (v["reason"] or "").lower() for v in vs),
                   round(sum(v["pct"] for v in tm), 4), len(tm), "; ".join(sorted({v["carer"] for v in ask})), (q or "")[:300]])
    hc.sort(key=lambda r: (as_date(r[0]), r[1], r[2])); hs.sort(key=lambda r: (as_date(r[0]), r[1]))
    for nm_, hdr_, rows_, w_ in [("History - Carers", HC_HDR, hc, [11, 24, 9, 8, 8, 9, 10, 10, 9, 9, 8]),
                                 ("History - Clients", HS_HDR, hs, [11, 24, 22, 8, 8, 10, 10, 8, 9, 8, 40, 60])]:
        ws = S[nm_]
        hdr(ws, 1, hdr_, w_)
        for i, r in enumerate(rows_, 2):
            for j, x in enumerate(r, 1):
                ws.cell(i, j, x)
            ws.cell(i, 1).number_format = "dd/mm/yyyy"
        ws.freeze_panes = "C2"; ws.auto_filter.ref = f"A1:{CL(len(hdr_))}{max(2, len(rows_) + 1)}"
    hist_dates = sorted({as_date(r[0]) for r in hs})
    hist_period = (f"{hist_dates[0]:%d/%m/%Y} to {hist_dates[-1]:%d/%m/%Y}" if hist_dates else "")
    from openpyxl.formatting.rule import ColorScaleRule

    # ---- Client Watch
    ws = S["Client Watch"]
    title(ws, "Client Watch - service users / families who tell carers to leave early",
          f"Built from every day in History ({len(hist_dates)} day(s): {hist_period}). Shows who does it consistently, across different carers.")
    ws["A3"] = ("CONSISTENT = asked carers to leave on 40%+ of their calls (at least 3), reported by 2+ different carers. Watch = 2+ such calls or 2+ refusals. "
                "These need a conversation with the service user / family and a review of the call length with the funder.")
    ws["A3"].font = F(italic=True, color="595959")
    per_su = collections.defaultdict(list)
    for r in hs:
        per_su[r[1]].append(r)
    show_days = hist_dates[-14:]
    out_rows = []
    for su_, rs in per_su.items():
        calls = sum(r[3] or 0 for r in rs); below = sum(r[4] or 0 for r in rs)
        a_su = sum(r[5] or 0 for r in rs); a_fam = sum(r[6] or 0 for r in rs); ref = sum(r[7] or 0 for r in rs)
        tm = sum(r[9] or 0 for r in rs); pct_sum = sum(r[8] or 0 for r in rs)
        carers_ = sorted({c.strip() for r in rs for c in str(r[10] or "").split(";") if c.strip()})
        asked = a_su + a_fam
        if asked == 0 and ref < 2:
            continue
        days_with = sum(1 for r in rs if (r[5] or 0) + (r[6] or 0) > 0)
        cons = asked >= 3 and calls >= 4 and asked / calls >= 0.4 and len(carers_) >= 2
        lvl = "CONSISTENT - client pattern" if cons else ("Watch" if asked >= 2 or ref >= 2 else "Single report")
        quote = next((r[11] for r in sorted(rs, key=lambda r: as_date(r[0]), reverse=True) if r[11]), "")
        daily = {as_date(r[0]): (r[5] or 0) + (r[6] or 0) for r in rs}
        if cons:
            action = ("Speak to the " + ("family" if a_fam >= a_su else "service user") +
                      " about carers staying the agreed time; review call length / care plan with the funder")
        else:
            action = "Keep watching" if lvl == "Watch" else ""
        if ref >= 3:
            action = (action + "; " if action else "") + "repeated refusals - care plan / capacity review"
        out_rows.append([lvl, su_, rs[-1][2] or "", calls, below, asked, a_su, a_fam, ref,
                         (asked / calls) if calls else 0, len(carers_), days_with, (pct_sum / tm) if tm else None,
                         "; ".join(carers_), quote, action] + [daily.get(d, 0) for d in show_days])
    order = {"CONSISTENT - client pattern": 0, "Watch": 1, "Single report": 2}
    out_rows.sort(key=lambda r: (order[r[0]], -r[5], -r[9], r[1].lower()))
    WH = ["Pattern", "Service User", "Funder", "Calls checked", "Below minimum", "Asked to leave (total)",
          "...by service user", "...by family", "Refused care", "% of calls asked to leave", "Different carers reporting it",
          "Days it happened", "Avg % of time stayed", "Carers who reported it", "Latest quote from notes", "Suggested action"] + \
         [f"{d:%a %d/%m}" for d in show_days]
    hdr(ws, 5, WH, [24, 24, 22, 8, 8, 9, 9, 9, 8, 9, 9, 8, 9, 40, 60, 44] + [8] * len(show_days), height=42)
    for i, r in enumerate(out_rows, 1):
        rr = 5 + i
        for j, x in enumerate(r, 1):
            c = ws.cell(rr, j, x)
            if j in (14, 15, 16):
                c.alignment = WRAP_TOP
        ws.cell(rr, 10).number_format = "0%"; ws.cell(rr, 13).number_format = "0%"
    lw = 5 + max(1, len(out_rows))
    ncons = sum(1 for r in out_rows if r[0].startswith("CONSISTENT")); nwatch = sum(1 for r in out_rows if r[0] == "Watch")
    ws["A4"] = f"{ncons} service user(s) consistently tell carers to leave; {nwatch} to watch."
    ws["A4"].font = F(bold=True, color="7030A0", size=11)
    ws.conditional_formatting.add(f"A6:A{lw}", FormulaRule(formula=['LEFT($A6,10)="CONSISTENT"'], fill=PatternFill("solid", bgColor="E4DFEC"), font=Font(bold=True, color="5B2C83")))
    ws.conditional_formatting.add(f"A6:A{lw}", FormulaRule(formula=['$A6="Watch"'], fill=PatternFill("solid", bgColor="FFF2CC"), font=Font(color="7F6000")))
    if show_days:
        ws.conditional_formatting.add(f"{CL(17)}6:{CL(16 + len(show_days))}{lw}",
                                      ColorScaleRule(start_type="num", start_value=0, start_color="FFFFFF", end_type="max", end_color="B4A7D6"))
    ws.freeze_panes = "C6"; ws.auto_filter.ref = f"A5:{CL(len(WH))}{lw}"
    cw_summary = ws["A4"].value

    # ---- Carer Progress
    ws = S["Carer Progress"]
    bd = f"{brief_dt:%d/%m/%Y %H:%M}" if brief_dt else "(not set)"
    title(ws, "Carer Progress - are carers meeting the minimum more often since the briefing?",
          f"Briefing: {bd} (Settings G12). 'Before' = calls before the briefing, 'After' = calls since. Any drop in % below minimum counts as improving.")
    ws["A3"] = ("'% below min (carer-led)' leaves out calls where the notes say the client/family asked them to leave, refused, "
                "family had done it, or the client was out - so it shows what is in the carer's control.")
    ws["A3"].font = F(italic=True, color="595959")
    attended = {}
    for nm, tm_, cm in st.get("call_log") or []:
        t = str(cm or "").lower()
        if "attend" in t or "brief" in t:
            attended[nm] = "Briefed"
        elif "waiv" in t:
            attended[nm] = "Waived"
        elif "day off" in t or "absent" in t:
            attended[nm] = "Absent / day off"
        elif isinstance(tm_, dt.datetime):
            attended[nm] = "Booked " + tm_.strftime("%d/%m %H:%M")
    per_c = collections.defaultdict(lambda: {"No": [0, 0, 0, 0, 0, 0], "Yes": [0, 0, 0, 0, 0, 0]})
    daily_c = collections.defaultdict(dict)
    for r in hc:
        d_, c_, ab = as_date(r[0]), r[1], (r[2] if r[2] in ("Yes", "No") else "No")
        x = per_c[c_][ab]
        x[0] += r[3] or 0; x[1] += r[4] or 0; x[2] += r[6] or 0; x[3] += r[7] or 0; x[4] += r[9] or 0; x[5] += r[10] or 0
        dd = daily_c[c_].setdefault(d_, [0, 0]); dd[0] += r[3] or 0; dd[1] += r[4] or 0
    pdays = sorted({as_date(r[0]) for r in hc})[-14:]
    prow = []
    for c_, d in per_c.items():
        b, a = d["No"], d["Yes"]
        pb = b[1] / b[0] if b[0] else None; pa = a[1] / a[0] if a[0] else None
        cb = (b[1] - b[2] - b[3]) / b[0] if b[0] else None; ca = (a[1] - a[2] - a[3]) / a[0] if a[0] else None
        sb = b[4] / b[5] if b[5] else None; sa = a[4] / a[5] if a[5] else None
        if pb is None:
            trend = "New since briefing"
        elif pa is None:
            trend = "No calls since briefing yet"
        elif pa < pb - 1e-9:
            trend = "Improving"
        elif pa > pb + 1e-9:
            trend = "Worse"
        else:
            trend = "No change"
        prow.append([attended.get(c_, ""), c_, b[0], pb, cb, sb, a[0], pa, ca, sa,
                     (pa - pb) if (pa is not None and pb is not None) else None, trend] +
                    [(daily_c[c_][dd][1] / daily_c[c_][dd][0]) if daily_c[c_].get(dd) and daily_c[c_][dd][0] else None for dd in pdays])
    rank_att = {"Briefed": 0, "Waived": 1, "Absent / day off": 2}
    prow.sort(key=lambda r: (rank_att.get(r[0], 3 if r[0] else 4), -(r[3] or 0), r[1].lower()))
    PH = ["Briefing (Call Log)", "Carer", "Before: calls", "Before: % below min", "Before: % below min (carer-led)",
          "Before: avg % stayed", "After: calls", "After: % below min", "After: % below min (carer-led)",
          "After: avg % stayed", "Change in % below min", "Trend"] + [f"{d:%a %d/%m}" for d in pdays]
    hdr(ws, 5, PH, [16, 24, 8, 9, 10, 9, 8, 9, 10, 9, 9, 22] + [8] * len(pdays), height=48)
    for i, r in enumerate(prow, 1):
        rr = 5 + i
        for j, x in enumerate(r, 1):
            ws.cell(rr, j, x)
        for j in (4, 5, 6, 8, 9, 10):
            ws.cell(rr, j).number_format = "0%"
        ws.cell(rr, 11).number_format = "+0%;-0%;0%"
        for j in range(13, 13 + len(pdays)):
            ws.cell(rr, j).number_format = "0%"
    lp = 5 + max(1, len(prow))
    ws.conditional_formatting.add(f"L6:L{lp}", FormulaRule(formula=['$L6="Improving"'], fill=PatternFill("solid", bgColor="C6EFCE"), font=Font(bold=True, color="006100")))
    ws.conditional_formatting.add(f"L6:L{lp}", FormulaRule(formula=['$L6="Worse"'], fill=PatternFill("solid", bgColor="FFC7CE"), font=Font(bold=True, color="9C0006")))
    ws.conditional_formatting.add(f"A6:A{lp}", FormulaRule(formula=['$A6="Briefed"'], font=Font(bold=True, color="375623")))
    if pdays:
        ws.conditional_formatting.add(f"M6:{CL(12 + len(pdays))}{lp}",
                                      ColorScaleRule(start_type="num", start_value=0, start_color="C6EFCE", mid_type="num", mid_value=0.3,
                                                     mid_color="FFEB9C", end_type="num", end_value=0.7, end_color="F8CBAD"))
    nimp = sum(1 for r in prow if r[11] == "Improving"); nw = sum(1 for r in prow if r[11] == "Worse")
    nb = sum(1 for r in prow if r[0] == "Briefed"); nbi = sum(1 for r in prow if r[0] == "Briefed" and r[11] == "Improving")
    ws["A4"] = (f"Improving: {nimp}   |   Worse: {nw}   |   Briefed carers improving: {nbi} of {nb}"
                + ("   (no calls after the briefing in this data yet - the first 'after' day is the next import)" if not any(r[6] for r in prow) else ""))
    ws["A4"].font = F(bold=True, color="375623", size=11)
    ws.freeze_panes = "C6"; ws.auto_filter.ref = f"A5:{CL(len(PH))}{lp}"
    cp_summary = ws["A4"].value
    S["Client Watch"]._summary = cw_summary
    S["Carer Progress"]._summary = cp_summary

    # ======================= Dashboard
    ws = S["Dashboard"]
    title(ws, "Visit Time Tracker - Dashboard")
    ws["A2"] = f"Source: {title_txt}   |   Imported {dt.datetime.now(LON):%d/%m/%Y %H:%M}"
    ws["A2"].font = F(italic=True, color="595959")
    ws["A4"], ws["B4"] = "Dates in data", f"{dates[0]:%d/%m/%Y} to {dates[-1]:%d/%m/%Y}" if dates else "-"
    ws["A5"], ws["B5"] = "Checking visits from", "=IF(N(Settings!$B$5)=0,\"All dates\",TEXT(Settings!$B$5,\"dd/mm/yyyy\"))"
    ws["A6"], ws["B6"] = "Care Planning notes matched", f"=TEXT(COUNTIFS({AV('Z')},\"<>\",{AV('S')},1),\"#,##0\")&\" of \"&TEXT(COUNTIF({AV('S')},1),\"#,##0\")&\" counted calls\""
    ws["D4"] = "Carers to call"
    ws["E4"] = (f'="Long-term: "&COUNTIF(\'Carers to Call\'!$B$6:$B${lf},"RED*")&" RED, "&COUNTIF(\'Carers to Call\'!$B$6:$B${lf},"AMBER*")&" AMBER   |   Short-term (ST): "'
                f'&COUNTIF(\'Carers to Call (ST)\'!$B$6:$B${lf_st},"RED*")&" RED, "&COUNTIF(\'Carers to Call (ST)\'!$B$6:$B${lf_st},"AMBER*")&" AMBER"')
    ws["D4"].font = F(bold=True, color="C00000"); ws["E4"].font = F(bold=True, color="C00000")
    ws["D5"], ws["E5"] = "Client Watch", getattr(S["Client Watch"], "_summary", "")
    ws["D6"], ws["E6"] = "Carer Progress", getattr(S["Carer Progress"], "_summary", "")
    for a in ("D5", "D6"):
        ws[a].font = F(bold=True, color=NAVY)
    for a in ("A4", "A5", "A6"):
        ws[a].font = F(bold=True)
    for j, h in enumerate(["Visit result", "All calls", "Single", "Double-up", "% of calls"], 1):
        c = ws.cell(8, j, h); c.font, c.fill, c.alignment = HDR_FONT, HDR_FILL, CENTER
    for k, s in enumerate(COUNTED):
        rr = 9 + k
        ws.cell(rr, 1, s)
        ws.cell(rr, 2, f'=COUNTIF({AV("R")},"*"&$A{rr})')
        ws.cell(rr, 3, f'=COUNTIFS({AV("R")},"*"&$A{rr},{AV("P")},"Single")')
        ws.cell(rr, 4, f'=COUNTIFS({AV("R")},"*"&$A{rr},{AV("P")},"Double*")')
        ws.cell(rr, 5, f"=IF($B$15=0,0,B{rr}/$B$15)").number_format = "0.0%"
    ws.cell(15, 1, "Total calls checked").font = F(bold=True)
    for j in (2, 3, 4):
        ws.cell(15, j, f"=SUM({CL(j)}9:{CL(j)}14)").font = F(bold=True)
    ws.cell(15, 5, "=IF(B15=0,0,1)").number_format = "0.0%"
    status_cf(ws, "A9:E14", "$A9")
    ws.cell(16, 1, f"Long calls ({st['long_call_mins']}+ mins over planned)")
    ws.cell(16, 2, f'=COUNTIF({AV("T")},"Long call")')
    ws.cell(17, 1, "Last-minute cover calls (counted)")
    ws.cell(17, 2, f'=COUNTIFS({AV("Y")},"Yes",{AV("S")},1)')
    ws.cell(19, 1, "Not counted").font = F(bold=True, color=NAVY)
    for k, (lab, s) in enumerate([("Before the rule start date", "Before rule start"),
                                  ("Ignored (Settings ignore list)", "Excluded"),
                                  ("Long shifts over the hour limit (not checked)", "Long shift - not checked")]):
        ws.cell(20 + k, 1, lab); ws.cell(20 + k, 2, f'=COUNTIF({AV("R")},"*{s}")')
    ws.cell(24, 1, "Time").font = F(bold=True, color=NAVY)
    ws.cell(25, 1, "Total minutes under the minimum (calls below minimum)")
    ws.cell(25, 2, f'=SUMIFS({AV("N")},{AV("R")},"*Below minimum - reason needed")')
    ws.cell(26, 1, "Total minutes short of the full planned time (all checked calls)")
    ws.cell(26, 2, f'=SUMIFS({AV("M")},{AV("S")},1)')
    ws.cell(27, 1, "...in hours and minutes")
    ws.cell(27, 2, '=IF(N(B26)=0,"0 mins",IF(INT(ROUND(B26,0)/60)>0,TEXT(INT(ROUND(B26,0)/60),"#,##0")&" hrs ","")&MOD(ROUND(B26,0),60)&" mins")')
    ws.cell(28, 1, "Average % of planned time stayed")
    ws.cell(28, 2, f'=IFERROR(AVERAGEIFS({AV("O")},{AV("S")},1),0)').number_format = "0.0%"
    for rr in list(range(9, 18)) + [20, 21, 22, 25, 26]:
        ws.cell(rr, 2).number_format = "#,##0"
        for j in (3, 4):
            ws.cell(rr, j).number_format = "#,##0"

    # reasons block (G:K)
    for j, h in enumerate(["Reason for calls below minimum", "Calls", "% of below-min calls", "Valid reason?"], 7):
        c = ws.cell(8, j, h); c.font, c.fill, c.alignment = HDR_FONT, HDR_FILL, CENTER
    for k, cat in enumerate(all_cats):
        rr = 9 + k
        ws.cell(rr, 7, cat)
        ws.cell(rr, 8, f'=COUNTIFS({AV("V")},$G{rr},{AV("R")},"*Below minimum - reason needed")').number_format = "#,##0;-#,##0;-"
        ws.cell(rr, 9, f"=IF($B$11=0,0,H{rr}/$B$11)").number_format = "0%;-0%;-"
        ws.cell(rr, 10, next((g[3] for g in list(guide) + FIXED_CATS if g[0] == cat), ""))
    rr_t = 9 + len(all_cats)
    ws.cell(rr_t, 7, "Total").font = F(bold=True)
    ws.cell(rr_t, 8, f"=SUM(H9:H{rr_t-1})").font = F(bold=True)
    valid_cf(ws, f"J9:J{rr_t-1}", "$J9")
    ws.cell(rr_t + 1, 7, "No valid reason (needs querying)").font = F(bold=True, color="9C0006")
    ws.cell(rr_t + 1, 8, f'=COUNTIFS({AV("R")},"*Below minimum - reason needed",{AV("W")},"No*")').font = F(bold=True, color="9C0006")

    # by day (A31)
    D0 = 31
    for j, h in enumerate(["Date", "Calls checked", "Below minimum", "Missing book-on/off", "Long calls", "Mins under minimum"], 1):
        c = ws.cell(D0, j, h); c.font, c.fill, c.alignment = HDR_FONT, HDR_FILL, CENTER
    for k, d in enumerate(dates):
        rr = D0 + 1 + k
        ws.cell(rr, 1, d).number_format = "ddd dd/mm/yyyy"
        ws.cell(rr, 2, f'=COUNTIFS({AV("B")},$A{rr},{AV("S")},1)')
        ws.cell(rr, 3, f'=COUNTIFS({AV("B")},$A{rr},{AV("T")},"Below minimum")')
        ws.cell(rr, 4, f'=COUNTIFS({AV("B")},$A{rr},{AV("T")},"Missing book-on/off")')
        ws.cell(rr, 5, f'=COUNTIFS({AV("B")},$A{rr},{AV("T")},"Long call")')
        ws.cell(rr, 6, f'=SUMIFS({AV("N")},{AV("B")},$A{rr},{AV("T")},"Below minimum")')
        for j in range(2, 7):
            ws.cell(rr, j).number_format = "#,##0"
    # top 10 carers (G col, below reasons)
    T0 = max(D0, rr_t + 4)
    for j, h in enumerate(["Top 20 carers (below minimum)", "Below min", "Mins under min", "Most common reason"], 7):
        c = ws.cell(T0, j, h); c.font, c.fill, c.alignment = HDR_FONT, HDR_FILL, CENTER
    for k in range(20):
        rr = T0 + 1 + k
        src = 5 + k
        ws.cell(rr, 7, f"=IF('Carer Summary'!B{src}=\"\",\"\",'Carer Summary'!B{src})")
        ws.cell(rr, 8, f"=IF(G{rr}=\"\",\"\",'Carer Summary'!H{src})")
        ws.cell(rr, 9, f"=IF(G{rr}=\"\",\"\",'Carer Summary'!L{src})")
        ws.cell(rr, 10, f"=IF(G{rr}=\"\",\"\",'Carer Summary'!S{src})")
    ws.cell(T0 + 22, 7, "Next: 'Reasons & Calls' to drill into a reason, carer or day  |  'Visits to Check' for the full list  |  'Care Notes' for the full notes").font = F(italic=True, color="595959")
    for col, w in zip("ABCDEFGHIJ", [52, 14, 11, 11, 11, 3, 46, 12, 12, 40]):
        ws.column_dimensions[col].width = w
    for rr in range(8, 8 + 1):
        ws.row_dimensions[rr].height = 30

    # ======================= Reason Guide
    ws = S["Reason Guide"]
    title(ws, "Reason Guide - general reasons for short / long / missing calls",
          "Used every time data is imported. Edit the yellow Keywords to change how notes are sorted (separate with ;  use + for 'both words in the same sentence'). Higher rows win.")
    ws["A3"] = "Short calls are checked in this order; the first reason whose keywords appear in the note is used. 'Asked to leave' is last because it appears in most notes as a closing line."
    ws["A3"].font = F(color="595959")
    GH = ["Order", "Reason category", "Applies to", "What it means", "Valid reason? (26/10 guidance)",
          "What the coordinator should do", "Calls this import", "Keywords (editable)",
          "Skip the sentence if it also contains (editable)"]
    hdr(ws, 4, GH, [7, 34, 18, 46, 30, 46, 10, 70, 40])
    rr = 5
    for k, g in enumerate(list(guide) + FIXED_CATS, 1):
        vals = [k, g[0], g[1], g[2], g[3], g[4], f'=COUNTIF({AV("V")},$B{rr})', g[5] if g[5] else "(set by the import)",
                (g[6] if len(g) > 6 else "") if g[5] else ""]
        for j, x in enumerate(vals, 1):
            c = ws.cell(rr, j, x); c.alignment = WRAP_TOP
        if g[5]:
            ws.cell(rr, 8).fill = INPUT_FILL
            ws.cell(rr, 9).fill = INPUT_FILL
        rr += 1
    valid_cf(ws, f"E5:E{rr-1}", "$E5")
    ws.cell(rr + 1, 2, "To add a new reason: insert a row above 'No reason found in notes', fill every column and add keywords. It is picked up at the next import.").font = F(italic=True, color="595959")
    ws.freeze_panes = "C5"

    # ======================= Settings
    ws = S["Settings"]
    title(ws, "Settings", "Yellow cells are yours to change. They are applied each time Claude imports new data from Access.")
    hdr(ws, 4, ["Setting", "Value", "Note"], [64, 14, 90])
    sets = [("Check visits from this date onwards", st["check_from"],
             "Monitoring started Mon 26/10/2026. Left blank for this import because the data is from 09-11/10/2026. Earlier visits show as 'Before rule start' when a date is set."),
            ("Count as a FULL visit if within this many minutes of the planned time", st["tolerance"],
             "Electronic times are rounded slightly, so 1 minute stops e.g. 29m 50s on a 30-min call showing as not full."),
            ("Call lengths NOT in the table below: minimum = this % of the planned time", st["other_pct"],
             "For 75, 90 or 120-min calls etc. Add a row to the table to set an exact minimum instead."),
            ("(kept for compatibility)", "Yes", "Missing book-on/off are always listed on Visits to Check."),
            ("(kept for compatibility)", "No", "Use 'Reasons & Calls' (Check group = Not full - met minimum) to list those calls."),
            ("Ignore long shifts planned for MORE than this many hours", st["long_shift_hrs"],
             "Long sits, sleep-ins and live-ins show as 'Long shift - not checked'."),
            ("Flag a LONG call when the carer stayed this many minutes over the planned time", st["long_call_mins"],
             "Long calls get a reason too (e.g. emergency, extra care needs).")]
    for k, (a, b, c) in enumerate(sets):
        rr = 5 + k
        ws.cell(rr, 1, a); cb = ws.cell(rr, 2, b); ws.cell(rr, 3, c).alignment = WRAP_TOP
        if not a.startswith("(kept"):
            cb.fill = INPUT_FILL
    ws["B5"].number_format = "dd/mm/yyyy"; ws["B7"].number_format = "0%"
    ws["A12"] = "MINIMUM TIME RULES (from the 26/10/2026 guidance)"; ws["A12"].font = F(bold=True, color=NAVY)
    ws["A13"], ws["B13"] = "Planned call length (mins)", "Minimum time (mins)"
    ws["A13"].font = ws["B13"].font = F(bold=True)
    for k in range(12):
        rr = 14 + k
        items = sorted(st["min_table"].items())
        a, b = (items[k] if k < len(items) else (None, None))
        ws.cell(rr, 1, a).fill = INPUT_FILL; ws.cell(rr, 2, b).fill = INPUT_FILL
    ws["C14"] = "Add more rows here if other call lengths have their own minimum (e.g. 90 -> 75)."
    ws["A28"] = "Service users / entries to IGNORE (one per row, spelt exactly as in the export)"; ws["A28"].font = F(bold=True, color=NAVY)
    ws["A29"] = "For office time, meetings, training or anything that is not a real care visit."
    ws["D28"] = "Last-minute cover carers (shown as 'Last-minute cover' on every sheet)"; ws["D28"].font = F(bold=True, color=NAVY)
    ws["D29"] = "Surname, First name - as in the export."
    for k in range(30):
        rr = 30 + k
        ws.cell(rr, 1, st["ignore"][k] if k < len(st["ignore"]) else None).fill = INPUT_FILL
        ws.cell(rr, 4, st["cover"][k] if k < len(st["cover"]) else None).fill = INPUT_FILL
    ws.column_dimensions["D"].width = 34
    ws["F4"] = "CARERS TO CALL - thresholds (applied at each import)"; ws["F4"].font = F(bold=True, color=NAVY)
    thr = [("Only flag carers with at least this many calls checked", st["call_min_calls"], "0"),
           ("RED: % of calls below the minimum is at least", st["red_pct"], "0%"),
           ("RED: ...and calls below min with NO valid reason is at least", st["red_noreason"], "0"),
           ("AMBER: % of calls below the minimum is at least", st["amber_pct"], "0%"),
           ("AMBER: ...and calls below min with NO valid reason is at least", st["amber_noreason"], "0")]
    for k, (a, b, fmt) in enumerate(thr):
        ws.cell(5 + k, 6, a); c = ws.cell(5 + k, 7, b); c.fill = INPUT_FILL; c.number_format = fmt
    ws["F12"] = "Carer briefing date & time (Carer Progress compares before / after)"
    ws["F12"].font = F(bold=True, color=NAVY)
    c = ws["G12"]; c.value = st.get("briefing"); c.fill = INPUT_FILL; c.number_format = "dd/mm/yyyy hh:mm"
    ws.column_dimensions["G"].width = 16
    ws["F10"] = "For a single day, consider lowering the counts (e.g. RED 3, AMBER 2)."
    ws["F10"].font = F(italic=True, color="595959")
    ws.column_dimensions["F"].width = 58; ws.column_dimensions["G"].width = 10

    # ======================= Access Import (raw)
    ws = S["Access Import"]
    for i, r in enumerate(raw, 1):
        for j, x in enumerate(r, 1):
            if x is not None and x != "":
                c = ws.cell(i, j, x)
                if isinstance(x, dt.datetime):
                    c.number_format = "dd/mm/yyyy"
    ws.freeze_panes = "A5"
    ws.sheet_properties.tabColor = "808080"

    # ======================= How to Use
    ws = S["How to Use"]
    lines = [
        ("Visit Time Tracker - how to use", "title"),
        ("", None),
        ("WHAT CHANGED IN THIS VERSION", "h"),
        ("Claude now imports the data straight from Access: the EMS Analysis export (People Planner) and the carers' notes (Care Planning).", None),
        ("No more copy-and-paste. The raw export is kept on 'Access Import' exactly as it came out of Access.", None),
        ("Every short, long or missing call now has a BRIEF REASON taken from the carer's Care Planning note.", None),
        ("The full notes are on 'Care Notes' - click any Visit ref to jump straight to the note.", None),
        ("The file only holds the rows it needs (no 40,000 empty formula rows), so it opens quickly on slower PCs.", None),
        ("", None),
        ("DAILY ROUTINE", "h"),
        ("1.  Ask Claude to run the tracker for the day(s) you want (e.g. 'run yesterday', 'run the weekend').", None),
        ("2.  Open 'Dashboard' for the totals, the reasons and the top 20 carers.", None),
        ("3.  Open 'Reasons & Calls' and use the yellow drop-downs to go from a reason / carer / day down to the exact calls.", None),
        ("4.  Click a Visit ref to read the full care note, then follow up with the carer.", None),
        ("", None),
        ("CALLING CARERS", "h"),
        ("1.  Open 'Carers to Call' (long-term clients). RED = call today, AMBER = call this week. Each row has the numbers, the worst examples and what to say.", None),
        ("     Short-term clients (names with '(ST)') are kept separately on 'Carers to Call (ST)', counted only on those calls.", None),
        ("2.  'Call Log' lists the flagged carers - add when each is coming to the office and any comments.", None),
        ("     'Client Watch' shows service users / families who keep telling carers to leave (over every day in History).", None),
        ("     'Carer Progress' compares each carer before and after the briefing (Settings G12) - any drop in % below minimum = Improving.", None),
        ("     History builds up day by day ONLY if you attach the previous tracker to each daily run.", None),
        ("3.  Check the notes first on 'Carer Check' (pick the carer) - a valid reason may be in the notes.", None),
        ("Only calls below the minimum WITHOUT a valid reason count. Change the RED / AMBER thresholds on Settings (F4:G9).", None),
        ("", None),
        ("SHEETS", "h"),
        ("Dashboard - totals by result (single / double-up), reasons for calls below the minimum, calls by day, top 20 carers.", None),
        ("Reasons & Calls - summary by reason, then the matching calls. Filters: Reason, Carer, Check group, Date, Call type, Last-minute cover.", None),
        ("Visits to Check - every call below the minimum, with a missing book-on/off, or a long call. Filter arrows on row 4.", None),
        ("Carer Summary - carers ranked worst first, with their most common reason, how many had no valid reason and who they were paired with.", None),
        ("Carer Check - pick a carer from the drop-down to see ALL their calls (single and double-up), with the reason for each.", None),
        ("Care Notes - the full Care Planning note for every call (one row per carer per call).", None),
        ("Reason Guide - the general list of reasons, whether each counts as valid under the 26/10 guidance, what to do, and the keywords used to sort notes.", None),
        ("Settings - rules, start date, ignore list and the last-minute cover carers (yellow cells).", None),
        ("All Visits - the working list behind everything (don't type in it).   Access Import - the raw EMS export.", None),
        ("", None),
        ("THE RULES (guidance from Monday 26/10/2026 - change them on Settings)", "h"),
        ("Minimum time: 15-min call = 10 mins, 30-min = 20, 45-min = 35, 60-min = 50. Other lengths = 85% of planned time.", None),
        ("Any call below the minimum needs a DETAILED reason in the notes - 'client said I could leave' is not good enough.", None),
        ("So 'Service user asked carer to leave / nothing else needed' is marked 'No' in the Valid reason column.", None),
        ("Time stayed = the Electronic Monitoring duration (book-on to book-off), not the 'Actual' times.", None),
        ("", None),
        ("HOW EACH CALL IS MARKED", "h"),
        ("Full visit = stayed the whole planned time (within the 1-minute allowance).", None),
        ("Not full - met minimum = left early, but stayed at least the minimum. NOT flagged - no reason needed and it never counts against the carer.", None),
        ("Below minimum - reason needed = stayed less than the minimum. These are the ones to query.", None),
        ("No book-off / No book-on / No electronic log = not logged electronically - chase these too.", None),
        ("Long call = stayed 15+ minutes over the planned time (changeable on Settings).", None),
        ("Double-up = two or more carers on the same service user, date and planned times. 'Paired with' shows the other carer.", None),
        ("Last-minute cover = the carer is on the cover list on Settings; their brief reason starts with 'Last-minute cover call'.", None),
        ("", None),
        ("HOW THE REASON IS FOUND", "h"),
        ("Each call is matched to its Care Planning visit (same date, service user, carer and planned start).", None),
        ("Double-ups are cross-checked: if one carer has no notes / no reason but the other carer's notes give one, the same reason is", None),
        ("     shown for both, marked '(from paired carer X's notes)'. The column 'Double-up: other carer wrote notes?' shows who wrote notes.", None),
        ("The note is checked against the keywords on 'Reason Guide' in order; the first match gives the reason and the quoted sentence.", None),
        ("The reasons are a first sort to save time - always read the full note before taking action.", None),
    ]
    for i, (t, kind) in enumerate(lines, 1):
        c = ws.cell(i, 1, t)
        if kind == "title":
            c.font = F(size=16, bold=True, color=NAVY)
        elif kind == "h":
            c.font = F(size=11, bold=True, color=NAVY)
        else:
            c.font = F()
    ws.column_dimensions["A"].width = 140

    # fonts: default Arial everywhere for written cells without explicit font
    for wsx in wb.worksheets:
        for row in wsx.iter_rows():
            for c in row:
                if c.value is not None and c.font.name != "Arial":
                    c.font = Font(name="Arial", size=10, bold=c.font.b, italic=c.font.i,
                                  color=c.font.color, underline=c.font.u)
    wb.active = 1
    for wsx in wb.worksheets:
        wsx.sheet_view.tabSelected = (wsx.title == "Carers to Call")
    wb.calculation.fullCalcOnLoad = True
    wb.save(out_path)
    return dict(visits=N, counted=len(counted), cp=len(cp),
                matched=sum(1 for v in counted if v["cp"]), check=len(chk))


if __name__ == "__main__":
    a = sys.argv[1:]
    hist = []
    while "--history" in a:
        i = a.index("--history"); hist.append(a[i + 1]); del a[i:i + 2]
    ems = a[0]
    cpf = a[1] if len(a) > 3 or (len(a) == 3 and a[1].lower().endswith(".csv")) else None
    rest = a[2:] if cpf else a[1:]
    out = rest[0]
    prev = rest[1] if len(rest) > 1 else None
    print(build(ems, cpf, out, prev, hist))
