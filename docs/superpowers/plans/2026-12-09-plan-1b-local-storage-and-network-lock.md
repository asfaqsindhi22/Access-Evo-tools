# Plan 1b: Local storage and network lock

> **For agentic workers:** Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Ash stays signed in and runs are reused from a local archive. The app's browser can reach only allowed websites, and blocked ones can be allowed with one click.

**Spec:** `docs/2026-12-09-local-care-assistant-design.md` §9.

## Global Constraints

- Only host names may appear in messages, records and the probe output: no paths or query strings.
- Default allowed hosts:
  - `accessacloud.com` and every subdomain
  - `cloud6.mobizio.com`
  - `mobizio.com` and every subdomain
  - Microsoft sign-in: `login.microsoftonline.com`, `login.microsoft.com`, `login.live.com`, `aadcdn.msauth.net`, `aadcdn.msftauth.net`, `logincdn.msauth.net`
- Extra hosts are stored in `settings.json` under `extra_allowed_hosts` (a list).
- `127.0.0.1` and `localhost` are always allowed.

## Review Focus

1. **Ash allows a host while a run is waiting for sign-in.** It applies to the next run, and the page says so. Test: `test_allow_host_persists`.
2. **A blocked host appears many times.** It is listed once. Test: `test_blocked_listed_once`.
3. **The archive is reused for the same dates but not for different dates.** Test: `test_archive_reused_same_dates_only`.

### Task 1: Stop wiping the browser profile
- **Files:** `lca/evo/session.py`, `lca/__main__.py`, `tests/test_review_fixes.py`
- **Change:**
  - `open_session`, `close_session` and `startup_cleanup` no longer call `clean_profile`.
  - Delete `clean_profile` and `PROFILE_DATA`.
  - Replace the old profile-wipe tests with `test_profile_survives_close`: after `close_session`, the fake site's localStorage sign-in is still there when a new session opens.

### Task 2: Network lock and quiet Chrome
- **Files:** `lca/evo/netlock.py`, `lca/evo/session.py`, `lca/evo/probe.py`, `lca/settings.py`, `tests/test_netlock.py`
- **Produces:**
  - `netlock.allowed_hosts() -> set[str]`, made of the defaults plus the settings.
  - `netlock.is_allowed(host: str) -> bool`, which also matches subdomains of the suffix entries.
  - `netlock.install(ctx) -> None`. It routes `**/*`: if `is_allowed(urlparse(url).hostname)` is true the request continues, otherwise it is aborted and the host is added to `ctx._lca_blocked` (a set).
  - `blocked(ctx) -> list[str]`, sorted.
  - `CHROME_ARGS`, a list including:
    - `--disable-background-networking`, `--disable-component-update`, `--disable-breakpad`, `--disable-crash-reporter`
    - `--disable-sync`, `--no-pings`, `--disable-domain-reliability`
    - `--disable-features=Translate,OptimizationHints,MediaRouter,AutofillServerCommunication,SafeBrowsingEnhancedProtection`
    - `--safebrowsing-disable-auto-update`
  - `open_session` uses `CHROME_ARGS` and calls `install(ctx)`.
  - `probe` adds `blocked_hosts`.
- **Tests:**
  - `test_is_allowed_suffixes`: `"go.accessacloud.com"` is True, `"evilaccessacloud.com"` is False, `"127.0.0.1"` is True.
  - `test_blocked_listed_once`: a fake page loads `http://blocked.invalid/a.js` twice, and `blocked(ctx) == ["blocked.invalid"]`.
  - `test_chrome_args_present`.
  - `test_allowed_request_passes`: the fake site still signs in.

### Task 3: Keep downloads in an archive, and reuse them
- **Files:** `lca/archive.py`, `lca/tasks/visit_time_tracker.py`, `lca/app.py`, `lca/static/index.html`, `tests/test_archive.py`, `tests/test_app.py`
- **Produces:**
  - `archive.folder(task: str, start: date, end: date) -> Path`, giving `app_data_dir()/"archive"/task/f"{start:%Y-%m-%d}_{end:%Y-%m-%d}"`.
  - `archive.saved(task, start, end) -> tuple[Path, Path] | None`, which returns `(ems, notes)` if both exist.
  - `archive.store(task, start, end, ems: Path, notes: Path) -> tuple[Path, Path]`, which copies the files in.
  - The tracker gets a `fresh: bool = False` argument. If it is False and the files are saved, the run skips Access entirely and says "Using files saved on <dd/mm/yyyy HH:MM>". After a download, the files are stored in the archive. An uploaded EMS file replaces the saved one.
  - `/api/tracker` accepts a `fresh` form field.
  - The page has a "Download fresh from Access" checkbox, unticked by default.
- **Tests:**
  - `test_archive_reused_same_dates_only`
  - `test_fresh_forces_download`
  - `test_upload_replaces_saved_ems`

### Task 4: Allow button and blocked list on the page; uninstall
- **Files:** `lca/app.py`, `lca/jobs.py`, `lca/static/index.html`, `installer/LocalCareAssistant.iss`, `tests/test_app.py`, `tests/test_installer_files.py`
- **Produces:**
  - The job status gains `blocked_hosts: list[str]`, taken from the run (the tasks set `run.blocked_hosts` from `blocked(ctx)` before closing).
  - `POST /api/allow-host` (JSON `{host}`): it validates the host name (letters, digits, dots and hyphens; 1 to 253 characters), adds it to `extra_allowed_hosts`, and returns `{ok, message: "Allowed <host>. Run again to use it."}`.
  - The page lists the blocked hosts with an Allow button for each.
  - `[UninstallDelete]` adds `LocalCareAssistant\archive`.
- **Tests:**
  - `test_allow_host_persists`
  - `test_allow_host_rejects_bad_name`
  - `test_job_status_lists_blocked`
  - `test_uninstall_removes_archive`
