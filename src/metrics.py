"""Métricas da carteira virtual e pontos para os gráficos SVG."""
from statistics import mean, stdev

TAX_RATE = 0.28


def summary(initial: float, current: float, equity_rows: list, orders: list) -> dict:
    series = [initial] + [r["total"] for r in equity_rows] + [current]
    peak, drawdowns = initial, []
    for value in series:
        peak = max(peak, value)
        drawdowns.append(value / peak - 1)
    daily = [b["total"] / a["total"] - 1 for a, b in zip(equity_rows, equity_rows[1:])]
    sharpe = vol = None
    if len(daily) >= 30:                     # com menos dias o número não diz nada
        spread = stdev(daily)
        vol = spread * 365 ** 0.5
        sharpe = mean(daily) / spread * 365 ** 0.5 if spread > 0 else None
    gains = {}
    for order in orders:
        gains[order["ts"][:4]] = gains.get(order["ts"][:4], 0.0) + order["gain_taxable"]
    return {"pnl": current - initial, "return": current / initial - 1, "series": series,
            "drawdowns": drawdowns, "drawdown": drawdowns[-1], "max_drawdown": min(drawdowns),
            "vol": vol, "sharpe": sharpe, "days": len(equity_rows),
            "fees": sum(o["fee"] for o in orders), "slippage": sum(o["spread_slippage"] for o in orders),
            # estimativa: 28% do saldo anual positivo de lotes < 365 dias, sem reporte de perdas
            "tax": sum(TAX_RATE * max(g, 0) for g in gains.values())}


def svg_points(values: list, width=600, height=160, top: float = None) -> str:
    low, high = min(values), max(values) if top is None else top
    span = (high - low) or 1
    step = width / max(len(values) - 1, 1)
    return " ".join(f"{i * step:.1f},{height - (v - low) / span * (height - 10) - 5:.1f}"
                    for i, v in enumerate(values))
