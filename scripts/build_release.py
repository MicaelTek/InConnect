"""Cross-platform release builder for InConnect (Windows, macOS, Linux — x64 & ARM64)."""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
SVG_LOGO = ROOT_DIR / "inconnect" / "ui" / "logo.svg"
BUILD_DIR = ROOT_DIR / "build"
DIST_DIR = ROOT_DIR / "dist"
RELEASE_DIR = ROOT_DIR / "release"

PRESERVED_USER_ITEMS = (
    "user_data",
    "perfil_inconnect_linkedin",
    "enviados.json",
    "ui_settings.json",
    "logs",
    ".env",
    "linkedin_network.csv",
    "linkedin_network.xlsx",
)

EXCLUDED_MODULES = (
    "tkinter",
    "unittest",
    "PySide6.QtPdf",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
)


def detectar_target_padrao() -> str:
    if sys.platform.startswith("win"):
        os_name = "windows"
    elif sys.platform == "darwin":
        os_name = "macos"
    else:
        os_name = "linux"

    machine = platform.machine().lower()
    if machine in {"arm64", "aarch64"}:
        arch = "arm64"
    else:
        arch = "x64"
    return f"{os_name}-{arch}"


def _render_svg_png_bytes(svg_path: Path, size: int) -> bytes:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    _ = QGuiApplication.instance() or QGuiApplication(["icon-gen"])
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(str(svg_path))
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()

    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    data = bytes(buf.data())
    buf.close()
    return data


def gerar_icones(svg_path: Path, icons_dir: Path) -> tuple[Path, Path]:
    """Gera inconnect.ico (Windows) e inconnect.icns (macOS) diretamente do SVG."""
    icons_dir.mkdir(parents=True, exist_ok=True)
    ico_path = icons_dir / "inconnect.ico"
    icns_path = icons_dir / "inconnect.icns"

    # Windows multi-resolution PNG-in-ICO
    ico_sizes = (16, 32, 48, 64, 128, 256)
    png_entries = [(sz, _render_svg_png_bytes(svg_path, sz)) for sz in ico_sizes]

    header = struct.pack("<HHH", 0, 1, len(png_entries))
    offset = 6 + 16 * len(png_entries)
    directory = bytearray()
    payload = bytearray()
    for sz, png_bytes in png_entries:
        dim = 0 if sz >= 256 else sz
        directory.extend(
            struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png_bytes), offset)
        )
        payload.extend(png_bytes)
        offset += len(png_bytes)
    ico_path.write_bytes(header + bytes(directory) + bytes(payload))

    # macOS PNG-in-ICNS
    icns_specs = ((b"ic07", 128), (b"ic08", 256), (b"ic09", 512))
    chunks = bytearray()
    for tag, sz in icns_specs:
        png_bytes = _render_svg_png_bytes(svg_path, sz)
        chunks.extend(tag)
        chunks.extend(struct.pack(">I", 8 + len(png_bytes)))
        chunks.extend(png_bytes)
    icns_header = b"icns" + struct.pack(">I", 8 + len(chunks))
    icns_path.write_bytes(icns_header + bytes(chunks))

    return ico_path, icns_path


def executar_pyinstaller(ico_path: Path, icns_path: Path) -> Path:
    ui_dir = ROOT_DIR / "inconnect" / "ui"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        "InConnect",
        "--add-data",
        f"{ui_dir}{os.pathsep}inconnect/ui",
    ]

    if sys.platform.startswith("win"):
        cmd.extend(["--icon", str(ico_path)])
    elif sys.platform == "darwin":
        cmd.extend(["--icon", str(icns_path)])

    for mod in EXCLUDED_MODULES:
        cmd.extend(["--exclude-module", mod])

    cmd.append(str(ROOT_DIR / "inconnect_app.py"))

    print("Executando PyInstaller:", " ".join(cmd))
    subprocess.run(cmd, cwd=str(ROOT_DIR), check=True, shell=False)

    if sys.platform == "darwin":
        app_bundle = DIST_DIR / "InConnect.app"
        if not app_bundle.exists():
            raise FileNotFoundError(f"Bundle macOS não gerado: {app_bundle}")
        return app_bundle

    out_dir = DIST_DIR / "InConnect"
    if not out_dir.exists():
        raise FileNotFoundError(f"Diretório de saída não gerado: {out_dir}")

    return out_dir


def localizar_executavel(artifact_path: Path) -> Path:
    if sys.platform.startswith("win"):
        return artifact_path / "InConnect.exe"
    if sys.platform == "darwin":
        return artifact_path / "Contents" / "MacOS" / "InConnect"
    return artifact_path / "InConnect"


def validar_executavel(exe_path: Path) -> None:
    if not exe_path.is_file():
        raise FileNotFoundError(f"Executável compilado não encontrado: {exe_path}")

    with tempfile.TemporaryDirectory() as tmpdir:
        marker = Path(tmpdir) / "self_test_marker.txt"
        print(f"Validando executável compilado ({exe_path.name} --self-test)...")
        proc = subprocess.run(
            [str(exe_path), "--self-test", "--self-test-out", str(marker)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            shell=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Self-test falhou (exit {proc.returncode}):\n"
                f"STDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
            )
        if not marker.is_file() or "INCONNECT_SELF_TEST_OK" not in marker.read_text(
            encoding="utf-8"
        ):
            raise RuntimeError("Marker INCONNECT_SELF_TEST_OK não confirmado pelo executável.")
    print("Self-test do executável aprovado: INCONNECT_SELF_TEST_OK")


def empacotar_zip(artifact_path: Path, target: str) -> tuple[Path, Path]:
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = RELEASE_DIR / f"InConnect-{target}.zip"
    if zip_path.exists():
        zip_path.unlink()

    if sys.platform == "darwin":
        subprocess.run(
            [
                "ditto",
                "-c",
                "-k",
                "--sequesterRsrc",
                "--keepParent",
                str(artifact_path),
                str(zip_path),
            ],
            check=True,
            shell=False,
        )
    elif sys.platform.startswith("linux") and shutil.which("zip"):
        subprocess.run(
            ["zip", "-r", "-y", str(zip_path), artifact_path.name],
            cwd=str(artifact_path.parent),
            check=True,
            shell=False,
        )
    else:
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            base_parent = artifact_path.parent
            for file_path in sorted(artifact_path.rglob("*")):
                if file_path.is_file():
                    arcname = file_path.relative_to(base_parent).as_posix()
                    zf.write(file_path, arcname)

    sha256 = hashlib.sha256()
    with zip_path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            sha256.update(chunk)
    digest = sha256.hexdigest()

    sha_path = RELEASE_DIR / f"InConnect-{target}.zip.sha256"
    sha_path.write_text(f"{digest}  {zip_path.name}\n", encoding="utf-8")
    size_mb = zip_path.stat().st_size / (1024 * 1024)
    print(f"Pacote gerado: {zip_path.name} ({size_mb:.1f} MB) | SHA-256: {digest}")
    return zip_path, sha_path


def _backup_user_data(dist_folder: Path, backup_dir: Path) -> list[str]:
    """Move dados locais do usuário antes do PyInstaller para não perdê-los nem incluí-los no ZIP."""
    moved: list[str] = []
    if not dist_folder.is_dir():
        return moved
    backup_dir.mkdir(parents=True, exist_ok=True)
    for name in PRESERVED_USER_ITEMS:
        src = dist_folder / name
        if src.exists():
            shutil.move(str(src), str(backup_dir / name))
            moved.append(name)
    return moved


def _restore_user_data(dist_folder: Path, backup_dir: Path, moved: list[str]) -> None:
    """Restaura dados locais do usuário em dist/InConnect/user_data/ após gerar o ZIP limpo."""
    if not moved or not dist_folder.is_dir():
        return
    user_data_dir = dist_folder / "user_data"
    if "user_data" in moved:
        src_ud = backup_dir / "user_data"
        if src_ud.exists() and not user_data_dir.exists():
            shutil.move(str(src_ud), str(user_data_dir))
    user_data_dir.mkdir(parents=True, exist_ok=True)
    for name in moved:
        if name == "user_data":
            continue
        src = backup_dir / name
        dst = user_data_dir / name
        if src.exists() and not dst.exists():
            shutil.move(str(src), str(dst))


def verificar_webengine_disponivel() -> None:
    """Garante falha rápida caso o wheel do QtWebEngine não esteja disponível no Python atual."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6 import QtWebEngineCore, QtWebEngineWidgets  # noqa: F401
    except Exception as exc:
        raise RuntimeError(
            "PySide6.QtWebEngineWidgets não está disponível neste ambiente Python "
            f"({platform.system()} {platform.machine()}): {exc}"
        ) from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Compila e empacota o InConnect.")
    parser.add_argument(
        "--target",
        default=detectar_target_padrao(),
        help="Identificador do alvo (ex.: windows-x64, macos-arm64, linux-x64).",
    )
    parser.add_argument(
        "--skip-zip",
        action="store_true",
        help="Compila e valida sem gerar o arquivo .zip final.",
    )
    args = parser.parse_args()

    verificar_webengine_disponivel()
    ico_path, icns_path = gerar_icones(SVG_LOGO, BUILD_DIR / "icons")
    with tempfile.TemporaryDirectory(prefix="inconnect_user_backup_") as backup_tmp:
        backup_dir = Path(backup_tmp)
        local_dist_dir = DIST_DIR / "InConnect"
        moved_items = (
            _backup_user_data(local_dist_dir, backup_dir)
            if not sys.platform == "darwin"
            else []
        )
        try:
            artifact_path = executar_pyinstaller(ico_path, icns_path)
            exe_path = localizar_executavel(artifact_path)
            validar_executavel(exe_path)

            if not args.skip_zip:
                empacotar_zip(artifact_path, args.target)
        finally:
            if moved_items and local_dist_dir.is_dir():
                _restore_user_data(local_dist_dir, backup_dir, moved_items)
            shutil.rmtree(BUILD_DIR, ignore_errors=True)
            (ROOT_DIR / "InConnect.spec").unlink(missing_ok=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
