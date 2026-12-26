"""Exercise duplicate GUI launches without opening a real window or models."""
import os
from pathlib import Path
import subprocess
import sys
import time

from PySide6.QtCore import QCoreApplication

from yuliu.instance import DesktopInstance


def test_wake_before_owner_listens_and_background_stays_hidden(tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    owner = DesktopInstance(tmp_path)
    assert owner.acquire(background=True)
    assert not DesktopInstance(tmp_path).acquire(background=True)
    assert not (tmp_path / "show-window.request").exists()
    assert not DesktopInstance(tmp_path).acquire(background=False)
    assert not DesktopInstance(tmp_path).acquire(background=False)
    calls = []
    owner.listen(lambda: calls.append(True))
    app.processEvents()
    assert calls == [True]


def test_second_launcher_restores_running_window_and_allows_restart(tmp_path):
    env = dict(os.environ, YULIU_HOME=str(tmp_path), QT_QPA_PLATFORM="offscreen",
               PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
    program = """
import os, sys
from pathlib import Path
from PySide6.QtCore import QTimer
import yuliu.app as gui
home = Path(os.environ["YULIU_HOME"])
class Bridge:
    def __init__(self, app, paths):
        self.tray = True
        self.app = app
        self.window = self
        with (home / "starts").open("a") as sink:
            print(os.getpid(), file=sink)
        QTimer.singleShot(15000, lambda: app.exit(9))
        QTimer.singleShot(0, lambda: (home / "ready").touch())
        if sys.argv[1] == "reopen":
            QTimer.singleShot(50, self.reopen)
    def reopen(self):
        from Foundation import NSAppleEventDescriptor as Event
        target = Event.descriptorWithProcessIdentifier_(os.getpid())
        event = Event.appleEventWithEventClass_eventID_targetDescriptor_returnID_transactionID_(
            int.from_bytes(b"aevt", "big"), int.from_bytes(b"rapp", "big"), target, -1, 0)
        _, error = event.sendEventWithOptions_timeout_error_(1, 2, None)
        assert error is None
    def show(self):
        raise AssertionError("unexpected second GUI")
    def show_window(self):
        (home / "shown").write_text(str(os.getpid()))
        self.app.quit()
    def _after_update(self, token):
        assert token == "restart"
        self.app.quit()
gui.YuliuApp = Bridge
sys.exit(gui.run_gui(["yuliu"], start_hidden=sys.argv[1] != "open",
                     update_token="restart" if sys.argv[1] == "restart" else ""))
"""
    cmd = [sys.executable, "-c", program]
    owner = subprocess.Popen(cmd + ["background"], env=env)
    try:
        deadline = time.monotonic() + 12
        while not (tmp_path / "ready").exists():
            assert owner.poll() is None and time.monotonic() < deadline
            time.sleep(0.03)
        subprocess.run(cmd + ["background"], env=env, check=True, timeout=10)
        assert not (tmp_path / "shown").exists()
        subprocess.run(cmd + ["open"], env=env, check=True, timeout=10)
        assert owner.wait(timeout=5) == 0
        assert (tmp_path / "shown").read_text() == str(owner.pid)
        assert (tmp_path / "starts").read_text().splitlines() == [str(owner.pid)]
    finally:
        if owner.poll() is None:
            owner.kill()
            owner.wait()
    subprocess.run(cmd + ["restart"], env=env, check=True, timeout=10)
    assert len((tmp_path / "starts").read_text().splitlines()) == 2
    if sys.platform == "darwin":
        subprocess.run(cmd + ["reopen"], env=env, check=True, timeout=10)
        assert (tmp_path / "shown").read_text() == (tmp_path / "starts").read_text().splitlines()[-1]
