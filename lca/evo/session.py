"""A visible Chromium window with its own saved profile. Ash signs in himself:
this code never types, reads or stores a password."""
import datetime as dt
import os
import time
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from .. import paths
from . import selectors as sel
from .care_planning import fetch_all, rows_to_csv


class SignInTimeout(Exception):
    pass


class BrowserClosed(Exception):
    pass


class NavigationError(Exception):
    """A step of the fixed route did not find what it expected (page layout changed)."""


def open_session(headless: bool = False):
    pw = sync_playwright().start()
    try:
        ctx = pw.chromium.launch_persistent_context(
            str(paths.app_data_dir() / "browser-profile"),
            headless=headless,
            accept_downloads=True,
            executable_path=os.environ.get("LCA_CHROMIUM_PATH") or None,
            no_viewport=not headless,
        )
    except Exception:
        pw.stop()
        raise
    ctx._lca_pw = pw
    return ctx


def close_session(ctx) -> None:
    try:
        ctx.close()
    finally:
        ctx._lca_pw.stop()


def _is_signed_in(page) -> bool:
    try:
        return page.url.startswith(sel.start_url()) and page.locator(sel.LAUNCHER).first.is_visible()
    except PlaywrightError:
        return False


def signed_in_page(ctx):
    for p in ctx.pages:
        if _is_signed_in(p):
            return p
    return None


def wait_for_signin(ctx, timeout_s: int) -> None:
    try:
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(sel.start_url())
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if signed_in_page(ctx) is not None:
                return
            page.wait_for_timeout(1000)
    except PlaywrightError as e:
        if "closed" in str(e).lower():
            raise BrowserClosed() from None
        raise
    raise SignInTimeout()


def open_people_planner(ctx):
    cached = getattr(ctx, "_lca_pp", None)
    if cached is not None and not cached.is_closed():
        return cached
    home = signed_in_page(ctx)
    if home is None:
        raise SignInTimeout()
    try:
        home.locator(sel.LAUNCHER).first.click()
        home.get_by_text(sel.MENU_PRODUCTS, exact=True).first.click()
        with ctx.expect_page(timeout=60000) as info:
            home.get_by_text(sel.PEOPLE_PLANNER, exact=True).first.click()
        pp = info.value
        pp.wait_for_load_state()
    except PlaywrightError:
        raise NavigationError("people_planner") from None
    ctx._lca_pp = pp
    return pp


def find_ems_frame(ctx):
    for p in ctx.pages:
        for f in p.frames:
            if sel.EMS_FRAME_MARK in f.url:
                return f
    return None


def open_ems_analysis(ctx):
    frame = find_ems_frame(ctx)
    if frame is not None:
        return frame
    pp = open_people_planner(ctx)
    try:
        for label in sel.EMS_MENU_PATH:
            pp.get_by_text(label, exact=True).first.hover()
        pp.get_by_text(sel.EMS_ITEM, exact=True).first.click()
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            frame = find_ems_frame(ctx)
            if frame is not None:
                frame.wait_for_load_state()
                return frame
            pp.wait_for_timeout(500)
    except PlaywrightError:
        pass
    raise NavigationError("ems_frame")


def open_care_planning(ctx, timeout_s: int = 120):
    for p in ctx.pages:
        if p.url.startswith(sel.cp_url()):
            page = p
            break
    else:
        page = ctx.new_page()
        page.goto(sel.cp_url())
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            if page.evaluate("() => !!localStorage.getItem('key')"):
                return page
        except PlaywrightError:
            pass
        page.wait_for_timeout(1000)
    raise SignInTimeout()


def pull_care_planning(ctx, start: dt.date, end: dt.date, dest_csv: Path) -> int:
    page = open_care_planning(ctx)
    rows = fetch_all(page, start, end)
    return rows_to_csv(rows, dest_csv)
