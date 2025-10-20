# Runtime hook for Windows Server compatibility
import sys
import os

# Ensure critical modules are available before anything else
try:
    # Test critical standard library modules
    import xml
    import xml.etree.ElementTree
    import pkg_resources
    import email
    import html
except ImportError as e:
    print(f"CRITICAL: Missing standard library module: {e}")
    print("This indicates a PyInstaller packaging issue.")

# Set compatibility flags for old Windows versions
if sys.platform == 'win32':
    # Disable DPI awareness for better compatibility with old Windows
    try:
        import ctypes
        # Try the old method first (Windows 7/Server 2008 R2)
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except:
            # If that fails, try the newer method (Windows 8.1+)
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except:
                # If both fail, disable DPI awareness completely
                pass
    except:
        pass
    
    # CRITICAL: Disable CustomTkinter DPI awareness for old Windows
    os.environ['CTK_DISABLE_HIGH_DPI'] = '1'
    os.environ['CTK_SCALING'] = '1.0'
    
    # Patch CustomTkinter DPI functions to prevent crashes
    try:
        import ctypes
        from ctypes import wintypes
        
        # Create dummy functions for missing DPI functions
        def dummy_SetProcessDpiAwareness(*args, **kwargs):
            return 0  # S_OK
            
        def dummy_GetDpiForWindow(*args, **kwargs):
            return 96  # Standard DPI
            
        def dummy_GetDpiForSystem(*args, **kwargs):
            return 96  # Standard DPI
        
        # Monkey patch the missing functions
        if not hasattr(ctypes.windll.shcore, 'SetProcessDpiAwareness'):
            ctypes.windll.shcore.SetProcessDpiAwareness = dummy_SetProcessDpiAwareness
            
        if not hasattr(ctypes.windll.user32, 'GetDpiForWindow'):
            ctypes.windll.user32.GetDpiForWindow = dummy_GetDpiForWindow
            
        if not hasattr(ctypes.windll.user32, 'GetDpiForSystem'):
            ctypes.windll.user32.GetDpiForSystem = dummy_GetDpiForSystem
            
    except Exception as e:
        print(f"Warning: Could not patch DPI functions: {e}")
    
    # Set environment variables for better Tkinter compatibility
    if hasattr(sys, '_MEIPASS'):
        base_path = sys._MEIPASS
        
        # Try multiple TCL/TK versions for compatibility
        for version in ['8.6', '8.5', '8.4']:
            tcl_path = os.path.join(base_path, 'tcl', f'tcl{version}')
            tk_path = os.path.join(base_path, 'tcl', f'tk{version}')
            
            if os.path.exists(tcl_path):
                os.environ['TCL_LIBRARY'] = tcl_path
            if os.path.exists(tk_path):
                os.environ['TK_LIBRARY'] = tk_path
                
        # Alternative paths
        for alt_path in ['tcl8', 'tk']:
            full_path = os.path.join(base_path, alt_path)
            if os.path.exists(full_path):
                if 'tcl' in alt_path.lower():
                    os.environ['TCL_LIBRARY'] = full_path
                if 'tk' in alt_path.lower():
                    os.environ['TK_LIBRARY'] = full_path
    
    # Force software rendering for old graphics drivers
    os.environ['LIBGL_ALWAYS_SOFTWARE'] = '1'
    
    # Disable Windows error reporting for cleaner crashes
    try:
        import ctypes
        SEM_NOGPFAULTERRORBOX = 0x0002
        ctypes.windll.kernel32.SetErrorMode(SEM_NOGPFAULTERRORBOX)
    except:
        pass
    
    # Set additional compatibility environment variables
    os.environ['PYTHONDONTWRITEBYTECODE'] = '1'  # Don't create .pyc files
    os.environ['PYTHONIOENCODING'] = 'utf-8'     # Force UTF-8 encoding
