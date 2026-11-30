"""Varredura de setups em cripto/EUR, com custos, dentro e fora da amostra. Só biblioteca padrão.

    python research/edge/scan.py PASTA_CACHE

Dados: velas de 5 min da API pública da Binance (a Kraken só dá as últimas 720 velas).
Regras fixadas antes de ver resultados:
- escolha em 2021-2024 (dentro da amostra); validação em 2025 em diante (fora da amostra);
- sinal no fecho da vela, entrada à abertura seguinte, uma posição de cada vez, só compra;
- saídas verificadas em velas de 5 min; se a mesma vela toca no stop e no alvo, conta o stop;
- rácio alvo/stop >= 2,5.
"""
import json
import math
import sys
import time
import urllib.request
from array import array
from bisect import bisect_left, insort
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ASSETS = ["BTC", "ETH", "SOL", "XRP"]
TIMEFRAMES = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400}
EXITS = [(0.03, 0.01), (0.04, 0.01), (0.04, 0.015), (0.05, 0.01), (0.05, 0.015)]
SETUPS = ([("climax", k, r) for k in (2, 3) for r in (25, 20)]
          + [("breakout", n, v) for n in (20, 55) for v in (0, 1.5)]
          + [("pullback", e, c) for e in (21, 50) for c in ("verde", "maximo")])
# por lado: (comissão, slippage). entrada, saída no alvo, saída no stop
COSTS = {"taker": ((0.008, 0.001), (0.008, 0.001), (0.008, 0.001)),
         "maker40": ((0.004, 0.0), (0.004, 0.0), (0.008, 0.001)),
         "zero": ((0.0, 0.0), (0.0, 0.0), (0.0, 0.0))}
ts = lambda y: int(datetime(y, 1, 1, tzinfo=timezone.utc).timestamp())
START, SPLIT = ts(2021), ts(2025)


# ---------- dados ----------
def fetch_chunk(symbol, start):
    url = f"https://data-api.binance.vision/api/v3/klines?symbol={symbol}&interval=5m&startTime={start * 1000}&limit=1000"
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research"}), timeout=30) as r:
                return json.load(r)
        except OSError:
            if attempt == 4:
                raise
            time.sleep(2 * (attempt + 1))


def load(asset, cache):
    path = cache / f"{asset}EUR_5m.bin"
    cols = [array("d") for _ in range(6)]
    if path.exists():
        raw = array("d")
        raw.frombytes(path.read_bytes())
        n = len(raw) // 6
        return [raw[i * n:(i + 1) * n] for i in range(6)]
    now = int(time.time()) // 300 * 300
    starts = range(START, now, 1000 * 300)
    with ThreadPoolExecutor(6) as pool:
        chunks = pool.map(lambda s: fetch_chunk(f"{asset}EUR", s), starts)
        last = 0
        for chunk in chunks:
            for row in chunk:
                t = row[0] // 1000
                if last < t < now:                      # sem repetidos e sem a vela aberta
                    last = t
                    for col, value in zip(cols, (t, row[1], row[2], row[3], row[4], row[5])):
                        col.append(float(value))
    path.write_bytes(b"".join(c.tobytes() for c in cols))
    return cols


def resample(bars, seconds):
    t, o, h, l, c, v = bars
    out = [array("d") for _ in range(6)]
    key = None
    for i in range(len(t)):
        k = int(t[i]) // seconds
        if k != key:
            key = k
            for col, value in zip(out, (k * seconds, o[i], h[i], l[i], c[i], v[i])):
                col.append(value)
        else:
            out[2][-1] = max(out[2][-1], h[i])
            out[3][-1] = min(out[3][-1], l[i])
            out[4][-1] = c[i]
            out[5][-1] += v[i]
    return out


# ---------- indicadores e sinais (só usam velas até i) ----------
def ema(x, n):
    out, k, avg = [None] * len(x), 2 / (n + 1), sum(x[:n]) / n
    out[n - 1] = avg
    for i in range(n, len(x)):
        avg += (x[i] - avg) * k
        out[i] = avg
    return out


def wilder(x, n):
    out, avg = [None] * len(x), 0.0
    for i in range(1, len(x)):
        avg += (x[i] - avg) / min(i, n)
        if i >= n:
            out[i] = avg
    return out


def signals(bars):
    """{setup: [índices das velas onde o setup dispara]}"""
    _, o, h, l, c, v = bars
    n = len(c)
    up = [0.0] + [max(c[i] - c[i - 1], 0) for i in range(1, n)]
    down = [0.0] + [max(c[i - 1] - c[i], 0) for i in range(1, n)]
    gain, loss = wilder(up, 14), wilder(down, 14)
    atr = wilder([0.0] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, n)], 14)
    emas = {p: ema(c, p) for p in (21, 50, 200)}
    out = {s: [] for s in SETUPS}
    volume = s1 = s2 = 0.0
    widths, window = deque(), []
    squeeze_at = -10 ** 9
    highs = {20: deque(), 55: deque()}                 # máximos das N velas anteriores
    for i in range(n):
        # Bollinger 20 e compressão (largura no quintil inferior das últimas 120)
        s1 += c[i]
        s2 += c[i] * c[i]
        if i >= 20:
            s1 -= c[i - 20]
            s2 -= c[i - 20] ** 2
        if i >= 19:
            mean = s1 / 20
            width = math.sqrt(max(s2 / 20 - mean * mean, 0)) / mean
            widths.append(width)
            insort(window, width)
            if len(widths) > 120:
                del window[bisect_left(window, widths.popleft())]
            if len(widths) == 120 and width <= window[23]:
                squeeze_at = i
        average_volume = volume / 20                    # das 20 velas anteriores
        if i >= 220 and gain[i] is not None:
            total = gain[i] + loss[i]
            rsi = 100 * gain[i] / total if total else 50
            drop = c[i - 6] - c[i]
            for setup in SETUPS:
                kind, a, b = setup
                if kind == "climax":
                    hit = rsi < b and v[i] > a * average_volume and drop >= 2 * atr[i]
                elif kind == "breakout":
                    hit = (i - squeeze_at <= 10 and c[i] > highs[a][0][1]
                           and (not b or v[i] > b * average_volume))
                else:
                    line, long = emas[a][i], emas[200][i]
                    hit = (c[i] > long and emas[50][i] > long and long > emas[200][i - 20]
                           and l[i] <= line * 1.001 and c[i] > line
                           and (c[i] > o[i] if b == "verde" else c[i] > h[i - 1]))
                if hit:
                    out[setup].append(i)
        volume += v[i]
        if i >= 20:
            volume -= v[i - 20]
        for size, q in highs.items():                   # depois do sinal: a vela i entra para a seguinte
            while q and q[-1][1] <= h[i]:
                q.pop()
            q.append((i, h[i]))
            while q[0][0] <= i - size:
                q.popleft()
    return out


# ---------- execução ----------
class Exits:
    """Primeira vela de 5 min que toca no stop ou no alvo (com blocos para saltar depressa)."""
    SIZE = 288

    def __init__(self, bars):
        self.t, self.o, self.h, self.l = bars[0], bars[1], bars[2], bars[3]
        n, k = len(self.t), self.SIZE
        self.high = [max(self.h[i:i + k]) for i in range(0, n, k)]
        self.low = [min(self.l[i:i + k]) for i in range(0, n, k)]
        self.cache = {}

    def find(self, start, take, stop):
        """(índice da saída, 'alvo'|'stop', preço de mercado) ou None se não fechou."""
        key = (start, take, stop)
        if key not in self.cache:
            entry = self.o[start]
            target, floor = entry * (1 + take), entry * (1 - stop)
            h, l, k, n, i, found = self.h, self.l, self.SIZE, len(self.t), start, None
            while i < n:
                block = i // k
                if i % k == 0 and self.high[block] < target and self.low[block] > floor:
                    i += k
                    continue
                if l[i] <= floor:
                    found = (i, "stop", min(self.o[i], floor))
                    break
                if h[i] >= target:
                    found = (i, "alvo", max(self.o[i], target) if i > start else target)
                    break
                i += 1
            self.cache[key] = found
        return self.cache[key]


def run_trades(entry_times, exits, take, stop):
    """Uma posição de cada vez. Devolve [(t_entrada, t_saida, preço entrada, preço saída, motivo)]."""
    trades, free = [], 0
    for when in entry_times:
        if when < free:
            continue
        i = bisect_left(exits.t, when)
        if i >= len(exits.t) or exits.t[i] - when > 3600:   # falha nos dados
            continue
        found = exits.find(i, take, stop)
        if found is None:
            break
        j, reason, price = found
        trades.append((exits.t[i], exits.t[j], exits.o[i], price, reason))
        free = exits.t[j] + 300
    return trades


def net_return(entry, price, reason, cost):
    (fee_in, slip_in), out_target, out_stop = cost
    fee_out, slip_out = out_target if reason == "alvo" else out_stop
    return price * (1 - slip_out) * (1 - fee_out) / (entry * (1 + slip_in) * (1 + fee_in)) - 1


def breakeven(take, stop, cost):
    win = net_return(1, 1 + take, "alvo", cost)
    lose = net_return(1, 1 - stop, "stop", cost)
    return -lose / (win - lose)


def stats(returns):
    n = len(returns)
    if not n:
        return {"n": 0, "win": 0, "mean": 0, "total": 0, "t": 0, "pf": 0}
    mean = sum(returns) / n
    sd = math.sqrt(sum((r - mean) ** 2 for r in returns) / (n - 1)) if n > 1 else 0
    gains, losses = sum(r for r in returns if r > 0), -sum(r for r in returns if r < 0)
    return {"n": n, "win": sum(r > 0 for r in returns) / n, "mean": mean, "total": sum(returns),
            "t": mean / (sd / math.sqrt(n)) if sd else 0, "pf": gains / losses if losses else 0}


def split(trades, cost):
    inside = [net_return(e, p, why, cost) for a, b, e, p, why in trades if b < SPLIT]
    outside = [net_return(e, p, why, cost) for a, b, e, p, why in trades if a >= SPLIT]
    return stats(inside), stats(outside)


def main(cache):
    cache.mkdir(parents=True, exist_ok=True)
    configs, pooled, coverage, baseline = [], {}, {}, {}
    for asset in ASSETS:
        started = time.time()
        bars = load(asset, cache)
        exits = Exits(bars)
        coverage[asset] = [datetime.fromtimestamp(bars[0][0], timezone.utc).date().isoformat(),
                           datetime.fromtimestamp(bars[0][-1], timezone.utc).date().isoformat(), len(bars[0])]
        # referência: entrar de hora a hora, sem qualquer sinal
        hourly = [t for t in bars[0] if t % 3600 == 0]
        for take, stop in EXITS:
            sample = []
            for when in hourly[::6]:
                i = bisect_left(bars[0], when)
                found = exits.find(i, take, stop)
                if found:
                    sample.append((when, bars[0][found[0]], bars[1][i], found[2], found[1]))
            baseline[(asset, take, stop)] = sample
        for name, seconds in TIMEFRAMES.items():
            frame = bars if seconds == 300 else resample(bars, seconds)
            found = signals(frame)
            for setup in SETUPS:
                times = [frame[0][i] + seconds for i in found[setup]]
                for take, stop in EXITS:
                    trades = run_trades(times, exits, take, stop)
                    configs.append({"asset": asset, "tf": name, "setup": setup, "take": take, "stop": stop, "trades": trades})
                    pooled.setdefault((name, setup, take, stop), []).extend(trades)
        exits.cache.clear()
        print(f"{asset}: {coverage[asset]} em {time.time() - started:.0f} s", flush=True)

    report = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "coverage": coverage,
              "tested": len(configs), "pooled_tested": len(pooled), "costs": {}}
    for scenario, cost in COSTS.items():
        rows = []
        for cfg in configs:
            inside, outside = split(cfg["trades"], cost)
            rows.append({**{k: cfg[k] for k in ("asset", "tf", "setup", "take", "stop")},
                         "is": inside, "oos": outside, "be": breakeven(cfg["take"], cfg["stop"], cost)})
        groups = []
        for (tf, setup, take, stop), trades in pooled.items():
            inside, outside = split(trades, cost)
            groups.append({"asset": "TODOS", "tf": tf, "setup": setup, "take": take, "stop": stop,
                           "is": inside, "oos": outside, "be": breakeven(take, stop, cost)})
        chosen = [r for r in rows if r["is"]["n"] >= 30 and r["is"]["mean"] > 0]
        passed = [r for r in chosen if r["oos"]["n"] >= 20 and r["oos"]["mean"] > 0 and r["oos"]["win"] > r["be"]]
        strong = [r for r in passed if r["is"]["t"] >= 2 and r["oos"]["t"] >= 2]
        enough = [r for r in rows if r["is"]["n"] >= 30 and r["oos"]["n"] >= 20]
        pooled_chosen = [r for r in groups if r["is"]["n"] >= 30 and r["is"]["mean"] > 0]
        best = {}
        for tf in TIMEFRAMES:                             # melhor por intervalo, escolhido SÓ dentro da amostra
            for asset in ASSETS:
                options = [r for r in rows if r["tf"] == tf and r["asset"] == asset and r["is"]["n"] >= 30]
                if options:
                    best[f"{asset} {tf}"] = max(options, key=lambda r: r["is"]["mean"])
        report["costs"][scenario] = {
            "enough": len(enough), "is_positive": len(chosen), "passed": passed, "strong": strong,
            "oos_positive_all": sum(r["oos"]["mean"] > 0 for r in enough),
            "pooled_is_positive": pooled_chosen, "best": best,
            "top_is": sorted(enough, key=lambda r: r["is"]["mean"], reverse=True)[:12],
            "by_tf": {tf: {"configs": len(g := [r for r in enough if r["tf"] == tf]),
                           "median_oos": sorted(r["oos"]["mean"] for r in g)[len(g) // 2] if g else None,
                           "oos_positive": sum(r["oos"]["mean"] > 0 for r in g)} for tf in TIMEFRAMES},
        }
        report["costs"][scenario]["baseline"] = {
            f"{a} {int(t * 1000) / 10}/{int(s * 1000) / 10}": {"is": split(sample, cost)[0], "oos": split(sample, cost)[1],
                                                               "be": breakeven(t, s, cost)}
            for (a, t, s), sample in baseline.items()}
    (cache / "report.json").write_text(json.dumps(report))
    export(report, Path(__file__).resolve().parents[2] / "bot" / "edge.json")
    show(report)


def export(report, path):
    """Resumo para a dashboard: por ativo e intervalo, a melhor configuração de 2021-24 e o que fez depois."""
    short = lambda s: {"n": s["n"], "win": round(s["win"], 4), "mean": round(s["mean"], 6), "t": round(s["t"], 2)}
    out = {"generated": report["generated"], "coverage": report["coverage"], "tested": report["tested"], "costs": {}}
    for scenario, data in report["costs"].items():
        out["costs"][scenario] = {
            "positive_is": data["is_positive"], "passed": len(data["passed"]), "strong": len(data["strong"]),
            "enough": data["enough"], "positive_oos": data["oos_positive_all"],
            "best": {key: {"setup": r["setup"], "take": r["take"], "stop": r["stop"], "be": round(r["be"], 4),
                           "is": short(r["is"]), "oos": short(r["oos"]),
                           "passed": any(all(p[k] == r[k] for k in ("asset", "tf", "setup", "take", "stop")) for p in data["passed"])}
                     for key, r in data["best"].items()}}
    path.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")


def line(r):
    i, o = r["is"], r["oos"]
    setup = " ".join(str(x) for x in r["setup"])
    return (f"{r['asset']:5} {r['tf']:3} {setup:18} {r['take']*100:.1f}/{r['stop']*100:.1f} BE {r['be']*100:4.1f}% | "
            f"21-24 n={i['n']:5} acerto {i['win']*100:4.1f}% media {i['mean']*100:+.3f}% t={i['t']:+.1f} | "
            f"25-26 n={o['n']:5} acerto {o['win']*100:4.1f}% media {o['mean']*100:+.3f}% t={o['t']:+.1f}")


def show(report):
    print(f"\nconfigurações testadas: {report['tested']} (+{report['pooled_tested']} agregadas por ativo)")
    for scenario, data in report["costs"].items():
        print(f"\n===== custos: {scenario} =====")
        print(f"com amostra suficiente: {data['enough']} | positivas 2021-24: {data['is_positive']} | "
              f"dessas passam 2025-26: {len(data['passed'])} | fortes (t>=2 nos dois): {len(data['strong'])} | "
              f"positivas em 2025-26 entre todas: {data['oos_positive_all']}")
        for tf, v in data["by_tf"].items():
            if v["configs"]:
                print(f"  {tf}: {v['configs']} configs, mediana por trade 25-26 {v['median_oos']*100:+.3f}%, positivas {v['oos_positive']}")
        print("-- passaram:")
        for r in sorted(data["passed"], key=lambda r: r["oos"]["t"], reverse=True)[:20]:
            print(line(r))
        print("-- 12 melhores em 2021-24 e o que fizeram depois:")
        for r in data["top_is"]:
            print(line(r))
        print(f"-- agregadas (4 ativos) positivas em 2021-24: {len(data['pooled_is_positive'])}")
        for r in sorted(data["pooled_is_positive"], key=lambda r: r["is"]["t"], reverse=True)[:10]:
            print(line(r))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
