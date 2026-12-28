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

The app stores `keys/cert.pem`, `keys/key.pem` and `app.log` under `AndroidTVRemoteControl` in the local application data directory (`%LOCALAPPDATA%` on Windows, `~/.local/share` by default on Linux, `~/Library/Application Support` on macOS). Keep both files together and private.

## Tests

Install `requirements-dev.txt` and run `python -m pytest`. Tests use simulated TV connections.

## 📄 License

This repository's source code is available under the [MIT License](LICENSE).
