"""Main application controller for KeepDesktop (Linux)."""

from __future__ import annotations

import logging
import os
import threading
import uuid
from dataclasses import asdict

from PySide6.QtCore import QObject, QTimer, Signal, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSystemTrayIcon,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .app_icon import make_icon
from .config import (
    APP_NAME,
    APP_VERSION,
    NOTES_FILE,
    SYNC_INTERVAL_MS,
    get_note_visible,
    get_position,
    is_autostart_enabled,
    load_config,
    load_json,
    save_config,
    save_json,
    set_autostart,
    set_note_visible,
    clear_token,
    load_token,
)
from .keep_sync import KeepNote, KeepSync
from .note_window import NoteWindow

log = logging.getLogger(__name__)


class SignInDialog(QDialog):
    def __init__(self, parent=None, email: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Sign in to Google Keep")
        self.setMinimumWidth(520)
        self._oauth_token: str | None = None
        layout = QVBoxLayout(self)

        info = QLabel(
            "Google hesabınızla giriş yapın. Şifreniz KeepDesktop tarafından saklanmaz; "
            "yalnızca oturum anahtarı (master token) bu bilgisayarda güvenli şekilde tutulur."
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        form = QFormLayout()
        self.email_edit = QLineEdit(email)
        self.email_edit.setPlaceholderText("ornek@gmail.com")
        form.addRow("E-posta:", self.email_edit)
        layout.addLayout(form)

        # Primary: browser login
        browser_btn = QPushButton("Google ile giriş yap (tarayıcı - önerilen)")
        browser_btn.setMinimumHeight(36)
        browser_btn.clicked.connect(self._browser_login)
        layout.addWidget(browser_btn)

        browser_hint = QLabel(
            "Google'ın kendi giriş sayfası açılır. 2FA dahil normal şekilde giriş yaparsınız."
        )
        browser_hint.setWordWrap(True)
        browser_hint.setStyleSheet("color: #666; font-size: 11px; margin-bottom: 6px;")
        layout.addWidget(browser_hint)

        sep = QLabel("— veya manuel giriş —")
        sep.setStyleSheet("color: #888; margin: 6px 0;")
        layout.addWidget(sep)

        form2 = QFormLayout()
        self.secret_edit = QLineEdit()
        self.secret_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._secret_label = QLabel("Şifre / Uygulama şifresi:")
        form2.addRow(self._secret_label, self.secret_edit)
        layout.addLayout(form2)

        self.mode_token = QCheckBox("Bunun yerine master token kullan")
        self.mode_token.toggled.connect(self._on_mode_changed)
        layout.addWidget(self.mode_token)

        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: #666; font-size: 11px;")
        layout.addWidget(self.hint)
        self._on_mode_changed(False)

        help_row = QHBoxLayout()
        help_btn = QPushButton("Yardım")
        help_btn.setFlat(True)
        help_btn.clicked.connect(self._show_help)
        help_row.addWidget(help_btn)
        help_row.addStretch(1)
        layout.addLayout(help_row)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_btn = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText("Manuel giriş yap")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def _browser_login(self):
        email = self.email_edit.text().strip()
        if not email:
            QMessageBox.warning(self, APP_NAME, "Önce e-posta adresinizi yazın.")
            self.email_edit.setFocus()
            return
        try:
            from .browser_login import BrowserLoginDialog
        except Exception as e:
            QMessageBox.warning(
                self, APP_NAME,
                f"Tarayıcı bileşeni açılamadı: {e}\n\nManuel giriş yöntemini kullanabilirsiniz."
            )
            return
        dlg = BrowserLoginDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.oauth_token:
            self._oauth_token = dlg.oauth_token
            # Accept the main dialog; controller will use oauth mode.
            self.accept()
        elif not dlg.oauth_token:
            # User closed browser without completing login.
            pass

    def _on_mode_changed(self, use_token: bool):
        if use_token:
            self._secret_label.setText("Master token:")
            self.secret_edit.setPlaceholderText("aas_et/...")
            self.hint.setText(
                "Master token'ı tarayıcı üzerinden alıp buraya yapıştırabilirsiniz. "
                "Token yalnızca yerelde saklanır."
            )
        else:
            self._secret_label.setText("Şifre / Uygulama şifresi:")
            self.secret_edit.setPlaceholderText("Google şifreniz veya uygulama şifresi")
            self.hint.setText(
                "2 adımlı doğrulama açıksa normal şifre yerine bir Google 'Uygulama Şifresi' "
                "kullanmanız gerekebilir. Google girişi engellerse üstteki tarayıcı girişini deneyin."
            )

    def _show_help(self):
        QMessageBox.information(
            self,
            "Giriş yardımı",
            "Önerilen (en kolay):\n"
            "• E-postanızı yazın ve 'Google ile giriş yap (tarayıcı)' düğmesine tıklayın.\n"
            "• Açılan Google sayfasında normal şekilde giriş yapın (2FA dahil).\n\n"
            "Manuel seçenekler:\n"
            "• E-posta + Uygulama Şifresi (2FA açıksa): Google Hesabı > Güvenlik > Uygulama şifreleri.\n"
            "• E-posta + Master token (ileri düzey).\n\n"
            "Güvenlik: Şifreniz saklanmaz; yalnızca yerel oturum anahtarı ~/.config/keepdesktop/keep_token.dat "
            "dosyasına (chmod 600) kaydedilir."
        )

    def values(self) -> tuple[str, str, str]:
        """Return (email, secret, mode) where mode is 'oauth', 'token', or 'password'."""
        email = self.email_edit.text().strip()
        if self._oauth_token:
            return (email, self._oauth_token, "oauth")
        secret = self.secret_edit.text().strip()
        mode = "token" if self.mode_token.isChecked() else "password"
        return (email, secret, mode)


class ManageNotesDialog(QDialog):
    def __init__(self, notes: list[KeepNote], visibility: dict[str, bool], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Notes")
        self.resize(520, 420)
        layout = QVBoxLayout(self)

        self.list = QListWidget()
        for note in notes:
            title = note.title.strip() or (note.text.strip().splitlines()[0][:40] if note.text.strip() else "(untitled)")
            item = QListWidgetItem(title)
            item.setData(256, note.id)
            item.setCheckState(Qt.CheckState.Checked if visibility.get(note.id, True) else Qt.CheckState.Unchecked)
            self.list.addItem(item)
        layout.addWidget(self.list)

        btns = QHBoxLayout()
        show_all = QPushButton("Show all")
        hide_all = QPushButton("Hide all")
        show_all.clicked.connect(lambda: self._set_all(Qt.CheckState.Checked))
        hide_all.clicked.connect(lambda: self._set_all(Qt.CheckState.Unchecked))
        btns.addWidget(show_all)
        btns.addWidget(hide_all)
        btns.addStretch(1)
        layout.addLayout(btns)

        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def _set_all(self, state):
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)

    def result_visibility(self) -> dict[str, bool]:
        out = {}
        for i in range(self.list.count()):
            it = self.list.item(i)
            out[it.data(256)] = it.checkState() == Qt.CheckState.Checked
        return out


class AppController(QObject):
    sync_finished = Signal(object)  # list[KeepNote] or Exception
    status_message = Signal(str)
    push_finished = Signal(str, object)  # (old_id, KeepNote) after a single push
    login_finished = Signal(bool, str, str)  # (ok, email, message)

    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.sync = KeepSync()
        self.notes: dict[str, KeepNote] = {}
        self.windows: dict[str, NoteWindow] = {}
        self._dirty: set[str] = set()
        self._sync_inflight = False

        self._cache_timer = QTimer(self)
        self._cache_timer.setSingleShot(True)
        self._cache_timer.setInterval(500)
        self._cache_timer.timeout.connect(self._save_cached_notes)

        self._load_cached_notes()

        self.tray = QSystemTrayIcon(make_icon())
        self.tray.setToolTip(APP_NAME)
        self._build_tray_menu()
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

        self._login_inflight = False

        self.sync_finished.connect(self._on_sync_finished)
        self.status_message.connect(self._set_status)
        self.push_finished.connect(self._on_push_finished)
        self.login_finished.connect(self._on_login_finished)

        self.timer = QTimer(self)
        self.timer.setInterval(SYNC_INTERVAL_MS)
        self.timer.timeout.connect(self.sync_now)

        self._open_visible_windows()

        # Auto-resume sync if token exists
        email = (self.cfg.get("email") or "").strip()
        if email and load_token():
            if self.sync.resume(email):
                self.cfg["sync_enabled"] = True
                save_config(self.cfg)
                self._set_status("Signed in. Syncing...")
                self.sync_now()
                self.timer.start()
            else:
                self._set_status("Saved login could not be resumed.")
        else:
            self._set_status("Ready (local mode). Sign in to sync with Google Keep.")

    # --- Notes cache ---
    def _load_cached_notes(self):
        raw = load_json(NOTES_FILE, {})
        notes = raw.get("notes", []) if isinstance(raw, dict) else []
        for item in notes:
            try:
                note = KeepNote(
                    id=item.get("id") or str(uuid.uuid4()),
                    title=item.get("title", ""),
                    text=item.get("text", ""),
                    color_hex=item.get("color_hex", "#FFF475"),
                    pinned=bool(item.get("pinned", False)),
                    trashed=bool(item.get("trashed", False)),
                    archived=bool(item.get("archived", False)),
                    is_list=bool(item.get("is_list", False)),
                    list_items=item.get("list_items", []) or [],
                    local_order=int(item.get("local_order", 0) or 0),
                    dark_mode=bool(item.get("dark_mode", False)),
                )
                if not note.trashed:
                    self.notes[note.id] = note
            except Exception:
                continue

    def _save_cached_notes(self):
        data = {"notes": [self._note_to_dict(n) for n in self.notes.values() if not n.trashed]}
        save_json(NOTES_FILE, data)

    def _note_to_dict(self, note: KeepNote) -> dict:
        return {
            "id": note.id,
            "title": note.title,
            "text": note.text,
            "color_hex": note.color_hex,
            "pinned": note.pinned,
            "trashed": note.trashed,
            "archived": note.archived,
            "is_list": note.is_list,
            "list_items": note.list_items,
            "local_order": note.local_order,
            "dark_mode": note.dark_mode,
        }

    # --- Windows / tray ---
    def _build_tray_menu(self):
        menu = QMenu()

        act_new = menu.addAction("New note")
        act_new.triggered.connect(self.create_new_note)

        act_show_all = menu.addAction("Show all notes")
        act_show_all.triggered.connect(self.show_all_notes)

        act_hide_all = menu.addAction("Hide all notes")
        act_hide_all.triggered.connect(self.hide_all_notes)

        menu.addSeparator()
        act_manage = menu.addAction("Manage notes...")
        act_manage.triggered.connect(self.manage_notes)

        act_sync = menu.addAction("Sync now")
        act_sync.triggered.connect(self.sync_now)

        menu.addSeparator()
        self.act_signin = menu.addAction("Sign in to Google Keep...")
        self.act_signin.triggered.connect(self.sign_in)

        self.act_signout = menu.addAction("Sign out")
        self.act_signout.triggered.connect(self.sign_out)

        self.act_autostart = menu.addAction("Start with system")
        self.act_autostart.setCheckable(True)
        self.act_autostart.setChecked(is_autostart_enabled())
        self.act_autostart.triggered.connect(self.toggle_autostart)

        menu.addSeparator()
        act_about = menu.addAction("About")
        act_about.triggered.connect(self.show_about)

        act_quit = menu.addAction("Quit")
        act_quit.triggered.connect(self.quit_app)

        self.tray.setContextMenu(menu)

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.manage_notes()

    def _set_status(self, msg: str):
        self.tray.setToolTip(f"{APP_NAME} - {msg}")
        log.info(msg)

    def _open_visible_windows(self):
        for note in self.notes.values():
            if get_note_visible(note.id):
                self._ensure_window(note)

    def _ensure_window(self, note: KeepNote) -> NoteWindow:
        win = self.windows.get(note.id)
        if win is None:
            win = NoteWindow(note, controller=self)
            if get_position(note.id) is None:
                # Cascade new windows so they don't stack exactly on top.
                offset = (len(self.windows) % 8) * 26
                win.move(120 + offset, 120 + offset)
            win.changed.connect(self._on_note_changed)
            win.closed_note.connect(self._on_note_hidden)
            win.delete_requested.connect(self._on_note_delete_requested)
            win.pin_toggled.connect(self._on_note_pin_toggled)
            self.windows[note.id] = win
        else:
            win.apply_note(note)
        if not win.isVisible():
            win.show()
        return win

    # --- Actions ---
    def create_new_note(self):
        # Create locally first; the note is pushed to Keep on the first edit
        # (this avoids creating empty Keep notes that Google may discard).
        note = KeepNote(id=f"local-{uuid.uuid4().hex}", title="", text="", color_hex="#FFF475")
        self.notes[note.id] = note
        set_note_visible(note.id, True)
        self._save_cached_notes()
        win = self._ensure_window(note)
        win.show()
        win.activateWindow()
        win.title_edit.setFocus()
        self._dirty.add(note.id)

    def show_all_notes(self):
        for note in self.notes.values():
            set_note_visible(note.id, True)
            self._ensure_window(note).show()
        if not self.notes:
            self.create_new_note()

    def hide_all_notes(self):
        for note_id, win in list(self.windows.items()):
            set_note_visible(note_id, False)
            win.hide()

    def manage_notes(self):
        dlg = ManageNotesDialog(list(self.notes.values()), {nid: get_note_visible(nid) for nid in self.notes}, parent=None)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        vis = dlg.result_visibility()
        for note_id, visible in vis.items():
            set_note_visible(note_id, visible)
            note = self.notes.get(note_id)
            if not note:
                continue
            if visible:
                self._ensure_window(note).show()
            else:
                w = self.windows.get(note_id)
                if w:
                    w.hide()

    def sign_in(self):
        if self._login_inflight:
            self._set_status("Sign-in already in progress...")
            return
        dlg = SignInDialog(email=self.cfg.get("email", ""))
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        email, secret, mode = dlg.values()
        if not email or not secret:
            QMessageBox.warning(None, APP_NAME, "E-posta ve şifre/token gerekli.")
            return

        self._login_inflight = True
        self._set_status("Signing in...")

        def worker():
            try:
                sync = KeepSync()
                if mode == "oauth":
                    ok = sync.login_with_oauth_token(email=email, oauth_token=secret)
                elif mode == "token":
                    ok = sync.login(email=email, master_token=secret.strip())
                else:
                    # Google app passwords are often shown with spaces; remove them.
                    ok = sync.login(email=email, password=secret.replace(" ", ""))
                if ok:
                    # hand over the authenticated sync object (set before emit)
                    self._pending_sync = sync
                    self.login_finished.emit(True, email, "ok")
                else:
                    detail = (sync.last_error or "").strip()
                    if mode == "oauth":
                        hint = (
                            "Tarayıcı girişi tamamlanamadı veya token değişimi başarısız oldu. "
                            "Tekrar deneyin; olmazsa manuel yöntemleri kullanın."
                        )
                    else:
                        hint = (
                            "İpucu: 2 adımlı doğrulama açıksa Google şifresi yerine "
                            "bir 'Uygulama Şifresi' kullanın. En sorunsuz yol üstteki "
                            "'Google ile giriş yap (tarayıcı)' seçeneğidir."
                        )
                    msg = "Giriş başarısız."
                    if detail:
                        msg += f"\n\nAyrıntı: {detail}"
                    msg += f"\n\n{hint}"
                    self.login_finished.emit(False, email, msg)
            except Exception as e:
                msg = str(e) or e.__class__.__name__
                self.login_finished.emit(False, email, f"Giriş hatası: {msg}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_login_finished(self, ok: bool, email: str, message: str):
        self._login_inflight = False
        if not ok:
            QMessageBox.critical(None, APP_NAME, message)
            self._set_status("Sign-in failed.")
            return

        sync = getattr(self, "_pending_sync", None)
        if sync is not None:
            self.sync = sync
            self._pending_sync = None
        self.cfg["email"] = email
        self.cfg["sync_enabled"] = True
        save_config(self.cfg)
        self._set_status("Signed in. Syncing...")
        self.timer.start()
        self.sync_now()

    def sign_out(self):
        self.timer.stop()
        self.sync = KeepSync()
        self.cfg["sync_enabled"] = False
        save_config(self.cfg)
        clear_token()
        self._set_status("Signed out. Local mode.")

    def toggle_autostart(self, checked: bool):
        ok = set_autostart(checked)
        if not ok:
            QMessageBox.warning(None, APP_NAME, "Autostart ayarı uygulanamadı.")
        self.act_autostart.setChecked(is_autostart_enabled())
        self.cfg["autostart"] = is_autostart_enabled()
        save_config(self.cfg)

    def show_about(self):
        QMessageBox.information(
            None,
            f"About {APP_NAME}",
            f"{APP_NAME} {APP_VERSION}\n\n"
            "Google Keep notlarını Linux masaüstünde yapışkan notlar olarak gösterir.\n\n"
            "Upstream proje: LukeCGG/Keep-Desktop (Windows)\n"
            "Bu sürüm: Linux için yeniden yazılmış topluluk klonu."
        )

    def quit_app(self):
        # Cancel any pending debounced cache write and persist immediately.
        try:
            self._cache_timer.stop()
        except Exception:
            pass
        self._save_cached_notes()
        # try to push dirty notes before exit (skip empty local drafts)
        if self.sync.is_authenticated and self._dirty:
            for nid in list(self._dirty):
                note = self.notes.get(nid)
                if not note:
                    continue
                if note.id.startswith("local-") and not self._has_content(note):
                    continue
                try:
                    self.sync.push_note(note)
                except Exception:
                    pass
        try:
            self.tray.hide()
        except Exception:
            pass
        QApplication.exit(0)

    # --- Note events ---
    def _on_note_changed(self, note_id: str):
        note = self.notes.get(note_id)
        if not note:
            return
        self._dirty.add(note_id)
        self._cache_timer.start()
        # debounce push per note via timer attribute
        timer_name = f"_push_timer_{note_id.replace('-', '_')}"
        timer = getattr(self, timer_name, None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(1500)
            timer.timeout.connect(lambda nid=note_id: self._push_one(nid))
            setattr(self, timer_name, timer)
        timer.start()

    def _rekey_note(self, old_id: str, note: KeepNote) -> None:
        """Move a locally-created note to its real Keep id after first push."""
        new_id = note.id
        if new_id == old_id:
            return
        if old_id in self.notes:
            self.notes.pop(old_id, None)
        self.notes[new_id] = note
        win = self.windows.pop(old_id, None)
        if win is not None:
            self.windows[new_id] = win
            win.note.id = new_id
            # persist window position under the new id
            try:
                g = win.geometry()
                set_position(new_id, g.x(), g.y(), g.width(), g.height(),
                             pinned=bool(getattr(note, "pinned", False)))
            except Exception:
                pass
        try:
            was_visible = get_note_visible(old_id)
            set_note_visible(new_id, was_visible)
        except Exception:
            pass
        self._dirty.discard(old_id)
        self._dirty.discard(new_id)

    @staticmethod
    def _has_content(note: KeepNote) -> bool:
        return bool((note.title or "").strip() or (note.text or "").strip())

    def _push_one(self, note_id: str):
        if not self.sync.is_authenticated:
            return
        note = self.notes.get(note_id)
        if not note or note_id not in self._dirty:
            return
        # Never create empty notes on Google Keep.
        if note.id.startswith("local-") and not self._has_content(note):
            return
        old_id = note.id
        # Network I/O must not run on the GUI thread: a push triggers a full
        # keep.sync() and would freeze the window for its duration.
        def worker():
            try:
                if self.sync.push_note(note):
                    self.push_finished.emit(old_id, note)
            except Exception as exc:
                log.error("Push for %s failed: %s", old_id, exc)

        threading.Thread(target=worker, daemon=True).start()

    def _on_push_finished(self, old_id: str, note: KeepNote):
        self._dirty.discard(old_id)
        if note.id != old_id:
            self._rekey_note(old_id, note)
        self._dirty.discard(note.id)
        self._save_cached_notes()

    def _on_note_hidden(self, note_id: str):
        set_note_visible(note_id, False)

    def _on_note_pin_toggled(self, note_id: str, pinned: bool):
        note = self.notes.get(note_id)
        if note:
            note.pinned = pinned
            self._dirty.add(note_id)
            self._save_cached_notes()

    def _on_note_delete_requested(self, note_id: str):
        note = self.notes.get(note_id)
        if not note:
            return
        res = QMessageBox.question(
            None,
            APP_NAME,
            f"'{note.title or 'Untitled'}' notu silinsin mi?\n\nBu işlem Google Keep'te notu çöp kutusuna taşır (senkron açıksa).",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if res != QMessageBox.StandardButton.Yes:
            return

        if self.sync.is_authenticated:
            threading.Thread(
                target=self.sync.delete_note, args=(note_id,), daemon=True
            ).start()
        # remove locally
        win = self.windows.pop(note_id, None)
        if win:
            win.hide()
            win.deleteLater()
        self.notes.pop(note_id, None)
        set_note_visible(note_id, False)
        self._dirty.discard(note_id)
        self._save_cached_notes()
        self._set_status("Note deleted.")

    # --- Sync ---
    def sync_now(self):
        if not self.sync.is_authenticated:
            self.tray.showMessage(
                APP_NAME,
                "Google Keep'e giriş yapılmadı. Tray menüsünden giriş yapabilirsiniz.",
                QSystemTrayIcon.MessageIcon.Information,
                4000,
            )
            return
        if self._sync_inflight:
            return
        self._sync_inflight = True
        self._set_status("Syncing...")

        def worker():
            try:
                pushed: list[tuple[str, KeepNote]] = []
                for nid in list(self._dirty):
                    n = self.notes.get(nid)
                    if not n:
                        continue
                    if n.id.startswith("local-") and not self._has_content(n):
                        continue
                    old_id = n.id
                    if self.sync.push_note(n):
                        pushed.append((old_id, n))
                remote_notes = self.sync.fetch_notes()
                self.sync_finished.emit({"notes": remote_notes, "pushed": pushed})
            except Exception as e:
                self.sync_finished.emit(e)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_pushed(self, pushed):
        for old_id, note in pushed:
            self._dirty.discard(old_id)
            if note.id != old_id:
                self._rekey_note(old_id, note)

    def _on_sync_finished(self, result):
        self._sync_inflight = False
        if isinstance(result, Exception):
            log.error("Sync failed: %s", result)
            self._set_status(f"Sync error: {result}")
            return

        pushed = result.get("pushed", []) if isinstance(result, dict) else []
        self._apply_pushed(pushed)

        remote_notes = result.get("notes") if isinstance(result, dict) else result
        if remote_notes is None:
            # Transport/sync failure: keep the local cache untouched.
            log.warning("Sync fetch failed; keeping local notes.")
            self._save_cached_notes()
            self._set_status("Sync failed; local notes kept.")
            return

        remote_by_id = {n.id: n for n in remote_notes}

        # Update/add remote notes
        for rid, rnote in remote_by_id.items():
            local = self.notes.get(rid)
            if local is None:
                self.notes[rid] = rnote
                # new remote notes are visible by default
                if get_note_visible(rid):
                    self._ensure_window(rnote)
                continue

            if rid in self._dirty:
                # local edits pending; don't overwrite
                continue

            # apply remote changes
            local.title = rnote.title
            local.text = rnote.text
            local.color_hex = rnote.color_hex
            local.pinned = rnote.pinned
            local.trashed = rnote.trashed
            local.archived = rnote.archived
            local.is_list = rnote.is_list
            local.list_items = rnote.list_items

            win = self.windows.get(rid)
            if win:
                win.apply_note(local)

        # Remove local notes that disappeared remotely (and are not dirty/local-only)
        for lid in list(self.notes.keys()):
            if lid.startswith("local-"):
                continue
            if lid not in remote_by_id and lid not in self._dirty:
                # deleted/trashed remotely
                win = self.windows.pop(lid, None)
                if win:
                    win.hide()
                    win.deleteLater()
                self.notes.pop(lid, None)
                set_note_visible(lid, False)

        self._save_cached_notes()
        self._set_status(f"Synced ({len(self.notes)} notes).")
