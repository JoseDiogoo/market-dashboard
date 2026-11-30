"""Estudo para RESEARCH_REPORT.md. Regras fixadas antes de ver resultados; sem otimização.

Uso: python research/quant/study.py            (descarrega e guarda em cache, depois calcula)
     python research/quant/study.py selftest   (verifica o DSR contra o exemplo do paper)
Pressupostos: cripto diário com sinal no fecho t e execução no fecho t+1; ETFs mensais/semanais
executam no próprio fecho do sinal (otimista); pesos-alvo repostos a cada período; custos por lado em COST_*;
preços em USD (sem risco cambial EUR/USD); impostos aproximados em after_tax().
"""
import json
import sys
import time
from itertools import combinations
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd
import requests

DATA = Path(__file__).parent / "data"
END = pd.Timestamp("2026-11-29")          # último dia completo
COST_CRYPTO = (0.001, 0.0025, 0.005, 0.008, 0.01)
COST_ETF = (0.0005, 0.001, 0.0025)
N = NormalDist()


def get(url, name):
    f = DATA / f"{name}.json"
    if not f.exists():
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=40)
        r.raise_for_status()
        f.write_text(r.text, encoding="utf-8")
        time.sleep(0.25)
    return json.loads(f.read_text(encoding="utf-8"))


def binance_daily(sym):
    rows, start = [], 1483228800000
    while True:
        page = get(f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval=1d&limit=1000&startTime={start}",
                   f"k_{sym}_{start}")
        rows += page
        if len(page) < 1000:
            break
        start = page[-1][0] + 86400000
    idx = pd.to_datetime([r[0] for r in rows], unit="ms")
    df = pd.DataFrame({"close": [float(r[4]) for r in rows], "high": [float(r[2]) for r in rows]}, index=idx)
    return df[df.index <= END]


def funding(sym):
    rows, start = [], 1704067200000       # 2024-01-01
    while True:
        page = get(f"https://fapi.binance.com/fapi/v1/fundingRate?symbol={sym}&startTime={start}&limit=1000",
                   f"f_{sym}_{start}")
        rows += page
        if len(page) < 1000:
            break
        start = page[-1]["fundingTime"] + 1
    s = pd.Series([float(r["fundingRate"]) for r in rows],
                  index=pd.to_datetime([r["fundingTime"] for r in rows], unit="ms"))
    return s[s.index < END + pd.Timedelta(days=1)]


def yahoo(ticker):
    j = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?period1=0&period2=1796000000&interval=1d&events=div%2Csplit",
            f"y_{ticker.strip('^')}")["chart"]["result"][0]
    q = j["indicators"].get("adjclose", [{}])[0].get("adjclose") or j["indicators"]["quote"][0]["close"]
    idx = pd.to_datetime(j["timestamp"], unit="s").normalize()
    s = pd.Series(q, index=idx, dtype=float).dropna()
    return s[s.index <= END]


# ---------- métricas ----------
def metrics(r, ppy, rf=None):
    r = r.dropna()
    eq = (1 + r).cumprod()
    ex = r - (rf.reindex(r.index).fillna(0) if rf is not None else 0)
    dd = eq / eq.cummax().clip(lower=1) - 1
    cagr = eq.iloc[-1] ** (ppy / len(r)) - 1
    down = np.sqrt((np.minimum(ex, 0) ** 2).mean())
    return dict(cagr=cagr, vol=r.std() * ppy ** .5, sharpe=ex.mean() / ex.std() * ppy ** .5,
                sortino=ex.mean() / down * ppy ** .5, mdd=dd.min(), calmar=cagr / -dd.min())


def after_tax(r, rate=0.28):
    """Aproximação: taxa autónoma de 28% sobre cada ano civil positivo, sem reporte de perdas
    (o reporte exige englobamento, art. 55.º CIRS). Ignora mais-valias não realizadas (o que
    prejudica o buy&hold), a isenção cripto >=365 dias e a troca cripto-cripto não tributada."""
    eq = 1.0
    for _, g in r.groupby(r.index.year):
        pnl = eq * ((1 + g).prod() - 1)
        eq += pnl - rate * max(pnl, 0)
    return eq ** (365.25 / (r.index[-1] - r.index[0]).days) - 1


def run(prices, weights, cost, cash=None):
    """weights decididos no fecho t; aplicam-se ao retorno de t+1 para t+2."""
    rets = prices.pct_change()
    w = weights.shift(2).fillna(0)
    drift = (w.shift(1) * (1 + rets.shift(1))).fillna(0)
    drift = drift.div(drift.sum(axis=1) + (1 - w.shift(1).sum(axis=1)).fillna(1), axis=0).fillna(0)
    turn = (w - drift).abs().sum(axis=1)
    gross = (w * rets.fillna(0)).sum(axis=1)
    if cash is not None:
        gross += (1 - w.sum(axis=1)).clip(lower=0) * cash.reindex(prices.index).fillna(0)
    return gross - cost * turn, turn


# ---------- validação ----------
def expected_max_sr(var_trials, n):
    g = 0.5772156649
    return var_trials ** .5 * ((1 - g) * N.inv_cdf(1 - 1 / n) + g * N.inv_cdf(1 - 1 / (n * np.e)))


def dsr(sr, sr0, t, skew, kurt):
    """Bailey & López de Prado (2014). sr e sr0 por período (não anualizados)."""
    return N.cdf((sr - sr0) * (t - 1) ** .5 / (1 - skew * sr + (kurt - 1) / 4 * sr ** 2) ** .5)


def pbo(matrix, s=16):
    """CSCV (Bailey et al.): fração de partições em que o melhor IS fica <= mediana OOS."""
    blocks = np.array_split(matrix, s)
    lam = []
    for c in combinations(range(s), s // 2):
        tr = np.vstack([blocks[i] for i in c])
        te = np.vstack([blocks[i] for i in range(s) if i not in c])
        best = np.argmax(tr.mean(0) / tr.std(0))
        oos = te.mean(0) / te.std(0)
        w = (oos <= oos[best]).sum() / (len(oos) + 1)
        lam.append(np.log(w / (1 - w)))
    return float((np.array(lam) <= 0).mean())


def selftest():
    a = 250
    sr0 = expected_max_sr(0.5 / a, 100)
    v = dsr(2.5 / a ** .5, sr0, 1250, -3, 10)
    assert abs(v - 0.9004) < 0.001, v
    rng = np.random.default_rng(0)
    noise = rng.normal(0, 1, (1600, 20))
    assert 0.2 < pbo(noise, 10) < 0.8, "ruído puro deve dar PBO ~0.5"
    good = noise.copy()
    good[:, 3] += 0.5
    assert pbo(good, 10) < 0.05
    print(f"selftest OK: DSR do exemplo do paper = {v:.4f}")


def row(name, r, turn, ppy, rf=None, tax=True):
    m = metrics(r, ppy, rf)
    years = (r.index[-1] - r.index[0]).days / 365.25
    m.update(name=name, turnover=turn.sum() / 2 / years, trade_days=(turn > 0.01).sum() / years)
    if tax:
        m["cagr_tax"] = after_tax(r)
    return m


def show(title, rows):
    print(f"\n## {title}")
    cols = ["name", "cagr", "cagr_tax", "vol", "sharpe", "sortino", "mdd", "calmar", "turnover", "trade_days"]
    df = pd.DataFrame(rows)
    df = df[[c for c in cols if c in df]]
    for c in ("cagr", "cagr_tax", "vol", "mdd"):
        if c in df:
            df[c] = (df[c] * 100).round(1)
    print(df.round(2).to_string(index=False))


def crypto_study(tbill):
    px = pd.DataFrame({s: binance_daily(s + "USDT").close for s in ("BTC", "ETH", "SOL")})
    print("cripto: primeiro dia", {c: str(px[c].first_valid_index().date()) for c in px}, "último", px.index[-1].date())
    rets = px.pct_change()
    vol = rets.rolling(60).std() * 365 ** .5
    weekly = lambda w: w[w.index.dayofweek == 6].reindex(px.index).ffill().fillna(0)
    ens = lambda p, ls: sum((p > p.shift(l)).astype(float) for l in ls) / len(ls)
    start = pd.Timestamp("2019-01-01")
    rf = tbill.reindex(px.index).ffill() / 365
    variants = {}
    for assets in (["BTC"], ["BTC", "ETH"], ["BTC", "ETH", "SOL"]):
        p = px[assets]
        avail = p.shift(365).notna()
        base = avail.div(avail.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
        tag = "+".join(assets)
        signals = {
            "buy&hold igual peso": None,
            "30% fixo + cash": "fixed",
            "SMA200": (p > p.rolling(200).mean()).astype(float),
            "TSMOM 30/90/365": ens(p, (30, 90, 365)),
        }
        signals["TSMOM + vol 30%"] = signals["TSMOM 30/90/365"] * (0.30 / vol[assets]).clip(upper=1)
        for sname, sig in signals.items():
            if isinstance(sig, str) or sig is None:
                w = base[base.index.is_month_end].reindex(p.index).ffill().fillna(0)
                w = w * 0.3 if sig == "fixed" else w
            else:
                w = weekly(base * sig.fillna(0))
            variants[f"{tag} | {sname}"] = (p, w)
        # vizinhança de parâmetros, só para medir sobreajuste
        for L in (20, 50, 100, 150, 250):
            variants[f"{tag} | SMA{L}"] = (p, weekly(base * (p > p.rolling(L).mean()).astype(float)))

    main = [k for k in variants if not any(k.endswith(f"SMA{L}") for L in (20, 50, 100, 150, 250))]
    cut = lambda s, a=start, b=END: s[(s.index >= a) & (s.index <= b)]
    for label, a, b in (("total 2019-2026", start, END), ("A: 2019-2022", start, pd.Timestamp("2022-12-31")),
                        ("B: 2023-2026", pd.Timestamp("2023-01-01"), END)):
        out = []
        for k in main:
            r, t = run(*variants[k], 0.0025)
            out.append(row(k, cut(r, a, b), cut(t, a, b), 365, rf))
        show(f"Cripto {label}, custo 0,25% por lado", out)
    print("\n## Cripto: CAGR / Sharpe por custo por lado (2019-2026)")
    for k in main:
        vals = []
        for c in COST_CRYPTO:
            m = metrics(cut(run(*variants[k], c)[0]), 365, rf)
            vals.append(f"{c:.2%}: {m['cagr']:.1%}/{m['sharpe']:.2f}")
        print(f"{k:34s}", " | ".join(vals))

    mat = pd.DataFrame({k: cut(run(*v, 0.0025)[0]) for k, v in variants.items() if "30% fixo" not in k}).fillna(0)
    ex = mat.sub(cut(rf).fillna(0), axis=0)
    srs = ex.mean() / ex.std()
    strat = [k for k in mat if "buy&hold" not in k]
    best = srs[strat].idxmax()
    chosen = "BTC+ETH | TSMOM + vol 30%"
    print(f"\n## Validação: {len(strat)} variantes de tendência, {len(mat)} dias")
    print("PBO (CSCV, S=16):", round(pbo(ex[strat].to_numpy(), 16), 3))
    for k in (best, chosen):
        x = ex[k]
        sr0 = expected_max_sr(srs[strat].var(), len(strat))
        print(f"{k}: SR anual {srs[k]*365**.5:.2f}; SR0 anual {sr0*365**.5:.2f}; "
              f"DSR(N={len(strat)}) {dsr(srs[k], sr0, len(x), x.skew(), x.kurt()+3):.3f}; "
              f"DSR(N=500) {dsr(srs[k], expected_max_sr(srs[strat].var(), 500), len(x), x.skew(), x.kurt()+3):.3f}; "
              f"PSR(SR>0) {dsr(srs[k], 0, len(x), x.skew(), x.kurt()+3):.3f}")
    for bench in ("BTC+ETH | buy&hold igual peso", "BTC+ETH | 30% fixo + cash"):
        a = cut(run(*variants[chosen], 0.0025)[0] - rf.fillna(0)).to_numpy()
        b = cut(run(*variants[bench], 0.0025)[0] - rf.fillna(0)).to_numpy()
        rng = np.random.default_rng(2)
        for label, lo in (("2019-2026", 0), ("2023-2026", len(a) - len(cut(rf, pd.Timestamp("2023-01-01"))))):
            x, y = a[lo:], b[lo:]
            diffs = []
            for _ in range(5000):                      # bootstrap de blocos de 30 dias
                i = (rng.integers(0, len(x) - 30, len(x) // 30)[:, None] + np.arange(30)).ravel()
                diffs.append((x[i].mean() / x[i].std() - y[i].mean() / y[i].std()) * 365 ** .5)
            q = np.percentile(diffs, [2.5, 97.5])
            print(f"Sharpe {chosen} menos {bench} {label}: {(x.mean()/x.std()-y.mean()/y.std())*365**.5:+.2f} IC95 [{q[0]:+.2f}, {q[1]:+.2f}]")
    r, t = run(*variants[chosen], 0.0025)
    print("\nPor ano (estratégia escolhida vs buy&hold BTC+ETH):")
    bh = run(*variants["BTC+ETH | buy&hold igual peso"], 0.0025)[0]
    for y in range(2019, 2027):
        print(y, f"{(1+r[r.index.year == y]).prod()-1:+.1%}", f"{(1+bh[bh.index.year == y]).prod()-1:+.1%}")


def etf_study(tbill):
    def month(s):
        m = s.resample("ME").last()
        return m[m.index <= pd.Timestamp("2026-10-31")]
    rfm = (month(tbill) / 12).shift(1)

    multi = ["SPY", "EFA", "EEM", "IEF", "TLT", "GLD", "DBC", "VNQ"]
    p = pd.DataFrame({t: month(yahoo(t)) for t in multi}).dropna()
    ew = pd.DataFrame(1 / len(multi), index=p.index, columns=p.columns)
    sixty = ew * 0
    sixty["SPY"], sixty["IEF"] = 0.6, 0.4
    spy = ew * 0
    spy["SPY"] = 1
    sig = (p.pct_change(12).sub(((1 + rfm.reindex(p.index)).rolling(12).apply(np.prod) - 1), axis=0) > 0).astype(float)
    ens = sum((p.pct_change(l) > 0).astype(float) for l in (1, 3, 12)) / 3

    def mrun(prices, w, cost):
        # mensal: sinal e execução no fecho do mês (otimista); retorno conta a partir do mês seguinte
        rets = prices.pct_change()
        held = w.shift(1).fillna(0)
        prev = held.shift(1).fillna(0) * (1 + rets.shift(1).fillna(0))
        prev = prev.div(prev.sum(axis=1) + (1 - held.shift(1).fillna(0).sum(axis=1)), axis=0).fillna(0)
        turn = (held - prev).abs().sum(axis=1)
        cashr = rfm.reindex(prices.index).fillna(0)
        return (held * rets.fillna(0)).sum(axis=1) + (1 - held.sum(axis=1)) * cashr - cost * turn, turn

    out = []
    start = p.index[13]
    rf = rfm.reindex(p.index)
    for name, w in (("SPY buy&hold", spy), ("60/40 SPY/IEF", sixty), ("8 ETFs igual peso", ew),
                    ("8 ETFs TSMOM 12m", ew * sig), ("8 ETFs TSMOM 1/3/12m", ew * ens)):
        r, t = mrun(p, w, 0.001)
        out.append(row(name, r[start:], t[start:], 12, rf))
    show(f"ETFs multi-ativo {start.date()} a {p.index[-1].date()}, custo 0,10% por lado", out)
    for c in COST_ETF:
        m = metrics(mrun(p, ew * ens, c)[0][start:], 12, rf)
        print(f"TSMOM 1/3/12 custo {c:.2%}: CAGR {m['cagr']:.1%} Sharpe {m['sharpe']:.2f}")
    for a, b in (("2008-01-01", "2016-12-31"), ("2017-01-01", "2026-10-31")):
        out = [row(n, mrun(p, w, 0.001)[0][max(pd.Timestamp(a), start):b], mrun(p, w, 0.001)[1][max(pd.Timestamp(a), start):b], 12, rf)
               for n, w in (("60/40", sixty), ("8 ETFs igual peso", ew), ("8 ETFs TSMOM 1/3/12m", ew * ens))]
        show(f"ETFs subperíodo {a[:4]}-{b[:4]}", out)

    sectors = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    daily = pd.DataFrame({t: yahoo(t) for t in sectors}).dropna()
    s = daily.resample("ME").last()[:"2026-10-31"]
    mom = s.shift(1) / s.shift(12) - 1
    top = (mom.rank(axis=1, ascending=False) <= 3).astype(float) / 3
    rev_m = (s.pct_change().rank(axis=1) <= 3).astype(float) / 3
    ewm = pd.DataFrame(1 / 9, index=s.index, columns=s.columns)
    rf = rfm.reindex(s.index)
    start = s.index[13]
    out = []
    for name, w in (("9 setores igual peso", ewm), ("momentum 12-1 top 3", top), ("reversão 1 mês bottom 3", rev_m)):
        r, t = mrun(s, w, 0.001)
        out.append(row(name, r[start:], t[start:], 12, rf))
    show(f"Setores SPDR mensal {start.date()} a {s.index[-1].date()}, custo 0,10%", out)

    wk = daily.resample("W-FRI").last()[:"2026-11-27"]
    rets = wk.pct_change()
    print("\n## Reversão semanal setorial (bottom 3 da semana, mantém 1 semana; sinal e execução no fecho de 6.ª = otimista)")
    for c in (0, 0.0005, 0.001, 0.0025):
        for name, w in (("reversão", (rets.rank(axis=1) <= 3).astype(float) / 3), ("igual peso", rets * 0 + 1 / 9)):
            held = w.shift(1).fillna(0)
            turn = held.diff().abs().sum(axis=1)
            r = (held * rets).sum(axis=1) - c * turn
            m = metrics(r.iloc[2:], 52)
            print(f"custo {c:.2%} {name:10s} CAGR {m['cagr']:6.1%} Sharpe(rf=0) {m['sharpe']:.2f} MDD {m['mdd']:.1%} "
                  f"turnover/ano {turn.sum()/2/(len(r)/52):.1f}")


def carry_study(tbill):
    print("\n## Funding Binance USDT-M, 2024-01-01 a", END.date())
    for sym in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
        f = funding(sym)
        daily = f.resample("D").sum()
        print(f"\n{sym}: {len(f)} liquidações; negativas {(f < 0).mean():.1%}")
        for y, g in daily.groupby(daily.index.year):
            print(f"  {y}: soma {g.sum():.2%} em {len(g)} dias; anualizado {g.mean()*365:.2%}; "
                  f"dias negativos {(g < 0).mean():.1%}")
        r30 = daily.rolling(30).sum().dropna()
        neg = (daily < 0).astype(int)
        streak = neg.groupby((neg == 0).cumsum()).sum().max()
        for n in (90, 365):
            print(f"  últimos {n} dias anualizado: {daily.iloc[-n:].mean()*365:.2%}")
        print(f"  pior janela 30d {r30.min():.2%}; melhor {r30.max():.2%}; maior série de dias negativos {streak}")
        # capital: 1 em spot + 1/L de margem; 4 execuções taker (spot 0,10%, perp 0,05%), 1 ida e volta/ano
        ann = daily.mean() * 365
        for L in (1, 2, 3):
            print(f"  L={L}: retorno s/ capital ~ {(ann - 0.003) / (1 + 1/L):.2%}/ano antes de impostos")
    print("\nT-bill 13 semanas, média por ano:", {y: f"{v:.2%}" for y, v in tbill["2024":].groupby(tbill["2024":].index.year).mean().items()})
    print("\n## Risco de liquidação da perna curta: frequência de subida máxima (high) desde a entrada, 2020-2026")
    for sym in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
        k = binance_daily(sym)["2020":]
        for h in (7, 30, 90):
            up = k.high[::-1].rolling(h).max()[::-1].shift(-1) / k.close - 1
            up = up.iloc[:-h]
            print(f"{sym} {h:3d}d: P(subida>=30%) {(up >= .30).mean():.1%}; >=50% {(up >= .50).mean():.1%}; "
                  f">=95% {(up >= .95).mean():.1%}; máx {up.max():.0%}")


def ruin_study():
    """Monte Carlo (estimativa): t-Student 5 g.l., mensal, rf=0, sem contribuições."""
    rng = np.random.default_rng(1)
    print("\n## Capital vs objetivo (estimativa Monte Carlo, 20000 trajetórias, 5 anos)")
    for target in (6250, 12500):
        for cap in (1000, 5000, 10000, 25000, 50000, 100000):
            gross = target / 0.72 / cap
            line = f"alvo líquido {target} capital {cap:>6}: retorno bruto necessário {gross:7.1%}"
            for sr in (0.5, 1.0):
                vol = gross / sr
                if vol > 1.5:
                    line += f" | SR{sr}: vol {vol:.0%} (inviável)"
                    continue
                z = rng.standard_t(5, (20000, 60)) / (5 / 3) ** .5
                r = np.maximum(gross / 12 + vol / 12 ** .5 * z, -1)
                eq = np.cumprod(1 + r, axis=1)
                peak = np.maximum.accumulate(np.maximum(eq, 1), axis=1)
                p_dd = ((eq / peak - 1).min(axis=1) <= -0.5).mean()
                w = np.ones(20000)
                low = w.copy()
                for m in range(60):
                    w = np.maximum(w * (1 + r[:, m]) - target / 0.72 / 12 / cap, 0)
                    low = np.minimum(low, w)
                line += f" | SR{sr}: vol {vol:.0%} P(DD>=50%) {p_dd:.0%} P(perder metade c/ levantamentos) {(low <= .5).mean():.0%}"
            print(line)


if __name__ == "__main__":
    if sys.argv[1:] == ["selftest"]:
        selftest()
        sys.exit()
    DATA.mkdir(exist_ok=True)
    (DATA / ".gitignore").write_text("*\n")
    selftest()
    tbill = yahoo("^IRX") / 100
    crypto_study(tbill)
    etf_study(tbill)
    carry_study(tbill)
    ruin_study()
