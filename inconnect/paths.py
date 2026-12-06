"""Cross-platform path resolution for source and PyInstaller frozen builds."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "InConnect"


def is_frozen() -> bool:
    """Retorna True quando executado a partir de um executável empacotado (PyInstaller)."""
    return bool(getattr(sys, "frozen", False))


def get_bundle_dir() -> Path:
    """Diretório somente leitura com os assets empacotados (inconnect/ui, etc.)."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass).resolve()
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1].resolve()


def _dir_is_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".inconnect_write_test"
        probe.write_text("", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _os_app_data_dir() -> Path:
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP_NAME
    elif sys.platform.startswith("win"):
        local_app = os.getenv("LOCALAPPDATA")
        base = (Path(local_app) if local_app else Path.home() / "AppData" / "Local") / APP_NAME
    else:
        xdg = os.getenv("XDG_DATA_HOME")
        base = (Path(xdg) if xdg else Path.home() / ".local" / "share") / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base.resolve()


def get_data_dir() -> Path:
    """Diretório gravável para dados do usuário (.env, enviados.json, logs, perfil)."""
    if not is_frozen():
        return Path(__file__).resolve().parents[1].resolve()

    exe_path = Path(sys.executable).resolve()
    if sys.platform == "darwin" and ".app/Contents/MacOS" in exe_path.as_posix():
        return _os_app_data_dir()

    portable_dir = exe_path.parent
    if _dir_is_writable(portable_dir):
        return portable_dir

    return _os_app_data_dir()
