from lca import settings
from lca.evo import netlock


def test_is_allowed_suffixes():
    assert netlock.is_allowed("go.accessacloud.com")
    assert netlock.is_allowed("accessacloud.com")
    assert netlock.is_allowed("cloud6.mobizio.com")
    assert netlock.is_allowed("login.microsoftonline.com")
    assert netlock.is_allowed("127.0.0.1") and netlock.is_allowed("localhost")
    assert not netlock.is_allowed("evilaccessacloud.com")
    assert not netlock.is_allowed("www.google-analytics.com")
    assert not netlock.is_allowed(None)


def test_extra_hosts_from_settings():
    assert not netlock.is_allowed("sso.example.org")
    settings.save_settings({"extra_allowed_hosts": ["sso.example.org"]})
    assert netlock.is_allowed("sso.example.org")


def test_chrome_args_present():
    for a in ["--disable-background-networking", "--disable-component-update", "--disable-breakpad",
              "--disable-crash-reporter", "--disable-sync", "--no-pings", "--disable-domain-reliability"]:
        assert a in netlock.CHROME_ARGS
    feats = [a for a in netlock.CHROME_ARGS if a.startswith("--disable-features=")][0]
    assert "Translate" in feats and "AutofillServerCommunication" in feats


class _Route:
    def __init__(self, url):
        self.request = type("R", (), {"url": url})()
        self.done = None

    def continue_(self):
        self.done = "continue"

    def abort(self, why):
        self.done = "abort"


class _Ctx:
    def route(self, pattern, handler):
        self.handler = handler


def test_allow_takes_effect_without_a_new_run():
    """Ash (29/12/2026): Access showed "We couldn't load Access Evo"; allowing the blocked site must
    work with Try again in the open window, not only on the next run."""
    from lca import settings
    ctx = _Ctx()
    netlock.install(ctx)
    r = _Route("https://cdn.example.net/app.js")
    ctx.handler(r)
    assert r.done == "abort" and netlock.blocked(ctx) == ["cdn.example.net"]
    settings.save_settings({"extra_allowed_hosts": ["cdn.example.net"]})
    r2 = _Route("https://cdn.example.net/app.js")
    ctx.handler(r2)
    assert r2.done == "continue"


def test_access_evo_site_is_allowed():
    """Blocked on Ash's laptop, so Access Evo showed "We couldn't load Access Evo" (29/12/2026)."""
    assert netlock.is_allowed("access-evo.com") and netlock.is_allowed("api.access-evo.com")
    assert not netlock.is_allowed("notaccess-evo.com")
