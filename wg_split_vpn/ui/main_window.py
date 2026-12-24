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
    _run_mac_admin_shell,
    _sh_quote,
    apply_sharp_win32_icon,
    assign_pid_to_job,
    clear_core_pid,
    close_job_handle,
    create_app_logo,
    create_kill_on_close_job,
    elevate_silently_or_prompt,
    find_ico_file,
    find_singbox_binary,
    is_admin,
    is_autostart_enabled,
    register_windows_console_handler,
    save_core_pid,
    set_autostart,
    terminate_managed_singbox,
    unregister_windows_console_handler,
)
from .tab_apps import ProcessPickerModal, build_apps_tab
from .tab_domains import build_domains_tab
from .tab_home import build_home_tab
from .tab_log import build_log_tab
from .tab_settings import build_settings_tab


class WireGuardSplitApp(ctk.CTk):
    _NON_EDIT_KEYSYMS = frozenset(
        {
            "Shift_L",
            "Shift_R",
            "Control_L",
            "Control_R",
            "Alt_L",
            "Alt_R",
            "Meta_L",
            "Meta_R",
            "Super_L",
            "Super_R",
            "Caps_Lock",
            "Num_Lock",
            "Scroll_Lock",
            "Escape",
            "Tab",
            "Left",
            "Right",
            "Up",
            "Down",
            "Home",
            "End",
            "Prior",
            "Next",
            "Return",
            "KP_Enter",
            "Insert",
            "Pause",
            "Print",
        }
    )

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
        self._ctx_menu: Optional[tk.Menu] = None
        self._input_history: dict[
            str, tuple[list[tuple[str, int]], list[tuple[str, int]]]
        ] = {}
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
        self._is_starting: bool = False
        self._core_lock = threading.Lock()
        self._spawn_lock = threading.Lock()
        self._core_log_lock = threading.Lock()
        self._exit_cleanup_done: bool = False
        self._job_handle: Optional[int] = create_kill_on_close_job()
        if cfg.IS_WIN:
            register_windows_console_handler(self._on_console_ctrl)

        self._pump_ui_queue()
        self._bind_text_shortcuts()
        self._start_ipc_listener()
        self._load_state()
        self._migrate_legacy_profile()
        self._build_ui()
        self._install_input_bindings_recursive(self)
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

    def _equalize_segmented_button(
        self, seg: ctk.CTkSegmentedButton, uniform_group: str
    ) -> None:
        try:
            values = getattr(seg, "_value_list", None) or []
            buttons_dict = getattr(seg, "_buttons_dict", None) or {}
            count = len(values) if values else len(buttons_dict)
            for col in range(count):
                seg.grid_columnconfigure(col, weight=1, uniform=uniform_group)
            for btn in buttons_dict.values():
                btn.configure(width=1)
        except Exception:
            pass

    def _flush_system_dns(self) -> None:
        try:
            if cfg.IS_WIN:
                subprocess.run(
                    ["ipconfig", "/flushdns"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            elif cfg.IS_MAC:
                subprocess.run(
                    ["dscacheutil", "-flushcache"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3,
                )
        except Exception:
            pass

    def _schedule_live_reload(self, delay_ms: int = 500) -> None:
        if self._is_closing or not self._is_vpn_active():
            return
        if self._restart_after_id:
            try:
                self.after_cancel(self._restart_after_id)
            except Exception:
                pass
            self._restart_after_id = None

        def _do_reload():
            self._restart_after_id = None
            if self._is_closing or not self._is_vpn_active():
                return
            has_vpn_domains = any(e["action"] == "vpn" for e in self.domain_rules)
            if (
                self.routing_mode == "include"
                and not self.selected_apps
                and not has_vpn_domains
            ):
                self._log("[GUI] No apps or VPN domains left — stopping VPN.")
                self.stop_vpn()
                return
            self._log("[GUI] Rules updated — reloading sing-box...")
            self.stop_vpn()
            self._schedule_vpn_restart(150)

        self._restart_after_id = self.after(delay_ms, _do_reload)

    def _terminate_popen_safely(self, proc: Optional[subprocess.Popen], timeout: float = 3.0) -> None:
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=max(0.2, timeout))
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=1.5)
                    except Exception:
                        pass
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            clear_core_pid(expected_pid=proc.pid)
        except Exception:
            pass

    def _stop_mac_pid_safely(self, mac_pid: Optional[int]) -> None:
        if not mac_pid:
            return
        if self._is_pid_alive(mac_pid):
            _run_mac_admin_shell(f"kill -TERM {int(mac_pid)}")
            for _ in range(15):
                if not self._is_pid_alive(mac_pid):
                    break
                time.sleep(0.2)
        if self._is_pid_alive(mac_pid):
            _run_mac_admin_shell(f"kill -KILL {int(mac_pid)}")
            for _ in range(5):
                if not self._is_pid_alive(mac_pid):
                    break
                time.sleep(0.2)
        clear_core_pid(expected_pid=mac_pid)

    def _cleanup_core_sync(self, for_exit: bool = True, timeout: float = 2.5) -> None:
        with self._core_lock:
            self._stopping_session_id = self._vpn_session_id
            self._is_starting = False
        # Ждём завершения уже начавшегося Popen, чтобы дочерний процесс не остался сиротой.
        acquired_spawn = self._spawn_lock.acquire(timeout=2.0)
        try:
            with self._core_lock:
                proc = self.proc
                self.proc = None
                mac_pid = self.mac_sb_pid
                self.mac_sb_pid = None
                job_to_close = self._job_handle if for_exit else None
                if for_exit:
                    self._job_handle = None
                    self._exit_cleanup_done = True
        finally:
            if acquired_spawn:
                self._spawn_lock.release()
        if cfg.IS_MAC:
            try:
                self._stop_mac_pid_safely(mac_pid)
            except Exception:
                pass
        else:
            self._terminate_popen_safely(proc, timeout=timeout)
            try:
                terminate_managed_singbox(timeout=min(timeout, 2.0))
            except Exception:
                pass
        if job_to_close:
            close_job_handle(job_to_close)
        if for_exit and self._ipc_server:
            try:
                self._ipc_server.close()
            except Exception:
                pass
            self._ipc_server = None

    def _on_console_ctrl(self, ctrl_type: int) -> bool:
        if ctrl_type in (0, 1, 2, 5, 6):
            self._is_closing = True
            self._cleanup_core_sync(for_exit=True, timeout=1.5)
        return False

    def _atexit_cleanup(self) -> None:
        self._is_closing = True
        if cfg.IS_WIN:
            unregister_windows_console_handler()
        with self._core_lock:
            already_done = self._exit_cleanup_done
            has_live_ref = self.proc is not None or self.mac_sb_pid is not None or self._job_handle is not None
        if not already_done or has_live_ref:
            self._cleanup_core_sync(for_exit=True, timeout=2.0)
        if self._ipc_server:
            try:
                self._ipc_server.close()
            except Exception:
                pass
            self._ipc_server = None

    def _bind_text_shortcuts(self) -> None:
        if cfg.IS_MAC:
            try:
                self.createcommand("tk::mac::ReopenApplication", self._restore_window)
            except Exception:
                pass
        try:
            self.bind_class("WGSplitInput", "<KeyPress>", self._on_input_keypress)
            if cfg.IS_MAC:
                self.bind_class(
                    "WGSplitInput", "<Button-2>", self._show_input_context_menu
                )
                self.bind_class(
                    "WGSplitInput",
                    "<Control-Button-1>",
                    self._show_input_context_menu,
                )
                self.bind_class(
                    "WGSplitInput",
                    "<Command-a>",
                    lambda e: self._run_input_action(e.widget, "select_all"),
                )
                self.bind_class(
                    "WGSplitInput",
                    "<Command-c>",
                    lambda e: self._run_input_action(e.widget, "copy"),
                )
                self.bind_class(
                    "WGSplitInput",
                    "<Command-v>",
                    lambda e: self._run_input_action(e.widget, "paste"),
                )
                self.bind_class(
                    "WGSplitInput",
                    "<Command-x>",
                    lambda e: self._run_input_action(e.widget, "cut"),
                )
                self.bind_class(
                    "WGSplitInput",
                    "<Command-z>",
                    lambda e: self._run_input_action(e.widget, "undo"),
                )
                self.bind_class(
                    "WGSplitInput",
                    "<Command-Z>",
                    lambda e: self._run_input_action(e.widget, "redo"),
                )
            else:
                self.bind_class(
                    "WGSplitInput", "<Button-3>", self._show_input_context_menu
                )
            self.bind_all("<Map>", self._on_widget_map, add="+")
        except Exception:
            pass

    def _attach_input_tag(self, widget: tk.Misc) -> None:
        try:
            cls = widget.winfo_class()
            if cls not in ("Entry", "Text"):
                return
            tags = list(widget.bindtags())
            if "WGSplitInput" in tags:
                return
            # Сбрасываем историю только для нового виджета (например, переоткрытого модального окна).
            self._input_history.pop(str(widget), None)
            if cls in tags:
                tags.insert(tags.index(cls), "WGSplitInput")
            else:
                tags.insert(0, "WGSplitInput")
            widget.bindtags(tuple(tags))
        except Exception:
            pass

    def _install_input_bindings_recursive(self, root_widget: tk.Misc) -> None:
        try:
            self._attach_input_tag(root_widget)
            for child in root_widget.winfo_children():
                self._install_input_bindings_recursive(child)
        except Exception:
            pass

    def _on_widget_map(self, event) -> None:
        widget = getattr(event, "widget", None)
        if widget is not None:
            self._attach_input_tag(widget)

    def _is_widget_editable(self, widget: tk.Misc) -> bool:
        try:
            return str(widget.cget("state")) not in ("disabled", "readonly")
        except Exception:
            return False

    def _get_real_entry_value(self, widget: tk.Entry) -> str:
        parent = getattr(widget, "master", None)
        if isinstance(parent, ctk.CTkEntry):
            try:
                return parent.get()
            except Exception:
                pass
        return widget.get()

    def _ensure_entry_history(
        self, widget: tk.Entry
    ) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
        key = str(widget)
        pair = self._input_history.get(key)
        if pair is None:
            pair = ([], [])
            self._input_history[key] = pair
        return pair

    def _record_entry_undo(self, widget: tk.Entry, clear_redo: bool = True) -> None:
        if widget.winfo_class() != "Entry" or not self._is_widget_editable(widget):
            return
        undo_stack, redo_stack = self._ensure_entry_history(widget)
        val = self._get_real_entry_value(widget)
        try:
            pos = int(widget.index("insert")) if val == widget.get() else len(val)
        except Exception:
            pos = len(val)
        snap = (val, pos)
        if not undo_stack or undo_stack[-1] != snap:
            undo_stack.append(snap)
            if len(undo_stack) > 50:
                del undo_stack[:-50]
        if clear_redo:
            redo_stack.clear()

    def _restore_entry_snapshot(
        self, widget: tk.Entry, text: str, cursor_pos: int
    ) -> None:
        widget.focus_set()
        widget.update_idletasks()
        widget.delete(0, "end")
        if text:
            widget.insert(0, text)
        widget.icursor(max(0, min(cursor_pos, len(text))))
        widget.selection_clear()

    def _is_entry_edit_key(self, event) -> bool:
        keysym = getattr(event, "keysym", "")
        ch = getattr(event, "char", "")
        if keysym in ("BackSpace", "Delete"):
            return True
        if not ch or ord(ch[0]) < 32 or ord(ch[0]) == 127:
            return False
        if keysym in self._NON_EDIT_KEYSYMS:
            return False
        if keysym.startswith("F") and keysym[1:].isdigit():
            return False
        return True

    def _on_input_keypress(self, event):
        widget = getattr(event, "widget", None)
        if widget is None:
            return None
        cls = widget.winfo_class()
        if cls not in ("Entry", "Text"):
            return None

        if not cfg.IS_MAC:
            state = int(getattr(event, "state", 0) or 0)
            has_ctrl = bool(state & 0x0004)
            has_shift = bool(state & 0x0001)
            has_alt = bool(state & 0x20000)
            if has_ctrl and not has_alt:
                kc = int(getattr(event, "keycode", -1))
                if kc == 65:
                    return self._run_input_action(widget, "select_all")
                if kc == 67:
                    return self._run_input_action(widget, "copy")
                if kc == 86:
                    return self._run_input_action(widget, "paste")
                if kc == 88:
                    return self._run_input_action(widget, "cut")
                if kc == 90:
                    return self._run_input_action(
                        widget, "redo" if has_shift else "undo"
                    )
                if kc == 89:
                    return self._run_input_action(widget, "redo")
                return None

            if cls == "Entry" and not has_alt and not has_ctrl:
                if self._is_entry_edit_key(event):
                    keysym = getattr(event, "keysym", "")
                    if keysym not in ("BackSpace", "Delete") or self._get_real_entry_value(widget):
                        self._record_entry_undo(widget)
            return None

        if cls == "Entry" and self._is_entry_edit_key(event):
            keysym = getattr(event, "keysym", "")
            if keysym not in ("BackSpace", "Delete") or self._get_real_entry_value(widget):
                self._record_entry_undo(widget)
        return None

    def _run_input_action(self, widget: tk.Misc, action: str) -> str:
        try:
            cls = widget.winfo_class()
            if cls not in ("Entry", "Text"):
                return "break"
            editable = self._is_widget_editable(widget)
            parent = getattr(widget, "master", None)
            is_ctk_entry = cls == "Entry" and isinstance(parent, ctk.CTkEntry)

            if action == "select_all":
                if cls == "Entry":
                    if is_ctk_entry and widget.get() != self._get_real_entry_value(widget):
                        return "break"
                    widget.selection_range(0, "end")
                    widget.icursor("end")
                else:
                    widget.tag_add("sel", "1.0", "end-1c")
                    widget.mark_set("insert", "end-1c")
                return "break"

            if action == "copy":
                selected = ""
                if cls == "Entry":
                    if is_ctk_entry and widget.get() != self._get_real_entry_value(widget):
                        return "break"
                    if widget.selection_present():
                        s_idx = int(widget.index("sel.first"))
                        e_idx = int(widget.index("sel.last"))
                        selected = widget.get()[s_idx:e_idx]
                else:
                    try:
                        selected = widget.get("sel.first", "sel.last")
                    except tk.TclError:
                        selected = ""
                if selected:
                    self.clipboard_clear()
                    self.clipboard_append(selected)
                    self.update_idletasks()
                return "break"

            if not editable:
                return "break"

            if action == "cut":
                selected = ""
                if cls == "Entry":
                    if is_ctk_entry and widget.get() != self._get_real_entry_value(widget):
                        return "break"
                    if widget.selection_present():
                        self._record_entry_undo(widget)
                        s_idx = int(widget.index("sel.first"))
                        e_idx = int(widget.index("sel.last"))
                        selected = widget.get()[s_idx:e_idx]
                        self.clipboard_clear()
                        self.clipboard_append(selected)
                        self.update_idletasks()
                        widget.delete(s_idx, e_idx)
                else:
                    try:
                        selected = widget.get("sel.first", "sel.last")
                    except tk.TclError:
                        selected = ""
                    if selected:
                        self.clipboard_clear()
                        self.clipboard_append(selected)
                        self.update_idletasks()
                        widget.delete("sel.first", "sel.last")
                return "break"

            if action == "paste":
                try:
                    clip_text = self.clipboard_get()
                except tk.TclError:
                    return "break"
                if not clip_text:
                    return "break"
                if cls == "Entry":
                    clip_text = (
                        clip_text.replace("\r\n", " ")
                        .replace("\r", " ")
                        .replace("\n", " ")
                    )
                    if is_ctk_entry and widget.get() != self._get_real_entry_value(widget):
                        widget.focus_set()
                        widget.update_idletasks()
                        if widget.get() != self._get_real_entry_value(widget):
                            widget.delete(0, "end")
                    self._record_entry_undo(widget)
                    if widget.selection_present():
                        widget.delete("sel.first", "sel.last")
                    widget.insert("insert", clip_text)
                else:
                    try:
                        widget.delete("sel.first", "sel.last")
                    except tk.TclError:
                        pass
                    widget.insert("insert", clip_text)
                return "break"

            if action == "undo":
                if cls == "Entry":
                    undo_stack, redo_stack = self._ensure_entry_history(widget)
                    if undo_stack:
                        cur_val = self._get_real_entry_value(widget)
                        try:
                            cur_pos = (
                                int(widget.index("insert"))
                                if cur_val == widget.get()
                                else len(cur_val)
                            )
                        except Exception:
                            cur_pos = len(cur_val)
                        redo_stack.append((cur_val, cur_pos))
                        if len(redo_stack) > 50:
                            del redo_stack[:-50]
                        prev_text, prev_pos = undo_stack.pop()
                        self._restore_entry_snapshot(widget, prev_text, prev_pos)
                else:
                    try:
                        widget.edit_undo()
                    except tk.TclError:
                        pass
                return "break"

            if action == "redo":
                if cls == "Entry":
                    undo_stack, redo_stack = self._ensure_entry_history(widget)
                    if redo_stack:
                        cur_val = self._get_real_entry_value(widget)
                        try:
                            cur_pos = (
                                int(widget.index("insert"))
                                if cur_val == widget.get()
                                else len(cur_val)
                            )
                        except Exception:
                            cur_pos = len(cur_val)
                        undo_stack.append((cur_val, cur_pos))
                        if len(undo_stack) > 50:
                            del undo_stack[:-50]
                        next_text, next_pos = redo_stack.pop()
                        self._restore_entry_snapshot(widget, next_text, next_pos)
                else:
                    try:
                        widget.edit_redo()
                    except tk.TclError:
                        pass
                return "break"
        except Exception:
            pass
        return "break"

    def _show_input_context_menu(self, event) -> str:
        widget = getattr(event, "widget", None)
        if widget is None or widget.winfo_class() not in ("Entry", "Text"):
            return "break"
        try:
            widget.focus_set()
            widget.update_idletasks()
        except Exception:
            pass

        cls = widget.winfo_class()
        editable = self._is_widget_editable(widget)
        parent = getattr(widget, "master", None)
        is_ctk_entry = cls == "Entry" and isinstance(parent, ctk.CTkEntry)

        if cls == "Entry":
            real_val = self._get_real_entry_value(widget)
            is_ph = is_ctk_entry and widget.get() != real_val
            has_sel = (not is_ph) and bool(widget.selection_present())
            has_text = bool(real_val)
            undo_stack, redo_stack = self._ensure_entry_history(widget)
            can_undo = bool(undo_stack)
            can_redo = bool(redo_stack)
        else:
            has_sel = bool(widget.tag_ranges("sel"))
            has_text = bool(widget.get("1.0", "end-1c"))
            can_undo = editable
            can_redo = editable

        try:
            has_clip = bool(self.clipboard_get())
        except tk.TclError:
            has_clip = False

        if self._ctx_menu is not None:
            try:
                self._ctx_menu.destroy()
            except Exception:
                pass
            self._ctx_menu = None

        menu = tk.Menu(
            self,
            tearoff=0,
            bg=cfg.BG_CARD,
            fg="#e2e8f0",
            activebackground=cfg.ACCENT_BG,
            activeforeground="#ffffff",
            disabledforeground="#475569",
            borderwidth=1,
            relief="solid",
        )
        if editable:
            menu.add_command(
                label=self._tr("ctx_undo"),
                state="normal" if can_undo else "disabled",
                command=lambda: self._run_input_action(widget, "undo"),
            )
            menu.add_command(
                label=self._tr("ctx_redo"),
                state="normal" if can_redo else "disabled",
                command=lambda: self._run_input_action(widget, "redo"),
            )
            menu.add_separator()
            menu.add_command(
                label=self._tr("ctx_cut"),
                state="normal" if has_sel else "disabled",
                command=lambda: self._run_input_action(widget, "cut"),
            )
        menu.add_command(
            label=self._tr("ctx_copy"),
            state="normal" if has_sel else "disabled",
            command=lambda: self._run_input_action(widget, "copy"),
        )
        if editable:
            menu.add_command(
                label=self._tr("ctx_paste"),
                state="normal" if has_clip else "disabled",
                command=lambda: self._run_input_action(widget, "paste"),
            )
        menu.add_separator()
        menu.add_command(
            label=self._tr("ctx_select_all"),
            state="normal" if has_text else "disabled",
            command=lambda: self._run_input_action(widget, "select_all"),
        )

        self._ctx_menu = menu
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass
        return "break"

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

    def _is_pid_alive(self, pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except PermissionError:
            return True
        except ProcessLookupError:
            return False
        except Exception:
            return False

    def _is_vpn_active(self) -> bool:
        if cfg.IS_MAC:
            with self._core_lock:
                pid = self.mac_sb_pid
            if not pid:
                return False
            if self._is_pid_alive(pid):
                return True
            with self._core_lock:
                if self.mac_sb_pid == pid:
                    self.mac_sb_pid = None
            return False
        with self._core_lock:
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
        if self._ui_pump_after_id is None:
            self._is_closing = True
            self._cleanup_core_sync(for_exit=True, timeout=2.0)
            if self.tray_icon:
                try:
                    self.tray_icon.stop()
                except Exception:
                    pass
                self.tray_icon = None
            os._exit(0)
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
                if isinstance(apps, list):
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
                self.admin_banner,
                text="",
                height=20,
                font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
                text_color="#fecaca",
            )
            self.admin_lbl.pack(side="left", padx=12, pady=6)
            self.admin_btn = ctk.CTkButton(
                self.admin_banner,
                text="",
                width=110,
                height=26,
                corner_radius=13,
                font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
                fg_color="#dc2626",
                hover_color="#b91c1c",
                text_color="#ffffff",
                command=elevate_silently_or_prompt,
            )
            self.admin_btn.pack(side="right", padx=12, pady=5)

        topbar = tk.Frame(self, bg=cfg.BG_ROOT)
        topbar.pack(fill="x", padx=16, pady=(12, 8))

        nav_box = tk.Frame(topbar, bg=cfg.BG_ROOT)
        nav_box.pack(fill="x", expand=True)
        for col in range(5):
            nav_box.grid_columnconfigure(col, weight=1, uniform="top_nav")

        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        for idx, tab_id in enumerate(("home", "apps", "domains", "settings", "log")):
            btn = ctk.CTkButton(
                nav_box,
                text="",
                width=1,
                height=30,
                corner_radius=15,
                font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12, weight="bold"),
                fg_color=cfg.BTN_BG,
                hover_color=cfg.BTN_HOVER,
                border_width=1,
                border_color=cfg.BTN_BORDER,
                text_color="#94a3b8",
                command=lambda t=tab_id: self._switch_tab(t),
            )
            btn.grid(
                row=0,
                column=idx,
                padx=(0 if idx == 0 else 3, 0 if idx == 4 else 3),
                sticky="ew",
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

    def _on_language_selected(self, selected_label: str):
        self._close_profile_drawer()
        new_lang = "ru" if selected_label == "Русский" else "en"
        if new_lang != self.lang:
            self.lang = new_lang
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

        if self._is_starting:
            self.status_badge.configure(text=self._tr("status_starting"), text_color="#fbbf24")
            self.status_pill.configure(fg_color="#451a03", border_color="#d97706")
            self.toggle_btn.configure(
                text=self._tr("btn_connecting"),
                state="disabled",
                fg_color=cfg.CONNECT_FG_BUSY,
                hover_color=cfg.CONNECT_FG_BUSY,
                text_color=cfg.CONNECT_TEXT,
                text_color_disabled=cfg.CONNECT_TEXT_DISABLED,
                border_color=cfg.CONNECT_BORDER,
            )
        elif self._is_vpn_active():
            self.status_badge.configure(text=self._tr("status_on"), text_color="#34d399")
            self.status_pill.configure(fg_color="#064e3b", border_color="#059669")
            self.toggle_btn.configure(
                text=self._tr("btn_disconnect"),
                state="normal",
                text_color=cfg.CONNECT_TEXT,
                text_color_disabled=cfg.CONNECT_TEXT_DISABLED,
            )
        else:
            self.status_badge.configure(text=self._tr("status_off"), text_color="#94a3b8")
            self.status_pill.configure(fg_color="#1e2433", border_color="#2a344a")
            self.toggle_btn.configure(
                text=self._tr("btn_connect"),
                state="normal",
                text_color=cfg.CONNECT_TEXT,
                text_color_disabled=cfg.CONNECT_TEXT_DISABLED,
            )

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
        self._equalize_segmented_button(self.mode_selector, "home_mode")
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
        self._equalize_segmented_button(self.apps_direction_selector, "apps_dir")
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
        self._equalize_segmented_button(self.domain_target_selector, "dom_target")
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
        if hasattr(self, "lang_lbl"):
            self.lang_lbl.configure(text=self._tr("lang_lbl"))
        if hasattr(self, "lang_selector"):
            self.lang_selector.set("Русский" if self.lang == "ru" else "English")
            self._equalize_segmented_button(self.lang_selector, "lang_sel")
        self.chk_autostart.configure(text=self._tr("chk_autostart"))
        self.chk_autoconnect.configure(text=self._tr("chk_autoconnect"))
        self.close_lbl.configure(text=self._tr("close_lbl"))

        self.close_selector.configure(
            values=[self._tr("close_tray"), self._tr("close_exit")]
        )
        self._equalize_segmented_button(self.close_selector, "close_mode")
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
        self._schedule_live_reload()

    def _on_apps_tab_direction_change(self, selected_label: str):
        self.routing_mode = "exclude" if selected_label == self._tr("mode_exclude") else "include"
        self.mode_selector.set(selected_label)
        self._save_state()
        self._refresh_apps_list()
        self._schedule_live_reload()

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
            self._schedule_live_reload()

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
                self._schedule_live_reload()
                return

    def _remove_domain(self, domain: str):
        before = len(self.domain_rules)
        self.domain_rules = [e for e in self.domain_rules if e["domain"] != domain]
        if len(self.domain_rules) != before:
            self._save_state()
            self._refresh_domains_list()
            self._update_apps_summary()
            self._schedule_live_reload()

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
        self._schedule_live_reload()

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
        self._equalize_segmented_button(self.domain_filter_selector, "dom_filter")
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
            ctk.CTkLabel(self.domains_scroll, text=self._tr("dom_empty"), font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12), text_color="#64748b").pack(pady=18)
            self._update_route_inspector()
            return
        shown = [
            e for e in self.domain_rules if self.domain_filter == "all" or e["action"] == self.domain_filter
        ]
        if not shown:
            ctk.CTkLabel(self.domains_scroll, text=self._tr("dom_empty_filter"), font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12), text_color="#64748b").pack(pady=18)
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
                row, text="✕", width=26, height=24, corner_radius=12,
                font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=11, weight="bold"),
                fg_color="transparent", hover_color="#7f1d1d", text_color="#94a3b8",
                command=lambda d=dom: self._remove_domain(d),
            ).pack(side="right", padx=(4, 6), pady=3)
            ctk.CTkButton(
                row, text=self._tr("badge_direct") if is_direct else self._tr("badge_vpn"),
                font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=10, weight="bold"),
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
            if count == 0 and vpn_dom:
                txt = self._tr("sum_inc_dom_only", dom=dom_suffix)
                color = "#34d399"
            elif count == 0:
                txt = self._tr("sum_inc_empty", dom=dom_suffix)
                color = "#f59e0b"
            else:
                txt = self._tr("sum_inc", count=count, list=preview + extra, dom=dom_suffix)
                color = "#cbd5e1"
            self.apps_summary_label.configure(text=txt, text_color=color)

    def _log(self, msg: str):
        if self._is_closing:
            return
        clean_msg = cfg.ANSI_ESCAPE_RE.sub("", msg).rstrip()
        if clean_msg:
            self._pending_logs.put(clean_msg)

    def _write_core_log_header(
        self,
        session_id: int,
        profile_name: str,
        routing_mode: str,
        apps_count: int,
        domains_count: int,
    ) -> None:
        if cfg.IS_MAC:
            return
        header = (
            f"=== WG Split VPN v{cfg.APP_VERSION} Core Session #{session_id} ===\n"
            f"Started: {time.strftime('%Y-%m-%d %H:%M:%S %z')}\n"
            f"Profile: {profile_name}\n"
            f"Mode: {routing_mode} | Apps: {apps_count} | Domains: {domains_count}\n"
            f"Config: {cfg.GENERATED_CONFIG}\n"
            "==========================================\n"
        )
        try:
            with self._core_log_lock:
                cfg.CORE_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
                cfg.CORE_LOG_FILE.write_text(header, encoding="utf-8")
        except Exception:
            pass

    def _append_core_log_text(self, session_id: int, text: str) -> None:
        if cfg.IS_MAC:
            return
        clean = cfg.ANSI_ESCAPE_RE.sub("", text).rstrip()
        if not clean:
            return
        try:
            with self._core_log_lock:
                if session_id != self._vpn_session_id:
                    return
                with open(cfg.CORE_LOG_FILE, "a", encoding="utf-8", errors="replace") as fp:
                    fp.write(clean + "\n")
        except Exception:
            pass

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
            self._schedule_live_reload()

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
        self._schedule_live_reload()

    def _remove_app(self, proc_name: str):
        if proc_name in self.selected_apps:
            self.selected_apps.remove(proc_name)
            self._save_state()
            self._refresh_apps_list()
            self._schedule_live_reload()

    def _refresh_apps_list(self):
        if not hasattr(self, "apps_scroll"):
            return
        self._update_apps_summary()
        self._sync_inspector_apps()
        self._update_route_inspector()
        for w in self.apps_scroll.winfo_children():
            w.destroy()
        if not self.selected_apps:
            ctk.CTkLabel(self.apps_scroll, text=self._tr("apps_empty"), font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=12), text_color="#64748b").pack(pady=18)
            return
        is_exclude = self.routing_mode == "exclude"
        for app_name in self.selected_apps:
            row = ctk.CTkFrame(self.apps_scroll, fg_color="#1d2434", corner_radius=10, border_width=1, border_color="#283248")
            row.pack(fill="x", pady=3, padx=4)
            ctk.CTkLabel(row, text=f"  {self._display_app_label(app_name)}", font=ctk.CTkFont(family="Consolas", size=12), text_color="#e2e8f0").pack(side="left", pady=4)
            ctk.CTkButton(row, text="✕", width=26, height=24, corner_radius=12, font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=11, weight="bold"), fg_color="transparent", hover_color="#7f1d1d", text_color="#94a3b8", command=lambda name=app_name: self._remove_app(name)).pack(side="right", padx=(4, 6), pady=3)
            ctk.CTkLabel(
                row, text=self._tr("badge_direct") if is_exclude else self._tr("badge_vpn"),
                font=ctk.CTkFont(family=cfg.UI_FONT_FAMILY, size=10, weight="bold"),
                fg_color="#451a03" if is_exclude else "#064e3b",
                text_color="#fbbf24" if is_exclude else "#34d399",
                corner_radius=8, width=64, height=22,
            ).pack(side="right", padx=4, pady=3)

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

    def _extract_error_line(self, lines: list[str], code: int) -> str:
        for line in reversed(lines):
            if any(
                k in line.lower()
                for k in ("fatal", "error", "bind:", "permission", "failed", "invalid")
            ):
                return cfg.ANSI_ESCAPE_RE.sub("", line).strip()[:110]
        for line in reversed(lines):
            clean = cfg.ANSI_ESCAPE_RE.sub("", line).strip()
            if clean:
                return clean[:110]
        return f"exit code {code}"

    def _is_session_cancelled(self, session_id: int) -> bool:
        return (
            self._is_closing
            or session_id != self._vpn_session_id
            or session_id == self._stopping_session_id
        )

    def _finish_cancelled_start(self, session_id: int) -> None:
        if self._is_closing:
            return
        with self._core_lock:
            if session_id != self._vpn_session_id:
                return
            self._is_starting = False
        self._reset_ui_stopped()

    def _on_start_failed(self, session_id: int, err_detail: str) -> None:
        if self._is_closing:
            return
        with self._core_lock:
            if session_id != self._vpn_session_id:
                return
            self._is_starting = False
        self._reset_ui_stopped()
        prefix = "Ошибка ядра" if self.lang == "ru" else "Core error"
        self.ip_result_label.configure(
            text=f"{prefix}: {err_detail[:120]}", text_color="#f87171"
        )

    def _mark_ui_connected(self, session_id: int) -> None:
        if self._is_session_cancelled(session_id) or not self._is_vpn_active():
            return
        with self._core_lock:
            if self._is_session_cancelled(session_id):
                return
            self._is_starting = False
        self.toggle_btn.configure(
            text=self._tr("btn_disconnect"),
            state="normal",
            fg_color="#dc2626",
            hover_color="#b91c1c",
            text_color=cfg.CONNECT_TEXT,
            text_color_disabled=cfg.CONNECT_TEXT_DISABLED,
            border_color="#ef4444",
        )
        self.status_badge.configure(text=self._tr("status_on"), text_color="#34d399")
        self.status_pill.configure(fg_color="#064e3b", border_color="#059669")
        self._update_tray_state(active=True)

    def toggle_vpn(self):
        with self._core_lock:
            starting = self._is_starting
        if starting:
            self.stop_vpn()
            return
        self.stop_vpn() if self._is_vpn_active() else self.start_vpn()

    def _on_core_exited(
        self,
        proc: Optional[subprocess.Popen],
        session_id: int,
        code: int,
        recent_lines: list[str],
    ) -> None:
        if self._is_closing:
            return
        with self._core_lock:
            if session_id != self._vpn_session_id:
                return
            if proc is not None and self.proc is not None and self.proc is not proc:
                return
            if proc is not None and self.proc is proc:
                self.proc = None
            if cfg.IS_MAC:
                self.mac_sb_pid = None
            was_starting = self._is_starting
            self._is_starting = False
            was_expected = session_id == self._stopping_session_id
        if proc is not None:
            clear_core_pid(expected_pid=proc.pid)
        elif cfg.IS_MAC:
            clear_core_pid()
        self._reset_ui_stopped()
        if not was_expected and (code != 0 or was_starting):
            err_line = self._extract_error_line(recent_lines, code)
            prefix = "Ошибка ядра" if self.lang == "ru" else "Core error"
            self.ip_result_label.configure(
                text=f"{prefix} ({code}): {err_line}", text_color="#f87171"
            )

    def start_vpn(self):
        if self._is_closing or self._is_vpn_active():
            return
        with self._core_lock:
            if self._is_starting:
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

        self._save_state()
        sb_config = build_singbox_config(
            self.wg_data,
            self.selected_apps,
            routing_mode=self.routing_mode,
            block_quic=self.block_quic_var.get(),
            domain_rules=self.domain_rules,
        )
        try:
            cfg.GENERATED_CONFIG.write_text(json.dumps(sb_config, indent=2), encoding="utf-8")
        except Exception as exc:
            messagebox.showerror("Config Error", str(exc))
            self._log(f"[ERROR] Failed to write runtime config: {exc}")
            return

        with self._core_lock:
            self._vpn_session_id += 1
            session_id = self._vpn_session_id
            self._is_starting = True

        profile_name = self.profile_name
        routing_mode = self.routing_mode
        apps_count = len(self.selected_apps)
        domains_count = len(self.domain_rules)
        config_path_str = str(cfg.GENERATED_CONFIG)

        self._write_core_log_header(
            session_id, profile_name, routing_mode, apps_count, domains_count
        )
        start_msg = (
            f"[GUI] Starting VPN [{profile_name}] "
            f"(mode={routing_mode}, apps={apps_count}, domains={domains_count})..."
        )
        self._log(start_msg)
        self._append_core_log_text(session_id, start_msg)

        self.toggle_btn.configure(
            text=self._tr("btn_connecting"),
            state="disabled",
            fg_color=cfg.CONNECT_FG_BUSY,
            hover_color=cfg.CONNECT_FG_BUSY,
            text_color=cfg.CONNECT_TEXT,
            text_color_disabled=cfg.CONNECT_TEXT_DISABLED,
            border_color=cfg.CONNECT_BORDER,
        )
        self.status_badge.configure(text=self._tr("status_starting"), text_color="#fbbf24")
        self.status_pill.configure(fg_color="#451a03", border_color="#d97706")
        self.update_idletasks()

        threading.Thread(
            target=self._start_core_worker,
            args=(singbox_bin, config_path_str, session_id),
            daemon=True,
            name=f"CoreStart-{session_id}",
        ).start()

    def _start_core_worker(self, singbox_bin: str, config_path_str: str, session_id: int) -> None:
        check_flags = subprocess.CREATE_NO_WINDOW if cfg.IS_WIN else 0
        try:
            chk = subprocess.run(
                [singbox_bin, "check", "-c", config_path_str],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                creationflags=check_flags,
            )
        except subprocess.TimeoutExpired:
            err_msg = "sing-box check timed out (10s)"
            self._log(f"[ERROR] {err_msg}")
            self._append_core_log_text(session_id, f"[ERROR] {err_msg}")
            self._post_ui(lambda m=err_msg: self._on_start_failed(session_id, m))
            return
        except Exception as exc:
            err_msg = f"sing-box check failed: {exc}"
            self._log(f"[ERROR] {err_msg}")
            self._append_core_log_text(session_id, f"[ERROR] {err_msg}")
            self._post_ui(lambda m=err_msg: self._on_start_failed(session_id, m))
            return

        if self._is_session_cancelled(session_id):
            self._post_ui(lambda: self._finish_cancelled_start(session_id))
            return

        if chk.returncode != 0:
            raw_out = "\n".join(
                p for p in (chk.stdout, chk.stderr) if p and p.strip()
            ).strip()
            if not raw_out:
                raw_out = f"exit code {chk.returncode}"
            self._log(f"[ERROR] Config validation failed (code {chk.returncode}):")
            self._append_core_log_text(
                session_id, f"[ERROR] sing-box check failed (code {chk.returncode}):"
            )
            for line in raw_out.splitlines():
                self._log(line)
                self._append_core_log_text(session_id, line)
            summary = self._extract_error_line(raw_out.splitlines(), chk.returncode)
            self._post_ui(lambda s=summary: self._on_start_failed(session_id, s))
            return

        check_ok_msg = "[GUI] Config check passed."
        self._log(check_ok_msg)
        self._append_core_log_text(session_id, check_ok_msg)

        if cfg.IS_MAC:
            try:
                cfg.MAC_CORE_LOG.write_text("", encoding="utf-8")
            except Exception:
                pass
            if self._is_session_cancelled(session_id):
                self._post_ui(lambda: self._finish_cancelled_start(session_id))
                return
            cmd = (
                f"{_sh_quote(singbox_bin)} run -c {_sh_quote(config_path_str)} "
                f"> {_sh_quote(str(cfg.MAC_CORE_LOG))} 2>&1 & echo $!"
            )
            ok, out = _run_mac_admin_shell(cmd)
            if not ok or not out.strip().isdigit():
                err = (out or "Authorization cancelled").strip()
                self._log(f"[ERROR] macOS elevation failed: {err}")
                self._post_ui(lambda e=err: self._on_start_failed(session_id, e))
                return
            mac_pid = int(out.strip())
            with self._core_lock:
                cancelled = self._is_session_cancelled(session_id)
                if not cancelled:
                    self.mac_sb_pid = mac_pid
                    save_core_pid(mac_pid)
            if cancelled:
                self._stop_mac_pid_safely(mac_pid)
                self._post_ui(lambda: self._finish_cancelled_start(session_id))
                return
            threading.Thread(
                target=self._tail_mac_log,
                args=(mac_pid, session_id),
                daemon=True,
            ).start()
            for _ in range(10):
                if self._is_session_cancelled(session_id):
                    return
                if not self._is_pid_alive(mac_pid):
                    return
                time.sleep(0.1)
            if self._is_session_cancelled(session_id):
                return
            self._flush_system_dns()
            self._post_ui(lambda: self._mark_ui_connected(session_id))
            return

        # Перед стартом убираем зависший sing-box только от предыдущей сессии WG Split VPN.
        try:
            cleaned = terminate_managed_singbox(timeout=2.0)
            if cleaned:
                stale_msg = f"[GUI] Stopped {cleaned} stale sing-box process(es)."
                self._log(stale_msg)
                self._append_core_log_text(session_id, stale_msg)
        except Exception:
            pass

        flags = subprocess.CREATE_NO_WINDOW if cfg.IS_WIN else 0
        proc = None
        launch_err = None
        with self._spawn_lock:
            if self._is_session_cancelled(session_id):
                self._post_ui(lambda: self._finish_cancelled_start(session_id))
                return
            try:
                proc = subprocess.Popen(
                    [singbox_bin, "run", "-c", config_path_str],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=flags,
                )
                with self._core_lock:
                    cancelled = self._is_session_cancelled(session_id)
                    if not cancelled:
                        self.proc = proc
                        save_core_pid(proc.pid)
                        if cfg.IS_WIN and self._job_handle:
                            assign_pid_to_job(self._job_handle, proc.pid)
            except Exception as exc:
                launch_err = exc
                cancelled = False
        if launch_err is not None:
            err_msg = f"sing-box launch failed: {launch_err}"
            self._log(f"[ERROR] {err_msg}")
            self._append_core_log_text(session_id, f"[ERROR] {err_msg}")
            self._post_ui(lambda m=err_msg: self._on_start_failed(session_id, m))
            return
        if cancelled and proc is not None:
            self._terminate_popen_safely(proc, timeout=2.0)
            self._post_ui(lambda: self._finish_cancelled_start(session_id))
            return

        threading.Thread(
            target=self._read_process_output,
            args=(proc, session_id),
            daemon=True,
        ).start()

        for _ in range(10):
            if self._is_session_cancelled(session_id):
                return
            if proc.poll() is not None:
                return
            time.sleep(0.1)

        if self._is_session_cancelled(session_id):
            return
        self._flush_system_dns()
        self._post_ui(lambda: self._mark_ui_connected(session_id))

    def _read_mac_log_chunk(self, pos: int, recent: collections.deque[str]) -> int:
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
        return pos

    def _tail_mac_log(self, pid: int, session_id: int):
        pos = 0
        recent: collections.deque[str] = collections.deque(maxlen=25)
        while not self._is_closing and self.mac_sb_pid == pid:
            if not self._is_pid_alive(pid):
                break
            pos = self._read_mac_log_chunk(pos, recent)
            time.sleep(0.35)
        self._read_mac_log_chunk(pos, recent)
        self._log("[GUI] Core exited.")
        self._post_ui(lambda: self._on_core_exited(None, session_id, 0, list(recent)))

    def _read_process_output(self, proc: subprocess.Popen, session_id: int):
        recent: collections.deque[str] = collections.deque(maxlen=25)
        log_fp = None
        if not cfg.IS_MAC:
            try:
                log_fp = open(
                    cfg.CORE_LOG_FILE,
                    "a",
                    encoding="utf-8",
                    errors="replace",
                    buffering=1,
                )
            except Exception:
                log_fp = None
        try:
            if proc.stdout:
                for line in proc.stdout:
                    recent.append(line)
                    clean_line = cfg.ANSI_ESCAPE_RE.sub("", line).rstrip()
                    if log_fp is not None and clean_line:
                        try:
                            with self._core_log_lock:
                                if session_id == self._vpn_session_id:
                                    log_fp.write(clean_line + "\n")
                        except Exception:
                            pass
                    self._log(line)
        except Exception:
            pass
        try:
            code = proc.wait()
        except Exception:
            code = -1
        exit_msg = f"[GUI] Core exited (code {code})."
        if log_fp is not None:
            try:
                with self._core_log_lock:
                    if session_id == self._vpn_session_id:
                        log_fp.write(exit_msg + "\n")
            except Exception:
                pass
            finally:
                try:
                    log_fp.close()
                except Exception:
                    pass
        self._log(exit_msg)
        self._post_ui(lambda: self._on_core_exited(proc, session_id, code, list(recent)))

    def _reset_ui_stopped(self):
        if self._is_closing:
            return
        try:
            if not self.winfo_exists():
                return
            self.toggle_btn.configure(
                text=self._tr("btn_connect"),
                state="normal",
                fg_color=cfg.CONNECT_FG,
                hover_color=cfg.CONNECT_HOVER,
                text_color=cfg.CONNECT_TEXT,
                text_color_disabled=cfg.CONNECT_TEXT_DISABLED,
                border_color=cfg.CONNECT_BORDER,
            )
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
        with self._core_lock:
            self._stopping_session_id = self._vpn_session_id
            self._is_starting = False
        acquired_spawn = self._spawn_lock.acquire(timeout=2.0)
        try:
            with self._core_lock:
                proc = self.proc
                self.proc = None
                mac_pid = self.mac_sb_pid
        finally:
            if acquired_spawn:
                self._spawn_lock.release()
        if cfg.IS_MAC:
            if mac_pid and self._is_pid_alive(mac_pid):
                self._log("[GUI] Stopping VPN...")
                self._stop_mac_pid_safely(mac_pid)
            else:
                clear_core_pid(expected_pid=mac_pid)
            with self._core_lock:
                if self.mac_sb_pid == mac_pid:
                    self.mac_sb_pid = None
            self._flush_system_dns()
            self._reset_ui_stopped()
            return
        if proc is not None and proc.poll() is None:
            self._log("[GUI] Stopping VPN...")
        self._terminate_popen_safely(proc, timeout=3.0)
        try:
            terminate_managed_singbox(timeout=2.0)
        except Exception:
            pass
        self._flush_system_dns()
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
        if cfg.IS_WIN:
            unregister_windows_console_handler()
        self._cleanup_core_sync(for_exit=True, timeout=3.0)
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
        try:
            self.quit()
        except Exception:
            pass
