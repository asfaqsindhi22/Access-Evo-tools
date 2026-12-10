# Care Planning filler engine and Key Contacts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ash types a client's contacts into the app once. The app then finds the client in Care Planning and fills and saves the Key Contacts Form, one person per row. It reuses the client's existing form and never replaces it.

**Architecture:** A new package `lca/cp/` handles the Care Planning side:
- selectors and URLs, kept in one place;
- finding the case;
- a form engine, a small injected JS helper that sets fields by component id;
- the Key Contacts filler.

The client's checklist is a JSON file on the laptop. A new task, API route and page section reuse the existing session, sign-in, `TaskRun` and job machinery. "Check connection" gains two structure-only steps that confirm the guessed selectors on a blank form, which is never submitted.

**Tech Stack:** Python 3.12, Playwright (sync), FastAPI, plain HTML/JS page, pytest with the fake Access server.

**Spec:** `docs/2026-12-09-local-care-assistant-design.md` section 10. The form ids come from the care-risk-assessor skill, under "Key Contacts (formId 9187, data group 3140)".

## Confirmed on the real Care Planning (Claude in Chrome map, 10/12/2026)

These replace the guesses below wherever they differ.

- Cases list: `https://cloud6.mobizio.com/eoutcomeservice/branch?serviceId=340`. The table is `#casesTable` (DataTables).
- The cases search box is the table filter `#casesTable_filter input[type=search]`. Not `#global-search`.
- A case link is `/eoutcomeservice/branch/case_dashboard?id=N`. Its side tabs use `caseId=N`. So `case_id_from_url` and `find_case` read `id=` as well as `caseId=`.
- Key Contacts tab: `/case_data_group?caseId=N&serviceDataGroupId=3140`, with the button `#addNewFormBtn` "Add Key Contacts Form". The form is `/new_case_form?caseId=N&serviceDataGroupId=3140&formId=9187`, `form#formToSubmit`.
- Submit: `button#btnSubmitDynamicForm` (name `btnSave`, text "Submit").
- Tables:
  - `#Table_1_1_Table` (Next of Kin)
  - `#Table_8_6_Table` (Medical)
  - `#Table_20_10_Table` (Additional)
- "+" add-row links: `a#Table_1_1`, `a#Table_8_6` and `a#Table_20_10`. Each is a bare `<a href="">` around `img[src*=btn_add]`, in `div.table-add-row` after the table, with no class, title or aria-label. While the row is being added, `img#<anchor id>_showAddRowRequestImage` is shown. Wait until it is hidden again.
- Every Type and Emergency select starts with a "Select" option. The first-row ids and option lists match Global Constraints exactly.
- Risk assessment formIds are as in the skill (Falls 11086, Health 9185, Medication 9189, Moving and Handling 9190, Pressure Care 18487, Eating and Drinking 9181, Environment 9182, Lone Working 9188, External Activities 9183, Weather 18486). The "Add Case Form" button is `#addNewFormBtn`, and the template select is `select#formId`.

## Global Constraints

- No client data leaves the laptop. The browser is still locked to Access hosts by `lca/evo/netlock.py`.
- Progress messages, logs, run records and the probe report never contain names, contact details or case numbers. Use initials (`"S.S."`) or counts.
- The app never types passwords. Ash signs in himself.
- Key Contacts: "Each client has ONE Key Contacts Form. A second "Add Key Contacts Form" submission REPLACES the first". If a form exists, edit it via `/edit_submitted_form?submittedFormId=N` and add rows. Never submit a new one.
- One person per row, using the table's "+" button. Never put several people in one row.
- Rows already on the form are never changed.
- Section types, copied exactly:
  - Next of Kin: `Mother|Father|Sister|Brother|Husband|Wife|Daughter|Son|Niece|Nephew|Friend|Granddaughter|Grandson|Family|Other`
  - Medical: `GP|Nurse|Pharmacist|Key Holder|Other`
  - Additional: `Gas|Electric|Water|Benefit Inquiry|Care Quality Commission|Other`
- First-row ids:
  - NOK: Name `2_2`, Type `3_3`, Emergency `4_4` (No/Yes), Details `26_5`
  - Medical: Name `9_7`, Type `10_8`, Details `27_9`
  - Additional: Name `21_11`, Type `22_12`, Details `28_13`
- Text fields are `form_component_<id>`. Textareas are `textarea_form_component_<id>`.
- Selects are set by option text, then `change` and jQuery `change` are fired. Text is set with the native value setter, then `input` and `change` are fired.
- Dates are typed as `dd/Mon/yyyy` (e.g. `09/Dec/2026`).
- The client checklist is stored under `app_data_dir()/clients/`. File names are a hash, never the client's name. Uninstall removes the folder.

## Review Focus

1. **Client already has a Key Contacts form.** The app must edit it and only add new rows. A person already listed, matched by name ignoring case and spaces, is skipped, not duplicated. (Task 4 test `test_existing_form_is_edited_not_replaced`.)
2. **The name search finds no case, or several.** Stop before opening any form and tell Ash the count. Ask for the fuller name or the Care Planning address. (Task 2 tests.)
3. **Care Planning rejects the submit** (no redirect back to the list). Report "not saved" and never say it was saved. (Task 3 `test_submit_without_redirect_raises`.)
4. **Names and details with apostrophes, accents, quotes and line breaks** (O'Brien, Zoë, two-line addresses). They must arrive exactly as typed. (Task 3 `test_values_arrive_exactly`.)
5. **A type that is not an option on the live form**, e.g. the live list differs from the skill. Stop before submit and name the section, never the person. (Task 4 `test_unknown_type_stops_before_submit`.)

---

### Task 1: Fake Care Planning pages

**Files:**
- Create: `tests/fake_evo/cp_cases.html`, `tests/fake_evo/cp_group.html`, `tests/fake_evo/cp_form_9187.html`
- Modify: `tests/fake_evo_server.py`
- Test: `tests/test_fake_cp.py`

**Interfaces:**
- Produces: `FakeEvo(..., cases=None)`.
  - `cases`: a list of `{"id": "501", "name": "Alpha Smith"}`.
  - `fake.key_contacts`: a dict mapping caseId to a list of saved row dicts `{"section","name","type","emergency","details"}`.
  - `fake.submissions`: a count of POSTs to `/submit_form`.
  - `fake.reject_submit`: a bool.
- Routes, under the existing fake base:
  - `/eoutcomeservice/branch?serviceId=340`: the cases list. It has a search `<input type="search" name="search">`. Typing filters `<a href="/eoutcomeservice/branch/case_dashboard?caseId=ID">NAME</a>` rows client-side.
  - `/case_data_group?caseId=X&serviceDataGroupId=3140`: lists `<a href="/edit_submitted_form?submittedFormId=7000X">Edit</a>` if case X has saved contacts.
  - `/new_case_form?caseId=X&serviceDataGroupId=3140&formId=9187` and `/edit_submitted_form?submittedFormId=7000X`: the form.
    - Three `<table>`s with the first-row ids above.
    - Each table has `<a class="btn add-row" title="Add"><i class="fa fa-plus"></i></a>` after it. Clicking it appends a row whose ids continue the numbering as in the skill: NOK row 2 = `2_10 / 3_11 / 4_12 / 26_13`.
    - The edit form is pre-filled with the saved rows.
    - A `<button type="submit">Submit</button>` POSTs to `/submit_form`. That stores all non-empty rows for the case, replacing them, and redirects 303 to the group page. If `reject_submit` is set, it returns 200 with the form again.
  - `cp_url()` already points at the fake base in tests (`LCA_CP_BASE`). Reuse it.

- [ ] **Step 1: Write `tests/test_fake_cp.py`.**
  - `test_fake_form_adds_rows_and_saves`: open the new form with Playwright, fill `form_component_2_2`, click the NOK add-row, and assert `form_component_2_10` exists. Fill it, submit, and assert `fake.key_contacts["501"]` has 2 NOK rows and the URL contains `serviceDataGroupId=3140`.
  - `test_fake_edit_link_after_save`: after a save, the group page has exactly one `submittedFormId=` link.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_fake_cp.py -v`. Expected: FAIL (404 or missing element).
- [ ] **Step 3: Implement** the pages and routes. Parse the form POST with `urllib.parse.parse_qs`. Group fields into rows by the table and row order the page itself sends: give each row's inputs a `data-section` and `data-row` attribute, and add hidden inputs naming them.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `test: fake Care Planning cases list and Key Contacts form`.

### Task 2: Care Planning selectors and finding the case

**Files:**
- Create: `lca/cp/__init__.py`, `lca/cp/selectors.py`, `lca/cp/case.py`
- Test: `tests/test_cp_case.py`

**Interfaces:**
- Consumes: `lca.evo.selectors.cp_url()`, `lca.evo.session.open_care_planning(ctx)` (returns a signed-in Care Planning page).
- Produces:
  - Constants in `lca/cp/selectors.py`:
    - `SERVICE_ID = 340`
    - `GROUP_KEY_CONTACTS = 3140`
    - `FORM_KEY_CONTACTS = 9187`
    - `CASE_SEARCH = "#casesTable_filter input[type=search]"` (CONFIRMED)
    - `CASE_LINK = "a[href*='case_dashboard?id='], a[href*='caseId=']"`
    - `SUBMIT = "#btnSubmitDynamicForm"` (CONFIRMED)
    - `ADD_ROW = {"nok": "#Table_1_1", "medical": "#Table_8_6", "other": "#Table_20_10"}` (CONFIRMED). The table is `ADD_ROW[s] + "_Table"`, and the spinner is `ADD_ROW[s] + "_showAddRowRequestImage"`.
  - URL helpers:
    - `cases_url() -> str`
    - `group_url(case_id: str, group: int) -> str`
    - `new_form_url(case_id: str, group: int, form: int) -> str`
    - `edit_url(submitted_id: str) -> str`
  - `lca/cp/case.py`:
    - `class CaseNotFound(Exception)`
    - `class CaseAmbiguous(Exception)`, with `.count: int`
    - `case_id_from_url(text: str) -> str | None`: returns the `caseId=` digits from a pasted Care Planning address.
    - `find_case(page, name: str, timeout_s: int = 20) -> str`: returns the caseId.
    - `submitted_forms(page, case_id: str, group: int) -> list[str]`: the submittedFormIds on that group page, in page order.

- [ ] **Step 1: Write tests.**
  - `test_case_id_from_url`: `"https://cloud6.mobizio.com/eoutcomeservice/branch/case_dashboard?caseId=4821&x=1"` gives `"4821"`. `"no id here"` gives `None`.
  - `test_find_case_one_match`: fake cases `[{"id":"501","name":"Alpha Smith"},{"id":"502","name":"Bravo Jones"}]`. `find_case(page, "alpha smith")` returns `"501"`.
  - `test_find_case_none_raises`: `"Zulu"` raises `CaseNotFound`.
  - `test_find_case_several_raises_with_count`: cases `Alpha Smith` and `Alpha Smithson`. `"Alpha Smith"` returns `"501"` (exact full-name match wins). `"Alpha"` raises `CaseAmbiguous` with `.count == 2`.
  - `test_submitted_forms`: after a fake save for 501, it returns `["70501"]`. For 502, it returns `[]`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_cp_case.py -v`. Expected: FAIL (ImportError).
- [ ] **Step 3: Implement.**
  - `find_case` opens `cases_url()` and fills `CASE_SEARCH` with the name. It waits until the case-link count stops changing (poll every 300 ms, stable for 1 s, up to `timeout_s`).
  - It then compares link texts locally, ignoring case and collapsing spaces. An exact full-name match wins. Otherwise it takes links whose text contains every word of the name.
  - It collects distinct caseIds.
  - Link texts are compared inside Python and never logged.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: find a client's case in Care Planning`.

### Task 3: Form engine

**Files:**
- Create: `lca/cp/formfill.py`
- Test: `tests/test_formfill.py`

**Interfaces:**
- Produces:
  - `evo_date(d: datetime.date) -> str`: gives `"09/Dec/2026"`.
  - `class FormNotSaved(Exception)`
  - `class FormProblems(Exception)`, with `.problems: list[str]` (codes such as `"MISSING 3_11"` and `"NOOPT 3_3"`; ids only, never values).
  - `field_ids(page) -> list[str]`: component ids (`"2_2"`, `"26_5"`, …) of every `form_component_*` / `textarea_form_component_*` field, in DOM order, without the prefixes, de-duplicated. Checkbox/radio option ids are reduced to their group `name`.
  - `set_fields(page, ops: list[tuple]) -> None`:
    - `("S", cid, value)` sets a text box, textarea or select. A select is set by option text, case-insensitive.
    - `("G", cid, [indexes])` makes exactly those checkbox/radio options checked.
    - Raises `FormProblems` if any op fails.
    - Values are passed as an `evaluate` argument, never concatenated into JS.
  - `submit(page, back_group: int, timeout_s: int = 30) -> None`: clicks `SUBMIT`, then waits for the URL to contain `serviceDataGroupId=<back_group>`. Otherwise it raises `FormNotSaved`.

- [ ] **Step 1: Write tests** against the fake form:
  - `test_evo_date`: `date(2026,12,9)` gives `"09/Dec/2026"`.
  - `test_field_ids_in_order`: the first eight are `["2_2","3_3","4_4","26_5","9_7","10_8","27_9","21_11"]`.
  - `test_values_arrive_exactly`: set `2_2` to `"Zoë O'Brien \"Jo\""` and `26_5` to `"Flat 1\n2 High St"`. Reading back the values gives the same strings.
  - `test_select_by_text_and_bad_option`: `("S","3_3","daughter")` selects "Daughter". `("S","3_3","Cousin")` raises `FormProblems` whose `.problems == ["NOOPT 3_3"]`.
  - `test_missing_field`: `("S","999_9","x")` raises with `["MISSING 999_9"]`.
  - `test_submit_without_redirect_raises`: with `fake.reject_submit = True`, `submit(page, 3140, timeout_s=3)` raises `FormNotSaved`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_formfill.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Put one `HELPERS_JS` string in the module, defining `S` and `G` as described in the skill: native value setter; `input` and `change` events; `window.jQuery && jQuery(e).trigger('change')`. `set_fields` runs it with `page.evaluate(HELPERS_JS, ops)` and gets back a problems list.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: Care Planning form engine`.

### Task 4: Key Contacts filler

**Files:**
- Create: `lca/cp/key_contacts.py`
- Test: `tests/test_key_contacts.py`

**Interfaces:**
- Consumes: Task 2 (`new_form_url`, `edit_url`, `submitted_forms`, `GROUP_KEY_CONTACTS`, `FORM_KEY_CONTACTS`, `ADD_ROW_XPATH`) and Task 3 (`field_ids`, `set_fields`, `submit`, `FormProblems`).
- Produces:
  - `SECTIONS = ("nok", "medical", "other")`
  - `TYPES: dict[str, list[str]]`: from Global Constraints.
  - `FIRST_ROW: dict[str, list[str]]`: `{"nok": ["2_2","3_3","4_4","26_5"], "medical": ["9_7","10_8","27_9"], "other": ["21_11","22_12","28_13"]}`. Order is name, type, [emergency], details.
  - `@dataclass Contact`: `section: str`, `name: str`, `type: str`, `details: str = ""`, `emergency: bool = False`.
  - `validate(contacts: list[Contact]) -> list[str]`: problems such as `"row 2: type not in list"`, keyed by row number, never by name.
  - `@dataclass SaveResult`: `added: int`, `already_there: int`, `edited_existing: bool`.
  - `save_key_contacts(page, case_id: str, contacts: list[Contact]) -> SaveResult`

- [ ] **Step 1: Write tests** against the fake:
  - `test_new_form_one_person_per_row`: case 501 has no form. Use 2 NOK, 1 GP and 1 Additional contact. Result `added == 4`, `edited_existing is False`. The fake has 2 NOK rows, the first with `emergency == "Yes"`, and one row each in medical and other.
  - `test_existing_form_is_edited_not_replaced`: pre-save 1 NOK `"Alpha Daughter"` for 501. Then save `["alpha  daughter" (NOK), "Bravo Son" (NOK)]`. Result `added == 1`, `already_there == 1`, `edited_existing is True`. The fake has both NOK rows, the original unchanged, and `fake.submissions` rose by exactly 1.
  - `test_unknown_type_stops_before_submit`: one contact with type `"Cousin"` raises `FormProblems` (or `validate` returns a problem), and `fake.submissions` is unchanged.
  - `test_nothing_new_submits_nothing`: all contacts already there gives `added == 0`, and no submit.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_key_contacts.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `save_key_contacts`:
  1. `submitted_forms(page, case_id, GROUP_KEY_CONTACTS)`. If there are any, go to `edit_url(ids[0])`. Otherwise go to `new_form_url(...)`.
  2. For each section, find the table containing `#form_component_<FIRST_ROW[s][0]>`. Read its rows as consecutive chunks of `len(FIRST_ROW[s])` ids from `field_ids` restricted to that table.
  3. Read the existing names. Skip contacts whose normalised name matches one.
  4. For each new contact, use the first row with an empty name. If none is empty, click the table's add-row (`table.locator(ADD_ROW_XPATH)`), then diff the table's ids before and after to get the new row.
  5. Fill the row with `set_fields`. The NOK emergency select is set to `"Yes"` or `"No"`.
  6. If anything was added, call `submit(page, GROUP_KEY_CONTACTS)`.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: fill and save the Key Contacts Form`.

### Task 5: Client checklist store, task, API and page

**Files:**
- Create: `lca/cp/checklist.py`, `lca/tasks/key_contacts_task.py`
- Modify:
  - `lca/privacy.py:17` (add `"contacts"` to `DATA_KINDS`)
  - `lca/jobs.py` (`FRIENDLY` entries)
  - `lca/app.py` (routes)
  - `lca/static/index.html` (Care Planning section)
  - `installer/LocalCareAssistant.iss` (`[UninstallDelete]` adds `clients`)
- Test: `tests/test_checklist.py`, additions to `tests/test_app.py`, `tests/test_installer_files.py`

**Interfaces:**
- Consumes: `open_session`, `wait_for_signin`, `open_care_planning`, `close_session` (`lca/evo/session.py`); Tasks 2 and 4.
- Produces:
  - `clients_dir() -> Path`: `app_data_dir()/"clients"`.
  - `checklist_path(name: str) -> Path`: `clients_dir()/(sha256(normalised name)[:16] + ".json")`.
  - `load_checklist(name) -> dict`: returns `{"name": name, "contacts": []}` if there is none.
  - `save_checklist(name, data: dict) -> None`
  - `initials(name) -> str`: `"alpha smith"` gives `"A.S."`.
  - `key_contacts_task.run(run, client: str, case_url: str, contacts: list[dict]) -> dict`, which returns `{"client": initials, "added": n, "already_there": m, "edited_existing": bool}`.
  - `TASK = "key-contacts"`
  - `PURPOSE = "Fill and save the client's Key Contacts Form in Care Planning"`
  - Routes:
    - `GET /api/checklist?client=` returns the checklist.
    - `PUT /api/checklist` (JSON `{client, contacts}`) validates and saves. It gives 400 with problems from `validate`.
    - `POST /api/key-contacts` (JSON `{client, case_url, contacts}`) saves the checklist first, then starts the job. It gives 400 on validation problems.
  - `FRIENDLY` messages:
    - `CaseNotFound`: "No client with that name was found in Care Planning. Check the spelling, or paste the client's Care Planning address."
    - `CaseAmbiguous`: "{count} clients match that name in Care Planning. Type the full name, or paste the client's Care Planning address."
    - `FormProblems`: "Care Planning's Key Contacts form did not match what the app expects, so nothing was saved. Please run Check connection and send the result to Claude."
    - `FormNotSaved`: "Care Planning did not accept the form, so it was not saved. Please check the client's Key Contacts in Care Planning."

- [ ] **Step 1: Write tests.**
  - `test_checklist_roundtrip_and_hashed_filename`: the file name contains no part of the name; load after save returns the same contacts.
  - `test_initials`
  - `test_key_contacts_api_rejects_bad_type` gives 400 and `"row 1"` in the body.
  - `test_key_contacts_job_completes` (stub session functions as in `stub_nav`; stub `save_key_contacts` to return `SaveResult(2,0,False)`): the state is done; the result is `{"client":"A.S.","added":2,...}`; messages and result contain neither `"Alpha"` nor `"Smith"`; the run record's data types include `"contacts"`.
  - `test_uninstall_removes_clients` in `test_installer_files.py`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_checklist.py tests/test_app.py tests/test_installer_files.py -v`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.**
  - The task follows `visit_time_tracker.run`:
    - progress text with no names;
    - `wait_for_signin(..., confirmed=run.signed_in_event, progress=run.progress)`;
    - `open_care_planning`;
    - `case_id_from_url(case_url) or find_case(page, client)`;
    - `note_read("client names")`, `note_read("contacts")`;
    - `save_key_contacts`;
    - `run.note_saved()` when `added > 0`.
  - The page section is titled "Care Planning: Key Contacts" and has:
    - a client name box;
    - an optional "Care Planning address" box;
    - a contacts table with Section, Name, Type, Emergency (NOK only) and Contact details columns. The Type options change with the Section. There is an Add person button and a remove button per row.
    - a "Load saved" button;
    - a "Save checklist" button;
    - a "Fill and save in Care Planning" button. It uses the existing progress card and "I've signed in" button.
- [ ] **Step 4: Run** the full suite: `.venv/bin/python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: Key Contacts checklist screen and Care Planning task`.

### Task 6: Check connection confirms the Care Planning guesses, then build

**Files:**
- Modify: `lca/evo/probe.py`
- Modify: `tests/test_navigator.py` (`test_probe_returns_no_values` expected steps)
- Test: `tests/test_navigator.py::test_probe_reports_cp_structure`

**Interfaces:**
- Consumes: Task 2 selectors, `submitted_forms`, `field_ids`.
- Produces new probe keys, structure only:
  - `cp_case_search`: a list of `{tag, type, name, id, placeholder}` for inputs on the cases page. The placeholder is page furniture, not client data. Cut each to 40 characters.
  - `cp_case_links`: an int (count only).
  - `cp_key_contacts`:
    - `missing_ids`: the `FIRST_ROW` ids not found;
    - `add_row_found`: a dict mapping section to bool;
    - `add_row_candidates`: up to 10 `{tag, cls, title, aria}` for elements after each table;
    - `type_options_match`: a dict mapping section to bool, comparing the live options with `TYPES`.
  - It opens `new_form_url(first case id, 3140, 9187)` and never submits. It then navigates back to the cases page.
  - Steps are added as `cp_cases` and `cp_key_contacts_form`.

- [ ] **Step 1: Write the test.** `test_probe_reports_cp_structure`: against the fake with two cases, `cp_case_links == 2`, `cp_key_contacts["missing_ids"] == []`, `all(add_row_found.values())`, and `all(type_options_match.values())`. `fake.submissions == 0`. The JSON dump contains no case names and no `caseId=5` digits (masked by `_clean_url`).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** the two steps.
- [ ] **Step 4: Run** the full suite. Expected: all pass.
- [ ] **Step 5: Commit, push, and bump the version** to `0.2.0` in `pyproject.toml` and the `.iss`.
- [ ] **Step 6: Build.** Run `gh workflow run build-installer.yml --ref main -R asfaqsindhi22/Access-Evo-tools` and watch it until it succeeds. Download the artifact and send it to Ash, asking him to run Check connection and paste the result before the first real Key Contacts run.
