"""'Check connection': walks the fixed route and reports only STRUCTURE
(URLs without query strings, control names/types, key names, status codes).
It never returns text, values, titles or tokens, so Ash can paste it to Claude."""
import datetime as dt
import re

from playwright.sync_api import Error as PlaywrightError

from . import selectors as sel
from .care_planning import FETCH_JS, visits_query_url
from .session import open_care_planning, open_ems_analysis, open_people_planner, signed_in_page

HOME_JS = """() => Array.from(document.querySelectorAll('button,a,[role],[aria-label]')).slice(0, 150).map(e => ({
  tag: e.tagName.toLowerCase(), id: e.id || '', role: e.getAttribute('role') || '',
  aria: (e.getAttribute('aria-label') || '').slice(0, 40), cls: (e.getAttribute('class') || '').slice(0, 80)}))"""

CONTROLS_JS = """() => Array.from(document.querySelectorAll('input,select,textarea,button')).map(e => ({
  tag: e.tagName.toLowerCase(), name: e.getAttribute('name') || '', id: e.id || '',
  type: e.getAttribute('type') || '', options: e.tagName === 'SELECT' ? e.options.length : null}))"""


def _clean_url(u: str) -> str:
    u = re.split(r"[?#]", u or "")[0]
    return re.sub(r"\d{3,}", "#", u)  # hide record ids in paths


def _keys(obj, prefix="", depth=0):
    out = []
    if isinstance(obj, dict) and depth < 3:
        for k, v in obj.items():
            path = f"{prefix}{k}"
            out.append(path)
            out.extend(_keys(v, path + ".", depth + 1))
    return out


def probe(ctx) -> dict:
    res = {"steps": [], "pages": [], "ems_frame_url": "", "ems_controls": [],
           "missing_selectors": [], "cp_status": None, "cp_keys": []}

    def step(name, fn):
        try:
            ok = bool(fn())
            res["steps"].append({"step": name, "ok": ok})
            return ok
        except Exception as e:  # report the type only: messages can echo page text
            res["steps"].append({"step": name, "ok": False, "error_type": type(e).__name__})
            return False

    def home():
        page = signed_in_page(ctx)
        if page is None:
            return False
        res["home_url"] = _clean_url(page.url)
        res["home_controls"] = page.evaluate(HOME_JS)
        res["launcher_found"] = page.locator(sel.LAUNCHER).count() > 0
        return True

    step("signed_in", home)
    step("people_planner", lambda: open_people_planner(ctx) is not None)
    frame_box = {}

    def ems():
        frame_box["f"] = open_ems_analysis(ctx)
        res["ems_frame_url"] = _clean_url(frame_box["f"].url)
        return True

    def controls():
        f = frame_box["f"]
        res["ems_controls"] = f.evaluate(CONTROLS_JS)
        for label, css, _ in sel.EMS_CONTROLS + [("Export", sel.EMS_EXPORT, None)]:
            if f.locator(css).count() == 0:
                res["missing_selectors"].append(label)
        return not res["missing_selectors"]

    if step("ems_frame", ems):
        step("ems_controls", controls)
    else:
        res["steps"].append({"step": "ems_controls", "ok": False, "error_type": "Skipped"})

    def cp():
        page = open_care_planning(ctx, timeout_s=60)
        today = dt.date.today()
        data = page.evaluate(FETCH_JS, visits_query_url(today, today, 0))
        if not isinstance(data, dict) or "error" in data:
            res["cp_status"] = data.get("error") if isinstance(data, dict) else "unknown"
            return False
        res["cp_status"] = 200
        rows = data.get("results") or []
        res["cp_keys"] = sorted(set(_keys(rows[0]))) if rows else []
        return True

    step("care_planning_rest", cp)
    from .netlock import blocked
    res["blocked_hosts"] = blocked(ctx)
    try:
        res["pages"] = [_clean_url(p.url) for p in ctx.pages]
    except PlaywrightError:
        pass
    return res
