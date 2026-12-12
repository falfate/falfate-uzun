"""Hikâye Serisi ("Sen Olsan Ne Yapardın?") Sinematik Ses Yönetmeni.

Cümleleri duygusal tonuna, nefes duraklarına ('...') ve dramatik kırılmalara
('03:14', alıntılar, iç ses, final sorusu) göre bloklara ayırır; her bloğu
farklı hız (rate), ses perdesi (pitch) ve sessizlik süresiyle seslendirir.
"""
from __future__ import annotations

import asyncio
import hashlib
import re
import subprocess
import tempfile
import time
from pathlib import Path

from uzun.ortak import log
from uzun.tts import KIRP, seslendir as _yedek_seslendir

VARSAYILAN_SES = "tr-TR-AhmetNeural"

MODLAR: dict[str, dict[str, float | str]] = {
    "anlati": {"rate": "-2%", "pitch": "0Hz", "on_es": 0.0, "arka_es": 0.38},
    "gerilim": {"rate": "-5%", "pitch": "-1Hz", "on_es": 0.12, "arka_es": 0.52},
    "ic_ses": {"rate": "-4%", "pitch": "-1Hz", "on_es": 0.10, "arka_es": 0.45},
    "muhur": {"rate": "-5%", "pitch": "-1Hz", "on_es": 0.15, "arka_es": 0.62},
    "soru": {"rate": "-3%", "pitch": "0Hz", "on_es": 0.10, "arka_es": 0.45},
}


def _tr_bas_harf_buyuk(eslesme: re.Match[str]) -> str:
    kelime = eslesme.group(0)
    ilk = kelime[0]
    kalan = kelime[1:].replace("İ", "i").replace("I", "ı").lower()
    return ilk + kalan


def tts_metni_hazirla(metin: str) -> str:
    """Altyazıyı bozmadan, TTS'in ARAS/KAAN/MİRA gibi kelimeleri harf harf kodlamasını önler."""
    temiz = str(metin or "").strip()
    temiz = re.sub(r"\b03:14\b", "üç on dört", temiz)
    return re.sub(r"\b[A-ZÇĞİÖŞÜ]{2,}\b", _tr_bas_harf_buyuk, temiz)


def _cumlelere_ayir_temel(metin: str) -> list[str]:
    temiz = re.sub(r"\s+", " ", str(metin or "")).strip()
    if not temiz:
        return []
    parcalar = re.split(r"(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜ\"«])", temiz)
    out: list[str] = []
    for p in parcalar:
        p = p.strip()
        if not p:
            continue
        if len(p) > 220 and ";" in p:
            out.extend(x.strip() for x in p.split(";") if x.strip())
        else:
            out.append(p)
    return out


def mod_belirle(parca: str, *, onceki_iki_nokta: bool = False, onceki_uc_nokta: bool = False) -> str:
    """Metin parçasının dramatik okuma tonunu belirler."""
    s = str(parca or "").strip()
    low = s.lower()
    if onceki_iki_nokta:
        return "muhur"
    if onceki_uc_nokta:
        return "gerilim"
    if s.endswith("?"):
        return "soru"

    gerilim_izleri = (
        "03:14",
        "üçü on dört",
        "eli gitmedi",
        "eli yine gitmedi",
        "parmakları yine dondu",
        "gözlerini kapattı",
        "ilk düğüm açılıyor",
        "asıl gece şimdi başlıyor",
    )
    if any(k in low for k in gerilim_izleri) or s.endswith("..."):
        return "gerilim"

    muhur_izleri = (
        "yazıtta yazanlar",
        "yorumlara ",
        "karanlık bir harita",
        "tek bir hikâye",
    )
    if any(k in low for k in muhur_izleri):
        return "muhur"

    ic_ses_izleri = (
        "diye geçirdi içinden",
        "mırıldandı:",
        "fısıldadı:",
        "hatırlamadı.",
        "artık bugün olacak",
        "unutuyordu",
        "kalkmak istemiyordu",
        "kapılmayacaktı bugün",
        "çok daha kolaydı",
        "sarsılmaz biri",
        "taş gibi birikmiş",
        "silinmiş bir izin",
    )
    if any(k in low for k in ic_ses_izleri) or "içinden" in low:
        return "ic_ses"

    return "anlati"


def _blok_olustur(metin: str, mod: str, *, on_es: float | None = None, arka_es: float | None = None) -> dict:
    cfg = MODLAR.get(mod, MODLAR["anlati"])
    return {
        "metin": metin.strip(),
        "mod": mod if mod in MODLAR else "anlati",
        "rate": str(cfg["rate"]),
        "pitch": str(cfg["pitch"]),
        "on_es": float(cfg["on_es"] if on_es is None else on_es),
        "arka_es": float(cfg["arka_es"] if arka_es is None else arka_es),
    }


def metni_bloklara_ayir(metin: str) -> list[dict]:
    """Metni nefes durakları ('...'), alıntı (':') ve ritim bloklarına böler."""
    bloklar: list[dict] = []
    for cumle in _cumlelere_ayir_temel(metin):
        if "..." in cumle and not cumle.endswith("..."):
            parcalar = [x.strip() for x in re.split(r"\.\.\.\s*", cumle) if x.strip()]
            if len(parcalar) >= 2:
                ilk = parcalar[0].rstrip(".") + "..."
                bloklar.append(_blok_olustur(ilk, mod_belirle(ilk), arka_es=0.42))
                for idx, devam in enumerate(parcalar[1:], start=1):
                    son_mu = idx == len(parcalar) - 1
                    bloklar.append(
                        _blok_olustur(
                            devam if son_mu else (devam.rstrip(".") + "..."),
                            mod_belirle(devam, onceki_uc_nokta=True),
                            on_es=0.08,
                            arka_es=None if son_mu else 0.42,
                        )
                    )
                continue

        if ":" in cumle and not cumle.endswith(":"):
            sol, sag = cumle.split(":", 1)
            sol_t, sag_t = sol.strip(), sag.strip()
            if sol_t and sag_t and not re.search(r"\d$", sol_t):
                baslik_parca = sol_t + ":"
                bloklar.append(_blok_olustur(baslik_parca, mod_belirle(baslik_parca), arka_es=0.42))
                bloklar.append(
                    _blok_olustur(sag_t, mod_belirle(sag_t, onceki_iki_nokta=True), on_es=0.08)
                )
                continue

        if cumle.endswith("?") and len(cumle) > 85 and ", " in cumle:
            secenekler = [x.strip() for x in cumle.split(", ") if x.strip()]
            if len(secenekler) >= 2:
                for idx, sec in enumerate(secenekler):
                    son_mu = idx == len(secenekler) - 1
                    parca_metin = sec if son_mu else (sec + ",")
                    bloklar.append(
                        _blok_olustur(
                            parca_metin,
                            "soru",
                            on_es=0.25 if idx == 0 else 0.06,
                            arka_es=0.80 if son_mu else 0.36,
                        )
                    )
                continue

        bloklar.append(_blok_olustur(cumle, mod_belirle(cumle)))
    return bloklar


def sahne_bloklari(sahne: dict) -> list[dict]:
    """Sahne JSON'unda özel 'bloklar' varsa onu kullanır, yoksa otomatik ayrıştırır."""
    ozel = sahne.get("bloklar")
    if isinstance(ozel, list) and ozel:
        out: list[dict] = []
        for b in ozel:
            if not isinstance(b, dict) or not str(b.get("metin") or "").strip():
                continue
            mod = str(b.get("mod") or mod_belirle(str(b["metin"]))).strip()
            out.append(
                _blok_olustur(
                    str(b["metin"]),
                    mod,
                    on_es=float(b["on_es"]) if "on_es" in b else None,
                    arka_es=float(b["arka_es"]) if "arka_es" in b else None,
                )
            )
        if out:
            return out
    return metni_bloklara_ayir(str(sahne.get("metin") or ""))


def _calistir_async(coro) -> None:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(coro)
        return
    import threading

    hata: list[BaseException] = []

    def _hedef():
        try:
            asyncio.run(coro)
        except BaseException as exc:  # noqa: BLE001
            hata.append(exc)

    t = threading.Thread(target=_hedef)
    t.start()
    t.join()
    if hata:
        raise hata[0]


async def _edge_kaydet(metin: str, ses: str, rate: str, pitch: str, mp3_yol: Path) -> None:
    import edge_tts

    iletisim = edge_tts.Communicate(text=metin, voice=ses, rate=rate, pitch=pitch)
    await iletisim.save(str(mp3_yol))


def seslendir_blok(
    blok: dict,
    *,
    motor: str | None = None,
    ses_cfg: dict | None = None,
    klasor: Path,
    izin_sessiz: bool = False,
    dil: str = "tr",
) -> tuple[Path, str]:
    """Tek dramatik bloğu edge-tts rate/pitch parametreleriyle 48kHz stereo WAV'a çevirir."""
    okunacak_metin = tts_metni_hazirla(str(blok["metin"]))
    tercih = (motor or "").strip().lower()
    if tercih in ("yazgi", "sessiz") or dil != "tr":
        return _yedek_seslendir(
            okunacak_metin,
            motor=tercih or None,
            ses_cfg=ses_cfg or {},
            kanca=False,
            klasor=klasor,
            izin_sessiz=izin_sessiz,
            dil=dil,
        )

    klasor.mkdir(parents=True, exist_ok=True)
    ses = str((ses_cfg or {}).get("edge_anlatici") or (ses_cfg or {}).get("edge_ses") or VARSAYILAN_SES).strip()
    rate = str(blok.get("rate") or "-8%")
    pitch = str(blok.get("pitch") or "-3Hz")
    anahtar = hashlib.sha256(f"{ses}|{rate}|{pitch}|{okunacak_metin}|v2".encode("utf-8")).hexdigest()[:20]
    hedef_wav = klasor / f"sin_{anahtar}.wav"
    if hedef_wav.exists() and hedef_wav.stat().st_size > 1000:
        return hedef_wav, "edge-sinematik"

    son_hata: BaseException | None = None
    for deneme in range(4):
        try:
            with tempfile.TemporaryDirectory() as tmp:
                ham_mp3 = Path(tmp) / "ham.mp3"
                _calistir_async(_edge_kaydet(okunacak_metin, ses, rate, pitch, ham_mp3))
                af = f"{KIRP},afade=t=in:d=0.008,areverse,afade=t=in:d=0.015,areverse,aformat=sample_rates=48000:channel_layouts=stereo"
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-loglevel",
                        "error",
                        "-i",
                        str(ham_mp3),
                        "-af",
                        af,
                        "-ar",
                        "48000",
                        "-ac",
                        "2",
                        str(hedef_wav),
                    ],
                    check=True,
                    timeout=120,
                )
            if hedef_wav.exists() and hedef_wav.stat().st_size > 1000:
                return hedef_wav, "edge-sinematik"
        except Exception as exc:  # noqa: BLE001
            son_hata = exc
            log(f"Sinematik edge-tts deneme {deneme + 1}/4 başarısız: {type(exc).__name__}: {exc}")
            time.sleep(0.6 * (deneme + 1))

    if izin_sessiz:
        return _yedek_seslendir(
            okunacak_metin,
            motor="sessiz",
            ses_cfg=ses_cfg or {},
            kanca=False,
            klasor=klasor,
            izin_sessiz=True,
            dil=dil,
        )
    raise RuntimeError(f"Sinematik edge-tts başarısız oldu: {type(son_hata).__name__}: {son_hata}")