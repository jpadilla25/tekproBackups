# main.py
import os
import sys
from pathlib import Path

# Opcional: evitar warnings SSL si usas requests con verify=False
try:
    import urllib3
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
except Exception:
    pass

# Opcional: mejorar nitidez en pantallas HiDPI (Windows)
try:
    if sys.platform.startswith("win"):
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # o 2 si lo prefieres
except Exception:
    pass

def _fix_workdir():
    """
    Coloca el CWD en la carpeta de la app (o del exe si está 'frozen'),
    así rutas relativas como 'tmp' y 'assets' funcionan igual en dev/build.
    """
    if getattr(sys, "frozen", False):  # PyInstaller
        base = Path(sys.executable).parent
    else:
        base = Path(__file__).resolve().parent
    os.chdir(base)

def main():
    _fix_workdir()
    # Importar después de fijar el CWD
    from ui.main_window import BackupApp
    app = BackupApp()
    app.mainloop()

if __name__ == "__main__":
    # Por si algún día usas multiprocessing en build
    try:
        import multiprocessing
        multiprocessing.freeze_support()
    except Exception:
        pass
    main()
