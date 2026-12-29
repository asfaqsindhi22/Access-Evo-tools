"""Keeps the app's browser off the internet except for Access (design §9).

Every request goes through a route: allowed hosts continue, anything else is
aborted and its HOST NAME (never the path or query) is remembered so the page
can offer an Allow button."""
from urllib.parse import urlparse

from .. import settings

DEFAULT_SUFFIXES = {
    "accessacloud.com", "mobizio.com",  # Access Evo, Care Planning
    # Access Evo's own pages load from here (blocked on Ash's laptop 29/12/2026); same DNS account as accessacloud.com
    "access-evo.com",
    "peopleplanner.biz",                # People Planner's own site (probe 10/12/2026)
}
DEFAULT_EXACT = {
    "cloud6.mobizio.com", "127.0.0.1", "localhost",
    # Microsoft sign-in, in case Access uses it
    "login.microsoftonline.com", "login.microsoft.com", "login.live.com",
    "aadcdn.msauth.net", "aadcdn.msftauth.net", "logincdn.msauth.net",
}

# Chrome's own background services off: nothing phones home.
CHROME_ARGS = [
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-breakpad",
    "--disable-crash-reporter",
    "--disable-sync",
    "--no-pings",
    "--disable-domain-reliability",
    "--safebrowsing-disable-auto-update",
    "--disable-features=Translate,OptimizationHints,MediaRouter,AutofillServerCommunication,"
    "SafeBrowsingEnhancedProtection",
]


def allowed_hosts() -> set[str]:
    extra = settings.load_settings().get("extra_allowed_hosts") or []
    return DEFAULT_EXACT | DEFAULT_SUFFIXES | {str(h).lower() for h in extra}


def is_allowed(host: str | None, allowed: set[str] | None = None) -> bool:
    if not host:
        return False
    host = host.lower().rstrip(".")
    allowed = allowed_hosts() if allowed is None else allowed
    if host in allowed:
        return True
    return any(host.endswith("." + s) for s in DEFAULT_SUFFIXES | (allowed - DEFAULT_EXACT))


def install(ctx) -> None:
    allowed = [allowed_hosts()]
    ctx._lca_blocked = set()

    def handler(route):
        url = route.request.url
        scheme = url.split(":", 1)[0]
        if scheme in ("data", "blob", "about", "chrome", "chrome-extension", "devtools"):
            return route.continue_()
        host = urlparse(url).hostname
        if is_allowed(host, allowed[0]):
            return route.continue_()
        allowed[0] = allowed_hosts()   # Ash may have just clicked Allow: re-read before refusing
        if is_allowed(host, allowed[0]):
            ctx._lca_blocked.discard((host or "").lower())
            return route.continue_()
        ctx._lca_blocked.add((host or "unknown").lower())
        return route.abort("blockedbyclient")

    ctx.route("**/*", handler)


def blocked(ctx) -> list[str]:
    return sorted(getattr(ctx, "_lca_blocked", set()))
