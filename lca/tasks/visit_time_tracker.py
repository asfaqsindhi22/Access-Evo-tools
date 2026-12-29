"""Visit Time Tracker: EMS export + Care Planning notes -> Ash's tracker workbook."""
import datetime as dt
from dataclasses import asdict
from pathlib import Path

from .. import archive, paths, settings
from ..evo.care_planning import CarePlanningError
from ..evo.ems import export_ems
from ..evo.netlock import blocked
from ..evo.session import close_session, open_session, prefetch_care_planning, pull_care_planning, wait_for_signin
from ..jobs import UserFacingError
from ..tracker.run import NoVisitsError, run_tracker, NotATrackerError, pick_previous

TASK = "visit-time-tracker"
PURPOSE = "Build the Visit Time Tracker from the EMS export and Care Planning notes"
OUT_FOLDER = "Visit Time Tracker"


def _dates(start: dt.date, end: dt.date) -> str:
    return f"{start:%d/%m/%Y}" if start == end else f"{start:%d/%m/%Y} to {end:%d/%m/%Y}"


DATA_KINDS = ("client names", "carer names", "visit times", "funder", "care notes")


def run(run, start: dt.date, end: dt.date, branch: str, ems_bytes: bytes | None = None,
        fresh: bool = False, prev_bytes: list[bytes] = ()) -> dict:
    st = settings.load_settings()
    work: Path = run.work_dir
    saved = None if fresh else archive.saved(TASK, start, end)
    ems_path = notes = None
    if ems_bytes:
        ems_path = work / archive.EMS_NAME
        ems_path.write_bytes(ems_bytes)
        run.progress("Using the EMS file you provided.")
        for kind in DATA_KINDS[:4]:
            run.note_read(kind)
        if saved:
            notes = saved[1]
            run.progress(f"Using Care Planning notes saved on {archive.saved_at(TASK, start, end)}.")
    elif saved:
        ems_path, notes = saved
        run.progress(f"Using files saved on {archive.saved_at(TASK, start, end)}. "
                     "Tick 'Download fresh from Access' to get the latest.")
        for kind in DATA_KINDS:
            run.note_read(kind)

    if ems_path is None or notes is None:
        run.progress("Opening Access in a separate window. Sign in there, then leave that window open: this app closes it when it's done. If nothing happens after you sign in, click \"I've signed in\".")
        ctx = open_session(headless=False, downloads_dir=work / "downloads")
        run.live_blocked = getattr(ctx, "_lca_blocked", None)
        try:
            wait_for_signin(ctx, timeout_s=st["signin_timeout_s"], confirmed=run.signed_in_event, progress=run.progress)
            run.progress("Signed in.")
            prefetch_care_planning(ctx)  # loads in its own tab while the EMS export runs
            if ems_path is None:
                run.progress("Downloading the EMS export (this takes a little while)...")
                ems_path = export_ems(ctx, start, end, branch, work)
                for kind in DATA_KINDS[:4]:
                    run.note_read(kind)
                run.progress("EMS export downloaded.")
            notes = work / archive.NOTES_NAME
            run.progress("Reading Care Planning notes...")
            for kind in DATA_KINDS:
                run.note_read(kind)  # noted before the pull: a failure part-way may already have read some
            try:
                n = pull_care_planning(ctx, start, end, notes)
            except CarePlanningError:
                raise UserFacingError("Care Planning did not return the visits. Please sign in to Care Planning "
                                      "in the browser window, then run again.") from None
            run.progress(f"Care Planning notes: {n} visits.")
        finally:
            run.blocked_hosts = blocked(ctx)
            close_session(ctx)
    if not saved or ems_bytes or fresh:
        ems_path, notes = archive.store(TASK, start, end, ems_path, notes)
        run.note_saved(f"EMS export and Care Planning notes kept in the local archive ({_dates(start, end)})")

    prev = st.get("last_tracker")
    last = Path(prev) if prev and Path(prev).exists() else None
    uploads = []
    for i, b in enumerate(prev_bytes or []):
        p = work / f"previous_report_{i + 1}.xlsx"
        p.write_bytes(b)
        uploads.append(p)
    try:
        prev_path, history = pick_previous(uploads, last)
    except NotATrackerError:
        raise UserFacingError("One of the attached previous reports isn't a Visit Time Tracker report, "
                              "so nothing was built. Attach only Visit_Time_Tracker_Report files.") from None
    if prev_path:
        run.progress("Carrying over Settings and Reason Guide from your last tracker."
                     if prev_path == last else "Carrying over Settings and Reason Guide from the newest attached report.")
    if uploads:
        run.progress(f"Adding the History from {len(uploads)} attached report(s), so Carer Progress and Client Watch cover those days too.")
    run.progress("Building the workbook...")
    try:
        r = run_tracker(ems_path, notes, paths.output_dir(OUT_FOLDER), prev_path, history)
    except NoVisitsError:
        raise UserFacingError(f"No visits found for {_dates(start, end)} on {branch}") from None
    settings.save_settings({"last_tracker": str(r.out_path)})
    run.note_saved(f"{r.out_path.name} in Documents\\Local Care Assistant\\{OUT_FOLDER}")
    if r.renamed_because_locked:
        run.progress("The usual file was open in Excel, so this one was saved with (2) in its name.")
    run.progress("Done.")
    out = asdict(r)
    out["out_path"] = str(r.out_path)
    out["file_name"] = r.out_path.name
    out["dates"] = _dates(start, end)
    out["rebuild"] = {"start": start.isoformat(), "end": end.isoformat(), "branch": branch}
    out["previous_reports_used"] = len(uploads)
    return out
