"""Finds a client's case in Care Planning. Names are compared here, never logged."""
import re
import time

from lca.cp import selectors as cs


class CaseNotFound(Exception):
    pass


class GroupPageUnknown(Exception):
    """The form group page didn't look like the one we know, so we can't tell whether a form exists."""


class CaseAmbiguous(Exception):
    def __init__(self, count: int):
        super().__init__(f"{count} cases match")
        self.count = count


_ID = re.compile(r"[?&](?:caseId|id)=(\d+)")


def case_id_from_url(text: str) -> str | None:
    """The case number from a Care Planning case address (pasted by Ash). Other sites' ids are ignored."""
    from urllib.parse import urlparse
    t = (text or "").strip()
    u = urlparse(t)
    if u.netloc:
        host = u.netloc.lower().split(":")[0]
        if not (host == "mobizio.com" or host.endswith(".mobizio.com") or u.netloc == urlparse(cs.origin()).netloc):
            return None
    if "case_" not in u.path:
        return None
    m = _ID.search("?" + u.query)
    return m.group(1) if m else None


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[,.]", " ", s or "").lower().split())


def _links(page) -> list[tuple[str, str]]:
    return page.eval_on_selector_all(
        cs.CASE_LINK, "els => els.map(e => [e.getAttribute('href') || '', e.textContent || ''])")


def _settled_links(page, timeout_s: int):
    end = time.monotonic() + timeout_s
    last, since = None, time.monotonic()
    while time.monotonic() < end:
        busy = page.locator(cs.CASE_PROCESSING)
        if busy.count() and busy.first.is_visible():
            since = time.monotonic()
        links = _links(page)
        if links != last:
            last, since = links, time.monotonic()
        elif time.monotonic() - since >= 1.0:
            return links
        page.wait_for_timeout(300)
    return last or []


def find_case(page, name: str, timeout_s: int = 20) -> str:
    page.goto(cs.cases_url())
    box = page.locator(cs.CASE_SEARCH).first
    box.wait_for(state="visible", timeout=timeout_s * 1000)
    box.fill(_norm(name))
    links = _settled_links(page, timeout_s)
    want = _norm(name)
    words = want.split()
    exact, partial = [], []
    for href, text in links:
        cid = case_id_from_url(href)
        if not cid:
            continue
        t = _norm(text)
        if t == want or sorted(t.split()) == sorted(words):
            exact.append(cid)
        elif words and all(w in t.split() for w in words):   # whole words only
            partial.append(cid)
    ids = list(dict.fromkeys(exact))
    if len(ids) == 1:
        return ids[0]
    if len(ids) > 1:
        raise CaseAmbiguous(len(ids))
    # Never pick a client from part of a name: a single partial match may be someone else.
    partial = list(dict.fromkeys(partial))
    if len(partial) > 1:
        raise CaseAmbiguous(len(partial))
    raise CaseNotFound()


GROUP_SETTLE_S = 2.5


def _edit_ids(page) -> list[str]:
    hrefs = page.eval_on_selector_all(cs.EDIT_LINK, "els => els.map(e => e.getAttribute('href') || '')")
    return list(dict.fromkeys(m.group(1) for h in hrefs if (m := re.search(r"submittedFormId=(\d+)", h))))


def submitted_forms(page, case_id: str, group: int, timeout_s: int = 30) -> list[str]:
    """The saved forms on the group page. Fails closed: if the page isn't recognised, raises
    GroupPageUnknown rather than answering "none" (which would lead to a new form replacing the old)."""
    page.goto(cs.group_url(case_id, group))
    try:
        page.locator(cs.ADD_FORM_BTN).first.wait_for(state="visible", timeout=timeout_s * 1000)
    except Exception:
        raise GroupPageUnknown() from None
    try:
        page.wait_for_load_state("networkidle", timeout=10000)
    except Exception:
        pass
    end = time.monotonic() + timeout_s
    last, since = None, time.monotonic()
    while time.monotonic() < end:   # the list may be filled in after the page loads
        ids = _edit_ids(page)
        if ids != last:
            last, since = ids, time.monotonic()
        elif time.monotonic() - since >= GROUP_SETTLE_S:
            return ids
        page.wait_for_timeout(300)
    raise GroupPageUnknown()
