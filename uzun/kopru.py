"""Kanal bazli haftalik uzun video eslesmesi (her dil yalnizca kendi kanalina baglanir)."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .ortak import KOK, oku_json, yaz_json
from .yt import video_id_gecerli

TZ = ZoneInfo("Europe/Istanbul")
DILLER = ("tr", "en", "ko")
VARSAYILAN_DOSYA = KOK / "kopru" / "haftalik_uzunlar.json"


def hafta_anahtari(tarih: str | date | datetime | None = None) -> str:
    if isinstance(tarih, str) and len(tarih.strip()) == 8 and "-W" in tarih.upper():
        return tarih.strip().upper()
    if isinstance(tarih, datetime):
        d = (tarih.astimezone(TZ) if tarih.tzinfo else tarih).date()
    elif isinstance(tarih, date):
        d = tarih
    elif isinstance(tarih, str) and tarih.strip():
        d = date.fromisoformat(tarih.strip()[:10])
    else:
        d = datetime.now(TZ).date()
    iso = d.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def yukle(yol: Path = VARSAYILAN_DOSYA) -> dict:
    veri = oku_json(Path(yol), None)
    if not isinstance(veri, dict):
        return {"surum": 1, "son_hafta": "", "haftalar": {}}
    veri.setdefault("surum", 1)
    veri.setdefault("son_hafta", "")
    veri.setdefault("haftalar", {})
    return veri


def kaydet(
    yol: Path = VARSAYILAN_DOSYA,
    *,
    dil: str,
    video_id: str,
    pilot_id: str,
    baslik: str,
    hafta: str | None = None,
    yayin_zamani: str = "",
) -> dict:
    d = str(dil or "").strip().lower()
    if d not in DILLER:
        raise ValueError(f"gecersiz dil: {d}")
    if not video_id_gecerli(video_id):
        raise ValueError("video_id gecersiz")
    h = hafta_anahtari(hafta)
    p = Path(yol)
    veri = yukle(p)
    haftalar = veri["haftalar"]
    kayit = haftalar.setdefault(h, {})
    kayit[d] = {
        "dil": d,
        "pilot_id": str(pilot_id).strip(),
        "video_id": video_id,
        "url": f"https://youtu.be/{video_id}",
        "baslik": str(baslik).strip()[:100],
        "yayin_zamani": str(yayin_zamani or "").strip(),
        "guncellendi": datetime.now(TZ).isoformat(timespec="seconds"),
    }
    veri["son_hafta"] = max(haftalar.keys())
    p.parent.mkdir(parents=True, exist_ok=True)
    yaz_json(p, veri)
    return veri


def hafta_kaydi(veri: dict, hafta: str | None = None) -> tuple[str, dict]:
    haftalar = (veri or {}).get("haftalar") or {}
    if not haftalar:
        return "", {}
    h = hafta_anahtari(hafta) if hafta else (veri.get("son_hafta") or max(haftalar.keys()))
    return h, dict(haftalar.get(h) or {})


def kanal_kaydi(veri: dict, dil: str, hafta: str | None = None) -> dict | None:
    d = str(dil or "tr").strip().lower()
    if d not in DILLER:
        raise ValueError(f"gecersiz dil: {d}")
    _, kayit = hafta_kaydi(veri, hafta)
    o = kayit.get(d)
    return dict(o) if isinstance(o, dict) else None


def hedef_video_id(veri: dict, dil: str, hafta: str | None = None) -> str | None:
    o = kanal_kaydi(veri, dil, hafta)
    return o.get("video_id") if o else None
