<div align="center">
    <h1>📺 Android TV Remote Control</h1>
    <p>Cross-platform desktop application for controlling Android TV</p>

[![Actions status](https://github.com/BushlanovDev/android-tv-remote-control-desktop/actions/workflows/check.yml/badge.svg)](https://github.com/BushlanovDev/android-tv-remote-control-desktop/actions) 
[![Python](https://img.shields.io/badge/Python-3.12%2B-brightgreen)](https://www.python.org/downloads/)
[![PyQt](https://img.shields.io/badge/PyQt-5.15-brightgreen)](https://pypi.org/project/PyQt5/) 
[![Platform Win32 | Linux | macOS](https://img.shields.io/badge/Platform-Win32%20|%20Linux%20|%20macOS-brightgreen)]() 
[![MIT license](http://img.shields.io/badge/license-MIT-brightgreen.svg)](http://opensource.org/licenses/MIT) 
</div>


## 🌟 Description

**Important!** This application only works with TVs running Android TV. Your computer and TV must be connected to the same local network.  
Click the Search button to find a TV. The application scans your local network for up to 10 seconds. Once a TV is found, the application stops scanning and automatically connects to it.  
The remote currently supports all basic functions, including volume control, channel switching, opening the TV menu, and turning off the TV.

<div align="center">
  <img src="https://github.com/BushlanovDev/android-tv-remote-control-desktop/blob/main/resources/screenshot.png?raw=true" alt="Android TV Remote Control for Desktop" width="800" />
</div>

## 🚀 Quick Start

Download the executable file for your platform from the [release page](https://github.com/BushlanovDev/android-tv-remote-control-desktop/releases) and enjoy =)

## Startup settings

Open the tray icon's context menu and choose **Settings**. The four switches work independently.

- **Start at login** launches the app when you sign in.
- **Start in tray** keeps the remote hidden on the next launch, whether you start it manually or at login. Click the tray icon or choose **Open** to show the remote. To restart the app, choose **Exit** first.
- **Auto connect** starts a connection attempt when you turn it on and each time the app launches, including in the tray. It is off by default.
- **Full remote on startup** opens the remote in Full mode starting with the next launch. Leave it off for Compact (the default). If the app starts in the tray, the mode is set before you first open the remote. Switching modes in the header only affects the current session.

By default the remote opens in a window. If the tray or icon is unavailable, the window opens even when **Start in tray** is on. Your preference is saved for future launches.

### Automatic connection

After a successful connection, the app remembers the TV's IPv4 address. With **Auto connect** on, it tries that address for up to 3 seconds using the existing pairing. If the address is missing or the attempt fails, it searches the local network for up to 10 seconds. If pairing is required, enter the code shown on the TV. Cancelling the prompt stops retries until you search again, re-enable **Auto connect** or restart the app.

If no TV is found or a temporary network error occurs, the app waits 20 seconds before trying again. Click **Search** during the wait to scan immediately. Turning off **Auto connect** stops automatic searches and retries. An established connection still recovers automatically if interrupted.

### Managing start at login

Keep the app in a permanent location, including the virtual environment if you run from source. The switch shows whether this copy is registered for your account. If it is on but the remote stays closed at login, check your system's startup permissions and login item settings.


| Platform | Where to check the command |
| --- | --- |
| Windows | In Registry Editor, inspect the data of the `AndroidTVRemoteControl` value under `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`. Keep the key and all other values. |
| Linux (XDG) | Check `Exec` in `$XDG_CONFIG_HOME/autostart/io.github.BushlanovDev.AndroidTVRemoteControl.desktop`. If `XDG_CONFIG_HOME` is unset, empty or relative, use `~/.config` as the base directory. |
| macOS | Check `ProgramArguments` in `~/Library/LaunchAgents/io.github.BushlanovDev.AndroidTVRemoteControl.plist`. For an app bundle, look for the path to the `.app` after `/usr/bin/open`. |

Before moving the app, turn off **Start at login**. If you've already moved it, use the table above to verify the old path and remove the old entry. Then launch the new copy and turn **Start at login** back on.


## 💻 Run from source code

```bash
# Clone project 
git clone https://github.com/BushlanovDev/android-tv-remote-control-desktop.git
cd android-tv-remote-control-desktop

# Create and activate virtual venv 
python -m venv venv
source venv/bin/activate  # Windows PowerShell: .\venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt

# Run app
python main.py
```

## 🛠️ Building an executable file

```bash
pip install pyinstaller # or pip install auto-py-to-exe for use gui

pyinstaller --noconfirm --onedir --windowed --icon "./resources/icon32.ico" --add-data "./resources/icon32.ico:resources" --add-data "resources/icons:resources/icons" --hidden-import "zeroconf._utils.ipaddress" --hidden-import "zeroconf._handlers.answers"  "./main.py"
```

## Application data

The app stores `keys/cert.pem`, `keys/key.pem`, `app.log` and `settings.ini` under `AndroidTVRemoteControl` in the local application data directory (`%LOCALAPPDATA%` on Windows, `~/.local/share` by default on Linux, `~/Library/Application Support` on macOS). The settings file contains **Start in tray**, **Auto connect**, **Full remote on startup** and the last successfully connected TV's IPv4 address. Keep both PEM files together and private.

## Tests

Install `requirements-dev.txt` and run `python -m pytest`. Tests use simulated TV connections.

## 📄 License

This repository's source code is available under the [MIT License](LICENSE).
