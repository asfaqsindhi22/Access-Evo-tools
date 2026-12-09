"""Quick check that the installed app is complete: imports everything and can start
the bundled browser. Opens nothing on the internet."""
import os


def selftest() -> int:
    import fastapi, openpyxl, uvicorn  # noqa: F401
    from . import app, jobs, privacy  # noqa: F401
    from .tracker.vendor import build_tracker  # noqa: F401
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, executable_path=os.environ.get("LCA_CHROMIUM_PATH") or None)
        page = b.new_page()
        page.goto("about:blank")
        b.close()
    print("selftest ok")
    return 0
