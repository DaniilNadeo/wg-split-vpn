import ctypes
import os
import plistlib
import shutil
import socket
import subprocess
import sys
import tkinter as tk
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw

from .config import (
    APPDATA_ROOT,
    AUTOSTART_TASK_NAME,
    BUNDLE_DIR,
    ELEVATED_TASK_NAME,
    EXE_PATH,
    IPC_PORT,
    IS_MAC,
    IS_WIN,
    MAC_PLIST_PATH,
)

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

        hwnd = int(window.winfo_id())
        parent_hwnd = user32.GetParent(ctypes.c_void_p(hwnd))
        targets = [ctypes.c_void_p(hwnd)]
        if parent_hwnd:
            targets.append(ctypes.c_void_p(parent_hwnd))
        for target in targets:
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


def _task_xml_matches_current_target(xml_text: str, target_path: Path) -> bool:
    """Проверяет, что задача WGSplitVPN_Elevated указывает именно на текущий app.py / .exe."""
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return False
    cmd_val = ""
    args_val = ""
    for elem in root.iter():
        tag = elem.tag.split("}", 1)[-1]
        if tag == "Command" and elem.text:
            cmd_val = elem.text.strip().strip('"')
        elif tag == "Arguments" and elem.text:
            args_val = elem.text.strip()
    norm_target = os.path.normcase(str(target_path.resolve())).replace("\\", "/")
    norm_cmd = os.path.normcase(cmd_val).replace("\\", "/") if cmd_val else ""
    if getattr(sys, "frozen", False):
        return norm_cmd == norm_target
    return norm_target in os.path.normcase(args_val).replace("\\", "/")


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
        q = subprocess.run(
            ["schtasks", "/Query", "/TN", ELEVATED_TASK_NAME, "/XML"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if q.returncode != 0 or not _task_xml_matches_current_target(q.stdout, EXE_PATH):
            return False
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
                return False, (
                    res.stderr or res.stdout or "Task scheduler error"
                ).strip()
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
        dot_r = max(6, int(size * 0.21))
        dot_x1 = size - dot_r * 2 - 1
        dot_y1 = size - dot_r * 2 - 1
        dot_color = "#22c55e" if active else "#ef4444"
        d.ellipse(
            [dot_x1, dot_y1, size - 1, size - 1],
            fill=dot_color,
            outline="#0b0f19",
            width=max(2, size // 24),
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


