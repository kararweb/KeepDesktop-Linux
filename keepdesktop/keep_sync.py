"""Google Keep synchronization for KeepDesktop (Linux).

Uses gkeepapi for authentication and two-way sync.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from uuid import getnode as get_mac

import gkeepapi
import gpsoauth

from .config import KEEP_COLORS, load_token, save_token

log = logging.getLogger(__name__)

HEX_TO_KEEP_COLOR = {v.upper(): k for k, v in KEEP_COLORS.items()}
# also keep original case mapping
for k, v in KEEP_COLORS.items():
    HEX_TO_KEEP_COLOR.setdefault(v, k)


def _normalize_hex(value: str | None) -> str:
    if not value:
        return KEEP_COLORS["White"]
    v = value.strip().upper()
    if not v.startswith("#") and len(v) == 6:
        v = "#" + v
    # Accept #RRGGBB
    if len(v) == 7:
        return v
    return KEEP_COLORS["White"]


def _color_to_hex(keep_color) -> str:
    name = keep_color.name if keep_color else "White"
    return KEEP_COLORS.get(name, KEEP_COLORS["White"])


def _hex_to_keep_color(hex_val: str):
    # map to keep color name
    name = None
    hv = _normalize_hex(hex_val)
    for k, v in KEEP_COLORS.items():
        if v.upper() == hv:
            name = k
            break
    if name is None:
        name = "White"
    try:
        return gkeepapi.node.ColorValue[name]
    except Exception:
        return gkeepapi.node.ColorValue.White


@dataclass
class KeepNote:
    id: str
    title: str = ""
    text: str = ""
    color_hex: str = "#FFF475"
    pinned: bool = False
    trashed: bool = False
    archived: bool = False
    labels: list = field(default_factory=list)
    sort_key: int = 0
    is_list: bool = False
    list_items: list = field(default_factory=list)  # [{text, checked}]
    local_order: int = 0
    dark_mode: bool = False
    # local-only
    deleted: bool = False


class KeepSync:
    def __init__(self):
        self.keep = gkeepapi.Keep()
        self._authenticated = False
        self._lock = threading.Lock()
        self.email: str | None = None
        self.last_error: str = ""

    @property
    def is_authenticated(self) -> bool:
        return self._authenticated

    def resume(self, email: str) -> bool:
        token = load_token()
        if not token:
            return False
        return self.login(email=email, master_token=token)

    def login_with_oauth_token(self, email: str, oauth_token: str) -> bool:
        """Exchange a browser oauth_token for a master token and authenticate."""
        self.last_error = ""
        try:
            resp = self.exchange_oauth_for_master(email, oauth_token)
            if not resp or not resp.get("Token"):
                detail = ""
                if isinstance(resp, dict):
                    detail = str(resp.get("Error") or resp.get("ErrorDetail") or resp)
                self.last_error = detail or "OAuth token değişimi başarısız oldu."
                self._authenticated = False
                return False
            master_token = resp["Token"]
            return self.login(email=email, master_token=master_token)
        except Exception as exc:
            self.last_error = self._format_login_error(exc)
            log.error("OAuth login failed: %s", self.last_error)
            self._authenticated = False
            return False

    def login(self, email: str, master_token: str | None = None, password: str | None = None) -> bool:
        stored = load_token()
        self.last_error = ""
        try:
            if master_token:
                self.keep.authenticate(email, master_token)
                save_token(master_token)
                self._authenticated = True
            elif stored:
                self.keep.authenticate(email, stored)
                self._authenticated = True
            elif password:
                # gkeepapi login may fail depending on Google policy; kept as fallback.
                self.keep.login(email, password)
                self._authenticated = True
                tok = self.keep.getMasterToken()
                if tok:
                    save_token(tok)
            else:
                self.last_error = "E-posta ve şifre/token gerekli."
                return False
        except Exception as exc:
            detail = self._format_login_error(exc)
            log.error("Keep login failed: %s", detail)
            self.last_error = detail
            self._authenticated = False
            return False

        if self._authenticated and not stored:
            try:
                tok = self.keep.getMasterToken()
                if tok:
                    save_token(tok)
            except Exception:
                pass

        self.email = email
        log.info("Authenticated with Google Keep as %s", email)
        return True

    @staticmethod
    def _format_login_error(exc: Exception) -> str:
        # gkeepapi.LoginException often carries args like ('BadAuthentication', None)
        args = getattr(exc, "args", None)
        if args:
            parts = [str(a).strip() for a in args if a is not None and str(a).strip()]
            if parts:
                code = parts[0]
                extra = " ".join(parts[1:])
                friendly = {
                    "BadAuthentication": "Kimlik doğrulama reddedildi (BadAuthentication). Şifre/uygulama şifresi yanlış olabilir ya da Google bu girişi engelledi.",
                    "NeedsBrowser": "Google tarayıcı üzerinden ek doğrulama istiyor (NeedsBrowser). Uygulama şifresi veya master token kullanın.",
                    "NotVerified": "Hesap doğrulanmamış (NotVerified).",
                    "TermsNotAgreed": "Google şartları kabul edilmemiş görünüyor (TermsNotAgreed).",
                    "CaptchaRequired": "Google captcha istedi (CaptchaRequired). Tarayıcıdan giriş yapıp tekrar deneyin veya master token kullanın.",
                    "Unavailable": "Hizmet geçici olarak kullanılamıyor (Unavailable).",
                }.get(code)
                if friendly:
                    return friendly + (f" ({extra})" if extra else "")
                return " ".join(parts)
        return str(exc).strip() or exc.__class__.__name__

    @staticmethod
    def exchange_oauth_for_master(email: str, oauth_token: str) -> dict | None:
        android_id = f"{get_mac():x}"
        try:
            resp = gpsoauth.exchange_token(email, oauth_token, android_id)
            if not resp or not resp.get("Token"):
                log.error("Token exchange failed: %s", resp)
                return None
            return resp
        except Exception as exc:
            log.error("Token exchange error: %s", exc)
            return None

    def fetch_notes(self) -> list[KeepNote] | None:
        """Fetch notes from Keep.

        Returns None on a sync/transport error so the caller can keep the
        local cache instead of mistaking the failure for "all notes were
        deleted remotely".
        """
        if not self._authenticated:
            return None
        with self._lock:
            try:
                # Full resync is more reliable for color/checkbox changes.
                self.keep.sync(True)
            except TypeError:
                try:
                    self.keep.sync()
                except Exception as exc:
                    log.error("Keep sync error: %s", exc)
                    return None
            except Exception as exc:
                log.error("Keep sync error: %s", exc)
                return None

        results: list[KeepNote] = []
        sort_idx = 0
        try:
            notes = list(self.keep.all())
        except Exception as exc:
            log.error("Failed to read notes: %s", exc)
            return None

        for note in notes:
            try:
                if note.trashed:
                    continue
                if isinstance(note, gkeepapi.node.List):
                    items = []
                    for item in note.items:
                        items.append({"text": item.text or "", "checked": bool(item.checked)})
                    lines = []
                    for it in items:
                        mark = "☑" if it["checked"] else "☐"
                        lines.append(f"{mark} {it['text']}")
                    results.append(KeepNote(
                        id=note.id,
                        title=note.title or "",
                        text="\n".join(lines),
                        color_hex=_color_to_hex(note.color),
                        pinned=bool(note.pinned),
                        trashed=bool(note.trashed),
                        archived=bool(getattr(note, "archived", False)),
                        sort_key=sort_idx,
                        is_list=True,
                        list_items=items,
                    ))
                elif isinstance(note, gkeepapi.node.Note):
                    results.append(KeepNote(
                        id=note.id,
                        title=note.title or "",
                        text=note.text or "",
                        color_hex=_color_to_hex(note.color),
                        pinned=bool(note.pinned),
                        trashed=bool(note.trashed),
                        archived=bool(getattr(note, "archived", False)),
                        sort_key=sort_idx,
                        is_list=False,
                    ))
                else:
                    continue
                sort_idx += 1
            except Exception as exc:
                log.warning("Skipping note due to parse error: %s", exc)
        return results

    def create_note(self, title: str = "", text: str = "", color_hex: str = "#FFF475") -> KeepNote | None:
        if not self._authenticated:
            return None
        with self._lock:
            try:
                gn = self.keep.createNote(title, text)
                gn.color = _hex_to_keep_color(color_hex)
                self.keep.sync()
                return KeepNote(
                    id=gn.id,
                    title=gn.title or "",
                    text=gn.text or "",
                    color_hex=_color_to_hex(gn.color),
                    pinned=bool(gn.pinned),
                    trashed=False,
                    is_list=False,
                )
            except Exception as exc:
                log.error("Failed to create note: %s", exc)
                return None

    def push_note(self, keep_note: KeepNote) -> bool:
        if not self._authenticated:
            return False
        with self._lock:
            try:
                gn = self.keep.get(keep_note.id)
                if gn is None:
                    if keep_note.is_list:
                        gn = self.keep.createList(keep_note.title, [])
                    else:
                        gn = self.keep.createNote(keep_note.title, keep_note.text)
                    keep_note.id = gn.id

                if isinstance(gn, gkeepapi.node.List):
                    gn.title = keep_note.title
                    existing = list(gn.items)
                    for i, item_data in enumerate(keep_note.list_items):
                        text = item_data.get("text", "")
                        checked = bool(item_data.get("checked", False))
                        if i < len(existing):
                            existing[i].text = text
                            existing[i].checked = checked
                        else:
                            gn.add(text, checked)
                    # remove extras
                    for j in range(len(keep_note.list_items), len(existing)):
                        try:
                            existing[j].delete()
                        except Exception:
                            pass
                else:
                    gn.title = keep_note.title
                    gn.text = keep_note.text

                gn.color = _hex_to_keep_color(keep_note.color_hex)
                gn.pinned = bool(keep_note.pinned)
                if keep_note.trashed:
                    gn.trash()
                self.keep.sync()
                return True
            except Exception as exc:
                log.error("Error pushing note %s: %s", keep_note.id, exc)
                return False

    def delete_note(self, note_id: str) -> bool:
        if not self._authenticated:
            return False
        with self._lock:
            try:
                gn = self.keep.get(note_id)
                if gn is None:
                    return False
                gn.trash()
                self.keep.sync()
                return True
            except Exception as exc:
                log.error("Error deleting note %s: %s", note_id, exc)
                return False
