"""Custos observados: livro de ordens Kraken (instantâneo) e funding Kraken Futures (EEE usa Kraken, não Binance).
Uso: python research/quant/costs.py"""
import numpy as np
import pandas as pd
import requests

H = {"User-Agent": "Mozilla/5.0"}


def walk(levels, notional):
    left, qty = notional, 0.0
    for price, size, *_ in levels:
        price, size = float(price), float(size)
        take = min(left, price * size)
        qty += take / price
        left -= take
        if left <= 1e-9:
            return notional / qty
    return float("nan")


print("Instantâneo", pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M UTC"), "(um único momento; não é média)")
for pair in ("XBTEUR", "ETHEUR", "SOLEUR"):
    book = next(iter(requests.get(f"https://api.kraken.com/0/public/Depth?pair={pair}&count=500", headers=H, timeout=30).json()["result"].values()))
    ask, bid = float(book["asks"][0][0]), float(book["bids"][0][0])
    mid = (ask + bid) / 2
    slip = " ".join(f"| {n} EUR: {(walk(book['asks'], n) / mid - 1) * 1e4:.2f} bp" for n in (100, 1000, 10000, 100000))
    print(f"{pair}: spread {(ask - bid) / mid * 1e4:.2f} bp; custo vs mid na compra a mercado {slip}")

print("\nFunding Kraken Futures (relativeFundingRate horário, tudo o que o endpoint devolve)")
for sym in ("PF_XBTUSD", "PF_ETHUSD", "PF_SOLUSD"):
    rows = requests.get(f"https://futures.kraken.com/derivatives/api/v4/historicalfundingrates?symbol={sym}", headers=H, timeout=60).json()["rates"]
    s = pd.Series({pd.Timestamp(r["timestamp"]): r["relativeFundingRate"] for r in rows}).sort_index()
    d = s.resample("D").sum()
    ann = s.mean() * 24 * 365
    print(f"{sym}: {s.index[0].date()} a {s.index[-1].date()}, {len(s)} h; anualizado {ann:.2%}; horas negativas {(s < 0).mean():.1%}; "
          f"dias negativos {(d < 0).mean():.1%}; pior 30d {d.rolling(30).sum().min():.2%}; últimos 90d anualizado {d.iloc[-90:].mean() * 365:.2%}")

print("\nArrasto anual de comissões numa conta pequena (cálculo): ordens/ano x max(mínimo, taxa)")
for cap in (1000, 5000, 10000, 25000, 50000, 100000):
    # IBKR Portugal tiered: 0,05%, mín. 1,25 EUR; 8 ETFs, 12 rebalanceamentos, rotação 150%/ano (study.py)
    orders = 8 * 12
    ibkr = orders * max(1.25, 0.0005 * cap * 3.0 / orders) / cap
    # Kraken Pro: volume 30d decide o escalão; 2.47x rotação unidirecional => ~4.9x capital negociado/ano
    traded = 4.94 * cap
    m = traded / 12
    taker = 0.008 if m < 2500 else 0.006 if m < 10000 else 0.0038 if m < 25000 else 0.0035 if m < 50000 else 0.003
    print(f"{cap:>7} EUR: ETFs IBKR {ibkr:.2%}/ano | cripto Kraken taker {taker:.2%} => {traded * taker / cap:.2%}/ano")
