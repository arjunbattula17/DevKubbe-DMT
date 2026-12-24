# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Terminaller için sesle yazma (yalnız masaüstü çekirdeği): kullanıcının sesi BU bilgisayarda, yerel Whisper modeliyle
(faster-whisper, CPU, int8) yazıya çevrilir; ses ve metin hiçbir yere gönderilmez, diske yazılmaz, loga/denetim kaydına
girmez (terminale yazılan tuşlar gibi). Model ilk kullanımda kullanıcı "Kur" deyince bir kez indirilir
(`data/models/whisper-<ad>`, Hugging Face'ten sabit sürümüyle); indirme denetim kaydına yazılır. İki model var:
`turbo` (large-v3-turbo, doğru — önerilen) ve `small` (hızlı, Türkçede zayıf). Kurulu olanların en doğrusu kullanılır.

NVIDIA ekran kartı varsa kullanıcı isterse CUDA kütüphaneleri (resmî NVIDIA PyPI paketlerinden, sürüm ve SHA-256 sabit;
yalnız gereken DLL'ler) `data/models/cuda`'ya indirilir ve çeviri ekran kartında yapılır (CPU'da ~6 sn, kartta ~0,3 sn).
Kart açılamazsa ya da çeviride hata verirse CPU'ya dönülür.

Kütüphane isteğe bağlıdır (`pcc-core[speech]`, masaüstü paketinde var, sunucu imajında yok): yoksa durum
"kullanılamıyor" döner, sahte "hazır" gösterilmez (kural 6).
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import logging
import os
import shutil
import threading
import time
import wave
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc.terminal.service import TerminalError
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services

log = logging.getLogger("pcc.terminal.speech")

# Paketli uygulamada numpy'nin OpenBLAS'ı DLL yüklenirken iş parçacığı açar; başka iş parçacıkları aynı anda başlarken
# Windows DLL kilidinde çekirdeğin tamamı dondu (0.9.3, py-spy ile görüldü). Tek iş parçacığı bunu önler; numpy
# burada yalnız küçük dizi işi yapar, ses tanıma CTranslate2'nin kendi iş parçacıklarıyla çalışır.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
_import_lock = threading.Lock()

# Sıra = tercih: kurulu olanların ilki kullanılır. `approx` yalnız yedek; gerçek boyut indirmeden önce okunur.
# Sürüm (revision) sabit: depo sonradan değişse de aynı dosyalar iner.
MODELS: dict[str, dict[str, Any]] = {
    "turbo": {"repo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
              "revision": "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf",
              "files": ["config.json", "model.bin", "preprocessor_config.json", "tokenizer.json", "vocabulary.json"],
              "approx": 1_620_000_000},
    "small": {"repo": "Systran/faster-whisper-small",
              "revision": "536b0662742c02347bc0e980a01041f333bce120",
              "files": ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt"],
              "approx": 486_000_000},
}
DEFAULT_MODEL = "turbo"
# Ekran kartı hızlandırma: resmî NVIDIA paketleri (PyPI), sürüm ve SHA-256 sabit; yalnız listelenen DLL'ler çıkarılır.
GPU_WHEELS: list[dict[str, Any]] = [
    {"url": "https://files.pythonhosted.org/packages/20/e2/fc9a0e985249d873150276d5afb02e39a66817fedbf1a385724393e505ed/"
            "nvidia_cublas_cu12-12.9.2.10-py3-none-win_amd64.whl",
     "sha256": "623f43027d40d44ceadf0043f002bd25cf353e8f13ce90b9a87057019f560661", "size": 553_162_896,
     "files": ["cublas64_12.dll", "cublasLt64_12.dll"]},
    {"url": "https://files.pythonhosted.org/packages/3e/fe/ed733d2337cdde5af83f6520778c90d5fe6bd5e5cbca16e368e8392ae5f8/"
            "nvidia_cudnn_cu12-9.29.0.40-py3-none-win_amd64.whl",
     "sha256": "69e3b98a4307d9981cdb9503e252a9c7d1d760ded838b5728db98b714ba97088", "size": 698_319_054,
     "files": ["cudnn64_9.dll", "cudnn_ops64_9.dll", "cudnn_cnn64_9.dll", "cudnn_graph64_9.dll"]},
]
GPU_FILES = [f for w in GPU_WHEELS for f in w["files"]]
GPU_DOWNLOAD_BYTES = sum(w["size"] for w in GPU_WHEELS)
# Whisper'ın sessizlikte uydurduğu bilinen kalıplar (altyazı kapanışları): metnin tamamı buysa boş sayılır.
HALLUCINATIONS = {"izlediğiniz için teşekkür ederim", "izlediğiniz için teşekkürler", "abone olmayı unutmayın",
                  "bir sonraki videoda görüşmek üzere", "altyazı m.k.", "thank you for watching", "thanks for watching"}
# Türkçe yazım/noktalama için Whisper'a örnek cümle (yalnız biçim ipucu; metne eklenmez).
PROMPTS = {"tr": "Merhaba. Projede şu değişikliği yapmanı istiyorum, sonra testleri çalıştır."}
SAMPLE_RATE = 16_000
MAX_SECONDS = 120
MAX_AUDIO_BYTES = 44 + SAMPLE_RATE * 2 * MAX_SECONDS
IDLE_UNLOAD_SECONDS = 600                # model belleği (~500 MB) 10 dk kullanılmazsa bırakılır
LANGUAGES = {"tr", "en", "ar", "auto"}
DOWNLOAD_FAILED = "Model indirilemedi; internet bağlantısını kontrol edip yeniden deneyin"
_AUDIT: dict[str, Any] = {"actor_type": "user", "actor": "kullanici", "entity_type": "terminal_speech",
                          "risk": "B"}


class SpeechError(TerminalError):
    """Kullanıcıya gösterilecek Türkçe hata (400)."""


def available() -> bool:
    """Kütüphane pakette var mı — yüklemeden (DLL yüklemek durum sorgusunda çekirdeği bekletmesin)."""
    try:
        return importlib.util.find_spec("faster_whisper") is not None
    except Exception:
        return False


def _library() -> Any | None:
    """Ağır kütüphaneyi (numpy, CTranslate2, onnxruntime) bir kez ve sırayla yükler."""
    with _import_lock:
        try:
            import faster_whisper
        except Exception:
            return None
        return faster_whisper


def preload(data_dir: Path) -> None:
    """Masaüstü açılışında, başka iş parçacığı başlamadan: model kuruluysa kütüphaneyi ana iş parçacığında yükler
    (DLL'ler sonradan yan iş parçacığında yüklenmesin). Model yoksa hiçbir şey yüklenmez (açılış yavaşlamaz)."""
    models = data_dir / "models"
    if available() and any((models / f"whisper-{n}" / "model.bin").is_file() for n in MODELS):
        _library()


def decode_wav(data: bytes) -> tuple[Any, float]:
    """16 kHz, tek kanal, 16 bit PCM WAV'ı Whisper'ın beklediği float32 diziye çevirir (ffmpeg gerekmez)."""
    import numpy as np

    if len(data) > MAX_AUDIO_BYTES:
        raise SpeechError(f"Kayıt çok uzun; en çok {MAX_SECONDS} saniye konuşabilirsiniz")
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != SAMPLE_RATE:
                raise SpeechError("Ses biçimi tanınmadı (16 kHz, tek kanal, 16 bit WAV bekleniyor)")
            frames = w.readframes(w.getnframes())
    except (wave.Error, EOFError) as e:
        raise SpeechError("Ses kaydı okunamadı") from e
    audio = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    return audio, len(audio) / SAMPLE_RATE


class Speech:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self._lock = threading.Lock()          # durum alanları
        self._model_lock = threading.Lock()    # modeli yükleme/kullanma (aynı anda tek çeviri)
        self._model: Any | None = None
        self._model_name: str | None = None    # bellekteki model
        self._target = DEFAULT_MODEL           # indirilen/indirilecek model ya da "gpu"
        self._device = "cpu"                   # bellekteki modelin aygıtı
        self._gpu_failed: str | None = None    # kart denendi ve olmadı (oturum boyunca CPU)
        self._gpu_done = 0                     # ekran kartı indirmesinde inen bayt
        self._last_used = 0.0
        self._state = "idle"                   # idle | downloading | error
        self._error: str | None = None
        self._total = 0
        self._started_at: str | None = None
        self._thread: threading.Thread | None = None
        self._unloader: threading.Timer | None = None

    # --- yardımcılar -----------------------------------------------------------------------------------
    def _desktop_only(self) -> None:
        if self.svc.cfg.server:
            raise SpeechError("Sesle yazma yalnız masaüstü uygulamasında çalışır")

    def dir_of(self, name: str) -> Path:
        return self.svc.paths.data / "models" / f"whisper-{name}"

    @property
    def model_dir(self) -> Path:
        """Kullanılan modelin klasörü (kurulu yoksa varsayılanınki)."""
        return self.dir_of(self.active() or DEFAULT_MODEL)

    def is_installed(self, name: str) -> bool:
        d = self.dir_of(name)
        return all((d / f).is_file() and (d / f).stat().st_size > 0 for f in MODELS[name]["files"])

    @property
    def gpu_dir(self) -> Path:
        return self.svc.paths.data / "models" / "cuda"

    def gpu_installed(self) -> bool:
        return all((self.gpu_dir / f).is_file() and (self.gpu_dir / f).stat().st_size > 0 for f in GPU_FILES)

    @staticmethod
    def gpu_present() -> bool:
        """NVIDIA sürücüsü kurulu mu (`nvcuda.dll`). DLL yüklenmez; kart gerçekten açılamazsa `_load` CPU'ya döner."""
        root = os.environ.get("SYSTEMROOT", r"C:\Windows")
        return Path(root, "System32", "nvcuda.dll").is_file()

    def active(self) -> str | None:
        return next((n for n in MODELS if self.is_installed(n)), None)

    def _installed(self) -> bool:
        return self.active() is not None

    def _downloaded_bytes(self) -> int:
        if self._target == "gpu":
            return self._gpu_done
        d = self.dir_of(self._target)
        if not d.exists():
            return 0
        total = 0
        for p in d.rglob("*"):
            if p.is_file():
                try:
                    total += p.stat().st_size
                except OSError:
                    continue
        return total

    # --- durum ------------------------------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        self._desktop_only()
        has_lib = available()
        with self._lock:
            state = self._state
            error = self._error
            total = self._total
        downloading = state == "downloading"
        if not downloading:
            state = "ready" if has_lib and self._installed() else ("error" if error else "missing")
        return {
            "available": has_lib,
            "state": state,                      # missing | downloading | ready | error (kullanılan model)
            "model": self.active(),              # kullanılan (kurulu en doğru) model; yoksa None
            "target": self._target,              # indirilen ya da son indirilen model
            "downloading": downloading,
            "size_bytes": total or MODELS[self._target]["approx"],
            "downloaded_bytes": self._downloaded_bytes() if downloading else None,
            "error": error if not downloading and error else None,
            "loaded": self._model is not None,
            "languages": sorted(LANGUAGES),
            "models": [{"id": n, "installed": self.is_installed(n), "size_bytes": m["approx"]}
                       for n, m in MODELS.items()],
            "gpu": {"present": self.gpu_present(), "installed": self.gpu_installed(),
                    "active": self._model is not None and self._device == "cuda",
                    "failed": self._gpu_failed, "size_bytes": GPU_DOWNLOAD_BYTES},
        }

    # --- kurulum ----------------------------------------------------------------------------------------
    def install(self, name: str = DEFAULT_MODEL) -> dict[str, Any]:
        """Modeli arka planda indirir (yalnız kullanıcı istediğinde). İlerleme `status()` ile izlenir."""
        self._desktop_only()
        if name not in MODELS and name != "gpu":
            raise SpeechError("Bilinmeyen model")
        if name == "gpu" and not self.gpu_present():
            raise SpeechError("Bu bilgisayarda NVIDIA ekran kartı bulunamadı")
        if not available():
            raise SpeechError("Ses tanıma kütüphanesi bu DevKubbe paketinde yok; güncel masaüstü sürümünü kurun")
        with self._lock:
            if self._state == "downloading":
                return self.status()
            if self.gpu_installed() if name == "gpu" else self.is_installed(name):
                return self.status()
            self._target, self._total, self._gpu_done = name, 0, 0
            self._state, self._error, self._started_at = "downloading", None, now_iso()
            work = self._download_gpu if name == "gpu" else self._download
            self._thread = threading.Thread(target=work, name="speech-install", daemon=True)
            self._thread.start()
        self.svc.audit.record("terminal.speech_install", f"Sesle yazma modeli indiriliyor: whisper-{name}",
                              entity_id=name, **_AUDIT)
        return self.status()

    def _download(self) -> None:
        name = self._target
        spec = MODELS[name]
        target = self.dir_of(name)
        try:
            from huggingface_hub import HfApi, snapshot_download

            try:
                info = HfApi().model_info(spec["repo"], revision=spec["revision"], files_metadata=True)
                size = sum((s.size or 0) for s in info.siblings or [] if s.rfilename in spec["files"])
                with self._lock:
                    self._total = size or spec["approx"]
            except Exception:
                with self._lock:
                    self._total = spec["approx"]
            target.mkdir(parents=True, exist_ok=True)
            snapshot_download(spec["repo"], revision=spec["revision"], local_dir=str(target),
                              allow_patterns=spec["files"])
            if not self.is_installed(name):
                raise SpeechError("Model dosyaları eksik indi")
            # İndirme önbelleği (.cache) model klasöründe gereksiz yer tutmasın.
            shutil.rmtree(target / ".cache", ignore_errors=True)
            with self._lock:
                self._state, self._error = "idle", None
            self.svc.audit.record("terminal.speech_ready", f"Sesle yazma modeli kuruldu: whisper-{name}",
                                  entity_id=name, **_AUDIT)
        except Exception as e:
            log.warning("Sesle yazma modeli indirilemedi: %s", type(e).__name__)
            msg = str(e) if isinstance(e, SpeechError) else DOWNLOAD_FAILED
            with self._lock:
                self._state, self._error = "error", msg
            self.svc.audit.record("terminal.speech_install_failed", f"Sesle yazma modeli indirilemedi: {msg}",
                                  entity_id=name, **_AUDIT)

    def _download_gpu(self) -> None:
        """CUDA paketlerini indirir, SHA-256'yı doğrular, yalnız gereken DLL'leri çıkarır (önce geçici klasöre)."""
        import httpx2

        with self._lock:
            self._total = GPU_DOWNLOAD_BYTES
        tmp = self.gpu_dir.with_name("cuda.indiriliyor")
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
            with httpx2.Client(follow_redirects=False, timeout=httpx2.Timeout(60.0, connect=10.0)) as client:
                for wheel in GPU_WHEELS:
                    path = tmp / "paket.whl"
                    digest = hashlib.sha256()
                    with client.stream("GET", wheel["url"]) as r, path.open("wb") as fh:
                        if r.status_code != 200:
                            raise SpeechError(DOWNLOAD_FAILED)
                        for chunk in r.iter_bytes(1 << 20):
                            fh.write(chunk)
                            digest.update(chunk)
                            self._gpu_done += len(chunk)
                    if digest.hexdigest() != wheel["sha256"]:
                        raise SpeechError("İndirilen ekran kartı paketi doğrulanamadı")
                    with zipfile.ZipFile(path) as z:
                        members = {Path(n).name: n for n in z.namelist() if n.endswith(".dll")}
                        for name in wheel["files"]:
                            if name not in members:
                                raise SpeechError("Model dosyaları eksik indi")
                            with z.open(members[name]) as src, (tmp / name).open("wb") as dst:
                                shutil.copyfileobj(src, dst, 1 << 20)
                    path.unlink()
            shutil.rmtree(self.gpu_dir, ignore_errors=True)
            os.replace(tmp, self.gpu_dir)
            with self._lock:
                self._state, self._error, self._gpu_failed = "idle", None, None
            self.unload()    # sonraki çeviri kartta açılsın
            self.svc.audit.record("terminal.speech_ready", "Sesle yazma ekran kartı hızlandırması kuruldu",
                                  entity_id="gpu", **_AUDIT)
        except Exception as e:
            shutil.rmtree(tmp, ignore_errors=True)
            log.warning("Ekran kartı kütüphaneleri indirilemedi: %s", type(e).__name__)
            msg = str(e) if isinstance(e, SpeechError) else DOWNLOAD_FAILED
            with self._lock:
                self._state, self._error = "error", msg
            self.svc.audit.record("terminal.speech_install_failed", f"Ekran kartı hızlandırması kurulamadı: {msg}",
                                  entity_id="gpu", **_AUDIT)

    def _use_gpu(self) -> bool:
        if self._gpu_failed or not self.gpu_installed() or not self.gpu_present():
            return False
        d = str(self.gpu_dir)
        if d not in os.environ.get("PATH", ""):
            os.add_dll_directory(d)
            os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
        return True

    def _gpu_broke(self, e: Exception) -> None:
        log.warning("Sesle yazma ekran kartında çalışmadı, CPU'ya dönülüyor: %s", type(e).__name__)
        self._gpu_failed = "Ekran kartı kullanılamadı; çeviri işlemcide yapılıyor"
        self._model, self._model_name = None, None

    # --- çeviri -----------------------------------------------------------------------------------------
    def _load(self) -> Any:
        lib = _library()
        if lib is None:
            raise SpeechError("Ses tanıma kütüphanesi bu DevKubbe paketinde yok; güncel masaüstü sürümünü kurun")
        name = self.active()
        if name is None:
            raise SpeechError("Sesle yazma modeli kurulu değil; önce \"Kur\" ile indirin")
        if self._model is None or self._model_name != name:   # daha doğru model kurulduysa ona geçilir
            self._model = None
            if self._use_gpu():
                try:
                    self._model = lib.WhisperModel(str(self.dir_of(name)), device="cuda", compute_type="int8_float16")
                    self._device = "cuda"
                except Exception as e:
                    self._gpu_broke(e)
            if self._model is None:
                threads = max(2, min(16, (os.cpu_count() or 4) - 1))   # 16'dan sonrası hızlandırmıyor (ölçüldü)
                self._model = lib.WhisperModel(str(self.dir_of(name)), device="cpu", compute_type="int8",
                                               cpu_threads=threads)
                self._device = "cpu"
            self._model_name = name
        return self._model

    def _run(self, audio: Any, language: str) -> tuple[str, Any]:
        segments, info = self._load().transcribe(
            audio, language=None if language == "auto" else language, beam_size=5, vad_filter=True,
            # Varsayılan eşik (0,5) kısık/uzak mikrofonda konuşmayı da siliyordu.
            vad_parameters={"threshold": 0.3, "speech_pad_ms": 300},
            condition_on_previous_text=False, initial_prompt=PROMPTS.get(language),
        )
        text = " ".join(s.text.strip() for s in segments).strip()
        # Türkçe küçültme: "İ".lower() Python'da noktalı birleşik harf üretir.
        if text.replace("İ", "i").replace("I", "ı").lower().strip(" .!") in HALLUCINATIONS:
            text = ""
        return text, info

    def warm(self) -> dict[str, Any]:
        """Kayıt başlarken modeli arka planda belleğe alır (ilk çeviri yükleme süresini beklemesin)."""
        self._desktop_only()
        if (self._model is not None and self._model_name == self.active()) or not available() \
                or not self._installed():
            return {"warming": False}

        def run() -> None:
            try:
                with self._model_lock:
                    self._load()
                    self._last_used = time.monotonic()
                self._schedule_unload()
            except Exception:
                log.exception("Sesle yazma modeli yüklenemedi")

        threading.Thread(target=run, name="speech-warm", daemon=True).start()
        return {"warming": True}

    def transcribe(self, data: bytes, language: str = "tr") -> dict[str, Any]:
        self._desktop_only()
        if language not in LANGUAGES:
            raise SpeechError("Desteklenmeyen dil")
        audio, seconds = decode_wav(data)
        if seconds < 0.3:
            raise SpeechError("Kayıt çok kısa; mikrofona biraz daha uzun konuşun")
        started = time.monotonic()
        with self._model_lock:
            try:
                text, info = self._run(audio, language)
            except SpeechError:
                raise
            except Exception as e:
                if self._device != "cuda":
                    raise
                self._gpu_broke(e)       # kart çeviride hata verdi: CPU ile bir kez daha
                text, info = self._run(audio, language)
            self._last_used = time.monotonic()
        self._schedule_unload()
        return {
            "text": text,
            "device": self._device,
            "language": getattr(info, "language", language),
            "seconds": round(seconds, 2),
            "elapsed_ms": int((time.monotonic() - started) * 1000),
        }

    def _schedule_unload(self) -> None:
        with self._lock:
            if self._unloader:
                self._unloader.cancel()
            self._unloader = threading.Timer(IDLE_UNLOAD_SECONDS, self.unload)
            self._unloader.daemon = True
            self._unloader.start()

    def unload(self) -> None:
        with self._model_lock:
            self._model = None
            self._model_name = None

    def shutdown(self) -> None:
        with self._lock:
            if self._unloader:
                self._unloader.cancel()
                self._unloader = None
        self.unload()


def selftest() -> dict[str, Any]:
    """Paket doğrulaması (ağsız, modelsiz): kütüphaneler yüklenir, CTranslate2 CPU'yu görür, VAD (onnx) sessizlikte
    konuşma bulmaz, WAV çözülür."""
    out: dict[str, Any] = {"ok": False}
    try:
        import ctranslate2
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        out["ctranslate2"] = ctranslate2.__version__
        out["compute"] = sorted(ctranslate2.get_supported_compute_types("cpu"))
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SAMPLE_RATE)
            w.writeframes(b"\0\0" * SAMPLE_RATE)
        audio, seconds = decode_wav(buf.getvalue())
        out["vad_segments"] = len(get_speech_timestamps(audio, VadOptions()))
        out["ok"] = seconds == 1.0 and "int8" in out["compute"] and out["vad_segments"] == 0
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out

