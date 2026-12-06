"""16:9 yatay zemin klipleri: havuz tarama, bölüm etiketine göre sırayla dönüş, çapraz geçiş planı.

Klasör boşsa çağıran yedek yola (dikey panel + bulanık zemin) düşer. Bu modül yan etkisiz planlar;
dosya süresi `sure_al` ile enjekte edilebilir (test).
"""
from __future__ import annotations

import os
import random
import re
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .ortak import KOK, ayar, sure

TZ = ZoneInfo("Europe/Istanbul")
_TARIH = re.compile(r"(20\d{2}-\d{2}-\d{2})")

ON_EKLER = ("saju", "saman", "ortak")
UZANTILAR = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
VARSAYILAN_KLASOR = "klipler/uzun_bg"
VARSAYILAN_CAPRAZ = 0.6
# Adlandırılmış setler. Varsayılan dönüş yalnızca uzun_bg okur; yeniyil ayrıdır.
SETLER = {
    "yeniyil": {
        "klasor": "klipler/yeniyil",
        "ek_klasor": VARSAYILAN_KLASOR,
        "ek": ["ortak_02_fener.mp4", "ortak_03_karli_orman.mp4", "ortak_04_parlayan_agac.mp4"],
    },
}


def zemin_klasor(a: dict | None = None) -> Path:
    """Önce UZUN_BG_DIR, sonra ayar `uzun_bg.klasor`, yoksa `klipler/uzun_bg` (repo köküne göreli)."""
    env = (os.environ.get("UZUN_BG_DIR") or os.environ.get("UZUN_ZEMIN") or "").strip()
    if env:
        return Path(env)
    cfg = (a if a is not None else ayar()).get("uzun_bg") or {}
    k = str(cfg.get("klasor") or VARSAYILAN_KLASOR)
    p = Path(k)
    return p if p.is_absolute() else KOK / p


def capraz_sn(a: dict | None = None) -> float:
    cfg = (a if a is not None else ayar()).get("uzun_bg") or {}
    try:
        v = float(cfg.get("capraz_sn", VARSAYILAN_CAPRAZ))
    except (TypeError, ValueError):
        v = VARSAYILAN_CAPRAZ
    return max(0.0, min(v, 2.5))



def _parse_gun(v) -> date | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return (v.astimezone(TZ) if v.tzinfo else v).date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return (dt.astimezone(TZ) if dt.tzinfo else dt).date()
    except ValueError:
        pass
    m = _TARIH.search(s)
    if not m:
        return None
    try:
        return date.fromisoformat(m.group(1))
    except ValueError:
        return None


def zemin_gun(spec: dict | None = None, bugun: date | None = None) -> date:
    """İş emri tarihi: tarih / gun / zemin_gun / yayin_tarihi / publish_at / yayin_zamani,
    yoksa `id` içindeki YYYY-MM-DD, yoksa bugün (Europe/Istanbul)."""
    if spec:
        for k in ("tarih", "gun", "zemin_gun", "yayin_tarihi", "publish_at", "yayin_zamani"):
            g = _parse_gun(spec.get(k))
            if g:
                return g
        g = _parse_gun(spec.get("id"))
        if g:
            return g
    return bugun or datetime.now(TZ).date()


def _gunluk_sira(hav: list[dict], etiket: str, gun: date | None) -> list[dict]:
    """Ada göre sırayı, günün ordinaline göre kaydırır; kalanı tarihle kilitli karıştırır.

    İlk klip = sıralı havuz[ordinal % n] — ardışık günler (n≥2) farklı başlangıç verir.
    gun yoksa sıralama değişmez (testler için).
    """
    if not hav or gun is None:
        return list(hav)
    sira = list(hav)
    n = len(sira)
    bas = sira[gun.toordinal() % n]
    kalan = [x for x in sira if x["id"] != bas["id"]]
    random.Random(f"uzun-zemin:{gun.isoformat()}:{etiket}").shuffle(kalan)
    return [bas] + kalan


def on_ek(ad: str) -> str:
    """Dosya adı öneki: saju_01 / saman-2 / ortak.mp4 → ilgili etiket; tanımsız adlar ortak sayılır."""
    stem = Path(ad).stem.lower()
    for p in ON_EKLER:
        if stem == p or stem.startswith(p + "_") or stem.startswith(p + "-"):
            return p
    return "ortak"


def bolum_etiket(bolum: dict) -> str:
    """Açık `zemin` alanı, yoksa grup (saju/saman), yoksa ortak."""
    z = str(bolum.get("zemin") or "").strip().lower()
    if z in ON_EKLER:
        return z
    g = str(bolum.get("grup") or "").strip().lower()
    if g in ("saju", "saman"):
        return g
    return "ortak"


def havuz_tara(klasor: Path, sure_al=None) -> list[dict]:
    """[{id, yol, on_ek, sure}] — ada göre sıralı. Okunamayan veya < 0,5 sn klipler atlanır."""
    k = Path(klasor) if klasor else Path()
    if not k.is_dir():
        return []
    olc = sure_al or sure
    out: list[dict] = []
    for p in sorted(k.iterdir(), key=lambda x: x.name.lower()):
        if p.suffix.lower() not in UZANTILAR or p.name.startswith("."):
            continue
        try:
            d = float(olc(p))
        except Exception:  # noqa: BLE001
            continue
        if d < 0.5:
            continue
        out.append({"id": p.stem, "yol": p, "on_ek": on_ek(p.name), "sure": d})
    return out



def _kok_yol(k: str, kok: Path) -> Path:
    p = Path(k)
    return p if p.is_absolute() else kok / p


def zemin_havuzu(spec: dict | None = None, a: dict | None = None, sure_al=None,
                 kok: Path | None = None) -> list[dict]:
    """İş emrindeki `zemin_seti` varsa o set + ek dosyalar; yoksa varsayılan uzun_bg (UZUN_BG_DIR geçerli).

    `yeniyil`: klipler/yeniyil/* ve uzun_bg içinden ortak_02_fener, ortak_03_karli_orman, ortak_04_parlayan_agac.
    Varsayılan havuz yeniyil klasörünü okumaz.
    """
    kok = kok or KOK
    set_adi = str((spec or {}).get("zemin_seti") or "").strip().lower()
    if not set_adi:
        return havuz_tara(zemin_klasor(a), sure_al)
    cfg = SETLER.get(set_adi)
    if not cfg:
        return []
    havuz = havuz_tara(_kok_yol(cfg["klasor"], kok), sure_al)
    ids = {x["id"] for x in havuz}
    ek_dir = _kok_yol(cfg.get("ek_klasor") or VARSAYILAN_KLASOR, kok)
    olc = sure_al or sure
    for ad in cfg.get("ek") or []:
        p = ek_dir / ad
        if p.suffix.lower() not in UZANTILAR or p.name.startswith(".") or not p.is_file():
            continue
        try:
            d = float(olc(p))
        except Exception:  # noqa: BLE001
            continue
        if d < 0.5 or p.stem in ids:
            continue
        havuz.append({"id": p.stem, "yol": p, "on_ek": on_ek(p.name), "sure": d})
        ids.add(p.stem)
    havuz.sort(key=lambda x: str(x["id"]).lower())
    return havuz


def _adaylar(
    havuz: list[dict],
    etiket: str,
    son_id: str | None,
    isaret: dict[str, int],
    gun: date | None = None,
    sira: dict | None = None,
    kullanilan: set[str] | None = None,
) -> dict:
    """Tüm havuzu tekrarsız kuyruk (shuffle queue) olarak kullanır.

    21 klibin tamamı bitmeden hiçbir klip ikinci kez seçilmez; önce bölüm etiketine
    uygun kullanılmamış klipler (tema önceliği), sonra kullanılmamış ortak klipler,
    ardından havuzdaki kalan kullanılmamış klipler seçilir. Aynı id peş peşe gelmez.
    """
    bellek = sira if sira is not None else {}
    kull = kullanilan if kullanilan is not None else set()
    if len(kull) >= len(havuz):
        kull.clear()

    def hazir(hav: list[dict], anahtar: str) -> list[dict]:
        if not hav:
            return []
        if anahtar not in bellek:
            bellek[anahtar] = _gunluk_sira(hav, anahtar, gun)
        return bellek[anahtar]

    tercih = [k for k in havuz if k["on_ek"] == etiket]
    ortak = [k for k in havuz if k["on_ek"] == "ortak"]
    if etiket == "ortak":
        gruplar = [
            (hazir(ortak or list(havuz), "p:ortak"), "p:ortak"),
            (hazir([k for k in havuz if k not in (ortak or havuz)], "y:ortak"), "y:ortak"),
        ]
    else:
        gruplar = [
            (hazir(tercih, f"p:{etiket}"), f"p:{etiket}"),
            (hazir(ortak, "p:ortak"), "p:ortak"),
            (hazir([k for k in havuz if k["on_ek"] not in (etiket, "ortak")], f"y:{etiket}"), f"y:{etiket}"),
        ]

    def sec_kullanilmamis(hav: list[dict], anahtar: str) -> dict | None:
        if not hav:
            return None
        i = isaret.get(anahtar, 0) % len(hav)
        for j in range(len(hav)):
            k = hav[(i + j) % len(hav)]
            if k["id"] not in kull and k["id"] != son_id:
                isaret[anahtar] = (i + j + 1) % len(hav)
                kull.add(k["id"])
                return k
        return None

    for grp, anahtar in gruplar:
        secilen = sec_kullanilmamis(grp, anahtar)
        if secilen is not None:
            return secilen

    # Tüm havuzda yalnız son_id kaldıysa yeni tura geç (peş peşe tekrarı engelle)
    if len(havuz) > 1:
        kull.clear()
        for grp, anahtar in gruplar:
            secilen = sec_kullanilmamis(grp, anahtar)
            if secilen is not None:
                return secilen
    k0 = havuz[0]
    kull.add(k0["id"])
    return k0


def zemin_parcalari(bolumler: list[dict], araliklar: list[tuple[float, float]],
                    havuz: list[dict], capraz: float = VARSAYILAN_CAPRAZ,
                    gun: date | None = None) -> list[dict]:
    """Tüm videoyu zemin klipleriyle doldurur (havuz bitmeden hiçbir klip tekrar etmez).

    Dönüş: [{id, yol, on_ek, bas, sure, capraz}] — `sure` klibin oynatma süresi (kaynak, döngü dahil);
    `capraz` bir sonraki klibe geçiş (son parçada 0). Benzersiz süre: sum(sure) - sum(capraz) = toplam.
    Aynı klip peş peşe gelmez (havuzda başka klip varken); tek klipte süre uzatılır (döngü), yeni parça açılmaz.
    `gun` verilirse her önek havuzu o güne göre kaydırılır ve karıştırılır (yeniyil seti dahil).
    """
    if not havuz or not araliklar:
        return []
    hedef = float(araliklar[-1][1])
    if hedef <= 0:
        return []
    capraz = max(0.0, float(capraz))
    out: list[dict] = []
    t = 0.0
    son_id: str | None = None
    isaret: dict[str, int] = {}
    sira: dict[str, list[dict]] = {}
    kullanilan: set[str] = set()

    def bolum_i(an: float) -> int:
        for i, (b, e) in enumerate(araliklar):
            if an < e - 1e-9:
                return i
        return len(araliklar) - 1

    while t < hedef - 1e-6:
        i = bolum_i(t)
        etiket = bolum_etiket(bolumler[i] if i < len(bolumler) else {})
        k = _adaylar(havuz, etiket, son_id, isaret, gun=gun, sira=sira, kullanilan=kullanilan)
        kalan = hedef - t
        bolum_bit = float(araliklar[i][1])
        kalan_bolum = bolum_bit - t
        esik = max(0.5, capraz + 0.3)
        # Bölüm sınırında kısa kuyruk: önceki klibi uzat, sonraki bölüm kendi etiketini seçsin
        if i < len(araliklar) - 1 and 0 < kalan_bolum < esik and out:
            out[-1]["sure"] = round(out[-1]["sure"] + kalan_bolum, 3)
            t += kalan_bolum
            continue
        kullan = min(float(k["sure"]), kalan)
        if i < len(araliklar) - 1:
            kullan = min(kullan, max(kalan_bolum, 0.0))
        # Videonun sonundaki çok kısa kuyruk: yeni parça açma
        if 0 < kalan - kullan < esik:
            kullan = kalan
        if out and out[-1]["id"] == k["id"]:
            out[-1]["sure"] = round(out[-1]["sure"] + kullan, 3)
            t += kullan
            continue
        out.append({"id": k["id"], "yol": k["yol"], "on_ek": k["on_ek"],
                    "bas": round(t, 3), "sure": round(kullan, 3), "capraz": 0.0})
        son_id = k["id"]
        t += kullan

    # Çapraz geçiş: her iç sınırda, her iki parçanın ~1/3'ünü aşmayacak şekilde
    for i in range(len(out) - 1):
        c = min(capraz, out[i]["sure"] * 0.35, out[i + 1]["sure"] * 0.35)
        if c < 0.15:
            c = 0.0
        out[i]["capraz"] = round(c, 3)
        # Kaynakta geçiş karesi için önceki klibin oynatmasını uzat (benzersiz süre aynı kalsın)
        if c > 0:
            out[i]["sure"] = round(out[i]["sure"] + c, 3)

    # bas: bir sonraki, önceki bas + sure - capraz
    bas = 0.0
    for p in out:
        p["bas"] = round(bas, 3)
        bas = p["bas"] + p["sure"] - p["capraz"]
    return out


def benzersiz_sure(parcalar: list[dict]) -> float:
    if not parcalar:
        return 0.0
    return round(sum(p["sure"] for p in parcalar) - sum(p["capraz"] for p in parcalar), 3)
