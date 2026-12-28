# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller --onedir spec for Lọc Hình Ảnh Pro v4.2 Native Windows Desktop App."""

from __future__ import annotations

from PyInstaller.utils.hooks import collect_all, collect_submodules

datas = [
    ("frontend", "frontend"),
    ("backend/assets", "backend/assets"),
]
binaries = []
hiddenimports = [
    "keyring.backends.Windows",
    "win32ctypes",
    "win32ctypes.pywin32",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
]


def _safe_collect_all(pkg_name: str) -> None:
    try:
        pkg_datas, pkg_bins, pkg_hidden = collect_all(pkg_name)
        datas.extend(pkg_datas)
        binaries.extend(pkg_bins)
        hiddenimports.extend(pkg_hidden)
    except Exception as exc:
        print(f"[spec] Skipping collect_all({pkg_name}): {exc}")


def _safe_collect_submodules(pkg_name: str) -> None:
    try:
        hiddenimports.extend(collect_submodules(pkg_name))
    except Exception as exc:
        print(f"[spec] Skipping collect_submodules({pkg_name}): {exc}")


for _pkg in (
    "webview",
    "pythonnet",
    "clr_loader",
    "pillow_heif",
    "av",
    "google.genai",
    "keyring",
    "certifi",
):
    _safe_collect_all(_pkg)

for _sub in (
    "backend",
    "uvicorn",
    "fastapi",
    "starlette",
    "pydantic",
    "anyio",
    "httpx",
    "httpcore",
):
    _safe_collect_submodules(_sub)

# Deduplicate while preserving order
hiddenimports = list(dict.fromkeys(hiddenimports))

a = Analysis(
    ["desktop_app.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "scipy",
        "pytest",
        "playwright",
        "IPython",
        "notebook",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LocHinhAnhPro",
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
    icon="backend/assets/app_icon.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="LocHinhAnhPro",
)
