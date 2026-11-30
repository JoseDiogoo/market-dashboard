"""Regras congeladas do RESEARCH_REPORT.md §8. Mudar qualquer valor é uma estratégia nova."""
from datetime import date, timedelta
from statistics import stdev

from .data_feed import DataError

LOOKBACKS = (30, 90, 365)
VOL_WINDOW = 60
VOL_TARGET = 0.30
BASE_WEIGHTS = {"BTC": 0.5, "ETH": 0.5}


def last_sunday(today: date) -> date:
    """Último domingo cuja vela diária UTC já fechou (nunca o próprio dia)."""
    return today - timedelta(days=(today.weekday() + 1) % 7 or 7)


def asset_signal(closes: dict, t: date, base_weight: float) -> dict:
    """Usa exclusivamente fechos até t, inclusive (sem lookahead)."""
    days = [t - timedelta(days=i) for i in range(max(LOOKBACKS), -1, -1)]
    missing = [d for d in days if d not in closes]
    if missing:
        raise DataError(f"faltam {len(missing)} fechos até {t} (primeiro: {missing[0]})")
    prices = [closes[d] for d in days]
    trends = {n: prices[-1] > prices[-1 - n] for n in LOOKBACKS}
    score = sum(trends.values()) / len(LOOKBACKS)
    window = prices[-VOL_WINDOW - 1:]
    vol = stdev(b / a - 1 for a, b in zip(window, window[1:])) * 365 ** 0.5
    scale = min(1.0, VOL_TARGET / vol) if vol > 0 else 1.0
    return {"close": prices[-1], "trends": {str(n): up for n, up in trends.items()},
            "score": score, "vol": vol, "weight": base_weight * score * scale}


def compute(closes_by_asset: dict, t: date) -> dict:
    assets = {a: asset_signal(closes_by_asset[a], t, w) for a, w in BASE_WEIGHTS.items()}
    return {"date": t.isoformat(), "assets": assets,
            "cash_weight": 1 - sum(s["weight"] for s in assets.values())}
