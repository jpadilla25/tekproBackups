# runner.py
from __future__ import annotations
from pathlib import Path
from datetime import datetime
import shutil, sys, traceback

from core.config import AppConfig
from core.backup import zip_folder

def main():
    cfg = AppConfig.load()

    src = Path(cfg.last_source or "")
    if not src.exists():
        print("[TekproBackup] ERROR: No hay carpeta origen configurada o no existe.")
        sys.exit(2)

    want_local = bool(cfg.use_local)
    want_server = bool(cfg.use_server)  # pendiente implementar
    if not want_local and not want_server:
        print("[TekproBackup] Nada que hacer: no hay destinos habilitados.")
        sys.exit(3)

    # Directorio temporal en AppData para el archivo intermedio
    appdata_dir = Path(os.getenv('APPDATA')) / "TekproBackup"
    tmp_dir = appdata_dir / "tmp"
    tmp_dir.mkdir(exist_ok=True, parents=True)
    print(f"Directorio temporal: {tmp_dir}")
    zip_name = f"backup_{src.name}_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.zip"
    tmp_zip = tmp_dir / zip_name

    def progress_cb(pct: int):  # logs mínimos
        if pct % 10 == 0:
            print(f"[TekproBackup] Progreso: {pct}%")

    def status_cb(msg: str):
        print(f"[TekproBackup] {msg}")

    # 1) Comprimir
    zip_folder(src, tmp_zip, progress_cb=progress_cb, status_cb=status_cb)

    # 2) Copia local (si aplica)
    if want_local:
        from core.config import appdata_dir
        local_dir = Path(cfg.local_dest or (appdata_dir() / "backups"))
        local_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(tmp_zip, local_dir / zip_name)
        print(f"[TekproBackup] Copia local creada en {local_dir / zip_name}")
        print(f"[TekproBackup] Ruta completa: {local_dir.absolute() / zip_name}")

    # 3) Subir a servidor (pendiente)
    # if want_server: ...

    # 4) Limpieza staging si no se sube
    if not want_server:
        try:
            tmp_zip.unlink(missing_ok=True)
        except Exception:
            pass

    print("[TekproBackup] OK")
    sys.exit(0)

if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
