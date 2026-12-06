<div align="center">
  <img src="inconnect/ui/logo.svg" alt="InConnect" width="76" height="76" />
  <h1>InConnect</h1>
  <p><strong>Aplicação desktop multiplataforma para networking cadenciado no LinkedIn com WebView integrado e IA local via CLI (sem API keys).</strong></p>

  <p>
    <a href="https://github.com/MicaelTek/InConnect/actions/workflows/ci.yml"><img src="https://github.com/MicaelTek/InConnect/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
    <a href="https://github.com/MicaelTek/InConnect/releases"><img src="https://img.shields.io/github/v/release/MicaelTek/InConnect?color=0A66C2" alt="Release" /></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-informational" alt="License MIT" /></a>
    <img src="https://img.shields.io/badge/python-3.12%2B-3776AB" alt="Python 3.12+" />
    <img src="https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux%20(x64%2FARM64)-18181b" alt="Platforms" />
  </p>
</div>

---

## Interface Split-View (Dark & Light)

| Modo Escuro | Modo Claro |
| :---: | :---: |
| ![InConnect Dark](docs/assets/inconnect-dark.png) | ![InConnect Light](docs/assets/inconnect-light.png) |

---

## Principais recursos

- **Janela única Split-View (`PySide6` + `QtWebEngine`):** painel minimalista à esquerda e sessão persistente do LinkedIn à direita — faça login uma vez diretamente no app.
- **Qualquer planilha:** sincronize um link do **Google Sheets** ou selecione qualquer arquivo **`.csv`** local (veja o modelo fictício em [`examples/sample_network.csv`](examples/sample_network.csv)).
- **IA local sem API keys:** detecta automaticamente a CLI de IA instalada no seu `PATH` (`agy`, `claude`, `codex`, `opencode` ou `gemini`) para gerar templates ou personalizar notas 1-a-1 lendo o *headline* do perfil (≤ 195 caracteres, compatível com contas gratuitas e Premium).
- **Limite diário (1–10) + Cadência espaçada:** sliders suaves para escolher de **1 a 10 convites/dia** e distribuir os disparos (`Contínuo`, `15 min`, `30 min`, `1h`, `1h 30m`, `2h`, `3h`, `4h`) com *jitter* aleatório humano e cronômetro ao vivo.
- **Fallback opcional e segurança:** chave dedicada **`Fallback: enviar sem nota se limite acabar`** (desligada por padrão), detecção de Shadow DOM, parada automática em login/checkpoint/limite semanal e estado atômico em `enviados.json`.
- **Notificações nativas nos 3 sistemas:** via `QSystemTrayIcon` (Windows, macOS e Linux), podendo minimizar para a bandeja enquanto aguarda a cadência.

---

## Downloads prontos (Releases 64-bit)

Baixe o `.zip` correspondente na aba [**Releases**](https://github.com/MicaelTek/InConnect/releases), extraia a pasta e abra diretamente (sem precisar instalar Python):

| Sistema | Arquitetura | Pacote |
| --- | --- | --- |
| Windows | 64-bit Intel/AMD (`x64`) | `InConnect-windows-x64.zip` |
| Windows | 64-bit ARM / Snapdragon (`arm64`) | `InConnect-windows-arm64.zip` |
| macOS | Apple Silicon M1–M4 (`arm64`) | `InConnect-macos-arm64.zip` |
| macOS | Intel 64-bit (`x64`) | `InConnect-macos-x64.zip` |
| Linux | 64-bit Intel/AMD (`x64`) | `InConnect-linux-x64.zip` |
| Linux | 64-bit ARM (`arm64`) | `InConnect-linux-arm64.zip` |

> Requer sistema operacional **64-bit** (`x64` ou `arm64`) por exigência do motor Chromium/Qt6 WebEngine embutido. Verifique os hashes em `SHA256SUMS.txt`.

---

## Executar a partir do código-fonte

```bash
git clone https://github.com/MicaelTek/InConnect.git
cd InConnect
python -m venv .venv
```

**Windows (PowerShell):**
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\InConnect.bat
```

**macOS / Linux:**
```bash
./.venv/bin/python -m pip install -r requirements.txt
chmod +x inconnect.sh && ./inconnect.sh
```

### Compilar executável local

```bash
python -m pip install -r requirements-build.txt
python scripts/build_release.py
```

### Modo CLI (opcional)

O script de linha de comando segue disponível em `bot_linkedin.py`:

```bash
python bot_linkedin.py --csv examples/sample_network.csv --dry-run
```

---

## Documentação e Portfólio

- [Arquitetura & Decisões Técnicas](docs/ARCHITECTURE.md)
- [Material de Portfólio & Página Interativa de Demo](docs/PORTFOLIO.md) (`docs/demo/index.html`)
- [Guia de Contribuição](CONTRIBUTING.md) · [Código de Conduta](CODE_OF_CONDUCT.md) · [Segurança](SECURITY.md) · [Changelog](CHANGELOG.md)

## Testes

```bash
python -m unittest discover -s tests -v
python inconnect_app.py --self-test
```

## Licença

Distribuído sob a licença **MIT**. Consulte [LICENSE](LICENSE) para mais detalhes.
