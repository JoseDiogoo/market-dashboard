"""API REST pública da Kraken (sem chaves)."""
import json
import time
import urllib.request
from datetime import date, datetime, timezone

PAIRS = {"BTC": "XXBTZEUR", "ETH": "XETHZEUR"}
BASE = "https://api.kraken.com/0/public/"


class DataError(RuntimeError):
    pass


def _get(path, retries=3):
    for attempt in range(retries):
        try:
            request = urllib.request.Request(BASE + path, headers={"User-Agent": "paper-bot"})
            with urllib.request.urlopen(request, timeout=20) as response:
                payload = json.load(response)
            if payload.get("error"):
                raise DataError(f"Kraken: {payload['error']}")
            return payload["result"]
        except (OSError, ValueError, KeyError, DataError) as exc:
            if attempt == retries - 1:
                raise DataError(f"{path}: {exc}") from exc
            time.sleep(2 * (attempt + 1))


def parse_ohlc(rows, today: date):
    """{dia: fecho} só com velas completas (a de hoje, UTC, ainda está a formar-se)."""
    closes = {}
    for row in rows:
        day = datetime.fromtimestamp(int(row[0]), timezone.utc).date()
        close = float(row[4])
        if day < today and close > 0:
            closes[day] = close
    return closes


def daily_closes(now: datetime):
    """{ativo: {dia: fecho}}. A Kraken devolve ~720 dias, o suficiente para o sinal de 365."""
    return {asset: parse_ohlc(_get(f"OHLC?pair={pair}&interval=1440")[pair], now.date())
            for asset, pair in PAIRS.items()}


def quotes():
    """{ativo: (bid, ask)}"""
    result = _get("Ticker?pair=" + ",".join(PAIRS.values()))
    out = {}
    for asset, pair in PAIRS.items():
        bid, ask = float(result[pair]["b"][0]), float(result[pair]["a"][0])
        if not 0 < bid <= ask:
            raise DataError(f"cotação inválida {asset}: bid={bid} ask={ask}")
        out[asset] = (bid, ask)
    return out


def minimums():
    """{ativo: (quantidade mínima, valor mínimo em EUR, casas decimais)}"""
    result = _get("AssetPairs?pair=" + ",".join(PAIRS.values()))
    return {asset: (float(result[pair]["ordermin"]), float(result[pair].get("costmin", 0)),
                    int(result[pair]["lot_decimals"]))
            for asset, pair in PAIRS.items()}
