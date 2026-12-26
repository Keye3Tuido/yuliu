"""Yuliu — local streaming voice input."""

import sys

MACOS_VERSION = "0.4.2"
WINDOWS_VERSION = "0.4.2"
__version__ = WINDOWS_VERSION if sys.platform == "win32" else MACOS_VERSION
