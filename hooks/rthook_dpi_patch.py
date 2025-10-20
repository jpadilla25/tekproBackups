# Early runtime hook to patch DPI functions before CustomTkinter loads
# This must run BEFORE any GUI components are imported

import sys
import os

# Set environment variables to disable DPI awareness
os.environ['CTK_DISABLE_HIGH_DPI'] = '1'
os.environ['CTK_SCALING'] = '1.0'
os.environ['QT_AUTO_SCREEN_SCALE_FACTOR'] = '0'
os.environ['QT_SCALE_FACTOR'] = '1'

# CRITICAL: Monkey patch CustomTkinter scaling to prevent division by zero
def patch_customtkinter_scaling():
    try:
        import customtkinter.windows.widgets.scaling.scaling_base_class as scaling_base
        
        # Store original methods
        original_init = scaling_base.CTkScalingBaseClass.__init__
        original_reverse_scaling = getattr(scaling_base.CTkScalingBaseClass, '_reverse_window_scaling', None)
        
        def safe_init(self, *args, **kwargs):
            # Set safe default scaling values
            self._window_scaling = 1.0
            self._widget_scaling = 1.0
            try:
                original_init(self, *args, **kwargs)
            except:
                # If original init fails, use safe defaults
                pass
        
        def safe_reverse_scaling(self, value):
            try:
                if hasattr(self, '_window_scaling') and self._window_scaling != 0:
                    return value / self._window_scaling
                else:
                    return value  # No scaling if window_scaling is 0 or missing
            except (ZeroDivisionError, AttributeError):
                return value  # Return original value if any error
        
        # Apply patches
        scaling_base.CTkScalingBaseClass.__init__ = safe_init
        if original_reverse_scaling:
            scaling_base.CTkScalingBaseClass._reverse_window_scaling = safe_reverse_scaling
            
        print("✅ CustomTkinter scaling patched to prevent division by zero")
        
    except ImportError:
        # CustomTkinter not imported yet, will patch later
        pass
    except Exception as e:
        print(f"⚠️  Could not patch CustomTkinter scaling: {e}")

# Apply the patch
patch_customtkinter_scaling()

if sys.platform == 'win32':
    try:
        import ctypes
        from ctypes import wintypes
        
        # Patch ctypes.windll to add missing DPI functions as dummies
        class DummyDLL:
            def __init__(self):
                pass
                
            def SetProcessDpiAwareness(self, *args, **kwargs):
                return 0  # S_OK
                
            def GetDpiForWindow(self, *args, **kwargs):
                return 96  # Standard DPI
                
            def GetDpiForSystem(self, *args, **kwargs):
                return 96  # Standard DPI
        
        # Create comprehensive dummy shcore if it doesn't exist or is missing functions
        if not hasattr(ctypes.windll, 'shcore'):
            class ComprehensiveDummyDLL:
                def SetProcessDpiAwareness(self, *args, **kwargs):
                    return 0  # S_OK
                    
                def GetDpiForMonitor(self, hmonitor, dpiType, dpiX, dpiY):
                    # Set both X and Y DPI to 96 (standard DPI)
                    try:
                        if dpiX:
                            ctypes.c_uint.from_address(dpiX).value = 96
                        if dpiY:
                            ctypes.c_uint.from_address(dpiY).value = 96
                    except:
                        pass
                    return 0  # S_OK
                    
                def GetProcessDpiAwareness(self, *args, **kwargs):
                    return 0  # PROCESS_DPI_UNAWARE
                    
                def GetDpiForSystem(self, *args, **kwargs):
                    return 96  # Standard DPI
            
            ctypes.windll.shcore = ComprehensiveDummyDLL()
        else:
            # Patch missing functions in existing shcore
            if not hasattr(ctypes.windll.shcore, 'SetProcessDpiAwareness'):
                ctypes.windll.shcore.SetProcessDpiAwareness = lambda *args, **kwargs: 0
                
            if not hasattr(ctypes.windll.shcore, 'GetDpiForMonitor'):
                def dummy_GetDpiForMonitor(hmonitor, dpiType, dpiX, dpiY):
                    try:
                        if dpiX:
                            ctypes.c_uint.from_address(dpiX).value = 96
                        if dpiY:
                            ctypes.c_uint.from_address(dpiY).value = 96
                    except:
                        pass
                    return 0  # S_OK
                ctypes.windll.shcore.GetDpiForMonitor = dummy_GetDpiForMonitor
                
            if not hasattr(ctypes.windll.shcore, 'GetProcessDpiAwareness'):
                ctypes.windll.shcore.GetProcessDpiAwareness = lambda *args, **kwargs: 0
        
        # Patch user32 missing functions
        if not hasattr(ctypes.windll.user32, 'GetDpiForWindow'):
            ctypes.windll.user32.GetDpiForWindow = lambda *args, **kwargs: 96
            
        if not hasattr(ctypes.windll.user32, 'GetDpiForSystem'):
            ctypes.windll.user32.GetDpiForSystem = lambda *args, **kwargs: 96
            
        print("✅ DPI functions patched for Windows Server 2012 compatibility")
        
    except Exception as e:
        print(f"⚠️  Could not patch DPI functions: {e}")
        # Continue anyway, the environment variables should help
