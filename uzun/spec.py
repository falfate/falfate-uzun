"""İş emri (spec): Fernet ile şifreli gelir, burada çözülür ve doğrulanır.

Şifreli biçim: Fernet( zlib( JSON ) ), anahtar UZUN_SPEC_KEY. Çözülen metin günlüğe yazılmaz.
"""
from __future__ import annotations

import json
import re
import zlib

from .ortak import KLIP, oku_json
from .zemin import SETLER

SURUM = 1
SURUMLER = (1, 2, 3)
TTL_SN = 3 * 24 * 3600  # 3 günden eski iş emri reddedilir (yeniden oynatmaya karşı)
ROLLER = ("kanca", "govde", "kapanis")
DILLER = ("tr", "en", "ko")
KATEGORILER = ("haftalik", "aylik", "yillik")
_ID = re.compile(r"^[0-9A-Za-z_-]{1,40}$")
_PLAYLIST = re.compile(r"^[A-Za-z0-9_-]{10,64}$")
_URL_METIN = re.compile(r"(https?://|www\.|\b[a-z0-9-]+\.(com|net|org|io|dev|app)\b)", re.I)
_KONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_ASS_OZEL = re.compile(r"[{}\\]")


def sifrele(spec: dict, anahtar: str | bytes) -> str:
    from cryptography.fernet import Fernet
    ham = zlib.compress(json.dumps(spec, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)
    return Fernet(anahtar).encrypt(ham).decode("ascii")


def coz(token: str, anahtar: str | bytes, ttl: int | None = TTL_SN) -> dict:
    from cryptography.fernet import Fernet, InvalidToken
    try:
        ham = Fernet(anahtar).decrypt(token.strip().encode("ascii"), ttl=ttl)
    except InvalidToken:
        raise ValueError("iş emri çözülemedi (anahtar yanlış, veri bozuk ya da süresi geçmiş)") from None
    return json.loads(zlib.decompress(ham).decode("utf-8"))


def klipler() -> dict:
    return (oku_json(KLIP / "manifest.json", {}) or {}).get("klipler") or {}


def bolum_klipleri(bolum: dict, manifest: dict | None = None) -> list[str]:
    """Bölümün klip listesi: açık 'klipler' ya da 'grup' (ör. saju → saju_1..4)."""
    m = manifest if manifest is not None else klipler()
    if bolum.get("klipler"):
        return list(bolum["klipler"])
    g = bolum.get("grup")
    return sorted((k for k, v in m.items() if v.get("grup") == g), key=lambda k: int(k.rsplit("_", 1)[1]))


def _metin_ok(s, ad: str, hatalar: list[str], en_fazla: int, url_yasak: bool = True) -> None:
    if not isinstance(s, str) or not s.strip():
        hatalar.append(f"{ad}: boş")
        return
    if len(s) > en_fazla:
        hatalar.append(f"{ad}: çok uzun ({len(s)} > {en_fazla})")
    if _KONTROL.search(s):
        hatalar.append(f"{ad}: kontrol karakteri")
    if url_yasak and _URL_METIN.search(s):
        hatalar.append(f"{ad}: adres/URL içeremez")


def dogrula(spec: dict, kuru: bool = False) -> list[str]:
    """Hata listesi (boşsa geçerli). Hata metinleri içerik metnini İÇERMEZ (günlüğe gidebilir)."""
    h: list[str] = []
    if not isinstance(spec, dict):
        return ["spec sözlük değil"]
    if spec.get("surum") not in SURUMLER:
        h.append("surum desteklenmiyor")
    if not _ID.match(str(spec.get("id") or "")):
        h.append("id biçimi geçersiz")
    if spec.get("kategori") is not None and spec.get("kategori") not in KATEGORILER:
        h.append("kategori yalnizca haftalik, aylik veya yillik olabilir")
    if (spec.get("dil") or "tr") not in DILLER:
        h.append("dil yalnızca tr, en veya ko olabilir")
    _metin_ok(spec.get("baslik"), "baslik", h, 100)
    if spec.get("kapak_metni") is not None:
        _metin_ok(spec.get("kapak_metni"), "kapak_metni", h, 40)
    if "aciklama" in spec:
        _metin_ok(spec.get("aciklama"), "aciklama", h, 2500)
    if spec.get("kaynak_notu") is not None:
        _metin_ok(spec.get("kaynak_notu"), "kaynak_notu", h, 200)
    if spec.get("not") is not None:
        _metin_ok(spec.get("not"), "not", h, 600)
    et = spec.get("etiketler") or []
    if not isinstance(et, list) or len(et) > 15 or any(not isinstance(x, str) or len(x) > 40 or _KONTROL.search(x) for x in et):
        h.append("etiketler geçersiz (≤15, her biri ≤40)")
    zs = spec.get("zemin_seti")
    if zs is not None and zs != "":
        if not isinstance(zs, str) or zs.strip().lower() not in SETLER:
            h.append("zemin_seti geçersiz")
    pl = spec.get("playlistler") or []
    if not isinstance(pl, list) or len(pl) > 4 or any(not _PLAYLIST.match(str(x)) for x in pl):
        h.append("playlistler geçersiz")
    ky = spec.get("kaynaklar") or []
    if not isinstance(ky, list) or len(ky) > 12:
        h.append("kaynaklar geçersiz")
    else:
        for i, k in enumerate(ky):
            if not isinstance(k, dict):
                h.append(f"kaynak {i}: sözlük değil")
                continue
            _metin_ok(k.get("ad"), f"kaynak {i} ad", h, 160)
            u = str(k.get("url") or "")
            if not re.match(r"^https://[A-Za-z0-9.-]+\.[A-Za-z]{2,}(/[^\s<>\"]*)?$", u) or len(u) > 300:
                h.append(f"kaynak {i}: url https olmalı")
    bolumler = spec.get("bolumler")
    if not isinstance(bolumler, list) or not (3 <= len(bolumler) <= 16):
        h.append("bolumler 3–16 olmalı")
        return h
    m = klipler()
    kelime = 0
    for i, b in enumerate(bolumler):
        if not isinstance(b, dict):
            h.append(f"bölüm {i}: sözlük değil")
            continue
        _metin_ok(b.get("ad"), f"bölüm {i} ad", h, 60)
        if b.get("rol", "govde") not in ROLLER:
            h.append(f"bölüm {i}: rol geçersiz")
        if b.get("diyagram") is not None:
            dg = b["diyagram"]
            if not isinstance(dg, dict):
                h.append(f"bölüm {i}: diyagram sözlük değil")
            else:
                tip = dg.get("tip")
                if tip not in ("kontrast", "dongu"):
                    h.append(f"bölüm {i}: diyagram tipi kontrast veya dongu olmalı")
                _metin_ok(dg.get("baslik"), f"bölüm {i} diyagram baslik", h, 60)
                ogeler = dg.get("ogeler")
                beklenen = 2 if tip == "kontrast" else 3
                if not isinstance(ogeler, list) or len(ogeler) != beklenen:
                    h.append(f"bölüm {i}: diyagram ogeler {beklenen} adet olmalı")
                else:
                    for j, og in enumerate(ogeler):
                        _metin_ok(og, f"bölüm {i} diyagram oge {j}", h, 60)
        ks = bolum_klipleri(b, m)
        if not ks or len(ks) > 8 or any(k not in m for k in ks):
            h.append(f"bölüm {i}: klip kimliği geçersiz")
        cs = b.get("cumleler")
        if not isinstance(cs, list) or not (1 <= len(cs) <= 35):
            h.append(f"bölüm {i}: cümle sayısı 1–80")
            continue
        for j, c in enumerate(cs):
            if not isinstance(c, dict):
                h.append(f"bölüm {i} cümle {j}: sözlük değil")
                continue
            _metin_ok(c.get("ses"), f"bölüm {i} cümle {j} ses", h, 320)
            if c.get("ekran") is not None:
                _metin_ok(c.get("ekran"), f"bölüm {i} cümle {j} ekran", h, 160)
                if isinstance(c.get("ekran"), str) and _ASS_OZEL.search(c["ekran"]):
                    h.append(f"bölüm {i} cümle {j}: ekran metninde {{ }} \\ olamaz")
            if isinstance(c.get("ses"), str):
                if _ASS_OZEL.search(c["ses"]):
                    h.append(f"bölüm {i} cümle {j}: metinde {{ }} \\ olamaz")
                kelime += len(c["ses"].split())
    alt = 30 if kuru else 200
    if not (alt <= kelime <= 6500):
        h.append(f"toplam kelime {kelime}, beklenen {alt}–6500")
    if bolumler and isinstance(bolumler[0], dict) and bolumler[0].get("rol") != "kanca":
        h.append("ilk bölüm kanca olmalı")
    return h
