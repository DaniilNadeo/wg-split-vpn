import atexit
import collections
import json
import os
import queue
import shutil
import socket
import subprocess
import threading
import time
import tkinter as tk
import urllib.request
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Optional

import customtkinter as ctk
import pystray

from .. import config as cfg
from ..core_singbox import build_singbox_config, fetch_ip_via_socks5, inspect_route
from ..platform_utils import (
    apply_sharp_win32_icon,
    create_app_logo,
    elevate_silently_or_prompt,
    find_ico_file,
    find_singbox_binary,
    is_admin,
    is_autostart_enabled,
    set_autostart,
)
from .tab_apps import ProcessPickerModal, build_apps_tab
from .tab_domains import build_domains_tab
from .tab_home import build_home_tab
from .tab_log import build_log_tab
from .tab_settings import build_settings_tab


class WireGuardSplitApp(ctk.CTk):
    def __init__(self, start_minimized: bool = False):
        super().__init__()
        self.withdraw()

        win_h = cfg.WINDOW_HEIGHT + (
            cfg.ADMIN_BANNER_EXTRA_H if (cfg.IS_WIN and not is_admin()) else 0
        )
        self.title("WG Split VPN")
        self.geometry(f"{cfg.WINDOW_WIDTH}x{win_h}")
        self.resizable(False, False)
        self.configure(fg_color=cfg.BG_ROOT)

        self.lang: str = cfg.detect_default_language()
        self.active_tab: str = "home"
        self.proc: Optional[subprocess.Popen] = None
        self.mac_sb_pid: Optional[int] = None
        self.wg_data: Optional[dict] = None
        self.profile_name: str = ""
        self.available_profiles: list[str] = []
        self.selected_apps: list[str] = (
            ["/Applications/Google Chrome.app"] if cfg.IS_MAC else ["chrome.exe"]
        )
        self.domain_rules: list[dict] = (
            [{"domain": ".ru", "action": "direct"}, {"domain": ".рф", "action": "direct"}]
            if self.lang == "ru"
            else []
        )
        self.domain_add_target: str = "vpn"
        self.domain_filter: str = "all"
        self.routing_mode: str = "include"
        self._profile_menu: Optional[tk.Menu] = None
        self._inspect_tooltip_win: Optional[tk.Toplevel] = None
        self._inspect_tooltip_text: str = ""
        self.inspect_domain_var = ctk.StringVar(value="")
        self.block_quic_var = ctk.BooleanVar(value=True)
        self.autostart_var = ctk.BooleanVar(value=False)
        self.autoconnect_var = ctk.BooleanVar(value=False)
        self.close_action: str = "tray"
        self.tray_notified = False
        self.tray_icon: Optional[pystray.Icon] = None
        self._tray_ready: bool = False
        self._tray_applied_active: Optional[bool] = None
        self._tray_applied_lang: Optional[str] = None
        self._tray_sync_ticks: int = 0
        self._ipc_server: Optional[socket.socket] = None
        self._last_ip_state: tuple[str, dict, str] = ("ip_hint", {}, "#94a3b8")
        self._is_closing = False
        self._ui_queue: "queue.Queue" = queue.Queue()
        self._ui_pump_after_id: Optional[str] = None
        self._built_pages: set[str] = set()
        self._pending_logs: "queue.Queue[str]" = queue.Queue()
        self._icon_applied: bool = False
        self._restart_after_id: Optional[str] = None
        self._vpn_session_id: int = 0
        self._stopping_session_id: int = -1

        self._pump_ui_queue()
        self._bind_macos_shortcuts()
        self._start_ipc_listener()
        self._load_state()
        self._migrate_legacy_profile()
        self._build_ui()
        self._apply_language()
        self._refresh_apps_list()
        self._refresh_domains_list()
        self._setup_tray_icon()

        self._reload_profiles_list(preferred_name=self.profile_name, silent=True)
        threading.Thread(target=self._sync_initial_autostart, daemon=True).start()

        if not (start_minimized and self.tray_icon is not None):
            self.after(0, self._present_window_atomically)

        if self.autoconnect_var.get() and self.wg_data is not None:
            self.after(200, self.start_vpn)

        atexit.register(self._atexit_cleanup)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _post_ui(self, fn) -> None:
        if not self._is_closing:
            self._ui_queue.put(fn)

    def _pump_ui_queue(self) -> None:
        if self._is_closing:
            return
        for _ in range(100):
            try:
                fn = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                if not self._is_closing:
                    fn()
            except Exception:
                pass
        self._flush_pending_logs()
        self._tray_sync_ticks += 1
        if self._tray_sync_ticks >= 10:
            self._tray_sync_ticks = 0
            self._sync_tray_state_if_needed()
        if not self._is_closing:
            try:
                self._ui_pump_after_id = self.after(100, self._pump_ui_queue)
            except Exception:
                self._ui_pump_after_id = None

    def _schedule_vpn_restart(self, delay_ms: int = 200) -> None:
        if self._is_closing:
            return
        if self._restart_after_id:
            try:
                self.after_cancel(self._restart_after_id)
            except Exception:
                pass
            self._restart_after_id = None

        def _do_restart():
            self._restart_after_id = None
            if not self._is_closing and self.wg_data is not None:
                self.start_vpn()

        self._restart_after_id = self.after(delay_ms, _do_restart)

    def _atexit_cleanup(self) -> None:
        self._is_closing = True
        proc = self.proc
        self.proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if self._ipc_server:
            try:
                self._ipc_server.close()
            except Exception:
                pass
            self._ipc_server = None

    def _bind_macos_shortcuts(self):
        if not cfg.IS_MAC:
            return
        try:
            self.createcommand("tk::mac::ReopenApplication", self._restore_window)
            for cls in ("Entry", "Text"):
                self.bind_class(cls, "<Command-c>", lambda e: e.widget.event_generate("<<Copy>>"))
                self.bind_class(cls, "<Command-v>", lambda e: e.widget.event_generate("<<Paste>>"))
                self.bind_class(cls, "<Command-x>", lambda e: e.widget.event_generate("<<Cut>>"))
                self.bind_class(cls, "<Command-a>", lambda e: e.widget.event_generate("<<SelectAll>>"))
        except Exception:
            pass

    def _migrate_legacy_profile(self):
        if cfg.LEGACY_CONF_FILE.is_file() and not any(cfg.PROFILES_DIR.glob("*.conf")):
            target_name = (
                self.profile_name
                if self.profile_name.endswith(".conf")
                else "profile.conf"
            )
            try:
                shutil.copy2(cfg.LEGACY_CONF_FILE, cfg.PROFILES_DIR / target_name)
                self.profile_name = target_name
            except Exception:
                pass

    def _sync_initial_autostart(self):
        enabled = is_autostart_enabled()
        self._post_ui(lambda: self.autostart_var.set(enabled))

    def _present_window_atomically(self):
        if self._is_closing:
            return
        try:
            self.update_idletasks()
            self.deiconify()
            self.state("normal")
            if not self._icon_applied:
                self._apply_window_icon()
            self.lift()
            self.focus_force()
        except Exception:
            self.deiconify()
            self.state("normal")

    def _tr(self, key: str, **kwargs) -> str:
        text = cfg.TRANSLATIONS[self.lang].get(key, key)
        return text.format(**kwargs) if kwargs else text

    def _start_ipc_listener(self):
        try:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            excl = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
            if cfg.IS_WIN and excl is not None:
                srv.setsockopt(socket.SOL_SOCKET, excl, 1)
            else:
                srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("127.0.0.1", cfg.IPC_PORT))
            srv.listen(5)
            self._ipc_server = srv
        except Exception:
            self._ipc_server = None
            return

        def loop():
            while not self._is_closing and self._ipc_server:
                try:
                    conn, _ = self._ipc_server.accept()
                    with conn:
                        conn.settimeout(1.0)
                        data = conn.recv(64)
                        if b"SHOW" in data:
                            conn.sendall(b"OK\n")
                            self._post_ui(self._restore_window)
                except OSError:
                    if self._is_closing or self._ipc_server is None:
                        break
                    continue
                except Exception:
                    break

        threading.Thread(target=loop, daemon=True, name="IPCListener").start()

    def _apply_window_icon(self):
        try:
            ico_path = find_ico_file()
            if ico_path and cfg.IS_WIN:
                self.iconbitmap(ico_path)
                apply_sharp_win32_icon(self, ico_path)
            self._icon_applied = True
        except Exception:
            pass

    def _is_vpn_active(self) -> bool:
        if cfg.IS_MAC:
            if not self.mac_sb_pid:
                return False
            try:
                os.kill(self.mac_sb_pid, 0)
                return True
            except PermissionError:
                return True
            except ProcessLookupError:
                self.mac_sb_pid = None
                return False
            except Exception:
                return False
        proc = self.proc
        return bool(proc is not None and proc.poll() is None)

    def _setup_tray_icon(self):
        menu = pystray.Menu(
            pystray.MenuItem(
                lambda item: self._tr("tray_open"),
                self._tray_show_window,
                default=True,
            ),
            pystray.MenuItem(
                lambda item: self._tr("tray_stop")
                if self._is_vpn_active()
                else self._tr("tray_start"),
                self._tray_toggle_vpn,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda item: self._tr("tray_exit"), self._tray_quit),
        )
        initial_active = self._is_vpn_active()
        self.tray_icon = pystray.Icon(
            "WGSplitVPN",
            create_app_logo(64, active=initial_active),
            self._tr("tray_title_on") if initial_active else self._tr("tray_title_off"),
            menu=menu,
        )
        self._tray_ready = False
        self._tray_applied_active = None
        self._tray_applied_lang = None

        def _on_tray_ready(icon):
            icon.visible = True
            self._tray_ready = True
            self._post_ui(lambda: self._update_tray_state(self._is_vpn_active(), force=True))

        try:
            self.tray_icon.run_detached(setup=_on_tray_ready)
        except Exception:
            self.tray_icon = None

    def _sync_tray_state_if_needed(self):
        if not self.tray_icon or not self._tray_ready or self._is_closing:
            return
        actual = self._is_vpn_active()
        if actual != self._tray_applied_active or self.lang != self._tray_applied_lang:
            self._update_tray_state(actual, force=True)

    def _update_tray_state(self, active: bool, force: bool = False):
        if not self.tray_icon or not self._tray_ready:
            return
        if not force and active == self._tray_applied_active and self.lang == self._tray_applied_lang:
            return
        try:
            self.tray_icon.icon = create_app_logo(64, active=active)
            self.tray_icon.title = (
                self._tr("tray_title_on") if active else self._tr("tray_title_off")
            )
            self.tray_icon.update_menu()
            self._tray_applied_active = active
            self._tray_applied_lang = self.lang
        except Exception:
            pass

    def _tray_show_window(self, icon=None, item=None):
        self._post_ui(self._restore_window)

    def _restore_window(self):
        if self._is_closing:
            return
        try:
            self.deiconify()
            self.state("normal")
            if not self._icon_applied:
                self._apply_window_icon()
            self.lift()
            self.attributes("-topmost", True)
            self.after(
                80,
                lambda: None if self._is_closing else self.attributes("-topmost", False),
            )
            self.focus_force()
        except Exception:
            self.deiconify()
            self.state("normal")

    def _tray_toggle_vpn(self, icon=None, item=None):
        self._post_ui(self.toggle_vpn)

    def _tray_quit(self, icon=None, item=None):
        self._post_ui(self._quit_application)

    def _load_state(self):
        if cfg.STATE_FILE.is_file():
            try:
                data = json.loads(cfg.STATE_FILE.read_text(encoding="utf-8"))
                saved_lang = data.get("language")
                if saved_lang in cfg.TRANSLATIONS:
                    self.lang = saved_lang
                self.profile_name = data.get("profile_name", "")
                apps = data.get("selected_apps")
                if isinstance(apps, list) and apps:
                    self.selected_apps = apps
                if "routing_mode" in data and data["routing_mode"] in (
                    "include",
                    "exclude",
                    "all",
                ):
                    self.routing_mode = data["routing_mode"]
                elif data.get("full_tunnel"):
                    self.routing_mode = "all"
                self.block_quic_var.set(bool(data.get("block_quic", True)))
                self.autoconnect_var.set(bool(data.get("auto_connect", False)))
                saved_close = data.get("close_action", "tray")
                if saved_close in ("tray", "exit"):
                    self.close_action = saved_close

                if isinstance(data.get("domain_rules"), list):
                    migrated: list[dict] = []
                    seen: set[str] = set()
                    for item in data["domain_rules"]:
                        if not isinstance(item, dict):
                            continue
                        norm = cfg.normalize_domain_entry(str(item.get("domain", "")))
                        act = item.get("action", "direct")
                        if norm and act in ("vpn", "direct") and norm not in seen:
                            seen.add(norm)
                            migrated.append({"domain": norm, "action": act})
                    self.domain_rules = migrated
                else:
                    legacy_bypass_on = bool(
                        data.get("bypass_local", data.get("bypass_ru", False))
                    )
                    legacy_raw = str(data.get("bypass_domains", ""))
                    if legacy_bypass_on and legacy_raw.strip():
                        self.domain_rules = [
                            {"domain": d, "action": "direct"}
                            for d in cfg.parse_domain_tokens(legacy_raw)
                        ]
                    elif "bypass_local" in data or "bypass_ru" in data:
                        self.domain_rules = []
            except Exception:
                pass

    def _save_state(self):
        try:
            cfg.STATE_FILE.write_text(
                json.dumps(
                    {
                        "language": self.lang,
                        "profile_name": self.profile_name,
                        "selected_apps": self.selected_apps,
                        "domain_rules": self.domain_rules,
                        "routing_mode": self.routing_mode,
                        "block_quic": self.block_quic_var.get(),
                        "auto_connect": self.autoconnect_var.get(),
                        "close_action": self.close_action,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _build_ui(self):
        if cfg.IS_WIN and not is_admin():
            self.admin_banner = ctk.CTkFrame(
                self, fg_color="#4c1d1d", corner_radius=12
            )
            self.admin_banner.pack(fill="x", padx=16, pady=(10, 0))
            self.admin_lbl = ctk.CTkLabel(
                self.admin_banner, text="", height=20, text_color="#fecaca"
            )
            self.admin_lbl.pack(side="left", padx=12, pady=6)
            self.admin_btn = ctk.CTkButton(
                self.admin_banner,
                text="",
                width=110,
                height=26,
                corner_radius=13,
                fg_color="#dc2626",
                hover_color="#b91c1c",
                command=elevate_silently_or_prompt,
            )
            self.admin_btn.pack(side="right", padx=12, pady=5)

        topbar = tk.Frame(self, bg=cfg.BG_ROOT)
        topbar.pack(fill="x", padx=16, pady=(12, 8))

        self.lang_btn = ctk.CTkButton(
            topbar,
            text="EN / RU",
            width=66,
            height=30,
            corner_radius=15,
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color=cfg.BTN_BG,
            hover_color=cfg.BTN_HOVER,
            border_width=1,
            border_color=cfg.BTN_BORDER,
            text_color="#93c5fd",
            command=self._toggle_language,
        )
        self.lang_btn.pack(side="right", padx=(6, 0))

        nav_box = tk.Frame(topbar, bg=cfg.BG_ROOT)
        nav_box.pack(side="left", fill="x", expand=True)

        nav_widths = {
            "home": 96,
            "apps": 124,
            "domains": 96,
            "settings": 112,
            "log": 88,
        }
        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        for idx, tab_id in enumerate(("home", "apps", "domains", "settings", "log")):
            btn = ctk.CTkButton(
                nav_box,
                text="",
                height=30,
                width=nav_widths[tab_id],
                corner_radius=15,
                font=ctk.CTkFont(size=12, weight="bold"),
                fg_color=cfg.BTN_BG,
                hover_color=cfg.BTN_HOVER,
                border_width=1,
                border_color=cfg.BTN_BORDER,
                text_color="#94a3b8",
                command=lambda t=tab_id: self._switch_tab(t),
            )
            btn.pack(
                side="left",
                padx=(0 if idx == 0 else 2, 0 if idx == 4 else 2),
                fill="x",
                expand=True,
            )
            self.nav_buttons[tab_id] = btn

        self.pages_container = tk.Frame(self, bg=cfg.BG_ROOT)
        self.pages_container.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        self.pages_container.grid_rowconfigure(0, weight=1)
        self.pages_container.grid_columnconfigure(0, weight=1)

        self.pages: dict[str, tk.Frame] = {}
        for tab_id in ("home", "apps", "domains", "settings", "log"):
            frame = tk.Frame(self.pages_container, bg=cfg.BG_ROOT)
            frame.grid(row=0, column=0, sticky="nsew")
            frame.grid_remove()
            self.pages[tab_id] = frame

        for tab_id in ("home", "apps", "domains", "settings", "log"):
            self._ensure_page_built(tab_id)
        self._switch_tab("home")

    def _ensure_page_built(self, tab_id: str) -> None:
        if tab_id in self._built_pages:
            return
        parent = self.pages.get(tab_id)
        if parent is None:
            return
        self._built_pages.add(tab_id)
        builders = {
            "home": build_home_tab,
            "apps": build_apps_tab,
            "domains": build_domains_tab,
            "settings": build_settings_tab,
            "log": build_log_tab,
        }
        fn = builders.get(tab_id)
        if fn:
            fn(self, parent)

    def _build_remaining_pages_background(self) -> None:
        if self._is_closing:
            return
        for tid in ("apps", "domains", "settings", "log"):
            if tid not in self._built_pages:
                self._ensure_page_built(tid)
                self.after(60, self._build_remaining_pages_background)
                return
        self._apply_language()

    def _switch_tab(self, tab_id: str):
        self._close_profile_drawer()
        self._hide_inspector_tooltip()
        if tab_id == self.active_tab and self.pages[tab_id].winfo_ismapped():
            return
        prev_tab = self.active_tab
        self.active_tab = tab_id

        self._ensure_page_built(tab_id)
        if prev_tab in self.pages and prev_tab != tab_id:
            self.pages[prev_tab].grid_remove()
        self.pages[tab_id].grid()

        if prev_tab in self.nav_buttons and prev_tab != tab_id:
            self.nav_buttons[prev_tab].configure(
                fg_color=cfg.BTN_BG,
                hover_color=cfg.BTN_HOVER,
                border_color=cfg.BTN_BORDER,
                text_color="#94a3b8",
            )
        self.nav_buttons[tab_id].configure(
            fg_color=cfg.ACCENT_BG,
            hover_color=cfg.ACCENT_HOVER,
            border_color=cfg.ACCENT_BORDER,
            text_color="#ffffff",
        )

    def _toggle_language(self):
        self._close_profile_drawer()
        self.lang = "en" if self.lang == "ru" else "ru"
        self._save_state()
        self._apply_language()

    def _apply_language(self):
        if hasattr(self, "admin_lbl"):
            self.admin_lbl.configure(text=self._tr("admin_warn"))
        if hasattr(self, "admin_btn"):
            self.admin_btn.configure(text=self._tr("admin_restart"))

        self.nav_buttons["home"].configure(text=self._tr("nav_home"))
        self.nav_buttons["apps"].configure(text=self._tr("nav_apps"))
        self.nav_buttons["domains"].configure(text=self._tr("nav_domains"))
        self.nav_buttons["settings"].configure(text=self._tr("nav_settings"))
        self.nav_buttons["log"].configure(text=self._tr("nav_log"))

        if self._is_vpn_active():
            self.status_badge.configure(text=self._tr("status_on"), text_color="#34d399")
            self.status_pill.configure(fg_color="#064e3b", border_color="#059669")
            self.toggle_btn.configure(text=self._tr("btn_disconnect"))
        else:
            self.status_badge.configure(text=self._tr("status_off"), text_color="#94a3b8")
            self.status_pill.configure(fg_color="#1e2433", border_color="#2a344a")
            self.toggle_btn.configure(text=self._tr("btn_connect"))

        if not self.available_profiles:
            self.profile_selector.configure(values=[self._tr("no_profiles")], state="disabled")
            self.profile_selector.set(self._tr("no_profiles"))

        self.import_btn.configure(text=self._tr("import_btn"))
        self.routing_title_lbl.configure(text=self._tr("routing_title"))

        mode_vals = [
            self._tr("mode_include"),
            self._tr("mode_exclude"),
            self._tr("mode_all"),
        ]
        self.mode_selector.configure(values=mode_vals)
        mode_map = {
            "include": self._tr("mode_include"),
            "exclude": self._tr("mode_exclude"),
            "all": self._tr("mode_all"),
        }
        self.mode_selector.set(mode_map[self.routing_mode])

        self.edit_apps_btn.configure(text=self._tr("configure_btn"))
        self.ip_check_btn.configure(text=self._tr("check_ip_btn"))

        ip_key, ip_kwargs, ip_color = self._last_ip_state
        self.ip_result_label.configure(
            text=self._tr(ip_key, **ip_kwargs), text_color=ip_color
        )

        if not hasattr(self, "apps_direction_selector"):
            self._update_tray_state(self._is_vpn_active())
            return

        self.apps_direction_selector.configure(
            values=[self._tr("mode_include"), self._tr("mode_exclude")]
        )
        if self.routing_mode == "exclude":
            self.apps_direction_selector.set(self._tr("mode_exclude"))
        else:
            self.apps_direction_selector.set(self._tr("mode_include"))

        self.manual_entry.configure(placeholder_text=self._tr("apps_placeholder"))
        self.add_app_btn.configure(text=self._tr("add_btn"))
        self.pick_proc_btn.configure(text=self._tr("pick_proc_btn"))
        self.pick_exe_btn.configure(text=self._tr("pick_exe_btn"))

        self.domain_target_selector.configure(
            values=[self._tr("dom_target_vpn"), self._tr("dom_target_direct")]
        )
        self.domain_target_selector.set(
            self._tr("dom_target_vpn")
            if self.domain_add_target == "vpn"
            else self._tr("dom_target_direct")
        )
        self._sync_domain_target_ui()
        self.domain_entry.configure(placeholder_text=self._tr("dom_placeholder"))
        self.add_domain_btn.configure(text=self._tr("add_btn"))
        self.clear_domains_btn.configure(text=self._tr("dom_clear_btn"))
        self.inspect_title_lbl.configure(text=self._tr("insp_lbl"))
        self.inspect_domain_entry.configure(placeholder_text=self._tr("insp_dom_ph"))
        self._sync_inspector_apps()

        self.set_startup_hdr.configure(text=self._tr("set_startup_hdr"))
        self.chk_autostart.configure(text=self._tr("chk_autostart"))
        self.chk_autoconnect.configure(text=self._tr("chk_autoconnect"))
        self.close_lbl.configure(text=self._tr("close_lbl"))

        self.close_selector.configure(
            values=[self._tr("close_tray"), self._tr("close_exit")]
        )
        self.close_selector.set(
            self._tr("close_tray")
            if self.close_action == "tray"
            else self._tr("close_exit")
        )

        self.set_net_hdr.configure(text=self._tr("set_net_hdr"))
        self.chk_quic.configure(text=self._tr("chk_quic"))
        self.open_dir_btn.configure(text=self._tr("open_dir_btn"))
        self.open_domains_btn.configure(text=self._tr("open_domains_btn"))
        self.about_lbl.configure(text=self._tr("about_line"))

        self.log_hdr_lbl.configure(text=self._tr("log_hdr"))
        self.copy_log_btn.configure(text=self._tr("copy_log_btn"))
        self.clear_log_btn.configure(text=self._tr("clear_log_btn"))

        self._refresh_apps_list()
        self._refresh_domains_list()
        self._update_route_inspector()
        self._update_tray_state(self._is_vpn_active())

    def _close_profile_drawer(self):
        pass

    def _reload_profiles_list(self, preferred_name: str = "", silent: bool = False) -> None:
        self._close_profile_drawer()
        files = sorted([p.name for p in cfg.PROFILES_DIR.glob("*.conf")], key=str.lower)
        self.available_profiles = files
        if not files:
            self.wg_data = None
            self.profile_name = ""
            self.server_label.configure(text="")
            self.profile_selector.configure(values=[self._tr("no_profiles")], state="disabled")
            self.profile_selector.set(self._tr("no_profiles"))
            self.del_prof_btn.configure(state="disabled")
            return
        chosen = preferred_name if preferred_name in files else files[0]
        self.profile_selector.configure(values=files, state="normal")
        self.profile_selector.set(chosen)
        self.del_prof_btn.configure(state="normal")
        self._activate_profile(chosen, silent=silent, restart_if_active=False)

    def _activate_profile(self, name: str, silent: bool = False, restart_if_active: bool = True) -> bool:
        target = cfg.PROFILES_DIR / name
        if not target.is_file():
            return False
        try:
            raw_text = target.read_text(encoding="utf-8-sig")
            parsed = cfg.parse_wg_conf(raw_text)
            self.wg_data = parsed
            self.profile_name = name
            self.profile_selector.set(name)
            self.server_label.configure(text=f"{parsed['server']}:{parsed['server_port']}")
            self._save_state()
            self._log(f"[GUI] Active profile: {name} ({parsed['server']}:{parsed['server_port']})")
            if restart_if_active and self._is_vpn_active():
                self.stop_vpn()
                self._schedule_vpn_restart(200)
            return True
        except Exception as exc:
            if not silent:
                messagebox.showerror("Config Error", f"{name}: {exc}")
            self._log(f"[ERROR] Failed to load {name}: {exc}")
            return False

    def _on_profile_selected(self, selected_name: str):
        if selected_name in self.available_profiles and selected_name != self.profile_name:
            self._activate_profile(selected_name, silent=False, restart_if_active=True)

    def _delete_current_profile(self):
        self._close_profile_drawer()
        if not self.profile_name or self.profile_name not in self.available_profiles:
            return
        if not messagebox.askyesno(
            self._tr("del_prof_t"), self._tr("del_prof_q", name=self.profile_name)
        ):
            return
        was_active = self._is_vpn_active()
        if was_active:
            self.stop_vpn()
        try:
            (cfg.PROFILES_DIR / self.profile_name).unlink(missing_ok=True)
        except Exception:
            pass
        self._reload_profiles_list(preferred_name="", silent=True)
        self._save_state()
        if was_active and self.wg_data is not None:
            self._schedule_vpn_restart(200)

    def _choose_conf(self):
        self._close_profile_drawer()
        paths = filedialog.askopenfilenames(
            title=self._tr("import_dialog"),
            filetypes=[("WireGuard Config", "*.conf"), ("All Files", "*.*")],
        )
        if not paths:
            return
        last_valid = ""
        for p_str in paths:
            src = Path(p_str)
            try:
                raw_text = src.read_text(encoding="utf-8-sig")
                cfg.parse_wg_conf(raw_text)
                dest = cfg.PROFILES_DIR / src.name
                dest.write_text(raw_text, encoding="utf-8")
                last_valid = src.name
                self._log(f"[GUI] Imported profile: {src.name}")
            except Exception as exc:
                messagebox.showerror("Config Error", f"{src.name}: {exc}")
                self._log(f"[ERROR] Failed to import {src.name}: {exc}")
        if last_valid:
            was_active = self._is_vpn_active()
            self._reload_profiles_list(preferred_name=last_valid, silent=True)
            if was_active:
                self.stop_vpn()
                self._schedule_vpn_restart(200)

    def _open_appdata_folder(self):
        if cfg.IS_WIN:
            os.startfile(str(cfg.APPDATA_ROOT))
        elif cfg.IS_MAC:
            subprocess.Popen(["open", str(cfg.APPDATA_ROOT)])

    def _on_autostart_toggle(self):
        desired = self.autostart_var.get()
        self.chk_autostart.configure(state="disabled")

        def worker():
            ok, msg = set_autostart(desired)

            def finish():
                self.chk_autostart.configure(state="normal")
                if not ok:
                    self.autostart_var.set(not desired)
                    messagebox.showerror("Error", msg)
                else:
                    self._log(f"[GUI] {msg}")
                    self._save_state()

            self._post_ui(finish)

        threading.Thread(target=worker, daemon=True).start()

    def _on_close_mode_change(self, selected_label: str):
        self.close_action = "tray" if selected_label == self._tr("close_tray") else "exit"
        self._save_state()

    def _on_home_mode_change(self, selected_label: str):
        if selected_label == self._tr("mode_exclude"):
            self.routing_mode = "exclude"
        elif selected_label == self._tr("mode_all"):
            self.routing_mode = "all"
        else:
            self.routing_mode = "include"
        self._save_state()
        self._refresh_apps_list()

    def _on_apps_tab_direction_change(self, selected_label: str):
        self.routing_mode = "exclude" if selected_label == self._tr("mode_exclude") else "include"
        self.mode_selector.set(selected_label)
        self._save_state()
        self._refresh_apps_list()

    def _sync_apps_direction_ui(self):
        if not hasattr(self, "apps_direction_selector"):
            return
        if self.routing_mode == "exclude":
            self.apps_direction_selector.set(self._tr("mode_exclude"))
            self.apps_hint_lbl.configure(text=self._tr("apps_hint_exc"), text_color="#fbbf24")
        elif self.routing_mode == "all":
            self.apps_hint_lbl.configure(text=self._tr("apps_hint_all"), text_color="#60a5fa")
        else:
            self.apps_direction_selector.set(self._tr("mode_include"))
            self.apps_hint_lbl.configure(text=self._tr("apps_hint_inc"), text_color="#34d399")

    def _on_domain_target_change(self, selected_label: str):
        self.domain_add_target = "direct" if selected_label == self._tr("dom_target_direct") else "vpn"
        self._sync_domain_target_ui()

    def _sync_domain_target_ui(self):
        if self.domain_add_target == "direct":
            self.domain_target_selector.configure(
                selected_color="#d97706", selected_hover_color="#b45309"
            )
            self.domains_hint_lbl.configure(text=self._tr("dom_hint_direct"), text_color="#fbbf24")
        else:
            self.domain_target_selector.configure(
                selected_color=cfg.ACCENT_BG, selected_hover_color=cfg.ACCENT_HOVER
            )
            self.domains_hint_lbl.configure(text=self._tr("dom_hint_vpn"), text_color="#34d399")

    def _on_domain_filter_change(self, selected_label: str):
        if selected_label.startswith(self._tr("dom_filter_vpn", n="").split("(")[0].strip()):
            self.domain_filter = "vpn"
        elif selected_label.startswith(self._tr("dom_filter_direct", n="").split("(")[0].strip()):
            self.domain_filter = "direct"
        else:
            self.domain_filter = "all"
        self._refresh_domains_list()

    def _add_domain_batch(self, raw_items: list[str], target: Optional[str] = None):
        action = target if target in ("vpn", "direct") else self.domain_add_target
        changed = False
        by_domain = {entry["domain"]: entry for entry in self.domain_rules}
        for raw in raw_items:
            norm = cfg.normalize_domain_entry(raw)
            if not norm:
                continue
            if norm in by_domain:
                if by_domain[norm]["action"] != action:
                    by_domain[norm]["action"] = action
                    changed = True
            else:
                entry = {"domain": norm, "action": action}
                self.domain_rules.append(entry)
                by_domain[norm] = entry
                changed = True
        if changed:
            self._save_state()
            self._refresh_domains_list()
            self._update_apps_summary()

    def _add_manual_domain(self):
        raw = self.domain_entry.get().strip()
        if raw:
            tokens = cfg.parse_domain_tokens(raw)
            if tokens:
                self._add_domain_batch(tokens)
                self.domain_entry.delete(0, "end")

    def _toggle_domain_action(self, domain: str):
        for entry in self.domain_rules:
            if entry["domain"] == domain:
                entry["action"] = "direct" if entry["action"] == "vpn" else "vpn"
                self._save_state()
                self._refresh_domains_list()
                self._update_apps_summary()
                return

    def _remove_domain(self, domain: str):
        before = len(self.domain_rules)
        self.domain_rules = [e for e in self.domain_rules if e["domain"] != domain]
        if len(self.domain_rules) != before:
            self._save_state()
            self._refresh_domains_list()
            self._update_apps_summary()

    def _clear_all_domains(self):
        if not self.domain_rules:
            return
        if not messagebox.askyesno(
            self._tr("dom_clear_t"), self._tr("dom_clear_q", count=len(self.domain_rules))
        ):
            return
        self.domain_rules = []
        self._save_state()
        self._refresh_domains_list()
        self._update_apps_summary()

    def _refresh_domains_list(self):
        if not hasattr(self, "domain_filter_selector"):
            return
        vpn_count = sum(1 for e in self.domain_rules if e["action"] == "vpn")
        dir_count = sum(1 for e in self.domain_rules if e["action"] == "direct")
        total_count = vpn_count + dir_count
        lbl_all = self._tr("dom_filter_all", n=total_count)
        lbl_vpn = self._tr("dom_filter_vpn", n=vpn_count)
        lbl_dir = self._tr("dom_filter_direct", n=dir_count)
        self.domain_filter_selector.configure(values=[lbl_all, lbl_vpn, lbl_dir])
        if self.domain_filter == "vpn":
            self.domain_filter_selector.set(lbl_vpn)
        elif self.domain_filter == "direct":
            self.domain_filter_selector.set(lbl_dir)
        else:
            self.domain_filter_selector.set(lbl_all)
        self.clear_domains_btn.configure(state="normal" if total_count > 0 else "disabled")
        for w in self.domains_scroll.winfo_children():
            w.destroy()
        if not self.domain_rules:
            ctk.CTkLabel(self.domains_scroll, text=self._tr("dom_empty"), text_color="#64748b").pack(pady=18)
            self._update_route_inspector()
            return
        shown = [
            e for e in self.domain_rules if self.domain_filter == "all" or e["action"] == self.domain_filter
        ]
        if not shown:
            ctk.CTkLabel(self.domains_scroll, text=self._tr("dom_empty_filter"), text_color="#64748b").pack(pady=18)
            self._update_route_inspector()
            return
        for entry in shown:
            dom = entry["domain"]
            is_direct = entry["action"] == "direct"
            row = ctk.CTkFrame(
                self.domains_scroll, fg_color="#1d2434", corner_radius=10, border_width=1, border_color="#283248"
            )
            row.pack(fill="x", pady=3, padx=4)
            ctk.CTkLabel(row, text=f"  {dom}", font=ctk.CTkFont(family="Consolas", size=12), text_color="#e2e8f0").pack(side="left", pady=4)
            ctk.CTkButton(
                row, text="✕", width=26, height=24, corner_radius=12, fg_color="transparent",
                hover_color="#7f1d1d", text_color="#94a3b8", command=lambda d=dom: self._remove_domain(d)
            ).pack(side="right", padx=(4, 6), pady=3)
            ctk.CTkButton(
                row, text=self._tr("badge_direct") if is_direct else self._tr("badge_vpn"),
                font=ctk.CTkFont(size=10, weight="bold"),
                fg_color="#451a03" if is_direct else "#064e3b",
                hover_color="#78350f" if is_direct else "#047857",
                text_color="#fbbf24" if is_direct else "#34d399",
                corner_radius=8, width=64, height=22, command=lambda d=dom: self._toggle_domain_action(d)
            ).pack(side="right", padx=4, pady=3)
        self._update_route_inspector()

    def _sync_inspector_apps(self):
        if not hasattr(self, "inspect_app_selector"):
            return
        any_lbl = self._tr("insp_any_app")
        app_labels = [self._display_app_label(x) for x in self.selected_apps]
        values = [any_lbl] + app_labels
        cur = self.inspect_app_selector.get()
        self.inspect_app_selector.configure(values=values)
        if cur in values:
            self.inspect_app_selector.set(cur)
        else:
            self.inspect_app_selector.set(any_lbl)

    def _get_inspector_selected_process(self) -> str:
        if not hasattr(self, "inspect_app_selector"):
            return ""
        val = self.inspect_app_selector.get()
        if not val or val == self._tr("insp_any_app"):
            return ""
        for raw_app in self.selected_apps:
            if self._display_app_label(raw_app) == val:
                return raw_app
        return val

    def _update_route_inspector(self):
        if not hasattr(self, "inspect_badge"):
            return
        proc_val = self._get_inspector_selected_process()
        res = inspect_route(
            self.inspect_domain_var.get(),
            proc_val,
            self.domain_rules,
            self.selected_apps,
            routing_mode=self.routing_mode,
            block_quic=self.block_quic_var.get(),
            is_mac=cfg.IS_MAC,
        )
        act, rtype, rule = res["action"], res["reason_type"], res["rule"]
        if act == "vpn":
            self.inspect_badge.configure(text=self._tr("badge_vpn"), fg_color="#064e3b", text_color="#34d399")
            reason_color = "#a7f3d0"
        elif act == "direct":
            self.inspect_badge.configure(text=self._tr("badge_direct"), fg_color="#451a03", text_color="#fbbf24")
            reason_color = "#fde68a"
        elif act == "depends":
            self.inspect_badge.configure(text=self._tr("badge_depends"), fg_color="#1e293b", text_color="#93c5fd")
            reason_color = "#bfdbfe"
        else:
            self.inspect_badge.configure(text="—", fg_color="#1e2433", text_color="#94a3b8")
            reason_color = "#64748b"

        if len(self.selected_apps) == 1:
            apps_short = self._display_app_label(self.selected_apps[0])
        else:
            apps_short = self._tr("insp_apps_n", n=len(self.selected_apps))
        apps_full = ", ".join(self._display_app_label(x) for x in self.selected_apps[:6])
        if len(self.selected_apps) > 6:
            apps_full += f" +{len(self.selected_apps) - 6}"

        mapping = {
            "idle": self._tr("insp_idle"),
            "domain": self._tr("insp_r_dom", rule=rule),
            "app": self._tr("insp_r_app", rule=self._display_app_label(rule)),
            "all": self._tr("insp_r_all"),
            "depends_include": self._tr("insp_r_dep_inc", apps=apps_short),
            "depends_exclude": self._tr("insp_r_dep_exc", apps=apps_short),
            "default_vpn": self._tr("insp_r_def_vpn"),
            "default_direct": self._tr("insp_r_def_dir"),
        }
        reason = mapping.get(rtype, self._tr("insp_r_ip"))
        if res.get("quic_blocked") and rtype in ("domain", "app", "all", "default_vpn"):
            reason = f"{reason} • {self._tr('insp_quic_off')}"

        if rtype == "depends_include":
            full_tip = self._tr("insp_tip_dep_inc", apps=apps_full)
        elif rtype == "depends_exclude":
            full_tip = self._tr("insp_tip_dep_exc", apps=apps_full)
        else:
            full_tip = reason
        self._inspect_tooltip_text = full_tip if rtype != "idle" else ""

        display_reason = reason if len(reason) <= 32 else (reason[:30] + "…")
        self.inspect_reason_lbl.configure(text=display_reason, text_color=reason_color)

    def _show_inspector_tooltip(self, _event=None):
        text = self._inspect_tooltip_text
        if not text or self._is_closing:
            return
        self._hide_inspector_tooltip()
        try:
            tip = tk.Toplevel(self)
            tip.wm_overrideredirect(True)
            tip.configure(bg=cfg.BORDER_CARD)
            lbl = tk.Label(
                tip,
                text=text,
                bg="#111622",
                fg="#e2e8f0",
                font=("Segoe UI" if cfg.IS_WIN else "Helvetica", 9),
                padx=8,
                pady=4,
            )
            lbl.pack(padx=1, pady=1)
            tip.update_idletasks()
            rx = self.inspect_reason_lbl.winfo_rootx()
            ry = self.inspect_reason_lbl.winfo_rooty() - tip.winfo_reqheight() - 6
            win_right = self.winfo_rootx() + self.winfo_width() - 8
            if rx + tip.winfo_reqwidth() > win_right:
                rx = max(8, win_right - tip.winfo_reqwidth())
            tip.wm_geometry(f"+{rx}+{max(8, ry)}")
            self._inspect_tooltip_win = tip
        except Exception:
            self._inspect_tooltip_win = None

    def _hide_inspector_tooltip(self, _event=None):
        tip = self._inspect_tooltip_win
        if tip is not None:
            self._inspect_tooltip_win = None
            try:
                tip.destroy()
            except Exception:
                pass

    def _display_app_label(self, raw_target: str) -> str:
        return Path(raw_target).name if raw_target.startswith("/") else raw_target

    def _update_apps_summary(self):
        self._sync_apps_direction_ui()
        vpn_dom = sum(1 for e in self.domain_rules if e["action"] == "vpn")
        dir_dom = sum(1 for e in self.domain_rules if e["action"] == "direct")
        dom_suffix = (
            self._tr("sum_dom_suffix", vpn=vpn_dom, direct=dir_dom)
            if (vpn_dom or dir_dom)
            else ""
        )
        if self.routing_mode == "all":
            self.apps_summary_label.configure(text=self._tr("sum_all", dom=dom_suffix), text_color="#60a5fa")
            self.edit_apps_btn.configure(state="disabled")
            return
        self.edit_apps_btn.configure(state="normal")
        count = len(self.selected_apps)
        preview = ", ".join(self._display_app_label(x) for x in self.selected_apps[:2])
        extra = f" +{count - 2}" if count > 2 else ""
        if self.routing_mode == "exclude":
            txt = self._tr("sum_exc_empty", dom=dom_suffix) if count == 0 else self._tr("sum_exc", count=count, list=preview + extra, dom=dom_suffix)
            self.apps_summary_label.configure(text=txt, text_color="#94a3b8" if count == 0 else "#fbbf24")
        else:
            txt = self._tr("sum_inc_empty", dom=dom_suffix) if count == 0 else self._tr("sum_inc", count=count, list=preview + extra, dom=dom_suffix)
            self.apps_summary_label.configure(text=txt, text_color="#34d399" if (count == 0 and vpn_dom) else ("#f59e0b" if count == 0 else "#cbd5e1"))

    def _log(self, msg: str):
        if self._is_closing:
            return
        clean_msg = cfg.ANSI_ESCAPE_RE.sub("", msg).rstrip()
        if clean_msg:
            self._pending_logs.put(clean_msg)

    def _flush_pending_logs(self):
        if self._is_closing or not hasattr(self, "log_box"):
            return
        batch: list[str] = []
        for _ in range(200):
            try:
                batch.append(self._pending_logs.get_nowait())
            except queue.Empty:
                break
        if not batch:
            return
        try:
            self.log_box.configure(state="normal")
            self.log_box.insert("end", "\n".join(batch) + "\n")
            line_count = int(self.log_box.index("end-1c").split(".")[0])
            if line_count > 650:
                self.log_box.delete("1.0", f"{line_count - 500}.0")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        except Exception:
            pass

    def _clear_log(self):
        if not hasattr(self, "log_box"):
            return
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def _copy_log(self):
        if not hasattr(self, "log_box"):
            return
        text = self.log_box.get("1.0", "end").strip()
        if text:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update()
            self._log("[GUI] Log copied to clipboard.")

    def _add_app(self, proc_name: str):
        clean = proc_name.strip()
        if not clean:
            return
        if cfg.IS_WIN and "." not in clean:
            clean += ".exe"
        if clean not in self.selected_apps:
            self.selected_apps.append(clean)
            self._save_state()
            self._refresh_apps_list()

    def _add_manual_app(self):
        val = self.manual_entry.get().strip()
        if val:
            self._add_app(val)
            self.manual_entry.delete(0, "end")

    def _pick_exe_file(self):
        if cfg.IS_MAC:
            path = filedialog.askdirectory(title="Select .app application", initialdir="/Applications")
            if path:
                self._add_app(path)
        else:
            path = filedialog.askopenfilename(title="Select executable", filetypes=[("Executable", "*.exe"), ("All Files", "*.*")])
            if path:
                self._add_app(Path(path).name)

    def _open_process_picker(self):
        ProcessPickerModal(self, lang=self.lang, already_selected=set(self.selected_apps), on_confirm=self._set_apps_from_modal)

    def _set_apps_from_modal(self, chosen: list[str]):
        self.selected_apps = chosen
        self._save_state()
        self._refresh_apps_list()

    def _remove_app(self, proc_name: str):
        if proc_name in self.selected_apps:
            self.selected_apps.remove(proc_name)
            self._save_state()
            self._refresh_apps_list()

    def _refresh_apps_list(self):
        if not hasattr(self, "apps_scroll"):
            return
        self._update_apps_summary()
        self._sync_inspector_apps()
        self._update_route_inspector()
        for w in self.apps_scroll.winfo_children():
            w.destroy()
        if not self.selected_apps:
            ctk.CTkLabel(self.apps_scroll, text=self._tr("apps_empty"), text_color="#64748b").pack(pady=18)
            return
        is_exclude = self.routing_mode == "exclude"
        for app_name in self.selected_apps:
            row = ctk.CTkFrame(self.apps_scroll, fg_color="#1d2434", corner_radius=10, border_width=1, border_color="#283248")
            row.pack(fill="x", pady=3, padx=4)
            ctk.CTkLabel(row, text=f"  {self._display_app_label(app_name)}", font=ctk.CTkFont(family="Consolas", size=12), text_color="#e2e8f0").pack(side="left", pady=4)
            ctk.CTkButton(row, text="✕", width=26, height=24, corner_radius=12, fg_color="transparent", hover_color="#7f1d1d", text_color="#94a3b8", command=lambda name=app_name: self._remove_app(name)).pack(side="right", padx=(4, 6), pady=3)
            ctk.CTkLabel(
                row, text=self._tr("badge_direct") if is_exclude else self._tr("badge_vpn"),
                font=ctk.CTkFont(size=10, weight="bold"),
                fg_color="#451a03" if is_exclude else "#064e3b",
                text_color="#fbbf24" if is_exclude else "#34d399",
                corner_radius=8, width=56, height=20,
            ).pack(side="right", padx=4, pady=4)

    def _check_both_ips(self):
        self.ip_check_btn.configure(state="disabled")
        self._last_ip_state = ("ip_checking", {}, "#94a3b8")
        self.ip_result_label.configure(text=self._tr("ip_checking"), text_color="#94a3b8")

        def worker():
            direct_ip = "error"
            try:
                with urllib.request.urlopen("https://api.ipify.org", timeout=6) as resp:
                    direct_ip = resp.read().decode("utf-8").strip()
            except Exception:
                pass
            if self._is_vpn_active():
                try:
                    vpn_ip = fetch_ip_via_socks5()
                    state = ("ip_res_on", {"vpn": vpn_ip, "direct": direct_ip}, "#34d399")
                except Exception as exc:
                    state = ("ip_res_err", {"err": str(exc), "direct": direct_ip}, "#f87171")
            else:
                state = ("ip_res_off", {"direct": direct_ip}, "#cbd5e1")
            key, kwargs, color = state
            msg = self._tr(key, **kwargs)
            self._log(f"[CHECK] {msg}")

            def apply_ip_ui():
                if self._is_closing:
                    return
                self._last_ip_state = state
                self.ip_result_label.configure(text=msg, text_color=color)
                self.ip_check_btn.configure(state="normal")

            self._post_ui(apply_ip_ui)

        threading.Thread(target=worker, daemon=True).start()

    def toggle_vpn(self):
        self.stop_vpn() if self._is_vpn_active() else self.start_vpn()

    def _on_core_exited(self, proc: Optional[subprocess.Popen], session_id: int, code: int, recent_lines: list[str]) -> None:
        if self._is_closing or session_id != self._vpn_session_id:
            return
        if proc is not None and self.proc is not proc:
            return
        self.proc = None
        if cfg.IS_MAC:
            self.mac_sb_pid = None
        was_expected = session_id == self._stopping_session_id
        self._reset_ui_stopped()
        if not was_expected and code != 0:
            err_line = f"exit code {code}"
            for line in reversed(recent_lines):
                if any(k in line.lower() for k in ("fatal", "error", "bind:", "permission", "failed", "invalid")):
                    err_line = cfg.ANSI_ESCAPE_RE.sub("", line).strip()[:110]
                    break
            prefix = "Ошибка ядра" if self.lang == "ru" else "Core error"
            self.ip_result_label.configure(text=f"{prefix} ({code}): {err_line}", text_color="#f87171")

    def start_vpn(self):
        if self._is_closing or self._is_vpn_active():
            return
        if self._restart_after_id:
            try:
                self.after_cancel(self._restart_after_id)
            except Exception:
                pass
            self._restart_after_id = None
        if not self.wg_data:
            messagebox.showwarning(self._tr("err_no_conf_t"), self._tr("err_no_conf"))
            return
        has_vpn_domains = any(e["action"] == "vpn" for e in self.domain_rules)
        if self.routing_mode == "include" and not self.selected_apps and not has_vpn_domains:
            messagebox.showwarning(self._tr("err_no_targets_t"), self._tr("err_no_targets"))
            return
        singbox_bin = find_singbox_binary()
        if not singbox_bin:
            messagebox.showerror(self._tr("err_sb_t"), self._tr("err_sb"))
            return

        self.toggle_btn.configure(text=self._tr("btn_connecting"), state="disabled")
        self.status_badge.configure(text=self._tr("status_starting"), text_color="#fbbf24")
        self.update_idletasks()
        self._save_state()

        sb_config = build_singbox_config(
            self.wg_data, self.selected_apps,
            routing_mode=self.routing_mode,
            block_quic=self.block_quic_var.get(),
            domain_rules=self.domain_rules,
        )
        cfg.GENERATED_CONFIG.write_text(json.dumps(sb_config, indent=2), encoding="utf-8")

        self._vpn_session_id += 1
        session_id = self._vpn_session_id
        self._log(f"[GUI] Starting VPN [{self.profile_name}] (mode={self.routing_mode}, apps={len(self.selected_apps)}, domains={len(self.domain_rules)})...")

        if cfg.IS_MAC:
            try:
                cfg.MAC_CORE_LOG.write_text("", encoding="utf-8")
            except Exception:
                pass
            cmd = f"'{singbox_bin}' run -c '{cfg.GENERATED_CONFIG}' > '{cfg.MAC_CORE_LOG}' 2>&1 & echo $!"
            res = subprocess.run(["osascript", "-e", f'do shell script "{cmd}" with administrator privileges'], capture_output=True, text=True)
            if res.returncode != 0 or not res.stdout.strip().isdigit():
                self._reset_ui_stopped()
                self._log(f"[ERROR] macOS elevation failed: {res.stderr or res.stdout}")
                return
            mac_pid = int(res.stdout.strip())
            self.mac_sb_pid = mac_pid
            threading.Thread(target=self._tail_mac_log, args=(mac_pid, session_id), daemon=True).start()
        else:
            flags = subprocess.CREATE_NO_WINDOW if cfg.IS_WIN else 0
            try:
                proc = subprocess.Popen(
                    [singbox_bin, "run", "-c", str(cfg.GENERATED_CONFIG)],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                    encoding="utf-8", errors="replace", creationflags=flags,
                )
            except Exception as exc:
                self._reset_ui_stopped()
                messagebox.showerror("Launch Error", str(exc))
                self._log(f"[ERROR] sing-box failed: {exc}")
                return
            self.proc = proc
            threading.Thread(target=self._read_process_output, args=(proc, session_id), daemon=True).start()

        self.toggle_btn.configure(text=self._tr("btn_disconnect"), state="normal", fg_color="#dc2626", hover_color="#b91c1c", border_color="#ef4444")
        self.status_badge.configure(text=self._tr("status_on"), text_color="#34d399")
        self.status_pill.configure(fg_color="#064e3b", border_color="#059669")
        self._update_tray_state(active=True)

    def _tail_mac_log(self, pid: int, session_id: int):
        pos = 0
        recent: collections.deque[str] = collections.deque(maxlen=25)
        while not self._is_closing and self.mac_sb_pid == pid:
            try:
                os.kill(pid, 0)
            except PermissionError:
                pass
            except Exception:
                break
            try:
                if cfg.MAC_CORE_LOG.is_file():
                    with open(cfg.MAC_CORE_LOG, "r", encoding="utf-8", errors="replace") as f:
                        f.seek(pos)
                        chunk = f.read()
                        pos = f.tell()
                        for line in chunk.splitlines():
                            recent.append(line)
                            self._log(line)
            except Exception:
                pass
            time.sleep(0.35)
        self._log("[GUI] Core exited.")
        self._post_ui(lambda: self._on_core_exited(None, session_id, 0, list(recent)))

    def _read_process_output(self, proc: subprocess.Popen, session_id: int):
        recent: collections.deque[str] = collections.deque(maxlen=25)
        try:
            if proc.stdout:
                for line in proc.stdout:
                    recent.append(line)
                    self._log(line)
        except Exception:
            pass
        try:
            code = proc.wait()
        except Exception:
            code = -1
        self._log(f"[GUI] Core exited (code {code}).")
        self._post_ui(lambda: self._on_core_exited(proc, session_id, code, list(recent)))

    def _reset_ui_stopped(self):
        if self._is_closing:
            return
        try:
            if not self.winfo_exists():
                return
            self.toggle_btn.configure(text=self._tr("btn_connect"), state="normal", fg_color="#16a34a", hover_color="#15803d", border_color="#22c55e")
            self.status_badge.configure(text=self._tr("status_off"), text_color="#94a3b8")
            self.status_pill.configure(fg_color="#1e2433", border_color="#2a344a")
            self._update_tray_state(active=False)
        except Exception:
            pass

    def stop_vpn(self):
        if self._restart_after_id:
            try:
                self.after_cancel(self._restart_after_id)
            except Exception:
                pass
            self._restart_after_id = None
        self._stopping_session_id = self._vpn_session_id
        if cfg.IS_MAC:
            pid = self.mac_sb_pid
            if pid and self._is_vpn_active():
                self._log("[GUI] Stopping VPN...")
                subprocess.run(["osascript", "-e", f'do shell script "kill -TERM {pid}" with administrator privileges'], capture_output=True)
                for _ in range(15):
                    if not self._is_vpn_active():
                        break
                    time.sleep(0.2)
            self.mac_sb_pid = None
            self._reset_ui_stopped()
            return
        proc = self.proc
        self.proc = None
        if proc is not None and proc.poll() is None:
            self._log("[GUI] Stopping VPN...")
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=1.5)
                except Exception:
                    pass
        self._reset_ui_stopped()

    def _on_close(self):
        self._close_profile_drawer()
        self._hide_inspector_tooltip()
        if self.close_action == "tray" and self.tray_icon is not None:
            self.withdraw()
            if not self.tray_notified and cfg.IS_WIN:
                self.tray_notified = True
                try:
                    self.tray_icon.notify(self._tr("tray_notify"), "WG Split VPN")
                except Exception:
                    pass
        else:
            self._quit_application()

    def _quit_application(self):
        self._close_profile_drawer()
        if self._is_closing:
            return
        self._is_closing = True
        for timer_attr in ("_ui_pump_after_id", "_restart_after_id"):
            tid = getattr(self, timer_attr, None)
            if tid:
                try:
                    self.after_cancel(tid)
                except Exception:
                    pass
                setattr(self, timer_attr, None)
        self.stop_vpn()
        if self._ipc_server:
            try:
                self._ipc_server.close()
            except Exception:
                pass
            self._ipc_server = None
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
            self.tray_icon = None
        try:
            self.destroy()
        except Exception:
            pass
