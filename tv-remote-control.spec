name = 'tv-remote-control'
analysis = Analysis(
    ['main.py'],
    datas=[('resources/icon32.ico', 'resources'), ('resources/icons', 'resources/icons')],
    hiddenimports=['zeroconf._utils.ipaddress', 'zeroconf._handlers.answers'],
)
pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, exclude_binaries=True, name=name, console=False, icon='resources/icon32.ico')
collection = COLLECT(exe, analysis.binaries, analysis.datas, name=name)
