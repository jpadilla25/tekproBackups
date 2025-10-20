from __future__ import annotations
import os
import secrets
import shutil
import threading
from pathlib import Path
from datetime import datetime
import subprocess, zipfile, time
import hashlib  # para validar contraseña de unlock

import customtkinter as ctk
from tkinter import filedialog
from PIL import Image

# HTTP (polling remoto)
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import tkinter as tk
# --- Helpers de icono para Windows (big/small + taskbar) ---
# (Asegura que tanto el título como la barra de tareas usen assets/icon.ico)
import ctypes
import os
import sys
from ctypes import wintypes
from PIL import Image, ImageTk

# Función para obtener la ruta base de la aplicación
def get_app_base_path():
    """Devuelve la carpeta base donde residen los assets.

    - En ejecución empaquetada (PyInstaller): usa sys._MEIPASS si existe (one-file),
      si no, la carpeta del ejecutable.
    - En modo código fuente: usa el directorio del proyecto (padre de ui/).
    """
    if getattr(sys, 'frozen', False):
        # PyInstaller: en one-file los assets se extraen en _MEIPASS
        meipass = getattr(sys, '_MEIPASS', None)
        if meipass and os.path.isdir(meipass):
            return meipass
        # One-folder u otros: junto al ejecutable
        return os.path.dirname(sys.executable)
    # Desarrollo: carpeta del proyecto (padre de ui/)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Obtener la ruta base de la aplicación
BASE_DIR = Path(get_app_base_path())
ICON_PATH = BASE_DIR / "assets" / "icon.ico"
LOGO_PATH = BASE_DIR / "assets" / "tekprobackup.png"

def _set_win_icon(hwnd: int, ico_path: str | Path) -> None:
    try:
        # Convert to string and ensure it's a full path
        ico_path = str(Path(ico_path).absolute())
        if not os.path.exists(ico_path):
            print(f"[WARN] Icon file not found: {ico_path}")
            return
            
        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        
        # Fuerza AppUserModelID para que el taskbar tome este icono
        try:
            shell32.SetCurrentProcessExplicitAppUserModelID("tekpro.backup")
        except Exception as e:
            print(f"[WARN] Failed to set AppUserModelID: {e}")

        # Constantes de Windows
        LR_DEFAULTSIZE = 0x00000040
        LR_LOADFROMFILE = 0x00000010
        IMAGE_ICON = 1
        
        # Cargar el icono
        hicon = user32.LoadImageW(
            0,  # NULL
            ico_path,
            IMAGE_ICON,
            0,  # width (0 = default)
            0,  # height (0 = default)
            LR_LOADFROMFILE | LR_DEFAULTSIZE
        )
        
        if not hicon:
            error_code = ctypes.get_last_error()
            print(f"[ERROR] LoadImageW failed with code {error_code} for {ico_path}")
            return
            
        # Establecer el icono
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1
        
        # Establecer iconos pequeños y grandes
        user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon)
        user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon)
        
    except Exception as e:
        print(f"[ERROR] Failed to set window icon: {e}")

def _apply_win_icon_for_tk(widget, ico_path: str | Path) -> None:
    try:
        # Asegurarse de que la ruta sea absoluta
        ico_path = Path(ico_path)
        if not ico_path.is_absolute():
            ico_path = BASE_DIR / ico_path
            
        ico_path = ico_path.resolve()
        ico_str = str(ico_path)
        
        if not ico_path.exists():
            print(f"[WARN] Icon file not found for Tk: {ico_path}")
            return
            
        # Obtener el handle de la ventana
        try:
            # winfo_id() retorna el HWND en Windows; no usar tk.embed (no existe)
            hwnd = int(widget.winfo_id())
            
            if not hwnd:
                print("[WARN] Could not get window handle for Tk widget")
                return
                
            # Establecer el icono usando el método de Windows
            _set_win_icon(hwnd, ico_str)
            
            # Configurar también el icono de Tk para compatibilidad
            try:
                from PIL import Image, ImageTk
                img = Image.open(ico_str)
                photo = ImageTk.PhotoImage(img)
                widget.tk.call('wm', 'iconphoto', widget._w, photo)
                widget._icon_photo = photo  # Mantener referencia
            except Exception as img_err:
                print(f"[WARN] Could not set Tk icon: {img_err}")
                
        except Exception as hwnd_err:
            print(f"[ERROR] Failed to get window handle: {hwnd_err}")
            
    except Exception as e:
        print(f"[ERROR] Failed to apply icon to Tk widget: {e}")

# humanize opcional (fallback incluido)
try:
    import humanize
    def naturalsize(b: int) -> str:
        return humanize.naturalsize(b, binary=True)
except Exception:
    def naturalsize(b: int) -> str:
        for unit in ["B", "KiB", "MiB", "GiB", "TiB"]:
            if b < 1024.0:
                return f"{b:3.1f} {unit}"
            b /= 1024.0
        return f"{b:.1f} PiB"

from core.backup import zip_folder, count_files_and_size
from core.config import AppConfig, appdata_dir
from core.lab import DEFAULT_LAB_DIR, CTRL_FILENAME, detect_license_in_dir
from core.scheduler import BackupScheduler, ScheduleConfig
from ui.schedule_panel import SchedulePanel
from services.tray import TrayManager
from ui.theme import Theme, apply_theme
from ui.settings_panel import SettingsPanel  # panel de settings
from services.updater import (
    check_for_update as updater_check,
    download_file as updater_download,
    run_silent_installer as updater_run_installer,
)

# Usar siempre rutas absolutas basadas en BASE_DIR (funciona al iniciar con otro CWD)
# LOGO_PATH e ICON_PATH ya están definidos arriba a partir de BASE_DIR
# Evitar overrides con Path.cwd() que fallan tras reinicio/auto-start
DB_DUMP_FILENAME = "tekpro.sql"
# Directorio temporal estable en AppData (evita PermissionError en startup)
TMP_DIR = Path(appdata_dir()) / "tmp"

# Password fijo solicitado (MD5 de 'tekpro')
ZIP_PASSWORD = "cb6ddab72db091f96eb78fb4042523ec"


# ======== Diálogo de contraseña compacto y centrado ========
class PasswordDialog(ctk.CTkToplevel):
    """
    - Tamaño fijo: 340x120
    - Centrado automático sobre la ventana padre
    - Sigue al padre: se re-centra cuando el padre se mueve o cambia tamaño
    - Clampea al área de trabajo del monitor del padre
    - Icono confiable en Win10/11 (iconphoto + WM_SETICON)
    """
    WIDTH  = 340
    HEIGHT = 120

    def __init__(self, parent, title="Unlock", prompt="Password"):
        super().__init__(parent)
        self.parent = parent
        self.title(title)
        self.geometry(f"{self.WIDTH}x{self.HEIGHT}")
        self.minsize(self.WIDTH, self.HEIGHT)
        self.maxsize(self.WIDTH, self.HEIGHT)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result = None
        self._pwd_visible = False
        self._recenter_job = None

        # Icono (aplicado de forma fiable y reforzado en eventos)
        self._apply_icon_deferred()

        # ===== UI compacta =====
        root = ctk.CTkFrame(self, fg_color=Theme.CARD, corner_radius=10)
        root.pack(fill="both", expand=True, padx=10, pady=10)
        root.grid_columnconfigure(0, weight=1)

        # Encabezado
        hdr = ctk.CTkFrame(root, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=0, pady=(0, 6))
        ctk.CTkLabel(hdr, text="🔐", font=("Segoe UI", 15)).pack(side="left", padx=(0, 6))
        ctk.CTkLabel(hdr, text=title, font=("Segoe UI", 13, "bold"),
                     text_color=Theme.TEXT).pack(side="left")

        # Row: [Entry] [Show/Hide] [Enter]
        row = ctk.CTkFrame(root, fg_color=Theme.MUTED, corner_radius=10)
        row.grid(row=1, column=0, sticky="ew")
        row.grid_columnconfigure(0, weight=1)

        self.entry = ctk.CTkEntry(row, show="*", placeholder_text=prompt)
        self.entry.grid(row=0, column=0, sticky="ew", padx=(10, 6), pady=8)

        def _toggle_visibility():
            self._pwd_visible = not self._pwd_visible
            self.entry.configure(show="" if self._pwd_visible else "*")
            toggle_btn.configure(text="Hide" if self._pwd_visible else "Show")

        toggle_btn = ctk.CTkButton(
            row, text="Show", width=56, height=30, corner_radius=15,
            fg_color=Theme.SUBCARD, hover_color=Theme.ACCENT,
            text_color="black",
            command=_toggle_visibility
        )
        toggle_btn.grid(row=0, column=1, padx=(0, 6), pady=6)

        enter_btn = ctk.CTkButton(
            row, text="Enter", width=70, height=30,
            fg_color=Theme.ACCENT, hover_color=Theme.ACCENT_HOVER,
            text_color="black",
            command=self._ok
        )
        enter_btn.grid(row=0, column=2, padx=(0, 8), pady=6)

        # Atajos
        self.entry.bind("<Return>", lambda e: self._ok())
        self.entry.bind("<Escape>", lambda e: self._cancel())

        # Focus inicial
        self.after(50, self._focus_entry)

        # Centrado inicial + seguimiento del padre
        self.after(30, self._center_over_parent)  # centrado con HWND listo
        self.bind("<Visibility>", lambda e: self.after(1, self._center_over_parent), add="+")
        # Re-centrar cuando el padre se mueva o cambie tamaño
        try:
            self.parent.bind("<Configure>", self._schedule_recenter, add="+")
        except Exception:
            pass

    # --- Legacy Lab filters actions (no-op, block is hidden in new design) ---
    def _lab_select_all(self):
        try:
            # Kept for compatibility: select all current switches if panel open
            for v in getattr(self, "_general_excl_vars", {}).values():
                v.set(True)
            self._autosave_general_excl()
        except Exception:
            pass

    def _lab_clear_all(self):
        try:
            for v in getattr(self, "_general_excl_vars", {}).values():
                v.set(False)
            self._autosave_general_excl()
        except Exception:
            pass
        # Asegura que no se salga del monitor del padre si algo cambia
        self.bind("<Configure>", lambda e: self.after_idle(self._clamp_to_monitor), add="+")

    # ---- Icono: usar iconbitmap + WM_SETICON ----
    def _apply_icon_deferred(self):
        try:
            # Asegurar que la ruta sea absoluta
            ico_path = str(ICON_PATH.resolve())
            if not os.path.exists(ico_path):
                print(f"[WARN] Icon file not found: {ico_path}")
                return
                
            def _apply_once():
                try:
                    # Método 1: Usar iconbitmap (mejor compatibilidad con Windows)
                    try:
                        self.iconbitmap(ico_path)
                    except Exception as e:
                        print(f"[WARN] iconbitmap failed: {e}")
                    
                    # Método 2: Usar la API de Windows directamente
                    try:
                        hwnd = self.winfo_id()
                        if hwnd:
                            _set_win_icon(hwnd, ico_path)
                    except Exception as e:
                        print(f"[WARN] Could not set icon with Windows API: {e}")
                    
                except Exception as e:
                    print(f"[ERROR] Error applying icon: {e}")
            
            # Aplicar inmediatamente y programar una actualización
            _apply_once()
            self.after(100, _apply_once)  # Reforzar después de que la ventana esté visible
            
            # Configurar manejadores de eventos para asegurar que el icono persista
            self.bind("<Map>", lambda e: _apply_once(), add="+")
            self.bind("<Visibility>", lambda e: _apply_once(), add="+")
            
        except Exception as e:
            print(f"[ERROR] Error in _apply_icon_deferred: {e}")

        self.after(1, _apply_once)
        self.after_idle(_apply_once)
        self.bind("<Map>",       lambda e: self.after(1, _apply_once), add="+")
        self.bind("<FocusIn>",   lambda e: self.after(1, _apply_once), add="+")
        self.bind("<Visibility>",lambda e: self.after(1, _apply_once), add="+")

    # ---- UX ----
    def _focus_entry(self):
        try:
            self.entry.focus_set()
            self.entry.select_range(0, "end")
        except Exception:
            pass

    # ===== Multi-monitor (área de trabajo del monitor del padre) =====
    def _get_parent_workarea(self):
        try:
            user32 = ctypes.windll.user32
            MONITOR_DEFAULTTONEAREST = 2

            class RECT(ctypes.Structure):
                _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                            ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

            class MONITORINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD),
                            ("rcMonitor", RECT),
                            ("rcWork", RECT),
                            ("dwFlags", wintypes.DWORD)]

            hwnd = self.parent.winfo_id()
            monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if user32.GetMonitorInfoW(monitor, ctypes.byref(mi)):
                rc = mi.rcWork
                return (rc.left, rc.top, rc.right, rc.bottom)
        except Exception:
            pass
        # Fallback: pantalla del padre
        try:
            return (0, 0, self.parent.winfo_screenwidth(), self.parent.winfo_screenheight())
        except Exception:
            return (0, 0, 1920, 1080)

    def _clamp_to_monitor(self):
        """Mantiene el diálogo dentro del área de trabajo del monitor del padre."""
        try:
            self.update_idletasks()
            l, t, r, b = self._get_parent_workarea()
            w, h = self.WIDTH, self.HEIGHT  # no cambiamos dimensiones
            x, y = self.winfo_x(), self.winfo_y()
            x = max(l, min(x, r - w))
            y = max(t, min(y, b - h))
            self.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            pass

    def _schedule_recenter(self, event=None):
        """Debounce para no recalcular docenas de veces durante un drag/redimensionado del padre."""
        try:
            if self._recenter_job:
                self.after_cancel(self._recenter_job)
        except Exception:
            pass
        self._recenter_job = self.after(40, self._center_over_parent)

    def _center_over_parent(self):
        """Centra el diálogo sobre el rect actual del padre (manteniendo tamaño fijo)."""
        try:
            self.update_idletasks()
            # Posición y tamaño del padre en pantalla
            px, py = self.parent.winfo_rootx(), self.parent.winfo_rooty()
            pw, ph = self.parent.winfo_width(), self.parent.winfo_height()
            w, h = self.WIDTH, self.HEIGHT
            x = px + (pw - w) // 2
            y = py + (ph - h) // 2
            # Clamp al monitor del padre
            l, t, r, b = self._get_parent_workarea()
            x = max(l, min(x, r - w))
            y = max(t, min(y, b - h))
            self.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            pass

    # ---- Resultado ----
    def _ok(self):
        self.result = self.entry.get() or ""
        self.destroy()

    # --- Resume on start if previous run was inflight (crash/close during compression) ---
    def _recover_inflight_backup(self):
        try:
            # Resume if either config flag is set or lockfile exists
            flag = bool(getattr(self.cfg, "inflight_backup", False))
            lock_exists = False
            try:
                lock_exists = (TMP_DIR / "inflight.lock").exists()
            except Exception:
                pass
            if not (flag or lock_exists):
                return
            if self.is_running:
                return
            # Ensure there are sources available (General and Lab)
            if not self.selected_folders:
                try:
                    cfg_sources = list(getattr(self.cfg, "last_sources", []) or [])
                    self.selected_folders = [Path(p) for p in cfg_sources if p]
                except Exception:
                    pass
            # Lab mode fallback: use selected_folder or cfg.lab_dir
            if (not self.selected_folders) and getattr(self.cfg, "is_lab", False):
                try:
                    if getattr(self, "selected_folder", None) and self.selected_folder:
                        self.selected_folders = [self.selected_folder]
                    elif getattr(self.cfg, "lab_dir", None):
                        from pathlib import Path as _P
                        ld = _P(self.cfg.lab_dir)
                        if ld.exists():
                            self.selected_folders = [ld]
                except Exception:
                    pass
            # Reflect in UI if we now have sources
            try:
                self._refresh_folders_ui()
            except Exception:
                pass
            if not self.selected_folders:
                return
            # Start immediately, prefer same local_only mode
            local_only = bool(getattr(self.cfg, "inflight_local_only", False))
            try:
                self._set_status("Resuming previous backup…")
            except Exception:
                pass
            self.after(0, lambda: self.start_backup(local_only=local_only))
        except Exception:
            pass


    def _cancel(self):
        self.result = None
        self.destroy()
class BackupApp(ctk.CTk):
    """
    UI modernizada con sidebar y topbar.
    """
    def __init__(self, title: str = "Tekpro Backup", version: str = "v1.0"):
        super().__init__()
        self.title(title)
        self.geometry("1120x760")
        self.minsize(980, 640)
        # Guardar versión para updater (se sobreescribe con config.current_version si existe)
        try:
            self.app_version = str(version)
        except Exception:
            self.app_version = "v1.0"

        # Icono correcto en ventana principal (title bar + taskbar)
        try:
            if ICON_PATH.exists():
                # Asegurar que la ruta sea absoluta
                icon_path = str(ICON_PATH.resolve())
                # Aplicar icono usando ambos métodos para mejor compatibilidad
                self.iconbitmap(icon_path)  # Para la barra de título
                _apply_win_icon_for_tk(self, icon_path)  # Para la barra de tareas
                
                # Forzar actualización del icono después de que la ventana esté visible
                self.after(100, lambda: _apply_win_icon_for_tk(self, icon_path))
        except Exception as e:
            print(f"[ERROR] No se pudo establecer el ícono: {e}")

        apply_theme()

        # Config/estado
        self.cfg = AppConfig.load()
        # Promover versión actualizada si el instalador dejó 'updated_to'
        try:
            upd = (getattr(self.cfg, "updated_to", None) or None)
            if upd:
                self.cfg.current_version = str(upd).lstrip("v")
                self.cfg.updated_to = None
                self.cfg.save()
                try:
                    self._set_status(f"Updated to v{self.cfg.current_version}")
                except Exception:
                    pass
        except Exception:
            pass
        # Usar current_version para UI si está disponible
        try:
            if getattr(self.cfg, "current_version", None):
                self.app_version = f"v{self.cfg.current_version}"
        except Exception:
            pass
        # Multi-selección de carpetas (retrocompatible con last_source)
        try:
            last_sources = list(getattr(self.cfg, "last_sources", []) or [])
        except Exception:
            last_sources = []
        if not last_sources and getattr(self.cfg, "last_source", None):
            last_sources = [self.cfg.last_source]
        self.selected_folders: list[Path] = [Path(p) for p in last_sources if p]
        self._selected_idx: int = 0 if self.selected_folders else -1
        self._selected_folder_index = 0 if self.selected_folders else None
        self.is_running = False
        # Update deferral: when a backup is active, queue update and run after completion
        self._queued_update: tuple[str, str | None, str | None] | None = None
        # Cooperative cancellation flag for in-flight backups
        self._cancel_backup_event = threading.Event()

        # Variables UI
        self.use_local_var = ctk.BooleanVar(value=self.cfg.use_local)
        self.use_server_var = ctk.BooleanVar(value=self.cfg.use_server)
        self.mode_var = ctk.StringVar(value="")   # "lab" | "general"
        self.backup_all_var = ctk.BooleanVar(value=getattr(self.cfg, "backup_all", True))
        self.exclude_vars: dict[str, ctk.BooleanVar] = {}
        self.mariadb_enable_var = ctk.BooleanVar(value=getattr(self.cfg, "mariadb_enabled", False))
        # Debounce job for local destination autosave
        self._local_dest_autosave_job: str | None = None

        # Refs de widgets
        self.mariadb_path_entry = None
        self.mariadb_browse_btn = None
        self.lab_db_block = None
        self.folder_entry = None  # obsoleto (usado para compatibilidad puntual en código)
        self.path_label = None
        self.files_stat = None
        self.size_stat = None
        self.local_dest_entry = None
        self.local_dest_btn = None
        self.start_btn = None
        self.progress = None
        self.percent_label = None
        self.status_label = None
        self.license_badge = None
        self.next_run_label = None
        self.elapsed_label = None
        self.output_label = None
        self.local_copy_label = None

        # Contenedores principales
        self.root_frame = None
        self.sidebar = None
        self.topbar = None
        self.section_title = None

        # Vistas (stack)
        self.views_stack = None
        self.backup_view = None
        self.settings_view = None
        self.settings_panel = None

        # Bloques backup (dentro de backup_view)
        self.content = None
        self.startup_panel = None
        self.schedule_panel = None
        self.lab_filters_block = None
        self.exclude_list_frame = None
        self.left_scroller = None

        # Sidebar nav refs
        self._nav_rows = {}  # key -> {"row":frame, "bar":frame, "btn":button}

        # Timer
        self._task_start_ts: float | None = None
        self._timer_id: str | None = None

        # --- Lab filters state (redesign) ---
        # Flag to avoid persisting while building the UI list of subfolders
        self._loading_lab_filters: bool = False
        # Map subfolder name -> its card widget for quick style updates
        self.exclude_vars: dict[str, ctk.BooleanVar] = {}
        self.exclude_cards: dict[str, ctk.CTkFrame] = {}

        # Scheduler y tray
        self.scheduler = BackupScheduler(job_func=self._run_general_job)
        self.local_scheduler = BackupScheduler(job_func=self._run_local_only_job)
        self.tray: TrayManager | None = None

        # ---- Estado de bloqueo persistente ----
        self.is_backup_tab_locked = bool(getattr(self.cfg, "ui_locked", True))
        self.lock_btn = None

        # HTTP session sin reintentos automáticos (reintentamos nosotros)
        self.http = self._build_http_session()

        # Construcción UI y scheduler
        self._build_ui(version)
        self._apply_schedule_to_engine()

        # Embedded General exclusions panel (lazy-built)
        self._general_excl_panel = None
        self._general_excl_body = None
        self._general_excl_search_var = None
        self._general_excl_vars = {}
        self._general_excl_base = None
        self._general_excl_rows = {}

        # Wizard inicial
        if self._should_skip_wizard():
            self.hide_startup_panel()
        else:
            self.show_startup_panel()

        # Aplicar estado de bloqueo leído de la config
        self._apply_lock_state_from_var()

        # Eventos ventana
        try:
            # Al presionar X, minimizar a la bandeja en lugar de salir
            self.protocol("WM_DELETE_WINDOW", self._on_close)
        except Exception:
            pass

        # Intentar reanudar si la app se cerró en medio de una compresión
        try:
            self.after(250, self._recover_inflight_backup)
        except Exception:
            pass

        # System tray
        try:
            self.tray = TrayManager(
                icon_path=ICON_PATH if ICON_PATH.exists() else None,
                on_show=lambda: self.after(0, self._show_window),
                on_quit=lambda: self.after(0, self._quit_app),
                on_run_now=lambda: self.after(0, self.start_backup),
                on_toggle_schedule=lambda: self.after(0, self._toggle_schedule_enabled_from_tray),
                is_schedule_enabled=lambda: bool(self.cfg.schedule_enabled),
                tooltip="Tekpro Backup"
            )
            self.tray.start()
            # Start minimized to tray
            self.withdraw()
        except Exception as e:
            print("No se pudo iniciar el icono de bandeja:", e)
            # If tray fails, show the window normally
            self.deiconify()

        # Asegurar que el polling remoto arranque
        self._ensure_ctrl_polling_started()

        # Primero: recuperar corridas perdidas con base en la última 'next_run_at' persistida
        try:
            self.after(400, self._recover_missed_run)
        except Exception:
            pass
        # Luego: aplicar programación actual y refrescar próximo run
        try:
            self.after(900, self._apply_schedule_to_engine)
        except Exception:
            pass
        # Local-only: recuperar corridas perdidas y aplicar programación local
        try:
            self.after(600, self._recover_missed_local_run)
        except Exception:
            pass
        try:
            self.after(1100, self._apply_local_schedule_to_engine)
        except Exception:
            pass
        
        # --- Inicializar Presence heartbeat (mantener Online en dashboard) ---
        self._presence_interval_ms = 20_000  # 20s; puedes ajustar a 15_000, 30_000, etc.
        
        print("\n" + "="*60)
        print("🚀 INICIANDO PRESENCE HEARTBEAT SYSTEM")
        print("="*60)
        print(f"⏰ Intervalo: {self._presence_interval_ms / 1000}s")
        print(f"📡 Servidor: {self.cfg.server_url}")
        print(f"🏷️  Licencia: {getattr(self.cfg, 'lab_license', None) or 'GENERAL'}")
        print("="*60)
        
        # Debug: Verificar que el método existe
        if hasattr(self, '_presence_ping_now'):
            print("✅ Método _presence_ping_now encontrado")
        else:
            print("❌ ERROR: Método _presence_ping_now NO encontrado")
            
        print("🚀 Programando primer ping inmediato...")
        self.after(0, self._presence_ping_now)  # primer ping inmediato
        print("✅ Primer ping programado")
        
        # FORZAR CHECK DE UPDATES INMEDIATO PARA TESTING
        print("\n🔍 FORZANDO CHECK DE UPDATES PARA TESTING...")
        print("⚠️  MODO AUTO-UPDATE ACTIVADO - Updates se instalarán automáticamente")
        self.after(3000, self._check_update_background)  # Check de updates después de 3 segundos

    # --- Presence heartbeat methods ---
    def _build_presence_payload(self) -> dict:
        """Construye un payload robusto para presence ping con valores seguros."""
        try:
            # Licencia con fallback
            license_str = (getattr(self.cfg, "lab_license", None) or "GENERAL")
            safe_license = str(license_str).strip() or "GENERAL"
            
            # Estado MariaDB con fallback
            try:
                enabled = bool(self.mariadb_enable_var.get())
            except Exception:
                enabled = bool(getattr(self.cfg, "mariadb_enabled", False))
            
            # Versión de app con múltiples fallbacks
            app_version = (
                getattr(self.cfg, "current_version", None) or 
                getattr(self, "app_version", None) or 
                "1.0.0"
            )
            safe_app_version = str(app_version).strip() or "1.0.0"
            
            # Tipo de build
            import sys
            is_legacy = sys.version_info < (3, 9)
            build_type = "legacy" if is_legacy else "modern"
            
            # Versión Python
            python_version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
            
            # Próxima corrida programada (scheduled): usar scheduler si disponible, sino cfg.next_run_at
            next_run_at = None
            try:
                if hasattr(self, "scheduler") and self.scheduler:
                    nr = self.scheduler.next_run()
                    if nr:
                        try:
                            next_run_at = nr.isoformat()
                        except Exception:
                            next_run_at = str(nr)
            except Exception:
                pass
            if not next_run_at:
                try:
                    next_run_at = getattr(self.cfg, "next_run_at", None)
                except Exception:
                    next_run_at = None
            
            return {
                "license": safe_license,
                "mariadb_enabled": bool(enabled),
                "app_version": safe_app_version,
                "build_type": build_type,
                "python_version": python_version,
                "next_run_at": next_run_at,
            }
        except Exception as e:
            # Fallback extremo en caso de error
            print(f"[PRESENCE:ERROR] Error building payload: {e}")
            return {
                "license": "GENERAL",
                "mariadb_enabled": False,
                "app_version": "1.0.0",
                "build_type": "unknown",
                "python_version": "3.0.0",
            }

    # ---------- Compatibilidad: carpeta primaria ----------
    @property
    def selected_folder(self) -> Path | None:
        try:
            return self.selected_folders[0] if self.selected_folders else None
        except Exception:
            return None

    # ---------------- UI raíz ----------------
    def _build_ui(self, version: str):
        self.root_frame = ctk.CTkFrame(self, fg_color=Theme.BG, corner_radius=0)
        self.root_frame.pack(fill="both", expand=True)

        self.root_frame.grid_columnconfigure(0, weight=0)  # sidebar
        self.root_frame.grid_columnconfigure(1, weight=1)  # main
        self.root_frame.grid_rowconfigure(0, weight=0)     # topbar
        self.root_frame.grid_rowconfigure(1, weight=1)     # views

        self._build_sidebar()
        # Mostrar la versión efectiva (self.app_version) en el badge
        self._build_topbar(self.app_version)
        self._build_views_stack()
        self._switch_view("backup")

    # ---------- Sidebar ----------
    def _build_sidebar(self):
        self.sidebar = ctk.CTkFrame(
            self.root_frame, fg_color=Theme.CARD,
            corner_radius=0, border_width=0, width=220
        )
        self.sidebar.grid(row=0, column=0, rowspan=2, sticky="nsw")
        self.sidebar.grid_propagate(False)

        header = ctk.CTkFrame(self.sidebar, fg_color=Theme.SUBCARD, corner_radius=0)
        header.pack(fill="x")
        if LOGO_PATH.exists():
            try:
                img = Image.open(LOGO_PATH)
                ratio = img.width / img.height if img.height else 1
                h = 88
                w = int(h * ratio)
                img = img.resize((w, h), Image.LANCZOS)
                logo_ctk = ctk.CTkImage(light_image=img, dark_image=img, size=(w, h))
                ctk.CTkLabel(header, image=logo_ctk, text="", fg_color="transparent").pack(
                    anchor="center", pady=0
                )
                self._sidebar_logo_img = logo_ctk
            except Exception as e:
                print("No se pudo cargar el logo:", e)
        else:
            ctk.CTkLabel(header, text="TEKPRO", font=("Segoe UI", 20, "bold"),
                         text_color=Theme.TEXT).pack(anchor="w", padx=16, pady=18)

        nav_group = ctk.CTkFrame(self.sidebar, fg_color=Theme.CARD)
        nav_group.pack(fill="x", padx=10, pady=(8, 10))

        self._add_nav_item(nav_group, "backup", "🗂️  Backup")
        self._add_nav_item(nav_group, "settings", "⚙️  Settings")

        # Footer removed as requested (previously showed 'Tekpro Backup')

    def _add_nav_item(self, parent: ctk.CTkFrame, key: str, label: str):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=6)

        sel_bar = ctk.CTkFrame(row, width=4, height=40, corner_radius=2, fg_color=Theme.CARD)
        sel_bar.pack(side="left", padx=(6, 8), pady=2)
        sel_bar.pack_propagate(False)

        btn = ctk.CTkButton(
            row, text=label, height=40,
            corner_radius=10, fg_color=Theme.SUBCARD, hover_color=Theme.ACCENT,
            text_color=Theme.TEXT, border_width=1, border_color=Theme.BORDER,
            command=lambda k=key: self._switch_view(k)
        )
        btn.pack(side="left", fill="x", expand=True)

        self._nav_rows[key] = {"row": row, "bar": sel_bar, "btn": btn}

    def _mark_nav_selected(self, key: str):
        for k, d in self._nav_rows.items():
            if k == key:
                d["bar"].configure(fg_color=Theme.ACCENT)
                d["btn"].configure(fg_color=Theme.ACCENT, text_color="white", border_color=Theme.ACCENT)
            else:
                d["bar"].configure(fg_color=Theme.CARD)
                d["btn"].configure(fg_color=Theme.SUBCARD, text_color=Theme.TEXT, border_color=Theme.BORDER)

    # ---------- Topbar ----------
    def _build_topbar(self, version: str):
        self.topbar = ctk.CTkFrame(
            self.root_frame, height=70, fg_color=Theme.CARD,
            corner_radius=16, border_width=1, border_color=Theme.BORDER
        )
        self.topbar.grid(row=0, column=1, sticky="ew", padx=(14, 16), pady=(16, 8))
        self.topbar.grid_columnconfigure(0, weight=1)

        # ---- IZQUIERDA: LOGO + TÍTULO ----
        left_wrap = ctk.CTkFrame(self.topbar, fg_color="transparent")
        left_wrap.grid(row=0, column=0, sticky="w", padx=16, pady=12)

        # (Logo eliminado a solicitud del usuario)

        # Estado de conexión minimalista: • + texto
        conn_wrap = ctk.CTkFrame(left_wrap, fg_color="transparent")
        conn_wrap.pack(side="left", padx=(10, 0))
        self.conn_dot = ctk.CTkLabel(conn_wrap, text="●", font=("Segoe UI", 16), text_color="#ef4444")
        self.conn_dot.pack(side="left", pady=2)
        self.conn_text = ctk.CTkLabel(conn_wrap, text="Offline", font=("Segoe UI", 13), text_color=Theme.TEXT)
        self.conn_text.pack(side="left", padx=(6, 0))

        # ---- DERECHA: insignias y botones ----
        right_wrap = ctk.CTkFrame(self.topbar, fg_color="transparent")
        right_wrap.grid(row=0, column=1, sticky="e", padx=12, pady=12)

        self.license_badge = ctk.CTkLabel(
            right_wrap, text="Name: —",
            font=("Segoe UI", 12, "bold"),
            fg_color=Theme.SUCCESS_BG, text_color=Theme.SUCCESS_TEXT,
            corner_radius=8, padx=10, pady=6
        )
        self.license_badge.pack(side="left", padx=(0, 8))

        self.ver_badge = ctk.CTkLabel(
            right_wrap, text=version, font=("Segoe UI", 12, "bold"),
            fg_color=Theme.BADGE_BG, text_color=Theme.BADGE_TEXT,
            corner_radius=8, padx=10, pady=6
        )
        self.ver_badge.pack(side="left", padx=(0, 8))

        self.change_mode_btn = ctk.CTkButton(right_wrap, text="Change mode", width=120,
                      command=self.show_startup_panel,
                      fg_color=Theme.ACCENT, hover_color=Theme.ACCENT_HOVER)
        self.change_mode_btn.pack(side="left", padx=(0, 8))

        # Botón Lock/Unlock (texto/colores se corrigen luego con _apply_lock_state_from_var)
        self.lock_btn = ctk.CTkButton(
            right_wrap, text="Lock", width=100,
            command=self._toggle_backup_tab_lock,
            fg_color="#EF4444",
            hover_color="#B91C1C"
        )
        self.lock_btn.pack(side="left")

        # Ajusta el badge al estado actual
        self._update_license_badge()
        # Estado inicial de conexión: Offline hasta primer ping/heartbeat
        try:
            self._set_connection_status(False)
        except Exception:
            pass

    # ---------- Stack de vistas ----------
    def _build_views_stack(self):
        self.views_stack = ctk.CTkFrame(self.root_frame, fg_color=Theme.BG)
        self.views_stack.grid(row=1, column=1, sticky="nsew", padx=(14, 16), pady=(0, 16))
        self.views_stack.grid_columnconfigure(0, weight=1)
        self.views_stack.grid_rowconfigure(0, weight=1)

        self.backup_view = ctk.CTkFrame(self.views_stack, fg_color=Theme.BG, corner_radius=16)
        self.backup_view.grid(row=0, column=0, sticky="nsew")
        self._build_backup_content(self.backup_view)

        self.settings_view = ctk.CTkFrame(self.views_stack, fg_color=Theme.BG, corner_radius=16)
        self.settings_view.grid(row=0, column=0, sticky="nsew")
        self._build_settings_content(self.settings_view)

        # Always start on Backup tab by default
        try:
            self.backup_view.lift()
            self._mark_nav_selected("backup")
        except Exception:
            pass

    def _build_backup_content(self, parent: ctk.CTkFrame):
        self.content = ctk.CTkFrame(parent, fg_color=Theme.BG)
        self.content.pack(fill="both", expand=True)
        self.content.grid_columnconfigure(0, weight=5, uniform="cols")
        self.content.grid_columnconfigure(1, weight=3, uniform="cols")
        self.content.grid_rowconfigure(0, weight=1)

        self._build_left_side(self.content)
        self._build_right_side(self.content)

        self.startup_panel = self._build_startup_panel(self.content)
        self.startup_panel.grid(row=0, column=0, columnspan=2, sticky="nsew")

    def _build_settings_content(self, parent: ctk.CTkFrame):
        card = ctk.CTkFrame(parent, fg_color=Theme.BG)
        card.pack(fill="both", expand=True)

        # Scrollable container for Settings content
        scroll = ctk.CTkScrollableFrame(card, fg_color=Theme.BG, corner_radius=0)
        scroll.pack(fill="both", expand=True)
        scroll.grid_columnconfigure(0, weight=1)

        self.settings_panel = SettingsPanel(
            scroll, cfg=self.cfg,
            on_saved=self._on_settings_saved,
            on_schedule_apply=self._on_schedule_apply,
            on_run_now=lambda: self.after(0, self.start_backup),
            on_local_schedule_apply=self._on_local_schedule_apply,
            on_run_local=lambda: self.after(0, lambda: self.start_backup(local_only=True))
        )
        # Place inside scrollable frame
        self.settings_panel.grid(row=0, column=0, sticky="ew", padx=0, pady=0)
        # Initialize "Next run" label in settings with current scheduler value
        try:
            nxt = self.scheduler.next_run()
            self.settings_panel.set_next_run(nxt)
        except Exception:
            pass
        # Initialize Local-only next run
        try:
            lnxt = self.local_scheduler.next_run()
            self.settings_panel.set_local_next_run(lnxt)
        except Exception:
            pass

    def _switch_view(self, key: str):
        # En Lab mode con UI bloqueada, no permitir cambiar de vista
        try:
            if getattr(self.cfg, "is_lab", False) and getattr(self, "is_backup_tab_locked", False):
                try:
                    self._set_status("Locked in Lab mode. Unlock to change tabs.")
                except Exception:
                    pass
                return
        except Exception:
            pass
        # Solo cambia la vista; el título superior ahora muestra Online/Offline
        if key == "backup":
            self.backup_view.lift()
        else:
            self.settings_view.lift()
        self._mark_nav_selected(key)

    # ---------- Conectividad ----------
    def _set_connection_status(self, online: bool):
        try:
            if online:
                # Verde
                if hasattr(self, "conn_dot") and self.conn_dot:
                    self.conn_dot.configure(text_color="#16a34a")
                if hasattr(self, "conn_text") and self.conn_text:
                    self.conn_text.configure(text="Online")
            else:
                # Rojo
                if hasattr(self, "conn_dot") and self.conn_dot:
                    self.conn_dot.configure(text_color="#ef4444")
                if hasattr(self, "conn_text") and self.conn_text:
                    self.conn_text.configure(text="Offline")
        except Exception:
            pass

    def _on_settings_saved(self):
        self._apply_config_to_main_ui()
        self._apply_schedule_to_engine()
        self._set_status("Settings saved.")

    # ---------------- Lado izquierdo (Backup) ----------------
    def _build_left_side(self, parent: ctk.CTkFrame):
        self.left_scroller = ctk.CTkScrollableFrame(parent, corner_radius=16, fg_color=Theme.CARD)
        self.left_scroller.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.left_scroller.grid_columnconfigure(0, weight=1)

        left_inner = ctk.CTkFrame(self.left_scroller, fg_color="transparent")
        left_inner.grid(row=0, column=0, sticky="nsew")
        left_inner.grid_columnconfigure(0, weight=1)
        # Guardar referencia para reubicar bloques dinámicos
        self.left_inner = left_inner

        # ---------- TARJETA ÚNICA: ORIGEN + (FILTROS LAB) + DESTINOS ----------
        source_card = ctk.CTkFrame(left_inner, fg_color=Theme.SUBCARD, corner_radius=12)
        source_card.grid(row=0, column=0, sticky="nsew", padx=20, pady=20)
        source_card.grid_columnconfigure(0, weight=1)
        # Exponer para overlays (panel de exclusiones General)
        self.source_card = source_card

        # Header con título
        header = ctk.CTkFrame(source_card, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(20, 12))
        
        # Título con icono
        title_container = ctk.CTkFrame(header, fg_color="transparent")
        title_container.pack(fill="x", expand=True)
        
        # Icono de carpeta pequeño
        ctk.CTkLabel(title_container, 
                    text="📂", 
                    font=("Segoe UI", 16),
                    text_color=Theme.ACCENT).pack(side="left", padx=(0, 10))
        
        # Texto del título
        ctk.CTkLabel(title_container, 
                    text="Select the source folder for backup.",
                    font=("Segoe UI", 12),
                    text_color=Theme.TEXT).pack(side="left")

        # --- Lista de carpetas seleccionadas ---
        folders_header = ctk.CTkFrame(source_card, fg_color="transparent")
        folders_header.grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 12))
        
        # Título y contador en una sola línea
        title_container = ctk.CTkFrame(folders_header, fg_color="transparent")
        title_container.pack(fill="x", expand=True)
        
        # Título
        # Título dinámico según modo
        self.folders_header_title = ctk.CTkLabel(title_container, 
                    text="Selected folders", 
                    font=("Segoe UI", 12, "bold"),
                    text_color=Theme.TEXT)
        self.folders_header_title.pack(side="left")
        
        # Contador
        counter_container = ctk.CTkFrame(title_container, fg_color="transparent")
        counter_container.pack(side="right")
        
        ctk.CTkLabel(counter_container,
                    text="•",
                    font=("Segoe UI", 14),
                    text_color=Theme.SUBTEXT).pack(side="left", padx=(0, 8))
        
        self.path_label = ctk.CTkLabel(counter_container,
                                     text="0 folders",
                                     font=("Segoe UI", 11),
                                     text_color=Theme.SUBTEXT)
        self.path_label.pack(side="left")
        
        # Contenedor con borde para la lista
        list_container = ctk.CTkFrame(source_card, 
                                    fg_color=Theme.CARD, 
                                    corner_radius=12,
                                    border_width=1,
                                    border_color=Theme.BORDER)
        list_container.grid(row=2, column=0, sticky="nsew", padx=20, pady=(0, 16))
        list_container.grid_rowconfigure(0, weight=1)
        list_container.grid_columnconfigure(0, weight=1)
        # Exponer para overlays (panel de exclusiones en General)
        self.folders_list_container = list_container
        
        # Lista de carpetas con scroll
        self.folders_listbox = ctk.CTkScrollableFrame(
            list_container, 
            fg_color=Theme.CARD,
            corner_radius=8,
            height=200,
            border_width=0
        )
        self.folders_listbox.grid(row=0, column=0, sticky="nsew", padx=2, pady=2)
        self.folders_listbox.grid_columnconfigure(0, weight=1)
        
        # Botones de acción
        controls_row = ctk.CTkFrame(source_card, fg_color="transparent")
        controls_row.grid(row=3, column=0, sticky="ew", padx=20, pady=(0, 20))
        controls_row.grid_columnconfigure(0, weight=1)
        controls_row.grid_columnconfigure(1, weight=0)
        controls_row.grid_columnconfigure(2, weight=1)
        
        # Contenedor para los botones (centrados)
        buttons_container = ctk.CTkFrame(controls_row, fg_color="transparent")
        buttons_container.grid(row=0, column=1, sticky="nsew")
        
        # Botón de agregar con ícono
        self.add_folder_btn = ctk.CTkButton(
            buttons_container, 
            text="+ Add folder",
            width=180,
            height=40,
            corner_radius=10,
            font=("Segoe UI", 12, "bold"),
            fg_color=Theme.ACCENT, 
            hover_color=Theme.ACCENT_HOVER,
            border_width=0,
            command=self.add_folder
        )
        self.add_folder_btn.pack(side="left", padx=(0, 12))
        
        # Botón de limpiar
        self.clear_folders_btn = ctk.CTkButton(
            buttons_container,
            text="Clear all",
            width=120,
            height=40,
            corner_radius=10,
            font=("Segoe UI", 11),
            fg_color="transparent",
            text_color=Theme.DANGER,
            border_width=1,
            border_color=Theme.DANGER,
            hover_color=Theme.DANGER_BG,
            command=self.clear_folders
        )
        self.clear_folders_btn.pack(side="left")

        # ------ BLOQUE LAB: Filtros (eliminado del UI por nuevo diseño) ------
        # Para el nuevo diseño unificado, este bloque se elimina del UI.
        # Las exclusiones en Lab se gestionan con el panel embebido (igual que General).
        self.lab_filters_block = None

        # ------ MariaDB ------
        self.lab_db_block = ctk.CTkFrame(left_inner, fg_color=Theme.SUBCARD, corner_radius=12)
        self.lab_db_block.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 12))
        self.lab_db_block.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(self.lab_db_block, text="Database backup",
                     font=("Segoe UI", 14, "bold"), text_color=Theme.TEXT).grid(
            row=0, column=0, sticky="w", padx=14, pady=(12, 4)
        )
        # Re-render Destinos ahora que existe el bloque DB (para ubicar debajo en modo Lab)
        try:
            self._render_destinations(for_lab=getattr(self.cfg, "is_lab", False))
        except Exception:
            pass

        mariadb_row1 = ctk.CTkFrame(self.lab_db_block, fg_color="transparent")
        mariadb_row1.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 6))
        mariadb_row1.grid_columnconfigure(0, weight=1)

        self.mariadb_cb = ctk.CTkCheckBox(
            mariadb_row1,
            text="Include database backup (tekpro)",
            variable=self.mariadb_enable_var,
            command=self._on_toggle_mariadb,
            text_color=Theme.TEXT
        )
        self.mariadb_cb.grid(row=0, column=0, sticky="w", padx=2, pady=(4, 8))

        mariadb_row2 = ctk.CTkFrame(self.lab_db_block, fg_color=Theme.MUTED, corner_radius=12)
        mariadb_row2.grid(row=2, column=0, sticky="ew", padx=0, pady=(0, 12))
        mariadb_row2.grid_columnconfigure(0, weight=1)

        # Lab simplificado: la ruta de MariaDB solo se configura en Settings.
        # Aquí ya no mostramos el path ni el botón Browse.
        # Mostramos un texto informativo.
        info_lbl = ctk.CTkLabel(
            mariadb_row2,
            text="The MariaDB path is configured in Settings.",
            text_color=Theme.SUBTEXT,
        )
        info_lbl.grid(row=0, column=0, sticky="w", padx=12, pady=10)

        # Desactivar referencias para que no intenten guardar desde aquí
        self.mariadb_path_entry = None
        self.mariadb_browse_btn = None

        # Programación se moverá al tab de Settings

        # Ajustes iniciales de estado visual
        self._toggle_local_ui()
        # (no-op) after toggle
        self._refresh_lab_filters_visibility()
        self._refresh_lab_db_visibility()
        # Render inicial de lista de carpetas
        self._refresh_folders_ui()
        self._apply_config_to_main_ui()

    # ---------------- Lado derecho (Backup) ----------------
    def _build_right_side(self, parent: ctk.CTkFrame):
        right_panel = ctk.CTkFrame(
            parent, corner_radius=16, fg_color=Theme.CARD,
            border_width=1, border_color=Theme.BORDER
        )
        right_panel.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        right_panel.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(right_panel, text="Progress and status", font=("Segoe UI", 16, "bold"),
                     text_color=Theme.TEXT).grid(row=0, column=0, sticky="w", padx=16, pady=(16, 8))

        prog_box = ctk.CTkFrame(right_panel, fg_color=Theme.SUBCARD, corner_radius=12)
        prog_box.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 12))
        prog_box.grid_columnconfigure(0, weight=1)

        self.progress = ctk.CTkProgressBar(prog_box, progress_color=Theme.ACCENT)
        self.progress.grid(row=0, column=0, sticky="ew", padx=14, pady=(16, 8))
        self.progress.set(0)
        self.percent_label = ctk.CTkLabel(prog_box, text="0%", width=40, anchor="e", text_color=Theme.TEXT)
        self.percent_label.grid(row=0, column=1, sticky="e", padx=(0, 14))

        self.status_label = ctk.CTkLabel(prog_box, text="Ready.", anchor="w", justify="left",
                                         font=("Segoe UI", 12), text_color=Theme.SUBTEXT)
        self.status_label.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 12))
        self._bind_auto_wrap(self.status_label, prog_box, pad=28)

        info_box = ctk.CTkFrame(right_panel, fg_color=Theme.SUBCARD, corner_radius=12)
        info_box.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 16))
        info_box.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(info_box, text="Elapsed:", text_color=Theme.TEXT).grid(row=0, column=0, sticky="w", padx=14, pady=(12, 4))
        self.elapsed_label = ctk.CTkLabel(info_box, text="00:00", text_color=Theme.SUBTEXT)
        self.elapsed_label.grid(row=0, column=1, sticky="w", padx=6, pady=(12, 4))

        ctk.CTkLabel(info_box, text="Temporary file:", text_color=Theme.TEXT).grid(row=1, column=0, sticky="w", padx=14, pady=(0, 4))
        self.output_label = ctk.CTkLabel(info_box, text="—", text_color=Theme.SUBTEXT)
        self.output_label.grid(row=1, column=1, sticky="w", padx=6, pady=(0, 4))

        ctk.CTkLabel(info_box, text="Local destination:", text_color=Theme.TEXT).grid(row=2, column=0, sticky="w", padx=14, pady=(0, 12))
        self.local_copy_label = ctk.CTkLabel(info_box, text="—", text_color=Theme.SUBTEXT)
        self.local_copy_label.grid(row=2, column=1, sticky="w", padx=6, pady=(0, 12))

        # Next runs (styled card)
        next_box = ctk.CTkFrame(right_panel, fg_color=Theme.SUBCARD, corner_radius=12, border_width=1, border_color=Theme.BORDER)
        next_box.grid(row=3, column=0, sticky="ew", padx=16, pady=(8, 12))
        next_box.grid_columnconfigure(1, weight=1)

        # Header
        ctk.CTkLabel(next_box, text="⏱", font=("Segoe UI", 16), text_color=Theme.ACCENT).grid(row=0, column=0, padx=(12, 8), pady=(10, 4), sticky="w")
        ctk.CTkLabel(next_box, text="Scheduling", font=("Segoe UI", 13, "bold"), text_color=Theme.TEXT).grid(row=0, column=1, sticky="w", pady=(10, 4))

        # General row
        gen_row = ctk.CTkFrame(next_box, fg_color="transparent")
        gen_row.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12, pady=(2, 2))
        ctk.CTkLabel(gen_row, text="🗓", font=("Segoe UI", 14), text_color=Theme.TEXT).pack(side="left", padx=(0, 8))
        self.next_run_label = ctk.CTkLabel(gen_row, text="Next run (general): —", anchor="w", font=("Segoe UI", 11), text_color=Theme.SUBTEXT)
        self.next_run_label.pack(side="left")

        # Separator line
        sep = ctk.CTkFrame(next_box, fg_color=Theme.BORDER, height=1)
        sep.grid(row=2, column=0, columnspan=2, sticky="ew", padx=12, pady=(6, 6))

        # Local row
        loc_row = ctk.CTkFrame(next_box, fg_color="transparent")
        loc_row.grid(row=3, column=0, columnspan=2, sticky="ew", padx=12, pady=(2, 10))
        ctk.CTkLabel(loc_row, text="📦", font=("Segoe UI", 14), text_color=Theme.TEXT).pack(side="left", padx=(0, 8))
        self.local_next_run_label = ctk.CTkLabel(loc_row, text="Next run (local): —", anchor="w", font=("Segoe UI", 11), text_color=Theme.SUBTEXT)
        self.local_next_run_label.pack(side="left")

        # Actions row: Run now
        actions_row = ctk.CTkFrame(right_panel, fg_color="transparent")
        actions_row.grid(row=4, column=0, sticky="e", padx=16, pady=(0, 18))

        self.start_btn = ctk.CTkButton(
            actions_row,
            text="Run now",
            width=140,
            height=36,
            corner_radius=10,
            command=self.start_backup,
            fg_color=Theme.ACCENT,
            hover_color=Theme.ACCENT_HOVER
        )
        # Estado inicial: deshabilitado hasta que haya una carpeta válida
        self.start_btn.grid(row=0, column=0, sticky="e")
        try:
            have = bool(self.selected_folders) and all(p.exists() for p in self.selected_folders)
            self.start_btn.configure(state="normal" if have else "disabled")
        except Exception:
            self.start_btn.configure(state="disabled")

    # ---------- Startup (wizard) ----------
    def _build_startup_panel(self, parent: ctk.CTkFrame):
        # Main scrollable panel (glass card feel)
        panel = ctk.CTkScrollableFrame(
            parent,
            corner_radius=18,
            fg_color=Theme.CARD,
            border_width=1,
            border_color=Theme.BORDER
        )
        panel.grid_columnconfigure(0, weight=1)

        # Hero section with accent glow strip
        hero = ctk.CTkFrame(panel, fg_color=Theme.SUBCARD, corner_radius=16, border_width=1, border_color=Theme.BORDER)
        hero.grid(row=0, column=0, sticky="ew", padx=18, pady=(18, 14))
        hero.grid_columnconfigure(0, weight=1)
        strip = ctk.CTkFrame(hero, height=8, fg_color=Theme.ACCENT, corner_radius=6)
        strip.grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 0))
        # Subtle under-glow using a muted bar
        ctk.CTkFrame(hero, height=2, fg_color=Theme.MUTED, corner_radius=2).grid(row=1, column=0, sticky="ew", padx=18, pady=(4, 0))
        ctk.CTkLabel(hero, text="Initial setup", font=("Segoe UI", 24, "bold"),
                     text_color=Theme.TEXT).grid(row=2, column=0, sticky="w", padx=20, pady=(12, 2))
        ctk.CTkLabel(hero,
                     text="Choose the backup mode and the name that will identify your backup files.",
                     font=("Segoe UI", 13), text_color=Theme.SUBTEXT)\
            .grid(row=3, column=0, sticky="w", padx=20, pady=(0, 16))

        # Mode card
        mode_card = ctk.CTkFrame(panel, fg_color=Theme.SUBCARD, corner_radius=14, border_width=1, border_color=Theme.BORDER)
        mode_card.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 14))
        mode_card.grid_columnconfigure(0, weight=1)

        header_row = ctk.CTkFrame(mode_card, fg_color="transparent")
        header_row.grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 8))
        ctk.CTkLabel(header_row, text="Backup mode", font=("Segoe UI", 18, "bold"),
                     text_color=Theme.TEXT).pack(side="left")
        ctk.CTkLabel(header_row, text="Choose the configuration that best fits your environment.",
                     font=("Segoe UI", 12), text_color=Theme.SUBTEXT).pack(side="left", padx=(12, 0))

        segmented_row = ctk.CTkFrame(mode_card, fg_color=Theme.MUTED, corner_radius=12)
        segmented_row.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 14))
        segmented_row.grid_columnconfigure(0, weight=1)

        self.mode_segment = ctk.CTkSegmentedButton(
            segmented_row,
            values=["General 🏷️", "Lab 🧪"],
            command=self._on_segment_change
        )
        self.mode_segment.set("")  # no initial selection
        self.mode_segment.grid(row=0, column=0, sticky="ew", padx=12, pady=12)

        self.lab_hint = ctk.CTkLabel(panel, text="", anchor="w", text_color=Theme.SUBTEXT)
        self.lab_hint.grid(row=2, column=0, sticky="ew", padx=20, pady=(0, 10))
        self.lab_hint.grid_remove()

        # General: nombre
        self.general_block = ctk.CTkFrame(panel, fg_color=Theme.SUBCARD, corner_radius=14, border_width=1, border_color=Theme.BORDER)
        self.general_block.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 12))
        self.general_block.grid_columnconfigure(0, weight=1)
        self.general_block.grid_remove()

        gen_head = ctk.CTkFrame(self.general_block, fg_color="transparent")
        gen_head.grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 8))
        ctk.CTkLabel(gen_head, text="Backup name", font=("Segoe UI", 18, "bold"),
                     text_color=Theme.TEXT).pack(side="left")
        ctk.CTkLabel(gen_head, text="This name will appear in the ZIP and top panel.",
                     font=("Segoe UI", 12), text_color=Theme.SUBTEXT).pack(side="left", padx=(12, 0))

        gen_row = ctk.CTkFrame(self.general_block, fg_color=Theme.MUTED, corner_radius=12)
        gen_row.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 10))
        gen_row.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(gen_row, text="👤  Name", font=("Segoe UI", 13, "bold"),
                     text_color=Theme.TEXT).grid(row=0, column=0, sticky="w", padx=12, pady=10)

        self.general_name_entry = ctk.CTkEntry(gen_row, placeholder_text="e.g. Clinic San Luis / John Rodriguez")
        self.general_name_entry.grid(row=0, column=1, sticky="ew", padx=(8, 12), pady=10, ipady=3)
        self.general_name_entry.bind("<KeyRelease>", lambda e: self._update_continue_state())

        ctk.CTkLabel(self.general_block,
                     text="Requirement: at least 2 characters. You can use letters, numbers and hyphens.",
                     font=("Segoe UI", 11), text_color=Theme.SUBTEXT)\
            .grid(row=2, column=0, sticky="w", padx=20, pady=(0, 12))

        # Lab: detección de ctrl.t o manual
        self.lab_block = ctk.CTkFrame(panel, fg_color=Theme.SUBCARD, corner_radius=14, border_width=1, border_color=Theme.BORDER)
        self.lab_block.grid(row=4, column=0, sticky="ew", padx=18, pady=(0, 12))
        self.lab_block.grid_columnconfigure(0, weight=1)
        self.lab_block.grid_remove()

        lab_head = ctk.CTkFrame(self.lab_block, fg_color="transparent")
        lab_head.grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 8))
        ctk.CTkLabel(lab_head, text="License from TekproDef", font=("Segoe UI", 18, "bold"),
                     text_color=Theme.TEXT).pack(side="left")
        ctk.CTkLabel(lab_head, text="We will try to read it from ctrl.t; otherwise, you can type it.",
                     font=("Segoe UI", 12), text_color=Theme.SUBTEXT).pack(side="left", padx=(12, 0))

        self.detect_status = ctk.CTkLabel(self.lab_block, text="—", anchor="w", text_color=Theme.SUBTEXT)
        self.detect_status.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 6))

        detect_row = ctk.CTkFrame(self.lab_block, fg_color=Theme.MUTED, corner_radius=12)
        detect_row.grid(row=2, column=0, sticky="ew", padx=14, pady=(6, 12))
        detect_row.grid_columnconfigure(0, weight=1)
        self.lab_dir_entry = ctk.CTkEntry(detect_row, placeholder_text="TekproDef path (e.g. C:\\TekproDef)")
        self.lab_dir_entry.grid(row=0, column=0, sticky="ew", padx=(12, 8), pady=10)
        ctk.CTkButton(detect_row, text="Browse…", width=110, command=self._browse_lab_dir,
                      fg_color=Theme.ACCENT, hover_color=Theme.ACCENT_HOVER).grid(
            row=0, column=1, padx=(0, 12), pady=10
        )

        manual_row = ctk.CTkFrame(self.lab_block, fg_color=Theme.MUTED, corner_radius=12)
        manual_row.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 12))
        manual_row.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(manual_row, text="Manual license (optional)",
                     text_color=Theme.SUBTEXT).grid(row=0, column=0, sticky="w", padx=12, pady=(8, 2))
        self.license_entry = ctk.CTkEntry(manual_row, placeholder_text="Enter license…")
        self.license_entry.grid(row=1, column=0, sticky="ew", padx=12, pady=(2, 12))

        # Actions with a bit more breathing space
        actions = ctk.CTkFrame(panel, fg_color="transparent")
        actions.grid(row=5, column=0, sticky="ew", padx=18, pady=(6, 22))
        actions.grid_columnconfigure(0, weight=1)
        self.continue_btn = ctk.CTkButton(
            actions, text="Continue →", width=180, height=44, state="disabled",
            command=self._finish_startup, fg_color=Theme.ACCENT, hover_color=Theme.ACCENT_HOVER,
            corner_radius=10
        )
        self.continue_btn.grid(row=0, column=0, pady=12, sticky="e")

        return panel

    def _on_segment_change(self, value: str):
        val = value.strip()
        if val.startswith("General"):
            self.mode_var.set("general")
        elif val.startswith("Lab"):
            self.mode_var.set("lab")
        else:
            self.mode_var.set("")
        self._on_mode_change()

    def show_startup_panel(self):
        self.mode_var.set("")
        try:
            self.mode_segment.set("")
        except Exception:
            pass
        if hasattr(self, "detect_status") and self.detect_status:
            self.detect_status.configure(text="—")
        if hasattr(self, "lab_hint") and self.lab_hint:
            self.lab_hint.grid_remove()
        if hasattr(self, "lab_block") and self.lab_block:
            self.lab_block.grid_remove()
        if hasattr(self, "general_block") and self.general_block:
            self.general_block.grid_remove()
        if hasattr(self, "lab_dir_entry") and self.lab_dir_entry:
            self.lab_dir_entry.delete(0, "end"); self.lab_dir_entry.insert(0, str(DEFAULT_LAB_DIR))
        if hasattr(self, "general_name_entry") and self.general_name_entry:
            self.general_name_entry.delete(0, "end")
            if self.cfg.lab_license and not self.cfg.is_lab:
                self.general_name_entry.insert(0, self.cfg.lab_license)
        self.startup_panel.lift()
        self._update_continue_state()
        # Aplicar restricciones de modo al UI principal
        try:
            self._apply_mode_restrictions()
        except Exception:
            pass
        # During mode change (wizard visible): hide Lock/Unlock and force unlocked
        try:
            if self.lock_btn and self.lock_btn.winfo_manager():
                self.lock_btn.pack_forget()
        except Exception:
            pass
        # Do not persist cfg.is_lab here; only unlock visually
        self.is_backup_tab_locked = False
        self._unlock_backup_tab()

    def hide_startup_panel(self):
        self.startup_panel.lower()
        self._apply_config_to_main_ui()
        # Respetar el estado guardado, no forzar lock:
        self._apply_lock_state_from_var()

    def _should_skip_wizard(self) -> bool:
        try:
            if getattr(self.cfg, "setup_done", False):
                return True
            if self.cfg.is_lab and (self.cfg.lab_license or self.cfg.lab_dir):
                return True
            if (not self.cfg.is_lab) and (self.cfg.lab_license):
                return True
            if self.cfg.last_source or self.cfg.local_dest:
                return True
        except Exception:
            pass
        return False

    def _on_mode_change(self):
        mode = self.mode_var.get()
        if mode == "lab":
            self.lab_hint.configure(
                text=("We will try to detect the license automatically in "
                      "C:\\TekproDef\\ctrl.t.\nIf not found, you can select the folder or type it manually.")
            )
            self.lab_hint.grid()
            if hasattr(self, "general_block"):
                self.general_block.grid_remove()
            if hasattr(self, "lab_block"):
                self.lab_block.grid_remove()
        else:  # general
            self.lab_hint.grid_remove()
            if hasattr(self, "lab_block"):
                self.lab_block.grid_remove()
            if hasattr(self, "general_block"):
                self.general_block.grid()
        self._update_continue_state()

    def _update_continue_state(self):
        mode = self.mode_var.get()
        if mode == "general":
            name = (self.general_name_entry.get().strip() if hasattr(self, "general_name_entry") and self.general_name_entry else "")
            ok = len(name) >= 2
            self.continue_btn.configure(state="normal" if ok else "disabled")
        else:
            self.continue_btn.configure(state="normal" if mode in ("lab",) else "disabled")

    def _finish_startup(self):
        mode = self.mode_var.get()
        if mode == "general":
            name = (self.general_name_entry.get().strip() if hasattr(self, "general_name_entry") and self.general_name_entry else "")
            if not name:
                try:
                    from tkinter import messagebox
                    messagebox.showerror("Name required", "Please enter the name to be used.")
                except Exception:
                    pass
                return

            self.cfg.is_lab = False
            self.cfg.lab_dir = None
            self.cfg.lab_license = name  # guardamos como "nombre"
            self.cfg.setup_done = True
            self.cfg.save()
            self._update_license_badge()
            self.hide_startup_panel()
            return

        # Lab mode (requires password to access)
        # Ask for password BEFORE applying any change
        pwd = self._ask_unlock_password()
        if not self._check_password(pwd):
            try:
                from tkinter import messagebox
                messagebox.showerror("Access denied", "Incorrect password. Cannot activate Lab mode.")
            except Exception:
                pass
            return

        lic = detect_license_in_dir(DEFAULT_LAB_DIR)
        if lic:
            self.cfg.is_lab = True
            self.cfg.lab_dir = str(DEFAULT_LAB_DIR)
            self.cfg.lab_license = lic  # tratado como "licencia" visible
            self.cfg.setup_done = True
            self.cfg.save()
            self._update_license_badge()
            self.hide_startup_panel()
            return

        self.lab_hint.configure(text="License was not detected automatically. Locate the folder or type it manually.")
        if hasattr(self, "lab_block"):
            self.lab_block.grid()
        self.detect_status.configure(text=f"⚠️ Not found: {CTRL_FILENAME} in {DEFAULT_LAB_DIR}")
        self.continue_btn.configure(state="disabled")

        def _validate_and_continue():
            # Validate password again here in case this manual flow was opened
            pwd2 = self._ask_unlock_password()
            if not self._check_password(pwd2):
                try:
                    from tkinter import messagebox
                    messagebox.showerror("Access denied", "Incorrect password. Cannot activate Lab mode.")
                except Exception:
                    pass
                return
            manual = self.license_entry.get().strip() if self.license_entry else ""
            cand_dir_text = self.lab_dir_entry.get().strip() if self.lab_dir_entry else ""
            cand_dir = Path(cand_dir_text) if cand_dir_text else None
            lic2 = detect_license_in_dir(cand_dir) if cand_dir else None
            final_lic = lic2 or (manual if manual else None)
            if final_lic:
                self.cfg.is_lab = True
                self.cfg.lab_dir = str(cand_dir) if lic2 else None
                self.cfg.lab_license = final_lic
                self.cfg.setup_done = True
                self.cfg.save()
                self._update_license_badge()
                self.hide_startup_panel()
            else:
                self.detect_status.configure(text="✖ Could not get license. Check the folder or type it manually.")
        self.continue_btn.configure(state="normal", command=_validate_and_continue)

    def _browse_lab_dir(self):
        dir_sel = filedialog.askdirectory(title="Select TekproDef folder (contains ctrl.t)")
        if dir_sel:
            self.lab_dir_entry.delete(0, "end"); self.lab_dir_entry.insert(0, dir_sel)
            lic = detect_license_in_dir(Path(dir_sel))
            if lic:
                self.detect_status.configure(text=f"✅ License detected in {Path(dir_sel)/CTRL_FILENAME} → {lic}")
                self.continue_btn.configure(state="normal")
            else:
                self.detect_status.configure(text="⚠️ ctrl.t not found or empty in the selected folder.")

    # ---------- Programación ----------
    def _on_schedule_apply(self, data: dict):
        self.cfg.schedule_enabled = bool(data["schedule_enabled"])
        self.cfg.schedule_freq = data["schedule_freq"]
        self.cfg.schedule_hour12 = int(data["schedule_hour12"])
        self.cfg.schedule_minute = int(data["schedule_minute"])
        self.cfg.schedule_ampm = data["schedule_ampm"]
        self.cfg.schedule_weekday = data["schedule_weekday"]
        self.cfg.schedule_monthday = int(data["schedule_monthday"])
        self.cfg.save()
        self._apply_schedule_to_engine()

    def _apply_schedule_to_engine(self):
        cfg = ScheduleConfig(
            enabled=self.cfg.schedule_enabled,
            freq=self.cfg.schedule_freq,
            hour12=self.cfg.schedule_hour12,
            minute=self.cfg.schedule_minute,
            ampm=self.cfg.schedule_ampm,
            weekday=self.cfg.schedule_weekday,
            monthday=self.cfg.schedule_monthday,
            every_n_minutes=getattr(self.cfg, "schedule_every_n_minutes", None)
        )
        self.scheduler.start_or_update(cfg)

        nxt = self.scheduler.next_run()
        try:
            self.cfg.next_run_at = nxt.isoformat() if nxt else None
            self.cfg.save()
        except Exception:
            pass

        # Update both Backup view label and Settings panel label
        self._refresh_next_run_label()
        try:
            if hasattr(self, "settings_panel") and self.settings_panel:
                self.settings_panel.set_next_run(nxt)
        except Exception:
            pass
        self.after(0, self._recover_missed_run)

    def _refresh_next_run_label(self):
        nxt = self.scheduler.next_run()
        if nxt:
            try:
                local = nxt.astimezone() if hasattr(nxt, "astimezone") else nxt
                hh = local.strftime("%I:%M %p").lstrip("0")
                date = local.strftime("%Y-%m-%d")
                self.next_run_label.configure(text=f"Next run (general): {date} at {hh}")
            except Exception:
                self.next_run_label.configure(text=f"Next run (general): {nxt}")
        else:
            self.next_run_label.configure(text="Next run (general): —")
        # Also reflect in Settings panel to keep both in sync
        try:
            if hasattr(self, "settings_panel") and self.settings_panel:
                self.settings_panel.set_next_run(nxt)
        except Exception:
            pass

    def _refresh_local_next_run_label(self, dt=None):
        try:
            nxt = dt if dt is not None else self.local_scheduler.next_run()
        except Exception:
            nxt = None
        if nxt:
            try:
                local = nxt.astimezone() if hasattr(nxt, "astimezone") else nxt
                hh = local.strftime("%I:%M %p").lstrip("0")
                date = local.strftime("%Y-%m-%d")
                self.local_next_run_label.configure(text=f"Next run (local): {date} at {hh}")
            except Exception:
                self.local_next_run_label.configure(text=f"Next run (local): {nxt}")
        else:
            self.local_next_run_label.configure(text="Next run (local): —")

    def _toggle_schedule_enabled_from_tray(self):
        new_val = not self.cfg.schedule_enabled
        self.cfg.schedule_enabled = new_val
        self.cfg.save()
        self.scheduler.toggle_enabled(new_val)
        self._refresh_next_run_label()

        try:
            nxt = self.scheduler.next_run()
            self.cfg.next_run_at = nxt.isoformat() if nxt else None
            self.cfg.save()
            # reflect in settings panel too
            if hasattr(self, "settings_panel") and self.settings_panel:
                self.settings_panel.set_next_run(nxt)
        except Exception:
            pass

        if new_val:
            self.after(0, self._recover_missed_run)

    def _recover_missed_run(self):
        try:
            if not self.cfg.schedule_enabled:
                return

            nxt_txt = getattr(self.cfg, "next_run_at", None)
            if not nxt_txt:
                return

            try:
                nxt = datetime.fromisoformat(nxt_txt)
            except Exception:
                return

            now = datetime.now(nxt.tzinfo) if nxt.tzinfo else datetime.now()
            # Ejecutar inmediatamente si la hora programada ya pasó o es exactamente ahora
            overdue = (now - nxt).total_seconds() >= 0

            if overdue and not self.is_running:
                # Auto-run missed backup without prompting and reschedule
                try:
                    old_str = nxt.strftime("%Y-%m-%d %I:%M %p")
                    self._set_status(f"Missed scheduled run at {old_str}. Running now…")
                except Exception:
                    self._set_status("Missed scheduled run. Running now…")
                # Start backup now
                self.start_backup()
                # After starting, update next run info
                try:
                    new_nxt2 = self.scheduler.next_run()
                    self.cfg.next_run_at = new_nxt2.isoformat() if new_nxt2 else None
                    self.cfg.save()
                    if hasattr(self, "settings_panel") and self.settings_panel:
                        self.settings_panel.set_next_run(new_nxt2)
                except Exception:
                    pass
                self._refresh_next_run_label()
        except Exception as e:
            try:
                self._set_status(f"⚠️ Error checking missed run: {e}")
            except Exception:
                pass

    def _toggle_schedule_enabled_from_tray(self):
        new_val = not self.cfg.schedule_enabled
        self.cfg.schedule_enabled = new_val
        self.cfg.save()
        self.scheduler.toggle_enabled(new_val)
        self._refresh_next_run_label()

        try:
            nxt = self.scheduler.next_run()
            self.cfg.next_run_at = nxt.isoformat() if nxt else None
            self.cfg.save()
        except Exception:
            pass

        if new_val:
            self.after(0, self._recover_missed_run)

    def _recover_missed_run(self):
        try:
            if not self.cfg.schedule_enabled:
                return

            nxt_txt = getattr(self.cfg, "next_run_at", None)
            if not nxt_txt:
                return

            try:
                nxt = datetime.fromisoformat(nxt_txt)
            except Exception:
                return

            now = datetime.now(nxt.tzinfo) if nxt.tzinfo else datetime.now()
            grace_seconds = 60
            overdue = (now - nxt).total_seconds() > grace_seconds

            if overdue and not self.is_running:
                new_nxt = self.scheduler.next_run()
                old_str = nxt.strftime("%Y-%m-%d %I:%M %p")
                new_str = new_nxt.strftime("%Y-%m-%d %I:%M %p") if new_nxt else "—"

                try:
                    from tkinter import messagebox
                    msg = (
                        f"Your scheduled backup did not run on {old_str}.\n"
                        f"It is now scheduled for {new_str}.\n\n"
                        "Do you want to run a backup now?"
                    )
                    run_now = messagebox.askyesno("Missed backup", msg)
                except Exception:
                    run_now = True

                if run_now:
                    self._set_status("Running missed backup now…")
                    self.start_backup()
                else:
                    self._set_status("Will wait for the next scheduled cycle.")
                try:
                    new_nxt2 = self.scheduler.next_run()
                    self.cfg.next_run_at = new_nxt2.isoformat() if new_nxt2 else None
                    self.cfg.save()
                except Exception:
                    pass
                self._refresh_next_run_label()
        except Exception as e:
            try:
                self._set_status(f"⚠️ Error checking missed run: {e}")
            except Exception:
                pass

    # ---------- Lógica backup ----------
    def _on_toggle_local(self):
        self._toggle_local_ui()
        self._after_change_config()

    def _on_toggle_server(self):
        self._after_change_config()

    def _toggle_local_ui(self):
        enabled = bool(self.use_local_var.get())
        state = "normal" if enabled else "disabled"
        if self.local_dest_entry: self.local_dest_entry.configure(state=state)
        if self.local_dest_btn: self.local_dest_btn.configure(state=state)

    # ---------- Destinos (helpers de render dinámico) ----------
    def _destroy_destinations(self):
        try:
            if hasattr(self, "dest_container") and self.dest_container:
                self.dest_container.destroy()
        except Exception:
            pass
        # Mantener variables, pero liberar refs de widgets para que _toggle_local_ui no falle
        self.cb_local = None
        self.cb_server = None
        self.local_dest_entry = None
        self.local_dest_btn = None

    def _render_destinations(self, for_lab: bool):
        """Renderiza el bloque 'Destinos' dentro de source_card (General) o en una tarjeta aparte debajo de MariaDB (Lab)."""
        # Destruir cualquier render previo
        self._destroy_destinations()

        if for_lab:
            # Tarjeta independiente debajo de MariaDB
            container = ctk.CTkFrame(self.left_inner, fg_color=Theme.SUBCARD, corner_radius=12)
            # Lab: colocar debajo del bloque MariaDB (row=1). Schedule ya no está aquí → usar row=2
            container.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 12))
            container.grid_columnconfigure(0, weight=1)

            # Header
            header = ctk.CTkFrame(container, fg_color="transparent")
            header.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
            title_row = ctk.CTkFrame(header, fg_color="transparent")
            title_row.pack(fill="x")
            ctk.CTkLabel(title_row, text="📤", font=("Segoe UI", 16), text_color=Theme.ACCENT).pack(side="left", padx=(0, 10))
            ctk.CTkLabel(title_row, text="Destinations", font=("Segoe UI", 14, "bold"), text_color=Theme.TEXT).pack(side="left")

            # Toggles en fondo
            toggles_row = ctk.CTkFrame(container, fg_color=Theme.MUTED, corner_radius=10)
            toggles_row.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 12))
            toggles_row.grid_columnconfigure(0, weight=1)
            toggles_row.grid_columnconfigure(1, weight=1)
            toggles_row.grid_columnconfigure(2, weight=1)

            left = ctk.CTkFrame(toggles_row, fg_color="transparent")
            left.grid(row=0, column=0, sticky="w", padx=12, pady=12)
            self.cb_local = ctk.CTkCheckBox(left, text="Save local copy", font=("Segoe UI", 12),
                                            variable=self.use_local_var, command=self._on_toggle_local, text_color=Theme.TEXT)
            self.cb_local.pack(anchor="w")

            right = ctk.CTkFrame(toggles_row, fg_color="transparent")
            right.grid(row=0, column=1, sticky="w", padx=12, pady=12)
            self.cb_server = ctk.CTkCheckBox(right, text="Upload to server", font=("Segoe UI", 12),
                                             variable=self.use_server_var, command=self._on_toggle_server, text_color=Theme.TEXT)
            self.cb_server.pack(anchor="w")

            # General-only: launcher to manage per-folder exclusions (hide in Lab mode)
            if not getattr(self.cfg, "is_lab", False):
                excl_col = ctk.CTkFrame(toggles_row, fg_color="transparent")
                excl_col.grid(row=0, column=2, sticky="w", padx=12, pady=12)
                try:
                    self.general_excl_var = getattr(self, "general_excl_var", None) or ctk.BooleanVar(value=False)
                except Exception:
                    self.general_excl_var = ctk.BooleanVar(value=False)
                def _open_and_sync():
                    try:
                        self._open_general_exclusions_manager()
                    finally:
                        # Set checked if there is any exclusion configured for current folders
                        try:
                            exmap = self._get_general_exclusions_map()
                            has_any = any(bool(v) for v in exmap.values())
                            self.general_excl_var.set(bool(has_any))
                        except Exception:
                            pass
                self.cb_general_excl = ctk.CTkCheckBox(
                    excl_col,
                    text="Exclude subfolders (per folder)",
                    font=("Segoe UI", 12),
                    text_color=Theme.TEXT,
                    command=_open_and_sync,
                    variable=self.general_excl_var,
                )
                # Initialize checkbox state based on current config
                try:
                    exmap0 = self._get_general_exclusions_map()
                    self.general_excl_var.set(any(bool(v) for v in exmap0.values()))
                except Exception:
                    pass
                self.cb_general_excl.pack(anchor="w")

            # Destino local (entry + botón)
            local_row = ctk.CTkFrame(container, fg_color=Theme.MUTED, corner_radius=12)
            local_row.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 16))
            local_row.grid_columnconfigure(0, weight=1)
            inner = ctk.CTkFrame(local_row, fg_color="transparent")
            inner.grid(row=0, column=0, sticky="ew", padx=12, pady=12)
            inner.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(inner, text="Local destination folder", font=("Segoe UI", 12, "bold"), text_color=Theme.TEXT).grid(row=0, column=0, sticky="w", pady=(0, 8))
            row = ctk.CTkFrame(inner, fg_color="transparent")
            row.grid(row=1, column=0, sticky="ew")
            row.grid_columnconfigure(0, weight=1)
            self.local_dest_entry = ctk.CTkEntry(row, placeholder_text="Select a folder to store backups...",
                                                 font=("Segoe UI", 11), height=42)
            self.local_dest_entry.grid(row=0, column=0, sticky="ew", padx=(0, 10))
            # Populate with persisted value upon creation (Lab mode)
            try:
                default_local = self.cfg.local_dest or str(appdata_dir() / "backups")
                self._set_local_dest_entry(default_local, source="lab-create")
            except Exception:
                pass
            # Autosave on type/paste and focus out (debounced)
            try:
                self.local_dest_entry.bind("<KeyRelease>", self._on_change_local_dest)
                self.local_dest_entry.bind("<FocusOut>", self._on_change_local_dest)
            except Exception:
                pass
            self.local_dest_btn = ctk.CTkButton(row, text="Browse...", width=120, height=42, corner_radius=8,
                                                font=("Segoe UI", 11, "bold"), command=self.select_local_dest,
                                                fg_color=Theme.ACCENT, hover_color=Theme.ACCENT_HOVER)
            self.local_dest_btn.grid(row=0, column=1)

            # Lab-only option: make local backup from entire folder (ignore subfolder exclusions)
            try:
                self.local_full_when_lab_var = getattr(self, "local_full_when_lab_var", None) or ctk.BooleanVar(value=bool(getattr(self.cfg, "local_full_when_lab", False)))
            except Exception:
                self.local_full_when_lab_var = ctk.BooleanVar(value=False)
            chk = ctk.CTkCheckBox(
                inner,
                text="Backup entire folder (local only)",
                font=("Segoe UI", 12),
                text_color=Theme.TEXT,
                variable=self.local_full_when_lab_var,
                command=self._after_change_config,
            )
            chk.grid(row=2, column=0, sticky="w", pady=(10, 0))

        else:
            # General: tarjeta independiente debajo de la tarjeta de Origen (row=1)
            container = ctk.CTkFrame(self.left_inner, fg_color=Theme.SUBCARD, corner_radius=12)
            container.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 12))
            container.grid_columnconfigure(0, weight=1)

            # Header
            header = ctk.CTkFrame(container, fg_color="transparent")
            header.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
            title_row = ctk.CTkFrame(header, fg_color="transparent")
            title_row.pack(fill="x")
            ctk.CTkLabel(title_row, text="📤", font=("Segoe UI", 16), text_color=Theme.ACCENT).pack(side="left", padx=(0, 10))
            ctk.CTkLabel(title_row, text="Destinations", font=("Segoe UI", 14, "bold"), text_color=Theme.TEXT).pack(side="left")

            toggles_row = ctk.CTkFrame(container, fg_color=Theme.MUTED, corner_radius=10)
            toggles_row.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 12))
            toggles_row.grid_columnconfigure(0, weight=1)
            toggles_row.grid_columnconfigure(1, weight=1)

            left = ctk.CTkFrame(toggles_row, fg_color="transparent")
            left.grid(row=0, column=0, sticky="w", padx=12, pady=12)
            self.cb_local = ctk.CTkCheckBox(left, text="Save local copy", font=("Segoe UI", 12),
                                            variable=self.use_local_var, command=self._on_toggle_local, text_color=Theme.TEXT)
            self.cb_local.pack(anchor="w")

            right = ctk.CTkFrame(toggles_row, fg_color="transparent")
            right.grid(row=0, column=1, sticky="w", padx=12, pady=12)
            self.cb_server = ctk.CTkCheckBox(right, text="Upload to server", font=("Segoe UI", 12),
                                             variable=self.use_server_var, command=self._on_toggle_server, text_color=Theme.TEXT)
            self.cb_server.pack(anchor="w")

            local_row = ctk.CTkFrame(container, fg_color=Theme.MUTED, corner_radius=12)
            local_row.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 16))
            local_row.grid_columnconfigure(0, weight=1)
            inner = ctk.CTkFrame(local_row, fg_color="transparent")
            inner.grid(row=0, column=0, sticky="ew", padx=12, pady=12)
            inner.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(inner, text="Local destination folder", font=("Segoe UI", 12, "bold"), text_color=Theme.TEXT).grid(row=0, column=0, sticky="w", pady=(0, 8))
            row = ctk.CTkFrame(inner, fg_color="transparent")
            row.grid(row=1, column=0, sticky="ew")
            row.grid_columnconfigure(0, weight=1)
            self.local_dest_entry = ctk.CTkEntry(row, placeholder_text="Select a folder to store backups...",
                                                 font=("Segoe UI", 11), height=42)
            self.local_dest_entry.grid(row=0, column=0, sticky="ew", padx=(0, 10))
            self.local_dest_btn = ctk.CTkButton(row, text="Browse...", width=120, height=42, corner_radius=8,
                                                font=("Segoe UI", 11, "bold"), command=self.select_local_dest,
                                                fg_color=Theme.ACCENT, hover_color=Theme.ACCENT_HOVER)
            self.local_dest_btn.grid(row=0, column=1)

        # Guardar referencia del contenedor principal (para ocultarlo/moverlo si cambia el modo)
        self.dest_container = container
        # Aplicar estado habilitado/disabled coherente
        self._toggle_local_ui()

    def _apply_mode_restrictions(self):
        """Aplica reglas de UI y datos según el modo actual (general|lab)."""
        mode = (self.mode_var.get() or ("lab" if getattr(self.cfg, "is_lab", False) else "general")).strip()
        # Persistir en cfg.is_lab para la lógica de backup
        try:
            self.cfg.is_lab = bool(mode == "lab")
            self.cfg.save()
        except Exception:
            pass
        # Ajustar encabezado y botón Agregar
        try:
            if self.folders_header_title:
                self.folders_header_title.configure(text=("Selected folder" if self.cfg.is_lab else "Selected folders"))
        except Exception:
            pass
        try:
            if self.add_folder_btn:
                self.add_folder_btn.configure(text=("Change folder…" if self.cfg.is_lab else "+ Add folder"))
        except Exception:
            pass
        # Settings: toggle DB card visibility depending on mode
        try:
            if hasattr(self, "settings_panel") and self.settings_panel:
                self.settings_panel.set_db_visible(bool(self.cfg.is_lab))
        except Exception:
            pass
        # Mostrar botón Lock/Unlock solo en modo Lab
        try:
            if self.lock_btn:
                if self.cfg.is_lab:
                    # Mostrar si está oculto
                    if not self.lock_btn.winfo_manager():
                        self.lock_btn.pack(side="left")
                    # Aplicar estado actual de bloqueo
                    self._apply_lock_state_from_var()
                else:
                    # General → forzar desbloqueado y ocultar botón
                    self.is_backup_tab_locked = False
                    self._unlock_backup_tab()
                    if self.lock_btn.winfo_manager():
                        self.lock_btn.pack_forget()
        except Exception:
            pass
        # Mostrar/ocultar botón "Limpiar todo" según modo
        try:
            if hasattr(self, "clear_folders_btn") and self.clear_folders_btn:
                if self.cfg.is_lab:
                    # Ocultar en modo Lab
                    try:
                        if self.clear_folders_btn.winfo_manager():
                            self.clear_folders_btn.pack_forget()
                    except Exception:
                        pass
                else:
                    # Mostrar en modo General (si no está ya empacado)
                    try:
                        if not self.clear_folders_btn.winfo_manager():
                            self.clear_folders_btn.pack(side="left")
                    except Exception:
                        pass
        except Exception:
            pass
        # En modo lab, si hay más de 1 carpeta, conservar solo la primera (sin alertas)
        if self.cfg.is_lab and len(self.selected_folders) > 1:
            self.selected_folders = self.selected_folders[:1]
            self._refresh_folders_ui()
        # Si estamos en Lab, asegurarse de refrescar los filtros de subcarpetas
        try:
            if self.cfg.is_lab:
                self._populate_exclude_list()
                self._refresh_lab_filters_visibility()
        except Exception:
            pass
        # Re-renderizar Destinos en el contenedor adecuado según el modo
        try:
            self._render_destinations(for_lab=self.cfg.is_lab)
        except Exception:
            pass

    def _after_change_config(self):
        self.cfg.use_local = bool(self.use_local_var.get())
        self.cfg.use_server = bool(self.use_server_var.get())
        # Guardar modo actual
        try:
            mode = (self.mode_var.get() or ("lab" if getattr(self.cfg, "is_lab", False) else "general")).strip()
            self.cfg.is_lab = bool(mode == "lab")
        except Exception:
            pass
        # Persistir múltiples fuentes (y también la primaria por retrocompatibilidad)
        try:
            self.cfg.last_sources = [str(p) for p in self.selected_folders]
        except Exception:
            self.cfg.last_sources = []
        self.cfg.last_source = (self.cfg.last_sources[0] if self.cfg.last_sources else None)

        # Local destination: only overwrite (and log) if non-empty and changed
        try:
            entry_text = (self.local_dest_entry.get() or "").strip() if self.local_dest_entry else ""
        except Exception:
            entry_text = ""
        try:
            current_dest = (self.cfg.local_dest or "")
            if entry_text and entry_text != current_dest:
                self.cfg.local_dest = entry_text
                print(f"[SETTINGS] Local dest updated -> {entry_text}")
        except Exception:
            pass

        # Persistir backup_all siempre (solo relevante en Lab)
        try:
            self.cfg.backup_all = bool(self.backup_all_var.get())
        except Exception:
            pass

        # Persistir estado de MariaDB (Include database backup)
        try:
            self.cfg.mariadb_enabled = bool(self.mariadb_enable_var.get())
        except Exception:
            pass

        # Persistir preferencia: local_full_when_lab
        try:
            if hasattr(self, "local_full_when_lab_var") and self.local_full_when_lab_var is not None:
                self.cfg.local_full_when_lab = bool(self.local_full_when_lab_var.get())
        except Exception:
            pass

        # Guardar exclusiones SOLO cuando:
        #  - estamos en Lab
        #  - la UI de filtros está lista
        #  - no estamos construyendo/cargando (no _loading_lab_filters)
        if (
            getattr(self.cfg, "is_lab", False)
            and bool(getattr(self, "_lab_filters_ready", False))
            and not bool(getattr(self, "_loading_lab_filters", False))
        ):
            excluded = self._current_excluded_names()
            self.cfg.last_excluded_subdirs = excluded
            pass

        # Guardar todo
        try:
            self.cfg.save()
        except Exception:
            pass

    # ---------- Gestión de lista de carpetas ----------
    def _refresh_folders_ui(self):
        # Limpiar frame
        for widget in self.folders_listbox.winfo_children():
            widget.destroy()
        
        # Actualizar contador
        count = len(self.selected_folders)
        if self.path_label:
            if getattr(self.cfg, "is_lab", False):
                self.path_label.configure(text="1" if count else "0")
            else:
                self.path_label.configure(text=str(count))
        
        # Show message if there are no folders
        if not self.selected_folders:
            empty_container = ctk.CTkFrame(self.folders_listbox, fg_color="transparent")
            empty_container.grid(row=0, column=0, sticky="nsew", pady=30)
            empty_container.grid_rowconfigure(0, weight=1)
            empty_container.grid_columnconfigure(0, weight=1)
            
            # Contenido centrado
            content = ctk.CTkFrame(empty_container, fg_color="transparent")
            content.grid(row=0, column=0, sticky="nsew")
            content.grid_columnconfigure(0, weight=1)
            
            # Large icon with accent color
            icon_label = ctk.CTkLabel(
                content,
                text="📁",
                font=("Segoe UI", 48),
                text_color=Theme.ACCENT
            )
            icon_label.grid(row=0, column=0, pady=(0, 16))
            
            # Main message
            ctk.CTkLabel(
                content,
                text=("No folder selected" if getattr(self.cfg, "is_lab", False) else "No folders selected"),
                font=("Segoe UI", 13, "bold"),
                text_color=Theme.TEXT
            ).grid(row=1, column=0, pady=(0, 6))
            
            # Instruction
            ctk.CTkLabel(
                content,
                text=("Click 'Change folder…' to select" if getattr(self.cfg, "is_lab", False) else "Click '+ Add folder' to start"),
                font=("Segoe UI", 11),
                text_color=Theme.SUBTEXT
            ).grid(row=2, column=0)
            
            # Hacer que el contenedor ocupe todo el espacio
            self.folders_listbox.grid_rowconfigure(0, weight=1)
            self.folders_listbox.grid_columnconfigure(0, weight=1)
        else:
            # Mostrar cada carpeta con su botón de eliminar
            for i, folder in enumerate(self.selected_folders[: (1 if getattr(self.cfg, "is_lab", False) else None)]):
                # Contenedor de la carpeta con efecto hover
                row = ctk.CTkFrame(
                    self.folders_listbox, 
                    fg_color=Theme.SUBCARD, 
                    corner_radius=10,
                    border_width=1,
                    border_color="#E5E7EB"
                )
                row.grid(row=i, column=0, sticky="ew", padx=0, pady=(0, 8))
                row.grid_columnconfigure(0, weight=1)
                
                # Efecto hover
                def on_enter(e, r=row):
                    r.configure(fg_color="#F3F4F6")
                
                def on_leave(e, r=row):
                    r.configure(fg_color=Theme.SUBCARD)
                
                row.bind("<Enter>", on_enter)
                row.bind("<Leave>", on_leave)
                
                # Contenido principal
                content = ctk.CTkFrame(row, fg_color="transparent")
                content.pack(fill="x", padx=14, pady=10)
                
                # Fila para el contenido
                content_row = ctk.CTkFrame(content, fg_color="transparent")
                content_row.pack(fill="x")
                
                # Icono de carpeta con color de acento
                icon_frame = ctk.CTkFrame(content_row, 
                                       width=36, 
                                       height=36, 
                                       fg_color="#EFF6FF", 
                                       corner_radius=8)
                icon_frame.pack(side="left", padx=(0, 12), pady=2)
                icon_frame.pack_propagate(False)
                
                ctk.CTkLabel(icon_frame, 
                            text="📁", 
                            font=("Segoe UI", 16),
                            text_color=Theme.ACCENT).pack(expand=True)
                            
                # Contenedor para el texto
                text_container = ctk.CTkFrame(content_row, fg_color="transparent")
                text_container.pack(side="left", fill="x", expand=True)
                
                # Nombre de la carpeta
                folder_name = Path(folder).name
                name_label = ctk.CTkLabel(
                    text_container, 
                    text=folder_name,
                    font=("Segoe UI", 12, "bold"),
                    text_color=Theme.TEXT,
                    anchor="w"
                )
                name_label.pack(anchor="w", pady=(0, 2))
                # Abrir gestor de exclusiones (General y Lab) con doble clic
                try:
                    def _open_excl_evt(_e=None, p=folder):
                        self._show_general_exclusions_panel(Path(p))
                    content_row.bind("<Double-Button-1>", _open_excl_evt)
                    name_label.bind("<Double-Button-1>", _open_excl_evt)
                except Exception:
                    pass
                # Nota: se eliminó la ruta completa debajo del nombre para un diseño más minimalista.
                # Tooltip con la ruta completa al pasar el mouse sobre el nombre
                try:
                    def _tip_show(e, w=name_label, text=str(folder)):
                        # Cancelar pendientes
                        try:
                            if getattr(w, "_tip_after", None):
                                self.after_cancel(w._tip_after)
                        except Exception:
                            pass
                        def _create():
                            try:
                                if getattr(w, "_tooltip_win", None):
                                    return
                                tw = tk.Toplevel(self)
                                try:
                                    tw.wm_overrideredirect(True)
                                    tw.attributes("-topmost", True)
                                except Exception:
                                    pass
                                # Posicionar cerca del cursor
                                x = e.x_root + 12
                                y = e.y_root + 12
                                try:
                                    tw.geometry(f"+{x}+{y}")
                                except Exception:
                                    pass
                                # Contenido del tooltip
                                tip_shell = ctk.CTkFrame(tw, fg_color=Theme.CARD, corner_radius=8, border_width=1, border_color=Theme.BORDER)
                                tip_shell.pack(fill="both", expand=True)
                                ctk.CTkLabel(tip_shell, text=text, font=("Segoe UI", 10), text_color=Theme.SUBTEXT, justify="left").pack(padx=8, pady=6)
                                w._tooltip_win = tw
                            except Exception:
                                pass
                        # Mostrar con pequeño retardo para evitar parpadeos
                        try:
                            w._tip_after = self.after(450, _create)
                        except Exception:
                            _create()

                    def _tip_hide(_e=None, w=name_label):
                        try:
                            if getattr(w, "_tip_after", None):
                                self.after_cancel(w._tip_after)
                                w._tip_after = None
                        except Exception:
                            pass
                        try:
                            tw = getattr(w, "_tooltip_win", None)
                            if tw is not None:
                                tw.destroy()
                                w._tooltip_win = None
                        except Exception:
                            pass

                    name_label.bind("<Enter>", _tip_show)
                    name_label.bind("<Leave>", _tip_hide)
                    name_label.bind("<Button-1>", _tip_hide)
                    name_label.bind("<Double-Button-1>", _tip_hide)
                except Exception:
                    pass
                
                # Botón de eliminar con ícono
                del_btn = ctk.CTkButton(
                    content_row, 
                    text="×", 
                    width=36,
                    height=36,
                    font=("Segoe UI", 18, "bold"),
                    fg_color="transparent",
                    text_color=Theme.SUBTEXT,
                    hover_color=Theme.DANGER_BG,
                    border_width=0,
                    corner_radius=8,
                    command=lambda idx=i: self.remove_folder(idx)
                )
                del_btn.pack(side="right", padx=(0, 4))

                # Botón de exclusiones (General y Lab) — debe ir antes que la "×"
                # Botón con estilo sutil (outline) para que no compita con la "×"
                excl_btn = ctk.CTkButton(
                    content_row,
                    text="Exclude…",
                    width=96,
                    height=30,
                    corner_radius=10,
                    font=("Segoe UI", 11),
                    fg_color="transparent",
                    border_width=1,
                    border_color=Theme.BORDER,
                    text_color=Theme.SUBTEXT,
                    hover_color="#F3F4F6",
                    command=lambda p=folder: self._show_general_exclusions_panel(Path(p))
                )
                # Al empaquetar a la derecha después del botón "×", queda inmediatamente a su izquierda
                excl_btn.pack(side="right", padx=(0, 6), pady=3)
                
                # Cambiar color al pasar sobre el botón de eliminar
                def on_del_enter(e, b=del_btn):
                    b.configure(text_color=Theme.DANGER)
                
                def on_del_leave(e, b=del_btn):
                    b.configure(text_color=Theme.SUBTEXT)
                
                del_btn.bind("<Enter>", on_del_enter)
                del_btn.bind("<Leave>", on_del_leave)
                
                # Hacer que la fila se expanda horizontalmente
                row.grid_columnconfigure(0, weight=1)
                
                # Añadir separador si no es el último elemento
                max_len = 1 if getattr(self.cfg, "is_lab", False) else len(self.selected_folders)
                if i < max_len - 1:
                    separator = ctk.CTkFrame(
                        self.folders_listbox,
                        height=1,
                        fg_color=Theme.BORDER
                    )
                    separator.grid(row=i*2+1, column=0, sticky="ew", pady=0)
                    
                    # Ajustar el grid para el siguiente elemento
                    self.folders_listbox.grid_rowconfigure(i*2+1, minsize=1)
        
        # Actualizar estado del botón de inicio
        if self.start_btn:
            have = bool(self.selected_folders) and all(p.exists() for p in self.selected_folders)
            self.start_btn.configure(state="normal" if have else "disabled")
            
        self._after_change_config()

    def _set_selected_index(self, idx:int):
        self._selected_folder_index = idx
        # mantener compatibilidad con código que usa _selected_idx
        try:
            self._selected_idx = int(idx)
        except Exception:
            pass

    def add_folder(self):
        """Abre un diálogo para seleccionar una carpeta y la agrega a la lista."""
        path = filedialog.askdirectory(title="Seleccionar carpeta para respaldar")
        if not path:
            return
            
        folder = Path(path).resolve()
        
        # Validate that the folder exists
        if not folder.exists() or not folder.is_dir():
            from tkinter import messagebox
            messagebox.showerror("Error", f"The folder does not exist or is not valid: {folder}")
            return
            
        # Modo Lab: solo 1 carpeta (reemplaza la existente)
        if getattr(self.cfg, "is_lab", False) or (self.mode_var.get() == "lab"):
            # En Lab, siempre reemplazar la carpeta (sin alertas)
            self.selected_folders = [folder]
            # Refrescar filtros de subcarpetas acorde a la nueva carpeta
            try:
                self._populate_exclude_list()
                self._refresh_lab_filters_visibility()
            except Exception:
                pass
        else:
            # General: allow multiple, avoid duplicates
            if folder in self.selected_folders:
                from tkinter import messagebox
                messagebox.showinfo("Information", f"The folder is already in the list: {folder}")
                return
            self.selected_folders.append(folder)
        self._refresh_folders_ui()

    def remove_folder(self, index: int):
        """Elimina la carpeta en el índice especificado."""
        if 0 <= index < len(self.selected_folders):
            self.selected_folders.pop(index)
            # Si estamos en Lab, actualizar el panel de exclusiones
            try:
                if getattr(self.cfg, "is_lab", False):
                    self._populate_exclude_list()
                    self._refresh_lab_filters_visibility()
            except Exception:
                pass
            self._refresh_folders_ui()

    def clear_folders(self):
        """Clears all selected folders."""
        if not self.selected_folders:
            return
            
        from tkinter import messagebox
        if messagebox.askyesno(
            "Confirm", 
            f"Are you sure you want to remove the {len(self.selected_folders)} selected folders?"
        ):
            self.selected_folders.clear()
            self._selected_folder_index = None
            # Limpiar filtros de exclusión en Lab
            try:
                if getattr(self.cfg, "is_lab", False):
                    self._populate_exclude_list()
                    self._refresh_lab_filters_visibility()
            except Exception:
                pass
            self._refresh_folders_ui()

    def select_local_dest(self):
        dest = filedialog.askdirectory(title="Select destination for the local copy")
        if dest:
            self.local_dest_entry.delete(0, "end"); self.local_dest_entry.insert(0, dest)
            self._after_change_config()

    def _on_change_local_dest(self, _event=None):
        # Debounce like settings panel autosave
        try:
            if self._local_dest_autosave_job:
                self.after_cancel(self._local_dest_autosave_job)
        except Exception:
            pass
        self._local_dest_autosave_job = self.after(600, self._after_change_config)

    # --- Helper: set entry text and verify after idle ---
    def _set_local_dest_entry(self, value: str, *, source: str = "load"):
        try:
            if not self.local_dest_entry:
                return
            self.local_dest_entry.delete(0, "end")
            self.local_dest_entry.insert(0, value)
            # Verify after idle (in case later layout events override)
            def _verify():
                try:
                    cur = (self.local_dest_entry.get() or "").strip()
                    if not cur:
                        # try to set again once
                        self.local_dest_entry.delete(0, "end"); self.local_dest_entry.insert(0, value)
                except Exception:
                    pass
            self.after_idle(_verify)
        except Exception:
            pass

    # ======= helpers de cifrado / zip / retención / report =======
    def _ensure_encryption_lib(self) -> bool:
        try:
            import pyzipper  # noqa: F401
            return True
        except Exception as e:
            self._set_status("Missing dependency 'pyzipper' to create encrypted ZIPs.")
            try:
                from tkinter import messagebox
                messagebox.showerror(
                    "Missing dependency",
                    "'pyzipper' was not found.\n\nInstall it with:\n\npip install pyzipper"
                )
            except Exception:
                print("'pyzipper' required:", e)
            return False

    def _sanitize_for_filename(self, s: str) -> str:
        allowed = []
        for ch in (s or "GENERAL"):
            if ch.isalnum():
                allowed.append(ch)
            elif ch in ("-", "_"):
                allowed.append(ch)
            else:
                allowed.append("-")
        out = "".join(allowed).strip("-")
        return out or "GENERAL"

    def _build_backup_filename(self) -> str:
        lic_raw = (self.cfg.lab_license or "GENERAL")
        lic = self._sanitize_for_filename(lic_raw)
        # New format: Tekpro-{license}-{YYYYMMDD}-{HHMM}.zip
        timestamp = datetime.now().strftime("%Y%m%d-%H%M")
        return f"Tekpro-{lic}-{timestamp}.zip"

    def _report_upload(self, server_url: str, *, license_str: str, backup_name: str,
                       stage: str, percent: int = 0, message: str = "", created_at: datetime | None = None,
                       upload_id: str | None = None):
        try:
            # ... (rest of the code remains the same)
            import requests as _req
            base = server_url.rstrip("/")
            if base.endswith("/api/upload"):
                base = base[: -len("/api/upload")]
            url = base + "/api/upload/report"
            now_iso = datetime.now().isoformat()
            
            # Add version and build type information
            import sys
            is_legacy = sys.version_info < (3, 9)
            build_type = "legacy" if is_legacy else "modern"
            
            payload = {
                "uploadId": upload_id,
                "license": license_str,
                "backup_name": backup_name,
                "stage": stage,
                "percent": int(percent),
                "message": message or "",
                "created_at": (created_at or datetime.now()).isoformat(),
                "at": now_iso,
                "app_version": self.cfg.current_version,
                "build_type": build_type,
                "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            }
            hdrs = getattr(self.cfg, "server_headers", None) or {}
            _req.post(url, json=payload, headers=hdrs, timeout=getattr(self.cfg, "server_timeout", 15))
            print(f"[UPLOAD:REPORT] {stage} {percent}% → {url}")
            return True
        except Exception as e:
            print(f"[UPLOAD:REPORT:ERR] {e}")
            return False

    def _zip_folder_encrypted(
        self,
        src_folders,
        zip_path: Path,
        *,
        exclude_subdirs: list[str] | set[str] | None = None,
        password: str,
        progress_cb=None,
        status_cb=None,
        cancel_event: threading.Event | None = None,
    ) -> None:
        import pyzipper, zipfile as _zip  # asegurado por _ensure_encryption_lib

        # Normalizar entrada a lista de Paths
        if isinstance(src_folders, (str, Path)):
            src_list = [Path(src_folders)]
        else:
            src_list = [Path(p) for p in src_folders]

        zip_path = Path(zip_path)
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        ex = set(exclude_subdirs or [])
        if ex:
            print(f"\n🔧 ZIP: Excluyendo carpetas de primer nivel: {list(ex)}")
        else:
            print(f"\n🔧 ZIP: Sin exclusiones - procesando todas las carpetas")

        # 1) Contar archivos totales
        total_files = 0
        for base in src_list:
            base = base.resolve()
            for root, dirs, files in os.walk(base):
                if Path(root).resolve() == base:
                    # Excluir solo subcarpetas directas (primer nivel)
                    original_dirs = dirs[:]
                    dirs[:] = [d for d in dirs if d not in ex]
                    if original_dirs != dirs:
                        excluded_here = [d for d in original_dirs if d in ex]
                        remaining = [d for d in original_dirs if d not in ex]
                        print(f"📂 En {base.name}:")
                        print(f"   🚫 Excluyendo: {excluded_here}")
                        print(f"   ✅ Procesando: {remaining}")
                total_files += len(files)

        done = 0
        if status_cb:
            try:
                status_cb(f"Preparing encrypted compression ({total_files} files)…")
            except Exception:
                pass

        with pyzipper.AESZipFile(
            str(zip_path), mode="w",
            compression=_zip.ZIP_DEFLATED,
            encryption=pyzipper.WZ_AES
        ) as zf:
            zf.pwd = password.encode("utf-8")
            for base in src_list:
                base = base.resolve()
                base_label = base.name  # prefix to separate contents
                for root, dirs, files in os.walk(base):
                    # Abort check
                    if cancel_event is not None and cancel_event.is_set():
                        return
                    if Path(root).resolve() == base:
                        # Excluir solo subcarpetas directas (primer nivel)
                        original_dirs = dirs[:]
                        dirs[:] = [d for d in dirs if d not in ex]
                        if original_dirs != dirs:
                            excluded_here = [d for d in original_dirs if d in ex]
                            remaining = [d for d in original_dirs if d not in ex]
                            print(f"📦 Comprimiendo {base.name}:")
                            print(f"   🚫 Saltando: {excluded_here}")
                            print(f"   ✅ Incluyendo: {remaining}")
                    for f in files:
                        # Abort check on each file
                        if cancel_event is not None and cancel_event.is_set():
                            return
                        abs_f = Path(root) / f
                        rel = abs_f.relative_to(base)
                        arcname = Path(base_label) / rel
                        # Skip typical temp/lock patterns early
                        name_upper = f.upper()
                        if name_upper.endswith(".$$$") or name_upper.endswith(".TMP"):
                            # Common temp files; skip silently
                            done += 1
                            if total_files and progress_cb:
                                try:
                                    progress_cb(int(done * 100 / total_files))
                                except Exception:
                                    pass
                            continue
                        try:
                            zf.write(str(abs_f), arcname=arcname)
                            done += 1
                        except PermissionError as e:
                            # File locked or being edited; skip and continue
                            try:
                                print(f"[ZIP] Skipping locked file: {abs_f} ({e})")
                                if status_cb and (done % 25 == 0):
                                    status_cb(f"Skipping locked file: {abs_f.name}")
                            except Exception:
                                pass
                            done += 1  # advance so progress continues
                            continue
                        except Exception as e:
                            # Any other I/O error: log and continue
                            try:
                                print(f"[ZIP] Error adding {abs_f}: {e} (skipped)")
                                if status_cb and (done % 25 == 0):
                                    status_cb(f"Skipping file due to error: {abs_f.name}")
                            except Exception:
                                pass
                            done += 1
                            continue
                        if total_files and progress_cb:
                            try:
                                progress_cb(int(done * 100 / total_files))
                            except Exception:
                                pass
                        if status_cb and (done % 50 == 0):
                            try:
                                status_cb(f"Compressing… {done}/{total_files}")
                            except Exception:
                                pass

        if status_cb:
            try:
                status_cb("Encrypted compression finished.")
            except Exception:
                pass

    # ===== General-mode ZIP with per-folder exclusions =====
    def _get_general_exclusions_map(self) -> dict[Path, set[str]]:
        out: dict[Path, set[str]] = {}
        try:
            raw = getattr(self.cfg, "general_exclusions", {}) or {}
        except Exception:
            raw = {}
        try:
            current = [Path(p).resolve() for p in (self.selected_folders or [])]
        except Exception:
            current = []
        for base in current:
            try:
                lst = raw.get(str(base), []) or []
                out[base] = set(lst)
            except Exception:
                out[base] = set()
        return out

    def _zip_folder_encrypted_general(
        self,
        src_folders: list[Path],
        zip_path: Path,
        *,
        exclude_map: dict[Path, set[str]] | None,
        password: str,
        progress_cb=None,
        status_cb=None,
        cancel_event: threading.Event | None = None,
    ) -> None:
        import pyzipper, zipfile as _zip  # asegurado por _ensure_encryption_lib

        lst = [Path(p).resolve() for p in (src_folders or [])]
        zip_path = Path(zip_path)
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        exmap = exclude_map or {}

        # Count total files for progress
        total_files = 0
        for base in lst:
            b = base.resolve()
            ex = set(exmap.get(b, set()))
            for root, dirs, files in os.walk(b):
                if Path(root).resolve() == b:
                    # Excluir solo subcarpetas directas (primer nivel)
                    dirs[:] = [d for d in dirs if d not in ex]
                total_files += len(files)

        done = 0
        if status_cb:
            try:
                status_cb(f"Preparing encrypted compression ({total_files} files)…")
            except Exception:
                pass

        with pyzipper.AESZipFile(
            str(zip_path), mode="w",
            compression=_zip.ZIP_DEFLATED,
            encryption=pyzipper.WZ_AES
        ) as zf:
            zf.pwd = password.encode("utf-8")
            for base in lst:
                b = base.resolve()
                base_label = b.name
                ex = set(exmap.get(b, set()))
                for root, dirs, files in os.walk(b):
                    # Abort check
                    if cancel_event is not None and cancel_event.is_set():
                        return
                    if Path(root).resolve() == b:
                        # Excluir solo subcarpetas directas (primer nivel)
                        dirs[:] = [d for d in dirs if d not in ex]
                    for f in files:
                        # Abort check on each file
                        if cancel_event is not None and cancel_event.is_set():
                            return
                        abs_f = Path(root) / f
                        rel = abs_f.relative_to(b)
                        arcname = Path(base_label) / rel
                        name_upper = f.upper()
                        if name_upper.endswith(".$$$") or name_upper.endswith(".TMP"):
                            done += 1
                            if total_files and progress_cb:
                                try:
                                    progress_cb(int(done * 100 / total_files))
                                except Exception:
                                    pass
                            continue
                        try:
                            zf.write(str(abs_f), arcname=arcname)
                            done += 1
                        except PermissionError as e:
                            try:
                                print(f"[ZIP] Skipping locked file: {abs_f} ({e})")
                                if status_cb and (done % 25 == 0):
                                    status_cb(f"Skipping locked file: {abs_f.name}")
                            except Exception:
                                pass
                            done += 1
                            continue
                        except Exception as e:
                            try:
                                print(f"[ZIP] Error adding {abs_f}: {e} (skipped)")
                                if status_cb and (done % 25 == 0):
                                    status_cb(f"Skipping file due to error: {abs_f.name}")
                            except Exception:
                                pass
                            done += 1
                            continue
                        if total_files and progress_cb:
                            try:
                                progress_cb(int(done * 100 / total_files))
                            except Exception:
                                pass
                        if status_cb and (done % 50 == 0):
                            try:
                                status_cb(f"Compressing… {done}/{total_files}")
                            except Exception:
                                pass
        if status_cb:
            try:
                status_cb("Encrypted compression finished.")
            except Exception:
                pass

    def _open_general_exclusions_manager(self):
        # Simple per-folder exclusions manager for General mode
        if getattr(self.cfg, "is_lab", False):
            return
        win = ctk.CTkToplevel(self)
        win.title("Exclude subfolders")
        win.geometry("680x420")
        win.grab_set()
        container = ctk.CTkFrame(win, fg_color=Theme.CARD)
        container.pack(fill="both", expand=True, padx=12, pady=12)
        container.grid_columnconfigure(0, weight=1)
        container.grid_columnconfigure(1, weight=2)
        container.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(container, text="Folders", font=("Segoe UI", 12, "bold"), text_color=Theme.TEXT).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(container, text="Subfolders to exclude", font=("Segoe UI", 12, "bold"), text_color=Theme.TEXT).grid(row=0, column=1, sticky="w")

        # Left: list of selected folders
        left = ctk.CTkFrame(container, fg_color=Theme.SUBCARD, corner_radius=8)
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 8), pady=(8, 0))
        right = ctk.CTkScrollableFrame(container, fg_color=Theme.SUBCARD, corner_radius=8)
        right.grid(row=1, column=1, sticky="nsew", padx=(8, 0), pady=(8, 0))

        lstbox = tk.Listbox(left, height=12)
        lstbox.pack(fill="both", expand=True, padx=8, pady=8)

        # Build current map
        current_map = {}
        try:
            raw = getattr(self.cfg, "general_exclusions", {}) or {}
        except Exception:
            raw = {}

        # Populate folders
        bases = [str(Path(p).resolve()) for p in (self.selected_folders or [])]
        for p in bases:
            lstbox.insert("end", p)

        # Keep dynamic controls for right side
        right_vars: dict[str, ctk.BooleanVar] = {}
        right_checks: dict[str, ctk.CTkCheckBox] = {}

        def refresh_right(for_base: str):
            # Clear
            for w in right.winfo_children():
                w.destroy()
            right_vars.clear(); right_checks.clear()
            base_path = Path(for_base)
            # discover first-level subdirs
            subs: list[str] = []
            try:
                for name in os.listdir(base_path):
                    try:
                        if (base_path / name).is_dir():
                            subs.append(name)
                    except Exception:
                        pass
            except Exception:
                pass
            subs.sort()
            # current selections
            selected = set(raw.get(for_base, []) or [])
            for i, name in enumerate(subs):
                var = ctk.BooleanVar(value=(name in selected))
                chk = ctk.CTkCheckBox(right, text=name, variable=var, text_color=Theme.TEXT)
                chk.grid(row=i, column=0, sticky="w", padx=10, pady=4)
                right_vars[name] = var; right_checks[name] = chk

        def on_select(_evt=None):
            try:
                idxs = lstbox.curselection()
                if not idxs:
                    return
                sel = lstbox.get(idxs[0])
                refresh_right(sel)
            except Exception:
                pass

        lstbox.bind("<<ListboxSelect>>", on_select)
        if bases:
            lstbox.selection_set(0)
            refresh_right(bases[0])

        # Buttons
        btns = ctk.CTkFrame(win, fg_color="transparent")
        btns.pack(fill="x", padx=12, pady=(0, 12))

        def on_save():
            # Write back selections for current visible base
            try:
                idxs = lstbox.curselection()
                if idxs:
                    base = lstbox.get(idxs[0])
                    sels = [name for name, var in right_vars.items() if bool(var.get())]
                    raw[base] = sels
            except Exception:
                pass
            # Clean entries for bases that are no longer selected in UI
            try:
                cur_bases = set(bases)
                for k in list(raw.keys()):
                    if k not in cur_bases:
                        raw.pop(k, None)
            except Exception:
                pass
            try:
                self.cfg.general_exclusions = raw
                self.cfg.save()
            except Exception:
                pass
            try:
                self._set_status("General exclusions updated.")
            except Exception:
                pass
            win.destroy()

        def on_cancel():
            win.destroy()

        ctk.CTkButton(btns, text="Save", width=120, corner_radius=10, command=on_save, fg_color=Theme.ACCENT, hover_color=Theme.ACCENT_HOVER).pack(side="right", padx=(8,0))
        ctk.CTkButton(btns, text="Cancel", width=120, corner_radius=10, command=on_cancel).pack(side="right")

    def _open_general_exclusions_for_base(self, base: Path):
        """Abre un gestor simple para una sola carpeta base (General mode)."""
        if getattr(self.cfg, "is_lab", False):
            return
        try:
            b = Path(base).resolve()
        except Exception:
            return
        win = ctk.CTkToplevel(self)
        win.title("Exclude subfolders")
        # True modal UX
        try:
            win.transient(self)
        except Exception:
            pass
        win.grab_set()
        try:
            win.resizable(False, False)
        except Exception:
            pass
        # Keep on top while open (feels more modal/futuristic)
        try:
            win.attributes("-topmost", True)
        except Exception:
            pass
        WIDTH, HEIGHT = 560, 480
        # Center over parent
        try:
            self.update_idletasks()
            px, py = self.winfo_rootx(), self.winfo_rooty()
            pw, ph = self.winfo_width(), self.winfo_height()
            x = px + max(0, (pw - WIDTH) // 2)
            y = py + max(0, (ph - HEIGHT) // 2)
            win.geometry(f"{WIDTH}x{HEIGHT}+{x}+{y}")
        except Exception:
            win.geometry(f"{WIDTH}x{HEIGHT}")

        # Shell (glass card)
        shell = ctk.CTkFrame(win, fg_color=Theme.CARD, corner_radius=14, border_width=1, border_color=Theme.BORDER)
        shell.pack(fill="both", expand=True, padx=12, pady=12)

        # Accent strip
        accent_strip = ctk.CTkFrame(shell, height=4, fg_color=Theme.ACCENT, corner_radius=2)
        accent_strip.pack(fill="x", padx=12, pady=(12, 0))

        # Header
        header = ctk.CTkFrame(shell, fg_color="transparent")
        header.pack(fill="x", padx=12, pady=(8, 6))
        title_row = ctk.CTkFrame(header, fg_color="transparent")
        title_row.pack(fill="x")
        ctk.CTkLabel(title_row, text="🛡️", font=("Segoe UI", 18), text_color=Theme.ACCENT).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(title_row, text="Exclude subfolders", font=("Segoe UI", 16, "bold"), text_color=Theme.TEXT).pack(side="left")
        ctk.CTkLabel(header, text=str(b), font=("Segoe UI", 12), text_color=Theme.SUBTEXT).pack(anchor="w")

        # Search/filter row
        tools = ctk.CTkFrame(shell, fg_color=Theme.SUBCARD, corner_radius=10)
        tools.pack(fill="x", padx=12, pady=(6, 8))
        tools.grid_columnconfigure(0, weight=1)
        search_var = tk.StringVar(value="")
        search_entry = ctk.CTkEntry(tools, placeholder_text="Filter subfolders…", textvariable=search_var, height=34)
        search_entry.grid(row=0, column=0, sticky="ew", padx=(10, 8), pady=10)
        btn_select_all = ctk.CTkButton(tools, text="Select all", width=110, corner_radius=8)
        btn_select_all.grid(row=0, column=1, padx=(0, 6))
        btn_clear_all = ctk.CTkButton(tools, text="Clear all", width=110, corner_radius=8)
        btn_clear_all.grid(row=0, column=2, padx=(0, 10))

        # Body scrollable (rounded)
        container = ctk.CTkScrollableFrame(shell, fg_color=Theme.SUBCARD, corner_radius=12)
        container.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        # Cargar mapa actual
        try:
            raw = getattr(self.cfg, "general_exclusions", {}) or {}
        except Exception:
            raw = {}

        # Enumerar subcarpetas primer nivel
        subs: list[str] = []
        try:
            for name in os.listdir(b):
                try:
                    if (b / name).is_dir():
                        subs.append(name)
                except Exception:
                    pass
        except Exception:
            pass
        subs.sort()

        # Estado actual
        selected = set(raw.get(str(b), []) or [])
        vars_map: dict[str, ctk.BooleanVar] = {}
        row_widgets: dict[str, ctk.CTkCheckBox] = {}
        def rebuild_list(filter_txt: str = ""):
            # Clear current rows
            for w in container.winfo_children():
                w.destroy()
            f = (filter_txt or "").strip().lower()
            visible = 0
            for name in subs:
                if f and f not in name.lower():
                    continue
                var = vars_map.get(name) or ctk.BooleanVar(value=(name in selected))
                vars_map[name] = var
                # Row card with hover effect
                row = ctk.CTkFrame(container, fg_color=Theme.CARD, corner_radius=10)
                row.grid(row=visible, column=0, sticky="ew", padx=12, pady=4)
                row.grid_columnconfigure(1, weight=1)
                def _on_enter(_e, r=row):
                    try:
                        r.configure(fg_color="#111827" if getattr(Theme, 'is_dark', False) else "#F3F4F6")
                    except Exception:
                        pass
                def _on_leave(_e, r=row):
                    try:
                        r.configure(fg_color=Theme.CARD)
                    except Exception:
                        pass
                try:
                    row.bind("<Enter>", _on_enter)
                    row.bind("<Leave>", _on_leave)
                except Exception:
                    pass
                # Icon cell
                icon_cell = ctk.CTkFrame(row, width=34, height=34, fg_color="#0EA5E9", corner_radius=8)
                icon_cell.grid(row=0, column=0, padx=(10, 10), pady=8)
                try:
                    icon_cell.grid_propagate(False)
                except Exception:
                    pass
                ctk.CTkLabel(icon_cell, text="📁", font=("Segoe UI", 16)).pack(expand=True)
                # Checkbox
                chk = ctk.CTkCheckBox(row, text=name, variable=var, text_color=Theme.TEXT)
                chk.grid(row=0, column=1, sticky="w")
                row_widgets[name] = chk
                visible += 1
        rebuild_list("")

        # Wire filter and bulk actions
        def on_filter_change(_e=None):
            rebuild_list(search_var.get())
        try:
            search_entry.bind("<KeyRelease>", on_filter_change)
        except Exception:
            pass
        def on_select_all():
            for n in subs:
                if n in vars_map:
                    vars_map[n].set(True)
        def on_clear_all():
            for n in subs:
                if n in vars_map:
                    vars_map[n].set(False)
        btn_select_all.configure(command=on_select_all)
        btn_clear_all.configure(command=on_clear_all)

        # Footer container
        ctk.CTkFrame(shell, height=1, fg_color=Theme.BORDER).pack(fill="x", padx=12)
        btns = ctk.CTkFrame(shell, fg_color="transparent")
        btns.pack(fill="x", padx=12, pady=(10, 12))

        def on_save():
            try:
                sels = [n for n, v in vars_map.items() if bool(v.get())]
                raw[str(b)] = sels
                self.cfg.general_exclusions = raw
                self.cfg.save()
                self._set_status("General exclusions updated.")
            except Exception:
                pass
            win.destroy()

        def on_cancel():
            win.destroy()

        # Bind ESC to close
        try:
            win.bind("<Escape>", lambda e: on_cancel())
        except Exception:
            pass

        ctk.CTkButton(btns, text="Save", width=120, corner_radius=10, command=on_save, fg_color=Theme.ACCENT, hover_color=Theme.ACCENT_HOVER).pack(side="right", padx=(8,0))
        ctk.CTkButton(btns, text="Cancel", width=120, corner_radius=10, command=on_cancel).pack(side="right")

    # ===== Embedded panel (General) for per-folder exclusions =====
    def _ensure_general_excl_panel(self):
        if getattr(self, "_general_excl_panel", None):
            return
        host = getattr(self, "source_card", None) or getattr(self, "left_inner", None) or self
        # Match source_card look & feel
        panel = ctk.CTkFrame(host, fg_color=Theme.SUBCARD, corner_radius=12, border_width=1, border_color=Theme.BORDER)
        panel.place_forget()

        # Accent strip
        strip = ctk.CTkFrame(panel, height=4, fg_color=Theme.ACCENT, corner_radius=2)
        strip.pack(fill="x", padx=12, pady=(12, 0))

        # Header
        header = ctk.CTkFrame(panel, fg_color="transparent")
        # Reduce top padding so X is visually next to the blue line
        header.pack(fill="x", padx=12, pady=(0, 6))
        header.grid_columnconfigure(0, weight=1)
        header.grid_columnconfigure(1, weight=0)
        header.grid_columnconfigure(2, weight=0)
        self._general_excl_title = ctk.CTkLabel(header, text="Exclude subfolders", font=("Segoe UI", 16, "bold"), text_color=Theme.TEXT)
        # Nudge down by 2px to make the X look slightly higher without negative padding
        self._general_excl_title.grid(row=0, column=0, sticky="w", pady=(2, 0))
        self._general_excl_subtitle = ctk.CTkLabel(header, text="", font=("Segoe UI", 12), text_color=Theme.SUBTEXT)
        self._general_excl_subtitle.grid(row=1, column=0, sticky="w", pady=(2, 0))
        # Selected count badge next to the path subtitle
        self._general_excl_count = ctk.CTkLabel(header, text="0 selected", font=("Segoe UI", 11), text_color=Theme.SUBTEXT)
        self._general_excl_count.grid(row=1, column=1, sticky="w", padx=(10,0))
        # Close button at far right in red, slightly larger
        close_btn = ctk.CTkButton(
            header,
            text="×",
            width=44,
            height=36,
            fg_color="transparent",
            text_color=Theme.DANGER,
            hover_color=Theme.DANGER_BG,
            corner_radius=8,
            font=("Segoe UI", 18, "bold"),
            command=self._hide_general_exclusions_panel,
        )
        close_btn.grid(row=0, column=2, rowspan=2, sticky="ne", padx=(0,0), pady=(0,0))

        # Tools
        tools = ctk.CTkFrame(panel, fg_color=Theme.CARD, corner_radius=10)
        tools.pack(fill="x", padx=12, pady=(6, 8))
        tools.grid_columnconfigure(0, weight=1)
        self._general_excl_search_var = tk.StringVar(value="")
        self._general_excl_search = ctk.CTkEntry(tools, placeholder_text="Filter subfolders…", textvariable=self._general_excl_search_var, height=36)
        self._general_excl_search.grid(row=0, column=0, sticky="ew", padx=(10, 8), pady=10)
        sel_all = ctk.CTkButton(tools, text="Select all", width=130, height=36, corner_radius=10)
        sel_all.grid(row=0, column=1, padx=(0, 6))
        clr_all = ctk.CTkButton(tools, text="Clear all", width=130, height=36, corner_radius=10)
        clr_all.grid(row=0, column=2, padx=(0, 10))

        # Body
        # Body aligns with list container style
        body = ctk.CTkScrollableFrame(panel, fg_color=Theme.CARD, corner_radius=12)
        body.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        # Two columns responsive
        try:
            body.grid_columnconfigure(0, weight=1)
            body.grid_columnconfigure(1, weight=1)
        except Exception:
            pass

        # Bindings
        try:
            self._general_excl_search.bind("<KeyRelease>", lambda e: self._rebuild_general_excl_list())
        except Exception:
            pass
        def _sel_all():
            for v in self._general_excl_vars.values():
                v.set(True)
            try:
                self._autosave_general_excl()
                self._refresh_general_excl_styles()
            except Exception:
                pass
        def _clr_all():
            for v in self._general_excl_vars.values():
                v.set(False)
            try:
                self._autosave_general_excl()
                self._refresh_general_excl_styles()
            except Exception:
                pass
        sel_all.configure(command=_sel_all)
        clr_all.configure(command=_clr_all)

        # Store refs
        self._general_excl_panel = panel
        self._general_excl_body = body

    def _rebuild_general_excl_list(self):
        body = self._general_excl_body
        base = getattr(self, "_general_excl_base", None)
        if (body is None) or (base is None):
            return
        # Clear
        for w in body.winfo_children():
            w.destroy()
        # Load current
        try:
            raw = getattr(self.cfg, "general_exclusions", {}) or {}
        except Exception:
            raw = {}
        # In Lab mode we use a single-list storage: last_excluded_subdirs
        if getattr(self.cfg, "is_lab", False):
            try:
                selected = set(getattr(self.cfg, "last_excluded_subdirs", []) or [])
            except Exception:
                selected = set()
        else:
            selected = set(raw.get(str(base), []) or [])
        self._general_excl_vars = {}
        # Enumerate first-level subfolders (robust)
        subs: list[str] = []
        try:
            # Prefer scandir for performance and robust dentry inspection
            with os.scandir(base) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            subs.append(entry.name)
                    except Exception:
                        # Fallback/stat-based check
                        try:
                            p = Path(base) / entry.name
                            if p.is_dir():
                                subs.append(entry.name)
                        except Exception:
                            pass
        except Exception as e:
            try:
                print(f"[EXCLUSIONS] Unable to list subfolders for {base}: {e}")
            except Exception:
                pass
        subs.sort()
        filt = (self._general_excl_search_var.get() or "").strip().lower()
        visible = 0
        if not subs:
            # Empty-state message
            try:
                hint = ctk.CTkLabel(body, text=f"No subfolders found in:\n{base}", font=("Segoe UI", 12), text_color=Theme.SUBTEXT, justify="left")
                hint.grid(row=0, column=0, sticky="w", padx=12, pady=12)
            except Exception:
                pass
            try:
                print(f"[EXCLUSIONS] No subfolders found in {base}")
            except Exception:
                pass
            return
        # Helper to update count badge
        def _update_count_badge():
            try:
                total = sum(1 for v in (self._general_excl_vars or {}).values() if bool(v.get()))
                self._general_excl_count.configure(text=f"{total} selected")
            except Exception:
                pass

        for name in subs:
            if filt and (filt not in name.lower()):
                continue
            var = ctk.BooleanVar(value=(name in selected))
            self._general_excl_vars[name] = var
            # Row card minimalist
            row = ctk.CTkFrame(body, fg_color=Theme.CARD, corner_radius=12)
            row.grid(row=visible // 2, column=(visible % 2), sticky="ew", padx=8, pady=6)
            row.grid_columnconfigure(1, weight=1)
            # Accent bar (minimalist)
            accent = ctk.CTkFrame(row, width=6, height=28, fg_color=Theme.BORDER, corner_radius=3)
            accent.grid(row=0, column=0, padx=(8, 10), pady=10, sticky="nsw")
            try:
                accent.grid_propagate(False)
            except Exception:
                pass
            # Toggle switch with label (more futuristic)
            switch = ctk.CTkSwitch(
                row,
                text=name,
                variable=var,
                text_color=Theme.TEXT,
                command=lambda: (self._autosave_general_excl(), _update_count_badge(), self._refresh_general_excl_styles()),
            )
            switch.grid(row=0, column=1, sticky="w")

            # Hover effect
            def _on_enter(_e, r=row):
                try: r.configure(fg_color="#0B1220" if getattr(Theme, 'is_dark', False) else "#F5F7FA")
                except Exception: pass
            def _on_leave(_e, r=row):
                try: r.configure(fg_color=Theme.CARD)
                except Exception: pass
            try:
                row.bind("<Enter>", _on_enter)
                row.bind("<Leave>", _on_leave)
            except Exception:
                pass

            # Dynamic accent color based on selection
            def _update_style():
                try:
                    if bool(var.get()):
                        accent.configure(fg_color=Theme.ACCENT)
                    else:
                        accent.configure(fg_color=Theme.BORDER)
                except Exception:
                    pass
            _update_style()
            try:
                var.trace_add("write", lambda *args: (_update_style(), _update_count_badge()))
            except Exception:
                pass
            # Track row refs for bulk refresh
            self._general_excl_rows[name] = {"accent": accent, "var": var, "switch": switch}
            visible += 1
        _update_count_badge()

    def _refresh_general_excl_styles(self):
        try:
            for name, refs in (self._general_excl_rows or {}).items():
                var = refs.get("var")
                accent = refs.get("accent")
                if var is None or accent is None:
                    continue
                try:
                    if bool(var.get()):
                        accent.configure(fg_color=Theme.ACCENT)
                    else:
                        accent.configure(fg_color=Theme.BORDER)
                except Exception:
                    pass
        except Exception:
            pass

    def _show_general_exclusions_panel(self, base: Path):
        try:
            b = Path(base).resolve()
        except Exception:
            return
        self._ensure_general_excl_panel()
        self._general_excl_base = b
        # Titles
        try:
            self._general_excl_title.configure(text="Exclude subfolders")
            self._general_excl_subtitle.configure(text=str(b))
        except Exception:
            pass
        # In Lab mode, temporarily hide the old Lab filters block for a cleaner experience
        if getattr(self.cfg, "is_lab", False):
            try:
                if getattr(self, "lab_filters_block", None):
                    self.lab_filters_block.grid_remove()
            except Exception:
                pass
        # Position overlay panel exactly over the entire source_card (full transform)
        try:
            host = getattr(self, "source_card", None) or getattr(self, "left_inner", None) or self
            host.update_idletasks()
            # Use relative placement to ensure 100% width/height coverage, including right edge
            self._general_excl_panel.place(relx=0.0, rely=0.0, relwidth=1.0, relheight=1.0)
            try:
                self._general_excl_panel.lift()
            except Exception:
                pass
        except Exception:
            # Fallback absolute (still attempt full coverage)
            try:
                self._general_excl_panel.place(x=0, y=0, relwidth=1.0, relheight=1.0)
                try:
                    self._general_excl_panel.lift()
                except Exception:
                    pass
            except Exception:
                pass
        self._rebuild_general_excl_list()
        # Slide-in animation for a smoother transform
        try:
            self._animate_show_general_excl_panel()
        except Exception:
            pass

    def _hide_general_exclusions_panel(self):
        # Animate slide-out; on finish, hide and clear
        try:
            self._animate_hide_general_excl_panel()
            return
        except Exception:
            pass
        try:
            if self._general_excl_panel:
                self._general_excl_panel.place_forget()
        except Exception:
            pass
        self._general_excl_base = None
        self._general_excl_vars = {}
        # Do not restore the old Lab filters block; it remains hidden per new design

    def _animate_show_general_excl_panel(self):
        panel = self._general_excl_panel
        host = getattr(self, "source_card", None) or getattr(self, "left_inner", None) or self
        if not panel or not host:
            return
        # Start slightly lower and move up to 0.0
        steps = 8
        start = 0.04
        delta = start / float(steps)
        # Ensure full coverage and top order
        try:
            panel.place(relx=0.0, rely=start, relwidth=1.0, relheight=1.0)
            panel.lift()
        except Exception:
            return
        def _step(i=0):
            y = max(0.0, start - i * delta)
            try:
                panel.place_configure(relx=0.0, rely=y)
                panel.lift()
            except Exception:
                return
            if i < steps:
                self.after(12, lambda: _step(i + 1))
        _step(0)

    def _animate_hide_general_excl_panel(self):
        panel = self._general_excl_panel
        if not panel:
            return
        steps = 8
        end = 0.05
        delta = end / float(steps)
        def _step(i=0):
            y = min(end, i * delta)
            try:
                panel.place_configure(relx=0.0, rely=y)
                panel.lift()
            except Exception:
                # Fallback immediate hide
                try:
                    panel.place_forget()
                except Exception:
                    pass
                self._general_excl_base = None
                self._general_excl_vars = {}
                return
            if i < steps:
                self.after(12, lambda: _step(i + 1))
            else:
                try:
                    panel.place_forget()
                except Exception:
                    pass
                self._general_excl_base = None
                self._general_excl_vars = {}
        _step(0)

    def _autosave_general_excl(self):
        """Auto-save current checkbox selections for the active base folder."""
        base = getattr(self, "_general_excl_base", None)
        if base is None:
            return
        try:
            sels = [name for name, v in (self._general_excl_vars or {}).items() if bool(v.get())]
            if getattr(self.cfg, "is_lab", False):
                # Lab mode: write to last_excluded_subdirs and ensure backup_all=False
                try:
                    self.cfg.last_excluded_subdirs = sels
                except Exception:
                    pass
                try:
                    if hasattr(self, "backup_all_var") and self.backup_all_var is not None:
                        self.backup_all_var.set(False)
                except Exception:
                    pass
            else:
                raw = getattr(self.cfg, "general_exclusions", {}) or {}
                raw[str(base)] = sels
                self.cfg.general_exclusions = raw
            self.cfg.save()
            # Sync header checkbox if present
            try:
                exmap0 = self._get_general_exclusions_map()
                if hasattr(self, "general_excl_var") and self.general_excl_var is not None:
                    self.general_excl_var.set(any(bool(v) for v in exmap0.values()))
            except Exception:
                pass
        except Exception:
            pass

    def _save_general_exclusions_panel(self):
        base = getattr(self, "_general_excl_base", None)
        if base is None:
            self._hide_general_exclusions_panel()
            return
        try:
            raw = getattr(self.cfg, "general_exclusions", {}) or {}
        except Exception:
            raw = {}
        try:
            sels = [name for name, v in self._general_excl_vars.items() if bool(v.get())]
            raw[str(base)] = sels
            self.cfg.general_exclusions = raw
            self.cfg.save()
            self._set_status("General exclusions updated.")
        except Exception:
            pass
        # Sync header checkbox state if exists
        try:
            exmap0 = self._get_general_exclusions_map()
            if hasattr(self, "general_excl_var") and self.general_excl_var is not None:
                self.general_excl_var.set(any(bool(v) for v in exmap0.values()))
        except Exception:
            pass
        self._hide_general_exclusions_panel()

    def _enforce_retention_by_count(self, folder: Path, *, keep: int = 3):
        try:
            # keep <= 0 means keep all (never delete)
            if keep <= 0:
                return
            # Support both legacy 'tekpro_*.zip' and new 'tekpro-*.zip' patterns
            zips = [p for p in Path(folder).glob("tekpro_*.zip") if p.is_file()]
            zips += [p for p in Path(folder).glob("tekpro-*.zip") if p.is_file()]
            if len(zips) <= keep:
                return
            zips.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            for old in zips[keep:]:
                try:
                    old.unlink(missing_ok=True)
                    pass
                except Exception as e:
                    pass
        except Exception as e:
            pass

    # -------- Limpieza de artefactos temporales (staging/dumps) --------
    def _cleanup_temp_artifacts(self, *, aggressive: bool = False) -> None:
        """
        Elimina ZIPs de staging y el dump de MariaDB si quedaron de un intento fallido.
        - aggressive=True: borra TODO staging_*.zip y tekpro.sql existentes.
        - aggressive=False: borra solo archivos que parezcan rotos/antiguos (> 2 horas).
        """
        try:
            tmp_dir = TMP_DIR
            tmp_dir.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            print(f"[CLEANUP] No se pudo asegurar TMP_DIR: {e}")
            return

        now = time.time()
        removed = 0
        # If there is an inflight upload, preserve its ZIP path from deletion
        inflight_zip = None
        try:
            if getattr(self.cfg, "inflight_stage", None) == "upload":
                p = getattr(self.cfg, "inflight_zip_path", None)
                if p:
                    from pathlib import Path as _P
                    inflight_zip = str(_P(p).resolve())
        except Exception:
            pass

        def _safe_unlink(p: Path):
            nonlocal removed
            try:
                if p.exists():
                    p.unlink(missing_ok=True)
                    print(f"[CLEANUP] Eliminado: {p}")
                    removed += 1
            except Exception as e:
                print(f"[CLEANUP] No se pudo eliminar {p}: {e}")

        # 1) staging_*.zip
        try:
            for p in tmp_dir.glob("staging_*.zip"):
                if aggressive:
                    if inflight_zip and str(p.resolve()) == inflight_zip:
                        # Skip deletion of the ZIP being resumed
                        continue
                    _safe_unlink(p)
                else:
                    try:
                        st = p.stat()
                        age = now - st.st_mtime
                        if st.st_size == 0 or age > 2 * 3600:
                            _safe_unlink(p)
                    except Exception:
                        _safe_unlink(p)
        except Exception as e:
            print(f"[CLEANUP] Error listando staging_*.zip: {e}")

        # 2) Dump de MariaDB (tekpro.sql)
        try:
            p = tmp_dir / DB_DUMP_FILENAME
            if p.exists():
                if aggressive:
                    _safe_unlink(p)
                else:
                    try:
                        st = p.stat()
                        age = now - st.st_mtime
                        if st.st_size < 1024 or age > 2 * 3600:
                            _safe_unlink(p)
                    except Exception:
                        _safe_unlink(p)
        except Exception as e:
            print(f"[CLEANUP] Error limpiando dump MariaDB: {e}")

        # 3) Archivos de staging adicionales y patrones comunes de interrupción
        try:
            # Patrones comunes
            patterns = [
                "staging_*.zip", "staging-*.zip",
                "*.part.zip", "*.partial", "*.inprogress",
            ]
            for pat in patterns:
                for p in tmp_dir.glob(pat):
                    try:
                        if aggressive:
                            if inflight_zip and str(p.resolve()) == inflight_zip:
                                # Skip deletion of the ZIP being resumed
                                continue
                            _safe_unlink(p)
                        else:
                            # Borrar si son viejos (> 2h) o de tamaño 0
                            age_ok = (now - p.stat().st_mtime) > (2 * 3600)
                            empty = (p.stat().st_size == 0)
                            if age_ok or empty:
                                _safe_unlink(p)
                    except Exception:
                        pass
            # Si hay lockfile, realizar limpieza más estricta de zip en TMP
            try:
                lf = tmp_dir / "inflight.lock"
                if lf.exists():
                    for p in tmp_dir.glob("*.zip"):
                        try:
                            if inflight_zip and str(p.resolve()) == inflight_zip:
                                continue
                        except Exception:
                            pass
                        _safe_unlink(p)
            except Exception:
                pass
        except Exception:
            pass

        # 4) Carpetas temporales huérfanas (opcional)
        try:
            for d in tmp_dir.glob("zip-tmp-*"):
                try:
                    shutil.rmtree(d, ignore_errors=True)
                    print(f"[CLEANUP] Carpeta temporal eliminada: {d}")
                    removed += 1
                except Exception as e:
                    print(f"[CLEANUP] No se pudo borrar carpeta {d}: {e}")
        except Exception as e:
            print(f"[CLEANUP] Error listando carpetas temporales: {e}")

        if removed == 0:
            print("[CLEANUP] No se encontraron artefactos para eliminar.")

    # ======= FIN helpers =======

    def start_backup(self, *, force_clean_temp: bool = False, local_only: bool = False):
        # If an update is queued, do not start a new backup; run update instead
        try:
            if getattr(self, "_queued_update", None):
                print("[UPDATE] Update queued; blocking new backup and applying update now…")
                try:
                    self._set_status("Update pending. Applying now…")
                except Exception:
                    pass
                try:
                    self.after(200, self._run_queued_update)
                except Exception:
                    self._run_queued_update()
                return
        except Exception:
            pass
        # Clear any previous abort request
        try:
            if hasattr(self, "_cancel_backup_event"):
                self._cancel_backup_event.clear()
        except Exception:
            pass
        if self.is_running:
            return
        # Validación multi-carpeta
        srcs = self.selected_folders[:]
        if self.cfg.is_lab:
            # Lab: permitir 1 carpeta (detect/manual) como antes
            srcs = self.selected_folders[:] or ([self.selected_folder] if getattr(self, "selected_folder", None) else [])
        if (not srcs) or any((not p) or (not p.exists()) for p in srcs):
            try:
                from tkinter import messagebox
                messagebox.showerror("Error", "Selecciona una carpeta válida.")
            except Exception:
                pass
            # Ocultar/inhabilitar botón Start si no hay carpetas
            try:
                if self.start_btn:
                    # intentar ocultar si está en grid/pack
                    try:
                        self.start_btn.grid_remove()
                    except Exception:
                        try:
                            self.start_btn.pack_forget()
                        except Exception:
                            self.start_btn.configure(state="disabled")
            except Exception:
                pass
            return

        if not self._ensure_encryption_lib():
            return

        want_local = True if local_only else bool(self.use_local_var.get())
        want_server = False if local_only else bool(self.use_server_var.get())
        if not want_local and not want_server:
            self._set_status("No destinations selected. No action will be performed.")
            return

        # --- Limpieza previa de artefactos si es reintento automático (desde el server)
        if force_clean_temp:
            print("[CLEANUP] Reintento automático: limpieza agresiva de artefactos temporales…")
            self._cleanup_temp_artifacts(aggressive=True)
        else:
            # En ejecución normal hacemos una limpieza suave para evitar crecer basura
            print("[CLEANUP] Limpieza suave de temporales (archivos viejos o rotos)…")
            self._cleanup_temp_artifacts(aggressive=False)

        # Aggressive cleanup before starting any new backup cycle
        try:
            self._cleanup_temp_artifacts(aggressive=True)
        except Exception:
            pass

        exclude_names = set()
        if self.cfg.is_lab:
            # En lab mode, siempre obtenemos los nombres excluidos
            # La lógica de si aplicarlos o no se decide más adelante
            exclude_names = set(self._current_excluded_names())
            print(f"\n" + "="*50)
            print(f"📋 RECREANDO LISTA DE EXCLUSIONES PARA BACKUP (LAB MODE)")
            print(f"🔄 Recibiendo configuración actual de exclusiones...")
            print(f"\n=== LAB MODE EXCLUDE DEBUG ===")
            print(f"📋 Checkboxes marcados para exclusión: {list(exclude_names)}")
            
            # DEBUG: Estado detallado del checkbox
            try:
                # ARREGLO: Usar la variable correcta del checkbox visible
                checkbox_state = getattr(self, 'local_full_when_lab_var', self.backup_all_var).get()
                backup_all_state = self.backup_all_var.get()
                print(f"🔘 'Backup Entire Folder' (UI checkbox): {checkbox_state}")
                print(f"🔘 'backup_all_var' (variable antigua): {backup_all_state}")
                print(f"🔘 Estado final: {'ACTIVADO' if checkbox_state else 'DESACTIVADO'}")
            except Exception as e:
                print(f"❌ ERROR leyendo checkboxes: {e}")
            if exclude_names:
                print(f"📁 Carpetas que se van a excluir: {list(exclude_names)}")
            else:
                print(f"📁 No hay carpetas marcadas para exclusión")
            
            # Recrear y validar la lista de exclusiones
            self._recreate_exclusions_list(exclude_names)
            print(f"================================\n")

        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        tmp_dir = TMP_DIR
        tmp_dir.mkdir(parents=True, exist_ok=True)
        
        backup_filename = self._build_backup_filename()
        staging_zip = tmp_dir / f"staging_{timestamp}.zip"

        self.output_label.configure(text=str(staging_zip))

        local_dir = None
        local_path = None
        if want_local:
            raw = (self.local_dest_entry.get() or "").strip()
            from core.config import appdata_dir
            local_dir = Path(raw) if raw else (appdata_dir() / "backups")
            try:
                local_dir.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                self._set_status(f"Invalid local destination: {e}")
                try:
                    from tkinter import messagebox
                    messagebox.showerror("Invalid local destination", f"Could not create/access the local destination:\n{e}")
                except Exception:
                    pass
                return
            local_path = local_dir / backup_filename

        server_url = self.cfg.server_url
        license_str = (self.cfg.lab_license or "GENERAL")
        created_at = datetime.now()

        # Generar y conservar un uploadId por backup
        upload_id = secrets.token_hex(16)
        self._current_upload_id = upload_id

        if want_server:
            self._report_upload(server_url,
                                license_str=license_str,
                                backup_name=backup_filename,
                                stage="starting",
                                percent=0,
                                message="Backup started",
                                created_at=created_at,
                                upload_id=upload_id)

        self.is_running = True
        if self.start_btn:
            try:
                self.start_btn.configure(text="Running…", state="disabled")
            except Exception:
                self.start_btn.configure(state="disabled")
        # Reflect running state in Settings schedule panels
        try:
            if hasattr(self, "settings_panel") and self.settings_panel:
                if hasattr(self.settings_panel, "schedule_panel") and self.settings_panel.schedule_panel:
                    self.settings_panel.schedule_panel.set_running(True)
                if hasattr(self.settings_panel, "local_schedule_panel") and self.settings_panel.local_schedule_panel:
                    self.settings_panel.local_schedule_panel.set_running(True)
        except Exception:
            pass
        self._set_status("Starting backup…")
        self._set_progress_percent(0)
        self._after_change_config()
        self._start_timer()

        # Persist: mark inflight so we can resume if the app closes
        try:
            self.cfg.inflight_backup = True
            self.cfg.inflight_mode = ("lab" if getattr(self.cfg, "is_lab", False) else "general")
            self.cfg.inflight_local_only = bool(local_only)
            self.cfg.save()
            # Also create a lockfile in TMP_DIR as an extra signal
            try:
                TMP_DIR.mkdir(parents=True, exist_ok=True)
                (TMP_DIR / "inflight.lock").write_text(str(time.time()), encoding="utf-8")
            except Exception:
                pass
        except Exception:
            pass

        # ==== NUEVO: reporter 1..100% con throttle para compresión ===========
        self._comp_last_sent_pct = 0
        self._comp_last_sent_at = 0.0
        self._comp_heartbeat_active = False
        _COMP_MIN_INTERVAL = 0.3  # seg; bajar a 0.15 si quieres más “suave”
        _COMP_HEARTBEAT_INTERVAL = 30.0  # Send heartbeat every 30 seconds during compression

        def _report_compress_progress(pct: int, force: bool = False):
            """Envía progreso de compresión 1..100 con throttle + hitos forzados."""
            if not want_server:
                return
            pct = int(max(0, min(100, pct)))
            now = time.time()
            force = force or (pct in (1, 50, 100))
            
            # Send if progress increased OR if forced OR if enough time passed (heartbeat)
            should_send = (pct > self._comp_last_sent_pct) or force or (now - self._comp_last_sent_at) >= _COMP_HEARTBEAT_INTERVAL

            if should_send and (force or (now - self._comp_last_sent_at) >= _COMP_MIN_INTERVAL):
                self._comp_last_sent_pct = pct
                self._comp_last_sent_at = now
                try:
                    message = "Compressing files..." if pct < 100 else "Compression complete"
                    self._report_upload(
                        server_url,
                        license_str=license_str,
                        backup_name=backup_filename,
                        stage="compressing",
                        percent=pct,
                        message=message,
                        created_at=created_at,
                        upload_id=upload_id
                    )
                except Exception:
                    pass

        def _start_compression_heartbeat():
            """Start background thread to send periodic compression updates."""
            if not want_server or self._comp_heartbeat_active:
                return
            
            self._comp_heartbeat_active = True
            
            def heartbeat_worker():
                while self._comp_heartbeat_active:
                    try:
                        time.sleep(_COMP_HEARTBEAT_INTERVAL)
                        if self._comp_heartbeat_active and self._comp_last_sent_pct < 100:
                            # Send current progress as heartbeat
                            _report_compress_progress(self._comp_last_sent_pct, force=True)
                    except Exception:
                        break
            
            threading.Thread(target=heartbeat_worker, daemon=True).start()

        def _stop_compression_heartbeat():
            """Stop the compression heartbeat thread."""
            self._comp_heartbeat_active = False
        # =====================================================================

        def task():
            db_dump_path = None
            try:
                # Check for cancellation at the very beginning
                if getattr(self, "_cancel_backup_event", None) and self._cancel_backup_event.is_set():
                    try:
                        self.after(0, self._set_status, "Backup cancelled before starting.")
                    except Exception:
                        pass
                    return
                
                if self.cfg.is_lab and self.mariadb_enable_var.get():
                    print(f"\n💾 MARIADB BACKUP HABILITADO")
                    print(f"💾 Creando dump de base de datos...")
                    self.after(0, self._set_status, "Running mysqldump (tekpro)…")
                    # Use tmp_dir from outer scope; ensure it exists
                    tmp_dir.mkdir(parents=True, exist_ok=True)
                    db_dump_path = tmp_dir / DB_DUMP_FILENAME
                    
                    # Check for and clean up any existing SQL dump files
                    self._cleanup_duplicate_sql_files(tmp_dir, db_dump_path)
                    
                    ok = self._run_mariadb_dump(db_dump_path)
                    if ok:
                        print(f"✅ Dump creado exitosamente: {db_dump_path}")
                        print(f"💾 Tamaño del dump: {db_dump_path.stat().st_size / 1024:.1f} KB")
                        
                        # Verificar si hay archivos SQL adicionales después del dump
                        self._verify_sql_dump_integrity(tmp_dir, db_dump_path)
                        
                        self.after(0, self._set_status, f"MariaDB dump created: {db_dump_path}")
                    else:
                        self.after(0, self._set_status, "⚠️ Could not create MariaDB dump. Continuing without DB…")
                        db_dump_path = None

                # Check for cancellation after MySQL dump, before compression
                if getattr(self, "_cancel_backup_event", None) and self._cancel_backup_event.is_set():
                    # Stop heartbeat on cancellation
                    _stop_compression_heartbeat()
                    try:
                        self.after(0, self._set_status, "Backup cancelled after MySQL dump.")
                    except Exception:
                        pass
                    # Clean up MySQL dump file if it was created
                    try:
                        if db_dump_path and db_dump_path.exists():
                            db_dump_path.unlink(missing_ok=True)
                    except Exception:
                        pass
                    return

                def _on_zip_progress(pct: int):
                    self.after(0, self._set_progress_percent, pct)
                    _report_compress_progress(int(pct))

                if want_server:
                    self._report_upload(server_url,
                                        license_str=license_str,
                                        backup_name=backup_filename,
                                        stage="compressing",
                                        percent=0,
                                        message="Starting compression",
                                        created_at=created_at,
                                        upload_id=upload_id)
                    # Start compression heartbeat to keep server informed during long operations
                    _start_compression_heartbeat()

                if not self.cfg.is_lab:
                    # General mode: use per-folder exclusions map
                    exmap = self._get_general_exclusions_map()
                    self._zip_folder_encrypted_general(
                        srcs,
                        staging_zip,
                        exclude_map=exmap,
                        password=ZIP_PASSWORD,
                        progress_cb=_on_zip_progress,
                        status_cb=lambda t: self.after(0, self._set_status, t),
                        cancel_event=self._cancel_backup_event,
                    )
                else:
                    # Lab mode: Lógica diferenciada para local vs servidor
                    # "Backup entire folder (local only)" = completo para local, con exclusiones para servidor
                    local_full_only = getattr(self, 'local_full_when_lab_var', ctk.BooleanVar(value=False)).get()
                    has_exclusions = bool(exclude_names)
                    
                    print(f"\n🔍 LAB MODE - LÓGICA DIFERENCIADA:")
                    print(f"   'Backup entire folder (local only)': {local_full_only}")
                    print(f"   Exclusiones configuradas: {list(exclude_names)}")
                    print(f"   want_local: {want_local}, want_server: {want_server}")
                    
                    if local_full_only and has_exclusions and want_local and want_server:
                        # CASO ESPECIAL: Necesitamos 2 ZIPs diferentes
                        print(f"📦 CREANDO DOS ZIPS DIFERENTES:")
                        print(f"   💾 Local: SIN exclusiones (backup completo)")
                        print(f"   🌍 Servidor: CON exclusiones {list(exclude_names)}")
                        
                        # 1. ZIP completo para local
                        local_zip = tmp_dir / f"local_full_{timestamp}.zip"
                        print(f"\n💾 Creando ZIP completo para local...")
                        self._zip_folder_encrypted(
                            srcs,
                            local_zip,
                            exclude_subdirs=None,  # Sin exclusiones
                            password=ZIP_PASSWORD,
                            progress_cb=lambda p: _on_zip_progress(p * 0.5),  # 50% del progreso
                            status_cb=lambda t: self.after(0, self._set_status, f"Local: {t}"),
                            cancel_event=self._cancel_backup_event,
                        )
                        
                        # 2. ZIP con exclusiones para servidor
                        server_zip = staging_zip  # Usar el staging_zip original
                        print(f"\n🌍 Creando ZIP con exclusiones para servidor...")
                        self._zip_folder_encrypted(
                            srcs,
                            server_zip,
                            exclude_subdirs=list(exclude_names),  # Con exclusiones
                            password=ZIP_PASSWORD,
                            progress_cb=lambda p: _on_zip_progress(50 + p * 0.5),  # 50-100% del progreso
                            status_cb=lambda t: self.after(0, self._set_status, f"Server: {t}"),
                            cancel_event=self._cancel_backup_event,
                        )
                        
                        # Usar ZIPs diferentes para cada destino
                        staging_zip_for_server = server_zip
                        staging_zip_for_local = local_zip
                        
                    else:
                        # CASO NORMAL: Un solo ZIP para ambos destinos
                        if local_full_only:
                            effective_excl = None
                            print(f"🔄 BACKUP COMPLETO - Sin exclusiones para ambos destinos")
                        else:
                            effective_excl = list(exclude_names) if exclude_names else None
                            if effective_excl:
                                print(f"🚫 APLICANDO exclusiones a ambos destinos: {effective_excl}")
                            else:
                                print(f"✅ Sin exclusiones - backup completo")
                                
                        self._zip_folder_encrypted(
                            srcs,
                            staging_zip,
                            exclude_subdirs=effective_excl,
                            password=ZIP_PASSWORD,
                            progress_cb=_on_zip_progress,
                            status_cb=lambda t: self.after(0, self._set_status, t),
                            cancel_event=self._cancel_backup_event,
                        )
                        
                        # Usar el mismo ZIP para ambos destinos
                        staging_zip_for_server = staging_zip
                        staging_zip_for_local = staging_zip

                _report_compress_progress(100, force=True)
                # Stop compression heartbeat now that compression is complete
                _stop_compression_heartbeat()

                # If a remote abort was requested during compression, stop here and clean up
                if getattr(self, "_cancel_backup_event", None) and self._cancel_backup_event.is_set():
                    # Stop heartbeat on cancellation
                    _stop_compression_heartbeat()
                    try:
                        self.after(0, self._set_status, "Backup aborted by remote command.")
                    except Exception:
                        pass
                    # Clean up staging files
                    try:
                        staging_zip.unlink(missing_ok=True)
                        # No separate server_zip or local_zip files to clean up
                        if db_dump_path and db_dump_path.exists():
                            db_dump_path.unlink(missing_ok=True)
                    except Exception:
                        pass
                    return

                # Agregar dump de MariaDB a los ZIPs apropiados
                if db_dump_path and db_dump_path.exists():
                    print(f"\n📦 AGREGANDO DUMP DE MARIADB")
                    print(f"📁 Archivo: {db_dump_path}")
                    print(f"💾 Tamaño: {db_dump_path.stat().st_size / 1024:.1f} KB")
                    
                    # Determinar a qué ZIPs agregar el dump
                    zips_to_update = []
                    if 'staging_zip_for_server' in locals() and want_server:
                        zips_to_update.append((staging_zip_for_server, "servidor"))
                    if 'staging_zip_for_local' in locals() and want_local:
                        zips_to_update.append((staging_zip_for_local, "local"))
                    if not zips_to_update:  # Fallback al ZIP único
                        zips_to_update.append((staging_zip, "backup"))
                    
                    # Agregar dump a cada ZIP (con verificación de duplicados)
                    processed_zips = set()  # Evitar procesar el mismo ZIP múltiples veces
                    for zip_file, zip_type in zips_to_update:
                        # Evitar duplicados si el mismo archivo ZIP se procesa múltiples veces
                        zip_path_str = str(zip_file)
                        if zip_path_str in processed_zips:
                            print(f"⚠️ ZIP {zip_type} ya procesado, saltando...")
                            continue
                        processed_zips.add(zip_path_str)
                        
                        try:
                            import pyzipper, zipfile as _zip
                            arcname = f"db/{DB_DUMP_FILENAME}"
                            print(f"📝 Agregando dump al ZIP {zip_type}: {arcname}")
                            
                            # Verificar si el archivo ya existe en el ZIP
                            file_exists_in_zip = False
                            try:
                                with pyzipper.AESZipFile(str(zip_file), mode="r") as zf_check:
                                    zf_check.pwd = ZIP_PASSWORD.encode("utf-8")
                                    existing_files = zf_check.namelist()
                                    if arcname in existing_files:
                                        print(f"⚠️ El archivo {arcname} ya existe en {zip_type}")
                                        print(f"🗑️ Eliminando entrada duplicada del ZIP...")
                                        # No podemos eliminar directamente, así que recrearemos sin el duplicado
                                        file_exists_in_zip = True
                            except Exception:
                                # ZIP no existe o no se puede leer, continuar normalmente
                                pass
                            
                            if file_exists_in_zip:
                                # Recrear ZIP sin el archivo duplicado
                                temp_zip = zip_file.parent / f"temp_{zip_file.name}"
                                try:
                                    with pyzipper.AESZipFile(str(zip_file), mode="r") as zf_old:
                                        zf_old.pwd = ZIP_PASSWORD.encode("utf-8")
                                        with pyzipper.AESZipFile(str(temp_zip), mode="w", compression=_zip.ZIP_DEFLATED, encryption=pyzipper.WZ_AES) as zf_new:
                                            zf_new.pwd = ZIP_PASSWORD.encode("utf-8")
                                            for item in zf_old.infolist():
                                                if item.filename != arcname:  # Excluir el duplicado
                                                    data = zf_old.read(item.filename)
                                                    zf_new.writestr(item, data)
                                    # Reemplazar el ZIP original
                                    temp_zip.replace(zip_file)
                                    print(f"🔄 ZIP recreado sin duplicados")
                                except Exception as cleanup_error:
                                    print(f"⚠️ Error limpiando duplicados: {cleanup_error}")
                                    if temp_zip.exists():
                                        temp_zip.unlink()
                            
                            # Agregar el archivo SQL al ZIP
                            with pyzipper.AESZipFile(
                                str(zip_file), mode="a",
                                compression=_zip.ZIP_DEFLATED,
                                encryption=pyzipper.WZ_AES
                            ) as zf:
                                zf.pwd = ZIP_PASSWORD.encode("utf-8")
                                zf.write(str(db_dump_path), arcname=arcname)
                            print(f"✅ Dump agregado al ZIP {zip_type}")
                            
                        except Exception as e:
                            print(f"❌ ERROR agregando dump al ZIP {zip_type}: {e}")
                    
                    self.after(0, self._set_status, f"MariaDB dump added to backup files")
                else:
                    if self.cfg.is_lab and self.mariadb_enable_var.get():
                        print(f"⚠️ ADVERTENCIA: MariaDB habilitado pero no hay dump")
                        print(f"   Posibles causas: Error en mysqldump o archivo no creado")
                    else:
                        print(f"💾 MariaDB backup no habilitado - saltando dump")

                upload_ok = True
                if want_local and local_dir and local_path:
                    try:
                        # Usar el ZIP apropiado para la copia local
                        src_zip_for_local = locals().get('staging_zip_for_local', staging_zip)
                        print(f"\n💾 COPIA LOCAL:")
                        print(f"   Origen: {src_zip_for_local}")
                        print(f"   Destino: {local_path}")
                        shutil.copy2(src_zip_for_local, local_path)
                        self.after(0, self._set_status, f"Local copy created: {local_path}")
                        self.after(0, self.local_copy_label.configure, {"text": str(local_path)})
                        try:
                            raw_keep = getattr(self.cfg, "keep_local_backups_count", 3)
                            keep_n = int(3 if raw_keep is None else raw_keep)
                        except Exception:
                            keep_n = 3
                        keep_n = max(0, min(20, keep_n))  # 0 means keep all
                        self._enforce_retention_by_count(local_dir, keep=keep_n)
                    except Exception as e:
                        self.after(0, self._set_status, f"✖ Error copying to local destination: {e}")

                if want_server:
                    try:
                        # Usar el ZIP apropiado para el servidor
                        src_zip_for_server = locals().get('staging_zip_for_server', staging_zip)
                        print(f"\n🌍 UPLOAD AL SERVIDOR:")
                        print(f"   Archivo: {src_zip_for_server}")
                        print(f"   Destino: {server_url}/api/upload")
                        print(f"[UPLOAD:START] Sending '{src_zip_for_server}' to {server_url}/api/upload as '{backup_filename}'")
                        self.after(0, self._set_status, "Sending backup to server…")
                        # Reset progress to 0% for the upload stage (compression finished at 100%)
                        self.after(0, self._set_progress_percent, 0)
                        self._report_upload(server_url,
                                            license_str=license_str,
                                            backup_name=backup_filename,
                                            stage="ready",
                                            percent=100,
                                            message="File ready to upload",
                                            created_at=created_at,
                                            upload_id=upload_id)
                        try:
                            from services.uploader import upload_backup
                        except Exception as ie:
                            raise RuntimeError(f"Could not import services.uploader: {ie}")

                        # Choose the appropriate ZIP for server upload
                        src_zip_for_server = locals().get('staging_zip_for_server', staging_zip)
                        # Persist inflight upload state so we can resume if app closes now
                        try:
                            self.cfg.inflight_stage = "upload"
                            self.cfg.inflight_zip_path = str(Path(src_zip_for_server).resolve())
                            self.cfg.inflight_backup_name = backup_filename
                            self.cfg.inflight_created_at = created_at.isoformat()
                            self.cfg.inflight_upload_id = upload_id
                            self.cfg.save()
                        except Exception:
                            pass
                        ok, info = upload_backup(
                            file_path=str(src_zip_for_server),
                            server_url=server_url,
                            license_str=license_str,
                            backup_name=backup_filename,
                            created_at=created_at,
                            headers=getattr(self.cfg, "server_headers", None),
                            timeout=getattr(self.cfg, "server_timeout", 120),
                            upload_id=upload_id,
                            cancel_event=getattr(self, "_cancel_backup_event", None),
                            progress_cb=lambda p: self.after(0, self._set_progress_percent, int(p)),
                        )

                        upload_ok = bool(ok)
                        if ok:
                            print(f"[UPLOAD:DONE] {info}")
                            self._report_upload(server_url,
                                                license_str=license_str,
                                                backup_name=backup_filename,
                                                stage="success",
                                                percent=100,
                                                message="Backup uploaded successfully",
                                                created_at=created_at,
                                                upload_id=upload_id)
                            self.after(0, self._set_status, "✔ Backup sent to server.")
                            # Clear inflight upload metadata
                            try:
                                self.cfg.inflight_stage = None
                                self.cfg.inflight_zip_path = None
                                self.cfg.inflight_backup_name = None
                                self.cfg.inflight_created_at = None
                                self.cfg.inflight_upload_id = None
                                self.cfg.save()
                            except Exception:
                                pass
                        else:
                            print(f"[UPLOAD:ERROR] {info}")
                            self._report_upload(server_url,
                                                license_str=license_str,
                                                backup_name=backup_filename,
                                                stage="failed",
                                                percent=0,
                                                message=str(info),
                                                created_at=created_at,
                                                upload_id=upload_id)
                            self.after(0, self._set_status, f"⚠️ Error sending to server: {info}")
                    except Exception as e:
                        upload_ok = False
                        print(f"[UPLOAD:EXCEPTION] {e}")
                        self._report_upload(server_url,
                                            license_str=license_str,
                                            backup_name=backup_filename,
                                            stage="failed",
                                            percent=0,
                                            message=str(e),
                                            created_at=created_at,
                                            upload_id=upload_id)
                        self.after(0, self._set_status, f"✖ Upload failed: {e}")
                    finally:
                        # On any outcome, if file exists we decide deletion below; but clear stage flag so resume won't double-start
                        try:
                            self.cfg.inflight_stage = None if upload_ok else "upload"  # keep stage on failure to allow retry
                            self.cfg.save()
                        except Exception:
                            pass

                try:
                    if not want_server or upload_ok:
                        # Limpiar ZIPs temporales
                        staging_zip.unlink(missing_ok=True)
                        
                        # Limpiar ZIPs adicionales si existen
                        if 'staging_zip_for_server' in locals() and staging_zip_for_server != staging_zip:
                            try:
                                staging_zip_for_server.unlink(missing_ok=True)
                                print(f"🗑️ ZIP servidor eliminado: {staging_zip_for_server}")
                            except Exception:
                                pass
                                
                        if 'staging_zip_for_local' in locals() and staging_zip_for_local != staging_zip:
                            try:
                                staging_zip_for_local.unlink(missing_ok=True)
                                print(f"🗑️ ZIP local eliminado: {staging_zip_for_local}")
                            except Exception:
                                pass
                    else:
                        self.after(0, self._set_status, f"Temporary ZIP kept for retry: {staging_zip}")
                    try:
                        if db_dump_path and db_dump_path.exists():
                            db_dump_path.unlink(missing_ok=True)
                    except Exception:
                        pass
                except Exception:
                    pass

                self.after(0, self._set_status, "✔ Backup completed.")
                self.after(0, self._set_progress_percent, 100)

            except Exception as e:
                # No popup window; log and reflect on status label only
                try:
                    print(f"[BACKUP:ERROR] {e}")
                except Exception:
                    pass
                try:
                    self.after(0, self._set_status, f"✖ Error: {e}")
                except Exception:
                    pass
            finally:
                try:
                    new_nxt = self.scheduler.next_run()
                    self.cfg.next_run_at = new_nxt.isoformat() if new_nxt else None
                    self.cfg.save()
                except Exception:
                    pass
                self.after(0, self._stop_timer)
                self.after(0, self._unlock_ui)
                self.after(0, self._refresh_next_run_label)

        threading.Thread(target=task, daemon=True).start()

    # -------- Helpers UI / Timer --------
    def _start_timer(self):
        self._task_start_ts = time.time()
        self._tick_timer()

    def _tick_timer(self):
        if self._task_start_ts is None:
            return
        elapsed = int(time.time() - self._task_start_ts)
        mm, ss = divmod(elapsed, 60)
        hh, mm = divmod(mm, 60)
        txt = f"{hh:02d}:{mm:02d}:{ss:02d}" if hh > 0 else f"{mm:02d}:{ss:02d}"
        self.elapsed_label.configure(text=txt)
        self._timer_id = self.after(1000, self._tick_timer)

    def _stop_timer(self):
        self._task_start_ts = None
        if self._timer_id:
            try: self.after_cancel(self._timer_id)
            except Exception: pass
            self._timer_id = None

    def _unlock_ui(self):
        self.is_running = False
        # Clear inflight marker on any finish/unlock
        try:
            if getattr(self.cfg, "inflight_backup", False):
                self.cfg.inflight_backup = False
                # Optional: clean auxiliary fields
                try:
                    self.cfg.inflight_mode = None
                    self.cfg.inflight_local_only = None
                except Exception:
                    pass
                self.cfg.save()
            # Remove lockfile if present
            try:
                lf = TMP_DIR / "inflight.lock"
                if lf.exists():
                    lf.unlink(missing_ok=True)
            except Exception:
                pass
        except Exception:
            pass
        # Restore Run now button text/state
        try:
            if self.start_btn:
                have = bool(self.selected_folders) and all(p.exists() for p in self.selected_folders)
                self.start_btn.configure(text="Run now", state=("normal" if have else "disabled"))
            # Restore Settings schedule panels
            try:
                if hasattr(self, "settings_panel") and self.settings_panel:
                    if hasattr(self.settings_panel, "schedule_panel") and self.settings_panel.schedule_panel:
                        self.settings_panel.schedule_panel.set_running(False)
                    if hasattr(self.settings_panel, "local_schedule_panel") and self.settings_panel.local_schedule_panel:
                        self.settings_panel.local_schedule_panel.set_running(False)
            except Exception:
                pass
        except Exception:
            pass
        if (not getattr(self.cfg, "is_lab", False)) or (not self.is_backup_tab_locked):
            self._unlock_backup_tab()
        # If there is a queued update, apply it now that backup finished
        try:
            if getattr(self, "_queued_update", None):
                print("[UPDATE] Backup finished. Applying queued update…")
                try:
                    self._set_status("Applying queued update…")
                except Exception:
                    pass
                try:
                    self.after(300, self._run_queued_update)
                except Exception:
                    self._run_queued_update()
        except Exception:
            pass

    def _set_progress_percent(self, percent: int):
        percent = max(0, min(100, int(percent)))
        if self.progress: self.progress.set(percent / 100)
        if self.percent_label: self.percent_label.configure(text=f"{percent}%")

    def _set_status(self, text: str):
        if self.status_label:
            self.status_label.configure(text=text)

    # ======== Updater: cliente ========
    def _has_pending_update(self) -> bool:
        return bool(getattr(self.cfg, "pending_update_version", None)) and bool(getattr(self.cfg, "pending_update_url", None))

    def _update_now_from_tray(self):
        # Si hay pendiente, ejecutar; si no, hacer check primero
        if self._has_pending_update():
            url = getattr(self.cfg, "pending_update_url", None)
            sha = getattr(self.cfg, "pending_update_sha256", None)
            ver = getattr(self.cfg, "pending_update_version", None)
            if url:
                self._start_update_flow(url, sha, ver)
                return
        # Sin pendiente, disparar un check
        self._check_update_background()

    def _check_update_background(self):
        print("\n" + "="*60)
        print("🔄 INICIANDO CHECK DE UPDATES")
        print("="*60)
        try:
            server_url = self.cfg.server_url.rstrip("/")
            lic = (self.cfg.lab_license or "GENERAL")
            # Versión dinámica: usa cfg.current_version si existe, si no, cae a self.app_version
            try:
                cur_cfg = (getattr(self.cfg, "current_version", None) or "").strip()
            except Exception:
                cur_cfg = ""
            cur = cur_cfg if cur_cfg else str(getattr(self, "app_version", "v1.0")).lstrip("v")
            
            print(f"📡 Server: {server_url}")
            print(f"🏷️  License: {lic}")
            print(f"🚀 Current Version: {cur}")
            print(f"🔍 Checking for updates...")
            print("="*60)
            
            info = updater_check(server_url, license_str=lic, current_version=cur, headers=getattr(self.cfg, "server_headers", None))
            if not info:
                print("❌ NO HAY UPDATES DISPONIBLES")
                print("   - El servidor no respondió con información de actualización")
                print("   - O la versión actual ya es la más reciente")
                print("="*60)
                # Reprogram next periodic check (2 minutos para testing)
                print(f"⏰ Próximo check de updates en 2 minutos...")
                try: self.after(2*60*1000, self._check_update_background)  # 2 minutos
                except Exception: pass
                return
            else:
                print("✅ UPDATE DISPONIBLE!")
                print("="*60)
                print(f"🚀 Nueva Versión: {info.version}")
                print(f"📦 URL Descarga: {info.url}")
                print(f"🔒 SHA256: {info.sha256 or 'No proporcionado'}")
                print(f"⚠️  Obligatorio: {'SÍ' if info.mandatory else 'NO'}")
                print(f"📝 Notas: {info.notes or 'Sin notas'}")
                print("="*60)
            # Comparar versiones simples (string); si difiere, iniciar update automáticamente
            new_ver = str(info.version).lstrip("v")
            if new_ver and (new_ver != cur):
                print(f"🚀 INICIANDO UPDATE AUTOMÁTICO v{new_ver}")
                print(f"📦 Descargando desde: {info.url}")
                
                # Guardar como pendiente por si falla
                self.cfg.pending_update_version = info.version
                self.cfg.pending_update_url = info.url
                self.cfg.pending_update_sha256 = info.sha256
                self.cfg.save()
                
                try:
                    self._set_status(f"Updating to v{new_ver}...")
                except Exception:
                    pass
                
                # Iniciar el flujo de update automáticamente
                print(f"🔄 Ejecutando update automático...")
                self._start_update_flow(info.url, info.sha256, info.version)
                return  # No programar próximo check si estamos actualizando
            else:
                print("[UPDATE] Server responded but version is same; no action.")
            # Reprogram next periodic check (2 minutos para testing)
            print(f"⏰ Próximo check de updates en 2 minutos...")
            try: self.after(2*60*1000, self._check_update_background)  # 2 minutos
            except Exception: pass
        except Exception as e:
            print(f"❌ ERROR EN CHECK DE UPDATES: {e}")
            print("="*60)

    def _handle_remote_update(self, meta: dict):
        try:
            url = (meta.get("url") or "").strip()
            ver = (meta.get("version") or meta.get("ver") or "").strip()
            sha = (meta.get("sha256") or meta.get("sha") or None)
            if not url:
                print("[UPDATE] Remote update command missing URL; ignoring.")
                return
            # Persist as pending and start
            self.cfg.pending_update_version = ver or None
            self.cfg.pending_update_url = url
            self.cfg.pending_update_sha256 = sha or None
            self.cfg.save()
            print(f"[UPDATE] Remote update command received → version='{ver}', url='{url}', sha256_present={bool(sha)}")
            self._start_update_flow(url, sha, ver)
        except Exception:
            pass

    def _start_update_flow(self, url: str, sha256: str | None, version: str | None):
        print("\n" + "="*60)
        print("📦 INICIANDO DESCARGA E INSTALACIÓN DE UPDATE")
        print("="*60)
        print(f"🚀 Versión: {version or 'Desconocida'}")
        print(f"📡 URL: {url}")
        print(f"🔒 SHA256: {'Verificará' if sha256 else 'No verificar'}")
        print("="*60)
        # Defer installation if a backup is currently running
        try:
            if bool(getattr(self, 'is_running', False)):
                self._queued_update = (url, sha256, version)
                try:
                    self._set_status("Update queued. It will be applied after the current backup finishes.")
                except Exception:
                    pass
                print("[UPDATE] Backup active; update has been queued for after completion.")
                return
        except Exception:
            pass
        try:
            self._set_status("Downloading update…")
        except Exception:
            pass
        try:
            TMP_DIR.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        installer_path = TMP_DIR / "TekproBackup-Setup-latest.exe"
        def _dl():
            print(f"📥 Descargando installer desde: {url}")
            print(f"💾 Guardando en: {installer_path}")
            p = updater_download(url, installer_path, headers=getattr(self.cfg, "server_headers", None), timeout=(10, 120), progress_cb=lambda pct: self.after(0, self._set_progress_percent, pct))
            if not p or (not p.exists()):
                print(f"❌ DESCARGA FALLIDA: Archivo no encontrado en {installer_path}")
                self.after(0, self._set_status, "✖ Update download failed.")
                return
            # Verify SHA-256 if provided
            ok_hash = True
            if sha256:
                try:
                    from services.updater import sha256_file
                    calc = sha256_file(p)
                    print(f"[UPDATE] SHA-256 local={calc} expected={sha256}")
                    ok_hash = (calc.lower() == str(sha256).lower())
                except Exception:
                    print("[UPDATE] Error calculating SHA-256 for installer.", file=sys.stderr)
                    ok_hash = False
            if not ok_hash:
                print("[UPDATE] Integrity check failed (SHA-256 mismatch).")
                self.after(0, self._set_status, "✖ Update integrity check failed.")
                return
            # Launch the installer now (returns PID) and then schedule restart waiting for it
            pid = updater_run_installer(p)
            if pid:
                print(f"[UPDATE] Installer launched successfully (pid={pid}). Scheduling relaunch and exiting…")
                try:
                    # Spawn helper that waits for the installer to finish and then relaunches the app
                    self._restart_app(wait_for_installed=True, wait_pid=int(pid))
                except Exception:
                    pass
                try:
                    self._set_status("Updater launched. The app will close…")
                except Exception:
                    pass
                # Clear pending fields
                try:
                    self.cfg.pending_update_version = None
                    self.cfg.pending_update_url = None
                    self.cfg.pending_update_sha256 = None
                    # Dejar señal de versión para el próximo arranque
                    try:
                        ver_norm = (version or "").lstrip("v")
                        if not ver_norm:
                            # fallback a lo que hubiese en pending
                            ver_norm = (getattr(self.cfg, "current_version", None) or "").lstrip("v")
                        if ver_norm:
                            self.cfg.updated_to = ver_norm
                    except Exception:
                        pass
                    self.cfg.save()
                except Exception:
                    pass
                # Quit app to allow installer to replace files
                self.after(800, self._quit_app)
            else:
                print("[UPDATE] Failed to launch installer.")
                self.after(0, self._set_status, "✖ Could not launch installer.")
        threading.Thread(target=_dl, daemon=True).start()

    def _run_queued_update(self):
        """If an update was queued while a backup was running, run it now."""
        try:
            q = getattr(self, "_queued_update", None)
            if not q:
                return
            url, sha, ver = q
            # Clear queue before starting to avoid re-queuing loops
            self._queued_update = None
            print(f"[UPDATE] Running queued update → url='{url}', version='{ver}'")
            self._start_update_flow(url, sha, ver)
        except Exception:
            pass

    def abort_backup(self, reason: str = "Remote abort"):
        """Cooperatively abort the current backup if running.

        Sets a cancellation flag checked during compression and upload. The running
        task will clean up staging files and exit. This does not forcibly kill
        external processes like mysqldump.
        """
        try:
            if not getattr(self, "is_running", False):
                print("[ABORT] No backup is running; abort ignored.")
                return
            if hasattr(self, "_cancel_backup_event"):
                self._cancel_backup_event.set()
            print(f"[ABORT] Abort requested. reason='{reason}'")
            try:
                self._set_status("Aborting current backup…")
            except Exception:
                pass
        except Exception:
            pass

    def _set_status_colored(self, text: str, color: str):
        if self.status_label:
            try:
                self.status_label.configure(text=text, text_color=color)
            except Exception:
                self.status_label.configure(text=text)

    def open_backups_dir(self):
        from core.config import appdata_dir
        dest = (self.local_dest_entry.get() or "").strip() if self.use_local_var.get() else str(appdata_dir() / "backups")
        path = Path(dest)
        path.mkdir(parents=True, exist_ok=True)
        os.startfile(str(path))

    # -------- Bandeja / Ventana --------
    def _on_close(self):
        # Guardar estado de lock al salir
        try:
            self.cfg.ui_locked = bool(self.is_backup_tab_locked) if getattr(self.cfg, "is_lab", False) else False
            self.cfg.save()
        except Exception:
            pass

        if self.cfg.minimize_to_tray:
            self.withdraw()
        else:
            self._quit_app()

    def _show_window(self):
        try:
            self.deiconify()
            self.after(50, self.lift)
        except Exception:
            pass

    def _quit_app(self):
        # Aggressive cleanup on app quit to avoid leaving broken staging files
        try:
            self._cleanup_temp_artifacts(aggressive=True)
        except Exception:
            pass
        try:
            self._stop_presence_heartbeat()
        except Exception:
            pass
        try:
            if self.tray: self.tray.stop()
        except Exception:
            pass
        try:
            self.scheduler.shutdown()
        except Exception:
            pass
        self.destroy()

    def _restart_app(self, *, wait_for_installed: bool = False, delay_seconds: int = 2, and_quit: bool = False, wait_pid: int | None = None):
        """Schedule a safe app restart using a detached PowerShell helper.

        - wait_for_installed: if True, wait up to ~120s for the installed EXE to appear (post-update).
        - delay_seconds: extra sleep before trying to launch.
        - and_quit: if True, quit the current app after scheduling the relaunch.
        - wait_pid: optional installer PID to wait for before attempting restart.
        """
        try:
            import sys as _sys
            # Preferred installed path (per-user) as defined in installer.iss
            try:
                local_appdata = os.environ.get('LOCALAPPDATA') or ''
            except Exception:
                local_appdata = ''
            installed_exe = os.path.join(local_appdata, 'TekproBackup', 'TekproBackup.exe') if local_appdata else None

            # Pick an exe to launch
            exe_path = None
            if getattr(_sys, 'frozen', False):
                # When packaged, prefer the final installed path to avoid pointing to temp copies
                exe_path = installed_exe if installed_exe and os.path.exists(installed_exe) else _sys.executable
            else:
                # Dev mode: try installed first, fallback to local dist build
                fallback_dev = str((BASE_DIR / 'dist' / 'TekproBackup.exe'))
                exe_path = installed_exe if installed_exe and os.path.exists(installed_exe) else fallback_dev

            if not exe_path:
                return False

            # Build PowerShell command
            # It optionally waits for the installed exe to exist, then retries Start-Process multiple times.
            wait_part = (
                "$deadline=(Get-Date).AddSeconds(120); "
                "while(-not (Test-Path $exe) -and (Get-Date) -lt $deadline){ Start-Sleep -Seconds 2 }; "
            ) if wait_for_installed else ""

            try:
                # Add optional --minimized if user prefers tray on startup
                arg_flag = "--minimized" if bool(getattr(self.cfg, 'minimize_to_tray', False)) else ""
            except Exception:
                arg_flag = ""
            # Convenience tail with preceding space when arg_flag present
            arg_tail = (" " + arg_flag) if arg_flag else ""

            wait_pid_part = ""
            if isinstance(wait_pid, int) and wait_pid > 0:
                wait_pid_part = f"$pidToWait={int(wait_pid)}; try {{ Wait-Process -Id $pidToWait -ErrorAction SilentlyContinue }} catch {{ }}; "

            # Always wait for this process to exit before relaunch to avoid racing single-instance lock
            try:
                self_pid_part = f"$selfPid={os.getpid()}; try {{ Wait-Process -Id $selfPid -ErrorAction SilentlyContinue }} catch {{ }}; "
            except Exception:
                self_pid_part = ""

            # Build a robust PowerShell script
            arg_list_ps = f"$argList=@(); if ('{arg_flag}'.Trim()) {{ $argList=@('{arg_flag}'.Trim()) }}; "
            self_wait_loop = (
                "try { while(Get-Process -Id $selfPid -ErrorAction SilentlyContinue) { Start-Sleep -Milliseconds 200 } } catch { } ; "
                if self_pid_part else ""
            )
            ps_cmd = (
                f"$exe=\"{exe_path}\"; $dir=Split-Path $exe; "
                f"{wait_pid_part}{self_pid_part}{self_wait_loop}{wait_part}{arg_list_ps}"
                f"Start-Sleep -Seconds {max(0, int(delay_seconds))}; "
                f"for($i=0; $i -lt 40; $i++) {{ try {{ Start-Process -FilePath $exe -WorkingDirectory $dir -ArgumentList $argList -ErrorAction Stop; break }} catch {{ Start-Sleep -Seconds 3 }} }}"
            )
            try:
                print(f"[UPDATE] Scheduling auto-relaunch via PowerShell → {exe_path}")
                show = (os.environ.get('TEKPRO_SHOW_RELAUNCHER') == '1' or getattr(self.cfg, 'debug_show_relauncher', False))
                print(f"[UPDATE] Relauncher visibility: {'shown' if show else 'hidden'} (set debug_show_relauncher=true or TEKPRO_SHOW_RELAUNCHER=1 to show)")
                pwsh_args = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass']
                if not show:
                    pwsh_args += ['-WindowStyle', 'Hidden']
                pwsh_args += ['-Command', ps_cmd]
                # Ensure no window flashes when launching helper
                creationflags = 0
                try:
                    if hasattr(subprocess, 'CREATE_NO_WINDOW'):
                        creationflags |= subprocess.CREATE_NO_WINDOW
                except Exception:
                    pass
                if hasattr(subprocess, 'DETACHED_PROCESS'):
                    creationflags |= subprocess.DETACHED_PROCESS
                startupinfo = None
                if os.name == 'nt':
                    try:
                        startupinfo = subprocess.STARTUPINFO()
                        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                        startupinfo.wShowWindow = 0
                    except Exception:
                        startupinfo = None
                subprocess.Popen(
                    pwsh_args,
                    close_fds=True,
                    creationflags=creationflags,
                    startupinfo=startupinfo
                )
                print("[UPDATE] Auto-relaunch PowerShell helper started (hidden)")
            except Exception as e:
                print(f"[UPDATE] PowerShell relauncher failed: {e}")

            # cmd.exe fallback (independent of PowerShell) → disabled unless debug flag is true
            if bool(getattr(self.cfg, 'debug_extra_relaunchers', False)):
                try:
                    cmd_delay = max(5, int(delay_seconds))
                    # Suppress output to avoid 'Waiting for X seconds' text if window is shown
                    cmd_line = f'cmd /c timeout /t {cmd_delay} /nobreak >nul 2>&1 & start "" "{exe_path}"{arg_tail}'
                    creationflags2 = 0
                    try:
                        if hasattr(subprocess, 'CREATE_NO_WINDOW'):
                            creationflags2 |= subprocess.CREATE_NO_WINDOW
                    except Exception:
                        pass
                    if hasattr(subprocess, 'DETACHED_PROCESS'):
                        creationflags2 |= subprocess.DETACHED_PROCESS
                    startupinfo2 = None
                    if os.name == 'nt':
                        try:
                            startupinfo2 = subprocess.STARTUPINFO()
                            startupinfo2.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                            startupinfo2.wShowWindow = 0
                        except Exception:
                            startupinfo2 = None
                    subprocess.Popen(
                        cmd_line,
                        shell=True,
                        close_fds=True,
                        creationflags=creationflags2,
                        startupinfo=startupinfo2
                    )
                    print(f"[UPDATE] cmd.exe fallback scheduled (hidden): {cmd_line}")
                except Exception as e:
                    print(f"[UPDATE] cmd.exe fallback failed: {e}")
            else:
                print("[UPDATE] cmd.exe fallback disabled (debug_extra_relaunchers=false)")

            # RunOnce fallback (launch on next sign-in) – run reg.exe hidden; launch EXE directly (no cmd/start)
            try:
                runonce_key = r"HKCU\Software\Microsoft\Windows\CurrentVersion\RunOnce"
                runonce_cmd = f'"{exe_path}"{arg_tail}'.strip()
                si3 = None
                try:
                    si3 = subprocess.STARTUPINFO()
                    si3.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                    si3.wShowWindow = 0
                except Exception:
                    si3 = None
                cf3 = 0
                try:
                    if hasattr(subprocess, 'CREATE_NO_WINDOW'):
                        cf3 |= subprocess.CREATE_NO_WINDOW
                    if hasattr(subprocess, 'DETACHED_PROCESS'):
                        cf3 |= subprocess.DETACHED_PROCESS
                except Exception:
                    pass
                rc = subprocess.run(
                    ['reg', 'add', runonce_key, '/v', 'TekproBackup', '/d', runonce_cmd, '/f'],
                    capture_output=True, text=True, startupinfo=si3, creationflags=cf3
                )
                print(f"[UPDATE] RunOnce fallback set (rc={rc.returncode}) cmd={runonce_cmd}")
            except Exception as e:
                print(f"[UPDATE] RunOnce fallback failed: {e}")

            # Scheduled task fallback (hidden) → always create as last resort
            try:
                from datetime import datetime, timedelta
                run_at = (datetime.now() + timedelta(seconds=60)).strftime('%H:%M')
                task_name = 'TekproBackup_Restart'
                tr = f'"{exe_path}"{arg_tail}'.strip()
                create_cmd = ['schtasks', '/Create', '/TN', task_name, '/TR', tr, '/SC', 'ONCE', '/ST', run_at, '/F', '/RL', 'LIMITED', '/IT']
                si4 = None
                try:
                    si4 = subprocess.STARTUPINFO()
                    si4.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                    si4.wShowWindow = 0
                except Exception:
                    si4 = None
                cf4 = 0
                try:
                    if hasattr(subprocess, 'CREATE_NO_WINDOW'):
                        cf4 |= subprocess.CREATE_NO_WINDOW
                    if hasattr(subprocess, 'DETACHED_PROCESS'):
                        cf4 |= subprocess.DETACHED_PROCESS
                except Exception:
                    pass
                rc1 = subprocess.run(create_cmd, capture_output=True, text=True, startupinfo=si4, creationflags=cf4)
                print(f"[UPDATE] Scheduled task created (rc={rc1.returncode}) time={run_at} cmd={tr}")
                # Try to run immediately as well
                rc2 = subprocess.run(['schtasks', '/Run', '/TN', task_name], capture_output=True, text=True, startupinfo=si4, creationflags=cf4)
                print(f"[UPDATE] Scheduled task run invoked (rc={rc2.returncode})")
            except Exception as e:
                print(f"[UPDATE] Scheduled task fallback failed: {e}")

            if and_quit:
                try:
                    self.after(500, self._quit_app)
                except Exception:
                    self._quit_app()
            return True
        except Exception:
            return False

    # ---------- utilidades UI ----------
    def _update_license_badge(self):
        if not self.license_badge:
            return
        etiqueta = "License" if self.cfg.is_lab else "Name"
        valor = self.cfg.lab_license or "—"
        if valor != "—":
            self.license_badge.configure(
                text=f"{etiqueta}: {valor}",
                fg_color=Theme.SUCCESS_BG, text_color=Theme.SUCCESS_TEXT
            )
        else:
            self.license_badge.configure(
                text=f"{etiqueta}: —",
                fg_color=Theme.BADGE_BG, text_color=Theme.BADGE_TEXT
            )

    def _apply_config_to_main_ui(self):
        """Load persisted configuration into the UI on startup."""
        # Precargar desde config si existen last_sources
        try:
            cfg_sources = list(getattr(self.cfg, "last_sources", []) or [])
        except Exception:
            cfg_sources = []
        if cfg_sources:
            self.selected_folders = [Path(p) for p in cfg_sources if p]
        # Indicador de cantidad y render de lista
        self._refresh_folders_ui()

        # Cargar destino local en el entry
        from core.config import appdata_dir
        default_local = self.cfg.local_dest or str(appdata_dir() / "backups")
        if self.local_dest_entry:
            self._set_local_dest_entry(default_local, source="load")

        # Badges y visibilidad inicial
        self._update_license_badge()
        self._toggle_local_ui()

        self._refresh_lab_filters_visibility()
        self._refresh_lab_db_visibility()
        if self.cfg.is_lab and getattr(self, "exclude_list_frame", None):
            # Build subfolder filters without triggering saves (only if legacy frame exists)
            self._populate_exclude_list()
        else:
            # Sync general exclusions checkbox on load
            try:
                exmap0 = self._get_general_exclusions_map()
                if hasattr(self, "general_excl_var") and self.general_excl_var is not None:
                    self.general_excl_var.set(any(bool(v) for v in exmap0.values()))
            except Exception:
                pass
        # Aplicar restricciones de modo a la UI inicial
        self._apply_mode_restrictions()

        # Startup log: local backups retention setting
        try:
            raw_keep = getattr(self.cfg, "keep_local_backups_count", 3)
            keep_n = int(3 if raw_keep is None else raw_keep)
            keep_n = max(0, min(20, keep_n))
            txt = "All" if keep_n == 0 else str(keep_n)
            pass
        except Exception:
            pass

    # ---------- Filtros lab ----------
    def _refresh_lab_filters_visibility(self):
        # Legacy Lab block is removed in the new design. Guard all calls.
        if not getattr(self, "lab_filters_block", None):
            return
        try:
            if self.cfg.is_lab:
                self.lab_filters_block.grid()
            else:
                self.lab_filters_block.grid_remove()
        except Exception:
            pass
        # Guard child widgets presence as well
        try:
            if getattr(self, "backup_all_var", None) is not None and self.backup_all_var.get():
                if getattr(self, "exclude_list_frame", None):
                    self.exclude_list_frame.grid_remove()
                if getattr(self, "excluded_count_label", None):
                    self.excluded_count_label.grid_remove()
            else:
                if getattr(self, "exclude_list_frame", None):
                    self.exclude_list_frame.grid()
                if getattr(self, "excluded_count_label", None):
                    self.excluded_count_label.grid()
        except Exception:
            pass

    def _on_toggle_backup_all(self):
        self._refresh_lab_filters_visibility()
        self._after_change_config()

    def _populate_exclude_list(self):
        """🔥 FUNCIÓN ARREGLADA - Ya no depende de exclude_list_frame"""
        print(f"\n" + "="*50)
        print(f"📋 CREANDO LISTA DE EXCLUSIONES (LAB MODE)")
        print(f"="*50)
        
        # SOLUCIÓN DIRECTA: Crear exclusiones sin UI visual
        self._create_lab_exclusions_ui()
        print(f"="*50 + "\n")

    def _on_toggle_exclude(self, name: str, var: ctk.BooleanVar, card: ctk.CTkFrame):
        print(f"\n🔄 _on_toggle_exclude llamado para: '{name}'")
        # Visual: red when excluded, default when included
        is_excluded = bool(var.get())
        print(f"🔍 Estado del checkbox: {is_excluded}")
        try:
            if is_excluded:
                card.configure(fg_color="#FEE2E2")
            else:
                card.configure(fg_color=Theme.CARD)
        except Exception:
            pass
        
        # Debug log para mostrar qué se está marcando/desmarcando
        if is_excluded:
            print(f"\n🟥 MARCADO para exclusión: '{name}'")
            print(f"🚫 Esta carpeta NO se incluirá en futuros backups")
        else:
            print(f"\n🟩 DESMARCADO: '{name}'")
            print(f"✅ Esta carpeta SÍ se incluirá en futuros backups")
        
        # Mostrar lista actualizada de exclusiones
        current_excluded = self._current_excluded_names()
        if current_excluded:
            print(f"📋 Lista actual de exclusiones: {current_excluded}")
            # Recrear lista después de cada cambio
            self._recreate_exclusions_list(set(current_excluded))
        else:
            print(f"📋 No hay carpetas marcadas para exclusión")
        print()
        
        # Persist and update counter
        self._after_change_config()
        self._update_excluded_count_label()

    def _exclude_all(self):
        print(f"\n🚫🚫 EXCLUYENDO TODAS las carpetas 🚫🚫")
        folder_names = list(self.exclude_vars.keys())
        print(f"📁 Carpetas que se van a excluir: {folder_names}")
        
        for v in self.exclude_vars.values():
            v.set(True)
        self._after_change_config()
        # Apply red to all cards and refresh counter
        try:
            for name, card in self.exclude_cards.items():
                card.configure(fg_color="#FEE2E2")
        except Exception:
            pass
        
        print(f"✅ Todas las carpetas marcadas para exclusión")
        print(f"📋 Total excluidas: {len(folder_names)}\n")
        self._update_excluded_count_label()

    def _clear_exclusions(self):
        print(f"\n✅✅ LIMPIANDO TODAS las exclusiones ✅✅")
        folder_names = list(self.exclude_vars.keys())
        print(f"📁 Carpetas que se van a incluir: {folder_names}")
        
        for v in self.exclude_vars.values():
            v.set(False)
        self._after_change_config()
        # Revert color to default and refresh counter
        try:
            for name, card in self.exclude_cards.items():
                card.configure(fg_color=Theme.CARD)
        except Exception:
            pass
        
        print(f"✅ Todas las exclusiones eliminadas")
        print(f"📋 Ahora se incluirán todas las carpetas en el backup")
        print(f"📁 Total incluidas: {len(folder_names)}\n")
        self._update_excluded_count_label()

    def _create_lab_exclusions_ui(self):
        """🔥 CREA EXCLUSIONES PARA LAB MODE (SIN UI VISUAL)"""
        print(f"🔨 Inicializando sistema de exclusiones...")
        
        # Verificar carpeta seleccionada
        if not self.selected_folder or not self.selected_folder.exists():
            print(f"⚠️ ERROR: No hay carpeta seleccionada")
            return
            
        # Obtener subcarpetas
        try:
            subdirs = [p.name for p in self.selected_folder.iterdir() if p.is_dir()]
        except Exception:
            subdirs = []
        subdirs.sort(key=str.lower)
        
        if not subdirs:
            print(f"📁 No hay subcarpetas - exclusiones no necesarias")
            self.exclude_vars = {}
            return
            
        print(f"📁 Subcarpetas: {subdirs}")
        
        # Crear checkboxes virtuales
        self.exclude_vars = {}
        last_excluded = set(getattr(self.cfg, "last_excluded_subdirs", []))
        
        for name in subdirs:
            is_excluded = name in last_excluded
            var = ctk.BooleanVar(value=is_excluded)
            self.exclude_vars[name] = var
            status = "🟥 EXCLUIDO" if is_excluded else "🟩 INCLUIDO"
            print(f"   {status}: {name}")
            
        print(f"✅ Sistema creado: {len(subdirs)} carpetas, {len(last_excluded)} excluidas")
        
        # Instrucciones de prueba
        if subdirs:
            print(f"\n🎮 PARA PROBAR (ejecuta en consola):")
            print(f"   app._test_toggle_exclude('{subdirs[0]}')")
            print(f"   app._test_exclude_all()")
            print(f"   app._test_clear_all()")
        print()
        
    def _recreate_exclusions_list(self, exclude_names: set):
        """Recrea y valida la lista de exclusiones durante el backup"""
        print(f"\n🔄 RECREANDO LISTA DE EXCLUSIONES:")
        print(f"📥 Exclusiones recibidas: {list(exclude_names)}")
        
        # Validar que las exclusiones existen en la carpeta actual
        if self.selected_folders:
            current_folder = self.selected_folders[0]
            if current_folder.exists():
                actual_subdirs = [d.name for d in current_folder.iterdir() if d.is_dir()]
                print(f"📁 Subcarpetas reales encontradas: {actual_subdirs}")
                
                # Filtrar exclusiones que realmente existen
                valid_exclusions = [name for name in exclude_names if name in actual_subdirs]
                invalid_exclusions = [name for name in exclude_names if name not in actual_subdirs]
                
                if valid_exclusions:
                    print(f"✅ Exclusiones válidas: {valid_exclusions}")
                if invalid_exclusions:
                    print(f"⚠️ Exclusiones inválidas (carpetas no encontradas): {invalid_exclusions}")
                
                # Actualizar la configuración con exclusiones válidas
                try:
                    self.cfg.last_excluded_subdirs = valid_exclusions
                    self.cfg.save()
                    print(f"💾 Lista de exclusiones actualizada en configuración")
                except Exception as e:
                    print(f"❌ Error guardando exclusiones: {e}")
            else:
                print(f"❌ Carpeta seleccionada no existe: {current_folder}")
        else:
            print(f"❌ No hay carpeta seleccionada")
        
        print(f"🔄 Lista de exclusiones recreada exitosamente\n")

    def _current_excluded_names(self) -> list[str]:
        out = []
        for name, var in self.exclude_vars.items():
            try:
                if bool(var.get()):
                    out.append(name)
            except Exception:
                pass
        return out

    def _test_toggle_exclude(self, folder_name: str):
        """Función de prueba para simular click en checkbox."""
        if folder_name in self.exclude_vars:
            var = self.exclude_vars[folder_name]
            # Cambiar el estado
            var.set(not var.get())
            # Simular el evento de toggle
            self._on_toggle_exclude(folder_name, var, None)
        else:
            print(f"❌ Carpeta '{folder_name}' no encontrada")
            
    def _test_exclude_all(self):
        """Función de prueba para marcar todas las exclusiones."""
        self._exclude_all()
        
    def _test_clear_all(self):
        """Función de prueba para limpiar todas las exclusiones."""
        self._clear_exclusions()

    def _update_excluded_count_label(self):
        if not hasattr(self, "excluded_count_label") or not self.excluded_count_label:
            return
        try:
            cnt = len([1 for v in self.exclude_vars.values() if bool(v.get())])
            self.excluded_count_label.configure(text=f"Folders excluded from backup: {cnt}")
        except Exception:
            pass

    # ---------- MariaDB helpers ----------
    def _refresh_lab_db_visibility(self):
        if self.cfg.is_lab:
            self.lab_db_block.grid()
        else:
            self.lab_db_block.grid_remove()

        state = "normal" if self.mariadb_enable_var.get() else "disabled"
        if self.mariadb_path_entry:
            self.mariadb_path_entry.configure(state=state)
        if self.mariadb_browse_btn:
            self.mariadb_browse_btn.configure(state=state)

    def _on_toggle_mariadb(self):
        self._refresh_lab_db_visibility()
        self._after_change_config()
        # Enviar un ping de presencia inmediato con el estado actualizado de MariaDB
        # Logs siempre visibles - FUERA del try/except
        print(f"\n🔄 PRESENCE PING INMEDIATO (MariaDB toggle)")
        
        try:
            server_url = self.cfg.server_url.rstrip("/")
            license_str = (self.cfg.lab_license or "GENERAL")
            
            print(f"📡 URL: {server_url}/api/presence/ping")
            print(f"🏷️  License: {license_str}")
            
            if server_url:
                url = f"{server_url}/api/presence/ping"
                try:
                    enabled = bool(self.mariadb_enable_var.get())
                except Exception:
                    enabled = bool(getattr(self.cfg, "mariadb_enabled", False))
                
                print(f"💾 MariaDB: {'✅ ENABLED' if enabled else '❌ DISABLED'}")
                
                # Usar helper para construir payload robusto
                payload = self._build_presence_payload()
                print(f"📦 Payload: {payload}")
                
                response = self.http.post(url, json=payload, timeout=(3.0, 5.0))
                print(f"✅ Response: {response.status_code}")
                if response.status_code != 200:
                    print(f"⚠️  Response body: {response.text[:200]}")
            else:
                print(f"❌ No server URL configured")
                
        except Exception as e:
            print(f"❌ MARIADB TOGGLE PING ERROR: {e}")
        # Si se habilita, ejecutar una prueba rápida de conexión usando la config de Settings
        if self.mariadb_enable_var.get():
            def run_test():
                try:
                    from pathlib import Path as _P
                    import subprocess as _sub
                    host = getattr(self.cfg, 'db_host', '127.0.0.1')
                    port = int(getattr(self.cfg, 'db_port', 3306) or 3306)
                    user = getattr(self.cfg, 'db_user', 'root') or 'root'
                    pwd  = getattr(self.cfg, 'db_password', '') or ''
                    dbn  = getattr(self.cfg, 'db_name', 'tekpro') or 'tekpro'
                    binp = (getattr(self.cfg, 'mariadb_bin', '') or '').strip()
                    mysql_exe = str(_P(binp) / 'mysql.exe') if binp else None
                    ok = False
                    if mysql_exe and _P(mysql_exe).exists():
                        try:
                            cmd = [
                                mysql_exe,
                                f"--host={host}", f"--port={port}", f"--user={user}", f"--password={pwd}",
                                "--connect-timeout=5", "-e", "SELECT 1;", dbn,
                            ]
                            proc = _sub.run(cmd, capture_output=True, text=True, timeout=8)
                            ok = (proc.returncode == 0)
                        except Exception:
                            ok = False
                    # Feedback en UI (verde/rojo)
                    if ok:
                        self.after(0, lambda: self._set_status_colored("MariaDB: Connection success", Theme.SUCCESS_TEXT))
                    else:
                        self.after(0, lambda: self._set_status_colored("MariaDB: Connection failed. Check the Settings.", "#ef4444"))
                except Exception:
                    self.after(0, lambda: self._set_status_colored("MariaDB: Connection failed. Check the Settings.", "#ef4444"))
            threading.Thread(target=run_test, daemon=True).start()

    def _browse_mariadb_bin(self):
        d = filedialog.askdirectory(title="Selecciona la carpeta 'bin' de MariaDB (contiene mysqldump.exe)")
        if d:
            self.mariadb_path_entry.delete(0, "end")
            self.mariadb_path_entry.insert(0, d)
            self._after_change_config()

    def _maybe_fill_mariadb_guess(self):
        # Solo llenar si el campo está vacío y no hay valor guardado
        current_value = ""
        if self.mariadb_path_entry:
            current_value = (self.mariadb_path_entry.get() or "").strip()
        
        saved_value = (getattr(self.cfg, "mariadb_bin", None) or "").strip()
        
        # Si hay valor guardado, usarlo (sin sobrescribir si ya está correcto)
        if saved_value:
            if self.mariadb_path_entry and current_value != saved_value:
                self.mariadb_path_entry.delete(0, "end")
                self.mariadb_path_entry.insert(0, saved_value)
            return
            
        # Solo auto-detectar si no hay valor guardado Y el campo está vacío
        if not current_value:
            guess = self._detect_mariadb_bin()
            if guess and self.mariadb_path_entry:
                self.mariadb_path_entry.delete(0, "end")
                self.mariadb_path_entry.insert(0, str(guess))

    def _detect_mariadb_bin(self) -> Path | None:
        default = Path(r"C:\Program Files") / "MariaDB 11.6" / "bin"
        if (default / "mysqldump.exe").exists():
            return default
        pf = Path(r"C:\Program Files")
        try:
            for p in pf.glob("MariaDB*"):
                candidate = p / "bin"
                if (candidate / "mysqldump.exe").exists():
                    return candidate
        except Exception:
            pass
        return None

    def _cleanup_duplicate_sql_files(self, tmp_dir: Path, target_path: Path) -> None:
        """
        Limpia archivos SQL duplicados o antiguos en el directorio temporal.
        Busca archivos .sql existentes y los elimina para evitar conflictos.
        """
        try:
            print(f"\n🧹 VERIFICANDO ARCHIVOS SQL DUPLICADOS")
            print(f"🔍 Buscando archivos .sql en: {tmp_dir}")
            
            # Buscar todos los archivos .sql en el directorio temporal
            sql_files = list(tmp_dir.glob("*.sql"))
            
            if not sql_files:
                print(f"✅ No se encontraron archivos SQL previos")
                return
            
            print(f"📋 Archivos SQL encontrados: {len(sql_files)}")
            
            for sql_file in sql_files:
                try:
                    # Obtener información del archivo
                    stat_info = sql_file.stat()
                    size_kb = stat_info.st_size / 1024
                    modified_time = datetime.fromtimestamp(stat_info.st_mtime)
                    
                    print(f"📄 Archivo: {sql_file.name}")
                    print(f"   📏 Tamaño: {size_kb:.1f} KB")
                    print(f"   📅 Modificado: {modified_time.strftime('%Y-%m-%d %H:%M:%S')}")
                    
                    # Eliminar el archivo
                    sql_file.unlink()
                    print(f"   🗑️ Eliminado exitosamente")
                    
                except Exception as e:
                    print(f"   ⚠️ Error al eliminar {sql_file.name}: {e}")
                    
            print(f"✅ Limpieza de archivos SQL completada")
            
        except Exception as e:
            print(f"⚠️ Error durante limpieza de archivos SQL: {e}")
            # No es crítico, continúa con el backup

    def _verify_sql_dump_integrity(self, tmp_dir: Path, expected_path: Path) -> None:
        """
        Verifica la integridad del dump SQL y detecta archivos duplicados o problemáticos.
        """
        try:
            print(f"\n🔍 VERIFICANDO INTEGRIDAD DEL DUMP SQL")
            
            # Buscar todos los archivos .sql en el directorio temporal
            sql_files = list(tmp_dir.glob("*.sql"))
            
            print(f"📋 Archivos SQL encontrados después del dump: {len(sql_files)}")
            
            if len(sql_files) == 0:
                print(f"❌ ERROR: No se encontró ningún archivo SQL después del dump")
                return
            
            if len(sql_files) > 1:
                print(f"⚠️ ADVERTENCIA: Se encontraron múltiples archivos SQL:")
                for sql_file in sql_files:
                    size_kb = sql_file.stat().st_size / 1024
                    print(f"   📄 {sql_file.name} ({size_kb:.1f} KB)")
                
                # Mantener solo el archivo esperado, eliminar duplicados
                for sql_file in sql_files:
                    if sql_file != expected_path:
                        try:
                            print(f"   🗑️ Eliminando duplicado: {sql_file.name}")
                            sql_file.unlink()
                        except Exception as e:
                            print(f"   ⚠️ Error al eliminar {sql_file.name}: {e}")
            
            # Verificar que el archivo esperado existe y tiene contenido
            if expected_path.exists():
                size_bytes = expected_path.stat().st_size
                size_kb = size_bytes / 1024
                
                if size_bytes == 0:
                    print(f"❌ ERROR: El archivo SQL está vacío")
                elif size_bytes < 100:  # Menos de 100 bytes es sospechoso
                    print(f"⚠️ ADVERTENCIA: El archivo SQL es muy pequeño ({size_kb:.1f} KB)")
                    # Leer las primeras líneas para verificar contenido
                    try:
                        with open(expected_path, 'r', encoding='utf-8') as f:
                            first_lines = f.read(200)
                            if "mysqldump" in first_lines or "CREATE" in first_lines:
                                print(f"✅ Contenido parece válido (contiene headers de mysqldump)")
                            else:
                                print(f"⚠️ Contenido sospechoso: {first_lines[:50]}...")
                    except Exception as e:
                        print(f"⚠️ Error al leer contenido: {e}")
                else:
                    print(f"✅ Archivo SQL válido: {expected_path.name} ({size_kb:.1f} KB)")
            else:
                print(f"❌ ERROR: El archivo SQL esperado no existe: {expected_path}")
                
        except Exception as e:
            print(f"⚠️ Error durante verificación de integridad SQL: {e}")

    def _run_mariadb_dump(self, out_path: Path) -> bool:
        print("\n=== INICIANDO BACKUP DE MARIADB ===")
        print(f"Ruta de salida: {out_path}")

        # Usar siempre la ruta desde Settings (cfg.mariadb_bin); si no, auto-detectar
        bin_dir_text = (getattr(self.cfg, 'mariadb_bin', '') or '').strip()
        bin_dir = Path(bin_dir_text) if bin_dir_text else None

        print(f"Buscando mysqldump.exe en: {bin_dir}")
        if not bin_dir or not (bin_dir / "mysqldump.exe").exists():
            print("mysqldump.exe no encontrado, buscando instalación automática…")
            bin_dir = self._detect_mariadb_bin()

        if not bin_dir or not (bin_dir / "mysqldump.exe").exists():
            error_msg = "⚠️ No se encontró mysqldump.exe. Verifica la ruta de MariaDB."
            print(f"[ERROR] {error_msg}")
            print("Busca manualmente la ubicación de mysqldump.exe (normalmente en 'C:\\Program Files\\MariaDB\\[versión]\\bin')")
            self.after(0, self._set_status, error_msg)
            return False

        print(f"✅ mysqldump encontrado en: {bin_dir}")

        print("\n=== VERIFICANDO SERVICIO MARIADB ===")
        try:
            all_services = subprocess.run(
                ["sc", "query", "type=", "service", "state=", "all"],
                capture_output=True,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW
            )

            mariadb_services = [line for line in all_services.stdout.split('\n')
                                if any(term in line.lower() for term in ['mariadb', 'mysql'])]

            if not mariadb_services:
                print("❌ No se encontraron servicios de MariaDB/MySQL")
                self.after(0, self._set_status, "❌ No se encontró el servicio de MariaDB")
                return False

            possible_service_names = ['MariaDB', 'MySQL80', 'MySQL57', 'MySQL']
            service_running = False

            for service_name in possible_service_names:
                try:
                    service_check = subprocess.run(
                        ["sc", "query", service_name],
                        capture_output=True,
                        text=True,
                        creationflags=subprocess.CREATE_NO_WINDOW
                    )
                    if service_check.returncode == 0 and "RUNNING" in service_check.stdout:
                        print(f"✅ Servicio {service_name} está en ejecución")
                        service_running = True
                        break
                except Exception as e:
                    print(f"Error al verificar el servicio {service_name}: {str(e)}")

            if not service_running:
                error_msg = "⚠️ No se pudo encontrar un servicio de MariaDB/MySQL en ejecución"
                print(f"[ERROR] {error_msg}")
                self.after(0, self._set_status, error_msg)
                return False

        except Exception as e:
            error_msg = f"Error al verificar el servicio MariaDB: {str(e)}"
            print(f"[ERROR] {error_msg}")
            self.after(0, self._set_status, error_msg)
            return False

        print("\n=== CONFIGURACIÓN DE CONEXIÓN A LA BASE DE DATOS ===")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        print(f"Directorio de salida: {out_path.parent} (creado: {out_path.parent.exists()})")

        db_config = {
            'host': getattr(self.cfg, 'db_host', '127.0.0.1'),
            'port': str(getattr(self.cfg, 'db_port', 3306)),
            'user': getattr(self.cfg, 'db_user', 'root'),
            'database': getattr(self.cfg, 'db_name', 'tekpro'),
            'password': getattr(self.cfg, 'db_password', ''),
        }

        test_client = (Path(bin_dir) / "mysql.exe") if bin_dir else None
        if not test_client or not test_client.exists():
            test_client = (Path(bin_dir) / "mariadb.exe") if bin_dir else None
            print("\n=== PRUEBA DE CONEXIÓN A MYSQL/MARIADB ===")
            test_cmd = [
                str(test_client),
                f"--host={db_config['host']}",
                f"--port={db_config['port']}",
                f"--user={db_config['user']}",
                f"--password={db_config['password']}",
                "-e", "SELECT VERSION(), DATABASE(), USER(), CURRENT_USER();"
            ]
            try:
                test_result = subprocess.run(
                    test_cmd,
                    capture_output=True,
                    text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW
                )
                if test_result.returncode == 0:
                    print("✅ Prueba de conexión exitosa")
                    print(test_result.stdout)
                else:
                    print("❌ Error en la prueba de conexión (continuará el dump):")
                    print(test_result.stderr or test_result.stdout)
            except Exception as e:
                print(f"⚠️ Error al ejecutar la prueba de conexión (omitido): {str(e)}")

        print("\n=== EJECUTANDO MYSQLDUMP ===")
        
        # Check for cancellation before starting mysqldump
        if hasattr(self, "_cancel_backup_event") and self._cancel_backup_event.is_set():
            print("[MYSQLDUMP] Backup cancelled before starting mysqldump")
            return False
            
        cmd = [
            str(Path(bin_dir) / "mysqldump.exe"),
            f"--host={db_config['host']}",
            f"--port={db_config['port']}",
            f"--user={db_config['user']}",
            f"--password={db_config['password']}",
            "--single-transaction",
            "--quick",
            "--routines",
            "--triggers",
            "--events",
            "--default-character-set=utf8mb4",
            "--result-file=" + str(out_path),
            "--databases", db_config['database']
        ]

        safe_cmd = ' '.join([arg if not arg.startswith('--password') else '--password=***' for arg in cmd])
        print(f"Comando: {safe_cmd}")
        print(f"Ruta completa de salida: {out_path.absolute()}")
        print("\nIniciando copia de seguridad de la base de datos...")

        try:
            # Use Popen to allow cancellation monitoring
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, creationflags=subprocess.CREATE_NO_WINDOW
            )
            
            # Monitor process and check for cancellation
            import time
            while proc.poll() is None:  # Process is still running
                if hasattr(self, "_cancel_backup_event") and self._cancel_backup_event.is_set():
                    print("[MYSQLDUMP] Backup cancelled, terminating mysqldump process")
                    try:
                        proc.terminate()
                        proc.wait(timeout=5)  # Wait up to 5 seconds for graceful termination
                    except subprocess.TimeoutExpired:
                        print("[MYSQLDUMP] Force killing mysqldump process")
                        proc.kill()
                        proc.wait()
                    return False
                time.sleep(0.5)  # Check every 500ms
            
            # Process completed, get results
            stdout, stderr = proc.communicate()

            if proc.returncode != 0:
                cmd_no_pwd = [a for a in cmd if not a.startswith("--password=")]
                retry_proc = subprocess.run(
                    cmd_no_pwd,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, check=False, creationflags=subprocess.CREATE_NO_WINDOW, timeout=30
                )
                # Use retry results if available
                if retry_proc.returncode == 0:
                    print(f"[MariaDB] Backup completado exitosamente en {out_path} (retry sin password)")
                    return True
                else:
                    # Use retry results for error reporting
                    proc = retry_proc
                    stderr = proc.stderr
                    stdout = proc.stdout

            if proc.returncode == 0:
                print(f"[MariaDB] Backup completado exitosamente en {out_path}")
                return True
            else:
                error_msg = (stderr or stdout or "").strip()
                print(f"[MariaDB] Error en mysqldump (código {proc.returncode}): {error_msg}")
                if "Access denied" in error_msg:
                    error_msg = "Acceso denegado a la base de datos. Verifica el usuario y contraseña."
                elif "Can't connect to MySQL server" in error_msg:
                    error_msg = "No se puede conectar al servidor MariaDB. Asegúrate de que el servicio esté en ejecución."
                elif "Unknown database" in error_msg:
                    error_msg = "La base de datos configurada no existe."
                self.after(0, self._set_status, f"✖ Error en backup de MariaDB: {error_msg}")
                return False

        except subprocess.TimeoutExpired:
            error_msg = "Tiempo de espera agotado al intentar hacer el backup de MariaDB."
            print(f"[MariaDB] {error_msg}")
            self.after(0, self._set_status, f"✖ {error_msg}")
            return False
        except Exception as e:
            error_msg = f"Error inesperado: {str(e)}"
            print(f"[MariaDB] {error_msg}")
            self.after(0, self._set_status, f"✖ {error_msg}")
            return False

    # ---------- Auto wrap helper ----------
    def _bind_auto_wrap(self, label: ctk.CTkLabel, container: ctk.CTkFrame, pad: int = 40):
        def _on_resize(event):
            try:
                new_len = max(200, event.width - pad)
                label.configure(wraplength=new_len)
            except Exception:
                pass
        container.bind("<Configure>", _on_resize)

    # ---------- Lock backup tab ----------
    def _disable_interactive_widgets(self, widget):
        try:
            if isinstance(widget, (ctk.CTkButton, ctk.CTkCheckBox, ctk.CTkSwitch, ctk.CTkComboBox, ctk.CTkSlider)):
                widget.configure(state="disabled")
            elif isinstance(widget, ctk.CTkEntry):
                widget.configure(state="disabled")
            elif isinstance(widget, ctk.CTkTextbox):
                widget.configure(state="disabled")
        except:
            pass
        for child in widget.winfo_children():
            self._disable_interactive_widgets(child)

    def _enable_interactive_widgets(self, widget):
        try:
            if isinstance(widget, (ctk.CTkButton, ctk.CTkCheckBox, ctk.CTkSwitch, ctk.CTkComboBox, ctk.CTkSlider)):
                widget.configure(state="normal")
            elif isinstance(widget, ctk.CTkEntry):
                widget.configure(state="normal")
            elif isinstance(widget, ctk.CTkTextbox):
                widget.configure(state="normal")
        except:
            pass
        for child in widget.winfo_children():
            self._enable_interactive_widgets(child)

    def _lock_backup_tab(self):
        self._disable_interactive_widgets(self.backup_view)
        self.change_mode_btn.configure(state="disabled")

    def _unlock_backup_tab(self):
        self._enable_interactive_widgets(self.backup_view)
        self.change_mode_btn.configure(state="normal")
        if self.start_btn:
            have = bool(self.selected_folders) and all(p.exists() for p in self.selected_folders)
            self.start_btn.configure(state="normal" if have else "disabled")

    def _apply_lock_state_from_var(self):
        """Aplica el estado de bloqueo actual a la UI y al botón (solo Lock en modo Lab)."""
        # En modo General: siempre desbloqueado y ocultar botón
        if not getattr(self.cfg, "is_lab", False):
            try:
                if self.lock_btn and self.lock_btn.winfo_manager():
                    self.lock_btn.pack_forget()
            except Exception:
                pass
            self.is_backup_tab_locked = False
            self._unlock_backup_tab()
            return

        # Modo Lab: aplicar bloqueo/desbloqueo
        if self.is_backup_tab_locked:
            self._lock_backup_tab()
            if self.lock_btn:
                self.lock_btn.configure(text="Unlock", fg_color="#10B981", hover_color="#059669")
            self._set_status("🔒 Panel locked.")
        else:
            self._unlock_backup_tab()
            if self.lock_btn:
                self.lock_btn.configure(text="Lock", fg_color="#EF4444", hover_color="#B91C1C")
            self._set_status("🔓 Panel unlocked.")

    # ---- helpers de contraseña para Unlock (dentro de la app) ----
    def _ask_unlock_password(self) -> str | None:
        dlg = PasswordDialog(self, title="Unlock", prompt="Password")
        self.wait_window(dlg)  # modal
        return dlg.result

    def _check_password(self, raw: str) -> bool:
        if raw is None:
            return False
        try:
            h = hashlib.md5(raw.encode("utf-8")).hexdigest()
            return h == ZIP_PASSWORD
        except Exception:
            return False

    def _toggle_backup_tab_lock(self):
        # Solo disponible en modo Lab
        if not getattr(self.cfg, "is_lab", False):
            return
        if self.is_backup_tab_locked:
            pwd = self._ask_unlock_password()
            if pwd is None:
                self._set_status("Unlock canceled.")
                return
            if not self._check_password(pwd):
                try:
                    from tkinter import messagebox
                    messagebox.showerror("Incorrect password", "The password is not valid. It remains locked.")
                except Exception:
                    pass
                self._set_status("Unlock attempt failed.")
                return
            # Contraseña correcta → desbloquear
            self.is_backup_tab_locked = False
        else:
            self.is_backup_tab_locked = True

        # Persistir estado inmediatamente
        try:
            self.cfg.ui_locked = bool(self.is_backup_tab_locked)
            self.cfg.save()
        except Exception:
            pass

        # Aplicar visualmente
        self._apply_lock_state_from_var()

    # ---------- HTTP session (sin reintentos automáticos) ----------
    def _build_http_session(self):
        s = requests.Session()
        adapter = HTTPAdapter(max_retries=Retry(total=0, connect=0, read=0, redirect=0))
        s.mount("http://", adapter)
        s.mount("https://", adapter)
        s.headers.update({"User-Agent": "tekpro-backup/1.0"})
        return s

    # ---------- Control remoto: bootstrap del polling ----------
    def _ensure_ctrl_polling_started(self):
        pass
        if getattr(self, "_ctrl_polling_started", False):
            pass
            return

        self._ctrl_polling_started = True
        delay_ms = 1000  # 1s
        lic = (self.cfg.lab_license or "GENERAL")
        srv = self.cfg.server_url.rstrip("/")
        pass
        try:
            if not hasattr(self, '_poll_remote_control') or not callable(getattr(self, '_poll_remote_control')):
                pass
                self._ctrl_polling_started = False
                return
            self.after(delay_ms, self._poll_remote_control)
            pass
        except Exception as e:
            pass
            self._ctrl_polling_started = False

    # --- Presence heartbeat methods ---
    def _presence_ping_now(self):
        """Envía un ping de presencia y reprograma el próximo."""
        # Logs siempre visibles - FUERA del try/except
        print(f"\n🔔 PRESENCE PING AUTOMÁTICO (cada 20s)")
        
        try:
            server_url = self.cfg.server_url.rstrip("/")
            license_str = (self.cfg.lab_license or "GENERAL")
            
            print(f"📡 URL: {server_url}/api/presence/ping")
            print(f"🏷️  License: {license_str}")
            
            if server_url:
                url = f"{server_url}/api/presence/ping"
                # Incluir estado de MariaDB en el heartbeat
                try:
                    enabled = bool(self.mariadb_enable_var.get())
                except Exception:
                    enabled = bool(getattr(self.cfg, "mariadb_enabled", False))
                
                print(f"💾 MariaDB: {'✅ ENABLED' if enabled else '❌ DISABLED'}")
                
                # Detect if this is a legacy build (Python < 3.9)
                import sys
                is_legacy = sys.version_info < (3, 9)
                build_type = "legacy" if is_legacy else "modern"
                
                print(f"🚀 Build: {build_type}")
                print(f"🐍 Python: {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")
                
                # Usar helper para construir payload robusto
                payload = self._build_presence_payload()
                print(f"📦 Payload: {payload}")
                
                # Usa la sesión HTTP ya creada (self.http)
                response = self.http.post(url, json=payload, timeout=(3.0, 5.0))
                print(f"✅ Response: {response.status_code}")
                if response.status_code != 200:
                    print(f"⚠️  Response body: {response.text[:200]}")
            else:
                print(f"❌ No server URL configured")
                
        except Exception as e:
            print(f"❌ PRESENCE PING ERROR: {e}")
        finally:
            # Reprogramar el siguiente ping
            try:
                self._presence_job = self.after(self._presence_interval_ms, self._presence_ping_now)
            except Exception:
                self._presence_job = None

    def _stop_presence_heartbeat(self):
        """Detiene el heartbeat al salir."""
        if self._presence_job:
            try:
                self.after_cancel(self._presence_job)
            except Exception:
                pass
            self._presence_job = None

    # ---------- Polling remoto (ciclo) ----------
    def _poll_remote_control(self):
        pass
        self._one_shot_poll()
        # reprogramar próximo intento
        try:
            interval_ms = 2000 if bool(getattr(self, "is_running", False)) else 30000
            pass
            self.after(interval_ms, self._poll_remote_control)
        except Exception as e:
            pass

    # ---------- Una iteración de poll ----------
    def _one_shot_poll(self):
        server_url = (getattr(self.cfg, "server_url", "http://tekprodpwnloads.net:3012") or "").rstrip("/")
        license_str = (self.cfg.lab_license or "GENERAL")
        
        print(f"\n🔍 REMOTE CONTROL POLL")
        print(f"📡 Server: {server_url}")
        print(f"🏷️  License: {license_str}")

        if not server_url:
            print("❌ No server URL configured for remote control")
            return

        url = f"{server_url}/api/control/next"
        running = bool(self.is_running)
        print(f"📦 Polling: {url}?license={license_str}")
        print(f"🔄 App Status: {'RUNNING BACKUP' if running else 'IDLE'}")

        try:
            resp = self.http.get(url, params={"license": license_str}, timeout=(3.0, 5.0))
            status = resp.status_code
            print(f"✅ Response Status: {status}")
            resp.raise_for_status()
            # Conexión OK → Online
            self._set_connection_status(True)
            try:
                data = resp.json() or {}
                print(f"📦 Response Body: {data}")
            except Exception as je:
                print(f"❌ JSON Parse Error: {je}")
                print(f"📜 Raw Response: {resp.text[:200]}")
                data = {}
            # Si el servidor reporta server_ping, úsalo también (opcional)
            try:
                if isinstance(data, dict) and ("server_ping" in data):
                    server_ping = bool(data.get("server_ping"))
                    print(f"🏓 Server Ping Status: {server_ping}")
                    self._set_connection_status(server_ping)
            except Exception:
                pass

            cmd = data.get("command")
            # Si no hay comando, reportarlo
            if not cmd:
                print("💭 No commands from server (empty response)")
            elif not isinstance(cmd, dict):
                print(f"⚠️  Invalid command format: {type(cmd)} = {cmd}")
            elif isinstance(cmd, dict):
                action = (cmd.get("action") or "").strip().lower()
                print(f"🚀 COMMAND RECEIVED: {action}")
                print(f"📦 Command Data: {cmd}")
                
                if action == "start_backup":
                    print(f"💾 FORCE BACKUP COMMAND RECEIVED!")
                    if not self.is_running:
                        print(f"✅ Starting backup (app is idle)")
                        self._set_status("Trigger remoto recibido: iniciando backup…")
                        if not self.selected_folder or not self.selected_folder.exists():
                            print(f"❌ No valid folder selected: {self.selected_folder}")
                            self._set_status("Trigger remoto: no hay carpeta válida seleccionada.")
                        else:
                            print(f"🚀 Executing backup for folder: {self.selected_folder}")
                            self.start_backup(force_clean_temp=True)
                    else:
                        print(f"⚠️  Backup already running, ignoring command")
                        self._set_status("Trigger remoto recibido pero ya hay un backup en ejecución.")
                        pass
                elif action == "update":
                    meta = cmd.get("meta") or {}
                    print(f"🔄 REMOTE UPDATE COMMAND: {meta}")
                    try:
                        self._handle_remote_update(meta)
                    except Exception as e:
                        print(f"❌ Remote update error: {e}")
                elif action in ("abort", "stop", "cancel", "cancel_backup"):
                    reason = (cmd.get("reason") or "Remote abort") if isinstance(cmd, dict) else "Remote abort"
                    print(f"❌ REMOTE ABORT COMMAND: {reason}")
                    try:
                        self._set_status("Remote abort received. Stopping…")
                    except Exception:
                        pass
                    try:
                        self.abort_backup(reason=reason)
                    except Exception as e:
                        print(f"❌ Abort error: {e}")
                elif action in ("mariadb_enable", "set_mariadb_enabled", "toggle_mariadb"):
                    # Permitir activar/desactivar (enabled=true/false) o alternar (toggle_mariadb)
                    meta = cmd.get("meta") or {}
                    try:
                        if action == "toggle_mariadb":
                            try:
                                cur = bool(self.mariadb_enable_var.get())
                            except Exception:
                                cur = bool(getattr(self.cfg, "mariadb_enabled", False))
                            enabled = (not cur)
                        else:
                            raw = meta.get("enabled") if (isinstance(meta, dict) and ("enabled" in meta)) else cmd.get("enabled", True)
                            if isinstance(raw, str):
                                enabled = raw.strip().lower() in ("1", "true", "yes", "on", "enable", "enabled")
                            else:
                                enabled = bool(raw)
                        # Aplicar a la UI y persistir
                        try:
                            if hasattr(self, "mariadb_enable_var") and self.mariadb_enable_var is not None:
                                self.mariadb_enable_var.set(bool(enabled))
                        except Exception:
                            pass
                        # Reutilizar la lógica estándar de toggle (actualiza UI, prueba conexión y persiste)
                        try:
                            self._on_toggle_mariadb()
                        except Exception:
                            # Fallback mínimo: persistir directamente si el handler falla
                            try:
                                self.cfg.mariadb_enabled = bool(enabled)
                                self.cfg.save()
                            except Exception:
                                pass
                        try:
                            msg = "enabled" if enabled else "disabled"
                            self._set_status(f"Remote control: MariaDB backup {msg}.")
                        except Exception:
                            pass
                    except Exception as e:
                        pass
                else:
                    pass
            else:
                pass

        except requests.exceptions.ConnectionError:
            pass
            self._set_connection_status(False)
            # Si quedó localhost en build, hacemos fallback automático a prod
            if "localhost" in server_url.lower():
                pass
                try:
                    self.cfg.server_url = "http://tekprodpwnloads.net:3012"
                    self.cfg.save()
                except Exception:
                    pass
        except Exception as e:
            print(f"❌ REMOTE CONTROL ERROR: {e}")
            print(f"🔌 Connection failed to: {url}")
            self._set_connection_status(False)

    def _apply_local_schedule_to_engine(self):
        cfg = ScheduleConfig(
            enabled=bool(getattr(self.cfg, "local_schedule_enabled", False)),
            freq=getattr(self.cfg, "local_schedule_freq", "daily"),
            hour12=int(getattr(self.cfg, "local_schedule_hour12", 9) or 9),
            minute=int(getattr(self.cfg, "local_schedule_minute", 0) or 0),
            ampm=getattr(self.cfg, "local_schedule_ampm", "AM"),
            weekday=getattr(self.cfg, "local_schedule_weekday", "mon"),
            monthday=1,
            every_n_minutes=getattr(self.cfg, "local_schedule_every_n_minutes", None)
        )
        # (debug logs removed)
        self.local_scheduler.start_or_update(cfg)

        lnxt = self.local_scheduler.next_run()
        try:
            self.cfg.local_next_run_at = lnxt.isoformat() if lnxt else None
            self.cfg.save()
        except Exception:
            pass
        try:
            if hasattr(self, "settings_panel") and self.settings_panel:
                self.settings_panel.set_local_next_run(lnxt)
        except Exception:
            pass
        try:
            self._refresh_local_next_run_label(lnxt)
        except Exception:
            pass
        self.after(0, self._recover_missed_local_run)

    def _on_local_schedule_apply(self, data: dict):
        self.cfg.local_schedule_enabled = bool(data["schedule_enabled"])
        self.cfg.local_schedule_freq = data["schedule_freq"]
        self.cfg.local_schedule_hour12 = int(data["schedule_hour12"])
        self.cfg.local_schedule_minute = int(data["schedule_minute"])
        self.cfg.local_schedule_ampm = data["schedule_ampm"]
        self.cfg.local_schedule_weekday = data["schedule_weekday"]
        try:
            self.cfg.local_schedule_every_n_minutes = int(data.get("schedule_every_n_minutes")) if data.get("schedule_every_n_minutes") else None
        except Exception:
            pass
        try:
            self.cfg.save()
        except Exception:
            pass
        self._apply_local_schedule_to_engine()

    def _recover_missed_local_run(self):
        try:
            if not bool(getattr(self.cfg, "local_schedule_enabled", False)):
                return

            nxt_txt = getattr(self.cfg, "local_next_run_at", None)
            if not nxt_txt:
                return

            try:
                nxt = datetime.fromisoformat(nxt_txt)
            except Exception:
                return

            now = datetime.now(nxt.tzinfo) if nxt.tzinfo else datetime.now()
            overdue = (now - nxt).total_seconds() >= 0

            if overdue and not self.is_running:
                try:
                    old_str = nxt.strftime("%Y-%m-%d %I:%M %p")
                    self._set_status(f"Missed local-only run at {old_str}. Running now…")
                except Exception:
                    self._set_status("Missed local-only run. Running now…")
                self.start_backup(local_only=True)
                try:
                    new_nxt2 = self.local_scheduler.next_run()
                    self.cfg.local_next_run_at = new_nxt2.isoformat() if new_nxt2 else None
                    self.cfg.save()
                    if hasattr(self, "settings_panel") and self.settings_panel:
                        self.settings_panel.set_local_next_run(new_nxt2)
                    try:
                        self._refresh_local_next_run_label(new_nxt2)
                    except Exception:
                        pass
                except Exception:
                    pass
        except Exception:
            pass

    def _run_local_only_job(self):
        """Job executed by the local-only scheduler thread.
        It safely marshals into the Tk mainloop, starts the backup (local_only=True),
        and then refreshes/persists the next run info.
        """
        try:
            # Guardrails: only run if feature is enabled and 'Save local copy' is ON
            if not bool(getattr(self.cfg, "local_schedule_enabled", False)):
                return
            if not bool(self.use_local_var.get()):
                return
        except Exception:
            # If we can't read state, be safe and skip
            return
        # Priority: defer local run slightly to give GENERAL a chance to acquire the run lock
        def _attempt_local_run():
            # If a backup is already running (likely the general one), skip and move to next cycle
            if getattr(self, "is_running", False):
                try:
                    nxt = self.local_scheduler.next_run()
                    self.cfg.local_next_run_at = nxt.isoformat() if nxt else None
                    self.cfg.save()
                except Exception:
                    pass
                return
            # Otherwise, start local-only now
            try:
                self.start_backup(local_only=True)
            except Exception:
                pass
            # After triggering, compute and persist the next run
            try:
                nxt2 = self.local_scheduler.next_run()
                self.cfg.local_next_run_at = nxt2.isoformat() if nxt2 else None
                self.cfg.save()
            except Exception:
                pass
            try:
                if hasattr(self, "settings_panel") and self.settings_panel:
                    self.settings_panel.set_local_next_run(nxt2)
            except Exception:
                pass
            try:
                self._refresh_local_next_run_label(nxt2)
            except Exception:
                pass

        try:
            # 300ms defer to prioritize general schedule when both fire simultaneously
            self.after(300, _attempt_local_run)
        except Exception:
            # Fallback: try immediately
            _attempt_local_run()

    def _run_general_job(self):
        """Job executed by the general scheduler thread.
        Marshals into Tk mainloop to start the backup and then updates
        the persisted next-run and both UI labels (Settings + Progress).
        """
        try:
            if not bool(getattr(self.cfg, "schedule_enabled", False)):
                return
        except Exception:
            return
        # Start general backup in main thread
        try:
            self.after(0, self.start_backup)
        except Exception:
            pass
        # Persist and update next run
        try:
            nxt = self.scheduler.next_run()
            self.cfg.next_run_at = nxt.isoformat() if nxt else None
            self.cfg.save()
        except Exception:
            pass
        try:
            self._refresh_next_run_label()
        except Exception:
            pass
        try:
            if hasattr(self, "settings_panel") and self.settings_panel:
                self.settings_panel.set_next_run(nxt)
        except Exception:
            pass

if __name__ == "__main__":
    app = BackupApp()
    app.mainloop()

    app.mainloop()
