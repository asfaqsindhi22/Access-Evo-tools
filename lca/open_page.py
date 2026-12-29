"""Opens the app's page in Ash's default browser.

The page is http://127.0.0.1, and Windows can still send plain http links to Edge when the
default browser (e.g. Chrome) was only chosen for https. So on Windows we use the browser
chosen for https, read from the registry, and fall back to Python's webbrowser.
"""
import shlex
import subprocess
import sys
import webbrowser

ASSOC = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\{}\UserChoice"


def _reg(root, path, name=""):
    import winreg
    try:
        with winreg.OpenKey(root, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def browser_command(url: str, read=None) -> list[str] | None:
    """The command line of the browser chosen for https links, with the url in it, or None."""
    if read is None:
        import winreg
        read = lambda root, path, name="": _reg(getattr(winreg, root), path, name)
    for scheme in ("https", "http"):
        progid = read("HKEY_CURRENT_USER", ASSOC.format(scheme), "ProgId")
        if not progid:
            continue
        cmd = read("HKEY_CLASSES_ROOT", progid + r"\shell\open\command")
        if not cmd:
            continue
        parts = shlex.split(cmd, posix=False)
        exe = parts[0].strip('"')
        args = [p for p in parts[1:] if "%1" not in p and p != "--" and p.lower() != "--single-argument"]
        return [exe, *args, url]
    return None


def open_page(url: str) -> None:
    if sys.platform.startswith("win"):
        try:
            cmd = browser_command(url)
            if cmd:
                subprocess.Popen(cmd, close_fds=True)
                return
        except Exception:  # noqa: BLE001 - any registry/launch problem: use the plain way
            pass
    webbrowser.open(url)
