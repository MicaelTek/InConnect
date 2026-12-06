from __future__ import annotations

import argparse
import json
import logging
import os
import random
import re
import shutil
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pandas as pd
from dotenv import load_dotenv

from inconnect import spreadsheets

BASE_DIR = Path(__file__).resolve().parents[1]

DEFAULT_MENSAGEM_TEMPLATE = (
    "Fala, {primeiro_nome}! Tudo bem? Somos colegas na pós-graduação "
    "e peguei seu perfil na nossa planilha de networking. Vamos nos conectar!"
)

STATUS_SENT_WITH_NOTE = "sent_with_note"
STATUS_SENT_WITHOUT_NOTE = "sent_without_note"
STATUS_ALREADY_CONNECTED_OR_PENDING = "already_connected_or_pending"
STATUS_UNAVAILABLE = "unavailable"
STATUS_ERROR = "error"

RETRYABLE_STATUSES = {STATUS_ERROR, STATUS_UNAVAILABLE}
LINKEDIN_URL_RE = re.compile(
    r"(?:https?://)?(?:[a-z0-9-]+\.)?linkedin\.com/in/([A-Za-z0-9\-_%À-ÿ]+)",
    re.IGNORECASE,
)
SHEETS_PUB_RE = re.compile(r"/spreadsheets/d/e/([a-zA-Z0-9-_]+)")
SHEETS_ID_RE = re.compile(r"/spreadsheets/d/(?!e/)([a-zA-Z0-9-_]+)")
SHEETS_GID_RE = re.compile(r"(?:[?#&]gid=)(\d+)")


class SheetsDownloadError(RuntimeError):
    """Erro ao baixar a planilha do Google Sheets."""


class SecurityOrLimitStopError(RuntimeError):
    """Interrupção segura por verificação de segurança, login ou limite semanal."""


def configurar_logger(base_dir: Path = BASE_DIR) -> logging.Logger:
    """Configura logging para console e arquivo diário em logs/."""
    logger = logging.getLogger("bot_linkedin")
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if sys.stdout is not None:
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(formatter)
        logger.addHandler(stream_handler)

    logs_dir = base_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / f"bot_{datetime.now().strftime('%Y-%m-%d')}.log"
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


def resolver_caminho(caminho: str, base_dir: Path = BASE_DIR) -> Path:
    """Resolve caminho relativo a partir do diretório do projeto."""
    p = Path(caminho)
    if p.is_absolute():
        return p
    return (base_dir / p).resolve()


def _normalizar_url_google_sheets(sheet_url: str) -> str:
    if not isinstance(sheet_url, str) or not sheet_url.strip():
        raise ValueError("URL do Google Sheets vazia ou inválida.")
    texto = sheet_url.strip()
    if texto.lower().startswith("docs.google.com/"):
        texto = "https://" + texto
    parsed = urlparse(texto)
    if parsed.scheme not in {"http", "https"} or (parsed.hostname or "").lower() != "docs.google.com":
        raise ValueError(
            "Informe um link válido do Google Sheets (https://docs.google.com/spreadsheets/...)."
        )
    return texto


def converter_url_sheets_para_csv(sheet_url: str) -> str:
    """Converte uma URL do Google Sheets (normal ou publicada na web) para exportação CSV."""
    texto = _normalizar_url_google_sheets(sheet_url)
    gid_match = SHEETS_GID_RE.search(texto)

    pub_match = SHEETS_PUB_RE.search(texto)
    if pub_match:
        pub_id = pub_match.group(1)
        if gid_match:
            return (
                f"https://docs.google.com/spreadsheets/d/e/{pub_id}/pub"
                f"?gid={gid_match.group(1)}&single=true&output=csv"
            )
        return f"https://docs.google.com/spreadsheets/d/e/{pub_id}/pub?output=csv"

    id_match = SHEETS_ID_RE.search(texto)
    if not id_match:
        raise ValueError(
            "Não foi possível extrair o ID da planilha a partir da URL informada."
        )

    sheet_id = id_match.group(1)
    gid = gid_match.group(1) if gid_match else "0"
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"


def converter_url_sheets_para_xlsx(sheet_url: str) -> str | None:
    """Converte uma URL do Google Sheets para exportação XLSX (preserva abas e hiperlinks)."""
    texto = _normalizar_url_google_sheets(sheet_url)
    pub_match = SHEETS_PUB_RE.search(texto)
    if pub_match:
        return f"https://docs.google.com/spreadsheets/d/e/{pub_match.group(1)}/pub?output=xlsx"
    id_match = SHEETS_ID_RE.search(texto)
    if not id_match:
        return None
    return f"https://docs.google.com/spreadsheets/d/{id_match.group(1)}/export?format=xlsx"


def sincronizar_sheets_inteligente(sheet_url: str, base_dir: Path) -> Path:
    """Baixa Google Sheets como CSV e faz fallback para XLSX se houver hiperlinks/abas ocultos."""
    destino_csv = (base_dir / "linkedin_network.csv").resolve()
    baixar_planilha_csv(sheet_url, destino_csv)

    try:
        csv_text = destino_csv.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        csv_text = ""

    if LINKEDIN_URL_RE.search(csv_text):
        return destino_csv

    xlsx_url = converter_url_sheets_para_xlsx(sheet_url)
    if not xlsx_url:
        return destino_csv

    destino_xlsx = (base_dir / "linkedin_network.xlsx").resolve()
    req = urllib.request.Request(
        xlsx_url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw_bytes = resp.read(spreadsheets.MAX_SPREADSHEET_SIZE_BYTES + 1)
    except Exception:
        return destino_csv

    if (
        len(raw_bytes) <= spreadsheets.MAX_SPREADSHEET_SIZE_BYTES
        and raw_bytes.startswith(spreadsheets.ZIP_MAGIC)
    ):
        tmp_path = destino_xlsx.with_suffix(".xlsx.tmp")
        tmp_path.write_bytes(raw_bytes)
        os.replace(tmp_path, destino_xlsx)
        try:
            df_test = carregar_planilha(destino_xlsx)
            detectar_colunas(df_test)
            return destino_xlsx
        except Exception:
            pass

    return destino_csv


def baixar_planilha_csv(sheet_url: str, destino_csv: Path) -> Path:
    """Baixa a planilha do Google Sheets como CSV e valida se não veio página HTML de login."""
    export_url = converter_url_sheets_para_csv(sheet_url)
    req = urllib.request.Request(
        export_url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            content_type = (resp.headers.get("Content-Type") or "").lower()
            raw_bytes = resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise SheetsDownloadError(
                "A planilha parece privada ou exige login do Google (HTTP "
                f"{exc.code}). Exporte manualmente como CSV (Arquivo -> Fazer download -> CSV) "
                f"e salve em '{destino_csv}'."
            ) from exc
        raise SheetsDownloadError(
            f"Falha ao baixar planilha do Google Sheets (HTTP {exc.code})."
        ) from exc
    except urllib.error.URLError as exc:
        raise SheetsDownloadError(
            f"Erro de rede ao acessar o Google Sheets: {exc.reason}"
        ) from exc

    prefixo = raw_bytes[:512].decode("utf-8", errors="ignore").lstrip().lower()
    if "text/html" in content_type or prefixo.startswith("<!doctype html") or "<html" in prefixo:
        raise SheetsDownloadError(
            "O Google Sheets retornou uma página HTML (provavelmente tela de login porque a planilha é privada). "
            f"Exporte a planilha manualmente como CSV e salve em '{destino_csv}'."
        )

    destino_csv.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = destino_csv.with_suffix(destino_csv.suffix + ".tmp")
    tmp_path.write_bytes(raw_bytes)
    os.replace(tmp_path, destino_csv)
    return destino_csv


def limpar_url(url: Any) -> str | None:
    """Higieniza links do LinkedIn e retorna a URL canônica ou None se inválida."""
    if url is None or (isinstance(url, float) and pd.isna(url)):
        return None

    texto = str(url).strip()
    if not texto:
        return None

    match = LINKEDIN_URL_RE.search(texto)
    if not match:
        return None

    slug = match.group(1).strip().rstrip("/")
    if not slug:
        return None

    return f"https://www.linkedin.com/in/{slug}/"


def normalizar_chave_estado(url_limpa: str) -> str:
    """Normaliza a chave de URL para deduplicação case-insensitive no estado."""
    return url_limpa.strip().lower()


def extrair_primeiro_nome(nome: Any) -> str:
    """Extrai o primeiro nome limpo de uma célula de nome, ou string vazia se ausente."""
    if nome is None or (isinstance(nome, float) and pd.isna(nome)):
        return ""

    texto = str(nome).strip()
    if not texto or texto.lower() in {"nan", "none", "null", "-"}:
        return ""

    tokens = [t for t in re.split(r"\s+", texto) if t]
    for token in tokens:
        limpo = re.sub(r"^[^\wÀ-ÿ]+|[^\wÀ-ÿ]+$", "", token, flags=re.UNICODE)
        if limpo and any(ch.isalpha() for ch in limpo):
            return limpo.capitalize()
    return ""


def montar_mensagem(nome: Any, template: str = DEFAULT_MENSAGEM_TEMPLATE) -> str:
    """Monta a nota personalizada respeitando o limite de 300 caracteres do LinkedIn."""
    primeiro_nome = extrair_primeiro_nome(nome)
    if primeiro_nome:
        mensagem = template.format(primeiro_nome=primeiro_nome)
    else:
        if "{primeiro_nome}" in template:
            mensagem = re.sub(
                r"^(?:Fala|Oi|Olá),?\s*\{primeiro_nome\}!?\s*",
                "Olá! ",
                template,
                flags=re.IGNORECASE,
            ).replace("{primeiro_nome}", "").strip()
        else:
            mensagem = template

    mensagem = re.sub(r"\s{2,}", " ", mensagem).strip()
    return mensagem[:300]


def _normalizar_cabecalho(header: Any) -> str:
    decomposed = unicodedata.normalize("NFKD", str(header))
    sem_acento = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


def detectar_colunas(df: pd.DataFrame) -> tuple[str | None, str]:
    """Detecta automaticamente as colunas de nome e link de perfil no DataFrame."""
    colunas = list(df.columns)
    col_nome: str | None = None
    col_link: str | None = None

    link_keywords = ("linkedin", "link", "url", "perfil", "profile", "rede")
    melhor_col_link: str | None = None
    melhor_contagem = 0
    melhor_tem_kw = False

    for col in colunas:
        header = _normalizar_cabecalho(col)
        tem_kw = any(k in header for k in link_keywords)
        contagem = sum(1 for val in df[col].head(100) if limpar_url(val) is not None)
        if contagem > melhor_contagem or (
            contagem == melhor_contagem and contagem > 0 and tem_kw and not melhor_tem_kw
        ):
            melhor_contagem = contagem
            melhor_col_link = col
            melhor_tem_kw = tem_kw

    if melhor_contagem > 0 and melhor_col_link is not None:
        col_link = melhor_col_link
    else:
        for col in colunas:
            header = _normalizar_cabecalho(col)
            if any(k in header for k in ("linkedin", "link", "url", "perfil", "profile")):
                col_link = col
                break

    if col_link is None:
        raise ValueError(
            "Não foi possível identificar a coluna de links do LinkedIn na planilha. "
            f"Colunas encontradas: {colunas}"
        )

    non_person_tokens = (
        "empresa",
        "company",
        "organizacao",
        "organization",
        "cargo",
        "title",
        "role",
        "headline",
        "linkedin",
        "url",
        "link",
        "email",
        "e-mail",
        "mail",
        "telefone",
        "phone",
        "celular",
        "whatsapp",
        "cidade",
        "city",
        "estado",
        "state",
        "pais",
        "country",
        "data",
        "date",
        "status",
        "nota",
        "obs",
        "turma",
        "curso",
        "setor",
        "area",
    )
    surname_tokens = ("sobrenome", "last name", "lastname", "surname", "apelido")
    nome_keywords_prio = (
        "primeiro nome",
        "first name",
        "firstname",
        "nome completo",
        "full name",
        "fullname",
        "nome",
        "name",
        "contato",
        "contact",
        "candidato",
        "candidate",
        "aluno",
        "participante",
        "lead",
        "pessoa",
        "profissional",
        "membro",
        "member",
        "convidado",
        "colega",
        "palestrante",
        "mentor",
        "cliente",
        "usuario",
        "user",
    )

    melhor_prio: int | None = None
    for col in colunas:
        if col == col_link:
            continue
        header = _normalizar_cabecalho(col)
        if any(tok in header for tok in non_person_tokens):
            continue
        if any(tok in header for tok in surname_tokens):
            continue
        for idx_kw, kw in enumerate(nome_keywords_prio):
            if kw in header:
                if melhor_prio is None or idx_kw < melhor_prio:
                    melhor_prio = idx_kw
                    col_nome = col
                break

    # Fallback heurístico para planilhas sem cabeçalho (ex.: COLUNA_1 | COLUNA_2)
    if col_nome is None:
        melhor_score = 0.0
        for col in colunas:
            if col == col_link:
                continue
            header = _normalizar_cabecalho(col)
            if any(tok in header for tok in non_person_tokens):
                continue
            if any(tok in header for tok in surname_tokens):
                continue

            amostra = [str(v).strip() for v in df[col].head(40) if str(v).strip()]
            if not amostra:
                continue
            validos = 0
            for val in amostra:
                if (
                    "@" in val
                    or "http" in val.lower()
                    or "www." in val.lower()
                    or limpar_url(val) is not None
                    or re.fullmatch(r"[\d\W_]+", val)
                ):
                    continue
                palavras = val.split()
                if 1 <= len(palavras) <= 6 and len(val) <= 65 and extrair_primeiro_nome(val):
                    validos += 1
            ratio = validos / len(amostra)
            if validos >= 1 and ratio >= 0.4 and ratio > melhor_score:
                melhor_score = ratio
                col_nome = col

    return col_nome, col_link


def carregar_planilha(csv_path: Path) -> pd.DataFrame:
    """Carrega planilhas .xlsx, .ods, .csv, .tsv ou .txt com detecção inteligente."""
    return spreadsheets.carregar_planilha_flexivel(csv_path, limpar_url_fn=limpar_url)


def carregar_estado(state_file: Path) -> dict[str, dict[str, str]]:
    """Carrega enviados.json com migração automática do formato legado (lista)."""
    if not state_file.exists():
        return {}

    with state_file.open("r", encoding="utf-8") as f:
        dados = json.load(f)

    if isinstance(dados, list):
        agora = datetime.now(timezone.utc).isoformat()
        migrado: dict[str, dict[str, str]] = {}
        for item in dados:
            url_limpa = limpar_url(item)
            if url_limpa:
                migrado[normalizar_chave_estado(url_limpa)] = {
                    "nome": "",
                    "status": STATUS_SENT_WITH_NOTE,
                    "updated_at": agora,
                    "details": "Migrado do formato legado",
                }
        return migrado

    if isinstance(dados, dict):
        normalizado: dict[str, dict[str, str]] = {}
        for chave, valor in dados.items():
            chave_norm = normalizar_chave_estado(str(chave))
            if isinstance(valor, dict):
                normalizado[chave_norm] = {
                    "nome": str(valor.get("nome", "")),
                    "status": str(valor.get("status", STATUS_SENT_WITH_NOTE)),
                    "updated_at": str(valor.get("updated_at", "")),
                    "details": str(valor.get("details", "")),
                }
        return normalizado

    return {}


def salvar_estado(state_file: Path, estado: dict[str, dict[str, str]]) -> None:
    """Persiste enviados.json de forma atômica via arquivo temporário."""
    state_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_file = state_file.with_name(state_file.name + ".tmp")
    with tmp_file.open("w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(tmp_file, state_file)


def registrar_resultado(
    estado: dict[str, dict[str, str]],
    state_file: Path,
    url_limpa: str,
    nome: str,
    status: str,
    details: str = "",
) -> None:
    """Atualiza e salva o registro de um perfil no arquivo de estado."""
    estado[normalizar_chave_estado(url_limpa)] = {
        "nome": nome.strip(),
        "status": status,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "details": details,
    }
    salvar_estado(state_file, estado)


def contar_enviados_hoje(
    estado: dict[str, dict[str, str]],
    ref_date: date | None = None,
) -> int:
    """Conta quantos convites foram efetivamente enviados na data local informada (padrão: hoje)."""
    alvo = ref_date or datetime.now().astimezone().date()
    tz_local = datetime.now().astimezone().tzinfo
    enviados_status = {STATUS_SENT_WITH_NOTE, STATUS_SENT_WITHOUT_NOTE}
    total = 0

    for registro in estado.values():
        if not isinstance(registro, dict):
            continue
        if registro.get("status") not in enviados_status:
            continue
        ts_raw = str(registro.get("updated_at", "")).strip()
        if not ts_raw:
            continue
        try:
            dt = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt.astimezone(tz_local).date() == alvo:
                total += 1
        except ValueError:
            continue

    return total


def extrair_contexto_perfil(page: Any) -> str:
    """Extrai o headline/cargo visível no perfil do LinkedIn para personalização por IA."""
    seletores = [
        "main section .text-body-medium.break-words",
        "main section [data-generated-suggestion-target]",
        ".pv-text-details__left-panel .text-body-medium",
        "main section h2",
    ]
    for seletor in seletores:
        try:
            locator = page.locator(seletor).first
            if locator.count() > 0 and locator.is_visible():
                texto = re.sub(r"\s+", " ", locator.inner_text(timeout=1500)).strip()
                if 3 <= len(texto) <= 220:
                    return texto[:200]
        except Exception:
            continue

    try:
        meta = page.locator("meta[name='description']").first
        if meta.count() > 0:
            conteudo = str(meta.get_attribute("content") or "")
            conteudo = re.sub(r"\s+", " ", conteudo).strip()
            if conteudo:
                return conteudo[:200]
    except Exception:
        pass

    return ""


def verificar_bloqueio_ou_login(page: Any) -> str | None:
    """Detecta redirecionamento para login, checkpoint/captcha ou limite semanal."""
    url_atual = (page.url or "").lower()
    if any(
        termo in url_atual
        for termo in ("/login", "/uas/login", "/checkpoint/", "/authwall", "challenge")
    ):
        return f"Redirecionado para verificação/login ({page.url})."

    sinais_texto = [
        "weekly invitation limit",
        "limite semanal de convites",
        "security verification",
        "verificação de segurança",
        "let's do a quick security check",
        "vamos fazer uma rápida verificação de segurança",
    ]
    try:
        corpo = page.locator("body").inner_text(timeout=2000).lower()
    except Exception:
        corpo = ""

    for sinal in sinais_texto:
        if sinal in corpo:
            return f"Sinal de bloqueio ou limite detectado na página: '{sinal}'."

    return None


def _obter_escopo_topo_perfil(page: Any) -> Any:
    """Retorna o container principal do cabeçalho do perfil para evitar clicar na barra lateral."""
    candidatos = [
        "main section.artdeco-card",
        "main .pv-top-card",
        "main section",
    ]
    for seletor in candidatos:
        loc = page.locator(seletor).first
        try:
            if loc.count() > 0 and loc.is_visible():
                return loc
        except Exception:
            continue
    return page.locator("main").first


def _primeiro_visivel(escopo: Any, seletores: list[str]) -> Any | None:
    """Retorna o primeiro locator visível dentre os seletores informados."""
    for seletor in seletores:
        loc = escopo.locator(seletor).first
        try:
            if loc.count() > 0 and loc.is_visible():
                return loc
        except Exception:
            continue
    return None


def tentar_conectar(
    page: Any,
    nome: str,
    enviar_nota: bool,
    template: str,
    nota_customizada: str | None = None,
) -> tuple[str, bool, str]:
    """
    Tenta enviar convite no perfil aberto.

    Retorna: (status, deve_manter_nota_na_sessao, detalhes)
    """
    bloqueio = verificar_bloqueio_ou_login(page)
    if bloqueio:
        raise SecurityOrLimitStopError(bloqueio)

    escopo = _obter_escopo_topo_perfil(page)

    btn_pendente = _primeiro_visivel(
        escopo,
        [
            "button:has-text('Pendente')",
            "button:has-text('Pending')",
            "button[aria-label*='Pendente']",
            "button[aria-label*='Pending']",
        ],
    )
    if btn_pendente is not None:
        return STATUS_ALREADY_CONNECTED_OR_PENDING, enviar_nota, "Convite já estava pendente"

    btn_conectar = _primeiro_visivel(
        escopo,
        [
            "button:has-text('Conectar')",
            "button:has-text('Connect')",
            "button[aria-label*='Conectar']",
            "button[aria-label*='Connect']",
        ],
    )

    if btn_conectar is None:
        btn_mais = _primeiro_visivel(
            escopo,
            [
                "button:has-text('Mais')",
                "button:has-text('More')",
                "button[aria-label*='Mais ações']",
                "button[aria-label*='More actions']",
            ],
        )
        if btn_mais is not None:
            btn_mais.click()
            time.sleep(random.uniform(1.0, 2.0))
            btn_conectar = _primeiro_visivel(
                page,
                [
                    "div[role='menu'] :text-is('Conectar')",
                    "div[role='menu'] :text-is('Connect')",
                    "div.artdeco-dropdown__content :text-is('Conectar')",
                    "div.artdeco-dropdown__content :text-is('Connect')",
                ],
            )

    if btn_conectar is None:
        btn_mensagem = _primeiro_visivel(
            escopo,
            [
                "button:has-text('Enviar mensagem')",
                "button:has-text('Message')",
            ],
        )
        if btn_mensagem is not None:
            return (
                STATUS_ALREADY_CONNECTED_OR_PENDING,
                enviar_nota,
                "Perfil provavelmente já conectado ou sem opção de conexão",
            )
        return STATUS_UNAVAILABLE, enviar_nota, "Botão Conectar não encontrado no topo do perfil"

    btn_conectar.click()
    time.sleep(random.uniform(1.5, 3.0))

    bloqueio_pos_clique = verificar_bloqueio_ou_login(page)
    if bloqueio_pos_clique:
        raise SecurityOrLimitStopError(bloqueio_pos_clique)

    manter_nota = enviar_nota
    if enviar_nota:
        btn_nota = _primeiro_visivel(
            page,
            [
                "button:has-text('Adicionar nota')",
                "button:has-text('Add a note')",
            ],
        )
        if btn_nota is not None:
            btn_nota.click()
            time.sleep(random.uniform(1.0, 2.0))

            aviso_bloqueio = verificar_bloqueio_ou_login(page)
            if aviso_bloqueio:
                raise SecurityOrLimitStopError(aviso_bloqueio)

            textarea = _primeiro_visivel(
                page,
                [
                    "textarea[name='message']",
                    "textarea#custom-message",
                ],
            )
            if textarea is not None:
                if nota_customizada and nota_customizada.strip():
                    mensagem = nota_customizada.strip()[:300]
                else:
                    mensagem = montar_mensagem(nome, template)
                textarea.fill(mensagem)
                time.sleep(random.uniform(1.5, 3.0))

                btn_enviar = _primeiro_visivel(
                    page,
                    [
                        "button[aria-label*='Enviar convite']",
                        "button[aria-label*='Send invitation']",
                        "button:has-text('Enviar')",
                        "button:has-text('Send')",
                    ],
                )
                if btn_enviar is not None and btn_enviar.is_enabled():
                    btn_enviar.click()
                    return STATUS_SENT_WITH_NOTE, True, "Convite enviado com nota"

            manter_nota = False
        else:
            manter_nota = False

    btn_sem_nota = _primeiro_visivel(
        page,
        [
            "button:has-text('Enviar sem nota')",
            "button:has-text('Send without a note')",
            "button[aria-label*='Enviar sem nota']",
            "button[aria-label*='Send without a note']",
        ],
    )
    if btn_sem_nota is not None:
        btn_sem_nota.click()
        detalhe = (
            "Convite enviado sem nota (fallback automático)"
            if enviar_nota and not manter_nota
            else "Convite enviado sem nota"
        )
        return STATUS_SENT_WITHOUT_NOTE, manter_nota, detalhe

    return STATUS_UNAVAILABLE, manter_nota, "Modal de convite não apresentou botão de envio"


def preparar_candidatos(
    df: pd.DataFrame,
    col_nome: str | None,
    col_link: str,
    estado: dict[str, dict[str, str]],
    retry_errors: bool = False,
) -> tuple[list[dict[str, str]], dict[str, int]]:
    """Filtra e deduplica linhas da planilha, retornando candidatos pendentes e estatísticas."""
    stats = {
        "total_linhas": len(df),
        "invalidos": 0,
        "duplicados_planilha": 0,
        "ja_processados": 0,
        "pendentes": 0,
    }
    vistos_na_planilha: set[str] = set()
    candidatos: list[dict[str, str]] = []

    for _, row in df.iterrows():
        nome = str(row[col_nome]).strip() if col_nome else ""
        url_limpa = limpar_url(row[col_link])
        if not url_limpa:
            stats["invalidos"] += 1
            continue

        chave = normalizar_chave_estado(url_limpa)
        if chave in vistos_na_planilha:
            stats["duplicados_planilha"] += 1
            continue
        vistos_na_planilha.add(chave)

        registro = estado.get(chave)
        if registro is not None:
            if not (retry_errors and registro.get("status") in RETRYABLE_STATUSES):
                stats["ja_processados"] += 1
                continue

        candidatos.append({"nome": nome, "url": url_limpa})

    stats["pendentes"] = len(candidatos)
    return candidatos, stats


def resolver_executavel_navegador(browser_path: str | None = None) -> str | None:
    """Resolve o caminho do executável do navegador (priorizando Brave instalado)."""
    if browser_path and browser_path.strip():
        expandido = Path(os.path.expandvars(os.path.expanduser(browser_path.strip())))
        if not expandido.is_file():
            raise FileNotFoundError(f"Executável do navegador não encontrado: {expandido}")
        return str(expandido)

    candidatos: list[Path] = []
    for env_var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.getenv(env_var)
        if base:
            candidatos.append(
                Path(base) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe"
            )

    for cmd in ("brave", "brave-browser"):
        encontrado = shutil.which(cmd)
        if encontrado:
            candidatos.append(Path(encontrado))

    for candidato in candidatos:
        if candidato.is_file():
            return str(candidato)

    return None


def abrir_contexto_navegador(
    playwright: Any,
    user_data_dir: Path,
    browser_executable: str | None,
    logger: logging.Logger,
) -> Any:
    """Abre o contexto persistente do navegador usando Brave (ou fallback Chromium)."""
    launch_kwargs: dict[str, Any] = {
        "user_data_dir": str(user_data_dir),
        "headless": False,
        "viewport": {"width": 1280, "height": 800},
        "args": ["--new-window", "--no-first-run", "--no-default-browser-check"],
    }
    if browser_executable:
        launch_kwargs["executable_path"] = browser_executable
        logger.info("Usando navegador: %s", browser_executable)
    else:
        logger.info("Usando Chromium embutido do Playwright.")

    return playwright.chromium.launch_persistent_context(**launch_kwargs)


def executar_rotina(args: argparse.Namespace, logger: logging.Logger) -> int:
    """Executa o fluxo principal do bot conforme argumentos da CLI."""
    load_dotenv(BASE_DIR / ".env")

    csv_path = resolver_caminho(args.csv or os.getenv("CSV_PATH", "linkedin_network.csv"))
    sheet_url = args.sheet_url or os.getenv("SHEET_URL", "")
    state_file = resolver_caminho(os.getenv("STATE_FILE", "enviados.json"))
    user_data_dir = resolver_caminho(os.getenv("USER_DATA_DIR", "./perfil_brave_linkedin"))
    try:
        browser_executable = resolver_executavel_navegador(
            args.browser_path or os.getenv("BROWSER_EXECUTABLE_PATH", "")
        )
    except FileNotFoundError as exc:
        logger.error("%s", exc)
        return 1
    limite_diario = args.limit if args.limit is not None else int(os.getenv("LIMITE_DIARIO", "10"))
    enviar_nota = (
        False
        if args.no_note
        else os.getenv("ENVIAR_NOTA", "true").strip().lower() in {"1", "true", "sim", "yes"}
    )
    pausa_min = float(os.getenv("PAUSA_MIN_SEG", "25"))
    pausa_max = float(os.getenv("PAUSA_MAX_SEG", "60"))
    if pausa_max < pausa_min:
        pausa_max = pausa_min
    template = os.getenv("MENSAGEM_TEMPLATE", DEFAULT_MENSAGEM_TEMPLATE)

    if args.login_only:
        from playwright.sync_api import sync_playwright

        user_data_dir.mkdir(parents=True, exist_ok=True)
        logger.info("Abrindo navegador persistente apenas para login manual...")
        with sync_playwright() as p:
            context = abrir_contexto_navegador(p, user_data_dir, browser_executable, logger)
            page = context.pages[0] if context.pages else context.new_page()
            page.bring_to_front()
            page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
            page.bring_to_front()
            input(
                "Janela do Brave aberta (se ela ficar atrás do terminal, verifique o ícone do Brave na barra de tarefas). "
                "Faça login no LinkedIn e pressione ENTER aqui para encerrar..."
            )
            context.close()
        logger.info("Sessão salva em %s", user_data_dir)
        return 0

    if args.sync_sheet:
        if not sheet_url:
            logger.error("SHEET_URL não configurada no .env nem passada via --sheet-url.")
            return 1
        logger.info("Baixando planilha do Google Sheets para %s...", csv_path)
        try:
            baixar_planilha_csv(sheet_url, csv_path)
            logger.info("Planilha sincronizada com sucesso.")
        except (ValueError, SheetsDownloadError) as exc:
            logger.error("%s", exc)
            return 1

    try:
        df = carregar_planilha(csv_path)
        col_nome, col_link = detectar_colunas(df)
    except Exception as exc:
        logger.error("Erro ao carregar planilha: %s", exc)
        return 1

    estado = carregar_estado(state_file)
    candidatos, stats = preparar_candidatos(
        df=df,
        col_nome=col_nome,
        col_link=col_link,
        estado=estado,
        retry_errors=args.retry_errors,
    )

    logger.info(
        "Resumo da planilha: %d linhas | %d inválidas | %d duplicadas | %d já processadas | %d pendentes",
        stats["total_linhas"],
        stats["invalidos"],
        stats["duplicados_planilha"],
        stats["ja_processados"],
        stats["pendentes"],
    )

    if args.dry_run:
        amostra = candidatos[:limite_diario]
        logger.info("[DRY-RUN] Próximos %d perfis que seriam processados:", len(amostra))
        for idx, item in enumerate(amostra, start=1):
            logger.info("  %d. %s -> %s", idx, item["nome"] or "(sem nome)", item["url"])
        return 0

    if not candidatos:
        logger.info("Nenhum perfil pendente para processar hoje.")
        return 0

    from playwright.sync_api import sync_playwright

    user_data_dir.mkdir(parents=True, exist_ok=True)
    enviados_hoje = 0

    with sync_playwright() as p:
        context = abrir_contexto_navegador(p, user_data_dir, browser_executable, logger)
        page = context.pages[0] if context.pages else context.new_page()
        page.bring_to_front()

        try:
            page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
            time.sleep(random.uniform(2.0, 4.0))

            if "login" in page.url.lower() or "authwall" in page.url.lower():
                if sys.stdin.isatty():
                    page.bring_to_front()
                    input(
                        "Faça login no LinkedIn no navegador aberto e pressione ENTER aqui para continuar..."
                    )
                    page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
                    time.sleep(2.0)
                else:
                    logger.error(
                        "Sessão do LinkedIn não autenticada em execução não interativa. "
                        "Rode 'python -m inconnect.core --login-only' manualmente primeiro."
                    )
                    return 2

            bloqueio_inicial = verificar_bloqueio_ou_login(page)
            if bloqueio_inicial:
                logger.error("Execução interrompida por segurança: %s", bloqueio_inicial)
                return 2

            for item in candidatos:
                if enviados_hoje >= limite_diario:
                    logger.info("Limite diário (%d) atingido.", limite_diario)
                    break

                nome = item["nome"]
                url_limpa = item["url"]
                logger.info("Acessando %s -> %s", nome or "(sem nome)", url_limpa)

                try:
                    page.goto(url_limpa, wait_until="domcontentloaded", timeout=30000)
                    time.sleep(random.uniform(4.0, 8.0))

                    status, manter_nota, detalhes = tentar_conectar(
                        page=page,
                        nome=nome,
                        enviar_nota=enviar_nota,
                        template=template,
                    )
                    if enviar_nota and not manter_nota:
                        logger.warning(
                            "Nota personalizada indisponível/limite atingido; alternando para envio sem nota nesta sessão."
                        )
                        enviar_nota = False

                    registrar_resultado(
                        estado=estado,
                        state_file=state_file,
                        url_limpa=url_limpa,
                        nome=nome,
                        status=status,
                        details=detalhes,
                    )
                    logger.info("Resultado [%s]: %s (%s)", nome or url_limpa, status, detalhes)

                    if status in {STATUS_SENT_WITH_NOTE, STATUS_SENT_WITHOUT_NOTE}:
                        enviados_hoje += 1

                except SecurityOrLimitStopError as exc:
                    logger.error("PARADA DE SEGURANÇA: %s", exc)
                    break
                except Exception as exc:
                    logger.exception("Erro ao processar %s: %s", url_limpa, exc)
                    registrar_resultado(
                        estado=estado,
                        state_file=state_file,
                        url_limpa=url_limpa,
                        nome=nome,
                        status=STATUS_ERROR,
                        details=str(exc),
                    )

                if enviados_hoje < limite_diario:
                    pausa = random.uniform(pausa_min, pausa_max)
                    logger.info("Aguardando %.1fs antes do próximo perfil...", pausa)
                    time.sleep(pausa)

        finally:
            context.close()

    logger.info("Rotina finalizada. Convites enviados hoje: %d", enviados_hoje)
    return 0


def criar_parser() -> argparse.ArgumentParser:
    """Cria o parser de argumentos da linha de comando."""
    parser = argparse.ArgumentParser(
        description="Automação segura de convites de conexão no LinkedIn a partir de planilha."
    )
    parser.add_argument("--csv", help="Caminho para o arquivo CSV da turma.")
    parser.add_argument(
        "--sync-sheet",
        action="store_true",
        help="Baixa o CSV atualizado da URL do Google Sheets antes de rodar.",
    )
    parser.add_argument("--sheet-url", help="URL do Google Sheets (sobrescreve SHEET_URL do .env).")
    parser.add_argument("--limit", type=int, help="Limite máximo de convites nesta execução.")
    parser.add_argument(
        "--no-note",
        action="store_true",
        help="Envia convites sem nota personalizada.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Apenas valida a planilha e mostra os próximos perfis sem abrir o navegador.",
    )
    parser.add_argument(
        "--login-only",
        action="store_true",
        help="Abre o navegador persistente apenas para fazer login manual no LinkedIn.",
    )
    parser.add_argument(
        "--retry-errors",
        action="store_true",
        help="Tenta novamente perfis marcados anteriormente como error ou unavailable.",
    )
    parser.add_argument(
        "--browser-path",
        help="Caminho do executável do navegador (ex.: brave.exe). Sobrescreve BROWSER_EXECUTABLE_PATH.",
    )
    return parser


def main() -> int:
    logger = configurar_logger()
    parser = criar_parser()
    args = parser.parse_args()
    return executar_rotina(args, logger)


if __name__ == "__main__":
    raise SystemExit(main())
