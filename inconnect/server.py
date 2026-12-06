"""Localhost-only BFF HTTP server for InConnect UI panel."""

from __future__ import annotations

import html
import json
import secrets
import threading
import time
from collections import deque
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from inconnect.engine import InConnectEngine
from inconnect.paths import get_bundle_dir

UI_DIR = get_bundle_dir() / "inconnect" / "ui"
MAX_JSON_BODY_BYTES = 64 * 1024

CSP_HEADER = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "frame-ancestors 'none'"
)


class InConnectServer:
    """Servidor HTTP local (127.0.0.1) com sessão HttpOnly, CSRF e CSP estrito."""

    def __init__(
        self,
        engine: InConnectEngine,
        pick_csv_callback: Callable[[], str | None] | None = None,
    ) -> None:
        self.engine = engine
        self.pick_csv_callback = pick_csv_callback

        # TODO(security): Local desktop loopback server uses HTTP on 127.0.0.1 only
        # (never bound to 0.0.0.0 or exposed externally) with per-instance random tokens.
        self.bootstrap_token = secrets.token_hex(24)
        self.session_id = secrets.token_hex(32)
        self.csrf_token = secrets.token_hex(32)

        self._rate_lock = threading.Lock()
        self._request_times: deque[float] = deque()

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), self._build_handler())
        self._httpd.daemon_threads = True
        self.port: int = int(self._httpd.server_address[1])
        self._thread: threading.Thread | None = None

    @property
    def panel_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/panel?boot={self.bootstrap_token}"

    def start(self) -> None:
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            name="inconnect-http",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()

    def _check_rate_limit(self) -> bool:
        agora = time.monotonic()
        with self._rate_lock:
            while self._request_times and agora - self._request_times[0] > 10.0:
                self._request_times.popleft()
            if len(self._request_times) >= 160:
                return False
            self._request_times.append(agora)
            return True

    def _build_handler(self) -> type[BaseHTTPRequestHandler]:
        server_ref = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_security_headers(self) -> None:
                self.send_header("Content-Security-Policy", CSP_HEADER)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Cache-Control", "no-store")
                self.send_header(
                    "Permissions-Policy",
                    "camera=(), microphone=(), geolocation=()",
                )

            def _send_bytes(
                self,
                status: int,
                body: bytes,
                content_type: str,
                extra_headers: list[tuple[str, str]] | None = None,
            ) -> None:
                self.send_response(status)
                self._send_security_headers()
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.close_connection = True
                if extra_headers:
                    for key, val in extra_headers:
                        self.send_header(key, val)
                self.end_headers()
                self.wfile.write(body)

            def _send_json(self, status: int, data: dict[str, Any]) -> None:
                payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self._send_bytes(status, payload, "application/json; charset=utf-8")

            def _has_valid_session(self) -> bool:
                raw_cookie = self.headers.get("Cookie", "")
                if not raw_cookie:
                    return False
                jar = cookies.SimpleCookie()
                try:
                    jar.load(raw_cookie)
                except cookies.CookieError:
                    return False
                morsel = jar.get("inconnect_sid")
                if morsel is None:
                    return False
                return secrets.compare_digest(morsel.value, server_ref.session_id)

            def _has_valid_csrf(self) -> bool:
                token = self.headers.get("X-CSRF-Token", "")
                return bool(token) and secrets.compare_digest(token, server_ref.csrf_token)

            def _read_json_body(self) -> dict[str, Any]:
                length_raw = self.headers.get("Content-Length", "0")
                try:
                    length = int(length_raw)
                except ValueError:
                    raise ValueError("Content-Length inválido.")
                if length < 0 or length > MAX_JSON_BODY_BYTES:
                    raise ValueError("Corpo da requisição excede o limite permitido.")
                if length == 0:
                    return {}
                raw = self.rfile.read(length)
                parsed = json.loads(raw.decode("utf-8"))
                if not isinstance(parsed, dict):
                    raise ValueError("Payload JSON deve ser um objeto.")
                return parsed

            def do_GET(self) -> None:  # noqa: N802
                if not server_ref._check_rate_limit():
                    self._send_json(429, {"error": "Muitas requisições locais."})
                    return

                parsed = urlparse(self.path)
                route = parsed.path

                if route == "/panel":
                    qs = parse_qs(parsed.query)
                    boot = (qs.get("boot") or [""])[0]
                    is_boot = bool(boot) and secrets.compare_digest(
                        boot, server_ref.bootstrap_token
                    )
                    if not (is_boot or self._has_valid_session()):
                        self._send_json(403, {"error": "Acesso não autorizado."})
                        return

                    html_text = (UI_DIR / "panel.html").read_text(encoding="utf-8")
                    html_rendered = html_text.replace(
                        "__CSRF_TOKEN__",
                        html.escape(server_ref.csrf_token, quote=True),
                    )
                    extra = [
                        (
                            "Set-Cookie",
                            f"inconnect_sid={server_ref.session_id}; Path=/; HttpOnly; SameSite=Strict",
                        )
                    ]
                    self._send_bytes(
                        200,
                        html_rendered.encode("utf-8"),
                        "text/html; charset=utf-8",
                        extra_headers=extra,
                    )
                    return

                if route == "/panel.css":
                    data = (UI_DIR / "panel.css").read_bytes()
                    self._send_bytes(200, data, "text/css; charset=utf-8")
                    return

                if route == "/panel.js":
                    data = (UI_DIR / "panel.js").read_bytes()
                    self._send_bytes(200, data, "application/javascript; charset=utf-8")
                    return

                if route == "/logo.svg":
                    data = (UI_DIR / "logo.svg").read_bytes()
                    self._send_bytes(200, data, "image/svg+xml")
                    return

                if route == "/api/state":
                    if not self._has_valid_session():
                        self._send_json(403, {"error": "Sessão inválida."})
                        return
                    self._send_json(200, server_ref.engine.get_snapshot())
                    return

                self._send_json(404, {"error": "Recurso não encontrado."})

            def do_POST(self) -> None:  # noqa: N802
                if not server_ref._check_rate_limit():
                    self._send_json(429, {"error": "Muitas requisições locais."})
                    return

                if not (self._has_valid_session() and self._has_valid_csrf()):
                    self._send_json(403, {"error": "Token de sessão ou CSRF inválido."})
                    return

                route = urlparse(self.path).path
                try:
                    body = self._read_json_body()
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                    return

                try:
                    if route == "/api/settings":
                        snapshot = server_ref.engine.atualizar_configuracoes(body)
                        self._send_json(200, {"ok": True, "state": snapshot})
                        return

                    if route == "/api/sync-sheet":
                        url = body.get("sheet_url")
                        snapshot = server_ref.engine.sincronizar_planilha(
                            str(url) if url is not None else None
                        )
                        self._send_json(200, {"ok": True, "state": snapshot})
                        return

                    if route == "/api/pick-csv":
                        if server_ref.pick_csv_callback is None:
                            self._send_json(
                                400,
                                {"error": "Seletor nativo de arquivos indisponível."},
                            )
                            return
                        escolhido = server_ref.pick_csv_callback()
                        if not escolhido:
                            self._send_json(
                                200,
                                {
                                    "ok": True,
                                    "cancelled": True,
                                    "state": server_ref.engine.get_snapshot(),
                                },
                            )
                            return
                        snapshot = server_ref.engine.definir_arquivo_csv(escolhido)
                        self._send_json(200, {"ok": True, "cancelled": False, "state": snapshot})
                        return

                    if route == "/api/generate-template":
                        provider = str(body.get("ai_provider", "")).strip().lower()
                        contexto = str(body.get("ai_context", "")).strip()
                        sugestao = server_ref.engine.gerar_template_com_ia(provider, contexto)
                        self._send_json(
                            200,
                            {
                                "ok": True,
                                "template": sugestao,
                                "state": server_ref.engine.get_snapshot(),
                            },
                        )
                        return

                    if route == "/api/start":
                        snapshot = server_ref.engine.iniciar()
                        self._send_json(200, {"ok": True, "state": snapshot})
                        return

                    if route == "/api/stop":
                        snapshot = server_ref.engine.parar()
                        self._send_json(200, {"ok": True, "state": snapshot})
                        return

                    self._send_json(404, {"error": "Endpoint não encontrado."})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})

            def _reject_method(self) -> None:
                self._send_json(405, {"error": "Método HTTP não permitido."})

            do_PUT = _reject_method  # noqa: N815
            do_DELETE = _reject_method  # noqa: N815
            do_PATCH = _reject_method  # noqa: N815
            do_OPTIONS = _reject_method  # noqa: N815
            do_TRACE = _reject_method  # noqa: N815

        return Handler
