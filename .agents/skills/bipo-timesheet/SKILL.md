---
name: bipo-timesheet
description: Fill and save BIPO HRMS timesheets (工时单 / 日报) as Pending Submission drafts via the bundled Python API script. Use when the user asks to fill, update, or check their daily/weekly BIPO HRMS timesheet. Never submits automatically.
---

# BIPO HRMS Timesheet Skill

Fill and save BIPO HRMS timesheets (`https://ap23.bipocloud.com/TTN/EMP/SSApp`) as **`Pending Submission`** drafts using `scripts/bipo_timesheet.py` (Python 3.7+ stdlib only, auto-detects `EmployeeCode`, **contains no Submit endpoint**).

## 1. Locate the Script & Check Credentials

Locate `scripts/bipo_timesheet.py` inside the **same directory as this `SKILL.md`** (e.g. `.agents/skills/bipo-timesheet/scripts/bipo_timesheet.py`, `skills/bipo-timesheet/scripts/bipo_timesheet.py`, or `~/.claude/skills/bipo-timesheet/scripts/bipo_timesheet.py`). Let `<SCRIPT>` denote that path below.

Before running live commands, check whether `~/.config/bipo-timesheet/config.json` (or `~/.bipo-hrms.json`) exists or `BIPO_LOGIN_ID` + `BIPO_PASSWORD` are set:
- **Sandbox note**: Running live commands reads `~/.config/bipo-timesheet/config.json` and connects to `https://ap23.bipocloud.com`. If a sandboxed tool run fails with `Permission denied reading BIPO config` (do **not** ask the user to re-run `--init`), run outside the sandbox or ask the user to grant permission.
- If **genuinely not configured**, ask the user to run this one-time setup command in their terminal (and never store credentials in any Git repository):
  ```bash
  python3 <SCRIPT> --init
  ```
  *(Optional: pass `--employee-code <CODE>` during `--init` to let `--list` and `--detail` skip fetching the full Timesheet HTML page.)*

## 2. Standard Workflow (Plan Locally, Then Fast-Fill)

1. **Plan locally first**: From the user's daily/weekly task list, decide every day's `category`, `subcategory`, and `description` before invoking the script. Note that BIPO expects **at most one entry per date** (`DD/MM/YYYY`); merge multiple tasks on the same day into one description.
2. **Optional check**: Run `--list YYYY-MM` to inspect existing timesheet records (and `--detail <RECORD_ID>` to inspect daily rows of a specific record) so you don't duplicate dates already covered.
3. **Save draft**: Pipe a JSON array into `--save-draft -` (supports single-day, full-week, or cross-month batches; automatically groups by `YYYY-MM`, uses `curl --http2 --compressed` when available, saves via `TimesheetAddSave`, and verifies `Pending Submission` + reopened rows across pages):
   ```bash
   python3 <SCRIPT> --save-draft - <<'EOF'
   [
     {
       "date": "30/11/2026",
       "category": "System Architecture",
       "subcategory": "Architecture Documentation",
       "description": "工作内容描述"
     }
   ]
   EOF
   ```
   - Required fields per item: `date` (`DD/MM/YYYY`), `category`, `subcategory`, `description`.
   - Optional overrides (default to user's config): `project` (`DK Bank Core Banking`), `start_time` (`09:00`), `end_time` (`18:00`), `hours` (`9`; auto-calculated from `start_time` and `end_time` if either is overridden without an explicit `hours`), `billable` (`Billable`), `location` (`Remote`).
   - Use `--dry-run` to validate JSON and enum names locally before saving.
4. **Report**: Summarize the saved `new_record_id`, `status` (`Pending Submission`), and filled rows, and remind the user to review and manually click **Submit** in HRMS.

> **Note on deleting drafts**: This script does not delete records. If the user needs to remove an existing `Pending Submission` draft before re-filling, ask them to delete it in HRMS (`Attendance -> Timesheet Record -> Edit -> Delete`).

## 3. Valid Dropdown Enumerations

### `Project / Client`
`DK Bank Core Banking` (default) | `SGB Production Support` | `DVV Production Support` | `Pre-sales Activities` | `R&D Activities` | `Agentic commerce` | `Super Gateway` | `Others` | `Merchant Acquiring` | `CapitalPay Payment Product`

### `Category` (12)
1. `System Architecture`
2. `Software Development`
3. `Quality Assurance (QA) / Testing`
4. `UI/UX Design`
5. `Project Management / Scrum`
6. `Business Analysis`
7. `System Engineering / Infrastructure`
8. `Support & Maintenance`
9. `R&D / Internal Improvement`
10. `Training & Knowledge Sharing`
11. `Meetings / Administration`
12. `Others (Specify)`

### `Subcategory` (36, flat list)
- Architecture: `Architecture Planning`, `Architecture Documentation`, `Others`
- Development: `Feature Development`, `API / Integration`, `Bug Fixing`, `Code Quality / Improvement`
- QA / Testing: `Test Preparation`, `Manual Testing`, `Automation`, `Performance & UAT`
- Design: `Design Planning`, `Design Creation`, `Design Handover`
- PM / BA: `Scrum Activities`, `Project Administration`, `Client Engagement`, `Requirement Gathering`, `Documentation`, `Analysis Support`
- Infra / Support: `System Setup & Maintenance`, `Network & Security`, `Deployment & Monitoring`, `Incident Handling`, `Maintenance Tasks`, `Monitoring`
- R&D / Admin: `Research`, `Prototype Development`, `Internal Tools`, `Internal Learning`, `Knowledge Sharing`, `Onboarding`, `Internal Meetings`, `Client Meetings`, `Documentation & Admin`, `Miscellaneous`

### `Billable / Non-Billable` & `Location`
- `Billable` (default) | `Non-Billable`
- `Remote` (default) | `Office` | `Client Site`

## 4. Mapping Reference
- Architecture / troubleshooting docs -> `System Architecture` + `Architecture Documentation` (`Architecture Planning` for design)
- Bug investigation & fixing -> `Software Development` + `Bug Fixing`
- New feature / API integration -> `Software Development` + `Feature Development` / `API / Integration`
- Code review / doc & PPT refinement -> `Software Development` + `Code Quality / Improvement`
- Test plans / manual testing / UAT support -> `Quality Assurance (QA) / Testing` + `Manual Testing` / `Test Preparation` / `Performance & UAT`
- Release / CI/CD / Helm / monitoring -> `System Engineering / Infrastructure` + `Deployment & Monitoring`
