import http.client
import json
import logging
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bot_linkedin
from inconnect import ai_providers, paths, webview_driver
from inconnect.engine import (
    ALLOWED_CADENCE_MINUTES,
    InConnectEngine,
    calcular_espera_segundos,
    clamp_daily_limit,
)
from inconnect.server import InConnectServer


class TestInConnectCore(unittest.TestCase):
    def test_contar_enviados_hoje(self):
        agora = datetime.now(timezone.utc)
        ontem = agora - timedelta(days=2)
        estado = {
            "https://www.linkedin.com/in/a/": {
                "nome": "A",
                "status": bot_linkedin.STATUS_SENT_WITH_NOTE,
                "updated_at": agora.isoformat(),
                "details": "",
            },
            "https://www.linkedin.com/in/b/": {
                "nome": "B",
                "status": bot_linkedin.STATUS_SENT_WITHOUT_NOTE,
                "updated_at": agora.isoformat(),
                "details": "",
            },
            "https://www.linkedin.com/in/c/": {
                "nome": "C",
                "status": bot_linkedin.STATUS_ERROR,
                "updated_at": agora.isoformat(),
                "details": "",
            },
            "https://www.linkedin.com/in/d/": {
                "nome": "D",
                "status": bot_linkedin.STATUS_SENT_WITH_NOTE,
                "updated_at": ontem.isoformat(),
                "details": "",
            },
        }
        hoje_local = datetime.now().astimezone().date()
        self.assertEqual(bot_linkedin.contar_enviados_hoje(estado, ref_date=hoje_local), 2)
        self.assertEqual(
            bot_linkedin.contar_enviados_hoje(estado, ref_date=date(2000, 1, 1)), 0
        )

    def test_clamp_daily_limit_e_cadencia(self):
        self.assertEqual(clamp_daily_limit(0), 1)
        self.assertEqual(clamp_daily_limit(-5), 1)
        self.assertEqual(clamp_daily_limit(7), 7)
        self.assertEqual(clamp_daily_limit(50), 10)
        self.assertEqual(clamp_daily_limit("invalid"), 10)

        espera_cont = calcular_espera_segundos(0)
        self.assertGreaterEqual(espera_cont, 30.0)
        self.assertLessEqual(espera_cont, 55.0)

        espera_1h = calcular_espera_segundos(60)
        self.assertGreaterEqual(espera_1h, 3600 * 0.92)
        self.assertLessEqual(espera_1h, 3600 * 1.08)

    def test_ai_provider_allowlist_e_sanitizacao(self):
        with self.assertRaises(ValueError):
            ai_providers.executar_prompt_cli("rm -rf /", "oi")
        with self.assertRaises(ValueError):
            ai_providers.executar_prompt_cli("none", "oi")

        limpo = ai_providers.limpar_saida_ia('```text\n"Olá, {primeiro_nome}! Vamos conectar."\n```')
        self.assertEqual(limpo, "Olá, {primeiro_nome}! Vamos conectar.")

        with patch.object(
            ai_providers,
            "executar_prompt_cli",
            return_value="Vamos trocar ideias sobre engenharia!",
        ):
            tpl = ai_providers.gerar_template_ia("agy", "pós")
            self.assertIn("{primeiro_nome}", tpl)
            self.assertLessEqual(len(tpl), 280)

        cmd_agy = ai_providers._montar_comando_seguro("agy", "agy.exe", "teste")
        self.assertIn("--disable-slash-commands", cmd_agy)
        self.assertNotIn("--effort", cmd_agy)

    def test_engine_registra_erro_ao_falhar_geracao_ia(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            engine = InConnectEngine(base_dir=base, cdp_port=None)
            try:
                with patch.object(
                    ai_providers,
                    "gerar_template_ia",
                    side_effect=TimeoutError("timeout simulado"),
                ):
                    with self.assertRaises(TimeoutError):
                        engine.gerar_template_com_ia("agy", "contexto")
                logs = engine.get_snapshot()["logs"]
                self.assertTrue(
                    any(e["level"] == "error" and "timeout simulado" in e["message"] for e in logs)
                )
            finally:
                logger = logging.getLogger("bot_linkedin")
                for handler in list(logger.handlers):
                    handler.close()
                    logger.removeHandler(handler)

    def test_frontend_js_sem_apis_inseguras(self):
        js_path = Path(__file__).resolve().parents[1] / "inconnect" / "ui" / "panel.js"
        js_code = js_path.read_text(encoding="utf-8")
        proibidos = (
            "innerHTML",
            "outerHTML",
            "insertAdjacentHTML",
            "document.write",
            "localStorage",
            "sessionStorage",
            "alert(",
            "confirm(",
            "prompt(",
        )
        for termo in proibidos:
            self.assertNotIn(termo, js_code, f"Uso proibido encontrado em panel.js: {termo}")

        css_path = Path(__file__).resolve().parents[1] / "inconnect" / "ui" / "panel.css"
        css_code = css_path.read_text(encoding="utf-8")
        self.assertIn("color-scheme: dark;", css_code)
        self.assertIn("*::-webkit-scrollbar-track", css_code)

    def test_paths_e_logger_sem_stdout(self):
        self.assertFalse(paths.is_frozen())
        self.assertTrue((paths.get_bundle_dir() / "inconnect" / "ui" / "panel.html").is_file())
        self.assertEqual(paths.get_data_dir(), Path(__file__).resolve().parents[1].resolve())

        with tempfile.TemporaryDirectory() as tmpdir:
            logger = logging.getLogger("bot_linkedin")
            for handler in list(logger.handlers):
                handler.close()
                logger.removeHandler(handler)
            try:
                with patch.object(sys, "stdout", None):
                    cfg_logger = bot_linkedin.configurar_logger(Path(tmpdir))
                    cfg_logger.info("Log seguro sem stdout")
                    self.assertEqual(len(cfg_logger.handlers), 1)
            finally:
                for handler in list(logger.handlers):
                    handler.close()
                    logger.removeHandler(handler)

    def test_webview_driver_fluxos_conexao_e_bloqueio(self):
        class FakeDriver:
            def __init__(self, url: str, responses: list):
                self._url = url
                self._responses = list(responses)

            def get_url(self) -> str:
                return self._url

            def run_js(self, _script: str):
                return self._responses.pop(0) if self._responses else None

        # 1. Bloqueio por redirecionamento de login
        drv_login = FakeDriver("https://www.linkedin.com/login", [])
        self.assertIsNotNone(webview_driver.verificar_bloqueio_webview(drv_login))

        # 2. Perfil já pendente
        drv_pending = FakeDriver(
            "https://www.linkedin.com/in/alguem/",
            ["perfil normal", "pending"],
        )
        with patch("inconnect.webview_driver.time.sleep", return_value=None):
            status, manter, _ = webview_driver.tentar_conectar_webview(
                drv_pending, "Alguém", True, "Olá, {primeiro_nome}!"
            )
        self.assertEqual(status, bot_linkedin.STATUS_ALREADY_CONNECTED_OR_PENDING)
        self.assertTrue(manter)

        # 3. Fluxo com nota personalizada
        drv_note = FakeDriver(
            "https://www.linkedin.com/in/maria/",
            [
                "perfil normal",     # verificar_bloqueio inicial
                "clicked_connect",   # step1 clicou Conectar
                "perfil normal",     # verificar_bloqueio pós-clique
                True,                # clicou Adicionar nota
                "perfil normal",     # verificar_bloqueio após abrir nota
                True,                # preencheu textarea
                True,                # clicou Enviar
            ],
        )
        with patch("inconnect.webview_driver.time.sleep", return_value=None):
            status, manter, _ = webview_driver.tentar_conectar_webview(
                drv_note, "Maria", True, "Olá, {primeiro_nome}!"
            )
        self.assertEqual(status, bot_linkedin.STATUS_SENT_WITH_NOTE)
        self.assertTrue(manter)

        # 4. Sem fallback (padrão): não envia sem nota se Adicionar nota falhar
        drv_no_fallback = FakeDriver(
            "https://www.linkedin.com/in/joao/",
            [
                "perfil normal",     # verificar_bloqueio inicial
                "clicked_connect",   # step1 clicou Conectar
                "perfil normal",     # verificar_bloqueio pós-clique
                False,               # Adicionar nota indisponível
                True,                # fechou modal
            ],
        )
        with patch("inconnect.webview_driver.time.sleep", return_value=None):
            status, manter, detalhe = webview_driver.tentar_conectar_webview(
                drv_no_fallback, "João", True, "Olá, {primeiro_nome}!", permitir_fallback_sem_nota=False
            )
        self.assertEqual(status, bot_linkedin.STATUS_UNAVAILABLE)
        self.assertFalse(manter)
        self.assertIn("desligado", detalhe.lower())

        # 5. Fallback explícito habilitado: envia sem nota
        drv_fallback = FakeDriver(
            "https://www.linkedin.com/in/joao/",
            [
                "perfil normal",     # verificar_bloqueio inicial
                "clicked_connect",   # clicou Conectar
                "perfil normal",     # verificar_bloqueio pós-clique
                False,               # Adicionar nota indisponível
                True,                # clicou Enviar sem nota
            ],
        )
        with patch("inconnect.webview_driver.time.sleep", return_value=None):
            status, manter, detalhe = webview_driver.tentar_conectar_webview(
                drv_fallback, "João", True, "Olá, {primeiro_nome}!", permitir_fallback_sem_nota=True
            )
        self.assertEqual(status, bot_linkedin.STATUS_SENT_WITHOUT_NOTE)
        self.assertFalse(manter)
        self.assertIn("fallback", detalhe.lower())


class TestInConnectServerSecurity(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        base = Path(self.tmpdir.name)
        (base / "linkedin_network.csv").write_text(
            "NOME,LINK\nAna Silva,https://www.linkedin.com/in/ana-silva/\n",
            encoding="utf-8",
        )
        self.engine = InConnectEngine(base_dir=base, cdp_port=None)
        self.server = InConnectServer(engine=self.engine)
        self.server.start()
        self.base_url = f"http://127.0.0.1:{self.server.port}"

    def tearDown(self):
        self.server.stop()
        logger = logging.getLogger("bot_linkedin")
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)
        self.tmpdir.cleanup()

    def _request(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            data = resp.read()
            hdrs = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, hdrs, data
        finally:
            conn.close()

    def test_headers_csp_e_fluxo_sessao_csrf(self):
        # 1. /panel sem boot token deve retornar 403
        status, _, _ = self._request("GET", "/panel")
        self.assertEqual(status, 403)

        # 2. /panel com boot token válido retorna HTML + Set-Cookie HttpOnly + headers estritos
        status, hdrs, _ = self._request(
            "GET", f"/panel?boot={self.server.bootstrap_token}"
        )
        self.assertEqual(status, 200)
        csp = hdrs.get("content-security-policy", "")
        self.assertIn("default-src 'self'", csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertNotIn("unsafe-eval", csp)
        self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
        self.assertEqual(hdrs.get("x-frame-options"), "DENY")
        self.assertEqual(hdrs.get("cache-control"), "no-store")

        set_cookie = hdrs.get("set-cookie", "")
        self.assertIn("inconnect_sid=", set_cookie)
        self.assertIn("HttpOnly", set_cookie)
        self.assertIn("SameSite=Strict", set_cookie)
        cookie_pair = set_cookie.split(";", 1)[0]

        # 3. POST /api/settings sem CSRF deve retornar 403
        status_csrf, _, _ = self._request(
            "POST",
            "/api/settings",
            body=json.dumps({"daily_limit": 5}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Cookie": cookie_pair},
        )
        self.assertEqual(status_csrf, 403)

        # 4. POST /api/settings com Cookie + CSRF válido aplica clamp 1..10
        status_ok, _, data_ok = self._request(
            "POST",
            "/api/settings",
            body=json.dumps({"daily_limit": 99, "cadence_minutes": 120}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Cookie": cookie_pair,
                "X-CSRF-Token": self.server.csrf_token,
            },
        )
        self.assertEqual(status_ok, 200)
        payload = json.loads(data_ok.decode("utf-8"))
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["state"]["settings"]["daily_limit"], 10)
        self.assertEqual(payload["state"]["settings"]["cadence_minutes"], 120)
        self.assertIn(120, ALLOWED_CADENCE_MINUTES)

        # 5. Provedor de IA inválido é rejeitado com 400
        status_bad_ai, _, _ = self._request(
            "POST",
            "/api/settings",
            body=json.dumps({"ai_provider": "bash"}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Cookie": cookie_pair,
                "X-CSRF-Token": self.server.csrf_token,
            },
        )
        self.assertEqual(status_bad_ai, 400)


if __name__ == "__main__":
    unittest.main()
