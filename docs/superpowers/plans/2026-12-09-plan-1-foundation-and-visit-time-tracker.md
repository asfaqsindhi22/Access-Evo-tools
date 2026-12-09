# Plan 1: Foundation + Visit Time Tracker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a one-click Windows installer for a local app. Ash signs in to Access Evo, picks a date, and gets the Visit Time Tracker workbook, with no client data leaving the laptop.

**Architecture:**
- A Python package `lca` runs a small FastAPI server, reachable only from the laptop (127.0.0.1), and opens a page in Ash's default browser.
- Playwright drives a separate, visible Chromium window with its own saved profile. Ash signs in himself. The app downloads the EMS Analysis export and pulls the Care Planning visits through the app's REST API.
- The existing `build_tracker.py` is copied in unchanged and builds the workbook.
- Every run happens inside a `TaskRun`. It empties a private work folder at the start and end, and writes an end-of-run record that contains no values.
- An Inno Setup installer, built on a GitHub Actions Windows runner, bundles a standalone Python, all dependencies and Chromium.

**Tech Stack:** Python 3.12 (python-build-standalone), FastAPI + uvicorn, Playwright (Chromium), openpyxl, pytest, Inno Setup 6, GitHub Actions `windows-latest`.

**Spec:** `docs/2026-12-09-local-care-assistant-design.md` (read it first). The rules for each task come from Ash's existing skills: `visit-time-tracker`, `access-evo-navigation` and `care-screen-privacy`. Their relevant values are copied into this plan, so the executor does not need the skills.

**Later plans (not in this one):**
- Plan 2: carer direction and reconciliation.
- Plan 3: local model runtime, hardware detection and model choice, answer library, rule checker. Ollama is added to the installer here.
- Plan 4: care plan, risk assessments, MDT summary and change forms.
- Plan 5: the "Ask Claude" screen.

## Global Constraints

- Runs on Windows 10 and 11, 64-bit. No admin rights are needed after install. The installer must work on a PC with 8 GB of RAM.
- The server binds to `127.0.0.1` only. Nothing in the app makes a network call except Playwright's browser to Access hosts (`go.accessacloud.com`, `*.accessacloud.com`, `cloud6.mobizio.com`). There are no analytics and no update checks.
- **Passwords:**
  - Never typed, stored or logged by the app. Ash signs in himself in the Chromium window.
  - Never hard-coded, in this plan or in later plans. This includes the change-form password.
- **Identifiers:** client and carer names, addresses, NHS numbers, phone numbers, dates of birth and note text never appear in:
  - logs;
  - run records;
  - the browser page's progress log;
  - exceptions shown to Ash.
  Only counts, file names, form names and dates may appear.
- **Work folder:** `%LOCALAPPDATA%\LocalCareAssistant\work\<task>-<YYYYmmdd-HHMMSS>\`.
  - The whole `work\` folder is emptied at the start of every run.
  - The run's own folder is deleted at the end, even if the run fails.
- **Outputs:** go to `%USERPROFILE%\Documents\Local Care Assistant\Visit Time Tracker\`. The environment variables `LCA_DATA_DIR` and `LCA_OUTPUT_DIR` override the data and output locations (used in tests).
- **Tracker file name:**
  - Single day: `Visit_Time_Tracker_Report_for_<dd-mm-yyyy>.xlsx`.
  - Range: `Visit_Time_Tracker_Report_for_<start>_to_<end>.xlsx`.
  - The dates are the call dates from the EMS title row, never today's date, and the name has no "Lite" in it.
- `lca/tracker/vendor/build_tracker.py` is a byte-for-byte copy of the Toolkit artifact's file (sha256 `73fc14e641f322ba791ac189d3821a1f7e7ac5e9f3d43f0beb459f59ec9ec72b`). Any behaviour change goes in the adapter, never in this file.
- **Tracker rules to keep:**
  - Branch default is "all except Preston".
  - Care Planning rows with `isDeleted` true are dropped.
  - Care Planning rows on Preston Branch are dropped unless Ash asks for them.
  - Care Planning timestamps are kept as UTC strings, exactly as the API returns them.
- The last-minute cover list is never filled in by default. It only carries over from Ash's previous tracker.
- Test fixtures use made-up people only (for example "Test, Alpha" and "Carer, Bravo"). No real data goes in the repo.

## Review Focus

1. **Session expires, or Ash doesn't sign in within 10 minutes.** The run stops, the work folder is emptied, and the page says "Sign-in needed: please sign in to Access in the browser window, then run again". It never shows a stack trace. Test: `test_signin_timeout_cleans_up` (Task 5).
2. **The EMS export for the chosen dates has no visits** (a quiet day, or the wrong branch). Ash gets "No visits found for <dates> on <branch>" and no workbook is written. Test: `test_empty_ems_reports_no_visits` (Task 3).
3. **The output file is already open in Excel**, so Windows locks it. The workbook is saved as `..._(2).xlsx` and the page says so. Test: `test_output_locked_uses_suffix` (Task 3).
4. **Names with apostrophes, accents or commas** (for example "O'Brien, Zoë") survive the Care Planning CSV round trip and match the EMS rows. Test: `test_cp_csv_unicode_roundtrip` (Task 4).
5. **The run crashes halfway.** The work folder is still empty afterwards, and the run record says "failed" plus the error type, without the message text, because that can hold data. Test: `test_taskrun_failure_still_purges` (Task 2).

---

### Task 1: Project skeleton, paths and settings

**Files:**
- Create: `pyproject.toml`, `lca/__init__.py`, `lca/paths.py`, `lca/settings.py`, `tests/conftest.py`, `tests/test_paths_settings.py`, `.gitignore`

**Interfaces:**
- Produces:
  - `paths.app_data_dir() -> Path`
  - `paths.work_root() -> Path`, which is `app_data_dir()/"work"`
  - `paths.output_dir(task: str) -> Path`. It creates the folder if it's missing.
  - `settings.load_settings() -> dict`
  - `settings.save_settings(d: dict) -> None`
  - `settings.DEFAULTS = {"branch": "All except Preston", "last_tracker": None, "signin_timeout_s": 600}`
  - The settings file is `app_data_dir()/"settings.json"`. It holds paths and choices only, never data.
- `tests/conftest.py` provides an autouse fixture that points `LCA_DATA_DIR` and `LCA_OUTPUT_DIR` at `tmp_path`.

- [ ] **Step 1: Set up the repo.** Run `git init`. Write a `pyproject.toml` with `requires-python = ">=3.12"`, the dependencies `fastapi`, `uvicorn`, `playwright`, `openpyxl` and `python-multipart`, and the dev dependencies `pytest` and `httpx`. Add a `.gitignore` covering `__pycache__/`, `dist/`, `build/` and `*.xlsx` (outside `tests/fixtures`).
- [ ] **Step 2: Write the failing tests.**
  - `test_defaults_when_no_file`: `load_settings() == DEFAULTS`.
  - `test_save_then_load_roundtrip`: save `{"branch": "Coventry"}`, then load. Expect `branch == "Coventry"`, with the other keys still at their defaults.
  - `test_output_dir_created`: `output_dir("Visit Time Tracker").is_dir()`, and its parent is `LCA_OUTPUT_DIR`.
  - `test_corrupt_settings_falls_back`: write `"{not json"`, then `load_settings() == DEFAULTS`.
- [ ] **Step 3: Run** `pytest tests/test_paths_settings.py -v`. Expect a FAIL with an import error.
- [ ] **Step 4: Implement `paths.py` and `settings.py`.** With no environment overrides, `app_data_dir` uses `os.environ["LOCALAPPDATA"]/LocalCareAssistant`. The output root is `Path.home()/"Documents"/"Local Care Assistant"`.
- [ ] **Step 5: Run the tests.** Expect a PASS.
- [ ] **Step 6: Commit** with the message `feat: project skeleton, paths and settings`.

### Task 2: Privacy housekeeping (`TaskRun`)

**Files:**
- Create: `lca/privacy.py`, `tests/test_privacy.py`

**Interfaces:**
- Consumes: `paths.work_root()` and `paths.app_data_dir()`.
- Produces:
  - `purge_work_root() -> int`. It deletes everything under `work_root()` and returns how many top-level entries it removed.
  - `class TaskRun`, a context manager: `TaskRun(task: str, purpose: str)`.
    - On enter: it calls `purge_work_root()` and creates `self.work_dir`.
    - `note_read(kind: str)` records a type of data read. Kinds come from the fixed set `{"client names", "carer names", "visit times", "care notes", "funder"}`. Anything else raises `ValueError`.
    - `note_saved(desc: str)` records what was saved, for example `"Visit_Time_Tracker_Report_for_08-12-2026.xlsx in Documents"`.
    - `progress(msg: str)` appends to `self.messages`, the list the web page shows.
    - On exit: it deletes `work_dir`, checks that `work_root()` is empty, and writes `app_data_dir()/"run-records"/<task>-<ts>.json` with these keys: `task`, `purpose`, `started`, `finished`, `outcome` (`"ok"` or `"failed"`), `error_type`, `data_types_read`, `saved`, `work_folder_empty` (bool) and `page_text_read_from_client_screens` (bool, set by the caller).
    - It does not swallow the exception.

- [ ] **Step 1: Write the failing tests.**
  - `test_enter_purges_leftovers`: create `work_root()/"old-run"/"x.csv"`, enter, and expect `"old-run"` to be gone.
  - `test_exit_deletes_and_records_ok`: write a file into `work_dir`, exit, and expect `work_root()` to be empty. The record has `outcome == "ok"` and `work_folder_empty is True`.
  - `test_taskrun_failure_still_purges`: raise `RuntimeError("Test, Alpha missing")` inside the block. The `RuntimeError` propagates, the work root is empty, the record has `outcome == "failed"` and `error_type == "RuntimeError"`, and the record's text does not contain `"Alpha"`.
  - `test_note_read_rejects_unknown_kind`: `note_read("whatever")` raises `ValueError`.
- [ ] **Step 2: Run** `pytest tests/test_privacy.py -v`. Expect a FAIL.
- [ ] **Step 3: Implement `lca/privacy.py`.** Use `shutil.rmtree(..., ignore_errors=False)` with one retry after 1 second, because Windows antivirus can briefly lock files.
- [ ] **Step 4: Run the tests.** Expect a PASS.
- [ ] **Step 5: Commit** with the message `feat: TaskRun privacy housekeeping`.

### Task 3: Tracker adapter around the copied `build_tracker.py`

**Files:**
- Create:
  - `lca/tracker/__init__.py`
  - `lca/tracker/vendor/__init__.py`
  - `lca/tracker/vendor/build_tracker.py` (a verbatim copy; see Global Constraints for the source and hash)
  - `lca/tracker/run.py`
  - `tests/fixtures/make_fixtures.py`
  - `tests/test_tracker.py`

**Interfaces:**
- Consumes: `vendor.build_tracker.build(ems_path, cp_path, out_path, prev_path=None)`. It returns `dict(visits, counted, cp, matched, check)`. `vendor.build_tracker.process(visits, cp, st, guide)` returns visits, each with `status`, `counted`, `long_call` and `reason`.
- Produces:
  - `report_filename(ems_title: str) -> str`. It parses the first one or two `dd/mm/yyyy` dates in the title and raises `ValueError("No date in EMS title")` if there are none.
  - `@dataclass TrackerResult`:
    - `out_path: Path`
    - `calls_checked: int` (counted)
    - `below_minimum: int`
    - `missing_logs: int` (statuses `No book-off`, `No book-on` and `No electronic log`)
    - `long_calls: int`
    - `no_reason: int` (below minimum, with reason `"No reason found in notes"` or `"No care notes written"`)
    - `reasons: dict[str, int]` (below-minimum count per reason)
    - `cp_matched: int`
    - `renamed_because_locked: bool`
  - `class NoVisitsError(Exception)`.
  - `run_tracker(ems_path: Path, cp_csv: Path | None, out_dir: Path, prev_tracker: Path | None) -> TrackerResult`.
- **Approach:** during `build()`, temporarily wrap `vendor.build_tracker.process` with a function that calls the original and keeps the list it returns. Compute the counts from that list. This way the counts come from exactly the run that wrote the workbook, without editing the copied file.
- **Locked output:**
  1. Before building, try `open(out, "a")`.
  2. If that raises `PermissionError`, try `stem_(2).xlsx`, then `_(3)` and so on.
  3. Set `renamed_because_locked=True`.

- [ ] **Step 1: Copy the file in and check the hash.**
  1. Copy `build_tracker.py` from the "Visit Time Tracker Toolkit" artifact, using `read_file` with path `build_tracker.py`.
  2. Run `sha256sum lca/tracker/vendor/build_tracker.py`. Expect `73fc14e6…9ec72b`.
  3. Add the test `test_vendor_hash_unchanged`, which asserts that sha256.
- [ ] **Step 2: Write the fixture builder.** `tests/fixtures/make_fixtures.py` provides:
  - **`make_ems(path, title, rows)`.** It writes the EMS layout that `read_ems` expects. Row 1 col A is the title. Data rows have 22 columns:
    - col A (index 0): service user
    - B (1): funder
    - D (3): date as `dd/mm/yyyy`
    - E (4): planned start `HH:MM`
    - F (5): planned end
    - G (6): planned hours
    - N (13): carer
    - O (14): book-on time
    - R (17): book-off time
    - U (20): EM duration in hours
  - **`make_cp_csv(path, rows)`.** Its columns are `Visit ID, Branch, Planned Start, Planned End, Service User, Carer, Status, Check In, Check Out, Note`, with ISO timestamps ending in `Z`.
  - **A standard fixture day, 08/12/2026, with made-up people.** It has four calls:
    1. A full 30-minute visit (EM 0.5 h).
    2. A 30-minute call where the carer stayed 12 minutes. Its CP note is "Client asked me to leave early."
    3. A 30-minute call where the carer stayed 12 minutes, with an empty note.
    4. A 30-minute call where the carer stayed 50 minutes (a long call).
- [ ] **Step 3: Write the failing tests.**
  - `test_report_filename_single_day`: a title containing `08/12/2026` gives `Visit_Time_Tracker_Report_for_08-12-2026.xlsx`.
  - `test_report_filename_range`: `01/11/2026 to 07/11/2026` gives `..._for_01-11-2026_to_07-11-2026.xlsx`.
  - `test_run_tracker_counts`: on the standard day, expect:
    - `calls_checked == 4`
    - `below_minimum == 2`
    - `long_calls == 1`
    - `no_reason == 1`
    - `out_path.exists()`
    - the workbook has the sheets `"Carers to Call"`, `"Dashboard"` and `"Settings"`.
  - `test_counts_match_raw_export`: independently count the fixture rows where EM minutes are below 20 (the 30-minute minimum). The result equals `below_minimum`.
  - `test_previous_tracker_carries_settings`: build once, set the Settings cell `B5` to empty in the output, then build again with `prev_tracker=` that file. The run succeeds, which shows `read_previous` was used.
  - `test_empty_ems_reports_no_visits`: an EMS file with a title and no data rows raises `NoVisitsError`, and `out_dir` stays empty.
  - `test_output_locked_uses_suffix`: monkeypatch `builtins.open` to raise `PermissionError` for the first target name only. The result's name ends in `_(2).xlsx` and `renamed_because_locked` is True.
- [ ] **Step 4: Run** `pytest tests/test_tracker.py -v`. Expect a FAIL (all except the hash test).
- [ ] **Step 5: Implement `lca/tracker/run.py`** to the interfaces above.
- [ ] **Step 6: Run the tests.** Expect a PASS. If `test_run_tracker_counts` disagrees, adjust the fixture so it matches the copied program's own rules (minimum 20 for a 30-minute call; a long call is 15 or more minutes over). Never edit the copied file.
- [ ] **Step 7: Commit** with the message `feat: tracker adapter around vendored build_tracker`.

### Task 4: Care Planning visits to CSV

**Files:**
- Create: `lca/evo/__init__.py`, `lca/evo/care_planning.py`, `tests/test_care_planning.py`

**Interfaces:**
- Produces:
  - `visits_query_url(start: date, end: date, offset: int) -> str`. It returns `/rest/v3/visits/_lite?start={offset}&limit=500&column=startDateTime&direction=0&mql=startDateTime>={start}T00:00:00.000Z,startDateTime<{end+1 day}T00:00:00.000Z`.
  - `FETCH_JS: str`. This is the JavaScript run in the `cloud6.mobizio.com` page. It takes `url`, calls `fetch(url, {headers: {Authorization: 'Bearer ' + localStorage.getItem('key'), 'X-Client-Type': 'UI'}})` and returns the JSON. It must use `getItem('key')`, never `localStorage.key`.
  - `rows_to_csv(results: list[dict], path: Path, include_preston: bool = False) -> int`. It writes the CSV with columns `Visit ID, Branch, Planned Start, Planned End, Service User, Carer, Status, Check In, Check Out, Note`, encoded `utf-8-sig`. It drops rows where `isDeleted` is true and Preston Branch rows unless `include_preston` is set, keeps timestamps unchanged, and returns the number of rows written.
  - `fetch_all(page, start, end) -> list[dict]`. It loops pages of 500 using `page.evaluate(FETCH_JS, url)` and the response's `results` array, and stops when fewer than 500 come back.
- **Field mapping:** the exact names of the JSON fields that feed `Branch`, `Service User`, `Carer`, `Status`, `Check In`, `Check Out` and `Note` are not in the skill notes. Put them in one dict, `FIELD_MAP`, at the top of the file. The probe in Task 5 confirms them on Ash's laptop.

- [ ] **Step 1: Write the failing tests.**
  - `test_query_url_end_is_exclusive_next_day`: the range 08/12 to 08/12 gives `<2026-12-09T00:00:00.000Z`.
  - `test_drops_deleted_and_preston`: with 3 rows (one deleted, one `"Preston Branch"`, one kept), the function returns 1.
  - `test_cp_csv_unicode_roundtrip`: the service user `"O'Brien, Zoë"` and the note `"Left early – client asked"` come back exactly after writing and then reading with `vendor.build_tracker.read_cp`.
  - `test_fetch_all_pages`: a fake `page.evaluate` returns 500, then 500, then 3 results. Expect 1003 rows and 3 calls, with offsets 0, 500 and 1000.
- [ ] **Step 2: Run** `pytest tests/test_care_planning.py -v`. Expect a FAIL.
- [ ] **Step 3: Implement `lca/evo/care_planning.py`.**
- [ ] **Step 4: Run the tests.** Expect a PASS.
- [ ] **Step 5: Commit** with the message `feat: care planning visits pull and CSV`.

### Task 5: Evo navigator (sign-in, EMS export, probe)

**Files:**
- Create:
  - `lca/evo/session.py`
  - `lca/evo/ems.py`
  - `lca/evo/selectors.py`
  - `lca/evo/probe.py`
  - `tests/test_navigator.py`
  - `tests/fake_evo/` (static HTML pages that copy the structure described below)

**Interfaces:**
- Consumes: `TaskRun` (Task 2) and `care_planning.fetch_all` (Task 4).
- Produces:
  - `class SignInTimeout(Exception)`.
  - `open_session(headless: bool = False) -> BrowserContext`. It is a Playwright persistent context at `app_data_dir()/"browser-profile"`, with downloads accepted.
  - `wait_for_signin(ctx, timeout_s: int) -> None`. It opens `selectors.START_URL` and polls every 2 seconds until `selectors.is_signed_in(page)` is true. Otherwise it raises `SignInTimeout`. It never fills password fields.
  - `export_ems(ctx, start: date, end: date, branch: str, dest: Path) -> Path`.
  - `pull_care_planning(ctx, start, end, dest_csv: Path) -> int`.
  - `probe(ctx) -> dict`. It returns only structure: frame URLs with the query string removed, form control `name`/`id`/`type`, select option counts, and whether the Care Planning REST call returned 200. It never returns text values.
- **`selectors.py`** holds every URL, menu path and control name in one place, so fixes after Ash's test runs touch only this file. From the skill notes:
  - The start URL is `https://go.accessacloud.com`.
  - People Planner is in the app launcher, under Products > People Planner, and opens a new tab.
  - The EMS path is Monitoring > Visit (hover) > EMS > Analysis.
  - The form is in an iframe whose `src` contains `DutyEMSAnalysisExport`.
  - Controls: Type = `Detail`, Branch, Area = `All`, By = `Customer`, then Start and End dates. **Each control posts back, so wait 3 seconds after setting each one.**
  - The export is the `btnExport` image button, which produces an xlsx. Use `page.expect_download()`.
  - Care Planning runs on `cloud6.mobizio.com`, in the tab where `fetch_all` runs.
- **`fake_evo/`** contains a sign-in page, a landing page with a launcher link, and an EMS iframe page. The EMS form uses the same control names, posts back on change, and has an export button that downloads `tests/fixtures/ems_sample.xlsx`. It is served with `http.server` on localhost for the tests. `selectors.py` reads the env var `LCA_EVO_BASE` so tests can point it at the fake.

- [ ] **Step 1: Write the failing tests.** They use headless Chromium against `fake_evo`.
  - `test_signin_waits_until_signed_in`: the test "signs in" by clicking the fake sign-in button 3 seconds after start. `wait_for_signin` returns.
  - `test_signin_timeout_cleans_up`: there is no sign-in and the timeout is 3 seconds. `SignInTimeout` is raised inside a `TaskRun`, the work root is empty afterwards, and the record has `error_type == "SignInTimeout"`.
  - `test_export_ems_downloads_xlsx`: the returned path exists, is inside `dest`, and opens with openpyxl.
  - `test_export_sets_controls_in_order`: the fake page records the order of postbacks. It equals `["Type", "Branch", "Area", "By", "Start", "End"]`.
  - `test_probe_returns_no_values`: the fake page's fields contain `"Test, Alpha"`. Expect `"Alpha" not in json.dumps(probe(ctx))`.
- [ ] **Step 2: Run** `pytest tests/test_navigator.py -v`. Expect a FAIL.
- [ ] **Step 3: Implement** `session.py`, `ems.py`, `probe.py` and `selectors.py`.
- [ ] **Step 4: Run the tests.** Expect a PASS.
- [ ] **Step 5: Commit** with the message `feat: Evo navigator with sign-in wait, EMS export and probe`.

### Task 6: Local web app and the tracker job

**Files:**
- Create:
  - `lca/app.py`
  - `lca/jobs.py`
  - `lca/tasks/visit_time_tracker.py`
  - `lca/static/index.html`
  - `lca/__main__.py`
  - `tests/test_app.py`

**Interfaces:**
- Consumes: Tasks 1 to 5.
- Produces:
  - **`jobs.start(fn, **kwargs) -> str`.** It runs `fn` in a background thread and returns a job id. Only one job runs at a time; a second call raises `JobBusy`.
  - **`jobs.status(job_id) -> dict`** returns `{state: "running"|"done"|"failed", messages: list[str], result: dict|None, error: str|None}`.
    - `error` is a fixed friendly sentence chosen by exception type, for example `SignInTimeout` maps to the Review Focus wording.
    - Any other exception becomes "Something went wrong (<ErrorType>). The work folder has been emptied."
  - **`tasks.visit_time_tracker.run(start: date, end: date, branch: str, ems_file: Path | None, run: TaskRun) -> dict`.** It does the following:
    1. If no EMS file was given: open a session, wait for sign-in, and export the EMS.
    2. Pull Care Planning.
    3. Call `run_tracker`, with the previous tracker taken from `settings["last_tracker"]` if that file still exists.
    4. Save `last_tracker`.
    5. Return the `TrackerResult` fields as a dict.
  - **`app.py`** has these FastAPI routes:
    - `GET /` serves `index.html`.
    - `POST /api/tracker` takes `start`, `end`, `branch` and an optional uploaded `ems`, and returns `{job_id}`.
    - `GET /api/jobs/{id}`.
    - `POST /api/open-output` opens the output folder in Explorer with `os.startfile`.
    - `POST /api/probe` runs a job that opens a session, waits for sign-in and returns `probe(ctx)`. It is shown on the page as a "Check connection" link, with a Copy button for the JSON.
  - **`python -m lca`** picks a free port, starts uvicorn on `127.0.0.1`, and opens `http://127.0.0.1:<port>/` with `webbrowser.open`.
  - **`index.html`** is plain HTML and JS with no external fonts or CDNs. It shows:
    - quick buttons for Yesterday, Last weekend and Custom dates;
    - a branch box with the saved default;
    - an optional "I already have the EMS file" upload;
    - a Run button;
    - a live progress list, polled every second;
    - a result card with the counts listed in the skill's reply (date range, calls checked, below minimum, missing logs, long calls, reason breakdown, no valid reason);
    - an "Open folder" button.

- [ ] **Step 1: Write the failing tests** using FastAPI `TestClient`, with `run_tracker` and the navigator stubbed.
  - `test_index_served_no_external_urls`: the HTML contains no `http://` or `https://` except `127.0.0.1`.
  - `test_tracker_job_with_upload_completes`: upload the fixture EMS and poll until `done`. `result.calls_checked == 4`, and the messages contain no fixture names.
  - `test_second_job_rejected_while_running`: expect a 409.
  - `test_failure_message_is_friendly`: the stub raises `SignInTimeout`. `error` equals the Review Focus wording exactly.
  - `test_server_binds_localhost_only`: `lca.__main__.HOST == "127.0.0.1"`.
  - `test_probe_job_returns_structure`: the stubbed probe returns `{"frames": []}`, and the job result equals it.
- [ ] **Step 2: Run** `pytest tests/test_app.py -v`. Expect a FAIL.
- [ ] **Step 3: Implement** the files above.
- [ ] **Step 4: Run** `pytest -v` (the whole suite). Expect a PASS.
- [ ] **Step 5: Commit** with the message `feat: local web app with Visit Time Tracker job`.

### Task 7: One-click Windows installer

**Files:**
- Create:
  - `installer/build_windows.ps1`
  - `installer/LocalCareAssistant.iss`
  - `installer/launch.vbs`
  - `.github/workflows/build-installer.yml`
  - `tests/test_installer_files.py`

**Interfaces:**
- **`build_windows.ps1`:**
  1. Downloads python-build-standalone 3.12 (x86_64 Windows, `install_only`) into `build/app/python`.
  2. Runs `python -m pip install .` there.
  3. Sets `PLAYWRIGHT_BROWSERS_PATH=build/app/browsers` and runs `python -m playwright install chromium`.
  4. Copies `lca/` into the build.
- **`LocalCareAssistant.iss`:**
  - `AppName=Local Care Assistant`
  - `PrivilegesRequired=lowest`, so it installs per user without admin.
  - `DefaultDirName={localappdata}\Programs\LocalCareAssistant`
  - Packs `build/app/*`.
  - Creates a desktop and Start menu shortcut to `launch.vbs`, which runs `python\pythonw.exe -m lca` with `PLAYWRIGHT_BROWSERS_PATH` set and no console window.
  - Its uninstaller removes the program folder but leaves `Documents\Local Care Assistant`. Before finishing, it empties `%LOCALAPPDATA%\LocalCareAssistant\work`.
  - Output: `LocalCareAssistant-Setup-<version>.exe`.
- **Workflow:** runs on `windows-latest`, on a push of a `v*` tag and on manual dispatch. Its steps are:
  1. Run pytest on Windows.
  2. Run `build_windows.ps1`.
  3. Install Inno Setup with `choco install innosetup -y`.
  4. Run `iscc installer/LocalCareAssistant.iss`.
  5. Upload the setup .exe as an artifact.
  6. Smoke test: install silently with `/VERYSILENT /CURRENTUSER`, run `python -m lca --selftest` (imports everything, launches headless Chromium on `about:blank`, exits 0), then uninstall silently.

- [ ] **Step 1: Write failing tests.**
  - `test_iss_no_admin`: the `.iss` contains `PrivilegesRequired=lowest`.
  - `test_selftest_exits_zero`: `subprocess.run([sys.executable, "-m", "lca", "--selftest"]).returncode == 0`.
- [ ] **Step 2: Run them.** Expect a FAIL.
- [ ] **Step 3: Implement** `--selftest` in `lca/__main__.py` and the four installer files.
- [ ] **Step 4: Run the tests locally.** Expect a PASS. Then push to the GitHub repo, run the workflow, and check that it goes green and produces a `LocalCareAssistant-Setup-*.exe` artifact.
- [ ] **Step 5: Commit** with the message `build: one-click Windows installer`.

### Task 8: Acceptance on Ash's laptop

These checks are done by Ash. The results come back as counts and error messages only.

- [ ] **Step 1:** Ash downloads and runs the setup file. Check: a desktop shortcut appears, and opening it shows the page with no console window.
- [ ] **Step 2:** Ash clicks "Check connection" (Task 6) and signs in when the browser opens. Ash pastes the probe JSON back to Claude. It contains structure only, no values. Fix `selectors.py` and `care_planning.FIELD_MAP` from it, rebuild, then repeat until the probe shows the EMS iframe, all 6 controls, and the REST call returning 200.
- [ ] **Step 3:** Ash runs "Yesterday". Compare the result card's counts with the same day's tracker from the current Claude workflow, if one exists, or with the Dashboard of the produced workbook. Check: they are equal, and the file name is the call date.
- [ ] **Step 4:** Check `%LOCALAPPDATA%\LocalCareAssistant\work` is empty, and a run record exists containing no names.
- [ ] **Step 5:** Tag `v0.1.0`. The workflow builds the release setup file.
