# core/backup.py
from __future__ import annotations
from pathlib import Path
import os
import zipfile
import time
from typing import Iterable

# Extensiones típicamente ya comprimidas (no vale la pena recomprimir)
_COMPRESSED_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp",
    ".mp3", ".wav", ".ogg", ".flac",
    ".mp4", ".mkv", ".mov", ".avi", ".wmv",
    ".zip", ".7z", ".rar", ".gz", ".bz2", ".xz",
    ".pdf", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp",
    ".apk", ".ipa", ".dmg", ".iso"
}

def _should_store(path: Path, store_small_under: int) -> bool:
    """
    True si conviene guardar sin compresión (ZIP_STORED):
    - extensión ya comprimida
    - o archivo muy pequeño (menor a store_small_under bytes)
    """
    try:
        if path.suffix.lower() in _COMPRESSED_EXTS:
            return True
        if store_small_under > 0 and path.stat().st_size < store_small_under:
            return True
    except Exception:
        # Si falla stat(), mejor no perder el archivo: lo comprimimos rápido
        pass
    return False


def count_files_and_size(root: Path) -> tuple[int, int]:
    """Cuenta archivos y bytes totales (sin exclusiones)."""
    root = Path(root)
    total_files = 0
    total_bytes = 0
    for r, _, files in os.walk(root):
        for f in files:
            p = Path(r) / f
            try:
                total_files += 1
                total_bytes += p.stat().st_size
            except Exception:
                pass
    return total_files, total_bytes


def zip_folder(
    src_folder: Path,
    zip_path: Path,
    *,
    exclude_subdirs: Iterable[str] | None = None,
    progress_cb=None,
    status_cb=None,
    # ---- Opciones de performance ----
    compresslevel: int = 1,          # 1 = más rápido, 9 = más compresión
    store_small_under: int = 16 * 1024,  # <16 KiB no compensa comprimir
    allow_zip64: bool = True,
    status_every: int = 100,         # emite status cada N archivos
) -> None:
    """
    Comprime src_folder en zip_path con foco en VELOCIDAD.
    - exclude_subdirs: nombres de subcarpetas de PRIMER NIVEL a excluir.
    - progress_cb(percent:int): callback de progreso 0..100
    - status_cb(text:str): callback de estado
    - compresslevel: nivel zlib (1 rápido / 9 máximo)
    - store_small_under: archivos menores a este umbral van como ZIP_STORED
    - allow_zip64: permite ZIP64 para archivos grandes
    - status_every: frecuencia de mensajes de estado
    """
    import os
    try:
        import psutil
    except ImportError:
        psutil = None
    
    # CPU core detection for optimal performance
    max_workers = max(1, min(os.cpu_count() - 1, 4))  # Leave 1 core free, cap at 4
    
    src_folder = Path(src_folder).resolve()
    zip_path = Path(zip_path)
    zip_path.parent.mkdir(parents=True, exist_ok=True)

    ex = set((exclude_subdirs or []))

    # Primer pase: contar archivos (respetando exclusiones de primer nivel)
    total_files = 0
    for root, dirs, files in os.walk(src_folder):
        if Path(root).resolve() == src_folder:
            # Excluir solo subcarpetas directas (primer nivel)
            dirs[:] = [d for d in dirs if d not in ex]
        total_files += len(files)

    done = 0
    last_status_time = 0.0

    with zipfile.ZipFile(
        zip_path,
        mode="w",
        compression=zipfile.ZIP_DEFLATED,  # default; podremos cambiar por archivo
        compresslevel=compresslevel,
        allowZip64=allow_zip64,
    ) as zf:
        for root, dirs, files in os.walk(src_folder):
            if Path(root).resolve() == src_folder:
                # Excluir solo subcarpetas directas (primer nivel)
                dirs[:] = [d for d in dirs if d not in ex]

            for f in files:
                # System load check every 20 files
                if done % 20 == 0 and psutil:
                    try:
                        if psutil.cpu_percent(interval=0.1) > 85:
                            time.sleep(0.2)  # Brief pause if system struggling
                    except Exception:
                        pass
                
                abs_f = Path(root) / f
                rel = abs_f.relative_to(src_folder).as_posix()

                # Decidir compresión por archivo
                if _should_store(abs_f, store_small_under):
                    # Guardar sin compresión
                    try:
                        zf.write(abs_f, rel, compress_type=zipfile.ZIP_STORED)
                    except TypeError:
                        # Compatibilidad por si write() no acepta compress_type en versiones raras
                        zf.write(abs_f, rel)
                else:
                    # Comprimir DEFLATE (nivel rápido)
                    try:
                        zf.write(abs_f, rel, compress_type=zipfile.ZIP_DEFLATED, compresslevel=compresslevel)
                    except TypeError:
                        # Fallback (algunos Python antiguos no soportan compresslevel por archivo)
                        zf.write(abs_f, rel)

                # Large file yielding to prevent UI freeze
                try:
                    file_size_mb = abs_f.stat().st_size / (1024 * 1024)
                    if file_size_mb > 50:  # Files larger than 50MB
                        time.sleep(0.001)  # Tiny yield to prevent UI freeze
                except Exception:
                    pass

                done += 1

                if total_files and progress_cb:
                    try:
                        progress_cb(int(done * 100 / total_files))
                    except Exception:
                        pass

                # Reducir overhead de prints/callbacks
                if status_cb and (done % status_every == 0):
                    now = time.monotonic()
                    if now - last_status_time > 0.25:  # no más de ~4/s
                        last_status_time = now
                        try:
                            status_cb(f"Comprimiendo… {done}/{total_files}")
                        except Exception:
                            pass

    if status_cb:
        try:
            status_cb("Compresión finalizada.")
        except Exception:
            pass





# ////////////////////
# core/backup.py
# from __future__ import annotations
# from pathlib import Path
# import os
# import zipfile

# def count_files_and_size(root: Path) -> tuple[int, int]:
#     """Cuenta archivos y bytes totales (sin exclusiones)."""
#     root = Path(root)
#     total_files = 0
#     total_bytes = 0
#     for r, _, files in os.walk(root):
#         for f in files:
#             p = Path(r) / f
#             try:
#                 total_files += 1
#                 total_bytes += p.stat().st_size
#             except Exception:
#                 # Si falta permiso o archivo desapareció, lo saltamos
#                 pass
#     return total_files, total_bytes


# def zip_folder(
#     src_folder: Path,
#     zip_path: Path,
#     *,
#     exclude_subdirs: list[str] | set[str] | None = None,
#     progress_cb=None,
#     status_cb=None,
# ) -> None:
#     """
#     Comprime src_folder en zip_path.
#     - exclude_subdirs: nombres de subcarpetas de PRIMER NIVEL a excluir.
#     - progress_cb(percent:int): callback de progreso 0..100
#     - status_cb(text:str): callback de estado
#     """
#     src_folder = Path(src_folder).resolve()
#     zip_path = Path(zip_path)
#     zip_path.parent.mkdir(parents=True, exist_ok=True)

#     ex = set(exclude_subdirs or [])

#     # Primer pase: contar archivos (respetando exclusiones de 1er nivel)
#     total_files = 0
#     for root, dirs, files in os.walk(src_folder):
#         if Path(root).resolve() == src_folder:
#             # Excluir solo subcarpetas directas
#             dirs[:] = [d for d in dirs if d not in ex]
#         total_files += len(files)

#     done = 0
#     with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
#         for root, dirs, files in os.walk(src_folder):
#             if Path(root).resolve() == src_folder:
#                 dirs[:] = [d for d in dirs if d not in ex]
#             for f in files:
#                 abs_f = Path(root) / f
#                 rel = abs_f.relative_to(src_folder)
#                 # Usar / en el nombre dentro del zip
#                 zf.write(abs_f, rel.as_posix())
#                 done += 1
#                 if total_files and progress_cb:
#                     try:
#                         progress_cb(int(done * 100 / total_files))
#                     except Exception:
#                         pass
#                 if status_cb and (done % 50 == 0):
#                     try:
#                         status_cb(f"Comprimiendo… {done}/{total_files}")
#                     except Exception:
#                         pass

#     if status_cb:
#         try:
#             status_cb("Compresión finalizada.")
#         except Exception:
#             pass
