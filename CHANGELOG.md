# Changelog

Todas as mudanças notáveis deste projeto serão documentadas neste arquivo.

## [1.0.0] - 2026-12-06

### Adicionado
- Aplicação desktop multiplataforma (**Windows, macOS e Linux — 64-bit `x64` e `ARM64`**) em `PySide6` + `QtWebEngine`.
- Interface Split-View minimalista (Dark & Light) com bordas finas, sliders de **Limite diário (1–10)** e **Período de disparo (Contínuo até 4h)** e cronômetro regressivo.
- Driver nativo `QtWebViewDriver` thread-safe com suporte a Shadow DOM (`#interop-outlet`) e detecção automática de limite de caracteres (200 Free / 300 Premium).
- Chave opcional **`Fallback: enviar sem nota se limite acabar`** (desligada por padrão para máxima previsibilidade).
- Integração com CLIs de IA locais sem API key (`agy`, `claude`, `codex`, `opencode`, `gemini`) para geração de templates e personalização 1-a-1 por perfil.
- Notificações nativas e minimização para a bandeja do sistema (`QSystemTrayIcon`) em Windows, macOS e Linux.
- Servidor local BFF em `127.0.0.1` endurecido com CSP estrito, cookie `HttpOnly` e validação CSRF.
- Pipelines GitHub Actions para CI cross-platform (`ci.yml`) e publicação automatizada de 6 pacotes `.zip` + `SHA256SUMS.txt` (`release.yml`).
- Página interativa de demonstração (`docs/demo/index.html`) e documentação de arquitetura/portfólio.
