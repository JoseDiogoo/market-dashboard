"""Dashboard (Flask + waitress). Um único processo: web + agendador.

Arranque: python -m web.app   (variáveis em .env.example)
"""
import hmac
import os
import secrets
import threading
import time as clock
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

from src import metrics
from src.paper_engine import Engine
from src.scheduler import Worker

MAX_FAILURES, LOCK_SECONDS = 5, 900


def create_app(engine, worker, password, secret_key, secure_cookie=True, trust_proxy=False):
    if len(password or "") < 12:
        raise ValueError("DASHBOARD_PASSWORD tem de ter pelo menos 12 caracteres")
    app = Flask(__name__)
    app.config.update(SECRET_KEY=secret_key, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
                      SESSION_COOKIE_SECURE=secure_cookie, PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
                      MAX_CONTENT_LENGTH=16 * 1024)
    if trust_proxy:                      # só atrás do Caddy; senão o IP podia ser forjado
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    failures = {}                        # ip -> (tentativas falhadas, instante da última)
    cache = {"at": 0.0, "quotes": None}

    def csrf_token():
        return session.setdefault("csrf", secrets.token_urlsafe(32))

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def guard():
        if request.endpoint in ("health", "static"):
            return None
        if request.method == "POST" and not hmac.compare_digest(
                request.form.get("csrf", "").encode(), session.get("csrf", "").encode() or b"\0"):
            abort(400, "Sessão expirada. Volte atrás e recarregue a página.")
        if request.endpoint != "login" and not session.get("user"):
            return redirect(url_for("login"))
        return None

    @app.after_request
    def headers(response):
        response.headers.update({
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                                       "frame-ancestors 'none'; base-uri 'none'",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "Cache-Control": "no-store"})
        return response

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            ip, now = request.remote_addr or "?", clock.monotonic()
            count, last = failures.get(ip, (0, 0.0))
            if now - last > LOCK_SECONDS:
                count = 0
            if count >= MAX_FAILURES:
                return render_template("login.html", error="Demasiadas tentativas. Espere 15 minutos."), 429
            if hmac.compare_digest(request.form.get("password", "").encode(), password.encode()):
                failures.pop(ip, None)
                session.clear()
                session.permanent = True
                session["user"] = True
                return redirect(url_for("index"))
            if len(failures) > 1000:
                failures.clear()
            failures[ip] = (count + 1, now)
            return render_template("login.html", error="Password errada."), 401
        return render_template("login.html", error=None)

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    def live_quotes():
        if clock.monotonic() - cache["at"] > 60:
            try:
                cache["quotes"] = worker.feed.quotes()
            except Exception:
                cache["quotes"] = None
            cache["at"] = clock.monotonic()
        return cache["quotes"]

    @app.get("/")
    def index():
        now = datetime.now(timezone.utc)
        cash, held = engine.portfolio()
        equity_rows = engine.rows("equity", "day")
        quotes = live_quotes()
        if quotes:
            values = {a: held[a] * sum(quotes[a]) / 2 for a in held}
            source = "preço atual"
        elif equity_rows:
            values = {"BTC": equity_rows[-1]["btc"], "ETH": equity_rows[-1]["eth"]}
            source = f"fecho de {equity_rows[-1]['day']} (Kraken indisponível)"
        else:
            values, source = {a: 0.0 for a in held}, "sem preço"
        total = cash + sum(values.values())
        orders = engine.rows("orders", "id DESC")
        stats = metrics.summary(float(engine.get("initial_capital")), total, equity_rows, orders)
        last_tick = engine.get("last_tick")
        stale = not last_tick or now - datetime.fromisoformat(last_tick) > timedelta(minutes=15)
        return render_template(
            "dashboard.html", active=engine.get("active") == "1", cash=cash, held=held, values=values,
            total=total, source=source, stats=stats, signal=engine.latest_signal(), orders=orders[:30],
            events=engine.rows("events", "id DESC", 10), next_run=worker.next_run(now), now=now,
            last_tick=last_tick, stale=stale, fee=engine.fee, slippage=engine.slippage,
            equity_points=metrics.svg_points(stats["series"]),
            drawdown_points=metrics.svg_points(stats["drawdowns"], top=0.0))

    @app.post("/active")
    def set_active():
        value = request.form.get("value")
        if value not in ("0", "1"):
            abort(400)
        engine.set("active", value)
        engine.log(datetime.now(timezone.utc), "Paper trading ATIVADO" if value == "1" else "Paper trading em PAUSA")
        return redirect(url_for("index"))

    @app.post("/force")
    def force():
        if request.form.get("confirm") != "1":
            flash("Marque a caixa de confirmação.")
        else:
            try:
                flash(worker.force())
            except Exception as exc:
                engine.log(datetime.now(timezone.utc), f"ERRO manual: {type(exc).__name__}: {exc}")
                flash("Falhou; nada foi alterado a meio. Ver eventos.")
        return redirect(url_for("index"))

    @app.get("/health")
    def health():
        last = engine.get("last_tick")
        ok = bool(last) and datetime.now(timezone.utc) - datetime.fromisoformat(last) < timedelta(minutes=15)
        return ({"ok": ok}, 200 if ok else 503)

    return app


def _secret_key(data_dir: Path):
    path = data_dir / "secret_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
        path.chmod(0o600)
    return path.read_text().strip()


def main():
    env = os.environ.get
    data_dir = Path(env("DATA_DIR", "data_bot"))
    data_dir.mkdir(parents=True, exist_ok=True)
    engine = Engine(data_dir / "paper.db", capital=float(env("INITIAL_CAPITAL", "10000")),
                    fee=float(env("FEE_RATE", "0.008")), slippage=float(env("SLIPPAGE", "0.001")))
    hour, minute = map(int, env("EXEC_TIME_UTC", "23:50").split(":"))
    worker = Worker(engine, exec_time=time(hour, minute), max_late_hours=int(env("MAX_LATE_HOURS", "24")))
    app = create_app(engine, worker, env("DASHBOARD_PASSWORD"), env("SECRET_KEY") or _secret_key(data_dir),
                     secure_cookie=env("COOKIE_SECURE", "1") == "1", trust_proxy=env("TRUST_PROXY", "0") == "1")
    threading.Thread(target=worker.run_forever, daemon=True).start()
    from waitress import serve
    serve(app, host=env("HOST", "127.0.0.1"), port=int(env("PORT", "8000")), threads=4)


if __name__ == "__main__":
    main()
