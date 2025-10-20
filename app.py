import os
import shutil
import threading
import zipfile
from datetime import datetime
from pathlib import Path
import humanize

import customtkinter as ctk
from tkinter import filedialog, messagebox
from PIL import Image

APP_TITLE = "Tekpro Backup"
APP_VERSION = "v0.1"
LOGO_PATH = Path.cwd() / "assets" / "logo.png"

# ------------------ Utilidades ------------------
def count_files_and_size(folder: Path) -> tuple[int, int]:
    total_files, total_bytes = 0, 0
    for root, _, files in os.walk(folder):
        for f in files:
            total_files += 1
            try:
                total_bytes += (Path(root) / f).stat().st_size
            except Exception:
                pass
    return total_files, total_bytes

def zip_folder(folder: Path, out_zip: Path, progress_cb=None, status_cb=None):
    folder = folder.resolve()
    out_zip.parent.mkdir(parents=True, exist_ok=True)

    total_files, _ = count_files_and_size(folder)
    processed = 0
    if total_files == 0:
        raise RuntimeError("La carpeta seleccionada está vacía.")

    if status_cb: status_cb("Preparando compresión…")

    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(folder):
            root_path = Path(root)
            for f in files:
                full_path = root_path / f
                arcname = full_path.relative_to(folder)
                zf.write(full_path, arcname)
                processed += 1
                if progress_cb:
                    progress_cb(min(100, int(processed * 100 / total_files)))

    if status_cb: status_cb(f"ZIP generado: {out_zip.name}")

# ------------------ App ------------------
class BackupApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1000x600")
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        # Estado
        self.selected_folder: Path | None = None
        self.backup_thread: threading.Thread | None = None
        self.is_running = False

        # Opciones de destino
        self.use_local_var = ctk.BooleanVar(value=True)
        self.use_server_var = ctk.BooleanVar(value=False)

        self._build_ui()

    def _build_ui(self):
        root = ctk.CTkFrame(self, fg_color=("gray90", "gray13"), corner_radius=0)
        root.pack(fill="both", expand=True)

        # Topbar
        topbar = ctk.CTkFrame(root, height=72)
        topbar.pack(fill="x", padx=18, pady=(18, 10))
        topbar.grid_columnconfigure(1, weight=1)

        # Logo
        if LOGO_PATH.exists():
            try:
                img = Image.open(LOGO_PATH)
                ratio = img.width / img.height if img.height else 1
                target_h = 44
                target_w = int(target_h * ratio)
                img = img.resize((target_w, target_h), Image.LANCZOS)
                self.logo_ctk = ctk.CTkImage(light_image=img, dark_image=img, size=(target_w, target_h))
                ctk.CTkLabel(topbar, image=self.logo_ctk, text="").grid(row=0, column=0, padx=(12, 14), pady=12, sticky="w")
            except Exception as e:
                print(f"No se pudo cargar el logo: {e}")

        title_wrap = ctk.CTkFrame(topbar, fg_color="transparent")
        title_wrap.grid(row=0, column=1, sticky="nsew")
        ctk.CTkLabel(title_wrap, text=APP_TITLE, font=("Segoe UI", 22, "bold")).pack(anchor="w")
        ctk.CTkLabel(title_wrap, text="Gestor de respaldos locales (ZIP) — Destinos: copia local y/o servidor", font=("Segoe UI", 13)).pack(anchor="w")

        ctk.CTkLabel(
            topbar, text=APP_VERSION, font=("Segoe UI", 12, "bold"),
            fg_color=("gray85", "#0f172a"), text_color=("black", "white"),
            corner_radius=8, padx=10, pady=6
        ).grid(row=0, column=2, padx=12, pady=12, sticky="e")

        # Layout principal (izquierda 65% / derecha 35%)
        content = ctk.CTkFrame(root)
        content.pack(fill="both", expand=True, padx=18, pady=(6, 14))
        content.grid_columnconfigure(0, weight=5, uniform="cols")
        content.grid_columnconfigure(1, weight=3, uniform="cols")
        content.grid_rowconfigure(0, weight=1)
        content.grid_rowconfigure(1, weight=1)

        # ------------------ IZQUIERDA: Configuración rápida ------------------
        left_card = ctk.CTkFrame(content, corner_radius=14)
        left_card.grid(row=0, column=0, rowspan=2, sticky="nsew", padx=(0, 10))
        left_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(left_card, text="Configuración rápida", font=("Segoe UI", 18, "bold")).grid(
            row=0, column=0, sticky="w", padx=18, pady=(18, 10)
        )

        # Selección de carpeta origen
        select_block = ctk.CTkFrame(left_card, fg_color=("gray94", "gray15"))
        select_block.grid(row=1, column=0, sticky="ew", padx=18, pady=(2, 12))
        select_block.grid_columnconfigure(0, weight=1)
        self.folder_entry = ctk.CTkEntry(select_block, placeholder_text="Selecciona una carpeta origen…")
        self.folder_entry.grid(row=0, column=0, sticky="ew", padx=(14, 8), pady=14, ipady=2)
        ctk.CTkButton(select_block, text="Buscar…", width=120, command=self.select_folder).grid(row=0, column=1, padx=(0, 14), pady=14)

        # Resumen de carpeta
        summary_block = ctk.CTkFrame(left_card, fg_color=("gray94", "gray15"))
        summary_block.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 12))
        summary_block.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(summary_block, text="Resumen de carpeta", font=("Segoe UI", 14, "bold")).grid(row=0, column=0, sticky="w", padx=14, pady=(12, 4))
        self.path_label = ctk.CTkLabel(summary_block, text="— Sin carpeta seleccionada —", anchor="w", wraplength=560, justify="left")
        self.path_label.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 10))
        stats_row = ctk.CTkFrame(summary_block, fg_color=("gray92", "gray18"))
        stats_row.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 12))
        stats_row.grid_columnconfigure(0, weight=1)
        self.files_stat = ctk.CTkLabel(stats_row, text="Archivos: —", font=("Segoe UI", 13))
        self.size_stat  = ctk.CTkLabel(stats_row, text="Tamaño estimado: —", font=("Segoe UI", 13))
        self.files_stat.grid(row=0, column=0, sticky="w", padx=12, pady=(10, 2))
        self.size_stat.grid(row=1, column=0, sticky="w", padx=12, pady=(0, 10))

        # Destinos (NUEVO): copia local y/o servidor
        destinations_block = ctk.CTkFrame(left_card, fg_color=("gray94", "gray15"))
        destinations_block.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 12))
        destinations_block.grid_columnconfigure(1, weight=1)

        # Check: copia local
        self.cb_local = ctk.CTkCheckBox(
            destinations_block, text="Guardar copia local",
            variable=self.use_local_var, command=self._toggle_local_ui
        )
        self.cb_local.grid(row=0, column=0, sticky="w", padx=14, pady=(14, 6), columnspan=2)

        # Ruta destino local + botón
        self.local_dest_entry = ctk.CTkEntry(destinations_block)
        self.local_dest_entry.grid(row=1, column=0, sticky="ew", padx=(14, 8), pady=(0, 14))
        self.local_dest_entry.insert(0, str(Path.cwd() / "backups"))
        ctk.CTkButton(destinations_block, text="Cambiar…", width=110, command=self.select_local_dest).grid(
            row=1, column=1, padx=(0, 14), pady=(0, 14), sticky="e"
        )

        # Check: servidor (pendiente implementación)
        self.cb_server = ctk.CTkCheckBox(
            destinations_block, text="Subir al servidor (pendiente de configurar)",
            variable=self.use_server_var
        )
        self.cb_server.grid(row=2, column=0, sticky="w", padx=14, pady=(0, 14), columnspan=2)

        # Acciones
        actions_block = ctk.CTkFrame(left_card, fg_color=("gray94", "gray15"))
        actions_block.grid(row=4, column=0, sticky="ew", padx=18, pady=(0, 18))
        actions_block.grid_columnconfigure(1, weight=1)
        self.start_btn = ctk.CTkButton(actions_block, text="Iniciar backup", width=180, state="disabled", command=self.start_backup)
        self.start_btn.grid(row=0, column=0, padx=(14, 10), pady=14)
        ctk.CTkButton(actions_block, text="Abrir destino local", width=160, command=self.open_backups_dir).grid(row=0, column=1, padx=(0, 14), pady=14, sticky="w")

        # ------------------ DERECHA: Progreso + Estado ------------------
        right_top = ctk.CTkFrame(content, corner_radius=14)
        right_top.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        right_top.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(right_top, text="Progreso", font=("Segoe UI", 16, "bold")).grid(row=0, column=0, sticky="w", padx=16, pady=(16, 8))
        prog_box = ctk.CTkFrame(right_top, fg_color=("gray94", "gray15"))
        prog_box.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 16))
        prog_box.grid_columnconfigure(0, weight=1)
        self.progress = ctk.CTkProgressBar(prog_box); self.progress.grid(row=0, column=0, sticky="ew", padx=14, pady=(16, 8)); self.progress.set(0)
        self.percent_label = ctk.CTkLabel(prog_box, text="0%", width=40, anchor="e"); self.percent_label.grid(row=0, column=1, sticky="e", padx=(0, 14))

        right_bottom = ctk.CTkFrame(content, corner_radius=14)
        right_bottom.grid(row=1, column=1, sticky="nsew", padx=(10, 0), pady=(10, 0))
        right_bottom.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(right_bottom, text="Estado", font=("Segoe UI", 16, "bold")).grid(row=0, column=0, sticky="w", padx=16, pady=(16, 8))
        self.status_label = ctk.CTkLabel(right_bottom, text="Listo.", anchor="w", justify="left", font=("Segoe UI", 12), wraplength=360)
        self.status_label.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 16))

        # Footer
        ctk.CTkLabel(root, text="© Tekpro — Copia local y envío a servidor (próximo).", font=("Segoe UI", 11)).pack(fill="x", padx=18, pady=(0, 12))

        # Inicializa estado UI
        self._toggle_local_ui()

    # ------------------ Lógica ------------------
    def _toggle_local_ui(self):
        enabled = self.use_local_var.get()
        self.local_dest_entry.configure(state="normal" if enabled else "disabled")

    def select_folder(self):
        path = filedialog.askdirectory(title="Selecciona la carpeta a respaldar")
        if not path:
            return
        self.selected_folder = Path(path)
        self.folder_entry.delete(0, "end")
        self.folder_entry.insert(0, str(self.selected_folder))

        self.path_label.configure(text=str(self.selected_folder))
        self.files_stat.configure(text="Archivos: calculando…")
        self.size_stat.configure(text="Tamaño estimado: calculando…")
        self.start_btn.configure(state="disabled")

        def analyze():
            try:
                total_files, total_bytes = count_files_and_size(self.selected_folder)
                self.after(0, lambda: self.files_stat.configure(text=f"Archivos: {total_files:,}".replace(",", ".")))
                self.after(0, lambda: self.size_stat.configure(text=f"Tamaño estimado: {humanize.naturalsize(total_bytes, binary=True)}"))
            finally:
                self.after(0, lambda: self.start_btn.configure(state="normal"))

        threading.Thread(target=analyze, daemon=True).start()

    def select_local_dest(self):
        dest = filedialog.askdirectory(title="Selecciona destino para la copia local")
        if dest:
            self.local_dest_entry.delete(0, "end")
            self.local_dest_entry.insert(0, dest)

    def start_backup(self):
        if self.is_running:
            return
        if not self.selected_folder or not self.selected_folder.exists():
            messagebox.showerror("Error", "Selecciona una carpeta válida.")
            return

        want_local = self.use_local_var.get()
        want_server = self.use_server_var.get()

        # Si ninguna opción está marcada -> no hace nada (solicitado)
        if not want_local and not want_server:
            self._set_status("No hay destinos seleccionados. No se realizará ninguna acción.")
            return

        # Rutas
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        tmp_dir = Path.cwd() / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        zip_name = f"backup_{self.selected_folder.name}_{timestamp}.zip"
        tmp_zip = tmp_dir / zip_name

        # Destino local (si aplica)
        local_dir = None
        if want_local:
            raw = (self.local_dest_entry.get() or "").strip()
            local_dir = Path(raw) if raw else (Path.cwd() / "backups")
            try:
                local_dir.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                messagebox.showerror("Destino local inválido", f"No se pudo crear/acceder al destino local:\n{e}")
                return

        self.is_running = True
        self.start_btn.configure(state="disabled")
        self._set_status("Iniciando backup…")
        self._set_progress_percent(0)

        def task():
            local_path = None
            try:
                # 1) Comprimir a staging (tmp)
                zip_folder(
                    self.selected_folder,
                    tmp_zip,
                    progress_cb=lambda p: self.after(0, self._set_progress_percent, p),
                    status_cb=lambda t: self.after(0, self._set_status, t),
                )

                # 2) Copiar/Mover a destino local si aplica
                if want_local and local_dir:
                    try:
                        local_path = local_dir / zip_name
                        shutil.copy2(tmp_zip, local_path)
                        self.after(0, self._set_status, f"Copia local creada: {local_path}")
                    except Exception as e:
                        self.after(0, self._set_status, f"✖ Error copiando a destino local: {e}")

                # 3) Servidor (placeholder)
                server_msg = ""
                if want_server:
                    server_msg = "Marcaste enviar al servidor: queda pendiente de configuración."
                    # Aquí luego: colas/envío SFTP/FTP/S3; por ahora conservamos tmp_zip

                # 4) Limpieza: si NO se quiere servidor, podemos borrar staging
                if not want_server:
                    try:
                        tmp_zip.unlink(missing_ok=True)
                    except Exception:
                        pass

                # 5) Resumen final
                summary = "✔ Backup completado."
                if want_local and local_path:
                    summary += f"\n• Copia local: {local_path}"
                if want_server:
                    summary += f"\n• Servidor: pendiente (archivo en staging: {tmp_zip.name})"
                self.after(0, self._set_status, summary)
                self.after(0, self._set_progress_percent, 100)

            except Exception as e:
                self.after(0, self._set_status, f"✖ Error: {e}")
                messagebox.showerror("Error en backup", str(e))
            finally:
                self.after(0, self._unlock_ui)

        self.backup_thread = threading.Thread(target=task, daemon=True)
        self.backup_thread.start()

    # -------- Helpers UI --------
    def _unlock_ui(self):
        self.is_running = False
        self.start_btn.configure(state="normal" if self.selected_folder else "disabled")

    def _set_progress_percent(self, percent: int):
        percent = max(0, min(100, int(percent)))
        self.progress.set(percent / 100)
        self.percent_label.configure(text=f"{percent}%")

    def _set_status(self, text: str):
        self.status_label.configure(text=text)

    def open_backups_dir(self):
        # Abre la carpeta elegida para la copia local; si está desactivada, abre ./backups
        dest = (self.local_dest_entry.get() or "").strip() if self.use_local_var.get() else str(Path.cwd() / "backups")
        path = Path(dest)
        path.mkdir(parents=True, exist_ok=True)
        os.startfile(str(path))

# --------- main ----------
if __name__ == "__main__":
    app = BackupApp()
    app.mainloop()
