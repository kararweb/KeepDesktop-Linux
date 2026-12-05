"""Browser-based Google sign-in helper for KeepDesktop.

Opens Google's login page in an embedded Qt WebEngine view and captures the
oauth_token cookie, then exchanges it for a master token via gpsoauth.
This avoids manual token copy/paste for most users.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QVBoxLayout,
)

log = logging.getLogger(__name__)

# Google embedded setup flow used by Android account manager.
# This endpoint redirects to the modern sign-in page and, on completion,
# sets an oauth_token cookie that we can exchange for a master token.
GOOGLE_LOGIN_URL = (
    "https://accounts.google.com/EmbeddedSetup"
    "?flowName=EmbeddedSetupAndroid"
    "&flowEntry=ServiceLogin"
    "&hl=en"
)

# Fallback URL if needed.
GOOGLE_LOGIN_URL_FALLBACK = (
    "https://accounts.google.com/ServiceLogin"
    "?service=lh2&continue=https%3A%2F%2Faccounts.google.com%2Fo%2Fandroid%2Fauth"
)


class BrowserLoginDialog(QDialog):
    """Shows a Google login page and emits the oauth_token when captured."""

    token_captured = Signal(str)  # oauth_token

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Google ile giriş yap")
        self.resize(520, 700)
        self._captured = False
        self.oauth_token: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.hint = QLabel(
            "  Google hesabınızla giriş yapın. Giriş tamamlanınca pencere otomatik devam eder."
        )
        self.hint.setStyleSheet("padding: 8px; background: #f5f5f5; color: #333; font-size: 12px;")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        try:
            from PySide6.QtWebEngineWidgets import QWebEngineView
            from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage
        except Exception as e:
            self.hint.setText(f"  Tarayıcı bileşeni yüklenemedi: {e}")
            log.error("WebEngine not available: %s", e)
            self._view = None
            return

        # Use an off-the-record profile so no Google session/cookies persist.
        self._profile = QWebEngineProfile(self)
        self._page = QWebEnginePage(self._profile, self)
        self._view = QWebEngineView(self)
        self._view.setPage(self._page)

        cookie_store = self._profile.cookieStore()
        cookie_store.cookieAdded.connect(self._on_cookie_added)

        layout.addWidget(self._view, 1)
        self._view.loadFinished.connect(self._on_load_finished)
        self._view.setUrl(QUrl(GOOGLE_LOGIN_URL))

    def _on_load_finished(self, ok: bool):
        if ok:
            return
        # Show a small hint but don't block; the user can close and use manual mode.
        try:
            self.hint.setText(
                "  Sayfa yüklenemedi. Pencereyi kapatıp manuel giriş (uygulama şifresi / master token) kullanabilirsiniz."
            )
        except Exception:
            pass

    def _on_cookie_added(self, cookie):
        if self._captured:
            return
        try:
            name = cookie.name().data().decode("utf-8", errors="ignore")
            domain = cookie.domain()
            value = cookie.value().data().decode("utf-8", errors="ignore")
        except Exception:
            return
        if name != "oauth_token" or not value:
            return
        # Accept token from google.com domains.
        if "google" not in domain:
            return
        log.info("Captured oauth_token cookie from %s", domain)
        self._captured = True
        self.oauth_token = value
        self.hint.setText("  Giriş alındı, oturum anahtarı oluşturuluyor...")
        self.token_captured.emit(value)
        # Close shortly after to let the page settle.
        from PySide6.QtCore import QTimer
        QTimer.singleShot(400, self.accept)

    def closeEvent(self, event):
        # Clean up the web view/profile to avoid lingering processes.
        try:
            if getattr(self, "_view", None) is not None:
                self._view.setPage(None)
                self._view.deleteLater()
        except Exception:
            pass
        super().closeEvent(event)
