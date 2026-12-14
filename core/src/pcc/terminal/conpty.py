# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Windows ConPTY (sahte konsol) sarmalayıcısı — yalnız ctypes, dış paket yok.

Neden ctypes: pywinpty'nin yerel DLL'leri PyInstaller paketine ayrıca taşınmalı; ConPTY'nin gerektirdiği
altı Win32 çağrısı tek dosyada, paket içeriğini değiştirmeden yazılabilir.

Süreç ağacı bir Job nesnesine konur (`KILL_ON_JOB_CLOSE`): oturum kapatılınca ya da çekirdek (DevKubbe) kapanınca
kabuğun başlattığı her alt süreç (node, git, claude…) birlikte ölür; arkada artık süreç kalmaz.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading
from ctypes import wintypes

IS_WINDOWS = sys.platform == "win32"

# --- sabitler ---------------------------------------------------------------------------------------
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
CREATE_UNICODE_ENVIRONMENT = 0x00000400
PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
STARTF_USESTDHANDLES = 0x00000100
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 0x102
INFINITE = 0xFFFFFFFF
STILL_ACTIVE = 259
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JobObjectExtendedLimitInformation = 9
ERROR_BROKEN_PIPE = 109


class ConPtyError(RuntimeError):
    """Sahte konsol açılamadı (Windows sürümü eski, komut bulunamadı vb.)."""


if IS_WINDOWS:

    class COORD(ctypes.Structure):
        _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

    class STARTUPINFOW(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
            ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
            ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
            ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
            ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD), ("lpReserved2", ctypes.c_void_p),
            ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE),
        ]

    class STARTUPINFOEXW(ctypes.Structure):
        _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                    ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD),
        ]

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION), ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _HANDLE = wintypes.HANDLE

    _k32.CreatePipe.argtypes = [ctypes.POINTER(_HANDLE), ctypes.POINTER(_HANDLE), ctypes.c_void_p, wintypes.DWORD]
    _k32.CreatePipe.restype = wintypes.BOOL
    _k32.CreatePseudoConsole.argtypes = [COORD, _HANDLE, _HANDLE, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
    _k32.CreatePseudoConsole.restype = ctypes.c_long
    _k32.ResizePseudoConsole.argtypes = [ctypes.c_void_p, COORD]
    _k32.ResizePseudoConsole.restype = ctypes.c_long
    _k32.ClosePseudoConsole.argtypes = [ctypes.c_void_p]
    _k32.ClosePseudoConsole.restype = None
    _k32.InitializeProcThreadAttributeList.argtypes = [
        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_size_t)]
    _k32.InitializeProcThreadAttributeList.restype = wintypes.BOOL
    _k32.UpdateProcThreadAttribute.argtypes = [
        ctypes.c_void_p, wintypes.DWORD, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
        ctypes.c_void_p, ctypes.c_void_p]
    _k32.UpdateProcThreadAttribute.restype = wintypes.BOOL
    _k32.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
    _k32.DeleteProcThreadAttributeList.restype = None
    _k32.CreateProcessW.argtypes = [
        wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD,
        ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(STARTUPINFOEXW), ctypes.POINTER(PROCESS_INFORMATION)]
    _k32.CreateProcessW.restype = wintypes.BOOL
    _k32.ReadFile.argtypes = [
        _HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    _k32.ReadFile.restype = wintypes.BOOL
    _k32.WriteFile.argtypes = [
        _HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    _k32.WriteFile.restype = wintypes.BOOL
    _k32.CloseHandle.argtypes = [_HANDLE]
    _k32.CloseHandle.restype = wintypes.BOOL
    _k32.WaitForSingleObject.argtypes = [_HANDLE, wintypes.DWORD]
    _k32.WaitForSingleObject.restype = wintypes.DWORD
    _k32.GetExitCodeProcess.argtypes = [_HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _k32.GetExitCodeProcess.restype = wintypes.BOOL
    _k32.TerminateProcess.argtypes = [_HANDLE, wintypes.UINT]
    _k32.TerminateProcess.restype = wintypes.BOOL
    _k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _k32.CreateJobObjectW.restype = _HANDLE
    _k32.SetInformationJobObject.argtypes = [_HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _k32.SetInformationJobObject.restype = wintypes.BOOL
    _k32.AssignProcessToJobObject.argtypes = [_HANDLE, _HANDLE]
    _k32.AssignProcessToJobObject.restype = wintypes.BOOL
    _k32.TerminateJobObject.argtypes = [_HANDLE, wintypes.UINT]
    _k32.TerminateJobObject.restype = wintypes.BOOL


def _coord(cols: int, rows: int) -> COORD:
    return COORD(max(1, min(cols, 1000)), max(1, min(rows, 1000)))


def _env_block(env: dict[str, str]) -> ctypes.Array:
    """CREATE_UNICODE_ENVIRONMENT bloğu: `ad=değer\\0` ... `\\0\\0` (adlara göre sıralı, Windows'un istediği gibi)."""
    items = sorted(env.items(), key=lambda kv: kv[0].upper())
    text = "".join(f"{k}={v}\0" for k, v in items if k and "=" not in k and "\0" not in v) + "\0"
    return ctypes.create_unicode_buffer(text, len(text))


def quote_arg(arg: str) -> str:
    """Windows komut satırı için tek bağımsız değişkeni tırnaklar (CommandLineToArgvW kuralları)."""
    return subprocess.list2cmdline([arg])


class ConPty:
    """Tek bir sahte konsol + içinde çalışan süreç. Okuma engelleyicidir (ayrı iş parçacığından çağrılır)."""

    def __init__(self, argv: list[str], *, cwd: str | None, env: dict[str, str], cols: int, rows: int) -> None:
        if not IS_WINDOWS:
            raise ConPtyError("Terminal yalnız Windows'ta desteklenir")
        if not argv:
            raise ConPtyError("Çalıştırılacak komut boş")
        self._lock = threading.Lock()
        self._closed = False
        self._hpc = ctypes.c_void_p()
        self._in_write = _HANDLE()
        self._out_read = _HANDLE()
        self._process = _HANDLE()
        self._job = _HANDLE()
        self.pid = 0
        self.cols, self.rows = cols, rows
        in_read, out_write = _HANDLE(), _HANDLE()
        if not _k32.CreatePipe(ctypes.byref(in_read), ctypes.byref(self._in_write), None, 0) or \
                not _k32.CreatePipe(ctypes.byref(self._out_read), ctypes.byref(out_write), None, 0):
            raise ConPtyError(f"Boru açılamadı (hata {ctypes.get_last_error()})")
        try:
            hr = _k32.CreatePseudoConsole(_coord(cols, rows), in_read, out_write, 0, ctypes.byref(self._hpc))
            if hr != 0:
                raise ConPtyError("Sahte konsol açılamadı (Windows 10 1809 ya da daha yenisi gerekir)")
        finally:
            # ConPTY uçları kendi kopyalar; bizdeki uçlar kapatılır.
            _k32.CloseHandle(in_read)
            _k32.CloseHandle(out_write)
        try:
            self._spawn(argv, cwd, env)
        except Exception:
            self.close()
            raise

    # --- başlatma -------------------------------------------------------------------------------------
    def _spawn(self, argv: list[str], cwd: str | None, env: dict[str, str]) -> None:
        size = ctypes.c_size_t()
        _k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
        attrs = ctypes.create_string_buffer(size.value)
        if not _k32.InitializeProcThreadAttributeList(attrs, 1, 0, ctypes.byref(size)):
            raise ConPtyError(f"Öznitelik listesi hazırlanamadı (hata {ctypes.get_last_error()})")
        try:
            if not _k32.UpdateProcThreadAttribute(
                    attrs, 0, PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE, self._hpc, ctypes.sizeof(ctypes.c_void_p),
                    None, None):
                raise ConPtyError(f"Sahte konsol sürece bağlanamadı (hata {ctypes.get_last_error()})")
            si = STARTUPINFOEXW()
            si.StartupInfo.cb = ctypes.sizeof(STARTUPINFOEXW)
            si.lpAttributeList = ctypes.cast(attrs, ctypes.c_void_p)
            # Üst sürecin standart tutamakları (yönlendirilmiş stdout/stderr) çocuğa geçmesin: çıktı yalnız sahte
            # konsola gitmeli. STARTF_USESTDHANDLES + boş tutamaklar bunu sağlar.
            si.StartupInfo.dwFlags = STARTF_USESTDHANDLES
            pi = PROCESS_INFORMATION()
            cmdline = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv), 32768)
            env_buf = _env_block(env)
            ok = _k32.CreateProcessW(
                None, cmdline, None, None, False, EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT,
                ctypes.cast(env_buf, ctypes.c_void_p), cwd, ctypes.byref(si), ctypes.byref(pi))
            if not ok:
                code = ctypes.get_last_error()
                raise ConPtyError(f"Komut başlatılamadı: {argv[0]} (hata {code}: {ctypes.FormatError(code).strip()})")
        finally:
            _k32.DeleteProcThreadAttributeList(attrs)
        self._process = pi.hProcess
        self.pid = int(pi.dwProcessId)
        _k32.CloseHandle(pi.hThread)
        self._assign_job()

    def _assign_job(self) -> None:
        """Süreci kendi Job nesnesine koyar; başarısız olursa (iç içe Job kısıtı) yalnız kabuk öldürülebilir."""
        job = _k32.CreateJobObjectW(None, None)
        if not job:
            return
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        configured = _k32.SetInformationJobObject(
            job, JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info))
        if configured and _k32.AssignProcessToJobObject(job, self._process):
            self._job = job
        else:
            _k32.CloseHandle(job)

    # --- G/Ç ------------------------------------------------------------------------------------------
    def read(self, size: int = 65536) -> bytes:
        """Çıktıdan en çok `size` bayt okur; engeller. Konsol kapanınca `b""` döner."""
        buf = ctypes.create_string_buffer(size)
        got = wintypes.DWORD()
        if not _k32.ReadFile(self._out_read, buf, size, ctypes.byref(got), None):
            return b""
        return buf.raw[: got.value]

    def write(self, data: bytes) -> None:
        view = memoryview(data)
        while view:
            with self._lock:
                if self._closed:
                    return
                written = wintypes.DWORD()
                chunk = bytes(view[:16384])
                if not _k32.WriteFile(self._in_write, chunk, len(chunk), ctypes.byref(written), None):
                    return
            view = view[written.value:] if written.value else view[len(chunk):]

    def resize(self, cols: int, rows: int) -> None:
        with self._lock:
            if self._closed or not self._hpc:
                return
            if _k32.ResizePseudoConsole(self._hpc, _coord(cols, rows)) == 0:
                self.cols, self.rows = cols, rows

    # --- yaşam döngüsü --------------------------------------------------------------------------------
    def wait(self, timeout_ms: int = INFINITE) -> bool:
        """Süreç bitti mi? (`True` = bitti)."""
        return _k32.WaitForSingleObject(self._process, timeout_ms) == WAIT_OBJECT_0

    def alive(self) -> bool:
        return not self.wait(0)

    def exit_code(self) -> int | None:
        code = wintypes.DWORD()
        if not _k32.GetExitCodeProcess(self._process, ctypes.byref(code)) or code.value == STILL_ACTIVE:
            return None
        # NTSTATUS değerleri (ör. 0xC000013A, Ctrl+C) işaretli gösterilir.
        return ctypes.c_int32(code.value).value

    def terminate(self) -> None:
        """Tüm süreç ağacını sonlandırır (Job); Job yoksa yalnız kabuğu."""
        if self._job:
            _k32.TerminateJobObject(self._job, 1)
        if self._process:
            _k32.TerminateProcess(self._process, 1)

    def close_console(self) -> None:
        """Sahte konsolu kapatır: okuma ucu EOF alır. Süreç bittikten sonra çağrılır."""
        with self._lock:
            if self._hpc:
                _k32.ClosePseudoConsole(self._hpc)
                self._hpc = ctypes.c_void_p()

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self.terminate()
        self.close_console()
        for h in (self._in_write, self._out_read, self._process, self._job):
            if h:
                _k32.CloseHandle(h)
        self._in_write = self._out_read = self._process = self._job = _HANDLE()


def default_env() -> dict[str, str]:
    """Alt sürece verilecek ortam: DevKubbe'nin kendi gizli/iç değişkenleri (PCC_*: belirteç, anahtar, veri yolu)
    ve başka bir Claude oturumunun işaretleri çıkarılır."""
    drop_prefixes = ("PCC_",)
    drop_names = {"CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT", "CLAUDE_CODE_CHILD_SESSION"}
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(drop_prefixes) and k.upper() not in drop_names}
    env["TERM"] = "xterm-256color"
    env["COLORTERM"] = "truecolor"
    env["TERM_PROGRAM"] = "DevKubbe"
    return env
