# KeepDesktop (Linux)

**Google Keep notes as sticky notes on your Linux desktop.**

A from-scratch Linux rewrite of [LukeCGG/Keep-Desktop](https://github.com/LukeCGG/Keep-Desktop) (which is Windows-only). It is **not** a patch on the Windows code — it is a native Linux application built with Python and Qt (PySide6).

![KeepDesktop screenshot](docs/screenshot.png)

---

## Features

- One frameless sticky-note window per Google Keep note
- Drag, resize, and **remember each window's position and size**
- System tray icon with a full context menu
- **Two-way sync** with Google Keep via [`gkeepapi`](https://github.com/kiwidamien/gkeepapi)
- Google Keep colors plus a dark variant for each color
- Pin a note **always on top**
- Hide notes (kept) or delete them (moved to the Keep trash)
- Checklist notes rendered as `☐` / `☑` items
- Offline mode with a local cache
- Desktop autostart integration (`~/.config/autostart/`)
- Single-instance guard: launching again just re-shows the existing windows
- Clean shutdown on `SIGINT` / `SIGTERM`

## Requirements

- Linux with X11 or **XWayland** (see the Wayland note below)
- Python **3.10+**
- The Python packages in [`requirements.txt`](requirements.txt):
  - `PySide6`
  - `gkeepapi`
  - `gpsoauth`
  - `requests`
  - `keyring`

Tested on **CachyOS, KDE Plasma 6, Wayland** with Python 3.14.

## Installation (recommended)

```bash
git clone https://github.com/kararweb/KeepDesktop-Linux.git
cd KeepDesktop-Linux
./install.sh --autostart
```

This will:

- create a local virtualenv (`.venv`) and install Python dependencies
- install a launcher at `~/.local/bin/keepdesktop`
- add a desktop menu entry and icons
- enable autostart on login (`--autostart`)

Then run:

```bash
keepdesktop
```

You can also launch it from your application menu as **KeepDesktop**.

To install without autostart, omit the flag: `./install.sh`. To remove it later: `./install.sh --uninstall` (your notes/config in `~/.local/share/keepdesktop` and `~/.config/keepdesktop` are kept).

## Manual run (without installing)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt
./run.sh
```

A tray icon appears; notes you have saved are restored automatically.

## Wayland note (important)

Wayland intentionally **does not let applications position their own top-level windows**, so "remember where I left each note" cannot work natively. On a Wayland session this app automatically uses **XWayland (Qt `xcb`)**, where absolute window placement still works on KDE and GNOME.

To force native Wayland instead (positions will be compositor-controlled and not restored):

```bash
KEEPDESKTOP_NATIVE_WAYLAND=1 ./run.sh
```

You can also override the Qt platform yourself with `QT_QPA_PLATFORM=...`.

## Signing in to Google Keep

Sync uses the unofficial Keep API. Your password is **never stored** — only the session master token is saved locally (`~/.config/keepdesktop/keep_token.dat`, mode `600`).

1. Right-click the tray icon → **Sign in to Google Keep…**
2. Enter your email
3. Click **"Google ile giriş yap (tarayıcı - önerilen)"** and sign in on the Google page that opens (2FA works normally)

That's it — KeepDesktop captures the session and saves only the local token.

**Manual fallback options** (in the same dialog):
- **Password / App Password:** if you use 2-Step Verification, create a Google [App Password](https://myaccount.google.com/apppasswords) and use it here.
- **Master token:** paste a token obtained via `gkeepapi`/`gpsoauth` (see the [gkeepapi documentation](https://github.com/kiwidamien/gkeepapi)).

**Troubleshooting:** if Google rejects a password (`BadAuthentication`), use the browser sign-in or an App Password. If the browser page fails to load, restart the app and try again.

> This is an unofficial API; Google-side changes can break sync at any time.

## Data locations (XDG)

| What | Path |
| --- | --- |
| Config | `~/.config/keepdesktop/config.json` |
| Token | `~/.config/keepdesktop/keep_token.dat` (mode 600) |
| Note cache | `~/.local/share/keepdesktop/notes.json` |
| Window positions | `~/.local/share/keepdesktop/positions.json` |
| Visibility state | `~/.local/share/keepdesktop/visibility.json` |
| Log | `~/.local/share/keepdesktop/keepdesktop.log` |
| Autostart entry | `~/.config/autostart/keepdesktop.desktop` |

Respects `XDG_CONFIG_HOME`, `XDG_DATA_HOME` and `XDG_CACHE_HOME` if set.

## Autostart

Tray menu → **Start with system** creates or removes `~/.config/autostart/keepdesktop.desktop`. The entry points at this project's virtualenv, so the path may contain spaces (it is quoted correctly).

## Notes & limitations

- This is an **unofficial** client; the Google Keep protocol is not a public API.
- Notes sync as **plain text**. Rich-text (bold/italic, etc.) is not synced, so the misleading formatting buttons were removed from the UI.
- Checklist notes are represented as simple text lines and round-tripped back to Keep list items.
- Window-position memory requires X11/XWayland (see above).
- Advanced Windows-only pieces of the original app (installer, self-updater, rich-text protocol) are intentionally absent.

## Development

Run a quick syntax check:

```bash
python -m py_compile keepdesktop/*.py
```

The code is organized as:

```
keepdesktop/
  main.py           # entry point, single-instance lock, signal handling
  app_controller.py # tray menu, note lifecycle, sync orchestration
  note_window.py    # frameless sticky window: drag/resize/color/pin
  keep_sync.py      # gkeepapi login + two-way sync
  config.py         # XDG paths, colors, positions, autostart, token
  app_icon.py       # generated QIcon
```

## License

[AGPL-3.0](LICENSE), matching the upstream project.

This project is an independent Linux reimplementation and is not affiliated with Google or with the upstream author.

## Credits

- Upstream inspiration: [LukeCGG/Keep-Desktop](https://github.com/LukeCGG/Keep-Desktop)
- Keep API: [kiwidamien/gkeepapi](https://github.com/kiwidamien/gkeepapi)

---

## Türkçe

Google Keep notlarını Linux masaüstünde yapışkan notlar olarak gösteren, sıfırdan yazılmış bir uygulama. Windows sürümünün yaması değildir.

**Kurulum ve çalıştırma**

```bash
git clone https://github.com/kararweb/KeepDesktop-Linux.git
cd KeepDesktop-Linux
./install.sh --autostart
```

Bu komut sanal ortamı kurar, bağımlılıkları yükler, `~/.local/bin/keepdesktop` komutunu ve uygulama menüsü girdisini ekler, oturum açılışında otomatik başlatmayı açar.

Sonrasında:

```bash
keepdesktop
```

(veya uygulama menüsünden **KeepDesktop**). Kaldırmak için: `./install.sh --uninstall` (notlarınız ve ayarlarınız silinmez).

**Wayland:** Wayland uygulamaların pencere konumunu belirlemesine izin vermez. Uygulama bu yüzden Wayland oturumunda otomatik olarak **XWayland (Qt xcb)** kullanır; böylece notlar bıraktığınız yerde açılır. Native Wayland için `KEEPDESKTOP_NATIVE_WAYLAND=1 ./run.sh`.

**Giriş (kolay):** Tepsi ikonuna sağ tık → **Sign in to Google Keep…** → e-postayı yazın → **Google ile giriş yap (tarayıcı)**. Açılan Google sayfasında normal giriş yaparsınız (2FA dahil). Şifre saklanmaz; yalnızca oturum anahtarı `~/.config/keepdesktop/keep_token.dat` dosyasında (chmod 600) tutulur. Gerekirse manuel olarak uygulama şifresi veya master token da kullanılabilir. `BadAuthentication` alırsanız tarayıcı girişini veya uygulama şifresini kullanın.

**Özellikler:** not başına ayrı pencere, konum/boyut hatırlama, tepsi menüsü, iki yönlü senkron, renkler + koyu varyant, sabitleme (always on top), gizle/sil, checklist, çevrimdışı önbellek, otomatik başlatma.

**Kısıtlar:** resmî olmayan API; notlar düz metin olarak senkronlanır; konum hatırlama X11/XWayland gerektirir.

**Lisans:** AGPL-3.0.
