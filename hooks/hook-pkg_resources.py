# Hook for pkg_resources compatibility with Windows Server 2008/2012
# This ensures all required modules are included

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# Collect all pkg_resources data and submodules
datas = collect_data_files('pkg_resources')
hiddenimports = collect_submodules('pkg_resources')

# Add critical modules that pkg_resources needs
hiddenimports += [
    'xml',
    'xml.etree',
    'xml.etree.ElementTree',
    'xml.parsers',
    'xml.parsers.expat',
    'xml.dom',
    'xml.dom.minidom',
    'xml.sax',
    'xml.sax.handler',
    'xml.sax.saxutils',
    'xml.sax.xmlreader',
    'email',
    'email.mime',
    'email.mime.text',
    'email.mime.multipart',
    'html',
    'html.parser',
    'html.entities',
    'distutils',
    'distutils.util',
    'setuptools',
    'setuptools.msvc',
    'importlib',
    'importlib.util',
    'importlib.machinery',
]
