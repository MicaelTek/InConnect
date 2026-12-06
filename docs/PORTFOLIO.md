# Material de Portfólio & Demonstração — InConnect

Este guia reúne textos prontos (PT-BR e Inglês), links de assets e instruções para hospedar a demonstração interativa do **InConnect** no seu portfólio ou GitHub Pages.

## 1. Como publicar a página de demo ao vivo (GitHub Pages)

O projeto já inclui uma landing page interativa em [docs/demo/index.html](demo/index.html) com simulador de sliders, preview de notas e cards de download para os 6 pacotes 64-bit:

1. No repositório `https://github.com/MicaelTek/InConnect`, abra **Settings -> Pages**.
2. Em **Build and deployment -> Source**, selecione **Deploy from a branch**.
3. Escolha a branch **`main`** e a pasta **`/docs`** e clique em **Save**.
4. Sua página interativa ficará disponível em:
   `https://micaeltek.github.io/InConnect/demo/`

## 2. Case Study pronto para seu Portfólio (PT-BR)

> **InConnect — Automação Desktop Multiplataforma para Networking no LinkedIn com IA Local**
>
> **Problema:** Fazer networking ativo com listas grandes de contatos (turmas, eventos, comunidades) exige tempo repetitivo, mas scripts genéricos de terminal são difíceis de usar, expõem credenciais em API keys pagas e correm risco de ultrapassar limites de segurança da conta.
>
> **Solução:** Construí o **InConnect**, um app desktop open-source (**Windows, macOS e Linux — x64 & ARM64**) com interface Split-View minimalista em `PySide6` + `QtWebEngine`. O usuário faz login diretamente no WebView integrado, conecta qualquer planilha do Google Sheets ou CSV, escolhe a **CLI de IA já instalada na máquina** (`agy`, `claude`, `codex`, `opencode` ou `gemini` — sem API keys) para gerar notas personalizadas 1-a-1 respeitando o limite de 200 caracteres, e configura limite diário (`1–10`) e cadência espaçada (`Contínuo` até `4h`) com notificações nativas na bandeja do sistema.
>
> **Destaques técnicos:**
> - Arquitetura local segura (BFF em `127.0.0.1`, CSP estrito sem `unsafe-inline`, cookies `HttpOnly`, CSRF token, execução de CLIs com allow-list e `shell=False`).
> - Driver nativo thread-safe sobre `QWebEnginePage` com travessia de Shadow DOM (`#interop-outlet`) e fallback opcional controlado pelo usuário.
> - Pipeline CI/CD completo no GitHub Actions com testes cross-platform e geração automatizada de 6 releases `.zip` + `SHA256SUMS.txt`.

## 3. Portfolio Case Study (English)

> **InConnect — Cross-Platform Desktop App for Cadenced LinkedIn Networking with Local AI CLIs**
>
> Built an open-source desktop application (**Windows, macOS, and Linux — x64 & ARM64**) combining a minimalist Split-View UI (`PySide6` + `QtWebEngine`) with an embedded persistent LinkedIn session and zero-API-key AI personalization powered by whichever AI CLI is already installed locally (`agy`, `claude`, `codex`, `opencode`, `gemini`).
>
> **Key Engineering Highlights:**
> - **Hardened Local BFF:** Loopback-only (`127.0.0.1`) HTTP server with strict CSP, `HttpOnly; SameSite=Strict` session cookies, CSRF validation, and safe vanilla DOM rendering (zero `innerHTML`).
> - **Native Qt6 WebView Driver:** Thread-safe `QWebEnginePage` bridge with Shadow DOM traversal, dynamic `maxLength` handling (Free 200-char & Premium 300-char), and explicit opt-in fallback controls.
> - **Automated Multi-Arch Releases:** GitHub Actions CI + 6-target PyInstaller release matrix (`windows-x64/arm64`, `macos-arm64/x64`, `linux-x64/arm64`) with automated `--self-test` verification and `SHA256SUMS.txt`.

## 4. Assets visuais prontos

- Dark Mode: [docs/assets/inconnect-dark.png](assets/inconnect-dark.png)
- Light Mode: [docs/assets/inconnect-light.png](assets/inconnect-light.png)
- Logo Vetorial: [inconnect/ui/logo.svg](../inconnect/ui/logo.svg)
- Planilha de exemplo fictícia: [examples/sample_network.csv](../examples/sample_network.csv)
