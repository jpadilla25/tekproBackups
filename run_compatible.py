#!/usr/bin/env python3
"""
Tekpro Backup - Ultra-Compatible Entry Point
Designed for Windows Server 2008 R2 / 2012 / 2016
"""

import sys
import os
import traceback
from pathlib import Path

def setup_compatibility():
    """Setup compatibility settings for old Windows versions"""
    if sys.platform == 'win32':
        # Set DPI awareness for old Windows
        try:
            import ctypes
            from ctypes import wintypes
            
            # Try to set DPI awareness (may fail on very old systems)
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except:
                try:
                    ctypes.windll.user32.SetProcessDPIAware()
                except:
                    pass
        except:
            pass
        
        # Set environment variables for Tkinter
        if hasattr(sys, '_MEIPASS'):
            # PyInstaller bundle
            base_path = sys._MEIPASS
        else:
            # Development mode
            base_path = os.path.dirname(os.path.abspath(__file__))
        
        # Try to set TCL/TK paths
        for tcl_ver in ['8.6', '8.5', '8.4']:
            tcl_path = os.path.join(base_path, 'tcl', f'tcl{tcl_ver}')
            tk_path = os.path.join(base_path, 'tcl', f'tk{tcl_ver}')
            if os.path.exists(tcl_path):
                os.environ['TCL_LIBRARY'] = tcl_path
                break
        
        for tk_ver in ['8.6', '8.5', '8.4']:
            tk_path = os.path.join(base_path, 'tcl', f'tk{tk_ver}')
            if os.path.exists(tk_path):
                os.environ['TK_LIBRARY'] = tk_path
                break

def check_system_requirements():
    """Check if system meets minimum requirements"""
    print("🔍 Checking system compatibility...")
    print(f"   Python: {sys.version}")
    print(f"   Platform: {sys.platform}")
    print(f"   Architecture: {sys.maxsize > 2**32 and '64-bit' or '32-bit'}")
    
    # Check Python version
    if sys.version_info < (3, 8):
        print("❌ ERROR: Python 3.8+ required")
        return False
    
    # Check Windows version
    if sys.platform == 'win32':
        try:
            import platform
            win_ver = platform.win32_ver()
            print(f"   Windows: {win_ver[0]} {win_ver[1]}")
        except:
            print("   Windows: Version detection failed")
    
    return True

def test_imports():
    """Test critical imports with detailed error reporting"""
    critical_modules = [
        ('tkinter', 'GUI framework'),
        ('PIL', 'Image processing'),
        ('customtkinter', 'Modern GUI'),
        ('requests', 'HTTP client'),
        ('pathlib', 'Path handling'),
    ]
    
    failed_imports = []
    
    for module, description in critical_modules:
        try:
            __import__(module)
            print(f"   ✅ {module} ({description})")
        except ImportError as e:
            print(f"   ❌ {module} ({description}): {e}")
            failed_imports.append((module, str(e)))
        except Exception as e:
            print(f"   ⚠️  {module} ({description}): {e}")
            failed_imports.append((module, str(e)))
    
    return failed_imports

def main():
    """Main entry point with comprehensive error handling"""
    try:
        print("=" * 70)
        print("🚀 TEKPRO BACKUP - Ultra-Compatible Edition")
        print("   Designed for Windows Server 2008 R2 / 2012 / 2016")
        print("=" * 70)
        
        # Setup compatibility
        setup_compatibility()
        
        # Check system requirements
        if not check_system_requirements():
            input("\nPress Enter to exit...")
            return 1
        
        # Test imports
        print("\n🔍 Testing critical imports...")
        failed_imports = test_imports()
        
        if failed_imports:
            print(f"\n❌ {len(failed_imports)} critical modules failed to import:")
            for module, error in failed_imports:
                print(f"   • {module}: {error}")
            print("\nThis may indicate:")
            print("   • Missing Visual C++ Redistributable 2015-2022")
            print("   • Incompatible Windows version")
            print("   • Missing system dependencies")
            input("\nPress Enter to exit...")
            return 1
        
        print("\n✅ All critical modules loaded successfully")
        
        # Import and start the main application
        print("\n🚀 Starting Tekpro Backup...")
        try:
            from ui.main_window import BackupApp
            app = BackupApp(title="Tekpro Backup (Compatible)", version="v2.0-compatible")
            print("✅ Application initialized successfully")
            app.mainloop()
            
        except Exception as e:
            print(f"\n❌ Application failed to start: {e}")
            print("\nDetailed error:")
            traceback.print_exc()
            input("\nPress Enter to exit...")
            return 1
            
    except KeyboardInterrupt:
        print("\n🛑 Application interrupted by user")
        return 0
    except Exception as e:
        print(f"\n💥 FATAL ERROR: {e}")
        print("\nFull traceback:")
        traceback.print_exc()
        input("\nPress Enter to exit...")
        return 1

if __name__ == "__main__":
    sys.exit(main())
