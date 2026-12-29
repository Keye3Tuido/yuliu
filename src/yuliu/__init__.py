"""Yuliu — local streaming voice input."""

import sys

MACOS_VERSION = "0.4.11"
WINDOWS_VERSION = "0.4.11"
__version__ = WINDOWS_VERSION if sys.platform == "win32" else MACOS_VERSION
