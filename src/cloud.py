"""Execução sem servidor (GitHub Actions): decifra o estado, corre um ciclo, volta a cifrar.

python -m src.cloud [atualizar|ativar|pausar|forcar]
Variáveis: BOT_PASSWORD (>= 16 caracteres), BOT_DIR (bot), INITIAL_CAPITAL (10000).

O repositório e os registos do Actions são públicos: nada da carteira é impresso.
Ficheiros: state.enc (base SQLite) e data.enc (o que a página mostra), ambos
b"PB1" + salt(16) + iv(12) + AES-256-GCM(zlib(dados)), chave PBKDF2-SHA256.
"""
import hashlib
import json
import os
import sys
import tempfile
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import data_feed, metrics
from .paper_engine import Engine
from .scheduler import Worker

MAGIC, ITERATIONS = b"PB1", 600_000
ACTIONS = ("atualizar", "ativar", "pausar", "forcar")
HEARTBEAT = timedelta(hours=20)


def _key(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)


def encrypt(data: bytes, password: str) -> bytes:
    salt, iv = os.urandom(16), os.urandom(12)
    return MAGIC + salt + iv + AESGCM(_key(password, salt)).encrypt(iv, zlib.compress(data, 9), MAGIC)


def decrypt(blob: bytes, password: str) -> bytes:
    if blob[:3] != MAGIC:
        raise ValueError("formato desconhecido")
    salt, iv, body = blob[3:19], blob[19:31], blob[31:]
    try:
        return zlib.decompress(AESGCM(_key(password, salt)).decrypt(iv, body, MAGIC))
    except InvalidTag:
        # nunca continuar: criar uma carteira nova apagaria o histórico
        raise ValueError("password errada ou ficheiro corrompido; nada foi alterado") from None


def export(engine, worker, now) -> dict:
    cash, held = engine.portfolio()
    equity = engine.rows("equity", "day")
    orders = engine.rows("orders", "id DESC")
    initial = float(engine.get("initial_capital"))
    at_close = equity[-1]["total"] if equity else initial
    stats = metrics.summary(initial, at_close, equity, orders)
    return {"generated_at": now.isoformat(timespec="seconds"), "active": engine.get("active") == "1",
            "initial": initial, "cash": cash, "held": held, "fee": engine.fee,
            "equity": [{"day": r["day"], "total": r["total"]} for r in equity],
            "orders": orders[:30], "signal": engine.latest_signal(), "events": engine.rows("events", "id DESC", 10),
            "next_run": worker.next_run(now).isoformat(timespec="minutes"),
            "fees": stats["fees"], "slippage": stats["slippage"], "tax": stats["tax"],
            "sharpe": stats["sharpe"], "vol": stats["vol"]}


def run(action: str, directory: Path, password: str, now=None, feed=data_feed, capital=10000.0) -> bool:
    """Devolve True se os ficheiros mudaram. Se algo falhar, ficam como estavam."""
    if action not in ACTIONS:
        raise ValueError(f"ação desconhecida; use uma de {ACTIONS}")
    password = (password or "").strip()   # um Enter ou espaço colado no secret não conta; a página faz o mesmo
    if len(password) < 16:
        raise ValueError("BOT_PASSWORD tem de ter pelo menos 16 caracteres")
    now = now or datetime.now(timezone.utc)
    directory.mkdir(parents=True, exist_ok=True)
    state_file, data_file = directory / "state.enc", directory / "data.enc"
    previous = json.loads(decrypt(data_file.read_bytes(), password)) if data_file.exists() else None
    with tempfile.TemporaryDirectory() as tmp:
        database = Path(tmp) / "paper.db"
        if state_file.exists():
            database.write_bytes(decrypt(state_file.read_bytes(), password))
        elif previous is not None:
            raise ValueError("state.enc desapareceu mas data.enc existe; reponha-o pelo histórico do git")
        engine = Engine(database, capital=capital, today=now.date())
        worker = Worker(engine, feed=feed)
        if action in ("ativar", "pausar"):
            engine.set("active", 1 if action == "ativar" else 0)
            engine.log(now, "Paper trading ATIVADO" if action == "ativar" else "Paper trading em PAUSA")
        if action == "forcar":
            if engine.get("active") != "1":
                raise ValueError("em pausa: ative antes de forçar o rebalanceamento")
            worker.force(now)
        else:
            worker.tick(now)
        current = export(engine, worker, now)
        if previous is not None and action == "atualizar":
            same = {k: v for k, v in current.items() if k != "generated_at"} == \
                   {k: v for k, v in previous.items() if k != "generated_at"}
            if same and now - datetime.fromisoformat(previous["generated_at"]) < HEARTBEAT:
                return False                                       # evita commits sem novidade
        new_state = encrypt(database.read_bytes(), password)
    new_data = encrypt(json.dumps(current).encode(), password)
    state_file.write_bytes(new_state)
    data_file.write_bytes(new_data)
    return True


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "atualizar"
    changed = run(action, Path(os.environ.get("BOT_DIR", "bot")), os.environ.get("BOT_PASSWORD", ""),
                  capital=float(os.environ.get("INITIAL_CAPITAL") or 10000))
    print(f"{action}: concluído ({'estado atualizado' if changed else 'sem alterações'})")


if __name__ == "__main__":
    main()
