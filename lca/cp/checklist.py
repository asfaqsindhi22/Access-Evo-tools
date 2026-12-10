"""A client's checklist (their contacts), kept on this laptop only.

File names are a hash of the name, so the folder listing shows no client names.
"""
import hashlib
import json
from pathlib import Path

from lca import paths


def clients_dir() -> Path:
    return paths.app_data_dir() / "clients"


def _norm(name: str) -> str:
    return " ".join((name or "").lower().split())


def checklist_path(name: str) -> Path:
    return clients_dir() / (hashlib.sha256(_norm(name).encode("utf-8")).hexdigest()[:16] + ".json")


def load_checklist(name: str) -> dict:
    p = checklist_path(name)
    if not p.exists():
        return {"name": name, "contacts": []}
    return json.loads(p.read_text(encoding="utf-8"))


def save_checklist(name: str, data: dict) -> None:
    p = checklist_path(name)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def initials(name: str) -> str:
    words = (name or "").split()
    return "".join(w[0].upper() + "." for w in words) if words else "?"
