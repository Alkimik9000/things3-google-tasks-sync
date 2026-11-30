# Things 3 ↔ Google Tasks Sync

<p align="center">
  <strong>Mirror Things 3 to-dos into Google Tasks from a private local control center on your Mac.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+"/>
  <img src="https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript-61DAFB?logo=react&logoColor=black" alt="React + TypeScript"/>
  <img src="https://img.shields.io/badge/Platform-macOS%20(Things%203)-000000?logo=apple&logoColor=white" alt="macOS"/>
  <img src="https://img.shields.io/badge/Google-Tasks%20API-4285F4?logo=google&logoColor=white" alt="Google Tasks API"/>
</p>

---

## Overview

Mirrors your **Things 3** to-dos into **Google Tasks** so they are available on your phone, while bringing safe changes back. It runs entirely on your Mac and is operated from a local React/TypeScript control center in the browser, with an optional macOS menu-bar item, Dock app, and `launchd` background schedule.

**Things 3 is the source of truth.** The sync never cancels, trashes, or deletes anything in Things automatically.

---

## Architecture

```mermaid
flowchart LR
    T3["Things 3 (macOS)<br/>Source of Truth"] <-->|Outbound &amp; Safe Inbound| CORE["things_sync Engine<br/>(Field Mapper · State Store)"]
    CORE <-->|OAuth + Keychain| GT["Google Tasks API"]
    CORE --> SRV["Local Web Server<br/>(Review · Settings · Runs)"]
    SRV --> UI["React + TypeScript<br/>Control Center (web/)"]
```

---

## What It Does

- **Things → Google:** New, edited, moved, completed, and removed to-dos are mirrored into the Google list bound to each Things list (`Inbox`, `Today`, `Upcoming`, `Anytime`, `Someday`).
- **Google → Things (Automatic):** A task checked off on the phone is completed in Things; a task created on the phone is added to the Things Inbox.
- **Google → Things (On Request):** Title, notes, and date edits, deletions, and conflicts wait in the **Review** page until you decide.
- **Safety Gates:** Large removals, suspiciously small reads of Things, or bulk completions pause the run until confirmed. Repeating templates and finished/trashed projects are never touched.
- **Checklists & Dates:** Checklists sync as lines in Google notes or Google subtasks; deadlines are preserved unless explicitly enabled via Things URLs.

---

## Requirements & Setup

- macOS with **Things 3**
- **Python 3.10+** and **Node 18+** (to build the `web/` control center once)
- Google OAuth Desktop client file at `~/Library/Application Support/Things3GoogleSync/credentials.json`

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cd web && npm install && npm run build && cd ..
venv/bin/python -m things_sync install-app
```

---

## Commands

All commands run via `venv/bin/python -m things_sync <command>`:

| Command | Description |
| --- | --- |
| `install-app` | Build the Dock app and add it to the Dock |
| `serve` | Start the local control center (`--port`, `--no-browser`) |
| `menubar` | Start the macOS menu-bar item + control center |
| `run` / `run --apply` | Preview a sync or apply changes |
| `lists` / `bind` | Inspect and bind Things lists to Google lists |
| `signin` / `signout` | Manage Google OAuth authentication (macOS Keychain) |
| `doctor` / `probe` | Run diagnostics and end-to-end write probes |
| `schedule install \| uninstall \| status` | Manage background sync schedule |

---

## Testing

```bash
venv/bin/pytest
```
