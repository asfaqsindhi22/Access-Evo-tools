"""Start the app: a local server on 127.0.0.1 and Ash's browser on its page."""
import socket
import sys
import threading
import webbrowser

HOST = "127.0.0.1"


def free_port() -> int:
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--selftest" in argv:
        from .selftest import selftest
        return selftest()
    import uvicorn
    from .app import app
    port = free_port()
    threading.Timer(1.0, lambda: webbrowser.open(f"http://{HOST}:{port}/")).start()
    uvicorn.run(app, host=HOST, port=port, log_level="warning", access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
