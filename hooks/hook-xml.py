# Hook for xml module compatibility with Windows Server 2008/2012
# Ensures all XML-related modules are properly included

from PyInstaller.utils.hooks import collect_submodules

# Collect all xml submodules
hiddenimports = collect_submodules('xml')

# Explicitly add critical XML modules
hiddenimports += [
    'xml',
    'xml.etree',
    'xml.etree.ElementTree',
    'xml.etree.cElementTree',
    'xml.parsers',
    'xml.parsers.expat',
    'xml.dom',
    'xml.dom.minidom',
    'xml.dom.pulldom',
    'xml.sax',
    'xml.sax.handler',
    'xml.sax.saxutils',
    'xml.sax.xmlreader',
    '_elementtree',  # C extension
]
