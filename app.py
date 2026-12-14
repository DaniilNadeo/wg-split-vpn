import atexit
import ctypes
import ipaddress
import json
import os
import plistlib
import random
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Optional

import customtkinter as ctk
import psutil
import pystray
from PIL import Image, ImageDraw

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

if IS_MAC:
    APPDATA_ROOT = Path.home() / "Library" / "Application Support" / "WGSplitVPN"
    CONFIG_DIR_DISPLAY = "~/Library/Application Support/WGSplitVPN"
else:
    APPDATA_ROOT = Path(os.environ.get("APPDATA", str(Path.home()))) / "WGSplitVPN"
    CONFIG_DIR_DISPLAY = "%APPDATA%\\WGSplitVPN"

APPDATA_ROOT.mkdir(parents=True, exist_ok=True)

PROFILES_DIR = APPDATA_ROOT / "profiles"
PROFILES_DIR.mkdir(parents=True, exist_ok=True)

STATE_FILE = APPDATA_ROOT / "state.json"
LEGACY_CONF_FILE = APPDATA_ROOT / "profile.conf"
GENERATED_CONFIG = APPDATA_ROOT / "singbox_runtime.json"
MAC_CORE_LOG = Path("/tmp/wgsplit_singbox.log")
MAC_PLIST_PATH = (
    Path.home() / "Library" / "LaunchAgents" / "com.daniilnadeo.wgsplitvpn.plist"
)

PROBE_SOCKS_PORT = 10809
IPC_PORT = 48921
AUTOSTART_TASK_NAME = "WGSplitVPN_Autostart"
ELEVATED_TASK_NAME = "WGSplitVPN_Elevated"

BG_ROOT = "#0d1017"
BG_CARD = "#151a26"
BORDER_CARD = "#232b3e"
BTN_BG = "#1b2232"
BTN_HOVER = "#26314a"
BTN_BORDER = "#2e3b56"
ACCENT_BG = "#2563eb"
ACCENT_HOVER = "#1d4ed8"
ACCENT_BORDER = "#3b82f6"

if getattr(sys, "frozen", False):
    EXE_PATH = Path(sys.executable).resolve()
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", EXE_PATH.parent))
else:
    EXE_PATH = Path(__file__).resolve()
    BUNDLE_DIR = EXE_PATH.parent

ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")

if IS_MAC:
    QUICK_PRESETS_ROW1 = [
        ("Chrome", "/Applications/Google Chrome.app"),
        ("Safari", "/Applications/Safari.app"),
        ("Firefox", "/Applications/Firefox.app"),
        ("Yandex", "/Applications/Yandex.app"),
    ]
    QUICK_PRESETS_ROW2 = [
        ("Brave", "/Applications/Brave Browser.app"),
        ("Telegram", "/Applications/Telegram.app"),
        ("Discord", "/Applications/Discord.app"),
        ("Steam", "/Applications/Steam.app"),
    ]
else:
    QUICK_PRESETS_ROW1 = [
        ("Chrome", "chrome.exe"),
        ("Edge", "msedge.exe"),
        ("Firefox", "firefox.exe"),
        ("Yandex", "browser.exe"),
    ]
    QUICK_PRESETS_ROW2 = [
        ("Brave", "brave.exe"),
        ("Telegram", "Telegram.exe"),
        ("Discord", "Discord.exe"),
        ("Steam", "steam.exe"),
    ]

DOMAIN_PRESETS = [
    ("RU / CIS (.ru, .рф)", ".ru, .рф"),
    ("China (.cn)", ".cn"),
    ("Iran (.ir)", ".ir"),
    ("Turkey (.tr)", ".tr"),
    ("Brazil (.br)", ".br"),
    ("Germany / EU (.de, .eu)", ".de, .eu"),
    ("India (.in)", ".in"),
    ("Custom", None),
]

TRANSLATIONS = {
    "en": {
        "nav_home": "Home",
        "nav_apps": "Apps",
        "nav_settings": "Settings",
        "nav_log": "Log",
        "admin_warn": "Administrator privileges are required",
        "admin_restart": "Restart",
        "status_off": "● DISCONNECTED",
        "status_starting": "● CONNECTING...",
        "status_on": "● CONNECTED",
        "no_profiles": "No profiles imported",
        "import_btn": "+ .conf",
        "import_dialog": "Select WireGuard .conf file(s)",
        "del_prof_t": "Remove profile",
        "del_prof_q": "Delete profile «{name}»?",
        "btn_connect": "▶  Connect VPN",
        "btn_connecting": "⏳  Connecting...",
        "btn_disconnect": "■  Disconnect",
        "routing_title": "Routing mode",
        "mode_include": "Include Apps",
        "mode_exclude": "Exclude Apps",
        "mode_all": "All Traffic",
        "sum_all": "All system traffic is routed through WireGuard",
        "sum_inc_empty": "App list is empty — add apps to route via VPN",
        "sum_inc": "Via VPN ({count}): {list}",
        "sum_exc_empty": "0 apps excluded — all traffic goes via VPN",
        "sum_exc": "Excluded from VPN ({count}): {list}",
        "configure_btn": "Configure →",
        "check_ip_btn": "Check IP",
        "ip_hint": "Click to verify tunnel and direct IP",
        "ip_checking": "Checking IP addresses...",
        "ip_res_on": "VPN: {vpn}   |   Direct: {direct}",
        "ip_res_err": "VPN: error ({err})   |   Direct: {direct}",
        "ip_res_off": "VPN is off   |   Direct IP: {direct}",
        "apps_hint_inc": "Selected apps use VPN (all other traffic goes direct):",
        "apps_hint_exc": "Selected apps bypass VPN directly (all other traffic uses VPN):",
        "apps_hint_all": "All Traffic mode is active (switch to Include/Exclude to filter apps):",
        "apps_placeholder": "App or process (e.g. Safari.app, Telegram)..."
        if IS_MAC
        else "Process name (e.g. chrome.exe, steam.exe)...",
        "add_btn": "Add",
        "pick_proc_btn": "Running processes...",
        "pick_exe_btn": "Browse .app..." if IS_MAC else "Browse .exe...",
        "apps_empty": "List is empty — add an app above.",
        "badge_vpn": "VPN",
        "badge_direct": "DIRECT",
        "set_startup_hdr": "Startup & Window Behavior",
        "chk_autostart": "Launch at macOS login (minimized to menu bar)"
        if IS_MAC
        else "Launch at Windows startup (minimized to tray)",
        "chk_autoconnect": "Auto-connect when app starts",
        "close_lbl": "Close button (✕) action:",
        "close_tray": "Minimize to menu bar" if IS_MAC else "Minimize to tray",
        "close_exit": "Exit app",
        "set_net_hdr": "Smart Routing & Network",
        "chk_bypass_local": "Bypass local / regional domains (Direct)",
        "domains_placeholder": "Domain suffixes (e.g. .ru, .рф, .local)",
        "chk_quic": "Block QUIC (UDP 443) for reliable YouTube & video",
        "open_dir_btn": f"Open profiles & config folder ({CONFIG_DIR_DISPLAY})",
        "log_hdr": "sing-box core diagnostic log",
        "copy_log_btn": "Copy log",
        "clear_log_btn": "Clear",
        "tray_open": "Open window",
        "tray_start": "▶ Connect VPN",
        "tray_stop": "■ Disconnect VPN",
        "tray_exit": "Exit",
        "tray_title_on": "WG Split VPN — Connected",
        "tray_title_off": "WG Split VPN — Disconnected",
        "tray_notify": "Minimized to system tray. Right-click the tray icon → Exit to quit.",
        "modal_title": "Running Processes",
        "modal_hdr": "Select applications:",
        "modal_search": "Search (chrome, steam, Telegram)...",
        "modal_cancel": "Cancel",
        "modal_apply": "Apply",
        "err_no_conf_t": "No profile",
        "err_no_conf": "Please import a WireGuard .conf file first.",
        "err_no_apps_t": "No apps selected",
        "err_no_apps": "Add at least one app in the Apps tab or switch to All Traffic mode.",
        "err_sb_t": "sing-box missing",
        "err_sb": "sing-box binary was not found in the application bundle.",
    },
    "ru": {
        "nav_home": "Главная",
        "nav_apps": "Приложения",
        "nav_settings": "Настройки",
        "nav_log": "Лог",
        "admin_warn": "Для работы туннеля нужны права Администратора",
        "admin_restart": "Перезапустить",
        "status_off": "● ОТКЛЮЧЕНО",
        "status_starting": "● ПОДКЛЮЧЕНИЕ...",
        "status_on": "● ПОДКЛЮЧЕНО",
        "no_profiles": "Нет загруженных профилей",
        "import_btn": "+ .conf",
        "import_dialog": "Выберите WireGuard .conf файл(ы)",
        "del_prof_t": "Удаление профиля",
        "del_prof_q": "Удалить профиль «{name}»?",
        "btn_connect": "▶  Подключить VPN",
        "btn_connecting": "⏳  Подключение...",
        "btn_disconnect": "■  Отключить VPN",
        "routing_title": "Режим маршрутизации",
        "mode_include": "Только выбранные",
        "mode_exclude": "Кроме выбранных",
        "mode_all": "Весь трафик",
        "sum_all": "Весь трафик компьютера идёт через WireGuard",
        "sum_inc_empty": "Список пуст — выберите приложения для VPN",
        "sum_inc": "Через VPN ({count}): {list}",
        "sum_exc_empty": "Исключений нет — весь трафик идёт через VPN",
        "sum_exc": "Исключены из VPN ({count}): {list}",
        "configure_btn": "Настроить →",
        "check_ip_btn": "Проверить IP",
        "ip_hint": "Нажмите для проверки IP туннеля и сети",
        "ip_checking": "Проверяю IP-адреса...",
        "ip_res_on": "VPN: {vpn}   |   Прямой: {direct}",
        "ip_res_err": "VPN: ошибка ({err})   |   Прямой: {direct}",
        "ip_res_off": "VPN отключён   |   Прямой IP: {direct}",
        "apps_hint_inc": "Выбранные приложения идут через VPN (остальные напрямую):",
        "apps_hint_exc": "Выбранные приложения идут напрямую (всё остальное через VPN):",
        "apps_hint_all": "Включён режим «Весь трафик» (выберите фильтр на Главной):",
        "apps_placeholder": "Программа или процесс (например, Safari.app, Telegram)..."
        if IS_MAC
        else "Имя процесса (например, chrome.exe, steam.exe)...",
        "add_btn": "Добавить",
        "pick_proc_btn": "Из процессов...",
        "pick_exe_btn": "Выбрать .app..." if IS_MAC else "Выбрать .exe...",
        "apps_empty": "Список пуст — добавьте приложение выше.",
        "badge_vpn": "VPN",
        "badge_direct": "ПРЯМОЙ",
        "set_startup_hdr": "Запуск и поведение окна",
        "chk_autostart": "Запускать при входе в macOS (свёрнутым в меню-бар)"
        if IS_MAC
        else "Запускать вместе с Windows (свёрнутым в трей)",
        "chk_autoconnect": "Автоматически подключаться при запуске",
        "close_lbl": "При нажатии на крестик (✕):",
        "close_tray": "Сворачивать в меню-бар" if IS_MAC else "Сворачивать в трей",
        "close_exit": "Закрывать программу",
        "set_net_hdr": "Умная маршрутизация и сеть",
        "chk_bypass_local": "Пускать локальные домены напрямую (мимо VPN)",
        "domains_placeholder": "Доменные зоны (например, .ru, .рф, .local)",
        "chk_quic": "Блокировать QUIC (UDP 443) для стабильного YouTube",
        "open_dir_btn": f"Открыть папку профилей и настроек ({CONFIG_DIR_DISPLAY})",
        "log_hdr": "Технический лог ядра sing-box",
        "copy_log_btn": "Копировать лог",
        "clear_log_btn": "Очистить",
        "tray_open": "Открыть окно",
        "tray_start": "▶ Подключить VPN",
        "tray_stop": "■ Отключить VPN",
        "tray_exit": "Выход",
        "tray_title_on": "WG Split VPN — Подключено",
        "tray_title_off": "WG Split VPN — Отключено",
        "tray_notify": "Клиент свернут в скрытые значки. Для полного выхода нажмите правой кнопкой → Выход.",
        "modal_title": "Запущенные процессы",
        "modal_hdr": "Отметьте приложения:",
        "modal_search": "Поиск (chrome, steam, Telegram)...",
        "modal_cancel": "Отмена",
        "modal_apply": "Применить",
        "err_no_conf_t": "Нет профиля",
        "err_no_conf": "Сначала импортируйте WireGuard .conf файл.",
        "err_no_apps_t": "Нет приложений",
        "err_no_apps": "Добавьте хотя бы одно приложение во вкладке «Приложения» или выберите «Весь трафик».",
        "err_sb_t": "sing-box не найден",
        "err_sb": "Не найден бинарник sing-box.",
    },
}


def detect_default_language() -> str:
    if IS_WIN:
        try:
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            if (lang_id & 0x3FF) == 0x19:
                return "ru"
        except Exception:
            pass
    else:
        lang_env = (os.environ.get("LANG") or os.environ.get("LC_ALL") or "").lower()
        if lang_env.startswith("ru"):
            return "ru"
    return "en"


def parse_domain_suffixes(raw_str: str) -> list[str]:
    result = []
    for part in re.split(r"[,;\s]+", raw_str.strip()):
        token = part.strip().lower().lstrip("*.")
        if not token:
            continue
        try:
            ascii_token = token.encode("idna").decode("ascii")
        except Exception:
            ascii_token = token
        formatted = f".{ascii_token}" if "." not in ascii_token else ascii_token
        if formatted not in result:
            result.append(formatted)
    return result


def _sh_quote(val: str) -> str:
    return "'" + val.replace("'", "'\\''") + "'"


def _run_mac_admin_shell(shell_cmd: str) -> tuple[bool, str]:
    """Выполняет shell-команду с запросом пароля / Touch ID на macOS."""
    escaped = shell_cmd.replace("\\", "\\\\").replace('"', '\\"')
    script = f'do shell script "{escaped}" with administrator privileges'
    try:
        res = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0:
            return True, res.stdout.strip()
        return False, (res.stderr or res.stdout or "Authorization cancelled").strip()
    except Exception as exc:
        return False, str(exc)


def set_windows_app_id() -> None:
    if IS_WIN:
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "WGSplitVPN.Client.Desktop"
            )
        except Exception:
            pass


def apply_sharp_win32_icon(window: tk.Misc, ico_path: str) -> None:
    if not IS_WIN or not ico_path:
        return
    try:
        user32 = ctypes.windll.user32
        user32.LoadImageW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_wchar_p,
            ctypes.c_uint,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
        ]
        user32.LoadImageW.restype = ctypes.c_void_p
        user32.SendMessageW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        user32.SendMessageW.restype = ctypes.c_void_p
        user32.GetParent.argtypes = [ctypes.c_void_p]
        user32.GetParent.restype = ctypes.c_void_p

        sm_cxsm = user32.GetSystemMetrics(49) or 16
        sm_cysm = user32.GetSystemMetrics(50) or 16
        sm_cx = user32.GetSystemMetrics(11) or 32
        sm_cy = user32.GetSystemMetrics(12) or 32

        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x00000010
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1

        hicon_small = user32.LoadImageW(
            None, ico_path, IMAGE_ICON, sm_cxsm, sm_cysm, LR_LOADFROMFILE
        )
        hicon_big = user32.LoadImageW(
            None, ico_path, IMAGE_ICON, sm_cx, sm_cy, LR_LOADFROMFILE
        )

        hwnd = window.winfo_id()
        parent_hwnd = user32.GetParent(hwnd)
        for target in (hwnd, parent_hwnd):
            if not target:
                continue
            if hicon_small:
                user32.SendMessageW(target, WM_SETICON, ICON_SMALL, hicon_small)
            if hicon_big:
                user32.SendMessageW(target, WM_SETICON, ICON_BIG, hicon_big)
    except Exception:
        pass


def notify_existing_instance() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", IPC_PORT), timeout=0.4) as sock:
            sock.sendall(b"SHOW\n")
            resp = sock.recv(16)
            return resp.startswith(b"OK")
    except Exception:
        return False


def is_admin() -> bool:
    if IS_WIN:
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return os.geteuid() == 0


def register_elevated_task() -> bool:
    if not IS_WIN or not is_admin():
        return False
    try:
        if getattr(sys, "frozen", False):
            tr_cmd = f'"{EXE_PATH}" --elevated'
        else:
            pyw = Path(sys.executable).with_name("pythonw.exe")
            py_bin = pyw if pyw.is_file() else Path(sys.executable)
            tr_cmd = f'"{py_bin}" "{EXE_PATH}" --elevated'

        res = subprocess.run(
            [
                "schtasks",
                "/Create",
                "/TN",
                ELEVATED_TASK_NAME,
                "/TR",
                tr_cmd,
                "/SC",
                "ONCE",
                "/ST",
                "00:00",
                "/RL",
                "HIGHEST",
                "/F",
            ],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return res.returncode == 0
    except Exception:
        return False


def trigger_elevated_task() -> bool:
    if not IS_WIN:
        return False
    try:
        res = subprocess.run(
            ["schtasks", "/Run", "/TN", ELEVATED_TASK_NAME],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return res.returncode == 0
    except Exception:
        return False


def elevate_silently_or_prompt() -> None:
    if not IS_WIN or is_admin():
        return
    if "--elevated" not in sys.argv and trigger_elevated_task():
        sys.exit(0)
    if getattr(sys, "frozen", False):
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", str(EXE_PATH), "--elevated", None, 1
        )
    else:
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, f'"{EXE_PATH}" --elevated', None, 1
        )
    sys.exit(0)


def is_autostart_enabled() -> bool:
    if IS_MAC:
        return MAC_PLIST_PATH.is_file()
    if not IS_WIN:
        return False
    try:
        res = subprocess.run(
            ["schtasks", "/Query", "/TN", AUTOSTART_TASK_NAME],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return res.returncode == 0
    except Exception:
        return False


def set_autostart(enabled: bool) -> tuple[bool, str]:
    if IS_MAC:
        try:
            if enabled:
                MAC_PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
                prog_args = (
                    [str(EXE_PATH), "--minimized"]
                    if getattr(sys, "frozen", False)
                    else [sys.executable, str(EXE_PATH), "--minimized"]
                )
                plist_data = {
                    "Label": "com.daniilnadeo.wgsplitvpn",
                    "ProgramArguments": prog_args,
                    "RunAtLoad": True,
                }
                with open(MAC_PLIST_PATH, "wb") as fp:
                    plistlib.dump(plist_data, fp)
                return True, "LaunchAgent enabled."
            else:
                MAC_PLIST_PATH.unlink(missing_ok=True)
                return True, "LaunchAgent disabled."
        except Exception as exc:
            return False, str(exc)

    if not IS_WIN:
        return False, "Unsupported OS."
    try:
        if enabled:
            if getattr(sys, "frozen", False):
                tr_cmd = f'"{EXE_PATH}" --elevated --minimized'
            else:
                pyw = Path(sys.executable).with_name("pythonw.exe")
                py_bin = pyw if pyw.is_file() else Path(sys.executable)
                tr_cmd = f'"{py_bin}" "{EXE_PATH}" --elevated --minimized'

            res = subprocess.run(
                [
                    "schtasks",
                    "/Create",
                    "/TN",
                    AUTOSTART_TASK_NAME,
                    "/TR",
                    tr_cmd,
                    "/SC",
                    "ONLOGON",
                    "/RL",
                    "HIGHEST",
                    "/F",
                ],
                capture_output=True,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if res.returncode != 0:
                return False, (res.stderr or res.stdout or "Task scheduler error").strip()
            return True, "Autostart enabled."
        else:
            subprocess.run(
                ["schtasks", "/Delete", "/TN", AUTOSTART_TASK_NAME, "/F"],
                capture_output=True,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return True, "Autostart disabled."
    except Exception as exc:
        return False, str(exc)


def create_app_logo(size: int = 64, active: Optional[bool] = None) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pad = max(1, size // 20)
    radius = max(4, size // 4)
    border_w = max(1, size // 20)

    d.rounded_rectangle(
        [pad, pad, size - pad - 1, size - pad - 1],
        radius=radius,
        fill="#131c2e",
        outline="#3b82f6",
        width=border_w,
    )

    cx = size // 2
    shield = [
        (cx, int(size * 0.18)),
        (int(size * 0.80), int(size * 0.30)),
        (int(size * 0.80), int(size * 0.54)),
        (cx, int(size * 0.83)),
        (int(size * 0.20), int(size * 0.54)),
        (int(size * 0.20), int(size * 0.30)),
    ]
    d.polygon(shield, fill="#1d3557", outline="#60a5fa")

    w_points = [
        (int(size * 0.30), int(size * 0.43)),
        (int(size * 0.41), int(size * 0.64)),
        (cx, int(size * 0.48)),
        (int(size * 0.59), int(size * 0.64)),
        (int(size * 0.70), int(size * 0.43)),
    ]
    d.line(w_points, fill="#10b981", width=max(2, size // 12), joint="curve")

    if active is not None:
        dot_r = max(5, int(size * 0.17))
        dot_x1 = size - dot_r * 2 - 1
        dot_y1 = size - dot_r * 2 - 1
        dot_color = "#22c55e" if active else "#94a3b8"
        d.ellipse(
            [dot_x1, dot_y1, size - 1, size - 1],
            fill=dot_color,
            outline="#0b0f19",
            width=max(1, size // 32),
        )

    return img


def find_singbox_binary() -> Optional[str]:
    bin_name = "sing-box.exe" if IS_WIN else "sing-box"
    candidates = [
        EXE_PATH.parent / bin_name,
        EXE_PATH.parent / "_internal" / bin_name,
        EXE_PATH.parent.parent / "Resources" / bin_name,
        EXE_PATH.parent.parent / "Frameworks" / bin_name,
        BUNDLE_DIR / bin_name,
        APPDATA_ROOT / bin_name,
        shutil.which("sing-box"),
    ]
    for item in candidates:
        if item and Path(item).is_file():
            return str(item)
    return None


def find_ico_file() -> Optional[str]:
    candidates = [
        EXE_PATH.parent / "app.ico",
        EXE_PATH.parent / "_internal" / "app.ico",
        BUNDLE_DIR / "app.ico",
        APPDATA_ROOT / "app.ico",
    ]
    for item in candidates:
        if item and Path(item).is_file():
            return str(item)
    ico_target = APPDATA_ROOT / "app.ico"
    try:
        create_app_logo(256, active=None).save(
            ico_target,
            format="ICO",
            sizes=[
                (16, 16),
                (20, 20),
                (24, 24),
                (32, 32),
                (40, 40),
                (48, 48),
                (64, 64),
                (128, 128),
                (256, 256),
            ],
        )
        return str(ico_target)
    except Exception:
        return None


def parse_wg_conf(conf_text: str) -> dict:
    section = None
    iface: dict[str, str] = {}
    peer: dict[str, str] = {}

    for raw_line in conf_text.splitlines():
        line = raw_line.split("#", 1)[0].split(";", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if "=" not in line:
            continue
        key, val = [part.strip() for part in line.split("=", 1)]
        key_l = key.lower()
        if section == "interface":
            iface[key_l] = val
        elif section == "peer" and "publickey" not in peer:
            peer[key_l] = val
        elif section == "peer":
            peer[key_l] = val

    if "privatekey" not in iface or "address" not in iface:
        raise ValueError("Missing PrivateKey or Address in [Interface].")
    if "publickey" not in peer or "endpoint" not in peer:
        raise ValueError("Missing PublicKey or Endpoint in [Peer].")

    addresses = [a.strip() for a in iface["address"].split(",") if a.strip()]
    normalized_addresses = []
    for addr in addresses:
        if "/" not in addr:
            ip_obj = ipaddress.ip_address(addr)
            addr = f"{addr}/32" if ip_obj.version == 4 else f"{addr}/128"
        normalized_addresses.append(addr)

    endpoint_raw = peer["endpoint"].strip()
    if endpoint_raw.startswith("["):
        match = re.match(r"^\[([^\]]+)\]:(\d+)$", endpoint_raw)
        if not match:
            raise ValueError(f"Invalid IPv6 Endpoint: {endpoint_raw}")
        server_host, server_port = match.group(1), int(match.group(2))
    else:
        if ":" not in endpoint_raw:
            raise ValueError(f"Missing port in Endpoint: {endpoint_raw}")
        server_host, port_str = endpoint_raw.rsplit(":", 1)
        server_port = int(port_str)

    dns_server = "1.1.1.1"
    if "dns" in iface:
        for candidate in iface["dns"].split(","):
            candidate = candidate.strip()
            try:
                ipaddress.ip_address(candidate)
                dns_server = candidate
                break
            except ValueError:
                continue

    raw_mtu = int(iface["mtu"]) if iface.get("mtu", "").isdigit() else 1280
    safe_mtu = min(raw_mtu, 1280)

    keepalive = (
        int(peer["persistentkeepalive"])
        if peer.get("persistentkeepalive", "").isdigit()
        else 25
    )

    allowed_ips = [
        ip.strip()
        for ip in peer.get("allowedips", "0.0.0.0/0, ::/0").split(",")
        if ip.strip()
    ]

    return {
        "private_key": iface["privatekey"],
        "addresses": normalized_addresses,
        "dns": dns_server,
        "mtu": safe_mtu,
        "public_key": peer["publickey"],
        "preshared_key": peer.get("presharedkey") or None,
        "server": server_host,
        "server_port": server_port,
        "allowed_ips": allowed_ips,
        "keepalive": keepalive,
    }


def _split_mac_targets(targets: list[str]) -> tuple[list[str], list[str]]:
    """Разделяет цели на имена процессов и regex-пути для .app бандлов macOS."""
    proc_names: list[str] = []
    path_regexes: list[str] = []
    for item in targets:
        clean = item.strip()
        if not clean:
            continue
        if clean.endswith(".app") or ".app/" in clean:
            base = clean.split(".app/", 1)[0]
            if not base.endswith(".app"):
                base += ".app"
            if base.startswith("/"):
                path_regexes.append(f"^{re.escape(base)}/")
            else:
                path_regexes.append(f"^.*/{re.escape(base)}/")
        elif clean.startswith("/"):
            path_regexes.append(f"^{re.escape(clean)}$")
        else:
            proc_names.append(clean)
    return proc_names, path_regexes


def build_singbox_config(
    wg: dict,
    target_processes: list[str],
    routing_mode: str = "include",
    block_quic: bool = True,
    bypass_local: bool = True,
    bypass_suffixes: Optional[list[str]] = None,
) -> dict:
    has_ipv6 = any(":" in addr for addr in wg["addresses"])
    tun_addresses = (
        ["172.19.0.1/30", "fdfe:dcba:9876::1/126"]
        if has_ipv6
        else ["172.19.0.1/30"]
    )
    # macOS требует имя интерфейса строго по маске utun[0-9]+
    tun_iface_name = (
        f"utun{random.randint(10, 99)}"
        if IS_MAC
        else f"wg-tun-{random.randint(1000, 9999)}"
    )

    peer_obj: dict = {
        "address": wg["server"],
        "port": wg["server_port"],
        "public_key": wg["public_key"],
        "allowed_ips": wg["allowed_ips"],
        "persistent_keepalive_interval": wg["keepalive"],
    }
    if wg["preshared_key"]:
        peer_obj["pre_shared_key"] = wg["preshared_key"]

    route_rules: list[dict] = [
        {"action": "sniff"},
        {"port": [53], "action": "hijack-dns"},
        {"inbound": ["probe-in"], "outbound": "wg-out"},
    ]

    active_suffixes = bypass_suffixes if (bypass_local and bypass_suffixes) else []
    if active_suffixes:
        route_rules.append(
            {
                "domain_suffix": active_suffixes,
                "outbound": "direct",
            }
        )

    mac_names, mac_regexes = (
        _split_mac_targets(target_processes) if IS_MAC else (target_processes, [])
    )

    def _append_target_rules(extra_fields: dict):
        if mac_names:
            rule = {"process_name": mac_names}
            rule.update(extra_fields)
            route_rules.append(rule)
        if mac_regexes:
            rule = {"process_path_regex": mac_regexes}
            rule.update(extra_fields)
            route_rules.append(rule)

    if routing_mode == "all":
        if not has_ipv6:
            route_rules.append({"ip_cidr": ["::/0"], "action": "reject"})
        if block_quic:
            route_rules.append({"network": ["udp"], "port": [443], "action": "reject"})
        route_final = "wg-out"
    elif routing_mode == "exclude":
        _append_target_rules({"outbound": "direct"})
        if not has_ipv6:
            route_rules.append({"ip_cidr": ["::/0"], "action": "reject"})
        if block_quic:
            route_rules.append({"network": ["udp"], "port": [443], "action": "reject"})
        route_final = "wg-out"
    else:
        if not has_ipv6:
            _append_target_rules({"ip_cidr": ["::/0"], "action": "reject"})
        if block_quic:
            _append_target_rules({"network": ["udp"], "port": [443], "action": "reject"})
        _append_target_rules({"outbound": "wg-out"})
        route_final = "direct"

    dns_rules = (
        [{"domain_suffix": active_suffixes, "server": "dns-direct"}]
        if active_suffixes
        else []
    )

    return {
        "log": {
            "level": "info",
            "timestamp": True,
        },
        "dns": {
            "strategy": "ipv4_only" if not has_ipv6 else "prefer_ipv4",
            "servers": [
                {
                    "type": "udp",
                    "tag": "dns-vpn",
                    "server": wg["dns"],
                    "detour": "wg-out",
                },
                {
                    "type": "udp",
                    "tag": "dns-direct",
                    "server": "1.1.1.1",
                },
            ],
            "rules": dns_rules,
            "final": "dns-vpn",
        },
        "inbounds": [
            {
                "type": "tun",
                "tag": "tun-in",
                "interface_name": tun_iface_name,
                "address": tun_addresses,
                "mtu": wg["mtu"],
                "auto_route": True,
                "strict_route": (not IS_MAC),
                "stack": "gvisor",
            },
            {
                "type": "socks",
                "tag": "probe-in",
                "listen": "127.0.0.1",
                "listen_port": PROBE_SOCKS_PORT,
            },
        ],
        "outbounds": [
            {
                "type": "direct",
                "tag": "direct",
            }
        ],
        "endpoints": [
            {
                "type": "wireguard",
                "tag": "wg-out",
                "system": False,
                "mtu": wg["mtu"],
                "address": wg["addresses"],
                "private_key": wg["private_key"],
                "peers": [peer_obj],
            }
        ],
        "route": {
            "auto_detect_interface": True,
            "default_domain_resolver": "dns-direct",
            "find_process": True,
            "rules": route_rules,
            "final": route_final,
        },
    }


def fetch_ip_via_socks5(proxy_port: int = PROBE_SOCKS_PORT, timeout: float = 7.0) -> str:
    with socket.create_connection(("127.0.0.1", proxy_port), timeout=timeout) as s:
        s.sendall(b"\x05\x01\x00")
        if s.recv(2) != b"\x05\x00":
            raise RuntimeError("SOCKS probe error")
        host = b"api.ipify.org"
        req = b"\x05\x01\x00\x03" + bytes([len(host)]) + host + (80).to_bytes(2, "big")
        s.sendall(req)
        resp = s.recv(10)
        if len(resp) < 2 or resp[1] != 0x00:
            raise RuntimeError("No handshake from WG server")
        s.sendall(b"GET / HTTP/1.1\r\nHost: api.ipify.org\r\nConnection: close\r\n\r\n")
        chunks = []
        while True:
            data = s.recv(4096)
            if not data:
                break
            chunks.append(data)
    raw = b"".join(chunks).decode("utf-8", errors="replace")
    body = raw.split("\r\n\r\n", 1)[-1].strip()
    if not body:
        raise RuntimeError("Empty response")
    return body


class ProcessPickerModal(ctk.CTkToplevel):
    """Окно выбора из запущенных процессов."""

    def __init__(self, master, lang: str, already_selected: set[str], on_confirm):
        super().__init__(master)
        self.withdraw()
        tr = TRANSLATIONS[lang]
        self.title(tr["modal_title"])
        self.geometry("430x480")
        self.resizable(False, False)
        self.configure(fg_color=BG_ROOT)
        self.grab_set()

        self.on_confirm = on_confirm
        self.vars: dict[str, ctk.BooleanVar] = {}

        names = set()
        for proc in psutil.process_iter(["name"]):
            try:
                name = proc.info["name"]
                if name:
                    names.add(name)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        self.all_processes = sorted(names, key=str.lower)

        ctk.CTkLabel(
            self,
            text=tr["modal_hdr"],
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(padx=18, pady=(16, 8), anchor="w")

        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._render_list())
        search_entry = ctk.CTkEntry(
            self,
            textvariable=self.search_var,
            placeholder_text=tr["modal_search"],
            corner_radius=12,
            height=34,
            fg_color=BG_CARD,
            border_color=BTN_BORDER,
        )
        search_entry.pack(fill="x", padx=18, pady=(0, 10))

        self.scroll = ctk.CTkScrollableFrame(
            self,
            height=300,
            fg_color=BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_CARD,
        )
        self.scroll.pack(fill="both", expand=True, padx=18, pady=(0, 12))

        for name in self.all_processes:
            self.vars[name] = ctk.BooleanVar(value=(name in already_selected))

        self._render_list()

        btn_row = tk.Frame(self, bg=BG_ROOT)
        btn_row.pack(fill="x", padx=18, pady=(0, 16))

        ctk.CTkButton(
            btn_row,
            text=tr["modal_cancel"],
            width=105,
            height=34,
            corner_radius=17,
            fg_color=BTN_BG,
            hover_color=BTN_HOVER,
            border_width=1,
            border_color=BTN_BORDER,
            command=self.destroy,
        ).pack(side="right", padx=(8, 0))

        ctk.CTkButton(
            btn_row,
            text=tr["modal_apply"],
            width=115,
            height=34,
            corner_radius=17,
            fg_color=ACCENT_BG,
            hover_color=ACCENT_HOVER,
            border_width=1,
            border_color=ACCENT_BORDER,
            command=self._apply,
        ).pack(side="right")

        self.update_idletasks()
        self.deiconify()

    def _render_list(self):
        for widget in self.scroll.winfo_children():
            widget.destroy()

        query = self.search_var.get().strip().lower()
        for name in self.all_processes:
            if query and query not in name.lower():
                continue
            cb = ctk.CTkCheckBox(
                self.scroll,
                text=name,
                variable=self.vars[name],
                corner_radius=6,
            )
            cb.pack(anchor="w", pady=3, padx=6)

    def _apply(self):
        chosen = [name for name, var in self.vars.items() if var.get()]
        self.on_confirm(chosen)
        self.destroy()


class WireGuardSplitApp(ctk.CTk):
    def __init__(self, start_minimized: bool = False):
        super().__init__()
        self.withdraw()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("WG Split VPN")
        self.geometry("640x545")
        self.minsize(640, 505)
        self.configure(fg_color=BG_ROOT)

        self.lang: str = detect_default_language()
        self.active_tab: str = "home"
        self.proc: Optional[subprocess.Popen] = None
        self.mac_sb_pid: Optional[int] = None
        self.wg_data: Optional[dict] = None
        self.profile_name: str = ""
        self.available_profiles: list[str] = []
        self.selected_apps: list[str] = (
            ["/Applications/Google Chrome.app"] if IS_MAC else ["chrome.exe"]
        )
        self.routing_mode: str = "include"
        self.block_quic_var = ctk.BooleanVar(value=True)
        self.bypass_local_var = ctk.BooleanVar(value=(self.lang == "ru"))
        self.bypass_domains_var = ctk.StringVar(
            value=".ru, .рф" if self.lang == "ru" else ""
        )
        self.autostart_var = ctk.BooleanVar(value=False)
        self.autoconnect_var = ctk.BooleanVar(value=False)
        self.close_action: str = "tray"
        self.tray_notified = False
        self.tray_icon: Optional[pystray.Icon] = None
        self._ipc_server: Optional[socket.socket] = None
        self._last_ip_state: tuple[str, dict, str] = ("ip_hint", {}, "#94a3b8")

        self._bind_macos_shortcuts()
        self._start_ipc_listener()
        self._load_state()
        self._migrate_legacy_profile()
        self._build_ui()
        self._apply_language()
        self._refresh_apps_list()
        self._apply_window_icon()
        self._setup_tray_icon()

        self._reload_profiles_list(preferred_name=self.profile_name, silent=True)

        threading.Thread(target=self._sync_initial_autostart, daemon=True).start()

        if not (start_minimized and self.tray_icon is not None):
            self._present_window_atomically()

        if self.autoconnect_var.get() and self.wg_data is not None:
            self.after(200, self.start_vpn)

        atexit.register(self.stop_vpn)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _bind_macos_shortcuts(self):
        if not IS_MAC:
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
        if LEGACY_CONF_FILE.is_file() and not any(PROFILES_DIR.glob("*.conf")):
            target_name = (
                self.profile_name
                if self.profile_name.endswith(".conf")
                else "profile.conf"
            )
            try:
                shutil.copy2(LEGACY_CONF_FILE, PROFILES_DIR / target_name)
                self.profile_name = target_name
            except Exception:
                pass

    def _sync_initial_autostart(self):
        enabled = is_autostart_enabled()
        self.after(0, lambda: self.autostart_var.set(enabled))

    def _present_window_atomically(self):
        try:
            self.attributes("-alpha", 0.0)
            self.deiconify()
            self.state("normal")
            self.update_idletasks()
            self._apply_window_icon()
            self.attributes("-alpha", 1.0)
            self.lift()
            self.focus_force()
        except Exception:
            self.deiconify()
            self.state("normal")

    def _tr(self, key: str, **kwargs) -> str:
        text = TRANSLATIONS[self.lang].get(key, key)
        return text.format(**kwargs) if kwargs else text

    def _start_ipc_listener(self):
        try:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("127.0.0.1", IPC_PORT))
            srv.listen(5)
            self._ipc_server = srv
        except Exception:
            self._ipc_server = None
            return

        def loop():
            while self._ipc_server:
                try:
                    conn, _ = self._ipc_server.accept()
                    with conn:
                        data = conn.recv(64)
                        if b"SHOW" in data:
                            conn.sendall(b"OK\n")
                            self.after(0, self._restore_window)
                except Exception:
                    break

        threading.Thread(target=loop, daemon=True).start()

    def _apply_window_icon(self):
        try:
            ico_path = find_ico_file()
            if ico_path and IS_WIN:
                self.iconbitmap(ico_path)
                apply_sharp_win32_icon(self, ico_path)
        except Exception:
            pass

    def _is_vpn_active(self) -> bool:
        if IS_MAC:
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
        return bool(self.proc and self.proc.poll() is None)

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
        self.tray_icon = pystray.Icon(
            "WGSplitVPN",
            create_app_logo(64, active=False),
            self._tr("tray_title_off"),
            menu=menu,
        )
        try:
            self.tray_icon.run_detached()
        except Exception:
            self.tray_icon = None

    def _update_tray_state(self, active: bool):
        if not self.tray_icon:
            return
        try:
            self.tray_icon.icon = create_app_logo(64, active=active)
            self.tray_icon.title = (
                self._tr("tray_title_on") if active else self._tr("tray_title_off")
            )
            self.tray_icon.update_menu()
        except Exception:
            pass

    def _tray_show_window(self, icon=None, item=None):
        self.after(0, self._restore_window)

    def _restore_window(self):
        try:
            self.attributes("-alpha", 0.0)
            self.deiconify()
            self.state("normal")
            self.update_idletasks()
            self._apply_window_icon()
            self.attributes("-alpha", 1.0)
            self.lift()
            self.attributes("-topmost", True)
            self.after(100, lambda: self.attributes("-topmost", False))
            self.focus_force()
        except Exception:
            self.deiconify()
            self.state("normal")

    def _tray_toggle_vpn(self, icon=None, item=None):
        self.after(0, self.toggle_vpn)

    def _tray_quit(self, icon=None, item=None):
        self.after(0, self._quit_application)

    def _load_state(self):
        if STATE_FILE.is_file():
            try:
                data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                saved_lang = data.get("language")
                if saved_lang in TRANSLATIONS:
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
                if "bypass_local" in data:
                    self.bypass_local_var.set(bool(data["bypass_local"]))
                elif "bypass_ru" in data:
                    self.bypass_local_var.set(bool(data["bypass_ru"]))
                if "bypass_domains" in data:
                    self.bypass_domains_var.set(str(data["bypass_domains"]))
                self.autoconnect_var.set(bool(data.get("auto_connect", False)))
                saved_close = data.get("close_action", "tray")
                if saved_close in ("tray", "exit"):
                    self.close_action = saved_close
            except Exception:
                pass

    def _save_state(self):
        STATE_FILE.write_text(
            json.dumps(
                {
                    "language": self.lang,
                    "profile_name": self.profile_name,
                    "selected_apps": self.selected_apps,
                    "routing_mode": self.routing_mode,
                    "block_quic": self.block_quic_var.get(),
                    "bypass_local": self.bypass_local_var.get(),
                    "bypass_domains": self.bypass_domains_var.get(),
                    "auto_connect": self.autoconnect_var.get(),
                    "close_action": self.close_action,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def _build_ui(self):
        if IS_WIN and not is_admin():
            self.admin_banner = ctk.CTkFrame(
                self, fg_color="#4c1d1d", corner_radius=12
            )
            self.admin_banner.pack(fill="x", padx=16, pady=(10, 0))
            self.admin_lbl = ctk.CTkLabel(
                self.admin_banner, text="", text_color="#fecaca"
            )
            self.admin_lbl.pack(side="left", padx=12, pady=6)
            self.admin_btn = ctk.CTkButton(
                self.admin_banner,
                text="",
                width=115,
                height=26,
                corner_radius=13,
                fg_color="#dc2626",
                hover_color="#b91c1c",
                command=elevate_silently_or_prompt,
            )
            self.admin_btn.pack(side="right", padx=12, pady=5)

        topbar = tk.Frame(self, bg=BG_ROOT)
        topbar.pack(fill="x", padx=16, pady=(12, 8))

        brand_box = tk.Frame(topbar, bg=BG_ROOT)
        brand_box.pack(side="left", padx=(0, 8))

        logo_img = ctk.CTkImage(
            light_image=create_app_logo(32, active=None),
            dark_image=create_app_logo(32, active=None),
            size=(24, 24),
        )
        ctk.CTkLabel(brand_box, image=logo_img, text="").pack(side="left", padx=(0, 7))
        ctk.CTkLabel(
            brand_box,
            text="WG Split",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#f1f5f9",
        ).pack(side="left")

        self.lang_btn = ctk.CTkButton(
            topbar,
            text="EN / RU",
            width=66,
            height=30,
            corner_radius=15,
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color=BTN_BG,
            hover_color=BTN_HOVER,
            border_width=1,
            border_color=BTN_BORDER,
            text_color="#93c5fd",
            command=self._toggle_language,
        )
        self.lang_btn.pack(side="right")

        nav_box = tk.Frame(topbar, bg=BG_ROOT)
        nav_box.pack(side="right", padx=(0, 8))

        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        for tab_id in ("home", "apps", "settings", "log"):
            btn = ctk.CTkButton(
                nav_box,
                text="",
                height=30,
                width=96,
                corner_radius=15,
                font=ctk.CTkFont(size=12, weight="bold"),
                fg_color=BTN_BG,
                hover_color=BTN_HOVER,
                border_width=1,
                border_color=BTN_BORDER,
                text_color="#94a3b8",
                command=lambda t=tab_id: self._switch_tab(t),
            )
            btn.pack(side="left", padx=2)
            self.nav_buttons[tab_id] = btn

        self.pages_container = tk.Frame(self, bg=BG_ROOT)
        self.pages_container.pack(fill="both", expand=True, padx=16, pady=(2, 16))

        self.pages: dict[str, tk.Frame] = {}
        for tab_id in ("home", "apps", "settings", "log"):
            frame = tk.Frame(self.pages_container, bg=BG_ROOT)
            frame.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.pages[tab_id] = frame

        self._build_home_page(self.pages["home"])
        self._build_apps_page(self.pages["apps"])
        self._build_settings_page(self.pages["settings"])
        self._build_log_page(self.pages["log"])

        self._switch_tab("home")

    def _switch_tab(self, tab_id: str):
        self.active_tab = tab_id
        for tid, btn in self.nav_buttons.items():
            if tid == tab_id:
                btn.configure(
                    fg_color=ACCENT_BG,
                    hover_color=ACCENT_HOVER,
                    border_color=ACCENT_BORDER,
                    text_color="#ffffff",
                )
            else:
                btn.configure(
                    fg_color=BTN_BG,
                    hover_color=BTN_HOVER,
                    border_color=BTN_BORDER,
                    text_color="#94a3b8",
                )
        self.pages[tab_id].tkraise()

    def _toggle_language(self):
        self.lang = "en" if self.lang == "ru" else "ru"
        self._save_state()
        self._apply_language()

    def _build_home_page(self, parent: tk.Frame):
        hero_card = ctk.CTkFrame(
            parent,
            fg_color=BG_CARD,
            corner_radius=16,
            border_width=1,
            border_color=BORDER_CARD,
        )
        hero_card.pack(fill="x", pady=(4, 10))

        top_row = tk.Frame(hero_card, bg=BG_CARD)
        top_row.pack(fill="x", padx=16, pady=(14, 8))

        self.status_pill = ctk.CTkFrame(
            top_row,
            fg_color="#1e2433",
            corner_radius=12,
            border_width=1,
            border_color="#2a344a",
        )
        self.status_pill.pack(side="left")

        self.status_badge = ctk.CTkLabel(
            self.status_pill,
            text="",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#94a3b8",
        )
        self.status_badge.pack(padx=10, pady=3)

        self.server_label = ctk.CTkLabel(
            top_row,
            text="",
            font=ctk.CTkFont(family="Consolas", size=12),
            text_color="#64748b",
        )
        self.server_label.pack(side="right")

        prof_row = tk.Frame(hero_card, bg=BG_CARD)
        prof_row.pack(fill="x", padx=16, pady=(2, 14))

        self.profile_selector = ctk.CTkOptionMenu(
            prof_row,
            values=[self._tr("no_profiles")],
            height=34,
            corner_radius=14,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color=BTN_BG,
            button_color=BTN_BORDER,
            button_hover_color="#3b4d70",
            command=self._on_profile_selected,
        )
        self.profile_selector.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.del_prof_btn = ctk.CTkButton(
            prof_row,
            text="✕",
            width=34,
            height=34,
            corner_radius=17,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color=BTN_BG,
            hover_color="#7f1d1d",
            border_width=1,
            border_color=BTN_BORDER,
            text_color="#94a3b8",
            command=self._delete_current_profile,
        )
        self.del_prof_btn.pack(side="right", padx=(6, 0))

        self.import_btn = ctk.CTkButton(
            prof_row,
            text="",
            width=92,
            height=34,
            corner_radius=17,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color=BTN_BG,
            hover_color=BTN_HOVER,
            border_width=1,
            border_color=BTN_BORDER,
            command=self._choose_conf,
        )
        self.import_btn.pack(side="right")

        self.toggle_btn = ctk.CTkButton(
            parent,
            text="",
            height=52,
            corner_radius=16,
            font=ctk.CTkFont(size=16, weight="bold"),
            fg_color="#16a34a",
            hover_color="#15803d",
            border_width=1,
            border_color="#22c55e",
            command=self.toggle_vpn,
        )
        self.toggle_btn.pack(fill="x", pady=4)

        mode_card = ctk.CTkFrame(
            parent,
            fg_color=BG_CARD,
            corner_radius=16,
            border_width=1,
            border_color=BORDER_CARD,
        )
        mode_card.pack(fill="x", pady=10)

        self.routing_title_lbl = ctk.CTkLabel(
            mode_card,
            text="",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#94a3b8",
        )
        self.routing_title_lbl.pack(anchor="w", padx=16, pady=(12, 8))

        self.mode_selector = ctk.CTkSegmentedButton(
            mode_card,
            values=[
                self._tr("mode_include"),
                self._tr("mode_exclude"),
                self._tr("mode_all"),
            ],
            height=34,
            corner_radius=14,
            fg_color="#0f131d",
            unselected_color=BTN_BG,
            unselected_hover_color=BTN_HOVER,
            selected_color=ACCENT_BG,
            selected_hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._on_home_mode_change,
        )
        self.mode_selector.pack(fill="x", padx=16, pady=(0, 12))

        summary_row = tk.Frame(mode_card, bg=BG_CARD)
        summary_row.pack(fill="x", padx=16, pady=(0, 14))

        self.apps_summary_label = ctk.CTkLabel(
            summary_row,
            text="",
            font=ctk.CTkFont(size=12),
            text_color="#cbd5e1",
            anchor="w",
        )
        self.apps_summary_label.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.edit_apps_btn = ctk.CTkButton(
            summary_row,
            text="",
            width=116,
            height=30,
            corner_radius=15,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color=BTN_BG,
            hover_color=BTN_HOVER,
            border_width=1,
            border_color=BTN_BORDER,
            command=lambda: self._switch_tab("apps"),
        )
        self.edit_apps_btn.pack(side="right")

        ip_card = ctk.CTkFrame(
            parent,
            fg_color=BG_CARD,
            corner_radius=16,
            border_width=1,
            border_color=BORDER_CARD,
        )
        ip_card.pack(fill="x", pady=(2, 4))

        ip_row = tk.Frame(ip_card, bg=BG_CARD)
        ip_row.pack(fill="x", padx=16, pady=12)

        self.ip_check_btn = ctk.CTkButton(
            ip_row,
            text="",
            width=118,
            height=30,
            corner_radius=15,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color="#1d4ed8",
            hover_color="#1e40af",
            border_width=1,
            border_color="#3b82f6",
            command=self._check_both_ips,
        )
        self.ip_check_btn.pack(side="left")

        self.ip_result_label = ctk.CTkLabel(
            ip_row,
            text="",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
            anchor="w",
        )
        self.ip_result_label.pack(side="left", fill="x", expand=True, padx=(12, 0))

    def _build_apps_page(self, parent: tk.Frame):
        top_mode_card = ctk.CTkFrame(
            parent,
            fg_color=BG_CARD,
            corner_radius=14,
            border_width=1,
            border_color=BORDER_CARD,
        )
        top_mode_card.pack(fill="x", pady=(4, 8))

        self.apps_direction_selector = ctk.CTkSegmentedButton(
            top_mode_card,
            values=[self._tr("mode_include"), self._tr("mode_exclude")],
            height=32,
            corner_radius=13,
            fg_color="#0f131d",
            unselected_color=BTN_BG,
            unselected_hover_color=BTN_HOVER,
            selected_color=ACCENT_BG,
            selected_hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._on_apps_tab_direction_change,
        )
        self.apps_direction_selector.pack(fill="x", padx=12, pady=(10, 6))

        self.apps_hint_lbl = ctk.CTkLabel(
            top_mode_card,
            text="",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
            anchor="w",
        )
        self.apps_hint_lbl.pack(fill="x", padx=14, pady=(0, 10))

        p_row1 = tk.Frame(parent, bg=BG_ROOT)
        p_row1.pack(fill="x", pady=2)
        for label, proc_name in QUICK_PRESETS_ROW1:
            ctk.CTkButton(
                p_row1,
                text=f"+ {label}",
                height=28,
                width=124,
                corner_radius=14,
                font=ctk.CTkFont(size=11, weight="bold"),
                fg_color=BTN_BG,
                hover_color=BTN_HOVER,
                border_width=1,
                border_color=BTN_BORDER,
                command=lambda p=proc_name: self._add_app(p),
            ).pack(side="left", padx=3, expand=True, fill="x")

        p_row2 = tk.Frame(parent, bg=BG_ROOT)
        p_row2.pack(fill="x", pady=(3, 8))
        for label, proc_name in QUICK_PRESETS_ROW2:
            ctk.CTkButton(
                p_row2,
                text=f"+ {label}",
                height=28,
                width=124,
                corner_radius=14,
                font=ctk.CTkFont(size=11, weight="bold"),
                fg_color=BTN_BG,
                hover_color=BTN_HOVER,
                border_width=1,
                border_color=BTN_BORDER,
                command=lambda p=proc_name: self._add_app(p),
            ).pack(side="left", padx=3, expand=True, fill="x")

        manual_row = tk.Frame(parent, bg=BG_ROOT)
        manual_row.pack(fill="x", pady=(0, 6))

        self.manual_entry = ctk.CTkEntry(
            manual_row,
            height=34,
            corner_radius=14,
            fg_color=BG_CARD,
            border_color=BTN_BORDER,
        )
        self.manual_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.manual_entry.bind("<Return>", lambda _: self._add_manual_app())

        self.add_app_btn = ctk.CTkButton(
            manual_row,
            text="",
            width=100,
            height=34,
            corner_radius=17,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color=ACCENT_BG,
            hover_color=ACCENT_HOVER,
            border_width=1,
            border_color=ACCENT_BORDER,
            command=self._add_manual_app,
        )
        self.add_app_btn.pack(side="right")

        pick_row = tk.Frame(parent, bg=BG_ROOT)
        pick_row.pack(fill="x", pady=(0, 8))

        self.pick_proc_btn = ctk.CTkButton(
            pick_row,
            text="",
            height=30,
            corner_radius=15,
            font=ctk.CTkFont(size=12),
            fg_color=BTN_BG,
            hover_color=BTN_HOVER,
            border_width=1,
            border_color=BTN_BORDER,
            command=self._open_process_picker,
        )
        self.pick_proc_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.pick_exe_btn = ctk.CTkButton(
            pick_row,
            text="",
            height=30,
            width=155,
            corner_radius=15,
            font=ctk.CTkFont(size=12),
            fg_color=BTN_BG,
            hover_color=BTN_HOVER,
            border_width=1,
            border_color=BTN_BORDER,
            command=self._pick_exe_file,
        )
        self.pick_exe_btn.pack(side="right")

        self.apps_scroll = ctk.CTkScrollableFrame(
            parent,
            fg_color=BG_CARD,
            corner_radius=14,
            border_width=1,
            border_color=BORDER_CARD,
        )
        self.apps_scroll.pack(fill="both", expand=True)

    def _build_settings_page(self, parent: tk.Frame):
        startup_card = ctk.CTkFrame(
            parent,
            fg_color=BG_CARD,
            corner_radius=16,
            border_width=1,
            border_color=BORDER_CARD,
        )
        startup_card.pack(fill="x", pady=(4, 10))

        self.set_startup_hdr = ctk.CTkLabel(
            startup_card,
            text="",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#f1f5f9",
        )
        self.set_startup_hdr.pack(anchor="w", padx=16, pady=(12, 8))

        self.chk_autostart = ctk.CTkCheckBox(
            startup_card,
            text="",
            variable=self.autostart_var,
            corner_radius=6,
            command=self._on_autostart_toggle,
        )
        self.chk_autostart.pack(anchor="w", padx=16, pady=4)

        self.chk_autoconnect = ctk.CTkCheckBox(
            startup_card,
            text="",
            variable=self.autoconnect_var,
            corner_radius=6,
            command=self._save_state,
        )
        self.chk_autoconnect.pack(anchor="w", padx=16, pady=(4, 10))

        self.close_lbl = ctk.CTkLabel(
            startup_card,
            text="",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
        )
        self.close_lbl.pack(anchor="w", padx=16, pady=(0, 5))

        self.close_selector = ctk.CTkSegmentedButton(
            startup_card,
            values=[self._tr("close_tray"), self._tr("close_exit")],
            height=32,
            corner_radius=14,
            fg_color="#0f131d",
            unselected_color=BTN_BG,
            unselected_hover_color=BTN_HOVER,
            selected_color=ACCENT_BG,
            selected_hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._on_close_mode_change,
        )
        self.close_selector.pack(fill="x", padx=16, pady=(0, 14))

        net_card = ctk.CTkFrame(
            parent,
            fg_color=BG_CARD,
            corner_radius=16,
            border_width=1,
            border_color=BORDER_CARD,
        )
        net_card.pack(fill="x", pady=4)

        self.set_net_hdr = ctk.CTkLabel(
            net_card,
            text="",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#f1f5f9",
        )
        self.set_net_hdr.pack(anchor="w", padx=16, pady=(12, 8))

        self.chk_bypass_local = ctk.CTkCheckBox(
            net_card,
            text="",
            variable=self.bypass_local_var,
            corner_radius=6,
            command=self._on_bypass_toggle,
        )
        self.chk_bypass_local.pack(anchor="w", padx=16, pady=(2, 6))

        domain_row = tk.Frame(net_card, bg=BG_CARD)
        domain_row.pack(fill="x", padx=16, pady=(0, 10))

        self.domain_preset_menu = ctk.CTkOptionMenu(
            domain_row,
            values=[p[0] for p in DOMAIN_PRESETS],
            width=175,
            height=30,
            corner_radius=13,
            fg_color=BTN_BG,
            button_color=BTN_BORDER,
            button_hover_color="#3b4d70",
            command=self._on_domain_preset_selected,
        )
        self.domain_preset_menu.pack(side="left", padx=(0, 8))

        self.domains_entry = ctk.CTkEntry(
            domain_row,
            textvariable=self.bypass_domains_var,
            height=30,
            corner_radius=13,
            fg_color="#0f131d",
            border_color=BTN_BORDER,
        )
        self.domains_entry.pack(side="left", fill="x", expand=True)
        self.domains_entry.bind("<FocusOut>", lambda _: self._save_state())
        self.domains_entry.bind("<Return>", lambda _: self._save_state())

        self._sync_preset_dropdown()
        self._update_domain_inputs_state()

        self.chk_quic = ctk.CTkCheckBox(
            net_card,
            text="",
            variable=self.block_quic_var,
            corner_radius=6,
            command=self._save_state,
        )
        self.chk_quic.pack(anchor="w", padx=16, pady=(2, 10))

        self.open_dir_btn = ctk.CTkButton(
            net_card,
            text="",
            height=30,
            corner_radius=15,
            font=ctk.CTkFont(size=12),
            fg_color=BTN_BG,
            hover_color=BTN_HOVER,
            border_width=1,
            border_color=BTN_BORDER,
            command=self._open_appdata_folder,
        )
        self.open_dir_btn.pack(anchor="w", padx=16, pady=(0, 14))

    def _build_log_page(self, parent: tk.Frame):
        log_top = tk.Frame(parent, bg=BG_ROOT)
        log_top.pack(fill="x", pady=(4, 6))

        self.log_hdr_lbl = ctk.CTkLabel(
            log_top,
            text="",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#94a3b8",
        )
        self.log_hdr_lbl.pack(side="left")

        self.copy_log_btn = ctk.CTkButton(
            log_top,
            text="",
            height=28,
            width=128,
            corner_radius=14,
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color=BTN_BG,
            hover_color=BTN_HOVER,
            border_width=1,
            border_color=BTN_BORDER,
            command=self._copy_log,
        )
        self.copy_log_btn.pack(side="right", padx=(6, 0))

        self.clear_log_btn = ctk.CTkButton(
            log_top,
            text="",
            height=28,
            width=90,
            corner_radius=14,
            font=ctk.CTkFont(size=11),
            fg_color=BTN_BG,
            hover_color=BTN_HOVER,
            border_width=1,
            border_color=BTN_BORDER,
            command=self._clear_log,
        )
        self.clear_log_btn.pack(side="right")

        self.log_box = ctk.CTkTextbox(
            parent,
            font=ctk.CTkFont(family="Consolas", size=11),
            fg_color=BG_CARD,
            corner_radius=14,
            border_width=1,
            border_color=BORDER_CARD,
            state="disabled",
        )
        self.log_box.pack(fill="both", expand=True)

    def _apply_language(self):
        if hasattr(self, "admin_lbl"):
            self.admin_lbl.configure(text=self._tr("admin_warn"))
        if hasattr(self, "admin_btn"):
            self.admin_btn.configure(text=self._tr("admin_restart"))

        self.nav_buttons["home"].configure(text=self._tr("nav_home"))
        self.nav_buttons["apps"].configure(text=self._tr("nav_apps"))
        self.nav_buttons["settings"].configure(text=self._tr("nav_settings"))
        self.nav_buttons["log"].configure(text=self._tr("nav_log"))

        if self._is_vpn_active():
            self.status_badge.configure(
                text=self._tr("status_on"), text_color="#34d399"
            )
            self.status_pill.configure(fg_color="#064e3b", border_color="#059669")
            self.toggle_btn.configure(text=self._tr("btn_disconnect"))
        else:
            self.status_badge.configure(
                text=self._tr("status_off"), text_color="#94a3b8"
            )
            self.status_pill.configure(fg_color="#1e2433", border_color="#2a344a")
            self.toggle_btn.configure(text=self._tr("btn_connect"))

        if not self.available_profiles:
            self.profile_selector.configure(values=[self._tr("no_profiles")])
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

        dir_vals = [self._tr("mode_include"), self._tr("mode_exclude")]
        self.apps_direction_selector.configure(values=dir_vals)
        if self.routing_mode == "exclude":
            self.apps_direction_selector.set(self._tr("mode_exclude"))
        else:
            self.apps_direction_selector.set(self._tr("mode_include"))

        self.manual_entry.configure(placeholder_text=self._tr("apps_placeholder"))
        self.add_app_btn.configure(text=self._tr("add_btn"))
        self.pick_proc_btn.configure(text=self._tr("pick_proc_btn"))
        self.pick_exe_btn.configure(text=self._tr("pick_exe_btn"))

        self.set_startup_hdr.configure(text=self._tr("set_startup_hdr"))
        self.chk_autostart.configure(text=self._tr("chk_autostart"))
        self.chk_autoconnect.configure(text=self._tr("chk_autoconnect"))
        self.close_lbl.configure(text=self._tr("close_lbl"))

        close_vals = [self._tr("close_tray"), self._tr("close_exit")]
        self.close_selector.configure(values=close_vals)
        self.close_selector.set(
            self._tr("close_tray")
            if self.close_action == "tray"
            else self._tr("close_exit")
        )

        self.set_net_hdr.configure(text=self._tr("set_net_hdr"))
        self.chk_bypass_local.configure(text=self._tr("chk_bypass_local"))
        self.domains_entry.configure(
            placeholder_text=self._tr("domains_placeholder")
        )
        self.chk_quic.configure(text=self._tr("chk_quic"))
        self.open_dir_btn.configure(text=self._tr("open_dir_btn"))

        self.log_hdr_lbl.configure(text=self._tr("log_hdr"))
        self.copy_log_btn.configure(text=self._tr("copy_log_btn"))
        self.clear_log_btn.configure(text=self._tr("clear_log_btn"))

        self._refresh_apps_list()
        self._update_tray_state(self._is_vpn_active())

    def _reload_profiles_list(
        self, preferred_name: str = "", silent: bool = False
    ) -> None:
        files = sorted(
            [p.name for p in PROFILES_DIR.glob("*.conf")], key=str.lower
        )
        self.available_profiles = files

        if not files:
            self.wg_data = None
            self.profile_name = ""
            self.server_label.configure(text="")
            self.profile_selector.configure(
                values=[self._tr("no_profiles")], state="disabled"
            )
            self.profile_selector.set(self._tr("no_profiles"))
            self.del_prof_btn.configure(state="disabled")
            return

        chosen = preferred_name if preferred_name in files else files[0]
        self.profile_selector.configure(values=files, state="normal")
        self.profile_selector.set(chosen)
        self.del_prof_btn.configure(state="normal")
        self._activate_profile(chosen, silent=silent, restart_if_active=False)

    def _activate_profile(
        self, name: str, silent: bool = False, restart_if_active: bool = True
    ) -> bool:
        target = PROFILES_DIR / name
        if not target.is_file():
            return False
        try:
            raw_text = target.read_text(encoding="utf-8-sig")
            parsed = parse_wg_conf(raw_text)
            self.wg_data = parsed
            self.profile_name = name
            self.server_label.configure(
                text=f"{parsed['server']}:{parsed['server_port']}"
            )
            self._save_state()
            self._log(
                f"[GUI] Active profile: {name} ({parsed['server']}:{parsed['server_port']})"
            )
            if restart_if_active and self._is_vpn_active():
                self.stop_vpn()
                self.after(150, self.start_vpn)
            return True
        except Exception as exc:
            if not silent:
                messagebox.showerror("Config Error", f"{name}: {exc}")
            self._log(f"[ERROR] Failed to load {name}: {exc}")
            return False

    def _on_profile_selected(self, selected_name: str):
        if (
            selected_name in self.available_profiles
            and selected_name != self.profile_name
        ):
            self._activate_profile(
                selected_name, silent=False, restart_if_active=True
            )

    def _delete_current_profile(self):
        if not self.profile_name or self.profile_name not in self.available_profiles:
            return
        if not messagebox.askyesno(
            self._tr("del_prof_t"),
            self._tr("del_prof_q", name=self.profile_name),
        ):
            return
        was_active = self._is_vpn_active()
        if was_active:
            self.stop_vpn()
        try:
            (PROFILES_DIR / self.profile_name).unlink(missing_ok=True)
        except Exception:
            pass
        self._reload_profiles_list(preferred_name="", silent=True)
        self._save_state()
        if was_active and self.wg_data is not None:
            self.after(150, self.start_vpn)

    def _choose_conf(self):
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
                parse_wg_conf(raw_text)
                dest = PROFILES_DIR / src.name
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
                self.after(150, self.start_vpn)

    def _sync_preset_dropdown(self):
        cur = self.bypass_domains_var.get().strip().lower()
        for label, preset_val in DOMAIN_PRESETS:
            if preset_val is not None and preset_val.lower() == cur:
                self.domain_preset_menu.set(label)
                return
        self.domain_preset_menu.set("Custom")

    def _on_domain_preset_selected(self, label: str):
        for p_label, p_val in DOMAIN_PRESETS:
            if p_label == label:
                if p_val is not None:
                    self.bypass_domains_var.set(p_val)
                break
        self._save_state()

    def _on_bypass_toggle(self):
        self._update_domain_inputs_state()
        self._save_state()

    def _update_domain_inputs_state(self):
        st = "normal" if self.bypass_local_var.get() else "disabled"
        self.domain_preset_menu.configure(state=st)
        self.domains_entry.configure(state=st)

    def _open_appdata_folder(self):
        if IS_WIN:
            os.startfile(str(APPDATA_ROOT))
        elif IS_MAC:
            subprocess.Popen(["open", str(APPDATA_ROOT)])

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

            self.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    def _on_close_mode_change(self, selected_label: str):
        self.close_action = (
            "tray" if selected_label == self._tr("close_tray") else "exit"
        )
        self._save_state()

    def _on_home_mode_change(self, selected_label: str):
        if selected_label == self._tr("mode_exclude"):
            self.routing_mode = "exclude"
        elif selected_label == self._tr("mode_all"):
            self.routing_mode = "all"
        else:
            self.routing_mode = "include"
        self._save_state()
        self._sync_apps_direction_ui()
        self._refresh_apps_list()

    def _on_apps_tab_direction_change(self, selected_label: str):
        self.routing_mode = (
            "exclude" if selected_label == self._tr("mode_exclude") else "include"
        )
        self.mode_selector.set(selected_label)
        self._save_state()
        self._sync_apps_direction_ui()
        self._refresh_apps_list()

    def _sync_apps_direction_ui(self):
        if self.routing_mode == "exclude":
            self.apps_direction_selector.set(self._tr("mode_exclude"))
            self.apps_hint_lbl.configure(
                text=self._tr("apps_hint_exc"), text_color="#fbbf24"
            )
        elif self.routing_mode == "all":
            self.apps_hint_lbl.configure(
                text=self._tr("apps_hint_all"), text_color="#60a5fa"
            )
        else:
            self.apps_direction_selector.set(self._tr("mode_include"))
            self.apps_hint_lbl.configure(
                text=self._tr("apps_hint_inc"), text_color="#34d399"
            )

    def _display_app_label(self, raw_target: str) -> str:
        if raw_target.startswith("/"):
            return Path(raw_target).name
        return raw_target

    def _update_apps_summary(self):
        self._sync_apps_direction_ui()
        if self.routing_mode == "all":
            self.apps_summary_label.configure(
                text=self._tr("sum_all"),
                text_color="#60a5fa",
            )
            self.edit_apps_btn.configure(state="disabled")
            return

        self.edit_apps_btn.configure(state="normal")
        count = len(self.selected_apps)
        preview = ", ".join(
            self._display_app_label(x) for x in self.selected_apps[:3]
        )
        extra = f" +{count - 3}" if count > 3 else ""

        if self.routing_mode == "exclude":
            if count == 0:
                self.apps_summary_label.configure(
                    text=self._tr("sum_exc_empty"), text_color="#94a3b8"
                )
            else:
                self.apps_summary_label.configure(
                    text=self._tr("sum_exc", count=count, list=preview + extra),
                    text_color="#fbbf24",
                )
        else:
            if count == 0:
                self.apps_summary_label.configure(
                    text=self._tr("sum_inc_empty"), text_color="#f59e0b"
                )
            else:
                self.apps_summary_label.configure(
                    text=self._tr("sum_inc", count=count, list=preview + extra),
                    text_color="#cbd5e1",
                )

    def _log(self, msg: str):
        clean_msg = ANSI_ESCAPE_RE.sub("", msg).rstrip()

        def append():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", clean_msg + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")

        self.after(0, append)

    def _clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def _copy_log(self):
        text = self.log_box.get("1.0", "end").strip()
        if not text:
            return
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update()
        self._log("[GUI] Log copied to clipboard.")

    def _add_app(self, proc_name: str):
        clean = proc_name.strip()
        if not clean:
            return
        if IS_WIN and "." not in clean:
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
        if IS_MAC:
            path = filedialog.askdirectory(
                title="Select .app application",
                initialdir="/Applications",
            )
            if path:
                self._add_app(path)
        else:
            path = filedialog.askopenfilename(
                title="Select executable",
                filetypes=[("Executable", "*.exe"), ("All Files", "*.*")],
            )
            if path:
                self._add_app(Path(path).name)

    def _open_process_picker(self):
        ProcessPickerModal(
            self,
            lang=self.lang,
            already_selected=set(self.selected_apps),
            on_confirm=self._set_apps_from_modal,
        )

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
        self._update_apps_summary()
        for w in self.apps_scroll.winfo_children():
            w.destroy()

        if not self.selected_apps:
            ctk.CTkLabel(
                self.apps_scroll,
                text=self._tr("apps_empty"),
                text_color="#64748b",
            ).pack(pady=18)
            return

        is_exclude = self.routing_mode == "exclude"
        badge_text = self._tr("badge_direct") if is_exclude else self._tr("badge_vpn")
        badge_bg = "#451a03" if is_exclude else "#064e3b"
        badge_fg = "#fbbf24" if is_exclude else "#34d399"

        for app_name in self.selected_apps:
            row = ctk.CTkFrame(
                self.apps_scroll,
                fg_color="#1d2434",
                corner_radius=10,
                border_width=1,
                border_color="#283248",
            )
            row.pack(fill="x", pady=3, padx=4)

            ctk.CTkLabel(
                row,
                text=f"  {self._display_app_label(app_name)}",
                font=ctk.CTkFont(family="Consolas", size=12),
                text_color="#e2e8f0",
            ).pack(side="left", pady=5)

            ctk.CTkButton(
                row,
                text="✕",
                width=26,
                height=24,
                corner_radius=12,
                fg_color="transparent",
                hover_color="#7f1d1d",
                text_color="#94a3b8",
                command=lambda name=app_name: self._remove_app(name),
            ).pack(side="right", padx=(4, 6), pady=3)

            tag = ctk.CTkLabel(
                row,
                text=badge_text,
                font=ctk.CTkFont(size=10, weight="bold"),
                fg_color=badge_bg,
                text_color=badge_fg,
                corner_radius=8,
                width=56,
                height=20,
            )
            tag.pack(side="right", padx=4, pady=4)

    def _check_both_ips(self):
        self.ip_check_btn.configure(state="disabled")
        self._last_ip_state = ("ip_checking", {}, "#94a3b8")
        self.ip_result_label.configure(
            text=self._tr("ip_checking"), text_color="#94a3b8"
        )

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
                    state = (
                        "ip_res_on",
                        {"vpn": vpn_ip, "direct": direct_ip},
                        "#34d399",
                    )
                except Exception as exc:
                    state = (
                        "ip_res_err",
                        {"err": str(exc), "direct": direct_ip},
                        "#f87171",
                    )
            else:
                state = ("ip_res_off", {"direct": direct_ip}, "#cbd5e1")

            self._last_ip_state = state
            key, kwargs, color = state
            msg = self._tr(key, **kwargs)
            self._log(f"[CHECK] {msg}")
            self.after(
                0,
                lambda: (
                    self.ip_result_label.configure(text=msg, text_color=color),
                    self.ip_check_btn.configure(state="normal"),
                ),
            )

        threading.Thread(target=worker, daemon=True).start()

    def toggle_vpn(self):
        if self._is_vpn_active():
            self.stop_vpn()
        else:
            self.start_vpn()

    def start_vpn(self):
        if self._is_vpn_active():
            return
        if not self.wg_data:
            messagebox.showwarning(
                self._tr("err_no_conf_t"), self._tr("err_no_conf")
            )
            return
        if self.routing_mode == "include" and not self.selected_apps:
            messagebox.showwarning(
                self._tr("err_no_apps_t"), self._tr("err_no_apps")
            )
            return

        singbox_bin = find_singbox_binary()
        if not singbox_bin:
            messagebox.showerror(self._tr("err_sb_t"), self._tr("err_sb"))
            return

        self.toggle_btn.configure(text=self._tr("btn_connecting"), state="disabled")
        self.status_badge.configure(
            text=self._tr("status_starting"), text_color="#fbbf24"
        )
        self.update_idletasks()

        self._save_state()
        suffixes = parse_domain_suffixes(self.bypass_domains_var.get())

        sb_config = build_singbox_config(
            self.wg_data,
            self.selected_apps,
            routing_mode=self.routing_mode,
            block_quic=self.block_quic_var.get(),
            bypass_local=self.bypass_local_var.get(),
            bypass_suffixes=suffixes,
        )
        GENERATED_CONFIG.write_text(json.dumps(sb_config, indent=2), encoding="utf-8")

        self._log(
            f"[GUI] Starting VPN [{self.profile_name}] (mode={self.routing_mode}, apps={self.selected_apps})..."
        )

        if IS_MAC:
            try:
                MAC_CORE_LOG.write_text("", encoding="utf-8")
            except Exception:
                pass
            cmd = (
                f"{_sh_quote(singbox_bin)} run -c {_sh_quote(str(GENERATED_CONFIG))} "
                f"> {_sh_quote(str(MAC_CORE_LOG))} 2>&1 & echo $!"
            )
            ok, out = _run_mac_admin_shell(cmd)
            if not ok or not out.strip().isdigit():
                self._reset_ui_stopped()
                self._log(f"[ERROR] macOS elevation failed: {out}")
                return
            self.mac_sb_pid = int(out.strip())
            threading.Thread(target=self._tail_mac_log, daemon=True).start()
        else:
            creation_flags = subprocess.CREATE_NO_WINDOW if IS_WIN else 0
            try:
                self.proc = subprocess.Popen(
                    [singbox_bin, "run", "-c", str(GENERATED_CONFIG)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=creation_flags,
                )
            except Exception as exc:
                self._reset_ui_stopped()
                messagebox.showerror("Launch Error", str(exc))
                self._log(f"[ERROR] sing-box failed: {exc}")
                return
            threading.Thread(target=self._read_process_output, daemon=True).start()

        self.toggle_btn.configure(
            text=self._tr("btn_disconnect"),
            state="normal",
            fg_color="#dc2626",
            hover_color="#b91c1c",
            border_color="#ef4444",
        )
        self.status_badge.configure(
            text=self._tr("status_on"), text_color="#34d399"
        )
        self.status_pill.configure(fg_color="#064e3b", border_color="#059669")
        self._update_tray_state(active=True)

    def _tail_mac_log(self):
        pos = 0
        while self._is_vpn_active():
            try:
                if MAC_CORE_LOG.is_file():
                    with open(
                        MAC_CORE_LOG, "r", encoding="utf-8", errors="replace"
                    ) as f:
                        f.seek(pos)
                        chunk = f.read()
                        pos = f.tell()
                        if chunk:
                            for line in chunk.splitlines():
                                self._log(line)
            except Exception:
                pass
            time.sleep(0.35)
        self._log("[GUI] Core exited.")
        self.after(0, self._reset_ui_stopped)

    def _read_process_output(self):
        proc = self.proc
        if not proc or not proc.stdout:
            return
        for line in proc.stdout:
            self._log(line)
        code = proc.wait()
        self._log(f"[GUI] Core exited (code {code}).")
        self.after(0, self._reset_ui_stopped)

    def _reset_ui_stopped(self):
        self.toggle_btn.configure(
            text=self._tr("btn_connect"),
            state="normal",
            fg_color="#16a34a",
            hover_color="#15803d",
            border_color="#22c55e",
        )
        self.status_badge.configure(
            text=self._tr("status_off"), text_color="#94a3b8"
        )
        self.status_pill.configure(fg_color="#1e2433", border_color="#2a344a")
        self._update_tray_state(active=False)

    def stop_vpn(self):
        if IS_MAC:
            pid = self.mac_sb_pid
            if pid and self._is_vpn_active():
                self._log("[GUI] Stopping VPN...")
                _run_mac_admin_shell(f"kill -TERM {pid}")
                for _ in range(15):
                    if not self._is_vpn_active():
                        break
                    time.sleep(0.2)
            self.mac_sb_pid = None
            self._reset_ui_stopped()
            return

        if self._is_vpn_active():
            self._log("[GUI] Stopping VPN...")
            self.proc.terminate()
            try:
                self.proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
        self._reset_ui_stopped()

    def _on_close(self):
        if self.close_action == "tray" and self.tray_icon is not None:
            self.withdraw()
            if not self.tray_notified and IS_WIN:
                self.tray_notified = True
                try:
                    self.tray_icon.notify(self._tr("tray_notify"), "WG Split VPN")
                except Exception:
                    pass
        else:
            self._quit_application()

    def _quit_application(self):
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
        self.destroy()


if __name__ == "__main__":
    set_windows_app_id()
    if notify_existing_instance():
        sys.exit(0)
    if IS_WIN and not is_admin():
        elevate_silently_or_prompt()
    if IS_WIN:
        register_elevated_task()
    start_hidden = "--minimized" in sys.argv
    app = WireGuardSplitApp(start_minimized=start_hidden)
    app.mainloop()
