<!-- README-I18N:START -->
<p align="center">
  <b>English</b> |
  <a href="./README.zh.md">简体中文</a>
</p>
<!-- README-I18N:END -->

<p align="center">
  <img src="./assets/app_icon.png" alt="Civil Filing Assistant Logo" width="96" />
</p>

<h1 align="center">Civil Filing Assistant</h1>

<p align="center">
  Guided Windows desktop wizard to organize case facts and generate editable civil filing document drafts — Statement of Claim / Labor Arbitration Application, Evidence List, and Service Address Confirmation.
</p>

<p align="center">
  <a href="https://github.com/YGone-001/civil-filing-assistant/actions/workflows/ci.yml"><img src="https://github.com/YGone-001/civil-filing-assistant/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="https://github.com/YGone-001/civil-filing-assistant/releases"><img src="https://img.shields.io/github/v/release/YGone-001/civil-filing-assistant?include_prereleases" alt="GitHub Release" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT" /></a>
  <a href="./.python-version"><img src="https://img.shields.io/badge/Python-3.12.10-3776AB" alt="Python 3.12.10" /></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Platform-Windows%20x64-0078D6" alt="Platform: Windows x64" /></a>
</p>

<p align="center">
  <a href="#overview">Overview</a> ·
  <a href="#demo">Demo</a> ·
  <a href="#features">Features</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#usage">Usage</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#project-structure">Project Structure</a> ·
  <a href="#roadmap">Roadmap</a> ·
  <a href="#contributing">Contributing</a> ·
  <a href="#license">License</a>
</p>

## Overview

**Civil Filing Assistant** (`民事立案文书助手`) is a local-first Windows desktop application built with PySide6 and `python-docx`. It helps individuals and grassroots legal-service practitioners walk through structured case details, organize supporting evidence, and export editable `.docx` filing drafts.

Core features operate strictly on the local machine — whether online or offline — without telemetry, cloud sync, or integration with courts, arbitration commissions, or e-litigation platforms.

> [!WARNING]
> All generated Word files are **editable assistant-generated drafts**. They do not constitute legal advice and have not been reviewed by a licensed lawyer, court, or labor arbitration commission. Always verify facts, amounts, supporting evidence, jurisdiction, procedural prerequisites, and local rules before formal submission.

## Demo

The screenshots below were captured strictly with fictional sample data (without any real personal or case details).

![Welcome Screen](./assets/screenshots/01-welcome.png)

| Structured Case Form (Private Loan) | Review & Export |
| :---: | :---: |
| ![Private Loan Form](./assets/screenshots/02-loan-claim.png) | ![Review and Export](./assets/screenshots/03-export-preview.png) |

To explore every wizard step interactively right away using built-in fictional sample data, launch the application in demo mode:

```powershell
.\.venv\Scripts\python.exe main.py --demo
```

## Features

### Supported Case Types & Documents

| Case Type | Supported Scope & Highlights |
| --- | --- |
| Private Loan (`loan`) | Single or multi-disbursement ledger with total cross-check, structured guarantors (general / joint-and-several guarantee with explicit guarantee period), repayment ledger, and manual remaining-principal confirmation |
| Sales Contract (`contract`) | Seller claims (unpaid price, delivery receipt, liquidated damages) or movable-goods buyer claims (delivery, termination/return/refund, quality-defect price reduction, Civil Code Art. 621 quality-objection confirmation; real-estate sales excluded) |
| Lease Contract (`rental`) | Lessor claims (unpaid rent, liquidated damages, termination, eviction, multi-defendant obligations) or lessee claims (security deposit refund, prepaid unearned rent refund, termination, or handover when undelivered) |
| Property Service Contract (`property`) | Property details, arrears period, and property management fees |
| Labor Remuneration / Wage Claims (`labor`) | Employee-side only: unpaid wages, overtime, unsigned-contract double-wage difference, economic compensation (`N`) or illegal termination indemnity (`2N`, mutually exclusive with `N`; no `2N+1`), unused paid annual leave pay (formula + 3x local average wage cap hint only, user-confirmed total), plus arbitration-status procedural routing |
| Divorce, Property Division & Child Support (`divorce`) | Divorce, marital property division, child custody, and child support |
| Child Support Dispute (`child_support`) | Post-divorce claims for overdue support under a Civil Affairs Bureau-filed divorce agreement or increasing future support standard; supports 1–5 homogeneous minor children under the same custodian or a single adult child (18+) still in high school or below and unable to live independently |

### Document Outputs & Procedural Gates

- **Civil litigation path**: Generates three `.docx` drafts — Statement of Claim (`民事起诉状`), Evidence List (`证据清单`), and Service Address Confirmation (`送达地址确认书`).
- **Labor dispute path (employee-side only)**: When labor arbitration has not yet been filed, exports only the Labor Arbitration Application (`劳动仲裁申请书`) and Evidence List (`证据清单`) (2 files, omitting the court Service Address Confirmation); eligible post-arbitration employee-side litigation states export the three civil filing documents.
- **Shared procedural & eligibility gates**: Wizard warnings, completeness checks, and export blocking share unified evaluators in `utils/*_security.py`. Calculated amounts always preserve manual confirmation and never silently overwrite user inputs.

### Local Processing, Drafts & Profiles

- **Local-only processing**: Runs locally on Windows with no outbound case uploads, telemetry, or cloud sync.
- **Encrypted case drafts (`.cfdraft`)**: Manual save/open using draft schema v17 (with explicit migration from v1–v16; unknown future versions are rejected), encrypted via the current Windows user's DPAPI key (restore on the same machine and Windows account).
- **Encrypted reusable profiles (`.cfprofiles`)**: Optional manual save/load of frequent parties, authorized agents, and courts to `%USERPROFILE%\.civil_filing_assistant\profiles.cfprofiles` (DPAPI-encrypted, never auto-saved silently), with a one-click delete-all action and destructive confirmation.
- **In-memory cleanup & safe uninstall**: Performs best-effort cleanup of sensitive fields after export (`SecurityGuard.wipe_memory()`); the Windows uninstaller never removes user-saved `.cfdraft` files, `.cfprofiles`, `preferences.json`, or exported `.docx` files.

## Quick Start

### Prerequisites

- **OS**: Windows x64 (the only supported target platform).
- **Prebuilt EXE**: Microsoft Visual C++ x64 Redistributable (see [docs/windows-distribution.md](./docs/windows-distribution.md)).
- **From Source**: Git and Python `3.12.10` (pinned in [`.python-version`](./.python-version)).

### Option 1: Download Prebuilt Windows Package

Download the Windows x64 preview portable ZIP or Inno Setup installer along with `.sha256` checksum files from [GitHub Releases](https://github.com/YGone-001/civil-filing-assistant/releases).

> [!NOTE]
> Preview release EXEs are currently unsigned, so Windows SmartScreen may display an "Unknown Publisher" warning on first launch. Always verify the downloaded archive against its published `.sha256` checksum before running.

### Option 2: Run from Source

```powershell
git clone https://github.com/YGone-001/civil-filing-assistant.git
Set-Location civil-filing-assistant
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## Usage

### Basic Workflow

1. Launch the wizard and select one of the seven supported case types.
2. Fill in party, agent, and court details (optionally save or insert entries via the bottom reusable profiles manager).
3. Complete the case-specific facts, claims, and procedural/role confirmations, then review suggested evidence items.
4. Preview the generated document text on the **Review & Export** page and export editable `.docx` files.

> [!TIP]
> Exported `.docx` files are saved to the current user's Desktop by default. Choosing a custom directory saves that preference locally (`preferences.json`) for future sessions, and a one-click button restores the Desktop default at any time.

### Command-Line Options (Demo & Development)

```powershell
# Launch in demo mode (reveals fictional sample-data fill controls)
.\.venv\Scripts\python.exe main.py --demo

# Demo mode preset covering the partial loan repayment path
.\.venv\Scripts\python.exe main.py --demo --demo-loan-repayment

# Demo mode preset for labor arbitration status (not_applied | non_final_award)
.\.venv\Scripts\python.exe main.py --demo --demo-labor-status not_applied
```

## Configuration

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `CFA_PREFS_PATH` | No | `%USERPROFILE%\.civil_filing_assistant\preferences.json` | Overrides the JSON file path storing non-sensitive local UI preferences (last selected export directory). |
| `CFA_PROFILES_PATH` | No | `%USERPROFILE%\.civil_filing_assistant\profiles.cfprofiles` | Overrides the Windows DPAPI-encrypted reusable profile store for frequent parties, agents, and courts. |
| `QT_QPA_PLATFORM` | No | *(Qt Windows default)* | Set to `offscreen` when running headless Qt automated tests (used in `.github/workflows/ci.yml`). |

## Project Structure

The application follows a Model–View–Presenter (MVP) architecture:

```mermaid
flowchart LR
    Entry["main.py"] --> View["LawsuitWizard<br/>Wizard UI"]
    View --> Presenter["MainPresenter<br/>Data Collection & Export"]
    Presenter --> Models["CaseModel<br/>Claims & Facts"]
    Presenter --> Batch["BatchExportManager<br/>Naming & Batch Export"]
    Models --> Generator["DocumentGenerator<br/>Word Formatting"]
    Batch --> Generator
    Presenter --> Cleanup["SecurityGuard<br/>Best-Effort Cleanup"]
    View --> DraftPresenter["DraftPresenter<br/>Save & Restore Drafts"]
    DraftPresenter --> Drafts["drafts<br/>Schema & DPAPI Storage"]
```

<details>
<summary>View repository directory tree</summary>

```text
civil-filing-assistant/
├── main.py                      # Application entry point and CLI flags
├── models/                      # Case models, calculations, validation, and document IR
├── presenters/                  # MainPresenter, ModelBuilder, and DraftPresenter
├── drafts/                      # Draft schema v17 migration, DPAPI storage, and profiles
├── views/                       # PySide6 wizard pages, dialogs, theme, and draft/profile UI
├── utils/                       # Word generator, batch export, evidence library, and security/eligibility gates
├── tests/                       # Automated pytest suite
├── installer/                   # Inno Setup Windows installer script
├── tools/                       # Build, packaging, signing, smoke, and governance checks
├── docs/                        # Development guide, distribution notices, and template governance
├── assets/                      # Application icons and sanitized UI screenshots
├── .github/workflows/ci.yml     # Windows CI workflow
├── test_generator.py            # Word document generation smoke test
├── requirements.txt             # Pinned runtime and PyInstaller dependencies
├── requirements-dev.txt         # Pinned test dependencies
├── .python-version              # Pinned Python version (3.12.10)
├── build.bat                    # Windows PyInstaller build entry point
├── LICENSE                      # MIT License
└── AGENTS.md                    # Repository engineering and legal-content rules
```

</details>

## Roadmap

Delivered milestones in recent preview releases (`v0.1.0-preview.1` – `v0.5.0-preview.1`):

- [x] Seven supported civil & labor case types with role/procedural gates and shared `utils/*_security.py` evaluators
- [x] DPAPI-encrypted `.cfdraft` storage (schema v17 with v1–v16 migration) and reusable `.cfprofiles` store
- [x] Portable Windows x64 ZIP packaging, Inno Setup installer, and automated Windows CI

Planned items:

- [ ] Trusted Authenticode code signing for public and institutional Windows releases (`tools/sign_windows_release.ps1` / SignPath Foundation eligibility)
- [ ] `TODO:` Confirm post-`v0.5.0-preview.1` release schedule, new case-type priorities, and whether non-Windows targets remain out of scope

## Contributing

Contributions are welcome! Before submitting changes, please read [docs/development.md](./docs/development.md) (architecture, Windows packaging, installer, and signing) and [AGENTS.md](./AGENTS.md) (project conventions and legal-template boundaries).

Run the local verification suite (matching `.github/workflows/ci.yml`) in an activated environment:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m compileall -q main.py models presenters utils views drafts test_generator.py tools tests
.\.venv\Scripts\python.exe tools/check_duplicate_tests.py
.\.venv\Scripts\python.exe tools/check_template_governance.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe test_generator.py
git diff --check
```

- **Commit messages**: Must pass `tools/check_commit_message.py` — one concise summary sentence with no development phase/stage tags (e.g., `fix: stabilize civil filing workflows and document export`).
- **Test & sample data**: Always use clearly fictional placeholder data; never commit real names, ID numbers, addresses, phone numbers, or case files.
- `TODO:` Add `CONTRIBUTING.md` and GitHub Issue/PR templates if external contributor workflows expand.

## License

Project-owned source code is licensed under the [MIT License](./LICENSE).

Third-party dependencies, assets, and bundled Windows release components — including Qt Base `6.12.0` and PySide6 `6.12.0` (LGPLv3), CPython `3.12.10`, `python-docx` `1.2.0` (MIT), and the PyInstaller bootloader exception — retain their respective licenses. See [docs/windows-distribution.md](./docs/windows-distribution.md) for redistribution and LGPL library-replacement instructions.

## Acknowledgements

- [PySide6 / Qt for Python](https://doc.qt.io/qtforpython-6/) for the cross-DPI Windows desktop GUI framework
- [python-docx](https://python-docx.readthedocs.io/) for `.docx` document generation
- [PyInstaller](https://pyinstaller.org/) & [Inno Setup](https://jrsoftware.org/isinfo.php) for Windows packaging and installer creation
- [pytest](https://docs.pytest.org/) for the automated verification suite
