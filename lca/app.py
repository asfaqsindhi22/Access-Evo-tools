"""The local page. Reachable only from this laptop (127.0.0.1)."""
import datetime as dt
import os
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse

from . import jobs, paths, settings
from .tasks import probe_task, visit_time_tracker as vtt

STATIC = Path(__file__).parent / "static"
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "index.html").read_text(encoding="utf-8")


@app.get("/api/settings")
def get_settings():
    s = settings.load_settings()
    return {"branch": s["branch"]}


def _start(fn, task, purpose, **kw):
    try:
        return {"job_id": jobs.start(fn, task, purpose, **kw)}
    except jobs.JobBusy:
        raise HTTPException(409, "Another task is still running.")


@app.post("/api/tracker")
async def tracker(start: str = Form(...), end: str = Form(...), branch: str = Form(...),
                  ems: UploadFile | None = File(None)):
    try:
        s, e = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    except ValueError:
        raise HTTPException(400, "Dates must be YYYY-MM-DD")
    if e < s:
        raise HTTPException(400, "The end date is before the start date.")
    data = await ems.read() if ems is not None and ems.filename else None
    settings.save_settings({"branch": branch})
    # vtt.run is looked up at call time so tests can stub it.
    return _start(lambda run, **k: vtt.run(run=run, **k), vtt.TASK, vtt.PURPOSE,
                  start=s, end=e, branch=branch, ems_bytes=data or None)


@app.post("/api/probe")
def run_probe():
    return _start(lambda run: probe_task.run(run=run), probe_task.TASK, probe_task.PURPOSE)


@app.get("/api/jobs/{job_id}")
def job(job_id: str):
    s = jobs.status(job_id)
    if s is None:
        raise HTTPException(404, "No such job")
    return s


@app.post("/api/open-output")
def open_output():
    d = paths.output_dir(vtt.OUT_FOLDER)
    if hasattr(os, "startfile"):
        os.startfile(d)  # Windows Explorer
    return {"ok": True}
