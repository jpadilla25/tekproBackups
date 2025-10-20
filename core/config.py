# core/config.py
from __future__ import annotations
from dataclasses import dataclass, asdict, field
from pathlib import Path
import json, os

def appdata_dir() -> Path:
    base = os.getenv("APPDATA") or str(Path.home() / ".tekpro_backup")
    p = Path(base) / "TekproBackup"
    p.mkdir(parents=True, exist_ok=True)
    # Ensure backups directory exists
    (p / "backups").mkdir(exist_ok=True)
    return p

def config_path() -> Path:
    return appdata_dir() / "config.json"

@dataclass
class AppConfig:
    # Preferencias existentes
    last_source: str | None = None
    # Nuevo: lista de fuentes para selección múltiple (retrocompatible con last_source)
    last_sources: list[str] = field(default_factory=list)
    use_local: bool = True
    local_dest: str | None = None
    use_server: bool = False

    # Modo laboratorio
    is_lab: bool = False
    lab_dir: str | None = None
    lab_license: str | None = None

    # Programación (scheduler)
    schedule_enabled: bool = False
    schedule_freq: str = "daily"         # "hourly" | "daily" | "weekly" | "monthly"
    schedule_hour12: int = 9             # 1..12
    schedule_minute: int = 0             # 0..59
    schedule_ampm: str = "AM"            # "AM" | "PM"
    schedule_weekday: str | None = "mon" # mon,tue,wed,thu,fri,sat,sun (APScheduler)
    schedule_monthday: int | None = 1    # 1..31 (se ajustará a 28 para seguridad)
    # Si freq == hourly y queremos intervalos: cada N minutos (1..59). None = minuto fijo de cada hora
    schedule_every_n_minutes: int | None = None

    # Programación LOCAL-ONLY (solo si Save local copy está activo)
    local_schedule_enabled: bool = False
    local_schedule_freq: str = "daily"         # "hourly" | "daily" | "weekly"
    local_schedule_hour12: int = 9              # 1..12
    local_schedule_minute: int = 0              # 0..59
    local_schedule_ampm: str = "AM"            # "AM" | "PM"
    local_schedule_weekday: str | None = "mon" # mon..sun
    local_schedule_every_n_minutes: int | None = None

    # Persistencia de próxima ejecución (para recuperar corridas perdidas)
    next_run_at: str | None = None
    # Próxima ejecución del scheduler local-only
    local_next_run_at: str | None = None

    # Retention: keep last N local backups (0..20). 0 = keep all (never delete)
    keep_local_backups_count: int = 3

    # Comportamiento bandeja
    minimize_to_tray: bool = True

    # Setup inicial completado
    setup_done: bool = False

    # Preferencias de filtros (lab)
    backup_all: bool = True
    last_excluded_subdirs: list[str] = field(default_factory=list)
    # Si se marca, en modo Lab la copia local se hace del folder completo
    local_full_when_lab: bool = False
    # General mode: exclusiones por carpeta origen
    # clave: ruta absoluta del origen
    # valor: lista de subcarpetas (nivel raíz o relativas) a excluir
    general_exclusions: dict[str, list[str]] = field(default_factory=dict)
    
    # --- MariaDB (modo laboratorio) --- 
    mariadb_enabled: bool = False
    mariadb_bin: str | None = None   # ej. C:\Program Files\MariaDB 11.6\bin

    # ==============================
    #        NUEVOS CAMPOS
    # ==============================

    # API / servidor destino
    server_url: str = "http://18.207.35.178:3012"     # Base URL fija (no modificable desde UI)
    server_timeout: int = 120                      # Timeout por defecto en segundos
    api_token: str | None = None                  # Token Bearer opcional
    server_headers: dict | None = None            # Se llena a partir del token en SettingsPanel

    # Credenciales DB (para mysqldump)
    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_user: str = "root"
    db_password: str = ""
    db_name: str = "tekpro"

    # --- App versioning and updater state ---
    # Current version displayed in the UI (semantic version without leading 'v')
    current_version: str = "1.0.0"
    # If set by the updater before restart, on next launch we promote it to current_version
    updated_to: str | None = None
    # Pending update info (populated by background check or remote command)
    pending_update_version: str | None = None
    pending_update_url: str | None = None
    pending_update_sha256: str | None = None

    @staticmethod
    def load() -> "AppConfig":
        cfg_file = config_path()
        if cfg_file.exists():
            try:
                data = json.loads(cfg_file.read_text(encoding="utf-8"))
                # Ignorar claves desconocidas para compatibilidad futura
                allowed = {k: v for k, v in data.items() if k in AppConfig.__dataclass_fields__}
                pass
                return AppConfig(**allowed)
            except Exception:
                pass
        return AppConfig()

    def save(self) -> None:
        cfg_file = config_path()
        payload = asdict(self)
        cfg_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        pass
