"""Start the app: a local server on 127.0.0.1 and Ash's browser on its page.
Only one copy runs: a second launch just opens the page of the running one."""
import json
import secrets
import socket
import sys
import threading
import urllib.request
import webbrowser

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
    from .evo.session import clean_profile, profile_dir
    from .privacy import purge_work_root
    purge_work_root()
    clean_profile(profile_dir())


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--selftest" in argv:
        from .selftest import selftest
        return selftest()
    running = find_running()
    if running:  # never purge here: the running copy may be mid-run
        webbrowser.open(running)
        return 0
    startup_cleanup()
    import uvicorn
    from . import app as appmod
    port, token = free_port(), secrets.token_urlsafe(24)
    appmod.configure(token)
    server = uvicorn.Server(uvicorn.Config(appmod.app, host=HOST, port=port, log_level="warning", access_log=False))
    appmod.on_quit(lambda: setattr(server, "should_exit", True))
    write_instance(port, token)
    threading.Timer(1.0, lambda: webbrowser.open(f"http://{HOST}:{port}/?t={token}")).start()
    try:
        server.run()
    finally:
        _instance_file().unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
