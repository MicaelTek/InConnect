"""Cross-platform local AI CLI provider adapter (no API keys required)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

from inconnect import core as bot_linkedin

PROVIDER_SPECS: tuple[dict[str, str], ...] = (
    {"id": "none", "label": "Apenas template fixo", "binary": ""},
    {"id": "agy", "label": "Antigravity CLI (agy)", "binary": "agy"},
    {"id": "claude", "label": "Claude CLI (claude)", "binary": "claude"},
    {"id": "codex", "label": "Codex CLI (codex)", "binary": "codex"},
    {"id": "opencode", "label": "OpenCode CLI (opencode)", "binary": "opencode"},
    {"id": "gemini", "label": "Gemini CLI (gemini)", "binary": "gemini"},
)

ALLOWED_PROVIDER_IDS: frozenset[str] = frozenset(spec["id"] for spec in PROVIDER_SPECS)
EXECUTABLE_PROVIDER_IDS: frozenset[str] = frozenset(
    spec["id"] for spec in PROVIDER_SPECS if spec["binary"]
)


def _resolver_executavel_cli(provider_id: str) -> str | None:
    """Resolve binary strictly from the hardcoded allow-list via PATH."""
    if provider_id not in EXECUTABLE_PROVIDER_IDS:
        return None
    return shutil.which(provider_id)


def detectar_provedores_ia() -> list[dict[str, Any]]:
    """Detecta quais CLIs de IA estão instaladas no PATH (Windows, macOS e Linux)."""
    resultado: list[dict[str, Any]] = []
    for spec in PROVIDER_SPECS:
        pid = spec["id"]
        if pid == "none":
            resultado.append(
                {
                    "id": pid,
                    "label": spec["label"],
                    "installed": True,
                    "executable": None,
                }
            )
            continue

        exe = _resolver_executavel_cli(pid)
        resultado.append(
            {
                "id": pid,
                "label": spec["label"],
                "installed": exe is not None,
                "executable": Path(exe).name if exe else None,
            }
        )
    return resultado


def _montar_comando_seguro(provider_id: str, resolved_path: str, prompt: str) -> list[str]:
    """Monta argv seguro (sem shell=True) respeitando a allow-list de provedores."""
    if provider_id == "agy":
        provider_args = ["-p", prompt, "--disable-slash-commands"]
    elif provider_id == "claude":
        provider_args = ["-p", prompt]
    elif provider_id == "codex":
        provider_args = ["exec", prompt]
    elif provider_id == "opencode":
        provider_args = ["run", prompt]
    elif provider_id == "gemini":
        provider_args = ["-p", prompt]
    else:
        raise ValueError(f"Provedor de IA não suportado: {provider_id}")

    suffix = Path(resolved_path).suffix.lower()
    if sys.platform.startswith("win"):
        if suffix == ".ps1":
            shell_exe = shutil.which("pwsh") or shutil.which("powershell")
            if not shell_exe:
                raise FileNotFoundError(
                    "PowerShell não encontrado para executar o wrapper .ps1 da CLI."
                )
            return [
                shell_exe,
                "-NoProfile",
                "-NonInteractive",
                "-File",
                resolved_path,
                *provider_args,
            ]
        if suffix in {".cmd", ".bat"}:
            comspec = os.environ.get("COMSPEC") or shutil.which("cmd.exe") or "cmd.exe"
            return [comspec, "/c", resolved_path, *provider_args]

    return [resolved_path, *provider_args]


def limpar_saida_ia(texto: str, limite_chars: int = 285) -> str:
    """Remove cercas de markdown, aspas externas e espaços extras da saída da IA."""
    limpo = (texto or "").strip()
    if not limpo:
        return ""

    # Remove blocos ```...``` se o modelo devolveu markdown
    limpo = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", limpo)
    limpo = re.sub(r"\s*```$", "", limpo)

    # Pega apenas linhas úteis caso a CLI imprima cabeçalhos de aviso
    linhas = [linha.strip() for linha in limpo.splitlines() if linha.strip()]
    linhas_filtradas = [
        linha
        for linha in linhas
        if not linha.lower().startswith(("warning:", "info:", "tokens used", "session id"))
    ]
    if linhas_filtradas:
        limpo = " ".join(linhas_filtradas)

    limpo = re.sub(r"\s+", " ", limpo).strip()
    if len(limpo) >= 2 and limpo[0] == limpo[-1] and limpo[0] in {'"', "'", "“", "”"}:
        limpo = limpo[1:-1].strip()

    if len(limpo) > limite_chars:
        limpo = limpo[: limite_chars - 3].rstrip() + "..."
    return limpo


def executar_prompt_cli(provider_id: str, prompt: str, timeout_sec: int = 75) -> str:
    """Executa um prompt não-interativo na CLI de IA selecionada."""
    if provider_id not in EXECUTABLE_PROVIDER_IDS:
        raise ValueError(f"Provedor de IA inválido ou não executável: '{provider_id}'")

    resolved_path = _resolver_executavel_cli(provider_id)
    if not resolved_path:
        raise FileNotFoundError(
            f"A CLI '{provider_id}' não foi encontrada no PATH desta máquina."
        )

    cmd = _montar_comando_seguro(provider_id, resolved_path, prompt)
    creationflags = subprocess.CREATE_NO_WINDOW if sys.platform.startswith("win") else 0

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            shell=False,
            cwd=tempfile.gettempdir(),
            creationflags=creationflags,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(
            f"A CLI '{provider_id}' excedeu o tempo limite ({timeout_sec}s) na inicialização. "
            "Tente novamente."
        ) from exc

    saida = (proc.stdout or "").strip()
    if proc.returncode != 0 and not saida:
        erro = (proc.stderr or "").strip().splitlines()
        resumo_erro = erro[-1] if erro else f"código {proc.returncode}"
        raise RuntimeError(f"Falha ao executar {provider_id}: {resumo_erro}")

    limpo = limpar_saida_ia(saida)
    if not limpo:
        raise RuntimeError(f"A CLI '{provider_id}' retornou resposta vazia.")
    return limpo


def gerar_template_ia(provider_id: str, contexto_usuario: str) -> str:
    """Gera um modelo de convite reutilizável contendo {primeiro_nome} (<= 195 chars para Free e Premium)."""
    contexto = (contexto_usuario or "").strip() or (
        "Colegas de pós-graduação e tecnologia, tom cordial, natural e direto."
    )
    prompt = (
        "Escreva APENAS uma mensagem curta de convite de conexão no LinkedIn em português do Brasil, "
        "com no máximo 185 caracteres, natural e cordial, sem aspas e sem explicações extras. "
        "O texto DEVE incluir exatamente o marcador {primeiro_nome} uma vez. "
        f"Contexto do usuário: {contexto[:300]}"
    )

    texto = executar_prompt_cli(provider_id, prompt)
    if "{primeiro_nome}" not in texto:
        texto = f"Olá, {{primeiro_nome}}! {texto}"
    if len(texto) > 195:
        texto = texto[:192].rstrip() + "..."
    return texto


def gerar_nota_perfil_ia(
    provider_id: str,
    nome: str,
    headline: str,
    contexto_usuario: str,
    fallback_template: str,
    on_error: Callable[[str], None] | None = None,
) -> tuple[str, bool]:
    """
    Gera nota personalizada 1-a-1 para um perfil específico (<= 195 chars para Free e Premium).

    Retorna: (mensagem_final, usou_ia)
    """
    if provider_id not in EXECUTABLE_PROVIDER_IDS:
        return bot_linkedin.montar_mensagem(nome, fallback_template), False

    primeiro_nome = bot_linkedin.extrair_primeiro_nome(nome)
    contexto = (contexto_usuario or "").strip() or (
        "Networking profissional entre colegas de pós-graduação e tecnologia."
    )
    headline_limpo = re.sub(r"\s+", " ", (headline or "")).strip()[:180]

    prompt = (
        "Escreva APENAS uma nota curta de convite no LinkedIn em português do Brasil "
        "(máximo 185 caracteres), cordial, natural, sem aspas, sem hashtags e sem explicações. "
        f"Nome da pessoa: {primeiro_nome or 'colega'}. "
        f"Headline/cargo no perfil: {headline_limpo or 'não informado'}. "
        f"Meu contexto: {contexto[:250]}."
    )

    try:
        nota = executar_prompt_cli(provider_id, prompt, timeout_sec=60)
        if nota:
            if len(nota) > 195:
                nota = nota[:192].rstrip() + "..."
            return nota, True
    except Exception as exc:
        if on_error:
            on_error(str(exc))

    return bot_linkedin.montar_mensagem(nome, fallback_template), False
