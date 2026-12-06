<div align="center">
  <img src="inconnect/ui/logo.svg" alt="InConnect" width="76" height="76" />
  <h1>InConnect</h1>
  <p><strong>Amplie sua rede no LinkedIn no seu ritmo e com segurança — direto do seu computador, sem extensões invasivas e sem mensalidades.</strong></p>
  <p>Disponível gratuitamente para Windows, macOS e Linux. Basta carregar uma planilha de contatos, escrever uma mensagem amigável e deixar o InConnect enviar os convites aos poucos ao longo do dia.</p>

  <p>
    <a href="https://github.com/MicaelTek/InConnect/actions/workflows/ci.yml"><img src="https://github.com/MicaelTek/InConnect/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
    <a href="https://github.com/MicaelTek/InConnect/actions/workflows/codeql.yml"><img src="https://github.com/MicaelTek/InConnect/actions/workflows/codeql.yml/badge.svg" alt="CodeQL" /></a>
    <a href="https://github.com/MicaelTek/InConnect/attestations"><img src="https://img.shields.io/badge/provenance-Sigstore%20SLSA-2ea44f" alt="Sigstore SLSA Provenance" /></a>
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

## O que é o InConnect? (Para quem é útil?)

Fazer networking no LinkedIn manualmente toma tempo: abrir dezenas de perfis de uma turma, evento ou mercado, clicar em *Conectar*, escrever o nome de cada pessoa sem errar e tentar lembrar para quem você já enviou convite ontem. Por outro lado, extensões de navegador que disparam dezenas de convites por minuto colocam sua conta em risco.

O **InConnect** resolve isso de forma simples e natural: é um programa para computador dividido em duas metades — **um painel de controle fácil de usar à esquerda** e **o seu próprio LinkedIn à direita**.

**Ideal para:** estudantes e turmas de faculdade/pós-graduação, participantes de eventos e comunidades, profissionais em busca de recolocação, recrutadores, freelancers e empreendedores.

### Por que é seguro e privado?

- **100% no seu computador:** sua conta e senha do LinkedIn ficam salvas apenas no seu próprio PC — nada passa por servidores externos.
- **Ritmo humano e seguro:** você escolhe enviar de **1 a 10 convites por dia**, com intervalos naturais entre cada envio (por exemplo, a cada 30 min, 1h, 2h ou 4h).
- **Sem convites repetidos:** o programa lembra automaticamente quem já recebeu convite, mesmo que você feche o computador e continue em outro dia.

---

## Como usar em 5 passos (sem precisar programar)

1. **Baixe e abra o programa:** vá até a seção [**Downloads prontos**](#downloads-prontos-sem-instalar-nada), baixe o arquivo `.zip` do seu sistema (Windows, macOS ou Linux), extraia a pasta toda e abra o **InConnect**. Não precisa instalar Python nem usar terminal.
2. **Entre no seu LinkedIn:** no lado direito da janela do programa, faça login normalmente na sua conta do LinkedIn. Você só precisa fazer isso na primeira vez — sua sessão fica salva no computador.
3. **Carregue sua planilha de contatos:** na seção **Planilha de contatos**, escolha uma das duas opções:
   - **Google Sheets:** compartilhe sua planilha como *"Qualquer pessoa com o link pode ler"* (ou use um link *"Publicado na Web"*), cole o link no campo e clique em **Sincronizar**; ou
   - **Arquivo local:** clique na aba **Arquivo local** e depois em **Escolher planilha** para abrir direto um arquivo do **Excel (`.xlsx`)**, **LibreOffice Calc (`.ods`)**, **CSV (`.csv`)** ou texto tabulado (`.tsv`/`.txt`) do seu computador.
4. **Configure o ritmo e sua mensagem:**
   - Em **Limite e cadência**, escolha quantos convites enviar hoje (**1 a 10**) e o **Período entre disparos** (por exemplo, *A cada 1h*).
   - Em **Mensagem e IA local**, escreva sua nota usando `{primeiro_nome}` para o programa preencher automaticamente o primeiro nome de cada contato (ex.: `Olá, {primeiro_nome}! Vi que atuamos na mesma área e gostaria de me conectar por aqui.`).
   - **Usar IA é opcional:** o InConnect funciona perfeitamente apenas com a mensagem escrita por você. Se você tiver alguma CLI de IA instalada no computador (`agy`, `gemini`, `claude`, `codex` ou `opencode`), também pode clicar em **Gerar frase** ou ativar **Personalizar 1-a-1 pelo perfil** sem precisar configurar ou pagar chaves de API.
5. **Clique em "Iniciar envios":** pronto! O InConnect visita cada perfil no intervalo escolhido, envia o convite e envia notificações no seu computador. Você pode minimizar o programa para a bandeja do sistema e continuar trabalhando normalmente.

---

## Como preparar sua planilha (Excel, Google Sheets, LibreOffice ou CSV)

Você não precisa converter nem reformatar sua planilha antes de abrir no InConnect. Ele aceita **`.xlsx` (Excel direto)**, **`.ods` (LibreOffice Calc)**, **`.csv` / `.tsv` / `.txt`** e links do **Google Sheets** (inclusive links *"Publicados na Web"*).

Basta ter uma coluna com o **link do perfil do LinkedIn** e, opcionalmente, uma coluna com o **nome** da pessoa:

| NOME | LINK |
| --- | --- |
| Ana Beatriz Souza | `https://www.linkedin.com/in/ana-beatriz-souza-demo/` |
| Lucas Mendes | `https://www.linkedin.com/in/lucas-mendes-dev/` |
| Marina Costa | `https://www.linkedin.com/in/marina-costa-data/` |

- **Funciona mesmo com planilhas "bagunçadas":** ignora títulos/banners no topo, escolhe automaticamente a aba certa em planilhas com várias abas, lê **links clicáveis (`Ctrl+K` / `=HYPERLINK(...)`)** mesmo quando a célula diz só *"Ver perfil"* ou está aplicada direto no nome da pessoa, e funciona até se você não colocar linha de cabeçalho.
- **Reconhecimento inteligente de colunas:** detecta automaticamente títulos como `Nome`, `Nome Completo`, `First Name`, `Contato`, `Candidato`, `Lead`, `Aluno`, `Participante`, `Pessoa` ou `Membro` (sem confundir com colunas como `Empresa`/`Company Name` ou `Cargo`).
- **Dica sobre tamanho da mensagem:** contas gratuitas do LinkedIn aceitam notas de até **200 caracteres** (e até **300** no Premium) — o contador no painel avisa em tempo real.
- Quer testar ou usar como modelo? Veja a planilha de exemplo em [`examples/sample_network.csv`](examples/sample_network.csv).

---

## Downloads prontos (sem instalar nada)

Baixe o `.zip` correspondente ao seu sistema na aba [**Releases**](https://github.com/MicaelTek/InConnect/releases):

| Sistema | Arquitetura | Pacote |
| --- | --- | --- |
| Windows | 64-bit Intel/AMD (`x64`) | `InConnect-windows-x64.zip` |
| Windows | 64-bit ARM / Snapdragon (`arm64`) | `InConnect-windows-arm64.zip` |
| macOS | Apple Silicon M1–M4 (`arm64`) | `InConnect-macos-arm64.zip` |
| macOS | Intel 64-bit (`x64`) | `InConnect-macos-x64.zip` |
| Linux | 64-bit Intel/AMD (`x64`) | `InConnect-linux-x64.zip` |
| Linux | 64-bit ARM (`arm64`) | `InConnect-linux-arm64.zip` |

### Como abrir após baixar

- **Windows:** na maioria dos computadores Intel/AMD, baixe `InConnect-windows-x64.zip`, clique com o botão direito → **Extrair tudo...**, abra a pasta extraída e dê dois cliques em **`InConnect.exe`**.
- **macOS:** para Macs com chip M1/M2/M3/M4 baixe `InConnect-macos-arm64.zip` (ou `x64` para Macs Intel mais antigos), extraia o `.zip` e abra **`InConnect.app`**.
- **Linux:** baixe a versão `x64` (ou `arm64`), extraia o `.zip` e execute `./InConnect/InConnect`.

> Requer sistema operacional **64-bit** (`x64` ou `arm64`).

---

## Verificação de Segurança e Integridade (Livre de Vírus)

- **Compilação 100% em nuvem auditável:** nenhum executável é gerado em máquina pessoal — todos os 6 pacotes `.zip` são compilados automaticamente pelos servidores isolados do **GitHub Actions** diretamente a partir do código público deste repositório.
- **Proveniência criptográfica (Sigstore / SLSA):** cada arquivo de release possui um atestado criptográfico público na página [**Attestations**](https://github.com/MicaelTek/InConnect/attestations), comprovando matematicamente que o `.zip` corresponde exatamente ao código aberto e não foi adulterado após o build.
- **Auditoria contínua de código (CodeQL):** todo o código Python e JavaScript passa por varredura estática automatizada do **GitHub CodeQL** a cada atualização.

### Como conferir o hash SHA-256 no seu computador (opcional)

Compare o código gerado abaixo com a tabela **SHA-256** exibida diretamente na página da [última Release](https://github.com/MicaelTek/InConnect/releases/latest) (ou no arquivo `SHA256SUMS.txt`):

- **Windows (PowerShell):**
  ```powershell
  Get-FileHash .\InConnect-windows-x64.zip -Algorithm SHA256
  ```
- **macOS (Terminal):**
  ```bash
  shasum -a 256 InConnect-macos-arm64.zip
  ```
- **Linux (Terminal):**
  ```bash
  sha256sum -c SHA256SUMS.txt
  ```
- **Proveniência criptográfica via GitHub CLI (Sigstore):**
  ```bash
  gh attestation verify InConnect-windows-x64.zip --repo MicaelTek/InConnect
  ```

> *(Opcional)* Se quiser conferir em dezenas de antivírus, você também pode enviar o executável `InConnect.exe` extraído diretamente para o [VirusTotal](https://www.virustotal.com/).

**Por que o Windows ou macOS pode exibir aviso de *"Editor desconhecido"*?**  
Programas gratuitos e open-source que não compram certificados comerciais pagos (*EV Code Signing*) exibem o alerta padrão do **Windows SmartScreen** ou **macOS Gatekeeper** na primeira abertura. Após conferir o **SHA-256** oficial da Release, é seguro prosseguir (*Mais informações → Executar assim mesmo*).

---

## Perguntas frequentes (FAQ)

**O InConnect é gratuito?**  
Sim! É 100% gratuito e de código aberto sob licença MIT.

**Preciso ter alguma IA instalada para funcionar?**  
Não. A integração com IA é totalmente opcional. Você pode escrever sua própria nota usando `{primeiro_nome}` ou desativar o envio de nota se preferir.

**O que acontece se minha cota mensal de notas gratuitas do LinkedIn acabar?**  
Por segurança, o programa **para e avisa você** em vez de mandar convites em branco sem sua permissão. Se você preferir que ele continue enviando sem nota quando a cota gratuita terminar, basta ativar a opção **`Fallback: enviar sem nota se limite acabar`**.

**Posso fechar o programa e continuar amanhã?**  
Sim. O histórico de contatos já processados fica salvo na pasta do programa, então ele sempre retoma de onde parou sem mandar convite duplicado.

---

## Para Desenvolvedores (Arquitetura, Código-fonte e Testes)

### Destaques de engenharia

- **Desktop Split-View nativo:** construído com `PySide6` + `QtWebEngine` e driver DOM thread-safe (`QtWebViewDriver`) com suporte a Shadow DOM (`#interop-outlet`) do LinkedIn.
- **Leitor universal de planilhas endurecido:** suporte nativo a `.xlsx`, `.ods`, `.csv`, `.tsv` e `.txt` em Python puro (sem dependências extras), com extração de hiperlinks, multi-abas, detecção de cabeçalho e proteção contra XXE/DTD, Zip-Slip e Zip-Bomb.
- **Segurança local-first:** BFF HTTP restrito a `127.0.0.1` com CSP estrita (`default-src 'self'`), proteção CSRF (`X-CSRF-Token`), cookies `HttpOnly; SameSite=Strict` e zero `innerHTML`/`localStorage`.
- **Integração segura com CLIs de IA:** allow-list estrita (`agy`, `claude`, `codex`, `opencode`, `gemini`) executada com `shell=False` e diretório de trabalho isolado.
- **Persistência confiável e notificações nativas:** estado atômico em `enviados.json` e alertas multiplataforma via `QSystemTrayIcon`.

### Executar a partir do código-fonte

```bash
git clone https://github.com/MicaelTek/InConnect.git
cd InConnect
python -m venv .venv
```

**Windows (PowerShell):**
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\scripts\InConnect.bat
```

**macOS / Linux:**
```bash
./.venv/bin/python -m pip install -r requirements.txt
chmod +x scripts/inconnect.sh && ./scripts/inconnect.sh
```

### Compilar executável local

```bash
python -m pip install -r scripts/requirements-build.txt
python scripts/build_release.py
```

### Modo CLI (opcional)

O script de linha de comando segue disponível em `inconnect/core.py`:

```bash
python -m inconnect.core --csv examples/sample_network.csv --dry-run
```

### Testes

```bash
python -m unittest discover -s tests -v
python inconnect_app.py --self-test
```

### Documentação, Portfólio e Comunidade

- [Arquitetura & Decisões Técnicas](docs/ARCHITECTURE.md)
- [Material de Portfólio & Página Interativa de Demo](docs/PORTFOLIO.md) (`docs/demo/index.html`)
- [Guia de Contribuição](.github/CONTRIBUTING.md) · [Código de Conduta](.github/CODE_OF_CONDUCT.md) · [Segurança](.github/SECURITY.md) · [Changelog](docs/CHANGELOG.md)

## Licença

Distribuído sob a licença **MIT**. Consulte [LICENSE](LICENSE) para mais detalhes.
