# Relatório de investigação: trading sistemático para um pequeno investidor em Portugal

Data: 30/11/2026. Mercados: ações/ETFs e BTC/ETH/SOL (spot e perpétuos). Excluídos: meme coins, pools on-chain ilíquidas, bots sniper/MEV.

**Etiquetas**

| Etiqueta | Significado |
|---|---|
| **[V]** | Li na fonte original (artigo, lei, página oficial) |
| **[C]** | Calculado nesta pesquisa; reproduzível com `research/quant/` |
| **[S]** | Fonte secundária, resumo ou excerto; não confirmado no original |
| **[E]** | Estimativa ou juízo meu |

---

## 0. Conclusões

1. Nenhuma estratégia estudada permite contar com 25–50 €/dia a partir de pouco capital. Para 6.250 € líquidos/ano são precisos, numa estimativa, **60.000 a 145.000 €**, com anos negativos pelo meio. **[E]**
2. O seguimento de tendência é a ideia com mais evidência de longo prazo. Nos meus testes **reduz a queda máxima**, mas **não está provado que bata o buy&hold em Sharpe** (intervalo de confiança inclui zero). **[C]**
3. O cash-and-carry rendeu no último ano **menos do que bilhetes do Tesouro dos EUA** depois de custos. **[C]**
4. Reversão de curto prazo desaparece com custos. **[V][C]**
5. Escolher a melhor variante de um backtest, nestes dados, **não funciona**: PBO = 0,53. **[C]**
6. A estratégia diária/semanal recomendada **não precisa de WebSockets**. **[V][E]**

---

## 1. Estratégias

### 1.0 Método dos meus testes **[C]**

- Código: `research/quant/study.py` (resultados em `results.txt`) e `costs.py` (`costs.txt`).
- Regras fixadas antes de ver resultados, sem otimização. As variantes SMA20–250 servem só para medir sobreajuste.
- Cripto: velas diárias Binance spot em USDT, 2019-01-01 a 2026-11-29. Sinal ao domingo, execução no fecho do dia seguinte, custo base 0,25% por lado. Cash rende 0.
- ETFs: preços ajustados Yahoo (fonte não oficial), mensais, 03/2007 a 10/2026, custo 0,10%. Cash rende T-bill a 13 semanas. **Execução no fecho do próprio sinal (otimista).**
- Os pesos-alvo são repostos em cada período, e o custo dessa reposição é cobrado.
- Sharpe e Sortino em excesso do T-bill. "Pós-imposto" = 28% sobre cada ano positivo, sem reporte de perdas nem isenção de 365 dias. No buy&hold isto é pessimista, porque tributa ganhos não realizados.
- Limitações: valores em USD (sem risco EUR/USD); BTC/ETH/SOL foram escolhidos hoje por terem sobrevivido; MDD com dados mensais subestima a queda real.

### 1.1 Seguimento de tendência / momentum de série temporal

**Literatura**

- Moskowitz, T., Ooi, Y. H., Pedersen, L. H. (2012), *Time Series Momentum*, JFE 104:228–250. [PDF](https://fairmodel.econ.yale.edu/ec439/jpde.pdf) **[V, secções relevantes]**: 58 futuros e forwards, 1985–2009; persistência de 1 a 12 meses; carteira diversificada 12m/1m com volatilidade ex ante de 40% por posição (≈12% na carteira) e Sharpe bruto superior a 1.
- Hurst, B., Ooi, Y. H., Pedersen, L. H. (2017), *A Century of Evidence on Trend-Following Investing*, JPM 44(1). [PDF](https://www.aqr.com/-/media/AQR/Documents/Insights/Journal-Article/AQR-JPM-Fall-2017.pdf) **[V, Exhibits 1 e 8]**. 67 mercados, sinais de 1, 3 e 12 meses, alvo de volatilidade de 10%, long/short:

| Período | Excesso bruto | Líquido de custos | Líquido de custos e comissões 2/20 | Vol. | Sharpe líquido |
|---|---|---|---|---|---|
| 1880–2016 | 18,0% | 11,0% | 7,3% | 9,7% | 0,76 |
| 2000–2009 | 11,6% | 9,9% | 6,3% | 10,3% | 0,61 |
| 2010–2016 | 7,6% | 6,2% | 3,3% | 8,1% | 0,41 |

  Pior queda: −24,7% (líquida de custos, antes de comissões). São retornos **em excesso** da taxa sem risco, simulados, com futuros alavancados que um pequeno investidor não replica com ETFs. Os autores são de uma gestora que vende a estratégia.

- Zarattini, C., Pagani, A., Barbon, A. (2025), *Catching Crypto Trends*, [página](https://abarbon.com/papers/catching-crypto-trends). **[S, só resumo; o SSRN devolveu 403]**: ensemble Donchian com alvo de volatilidade sobre as 20 moedas mais líquidas; Sharpe > 1,5 líquido e alfa de 10,8% vs BTC, segundo os autores.

**Cripto, 2019–2026, custo 0,25%** **[C]**

| Carteira / regra | CAGR | Pós-imposto | Vol. | Sharpe | Sortino | MDD | Calmar | Rotação/ano |
|---|---|---|---|---|---|---|---|---|
| BTC+ETH buy&hold | 42,5% | 28,1% | 67,5% | 0,83 | 1,19 | −76,4% | 0,56 | 1,5× |
| BTC+ETH 30% fixo + cash | 16,5% | 10,9% | 20,2% | 0,72 | 1,03 | −32,3% | 0,51 | 1,0× |
| BTC+ETH SMA200 | 32,4% | 23,5% | 48,9% | 0,76 | 1,10 | −56,1% | 0,58 | 2,7× |
| BTC+ETH TSMOM 30/90/365 | 47,1% | 34,6% | 45,0% | 1,02 | 1,50 | −49,2% | 0,96 | 3,9× |
| **BTC+ETH TSMOM + vol 30%** | **22,7%** | **16,1%** | 20,6% | 0,96 | 1,43 | **−22,7%** | 1,00 | 2,5× |
| BTC+ETH+SOL TSMOM + vol 30% | 23,8% | 16,7% | 19,9% | 1,03 | 1,54 | −22,1% | 1,07 | 2,4× |

**Subperíodos (o que mais importa)** **[C]**

| Regra (BTC+ETH) | Sharpe 2019–22 | Sharpe 2023–26 | CAGR 2023–26 | MDD 2023–26 |
|---|---|---|---|---|
| Buy&hold | 1,01 | 0,59 | 24,1% | −60,1% |
| 30% fixo | 0,96 | 0,37 | 9,5% | −22,4% |
| SMA200 | 1,11 | 0,26 | 7,5% | −47,7% |
| TSMOM + vol 30% | 1,30 | 0,60 | 15,4% | −22,7% |

Por ano, TSMOM+vol vs buy&hold: 2019 +21/+41; 2020 +80/+391; 2021 +47/+196; 2022 −10/−65; 2023 +31/+122; 2024 +47/+82; 2025 +0/−7; 2026 −9/−38 (%).

Diferença de Sharpe contra buy&hold: **+0,14, IC95 [−0,30; +0,53]** (2023–26: +0,01 [−0,62; +0,65]). Contra 30% fixo: +0,24 [−0,18; +0,64]. Bootstrap por blocos de 30 dias. **Nenhuma é significativa.**

Frequência: decisão semanal; cerca de 73 dias por ano com ajustes acima de 1% da carteira.

**Sensibilidade ao custo** (TSMOM+vol, CAGR / Sharpe) **[C]**: 0,10% → 23,6%/1,00; 0,50% → 21,2%/0,90; **0,80% → 19,4%/0,83**; 1,00% → 18,2%/0,78. Com a comissão taker do primeiro escalão da Kraken (0,80%), o Sharpe fica ao nível do buy&hold (0,80).

**ETFs multi-ativo** (SPY, EFA, EEM, IEF, TLT, GLD, DBC, VNQ; long/cash) **[C]**

| Regra, 2007–2026 | CAGR | Pós-imposto | Sharpe | MDD | Rotação/ano |
|---|---|---|---|---|---|
| SPY | 10,9% | 7,0% | 0,65 | −50,8% | 0 |
| 60/40 SPY/IEF | 8,1% | 5,3% | 0,71 | −29,5% | 0,1× |
| 8 ETFs peso igual | 6,2% | 3,8% | 0,47 | −34,5% | 0,2× |
| TSMOM 12m | 5,2% | 3,6% | 0,59 | −9,1% | 0,8× |
| TSMOM 1/3/12m | 5,2% | 3,6% | 0,65 | −8,4% | 1,5× |

Rebalanceamento mensal. Em 2017–2026: TSMOM Sharpe 0,68 e CAGR 6,2%, contra 0,71 e 9,5% do 60/40. Atenção: estes são ETFs dos EUA, que um investidor de retalho na UE em regra não consegue comprar (regras PRIIPs) **[E, não verificado]**; um protótipo real precisa de equivalentes UCITS.

**Expectativa realista daqui para a frente [E]:** Sharpe 0,3–0,7. Com 20% de volatilidade em cripto, 6–14% de excesso bruto por ano, com quedas de 25–35%. Não extrapolar os 22,7% do backtest.

### 1.2 Momentum transversal e reversão em ações/ETFs

**Literatura [V, tabelas relevantes]**

- Novy-Marx, R., Velikov, M. (2014 WP; RFS 2016), *A Taxonomy of Anomalies and Their Trading Costs*, [NBER w20721](https://www.nber.org/papers/w20721.pdf). Carteiras long/short value-weighted, % ao mês:

| Estratégia | Bruto | Rotação/mês | Custo | Líquido (t) |
|---|---|---|---|---|
| Momentum | 1,33 | 34,5% | 0,65 | 0,68 (2,45) |
| Momentum setorial | 0,93 | 90% | 1,22 | −0,29 (−1,20) |
| Reversão de curto prazo | 0,37 | 91% | 1,65 | −1,28 (−6,02) |
| Reversão relativa à indústria, baixa vol. | 1,25 | 94% | 1,06 | 0,19 (1,41) |

  Regra de histerese (limiar de entrada mais exigente que o de manutenção) é a mitigação de custos mais eficaz.

- Daniel, K., Moskowitz, T. (2014 WP), *Momentum Crashes*, [NBER w20439](https://www.nber.org/papers/w20439.pdf). 1927–2013: vencedores (decil 10) 15,3% de excesso/ano, Sharpe 0,65, contra mercado 7,7% e 0,41; vencedores menos perdedores 17,9% e 0,60, com assimetria de −4,70. Mar–Mai 2009: perdedores +163%. Valores sem custos. Os crashes vêm sobretudo da perna curta.

**Meus testes: 9 ETFs setoriais SPDR, 2000–2026, long-only** **[C]**

| Regra | CAGR | Pós-imposto | Sharpe | MDD | Rotação/ano |
|---|---|---|---|---|---|
| Peso igual | 8,9% | 5,6% | 0,52 | −49,2% | 0,2× |
| Momentum 12-1, top 3 (mensal) | 9,1% | 6,0% | 0,53 | −41,4% | 2,7× |
| Reversão 1 mês, bottom 3 | 5,3% | 2,7% | 0,27 | −54,5% | 8,1× |

Reversão **semanal** (rotação 34×/ano), CAGR por custo: 0% → 11,2%; 0,05% → 7,5%; 0,10% → 3,8%; 0,25% → −6,3%. Peso igual: 9,2%.

Conclusão: momentum setorial sem vantagem relevante; reversão não sobrevive a custos. Em ações individuais não testei, por falta de dados gratuitos sem viés de sobrevivência.

**Reversão em cripto:** Kitron, N., Wengrowicz, J. (2026), *Short-horizon mean reversion in cryptocurrency markets*, [arXiv 2608.21888](https://arxiv.org/abs/2608.21888). **[V resumo; S restante]**: a 15 minutos há reversão em 90% de 183 pares Binance, mas a vantagem bruta máxima é ≈1,3 pontos-base contra 5 de custo de ida e volta. Os autores operam um sistema semelhante (conflito de interesses declarado, **[S]**).

### 1.3 Funding arbitrage / cash-and-carry

**Literatura**

- Schmeling, M., Schrimpf, A., Todorov, K. (2023), *Crypto Carry*, [BIS WP 1087](https://www.bis.org/publications/working-paper-1087-crypto-carry.pdf). **[V, versão de abril de 2023, dados até 01/2022]**: carry médio ≈10%/ano, até 40–60%. Cash-and-carry em futuros CME, 2019–22 (Tabela 5): média 1%/mês, Sharpe ≈0,6 **antes de custos e financiamento**, MDD 8%. Com alavancagem 10×, a perna de futuros teria sido liquidada em mais de metade dos meses.
- He, S., Manela, A., Ross, O., von Wachter, V. (v7, 2026), *Fundamentals of Perpetual Futures*, [arXiv 2212.06888](https://arxiv.org/html/2212.06888). **[S, leitura parcial]**: Sharpe de arbitragem em BTC 3,35 com custos altos e 11,65 sem comissões, em dados Binance até 03/2024; desvios a diminuir ao longo do tempo; resultados condicionados à solvência da corretora. Estes custos "altos" (spot 0,0675%) são muito inferiores aos de retalho na Kraken (0,80%).

**Funding real, Binance USDT-M** (soma das liquidações) **[C]**

| | 2024 | 2025 | 2026 (até 29/11) | Liquidações negativas 2024–26 | Pior janela 30d | Maior série de dias negativos |
|---|---|---|---|---|---|---|
| BTC | 11,96% | 5,13% | 3,08% (3,38% anualiz.) | 14,7% | −0,29% | 11 |
| ETH | 13,00% | 4,93% | 1,99% (2,18%) | 16,0% | −0,32% | 9 |
| SOL | 13,66% | 0,35% | −0,29% | 30,9% | −1,09% | 28 |

**Funding Kraken Futures** (a Binance não é opção na UE, ver §6), 26/11/2025–30/11/2026 **[C]**

| | Anualizado | Horas negativas | Pior 30d | Últimos 90d anualizado |
|---|---|---|---|---|
| BTC | 3,63% | 31,9% | −0,31% | 8,07% |
| ETH | 3,51% | 32,6% | −0,15% | 5,63% |
| SOL | 0,33% | 48,8% | −0,84% | 3,28% |

**Retorno sobre o capital [C]** = (funding − custos) / (1 + 1/L). BTC Kraken, L=2 (máximo se aplicar o limite de 2:1), um ciclo por ano:

| Execução | Custo de ida e volta (spot + perp) | Retorno antes de impostos |
|---|---|---|
| Taker | 2×0,80% + 2×0,05% = 1,70% | **≈1,3%** |
| Maker | 2×0,40% + 2×0,02% = 0,84% | **≈1,9%** |

T-bill 13 semanas, média 2026: 3,73% **[C]** (em USD; taxas em euros não verificadas).

**Risco de liquidação da perna curta**, subida máxima desde a entrada, 2020–2026 **[C]**

| | P(≥30% em 30d) | P(≥50% em 30d) | P(≥50% em 90d) | Máximo em 90d |
|---|---|---|---|---|
| BTC | 13,8% | 3,4% | 21,8% | +271% |
| ETH | 25,2% | 11,1% | 36,8% | +318% |
| SOL | 34,0% | 20,0% | 44,5% | +1420% |

Com L=2 a margem esgota-se perto de +50% (antes disso, com a margem de manutenção) **[E]**. É preciso repor margem, vendendo spot e desfazendo a cobertura. Outros riscos: falência da corretora (FTX), ADL, ativos presos, funding negativo.

CAGR esperado 1–5%, MDD baixo se nada falhar, Sharpe aparente alto que ignora o risco de cauda **[E]**. **Não recomendado.**

---

## 2. Capital vs objetivo

Objetivo líquido 6.250 € ou 12.500 €/ano; bruto = líquido / 0,72. Monte Carlo (20.000 trajetórias, 5 anos, retornos mensais t-Student, sem taxa sem risco) **[C sobre pressupostos E]**. "Ruína" aqui = capital cair para metade ou menos, **com os levantamentos do objetivo**.

### 6.250 €/ano (≈25 €/dia de bolsa)

| Capital | Retorno bruto necessário | Sharpe 0,5: vol. / P(DD≥50%) / ruína | Sharpe 1,0: vol. / P(DD≥50%) / ruína |
|---|---|---|---|
| 1.000 | 868% | inviável | inviável |
| 5.000 | 174% | inviável | inviável |
| 10.000 | 87% | inviável | 87% / 89% / 80% |
| 25.000 | 35% | 69% / 90% / 79% | 35% / 16% / 58% |
| 50.000 | 17,4% | 35% / 37% / 54% | 17% / 0% / 24% |
| 100.000 | 8,7% | 17% / 3% / 16% | 9% / 0% / 1% |

### 12.500 €/ano (≈50 €/dia)

| Capital | Retorno bruto necessário | Sharpe 0,5 | Sharpe 1,0 |
|---|---|---|---|
| ≤10.000 | ≥174% | inviável | inviável |
| 25.000 | 69% | 139% / 100% / 94% | 69% / 75% / 75% |
| 50.000 | 35% | 69% / 91% / 79% | 35% / 16% / 57% |
| 100.000 | 17,4% | 35% / 37% / 53% | 17% / 1% / 24% |

Sharpe 0,5 é um pressuposto razoável; 1,0 sustentado é otimista **[E]**. "0%" significa menos de 0,5% neste modelo, não impossível.

### Onde a matemática quebra

**Comissões fixas e escalões [C sobre preços V]**

| Capital | ETFs, IBKR: 8 ordens/mês, mín. 1,25 € | Cripto, Kraken Pro taker: ~4,9× capital negociado/ano |
|---|---|---|
| 1.000 | **12,0%/ano** | 3,95% |
| 5.000 | 2,40% | 3,95% |
| 10.000 | 1,20% | 2,96% |
| 25.000 | 0,48% | 1,88% |
| 50.000 | 0,24% | 1,88% |
| 100.000 | 0,15% | 1,73% |

- **Spread e slippage:** irrelevantes até 10.000 € em BTC/ETH/SOL (≤1,1 pontos-base), ver §3. **As comissões dominam.**
- **Impostos:** 28% leva mais de um quarto de cada ano positivo e, sem englobamento, perdas não se reportam (§6).
- **Com 1.000–5.000 €** o objetivo exige retornos de três dígitos. Não há solução de estratégia; só de rendimento ou poupança **[E]**.

---

## 3. Microestrutura e custos

### Comissões (consultadas em 30/11/2026)

| Corretora | Condições | Maker | Taker / comissão | Fonte |
|---|---|---|---|---|
| Kraken Pro spot | escalão 1 ($0) | 0,40% | 0,80% | [V](https://www.kraken.com/pro/fees) |
| Kraken Pro spot | $10k/30d ou $20k em ativos | 0,22% | 0,38% | [V](https://www.kraken.com/pro/fees) |
| Kraken Pro spot | $100k/30d | 0,12% | 0,25% | [V](https://www.kraken.com/pro/fees) |
| Kraken futuros/perps | escalão 1 | 0,02% | 0,05% (+ funding horário) | [V](https://www.kraken.com/pro/fees) |
| Coinbase Advanced | UE, entrada | 0,25% | 0,50% | **[S]**; a [ajuda oficial](https://help.coinbase.com/en/coinbase/trading-and-funding/advanced-trade/advanced-trade-fees) só mostra valores com sessão |
| IBKR Ireland, bolsa PT, tiered | ≤50 M€/mês | — | 0,05%, mín. 1,25 €, máx. 29 € (+ bolsa) | [V](https://www.interactivebrokers.ie/en/pricing/commissions-stocks.php?region=europe) |
| IBKR, Xetra, tiered | idem | — | 0,05%, mín. 1,25 € | V, mesma página |
| XTB | ações/ETFs até 100.000 €/mês | — | 0%; acima 0,2% mín. 10 € | [V centro de ajuda, atualizado 16/04/2025](https://www.xtb.com/pt/centro-de-ajuda/direitos-fracionados-8/o-investimento-em-direitos-fracionados-e-isento-de-comissoes); conversão cambial 0,5% **[S]** |
| DEGIRO | ETFs | — | ≈1–3 € por ordem + conectividade | **[S]**, não verificado |
| Binance | — | — | Sem serviço na UE desde 01/07/2026 | **[S]** |

Margin fees em spot e Bybit: não verificados. A estratégia recomendada não usa margem.

### Livro de ordens Kraken, EUR, um instantâneo (30/11/2026 14:26 UTC) **[C]**

| Par | Spread (pb) | Custo vs mid: 1k € | 10k € | 100k € |
|---|---|---|---|---|
| BTC | 0,76 | 0,38 | 0,38 | 1,86 |
| ETH | 1,80 | 0,96 | 1,07 | 2,00 |
| SOL | 1,54 | 0,77 | 0,96 | 8,71 |

Um instantâneo não representa momentos de stress.

### Como modelar no backtest

| Componente | Regra | |
|---|---|---|
| Momento de execução | Sinal no fecho t; preço da barra seguinte ou posterior. Nunca o fecho que gerou o sinal | [E] |
| Comissão | Por escalão real de volume; assumir taker | [E] |
| Spread + slippage | Base 5–10 pb por lado para BTC/ETH (muito acima do medido); stress ×3 | [E] |
| Impacto | Abaixo de ~10k € por ordem é desprezável (ver tabela); acima, percorrer o livro (`costs.py: walk`) | [C] |
| Latência | Irrelevante em decisão semanal; testar atraso de 1 dia | [E] |
| Ordens limite | Não assumir fill só porque o preço tocou; modelar não-execução e seleção adversa | [E] |
| Mínimos | Ordem mínima, precisão e banda de não-negociação | [E] |
| Perpétuos | Funding histórico real, margem de manutenção, liquidação no máximo/mínimo intradiário | [E] |
| Cash, câmbio, imposto | Taxa em EUR; conversão EUR/USD; simular imposto por lote FIFO | [E] |

---

## 4. Validação e anti-overfitting

### Walk-forward
Treinar em [t−N, t], escolher parâmetros, aplicar em [t, t+h], avançar; reportar só os segmentos fora da amostra concatenados. Para o nosso caso: N = 3 anos, h = 6 meses **[E]**. Com regras fixas não há nada a otimizar, e isso é preferível.

### Purged K-Fold com embargo
López de Prado, *Advances in Financial Machine Learning* (2018), cap. 7. **[S: [Wikipedia](https://en.wikipedia.org/wiki/Purged_cross-validation); não li o livro]**
1. Folds contíguos no tempo.
2. *Purge*: retirar do treino observações cujo horizonte do alvo se sobrepõe ao teste.
3. *Embargo*: retirar ainda uma margem após o teste (tipicamente 1–2%).

Só é necessário para modelos ajustados com alvos sobrepostos. Serve para selecionar modelos; o walk-forward para avaliar o escolhido. A estratégia recomendada não precisa.

### Deflated Sharpe Ratio
Bailey, D., López de Prado, M. (2014), [*The Deflated Sharpe Ratio*](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf). **[V]**

- SR0 = √V[SR] · [(1−γ)·Z⁻¹(1−1/N) + γ·Z⁻¹(1−1/(N·e))], γ ≈ 0,5772
- DSR = Z[(SR − SR0)·√(T−1) / √(1 − g3·SR + (g4−1)/4·SR²)]

SR por período (não anualizado), N = ensaios independentes, g3 assimetria, g4 curtose. Implementado em `study.py` e verificado contra o exemplo do artigo (0,9004).

**Nos meus dados [C]:** escolhida, DSR = 0,962 (N=24) e 0,900 (N=500). **Isto só testa Sharpe > 0**, num ativo que subiu muito; o buy&hold também passaria. Não prova vantagem sobre o benchmark.

### Probability of Backtest Overfitting
Bailey, Borwein, López de Prado, Zhu (2015), [*The Probability of Backtest Overfitting*](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf). **[V, secções do algoritmo]**
1. Matriz T×N de retornos (todas as variantes testadas).
2. Dividir em S blocos; formar todas as combinações de S/2 como treino.
3. Em cada uma, escolher a melhor no treino e obter o seu posto relativo ω no teste.
4. λ = ln(ω/(1−ω)); PBO = fração com λ ≤ 0. Os autores sugerem rejeitar se PBO > 0,05.

**Nos meus dados [C]: PBO = 0,533** (24 variantes, S=16). A melhor no treino não tende a ficar acima da mediana fora dele. Logo, usar um ensemble fixado antes e não "a melhor janela".

### Critérios mínimos antes de paper trading **[E: limiares meus, não são norma académica]**

| Métrica (fora da amostra, líquida, custos ×2) | Mínimo |
|---|---|
| CAGR em excesso do cash | > 0 |
| Sharpe | ≥ 0,5 |
| Sortino | ≥ 0,7 |
| Calmar | ≥ 0,3 |
| MDD | ≤ 35% |
| Profit factor (retornos mensais) | ≥ 1,3 |
| DSR com N = todos os ensaios registados | ≥ 0,95 |
| PBO, se houve seleção | ≤ 0,05 |
| Histórico | ≥ 5 anos, incluindo uma queda ≥ 50% do mercado |
| Estabilidade | resultado positivo em parâmetros vizinhos e nos dois subperíodos |
| Contra benchmark com igual risco | reportar diferença e IC95 |

Em baixa frequência, "nº mínimo de trades" engana; contam anos e regimes independentes. Para distinguir Sharpe 0,7 de zero a 95% (unilateral) são precisos ≈(1,645/0,7)² ≈ **5,5 anos [E, aproximação normal]**. **Paper trading de meses testa a implementação, não a vantagem.**

Estado atual da estratégia recomendada: passa Sharpe, Sortino, Calmar e MDD no backtest; **não** foi testada com custos ×2 em todos os critérios, não há amostra realmente fora (os dados já foram vistos) e não bate o benchmark de forma significativa.

---

## 5. Stack e dados

| | freqtrade | nautilus_trader | jesse | vectorbt |
|---|---|---|---|---|
| Estrelas GitHub (30/11) | 57 mil **[V]** | 32 mil **[V]** | 8,9 mil **[V]** | não verificado |
| Licença | GPL-3.0 | LGPL-3.0 | MIT; plugin live/paper exige licença **[V]** | Apache 2.0 + Commons Clause **[V]** |
| Aprendizagem **[E]** | média | alta | baixa–média | média |
| Fidelidade | sem slippage no backtest; entradas na abertura da vela **[S]** | modelos de fill configuráveis, L1–L3 **[S]** | não avaliada | vetorizado; fidelidade depende de quem programa **[E]** |
| Multi-ativo | só cripto | cripto e IBKR (adaptadores estáveis) **[S]** | cripto; ações via Alpaca em beta **[S]** | qualquer série |
| Carteira com alvo de volatilidade **[E]** | pouco natural | possível | pouco natural | natural |
| Bom para | operar bot cripto | execução séria multi-corretora | prototipagem cripto | varrer hipóteses |

Fontes: [freqtrade backtesting](https://www.freqtrade.io/en/stable/backtesting/), [lookahead-analysis](https://www.freqtrade.io/en/stable/lookahead-analysis/), [nautilus fill models](https://nautilustrader.io/docs/latest/concepts/backtesting/fill-models/), [integrações](https://nautilustrader.io/docs/latest/integrations/), [jesse live](https://docs.jesse.trade/docs/livetrade), [vectorbt](https://github.com/polakowo/vectorbt).

### Dados

| Dados | Fonte | Notas |
|---|---|---|
| OHLCV cripto | [Binance public data](https://github.com/binance/binance-public-data) e API `data-api.binance.vision` | Gratuito, com checksums; usado aqui **[C]** |
| OHLCV Kraken | API (só 720 velas) e ficheiros trimestrais de trades ([nota freqtrade](https://www.freqtrade.io/en/stable/exchanges/)) | **[V]** |
| Funding | `fapi.binance.com/fapi/v1/fundingRate`; `futures.kraken.com/derivatives/api/v4/historicalfundingrates` (≈1 ano) | **[C]**; acesso a dados não implica poder negociar |
| ETFs | Yahoo (yfinance) | Não oficial, pode mudar **[E]** |
| Ações sem viés de sobrevivência | [Ken French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) (carteiras agregadas) | **[V página]**; não dá ações individuais |
| Alternativa paga/grátis | [Tiingo](https://www.tiingo.com/about/pricing): grátis 500 símbolos/mês; uso interno | **[S]**; cobertura de deslistadas não verificada |

Não encontrei fonte gratuita verificada de ações individuais sem viés de sobrevivência.

---

## 6. Portugal: fiscalidade e regulação

Textos consultados no Portal das Finanças em 30/11/2026. **Confirmar o caso concreto com um contabilista.** A numeração do art. 10.º mudou com o DL 97/2026; guias antigos citam o n.º 19 para a regra dos 365 dias.

### Ações e ETFs **[V]**
- Saldo positivo de mais-valias: **28%** ([art. 72.º](https://info.portaldasfinancas.gov.pt/pt/informacao_fiscal/codigos_tributarios/cirs_rep/Pages/irs72.aspx), n.º 1 c), com opção de englobamento (n.º 13).
- **Englobamento obrigatório** para valores mobiliários detidos menos de 365 dias se o rendimento coletável, com o saldo, atingir o último escalão (n.º 14).
- Valores admitidos à negociação e fundos abertos: exclusão de **10%** (detidos >2 e <5 anos), **20%** (5 a <8), **30%** (≥8) ([art. 43.º, n.º 5](https://info.portaldasfinancas.gov.pt/pt/informacao_fiscal/codigos_tributarios/cirs_rep/Pages/irs43.aspx)).
- FIFO, por cada instituição (art. 43.º, n.os 8 d e 9).
- Reporte de perdas por 5 anos **apenas com englobamento** ([art. 55.º, n.º 1 d](https://info.portaldasfinancas.gov.pt/pt/informacao_fiscal/codigos_tributarios/cirs_rep/Pages/irs55.aspx)).

### Criptoativos ([art. 10.º](https://info.portaldasfinancas.gov.pt/pt/informacao_fiscal/codigos_tributarios/cirs_rep/Pages/irs10.aspx)) **[V]**
- Venda de criptoativos que não sejam valores mobiliários: mais-valia (n.º 1 k), 28%.
- Detidos **≥365 dias**: ganhos **e perdas** excluídos (n.º 22).
- **Cripto por cripto**: sem tributação no momento; o recebido herda o valor de aquisição (n.º 23).
- Estes regimes dependem da residência da contraparte/pagador (UE, EEE ou país com troca de informações) (n.º 24; o texto publicado remete ainda para a numeração antiga).
- FIFO por prestador (art. 43.º, n.os 8 g e 9). Sair de residente conta como alienação (n.º 25).

Consequência para a estratégia: vendas antes de 365 dias para euros pagam 28%. Se vender para uma stablecoin se qualifica como troca cripto-cripto é algo a **confirmar** antes de contar com isso **[E]**.

### Derivados, CFDs, perpétuos
- Instrumentos financeiros derivados: art. 10.º, n.º 1 e), saldo anual a 28%; **sem isenção por prazo** **[V]**.
- Enquadrar um perpétuo cripto aqui é a minha interpretação; tratamento fiscal do funding **não verificado** **[E]**.

### Regulação
- [ESMA, 24/02/2026](https://www.esma.europa.eu/press-news/esma-news/esma-reminds-firms-their-obligations-under-cfd-product-intervention-measures) **[V comunicado]**: perpétuos alavancados são **provavelmente** abrangidos pelas medidas nacionais sobre CFDs: limites de alavancagem, aviso de risco, fecho por margem, proteção de saldo negativo, proibição de benefícios, teste de adequação sem aconselhamento.
- Em Portugal: Regulamento CMVM n.º 5/2019 **[S]**. Limites de referência para não profissionais: 30:1 (principais pares cambiais), 20:1, 10:1, 5:1 e **2:1 em cripto** **[S]**.
- Kraken oferece derivados no EEE por uma entidade licenciada pela CySEC ([comissões EEE](https://support.kraken.com/articles/fees-for-derivatives-trading-eea)) **[V]**. A alavancagem que concede hoje a um retalhista português **não foi verificada** (fontes secundárias referem 10×, o que colidiria com 2:1).
- MiCA: [Lei n.º 69/2025](https://www.bportugal.pt/en/page/application-authorisation-crypto-asset-service-provider) de 22/12/2025; autorização pelo Banco de Portugal em coordenação com a CMVM; **regime transitório terminou a 01/07/2026** **[V]**. Usar só prestadores autorizados. A MiCA não substitui a MiFID II nos derivados **[E]**.

---

## 7. APIs e WebSockets para execução automática

### É preciso tempo real? **[E, com base nas docs abaixo]**

| Estratégia | Dados | Ordens | WebSocket |
|---|---|---|---|
| Tendência semanal/diária (recomendada) | 1 pedido REST por dia | REST | **Não** |
| Intradiária (minutos) | REST possível, WS preferível | REST ou WS | Opcional |
| Funding / margem | preços e margem contínuos | REST/WS + stops na corretora | **Sim**, na prática |
| Market making / alta frequência | livro em tempo real | WS ou FIX | **Obrigatório** (não recomendado) |

### Kraken **[V salvo indicação]**
- Spot: REST (HMAC-SHA512), WebSocket v2 (token obtido por REST) e FIX ([comparação](https://docs.kraken.com/exchange/guides/general/api-comparison)). Derivados têm motor e endpoints separados.
- WebSocket v2: `wss://ws.kraken.com/v2` (público) e `wss://ws-auth.kraken.com/v2` (privado); ligação inativa fecha ao fim de ~1 min; limite de reconexões ~150 por 10 min por IP ([docs](https://docs.kraken.com/exchange/guides/websockets/introduction)) **[S]**.
- Limites de ordens por par, partilhados entre protocolos; escalão inicial: contador máximo 60, decai 1/s, 60 ordens abertas ([limites](https://docs.kraken.com/exchange/guides/general/ratelimits)). Irrelevantes para uma estratégia semanal.
- `AddOrder` tem `validate=true`: valida sem executar ([docs](https://docs.kraken.com/api/docs/rest-api/add-order)) **[S]**. Requer chave.
- Ambiente demo de futuros: não confirmado (o endereço antigo redireciona para página comercial).

### freqtrade
- Dry-run: chaves opcionais; carteira e ordens simuladas; ordens a mercado preenchidas pelo livro, até 5% de slippage ([docs](https://www.freqtrade.io/en/stable/configuration/#dry-run)) **[V]**.
- `exchange.enable_ws`, ativo por omissão, recurso a REST se falhar **[S]**.

### Interactive Brokers
A API exige, tanto quanto sei, TWS ou IB Gateway a correr e subscrições para dados em tempo real; há conta de paper. **[E, não verificado: a página devolveu 403]**

### Requisitos antes de qualquer ordem real **[E]**
Chave sem permissão de levantamento; restrição por IP; segredos fora do git; ordens idempotentes com ID próprio; reconciliar saldos antes de agir; limite de ordem e de perda; interruptor de paragem; alerta de falha. Para o protótipo em paper: **nenhuma chave**.

---

## 8. Recomendação

### Uma estratégia: tendência BTC+ETH spot, long/cash, com alvo de volatilidade

| Parâmetro (congelado) | Valor |
|---|---|
| Ativos | BTC e ETH, peso base 50/50 |
| Sinal por ativo | fração de {30, 90, 365 dias} em que o preço está acima do de há L dias |
| Dimensão | peso base × sinal × min(1, 30% / vol. anualizada de 60 dias) |
| Frequência | cálculo no fecho UTC de domingo, execução simulada no dia seguinte |
| Alavancagem, short, perpétuos | nenhum |
| Custos no paper | 0,80% por lado + 10 pb de slippage |
| Benchmarks | buy&hold 50/50 e 30% fixo |

Porquê: pouca rotação, sem risco de liquidação, MDD histórico de −22,7% contra −76%, regras definidas antes dos testes. SOL fica de fora (histórico curto).

O que **não** é: uma vantagem demonstrada sobre o buy&hold, nem uma fonte de 25 €/dia. Com 10.000 € e a minha expectativa de 6–14% brutos, são **600–1.400 €/ano antes de impostos, em média, com anos negativos [E]**.

### Uma stack: Python + pandas/numpy + API REST pública da Kraken

- Já instalados e já usados neste repositório; sem chaves, sem servidor, sem WebSocket.
- Um agendamento diário (por exemplo GitHub Actions) e um registo em CSV chegam.
- freqtrade só se um dia houver execução real; nautilus_trader só com várias corretoras ou intradiário.

### Protótipo
1. `signal.py`: reutiliza as regras de `study.py`, lê velas diárias Kraken (720 chegam para 365 dias).
2. `paper.py`: carteira simulada, ordens, comissões, lotes FIFO e imposto estimado.
3. Um teste: o sinal do protótipo reproduz o do backtest nas mesmas datas.
4. Repetir o backtest em pares EUR, com atraso extra e custos ×2.
5. Paper trading **mínimo 6 meses**: aceitar se não houver falhas nem sinais perdidos e o desvio face ao modelo for < 50 pb/mês. Rendimento nesse período não decide nada.
6. Paragem pré-definida: se, com dinheiro real no futuro, a queda ultrapassar 35%, parar e rever.

---

## Limitações desta pesquisa

- Não li na íntegra: Zarattini et al. (403), He et al. e Kitron (parcial), o livro de López de Prado; do BIS li uma versão com dados até 2022. Dos restantes artigos li as secções e tabelas citadas.
- McLean & Pontiff (decaimento pós-publicação) e Jegadeesh & Titman não foram consultados.
- Estudos de day trading, para contexto: Barber, Lee, Liu, Odean, [*The Cross-Section of Speculator Skill*](https://faculty.haas.berkeley.edu/odean/papers/day%20traders/Day%20Trading%20Skill%20110523.pdf) (Taiwan 1992–2006; os 500 melhores do ano anterior ganham 28,1 pb/dia líquidos, menos de 1% do total o faz de forma previsível, **[V excerto / S]**); Chague, De-Losso, Giovannetti, [*Day Trading for a Living?*](https://econpapers.repec.org/paper/spawpaper/2019wpecon47.htm) (97% dos que persistiram >300 dias perderam, **[S, resumo]**).
- DEGIRO, Coinbase (oficial), Bybit, margin fees e alavancagem efetiva na Kraken: não verificados.
- Os backtests são de investigação, num só histórico já conhecido. Nada aqui é aconselhamento financeiro ou fiscal.
