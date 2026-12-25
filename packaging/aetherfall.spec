# PyInstaller one-file build for Aetherfall.
#
#   pip install -e ".[packaging]"
#   pyinstaller packaging/aetherfall.spec
#
# Produces dist/aetherfall-<version>-<platform>[.exe] — a single
# executable with the game data and sound effects bundled inside.
# Build on the target OS (PyInstaller does not cross-compile): build
# the Windows .exe on Windows, the Linux binary on Linux.
#
# The version is read from the package, never hard-coded here, so the
# artifact name cannot drift from __version__ / pyproject.toml
# (guarded by tests/test_packaging.py and the version-agreement test
# in tests/test_community_docs.py).

import re
import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent

_init = (ROOT / "src" / "aetherfall" / "__init__.py").read_text(
    encoding="utf-8"
)
VERSION = re.search(r'^__version__ = "([^"]+)"', _init, re.MULTILINE).group(1)
PLATFORM = "windows" if sys.platform.startswith("win") else sys.platform

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    # Bundled at the same relative paths as the repo root;
    # aetherfall.resources.resource_root() resolves them under
    # sys._MEIPASS at runtime.
    datas=[
        (str(ROOT / "data"), "data"),
        (str(ROOT / "assets"), "assets"),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=f"aetherfall-{VERSION}-{PLATFORM}",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    # The game opens its own window; keep the console so --help,
    # --version and startup errors stay visible.
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
