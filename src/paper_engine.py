"""Carteira virtual em SQLite: ordens simuladas, lotes FIFO e curva de capital."""
import json
import math
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta

from .data_feed import PAIRS

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lots(id INTEGER PRIMARY KEY, asset TEXT NOT NULL, qty REAL NOT NULL,
    cost REAL NOT NULL, opened TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, ts TEXT NOT NULL, signal_date TEXT NOT NULL,
    reason TEXT NOT NULL, asset TEXT NOT NULL, side TEXT NOT NULL, qty REAL NOT NULL, mid REAL NOT NULL,
    price REAL NOT NULL, notional REAL NOT NULL, fee REAL NOT NULL, spread_slippage REAL NOT NULL,
    gain_taxable REAL NOT NULL, gain_exempt REAL NOT NULL);
CREATE TABLE IF NOT EXISTS equity(day TEXT PRIMARY KEY, cash REAL NOT NULL, btc REAL NOT NULL,
    eth REAL NOT NULL, total REAL NOT NULL);
CREATE TABLE IF NOT EXISTS signals(day TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, ts TEXT NOT NULL, message TEXT NOT NULL);
"""


class Engine:
    def __init__(self, path, capital=10000.0, fee=0.008, slippage=0.001, today: date = None):
        self.path, self.fee, self.slippage = str(path), fee, slippage
        if capital <= 0 or fee < 0 or slippage < 0:
            raise ValueError("capital tem de ser > 0; comissão e slippage >= 0")
        with self._db() as db:
            for statement in SCHEMA.split(";"):
                db.execute(statement)
            # só na primeira criação; depois manda o que está na base de dados
            for key, value in (("cash", capital), ("initial_capital", capital), ("active", 0),
                               ("start_day", (today or datetime.utcnow().date()).isoformat())):
                db.execute("INSERT OR IGNORE INTO meta VALUES(?,?)", (key, str(value)))

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")      # um escritor de cada vez; tudo ou nada
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    # ---------- estado ----------
    def get(self, key, default=None):
        with self._db() as db:
            return self._get(db, key, default)

    @staticmethod
    def _get(db, key, default=None):
        row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set(self, key, value):
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, str(value)))

    def log(self, now: datetime, message: str):
        """Regista um evento; não repete o último (ex.: a mesma falha a cada 5 minutos)."""
        with self._db() as db:
            last = db.execute("SELECT message FROM events ORDER BY id DESC LIMIT 1").fetchone()
            if not last or last["message"] != message:
                db.execute("INSERT INTO events(ts,message) VALUES(?,?)", (now.isoformat(timespec="seconds"), message))

    @staticmethod
    def _holdings(db):
        held = dict.fromkeys(PAIRS, 0.0)
        for row in db.execute("SELECT asset, SUM(qty) q FROM lots GROUP BY asset"):
            held[row["asset"]] = row["q"]
        return held

    def portfolio(self):
        with self._db() as db:
            return float(self._get(db, "cash")), self._holdings(db)

    def rows(self, table, order, limit=-1):
        assert table in ("orders", "equity", "signals", "events")
        with self._db() as db:
            return [dict(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY {order} LIMIT ?", (limit,))]

    def save_signal(self, signal):
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO signals VALUES(?,?)", (signal["date"], json.dumps(signal)))

    def latest_signal(self):
        rows = self.rows("signals", "day DESC", 1)
        return json.loads(rows[0]["payload"]) if rows else None

    # ---------- curva de capital ----------
    def mark(self, closes: dict):
        """Preenche os dias completos em falta (também depois de uma paragem do servidor).
        Chamar sempre ANTES de executar ordens: as posições não mudaram nos dias em falta."""
        with self._db() as db:
            last = db.execute("SELECT MAX(day) d FROM equity").fetchone()["d"]
            first = date.fromisoformat(last) + timedelta(1) if last else date.fromisoformat(self._get(db, "start_day"))
            cash, held = float(self._get(db, "cash")), self._holdings(db)
            for day in sorted(set.intersection(*(set(c) for c in closes.values()))):
                if day >= first:
                    btc, eth = held["BTC"] * closes["BTC"][day], held["ETH"] * closes["ETH"][day]
                    db.execute("INSERT INTO equity VALUES(?,?,?,?,?)",
                               (day.isoformat(), cash, btc, eth, cash + btc + eth))

    # ---------- execução ----------
    def rebalance(self, signal, quotes, minimums, reason, now: datetime):
        """Leva a carteira aos pesos do sinal. Vendas primeiro. Devolve o n.º de ordens,
        ou None se não executou (em pausa, ou sinal agendado já executado)."""
        with self._db() as db:
            if self._get(db, "active") != "1":
                return None
            if reason == "agendado" and self._get(db, "last_executed") == signal["date"]:
                return None
            cash, held = float(self._get(db, "cash")), self._holdings(db)
            mid = {a: (bid + ask) / 2 for a, (bid, ask) in quotes.items()}
            equity = cash + sum(held[a] * mid[a] for a in held)
            delta = {a: signal["assets"][a]["weight"] * equity - held[a] * mid[a] for a in held}
            count = 0
            for asset in sorted(delta, key=delta.get):       # negativos (vendas) primeiro
                side = "venda" if delta[asset] < 0 else "compra"
                bid, ask = quotes[asset]
                price = bid * (1 - self.slippage) if side == "venda" else ask * (1 + self.slippage)
                min_qty, min_cost, decimals = minimums[asset]
                if side == "venda":
                    full_exit = signal["assets"][asset]["weight"] == 0
                    qty = held[asset] if full_exit else min(held[asset], -delta[asset] / mid[asset])
                else:
                    qty = min(delta[asset] / mid[asset], cash / (price * (1 + self.fee)))
                qty = math.floor(qty * 10 ** decimals + 1e-6) / 10 ** decimals
                notional = qty * price
                if qty <= 0 or qty < min_qty or notional < min_cost:
                    continue
                fee = notional * self.fee
                taxable = exempt = 0.0
                if side == "compra":
                    cash -= notional + fee
                    db.execute("INSERT INTO lots(asset,qty,cost,opened) VALUES(?,?,?,?)",
                               (asset, qty, notional + fee, now.date().isoformat()))
                else:
                    cash += notional - fee
                    taxable, exempt = self._sell_fifo(db, asset, qty, notional - fee, now.date())
                db.execute("INSERT INTO orders(ts,signal_date,reason,asset,side,qty,mid,price,notional,fee,"
                           "spread_slippage,gain_taxable,gain_exempt) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (now.isoformat(timespec="seconds"), signal["date"], reason, asset, side, qty, mid[asset],
                            price, notional, fee, qty * abs(price - mid[asset]), taxable, exempt))
                count += 1
            db.execute("INSERT OR REPLACE INTO meta VALUES('cash',?)", (str(max(cash, 0.0)),))
            db.execute("INSERT OR REPLACE INTO meta VALUES('last_executed',?)", (signal["date"],))
            return count

    @staticmethod
    def _sell_fifo(db, asset, qty, proceeds, today):
        """Consome os lotes mais antigos. Separa ganhos < 365 dias (tributáveis) dos restantes."""
        left, taxable, exempt = qty, 0.0, 0.0
        for lot in db.execute("SELECT * FROM lots WHERE asset=? ORDER BY id", (asset,)).fetchall():
            if left <= 1e-12:
                break
            used = min(left, lot["qty"])
            share = used / lot["qty"]
            gain = proceeds * used / qty - lot["cost"] * share
            if (today - date.fromisoformat(lot["opened"])).days >= 365:
                exempt += gain
            else:
                taxable += gain
            if lot["qty"] - used <= 1e-10:
                db.execute("DELETE FROM lots WHERE id=?", (lot["id"],))
            else:
                db.execute("UPDATE lots SET qty=?, cost=? WHERE id=?",
                           (lot["qty"] - used, lot["cost"] * (1 - share), lot["id"]))
            left -= used
        return taxable, exempt
