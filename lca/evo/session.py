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
from .care_planning import CarePlanningError, fetch_all, rows_to_csv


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


def _on_pp_site(url: str) -> bool:
    """On People Planner's own site. Only the site and path count: a sign-in page carries People
    Planner's address after '?' (where to go back to) and must not count as arrived."""
    from urllib.parse import urlsplit
    try:
        u = urlsplit(url)
    except ValueError:
        return False
    return sel.pp_mark() in f"{u.netloc}{u.path}"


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
        deadline = time.monotonic() + sel.PP_DIRECT_READY_MS / 1000
        while not _on_pp_site(page.url) and time.monotonic() < deadline:
            page.wait_for_timeout(300)  # its sign-in hop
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
        # People Planner opens in a new tab or inside the workspace iframe, and first goes through a
        # sign-in page: wait until it has landed on its own site (sel.pp_mark()).
        deadline = time.monotonic() + sel.PP_OPEN_TIMEOUT_S
        pp = None
        while pp is None and time.monotonic() < deadline:
            candidates = [p for p in ctx.pages if p not in pages_before and not p.is_closed()]
            candidates += [f for f in home.frames if f is not home.main_frame
                           and f.url not in ("", "about:blank") and frames_before.get(f) != f.url
                           and not any(m in f.url for m in ("button-app.", "sessioniframe", "checksession"))]
            for c in candidates:
                try:
                    if _on_pp_site(c.url):
                        c.wait_for_load_state()
                        pp = c
                        break
                except PlaywrightError:
                    continue
            if pp is None:
                home.wait_for_timeout(500)
        if pp is None:
            raise nav_failure(ctx, step)  # signed out on the way, or the page changed
    except PlaywrightError:
        raise nav_failure(ctx, step) from None
    learned = _address_to_save(pp.url) if _on_pp_site(pp.url) else None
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


def _wait_ems_frame(ctx, page, seconds: int):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        frame = find_ems_frame(ctx)
        if frame is not None:
            frame.wait_for_load_state()
            return frame
        page.wait_for_timeout(500)
    return None


def open_ems_analysis(ctx):
    """People Planner > Monitoring (tab, click) > Visit > EMS (hover) > Analysis (click); the form
    loads in iframe #ifrmDetail. If the menu fails, open the form's own page as a backup."""
    frame = find_ems_frame(ctx)
    if frame is not None:
        return frame
    pp = open_people_planner(ctx)
    page = pp if hasattr(pp, "is_closed") else pp.page
    try:
        from urllib.parse import urlsplit
        origin = "{0.scheme}://{0.netloc}".format(urlsplit(pp.url))
    except ValueError:
        origin = ""
    try:
        if sel.PP_MONITORING_PATH not in pp.url:
            tab = pp.locator(sel.PP_TAB_MONITORING).first
            if tab.count():
                tab.click(timeout=sel.MENU_CLICK_TIMEOUT_MS)
            else:
                pp.get_by_text(sel.EMS_MENU_PATH[0], exact=True).first.click(timeout=sel.MENU_CLICK_TIMEOUT_MS)
            pp.wait_for_url("**" + sel.PP_MONITORING_PATH + "*", timeout=30000)
        for css, label in zip(sel.PP_MENU_HOVER, sel.EMS_MENU_PATH[1:]):
            item = pp.locator(css).first
            (item if item.count() else pp.get_by_text(label, exact=True).first).hover(timeout=sel.MENU_CLICK_TIMEOUT_MS)
        leaf = pp.locator(sel.PP_MENU_ANALYSIS).first
        (leaf if leaf.count() else pp.get_by_text(sel.EMS_ITEM, exact=True).first).click(timeout=sel.MENU_CLICK_TIMEOUT_MS)
        frame = _wait_ems_frame(ctx, page, 60)
        if frame is not None:
            return frame
    except PlaywrightError:
        pass
    if origin and hasattr(pp, "goto"):  # backup: the EMS Analysis form's own page
        try:
            pp.goto(origin + sel.EMS_DIRECT_PATH)
            frame = _wait_ems_frame(ctx, page, 30)
            if frame is not None:
                return frame
        except PlaywrightError:
            pass
    raise nav_failure(ctx, "ems_frame")


def _cp_targets(ctx):
    """Care Planning pages, and Care Planning frames inside the Access page."""
    out = []
    for p in ctx.pages:
        try:
            if p.is_closed():
                continue
            if p.url.startswith(sel.cp_url()):
                out.append(p)
            out += [f for f in p.frames if f is not p.main_frame and f.url.startswith(sel.cp_url())]
        except PlaywrightError:
            pass
    return out


def _cp_page(ctx):
    t = _cp_targets(ctx)
    return t[0] if t else None


def _cp_ready(ctx):
    """A Care Planning page or frame that is signed in (it holds its key), else None."""
    for t in _cp_targets(ctx):
        try:
            if t.evaluate("() => !!localStorage.getItem('key')"):
                return t
        except PlaywrightError:
            pass
    return None


def _open_cp_from_menu(ctx) -> bool:
    """Access Button > Care Planning, as Ash does by hand: this signs Care Planning in through Access."""
    home = signed_in_page(ctx)
    if home is None:
        return False
    try:
        _choose_from_menu(home, sel.CARE_PLANNING, then_click=True)
        home.wait_for_timeout(500)
        home.bring_to_front()
        return True
    except PlaywrightError:
        return False


def prefetch_care_planning(ctx) -> None:
    """Start Care Planning straight after sign-in, without waiting for it: opened from the Access
    Button menu it signs in through Access while People Planner and EMS are worked on."""
    if _cp_page(ctx) is not None:
        return
    _open_cp_from_menu(ctx)  # open_care_planning tries again (address, then menu) if this fails


def open_care_planning(ctx, timeout_s: int = 120):
    deadline = time.monotonic() + timeout_s
    ready = _cp_ready(ctx)
    if ready is not None:
        return ready
    if _cp_page(ctx) is None:
        try:
            page = ctx.new_page()
            page.goto(sel.cp_url(), wait_until="commit")
        except PlaywrightError:
            pass
    used_menu = False
    grace_end = time.monotonic() + sel.CP_DIRECT_GRACE_S
    while time.monotonic() < deadline:
        ready = _cp_ready(ctx)
        if ready is not None:
            return ready
        if not used_menu and time.monotonic() >= grace_end:
            # its own address stopped at a sign-in page: open it from the menu instead
            used_menu = True
            for p in list(ctx.pages):
                try:
                    if not p.is_closed() and not p.url.startswith(sel.start_url()) and \
                            ("auth" in p.url or p.url.startswith(sel.cp_url())):
                        p.close()
                except PlaywrightError:
                    pass
            _open_cp_from_menu(ctx)
        _pause(ctx, 300)
    raise SignInTimeout()


CP_READ_TRIES = 4


def pull_care_planning(ctx, start: dt.date, end: dt.date, dest_csv: Path) -> int:
    # Care Planning can reload itself just after signing in through Access ("execution context
    # was destroyed"): find the signed-in page again and retry rather than fail.
    for attempt in range(CP_READ_TRIES):
        page = open_care_planning(ctx)
        try:
            rows = fetch_all(page, start, end)
            return rows_to_csv(rows, dest_csv)
        except PlaywrightError:
            if attempt == CP_READ_TRIES - 1:
                raise CarePlanningError("Care Planning page kept changing") from None
            _pause(ctx, 2000)
