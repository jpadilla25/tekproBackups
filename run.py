#!/usr/bin/env python3
# run.py - Entry point for PyInstaller
from ui.main_window import BackupApp
import tkinter as tk
import sys, os, atexit, subprocess
import msvcrt
from core.config import appdata_dir

def _acquire_single_instance_lock():
    try:
        lock_path = appdata_dir() / "instance.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(lock_path, "w")
        try:
            # Lock 1 byte non-blocking. If it fails, another instance holds it.
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            try: fh.close()
            except Exception: pass
            return None
        def _release():
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            except Exception:
                pass
            try:
                fh.close()
            except Exception:
                pass
            try:
                lock_path.unlink(missing_ok=True)
            except Exception:
                pass
        atexit.register(_release)
        return fh
    except Exception:
        return object()

def _cleanup_leftover_relaunchers():
    # Remove any scheduled task or RunOnce entry created by older versions (hidden)
    try:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
    except Exception:
        si = None
    cf = 0
    try:
        if hasattr(subprocess, 'CREATE_NO_WINDOW'):
            cf |= subprocess.CREATE_NO_WINDOW
        if hasattr(subprocess, 'DETACHED_PROCESS'):
            cf |= subprocess.DETACHED_PROCESS
    except Exception:
        pass
    try:
        subprocess.run(
            ['schtasks', '/Delete', '/TN', 'TekproBackup_Restart', '/F'],
            capture_output=True, text=True, startupinfo=si, creationflags=cf
        )
    except Exception:
        pass
    try:
        subprocess.run(
            ['reg', 'delete', r'HKCU\Software\Microsoft\Windows\CurrentVersion\RunOnce', '/v', 'TekproBackup', '/f'],
            capture_output=True, text=True, startupinfo=si, creationflags=cf
        )
    except Exception:
        pass

if __name__ == "__main__":
    # Ensure single instance
    _lock = _acquire_single_instance_lock()
    if _lock is None:
        # Already running; exit quietly
        sys.exit(0)
    # Cleanup any leftover relaunch artifacts from previous updates
    _cleanup_leftover_relaunchers()

    app = BackupApp(title="Tekpro Backup", version="v1.0")
    try:
        app.mainloop()
    except KeyboardInterrupt:
        try:
            app._quit_app()
        except Exception:
            pass
    except tk.TclError as e:
        # Ignore shutdown race conditions like: "can't invoke wm command: application has been destroyed"
        msg = str(e).lower()
        if "application has been destroyed" in msg or "can't invoke \"wm\" command" in msg:
            try:
                app._quit_app()
            except Exception:
                pass
            sys.exit(0)
        else:
            raise
