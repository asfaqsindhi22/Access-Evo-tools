"""A visible Chromium window with its own saved profile. Ash signs in himself:
this code never types, reads or stores a password."""
import datetime as dt
import os
import shutil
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


# Profile parts that can hold page data. Everything else (mainly cookies, so Ash
# stays signed in between runs) is kept. Removed after every session.
PROFILE_DATA = {
    "Cache", "Code Cache", "GPUCache", "DawnCache", "DawnGraphiteCache", "DawnWebGPUCache",
    "GrShaderCache", "ShaderCache", "IndexedDB", "Local Storage", "Session Storage",
    "Service Worker", "blob_storage", "File System", "WebStorage", "Shared Dictionary",
    "History", "History-journal", "Visited Links", "Top Sites", "Top Sites-journal",
    "Favicons", "Favicons-journal", "Sessions", "Download Service", "Crashpad",
}


def profile_dir() -> Path:
    return paths.app_data_dir() / "browser-profile"


def clean_profile(prof: Path) -> None:
    if not prof.exists():
        return
    for p in sorted(prof.rglob("*"), key=lambda x: len(x.parts)):
        if p.name in PROFILE_DATA and p.exists():
            try:
                shutil.rmtree(p) if p.is_dir() else p.unlink()
            except OSError:
                pass  # retried after the next session


def open_session(headless: bool = False, downloads_dir: Path | None = None):
    prof = profile_dir()
    clean_profile(prof)
    pw = sync_playwright().start()
    kw = dict(headless=headless, accept_downloads=True,
              executable_path=os.environ.get("LCA_CHROMIUM_PATH") or None,
              no_viewport=not headless, args=["--disk-cache-size=1"])
    if downloads_dir is not None:
        Path(downloads_dir).mkdir(parents=True, exist_ok=True)
        kw["downloads_path"] = str(downloads_dir)  # Playwright's own copy stays in the work folder
    try:
        ctx = pw.chromium.launch_persistent_context(str(prof), **kw)
    except Exception:
        pw.stop()
        raise
    ctx._lca_pw = pw
    ctx.set_default_timeout(int(os.environ.get("LCA_ACTION_TIMEOUT_MS", "30000")))
    return ctx


def close_session(ctx) -> None:
    try:
        ctx.close()
    finally:
        ctx._lca_pw.stop()
        clean_profile(profile_dir())


def still_signed_in(ctx) -> bool:
    """Reload the Access home page and check the launcher is still there."""
    for p in ctx.pages:
        if p.url.startswith(sel.start_url()):
            try:
                p.reload()
                p.wait_for_timeout(1500)
                return _is_signed_in(p)
            except PlaywrightError:
                return False
    return False


def nav_failure(ctx, step: str) -> Exception:
    """A step failed: if Access signed Ash out, say so; otherwise the page changed."""
    return SignInTimeout() if not still_signed_in(ctx) else NavigationError(step)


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
        raise nav_failure(ctx, "people_planner") from None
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
    raise nav_failure(ctx, "ems_frame")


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
