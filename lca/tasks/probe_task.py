"""'Check connection': sign in, walk the route, report structure only."""
from ..evo.netlock import blocked
from ..evo.probe import probe
from ..evo.session import close_session, open_session, wait_for_signin
from .. import settings

TASK = "check-connection"
PURPOSE = "Check the route through Access (structure only, no values)"


def run(run) -> dict:
    run.progress("Opening Access. Please sign in in the browser window if asked.")
    ctx = open_session(headless=False, downloads_dir=run.work_dir / "downloads")
    try:
        wait_for_signin(ctx, timeout_s=settings.load_settings()["signin_timeout_s"])
        run.progress("Signed in. Checking each step...")
        # The probe reads today's Care Planning visits to learn the field names (values are discarded).
        for kind in ("client names", "carer names", "visit times", "care notes"):
            run.note_read(kind)
        result = probe(ctx)
    finally:
        run.blocked_hosts = blocked(ctx)
        close_session(ctx)
    run.progress("Done. Copy the result and paste it to Claude.")
    return result
