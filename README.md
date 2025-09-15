# Things3 ↔ Google Tasks Sync

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Apple](https://img.shields.io/badge/Apple-Ecosystem-black?logo=apple)
![Google Tasks](https://img.shields.io/badge/Google%20Tasks-4285F4?logo=google&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)
![Made with ❤️](https://img.shields.io/badge/Made%20with-%E2%9D%A4-red)

A Python tool that provides a **two-way automated sync** between  
**Things3** (Apple's popular task manager) and **Google Tasks**.

## ✨ Features
- Syncs tasks both ways (Things3 ↔ Google Tasks).
- Handles task creation, updates, and completion status.
- Runs automatically on schedule (cron/job friendly).
- Detects and resolves conflicts gracefully.


## Prerequisites

- **macOS** with Things3 installed
- Google account for Google Tasks


## Setup

1. Clone this repository

   ```bash
   git clone https://github.com/yourusername/Things3TodaySync.git
   cd Things3TodaySync
   ```

2. Install dependencies

   ```bash
   pip install google-api-python-client google-auth-oauthlib google-auth-httplib2 pandas openai
   ```

3. Copy the example configuration and edit as needed

   ```bash
   cp config.sh.example config.sh
   nano config.sh
   ```

4. Place Google OAuth credentials in `secrets/credentials.json` and run
   the sync once to create `secrets/token.json`

   ```bash
   ./sync_today.sh
   ```

   A browser window will prompt for Google authorisation.

5. (Optional) Install the launch agent to run every 10 minutes

   ```bash
   cp com.things3.today_sync.plist ~/Library/LaunchAgents/
   launchctl load ~/Library/LaunchAgents/com.things3.today_sync.plist
   ```

## Usage

Run the sync manually at any time:

```bash
./sync_today.sh
```

CSV exports will appear in the `outputs/` directory. The Google Tasks list
is updated accordingly. Check `sync.log` for detailed output.

For server‑side processing or iPad link generation, see the
[server README](server/README.md).

## Repository Status

The name *Things3TodaySync* reflects the original single‑direction export.
The project now supports two‑way synchronisation with Google Tasks and may
be renamed in future to better reflect its scope.

## License

This project is licensed under the MIT License. See
[LICENSE](LICENSE) for details.
