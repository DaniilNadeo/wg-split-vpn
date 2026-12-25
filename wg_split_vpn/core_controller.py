import collections
import os
import subprocess
import threading
import time
from typing import Callable, Optional

from . import config as cfg
from .platform_utils import (
    _run_mac_admin_shell,
    _sh_quote,
    assign_pid_to_job,
    clear_core_pid,
    close_job_handle,
    create_kill_on_close_job,
    save_core_pid,
    terminate_managed_singbox,
)


def extract_error_line(lines: list[str], code: int) -> str:
    for line in reversed(lines):
        if any(k in line.lower() for k in ("fatal", "error", "bind:", "permission", "failed", "invalid")):
            return cfg.ANSI_ESCAPE_RE.sub("", line).strip()[:110]
    for line in reversed(lines):
        clean = cfg.ANSI_ESCAPE_RE.sub("", line).strip()
        if clean:
            return clean[:110]
    return f"exit code {code}"


def is_pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except ProcessLookupError:
        return False
    except Exception:
        return False


def flush_system_dns() -> None:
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


class SingBoxController:
    """Управление жизненным циклом процесса sing-box (Windows & macOS)."""

    def __init__(
        self,
        on_log: Callable[[str], None],
        on_connected: Callable[[int], None],
        on_cancelled: Callable[[int], None],
        on_start_failed: Callable[[int, str], None],
        on_exited: Callable[[int, int, list[str], bool, bool], None],
    ):
        self._on_log = on_log
        self._on_connected = on_connected
        self._on_cancelled = on_cancelled
        self._on_start_failed = on_start_failed
        self._on_exited = on_exited

        self.proc: Optional[subprocess.Popen] = None
        self.mac_sb_pid: Optional[int] = None
        self._session_id: int = 0
        self._stopping_session_id: int = -1
        self._is_starting: bool = False
        self._is_closing: bool = False
        self._exit_cleanup_done: bool = False

        self._core_lock = threading.Lock()
        self._spawn_lock = threading.Lock()
        self._core_log_lock = threading.Lock()
        self._job_handle: Optional[int] = create_kill_on_close_job()

    @property
    def is_starting(self) -> bool:
        with self._core_lock:
            return self._is_starting

    @property
    def session_id(self) -> int:
        with self._core_lock:
            return self._session_id

    def is_active(self) -> bool:
        if cfg.IS_MAC:
            with self._core_lock:
                pid = self.mac_sb_pid
            if not pid:
                return False
            if is_pid_alive(pid):
                return True
            with self._core_lock:
                if self.mac_sb_pid == pid:
                    self.mac_sb_pid = None
            return False
        with self._core_lock:
            proc = self.proc
        return bool(proc is not None and proc.poll() is None)

    def is_session_cancelled(self, session_id: int) -> bool:
        return (
            self._is_closing
            or session_id != self._session_id
            or session_id == self._stopping_session_id
        )

    def mark_started(self, session_id: int) -> bool:
        with self._core_lock:
            if self.is_session_cancelled(session_id):
                return False
            self._is_starting = False
            return True

    def clear_starting_if_current(self, session_id: int) -> bool:
        with self._core_lock:
            if session_id != self._session_id:
                return False
            self._is_starting = False
            return True

    def start(
        self,
        singbox_bin: str,
        config_path_str: str,
        profile_name: str,
        routing_mode: str,
        apps_count: int,
        domains_count: int,
    ) -> Optional[int]:
        if self._is_closing or self.is_active():
            return None
        with self._core_lock:
            if self._is_starting:
                return None
            self._session_id += 1
            session_id = self._session_id
            self._is_starting = True

        self._write_core_log_header(session_id, profile_name, routing_mode, apps_count, domains_count)
        start_msg = (
            f"[GUI] Starting VPN [{profile_name}] "
            f"(mode={routing_mode}, apps={apps_count}, domains={domains_count})..."
        )
        self._on_log(start_msg)
        self._append_core_log_text(session_id, start_msg)

        threading.Thread(
            target=self._start_worker,
            args=(singbox_bin, config_path_str, session_id),
            daemon=True,
            name=f"CoreStart-{session_id}",
        ).start()
        return session_id

    def stop(self) -> None:
        with self._core_lock:
            self._stopping_session_id = self._session_id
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
            if mac_pid and is_pid_alive(mac_pid):
                self._on_log("[GUI] Stopping VPN...")
                self._stop_mac_pid_safely(mac_pid)
            else:
                clear_core_pid(expected_pid=mac_pid)
            with self._core_lock:
                if self.mac_sb_pid == mac_pid:
                    self.mac_sb_pid = None
            flush_system_dns()
            return

        if proc is not None and proc.poll() is None:
            self._on_log("[GUI] Stopping VPN...")
        self._terminate_popen_safely(proc, timeout=3.0)
        try:
            terminate_managed_singbox(timeout=2.0)
        except Exception:
            pass
        flush_system_dns()

    def cleanup_sync(self, for_exit: bool = True, timeout: float = 2.5) -> None:
        if for_exit:
            self._is_closing = True
        with self._core_lock:
            self._stopping_session_id = self._session_id
            self._is_starting = False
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

    def needs_exit_cleanup(self) -> bool:
        with self._core_lock:
            return (not self._exit_cleanup_done) or (
                self.proc is not None or self.mac_sb_pid is not None or self._job_handle is not None
            )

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
        if is_pid_alive(mac_pid):
            _run_mac_admin_shell(f"kill -TERM {int(mac_pid)}")
            for _ in range(15):
                if not is_pid_alive(mac_pid):
                    break
                time.sleep(0.2)
        if is_pid_alive(mac_pid):
            _run_mac_admin_shell(f"kill -KILL {int(mac_pid)}")
            for _ in range(5):
                if not is_pid_alive(mac_pid):
                    break
                time.sleep(0.2)
        clear_core_pid(expected_pid=mac_pid)

    def _write_core_log_header(
        self, session_id: int, profile_name: str, routing_mode: str, apps_count: int, domains_count: int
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
                if session_id != self._session_id:
                    return
                with open(cfg.CORE_LOG_FILE, "a", encoding="utf-8", errors="replace") as fp:
                    fp.write(clean + "\n")
        except Exception:
            pass

    def _start_worker(self, singbox_bin: str, config_path_str: str, session_id: int) -> None:
        check_flags = subprocess.CREATE_NO_WINDOW if cfg.IS_WIN else 0
        try:
            chk = subprocess.run(
                [singbox_bin, "check", "-c", config_path_str],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=10, creationflags=check_flags,
            )
        except subprocess.TimeoutExpired:
            err_msg = "sing-box check timed out (10s)"
            self._on_log(f"[ERROR] {err_msg}")
            self._append_core_log_text(session_id, f"[ERROR] {err_msg}")
            self._on_start_failed(session_id, err_msg)
            return
        except Exception as exc:
            err_msg = f"sing-box check failed: {exc}"
            self._on_log(f"[ERROR] {err_msg}")
            self._append_core_log_text(session_id, f"[ERROR] {err_msg}")
            self._on_start_failed(session_id, err_msg)
            return

        if self.is_session_cancelled(session_id):
            self._on_cancelled(session_id)
            return

        if chk.returncode != 0:
            raw_out = "\n".join(p for p in (chk.stdout, chk.stderr) if p and p.strip()).strip()
            if not raw_out:
                raw_out = f"exit code {chk.returncode}"
            self._on_log(f"[ERROR] Config validation failed (code {chk.returncode}):")
            self._append_core_log_text(session_id, f"[ERROR] sing-box check failed (code {chk.returncode}):")
            for line in raw_out.splitlines():
                self._on_log(line)
                self._append_core_log_text(session_id, line)
            self._on_start_failed(session_id, extract_error_line(raw_out.splitlines(), chk.returncode))
            return

        check_ok_msg = "[GUI] Config check passed."
        self._on_log(check_ok_msg)
        self._append_core_log_text(session_id, check_ok_msg)

        if cfg.IS_MAC:
            self._start_mac(singbox_bin, config_path_str, session_id)
            return

        try:
            cleaned = terminate_managed_singbox(timeout=2.0)
            if cleaned:
                stale_msg = f"[GUI] Stopped {cleaned} stale sing-box process(es)."
                self._on_log(stale_msg)
                self._append_core_log_text(session_id, stale_msg)
        except Exception:
            pass

        flags = subprocess.CREATE_NO_WINDOW if cfg.IS_WIN else 0
        proc = None
        launch_err = None
        with self._spawn_lock:
            if self.is_session_cancelled(session_id):
                self._on_cancelled(session_id)
                return
            try:
                proc = subprocess.Popen(
                    [singbox_bin, "run", "-c", config_path_str],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace", creationflags=flags,
                )
                with self._core_lock:
                    cancelled = self.is_session_cancelled(session_id)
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
            self._on_log(f"[ERROR] {err_msg}")
            self._append_core_log_text(session_id, f"[ERROR] {err_msg}")
            self._on_start_failed(session_id, err_msg)
            return
        if cancelled and proc is not None:
            self._terminate_popen_safely(proc, timeout=2.0)
            self._on_cancelled(session_id)
            return

        threading.Thread(target=self._read_process_output, args=(proc, session_id), daemon=True).start()

        for _ in range(10):
            if self.is_session_cancelled(session_id) or proc.poll() is not None:
                return
            time.sleep(0.1)

        if self.is_session_cancelled(session_id):
            return
        flush_system_dns()
        self._on_connected(session_id)

    def _start_mac(self, singbox_bin: str, config_path_str: str, session_id: int) -> None:
        try:
            cfg.MAC_CORE_LOG.write_text("", encoding="utf-8")
        except Exception:
            pass
        if self.is_session_cancelled(session_id):
            self._on_cancelled(session_id)
            return
        cmd = (
            f"{_sh_quote(singbox_bin)} run -c {_sh_quote(config_path_str)} "
            f"> {_sh_quote(str(cfg.MAC_CORE_LOG))} 2>&1 & echo $!"
        )
        ok, out = _run_mac_admin_shell(cmd)
        if not ok or not out.strip().isdigit():
            err = (out or "Authorization cancelled").strip()
            self._on_log(f"[ERROR] macOS elevation failed: {err}")
            self._on_start_failed(session_id, err)
            return
        mac_pid = int(out.strip())
        with self._core_lock:
            cancelled = self.is_session_cancelled(session_id)
            if not cancelled:
                self.mac_sb_pid = mac_pid
                save_core_pid(mac_pid)
        if cancelled:
            self._stop_mac_pid_safely(mac_pid)
            self._on_cancelled(session_id)
            return

        threading.Thread(target=self._tail_mac_log, args=(mac_pid, session_id), daemon=True).start()
        for _ in range(10):
            if self.is_session_cancelled(session_id) or not is_pid_alive(mac_pid):
                return
            time.sleep(0.1)
        if self.is_session_cancelled(session_id):
            return
        flush_system_dns()
        self._on_connected(session_id)

    def _read_mac_log_chunk(self, pos: int, recent: collections.deque[str]) -> int:
        try:
            if cfg.MAC_CORE_LOG.is_file():
                with open(cfg.MAC_CORE_LOG, "r", encoding="utf-8", errors="replace") as f:
                    f.seek(pos)
                    chunk = f.read()
                    pos = f.tell()
                    for line in chunk.splitlines():
                        recent.append(line)
                        self._on_log(line)
        except Exception:
            pass
        return pos

    def _tail_mac_log(self, pid: int, session_id: int) -> None:
        pos = 0
        recent: collections.deque[str] = collections.deque(maxlen=25)
        while not self._is_closing and self.mac_sb_pid == pid:
            if not is_pid_alive(pid):
                break
            pos = self._read_mac_log_chunk(pos, recent)
            time.sleep(0.35)
        self._read_mac_log_chunk(pos, recent)
        self._on_log("[GUI] Core exited.")
        self._handle_process_exit(None, session_id, 0, list(recent))

    def _read_process_output(self, proc: subprocess.Popen, session_id: int) -> None:
        recent: collections.deque[str] = collections.deque(maxlen=25)
        log_fp = None
        if not cfg.IS_MAC:
            try:
                log_fp = open(cfg.CORE_LOG_FILE, "a", encoding="utf-8", errors="replace", buffering=1)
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
                                if session_id == self._session_id:
                                    log_fp.write(clean_line + "\n")
                        except Exception:
                            pass
                    self._on_log(line)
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
                    if session_id == self._session_id:
                        log_fp.write(exit_msg + "\n")
            except Exception:
                pass
            finally:
                try:
                    log_fp.close()
                except Exception:
                    pass
        self._on_log(exit_msg)
        self._handle_process_exit(proc, session_id, code, list(recent))

    def _handle_process_exit(
        self, proc: Optional[subprocess.Popen], session_id: int, code: int, recent_lines: list[str]
    ) -> None:
        if self._is_closing:
            return
        with self._core_lock:
            if session_id != self._session_id:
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
        self._on_exited(session_id, code, recent_lines, was_starting, was_expected)
