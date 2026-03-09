# Where Was I?

A lightweight Windows tray app that captures context snapshots so you always know where you left off.

Press a hotkey while working to save a note about what you're doing. When you switch back to that app later, **Where Was I?** reminds you exactly where you were.

---

## Features

- **Hotkey capture** — press `Shift+Ctrl+Space` (customisable) to snapshot your current app and leave yourself a note
- **Auto-recall** — get a reminder popup when you return to an app you've left a note on
- **Dashboard** — view, filter, and sort all your snapshots in one place
- **Runs in the system tray** — stays out of your way until you need it
- **Dark & light themes**
- **Runs on Windows startup** (optional)
- **No internet required** — all data is stored locally

---

## Installation

### Option A — Installer (recommended)
1. Download `WhereWasI-Setup.exe` from the [Releases](../../releases) page
2. Run it and follow the prompts
3. Where Was I? will launch automatically and appear in your system tray

### Option B — Portable EXE
1. Download `WhereWasI.exe` from the [Releases](../../releases) page
2. Put it anywhere you like and double-click to run
3. Right-click the tray icon to open the dashboard

---

## Usage

| Action | How |
|---|---|
| Capture a snapshot | `Shift+Ctrl+Space` while any app is focused |
| Open dashboard | Click the tray icon |
| Hide dashboard | Click **▼ Hide** or click away |
| Delete a snapshot | Click **✕** on any snapshot card |
| Open settings | Click the **⚙** gear in the top-right corner |

---

## Settings

| Setting | Description |
|---|---|
| **Theme** | Dark or Light |
| **UI Scale** | Resize the dashboard (restarts to apply) |
| **Run on startup** | Launch automatically when Windows starts |
| **Capture hotkey** | Record any key combo you prefer |
| **Data folder** | View or move where your snapshots are stored |

---

## Data & Privacy

All snapshots are saved locally as JSON files on your machine. Nothing is sent anywhere. You can find or move your data folder from the Settings panel inside the app.

---

## System Requirements

- Windows 10 or 11 (64-bit)
- No Python installation required

---

## SmartScreen Warning

Because this app is not yet code-signed, Windows SmartScreen may show a warning on first run. Click **More info → Run anyway** to proceed. This is normal for indie Windows apps and does not indicate any risk.

---

## Version

`0.1.0` — initial release. Expect rough edges. Bug reports and feedback welcome via [Issues](../../issues).

---

## Building from Source

Requires Python 3.12 and the following packages:

```
pip install customtkinter pystray keyboard psutil pillow pywin32
```

Run directly:
```
python where_was_i.py
```

Build the EXE:
```
build.bat
```
