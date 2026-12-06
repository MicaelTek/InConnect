## Resumo

Descreva de forma objetiva o que este Pull Request altera e qual problema resolve.

## Tipo de mudança

- [ ] Correção de bug (`fix`)
- [ ] Novo recurso (`feat`)
- [ ] Documentação (`docs`)
- [ ] Refatoração / CI (`chore` / `ci`)

## Checklist

- [ ] Executei `python -m unittest discover -s tests -v` e todos os testes passaram
- [ ] Executei `python inconnect_app.py --self-test` com sucesso
- [ ] Não incluí dados pessoais, `.env`, CSVs reais, `enviados.json` ou perfis de sessão
- [ ] Mantive os padrões de segurança (loopback `127.0.0.1`, CSP/CSRF, zero `innerHTML`, `shell=False`)
