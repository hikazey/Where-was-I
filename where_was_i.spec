# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Where Was I?
# Run with: pyinstaller where_was_i.spec

import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None

# Collect all customtkinter theme/image assets automatically
ctk_datas = collect_data_files('customtkinter')

a = Analysis(
    ['where_was_i.py'],
    pathex=['.'],
    binaries=[],
    datas=[
        # App logo assets
        ('assets/logo_512.png',  'assets'),
        ('assets/logo_1024.png', 'assets'),
    ] + ctk_datas,
    hiddenimports=[
        # pywin32
        'win32api',
        'win32gui',
        'win32con',
        'winreg',
        'winsound',
        'ctypes',
        'ctypes.wintypes',
        # pystray backend
        'pystray._win32',
        # PIL
        'PIL._tkinter_finder',
        'PIL.Image',
        'PIL.ImageDraw',
        'PIL.ImageFont',
        # keyboard
        'keyboard',
        # psutil
        'psutil',
        'psutil._pswindows',
        # customtkinter internals
        'customtkinter',
    ] + collect_submodules('customtkinter'),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'matplotlib', 'numpy', 'pandas', 'scipy',
        'IPython', 'jupyter', 'notebook',
        'setuptools', 'pkg_resources',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='WhereWasI',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,          # No console window (like pythonw)
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # Icon — points to the ICO file we generate at first run,
    # or swap in a pre-made .ico here if you have one
    icon='assets/where_was_i.ico',
    version='version_info.txt',
)
