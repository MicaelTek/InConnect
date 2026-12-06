import http.client
import json
import logging
import sys
import tempfile
import unittest
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from inconnect import ai_providers, core as bot_linkedin, paths, spreadsheets, webview_driver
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
        self.assertEqual(
            paths.get_data_dir(),
            (Path(__file__).resolve().parents[1] / "user_data").resolve(),
        )

        with tempfile.TemporaryDirectory() as mig_tmp:
            legacy_root = Path(mig_tmp)
            (legacy_root / "ui_settings.json").write_text('{"daily_limit": 5}', encoding="utf-8")
            target_ud = legacy_root / "user_data"
            paths.migrar_dados_legados(legacy_root, target_ud)
            self.assertFalse((legacy_root / "ui_settings.json").exists())
            self.assertTrue((target_ud / "ui_settings.json").is_file())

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


class TestSpreadsheetCompatibilityAndSecurity(unittest.TestCase):
    def _build_zip(self, path: Path, entries: dict[str, bytes | str]) -> Path:
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for name, content in entries.items():
                data = content.encode("utf-8") if isinstance(content, str) else content
                zf.writestr(name, data)
        return path

    def test_xlsx_multisheet_banner_hyperlinks_e_formula(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            xlsx_path = Path(tmpdir) / "turma_2026.xlsx"
            self._build_zip(
                xlsx_path,
                {
                    "xl/workbook.xml": """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>
    <sheet name="Instrucoes" sheetId="1" r:id="rId1"/>
    <sheet name="Participantes" sheetId="2" r:id="rId2"/>
  </sheets>
</workbook>""",
                    "xl/_rels/workbook.xml.rels": """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Target="worksheets/sheet2.xml"/>
</Relationships>""",
                    "xl/sharedStrings.xml": """<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <si><t>Lista Oficial - Evento 2026</t></si>
  <si><t>Contato</t></si>
  <si><t>Rede Social</t></si>
  <si><r><t xml:space="preserve">Ana </t></r><r><t>Beatriz</t></r><rPh sb="0" eb="1"><t>IGNORAR</t></rPh></si>
  <si><t>Ver perfil</t></si>
  <si><t>Carlos Eduardo</t></si>
  <si><t>LinkedIn</t></si>
</sst>""",
                    "xl/worksheets/sheet1.xml": """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1"><c r="A1" t="inlineStr"><is><t>Leia as instrucoes antes de usar</t></is></c></row>
  </sheetData>
</worksheet>""",
                    "xl/worksheets/sheet2.xml": """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
           xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheetData>
    <row r="1"><c r="A1" t="s"><v>0</v></c></row>
    <row r="3"><c r="A3" t="s"><v>1</v></c><c r="C3" t="s"><v>2</v></c></row>
    <row r="4"><c r="A4" t="s"><v>3</v></c><c r="C4" t="s"><v>4</v></c></row>
    <row r="5"><c r="A5" t="s"><v>5</v></c><c r="C5" t="str"><f>HYPERLINK("https://www.linkedin.com/in/carlos-eduardo/", "LinkedIn")</f><v>LinkedIn</v></c></row>
  </sheetData>
  <hyperlinks>
    <hyperlink ref="C4" r:id="rLink1"/>
  </hyperlinks>
</worksheet>""",
                    "xl/worksheets/_rels/sheet2.xml.rels": """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rLink1" Target="https://www.linkedin.com/in/ana-beatriz-demo/" TargetMode="External"/>
</Relationships>""",
                },
            )

            df = bot_linkedin.carregar_planilha(xlsx_path)
            col_nome, col_link = bot_linkedin.detectar_colunas(df)
            self.assertEqual(col_nome, "Contato")
            self.assertEqual(col_link, "Rede Social")
            candidatos, stats = bot_linkedin.preparar_candidatos(df, col_nome, col_link, {})
            self.assertEqual(stats["pendentes"], 2)
            self.assertEqual(candidatos[0]["nome"], "Ana Beatriz")
            self.assertEqual(candidatos[0]["url"], "https://www.linkedin.com/in/ana-beatriz-demo/")
            self.assertEqual(candidatos[1]["nome"], "Carlos Eduardo")
            self.assertEqual(candidatos[1]["url"], "https://www.linkedin.com/in/carlos-eduardo/")

    def test_xlsx_coluna_unica_nome_com_hiperlink(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            xlsx_path = Path(tmpdir) / "nomes_clicaveis.xlsx"
            self._build_zip(
                xlsx_path,
                {
                    "xl/worksheets/sheet1.xml": """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
           xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheetData>
    <row r="1"><c r="A1" t="inlineStr"><is><t>Participante</t></is></c></row>
    <row r="2"><c r="A2" t="inlineStr"><is><t>Marina Costa</t></is></c></row>
  </sheetData>
  <hyperlinks>
    <hyperlink ref="A2" r:id="rId1"/>
  </hyperlinks>
</worksheet>""",
                    "xl/worksheets/_rels/sheet1.xml.rels": """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Target="https://www.linkedin.com/in/marina-costa/" TargetMode="External"/>
</Relationships>""",
                },
            )
            df = bot_linkedin.carregar_planilha(xlsx_path)
            col_nome, col_link = bot_linkedin.detectar_colunas(df)
            candidatos, _ = bot_linkedin.preparar_candidatos(df, col_nome, col_link, {})
            self.assertEqual(len(candidatos), 1)
            self.assertEqual(candidatos[0]["nome"], "Marina Costa")
            self.assertEqual(candidatos[0]["url"], "https://www.linkedin.com/in/marina-costa/")

    def test_ods_libreoffice_com_hiperlink_e_colunas_repetidas(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ods_path = Path(tmpdir) / "contatos.ods"
            self._build_zip(
                ods_path,
                {
                    "content.xml": """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content
    xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
    xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
    xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
    xmlns:xlink="http://www.w3.org/1999/xlink">
  <office:body>
    <office:spreadsheet>
      <table:table table:name="Contatos">
        <table:table-row>
          <table:table-cell><text:p>Candidato</text:p></table:table-cell>
          <table:table-cell><text:p>Perfil</text:p></table:table-cell>
          <table:table-cell table:number-columns-repeated="1024"/>
        </table:table-row>
        <table:table-row>
          <table:table-cell><text:p>Lucas Mendes</text:p></table:table-cell>
          <table:table-cell><text:p><text:a xlink:href="https://www.linkedin.com/in/lucas-mendes/">LinkedIn</text:a></text:p></table:table-cell>
          <table:table-cell table:number-columns-repeated="1024"/>
        </table:table-row>
      </table:table>
    </office:spreadsheet>
  </office:body>
</office:document-content>""",
                },
            )
            df = bot_linkedin.carregar_planilha(ods_path)
            col_nome, col_link = bot_linkedin.detectar_colunas(df)
            self.assertEqual(col_nome, "Candidato")
            candidatos, _ = bot_linkedin.preparar_candidatos(df, col_nome, col_link, {})
            self.assertEqual(len(candidatos), 1)
            self.assertEqual(candidatos[0]["nome"], "Lucas Mendes")
            self.assertEqual(candidatos[0]["url"], "https://www.linkedin.com/in/lucas-mendes/")

    def test_csv_sem_cabecalho_utf16_e_desambiguacao_crm(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)

            # 1. CSV sem cabeçalho não perde a primeira linha
            no_hdr = base / "sem_cabecalho.csv"
            no_hdr.write_text(
                "João Silva,https://www.linkedin.com/in/joao-silva/\n"
                "Paula Dias,https://www.linkedin.com/in/paula-dias/\n",
                encoding="utf-8",
            )
            df1 = bot_linkedin.carregar_planilha(no_hdr)
            c_nome, c_link = bot_linkedin.detectar_colunas(df1)
            cands1, _ = bot_linkedin.preparar_candidatos(df1, c_nome, c_link, {})
            self.assertEqual(len(cands1), 2)
            self.assertEqual(cands1[0]["nome"], "João Silva")

            # 2. UTF-16LE TSV (Excel Unicode Text) + CRM Company Name vs First Name
            tsv_crm = base / "crm_export.tsv"
            tsv_crm.write_bytes(
                (
                    "Company Name\tFirst Name\tLast Name\tProfile URL\n"
                    "Nubank\tFernanda\tAlves\thttps://www.linkedin.com/in/fernanda-alves/\n"
                ).encode("utf-16")
            )
            df2 = bot_linkedin.carregar_planilha(tsv_crm)
            c_nome2, c_link2 = bot_linkedin.detectar_colunas(df2)
            self.assertEqual(c_nome2, "First Name")
            self.assertEqual(c_link2, "Profile URL")

    def test_google_sheets_urls_e_protecao_ssrf(self):
        u1 = bot_linkedin.converter_url_sheets_para_csv(
            "docs.google.com/spreadsheets/d/AbC123_xyz/edit#gid=42"
        )
        self.assertEqual(
            u1, "https://docs.google.com/spreadsheets/d/AbC123_xyz/export?format=csv&gid=42"
        )

        u2 = bot_linkedin.converter_url_sheets_para_csv(
            "https://docs.google.com/spreadsheets/d/e/2PACX-1vDemoId/pubhtml?gid=7"
        )
        self.assertEqual(
            u2,
            "https://docs.google.com/spreadsheets/d/e/2PACX-1vDemoId/pub?gid=7&single=true&output=csv",
        )

        with self.assertRaises(ValueError):
            bot_linkedin.converter_url_sheets_para_csv("https://evil.example.com/spreadsheets/d/123")

    def test_seguranca_xxe_zip_slip_xls_e_nao_sobrescrever_arquivo_externo(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)

            # 1. XXE / DTD bloqueado
            xxe_xlsx = base / "xxe.xlsx"
            self._build_zip(
                xxe_xlsx,
                {
                    "xl/worksheets/sheet1.xml": (
                        '<?xml version="1.0"?>'
                        '<!DOCTYPE foo [<!ENTITY xxe "boom">]>'
                        '<worksheet><sheetData><row><c><v>&xxe;</v></c></row></sheetData></worksheet>'
                    )
                },
            )
            with self.assertRaises(ValueError) as ctx_xxe:
                bot_linkedin.carregar_planilha(xxe_xlsx)
            self.assertIn("segurança", str(ctx_xxe.exception).lower())

            # 2. Zip-Slip bloqueado
            slip_xlsx = base / "slip.xlsx"
            self._build_zip(
                slip_xlsx,
                {
                    "../evil.xml": "<x/>",
                    "xl/worksheets/sheet1.xml": "<worksheet/>",
                },
            )
            with self.assertRaises(ValueError):
                bot_linkedin.carregar_planilha(slip_xlsx)

            # 3. Arquivo .xls legado (OLE2) retorna orientação clara
            old_xls = base / "antigo.xls"
            old_xls.write_bytes(spreadsheets.OLE2_XLS_MAGIC + b"\x00" * 64)
            with self.assertRaises(ValueError) as ctx_xls:
                bot_linkedin.carregar_planilha(old_xls)
            self.assertIn(".xlsx", str(ctx_xls.exception))

            # 4. Sincronizar Google Sheets não sobrescreve arquivo local externo do usuário
            ext_dir = base / "external_docs"
            ext_dir.mkdir()
            ext_csv = ext_dir / "minha_lista_pessoal.csv"
            ext_csv.write_text(
                "NOME,LINK\nOriginal,https://www.linkedin.com/in/original/\n",
                encoding="utf-8",
            )
            app_dir = base / "app_data"
            app_dir.mkdir()
            eng = InConnectEngine(base_dir=app_dir, cdp_port=None)
            try:
                eng.definir_arquivo_csv(str(ext_csv))
                with patch.object(
                    bot_linkedin,
                    "sincronizar_sheets_inteligente",
                    side_effect=lambda _u, d: (
                        (d / "linkedin_network.csv").write_text(
                            "NOME,LINK\nNovo,https://www.linkedin.com/in/novo/\n",
                            encoding="utf-8",
                        )
                        and (d / "linkedin_network.csv")
                    ),
                ):
                    eng.sincronizar_planilha("https://docs.google.com/spreadsheets/d/Test123/edit")
                self.assertIn("Original", ext_csv.read_text(encoding="utf-8"))
                self.assertEqual(eng.get_snapshot()["settings"]["csv_path"], "linkedin_network.csv")
            finally:
                logger = logging.getLogger("bot_linkedin")
                for handler in list(logger.handlers):
                    handler.close()
                    logger.removeHandler(handler)


if __name__ == "__main__":
    unittest.main()
