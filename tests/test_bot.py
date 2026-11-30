"""Testes do paper trading, sem rede. python -m unittest tests.test_bot"""
import random
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from src import metrics, strategy
from src.data_feed import DataError, parse_ohlc
from src.paper_engine import Engine
from src.scheduler import Worker

try:
    from web.app import create_app
except ImportError:          # o workflow de dados não instala o Flask
    create_app = None

SUNDAY = date(2026, 11, 29)
MINIMUMS = {"BTC": (0.00006, 0.45, 8), "ETH": (0.002, 0.45, 8)}


def utc(day, hour=0, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc)


def series(end=SUNDAY + timedelta(3), days=500, drift=0.002, noise=0.02, seed=1):
    rng, price, out = random.Random(seed), 100.0, {}
    for i in range(days, -1, -1):
        price *= 1 + drift + rng.gauss(0, noise)
        out[end - timedelta(i)] = price
    return out


class FakeFeed:
    def __init__(self):
        self.closes = {"BTC": series(seed=1), "ETH": series(seed=2)}
        self.prices = {"BTC": 50000.0, "ETH": 1500.0}

    def daily_closes(self, now):
        return {a: {d: p for d, p in c.items() if d < now.date()} for a, c in self.closes.items()}

    def quotes(self):
        return {a: (p * 0.9999, p * 1.0001) for a, p in self.prices.items()}

    def minimums(self):
        return MINIMUMS


def signal(btc, eth, day=SUNDAY):
    return {"date": day.isoformat(), "assets": {"BTC": {"weight": btc}, "ETH": {"weight": eth}}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.feed = FakeFeed()
        self.engine = Engine(Path(self.tmp.name) / "t.db", capital=10000, today=SUNDAY)
        self.worker = Worker(self.engine, feed=self.feed)

    def trade(self, sig, when=None, reason="manual"):
        return self.engine.rebalance(sig, self.feed.quotes(), MINIMUMS, reason, when or utc(SUNDAY))


class StrategyTests(unittest.TestCase):
    def test_last_sunday_never_uses_open_candle(self):
        self.assertEqual(strategy.last_sunday(SUNDAY), SUNDAY - timedelta(7))
        for offset in range(1, 8):
            self.assertEqual(strategy.last_sunday(SUNDAY + timedelta(offset)), SUNDAY)

    def test_future_prices_do_not_change_signal(self):
        closes = series()
        before = strategy.asset_signal(closes, SUNDAY, 0.5)
        for d in closes:
            if d > SUNDAY:
                closes[d] *= 10
        self.assertEqual(before, strategy.asset_signal(closes, SUNDAY, 0.5))

    def test_open_candle_is_dropped(self):
        ts = int(utc(SUNDAY).timestamp())
        rows = [[ts - 86400, 0, 0, 0, "1"], [ts, 0, 0, 0, "2"]]
        self.assertEqual(list(parse_ohlc(rows, SUNDAY)), [SUNDAY - timedelta(1)])

    def test_gap_in_data_is_rejected(self):
        closes = series()
        del closes[SUNDAY - timedelta(100)]
        with self.assertRaises(DataError):
            strategy.asset_signal(closes, SUNDAY, 0.5)

    def test_matches_backtest_formula(self):
        try:
            import pandas as pd
        except ImportError:
            self.skipTest("pandas não instalado")
        closes = series(noise=0.04, drift=0.0005, seed=7)
        px = pd.Series(closes).sort_index()
        ens = sum((px > px.shift(n)).astype(float) for n in (30, 90, 365)) / 3
        vol = px.pct_change().rolling(60).std() * 365 ** 0.5
        expected = 0.5 * ens * (0.30 / vol).clip(upper=1)
        for k in range(0, 15):
            day = SUNDAY - timedelta(7 * k)
            self.assertAlmostEqual(strategy.asset_signal(closes, day, 0.5)["weight"], expected[day], places=12)


class EngineTests(Base):
    def setUp(self):
        super().setUp()
        self.engine.set("active", 1)

    def test_costs_and_accounting(self):
        self.assertEqual(self.trade(signal(0.5, 0.5)), 2)
        cash, held = self.engine.portfolio()
        orders = self.engine.rows("orders", "id")
        self.assertGreaterEqual(cash, 0)
        self.assertLess(cash, 1)                       # 100% investido, comissões cabem no capital
        spent = sum(o["notional"] + o["fee"] for o in orders)
        self.assertAlmostEqual(cash + spent, 10000, places=6)
        for o in orders:
            self.assertAlmostEqual(o["fee"], o["notional"] * 0.008)
            self.assertGreater(o["price"], o["mid"] * 1.001)

    def test_paused_does_nothing(self):
        self.engine.set("active", 0)
        self.assertIsNone(self.trade(signal(0.5, 0.5)))
        self.assertEqual(self.engine.portfolio()[0], 10000)

    def test_scheduled_signal_runs_once(self):
        self.assertEqual(self.trade(signal(0.2, 0.2), reason="agendado"), 2)
        self.assertIsNone(self.trade(signal(0.2, 0.2), reason="agendado"))

    def test_fifo_and_holding_period(self):
        self.trade(signal(0.2, 0), utc(SUNDAY - timedelta(400)))
        self.trade(signal(0.4, 0), utc(SUNDAY - timedelta(10)))
        self.feed.prices["BTC"] = 100000.0
        self.trade(signal(0, 0))
        sale = self.engine.rows("orders", "id DESC", 1)[0]
        self.assertGreater(sale["gain_exempt"], 0)
        self.assertGreater(sale["gain_taxable"], 0)
        self.assertEqual(self.engine.portfolio()[1]["BTC"], 0)
        total_gain = sale["gain_exempt"] + sale["gain_taxable"]
        self.assertAlmostEqual(self.engine.portfolio()[0] - 10000, total_gain, places=4)

    def test_failure_rolls_back_everything(self):
        broken = {"BTC": MINIMUMS["BTC"]}              # falta ETH a meio da execução
        self.trade(signal(0.5, 0))
        before = self.engine.portfolio()
        with self.assertRaises(KeyError):
            self.engine.rebalance(signal(0, 0.5), self.feed.quotes(), broken, "manual", utc(SUNDAY))
        self.assertEqual(self.engine.portfolio(), before)


class SchedulerTests(Base):
    def orders(self):
        return len(self.engine.rows("orders", "id"))

    def test_executes_monday_night_only_once(self):
        self.engine.set("active", 1)
        monday = SUNDAY + timedelta(1)
        self.worker.tick(utc(monday, 23, 49))
        self.assertEqual(self.engine.get("last_executed"), None)
        self.worker.tick(utc(monday, 23, 50))
        self.assertEqual(self.engine.get("last_executed"), SUNDAY.isoformat())
        count = self.orders()
        Worker(self.engine, feed=self.feed).tick(utc(monday, 23, 55))      # depois de reiniciar
        self.assertEqual(self.orders(), count)

    def test_late_activation_waits_for_next_week(self):
        self.engine.set("active", 1)
        self.worker.tick(utc(SUNDAY + timedelta(3), 12))
        self.assertEqual(self.orders(), 0)
        self.assertTrue(any("fora da janela" in e["message"] for e in self.engine.rows("events", "id")))
        self.assertEqual(self.worker.next_run(utc(SUNDAY + timedelta(3), 12)), utc(SUNDAY + timedelta(8), 23, 50))

    def test_force_requires_active_and_has_cooldown(self):
        now = utc(SUNDAY + timedelta(3), 12)
        self.assertIn("pausa", self.worker.force(now))
        self.engine.set("active", 1)
        self.assertIn("concluído", self.worker.force(now))
        self.assertIn("minuto", self.worker.force(now + timedelta(seconds=5)))

    def test_equity_backfills_after_downtime(self):
        self.worker.tick(utc(SUNDAY + timedelta(1)))
        self.worker.tick(utc(SUNDAY + timedelta(4)))
        days = [r["day"] for r in self.engine.rows("equity", "day")]
        self.assertEqual(days, [(SUNDAY + timedelta(i)).isoformat() for i in range(4)])

    def test_charts_span_full_width(self):
        points = metrics.svg_points([0.0, -0.1, 0.0], top=0.0).split()
        self.assertEqual(points[-1].split(",")[0], "600.0")
        self.assertEqual(points[0], points[-1].replace("600.0", "0.0"))

    def test_metrics_drawdown(self):
        rows = [{"total": v} for v in (110.0, 88.0, 99.0)]
        stats = metrics.summary(100.0, 99.0, rows, [])
        self.assertAlmostEqual(stats["max_drawdown"], -0.2)
        self.assertIsNone(stats["sharpe"])


@unittest.skipIf(create_app is None, "Flask não instalado")
class WebTests(Base):
    PASSWORD = "uma-password-de-teste"

    def setUp(self):
        super().setUp()
        self.worker.tick(utc(SUNDAY + timedelta(1)))
        self.app = create_app(self.engine, self.worker, self.PASSWORD, "k" * 32, secure_cookie=False)
        self.client = self.app.test_client()

    def token(self):
        with self.client.session_transaction() as s:
            return s["csrf"]

    def login(self, password=PASSWORD):
        self.client.get("/login")
        return self.client.post("/login", data={"password": password, "csrf": self.token()})

    def test_requires_login(self):
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertEqual(self.client.post("/active", data={"value": "1"}).status_code, 400)
        self.assertEqual(self.engine.get("active"), "0")

    def test_wrong_password_locks_out(self):
        for _ in range(5):
            self.assertEqual(self.login("errada").status_code, 401)
        self.assertEqual(self.login().status_code, 429)

    def test_dashboard_and_controls(self):
        self.assertEqual(self.login().status_code, 302)
        self.client.get("/")
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("EM PAUSA", page.get_data(as_text=True))
        self.assertEqual(self.client.post("/active", data={"value": "1"}).status_code, 400)   # sem CSRF
        self.client.post("/active", data={"value": "1", "csrf": self.token()})
        self.assertEqual(self.engine.get("active"), "1")
        page = self.client.post("/force", data={"confirm": "1", "csrf": self.token()}, follow_redirects=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn("manual", page.get_data(as_text=True))

    def test_logout_ends_session(self):
        self.login()
        self.assertEqual(self.client.get("/").status_code, 200)
        self.client.post("/logout", data={"csrf": self.token()})
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_short_password_refused(self):
        with self.assertRaises(ValueError):
            create_app(self.engine, self.worker, "curta", "k" * 32)


if __name__ == "__main__":
    unittest.main()
