# Arquitetura — InConnect

O **InConnect** foi projetado como uma aplicação desktop **100% local e multiplataforma** (Windows, macOS e Linux — `x64` e `ARM64`), sem telemetria, sem servidor externo e sem necessidade de API keys.

## Visão geral dos componentes

```mermaid
flowchart LR
  subgraph Desktop["InConnect Desktop (PySide6 + Qt6)"]
    UI["Painel Esquerdo\n(HTML/CSS/JS Minimalista)"]
    WV["Painel Direito\n(QWebEngineView Persistente)"]
    Tray["QSystemTrayIcon\n(Win / macOS / Linux)"]
  end

  subgraph Core["Core Python (Local)"]
    BFF["InConnectServer\n127.0.0.1 + HttpOnly + CSRF + CSP"]
    Eng["InConnectEngine\nCadência + Limite 1..10 + Estado"]
    Drv["QtWebViewDriver\nSinais Qt Thread-Safe + Shadow DOM"]
    AI["ai_providers.py\nAllow-list CLIs (agy/claude/codex/opencode/gemini)"]
  end

  UI <-->|"HTTP Loopback (127.0.0.1)"| BFF
  BFF <--> Eng
  Eng -->|"Notificações nativas"| Tray
  Eng -->|"Prompt 1-a-1 (shell=False)"| AI
  Eng <--> Drv
  Drv <-->|"runJavaScript / setUrl"| WV
```

## Decisões técnicas principais

1. **Driver nativo `QWebEnginePage` em vez de CDP externo (`connect_over_cdp`):**
   - `QtWebEngine` utiliza a camada `content` do Chromium e não expõe comandos de contexto de navegador completo (`Browser.setDownloadBehavior`).
   - O `QtWebViewDriver` em [inconnect/webview_driver.py](../inconnect/webview_driver.py) coordena navegação (`setUrl` + `loadFinished`) e inspeção DOM (`runJavaScript` com travessia de Shadow DOM `#interop-outlet`) via sinais Qt (`QueuedConnection`), eliminando portas abertas de DevTools e mantendo o binário mais leve.

2. **BFF local endurecido (`127.0.0.1` apenas):**
   - [inconnect/server.py](../inconnect/server.py) escuta exclusivamente em `127.0.0.1` (porta efêmera), aplicando CSP estrito (`default-src 'self'`, sem `unsafe-inline` nem `unsafe-eval`), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, cookie de sessão `HttpOnly; SameSite=Strict` e token `X-CSRF-Token` em todas as mutações `POST`.
   - O frontend em [inconnect/ui/panel.js](../inconnect/ui/panel.js) constrói elementos exclusivamente com `document.createElement`, `textContent` e `replaceChildren` (zero `innerHTML` ou `localStorage`).

3. **IA local sem API keys (allow-list estrita):**
   - [inconnect/ai_providers.py](../inconnect/ai_providers.py) detecta automaticamente binários instalados no `PATH` (`agy`, `claude`, `codex`, `opencode`, `gemini`) e executa prompts com `shell=False`, `cwd` isolado em diretório temporário e limite de caracteres compatível com contas gratuitas (`<= 200`) e Premium (`<= 300`).

4. **Persistência atômica e separação de diretórios (modo fonte vs. compilado):**
   - [inconnect/paths.py](../inconnect/paths.py) resolve assets somente leitura via `sys._MEIPASS` e concentra os dados graváveis do usuário (`enviados.json`, `ui_settings.json`, `logs/`, `perfil_inconnect_linkedin/`) em uma única subpasta `user_data/` ao lado do executável (Windows/Linux) ou `~/Library/Application Support/InConnect` no bundle `.app` do macOS, migrando automaticamente arquivos legados.
   - `enviados.json` é gravado atomicamente via arquivo `.tmp` + `os.replace`.

5. **Pipeline de Releases Multiplataforma (6 alvos 64-bit):**
   - [scripts/build_release.py](../scripts/build_release.py) gera ícones `.ico` e `.icns` diretamente do SVG via `PySide6.QtSvg`, compila em `--onedir --windowed`, executa `--self-test` no binário compilado e empacota o `.zip` + `.sha256`.
   - [.github/workflows/release.yml](../.github/workflows/release.yml) automatiza a matriz de 6 runners (`windows-x64`, `windows-arm64`, `macos-arm64`, `macos-x64`, `linux-x64`, `linux-arm64`) a cada tag `v*`.
