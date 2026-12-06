"""InConnect — Cross-platform minimalist desktop app (Windows, macOS, Linux)."""

from __future__ import annotations

import http.client
import logging
import os
import socket
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

from inconnect.paths import get_bundle_dir, get_data_dir

BUNDLE_DIR = get_bundle_dir()
DATA_DIR = get_data_dir()
LOGO_SVG_PATH = BUNDLE_DIR / "inconnect" / "ui" / "logo.svg"


def alocar_porta_local() -> int:
    """Aloca uma porta TCP livre exclusivamente em 127.0.0.1."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def criar_icone_svg(svg_path: Path) -> Any:
    """Renderiza o ícone vetorial do InConnect para janela e bandeja do sistema."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon, QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer

    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    if svg_path.exists():
        renderer = QSvgRenderer(str(svg_path))
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
    return QIcon(pixmap)


def _executar_self_test(marker_path: str | None = None) -> int:
    """Valida imports, assets empacotados, driver nativo do WebView e servidor local."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    import pandas  # noqa: F401
    from PySide6 import QtSvg, QtWebEngineCore, QtWebEngineWidgets, QtWidgets  # noqa: F401
    from PySide6.QtGui import QGuiApplication

    from inconnect import webview_driver  # noqa: F401
    from inconnect.engine import InConnectEngine
    from inconnect.server import InConnectServer
    from inconnect.webview_driver import QtWebViewDriver

    ui_dir = get_bundle_dir() / "inconnect" / "ui"
    for required in ("panel.html", "panel.css", "panel.js", "logo.svg"):
        asset = ui_dir / required
        if not asset.is_file():
            raise FileNotFoundError(f"Asset obrigatório ausente no pacote: {asset}")

    app = QGuiApplication.instance() or QGuiApplication(["InConnect"])
    _ = criar_icone_svg(LOGO_SVG_PATH)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        (tmp_path / "linkedin_network.csv").write_text(
            "NOME,LINK\nTeste,https://www.linkedin.com/in/teste/\n",
            encoding="utf-8",
        )
        engine = InConnectEngine(base_dir=tmp_path, cdp_port=None)
        server = InConnectServer(engine=engine)
        server.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
            try:
                conn.request("GET", f"/panel?boot={server.bootstrap_token}")
                resp = conn.getresponse()
                resp.read()
                if resp.status != 200:
                    raise RuntimeError(f"GET /panel retornou status inesperado: {resp.status}")
            finally:
                conn.close()
        finally:
            server.stop()
            logger = logging.getLogger("bot_linkedin")
            for handler in list(logger.handlers):
                handler.close()
                logger.removeHandler(handler)

    if marker_path:
        Path(marker_path).write_text("INCONNECT_SELF_TEST_OK\n", encoding="utf-8")
    if sys.stdout is not None:
        print("INCONNECT_SELF_TEST_OK")
    return 0


def main() -> int:
    if "--self-test" in sys.argv:
        marker_path: str | None = None
        if "--self-test-out" in sys.argv:
            idx = sys.argv.index("--self-test-out")
            if idx + 1 < len(sys.argv):
                marker_path = sys.argv[idx + 1]
        return _executar_self_test(marker_path)

    from PySide6.QtCore import QObject, Qt, QUrl, Signal
    from PySide6.QtGui import QAction, QColor
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import (
        QApplication,
        QFileDialog,
        QHBoxLayout,
        QLabel,
        QMainWindow,
        QMenu,
        QPushButton,
        QSplitter,
        QSystemTrayIcon,
        QVBoxLayout,
        QWidget,
    )

    from inconnect.engine import InConnectEngine
    from inconnect.server import InConnectServer
    from inconnect.webview_driver import QtWebViewDriver

    app = QApplication(sys.argv)
    app.setApplicationName("InConnect")
    app.setOrganizationName("InConnect")
    app.setQuitOnLastWindowClosed(False)

    app_icon = criar_icone_svg(LOGO_SVG_PATH)
    app.setWindowIcon(app_icon)

    class UiBridge(QObject):
        notify_signal = Signal(str, str, str)
        pick_csv_signal = Signal()

        def __init__(self) -> None:
            super().__init__()
            self._pick_event = threading.Event()
            self._picked_path: str | None = None

        def request_csv_from_thread(self) -> str | None:
            self._picked_path = None
            self._pick_event.clear()
            self.pick_csv_signal.emit()
            self._pick_event.wait(timeout=120)
            return self._picked_path

        def finish_csv_pick(self, path: str | None) -> None:
            self._picked_path = path
            self._pick_event.set()

    bridge = UiBridge()
    engine = InConnectEngine(
        base_dir=DATA_DIR,
        notify_callback=lambda t, m, lvl: bridge.notify_signal.emit(t, m, lvl),
    )
    server = InConnectServer(
        engine=engine,
        pick_csv_callback=bridge.request_csv_from_thread,
    )
    server.start()

    class InConnectWindow(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self._force_quit = False
            self.setWindowTitle("InConnect")
            self.setWindowIcon(app_icon)
            self.resize(1340, 840)
            self.setMinimumSize(960, 640)
            self.setStyleSheet(
                "QMainWindow { background-color: #0A0A0C; }"
                "QSplitter::handle { background-color: rgba(255, 255, 255, 0.08); width: 1px; }"
            )

            # Painel esquerdo (UI minimalista)
            self.panel_view = QWebEngineView(self)
            self.panel_view.setMinimumWidth(390)
            self.panel_view.page().setBackgroundColor(QColor("#0A0A0C"))
            self.panel_view.setUrl(QUrl(server.panel_url))

            # Painel direito (WebView persistente do LinkedIn)
            profile_dir = DATA_DIR / "perfil_inconnect_linkedin"
            profile_dir.mkdir(parents=True, exist_ok=True)
            self.linkedin_profile = QWebEngineProfile("inconnect_linkedin", self)
            self.linkedin_profile.setPersistentStoragePath(str(profile_dir / "storage"))
            self.linkedin_profile.setCachePath(str(profile_dir / "cache"))
            self.linkedin_profile.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
            )

            scrollbar_script = QWebEngineScript()
            scrollbar_script.setName("inconnect-dark-scrollbar")
            scrollbar_script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
            scrollbar_script.setWorldId(QWebEngineScript.ScriptWorldId.UserWorld)
            scrollbar_script.setRunsOnSubFrames(True)
            scrollbar_script.setSourceCode(
                """
                (function() {
                  if (document.getElementById('inconnect-scrollbar-style')) return;
                  const style = document.createElement('style');
                  style.id = 'inconnect-scrollbar-style';
                  style.textContent = `
                    *::-webkit-scrollbar { width: 8px; height: 8px; }
                    *::-webkit-scrollbar-track { background: #121215; }
                    *::-webkit-scrollbar-thumb { background: rgba(160, 160, 172, 0.35); border-radius: 999px; }
                    *::-webkit-scrollbar-thumb:hover { background: rgba(160, 160, 172, 0.55); }
                    *::-webkit-scrollbar-corner { background: #121215; }
                  `;
                  (document.head || document.documentElement).appendChild(style);
                })();
                """
            )
            self.linkedin_profile.scripts().insert(scrollbar_script)

            self.linkedin_page = QWebEnginePage(self.linkedin_profile, self)
            self.linkedin_page.setBackgroundColor(QColor("#0A0A0C"))
            self.linkedin_view = QWebEngineView(self)
            self.linkedin_view.setPage(self.linkedin_page)
            self.linkedin_view.setUrl(QUrl("https://www.linkedin.com/feed/"))

            right_container = QWidget(self)
            right_layout = QVBoxLayout(right_container)
            right_layout.setContentsMargins(0, 0, 0, 0)
            right_layout.setSpacing(0)

            nav_bar = QWidget(right_container)
            nav_bar.setFixedHeight(40)
            nav_bar.setStyleSheet(
                "background-color: #0E0E11;"
                "border-bottom: 1px solid rgba(255, 255, 255, 0.08);"
            )
            nav_layout = QHBoxLayout(nav_bar)
            nav_layout.setContentsMargins(14, 0, 14, 0)
            nav_layout.setSpacing(8)

            nav_title = QLabel("LinkedIn — Sessão integrada", nav_bar)
            nav_title.setStyleSheet(
                "color: #8E8E98; font-size: 12px; border: none; background: transparent;"
            )
            btn_style = (
                "QPushButton { color: #D4D4D8; background: rgba(255,255,255,0.04);"
                " border: 1px solid rgba(255,255,255,0.08); border-radius: 6px;"
                " padding: 4px 10px; font-size: 11.5px; }"
                "QPushButton:hover { background: rgba(255,255,255,0.09); color: #FFFFFF; }"
            )
            btn_reload = QPushButton("Recarregar", nav_bar)
            btn_reload.setStyleSheet(btn_style)
            btn_reload.clicked.connect(self.linkedin_view.reload)

            btn_feed = QPushButton("Ir para Feed", nav_bar)
            btn_feed.setStyleSheet(btn_style)
            btn_feed.clicked.connect(
                lambda: self.linkedin_view.setUrl(QUrl("https://www.linkedin.com/feed/"))
            )

            nav_layout.addWidget(nav_title)
            nav_layout.addStretch(1)
            nav_layout.addWidget(btn_feed)
            nav_layout.addWidget(btn_reload)

            right_layout.addWidget(nav_bar)
            right_layout.addWidget(self.linkedin_view, 1)

            splitter = QSplitter(Qt.Orientation.Horizontal, self)
            splitter.setChildrenCollapsible(False)
            splitter.addWidget(self.panel_view)
            splitter.addWidget(right_container)
            splitter.setSizes([450, 890])
            self.setCentralWidget(splitter)

            # Bandeja do sistema e notificações nativas (Windows, macOS e Linux)
            self.tray = QSystemTrayIcon(app_icon, self)
            self.tray.setToolTip("InConnect")
            tray_menu = QMenu(self)

            act_show = QAction("Abrir InConnect", self)
            act_show.triggered.connect(self.mostrar_janela)
            tray_menu.addAction(act_show)

            act_stop = QAction("Parar disparos", self)
            act_stop.triggered.connect(lambda: engine.parar())
            tray_menu.addAction(act_stop)

            tray_menu.addSeparator()

            act_quit = QAction("Sair", self)
            act_quit.triggered.connect(self.encerrar_app)
            tray_menu.addAction(act_quit)

            self.tray.setContextMenu(tray_menu)
            self.tray.activated.connect(self._on_tray_activated)
            if QSystemTrayIcon.isSystemTrayAvailable():
                self.tray.show()

        def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
            if reason in {
                QSystemTrayIcon.ActivationReason.Trigger,
                QSystemTrayIcon.ActivationReason.DoubleClick,
            }:
                self.mostrar_janela()

        def mostrar_janela(self) -> None:
            self.showNormal()
            self.raise_()
            self.activateWindow()

        def enviar_notificacao(self, titulo: str, mensagem: str, nivel: str) -> None:
            if not QSystemTrayIcon.isSystemTrayAvailable():
                return
            icon_map = {
                "warning": QSystemTrayIcon.MessageIcon.Warning,
                "error": QSystemTrayIcon.MessageIcon.Critical,
            }
            icon = icon_map.get(nivel, QSystemTrayIcon.MessageIcon.Information)
            self.tray.showMessage(titulo, mensagem, icon, 5000)

        def selecionar_csv(self) -> None:
            caminho, _ = QFileDialog.getOpenFileName(
                self,
                "Selecionar planilha de contatos",
                str(DATA_DIR),
                "Planilhas (*.xlsx *.csv *.ods *.tsv *.txt);;Excel (*.xlsx);;CSV / Texto (*.csv *.tsv *.txt);;LibreOffice Calc (*.ods)",
            )
            bridge.finish_csv_pick(caminho or None)

        def encerrar_app(self) -> None:
            self._force_quit = True
            engine.parar()
            server.stop()
            self.tray.hide()
            app.quit()

        def closeEvent(self, event: Any) -> None:  # noqa: N802
            if not self._force_quit and engine.is_running() and QSystemTrayIcon.isSystemTrayAvailable():
                event.ignore()
                self.hide()
                self.enviar_notificacao(
                    "InConnect em segundo plano",
                    "A cadência continua ativa na bandeja do sistema. Clique no ícone para reabrir.",
                    "info",
                )
                return
            self.encerrar_app()
            event.accept()

    window = InConnectWindow()
    engine.webview_driver = QtWebViewDriver(window.linkedin_page)
    bridge.notify_signal.connect(window.enviar_notificacao)
    bridge.pick_csv_signal.connect(window.selecionar_csv)
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
