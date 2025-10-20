#!/usr/bin/env python3
"""
Tekpro Backup - Windows Server 2012 Compatible Version
Simplified entry point with enhanced compatibility
"""

import sys
import os
from pathlib import Path

def check_compatibility():
    """Check Windows Server 2012 compatibility"""
    print(f"Python version: {sys.version}")
    print(f"Platform: {sys.platform}")
    
    # Check minimum requirements
    if sys.version_info < (3, 8):
        print("ERROR: Python 3.8+ required for Windows Server 2012 compatibility")
        return False
        
    return True

def main():
    """Main entry point with error handling for Server 2012"""
    try:
        print("="*60)
        print("🚀 TEKPRO BACKUP - Windows Server 2012 Edition")
        print("="*60)
        
        if not check_compatibility():
            input("Press Enter to exit...")
            return 1
            
        # Import with error handling
        try:
            from ui.main_window import BackupApp
        except ImportError as e:
            print(f"ERROR: Failed to import UI components: {e}")
            print("This may indicate missing dependencies or compatibility issues.")
            input("Press Enter to exit...")
            return 1
            
        # Create and run app
        try:
            app = BackupApp(title="Tekpro Backup (Server 2012)", version="v2.0-server2012")
            print("✅ Application initialized successfully")
            app.mainloop()
            
        except Exception as e:
            print(f"ERROR: Application failed to start: {e}")
            import traceback
            traceback.print_exc()
            input("Press Enter to exit...")
            return 1
            
    except KeyboardInterrupt:
        print("\n🛑 Application interrupted by user")
        return 0
    except Exception as e:
        print(f"FATAL ERROR: {e}")
        import traceback
        traceback.print_exc()
        input("Press Enter to exit...")
        return 1

if __name__ == "__main__":
    sys.exit(main())
