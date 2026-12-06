"""Cross-platform path resolution for source and PyInstaller frozen builds."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "InConnect"

LEGACY_DATA_ITEMS: tuple[str, ...] = (
    "perfil_inconnect_linkedin",
    "enviados.json",
    "ui_settings.json",
    "logs",
    ".env",
    "linkedin_network.csv",
    "linkedin_network.xlsx",
)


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


def migrar_dados_legados(legacy_root: Path, target_data_dir: Path) -> None:
    """Move arquivos legados soltos na pasta pai para dentro de user_data/ sem sobrescrever."""
    if not legacy_root.is_dir():
        return
    if legacy_root.resolve() == target_data_dir.resolve():
        return

    found = [name for name in LEGACY_DATA_ITEMS if (legacy_root / name).exists()]
    if not found:
        return

    target_data_dir.mkdir(parents=True, exist_ok=True)
    for name in found:
        src = legacy_root / name
        dst = target_data_dir / name
        if src.exists() and not dst.exists():
            try:
                shutil.move(str(src), str(dst))
            except OSError:
                pass


def get_data_dir() -> Path:
    """Diretório gravável para dados do usuário (concentrado em user_data/)."""
    if not is_frozen():
        project_root = Path(__file__).resolve().parents[1].resolve()
        data_dir = project_root / "user_data"
        migrar_dados_legados(project_root, data_dir)
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir.resolve()

    exe_path = Path(sys.executable).resolve()
    if sys.platform == "darwin" and ".app/Contents/MacOS" in exe_path.as_posix():
        return _os_app_data_dir()

    portable_dir = exe_path.parent
    portable_data = portable_dir / "user_data"
    if _dir_is_writable(portable_data):
        migrar_dados_legados(portable_dir, portable_data)
        return portable_data.resolve()

    return _os_app_data_dir()
