"""People Planner > Monitoring > Visit > EMS > Analysis export (Detail, by Customer)."""
import datetime as dt
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError

from . import selectors as sel
from .session import nav_failure, open_ems_analysis


def _settle(frame) -> None:
    frame.page.wait_for_timeout(int(sel.postback_wait() * 1000))
    try:
        frame.wait_for_load_state()
    except PlaywrightError:
        pass


def export_ems(ctx, start: dt.date, end: dt.date, branch: str, dest: Path) -> Path:
    frame = open_ems_analysis(ctx)
    values = {"Branch": "All" if branch == sel.DEFAULT_BRANCH else branch,
              "Start": start.strftime(sel.DATE_FORMAT), "End": end.strftime(sel.DATE_FORMAT)}
    try:
        for label, css, fixed in sel.EMS_CONTROLS:
            value = fixed if fixed is not None else values.get(label)
            if value is None:
                continue
            el = frame.locator(css).first
            if el.evaluate("e => e.tagName") == "SELECT":
                el.select_option(label=value)
            else:
                el.fill(value)
                el.dispatch_event("change")
            _settle(frame)
        with frame.page.expect_download(timeout=180000) as info:
            frame.locator(sel.EMS_EXPORT).first.click()
        d = info.value
    except PlaywrightError:
        raise nav_failure(ctx, "ems_export") from None
    out = Path(dest) / (d.suggested_filename or "EMSAnalysis.xlsx")
    d.save_as(out)
    return out
