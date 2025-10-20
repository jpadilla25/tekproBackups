# core/scheduler.py
from __future__ import annotations
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from dataclasses import dataclass
from typing import Callable

# Usamos tz de Puerto Rico
try:
    import pytz
    TZ = pytz.timezone("America/Puerto_Rico")
except Exception:
    TZ = None  # fallback a tz local

@dataclass
class ScheduleConfig:
    enabled: bool
    freq: str           # "hourly" | "daily" | "weekly" | "monthly"
    hour12: int         # 1..12
    minute: int         # 0..59
    ampm: str           # "AM" | "PM"
    weekday: str | None # mon..sun (si weekly)
    monthday: int | None # 1..31 (si monthly)
    every_n_minutes: int | None = None  # si hourly por intervalo, e.g. 10 → cada 10 minutos

class BackupScheduler:
    def __init__(self, job_func: Callable[[], None]):
        self.job_func = job_func
        self.scheduler = BackgroundScheduler(timezone=TZ)
        self.job_id = "backup_job"
        self.started = False

    @staticmethod
    def _to_24h(hour12: int, ampm: str) -> int:
        h = int(hour12) % 12
        if (ampm or "AM").upper() == "PM":
            h += 12
        return h

    def _apply(self, cfg: ScheduleConfig):
        self._remove_job()
        if not cfg.enabled:
            return

        hour = self._to_24h(cfg.hour12, cfg.ampm)
        minute = int(cfg.minute)

        if cfg.freq == "hourly":
            # Ejecutar por intervalo dentro de la hora, o bien a un minuto fijo cada hora
            n = int(cfg.every_n_minutes or 0)
            if not n:
                # Fallback: si el usuario indicó "10 minutes" vía picker de minuto (UI antigua), mapearlo a intervalos comunes
                common = {5, 10, 15, 20, 30}
                if minute in common:
                    n = minute
            if n and 1 <= n <= 59:
                # Cada n minutos a partir del minuto 0 (00, n, 2n, ...)
                trig = CronTrigger(minute=f"*/{n}", second=0, timezone=TZ)
            else:
                # Al minuto fijo de cada hora (ej. :10 → 9:10, 10:10, ...)
                trig = CronTrigger(minute=minute, second=0, timezone=TZ)
        elif cfg.freq == "weekly" and cfg.weekday:
            trig = CronTrigger(day_of_week=cfg.weekday, hour=hour, minute=minute, second=0, timezone=TZ)
        elif cfg.freq == "monthly" and cfg.monthday:
            day = max(1, min(28, int(cfg.monthday)))  # por seguridad, evita meses cortos
            trig = CronTrigger(day=day, hour=hour, minute=minute, second=0, timezone=TZ)
        else:
            # daily por defecto
            trig = CronTrigger(hour=hour, minute=minute, second=0, timezone=TZ)

        self.scheduler.add_job(
            self.job_func, trig, id=self.job_id, replace_existing=True,
            coalesce=True, misfire_grace_time=3600
        )

    def start_or_update(self, cfg: ScheduleConfig):
        if not self.started:
            self.scheduler.start(paused=True)  # arrancar pausado; luego resume/pausa según enabled
            self.started = True
        self._apply(cfg)
        # resume/pausa dependiendo del enabled
        if cfg.enabled:
            self.scheduler.resume()
        else:
            self.scheduler.pause()

    def toggle_enabled(self, enabled: bool):
        try:
            if enabled:
                self.scheduler.resume()
            else:
                self.scheduler.pause()
        except Exception:
            pass

    def _remove_job(self):
        try:
            self.scheduler.remove_job(self.job_id)
        except Exception:
            pass

    def shutdown(self):
        try:
            self.scheduler.shutdown(wait=False)
        except Exception:
            pass

    def next_run(self):
        try:
            job = self.scheduler.get_job(self.job_id)
            return job.next_run_time if job else None
        except Exception:
            return None
