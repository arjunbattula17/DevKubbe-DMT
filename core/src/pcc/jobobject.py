# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Windows Job Object: çekirdek kapandığında başlattığı tüm alt süreçler de (claude, tarayıcılar) kapanır.

Çekirdek kendini KILL_ON_JOB_CLOSE bayraklı bir iş nesnesine atar; tanıtıcı süreç ömrü boyunca açık
kalır. Süreç hangi yolla biterse bitsin (çökme dahil) Windows tanıtıcıyı kapatır ve iş nesnesindeki
tüm süreçleri sonlandırır.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

log = logging.getLogger("pcc.jobobject")

_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_handle = None  # süreç ömrü boyunca açık kalmalı


class _IoCounters(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
    )]


class _BasicLimit(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD),
    ]


class _ExtendedLimit(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimit), ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def attach_kill_on_close() -> bool:
    """Başarısız olursa yalnızca uyarı yazar; çekirdeğin açılışını asla engellemez."""
    try:
        return _attach()
    except Exception as exc:
        log.warning("İş nesnesi kurulamadı: %s", exc)
        return False


def _attach() -> bool:
    global _handle
    if sys.platform != "win32" or _handle is not None:
        return _handle is not None
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    # Tanıtıcılar 64 bit işaretçi boyutundadır; tipler açıkça verilmezse ctypes 32 bit int'e sığdırmaya çalışır.
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.GetCurrentProcess.argtypes = []
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.SetInformationJobObject.restype = wintypes.BOOL
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k32.AssignProcessToJobObject.restype = wintypes.BOOL
    job = k32.CreateJobObjectW(None, None)
    if not job:
        log.warning("İş nesnesi oluşturulamadı (hata %s)", ctypes.get_last_error())
        return False
    info = _ExtendedLimit()
    info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k32.SetInformationJobObject(job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info),
                                       ctypes.sizeof(info)):
        log.warning("İş nesnesi ayarlanamadı (hata %s)", ctypes.get_last_error())
        return False
    if not k32.AssignProcessToJobObject(job, k32.GetCurrentProcess()):
        log.warning("Süreç iş nesnesine atanamadı (hata %s)", ctypes.get_last_error())
        return False
    _handle = job
    return True
