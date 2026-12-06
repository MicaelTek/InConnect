# Política de Segurança — InConnect

## Modelo de segurança

- O **InConnect** roda **100% localmente** na máquina do usuário: não existe backend na nuvem, telemetria nem envio de cookies/credenciais para servidores de terceiros.
- O painel de controle comunica-se exclusivamente via `127.0.0.1` com cookie `HttpOnly; SameSite=Strict`, validação `X-CSRF-Token` e CSP estrito (`default-src 'self'`).
- A execução de CLIs de IA locais segue uma allow-list fixa com `shell=False`.

## Versões suportadas

| Versão | Suporte de segurança |
| --- | --- |
| `1.x` | Suportada |

## Como reportar uma vulnerabilidade

Se você encontrar uma falha de segurança:
1. **Não** abra uma issue pública com detalhes exploráveis.
2. Utilize a aba **Security -> Advisories -> Report a vulnerability** no GitHub ou entre em contato diretamente com o mantenedor (`MicaelTek`).
3. Inclua passos de reprodução e impacto estimado. Retornaremos o mais rápido possível com a correção e crédito (se desejado).
