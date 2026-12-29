"""The local page. Reachable only from this laptop (127.0.0.1)."""
import datetime as dt
import os
from pathlib import Path

import hmac
import re

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, Body
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import jobs, paths, settings
from .cp import checklist as cl
from .cp.key_contacts import validate as validate_contacts
from .tracker import reasons as rs
from .tasks import key_contacts_task as kct, probe_task, visit_time_tracker as vtt

STATIC = Path(__file__).parent / "static"
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
# Refuse any Host other than this laptop: blocks DNS-rebinding pages in Ash's browser.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.state.token = None
_quit_callbacks = []


def configure(token):
    """Per-launch secret. The page gets it in its URL and sends it on every /api call,
    so other websites open in Ash's browser cannot start or read jobs."""
    app.state.token = token


def on_quit(cb) -> None:
    _quit_callbacks.clear()
    _quit_callbacks.append(cb)


@app.middleware("http")
async def require_token(request: Request, call_next):
    tok = app.state.token
    if tok and request.url.path.startswith("/api/"):
        sent = request.headers.get("x-lca-token", "")
        if not hmac.compare_digest(sent, tok):
            return JSONResponse({"detail": "Not allowed"}, status_code=403)
    return await call_next(request)


@app.get("/api/ping")
def ping():
    return {"app": "lca"}


@app.post("/api/quit")
def quit_app():
    for cb in list(_quit_callbacks):
        cb()
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "index.html").read_text(encoding="utf-8")


@app.get("/api/settings")
def get_settings():
    s = settings.load_settings()
    return {"branch": s["branch"], "people_planner_url": s["people_planner_url"]}


@app.put("/api/settings")
def put_settings(body: dict = Body(...)):
    if "people_planner_url" in body:
        raw = (body.get("people_planner_url") or "").strip()
        if raw:
            from .evo.session import _address_to_save
            clean = _address_to_save(raw)
            if clean is None:
                raise HTTPException(400, "That isn't an Access address. Copy it from the address bar while People Planner is open.")
            settings.save_settings({"people_planner_url": clean})
        else:
            settings.save_settings({"people_planner_url": None})
    return get_settings()


def _start(fn, task, purpose, **kw):
    try:
        return {"job_id": jobs.start(fn, task, purpose, **kw)}
    except jobs.JobBusy:
        raise HTTPException(409, "Another task is still running.")


@app.post("/api/tracker")
async def tracker(start: str = Form(...), end: str = Form(...), branch: str = Form(...),
                  ems: UploadFile | None = File(None), fresh: str = Form("false"),
                  prev: list[UploadFile] | None = File(None)):
    try:
        s, e = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    except ValueError:
        raise HTTPException(400, "Dates must be YYYY-MM-DD")
    if e < s:
        raise HTTPException(400, "The end date is before the start date.")
    data = await ems.read() if ems is not None and ems.filename else None
    prev_data = [await f.read() for f in (prev or []) if f is not None and f.filename]
    # vtt.run is looked up at call time so tests can stub it.
    started = _start(lambda run, **k: vtt.run(run=run, **k), vtt.TASK, vtt.PURPOSE,
                     start=s, end=e, branch=branch, ems_bytes=data or None,
                     fresh=fresh.lower() in ("1", "true", "on", "yes"), prev_bytes=prev_data)
    settings.save_settings({"branch": branch})
    return started


class TeachBody(BaseModel):
    id: str
    phrase: str
    reason: str
    valid: str = ""


def _known_reasons() -> list[str]:
    return [g[0] for g in rs.bt.DEFAULT_GUIDE] + [rs.APPOINTMENT, rs.NONE] + [x["reason"] for x in rs.load_lessons()]


@app.get("/api/reasons")
def get_reasons():
    return {"lessons": rs.load_lessons()}


@app.post("/api/reasons")
def teach_reason(body: TeachBody):
    item = rs.review_item(body.id)
    if item is None:
        raise HTTPException(404, "That list is from an earlier run. Run the tracker again, then correct it.")
    same = {k.lower(): k for k in _known_reasons()}
    name = " ".join(body.reason.split())
    try:
        rs.add_lesson(body.phrase, same.get(name.lower(), name), wrong=item["reason"], valid=body.valid, names=item["names"])
    except ValueError as e:   # written by our own code, holds no data
        raise HTTPException(400, str(e))
    return get_reasons()


@app.delete("/api/reasons/{lesson_id}")
def forget_reason(lesson_id: str):
    rs.remove_lesson(lesson_id)
    return get_reasons()


class KeyContactsBody(BaseModel):
    client: str
    contacts: list[dict]
    case_url: str | None = ""


def _clean_checklist(body: KeyContactsBody) -> list[dict]:
    """Validates the contacts; 400 with row-numbered problems (never names) if any are wrong."""
    if not body.client.strip():
        raise HTTPException(400, "Type the client's name.")
    try:
        contacts = kct.to_contacts(body.contacts)
        problems = validate_contacts(contacts)
    except (TypeError, AttributeError):
        raise HTTPException(400, "The contacts list is not in the right shape.")
    if problems:
        raise HTTPException(400, "; ".join(problems))
    return [{"section": c.section, "name": c.name.strip(), "type": c.type.strip(), "details": c.details or "",
             "emergency": bool(c.emergency)} for c in contacts]


@app.get("/api/checklist")
def get_checklist(client: str):
    return cl.load_checklist(client)


@app.put("/api/checklist")
def put_checklist(body: KeyContactsBody):
    contacts = _clean_checklist(body)
    data = {"name": body.client.strip(), "contacts": contacts}
    cl.save_checklist(body.client, data)
    return data


@app.post("/api/key-contacts")
def key_contacts(body: KeyContactsBody):
    contacts = _clean_checklist(body)
    cl.save_checklist(body.client, {"name": body.client.strip(), "contacts": contacts})
    return _start(lambda run, **k: kct.run(run=run, **k), kct.TASK, kct.PURPOSE,
                  client=body.client.strip(), case_url=(body.case_url or "").strip(), contacts=contacts)


@app.post("/api/probe")
def run_probe():
    return _start(lambda run: probe_task.run(run=run), probe_task.TASK, probe_task.PURPOSE)


HOST_RE = re.compile(r"^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$")


class AllowHost(BaseModel):
    host: str


@app.post("/api/allow-host")
def allow_host(body: AllowHost):
    host = body.host.strip().lower().rstrip(".")
    if not HOST_RE.match(host):
        raise HTTPException(400, "That is not a website name.")
    s = settings.load_settings()
    extra = list(s.get("extra_allowed_hosts") or [])
    if host not in extra:
        extra.append(host)
    settings.save_settings({"extra_allowed_hosts": extra})
    return {"ok": True, "message": f"Allowed {host}. If the Access window shows an error, click Try again there."}


@app.post("/api/jobs/{job_id}/signed-in")
def signed_in(job_id: str):
    if not jobs.confirm_signin(job_id):
        raise HTTPException(404, "That task is no longer running.")
    return {"ok": True}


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
