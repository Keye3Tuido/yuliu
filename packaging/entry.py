"""PyInstaller entry point (runs the real package entry, not a copy)."""
from yuliu.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
