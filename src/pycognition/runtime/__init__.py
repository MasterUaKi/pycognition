# File: src/pycognition/runtime/__init__.py
# Version: 1.5.0 | Release Date: 2026-12-14
# Author: Oleh Riabtsev (MasterUaKi)
# Repository: https://github.com/MasterUaKi/pycognition
# EN: Public exports for desktop runtime environment detection and AppData storage isolation.
# DE: Öffentliche Exporte für Laufzeitumgebungserkennung und AppData-Speicherisolation.

from pycognition.runtime.paths import (
    RuntimeEnvironment,
    RuntimeStorageLayout,
    RuntimeStorageManager,
)

__all__ = [
    "RuntimeEnvironment",
    "RuntimeStorageLayout",
    "RuntimeStorageManager",
]
