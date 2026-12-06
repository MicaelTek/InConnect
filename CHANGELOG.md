# Changelog

Todas as mudanças notáveis deste projeto serão documentadas neste arquivo.

## [1.1.0] - 2026-12-06

### Adicionado
- Suporte nativo direto para planilhas **Excel (`.xlsx`)**, **LibreOffice Calc (`.ods`)**, **`.csv`**, **`.tsv`** e **`.txt`** (incluindo UTF-16LE e `cp1252`/Excel Brasil) sem dependências externas adicionais.
- Extração automática de hiperlinks clicáveis (`Ctrl+K` / `<hyperlinks>` / `=HYPERLINK(...)` / `<text:a xlink:href>`) em `.xlsx`, `.ods` e Google Sheets (com fallback automático para exportação `.xlsx`).
- Seleção automática da aba contendo perfis do LinkedIn em planilhas com múltiplas abas.
- Detecção automática de linha de cabeçalho (ignora banners/títulos acima da tabela) e suporte a planilhas **sem linha de cabeçalho** sem perder o primeiro contato.
- Expansão de sinônimos para detecção de coluna de nome (`Contato`, `Candidato`, `Lead`, `Pessoa`, `First Name`, etc.) com desambiguação contra colunas como `Company Name` / `Empresa`.
- Suporte a links *"Publicados na Web"* do Google Sheets (`/spreadsheets/d/e/.../pub`) e URLs coladas sem `https://`.

### Segurança e Correções
- Parser XML/ZIP endurecido em `inconnect/spreadsheets.py` com bloqueio de DTD/XXE via Expat, proteção contra Zip-Slip e limite de descompactação (40 MB).
- Proteção SSRF restrita ao host `docs.google.com` na sincronização do Google Sheets.
- Corrigido comportamento em que sincronizar Google Sheets após selecionar uma planilha local externa podia sobrescrever o arquivo externo do usuário.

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
