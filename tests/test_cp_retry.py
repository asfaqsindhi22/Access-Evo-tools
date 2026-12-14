"""Care Planning can reload itself just after sign-in; the read is retried instead of failing with 'Error'."""
import datetime as dt

import pytest
from playwright.sync_api import Error as PlaywrightError

from lca.evo import session as S
from lca.evo.care_planning import CarePlanningError


class FlakyPage:
    def __init__(self, fails):
        self.fails = fails

    def evaluate(self, js, url):
        if self.fails:
            self.fails -= 1
            raise PlaywrightError("Execution context was destroyed, most likely because of a navigation")
        return {"results": []}


def test_pull_retries_when_the_page_reloads(monkeypatch, tmp_path):
    pages = [FlakyPage(1), FlakyPage(0)]
    monkeypatch.setattr(S, "open_care_planning", lambda ctx, **k: pages.pop(0))
    monkeypatch.setattr(S, "_pause", lambda ctx, ms: None)
    assert S.pull_care_planning(object(), dt.date(2026, 12, 8), dt.date(2026, 12, 8), tmp_path / "n.csv") == 0


def test_pull_gives_up_as_care_planning_error(monkeypatch, tmp_path):
    monkeypatch.setattr(S, "open_care_planning", lambda ctx, **k: FlakyPage(99))
    monkeypatch.setattr(S, "_pause", lambda ctx, ms: None)
    with pytest.raises(CarePlanningError):
        S.pull_care_planning(object(), dt.date(2026, 12, 8), dt.date(2026, 12, 8), tmp_path / "n.csv")


def test_browser_error_message_is_not_just_error():
    from lca.jobs import friendly
    msg = friendly(PlaywrightError("Target page, context or browser has been closed"))
    assert "(Error)" not in msg and "run again" in msg.lower()
