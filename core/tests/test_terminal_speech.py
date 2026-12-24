# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Terminal sesle yazma: WAV çözme, durum, kurulum onayı ve çeviri (gerçek model ve ağ yok; sahte model)."""

from __future__ import annotations

import importlib.util
import io
import os
import struct
import time
import wave
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import pytest
from fastapi.testclient import TestClient

from pcc.paths import AppPaths
from pcc.services import RuntimeConfig, Services
from pcc.terminal import speech as sp
from pcc.terminal.speech import MAX_AUDIO_BYTES, SAMPLE_RATE, Speech, SpeechError, decode_wav

needs_speech = pytest.mark.skipif(importlib.util.find_spec("faster_whisper") is None,
                                  reason="isteğe bağlı kütüphane yok (uv sync --extra speech)")


def wav_bytes(seconds: float = 1.0, rate: int = SAMPLE_RATE, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        n = int(seconds * rate)
        total = n * channels
        w.writeframes(struct.pack(f"<{total}h", *([1000, -1000] * (total // 2) + [0] * (total % 2))))
    return buf.getvalue()


class FakeModel:
    calls: ClassVar[list[dict]] = []

    loaded: ClassVar[list[str]] = []

    def __init__(self, path: str, **kw) -> None:
        self.path = path
        FakeModel.loaded.append(Path(path).name)

    def transcribe(self, audio, **kw):
        FakeModel.calls.append({"len": len(audio), **kw})
        segments = [SimpleNamespace(text=" Merhaba "), SimpleNamespace(text="dünya. ")]
        return iter(segments), SimpleNamespace(language="tr")


def install_fake(monkeypatch: pytest.MonkeyPatch, speech: Speech, name: str = "small") -> None:
    monkeypatch.setattr(sp, "_library", lambda: SimpleNamespace(WhisperModel=FakeModel))
    d = speech.dir_of(name)
    d.mkdir(parents=True, exist_ok=True)
    for f in sp.MODELS[name]["files"]:
        (d / f).write_bytes(b"x")


@needs_speech
def test_wav_cozulur_ve_bicim_denetlenir() -> None:
    audio, sec = decode_wav(wav_bytes(1.5))
    assert abs(sec - 1.5) < 0.01 and audio.dtype.name == "float32" and float(abs(audio).max()) <= 1.0
    with pytest.raises(SpeechError, match="16 kHz"):
        decode_wav(wav_bytes(1, rate=44_100))
    with pytest.raises(SpeechError, match="16 kHz"):
        decode_wav(wav_bytes(1, channels=2))
    with pytest.raises(SpeechError, match="okunamadı"):
        decode_wav(b"RIFF....bozuk")
    with pytest.raises(SpeechError, match="çok uzun"):
        decode_wav(b"0" * (MAX_AUDIO_BYTES + 1))


@needs_speech
def test_model_yoksa_hazir_gosterilmez(svc, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sp, "_library", lambda: SimpleNamespace(WhisperModel=FakeModel))
    st = svc.terminal.speech.status()
    assert st["state"] == "missing" and st["available"] is True
    with pytest.raises(SpeechError, match="kurulu değil"):
        svc.terminal.speech.transcribe(wav_bytes(1))
    # Kütüphane yoksa "kullanılamıyor" (sahte hazır yok).
    monkeypatch.setattr(sp, "_library", lambda: None)
    monkeypatch.setattr(sp, "available", lambda: False)
    assert svc.terminal.speech.status()["available"] is False
    with pytest.raises(SpeechError, match="kütüphanesi"):
        svc.terminal.speech.install()


@needs_speech
def test_ceviri_metni_birlestirir_dil_gecer_ses_saklanmaz(svc, monkeypatch: pytest.MonkeyPatch) -> None:
    install_fake(monkeypatch, svc.terminal.speech)
    FakeModel.calls.clear()
    assert svc.terminal.speech.status()["state"] == "ready"
    # Kayıt başlarken model önceden yüklenir; yüklüyse yeniden yüklenmez.
    assert svc.terminal.speech.warm() == {"warming": True}
    for _ in range(100):
        if svc.terminal.speech.status()["loaded"]:
            break
        time.sleep(0.02)
    assert svc.terminal.speech.warm() == {"warming": False}
    res = svc.terminal.speech.transcribe(wav_bytes(1), "tr")
    assert res["text"] == "Merhaba dünya." and res["seconds"] == 1.0
    assert FakeModel.calls[-1]["language"] == "tr" and FakeModel.calls[-1]["len"] == SAMPLE_RATE
    svc.terminal.speech.transcribe(wav_bytes(1), "auto")
    assert FakeModel.calls[-1]["language"] is None
    with pytest.raises(SpeechError, match="kısa"):
        svc.terminal.speech.transcribe(wav_bytes(0.1))
    with pytest.raises(SpeechError, match="Desteklenmeyen"):
        svc.terminal.speech.transcribe(wav_bytes(1), "xx")
    # Ses ve metin diske yazılmaz: model klasöründe yalnız model dosyaları var.
    files = sorted(p.name for p in Path(svc.terminal.speech.model_dir).iterdir())
    assert files == sorted(sp.MODELS["small"]["files"])
    # Çeviri denetim kaydına girmez (terminale yazılan tuşlar gibi).
    rows = svc.db.query("SELECT action FROM audit_logs WHERE action LIKE 'terminal.speech%'")
    assert rows == []
    svc.terminal.speech.shutdown()


@needs_speech
def test_daha_dogru_model_kurulunca_ona_gecilir(svc, monkeypatch: pytest.MonkeyPatch) -> None:
    sp_ = svc.terminal.speech
    install_fake(monkeypatch, sp_, "small")
    FakeModel.loaded.clear()
    st = sp_.status()
    assert st["model"] == "small" and {m["id"]: m["installed"] for m in st["models"]} == {"turbo": False, "small": True}
    sp_.transcribe(wav_bytes(1))
    install_fake(monkeypatch, sp_, "turbo")
    res = sp_.transcribe(wav_bytes(1), "tr")
    assert FakeModel.loaded == ["whisper-small", "whisper-turbo"] and sp_.status()["model"] == "turbo"
    assert FakeModel.calls[-1]["initial_prompt"]  # Türkçe yazım ipucu
    assert res["text"] == "Merhaba dünya."
    with pytest.raises(SpeechError, match="Bilinmeyen"):
        sp_.install("dev")
    sp_.shutdown()


@needs_speech
def test_api_kurulum_onay_ister_ceviri_ham_govdeyle(client: TestClient, svc, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sp, "_library", lambda: SimpleNamespace(WhisperModel=FakeModel))
    assert client.get("/api/terminal/speech").json()["state"] == "missing"
    assert client.post("/api/terminal/speech/install", json={}).status_code == 400
    install_fake(monkeypatch, svc.terminal.speech)
    r = client.post("/api/terminal/speech/transcribe?lang=tr", content=wav_bytes(1),
                    headers={"Content-Type": "audio/wav"})
    assert r.status_code == 200 and r.json()["text"] == "Merhaba dünya."
    big = client.post("/api/terminal/speech/transcribe", content=b"0" * (MAX_AUDIO_BYTES + 10))
    assert big.status_code == 400 and "çok uzun" in big.json()["detail"]


def test_sunucuda_kapali(paths: AppPaths) -> None:
    cfg = RuntimeConfig(boot_id="srv000000002", token="t" * 20, mode="server", secret_key=bytes(range(32)))
    server = Services(paths, cfg)
    server.init_storage()
    try:
        with pytest.raises(SpeechError, match="masaüstü"):
            server.terminal.speech.status()
        with pytest.raises(SpeechError, match="masaüstü"):
            server.terminal.speech.transcribe(wav_bytes(1))
    finally:
        server.db.close_all()


@needs_speech
def test_ekran_karti_acilmazsa_cpuya_donulur_uydurma_metin_bos(svc, monkeypatch: pytest.MonkeyPatch) -> None:
    sp_ = svc.terminal.speech
    devices: list[str] = []

    class CudaFails(FakeModel):
        def __init__(self, path: str, **kw) -> None:
            if kw.get("device") == "cuda":
                raise RuntimeError("cudnn yok")
            devices.append(kw["device"])
            super().__init__(path, **kw)

    install_fake(monkeypatch, sp_, "small")
    monkeypatch.setattr(sp, "_library", lambda: SimpleNamespace(WhisperModel=CudaFails))
    monkeypatch.setattr(Speech, "gpu_present", staticmethod(lambda: True))
    monkeypatch.setattr(Speech, "gpu_installed", lambda self: True)
    monkeypatch.setattr(os, "add_dll_directory", lambda d: None, raising=False)
    res = sp_.transcribe(wav_bytes(1))
    assert res["device"] == "cpu" and devices == ["cpu"] and res["text"] == "Merhaba dünya."
    st = sp_.status()["gpu"]
    assert st["present"] and st["failed"] and not st["active"]

    class Hallucinates(FakeModel):
        def transcribe(self, audio, **kw):
            return iter([SimpleNamespace(text=" İzlediğiniz için teşekkür ederim.")]), SimpleNamespace(language="tr")

    sp_.unload()
    monkeypatch.setattr(sp, "_library", lambda: SimpleNamespace(WhisperModel=Hallucinates))
    assert sp_.transcribe(wav_bytes(1))["text"] == ""
    sp_.shutdown()


def test_ekran_karti_paketi_dogrulanir_yalniz_dll_cikarilir(svc, monkeypatch: pytest.MonkeyPatch) -> None:
    import hashlib
    import zipfile

    import httpx2

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("nvidia/cublas/bin/a.dll", b"A" * 10)
        z.writestr("nvidia/cublas/bin/gereksiz.dll", b"X")
        z.writestr("nvidia/cublas/__init__.py", b"")
    wheel = buf.getvalue()
    good = [{"url": "https://files.pythonhosted.org/p/a.whl", "sha256": hashlib.sha256(wheel).hexdigest(),
             "size": len(wheel), "files": ["a.dll"]}]
    transport = httpx2.MockTransport(lambda req: httpx2.Response(200, content=wheel))
    real = httpx2.Client
    monkeypatch.setattr(httpx2, "Client", lambda **kw: real(transport=transport, **kw))
    monkeypatch.setattr(sp, "GPU_WHEELS", good)
    monkeypatch.setattr(sp, "GPU_FILES", ["a.dll"])
    sp_ = svc.terminal.speech
    sp_._target = "gpu"
    sp_._download_gpu()
    assert sorted(p.name for p in sp_.gpu_dir.iterdir()) == ["a.dll"] and sp_.gpu_installed()
    # SHA-256 tutmazsa hiçbir şey kurulmaz, var olan dokunulmaz.
    monkeypatch.setattr(sp, "GPU_WHEELS", [{**good[0], "sha256": "0" * 64}])
    sp_._download_gpu()
    assert sp_.status()["error"] == "İndirilen ekran kartı paketi doğrulanamadı"
    assert (sp_.gpu_dir / "a.dll").read_bytes() == b"A" * 10
    assert not sp_.gpu_dir.with_name("cuda.indiriliyor").exists()
    rows = svc.db.query("SELECT action FROM audit_logs WHERE entity_id='gpu' ORDER BY id")
    assert [r["action"] for r in rows] == ["terminal.speech_ready", "terminal.speech_install_failed"]


def test_durum_sorgusu_kutuphaneyi_yuklemez_acilista_yalniz_model_varsa(svc, monkeypatch: pytest.MonkeyPatch) -> None:
    """0.9.3: durum sorgusu yan iş parçacığında numpy/CTranslate2 DLL'lerini yükleyip çekirdeği kilitledi."""
    loads: list[int] = []
    monkeypatch.setattr(sp, "_library", lambda: loads.append(1) or SimpleNamespace(WhisperModel=FakeModel))
    monkeypatch.setattr(sp, "available", lambda: True)
    svc.terminal.speech.status()
    svc.terminal.speech.status()
    assert loads == []
    sp.preload(svc.paths.data)          # model yok: yüklenmez
    assert loads == []
    install_fake(monkeypatch, svc.terminal.speech, "turbo")
    monkeypatch.setattr(sp, "_library", lambda: loads.append(1) or SimpleNamespace(WhisperModel=FakeModel))
    sp.preload(svc.paths.data)          # model var: açılışta bir kez yüklenir
    assert loads == [1]
    assert os.environ.get("OPENBLAS_NUM_THREADS") == "1"
