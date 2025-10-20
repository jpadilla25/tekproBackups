# core/lab.py
from __future__ import annotations
from pathlib import Path

DEFAULT_LAB_DIR = Path("C:/TekproDef")
CTRL_FILENAME = "ctrl.t"

def read_first_line(file_path: Path) -> str | None:
    for enc in ("utf-8", "latin-1"):
        try:
            with open(file_path, "r", encoding=enc, errors="ignore") as f:
                line = f.readline().strip()
                if line:
                    return line
        except Exception:
            continue
    return None

def detect_license_in_dir(base_dir: Path) -> str | None:
    try:
        ctrl = base_dir / CTRL_FILENAME
        if ctrl.exists():
            return read_first_line(ctrl)
    except Exception:
        pass
    return None
