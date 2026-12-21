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
DIL_SESLERI: dict[str, dict] = {
    "tr": {"motor": "yazgi", "anlatici": "male-01", "yavas": 0.90, "edge_anlatici": "tr-TR-AhmetNeural", "edge_hiz": "-12%"},
    "en": {"motor": "edge", "edge_anlatici": "en-US-AndrewNeural", "edge_hiz": "-6%"},
    "ko": {"motor": "edge", "edge_anlatici": "ko-KR-InJoonNeural", "edge_hiz": "-8%"},
}
KIRP = ("silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.03,"
        "areverse,silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.12,areverse")
SES_FX_DUMAN = (
    "aresample=44100,highpass=f=50,asetrate=44100*0.955,aresample=44100,"
    "atempo=1.0471,tremolo=f=24:d=0.07,equalizer=f=120:t=q:w=1.0:g=5.0,"
    "equalizer=f=210:t=q:w=1.2:g=2.2,equalizer=f=480:t=q:w=1.3:g=-2.0,"
    "equalizer=f=3600:t=q:w=1.5:g=1.5,lowpass=f=4800,"
    "asoftclip=type=tanh:threshold=0.62:output=1.08,"
    "acompressor=threshold=0.09:ratio=3.2:attack=14:release=210:makeup=1.35,"
    "aecho=0.86:0.80:22|44:0.11|0.05"
)
TOHUMLAR = (7, 11, 23)
_MODELLER: dict = {}


def dil_ses_cfg(ses_cfg: dict | None, dil: str = "tr") -> dict:
    """Dil bazlı tek erkek anlatıcı ses ayarını çözer (kanca dahil tüm bölümler aynı ses)."""
    d = str(dil or "tr").strip().lower()
    if d not in DIL_SESLERI:
        d = "tr"
    out = dict(DIL_SESLERI[d])
    if isinstance(ses_cfg, dict):
        diller = ses_cfg.get("diller")
        if isinstance(diller, dict) and isinstance(diller.get(d), dict):
            out.update(diller[d])
        for k in ("motor", "anlatici", "yavas", "edge_anlatici", "edge_hiz"):
            if d == "tr" and ses_cfg.get(k) is not None and not (isinstance(diller, dict) and isinstance(diller.get(d), dict) and k in diller[d]):
                out[k] = ses_cfg[k]
    return out


_TR_BUYUK_KELIME_RE = re.compile(r"(?<![A-Za-zÇĞİÖŞÜçğıöşü])([A-ZÇĞİÖŞÜ]{2,})(?![A-Za-zÇĞİÖŞÜçğıöşü])")


def _tr_kucuk(metin: str) -> str:
    return metin.replace("I", "ı").replace("İ", "i").lower()


def tts_metni(metin: str, dil: str = "tr") -> str:
    if str(dil or "tr").strip().lower() != "tr":
        return metin
    for yazim, soyle in TTS_SOYLEYIS.items():
        metin = re.sub(rf"\b{re.escape(yazim)}\b", soyle, metin)
    metin = _TR_BUYUK_KELIME_RE.sub(lambda m: _tr_kucuk(m.group(1)), metin)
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


def _hiz_uygula(taban: str, fark: int) -> str:
    """Dil taban hizina (orn. '-6%') rol farkini (orn. +2/-2) ekleyip edge-tts biciminde dondurur."""
    m = re.search(r"[+-]?\d+", str(taban or "0"))
    baz = int(m.group(0)) if m else 0
    son = max(-25, min(25, baz + fark))
    return f"{son:+d}%"


def _ton_profili(metin: str, *, kanca: bool = False, rol: str = "") -> tuple[float, int, str, float]:
    """Shorts TR sakin ritmine uyumlu (yazgi_tempo_carpani, edge_hiz_fark, edge_perde, son_es_sn) dondurur."""
    s = (metin or "").strip()
    r = (rol or "").strip().lower()
    kelime = len(s.split())
    if kanca or r == "kanca":
        return (1.00, 2, "+0Hz", 0.35)
    if s.endswith("?"):
        return (0.99, 1, "+1Hz", 0.48)
    if r == "kapanis" or kelime <= 8 or ":" in s or ";" in s:
        return (0.96, -2, "-1Hz", 0.45)
    return (1.00, 0, "+0Hz", 0.35)


async def _edge_async(metin: str, ses: str, hiz: str, yol: Path, perde: str = "+0Hz") -> None:
    import edge_tts
    await edge_tts.Communicate(metin, ses, rate=hiz, pitch=perde).save(str(yol))


def _edge_bol(metin: str) -> list[str]:
    parcalar = [p.strip() for p in re.split(r"(?<=[,;:.!?。！？，])\s+", metin.strip()) if p.strip()]
    if len(parcalar) >= 2:
        orta = len(parcalar) // 2
        sol = " ".join(parcalar[:orta]).strip()
        sag = " ".join(parcalar[orta:]).strip()
        if sol and sag:
            return [sol, sag]
    kelimeler = metin.strip().split()
    if len(kelimeler) >= 4:
        yari = len(kelimeler) // 2
        return [" ".join(kelimeler[:yari]), " ".join(kelimeler[yari:])]
    return []


def _edge_birlesik(parca_metinler: list[str], ses: str, yol: Path) -> None:
    import tempfile
    import time
    gecici_mp3: list[Path] = []
    try:
        with tempfile.TemporaryDirectory(prefix="edge_split_") as td:
            td_path = Path(td)
            for i, pm in enumerate(parca_metinler):
                if i > 0:
                    time.sleep(2.0)
                p_mp3 = td_path / f"part_{i}.mp3"
                asyncio.run(_edge_async(pm, ses, "+0%", p_mp3, "+0Hz"))
                if not p_mp3.exists() or p_mp3.stat().st_size <= 100:
                    raise RuntimeError("bolunmus parca bos")
                gecici_mp3.append(p_mp3)
            liste = td_path / "liste.txt"
            liste.write_text("".join(f"file '{p.as_posix()}'\n" for p in gecici_mp3), encoding="utf-8")
            calistir(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(liste),
                      "-c:a", "libmp3lame", "-q:a", "3", str(yol)], timeout=300)
    finally:
        pass


def _edge_bol(metin: str) -> list[str]:
    parcalar = [p.strip() for p in re.split(r"(?<=[,;:.!?。！？，])\s+", metin.strip()) if p.strip()]
    if len(parcalar) >= 2:
        orta = len(parcalar) // 2
        sol = " ".join(parcalar[:orta]).strip()
        sag = " ".join(parcalar[orta:]).strip()
        if sol and sag:
            return [sol, sag]
    kelimeler = metin.strip().split()
    if len(kelimeler) >= 4:
        yari = len(kelimeler) // 2
        return [" ".join(kelimeler[:yari]), " ".join(kelimeler[yari:])]
    return []


def _edge_birlesik(parca_metinler: list[str], ses: str, yol: Path) -> None:
    import tempfile
    import time
    gecici_mp3: list[Path] = []
    try:
        with tempfile.TemporaryDirectory(prefix="edge_split_") as td:
            td_path = Path(td)
            for i, pm in enumerate(parca_metinler):
                if i > 0:
                    time.sleep(2.0)
                p_mp3 = td_path / f"part_{i}.mp3"
                asyncio.run(_edge_async(pm, ses, "+0%", p_mp3, "+0Hz"))
                if not p_mp3.exists() or p_mp3.stat().st_size <= 100:
                    raise RuntimeError("bolunmus parca bos")
                gecici_mp3.append(p_mp3)
            liste = td_path / "liste.txt"
            liste.write_text("".join(f"file '{p.as_posix()}'\n" for p in gecici_mp3), encoding="utf-8")
            calistir(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(liste),
                      "-c:a", "libmp3lame", "-q:a", "3", str(yol)], timeout=300)
    finally:
        pass


def _edge(metin: str, ses: str, hiz: str, yol: Path, perde: str = "+0Hz") -> None:
    import time
    hata = None
    denemeler = (
        (0.0, hiz, perde),
        (2.0, hiz, "+0Hz"),
        (5.0, "-5%", "+0Hz"),
        (10.0, "+0%", "+0Hz"),
        (20.0, "+0%", "+0Hz"),
    )
    for idx, (bekle, d_hiz, d_perde) in enumerate(denemeler, 1):
        if bekle:
            time.sleep(bekle)
        try:
            asyncio.run(_edge_async(metin, ses, d_hiz, yol, d_perde))
            if yol.exists() and yol.stat().st_size > 100:
                return
            raise RuntimeError("boş ses dosyası")
        except Exception as e:  # noqa: BLE001 — ağ hatası: tekrar dene
            hata = e
            detay = " ".join(str(e).split())[:120]
            log(f"edge-tts deneme {idx}/{len(denemeler)} başarısız ({type(e).__name__}): {detay}")

    parcalar = _edge_bol(metin)
    if parcalar:
        try:
            time.sleep(3.0)
            _edge_birlesik(parcalar, ses, yol)
            if yol.exists() and yol.stat().st_size > 100:
                log(f"edge-tts bolunmus birlestirme basarili ({len(parcalar)} parca)")
                return
        except Exception as e:  # noqa: BLE001
            hata = e
            detay = " ".join(str(e).split())[:120]
            log(f"edge-tts bolunmus deneme basarisiz ({type(e).__name__}): {detay}")

    son_detay = " ".join(str(hata).split())[:120] if hata else ""
    raise RuntimeError(f"edge-tts başarısız: {type(hata).__name__} ({son_detay})")


def _sessiz(metin: str, yol: Path) -> None:
    """Kuru çalışma yer tutucusu: kelime başına ~0,36 sn sessiz + hafif ton (ses yoksa da süre gerçekçi olsun)."""
    d = max(1.2, 0.36 * len(metin.split()))
    calistir(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency=220:duration={d:.2f}",
              "-af", "volume=0.02", "-ar", "48000", "-ac", "1", str(yol)])


def _ses_fx_sec(ses_cfg: dict | None = None) -> str:
    import os
    val = ""
    if isinstance(ses_cfg, dict):
        val = str(ses_cfg.get("fx") or "").strip().lower()
    if not val:
        val = str(os.environ.get("UZUN_SES_FX") or "duman").strip().lower()
    if val in ("0", "none", "yok", "kapali", "off"):
        return ""
    return val

def seslendir(
    metin: str,
    *,
    motor: str | None = None,
    ses_cfg: dict | None = None,
    kanca: bool = False,
    rol: str = "",
    klasor: Path,
    izin_sessiz: bool = False,
    dil: str = "tr",
) -> tuple[Path, str]:
    """Tek cümle → 48 kHz stereo WAV (önbellekli). Tüm bölümlerde (kanca dahil) tek erkek anlatıcı sesi kullanılır."""
    tempo_carpan, ton_hiz_fark, ton_perde, son_es = _ton_profili(metin, kanca=kanca, rol=rol)
    klasor.mkdir(parents=True, exist_ok=True)
    d = str(dil or "tr").strip().lower()
    if d not in DIL_SESLERI:
        d = "tr"
    cfg = dil_ses_cfg(ses_cfg, d)
    girdi = tts_metni(metin, d)
    tercih = motor or str(cfg.get("motor") or ("yazgi" if d == "tr" else "edge"))
    desteklenen = ("yazgi", "edge") if d == "tr" else ("edge",)
    sira = ([tercih] if tercih in desteklenen or tercih == "sessiz" else []) + [m for m in desteklenen if m != tercih]
    if izin_sessiz and "sessiz" not in sira:
        sira.append("sessiz")
    son_hata = None
    for m in sira:
        if m == "yazgi":
            if not yazgi_var():
                continue
            ses = str(cfg.get("anlatici") or "male-01")
            tempo = round(float(cfg.get("yavas") or 0.98) * tempo_carpan, 3)
        elif m == "edge":
            ses = str(cfg.get("edge_anlatici") or DIL_SESLERI[d]["edge_anlatici"])
            tempo = 1.0
        else:
            ses, tempo = "sessiz", 1.0
        edge_hiz = _hiz_uygula(str(cfg.get("edge_hiz") or DIL_SESLERI[d]["edge_hiz"]), ton_hiz_fark)
        h = hashlib.sha1(f"{d}|{m}|{ses}|{tempo}|{edge_hiz}|{ton_perde}|{son_es}|{girdi}|u5".encode()).hexdigest()[:16]
        wav = klasor / f"{h}.wav"
        if wav.exists() and wav.stat().st_size > 1000:
            return wav, m
        ham = klasor / f"{h}.ham.{'mp3' if m == 'edge' else 'wav'}"
        try:
            if m == "yazgi":
                _yazgi(girdi, ses, ham)
            elif m == "edge":
                _edge(girdi, ses, edge_hiz, ham, ton_perde)
            else:
                _sessiz(girdi, ham)
            af = KIRP if m != "sessiz" else "anull"
            if m == "yazgi" and abs(tempo - 1.0) > 0.005:
                af += f",atempo={min(1.25, max(0.75, tempo)):.3f}"
            af += ",afade=t=in:d=0.005,areverse,afade=t=in:d=0.015,areverse"
            if m != "sessiz" and son_es > 0:
                af += f",apad=pad_dur={son_es:.2f}"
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
