# -*- mode: python ; coding: utf-8 -*-
"""Сборка ZapretControl через PyInstaller (onedir).

Windows:  pyinstaller --noconfirm --clean ZapretControl.spec
Linux:    pyinstaller --noconfirm --clean ZapretControl.spec
"""

block_cipher = None

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=[("README.md", "."), ("LICENSE.txt", ".")],
    hiddenimports=["tkinter", "tkinter.filedialog", "tkinter.messagebox", "tkinter.scrolledtext"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "numpy", "PIL"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ZapretControl",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    uac_admin=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="ZapretControl",
)
