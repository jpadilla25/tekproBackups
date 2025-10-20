# Hook for CustomTkinter compatibility with Windows Server 2008/2012
# Disables DPI awareness that causes crashes on old Windows versions

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# Collect all customtkinter data and submodules
datas = collect_data_files('customtkinter')
hiddenimports = collect_submodules('customtkinter')

# Add specific modules that might be missed
hiddenimports += [
    'customtkinter.windows',
    'customtkinter.windows.ctk_tk',
    'customtkinter.windows.widgets',
    'customtkinter.windows.widgets.scaling',
    'customtkinter.windows.widgets.scaling.scaling_tracker',
    'customtkinter.windows.widgets.scaling.scaling_base_class',
]
