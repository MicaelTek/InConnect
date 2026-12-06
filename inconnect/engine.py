"""Cadence engine, settings store, and CDP Playwright bridge for InConnect."""

from __future__ import annotations

import json
import logging
import os
import random
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv

from inconnect import ai_providers, core as bot_linkedin, spreadsheets, webview_driver
from inconnect.paths import get_data_dir

ALLOWED_CADENCE_MINUTES: tuple[int, ...] = (0, 15, 30, 60, 90, 120, 180, 240)
MIN_DAILY_LIMIT = 1
MAX_DAILY_LIMIT = 10
MAX_CSV_SIZE_BYTES = spreadsheets.MAX_SPREADSHEET_SIZE_BYTES

DEFAULT_AI_CONTEXT = (
    "Colegas de pós-graduação e área de tecnologia, tom cordial, humano e objetivo."
)

NotifyCallback = Callable[[str, str, str], None]


def clamp_daily_limit(value: Any, default: int = 10) -> int:
    """Restringe o limite diário estritamente ao intervalo 1..10."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(MIN_DAILY_LIMIT, min(MAX_DAILY_LIMIT, parsed))


def validar_cadencia_minutos(value: Any, default: int = 60) -> int:
    """Valida a cadência em minutos contra os degraus permitidos."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    if parsed in ALLOWED_CADENCE_MINUTES:
        return parsed
    return min(ALLOWED_CADENCE_MINUTES, key=lambda step: abs(step - parsed))


def calcular_espera_segundos(cadence_minutes: int) -> float:
    """Calcula intervalo de espera humano entre envios conforme cadência configurada."""
    if cadence_minutes <= 0:
        return random.uniform(30.0, 55.0)
    base = float(cadence_minutes) * 60.0
    return base * random.uniform(0.92, 1.08)


class InConnectEngine:
    """Coordena estado da fila, configurações persistentes e disparos via CDP no WebView."""

    def __init__(
        self,
        base_dir: Path | None = None,
        cdp_port: int | None = None,
        notify_callback: NotifyCallback | None = None,
        webview_driver_instance: Any | None = None,
    ) -> None:
        self.base_dir = (base_dir or get_data_dir()).resolve()
        self.cdp_port = cdp_port
        self.webview_driver = webview_driver_instance
        self._notify_callback = notify_callback
        self.logger = bot_linkedin.configurar_logger(self.base_dir)
        self.settings_file = self.base_dir / "ui_settings.json"

        load_dotenv(self.base_dir / ".env")
        self.state_file = bot_linkedin.resolver_caminho(
            os.getenv("STATE_FILE", "enviados.json"),
            base_dir=self.base_dir,
        )

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._worker_thread: threading.Thread | None = None

        self._status = "idle"
        self._status_message = "Pronto para iniciar"
        self._current_profile: dict[str, str] | None = None
        self._next_dispatch_epoch: float | None = None
        self._recent_logs: deque[dict[str, str]] = deque(maxlen=40)

        self._settings = self._carregar_configuracoes()
        self._queue_cache: dict[str, Any] = {
            "total_linhas": 0,
            "invalidos": 0,
            "duplicados_planilha": 0,
            "ja_processados": 0,
            "pendentes": 0,
            "sent_today": 0,
            "preview": [],
            "error": None,
        }
        self.recarregar_fila()

    def _default_settings(self) -> dict[str, Any]:
        provedores = ai_providers.detectar_provedores_ia()
        primeiro_cli = next(
            (p["id"] for p in provedores if p["id"] != "none" and p["installed"]),
            "none",
        )
        sheet_env = os.getenv("SHEET_URL", "").strip()
        csv_env = os.getenv("CSV_PATH", "linkedin_network.csv").strip() or "linkedin_network.csv"
        return {
            "source_mode": "sheet" if sheet_env else "csv",
            "sheet_url": sheet_env,
            "csv_path": csv_env,
            "ai_provider": primeiro_cli,
            "ai_personalize_each": False,
            "ai_context": DEFAULT_AI_CONTEXT,
            "enviar_nota": os.getenv("ENVIAR_NOTA", "true").strip().lower()
            in {"1", "true", "sim", "yes"},
            "fallback_sem_nota": False,
            "mensagem_template": os.getenv(
                "MENSAGEM_TEMPLATE", bot_linkedin.DEFAULT_MENSAGEM_TEMPLATE
            ),
            "daily_limit": clamp_daily_limit(os.getenv("LIMITE_DIARIO", "10")),
            "cadence_minutes": 60,
            "theme": "dark",
        }

    def _carregar_configuracoes(self) -> dict[str, Any]:
        base = self._default_settings()
        if not self.settings_file.exists():
            return base
        try:
            salvo = json.loads(self.settings_file.read_text(encoding="utf-8"))
            if isinstance(salvo, dict):
                base.update(self._sanitizar_configuracoes(salvo, base))
        except Exception:
            pass
        return base

    def _sanitizar_configuracoes(
        self,
        payload: dict[str, Any],
        atual: dict[str, Any],
    ) -> dict[str, Any]:
        novo = dict(atual)

        if "source_mode" in payload:
            mode = str(payload["source_mode"]).strip().lower()
            if mode in {"sheet", "csv"}:
                novo["source_mode"] = mode

        if "sheet_url" in payload:
            novo["sheet_url"] = str(payload["sheet_url"]).strip()[:500]

        if "csv_path" in payload:
            raw_csv = str(payload["csv_path"]).strip()
            if raw_csv:
                novo["csv_path"] = raw_csv

        if "ai_provider" in payload:
            pid = str(payload["ai_provider"]).strip().lower()
            if pid not in ai_providers.ALLOWED_PROVIDER_IDS:
                raise ValueError(f"Provedor de IA não permitido: {pid}")
            novo["ai_provider"] = pid

        if "ai_personalize_each" in payload:
            novo["ai_personalize_each"] = bool(payload["ai_personalize_each"])

        if "ai_context" in payload:
            novo["ai_context"] = str(payload["ai_context"]).strip()[:400]

        if "enviar_nota" in payload:
            novo["enviar_nota"] = bool(payload["enviar_nota"])

        if "fallback_sem_nota" in payload:
            novo["fallback_sem_nota"] = bool(payload["fallback_sem_nota"])

        if "mensagem_template" in payload:
            tpl = str(payload["mensagem_template"]).strip()
            if tpl:
                novo["mensagem_template"] = tpl[:300]

        if "daily_limit" in payload:
            novo["daily_limit"] = clamp_daily_limit(payload["daily_limit"])

        if "cadence_minutes" in payload:
            raw_cad = int(payload["cadence_minutes"])
            if raw_cad not in ALLOWED_CADENCE_MINUTES:
                raise ValueError(f"Cadência inválida: {raw_cad}")
            novo["cadence_minutes"] = raw_cad

        if "theme" in payload:
            theme = str(payload["theme"]).strip().lower()
            if theme in {"dark", "light"}:
                novo["theme"] = theme

        return novo

    def _salvar_configuracoes(self) -> None:
        tmp = self.settings_file.with_name(self.settings_file.name + ".tmp")
        tmp.write_text(
            json.dumps(self._settings, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, self.settings_file)

    def _add_log(self, level: str, message: str) -> None:
        entry = {
            "time": time.strftime("%H:%M:%S"),
            "level": level,
            "message": message,
        }
        with self._lock:
            self._recent_logs.appendleft(entry)
        if level == "error":
            self.logger.error("%s", message)
        elif level == "warning":
            self.logger.warning("%s", message)
        else:
            self.logger.info("%s", message)

    def _notificar(self, titulo: str, mensagem: str, nivel: str = "info") -> None:
        if self._notify_callback:
            try:
                self._notify_callback(titulo, mensagem, nivel)
            except Exception:
                pass

    def is_running(self) -> bool:
        with self._lock:
            return self._worker_thread is not None and self._worker_thread.is_alive()

    def atualizar_configuracoes(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._settings = self._sanitizar_configuracoes(payload, self._settings)
            self._salvar_configuracoes()
        self.recarregar_fila()
        return self.get_snapshot()

    def definir_arquivo_csv(self, caminho_arquivo: str) -> dict[str, Any]:
        alvo = Path(caminho_arquivo).resolve()
        if not alvo.is_file():
            raise FileNotFoundError("Arquivo de planilha selecionado não existe.")
        ext = alvo.suffix.lower()
        if ext == ".xls":
            raise ValueError(
                "Arquivos Excel antigos (.xls 97-2003) não são suportados diretamente. "
                "No Excel, salve como '.xlsx' ou '.csv'."
            )
        if ext not in spreadsheets.SUPPORTED_SPREADSHEET_EXTENSIONS:
            raise ValueError(
                "Formato não suportado. Escolha uma planilha .xlsx, .csv, .ods, .tsv ou .txt."
            )
        if alvo.stat().st_size > spreadsheets.MAX_SPREADSHEET_SIZE_BYTES:
            raise ValueError("A planilha excede o limite de 10 MB.")

        with self._lock:
            self._settings["source_mode"] = "csv"
            self._settings["csv_path"] = str(alvo)
            self._salvar_configuracoes()

        self._add_log("info", f"Planilha carregada: {alvo.name}")
        self.recarregar_fila()
        return self.get_snapshot()

    def sincronizar_planilha(self, sheet_url: str | None = None) -> dict[str, Any]:
        with self._lock:
            url = (sheet_url if sheet_url is not None else self._settings["sheet_url"]).strip()
            if not url:
                raise ValueError("Informe a URL do Google Sheets antes de sincronizar.")
            self._settings["source_mode"] = "sheet"
            self._settings["sheet_url"] = url
            self._salvar_configuracoes()

        self._add_log("info", "Sincronizando planilha do Google Sheets...")
        try:
            destino = bot_linkedin.sincronizar_sheets_inteligente(url, self.base_dir)
        except Exception as exc:
            self._add_log("error", f"Erro ao sincronizar planilha: {exc}")
            raise
        with self._lock:
            self._settings["csv_path"] = destino.name
            self._salvar_configuracoes()
        self._add_log("info", f"Planilha sincronizada em {destino.name}.")
        self.recarregar_fila()
        return self.get_snapshot()

    def recarregar_fila(self) -> dict[str, Any]:
        with self._lock:
            csv_cfg = self._settings.get("csv_path", "linkedin_network.csv")
        csv_path = bot_linkedin.resolver_caminho(csv_cfg, base_dir=self.base_dir)
        estado = bot_linkedin.carregar_estado(self.state_file)
        sent_today = bot_linkedin.contar_enviados_hoje(estado)

        if not csv_path.exists():
            resumo = {
                "total_linhas": 0,
                "invalidos": 0,
                "duplicados_planilha": 0,
                "ja_processados": len(estado),
                "pendentes": 0,
                "sent_today": sent_today,
                "preview": [],
                "csv_name": csv_path.name,
                "error": "Nenhuma planilha carregada ainda. Sincronize um link do Google Sheets ou escolha uma planilha (.xlsx, .csv, .ods).",
            }
            with self._lock:
                self._queue_cache = resumo
            return resumo

        try:
            df = bot_linkedin.carregar_planilha(csv_path)
            col_nome, col_link = bot_linkedin.detectar_colunas(df)
            candidatos, stats = bot_linkedin.preparar_candidatos(
                df=df,
                col_nome=col_nome,
                col_link=col_link,
                estado=estado,
                retry_errors=False,
            )
            resumo = {
                **stats,
                "sent_today": sent_today,
                "preview": candidatos[:15],
                "csv_name": csv_path.name,
                "error": None,
            }
        except Exception as exc:
            resumo = {
                "total_linhas": 0,
                "invalidos": 0,
                "duplicados_planilha": 0,
                "ja_processados": len(estado),
                "pendentes": 0,
                "sent_today": sent_today,
                "preview": [],
                "csv_name": csv_path.name,
                "error": str(exc),
            }

        with self._lock:
            self._queue_cache = resumo
        return resumo

    def gerar_template_com_ia(self, provider_id: str, contexto: str) -> str:
        if provider_id not in ai_providers.EXECUTABLE_PROVIDER_IDS:
            raise ValueError("Selecione uma CLI de IA instalada para gerar o modelo.")
        self._add_log("info", f"Gerando sugestão de mensagem com {provider_id}...")
        try:
            sugestao = ai_providers.gerar_template_ia(provider_id, contexto)
        except Exception as exc:
            self._add_log("error", f"Falha ao gerar frase com {provider_id}: {exc}")
            raise
        with self._lock:
            self._settings["ai_provider"] = provider_id
            self._settings["ai_context"] = contexto.strip()[:400]
            self._settings["mensagem_template"] = sugestao[:300]
            self._salvar_configuracoes()
        self._add_log("info", "Novo modelo gerado pela IA.")
        return sugestao

    def iniciar(self) -> dict[str, Any]:
        with self._lock:
            if self._worker_thread is not None and self._worker_thread.is_alive():
                return self.get_snapshot()
            if self.webview_driver is None:
                raise RuntimeError("WebView do LinkedIn não inicializado.")
            self._stop_event.clear()
            self._status = "running"
            self._status_message = "Iniciando automação no WebView..."
            self._next_dispatch_epoch = None
            self._worker_thread = threading.Thread(
                target=self._executar_worker,
                name="inconnect-worker",
                daemon=True,
            )
            self._worker_thread.start()
        return self.get_snapshot()

    def parar(self) -> dict[str, Any]:
        self._stop_event.set()
        with self._lock:
            if self._worker_thread is not None and self._worker_thread.is_alive():
                self._status = "stopping"
                self._status_message = "Encerrando após a etapa atual..."
            else:
                self._status = "idle"
                self._status_message = "Fila pausada"
            self._next_dispatch_epoch = None
        self._add_log("info", "Solicitação de parada recebida.")
        return self.get_snapshot()

    def _selecionar_pagina_linkedin(self, browser: Any) -> Any:
        candidata = None
        for ctx in browser.contexts:
            for pg in ctx.pages:
                url = (pg.url or "").lower()
                if "/panel" in url:
                    continue
                if "linkedin.com" in url or "/linkedin-ready" in url:
                    return pg
                if candidata is None:
                    candidata = pg
        return candidata

    def _dormir_interrompivel(self, segundos: float) -> bool:
        """Aguarda `segundos` checando stop_event a cada 0.5s. Retorna True se completou."""
        fim = time.time() + max(0.0, segundos)
        with self._lock:
            self._next_dispatch_epoch = fim
        while time.time() < fim:
            if self._stop_event.is_set():
                return False
            time.sleep(min(0.5, max(0.05, fim - time.time())))
        with self._lock:
            self._next_dispatch_epoch = None
        return not self._stop_event.is_set()

    def _executar_worker(self) -> None:
        try:
            with self._lock:
                cfg = dict(self._settings)

            csv_path = bot_linkedin.resolver_caminho(cfg["csv_path"], base_dir=self.base_dir)
            if not csv_path.exists():
                self._set_estado("idle", "Carregue uma planilha antes de iniciar.")
                self._add_log("error", "Arquivo CSV não encontrado.")
                return

            df = bot_linkedin.carregar_planilha(csv_path)
            col_nome, col_link = bot_linkedin.detectar_colunas(df)
            estado = bot_linkedin.carregar_estado(self.state_file)
            enviados_hoje = bot_linkedin.contar_enviados_hoje(estado)
            limite_diario = clamp_daily_limit(cfg["daily_limit"])

            if enviados_hoje >= limite_diario:
                msg = f"Limite diário já atingido ({enviados_hoje}/{limite_diario})."
                self._set_estado("idle", msg)
                self._add_log("info", msg)
                self._notificar("InConnect", msg, "info")
                return

            candidatos, _ = bot_linkedin.preparar_candidatos(
                df=df,
                col_nome=col_nome,
                col_link=col_link,
                estado=estado,
                retry_errors=False,
            )
            if not candidatos:
                msg = "Nenhum perfil pendente na planilha."
                self._set_estado("idle", msg)
                self._add_log("info", msg)
                return

            driver = self.webview_driver
            if driver is None:
                raise RuntimeError("WebView do LinkedIn não inicializado.")

            if "linkedin.com" not in (driver.get_url() or "").lower():
                driver.goto("https://www.linkedin.com/feed/", timeout=30.0)
                if not self._dormir_interrompivel(2.5):
                    return

            bloqueio_inicial = webview_driver.verificar_bloqueio_webview(driver)
            if bloqueio_inicial:
                aviso = "Faça login no LinkedIn no painel à direita e clique em Iniciar novamente."
                self._set_estado("waiting_login", aviso)
                self._add_log("warning", f"Parada de segurança inicial: {bloqueio_inicial}")
                self._notificar("InConnect — Atenção", aviso, "warning")
                return

            enviar_nota = bool(cfg["enviar_nota"])
            fallback_sem_nota = bool(cfg.get("fallback_sem_nota", False))
            cadencia_min = validar_cadencia_minutos(cfg["cadence_minutes"])
            ai_provider = str(cfg["ai_provider"])
            ai_personalizar = bool(cfg["ai_personalize_each"])
            ai_context = str(cfg["ai_context"])
            template = str(cfg["mensagem_template"])

            for item in candidatos:
                if self._stop_event.is_set():
                    break
                if enviados_hoje >= limite_diario:
                    break

                nome = item["nome"]
                url_limpa = item["url"]
                with self._lock:
                    self._current_profile = {"nome": nome, "url": url_limpa}
                    self._status = "running"
                    self._status_message = f"Visitando {nome or 'perfil'}..."
                self._add_log("info", f"Acessando {nome or url_limpa}")

                enviou_neste_perfil = False
                try:
                    driver.goto(url_limpa, timeout=30.0)
                    if not self._dormir_interrompivel(random.uniform(4.0, 7.0)):
                        break

                    nota_customizada: str | None = None
                    if enviar_nota and ai_personalizar and ai_provider != "none":
                        self._set_estado(
                            "generating_ai",
                            f"Criando nota personalizada com {ai_provider}...",
                        )
                        headline = webview_driver.extrair_contexto_perfil_webview(driver)
                        nota_customizada, usou_ia = ai_providers.gerar_nota_perfil_ia(
                            provider_id=ai_provider,
                            nome=nome,
                            headline=headline,
                            contexto_usuario=ai_context,
                            fallback_template=template,
                            on_error=lambda err: self._add_log(
                                "warning",
                                f"IA ({ai_provider}) falhou neste perfil, usando modelo padrão: {err}",
                            ),
                        )
                        if usou_ia:
                            self._add_log("info", f"Nota personalizada gerada via {ai_provider}.")

                    self._set_estado("running", f"Enviando convite para {nome or 'perfil'}...")
                    status, manter_nota, detalhes = webview_driver.tentar_conectar_webview(
                        driver=driver,
                        nome=nome,
                        enviar_nota=enviar_nota,
                        template=template,
                        nota_customizada=nota_customizada,
                        permitir_fallback_sem_nota=fallback_sem_nota,
                    )
                    if enviar_nota and not manter_nota:
                        if not fallback_sem_nota:
                            aviso_nota = (
                                "Nota indisponível no LinkedIn (possível limite mensal) "
                                "e 'Fallback sem nota' está desligado. Fila pausada."
                            )
                            self._add_log("warning", aviso_nota)
                            self._set_estado("idle", aviso_nota)
                            self._notificar("InConnect — Nota indisponível", aviso_nota, "warning")
                            self.recarregar_fila()
                            return
                        enviar_nota = False
                        self._add_log(
                            "warning",
                            "Limite de notas atingido; alternando para envio sem nota nesta sessão.",
                        )

                    bot_linkedin.registrar_resultado(
                        estado=estado,
                        state_file=self.state_file,
                        url_limpa=url_limpa,
                        nome=nome,
                        status=status,
                        details=detalhes,
                    )
                    self._add_log("info", f"{nome or url_limpa}: {detalhes}")

                    if status in {
                        bot_linkedin.STATUS_SENT_WITH_NOTE,
                        bot_linkedin.STATUS_SENT_WITHOUT_NOTE,
                    }:
                        enviados_hoje += 1
                        enviou_neste_perfil = True
                        self._notificar(
                            "InConnect — Convite enviado",
                            f"{nome or 'Perfil'} ({enviados_hoje}/{limite_diario} hoje)",
                            "info",
                        )
                    self.recarregar_fila()

                except bot_linkedin.SecurityOrLimitStopError as exc:
                    self._set_estado("waiting_login", str(exc))
                    self._add_log("error", f"Parada de segurança: {exc}")
                    self._notificar("InConnect — Parada de segurança", str(exc), "warning")
                    return
                except Exception as exc:
                    self._add_log("error", f"Erro em {nome or url_limpa}: {exc}")
                    bot_linkedin.registrar_resultado(
                        estado=estado,
                        state_file=self.state_file,
                        url_limpa=url_limpa,
                        nome=nome,
                        status=bot_linkedin.STATUS_ERROR,
                        details=str(exc),
                    )
                    self.recarregar_fila()

                if enviados_hoje >= limite_diario:
                    msg_meta = f"Meta diária concluída ({enviados_hoje}/{limite_diario})."
                    self._add_log("info", msg_meta)
                    self._notificar("InConnect — Meta concluída", msg_meta, "info")
                    break

                if enviou_neste_perfil:
                    espera = calcular_espera_segundos(cadencia_min)
                    if cadencia_min > 0:
                        self._set_estado(
                            "waiting_cadence",
                            f"Aguardando próxima janela ({cadencia_min} min)...",
                        )
                    else:
                        self._set_estado("waiting_cadence", "Pausa natural entre perfis...")
                else:
                    espera = random.uniform(3.0, 6.0)
                    self._set_estado("running", "Avançando para o próximo perfil...")

                if not self._dormir_interrompivel(espera):
                    break

            final_msg = (
                "Fila interrompida pelo usuário."
                if self._stop_event.is_set()
                else f"Ciclo finalizado ({enviados_hoje}/{limite_diario} hoje)."
            )
            self._set_estado("idle", final_msg)
            self.recarregar_fila()
        except Exception as exc:
            self._add_log("error", f"Erro no motor de execução: {exc}")
            self._set_estado("idle", f"Erro: {exc}")
            self._notificar("InConnect — Erro", str(exc), "error")
        finally:
            with self._lock:
                self._current_profile = None
                self._next_dispatch_epoch = None

    def _set_estado(self, status: str, mensagem: str) -> None:
        with self._lock:
            self._status = status
            self._status_message = mensagem

    def get_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "status": self._status,
                "status_message": self._status_message,
                "running": self.is_running(),
                "current_profile": self._current_profile,
                "next_dispatch_epoch": self._next_dispatch_epoch,
                "server_epoch": time.time(),
                "settings": dict(self._settings),
                "queue": dict(self._queue_cache),
                "providers": ai_providers.detectar_provedores_ia(),
                "cadence_steps": list(ALLOWED_CADENCE_MINUTES),
                "logs": list(self._recent_logs),
            }
