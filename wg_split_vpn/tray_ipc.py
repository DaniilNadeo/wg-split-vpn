import socket
import threading
from typing import Callable, Optional

import pystray

from . import config as cfg
from .platform_utils import create_app_logo


class IPCListener:
    """Single-instance локальный TCP-сервер для фокусировки уже запущенного окна."""

    def __init__(self, on_show: Callable[[], None]):
        self._on_show = on_show
        self._server: Optional[socket.socket] = None
        self._closed = False

    def start(self) -> None:
        try:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            excl = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
            if cfg.IS_WIN and excl is not None:
                srv.setsockopt(socket.SOL_SOCKET, excl, 1)
            else:
                srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("127.0.0.1", cfg.IPC_PORT))
            srv.listen(5)
            self._server = srv
        except Exception:
            self._server = None
            return

        def loop():
            while not self._closed and self._server:
                try:
                    conn, _ = self._server.accept()
                    with conn:
                        conn.settimeout(1.0)
                        data = conn.recv(64)
                        if b"SHOW" in data:
                            conn.sendall(b"OK\n")
                            self._on_show()
                except OSError:
                    if self._closed or self._server is None:
                        break
                    continue
                except Exception:
                    break

        threading.Thread(target=loop, daemon=True, name="IPCListener").start()

    def close(self) -> None:
        self._closed = True
        if self._server:
            try:
                self._server.close()
            except Exception:
                pass
            self._server = None


class TrayManager:
    """Управление иконкой и меню в системном трее (pystray)."""

    def __init__(
        self,
        tr: Callable[..., str],
        get_lang: Callable[[], str],
        is_vpn_active: Callable[[], bool],
        on_show: Callable[[], None],
        on_toggle: Callable[[], None],
        on_quit: Callable[[], None],
        post_ui: Callable[[Callable[[], None]], None],
    ):
        self._tr = tr
        self._get_lang = get_lang
        self._is_vpn_active = is_vpn_active
        self._on_show = on_show
        self._on_toggle = on_toggle
        self._on_quit = on_quit
        self._post_ui = post_ui

        self.icon: Optional[pystray.Icon] = None
        self._ready = False
        self._applied_active: Optional[bool] = None
        self._applied_lang: Optional[str] = None

    @property
    def is_available(self) -> bool:
        return self.icon is not None

    def setup(self) -> None:
        menu = pystray.Menu(
            pystray.MenuItem(lambda item: self._tr("tray_open"), lambda *_: self._on_show(), default=True),
            pystray.MenuItem(
                lambda item: self._tr("tray_stop") if self._is_vpn_active() else self._tr("tray_start"),
                lambda *_: self._on_toggle(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda item: self._tr("tray_exit"), lambda *_: self._on_quit()),
        )
        initial_active = self._is_vpn_active()
        self.icon = pystray.Icon(
            "WGSplitVPN",
            create_app_logo(64, active=initial_active),
            self._tr("tray_title_on") if initial_active else self._tr("tray_title_off"),
            menu=menu,
        )
        self._ready = False
        self._applied_active = None
        self._applied_lang = None

        def _on_ready(icon):
            icon.visible = True
            self._ready = True
            self._post_ui(lambda: self.update(self._is_vpn_active(), force=True))

        try:
            self.icon.run_detached(setup=_on_ready)
        except Exception:
            self.icon = None

    def sync_if_needed(self) -> None:
        if not self.icon or not self._ready:
            return
        actual = self._is_vpn_active()
        if actual != self._applied_active or self._get_lang() != self._applied_lang:
            self.update(actual, force=True)

    def update(self, active: bool, force: bool = False) -> None:
        if not self.icon or not self._ready:
            return
        lang = self._get_lang()
        if not force and active == self._applied_active and lang == self._applied_lang:
            return
        try:
            self.icon.icon = create_app_logo(64, active=active)
            self.icon.title = self._tr("tray_title_on") if active else self._tr("tray_title_off")
            self.icon.update_menu()
            self._applied_active = active
            self._applied_lang = lang
        except Exception:
            pass

    def notify(self, message: str, title: str = "WG Split VPN") -> None:
        if self.icon:
            try:
                self.icon.notify(message, title)
            except Exception:
                pass

    def stop(self) -> None:
        if self.icon:
            try:
                self.icon.stop()
            except Exception:
                pass
            self.icon = None
