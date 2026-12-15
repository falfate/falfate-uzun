"""Komut satırı.

  python -m uzun kuru [--spec ornek/ornek_spec.json] [--cikti cikti/kuru] [--tam]   # secret gerekmez
  python -m uzun coz --cikti DIR            # env SPEC_IN (şifreli) + UZUN_SPEC_KEY → DIR/spec.json
  python -m uzun render --spec F --cikti DIR
  python -m uzun denetle --cikti DIR [--kuru]
  python -m uzun yukle --spec F --cikti DIR   # YouTube PRIVATE + oynatma listeleri → DIR/sonuc.json
  python -m uzun bildir --spec F --cikti DIR  # Telegram önizleme + düğmeler
  python -m uzun yayin --eylem onayla|reddet --video-id ID [--publish-at ISO] [--playlistler A,B]

Hiçbir komut içerik metnini (başlık, açıklama, anlatım) günlüğe yazmaz.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .ortak import KOK, ayar, log, oku_json, yaz_json


def _spec(yol: str) -> dict:
    return json.loads(Path(yol).read_text(encoding="utf-8"))


def _cikti_yaz(ad: str, deger: str) -> None:
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a", encoding="utf-8") as f:
            f.write(f"{ad}={deger}\n")


def k_coz(a) -> int:
    from .spec import coz, dogrula
    ham = os.environ.get("SPEC_IN") or ""
    anahtar = os.environ.get("UZUN_SPEC_KEY") or ""
    if not ham or not anahtar:
        log("SPEC_IN ya da UZUN_SPEC_KEY yok")
        return 2
    spec = coz(ham, anahtar)
    h = dogrula(spec)
    if h:
        log("İş emri geçersiz: " + "; ".join(h))
        return 3
    cikti = Path(a.cikti)
    cikti.mkdir(parents=True, exist_ok=True)
    os.chmod(cikti, 0o700)
    yaz_json(cikti / "spec.json", spec)
    log(f"İş emri çözüldü: {spec['id']} ({len(spec['bolumler'])} bölüm)")
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a", encoding="utf-8") as f:
            f.write(f"is_id={spec['id']}\n")
    return 0


def k_render(a, kuru: bool = False) -> int:
    from .render import render
    render(_spec(a.spec), Path(a.cikti), kuru=kuru)
    return 0


def k_denetle(a) -> int:
    from .qa import denetle
    p = ayar()["kuru" if a.kuru else "tam"]
    bant = None if a.kuru else tuple(ayar().get("sure_bandi_sn", [240, 450]))
    h = denetle(Path(a.cikti) / "video.mp4", genislik=p["genislik"], yukseklik=p["yukseklik"], bant=bant,
                lufs=float(ayar().get("loudness_lufs", -14)), tavan=float(ayar().get("sure_tavan_sn", 540)))
    if h:
        log("Denetim başarısız: " + "; ".join(h))
        return 4
    log("Denetim geçti")
    return 0


def k_kuru(a) -> int:
    from .render import render
    from .qa import olc
    spec = _spec(a.spec)
    meta = render(spec, Path(a.cikti), kuru=not a.tam, onizleme=False)
    o = olc(Path(a.cikti) / "video.mp4")
    log(f"Kuru çalışma: {o['genislik']}x{o['yukseklik']}, {o['sure']:.1f} sn, {o['lufs']} LUFS, "
        f"süre: {meta['zaman']}")
    return 0


def k_yukle(a) -> int:
    from .yt import YouTube
    spec = _spec(a.spec)
    cikti = Path(a.cikti)
    meta = oku_json(cikti / "meta.json", {})
    dil = str(spec.get("dil") or "tr").strip().lower()
    yt = YouTube(dil=dil)
    vid = yt.yukle_private(cikti / "video.mp4", spec["baslik"], meta.get("aciklama") or "",
                           spec.get("etiketler") or [], dil=dil)
    kapak = cikti / "kapak.jpg"
    kapak_ok = yt.kucuk_resim(vid, kapak) if kapak.exists() else False
    listeler = list(spec.get("playlistler") or [])
    try:
        kat_pl = yt.kanal_duzenle(spec.get("kategori") or "haftalik")
        if kat_pl and kat_pl not in listeler:
            listeler.insert(0, kat_pl)
    except Exception as e:  # noqa: BLE001
        log(f"Kanal listeleri duzenlenemedi: {type(e).__name__}")
    eklenen = 0
    for pl in listeler:
        try:
            yt.playlist_ekle(vid, pl)
            eklenen += 1
        except Exception as e:  # noqa: BLE001
            log(f"Oynatma listesine eklenemedi: {type(e).__name__}")
    yaz_json(cikti / "sonuc.json", {"video_id": vid, "dil": dil, "id": spec["id"], "url": f"https://youtu.be/{vid}", "playlist": eklenen, "kapak": kapak_ok})
    log(f"Yükleme tamam: private, {eklenen} oynatma listesi")
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a", encoding="utf-8") as f:
            f.write(f"video_id={vid}\ndil={dil}\n")
    return 0


def k_bildir(a) -> int:
    from .tg import Telegram, klavye
    spec = _spec(a.spec)
    cikti = Path(a.cikti)
    meta = oku_json(cikti / "meta.json", {})
    vid = (oku_json(cikti / "sonuc.json", {}) or {}).get("video_id") or ""
    sure = int(meta.get("sure") or 0)
    cap = (f"🎬 [{str(spec.get('dil') or 'tr').strip().upper()}] Uzun video hazır (YouTube'da PRIVATE)\n{spec['baslik']}\n"
           f"Süre {sure // 60}:{sure % 60:02d} · {len(meta.get('bolumler') or [])} bölüm\n"
           f"https://youtu.be/{vid}\nOnaylarsan 19:30 TSİ'de herkese açılır.")
    tg = Telegram()
    oniz = cikti / "onizleme.mp4"
    lim = int(ayar().get("onizleme", {}).get("en_fazla_mb", 45)) * 1_000_000
    if oniz.exists() and oniz.stat().st_size < lim:
        tg.video(oniz, cap, klavye(vid, spec["id"]))
    else:
        tg.mesaj(cap, klavye(vid, spec["id"]))
    log("Telegram önizlemesi gönderildi")
    return 0


def k_yayin(a) -> int:
    from .yt import YouTube, publish_at_coz, video_id_gecerli
    if not video_id_gecerli(a.video_id):
        log("video kimliği geçersiz")
        return 2
    yt = YouTube(dil=getattr(a, "dil", "tr"))
    if a.eylem == "onayla":
        durum = yt.zamanla(a.video_id, publish_at_coz(a.publish_at))
        log(f"Yayın: {durum}")
        _cikti_yaz("durum", durum)
    else:
        yt.gizli_tut(a.video_id)
        n = 0
        for pl in [p for p in (a.playlistler or "").split(",") if p.strip()]:
            try:
                n += yt.playlistten_cikar(a.video_id, pl.strip())
            except Exception as e:  # noqa: BLE001
                log(f"Listeden çıkarılamadı: {type(e).__name__}")
        log(f"Reddedildi: private kaldı, {n} liste kaydı silindi")
        _cikti_yaz("durum", "reddedildi")
    return 0


HABER = {
    "zamanlandi": "✅ Uzun video zamanlandı; 19:30 TSİ'de herkese açılacak.",
    "yayinda": "✅ Uzun video herkese açıldı.",
    "reddedildi": "❌ Uzun video reddedildi; YouTube'da private kaldı.",
    "uretim_hatasi": "⚠️ Uzun video üretilemedi. Ayrıntı GitHub Actions günlüğünde (içerik metni yazılmaz).",
    "yayin_hatasi": "⚠️ Uzun video yayın işlemi başarısız. Ayrıntı GitHub Actions günlüğünde.",
}


def k_haber(a) -> int:
    from .tg import Telegram
    from .yt import video_id_gecerli
    metin = HABER[a.kod]
    if a.video_id and video_id_gecerli(a.video_id):
        metin += f"\nhttps://youtu.be/{a.video_id}"
    Telegram().mesaj(metin)
    log(f"Telegram haberi: {a.kod}")
    return 0


def k_kopru(a) -> int:
    from . import kopru
    dosya = Path(a.dosya)
    if a.spec or a.cikti:
        spec = _spec(a.spec) if a.spec else oku_json(Path(a.cikti) / "spec.json", {})
        sonuc = oku_json(Path(a.cikti) / "sonuc.json", {}) if a.cikti else {}
        vid = a.video_id or sonuc.get("video_id") or ""
        dil = a.dil or spec.get("dil") or sonuc.get("dil") or "tr"
        veri = kopru.kaydet(
            dosya,
            dil=dil,
            video_id=vid,
            pilot_id=spec.get("id") or sonuc.get("id") or vid,
            baslik=spec.get("baslik") or "",
            hafta=a.hafta or None,
            yayin_zamani=a.yayin_zamani or "",
        )
        log(f"Kopru guncellendi: {veri['son_hafta']} ({dil})")
    else:
        veri = kopru.yukle(dosya)
    if a.metin:
        print(kopru.shorts_link_blogu(veri, hafta=a.hafta or None, ana_dil=a.ana_dil))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m uzun")
    s = p.add_subparsers(dest="komut", required=True)
    x = s.add_parser("kuru")
    x.add_argument("--spec", default=str(KOK / "ornek" / "ornek_spec.json"))
    x.add_argument("--cikti", default=str(KOK / "cikti" / "kuru"))
    x.add_argument("--tam", action="store_true", help="1920x1080 tam kalite (yine secret'sız)")
    x = s.add_parser("coz")
    x.add_argument("--cikti", required=True)
    for ad in ("render", "yukle", "bildir"):
        x = s.add_parser(ad)
        x.add_argument("--spec", required=True)
        x.add_argument("--cikti", required=True)
    x = s.add_parser("denetle")
    x.add_argument("--cikti", required=True)
    x.add_argument("--kuru", action="store_true")
    x = s.add_parser("yayin")
    x.add_argument("--eylem", choices=["onayla", "reddet"], required=True)
    x.add_argument("--video-id", required=True)
    x.add_argument("--dil", choices=["tr", "en", "ko"], default="tr")
    x.add_argument("--publish-at", default="")
    x.add_argument("--playlistler", default="")
    x = s.add_parser("haber")
    x.add_argument("--kod", choices=sorted(HABER), required=True)
    x.add_argument("--video-id", default="")
    x = s.add_parser("kopru")
    x.add_argument("--dosya", default=str(KOK / "kopru" / "haftalik_uzunlar.json"))
    x.add_argument("--hafta", default="")
    x.add_argument("--spec", default="")
    x.add_argument("--cikti", default="")
    x.add_argument("--video-id", default="")
    x.add_argument("--dil", default="")
    x.add_argument("--yayin-zamani", default="")
    x.add_argument("--ana-dil", choices=["tr", "en", "ko"], default="tr")
    x.add_argument("--metin", action="store_true")
    a = p.parse_args(argv)
    f = {"kuru": k_kuru, "coz": k_coz, "render": k_render, "denetle": k_denetle, "yukle": k_yukle,
         "bildir": k_bildir, "yayin": k_yayin, "haber": k_haber, "kopru": k_kopru}[a.komut]
    try:
        return f(a)
    except Exception as e:  # noqa: BLE001 — iz (traceback) yerel değişken/metin sızdırmasın
        log(f"Hata ({a.komut}): {type(e).__name__}: {str(e)[:200]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
