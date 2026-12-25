# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors

from __future__ import annotations

import fcntl
import os
import secrets
import selectors
import signal
import struct
import subprocess
import termios
import threading
import time
from contextlib import suppress
from pathlib import Path

from pcc.terminal.conpty import ConPtyError


def _parents() -> dict[int, int]:
    table: dict[int, int] = {}
    if Path("/proc/self/stat").exists():
        for entry in Path("/proc").iterdir():
            if entry.name.isdigit():
                with suppress(OSError, ValueError, IndexError):
                    stat = (entry / "stat").read_text("utf-8", "replace")
                    table[int(entry.name)] = int(stat.rpartition(")")[2].split()[1])
        return table
    out = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                         timeout=5, check=False).stdout
    for line in out.splitlines():
        pid, parent = line.split()
        table[int(pid)] = int(parent)
    return table


def _set_size(fd: int, cols: int, rows: int) -> None:
    size = struct.pack("HHHH", max(1, min(rows, 1000)), max(1, min(cols, 1000)), 0, 0)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, size)


def _take_terminal() -> None:
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


class UnixPty:
    def __init__(self, argv: list[str], *, cwd: str | None, env: dict[str, str], cols: int, rows: int) -> None:
        if not argv:
            raise ConPtyError("Çalıştırılacak komut boş")
        self._lock = threading.Lock()
        self._read_lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._closed = False
        self._ended = threading.Event()
        self._exit_code: int | None = None
        self.cols, self.rows = cols, rows
        self._marker = f"DEVKUBBE_TERMINAL={secrets.token_hex(16)}"
        fds: list[int] = []
        try:
            fds += os.openpty()
            fds += os.pipe()
        except OSError as exc:
            for fd in fds:
                os.close(fd)
            raise ConPtyError(f"Sahte terminal açılamadı ({exc.strerror})") from exc
        self._master, slave, self._wake_read, self._wake_write = fds
        try:
            mode = termios.tcgetattr(slave)
            mode[0] |= termios.IUTF8
            termios.tcsetattr(slave, termios.TCSANOW, mode)
            _set_size(slave, cols, rows)
            os.set_blocking(self._master, False)
            self._process = subprocess.Popen(
                argv, stdin=slave, stdout=slave, stderr=slave, cwd=cwd, start_new_session=True,
                env=env | dict([self._marker.split("=")]), preexec_fn=_take_terminal)
        except (OSError, ValueError, subprocess.SubprocessError, termios.error) as exc:
            for fd in (self._master, self._wake_read, self._wake_write):
                os.close(fd)
            reason = getattr(exc, "strerror", None) or str(exc)
            raise ConPtyError(f"Komut başlatılamadı: {argv[0]} ({reason})") from exc
        finally:
            os.close(slave)
        self.pid = self._process.pid

    def _ready(self, event: int) -> bool:
        with selectors.DefaultSelector() as selector:
            selector.register(self._master, event)
            if not self._ended.is_set():
                selector.register(self._wake_read, selectors.EVENT_READ)
            timeout = 0 if self._ended.is_set() else None
            return any(key.fd == self._master for key, _ in selector.select(timeout))

    def read(self, size: int = 65536) -> bytes:
        with self._read_lock:
            while not self._closed:
                ended = self._ended.is_set()
                if self._ready(selectors.EVENT_READ):
                    try:
                        return os.read(self._master, size)
                    except BlockingIOError:
                        continue
                    except OSError:
                        return b""
                if ended:
                    return b""
        return b""

    def write(self, data: bytes) -> None:
        view = memoryview(data)
        with self._write_lock:
            while view and not self._ended.is_set():
                try:
                    view = view[os.write(self._master, view[:16384]):]
                except BlockingIOError:
                    self._ready(selectors.EVENT_WRITE)
                    time.sleep(0.005)
                except OSError:
                    return

    def resize(self, cols: int, rows: int) -> None:
        with self._lock:
            if self._closed:
                return
            with suppress(OSError):
                _set_size(self._master, cols, rows)
                self.cols, self.rows = cols, rows

    def _poll(self, options: int) -> bool:
        with self._lock:
            if self._exit_code is not None:
                return True
        try:
            result = os.waitid(os.P_PID, self.pid, os.WEXITED | os.WNOWAIT | options)
        except ChildProcessError:
            return True
        if result is None:
            return False
        with self._lock:
            self._exit_code = result.si_status if result.si_code == os.CLD_EXITED else -result.si_status
        return True

    def wait(self, timeout_ms: int | None = None) -> bool:
        if timeout_ms is None:
            return self._poll(0)
        deadline = time.monotonic() + timeout_ms / 1000
        while not self._poll(os.WNOHANG):
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.01)
        return True

    def alive(self) -> bool:
        return not self.wait(0)

    def exit_code(self) -> int | None:
        self.wait(0)
        return self._exit_code

    def _started(self, pid: int) -> bool:
        if os.getsid(pid) == self.pid:
            return True
        return self._marker.encode() in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")

    def _members(self) -> set[int]:
        parents = _parents()
        members = set()
        for pid in parents:
            with suppress(OSError):
                if self._started(pid):
                    members.add(pid)
        grown = True
        while grown:
            children = {pid for pid, parent in parents.items() if parent in members} - members
            members |= children
            grown = bool(children)
        return members

    def terminate(self) -> None:
        with self._lock:
            if self._closed:
                return
            frozen: set[int] = set()
            for _ in range(10):
                try:
                    members = self._members()
                except (OSError, ValueError, subprocess.SubprocessError):
                    members = frozen | {self.pid}
                found = members - frozen
                if not found:
                    break
                for pid in sorted(found, key=lambda pid: pid != self.pid):
                    with suppress(OSError):
                        os.kill(pid, signal.SIGSTOP)
                        frozen.add(pid)
            for pid in frozen:
                with suppress(OSError):
                    os.kill(pid, signal.SIGKILL if pid in members else signal.SIGCONT)

    def close_console(self) -> None:
        self.terminate()
        with self._lock:
            if not self._ended.is_set():
                self._ended.set()
                os.write(self._wake_write, b"x")

    def close(self) -> None:
        self.close_console()
        with self._lock:
            if self._closed:
                return
            self._closed = True
        with self._read_lock, self._write_lock:
            for fd in (self._master, self._wake_read, self._wake_write):
                os.close(fd)
        self._process.wait()
