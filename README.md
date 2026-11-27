# Things 3 ↔ Google Tasks sync

Mirrors your Things 3 to-dos into Google Tasks so they are available on a phone, and brings a few
safe changes back. It runs entirely on your Mac and is operated from a local control center in the
browser, with an optional menu-bar item and background schedule.

Things is the source of truth. The sync never cancels, trashes or deletes anything in Things.

## What it does

- **Things → Google:** new, edited, moved, completed and removed to-dos are mirrored into the Google
  list bound to each Things list (Inbox, Today, Upcoming, Anytime, Someday).
- **Google → Things, automatic:** a task checked off on the phone is completed in Things; a task
  created on the phone is added to the Things Inbox.
- **Google → Things, on request:** title, notes and date edits, deletions and conflicts wait in the
  Review page until you decide. A deletion on Google can never delete anything in Things.
- **Never touched:** repeating templates, and to-dos inside finished or trashed projects.
- **Dates:** Google has one date per task. By default it shows the Things deadline, or the When date
  if there is no deadline. A Google date is never written into Things as a deadline unless you choose that.
- **Checklists:** shown as lines in the Google notes, or as Google subtasks (one-way: tick items in
  Things; a subtask ticked on the phone is put back at the next sync).

Every sync can be previewed first. Large removals, a suspiciously small read of Things, or many
completions at once stop the run until you confirm.

## Requirements

- macOS with Things 3
- Python 3.10 or newer
- Node 18 or newer (only to build the control center once)
- A Google account, and an OAuth client file of type "Desktop app" for the Google Tasks API

## Setup

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cd web && npm install && npm run build && cd ..
```

Put the OAuth client file at
`~/Library/Application Support/Things3GoogleSync/credentials.json`, then install the app:

```bash
venv/bin/python -m things_sync install-app
```

## Open it

Click **Things Sync** in the Dock. The control center opens in your browser. Click the icon again to
bring it back, and quit the app from the Dock to stop it.

On first use: sign in to Google, bind each Things list to a Google list in Settings, preview, and
sync. Tasks that were already in a Google list before the first sync are never deleted or imported
automatically; they are listed in Review.

Without the Dock app, `venv/bin/python -m things_sync serve` does the same thing from a terminal.

To let a deadline removed on Google be removed in Things, switch on
Things → Settings → General → Enable Things URLs. Nothing needs to be copied; the sync reads it from Things.

## Commands

All commands are `venv/bin/python -m things_sync <command>`.

| Command | What it does |
| --- | --- |
| `install-app` | Build the Dock app and put its icon in the Dock |
| `serve` | Start the control center (`--port`, `--no-browser`) |
| `menubar` | Start the menu-bar item, which includes the control center |
| `run` | Preview a sync; `run --apply` makes the changes |
| `lists` | Show Google lists and which Things list each is bound to |
| `bind` | Bind Things lists to Google lists of the same name (`--create-missing`) |
| `signin` / `signout` | Sign in to Google in the browser / forget the sign-in |
| `doctor` | Run the diagnostics checks |
| `probe` | Test every Things write on one throwaway Inbox to-do, then trash it |
| `schedule install` / `uninstall` / `status` | Manage the background schedule |

## Background schedule

Switch it on in Settings → Schedule, or with `schedule install`. This creates one launch agent for
your user, `com.things3googlesync.agent`, which starts a sync at the interval you chose.

- A scheduled sync never opens a browser. If the Google sign-in has expired it stops and notifies you.
- After you change sync settings, scheduled syncs only preview until you have run one sync by hand.
- Quiet hours and "notify me only when something needs attention" are in Settings.
- The first scheduled sync may show a macOS prompt asking to let Python control Things. Allow it once.

## Where things are stored

Nothing the sync stores lives in this folder.

| What | Where |
| --- | --- |
| Settings, sync state, backups, logs | `~/Library/Application Support/Things3GoogleSync/` |
| Google sign-in, optional OpenAI key | macOS Keychain |
| Launch agent | `~/Library/LaunchAgents/com.things3googlesync.agent.plist` |

The sync state is backed up before every sync and can be restored or reset from Diagnostics. A reset
loses no tasks: the next sync re-matches them by the Things id kept in each Google task's notes.

The control center listens on `127.0.0.1` only, requires a per-install session token, and rejects
requests from other sites. Task titles, the Google sign-in, and the OAuth client secret stay on this
Mac. None of them belong in this repository.

Licensed under the MIT License. See `LICENSE`.

## Optional: rewrite captured titles

Off by default. When switched on in Settings, the title of a task captured from Google is rewritten
into the Things title format (two emojis, then a Hebrew imperative sentence) using OpenAI. Only the
title is sent. If the rewrite fails or the answer is not in that format, the original title is kept
and the reason is written to the log.

## Development

```bash
venv/bin/python -m pytest          # unit tests; no real Things, Google or network
cd web && npm run build            # type-check and build the control center
```

Tests run against a synthetic Things database and an in-memory Google service. No real task data
belongs in this repository.

Layout: `things_sync/` (engine, Things and Google access, store, server, scheduler, menu bar, Dock app),
`web/` (React control center), and `tests/`.
