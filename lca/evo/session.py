"""A visible Chromium window with its own saved profile. Ash signs in himself:
this code never types, reads or stores a password."""
import datetime as dt
import os
import time
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from .. import paths
from . import netlock
from . import selectors as sel
from .. import settings
from .care_planning import fetch_all, rows_to_csv


class SignInTimeout(Exception):
    pass


class BrowserClosed(Exception):
    pass


class NavigationError(Exception):
    """A step of the fixed route did not find what it expected (page layout changed)."""


def profile_dir() -> Path:
    return paths.app_data_dir() / "browser-profile"


def open_session(headless: bool = False, downloads_dir: Path | None = None):
    prof = profile_dir()  # kept between runs so Ash stays signed in (design §9)
    pw = sync_playwright().start()
    kw = dict(headless=headless, accept_downloads=True,
              executable_path=os.environ.get("LCA_CHROMIUM_PATH") or None,
              no_viewport=not headless, args=list(netlock.CHROME_ARGS))
    if downloads_dir is not None:
        Path(downloads_dir).mkdir(parents=True, exist_ok=True)
        kw["downloads_path"] = str(downloads_dir)  # Playwright's own copy stays in the work folder
    try:
        ctx = pw.chromium.launch_persistent_context(str(prof), **kw)
    except Exception:
        pw.stop()
        raise
    ctx._lca_pw = pw
    netlock.install(ctx)
    ctx.set_default_timeout(int(os.environ.get("LCA_ACTION_TIMEOUT_MS", "30000")))
    return ctx


def close_session(ctx) -> None:
    try:
        ctx.close()
    finally:
        ctx._lca_pw.stop()


def still_signed_in(ctx) -> bool:
    """Reload the Access home page and check the launcher is still there."""
    if getattr(ctx, "_lca_confirmed", False):
        return True  # can't tell by looking; trust Ash and report the step that failed
    for p in ctx.pages:
        if p.url.startswith(sel.start_url()):
            try:
                p.reload()
                # the dashboard can take many seconds to draw the Access Button after a reload
                deadline = time.monotonic() + sel.SIGNIN_RECHECK_S
                while time.monotonic() < deadline:
                    if _is_signed_in(p):
                        return True
                    if _shows_signin_form(p):
                        return False
                    p.wait_for_timeout(500)
                return False
            except PlaywrightError:
                return False
    return False


def nav_failure(ctx, step: str) -> Exception:
    """A step failed: if Access signed Ash out, say so; otherwise the page changed."""
    return SignInTimeout() if not still_signed_in(ctx) else NavigationError(step)


def _shows_signin_form(page) -> bool:
    try:
        return page.locator("input[type=password]").first.is_visible()
    except PlaywrightError:
        return False


def _is_signed_in(page) -> bool:
    """On the Access home page with the Access Button there. An open launcher menu or pop-up can
    hide the button, so 'there but hidden' also counts, unless a sign-in form is showing."""
    try:
        if not page.url.startswith(sel.start_url()):
            return False
        launcher = page.locator(sel.LAUNCHER).first
        if launcher.is_visible():
            return True
        return launcher.count() > 0 and page.locator("#home, body").first.is_visible() and not _shows_signin_form(page) \
            and page.evaluate("(s) => { const b = document.querySelector(s); if (!b) return false; "
                              "for (let e = b.parentElement; e; e = e.parentElement) "
                              "{ if (getComputedStyle(e).display === 'none') return false; } return true; }",
                              sel.LAUNCHER.split(",")[0].strip())
    except PlaywrightError:
        return False


def signed_in_page(ctx):
    for p in ctx.pages:
        if _is_signed_in(p):
            return p
    if getattr(ctx, "_lca_confirmed", False):  # Ash said he is signed in
        for p in ctx.pages:
            try:
                if not p.is_closed() and p.url.startswith(sel.start_url()):
                    return p
            except PlaywrightError:
                pass
        live = [p for p in ctx.pages if not p.is_closed()]
        return live[0] if live else None
    return None


def _pause(ctx, ms: int) -> None:
    """Wait on any open tab (sign-in can swap tabs). No tabs left = the window was closed."""
    live = [p for p in ctx.pages if not p.is_closed()]
    if not live:
        raise BrowserClosed()
    try:
        live[-1].wait_for_timeout(ms)
    except PlaywrightError:
        if not [p for p in ctx.pages if not p.is_closed()]:
            raise BrowserClosed() from None


def wait_for_signin(ctx, timeout_s: int, confirmed=None, progress=None, remind_every_s: int = 30) -> None:
    """Wait until Access shows it is signed in, or Ash clicks "I've signed in" (confirmed)."""
    try:
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
    except PlaywrightError:
        raise BrowserClosed() from None
    try:
        page.goto(sel.start_url(), wait_until="commit")
    except PlaywrightError:
        pass  # e.g. a blocked website on the way: keep waiting, the page lists it
    start = time.monotonic()
    next_remind = start + remind_every_s
    while time.monotonic() - start < timeout_s:
        if confirmed is not None and confirmed.is_set():
            ctx._lca_confirmed = True
            return
        if signed_in_page(ctx) is not None:
            return
        if progress and time.monotonic() >= next_remind:
            progress("Still waiting for you to sign in. Once you're in Access, click \"I've signed in\" "
                     "on this page, and leave the Access window open.")
            next_remind = time.monotonic() + remind_every_s
        _pause(ctx, 1000)
    raise SignInTimeout()


def _live(handle) -> bool:
    try:
        return not (handle.is_detached() if hasattr(handle, "is_detached") else handle.is_closed())
    except PlaywrightError:
        return False


def dismiss_popups(page) -> str | None:
    """Close a pop-up (e.g. "Set up your MyEvo") covering the Access page. Returns which kind of
    button was used, or None if no pop-up was showing. Never accepts anything."""
    try:
        dialogs = [d for d in page.locator(sel.POPUP_DIALOG).all() if d.is_visible()]
    except PlaywrightError:
        return None
    used = None
    for d in dialogs:
        for text in sel.POPUP_DISMISS_TEXTS:
            b = d.get_by_role("button", name=text, exact=True)
            try:
                if b.count() and b.first.is_visible():
                    b.first.click(timeout=3000)
                    used = text
                    break
            except PlaywrightError:
                pass
        else:
            try:
                c = d.locator(sel.POPUP_CLOSE_CSS)
                if c.count() and c.first.is_visible():
                    c.first.click(timeout=3000)
                    used = "close"
                    continue
            except PlaywrightError:
                pass
            try:
                page.keyboard.press("Escape")
                used = used or "escape"
            except PlaywrightError:
                pass
    if used:
        page.wait_for_timeout(300)
    return used


def _click_launcher(page) -> None:
    """Click the Access Button, closing any pop-up in the way first (and again if one appears late)."""
    deadline = time.monotonic() + sel.MENU_TOTAL_S
    while True:
        dismiss_popups(page)
        try:
            page.locator(sel.LAUNCHER).first.click(timeout=sel.MENU_STEP_MS)
            return
        except PlaywrightError:
            if time.monotonic() >= deadline:
                raise


def _visible_in_frames(page, text: str):
    """The first visible element with exactly this text, on the page or inside any of its frames:
    the Access Button's product menu lives in its own frame (button-app...accessacloud.com/products)."""
    frames = [page.main_frame] + [f for f in page.frames if f is not page.main_frame]
    for exact in (True, False):
        for f in frames:
            try:
                loc = f.get_by_text(text, exact=exact)
                for i in range(min(loc.count(), 5)):
                    if loc.nth(i).is_visible():
                        return loc.nth(i)
            except PlaywrightError:
                continue
    return None


def _wait_visible_in_frames(page, text: str, timeout_ms: int):
    deadline = time.monotonic() + timeout_ms / 1000
    while True:
        loc = _visible_in_frames(page, text)
        if loc is not None or time.monotonic() >= deadline:
            return loc
        page.wait_for_timeout(250)


def _choose_from_menu(page, label: str, then_click: bool = True, before_click=None) -> None:
    """Access Button > (Products) > label, looking inside the menu's own frame too. A pop-up
    (e.g. "Set up your MyEvo") can appear at any moment after sign-in, so work in short steps:
    close pop-ups, open the menu, look for the item, and go round again until MENU_TOTAL_S."""
    deadline = time.monotonic() + sel.MENU_TOTAL_S
    first = True
    while True:
        if not first:
            try:
                page.keyboard.press("Escape")  # close a half-open menu before reopening it
            except PlaywrightError:
                pass
        first = False
        dismiss_popups(page)
        try:
            item = _visible_in_frames(page, label)  # menu may already be open
            if item is None:
                page.locator(sel.LAUNCHER).first.click(timeout=sel.MENU_STEP_MS)
                item = _wait_visible_in_frames(page, label, sel.MENU_STEP_MS)
            if item is None:
                products = _visible_in_frames(page, sel.MENU_PRODUCTS)
                if products is not None:
                    products.click(timeout=sel.MENU_STEP_MS)
                    item = _wait_visible_in_frames(page, label, sel.MENU_STEP_MS)
            if item is None:
                raise PlaywrightError(f"menu item not found")
            if then_click:
                dismiss_popups(page)
                if before_click is not None:
                    before_click()
                item.click(timeout=sel.MENU_STEP_MS)
            return
        except PlaywrightError:
            if time.monotonic() >= deadline:
                raise


def _address_to_save(url: str) -> str | None:
    """People Planner's address without the part after ? or # (which can hold sign-in tokens),
    and only if it is an Access address the app may open."""
    from urllib.parse import urlsplit, urlunsplit
    from . import netlock
    try:
        u = urlsplit(url)
    except ValueError:
        return None
    if u.scheme not in ("http", "https") or not netlock.is_allowed(u.hostname):
        return None
    return urlunsplit((u.scheme, u.netloc, u.path, "", ""))


def _open_pp_directly(ctx, url: str):
    """Open People Planner straight from its saved address, as Care Planning is. Returns the
    page, or None (page closed again) if it did not turn out to be People Planner."""
    page = None
    try:
        page = ctx.new_page()
        page.goto(url, wait_until="domcontentloaded")
        # People Planner is there when its top menu shows (the first EMS menu label).
        page.get_by_text(sel.EMS_MENU_PATH[0], exact=True).first.wait_for(
            state="visible", timeout=sel.PP_DIRECT_READY_MS)
        return page
    except PlaywrightError:
        try:
            if page is not None:
                page.close()
        except PlaywrightError:
            pass
        return None


def open_people_planner(ctx):
    """Access Button > (Products) > People Planner. People Planner may open in a new tab
    or inside the Access workspace (an iframe); either way return something that can be
    hovered and clicked (a Page or a Frame)."""
    cached = getattr(ctx, "_lca_pp", None)
    if cached is not None and _live(cached):
        return cached
    home = signed_in_page(ctx)
    if home is None:
        raise SignInTimeout()
    saved = settings.load_settings().get("people_planner_url")
    if saved:
        pp = _open_pp_directly(ctx, saved)
        if pp is not None:
            ctx._lca_pp = pp
            return pp
        if signed_in_page(ctx) is None:
            raise SignInTimeout()
    step = "people_planner:launcher"
    try:
        step = "people_planner:menu_item"
        before = {}

        def snapshot():  # taken with the menu open, just before the click
            before["pages"] = set(ctx.pages)
            before["frames"] = {f: f.url for f in home.frames}

        # the click happens inside the retry loop: a pop-up can cover the item at the last moment
        _choose_from_menu(home, sel.PEOPLE_PLANNER, then_click=True, before_click=snapshot)
        pages_before, frames_before = before["pages"], before["frames"]
        step = "people_planner:open"
        deadline = time.monotonic() + sel.PP_OPEN_TIMEOUT_S
        pp = None
        while pp is None and time.monotonic() < deadline:
            new_pages = [p for p in ctx.pages if p not in pages_before and not p.is_closed()]
            if new_pages:
                pp = new_pages[-1]
                pp.wait_for_load_state()
                break
            # a new iframe, or the workspace iframe that already existed moving to People Planner
            new_frames = [f for f in home.frames if f is not home.main_frame
                          and f.url not in ("", "about:blank") and frames_before.get(f) != f.url
                          and not any(m in f.url for m in sel.NOT_PRODUCT_FRAMES)]
            if new_frames:
                pp = new_frames[-1]
                pp.wait_for_load_state()
                break
            home.wait_for_timeout(500)
        if pp is None:
            raise NavigationError(step)
    except PlaywrightError:
        raise nav_failure(ctx, step) from None
    learned = _address_to_save(pp.url)
    if learned and learned != saved:
        settings.save_settings({"people_planner_url": learned})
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
        page = pp if hasattr(pp, "is_closed") else pp.page
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            frame = find_ems_frame(ctx)
            if frame is not None:
                frame.wait_for_load_state()
                return frame
            page.wait_for_timeout(500)
    except PlaywrightError:
        pass
    raise nav_failure(ctx, "ems_frame")


def _cp_page(ctx):
    for p in ctx.pages:
        try:
            if not p.is_closed() and p.url.startswith(sel.cp_url()):
                return p
        except PlaywrightError:
            pass
    return None


def prefetch_care_planning(ctx) -> None:
    """Start Care Planning loading in its own tab straight after sign-in, without waiting:
    it signs itself in while People Planner and EMS are worked on, so it is ready later."""
    if _cp_page(ctx) is not None:
        return
    try:
        home = signed_in_page(ctx)
        page = ctx.new_page()
        page.goto(sel.cp_url(), wait_until="commit")
        if home is not None:
            home.bring_to_front()
    except PlaywrightError:
        pass  # open_care_planning tries again when it is needed


def open_care_planning(ctx, timeout_s: int = 120):
    page = _cp_page(ctx)
    if page is None:
        page = ctx.new_page()
        page.goto(sel.cp_url(), wait_until="commit")
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            if page.evaluate("() => !!localStorage.getItem('key')"):
                return page
        except PlaywrightError:
            pass
        page.wait_for_timeout(300)
    raise SignInTimeout()


def pull_care_planning(ctx, start: dt.date, end: dt.date, dest_csv: Path) -> int:
    page = open_care_planning(ctx)
    rows = fetch_all(page, start, end)
    return rows_to_csv(rows, dest_csv)
