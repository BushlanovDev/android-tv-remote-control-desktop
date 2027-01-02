<div align="center">
    <h1>📺 Android TV Remote Control</h1>
    <p>Cross-platform desktop application for controlling Android TV</p>

[![Actions status](https://github.com/BushlanovDev/android-tv-remote-control-desktop/actions/workflows/check.yml/badge.svg)](https://github.com/BushlanovDev/android-tv-remote-control-desktop/actions) 
[![Python](https://img.shields.io/badge/Python-3.12%2B-brightgreen)](https://www.python.org/downloads/) 
[![PyQt](https://img.shields.io/badge/PyQt-5.15-brightgreen)](https://pypi.org/project/PyQt5/) 
![Platforms](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS-brightgreen) 
[![MIT license](https://img.shields.io/badge/license-MIT-brightgreen.svg)](LICENSE)
</div>

## 🌟 Description

**Important!** This application only works with TVs running Android TV. Your computer and TV must be connected to the same local network.  
Click the Search button to find a TV. The application scans your local network for up to 10 seconds. Once a TV is found, the application stops scanning and automatically connects to it.  
The remote currently supports all basic functions, including volume control, channel switching, opening the TV menu, and turning off the TV.

<div align="center">
  <img src="resources/screenshot.jpg" alt="Android TV Remote Control for Desktop" width="800" />
</div>

## 🚀 Quick Start

1. Download a build for your platform from [Releases](https://github.com/BushlanovDev/android-tv-remote-control-desktop/releases) if available, or [run from source](#-run-from-source-code).
2. Turn on the TV and connect it to the same local network as your computer.
3. Launch the app and click **Search for TV** (the refresh icon in the header). The app searches for up to 10 seconds and tries the first IPv4 address it finds.
4. If prompted, enter the six-character pairing code shown on the TV.

## ⚙️ Startup settings

Open the tray icon's context menu and choose **Settings**. The four switches work independently.

- **Start at login** launches the app when you sign in.
- **Start in tray** keeps the remote hidden on the next launch, whether you start it manually or at login. Click the tray icon or choose **Open** to show the remote. To restart the app, choose **Exit** first.
- **Auto connect** is off by default. When enabled, it tries to connect immediately if disconnected and on each launch, even in the tray.
- **Full remote on startup** opens the remote in Full mode starting with the next launch. Leave it off for Compact (the default). If the app starts in the tray, the mode is set before you first open the remote. Switching modes in the header only affects the current session.

By default the remote opens in a window. If the tray or icon is unavailable, the window opens even when **Start in tray** is on. Your preference is saved for future launches.

### 🔄 Automatic connection

After a successful connection, the app remembers the TV's IPv4 address. With **Auto connect** on, it tries that address for up to 3 seconds using the existing pairing. If the address is missing or the attempt fails, it searches the local network for up to 10 seconds. If pairing is required, enter the code shown on the TV. Cancelling the prompt stops retries until you search again, re-enable **Auto connect** or restart the app.

If no TV is found or a temporary network error occurs, the app waits 20 seconds before trying again. Click **Search for TV** during the wait to scan immediately. Turning off **Auto connect** stops automatic searches and retries. If an established connection drops, the app still tries to reconnect.

### 🔧 Managing start at login

Keep the app in a permanent location, including the virtual environment if you run from source. The switch shows whether this copy is registered for your account. If it is on but the remote stays closed at login, check your system's startup permissions and login item settings.

| Platform | Where to check the command |
| --- | --- |
| Windows | In Registry Editor, inspect the data of the `AndroidTVRemoteControl` value under `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`. Keep the key and all other values. |
| Linux (XDG) | Check `Exec` in `$XDG_CONFIG_HOME/autostart/io.github.BushlanovDev.AndroidTVRemoteControl.desktop`. If `XDG_CONFIG_HOME` is unset, empty or relative, use `~/.config` as the base directory. |
| macOS | Check `ProgramArguments` in `~/Library/LaunchAgents/io.github.BushlanovDev.AndroidTVRemoteControl.plist`. For an app bundle, look for the path to the `.app` after `/usr/bin/open`. |

Before moving the app, turn off **Start at login**. If you've already moved it, use the table above to verify the old path and remove the old entry. Then launch the new copy and turn **Start at login** back on.

## 💻 Run from source code

Use Python 3.12 or later. The following commands assume that `python` runs the intended version.

```bash
# Clone project 
git clone https://github.com/BushlanovDev/android-tv-remote-control-desktop.git
cd android-tv-remote-control-desktop

# Create virtual venv 
python -m venv venv
```

Activate the virtual environment in your shell.

| Shell | Command |
| --- | --- |
| Windows PowerShell | `.\venv\Scripts\Activate.ps1` |
| Windows Command Prompt | `venv\Scripts\activate.bat` |
| Bash or Zsh (Linux and macOS) | `source venv/bin/activate` |

Install the dependencies and start the app.

```bash
python -m pip install -r requirements.txt
python main.py
```

## 🛠️ Building an executable file

Build on the target operating system from the project root with the virtual environment active.

### Windows and Linux

```bash
python -m pip install pyinstaller
pyinstaller --noconfirm tv-remote-control.spec
```

On Windows, run `dist/tv-remote-control/tv-remote-control.exe`. On Linux, run `./dist/tv-remote-control/tv-remote-control`.

### macOS

Use the macOS spec file so PyInstaller includes `NSMicrophoneUsageDescription` in the bundle's `Info.plist` before signing. Pillow converts the app icon during packaging.

```bash
python -m pip install pyinstaller pillow
pyinstaller --noconfirm tv-remote-control-macos.spec
open dist/tv-remote-control.app
```

To check microphone access, connect the packaged app to a TV that supports voice commands. In compact mode, hold the microphone button and allow access if macOS asks. Hold it again, wait for the orange icon, say a short command and release. Check that the TV recognizes the command and the app stays open.

## 📁 Application data

The app stores `keys/cert.pem`, `keys/key.pem`, `app.log` and `settings.ini` under `AndroidTVRemoteControl` in the local application data directory (`%LOCALAPPDATA%` on Windows, `~/.local/share` by default on Linux, `~/Library/Application Support` on macOS). The settings file contains **Start in tray**, **Auto connect**, **Full remote on startup** and the last successfully connected TV's IPv4 address. Keep both PEM files together and private.

## ✅ Tests

Run the tests from the project root with the virtual environment active. TV connections are simulated.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

## 📄 License

This repository's source code is available under the [MIT License](LICENSE).
