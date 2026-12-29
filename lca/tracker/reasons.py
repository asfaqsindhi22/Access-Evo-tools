"""Finds the reason for a short call in the care notes, better than keywords alone.

Two parts, both on this laptop only:
1. improve_guide: tidier and wider keywords than the original tracker program (which stays unchanged
   in vendor/). They are written into the workbook's Reason Guide, so Ash can see and edit them.
2. Lessons: when Ash corrects a reason on the page, the words that showed it are kept (with the
   client's and carer's names taken out) and similar words are recognised from then on.
"""
import datetime as dt
import difflib
import json
import re
import uuid
from pathlib import Path

from .. import paths
from .vendor import build_tracker as bt

NONE = "No reason found in notes"
WEAK = {NONE, "No care notes written", "No Care Planning record"}
STRONG = re.compile(r"emergency|hospital", re.I)
APPOINTMENT = "Appointment / visitor / going out"
TAUGHT_MARK = "(taught in the app)"   # keyword cell of a reason Ash made up: keeps the row, matches nothing

EMER = "Emergency / incident"
HOSP = "Service user in hospital / not home / no access"
REF = "Service user refused care"
FAM = "Family / others already provided care"
DONE = "Tasks already done / service user asleep"
LATE = "Carer running late / travel"
ASK = "Service user asked carer to leave / nothing else needed"

# "no bleeding", "not unwell", "denied chest pain" are not an emergency
_NO = r"(?<!\bno )(?<!\bnot )(?<!n't )(?<!\bany )(?<!without )(?<!denied )(?<!denies )(?<!sign of )(?<!signs of )(?<!pain or )"
_WHO = r"(she|he|they|client|su|service user|customer|lady|gentleman)"
_KIN = (r"(son|daughter|wife|husband|partner|granddaughter|grandson|family|niece|nephew|mum|mom|dad|mother|father|sister|"
        r"brother|cousin|aunt|uncle|friend|neighbou?r|warden)")

# A short gap that stays with the same person: "daughter was there and I made lunch" is not family care.
_GAP = r"(?:(?!\b(?:i|we|carers?|asked|told|informed|updated|called|rang)\b)[^,])"
# Words that matched far too much; replaced by the patterns below.
DROP = {
    EMER: {"emergency", "unwell", "bleeding", "chest pain", "seizure", "fell", "111", "999"},
    HOSP: {"hospital", "admitted", "not in", "went out"},
    LATE: {"late", "bus", "delay"},
    FAM: {k + " + done" for k in ("family", "daughter", "son", "wife", "husband", "partner")}
         | {k.strip().lower() for g in bt.DEFAULT_GUIDE if g[0] == FAM for k in g[5].split(";")
            if k.strip().startswith("re:") and ".{0,25}" in k},
}
ADD = {
    EMER: [
        r"re:\b" + _NO + r"(emergency)\b(?!\s*(contact|pendant|number|button|cord|pull|buzzer|alarm|light|bag|key|plan))",
        r"re:\b" + _NO + r"(unwell|bleeding|chest pains?|seizures?|vomiting|vomited|collapsed|choking|choked)\b",
        r"re:\b" + _WHO + r"\s+(had\s+|has\s+|nearly\s+)?(fell|fallen|slipped)\b(?!\s+(asleep|out with))",
        r"re:\b(is|was|feeling|felt|feels|very|looked) poorly\b",
        r"re:\b(called|call|rang|ring|phoned|dialled|spoke to|contacted)\s+(the\s+)?(999|111)\b",
    ],
    HOSP: [
        r"re:\b(in|into|to|at)\s+(the\s+)?hospital\b(?!\s*(bed|gown|mattress|table|appointment|letter|style|transport))(?!.{0,20}\b(last|ago|previous\w*)\b)",
        r"re:\badmitted\b(?!\s+(that|to (me|having|taking)))(?!.{0,20}\b(last|ago)\b)",
        r"re:\bhospitali[sz]ed\b",
        r"re:\bnot in\b(?=\s*($|[.,!]|when|at the time|and (no|the)|today|the (house|flat|property|building|home)|(her|his|their) (house|flat|home)))",
        r"re:\b(nobody|no one|no-one)\s+(was\s+)?(in|home|at home|there|answered|answering)\b",
        r"re:\b" + _WHO + r"\s+(had\s+|has\s+|was\s+|is\s+)?(went|gone|going|out)\s*(out)?\s+(with|shopping|for the day|when i|before i|already|to town|to church)\b",
        r"re:\b(knocked|rang the bell|rang the doorbell)\b.{0,40}\b(no|nobody|without|several|times)\b",
        r"re:\bkey\s?safe\b.{0,30}\b(empty|no key|not working|broken|wrong code|wouldn't open|would not open)\b",
    ],
    REF: [
        r"re:\bref+u+s+(ed|es|ing|al)\b", r"re:\brefsued\b",
        r"re:\bturn(ed|s|ing)\s+(down|away)\b.{0,30}\b(shower|wash|bath|food|meal|meds?|medication|care|help|breakfast|lunch|dinner|tea|offer)\b",
        r"re:\b(not|wasn'?t|isn'?t|weren'?t)\s+(very\s+|really\s+)?(interested|keen|willing|hungry|in the mood)\b",
        r"re:\bsaid\s+no\b(?!\s+(pain|problem|concern|issue|worr))",
        r"re:\b(unwilling|reluctant)\b(?!.{0,40}\b(but|then)\b)",
        r"re:\bno\s+appetite\b",
        r"re:\bpush(ed|ing)?\s+(\w+\s+)?(food|plate|bowl|spoon|cup|hands?|me|us|carers?|meal)\s+away\b",
        r"re:\b(would|will)\s+do\s+(it|this|that)\s+(her|him|them)sel(f|ves)\b",
        r"re:\b(prefers?|preferred|wants?|wanted)\s+to\s+do\s+(it|this|that|everything)\s+(her|him|them)sel(f|ves)\b",
    ],
    FAM: [
        r"re:\b" + _KIN + r"\b" + _GAP + r"{0,40}\b(cook\w*|made|make|making|wash\w*|fed|feeds?|feeding|serv\w*|chang\w*|dress(ed|ing)|shower\w*|help\w*|prepar\w*|given|gave|done|did|will do|sort\w*|see to|take over|taking over)\b",
        r"re:\b(cooked|made|prepared|washed|fed|changed|dressed|done|given)\s+by\s+((her|his|their|the)\s+)?" + _KIN + r"\b",
    ],
    DONE: [
        r"re:\b(had|has|have)\s+(just|already)\s+(eaten|washed|showered|bathed|dressed)\b",
        r"re:\b(had|has|have)\s+(eaten|washed|showered|bathed|dressed)\b.{0,25}\b(before|earlier|when (i|we)|prior|by the time)\b",
        r"re:\b(already|still)\s+in\s+bed\b",
        r"re:\balready\s+(up|ready|had|got|been|finished|cooked|made)\b",
        r"re:\b(washed|dressed|changed|showered|fed|toileted)\s+(her|him|them)sel(f|ves)\b(?!.{0,20}\b(with|while|help\w*|assist\w*|support\w*|prompt\w*)\b)",
    ],
    LATE: [
        r"re:\b(i|we|carer|carers|arrived|arriving|came|got here|got there|running|was|were|am|bit|little|mins?|minutes|started)\s+(\w+\s+)?late\b(?!\s+(lunch|breakfast|dinner|tea|meal|night|morning|afternoon|evening|call))",
        r"re:\b(bus|buses|train|taxi|car)\b.{0,20}\b(late|delay\w*|cancel\w*|broke|broken|missed|didn'?t (come|turn up))\b",
        r"re:\bmissed\s+(the|my|our)\s+(bus|train)\b",
        r"re:\b(due to|because of|a|the|long|travel)\s+delays?\b",
        r"re:\b(rush|rushed|rushing|hurry|had to (get|go|leave))\b.{0,25}\bnext\s+(call|client|visit|customer|job)\b",
        r"re:\bnext\s+(call|client|visit|customer)\b.{0,25}\b(far|late|waiting)\b",
    ],
    ASK: [
        r"re:\bsen(t|d|ding)\s+(us|me)\s+(away|home|off)\b",
        r"re:\b(insist\w*|request\w*|demand\w*|prefer\w*)\b.{0,20}\b(we|us|me|i|carers?)\b.{0,10}\b(leave|go|left)\b",
        r"re:\b(that|that'?s|this)\s*(will|would|is|was)?\s*(be\s+)?all\s+(for\s+(today|now|tonight)|(she|he|they)\s+(need|want)\w*)\b",
        r"re:\bgood\s+to\s+go\b",
        r"re:\b(wants?|wanted|asked|told|said|prefer\w*|wished)\b.{0,25}\b(leave|left)\s+((her|him|them)\s+)?(alone|to it|in peace)\b",
        r"re:\b(let|lets|letting)\s+(us|me)\s+(go|leave)\b(?!\s+(to|and|in|get|the|her|his))",
        r"re:\b(didn'?t|did not|doesn'?t|does not)\s+(want|need)\s+(us|me|carers?|anyone)\b",
        r"re:\b(ok|okay|fine|happy|free|alright)\s+(for\s+)?(us|me)?\s*to\s+(go|leave)\b",
    ],
}
APPT_ROW = (APPOINTMENT, "Short, Missing log",
            "The service user had an appointment, visitors, or was getting ready to go out.",
            "Partly - confirm with the office",
            "Check the office knew. If it is regular, ask for the call to be re-timed.",
            "; ".join([
                r"re:\b(has|had|have|going to|leaving for|ready for|off to|out for|attend\w*)\s+((a|an|her|his|their|the)\s+)?(\w+\s+){0,2}appointment\b(?!.{0,25}\b(tomorrow|next|later|on (mon|tue|wed|thu|fri|sat|sun)))",
                r"re:\b(has|had|have|got)\s+(\w+\s+)?(visitors?|guests?|company)\b",
                r"re:\bvisitors?\s+(came|arrived|were|was|there|present)\b",
                r"re:\b(hairdresser|chiropodist|podiatrist|optician|dentist|physio|physiotherapist|social worker|nurse)\b.{0,25}\b(was there|was here|came|arrived|visiting|present|with (her|him|them))\b",
                r"re:\b(getting ready|about|preparing|waiting)\s+to\s+(go|be taken|be picked up)\s+out\b",
                r"re:\b(taxi|transport)\b.{0,20}\b(came|arrived|waiting|here|picked)\b",
                r"re:\b" + _WHO + r"\s+(is\s+|was\s+|were\s+|are\s+)?(being|getting|to be|about to be)?\s*(picked|collected)\s+(up\s+)?(by|for|soon|now)\b",
            ]), "")


def _split(s) -> list[str]:
    return [k.strip() for k in str(s or "").split(";") if k.strip()]


def improve_guide(guide: list) -> None:
    """Changes the guide in place. Safe to run on a guide that has been improved before."""
    for i, g in enumerate(guide):
        g = list(g) + [""] * (7 - len(g))
        if g[0] in DROP or g[0] in ADD:
            kws = [k for k in _split(g[5]) if k.lower() not in DROP.get(g[0], ())]
            kws += [k for k in ADD.get(g[0], []) if k not in kws]
            g[5] = "; ".join(kws)
            guide[i] = tuple(g)
    if not any(g[0] == APPOINTMENT for g in guide):
        at = next((i for i, g in enumerate(guide) if g[0] == ASK), len(guide))
        guide.insert(at, APPT_ROW)


# ---------------------------------------------------------------- what Ash has taught it
def lessons_path() -> Path:
    return paths.app_data_dir() / "reason_lessons.json"


def load_lessons() -> list[dict]:
    try:
        return json.loads(lessons_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []


def _save(lessons: list[dict]) -> None:
    p = lessons_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(lessons, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


_PERSON = set("she he they her him his hers their them client clients su customer lady gentleman herself himself".split())
_STOP = set("the a an and or to of in on at for with was were is are be been has have had do did does it this that so as "
            "we i me us my our by then when just also very from up out would could will can said there today now some "
            "all am pm".split()) | {"@p"}
_NEG = set("no not never nothing without cannot cant wont".split())


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[:-len(suf)]
    return w


def _tokens(text: str) -> list[str]:
    t = (text or "").lower().replace("\u2019", "'").replace("service user", "client")
    t = re.sub(r"\b(wo|ca|sha)n't\b", "not", re.sub(r"(?<!wo)(?<!ca)n't\b", " not", t))
    return ["@p" if w in _PERSON else (w if w in _STOP or w in _NEG else _stem(w)) for w in re.findall(r"[a-z]+", t)]


def _content(toks) -> list[str]:
    return [t for t in toks if t not in _STOP and t not in _NEG and len(t) > 1]


def _same(a: str, b: str) -> bool:
    return a == b or (min(len(a), len(b)) >= 5 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.82)


def _score(phrase: list[str], sent: list[str]) -> float:
    """How much of the taught phrase is in one stretch of the sentence (0 to 1)."""
    weight = lambda t: 0.25 if t in _STOP else 1.0
    want = [t for t in phrase if t not in _NEG]
    total = sum(map(weight, want))
    negated = any(t in _NEG for t in phrase)
    best = 0.0
    span = len(phrase) + 3
    for a in range(len(sent)):
        win = sent[a:a + span]
        hit, got = [], 0.0
        for t in want:
            j = next((j for j, w in enumerate(win) if j not in hit and _same(t, w)), None)
            if j is not None:
                hit.append(j)
                got += weight(t)
        real = [j for j in hit if win[j] not in _STOP]
        if not real or got / total <= best:
            continue
        lo, hi = a + min(real), a + max(real)
        if any(t in _NEG for t in sent[max(0, lo - 3):hi + (3 if negated else 1)]) != negated:
            continue   # "did not want to..." is not "wanted to..."
        best = got / total
    return best


def _reason_name(reason: str) -> str:
    """Tidy, and never something Excel would read as a formula."""
    return " ".join((reason or "").split()).lstrip("=+-@ ")[:80]


def make_lesson(phrase: str, reason: str, wrong: str = "", valid: str = "", names=()) -> dict:
    drop = {w for n in names for w in re.findall(r"[a-z]+", (n or "").lower()) if len(w) > 1}
    words = [w for w in re.findall(r"[A-Za-z'\u2019]+", phrase or "") if w.lower().replace("\u2019s", "").replace("'s", "") not in drop]
    clean = " ".join(words)
    toks = _tokens(clean)
    if len(set(_content(toks))) + (1 if _NEG & set(toks) else 0) < 2 or not _content(toks):
        raise ValueError("Pick a few more of the words that show the reason.")
    if not _reason_name(reason):
        raise ValueError("Choose the reason.")
    return {"id": uuid.uuid4().hex[:10], "phrase": clean[:300], "reason": _reason_name(reason), "wrong": wrong or "",
            "valid": valid or "", "added": dt.date.today().isoformat()}


def add_lesson(phrase: str, reason: str, wrong: str = "", valid: str = "", names=()) -> dict:
    new = make_lesson(phrase, reason, wrong, valid, names)
    key = _tokens(new["phrase"])
    _save([x for x in load_lessons() if _tokens(x["phrase"]) != key] + [new])
    return new


def remove_lesson(lesson_id: str) -> None:
    _save([x for x in load_lessons() if x["id"] != lesson_id])


def _taught(note: str, kind: str, lessons, applies, least: float = 0.75) -> tuple[dict, str] | None:
    best = None
    for s in bt.sentences(note):
        toks = _tokens(s)
        for n, le in enumerate(lessons):
            if le["reason"] != NONE and kind not in applies.get(le["reason"], ""):
                continue
            sc = _score(_tokens(le["phrase"]), toks)
            if sc >= least and (best is None or (sc, n) > best[0]):
                best = ((sc, n), le, s)
    return (best[1], best[2]) if best else None


def _apply(v: dict, group: list[dict], le: dict, ev: str, valid_of: dict, src: str) -> None:
    old = v["reason"]
    v["also"] = [] if le["reason"] == NONE else [
        a for a in dict.fromkeys([old, *(v.get("also") or [])]) if a and a not in WEAK and a not in (le["reason"], le["wrong"])]
    cat = v["reason"] = le["reason"]
    v["ev"] = "" if cat == NONE else ev
    v["valid"] = valid_of.get(cat, "")
    if not str(v["valid"]).startswith("Yes"):
        ok = [a for a in v["also"] if str(valid_of.get(a, "")).startswith("Yes")]
        if ok:
            v["valid"] = f"Yes - also recorded: {ok[0]}"
    brief = cat + (': "' + bt.snippet(ev) + '"' if v["ev"] else "")
    if v["also"]:
        brief += " (also mentions: " + "; ".join(a.split(" / ")[0] if len(a) > 40 else a for a in v["also"][:2]) + ")"
    if src and cat != NONE:
        v["note_src"] = src
        brief += f" (from paired carer {src}'s notes)"
    v["brief"] = ("Last-minute cover call. " if v.get("cover") == "Yes" else "") + brief
    # whose fault a missing reason is, by the same rule as the tracker program
    v["notes_fault"], v["notes_by"] = False, ""
    if cat == NONE and v["status"] == "Below minimum - reason needed":
        writers = [o["carer"] for o in group if o["own_note"]]
        if len(group) == 1 or v["carer"] in writers:
            v["notes_fault"], v["notes_by"] = True, "This carer (no reason given)"
        else:
            v["notes_by"] = "Partner wrote the notes: " + " & ".join(writers)


def process(original, visits, cp, st, guide, lessons) -> list[dict]:
    """The tracker program's own step, with the better guide before it and Ash's corrections after it."""
    improve_guide(guide)
    known = {g[0] for g in list(guide) + bt.FIXED_CATS}
    for le in lessons:
        if le["reason"] not in known:
            known.add(le["reason"])
            at = next((i for i, g in enumerate(guide) if g[0] == ASK), len(guide))
            guide.insert(at, (le["reason"], "Short, Long, Missing log", "Added by you in the app.",
                              le["valid"] or "Check", "Check with the office.", TAUGHT_MARK, ""))
    result = original(visits, cp, st, guide)
    if not lessons:
        return result
    valid_of = {g[0]: g[3] for g in list(guide) + bt.FIXED_CATS}
    applies = {g[0]: str(g[1]).lower() for g in guide}
    groups: dict = {}
    for v in result:
        groups.setdefault((v["su"], v["date"], v["ps"], v["pe"]), []).append(v)
    for v in result:
        if v["kind"] is None:
            continue
        group = groups[(v["su"], v["date"], v["ps"], v["pe"])]
        hit, src = _taught(v["note"], v["kind"], lessons, applies) if v["note"] else None, ""
        if hit is None and v["reason"] in WEAK:
            for o in group:
                if o is not v and o["own_note"]:
                    hit = _taught(o["own_note"], v["kind"], lessons, applies)
                    if hit:
                        src = o["carer"]
                        break
        if hit is None or hit[0]["reason"] == v["reason"]:
            continue
        le, ev = hit
        if le["reason"] == NONE and le["wrong"] != v["reason"]:
            continue   # "no reason here" only undoes the mistake it was taught about
        if STRONG.search(v["reason"]) and le["wrong"] != v["reason"]:
            continue   # an emergency or hospital is never hidden by a lesson about something else
        _apply(v, group, le, ev, valid_of, src)
    return result


# ---------------------------------------------------------------- the list Ash checks on the page
_CLOSING = re.compile(r"\b(left (her|him|them)?\s*(safe|well|comfortable|happy|sat|in)|no concerns|all (tasks|care|okay|ok|good|fine|well)|"
                      r"tasks? (completed|done)|care (given|completed|provided)|key\s?safe|locked|call bell)\b", re.I)


def _initials(name: str) -> str:
    parts = [p.strip() for p in re.sub(r"\(.*?\)", " ", name or "").split(",")]
    words = " ".join(reversed(parts)).split()
    return "".join(w[0].upper() + "." for w in words if w[0].isalpha()) or "?"


def _suggest(v: dict) -> str:
    if v["ev"]:
        return v["ev"].strip(". ")
    ss = bt.sentences(v["note"])
    ss = [s for s in ss if not _CLOSING.search(s)] or ss
    return " ".join(ss[-1].split()[-25:]).strip(". ") if ss else ""


# The list from the latest run, kept in memory so corrections can drop the names. The page gets no names.
_REVIEW: dict[str, dict] = {}


def review_item(item_id: str) -> dict | None:
    return _REVIEW.get(item_id)


def review_list(visits, lessons=()) -> list[dict]:
    """Short calls that have notes: those with no reason first, then the rest so wrong ones can be put right."""
    _REVIEW.clear()
    out = []
    every = {le["reason"]: "short, long, missing log" for le in lessons if le["reason"] != NONE}
    for v in visits:
        if v["status"] != "Below minimum - reason needed" or not v["note"]:
            continue
        item_id = uuid.uuid4().hex[:12]
        near = _taught(v["note"], v["kind"], [le for le in lessons if le["reason"] in every], every, 0.45) \
            if v["reason"] == NONE else None
        _REVIEW[item_id] = {"names": [v["su"], v["carer"]], "reason": v["reason"]}
        out.append({"id": item_id, "date": f"{v['date']:%d/%m/%Y}", "time": v["ps"], "client": _initials(v["su"]),
                    "carer": _initials(v["carer"]), "stayed": v["mins"], "planned": v["pmins"], "note": v["note"],
                    "reason": v["reason"], "words": _suggest(v), "guess": near[0]["reason"] if near else ""})
    return sorted(out, key=lambda i: i["reason"] != NONE)
