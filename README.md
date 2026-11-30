# market-dashboard

Dois projetos independentes no mesmo repositório:

- **Dashboard de mercado** (o existente): `app.py`, `fetch.py`, `index.html`; atualizado pelo GitHub Actions.
- **Paper trading BTC+ETH** (abaixo): `src/`, `web/`. Simulação com dados públicos da Kraken. **Não tem chaves nem envia ordens reais.**

Fundamento e limitações da estratégia: [`RESEARCH_REPORT.md`](RESEARCH_REPORT.md). Não está provado que bata o buy&hold.

## Estratégia (congelada)

| | |
|---|---|
| Pares | `XXBTZEUR`, `XETHZEUR`, peso base 50/50 |
| Sinal | fração de {30, 90, 365 dias} em que o fecho está acima do de há N dias |
| Peso | base × sinal × min(1, 30% / volatilidade de 60 dias). O resto fica em cash |
| Sinal calculado com | fechos até domingo T (UTC), só velas completas |
| Execução simulada | segunda (T+1) às 23:50 UTC, ao bid/ask do momento |
| Custos | comissão 0,80% + slippage 0,10% por lado, além do spread |

Comportamento do agendador:
- Verifica a cada minuto; o que já executou fica na base de dados, por isso reiniciar não duplica ordens.
- Se o servidor ou a pausa falharem a hora, ainda executa nas 24 h seguintes. Depois disso salta a semana.
- **Forçar rebalanceamento** usa o último sinal de domingo aos preços atuais. Se usado antes da hora agendada, substitui a execução dessa semana.
- Começa **em pausa**. Ative no dashboard.

Diferença para o backtest: aqui só se rebalanceia uma vez por semana; o backtest repunha os pesos diariamente. Reproduzindo 2019–11/2026 com este motor sobre dados Binance em USDT: com 0,25% de custo, CAGR 23,0% e queda máxima −22,7% (backtest: 22,7% e −22,7%); com 0,80% + 0,10%, **20,2% e −25,2%**, antes de impostos. São dados já conhecidos, não uma previsão.

## Correr no seu computador

```bash
python -m venv .venv-bot
.venv-bot/Scripts/pip install -r requirements-bot.txt      # Linux/macOS: .venv-bot/bin/pip
# PowerShell: $env:DASHBOARD_PASSWORD="..." ; $env:COOKIE_SECURE="0"
export DASHBOARD_PASSWORD="uma password com 12 ou mais caracteres" COOKIE_SECURE=0
.venv-bot/Scripts/python -m web.app                        # http://127.0.0.1:8000
.venv-bot/Scripts/python -m unittest tests.test_bot
```

`COOKIE_SECURE=0` é só para HTTP local.

---

# Opção gratuita: GitHub Actions + GitHub Pages

Custo 0 €, sem cartão. O robô corre no GitHub Actions (`.github/workflows/paper-bot.yml`), guarda o estado **cifrado** em `bot/state.enc` e `bot/data.enc`, e a página `bot/index.html` decifra no browser e junta o preço ao vivo da Kraken.

## Ativar (uma vez)

1. **Publicar o código** (no PC): `git pull --rebase`, depois commit e push destes ficheiros para `main`.
2. **Password:** no repositório, *Settings → Secrets and variables → Actions → New repository secret*. Nome `BOT_PASSWORD`; valor com **16 ou mais caracteres aleatórios**, guardado no gestor de passwords.
3. (Opcional) no mesmo sítio, separador *Variables*: `INITIAL_CAPITAL` (por omissão 10000). Só conta na primeira execução.
4. **Permissões:** *Settings → Actions → General → Workflow permissions → Read and write*, se o push do workflow falhar.
5. **Primeira execução:** *Actions → Paper trading → Run workflow → ação `ativar`*.
6. **Página:** *Settings → Pages → Source: Deploy from a branch → `main`, pasta `/ (root)` → Save*.
7. Abrir `https://<utilizador>.github.io/market-dashboard/bot/` no PC ou telemóvel.

## Usar

- Preços: pedidos à Kraken quando abre a página e a cada minuto. Sinal, ordens e curva: do último ciclo.
- Pausar / ativar / forçar: botão da página → *Run workflow* → escolher a ação. Exige sessão iniciada no GitHub.
- A página avisa se o robô não correr há mais de 36 horas. Um workflow falhado aparece em *Actions*.

## Limites a conhecer

- O GitHub [pode atrasar ou descartar agendamentos](https://docs.github.com/en/actions/writing-workflows/choosing-when-your-workflow-runs/events-that-trigger-workflows#schedule). Há várias tentativas dentro da janela de 24 h, mas **não há garantia**; a execução pode acontecer horas depois das 23:50, a outro preço.
- Em repositórios públicos, os agendamentos são desativados após 60 dias sem atividade no repositório.
- Os [termos do Actions](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features#actions) limitam-no a atividade ligada ao projeto de software e desaconselham usá-lo como parte de uma aplicação "serverless". Um registo periódico leve é uma zona cinzenta: o GitHub pode restringi-lo.
- O repositório é público: o código, o relatório e os ficheiros cifrados são visíveis. Qualquer pessoa pode descarregar os ficheiros e tentar adivinhar a password, por isso tem de ser longa e aleatória.
- Mudar a password torna o estado ilegível. Para recomeçar: apagar `bot/state.enc` e `bot/data.enc`.
- Não corra o robô no seu PC a escrever em `bot/`: causa conflitos de git.

---

# Deployment Guide (VPS paga, alternativa)

## 1. Escolher a VPS

Preços lidos nas páginas oficiais em 30/11/2026; confirme antes de contratar.

| Opção | Preço | Recursos | Observações |
|---|---|---|---|
| **DigitalOcean Basic** (recomendada) | 4 USD/mês | 512 MiB, 1 vCPU, 10 GiB, IPv4 incluído | [preços](https://www.digitalocean.com/pricing/droplets); impostos à parte. Chega: a aplicação e o proxy usaram ~55 MB nos testes |
| Hetzner Regular Performance | desde 5,49 €/mês + IVA | ver página | [preços](https://www.hetzner.com/cloud/) |
| Hetzner CX23 / CAX11 (Alemanha/Finlândia) | 5,99 / 6,49 € + IVA | 2 vCPU, 4 GB | [indisponíveis nesta data](https://www.hetzner.com/cloud/cost-optimized/) |
| Oracle Always Free | 0 € | AMD micro 1 GB, ou Arm 2 OCPU/12 GB | **Não recomendada:** a Oracle [pode recuperar instâncias inativas](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) (CPU, rede e, nas Arm, memória abaixo de 20% em 7 dias), e este bot quase não usa recursos |

**Localização:** a Kraken indica que os seus motores estão [na Equinix, em Londres](https://docs.kraken.com/exchange/guides/general/colocation.md), não na Alemanha ou Finlândia. Para uma decisão semanal a latência é irrelevante: escolha Londres, Frankfurt ou Amesterdão.

## 2. Criar o servidor

1. Crie a conta e uma VPS com **Ubuntu 24.04**, autenticação por **chave SSH** (`ssh-keygen -t ed25519` no seu PC).
2. Na firewall do fornecedor permita apenas TCP **22** (de preferência só do seu IP), **80** e **443**. Não confie no `ufw` para portas publicadas pelo Docker.
3. Ligue-se e instale o Docker:

```bash
ssh root@IP_DA_VPS
apt update && apt upgrade -y
apt install -y docker.io docker-compose-v2 git unattended-upgrades
# 1 GB de swap, útil em máquinas de 512 MB
fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
```

## 3. Domínio gratuito (DuckDNS)

1. Em [duckdns.org](https://www.duckdns.org), inicie sessão, crie um subdomínio (ex.: `o-meu-bot`) e ponha o IP da VPS.
2. O domínio fica `o-meu-bot.duckdns.org`.

Sem domínio: serviços como `sslip.io`/`nip.io` resolvem nomes com o IP embutido (ex.: `203-0-113-10.sslip.io`). Não verifiquei o estado atual nem os limites de certificados; prefira o DuckDNS. Não exponha o dashboard por HTTP simples: a password iria em claro.

## 4. Instalar e arrancar

Copie o código. Com o repositório atualizado no GitHub:

```bash
git clone https://github.com/<utilizador>/market-dashboard.git && cd market-dashboard
```

Ou, do seu PC, sem passar pelo GitHub:

```bash
ssh root@IP_DA_VPS mkdir -p market-dashboard
scp -r Dockerfile docker-compose.yml .dockerignore .env.example requirements-bot.txt src web root@IP_DA_VPS:market-dashboard/
```

Na VPS:

```bash
cd market-dashboard
cp .env.example .env && chmod 600 .env
openssl rand -base64 24          # use como password; guarde-a num gestor de passwords
nano .env                        # DASHBOARD_PASSWORD e DOMAIN
docker compose up -d --build
docker compose ps                # "bot" deve ficar healthy
```

O Caddy obtém e renova o certificado HTTPS sozinho (precisa das portas 80 e 443 e do DNS correto).

## 5. Usar no telemóvel

Abra `https://o-meu-bot.duckdns.org`, entre, e use "Adicionar ao ecrã principal". A sessão dura 12 horas. Carregue em **Ativar paper trading**.

## 6. Operação

```bash
docker compose logs -f --tail=100                  # registos
git pull && docker compose up -d --build           # atualizar
docker compose restart bot                         # reiniciar

# cópia de segurança (fazer antes de atualizar)
docker compose exec -T bot python -c "import sqlite3; a=sqlite3.connect('/data/paper.db'); b=sqlite3.connect('/data/backup.db'); a.backup(b); b.close()"
docker compose cp bot:/data/backup.db ./paper-$(date +%F).db

# repor uma cópia
docker compose stop bot
docker compose run --rm --no-deps -T bot sh -c 'cat > /data/paper.db' < paper-AAAA-MM-DD.db
docker compose start bot
```

- `docker compose down` mantém os dados; **`down -v` apaga-os**.
- Mudar a password: editar `.env` e `docker compose up -d`. Para terminar sessões abertas: `docker compose exec bot rm /data/secret_key && docker compose restart bot`.
- `INITIAL_CAPITAL` só conta na primeira criação da base de dados.
- `https://DOMINIO/health` responde 503 se o agendador parar há mais de 15 minutos. Ligue um monitor externo para receber alertas: o bot não envia notificações.
- `restart: unless-stopped` volta a arrancar após um reinício da VPS.

## Segurança

- Uma só password (mínimo 12 caracteres), sessão em cookie `Secure`/`HttpOnly`/`SameSite=Strict`, proteção CSRF e bloqueio de 15 minutos após 5 falhas (em memória: um reinício limpa-o).
- Contentor sem root, sistema de ficheiros só de leitura, sem capacidades, 100 MB de limite.
- Nunca faça commit do `.env`. Este sistema não precisa de chaves da Kraken: não as crie.
- Sem segundo fator. Para não expor nada à internet, pode usar uma VPN como a Tailscale em vez de portas públicas.

## Critérios do período de teste

Mínimo 6 meses: sem falhas nem sinais perdidos, e custos próximos do modelo. O lucro desse período não prova nem desmente a estratégia. O "imposto estimado" é uma aproximação (28% sobre ganhos anuais positivos de lotes com menos de 365 dias) e não substitui um contabilista.
