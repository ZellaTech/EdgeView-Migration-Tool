# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ['EdgeViewMigrationQt.py'],
    pathex=[],
    binaries=[],
    datas=[('assets', 'assets')],
    hiddenimports=['paramiko', 'PyQt5', 'requests'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=None,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=None)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='EdgeView Migration Tool',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

import os

# Only include icon if it exists
icon_path = 'assets/icon.icns' if os.path.exists('assets/icon.icns') else None

app = BUNDLE(
    exe,
    name='EdgeView Migration Tool.app',
    icon=icon_path,
    bundle_identifier='com.zellatech.edgeview-migration',
    info_plist={
        'NSHighResolutionCapable': 'True',
        'NSRequiresAquaSystemAppearance': 'False',
        'CFBundleDisplayName': 'EdgeView Migration Tool',
        'CFBundleName': 'EdgeView Migration Tool',
        'CFBundleShortVersionString': '1.0.0',
        'CFBundleVersion': '1.0.0',
        'LSMinimumSystemVersion': '10.13.0',
    },
)