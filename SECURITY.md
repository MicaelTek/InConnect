# Política de Segurança — InConnect

## Modelo de segurança

- O **InConnect** roda **100% localmente** na máquina do usuário: não existe backend na nuvem, telemetria nem envio de cookies/credenciais para servidores de terceiros.
- O painel de controle comunica-se exclusivamente via `127.0.0.1` com cookie `HttpOnly; SameSite=Strict`, validação `X-CSRF-Token` e CSP estrito (`default-src 'self'`).
- A execução de CLIs de IA locais segue uma allow-list fixa com `shell=False`.
- O leitor de planilhas (`inconnect/spreadsheets.py`) bloqueia DTD/XXE via Expat, protege contra Zip-Slip e limita o volume de descompactação.

## Integridade de Releases e Proveniência (SLSA / SHA-256 / CodeQL)

- **Builds 100% em nuvem:** todos os pacotes `.zip` publicados em [Releases](https://github.com/MicaelTek/InConnect/releases) são gerados exclusivamente pelo workflow público `.github/workflows/release.yml` nos runners isolados do GitHub Actions.
- **Checksums SHA-256:** cada release publica `SHA256SUMS.txt` e exibe os hashes diretamente nas notas da release.
- **Proveniência Criptográfica (Sigstore / SLSA):** os artefatos `.zip` recebem atestado via `actions/attest-build-provenance` disponível publicamente em [Attestations](https://github.com/MicaelTek/InConnect/attestations), verificável com:
  ```bash
  gh attestation verify InConnect-windows-x64.zip --repo MicaelTek/InConnect
  ```
- **Varredura Estática Contínua:** `.github/workflows/codeql.yml` analisa automaticamente Python e JavaScript a cada push, PR e semanalmente.

## Versões suportadas

| Versão | Suporte de segurança |
| --- | --- |
| `1.x` | Suportada |

## Como reportar uma vulnerabilidade

Se você encontrar uma falha de segurança:
1. **Não** abra uma issue pública com detalhes exploráveis.
2. Utilize a aba **Security -> Advisories -> Report a vulnerability** no GitHub ou entre em contato diretamente com o mantenedor (`MicaelTek`).
3. Inclua passos de reprodução e impacto estimado. Retornaremos o mais rápido possível com a correção e crédito (se desejado).
