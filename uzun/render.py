"""Render hattı: TTS → zaman çizelgesi → görüntü (yatay zemin havuzu veya 16:9 panel + bulanık zemin yedeği) → birleştirme →
altyazı + logo + müzik (ducking) + loudnorm → MP4 (+ Telegram önizlemesi).

Çıktı klasörü: video.mp4, onizleme.mp4 (tam kipte), meta.json (bölümler, süre, açıklama — günlüğe YAZILMAZ).
"""
from __future__ import annotations

import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import plan
from . import zemin as zemin_mod
from .altyazi import ass_yaz
from .ortak import KLIP, VARLIK, ayar, calistir, log, sure, yaz_json
from .spec import bolum_klipleri, dogrula, klipler
from .tts import seslendir


def _parca_video(klip: Path, p: dict, w: int, h: int, fps: int, preset: str, crf: int, yol: Path) -> None:
    """Dikey klip → 16:9: ortada tam yükseklik panel + aynı klibin bulanık, karartılmış zemini."""
    bw, bh = max(16, w // 6), max(9, h // 6)
    bw -= bw % 2
    bh -= bh % 2
    on = "reverse," if p["ters"] else ""
    uzat = f",tpad=stop_mode=clone:stop_duration={p['sure']:.3f}" if p.get("uzat") else ""
    f = (f"[0:v]{on}setpts={p['yavas']:.4f}*(PTS-STARTPTS),fps={fps}{uzat},split[a][b];"
         f"[a]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},boxblur=3:2,"
         f"eq=brightness=-0.04:saturation=0.9:contrast=0.95,scale={w}:{h}:flags=bilinear[z];"
         f"[b]scale=-2:{h}:flags=lanczos[o];"
         f"[z][o]overlay=(W-w)/2:0,format=yuv420p,setsar=1[v]")
    calistir(["ffmpeg", "-y", "-loglevel", "error", "-i", str(klip), "-filter_complex", f, "-map", "[v]", "-an",
              "-t", f"{p['sure']:.3f}", "-r", str(fps), "-c:v", "libx264", "-threads", "2", "-preset", preset, "-crf", str(crf),
              "-g", str(fps * 2), str(yol)], timeout=600)



def _parca_zemin(klip: Path, sure_sn: float, w: int, h: int, fps: int, preset: str, crf: int, yol: Path) -> None:
    """Yatay klip → 16:9 cover-crop; anlatı daha uzunsa döngü."""
    f = (f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
         f"crop={w}:{h},fps={fps},format=yuv420p,setsar=1,setpts=PTS-STARTPTS[v]")
    calistir(["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", str(klip),
              "-filter_complex", f, "-map", "[v]", "-an", "-t", f"{sure_sn:.3f}",
              "-r", str(fps), "-c:v", "libx264", "-threads", "2", "-preset", preset, "-crf", str(crf),
              "-g", str(fps * 2), str(yol)], timeout=600)


def _zemin_xfade(parcalar: list[Path], plan_z: list[dict], yol: Path, fps: int, preset: str, crf: int) -> None:
    """Parçaları çapraz geçişle birleştirir. capraz=0 olan sınırlarda kesme (concat) kullanılır."""
    if len(parcalar) == 1:
        calistir(["ffmpeg", "-y", "-loglevel", "error", "-i", str(parcalar[0]), "-c", "copy", str(yol)], timeout=300)
        return
    # Çapraz yoksa hızlı concat
    if True:  # OOM/143 korumasi: coklu xfade yerine sifir-RAM concat
        liste = yol.parent / "zemin_liste.txt"
        liste.write_text("".join(f"file '{x.resolve()}'\n" for x in parcalar), encoding="utf-8")
        calistir(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(liste),
                  "-c", "copy", str(yol)], timeout=600)
        return
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for x in parcalar:
        cmd += ["-i", str(x)]
    f, acc, son = [], 0.0, "[0:v]"
    for i in range(1, len(parcalar)):
        c = float(plan_z[i - 1]["capraz"])
        acc += plan_z[i - 1]["sure"] - c
        etiket = f"[x{i}]" if i < len(parcalar) - 1 else "[v]"
        if c > 0:
            f.append(f"{son}[{i}:v]xfade=transition=fade:duration={c:.3f}:offset={acc:.3f}{etiket}")
        else:
            f.append(f"{son}[{i}:v]concat=n=2:v=1:a=0{etiket}")
        son = etiket
    calistir(cmd + ["-filter_complex", ";".join(f), "-map", "[v]", "-an",
                     "-c:v", "libx264", "-threads", "2", "-preset", preset, "-crf", str(crf),
                     "-r", str(fps), str(yol)], timeout=1800)


def _taban_zemin(plan_z: list[dict], is_k: Path, w: int, h: int, fps: int, preset: str, crf: int,
                 paralel: int) -> Path:
    z_dir = is_k / "zemin"
    z_dir.mkdir(parents=True, exist_ok=True)
    isler = []
    for i, p in enumerate(plan_z):
        yol = z_dir / f"z{i:03d}.mp4"
        isler.append((Path(p["yol"]), p["sure"], yol))
    with ThreadPoolExecutor(max_workers=paralel) as ex:
        list(ex.map(lambda x: _parca_zemin(x[0], x[1], w, h, fps, preset, crf, x[2]), isler))
    son = is_k / "taban.mp4"
    _zemin_xfade([x[2] for x in isler], plan_z, son, fps, preset, crf)
    return son


def _ses_izi(wavlar: list[Path], zam: list[dict], toplam: float, yol: Path) -> None:
    """Cümle WAV'larını kesin zamanlarına koyar (concat + sessizlik), toplam süreye tamamlar."""
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    f = []
    t = 0.0
    for i, (wv, z) in enumerate(zip(wavlar, zam)):
        cmd += ["-i", str(wv)]
        bekle = max(0.0, z["bas"] - t)
        d = z["bit"] - z["bas"]
        f.append(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim=0:{d:.3f},asetpts=PTS-STARTPTS,"
                 f"adelay={int(bekle * 1000)}|{int(bekle * 1000)}[a{i}]")
        t = z["bit"]
    n = len(wavlar)
    f.append("".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1,apad=whole_dur={toplam:.3f}[o]")
    calistir(cmd + ["-filter_complex", ";".join(f), "-map", "[o]", "-t", f"{toplam:.3f}", "-ar", "48000", "-ac", "2",
                    str(yol)], timeout=600)


def _font_yukle(ad: str, boyut: int):
    from PIL import ImageFont
    yol = VARLIK / "fonts" / ad
    if yol.exists():
        f = ImageFont.truetype(str(yol), max(10, int(boyut)))
        if "NotoSansKR" in ad:
            try:
                f.set_variation_by_axes([800])
            except Exception:
                pass
        return f
    return ImageFont.load_default()


def _metin_sar(draw, metin: str, font, max_w: int) -> list[str]:
    kelimeler = str(metin or "").split()
    if not kelimeler:
        return []
    satirlar, mevcut = [], kelimeler[0]
    for k in kelimeler[1:]:
        aday = f"{mevcut} {k}"
        if draw.textlength(aday, font=font) <= max_w:
            mevcut = aday
        else:
            satirlar.append(mevcut)
            mevcut = k
    satirlar.append(mevcut)
    return satirlar


def _diyagram_png(diyagram: dict, w: int, h: int, yol: Path) -> Path:
    """Bölüm ortası koyu yarı saydam, ince altın çerçeveli minimal diyagram kartı (PNG)."""
    from PIL import Image, ImageDraw
    card_w = max(240, round(w * 0.78))
    card_h = max(90, round(h * 0.25))
    img = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    rad = max(8, round(h * 0.016))
    bw = max(2, round(h * 0.0025))
    pad_x = max(16, round(card_w * 0.035))
    pad_y = max(10, round(card_h * 0.11))

    # Koyu yarı saydam kart + ince altın çerçeve
    draw.rounded_rectangle(
        (bw, bw, card_w - bw - 1, card_h - bw - 1),
        radius=rad,
        fill=(12, 13, 18, 210),
        outline=(217, 164, 65, 225),
        width=bw,
    )

    # Üst başlık
    baslik_f = _font_yukle("Cinzel-SemiBold.ttf", max(12, round(h * 0.025)))
    baslik = str(diyagram.get("baslik") or "").strip()
    bb = draw.textbbox((0, 0), baslik, font=baslik_f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    draw.text(((card_w - tw) / 2, pad_y), baslik, font=baslik_f, fill=(232, 198, 119, 255))

    # Kutu alanı
    top_y = pad_y + th + max(8, round(card_h * 0.10))
    bot_y = card_h - pad_y
    ogeler = list(diyagram.get("ogeler") or [])
    tip = str(diyagram.get("tip") or "kontrast")
    n = max(1, len(ogeler))
    gap = max(14, round(card_w * (0.045 if tip == "dongu" else 0.035)))
    box_w = max(40, (card_w - 2 * pad_x - gap * (n - 1)) // n)
    oge_f = _font_yukle("NotoSans-Bold.ttf", max(11, round(h * 0.024)))
    sub_rad = max(6, round(rad * 0.65))

    for i, oge in enumerate(ogeler):
        x0 = pad_x + i * (box_w + gap)
        x1 = x0 + box_w
        draw.rounded_rectangle(
            (x0, top_y, x1, bot_y),
            radius=sub_rad,
            fill=(24, 26, 36, 228),
            outline=(217, 164, 65, 145),
            width=max(1, bw - 1),
        )
        satirlar = _metin_sar(draw, str(oge), oge_f, max(20, box_w - max(12, round(box_w * 0.12))))
        satir_h = max(12, round(h * 0.031))
        tot_h = len(satirlar) * satir_h
        cy = top_y + max(2, (bot_y - top_y - tot_h) / 2)
        for s_line in satirlar:
            sb = draw.textbbox((0, 0), s_line, font=oge_f)
            sw = sb[2] - sb[0]
            draw.text((x0 + (box_w - sw) / 2, cy), s_line, font=oge_f, fill=(245, 239, 230, 255))
            cy += satir_h

        # Kutular arası bağlayıcı
        if i < n - 1:
            mx = x1 + gap / 2
            my = (top_y + bot_y) / 2
            if tip == "dongu":
                ax0, ax1 = x1 + max(4, gap * 0.2), x1 + gap - max(4, gap * 0.2)
                draw.line((ax0, my, ax1 - 4, my), fill=(232, 198, 119, 235), width=max(2, bw))
                ah = max(4, round(h * 0.009))
                draw.polygon([(ax1, my), (ax1 - ah * 1.4, my - ah), (ax1 - ah * 1.4, my + ah)],
                             fill=(232, 198, 119, 235))
            else:
                draw.line((mx, top_y + 8, mx, bot_y - 8), fill=(217, 164, 65, 160), width=max(1, bw - 1))

    img.save(str(yol), "PNG")
    return yol


def _kapak_uret(spec: dict, video_yolu: Path, is_k: Path, cikti_yol: Path) -> Path:
    """1280x720 y?ksek kontrastl? mobil uyumlu kapak (TR/EN/KO tam font deste?i)."""
    from PIL import Image, ImageDraw, ImageEnhance
    W, H = 1280, 720
    kare = is_k / "kapak_kare.png"
    v_sure = max(0.5, sure(video_yolu))
    an = min(3.0, v_sure * 0.25)
    try:
        calistir(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{an:.2f}", "-i", str(video_yolu),
                  "-frames:v", "1", str(kare)], timeout=60)
    except Exception:  # noqa: BLE001
        pass

    tuval = Image.new("RGB", (W, H), (14, 15, 22))
    if kare.exists():
        with Image.open(kare) as im:
            im = im.convert("RGB")
            oran = max(W / im.width, H / im.height)
            im = im.resize((max(W, round(im.width * oran)), max(H, round(im.height * oran))), Image.Resampling.LANCZOS)
            lx = (im.width - W) // 2
            ty = (im.height - H) // 2
            im = im.crop((lx, ty, lx + W, ty + H))
            im = ImageEnhance.Brightness(im).enhance(0.84)
            im = ImageEnhance.Contrast(im).enhance(1.26)
            im = ImageEnhance.Color(im).enhance(1.18)
            tuval.paste(im, (0, 0))

    # Solda metni ?ne ??karan, sa?da g?rseli canl? b?rakan gradyan
    grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grad)
    for x in range(W):
        ratio = x / W
        alpha = int(205 * max(0.0, 1.0 - ratio * 1.15))
        gdraw.line((x, 0, x, H), fill=(10, 11, 16, alpha))
    tuval = Image.alpha_composite(tuval.convert("RGBA"), grad).convert("RGB")

    draw = ImageDraw.Draw(tuval)
    draw.rectangle((24, 24, W - 25, H - 25), outline=(232, 184, 78), width=4)

    dil = str(spec.get("dil") or "tr").lower()
    metin = str(spec.get("kapak_metni") or "").strip()
    if not metin:
        metin = " ".join(str(spec.get("baslik") or "FALFATE").split()[:3])
    if dil == "tr":
        metin = metin.replace("i", "\u0130").replace("\u0131", "I").upper()
    elif dil == "en":
        metin = metin.upper()

    hangul_var = dil == "ko" or any(0xAC00 <= ord(c) <= 0xD7A3 or 0x3130 <= ord(c) <= 0x318F for c in metin)
    if hangul_var and (VARLIK / "fonts" / "NotoSansKR-Bold.ttf").exists():
        font_ad = "NotoSansKR-Bold.ttf"
    elif all(ord(c) < 0x0370 for c in metin):
        font_ad = "Cinzel-SemiBold.ttf"
    else:
        font_ad = "NotoSans-Bold.ttf"

    max_tw = W - 170
    boyut = 128 if not hangul_var else 112
    font = _font_yukle(font_ad, boyut)
    satirlar = _metin_sar(draw, metin, font, max_tw)
    while (len(satirlar) > 2 or any(draw.textlength(s, font=font) > max_tw for s in satirlar)) and boyut > 64:
        boyut -= 8
        font = _font_yukle(font_ad, boyut)
        satirlar = _metin_sar(draw, metin, font, max_tw)

    satir_h = round(boyut * 1.20)
    toplam_h = len(satirlar) * satir_h
    y = (H - toplam_h) // 2 + 6
    x_sol = 84

    rozetler = {
        "tr": "FALFATE | SAJU & 5 ELEMENT",
        "en": "FALFATE | SAJU & FIVE ELEMENTS",
        "ko": "FALFATE | \uc0ac\uc8fc & \uc624\ud589",
    }
    rozet_font_ad = "NotoSansKR-Bold.ttf" if (dil == "ko" and (VARLIK / "fonts" / "NotoSansKR-Bold.ttf").exists()) else "NotoSans-Bold.ttf"
    rozet_font = _font_yukle(rozet_font_ad, 28)
    rozet_metin = rozetler.get(dil, rozetler["tr"])
    rw = int(draw.textlength(rozet_metin, font=rozet_font))
    draw.rounded_rectangle((x_sol - 14, y - 70, x_sol + rw + 16, y - 26), radius=8, fill=(232, 184, 78))
    draw.text((x_sol, y - 64), rozet_metin, font=rozet_font, fill=(14, 15, 22))

    for idx_s, s_line in enumerate(satirlar):
        renk = (248, 206, 102) if (len(satirlar) > 1 and idx_s == len(satirlar) - 1) else (255, 252, 245)
        draw.text((x_sol + 6, y + 6), s_line, font=font, fill=(0, 0, 0))
        draw.text((x_sol, y), s_line, font=font, fill=renk, stroke_width=4, stroke_fill=(8, 9, 14))
        y += satir_h

    draw.rectangle((x_sol, y + 18, x_sol + 200, y + 25), fill=(248, 206, 102))
    tuval.save(str(cikti_yol), "JPEG", quality=93, optimize=True)
    return cikti_yol

def render(spec: dict, cikti: Path, kuru: bool = False, onizleme: bool = True, is_parcacigi: int | None = None) -> dict:
    t0 = time.time()
    a = ayar()
    prof = a["kuru" if kuru else "tam"]
    w, h, fps = prof["genislik"], prof["yukseklik"], prof["fps"]
    hatalar = dogrula(spec, kuru=kuru)
    if hatalar:
        raise ValueError("iş emri geçersiz: " + "; ".join(hatalar))
    cikti.mkdir(parents=True, exist_ok=True)
    is_k = cikti / "_is"
    if is_k.exists():
        shutil.rmtree(is_k)
    (is_k / "parca").mkdir(parents=True)
    ses_k = cikti / "_ses_onbellek"
    dil = str(spec.get("dil") or "tr").strip().lower()
    ses_cfg = {**a.get("ses", {}), **(spec.get("ses") or {})}
    motor = os.environ.get("UZUN_TTS") or None
    bolumler = spec["bolumler"]

    # 1) Ses (tüm bölümlerde tek erkek anlatıcı sesi)
    t = time.time()
    wavlar, sureler, motorlar = [], [], set()
    for b in bolumler:
        sl = []
        for c in b["cumleler"]:
            wv, m = seslendir(c["ses"], motor=motor, ses_cfg=ses_cfg, kanca=(b.get("rol") == "kanca"), rol=str(b.get("rol") or ""), klasor=ses_k,
                              izin_sessiz=kuru, dil=dil)
            motorlar.add(m)
            wavlar.append(wv)
            sl.append(sure(wv))
        sureler.append(sl)
    sn_ses = time.time() - t
    log(f"Ses: {len(wavlar)} cümle, motor {sorted(motorlar)}, {sn_ses:.1f} sn")
    if not kuru and "sessiz" in motorlar:
        raise RuntimeError("tam kipte sessiz ses kullanılamaz")

    zam, toplam = plan.zaman_cizelgesi(bolumler, sureler, a.get("bosluk", {}))
    araliklar = plan.bolum_araliklari(zam, len(bolumler), toplam)
    _ses_izi(wavlar, zam, toplam, is_k / "anlatim.wav")

    # 2) Görüntü: yatay zemin havuzu varsa o; yoksa dikey panel + bulanık zemin yedeği
    t = time.time()
    paralel = is_parcacigi or 1
    ara_crf = 18 if not kuru else 26
    havuz = zemin_mod.zemin_havuzu(spec, a)
    gun = zemin_mod.zemin_gun(spec)
    plan_z = zemin_mod.zemin_parcalari(bolumler, araliklar, havuz, zemin_mod.capraz_sn(a), gun=gun) if havuz else []
    zemin_kip = "yatay" if plan_z else "yedek"
    if plan_z:
        _taban_zemin(plan_z, is_k, w, h, fps, prof["ara_preset"], ara_crf, paralel)
        parca_sayisi = len(plan_z)
        log(f"Görüntü: yatay zemin, {parca_sayisi} parça, gün {gun.isoformat()}")
    else:
        m = klipler()
        ks = {k: float(v["sure"]) for k, v in m.items()}
        isler = []
        for i, b in enumerate(bolumler):
            for p in plan.klip_parcalari(bolum_klipleri(b, m), ks, araliklar[i][1] - araliklar[i][0],
                                         float(a.get("klip_en_fazla_yavas", 1.5))):
                isler.append((KLIP / m[p["klip"]]["dosya"], p, is_k / "parca" / f"p{len(isler):03d}.mp4"))
        with ThreadPoolExecutor(max_workers=paralel) as ex:
            list(ex.map(lambda x: _parca_video(x[0], x[1], w, h, fps, prof["ara_preset"], ara_crf, x[2]), isler))
        liste = is_k / "parca" / "liste.txt"
        liste.write_text("".join(f"file '{x[2].name}'\n" for x in isler), encoding="utf-8")
        calistir(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", liste.name, "-c", "copy",
                  "taban.mp4"], cwd=is_k / "parca")
        shutil.move(str(is_k / "parca" / "taban.mp4"), is_k / "taban.mp4")
        parca_sayisi = len(isler)
        log(f"Görüntü: yedek (dikey panel), {parca_sayisi} parça")
    sn_parca = time.time() - t
    log(f"Görüntü süre: {sn_parca:.1f} sn")

    # 3) Altyazı + logo + diyagram kartları + müzik + loudnorm → son video
    t = time.time()
    fonts = is_k / "fonts"
    shutil.copytree(VARLIK / "fonts", fonts)
    ass_yaz(is_k / "alt.ass", spec, zam, araliklar, toplam, w, h)
    muz_adi = str(spec.get("muzik") or a.get("muzik") or "ambient_drone.mp3").strip()
    muz = VARLIK / "music" / muz_adi
    if not muz.exists(): muz = VARLIK / "music" / "ambient_drone.mp3"
    seviye = float(a.get("muzik_seviye", 0.55))
    lufs = float(a.get("loudness_lufs", -14))
    wm_w = max(40, round(w * 0.11))

    diyagram_girdiler: list[tuple[Path, float, float]] = []
    for bi, b in enumerate(bolumler):
        if b.get("diyagram"):
            b_bas, b_bit = araliklar[bi]
            b_sure = max(0.0, b_bit - b_bas)
            goster = min(5.5, max(1.5, b_sure - 1.0))
            orta = (b_bas + b_bit) / 2.0
            d_bas = max(b_bas, orta - goster / 2.0)
            d_bit = min(b_bit, d_bas + goster)
            dg_yol = _diyagram_png(b["diyagram"], w, h, is_k / f"diyagram_{bi:02d}.png")
            diyagram_girdiler.append((dg_yol, d_bas, d_bit))

    v_zincir = [
        f"[1:v]scale={wm_w}:-1,format=rgba,colorchannelmixer=aa=0.8[wm]",
        f"[0:v][wm]overlay=W-w-{round(w * 0.025)}:{round(h * 0.035)}[v0]",
    ]
    son_v = "[v0]"
    dg_y = round(h * 0.14)
    for k_idx, (_, d_bas, d_bit) in enumerate(diyagram_girdiler):
        in_idx = 4 + k_idx
        yeni_v = f"[vd{k_idx}]"
        v_zincir.append(
            f"{son_v}[{in_idx}:v]overlay=(W-w)/2:{dg_y}:enable='between(t,{d_bas:.3f},{d_bit:.3f})'{yeni_v}"
        )
        son_v = yeni_v
    v_zincir.append(f"{son_v}ass=alt.ass:fontsdir=fonts,format=yuv420p[v]")
    f = (";".join(v_zincir) + ";"
         f"[2:a]asplit=2[sv][sk];"
         f"[3:a]atrim=0:{toplam:.3f},asetpts=PTS-STARTPTS,volume={seviye},afade=t=in:d=1.5,"
         f"afade=t=out:st={max(0.0, toplam - 2.5):.3f}:d=2.5[m];"
         f"[m][sk]sidechaincompress=threshold=0.03:ratio=4:attack=25:release=400:knee=4[md];"
         f"[sv][md]amix=inputs=2:duration=first:normalize=0,loudnorm=I={lufs}:TP=-1.5:LRA=11,"
         f"aformat=sample_rates=48000:channel_layouts=stereo[a]")
    son = cikti / "video.mp4"
    cmd_son = ["ffmpeg", "-y", "-loglevel", "error", "-i", "taban.mp4",
               "-i", str(VARLIK / "wordmark" / "muhur_lockup.png"), "-i", "anlatim.wav",
               "-stream_loop", "-1", "-i", str(muz)]
    for dg_yol, _, _ in diyagram_girdiler:
        cmd_son += ["-i", str(dg_yol.resolve())]
    cmd_son += ["-filter_complex", f, "-map", "[v]", "-map", "[a]", "-t", f"{toplam:.3f}",
                "-c:v", "libx264", "-threads", "2", "-preset", prof["preset"], "-crf", str(prof["crf"]), "-r", str(fps),
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(son.resolve())]
    calistir(cmd_son, cwd=is_k, timeout=3000)
    sn_son = time.time() - t
    log(f"Son kodlama: {sn_son:.1f} sn ({len(diyagram_girdiler)} diyagram)")

    kapak_yol = _kapak_uret(spec, son, is_k, cikti / "kapak.jpg")

    oniz = None
    if onizleme and not kuru:
        o = a.get("onizleme", {})
        oniz = cikti / "onizleme.mp4"
        calistir(["ffmpeg", "-y", "-loglevel", "error", "-i", str(son), "-vf", f"scale=-2:{o.get('yukseklik', 480)}",
                  "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-b:v", f"{o.get('video_kbps', 900)}k",
                  "-maxrate", f"{int(o.get('video_kbps', 900) * 1.3)}k", "-bufsize", "2M",
                  "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(oniz)], timeout=1200)

    yt_bolum = plan.bolum_listesi(bolumler, araliklar)
    meta = {
        "id": spec["id"], "ornek": bool(spec.get("ornek")), "kuru": kuru, "genislik": w, "yukseklik": h,
        "sure": round(sure(son), 2), "planlanan_sure": toplam, "tts": sorted(motorlar),
        "bolumler": yt_bolum, "aciklama": plan.aciklama_metni(spec, yt_bolum, dil=dil),
        "zaman": {"ses": round(sn_ses, 1), "parca": round(sn_parca, 1), "son": round(sn_son, 1),
                  "toplam": round(time.time() - t0, 1)},
        "parca_sayisi": parca_sayisi, "zemin": zemin_kip,
        "diyagram_sayisi": len(diyagram_girdiler), "kapak": kapak_yol.name,
    }
    yaz_json(cikti / "meta.json", meta)
    if os.environ.get("UZUN_ARA_SIL", "1") == "1":
        shutil.rmtree(is_k, ignore_errors=True)
    log(f"Render tamam: {meta['sure']} sn, {w}x{h}, toplam {meta['zaman']['toplam']} sn")
    return meta
