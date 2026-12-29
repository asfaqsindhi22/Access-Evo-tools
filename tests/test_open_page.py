from lca.open_page import browser_command

CHROME = r'"C:\Program Files\Google\Chrome\Application\chrome.exe" --single-argument %1'
EDGE = r'"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --single-argument %1'


def reader(values):
    return lambda root, path, name="": values.get((root.split("_")[-1], path.split("\\")[-2] if name == "ProgId" else path, name))


def test_uses_the_browser_chosen_for_https_not_http():
    """Ash (29/12/2026): Chrome is his default, but the app page opened in Edge."""
    vals = {("USER", "https", "ProgId"): "ChromeHTML", ("USER", "http", "ProgId"): "MSEdgeHTM",
            ("ROOT", r"ChromeHTML\shell\open\command", ""): CHROME,
            ("ROOT", r"MSEdgeHTM\shell\open\command", ""): EDGE}
    cmd = browser_command("http://127.0.0.1:5000/?t=x", reader(vals))
    assert cmd == [r"C:\Program Files\Google\Chrome\Application\chrome.exe", "http://127.0.0.1:5000/?t=x"]


def test_no_registry_entry_falls_back():
    assert browser_command("http://127.0.0.1/", reader({})) is None


def test_app_start_uses_open_page():
    import inspect
    from lca import __main__ as m
    src = inspect.getsource(m._main)
    assert "webbrowser.open" not in src and src.count("open_page(") == 2


def test_real_windows_registry_does_not_crash():
    import sys
    import pytest
    if not sys.platform.startswith("win"):
        pytest.skip("Windows only")
    cmd = browser_command("http://127.0.0.1/")
    assert cmd is None or (cmd[-1] == "http://127.0.0.1/" and cmd[0].lower().endswith(".exe"))
