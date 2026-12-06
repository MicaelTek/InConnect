# Contribuindo com o InConnect

Contribuições, relatos de bugs, sugestões de recursos e Pull Requests são muito bem-vindos!

## Configuração do ambiente local

1. Faça um fork e clone o repositório:
   ```bash
   git clone https://github.com/MicaelTek/InConnect.git
   cd InConnect
   ```
2. Crie o ambiente virtual Python 3.12+ e instale as dependências:
   ```bash
   python -m venv .venv
   # Windows:
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   # macOS / Linux:
   ./.venv/bin/python -m pip install -r requirements.txt
   ```
3. Execute a suíte de testes unitários e de segurança:
   ```bash
   python -m unittest discover -s tests -v
   python inconnect_app.py --self-test
   ```

## Padrões de código e segurança

- **Nunca** exponha o servidor local fora de `127.0.0.1` nem desabilite CSP/CSRF em `inconnect/server.py`.
- **Nunca** use `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` ou `localStorage` no frontend (`inconnect/ui/panel.js`).
- **Nunca** use `shell=True` ao invocar CLIs de IA em `inconnect/ai_providers.py` — mantenha a allow-list explícita.
- **Nunca** faça commit de arquivos pessoais (`.env`, `enviados.json`, `ui_settings.json`, `perfil_*`, CSVs reais). Use `examples/sample_network.csv` para testes.

## Fluxo de Pull Request

1. Crie uma branch descritiva (`feat/novo-provedor-cli` ou `fix/seletor-modal`).
2. Adicione ou atualize testes em `tests/`.
3. Garanta que `unittest` e `ruff` passem localmente.
4. Abra o Pull Request preenchendo o template padrão.
