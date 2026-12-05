"""KeepDesktop (Linux) - Google Keep sticky notes on your desktop."""

from __future__ import annotations

import logging
import logging.handlers
import os
import signal
import sys

from PySide6.QtCore import QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from .app_controller import AppController
from .app_icon import make_icon
from .config import APP_NAME, APP_VERSION, DATA_DIR, ensure_dirs


def _setup_logging() -> None:
    ensure_dirs()
    log_path = DATA_DIR / "keepdesktop.log"
    handlers: list[logging.Handler] = [
        logging.handlers.RotatingFileHandler(
            log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        ),
    ]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler(sys.stderr))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
    )
    logging.getLogger(__name__).info("%s %s starting (log: %s)", APP_NAME, APP_VERSION, log_path)


def _configure_qt_platform() -> None:
    """Use XWayland by default on Wayland sessions.

    Wayland deliberately does not let clients position top-level windows,
    which would break the core feature of this app (remembering where each
    sticky note was left). XWayland still allows absolute placement on KDE
    and GNOME, so we opt into the xcb platform unless the user overrides it.

    Set KEEPDESKTOP_NATIVE_WAYLAND=1 to keep native Wayland (positions will
    be compositor-controlled and not restored).
    """
    if os.environ.get("QT_QPA_PLATFORM"):
        return
    if os.environ.get("KEEPDESKTOP_NATIVE_WAYLAND") == "1":
        return
    if os.environ.get("WAYLAND_DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"


SINGLE_INSTANCE_SOCKET = "keepdesktop-linux-single"


def _activate_running_instance() -> bool:
    """Return True if another instance is already running (and was poked)."""
    sock = QLocalSocket()
    sock.connectToServer(SINGLE_INSTANCE_SOCKET)
    if not sock.waitForConnected(250):
        return False
    try:
        sock.write(b"show\n")
        sock.flush()
        sock.waitForBytesWritten(250)
    except Exception:
        pass
    finally:
        sock.disconnectFromServer()
    return True


def _install_single_instance_server(on_activate) -> QLocalServer | None:
    QLocalServer.removeServer(SINGLE_INSTANCE_SOCKET)
    server = QLocalServer()
    if not server.listen(SINGLE_INSTANCE_SOCKET):
        logging.getLogger(__name__).warning(
            "Could not listen on single-instance socket: %s", server.errorString()
        )
        return None

    def _on_new_connection():
        while server.hasPendingConnections():
            conn = server.nextPendingConnection()
            try:
                conn.waitForReadyRead(100)
                conn.readAll()
            except Exception:
                pass
            conn.disconnectFromServer()
        try:
            on_activate()
        except Exception:
            pass

    server.newConnection.connect(_on_new_connection)
    return server


def _install_signal_handlers(controller) -> QTimer:
    """Quit cleanly on SIGINT/SIGTERM.

    Qt's event loop can sit inside a C-level poll(), where Python signal
    handlers would not run until the next event. A small timer wakes the
    interpreter so pending signals are processed promptly.
    """
    log = logging.getLogger(__name__)

    def _handler(signum, _frame):
        log.info("Received signal %s; shutting down.", signum)
        controller.quit_app()

    signal.signal(signal.SIGINT, _handler)
    signal.signal(signal.SIGTERM, _handler)

    wake = QTimer()
    wake.setInterval(200)
    wake.timeout.connect(lambda: None)
    wake.start()
    return wake


def main() -> int:
    _configure_qt_platform()
    _setup_logging()

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # keep running in tray
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setWindowIcon(make_icon())
    logging.getLogger(__name__).info("Qt platform: %s", app.platformName())

    if _activate_running_instance():
        logging.getLogger(__name__).info("Another instance is running; activated it.")
        return 0

    _controller = AppController()  # noqa: F841 - must stay alive
    _server = _install_single_instance_server(_controller.show_all_notes)  # noqa: F841
    _wake = _install_signal_handlers(_controller)  # noqa: F841

    return app.exec()
