"""Non-GUI child for native swap tests. Never start the real dictation app."""
import sys
from pathlib import Path

from yuliu import update_install as install


def main():
    if sys.platform == "darwin":
        # The test app contains a signed launcher rather than a Python runtime.
        sys.executable = sys.argv.pop(1)
        sys.frozen = True
    root = install.installation().parent
    if sys.platform == "win32":
        (root / ("new-entry" if len(sys.argv) > 1 else "old-entry")).touch()
    if len(sys.argv) == 1:
        (root / "restored").touch()
    else:
        assert sys.argv[1] == "--update-token"
        if (root / "refuse").exists():
            return 7
        assert install.confirm_start(sys.argv[2])
        (root / "restarted").touch()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
