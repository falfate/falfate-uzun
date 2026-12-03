"""Seslendirme: yazgı-tts (yerel, CPU, Apache-2.0) → edge-tts → (yalnızca kuru çalışmada) sessiz yer tutucu.

Her cümle ayrı üretilir; böylece cümle zamanları kesin bilinir (altyazı bu zamanlardan kurulur).
Yalnızca TTS girdisinde marka söyleyişi uygulanır (ekran metni değişmez).
"""
from __future__ import annotations

import asyncio
import hashlib
import re
import subprocess
from pathlib import Path

from .ortak import calistir, log, sure

TTS_SOYLEYIS = {"Falfate": "Falfeyt"}
KIRP = ("silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.03,"
        "areverse,silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.12,areverse")
TOHUMLAR = (7, 11, 23)
_MODELLER: dict = {}


def tts_metni(metin: str) -> str:
    for yazim, soyle in TTS_SOYLEYIS.items():
        metin = re.sub(rf"\b{re.escape(yazim)}\b", soyle, metin)
    return metin


def kesik_mi(a, sr: int) -> bool:
    """Son 20 ms hâlâ konuşma enerjisi taşıyor ve sonda ≥25 ms sessizlik yoksa son hece kesiktir."""
    import numpy as np
    a = np.asarray(a, dtype=np.float32).reshape(-1)
    n = max(1, int(sr * 0.01))
    if len(a) < 5 * n:
        return False
    env = np.sqrt(np.convolve(a * a, np.ones(n) / n, "same"))
    tepe = float(env.max()) or 1.0
    son20 = float(env[-2 * n:].mean())
    sessiz = np.where(env > tepe * 10 ** (-40 / 20))[0]
    kuyruk = (len(a) - (sessiz[-1] if len(sessiz) else 0)) / sr
    return son20 > tepe * 10 ** (-40 / 20) and kuyruk < 0.025


def yazgi_var() -> bool:
    try:
        import yazgi_tts  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _yazgi(metin: str, ses: str, yol: Path) -> None:
    import wave
    import numpy as np
    if "yazgi" not in _MODELLER:
        from yazgi_tts import RATE, YazgiTTS
        _MODELLER["yazgi"] = (YazgiTTS(device="cpu", pronunciations={}), RATE)
    m, sr = _MODELLER["yazgi"]
    a = None
    for tohum in TOHUMLAR:
        a = np.clip(np.asarray(m.say(metin, voice=ses, seed=tohum), dtype=np.float32).reshape(-1), -1, 1)
        if not kesik_mi(a, int(sr)):
            break
    a = np.concatenate([a, np.zeros(int(sr * 0.06), dtype=np.float32)])
    with wave.open(str(yol), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes((a * 32767).astype("<i2").tobytes())


async def _edge_async(metin: str, ses: str, hiz: str, yol: Path) -> None:
    import edge_tts
    await edge_tts.Communicate(metin, ses, rate=hiz).save(str(yol))


def _edge(metin: str, ses: str, hiz: str, yol: Path) -> None:
    hata = None
    for _ in range(3):
        try:
            asyncio.run(_edge_async(metin, ses, hiz, yol))
            return
        except Exception as e:  # noqa: BLE001 — ağ hatası: tekrar dene
            hata = e
    raise RuntimeError(f"edge-tts başarısız: {type(hata).__name__}")


def _sessiz(metin: str, yol: Path) -> None:
    """Kuru çalışma yer tutucusu: kelime başına ~0,36 sn sessiz + hafif ton (ses yoksa da süre gerçekçi olsun)."""
    d = max(1.2, 0.36 * len(metin.split()))
    calistir(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=220:duration={d:.2f}",
              "-af", "volume=0.02", "-ar", "48000", "-ac", "1", str(yol)])


def seslendir(metin: str, *, motor: str, ses_cfg: dict, kanca: bool, klasor: Path, izin_sessiz: bool = False) -> tuple[Path, str]:
    """Tek cümle → 48 kHz stereo WAV (önbellekli). Dönüş: (yol, kullanılan motor)."""
    klasor.mkdir(parents=True, exist_ok=True)
    girdi = tts_metni(metin)
    sira = [motor] + [m for m in ("yazgi", "edge") if m != motor]
    if izin_sessiz:
        sira.append("sessiz")
    son_hata = None
    for m in sira:
        if m == "yazgi":
            if not yazgi_var():
                continue
            ses = ses_cfg.get("kanca_ses" if kanca else "anlatici") or "male-01"
            tempo = float((ses_cfg.get("kanca_hiz") if kanca else ses_cfg.get("yavas")) or 0.9)
        elif m == "edge":
            ses = ses_cfg.get("edge_kanca" if kanca else "edge_anlatici") or "tr-TR-AhmetNeural"
            tempo = 1.0
        else:
            ses, tempo = "sessiz", 1.0
        h = hashlib.sha1(f"{m}|{ses}|{tempo}|{ses_cfg.get('edge_hiz')}|{girdi}|u1".encode()).hexdigest()[:16]
        wav = klasor / f"{h}.wav"
        if wav.exists() and wav.stat().st_size > 1000:
            return wav, m
        ham = klasor / f"{h}.ham.{'mp3' if m == 'edge' else 'wav'}"
        try:
            if m == "yazgi":
                _yazgi(girdi, ses, ham)
            elif m == "edge":
                _edge(girdi, ses, str(ses_cfg.get("edge_hiz") or "-12%"), ham)
            else:
                _sessiz(girdi, ham)
            af = KIRP if m != "sessiz" else "anull"
            if m == "yazgi" and tempo < 0.999:
                af += f",atempo={max(0.5, tempo):.3f}"
            af += ",afade=t=in:d=0.005,areverse,afade=t=in:d=0.015,areverse"
            gecici = wav.with_name(wav.stem + ".tmp.wav")
            calistir(["ffmpeg", "-y", "-loglevel", "error", "-i", str(ham), "-af", af, "-ar", "48000", "-ac", "2",
                      str(gecici)], timeout=300)
            gecici.replace(wav)
            if sure(wav) < 0.3:
                raise RuntimeError("ses çok kısa")
            return wav, m
        except Exception as e:  # noqa: BLE001
            son_hata = e
            log(f"TTS motoru {m} başarısız: {type(e).__name__}; sıradaki deneniyor")
    raise RuntimeError(f"seslendirme yapılamadı: {type(son_hata).__name__ if son_hata else 'motor yok'}")


def ffmpeg_var() -> bool:
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True, timeout=20)
        return True
    except Exception:  # noqa: BLE001
        return False
