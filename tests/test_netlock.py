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
