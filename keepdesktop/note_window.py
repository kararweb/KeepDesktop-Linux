"""Sticky note window for KeepDesktop (Linux)."""

from __future__ import annotations

from PySide6.QtCore import Qt, QEvent, QPoint, QTimer, Signal
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizeGrip,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .config import (
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    KEEP_COLORS,
    KEEP_COLORS_DARK,
    MIN_HEIGHT,
    MIN_WIDTH,
    get_position,
    set_note_visible,
    set_position,
)


def _is_dark(hex_color: str) -> bool:
    c = QColor(hex_color)
    # perceived luminance
    lum = 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()
    return lum < 140


class ColorPickerPopup(QWidget):
    color_chosen = Signal(str, bool)  # light_hex, dark_mode

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setStyleSheet("background: #2f3136; border-radius: 8px;")
        layout = QGridLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        colors = list(KEEP_COLORS.items())
        cols = 6

        for i, (name, light_hex) in enumerate(colors):
            row, col = divmod(i, cols)
            self._add_swatch(layout, row, col, name, light_hex, False, light_hex)

        base_row = (len(colors) + cols - 1) // cols
        for i, (name, light_hex) in enumerate(colors):
            row, col = divmod(i, cols)
            dark_hex = KEEP_COLORS_DARK.get(name, "#3C4043")
            self._add_swatch(layout, base_row + row, col, name, dark_hex, True, light_hex)

    def _add_swatch(self, layout, row, col, name, shown_hex, dark_mode, light_hex):
        btn = QPushButton()
        btn.setFixedSize(28, 28)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        border = "rgba(255,255,255,0.45)" if dark_mode else "rgba(255,255,255,0.3)"
        btn.setToolTip(f"{name}{' (dark)' if dark_mode else ''}")
        btn.setStyleSheet(
            f"QPushButton {{ background: {shown_hex}; border: 2px solid {border}; border-radius: 14px; }}"
            f"QPushButton:hover {{ border: 2px solid #ffffff; }}"
        )
        btn.clicked.connect(lambda _=False, lh=light_hex, dm=dark_mode: self._pick(lh, dm))
        layout.addWidget(btn, row, col)

    def _pick(self, light_hex: str, dark_mode: bool):
        self.color_chosen.emit(light_hex, dark_mode)
        self.hide()


class NoteWindow(QWidget):
    changed = Signal(str)          # note_id
    closed_note = Signal(str)      # note_id (hidden)
    delete_requested = Signal(str) # note_id
    pin_toggled = Signal(str, bool)

    def __init__(self, note, controller=None, parent=None):
        super().__init__(parent)
        self.note = note
        self.controller = controller
        self._drag_pos: QPoint | None = None
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._save_geometry)

        self.setWindowTitle(note.title or "KeepDesktop")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setMinimumSize(MIN_WIDTH, MIN_HEIGHT)
        self.resize(DEFAULT_WIDTH, DEFAULT_HEIGHT)

        # restore position
        pos = get_position(note.id)
        if pos:
            try:
                self.resize(int(pos.get("w", DEFAULT_WIDTH)), int(pos.get("h", DEFAULT_HEIGHT)))
                self.move(int(pos.get("x", 100)), int(pos.get("y", 100)))
                if pos.get("pinned"):
                    self.note.pinned = True
            except Exception:
                pass

        self._build_ui()
        self._apply_color()
        self._load_note_into_ui()
        self._apply_pin_state()

    def _build_ui(self):
        self.setObjectName("NoteWindow")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Title bar
        self.title_bar = QFrame()
        self.title_bar.setObjectName("TitleBar")
        tb = QHBoxLayout(self.title_bar)
        tb.setContentsMargins(8, 6, 6, 4)
        tb.setSpacing(4)

        self.drag_handle = QLabel("≡")
        self.drag_handle.setFixedWidth(18)
        self.drag_handle.setToolTip("Drag to move")
        self.drag_handle.setCursor(Qt.CursorShape.SizeAllCursor)
        tb.addWidget(self.drag_handle)

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Title")
        self.title_edit.setFrame(False)
        self.title_edit.textChanged.connect(self._on_changed)
        tb.addWidget(self.title_edit, 1)

        self.pin_btn = self._tool_btn("📌", "Pin on top")
        self.pin_btn.clicked.connect(self._toggle_pin)
        tb.addWidget(self.pin_btn)

        self.color_btn = self._tool_btn("🎨", "Change color")
        self.color_btn.clicked.connect(self._open_color_picker)
        tb.addWidget(self.color_btn)

        self.close_btn = self._tool_btn("✕", "Hide note")
        self.close_btn.clicked.connect(self._hide_note)
        tb.addWidget(self.close_btn)

        root.addWidget(self.title_bar)

        # Body
        self.body_edit = QTextEdit()
        self.body_edit.setPlaceholderText("Take a note...")
        self.body_edit.setFrameShape(QFrame.Shape.NoFrame)
        self.body_edit.setAcceptRichText(False)  # Keep sync is plain-text friendly
        self.body_edit.textChanged.connect(self._on_changed)
        self.body_edit.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.body_edit.customContextMenuRequested.connect(self._body_context_menu)
        root.addWidget(self.body_edit, 1)

        # Bottom bar
        bottom = QHBoxLayout()
        bottom.setContentsMargins(8, 0, 4, 4)
        bottom.setSpacing(4)
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("font-size: 10px; color: rgba(0,0,0,0.45);")
        bottom.addWidget(self.status_label)
        bottom.addStretch(1)
        self.size_grip = QSizeGrip(self)
        bottom.addWidget(self.size_grip, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        root.addLayout(bottom)

        # Install event filter on title bar for dragging
        self.title_bar.installEventFilter(self)
        self.drag_handle.installEventFilter(self)
        self.title_edit.installEventFilter(self)

    def _tool_btn(self, text: str, tooltip: str) -> QPushButton:
        b = QPushButton(text)
        b.setToolTip(tooltip)
        b.setFlat(True)
        b.setFixedSize(28, 24)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        return b

    def _load_note_into_ui(self):
        self.title_edit.blockSignals(True)
        self.body_edit.blockSignals(True)
        self.title_edit.setText(self.note.title or "")
        # For list notes, show checklist-like plain text
        if getattr(self.note, "is_list", False) and getattr(self.note, "list_items", None):
            lines = []
            for item in self.note.list_items:
                mark = "☑" if item.get("checked") else "☐"
                lines.append(f"{mark} {item.get('text', '')}")
            self.body_edit.setPlainText("\n".join(lines))
        else:
            self.body_edit.setPlainText(self.note.text or "")
        self.title_edit.blockSignals(False)
        self.body_edit.blockSignals(False)

    def apply_note(self, note):
        """Update UI from note object (remote sync)."""
        self.note = note
        self.setWindowTitle(note.title or "KeepDesktop")
        # Avoid overwriting while user is actively editing same content
        if not self.title_edit.hasFocus():
            self.title_edit.blockSignals(True)
            self.title_edit.setText(note.title or "")
            self.title_edit.blockSignals(False)
        if not self.body_edit.hasFocus():
            self.body_edit.blockSignals(True)
            if getattr(note, "is_list", False) and getattr(note, "list_items", None):
                lines = []
                for item in note.list_items:
                    mark = "☑" if item.get("checked") else "☐"
                    lines.append(f"{mark} {item.get('text', '')}")
                self.body_edit.setPlainText("\n".join(lines))
            else:
                self.body_edit.setPlainText(note.text or "")
            self.body_edit.blockSignals(False)
        self._apply_color()
        self._apply_pin_state()

    def _on_changed(self):
        self.note.title = self.title_edit.text()
        plain = self.body_edit.toPlainText()
        # Parse simple checklist representation back to list items if note is a list
        if getattr(self.note, "is_list", False):
            items = []
            for line in plain.splitlines():
                s = line.strip("\n")
                checked = False
                text = s
                for prefix in ("☑ ", "[x] ", "[X] ", "✔ "):
                    if s.startswith(prefix):
                        checked = True
                        text = s[len(prefix):]
                        break
                else:
                    for prefix in ("☐ ", "[ ] ", "○ "):
                        if s.startswith(prefix):
                            checked = False
                            text = s[len(prefix):]
                            break
                items.append({"text": text, "checked": checked})
            self.note.list_items = items
            self.note.text = plain
        else:
            self.note.text = plain
        self.changed.emit(self.note.id)

    def _open_color_picker(self):
        picker = ColorPickerPopup(self)
        picker.color_chosen.connect(self._set_color)
        # show below button
        pos = self.color_btn.mapToGlobal(self.color_btn.rect().bottomLeft())
        picker.move(pos)
        picker.show()

    def _set_color(self, light_hex: str, dark_mode: bool):
        self.note.color_hex = light_hex
        self.note.dark_mode = bool(dark_mode)
        self._apply_color()
        self.changed.emit(self.note.id)

    def _apply_color(self):
        light = self.note.color_hex or KEEP_COLORS["Yellow"]
        dark_mode = bool(getattr(self.note, "dark_mode", False))
        # Re-applying a large stylesheet on every sync causes needless
        # relayout/repaint work; skip when nothing changed.
        key = (light, dark_mode)
        if getattr(self, "_applied_color_key", None) == key:
            return
        self._applied_color_key = key
        bg = KEEP_COLORS_DARK.get(self._color_name(light), "#3C4043") if dark_mode else light
        fg = "#f1f3f4" if _is_dark(bg) else "#202124"
        sub = "rgba(255,255,255,0.7)" if _is_dark(bg) else "rgba(0,0,0,0.55)"
        btn_hover = "rgba(255,255,255,0.12)" if _is_dark(bg) else "rgba(0,0,0,0.08)"
        border = "rgba(255,255,255,0.18)" if _is_dark(bg) else "rgba(0,0,0,0.12)"

        self.setStyleSheet(f"""
            QWidget#NoteWindow {{ background: {bg}; color: {fg}; border: 1px solid {border}; border-radius: 10px; }}
            QFrame#TitleBar {{ background: transparent; }}
            QLineEdit {{ background: transparent; color: {fg}; font-size: 14px; font-weight: 600; padding: 2px; }}
            QTextEdit {{ background: transparent; color: {fg}; font-size: 13px; padding: 4px 8px; }}
            QPushButton {{ background: transparent; color: {fg}; border: none; border-radius: 4px; padding: 2px; }}
            QPushButton:hover {{ background: {btn_hover}; }}
            QPushButton:checked {{ background: {btn_hover}; border: 1px solid {border}; }}
            QLabel {{ color: {sub}; }}
            QMenu {{ background: {'#2f3136' if _is_dark(bg) else '#ffffff'}; color: {fg}; border: 1px solid {border}; }}
            QMenu::item {{ padding: 6px 14px; }}
            QMenu::item:selected {{ background: {btn_hover}; }}
        """)
        self.status_label.setStyleSheet(f"font-size: 10px; color: {sub};")

    def _color_name(self, hex_val: str) -> str:
        hv = (hex_val or "").upper()
        for name, val in KEEP_COLORS.items():
            if val.upper() == hv:
                return name
        return "White"

    def _toggle_pin(self):
        self.note.pinned = not bool(getattr(self.note, "pinned", False))
        self._apply_pin_state()
        self._save_geometry()
        self.pin_toggled.emit(self.note.id, self.note.pinned)
        self.changed.emit(self.note.id)

    def _apply_pin_state(self):
        pinned = bool(getattr(self.note, "pinned", False))
        self.pin_btn.setChecked(pinned)
        self.pin_btn.setToolTip("Unpin" if pinned else "Pin on top")
        # setWindowFlag() on a mapped window unmaps it, so only touch the flag
        # when it actually needs to change. This avoids a visible flicker on
        # every periodic sync (apply_note calls this for each note).
        currently_on_top = bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        if currently_on_top == pinned:
            return
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, pinned)
        if was_visible:
            self.show()

    def _hide_note(self):
        self._save_geometry()
        try:
            set_note_visible(self.note.id, False)
        except Exception:
            pass
        self.hide()
        self.closed_note.emit(self.note.id)

    def _body_context_menu(self, pos):
        menu = QMenu(self)
        menu.addAction("New note", lambda: self.controller.create_new_note() if self.controller else None)
        menu.addSeparator()
        menu.addAction("Hide note", self._hide_note)
        menu.addAction("Delete note", lambda: self.delete_requested.emit(self.note.id))
        menu.exec(self.body_edit.mapToGlobal(pos))

    # --- Dragging (frameless) ---
    def eventFilter(self, obj, event):
        if obj in (self.title_bar, self.drag_handle, self.title_edit):
            if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                # Don't start drag when clicking inside title editor text
                if obj is self.title_edit and self.title_edit.hasFocus():
                    return super().eventFilter(obj, event)
                self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                return False
            if event.type() == QEvent.Type.MouseMove and event.buttons() & Qt.MouseButton.LeftButton and self._drag_pos is not None:
                if obj is self.title_edit and self.title_edit.hasFocus():
                    return super().eventFilter(obj, event)
                self.move(event.globalPosition().toPoint() - self._drag_pos)
                self._schedule_save_geometry()
                return True
            if event.type() == QEvent.Type.MouseButtonRelease:
                if self._drag_pos is not None:
                    self._drag_pos = None
                    self._save_geometry()
                return False
            if event.type() == QEvent.Type.MouseButtonDblClick and obj in (self.title_bar, self.drag_handle):
                self.title_edit.setFocus()
                self.title_edit.selectAll()
                return True
        return super().eventFilter(obj, event)

    def moveEvent(self, event):
        super().moveEvent(event)
        self._schedule_save_geometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._schedule_save_geometry()

    def _schedule_save_geometry(self):
        self._save_timer.start()

    def _save_geometry(self):
        try:
            g = self.geometry()
            set_position(self.note.id, g.x(), g.y(), g.width(), g.height(), pinned=bool(getattr(self.note, "pinned", False)))
        except Exception:
            pass

    def closeEvent(self, event):
        # Treat window close as hide (keep note)
        event.ignore()
        self._hide_note()
