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
from typing import Callable, Optional

import psutil
from PIL import Image, ImageDraw

from .config import (
    APPDATA_ROOT,
    AUTOSTART_TASK_NAME,
    BUNDLE_DIR,
    CORE_PID_FILE,
    ELEVATED_TASK_NAME,
    EXE_PATH,
    GENERATED_CONFIG,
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


_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_JOB_OBJECT_EXTENDED_LIMIT_INFO_CLASS = 9
_PROCESS_TERMINATE = 0x0001
_PROCESS_SET_QUOTA = 0x0100

_CONSOLE_CTRL_HANDLER_REF = None


if IS_WIN:
    from ctypes import wintypes

    class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_uint64),
            ("WriteOperationCount", ctypes.c_uint64),
            ("OtherOperationCount", ctypes.c_uint64),
            ("ReadTransferCount", ctypes.c_uint64),
            ("WriteTransferCount", ctypes.c_uint64),
            ("OtherTransferCount", ctypes.c_uint64),
        ]

    class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", _IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _kernel32 = ctypes.windll.kernel32
    _kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
    ]
    _kernel32.SetInformationJobObject.restype = wintypes.BOOL
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL

    _CTRL_HANDLER_FUNC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
    _kernel32.SetConsoleCtrlHandler.argtypes = [_CTRL_HANDLER_FUNC, wintypes.BOOL]
    _kernel32.SetConsoleCtrlHandler.restype = wintypes.BOOL


def create_kill_on_close_job() -> Optional[int]:
    """Создаёт Windows Job Object с флагом KILL_ON_JOB_CLOSE для привязки sing-box.exe."""
    if not IS_WIN:
        return None
    try:
        job = _kernel32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = _kernel32.SetInformationJobObject(
            job,
            _JOB_OBJECT_EXTENDED_LIMIT_INFO_CLASS,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not ok:
            _kernel32.CloseHandle(job)
            return None
        return int(job)
    except Exception:
        return None


def assign_pid_to_job(job_handle: Optional[int], pid: int) -> bool:
    """Привязывает дочерний процесс по PID к Job Object."""
    if not IS_WIN or not job_handle or not pid:
        return False
    proc_handle = None
    try:
        proc_handle = _kernel32.OpenProcess(
            _PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, int(pid)
        )
        if not proc_handle:
            return False
        return bool(_kernel32.AssignProcessToJobObject(job_handle, proc_handle))
    except Exception:
        return False
    finally:
        if proc_handle:
            try:
                _kernel32.CloseHandle(proc_handle)
            except Exception:
                pass


def close_job_handle(job_handle: Optional[int]) -> None:
    """Закрывает дескриптор Job Object (Windows автоматически завершит оставшиеся процессы в нём)."""
    if not IS_WIN or not job_handle:
        return
    try:
        _kernel32.CloseHandle(job_handle)
    except Exception:
        pass


def register_windows_console_handler(callback: Callable[[int], bool]) -> bool:
    """Регистрирует обработчик закрытия консоли / Ctrl+C / завершения сессии Windows."""
    global _CONSOLE_CTRL_HANDLER_REF
    if not IS_WIN:
        return False
    try:
        unregister_windows_console_handler()
        cb = _CTRL_HANDLER_FUNC(lambda ctrl_type: bool(callback(int(ctrl_type))))
        if _kernel32.SetConsoleCtrlHandler(cb, True):
            _CONSOLE_CTRL_HANDLER_REF = cb
            return True
        return False
    except Exception:
        return False


def unregister_windows_console_handler() -> None:
    """Снимает ранее зарегистрированный обработчик консольных событий Windows."""
    global _CONSOLE_CTRL_HANDLER_REF
    if not IS_WIN or _CONSOLE_CTRL_HANDLER_REF is None:
        return
    cb = _CONSOLE_CTRL_HANDLER_REF
    _CONSOLE_CTRL_HANDLER_REF = None
    try:
        _kernel32.SetConsoleCtrlHandler(cb, False)
    except Exception:
        pass


def save_core_pid(pid: int) -> None:
    """Сохраняет PID запущенного sing-box в файл для адресной очистки при перезапуске/краше."""
    try:
        CORE_PID_FILE.parent.mkdir(parents=True, exist_ok=True)
        CORE_PID_FILE.write_text(f"{int(pid)}\n", encoding="utf-8")
    except Exception:
        pass


def read_core_pid() -> Optional[int]:
    """Читает PID из CORE_PID_FILE."""
    try:
        if not CORE_PID_FILE.is_file():
            return None
        raw = CORE_PID_FILE.read_text(encoding="utf-8").strip()
        if raw.isdigit():
            val = int(raw)
            return val if val > 0 else None
    except Exception:
        pass
    return None


def clear_core_pid(expected_pid: Optional[int] = None) -> None:
    """Удаляет CORE_PID_FILE (если задан expected_pid — только при совпадении)."""
    try:
        if expected_pid is not None:
            cur = read_core_pid()
            if cur is not None and cur != expected_pid:
                return
        CORE_PID_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def _norm_path_cmp(raw: str) -> str:
    return os.path.normcase(str(raw).strip().strip('"')).replace("\\", "/")


def _is_managed_singbox_process(
    proc: psutil.Process, target_cfg_paths: set[str]
) -> bool:
    """Проверяет, что процесс — это именно наш sing-box, запущенный с singbox_runtime.json."""
    try:
        info = proc.info if hasattr(proc, "info") and isinstance(proc.info, dict) else {}
        name = (info.get("name") or "").strip().lower()
        cmdline = info.get("cmdline")
        if not name:
            try:
                name = proc.name().strip().lower()
            except Exception:
                name = ""
        if cmdline is None:
            try:
                cmdline = proc.cmdline()
            except Exception:
                cmdline = []
        is_sb_name = name in ("sing-box", "sing-box.exe")
        if not is_sb_name and cmdline:
            exe_base = os.path.basename(_norm_path_cmp(cmdline[0])).lower()
            is_sb_name = exe_base in ("sing-box", "sing-box.exe")
        if not is_sb_name or not cmdline:
            return False

        for arg in cmdline[1:]:
            if not arg or arg.startswith("-"):
                continue
            norm_arg = _norm_path_cmp(arg)
            if norm_arg in target_cfg_paths:
                return True
            if norm_arg.endswith(".json"):
                try:
                    resolved = _norm_path_cmp(str(Path(arg).resolve()))
                    if resolved in target_cfg_paths:
                        return True
                except Exception:
                    pass
        return False
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return False
    except Exception:
        return False


def terminate_managed_singbox(
    exclude_pid: Optional[int] = None,
    timeout: float = 2.5,
) -> int:
    """Завершает только экземпляры sing-box, запущенные с конфигом WG Split VPN."""
    target_cfg_paths = {_norm_path_cmp(str(GENERATED_CONFIG))}
    try:
        target_cfg_paths.add(_norm_path_cmp(str(GENERATED_CONFIG.resolve())))
    except Exception:
        pass

    candidates: dict[int, psutil.Process] = {}

    saved_pid = read_core_pid()
    if saved_pid and saved_pid != exclude_pid:
        try:
            proc = psutil.Process(saved_pid)
            if _is_managed_singbox_process(proc, target_cfg_paths):
                candidates[saved_pid] = proc
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass

    try:
        for proc in psutil.process_iter(["pid", "name", "cmdline"]):
            pid = proc.info.get("pid")
            if not pid or pid == exclude_pid or pid in candidates:
                continue
            if _is_managed_singbox_process(proc, target_cfg_paths):
                candidates[pid] = proc
    except Exception:
        pass

    if not candidates:
        if exclude_pid is None:
            clear_core_pid()
        return 0

    targets: dict[int, psutil.Process] = {}
    for proc in candidates.values():
        targets[proc.pid] = proc
        try:
            for child in proc.children(recursive=True):
                if child.pid != exclude_pid:
                    targets[child.pid] = child
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass

    procs_to_stop = list(targets.values())
    for proc in procs_to_stop:
        try:
            proc.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass

    _, alive = psutil.wait_procs(procs_to_stop, timeout=max(0.2, timeout))
    if alive:
        for proc in alive:
            try:
                proc.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                pass
        psutil.wait_procs(alive, timeout=1.0)

    if exclude_pid is None:
        clear_core_pid()
    elif saved_pid and saved_pid != exclude_pid and saved_pid in candidates:
        clear_core_pid(expected_pid=saved_pid)

    return len(candidates)
