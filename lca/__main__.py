"""Start the app: a local server on 127.0.0.1 and Ash's browser on its page.
Only one copy runs: a second launch just opens the page of the running one."""
import json
import logging
import logging.handlers
import os
import secrets
import socket
import sys
import threading
import urllib.request
from .open_page import open_page

HOST = "127.0.0.1"


def free_port() -> int:
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


def _instance_file():
    from . import paths
    return paths.app_data_dir() / "instance.json"


def write_instance(port: int, token: str) -> None:
    _instance_file().write_text(json.dumps({"port": port, "token": token}), encoding="utf-8")


def find_running() -> str | None:
    """URL of an already-running copy, or None."""
    try:
        info = json.loads(_instance_file().read_text(encoding="utf-8"))
        port, token = int(info["port"]), str(info["token"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never through a proxy
    req = urllib.request.Request(f"http://{HOST}:{port}/api/ping", headers={"X-LCA-Token": token})
    try:
        with opener.open(req, timeout=1.5) as r:
            if json.loads(r.read()).get("app") == "lca":
                return f"http://{HOST}:{port}/?t={token}"
    except (OSError, ValueError):
        pass
    return None


def startup_cleanup() -> None:
    """Remove anything a crash or power cut left behind."""
    from .privacy import purge_work_root
    purge_work_root()


def setup_logging():
    """pythonw.exe (the desktop shortcut) gives no console: sys.stdout/stderr are None,
    which crashes anything that prints. Point them at nothing and keep a small local
    log of startup warnings and errors (no client data is logged)."""
    from . import paths
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    d = paths.app_data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(d / "app.log", maxBytes=512_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.WARNING)
    return d / "app.log"


def show_error(text: str) -> None:
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Local Care Assistant", 0x10)


def main(argv=None) -> int:
    log_file = setup_logging()
    try:
        return _main(argv)
    except Exception:
        logging.getLogger("lca").exception("Local Care Assistant could not start")
        show_error(f"Local Care Assistant could not start.\n\nDetails were saved in:\n{log_file}")
        return 1


def _main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--selftest" in argv:
        from .selftest import selftest
        return selftest()
    running = find_running()
    if running:  # never purge here: the running copy may be mid-run
        open_page(running)
        return 0
    startup_cleanup()
    import uvicorn
    from . import app as appmod
    port, token = free_port(), secrets.token_urlsafe(24)
    appmod.configure(token)
    server = uvicorn.Server(uvicorn.Config(appmod.app, host=HOST, port=port, log_level="warning",
                                           access_log=False, log_config=None))
    appmod.on_quit(lambda: setattr(server, "should_exit", True))
    write_instance(port, token)
    threading.Timer(1.0, lambda: open_page(f"http://{HOST}:{port}/?t={token}")).start()
    try:
        server.run()
    finally:
        _instance_file().unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
