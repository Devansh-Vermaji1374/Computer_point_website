"""Start the local API with SQLAlchemy's pure-Python modules preferred.

Some managed Windows environments block SQLAlchemy's compiled extension files.
This keeps local development working without changing installed packages.
"""

import importlib.machinery
import os
import sys


source_first = importlib.machinery.FileFinder.path_hook(
    (importlib.machinery.SourceFileLoader, importlib.machinery.SOURCE_SUFFIXES),
    (importlib.machinery.SourcelessFileLoader, importlib.machinery.BYTECODE_SUFFIXES),
    (importlib.machinery.ExtensionFileLoader, importlib.machinery.EXTENSION_SUFFIXES),
)
sys.path_hooks.insert(0, source_first)
sys.path_importer_cache.clear()

import uvicorn

from app.main import app


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8001")), reload=False)
