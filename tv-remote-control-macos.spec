# Build the macOS bundle with the microphone purpose string in place before signing.
name = 'tv-remote-control'
analysis = Analysis(
    ['main.py'],
    datas=[('resources/icon32.ico', 'resources'), ('resources/icons', 'resources/icons')],
    hiddenimports=['zeroconf._utils.ipaddress', 'zeroconf._handlers.answers'],
)
pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, exclude_binaries=True, name=name, console=False)
collection = COLLECT(exe, analysis.binaries, analysis.datas, name=name)
app = BUNDLE(
    collection,
    name=f'{name}.app',
    icon='resources/icon32.ico',
    bundle_identifier='io.github.BushlanovDev.AndroidTVRemoteControl',
    info_plist={
        'NSMicrophoneUsageDescription': 'Hold the microphone button to send voice commands to your Android TV.',
    },
)
