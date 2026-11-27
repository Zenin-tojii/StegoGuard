# StegoGuard

StegoGuard is a local Windows system-tray utility that monitors incoming folders for images, inspects pixel/byte patterns for hidden payloads, rebuilds clean copies, and alerts the user without requiring cloud uploads.

## Features

* Quiet Windows system-tray daemon with Pause/Resume, Open Clean Folder, Start with Windows toggle, and Quit controls
* Automatic folder discovery across `Downloads` and available WhatsApp transfer directories
* Local sanitization pipeline that strips hidden least-significant bit (LSB) markers and writes clean files to `%LOCALAPPDATA%\StegoGuard\StegoGuard_Safe`
* Optional Windows startup registration via `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`
* Standalone `StegoGuard.exe` build support via PyInstaller so users do not need Python installed

## Repository Structure

* `stegoguard_tray.py` — Main background tray watcher and image sanitizer
* `main.py` and `guard.py` — Prototype payload test and watcher scripts
* `web/` — Static documentation and landing page (`index.html`, `styles.css`, `vercel.json`) for Vercel deployment

## Running From Source

1. Install dependencies:

```powershell
pip install pystray pillow
```
2. Run the tray utility:
```
python -u "stegoguard_tray.py"
```
3. Building StegoGuard.exe
- Install PyInstaller:
```
pip install pyinstaller
```
Build the standalone executable:
```
pyinstaller --onefile --windowed --name "StegoGuard" "stegoguard_tray.py"


