# ui/settings_panel.py
from __future__ import annotations
import threading
import socket
import subprocess
from typing import Callable, Optional

import customtkinter as ctk
from tkinter import filedialog
from ui.theme import Theme
from ui.schedule_panel import SchedulePanel


class SettingsPanel(ctk.CTkFrame):
    """
    Settings panel:
      - API Base URL (+ Test API)
      - Always-visible button to open firewall port 3012
      - DB config (host/port/user/password/name/bin) + Test DB
    Changes are auto-saved with debounce.
    """
    def __init__(self, parent, cfg, on_saved: Optional[Callable[[], None]] = None,
                 on_schedule_apply: Optional[Callable[[dict], None]] = None,
                 on_run_now: Optional[Callable[[], None]] = None,
                 on_local_schedule_apply: Optional[Callable[[dict], None]] = None,
                 on_run_local: Optional[Callable[[], None]] = None):
        super().__init__(parent, fg_color=Theme.BG)
        self.cfg = cfg
        self.on_saved = on_saved
        self._on_schedule_apply_cb = on_schedule_apply
        self._on_run_now_cb = on_run_now
        self._on_local_schedule_apply_cb = on_local_schedule_apply
        self._on_run_local_cb = on_run_local
        self._autosave_job: str | None = None  # after() id para debounce

        self.grid_columnconfigure(0, weight=1)

        # ---- API (Base URL only) ----
        api_card = ctk.CTkFrame(self, fg_color=Theme.CARD, corner_radius=16)
        api_card.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 8))
        api_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(api_card, text="API", font=("Segoe UI", 16, "bold"), text_color=Theme.TEXT)\
            .grid(row=0, column=0, columnspan=3, sticky="w", padx=16, pady=(14, 4))

        # Solo status y botones - sin mostrar URL
        self.api_status = ctk.CTkLabel(api_card, text="—", text_color=Theme.SUBTEXT)
        self.api_status.grid(row=1, column=0, columnspan=2, sticky="w", padx=16, pady=6)

        ctk.CTkButton(api_card, text="Test API", width=120, fg_color=Theme.ACCENT, hover_color=Theme.ACCENT_HOVER,
                      command=self._test_api).grid(row=1, column=2, sticky="e", padx=16)

        # Always-visible button to open the port
        self.fw_btn = ctk.CTkButton(
            api_card,
            text="Open port 3012 (Firewall)",
            width=220,
            fg_color="#2563eb", hover_color="#1e40af",
            command=self._open_firewall_port
        )
        self.fw_btn.grid(row=3, column=0, columnspan=2, sticky="w", padx=16, pady=(0, 12))

        # ---- Database ----
        self.db_card = ctk.CTkFrame(self, fg_color=Theme.CARD, corner_radius=16)
        self.db_card.grid(row=1, column=0, sticky="ew", padx=16, pady=8)
        for c in (1, 3):
            self.db_card.grid_columnconfigure(c, weight=1)

        ctk.CTkLabel(self.db_card, text="Database (MariaDB/MySQL)", font=("Segoe UI", 16, "bold"), text_color=Theme.TEXT)\
            .grid(row=0, column=0, columnspan=5, sticky="w", padx=16, pady=(14, 4))

        # row 1
        ctk.CTkLabel(self.db_card, text="Host:", text_color=Theme.TEXT).grid(row=1, column=0, sticky="w", padx=16, pady=6)
        self.db_host = ctk.CTkEntry(self.db_card); self.db_host.grid(row=1, column=1, sticky="ew", padx=(8, 16), pady=6)
        ctk.CTkLabel(self.db_card, text="Port:", text_color=Theme.TEXT).grid(row=1, column=2, sticky="w", padx=16, pady=6)
        self.db_port = ctk.CTkEntry(self.db_card); self.db_port.grid(row=1, column=3, sticky="ew", padx=(8, 16), pady=6)

        # row 2
        ctk.CTkLabel(self.db_card, text="User:", text_color=Theme.TEXT).grid(row=2, column=0, sticky="w", padx=16, pady=6)
        self.db_user = ctk.CTkEntry(self.db_card); self.db_user.grid(row=2, column=1, sticky="ew", padx=(8, 16), pady=6)
        ctk.CTkLabel(self.db_card, text="Password:", text_color=Theme.TEXT).grid(row=2, column=2, sticky="w", padx=16, pady=6)
        self.db_password = ctk.CTkEntry(self.db_card, show="•"); self.db_password.grid(row=2, column=3, sticky="ew", padx=(8, 16), pady=6)

        # row 3
        ctk.CTkLabel(self.db_card, text="Database:", text_color=Theme.TEXT).grid(row=3, column=0, sticky="w", padx=16, pady=6)
        self.db_name = ctk.CTkEntry(self.db_card); self.db_name.grid(row=3, column=1, sticky="ew", padx=(8, 16), pady=6)
        ctk.CTkLabel(self.db_card, text="MariaDB bin path:", text_color=Theme.TEXT).grid(row=3, column=2, sticky="w", padx=16, pady=6)

        bin_wrap = ctk.CTkFrame(self.db_card, fg_color="transparent")
        bin_wrap.grid(row=3, column=3, sticky="ew", padx=(8, 16), pady=6)
        bin_wrap.grid_columnconfigure(0, weight=1)
        self.mariadb_bin = ctk.CTkEntry(bin_wrap); self.mariadb_bin.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        # Save immediately on Enter to avoid losing changes on quick close
        try:
            self.mariadb_bin.bind("<Return>", lambda e: self._save())
        except Exception:
            pass
        ctk.CTkButton(bin_wrap, text="...", width=36, command=self._browse_bin).grid(row=0, column=1)

        self.db_status = ctk.CTkLabel(self.db_card, text="—", text_color=Theme.SUBTEXT)
        self.db_status.grid(row=4, column=0, columnspan=4, sticky="w", padx=16, pady=(0, 10))

        ctk.CTkButton(self.db_card, text="Test DB", width=120, fg_color=Theme.ACCENT, hover_color=Theme.ACCENT_HOVER,
                      command=self._test_db).grid(row=1, column=4, rowspan=3, sticky="e", padx=16)

        # ---- Programación automática ----
        self.schedule_panel = SchedulePanel(
            self,
            cfg=self.cfg,
            on_apply=self._on_schedule_apply_from_child,
            on_run_now=self._on_run_now_from_child,
            show_save=False,
        )
        # Debajo de DB
        self.schedule_panel.grid(row=2, column=0, sticky="ew", padx=16, pady=(8, 16))

        # ---- Programación automática (solo local) ----
        class _LocalCfgProxy:
            def __init__(self, real):
                self.schedule_enabled = bool(getattr(real, "local_schedule_enabled", False))
                self.schedule_freq = getattr(real, "local_schedule_freq", "daily")
                self.schedule_hour12 = int(getattr(real, "local_schedule_hour12", 9) or 9)
                self.schedule_minute = int(getattr(real, "local_schedule_minute", 0) or 0)
                self.schedule_ampm = getattr(real, "local_schedule_ampm", "AM")
                self.schedule_weekday = getattr(real, "local_schedule_weekday", "mon")
                self.schedule_monthday = 1  # sin uso
        self.local_schedule_panel = SchedulePanel(
            self,
            cfg=_LocalCfgProxy(self.cfg),
            on_apply=self._on_local_schedule_apply_from_child,
            on_run_now=self._on_run_local_from_child,
            title="Local-only automatic backup",
            show_save=False
        )
        self.local_schedule_panel.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 16))

        # ---- Local backups retention ----
        retention_card = ctk.CTkFrame(self, fg_color=Theme.CARD, corner_radius=16)
        retention_card.grid(row=4, column=0, sticky="ew", padx=16, pady=(0, 16))
        retention_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(retention_card, text="Local backups retention", font=("Segoe UI", 16, "bold"), text_color=Theme.TEXT)\
            .grid(row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(14, 6))

        ctk.CTkLabel(retention_card, text="Keep last:", text_color=Theme.TEXT).grid(row=1, column=0, sticky="w", padx=16, pady=8)
        try:
            _raw_k = getattr(self.cfg, "keep_local_backups_count", 3)
            _k_init = int(_raw_k)
        except Exception:
            _k_init = 3
        _k_init = max(0, min(20, _k_init))
        self.keep_count_var = ctk.StringVar(value=("All" if _k_init == 0 else str(_k_init)))
        self.keep_count_dd = ctk.CTkComboBox(
            retention_card,
            values=["All"] + [str(i) for i in range(1, 21)],
            variable=self.keep_count_var,
            width=120,
            font=("Segoe UI", 12),
            dropdown_font=("Segoe UI", 11),
            command=lambda *_: self._save()
        )
        self.keep_count_dd.grid(row=1, column=1, sticky="w", padx=(8, 16), pady=8)

        # Carga inicial + autosave + visibility
        self._load_from_cfg()
        self._wire_autosave()
        try:
            self.set_db_visible(bool(getattr(self.cfg, "is_lab", False)))
        except Exception:
            pass

    def set_db_visible(self, visible: bool):
        """Show or hide the Database card.
        visible=True → show; False → hide.
        """
        try:
            if visible:
                self.db_card.grid()
            else:
                self.db_card.grid_remove()
        except Exception:
            pass

    # ----- External updaters from parent -----
    def set_next_run(self, dt):
        try:
            if hasattr(self, "schedule_panel") and self.schedule_panel:
                self.schedule_panel.set_next_run(dt)
        except Exception:
            pass

    def set_local_next_run(self, dt):
        try:
            if hasattr(self, "local_schedule_panel") and self.local_schedule_panel:
                self.local_schedule_panel.set_next_run(dt)
        except Exception:
            pass

    # ---------- Autosave ----------
    def _wire_autosave(self):
        fields = [
            self.db_host, self.db_port, self.db_user, self.db_password, self.db_name, self.mariadb_bin
        ]
        for w in fields:
            try:
                w.bind("<KeyRelease>", self._on_change)
                w.bind("<FocusOut>", self._on_change)
            except Exception:
                pass
        # Retention dropdown autosave
        try:
            self.keep_count_var.trace_add("write", lambda *_: self._on_change())
        except Exception:
            pass

    def _on_change(self, _event=None):
        # debounce para no escribir disco por tecla
        if self._autosave_job:
            try: self.after_cancel(self._autosave_job)
            except Exception: pass
        self._autosave_job = self.after(600, self._save)

    # ---------- Handlers ----------
    def _load_from_cfg(self):
        # URL is now fixed, no need to load from config

        self.db_host.delete(0, "end"); self.db_host.insert(0, getattr(self.cfg, "db_host", "127.0.0.1"))
        self.db_port.delete(0, "end"); self.db_port.insert(0, str(getattr(self.cfg, "db_port", 3306)))
        self.db_user.delete(0, "end"); self.db_user.insert(0, getattr(self.cfg, "db_user", "root"))
        self.db_password.delete(0, "end"); self.db_password.insert(0, getattr(self.cfg, "db_password", "") or "")
        self.db_name.delete(0, "end"); self.db_name.insert(0, getattr(self.cfg, "db_name", "tekpro"))
        self.mariadb_bin.delete(0, "end"); self.mariadb_bin.insert(0, getattr(self.cfg, "mariadb_bin", "") or "")

        self.api_status.configure(text="—", text_color=Theme.SUBTEXT)
        self.db_status.configure(text="—", text_color=Theme.SUBTEXT)

    def _save(self):
        # API URL is now fixed, no need to save from UI

        # DB
        self.cfg.db_host = (self.db_host.get() or "127.0.0.1").strip()
        try:
            self.cfg.db_port = int(self.db_port.get() or 3306)
        except ValueError:
            self.cfg.db_port = 3306
        self.cfg.db_user = (self.db_user.get() or "root").strip()
        self.cfg.db_password = (self.db_password.get() or "").strip()
        self.cfg.db_name = (self.db_name.get() or "tekpro").strip()
        self.cfg.mariadb_bin = (self.mariadb_bin.get() or "").strip()

        # Retention: 0 = keep all, else clamp 1..20
        try:
            sel = (self.keep_count_var.get() or "").strip()
            if sel.lower() == "all":
                k = 0
            else:
                k = int(sel)
        except Exception:
            k = 3
        if k == 0:
            self.cfg.keep_local_backups_count = 0
        else:
            self.cfg.keep_local_backups_count = max(1, min(20, k))
        pass

        try:
            self.cfg.save()
            # gentle save feedback
            if self.api_status.cget("text") in ("—", "Saved ✔", ""):
                self.api_status.configure(text="Saved ✔", text_color=Theme.SUCCESS_TEXT)
        except Exception as e:
            self.api_status.configure(text=f"Could not save: {e}", text_color="#ef4444")
        finally:
            if callable(self.on_saved):
                try: self.on_saved()
                except Exception: pass

    # ---------- Schedule handlers (forward to parent) ----------
    def _on_schedule_apply_from_child(self, data: dict):
        # Save API/DB immediately so user changes persist
        try:
            self._save()
        except Exception:
            pass
        # Apply schedule to parent (this will save schedule and update engine)
        if callable(self._on_schedule_apply_cb):
            try:
                self._on_schedule_apply_cb(data)
            except Exception:
                pass
        # Gentle feedback on both labels
        try:
            self.api_status.configure(text="Saved ✔", text_color=Theme.SUCCESS_TEXT)
        except Exception:
            pass
        try:
            self.db_status.configure(text="Saved ✔", text_color=Theme.SUCCESS_TEXT)
        except Exception:
            pass

    def _on_local_schedule_apply_from_child(self, data: dict):
        # Guardar y propagar a parent (local-only)
        try:
            self._save()
        except Exception:
            pass
        if callable(self._on_local_schedule_apply_cb):
            try:
                self._on_local_schedule_apply_cb(data)
            except Exception:
                pass
        try:
            self.api_status.configure(text="Saved ✔", text_color=Theme.SUCCESS_TEXT)
            self.db_status.configure(text="Saved ✔", text_color=Theme.SUCCESS_TEXT)
        except Exception:
            pass

    def _on_run_now_from_child(self):
        if callable(self._on_run_now_cb):
            try:
                self._on_run_now_cb()
            except Exception:
                pass

    def _on_run_local_from_child(self):
        if callable(self._on_run_local_cb):
            try:
                self._on_run_local_cb()
            except Exception:
                pass

    # ---------- API test (simple, no TLS verify, no fallback) ----------
    def _test_api(self):
        # Use fixed URL for testing
        base = self.cfg.server_url
        if not base:
            self.api_status.configure(text="Server URL not configured", text_color="#ef4444")
            return

        if "://" not in base:
            base = "http://" + base  # use HTTP if scheme missing

        def run():
            try:
                import requests
                # Silenciar advertencias por verify=False (si está urllib3)
                try:
                    import urllib3
                    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
                except Exception:
                    pass

                base_clean = base.rstrip("/")
                candidates = [
                    "/sdi",
                    "/api/sdi",
                    "/health",
                    "/api/health",
                    "/",
                ]
                last_status = None
                for path in candidates:
                    url = base_clean + path
                    try:
                        r = requests.get(url, timeout=8, verify=False)
                        last_status = r.status_code
                        if r.status_code == 200:
                            self.after(0, lambda u=url: self.api_status.configure(
                                text=f"Connected: {u}", text_color=Theme.SUCCESS_TEXT))
                            return
                        # Accept JSON info pages sometimes on root
                        if r.status_code in (204,) or (r.status_code == 302):
                            self.after(0, lambda u=url, s=r.status_code: self.api_status.configure(
                                text=f"Reachable: {u} → {s}", text_color=Theme.SUCCESS_TEXT))
                            return
                    except Exception:
                        last_status = None
                        continue

                # No 200s found
                if last_status is not None:
                    self.after(0, lambda: self.api_status.configure(
                        text=f"Server reachable, but no known health endpoint (last: {last_status}).", text_color=Theme.TEXT))
                else:
                    self.after(0, lambda: self.api_status.configure(
                        text="No response from server.", text_color="#ef4444"))
            except Exception:
                # short, clean message
                self.after(0, lambda: self.api_status.configure(
                    text="No connection to server.", text_color="#ef4444"))

        threading.Thread(target=run, daemon=True).start()

    # ---------- Open firewall port ----------
    def _open_firewall_port(self, port: int = 3012):
        self.api_status.configure(text="Creating firewall rules…", text_color=Theme.SUBTEXT)

        def run():
            try:
                rule_in  = f'netsh advfirewall firewall add rule name="TekproUploader {port} Inbound" dir=in action=allow protocol=TCP localport={port}'
                rule_out = f'netsh advfirewall firewall add rule name="TekproUploader {port} Outbound" dir=out action=allow protocol=TCP localport={port}'

                r1 = subprocess.run(rule_in, shell=True)
                r2 = subprocess.run(rule_out, shell=True)
                if r1.returncode == 0 and r2.returncode == 0:
                    self.after(0, lambda: self.api_status.configure(text=f"Rules created (port {port}).", text_color=Theme.SUCCESS_TEXT))
                    return

                # Intento con elevación
                cmdline = f'/c {rule_in} && {rule_out}'
                ps = f"Start-Process cmd -Verb RunAs -ArgumentList '{cmdline}'"
                elev = subprocess.run(["powershell", "-NoProfile", "-Command", ps])

                if elev.returncode == 0:
                    self.after(0, lambda: self.api_status.configure(text=f"Rules created (port {port}).", text_color=Theme.SUCCESS_TEXT))
                else:
                    self.after(0, lambda: self.api_status.configure(text="Could not create rules (run as Administrator).", text_color="#ef4444"))
            except Exception:
                self.after(0, lambda: self.api_status.configure(text="Error creating rules.", text_color="#ef4444"))

        threading.Thread(target=run, daemon=True).start()

    # ---------- DB test ----------
    def _test_db(self):
        # Persist current settings before testing to ensure path is saved
        try:
            self._save()
        except Exception:
            pass
        host = (self.db_host.get() or "127.0.0.1").strip()
        try:
            port = int(self.db_port.get() or 3306)
        except ValueError:
            port = 3306
        user = (self.db_user.get() or "root").strip()
        pwd  = (self.db_password.get() or "").strip()
        dbn  = (self.db_name.get() or "tekpro").strip()
        binp = (self.mariadb_bin.get() or "").strip()

        # Inform user we're testing
        self.db_status.configure(text="Testing connection…", text_color=Theme.SUBTEXT)

        def run():
            import os
            from pathlib import Path
            # 1) If mysql.exe is available, do a real credentialed test
            mysql_exe = None
            try:
                if binp:
                    p = Path(binp) / "mysql.exe"
                    if p.exists():
                        mysql_exe = str(p)
            except Exception:
                mysql_exe = None

            if mysql_exe:
                try:
                    cmd = [
                        mysql_exe,
                        f"--host={host}",
                        f"--port={port}",
                        f"--user={user}",
                        f"--password={pwd}",
                        "--connect-timeout=5",
                        "-e",
                        "SELECT 1;",
                        dbn,
                    ]
                    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
                    if proc.returncode == 0:
                        self.after(0, lambda: self.db_status.configure(
                            text="Connection successful (mysql.exe)", text_color=Theme.SUCCESS_TEXT))
                        return
                    # Parse common errors to friendlier messages
                    err = (proc.stderr or proc.stdout or "").strip()
                    msg = "Could not connect."
                    if "Access denied" in err:
                        msg = "Access denied. Check user/password."
                    elif "Can't connect to MySQL server" in err or "connect-timeout" in err.lower():
                        msg = "Cannot connect to server. Is MariaDB running?"
                    elif "Unknown database" in err:
                        msg = "Unknown database name."
                    self.after(0, lambda: self.db_status.configure(text=msg, text_color="#ef4444"))
                    return
                except subprocess.TimeoutExpired:
                    self.after(0, lambda: self.db_status.configure(text="Connection timed out.", text_color="#ef4444"))
                    return
                except Exception:
                    # Fall through to TCP test
                    pass

            # 2) Fallback: plain TCP test to host:port
            try:
                with socket.create_connection((host, port), timeout=5):
                    self.after(0, lambda: self.db_status.configure(
                        text="TCP reachable (no credentials checked)", text_color=Theme.SUCCESS_TEXT))
            except Exception:
                self.after(0, lambda: self.db_status.configure(
                    text="Could not open TCP to host:port.", text_color="#ef4444"))

        threading.Thread(target=run, daemon=True).start()

    def _browse_bin(self):
        d = filedialog.askdirectory(title="Select MariaDB/MySQL 'bin' folder")
        if d:
            self.mariadb_bin.delete(0, "end")
            self.mariadb_bin.insert(0, d)
            # Save immediately to persist across restarts
            try:
                self._save()
            except Exception:
                pass
