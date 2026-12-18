# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: one-file, windowed livetrans.exe.

Build:  .venv\\Scripts\\pyinstaller.exe livetrans.spec --noconfirm --clean
Output: dist\\livetrans.exe

The NVIDIA CUDA runtime (~2 GB) is deliberately NOT embedded.  The exe finds
pip-installed cuBLAS/cuDNN DLLs next to itself (``cuda\\``, ``nvidia\\``), in the
source checkout's ``.venv`` or via ``LIVETRANS_CUDA_DIR``; otherwise it falls
back to CPU Whisper.
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH)

datas = [(str(ROOT / "assets"), "assets")]
datas += collect_data_files("faster_whisper")

binaries = collect_dynamic_libs("ctranslate2")

hiddenimports = [
    "pystray._win32",
    "_portaudiowpatch",
]

a = Analysis(
    [str(ROOT / "scripts" / "build_entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["torch", "transformers", "matplotlib", "pandas", "scipy", "IPython", "__main__"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="livetrans",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/livetrans.ico",
)
