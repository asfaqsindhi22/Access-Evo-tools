# Local Care Assistant: design

Date: 9 December 2026. Status: approved by Ash, 9 December 2026 (updated with his answers on hardware and install).

## 1. Intent and why

Ash's care work is currently done by Claude through a set of skills: care plans, risk assessments, MDT summaries, change forms, visit reconciliation, the Visit Time Tracker and the weekly carer direction workbook. In that setup, client and carer data passes through Claude.

The goal is to move the same work onto Ash's own Windows laptop, so that client and carer data never leaves it.

Why: Ash's own caution about client data, together with wanting the work to stay as fast and convenient as it is now. Both matter. A tool that is private but much slower or clumsier than today has failed.

Claude stays available as an adviser. It is only asked general questions about rules and forms, never about a client, and Ash approves the exact text before anything is sent.

## 2. Goals, non-goals, anti-goals

**Goals**
- Every current care skill has a local equivalent that produces the same outputs: the same files, names, layouts and rules.
- Mechanical tasks are done by plain scripts. They should be faster than today and give the same result every time.
- Writing tasks are done by a small local AI model, built on Ash's colleague's standard answers, so that it mostly picks and adjusts answers rather than writing from scratch.
- Getting reports and notes out of Access Evo uses fixed navigation scripts, with Ash signing in himself.
- There is one place to ask Claude for help. It shows Ash the exact question and sends nothing without his approval.

**Non-goals (for now)**
- Automatically typing answers into live Access Evo forms. Phase 1 reads from Evo only. Ash pastes answers in, as the existing "pasteable answers" rule already expects. Writing into Evo can be a later phase.
- Matching Claude's writing quality. The local model is a drafter, and Ash reviews its output.
- Running on any other machine or for other staff.

**Anti-goals (it fails if any of these happen, even if it "works")**
- Client or carer data leaves the laptop automatically, by any route: an AI call, telemetry, crash reports, a cloud sync folder or an update check.
- A question to Claude is sent without Ash seeing and approving the exact text.
- A task takes Ash longer end to end than doing it by hand.
- The model makes up care facts that the source documents don't support.

## 3. Constraints

- **Hardware:** Ash's laptop is Windows 10/11 with 16 GB RAM and Intel integrated graphics, with no separate graphics card. The model runs on the processor only.
- **Must run stably on any Windows 10/11 PC (Ash, 9/12/2026).** Stability and correctness come before speed. On first run the app detects the RAM and processor and picks the largest model that runs reliably:
  - 8B class at 16 GB or more;
  - 4B class at 8 to 15 GB;
  - a smaller fallback below that.
  Slower is acceptable; crashing or running out of memory is not. Use performance settings (thread count, context size, keeping the model loaded) tuned to the detected hardware.
- **One setup file, one click (Ash, 9/12/2026).** A single Windows installer (.exe) puts in everything: the app, its own private Python, the browser for the navigation scripts, the model runtime and the model. It also adds a desktop shortcut. Ash needs no admin knowledge, no command line and no separate installs. Uninstall goes through the normal Windows Apps list. Ash is not a developer, so updates are a new setup file run over the top, which keeps his settings and answer library.
- **IT approval:** not a concern (Ash, 9/12/2026).
- **The source systems are Access Evo (go.accessacloud.com), People Planner and Care Planning (cloud6.mobizio.com).** The existing skills already record the exact routes, form settings, the export POST and the Care Planning REST call. The scripts reuse those.
- **Ash's existing privacy rules still apply** (care-screen-privacy):
  - no screenshots of client pages;
  - read the minimum needed;
  - initials only in anything displayed or logged;
  - a temp work folder that is emptied at the start and end of every run;
  - an end-of-run record with no values in it;
  - the Key Contacts Form is never filled.
- **Some source files are encrypted** (the change forms and the daily sheet). The password is typed in by Ash at run time and never stored in code or config.
- **Claude cannot see Ash's live systems or any client data while building this.** Navigation scripts and parsers are built from the skill notes. They are then tested by Ash on his laptop, and only error messages, counts and structure come back. Real data is never sent back.

## 4. Approaches considered

1. **Fully local: scripts, a small local model and an answer library, plus fixed navigation scripts.** *Chosen by Ash.* Private, and mechanical tasks get faster. The trade-off is that writing tasks are slower and weaker than today and need review.
2. **Local identifier removal, with Claude still doing the writing.** Fastest, with the best quality. Rejected because care details would still reach Claude, which goes against the intent. UK GDPR also still treats pseudonymised data as personal data.
3. **Scripts and the answer library only, with no AI.** Instant and fully private. Rejected because Ash would write all free text himself.

## 5. Design (decided)

### 5.1 Parts

| Part | What it does | AI? |
|---|---|---|
| **Launcher / home page** | A local web page that is only reachable from the laptop. It has one button per task, a file drop area and a progress log. | No |
| **Evo navigator** | Opens a separate Chromium window with its own saved profile. Ash signs in himself, including any two-step code; the scripts never type passwords. It then runs the known routes: the People Planner EMS Analysis export, the Visit lists (On Call) PDF, the Service User export and the Care Planning visits REST pull. Files are saved straight into the task's work folder, so the "teal download button" workaround is no longer needed. | No |
| **Mechanical tasks** | Visit Time Tracker (reuses the existing `build_tracker.py` logic and rules), visit reconciliation, and the weekly carer direction workbook (the existing PDF/CSV parsing and region rules). Each keeps its current file names, sheets, checks and counts. | No |
| **Answer library** | The standard answers by section, conditional skips, mobility items and risk sub-block patterns, taken from the care-plan-filler and care-risk-assessor skills and stored as structured data. Ash can edit it. | No |
| **Writing tasks** | Care plan, risk assessments, MDT summary and change forms. Each is split into small steps, one form section at a time. For each step the model gets only the relevant source text, the library options and a short instruction, and returns a choice plus small edits. | Local model |
| **Rule checker** | The care-plan-consistency-check and pasteable-answers rules, written as code: every sub-field answered, Details given for each mobility item, Access arrangement values present, no "not documented"-style commentary. Anything that fails goes back to the model once, then to Ash. | No |
| **Ask Claude** | When the model is unsure, it drafts a general question about the rule or the form. A local filter blocks names, dates, NHS numbers, postcodes, phone numbers and any word that appears in the current source files. Ash sees the exact text and can edit, approve or cancel it. Approved text is copied for Ash to paste into Claude himself. There is no automatic sending and no API key. Ash pastes the answer back, and it can be saved into the answer library. | Local model drafts; Ash sends |
| **Privacy housekeeping** | Empties the work folder at the start and end of each run, writes an end-of-run record with no values, keeps logs to initials and counts only, and switches off all network access for the app except to the Access Evo hosts. | No |

### 5.2 Outputs

| Task | Output |
|---|---|
| Visit Time Tracker | xlsx, same name and layout as today |
| Carer direction | xlsx |
| Reconciliation | Record file as today |
| Change forms | docx, re-encrypted with the password Ash enters |
| MDT summary | Local docx, replacing the Claude Docs artifact. The MDT Register carry-forward becomes a local xlsx. |
| Care plan and risk assessments | A page of pasteable answers per section, with copy buttons, ready to paste into Evo |

### 5.3 Build order

Builder's proposal; Ash can reorder.

1. **Foundation:** the one-click setup file, hardware detection and model selection, the launcher, the work-folder and privacy housekeeping, and the Evo navigator sign-in.
2. **Visit Time Tracker:** fully scripted. This is the quickest win, since the logic already exists.
3. **Weekly carer direction**, then **visit reconciliation.**
4. **Local model setup**, with a speed and quality test on Ash's laptop, plus the answer library and the rule checker.
5. **Care plan filler**, then **risk assessor**, then **MDT summary**, then **change forms.**
6. **Ask Claude** screen. It is built alongside step 5 but only needed from then on.

## 6. Calls made by the builder (Ash to check)

- **Model runtime:** Ollama on Windows, chosen for its simple installer and local-only server. It is installed silently by the setup file, set to listen on the laptop only, with its update checks and telemetry turned off where possible.
- **Model files:** the setup file downloads the right model for the PC's RAM during install. This keeps the installer small, because the model files are 3 to 5 GB. An "offline" build of the setup file, with the model inside, can be made if needed. The exact model is picked in step 4 by testing 2 or 3 small open models on Ash's real laptop with redacted sample forms. Candidates are in the 4B class (8 GB) and the 8B class (16 GB).
- **Language and tools:** Python with Playwright for navigation, openpyxl and python-docx for files, msoffcrypto-tool for encrypted forms, and pdftotext for the visit list PDF. These are the same libraries the skills already use.
- **Ask Claude by copy and paste rather than an API key:** no key to manage, no extra cost, and Ash physically sends every question.
- **Phase 1 is read-only in Evo.** Answers are pasted in by Ash.
- **The MDT summary moves from a Claude Docs artifact to a local docx.**
- **The Visit Time Tracker program** is copied from the existing Toolkit artifact into the local app, so it no longer depends on that artifact.

## 7. Left to the builder

- Exact page layout of the launcher.
- How the skill rules are split into per-step prompts.
- The format for storing the answer library.
- Selector details for navigation, confirmed in Ash's test runs.
- The installer mechanism.
- How Ash's edits to the library and settings carry over between versions.

## 8. Success looks like

- Each task runs end to end on the laptop, with no client data leaving it.
- The Visit Time Tracker and carer direction produce the same counts as the current Claude runs on the same input.
- A care plan draft passes the rule checker, and Ash rates it usable with light edits.
- No task takes Ash longer than doing it by hand.

## 9. Change, 9 December 2026: local storage allowed, internet is the line (Ash)

Ash's own words: "I don't mind a local LLM storing client's data as long as nothing is going on the internet". He also said OneDrive syncing is fine.

This replaces the "delete everything" parts of sections 2, 3 and 5.

- **Stay signed in.** The app's browser profile is no longer wiped after each run, so Access and Care Planning sign-ins last as long as Access allows.
- **Keep downloads.** Each run's EMS export and Care Planning notes are kept locally at `%LOCALAPPDATA%\LocalCareAssistant\archive\visit-time-tracker\<start>_<end>\`. Running the same dates again reuses them, unless Ash ticks "Download fresh from Access". Later plans (the MDT summary and register) can read this archive.
- **Temporary work folder:** still emptied, because it only ever holds half-finished files.
- **Run records:** still hold no values.
- **Nothing over the internet:**
  - **The app's browser can only reach Access.** It only loads pages from the allowed websites: the Access hosts, the usual Microsoft sign-in hosts, and any website Ash allows. Everything else is blocked.
  - **Blocked websites are listed by name only**, in the progress log and in the "Check connection" report. Each has an **Allow** button, so a sign-in page that needs another website can be fixed with one click.
  - **Chrome's background services are off:** crash reports, update checks, safe browsing, sync, translate and so on.
- **What uninstalling removes:** the archive, the browser profile and the work folder. Reports in Documents are kept.
- Unchanged: "Ask Claude" remains the only route out, by copy and paste, and Ash approves every word.

## 10. Change, 9 December 2026: Care Planning first, and the app fills and submits (Ash)

Ash's new order: "skip the reconciliation", "Start with the care planning side, then people planner". The tasks wanted first are the care plan, the risk assessments and the Key Contacts filler and saver, then the Visit Time Tracker and the carer run.

Ash's answers, 9 December 2026:

- **Reading the forms:** "Reader drafts, I check". The app reads the assessment and referral PDFs on the laptop and fills a short intake checklist. Ash corrects it, and everything else is written from the checklist.
- **Key Contacts:** "Fill and save". This replaces the 8 December "do not fill the Key Contacts Form" rule for the local app only. Each person goes in their own row, using the + button.
- **Submitting:** "App submits everything". The care plan and the risk assessments are both submitted by the app, and Ash reviews them afterwards. This replaces section 6, "Phase 1 is read-only in Evo", for the Care Planning forms.

### 10.1 Parts

| Part | What it does | AI? |
|---|---|---|
| **Form maps** | The component ids of each form (care plan 9175, Key Contacts 9187, and the risk assessments Health 9185, Falls 11086, Medication 9189, Moving and Handling 9190, Pressure Care 18487, Eating and Drinking 9181, Environment 9182, Lone Working 9188, External Activities 9183, Weather 18486), taken from the skills' cheat sheets. "Check connection" confirms them on a blank form, reading field ids and labels only and never saving. | No |
| **Intake checklist** | One screen per client holding the facts the forms need: capacity, DNACPR, LPA, conditions, allergies, medication, each mobility item, equipment, personal care per visit, continence, nutrition, skin, communication, mental health, social, environment, access, contacts, height and weight, falls. Each item shows where it came from. It is saved on the laptop only. | No |
| **Reader** | Turns the PDF pages into images and asks a local vision model (through Ollama) to fill the checklist. It also reads the client's Activity Schedule, Details and existing forms from Care Planning, read-only. Ash checks the result. | Local model |
| **Writer** | Turns the checklist into form answers. It follows the skills' rules as code: library phrases verbatim, first or third person by capacity, the standing answers (Asfaq Sindhi, Care Coordinator, "No" to further action, dates as dd/Mon/yyyy), the templates to leave out (COSHH and any name with 2 or 3), "capacity is not ability" and the People Planner "No" line. The local model writes only what the library cannot, such as the call-by-call daily routine. | Mostly no |
| **Filler** | Opens the client's case in the app's Access window. It checks what already exists first: it never creates a second care plan, and it adds only the risk assessments that are missing. Then it opens each form by URL, sets the Yes/No parents first, fills the rest by id, checks that no visible required field is empty, submits, and confirms the form appears in the list. Nothing is drawn as a signature: Ash's name goes in as text. | No |
| **Run report** | Shown in the app, using initials only: what was submitted, what was left out and why, every default chosen with no source, any sources that disagree, and the missing-tasks list (read-only). | No |

### 10.2 Build order (replaces 5.3 from step 3 on)

1. **Form maps, filler and Key Contacts**, tested against a fake Care Planning, with the checklist typed in by hand to start with.
2. **Risk assessments** from the checklist.
3. **Care plan** from the checklist, with the phrase library and the medical conditions reference bundled into the app.
4. **Reader:** Ollama, a local vision model, and PDF to checklist. Ash then only checks the checklist.
5. **People Planner:** the Visit Time Tracker acceptance run, then the weekly carer direction.
6. MDT summary, change forms, Ask Claude. Reconciliation is skipped until Ash asks for it.
