"""Agendador: um ciclo simples que pergunta "há trabalho em atraso?".

Não guarda tarefas em memória, por isso um reinício do servidor não perde nem duplica execuções.
Sinal: fecho de domingo T (UTC). Execução: segunda (T+1) às EXEC_TIME, junto do fecho diário
usado no backtest. Passadas MAX_LATE_HOURS, a semana é ignorada em vez de executada tarde.
"""
import threading
from datetime import datetime, time, timedelta, timezone

from . import data_feed, strategy


class Worker:
    def __init__(self, engine, feed=data_feed, exec_time=time(23, 50), max_late_hours=24, interval=60):
        self.engine, self.feed, self.interval = engine, feed, interval
        self.exec_time, self.max_late = exec_time, timedelta(hours=max_late_hours)
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self._last_manual = None

    def due_at(self, signal_day):
        return datetime.combine(signal_day + timedelta(1), self.exec_time, timezone.utc)

    def next_run(self, now):
        sunday = strategy.last_sunday(now.date())
        if self.engine.get("last_executed") != sunday.isoformat() and now < self.due_at(sunday) + self.max_late:
            return self.due_at(sunday)
        return self.due_at(sunday + timedelta(7))

    def _refresh(self, now):
        closes = self.feed.daily_closes(now)
        self.engine.mark(closes)                                   # antes de qualquer ordem
        signal = strategy.compute(closes, strategy.last_sunday(now.date()))
        self.engine.save_signal(signal)
        return signal

    def _execute(self, signal, reason, now):
        count = self.engine.rebalance(signal, self.feed.quotes(), self.feed.minimums(), reason, now)
        if count is not None:
            self.engine.log(now, f"Rebalanceamento {reason} (sinal {signal['date']}): {count} ordens")
        return count

    def tick(self, now=None):
        now = now or datetime.now(timezone.utc)
        with self.lock:
            signal = self._refresh(now)
            day = signal["date"]
            due = self.due_at(strategy.last_sunday(now.date()))
            if now >= due and self.engine.get("last_executed") != day:
                if now < due + self.max_late:
                    self._execute(signal, "agendado", now)          # não faz nada se em pausa
                elif self.engine.get("active") == "1" and self.engine.get("last_missed") != day:
                    self.engine.set("last_missed", day)
                    self.engine.log(now, f"Sinal {day} fora da janela de execução; não executado")
            self.engine.set("last_tick", now.isoformat(timespec="seconds"))

    def force(self, now=None):
        """Botão do dashboard: executa já o último sinal de domingo. Devolve a mensagem a mostrar."""
        now = now or datetime.now(timezone.utc)
        with self.lock:
            if self.engine.get("active") != "1":
                return "Em pausa: ative antes de rebalancear."
            if self._last_manual and now - self._last_manual < timedelta(seconds=60):
                return "Espere um minuto entre rebalanceamentos manuais."
            count = self._execute(self._refresh(now), "manual", now)
            self._last_manual = now
            return f"Rebalanceamento manual concluído: {count} ordens."

    def run_forever(self):
        while not self.stop.is_set():
            try:
                self.tick()
            except Exception as exc:                # o ciclo nunca morre; o erro aparece no dashboard
                try:
                    self.engine.log(datetime.now(timezone.utc), f"ERRO: {type(exc).__name__}: {exc}")
                except Exception as log_exc:
                    print("falha a registar erro:", exc, log_exc, flush=True)
            self.stop.wait(self.interval)
