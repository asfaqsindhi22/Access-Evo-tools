"""Finds a client's case in Care Planning. Names are compared here, never logged."""
import re
import time

from lca.cp import selectors as cs


class CaseNotFound(Exception):
    pass


class CaseAmbiguous(Exception):
    def __init__(self, count: int):
        super().__init__(f"{count} cases match")
        self.count = count


_ID = re.compile(r"[?&](?:caseId|id)=(\d+)")


def case_id_from_url(text: str) -> str | None:
    m = _ID.search(text or "")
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
        elif words and all(w in t.split() or w in t for w in words):
            partial.append(cid)
    for group in (exact, partial):
        ids = list(dict.fromkeys(group))
        if len(ids) == 1:
            return ids[0]
        if len(ids) > 1:
            raise CaseAmbiguous(len(ids))
    raise CaseNotFound()


def submitted_forms(page, case_id: str, group: int) -> list[str]:
    page.goto(cs.group_url(case_id, group))
    page.wait_for_load_state()
    hrefs = page.eval_on_selector_all(cs.EDIT_LINK, "els => els.map(e => e.getAttribute('href') || '')")
    ids = [m.group(1) for h in hrefs if (m := re.search(r"submittedFormId=(\d+)", h))]
    return list(dict.fromkeys(ids))
