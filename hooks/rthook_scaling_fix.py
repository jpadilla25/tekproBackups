# Late runtime hook to fix CustomTkinter scaling issues
# This runs after CustomTkinter is loaded

import sys
import os

# Force disable all scaling
os.environ['CTK_DISABLE_HIGH_DPI'] = '1'
os.environ['CTK_SCALING'] = '1.0'

def patch_scaling_tracker():
    """Patch the scaling tracker to prevent division by zero"""
    try:
        import customtkinter.windows.widgets.scaling.scaling_tracker as scaling_tracker
        
        # Store original methods
        original_activate = getattr(scaling_tracker.ScalingTracker, 'activate_high_dpi_awareness', None)
        original_add_window = getattr(scaling_tracker.ScalingTracker, 'add_window_dpi_scaling', None)
        original_get_window_dpi = getattr(scaling_tracker.ScalingTracker, 'get_window_dpi_scaling', None)
        
        def safe_activate_high_dpi_awareness(self):
            # Do nothing - disable DPI awareness completely
            print("🔒 DPI awareness activation blocked for Windows Server 2012 compatibility")
            return
            
        def safe_add_window_dpi_scaling(self, window):
            # Set safe default scaling
            try:
                window_id = str(window)
                self._window_dpi_scaling_dict[window_id] = 1.0
                print(f"🔧 Set safe DPI scaling (1.0) for window {window_id}")
            except:
                pass
            return
            
        def safe_get_window_dpi_scaling(self, window):
            # Always return 1.0 (no scaling)
            return 1.0
        
        # Apply patches
        if original_activate:
            scaling_tracker.ScalingTracker.activate_high_dpi_awareness = safe_activate_high_dpi_awareness
        if original_add_window:
            scaling_tracker.ScalingTracker.add_window_dpi_scaling = safe_add_window_dpi_scaling
        if original_get_window_dpi:
            scaling_tracker.ScalingTracker.get_window_dpi_scaling = safe_get_window_dpi_scaling
            
        print("✅ CustomTkinter ScalingTracker patched for Windows Server 2012")
        
    except ImportError:
        print("⚠️  CustomTkinter scaling_tracker not available for patching")
    except Exception as e:
        print(f"⚠️  Could not patch ScalingTracker: {e}")

def patch_scaling_base_class():
    """Patch the base scaling class to prevent division by zero and attribute errors"""
    try:
        import customtkinter.windows.widgets.scaling.scaling_base_class as scaling_base
        
        # Store original methods
        original_init = getattr(scaling_base.CTkScalingBaseClass, '__init__', None)
        original_reverse_scaling = getattr(scaling_base.CTkScalingBaseClass, '_reverse_window_scaling', None)
        original_apply_scaling = getattr(scaling_base.CTkScalingBaseClass, '_apply_window_scaling', None)
        original_apply_geometry_scaling = getattr(scaling_base.CTkScalingBaseClass, '_apply_geometry_scaling', None)
        
        def safe_init(self, *args, **kwargs):
            # Initialize with safe scaling values
            self._CTkScalingBaseClass__window_scaling = 1.0
            self._CTkScalingBaseClass__widget_scaling = 1.0
            self._window_scaling = 1.0
            self._widget_scaling = 1.0
            try:
                if original_init:
                    original_init(self, *args, **kwargs)
            except:
                # If original init fails, we already have safe defaults
                pass
        
        def safe_reverse_scaling(self, value):
            # Always return the original value (no reverse scaling)
            return float(value) if value is not None else 0.0
            
        def safe_apply_scaling(self, value):
            # Always return the original value (no scaling)
            return float(value) if value is not None else 0.0
            
        def safe_apply_geometry_scaling(self, geometry_string):
            # Return geometry string unchanged (no scaling)
            return str(geometry_string) if geometry_string is not None else ""
        
        # Apply patches
        if original_init:
            scaling_base.CTkScalingBaseClass.__init__ = safe_init
        if original_reverse_scaling:
            scaling_base.CTkScalingBaseClass._reverse_window_scaling = safe_reverse_scaling
        if original_apply_scaling:
            scaling_base.CTkScalingBaseClass._apply_window_scaling = safe_apply_scaling
        if original_apply_geometry_scaling:
            scaling_base.CTkScalingBaseClass._apply_geometry_scaling = safe_apply_geometry_scaling
            
        print("✅ CustomTkinter ScalingBaseClass patched for Windows Server 2012")
        
    except ImportError:
        print("⚠️  CustomTkinter scaling_base_class not available for patching")
    except Exception as e:
        print(f"⚠️  Could not patch ScalingBaseClass: {e}")

def patch_ctk_tk():
    """Patch the CTkTk class to prevent geometry scaling errors"""
    try:
        import customtkinter.windows.ctk_tk as ctk_tk
        
        # Store original methods
        original_geometry = getattr(ctk_tk.CTkTk, 'geometry', None)
        original_init = getattr(ctk_tk.CTkTk, '__init__', None)
        
        def safe_init(self, *args, **kwargs):
            # Initialize with safe scaling attributes
            self._CTkScalingBaseClass__window_scaling = 1.0
            self._CTkScalingBaseClass__widget_scaling = 1.0
            self._window_scaling = 1.0
            self._widget_scaling = 1.0
            try:
                if original_init:
                    original_init(self, *args, **kwargs)
            except:
                # If original init fails, use tkinter.Tk directly
                import tkinter as tk
                tk.Tk.__init__(self)
                
        def safe_geometry(self, geometry_string=None):
            # Handle geometry without scaling
            if geometry_string is None:
                # Get current geometry
                try:
                    import tkinter as tk
                    return tk.Tk.geometry(self)
                except:
                    return "1120x760+100+100"  # Default geometry
            else:
                # Set geometry without scaling
                try:
                    import tkinter as tk
                    return tk.Tk.geometry(self, str(geometry_string))
                except:
                    pass  # Ignore errors
        
        # Apply patches
        if original_init:
            ctk_tk.CTkTk.__init__ = safe_init
        if original_geometry:
            ctk_tk.CTkTk.geometry = safe_geometry
            
        print("✅ CustomTkinter CTkTk patched for Windows Server 2012")
        
    except ImportError:
        print("⚠️  CustomTkinter ctk_tk not available for patching")
    except Exception as e:
        print(f"⚠️  Could not patch CTkTk: {e}")

# Apply all patches
if sys.platform == 'win32':
    patch_scaling_tracker()
    patch_scaling_base_class()
    patch_ctk_tk()
    
    # Also patch the global scaling functions
    try:
        import customtkinter
        
        # Override global scaling functions
        def safe_set_widget_scaling(scaling_value):
            print(f"🔒 Widget scaling blocked: {scaling_value} -> 1.0")
            return
            
        def safe_set_window_scaling(scaling_value):
            print(f"🔒 Window scaling blocked: {scaling_value} -> 1.0")
            return
            
        def safe_get_widget_scaling():
            return 1.0
            
        def safe_get_window_scaling():
            return 1.0
        
        customtkinter.set_widget_scaling = safe_set_widget_scaling
        customtkinter.set_window_scaling = safe_set_window_scaling
        customtkinter.get_widget_scaling = safe_get_widget_scaling
        customtkinter.get_window_scaling = safe_get_window_scaling
        
        print("✅ CustomTkinter global scaling functions patched")
        
    except ImportError:
        print("⚠️  CustomTkinter not available for global scaling patch")
    except Exception as e:
        print(f"⚠️  Could not patch global scaling functions: {e}")

print("🛡️  All CustomTkinter scaling patches applied for Windows Server 2012 compatibility")
