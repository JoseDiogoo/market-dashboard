"""Execução no GitHub Actions: cifra, persistência e controlos. Sem rede."""
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from tests.test_bot import SUNDAY, FakeFeed, utc

try:
    from src import cloud
except ImportError:          # o workflow de dados não instala o cryptography
    cloud = None

PASSWORD = "password-de-teste-comprida"
MONDAY = SUNDAY + timedelta(1)


@unittest.skipIf(cloud is None, "cryptography não instalado")
class CloudTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.feed = FakeFeed()
        self.feed.closes = {a: {d: p for d, p in c.items()} for a, c in self.feed.closes.items()}

    def run_bot(self, action="atualizar", when=None, password=PASSWORD):
        return cloud.run(action, self.dir, password, now=when or utc(MONDAY, 1), feed=self.feed)

    def data(self):
        return json.loads(cloud.decrypt((self.dir / "data.enc").read_bytes(), PASSWORD))

    def test_nothing_readable_on_disk(self):
        self.run_bot()
        for name in ("state.enc", "data.enc"):
            blob = (self.dir / name).read_bytes()
            self.assertNotIn(b"SQLite", blob)
            self.assertNotIn(b"cash", blob)

    def test_state_persists_and_week_runs_once(self):
        self.run_bot("ativar")
        self.run_bot(when=utc(MONDAY, 23, 59))
        orders = self.data()["orders"]
        self.run_bot(when=utc(MONDAY + timedelta(1), 4))
        self.assertEqual(self.data()["orders"], orders)
        self.assertTrue(self.data()["active"])
        self.assertTrue(any("agendado" in e["message"] for e in self.data()["events"]))

    def test_delayed_run_inside_window_still_executes(self):
        self.run_bot("ativar")
        self.run_bot(when=utc(MONDAY + timedelta(1), 19))
        self.assertTrue(any("agendado" in e["message"] for e in self.data()["events"]))

    def test_wrong_password_changes_nothing(self):
        self.run_bot()
        before = [(self.dir / n).read_bytes() for n in ("state.enc", "data.enc")]
        with self.assertRaises(ValueError):
            self.run_bot("ativar", password="outra-password-errada")
        self.assertEqual(before, [(self.dir / n).read_bytes() for n in ("state.enc", "data.enc")])

    def test_spaces_and_newlines_around_password_are_ignored(self):
        self.run_bot(password=f"  {PASSWORD}
")
        self.assertIn("active", self.data())

    def test_lost_state_is_not_replaced_by_empty_portfolio(self):
        self.run_bot()
        (self.dir / "state.enc").unlink()
        with self.assertRaises(ValueError):
            self.run_bot()

    def test_no_commit_without_news(self):
        self.assertTrue(self.run_bot(when=utc(MONDAY, 1)))
        self.assertFalse(self.run_bot(when=utc(MONDAY, 2)))
        self.assertTrue(self.run_bot(when=utc(MONDAY, 22)))      # sinal de vida

    def test_force_and_input_validation(self):
        with self.assertRaises(ValueError):
            self.run_bot("forcar")                                # em pausa
        with self.assertRaises(ValueError):
            self.run_bot("apagar")
        with self.assertRaises(ValueError):
            self.run_bot(password="curta")
        self.run_bot("ativar")
        self.assertTrue(self.run_bot("forcar", when=utc(MONDAY, 2)))


if __name__ == "__main__":
    unittest.main()
