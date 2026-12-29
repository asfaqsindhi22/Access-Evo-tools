"""Runs one task at a time in the background, inside a TaskRun, and turns any
failure into a fixed, friendly sentence (never the exception text, which can
contain names)."""
import threading
import uuid

from .cp.case import CaseNotFound
from .cp.formfill import FormNotSaved
from playwright.sync_api import Error as PlaywrightError

from .evo.session import BrowserClosed, NavigationError, SignInTimeout
from .privacy import TaskRun


class JobBusy(Exception):
    pass


class UserFacingError(Exception):
    """An error whose message is safe to show: written by our code, no data."""


FRIENDLY = {
    CaseNotFound: ("No client with that name was found in Care Planning. Check the spelling, "
                   "or paste the client's Care Planning address."),
    FormNotSaved: ("Care Planning did not accept the form, so it was not saved. "
                   "Please check the client's Key Contacts in Care Planning."),
    SignInTimeout: "Sign-in needed: please sign in to Access in the browser window, then run again",
    BrowserClosed: ("The Access window was closed before the run finished. Please run again, and leave the "
                    "Access window open until this page says Done: the app closes it itself."),
}

_jobs: dict[str, dict] = {}
_lock = threading.Lock()
_running: str | None = None


def friendly(exc: BaseException, work_folder_empty: bool = True) -> str:
    if isinstance(exc, UserFacingError):
        return str(exc)
    if isinstance(exc, NavigationError):
        return (f"Couldn't get through Access at step '{exc.args[0] if exc.args else 'unknown'}'. "
                "The page may have changed: click 'Check connection' and send the result to Claude.")
    for cls, msg in FRIENDLY.items():
        if isinstance(exc, cls):
            return msg
    if isinstance(exc, PlaywrightError):
        return ("The Access window stopped responding part-way (a page changed or closed while the app was "
                "reading it). Nothing was saved in Access. Please run again; if it happens twice, click "
                "'Check connection' and send the result to Claude.")
    if not work_folder_empty:
        return (f"Something went wrong ({type(exc).__name__}). Some temporary files could not be deleted; "
                "they will be removed at the next run.")
    return f"Something went wrong ({type(exc).__name__}). The work folder has been emptied."


def start(fn, task: str, purpose: str, **kwargs) -> str:
    global _running
    with _lock:
        if _running is not None:
            raise JobBusy()
        job_id = uuid.uuid4().hex[:12]
        job = {"state": "running", "messages": [], "result": None, "error": None, "run": None}
        _jobs[job_id] = job
        _running = job_id

    def worker():
        global _running
        try:
            with TaskRun(task, purpose) as run:
                job["run"] = run
                job["result"] = fn(run=run, **kwargs)
            job["state"] = "done"
            if not job["run"].work_folder_empty:
                job["run"].progress("Note: some temporary files could not be deleted; they will be removed at the next run.")
        except BaseException as e:  # noqa: BLE001 - every failure must reach the page
            job["error"] = friendly(e, getattr(job["run"], "work_folder_empty", True))
            job["state"] = "failed"
        finally:
            if job["run"] is not None:
                job["messages"] = list(job["run"].messages)
            with _lock:
                _running = None

    threading.Thread(target=worker, daemon=True).start()
    return job_id


def confirm_signin(job_id: str) -> bool:
    job = _jobs.get(job_id)
    if job is None or job["run"] is None or job["state"] != "running":
        return False
    job["run"].signed_in_event.set()
    return True


def status(job_id: str) -> dict | None:
    job = _jobs.get(job_id)
    if job is None:
        return None
    run = job["run"]
    msgs = list(run.messages) if (run is not None and job["state"] == "running") else list(job["messages"])
    hosts = list(getattr(run, "blocked_hosts", []) or [])
    live = getattr(run, "live_blocked", None)
    if not hosts and live:   # still running: show them now, while the Access window is open
        hosts = sorted(set(live))
    from .evo.netlock import is_allowed
    hosts = [h for h in hosts if not is_allowed(h)]   # drop ones Ash has just allowed
    return {"state": job["state"], "messages": msgs, "result": job["result"], "error": job["error"],
            "blocked_hosts": hosts}
