"""Bağımsız "Sen Olsan Ne Yapardın?" Hikâye Serisi Üretim Modülü.

Mevcut günlük uzun video hattından (uzun/*.py, uzun-uret.yml, uzun-yayin.yml) tamamen bağımsızdır.
Kullanım:
  python hikaye_uret.py --bolum hikaye_bolumler/bolum_01.json [--cikti cikti/hikaye/bolum_01] [--yukle] [--kuru]
  python hikaye_uret.py --siradaki [--yukle] [--kuru]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from hikaye_ses_yonetmeni import sahne_bloklari, seslendir_blok
from uzun import plan as uzun_plan
from uzun.ortak import KOK, VARLIK, ayar, calistir, http, log, oku_json, sure, yaz_json
from uzun.tg import Telegram
from uzun.yt import API as YT_API, YouTube, publish_at_coz, video_id_gecerli

BOLUMLER_DIR = KOK / "hikaye_bolumler"
DURUM_YOLU = BOLUMLER_DIR / "durum.json"
VARSAYILAN_PLAYLIST = "PLPsEB-KfACI4"
TZ_TR = ZoneInfo("Europe/Istanbul")

SAHNE_KART_SN = 2.0
CAPRAZ_SN = 0.8
CUMLE_BOSLUK_SN = 0.50
SAHNE_BOSLUK_SN = 2.10
BASLA_BOSLUK_SN = 0.50
SON_BOSLUK_SN = 2.40


# ---------------------------------------------------------------- durum / bölüm seçimi

def durum_oku() -> dict:
    d = oku_json(DURUM_YOLU, None)
    return d if isinstance(d, dict) and isinstance(d.get("bolumler"), dict) else {"bolumler": {}}


def durum_yaz(st: dict) -> None:
    yaz_json(DURUM_YOLU, st)


def siradaki_bolum() -> Path | None:
    """İşlenmemiş ilk bolum_XX.json dosyasını döndürür."""
    st = durum_oku()["bolumler"]
    for yol in sorted(BOLUMLER_DIR.glob("bolum_*.json")):
        bid = yol.stem
        kayit = st.get(bid) or {}
        if kayit.get("durum") not in ("yuklendi", "zamanlandi", "yayinda"):
            return yol
    return None


def sonraki_yayin_zamani(simdi: datetime | None = None) -> str:
    """Bir sonraki Salı (1), Perşembe (3) veya Cumartesi (5) saat 16:00 TSİ → UTC ISO."""
    n = (simdi or datetime.now(TZ_TR)).astimezone(TZ_TR)
    for gun_fark in range(0, 8):
        aday = (n + timedelta(days=gun_fark)).replace(hour=16, minute=0, second=0, microsecond=0)
        if aday.weekday() in (1, 3, 5) and (aday - n) > timedelta(minutes=10):
            return aday.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (n + timedelta(days=2)).replace(hour=16, minute=0, second=0, microsecond=0).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- metin bölme & altyazı

def cumlelere_ayir(metin: str) -> list[str]:
    """Noktalama ve duraklara sadık kalarak doğal TTS cümle parçalarına ayırır."""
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


def _t(x: float) -> str:
    x = max(0.0, x)
    h = int(x // 3600)
    m = int((x % 3600) // 60)
    s = x % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _kac(s: str) -> str:
    return s.replace("{", "(").replace("}", ")").replace("\\", "/").replace("\n", "\\N")


def _ass_yaz(yol: Path, sahneler: list[dict], zam: list[dict], araliklar: list[tuple[float, float]],
             toplam: float, w: int, h: int) -> Path:
    """Sinematik hikâye altyazısı + her sahne başında 2.0 sn koyu minimal Cinzel ekran kartı."""
    fs = round(h * 0.050)
    fb = round(h * 0.054)
    mv = round(h * 0.072)
    ol = max(1, round(h / 360))
    baslik = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Alt,Noto Sans,{fs},&H00F5EFE6,&H00F5EFE6,&H00101010,&H64000000,-1,0,0,0,100,100,0,0,1,{ol * 3},{ol},2,{round(w*0.08)},{round(w*0.08)},{mv},1
Style: BolumPerde,Noto Sans,10,&H000D0B0A,&H000D0B0A,&H000D0B0A,&H000D0B0A,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
Style: Bolum,Cinzel,{fb},&H0077C6E8,&H0077C6E8,&H00101010,&H64000000,0,0,0,0,100,100,3,0,1,{ol * 2},{ol},5,{round(w*0.10)},{round(w*0.10)},0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    olay: list[str] = []
    perde_sekil = f"m 0 0 l {w} 0 l {w} {h} l 0 {h}"
    for i, s in enumerate(sahneler):
        kart = str(s.get("ekran_karti") or s.get("bolum_baslik") or "").strip()
        if not kart:
            continue
        bas = araliklar[i][0]
        bit = min(toplam, bas + SAHNE_KART_SN)
        olay.append(
            f"Dialogue: 1,{_t(bas)},{_t(bit)},BolumPerde,,0,0,0,,"
            f"{{\\an7\\pos(0,0)\\p1\\bord0\\shad0\\1c&H0D0B0A&\\1a&H38&\\fad(260,320)}}{perde_sekil}{{\\p0}}"
        )
        olay.append(
            f"Dialogue: 2,{_t(bas)},{_t(bit)},Bolum,,0,0,0,,{{\\fad(280,320)}}{_kac(kart)}"
        )

    for z in zam:
        for s_t, e_t, parca in uzun_plan.altyazi_zamanlari(
            uzun_plan.parcala_ekran(z["metin"].replace("\n", " ")),
            z["bas"],
            z["bit"] + 0.14,
        ):
            olay.append(f"Dialogue: 0,{_t(s_t)},{_t(e_t)},Alt,,0,0,0,,{{\\fad(120,120)}}{_kac(parca)}")

    yol.write_text(baslik + "\n".join(olay) + "\n", encoding="utf-8")
    return yol


# ---------------------------------------------------------------- Ken Burns görsel & ses

def _ken_burns_klip(gorsel: Path, sure_sn: float, hareket: str, w: int, h: int, fps: int,
                    preset: str, crf: int, yol: Path) -> None:
    """Tek 16:9 görselden sinematik yumuşak Ken Burns hareketli video klip üretir."""
    kare = max(fps, int(round(sure_sn * fps)))
    up_w = round(w * 1.25) // 2 * 2
    up_h = round(h * 1.25) // 2 * 2
    if hareket == "zoom_out":
        z_expr = f"max(1.0,1.12-0.12*on/{kare})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif hareket == "pan_right":
        z_expr = "1.10"
        x_expr = f"(iw-iw/zoom)*on/{kare}"
        y_expr = "ih/2-(ih/zoom/2)"
    elif hareket == "pan_left":
        z_expr = "1.10"
        x_expr = f"(iw-iw/zoom)*(1-on/{kare})"
        y_expr = "ih/2-(ih/zoom/2)"
    else:
        z_expr = f"min(1.12,1.0+0.12*on/{kare})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"

    vf = (
        f"scale={up_w}:{up_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={up_w}:{up_h},"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={kare}:s={w}x{h}:fps={fps},"
        f"vignette=PI/5,eq=brightness=-0.03:contrast=1.04:saturation=0.95,"
        f"format=yuv420p,setsar=1"
    )
    calistir([
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(gorsel),
        "-vf", vf, "-an", "-t", f"{sure_sn:.3f}",
        "-r", str(fps), "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
        "-g", str(fps * 2), str(yol),
    ], timeout=600)


def _yedek_video_klip(klip: Path, sure_sn: float, w: int, h: int, fps: int, preset: str, crf: int, yol: Path) -> None:
    """Özel sahne görseli yoksa yatay zemin havuzundan atmosferik klip üretir."""
    f = (f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
         f"crop={w}:{h},fps={fps},vignette=PI/5,eq=brightness=-0.05:contrast=1.04,"
         f"format=yuv420p,setsar=1,setpts=PTS-STARTPTS[v]")
    calistir([
        "ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", str(klip),
        "-filter_complex", f, "-map", "[v]", "-an", "-t", f"{sure_sn:.3f}",
        "-r", str(fps), "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
        "-g", str(fps * 2), str(yol),
    ], timeout=600)


def _sahneleri_birlestir(parcalar: list[Path], sureler: list[float], yol: Path, fps: int, preset: str, crf: int) -> None:
    if len(parcalar) == 1:
        calistir(["ffmpeg", "-y", "-loglevel", "error", "-i", str(parcalar[0]), "-c", "copy", str(yol)], timeout=300)
        return
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for p in parcalar:
        cmd += ["-i", str(p)]
    filtreler, acc, son = [], 0.0, "[0:v]"
    for i in range(1, len(parcalar)):
        acc += sureler[i - 1] - CAPRAZ_SN
        etiket = f"[x{i}]" if i < len(parcalar) - 1 else "[v]"
        filtreler.append(f"{son}[{i}:v]xfade=transition=fade:duration={CAPRAZ_SN:.3f}:offset={max(0.0, acc):.3f}{etiket}")
        son = etiket
    calistir(cmd + [
        "-filter_complex", ";".join(filtreler), "-map", "[v]", "-an",
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-r", str(fps), str(yol),
    ], timeout=1800)


def _ses_izi(wavlar: list[Path], zam: list[dict], toplam: float, yol: Path) -> None:
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    filtreler = []
    t = 0.0
    for i, (wv, z) in enumerate(zip(wavlar, zam)):
        cmd += ["-i", str(wv)]
        bekle = max(0.0, z["bas"] - t)
        d = z["bit"] - z["bas"]
        filtreler.append(
            f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim=0:{d:.3f},asetpts=PTS-STARTPTS,"
            f"adelay={int(bekle * 1000)}|{int(bekle * 1000)}[a{i}]"
        )
        t = z["bit"]
    n = len(wavlar)
    filtreler.append("".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1,apad=whole_dur={toplam:.3f}[o]")
    calistir(cmd + [
        "-filter_complex", ";".join(filtreler), "-map", "[o]",
        "-t", f"{toplam:.3f}", "-ar", "48000", "-ac", "2", str(yol),
    ], timeout=600)


# ---------------------------------------------------------------- 1280×720 Kapak (Thumbnail)

def _font_yukle(ad: str, boyut: int):
    from PIL import ImageFont
    yol = VARLIK / "fonts" / ad
    if yol.exists():
        return ImageFont.truetype(str(yol), max(10, int(boyut)))
    return ImageFont.load_default()


def _sar(draw, metin: str, font, max_w: int) -> list[str]:
    kelimeler = str(metin or "").split()
    if not kelimeler:
        return []
    satirlar, cur = [], kelimeler[0]
    for k in kelimeler[1:]:
        aday = f"{cur} {k}"
        if draw.textlength(aday, font=font) <= max_w:
            cur = aday
        else:
            satirlar.append(cur)
            cur = k
    satirlar.append(cur)
    return satirlar


def _kapak_uret(bolum: dict, arka_gorsel: Path | None, video_yolu: Path, is_k: Path, cikti_yol: Path) -> Path:
    """1280×720 koyu sinematik kapak: ana başlık + alt satır + ince altın çerçeve."""
    from PIL import Image, ImageDraw, ImageEnhance
    W, H = 1280, 720
    kaynak = arka_gorsel if (arka_gorsel and arka_gorsel.exists()) else None
    if kaynak is None:
        kare = is_k / "kapak_kare.png"
        try:
            calistir(["ffmpeg", "-y", "-loglevel", "error", "-ss", "2.5", "-i", str(video_yolu),
                      "-frames:v", "1", str(kare)], timeout=60)
            if kare.exists():
                kaynak = kare
        except Exception:  # noqa: BLE001
            pass

    tuval = Image.new("RGB", (W, H), (10, 11, 16))
    if kaynak is not None:
        with Image.open(kaynak) as im:
            im = im.convert("RGB")
            oran = max(W / im.width, H / im.height)
            im = im.resize((max(W, round(im.width * oran)), max(H, round(im.height * oran))), Image.Resampling.LANCZOS)
            lx, ty = (im.width - W) // 2, (im.height - H) // 2
            im = im.crop((lx, ty, lx + W, ty + H))
            im = ImageEnhance.Brightness(im).enhance(0.46)
            im = ImageEnhance.Contrast(im).enhance(1.14)
            tuval.paste(im, (0, 0))

    grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grad)
    for x in range(W):
        alpha = int(222 * (1.0 - (x / W) * 0.62))
        gdraw.line((x, 0, x, H), fill=(10, 11, 16, alpha))
    tuval = Image.alpha_composite(tuval.convert("RGBA"), grad).convert("RGB")

    draw = ImageDraw.Draw(tuval)
    draw.rectangle((28, 28, W - 29, H - 29), outline=(217, 164, 65), width=3)

    ana = str(bolum.get("kapak_metni") or "SEN OLSAN NE YAPARDIN?").strip()
    ana = ana.replace("i", "İ").replace("ı", "I").upper()
    alt = str(bolum.get("kapak_alt_metin") or "").strip()

    max_tw = W - 180
    boyut = 96
    font = _font_yukle("Cinzel-SemiBold.ttf", boyut)
    satirlar = _sar(draw, ana, font, max_tw)
    while (len(satirlar) > 2 or any(draw.textlength(s, font=font) > max_tw for s in satirlar)) and boyut > 52:
        boyut -= 6
        font = _font_yukle("Cinzel-SemiBold.ttf", boyut)
        satirlar = _sar(draw, ana, font, max_tw)

    satir_h = round(boyut * 1.24)
    alt_h = 56 if alt else 0
    toplam_h = len(satirlar) * satir_h + 30 + alt_h
    y = (H - toplam_h) // 2
    x_sol = 88

    for s_line in satirlar:
        draw.text((x_sol + 4, y + 4), s_line, font=font, fill=(5, 5, 8))
        draw.text((x_sol, y), s_line, font=font, fill=(245, 239, 230))
        y += satir_h

    draw.rectangle((x_sol, y + 8, x_sol + 170, y + 13), fill=(232, 198, 119))
    if alt:
        alt_f = _font_yukle("NotoSans-Bold.ttf", 38)
        draw.text((x_sol + 2, y + 32), alt, font=alt_f, fill=(5, 5, 8))
        draw.text((x_sol, y + 30), alt, font=alt_f, fill=(232, 198, 119))

    tuval.save(str(cikti_yol), "JPEG", quality=92, optimize=True)
    return cikti_yol


def aciklama_olustur(bolum: dict, araliklar: list[tuple[float, float]]) -> str:
    """Gerçek sahne başlangıç zamanlarıyla YouTube bölüm açıklaması üretir."""
    satirlar = [str(bolum.get("aciklama_ust") or "").strip(), ""]
    for i, s in enumerate(bolum["sahneler"]):
        sn = 0 if i == 0 else int(round(araliklar[i][0]))
        baslik = str(s.get("bolum_baslik") or s.get("ekran_karti") or f"Sahne {i + 1}").strip()
        satirlar.append(f"{sn // 60:02d}:{sn % 60:02d} {baslik}")
    alt = str(bolum.get("aciklama_alt") or "").strip()
    if alt:
        satirlar += ["", alt]
    return "\n".join(satirlar).strip()


# ---------------------------------------------------------------- ana render

def render_bolum(bolum_yolu: Path, cikti: Path, *, kuru: bool = False, motor: str | None = None) -> dict:
    t0 = time.time()
    bolum = json.loads(bolum_yolu.read_text(encoding="utf-8"))
    a = ayar()
    prof = a["kuru" if kuru else "tam"]
    w, h, fps = prof["genislik"], prof["yukseklik"], prof["fps"]
    dil = str(bolum.get("dil") or "tr").strip().lower()
    ses_cfg = dict(a.get("ses", {}))
    tercih_motor = motor or os.environ.get("HIKAYE_TTS") or os.environ.get("UZUN_TTS") or None

    cikti.mkdir(parents=True, exist_ok=True)
    is_k = cikti / "_is"
    if is_k.exists():
        shutil.rmtree(is_k)
    is_k.mkdir(parents=True)
    ses_k = cikti / "_ses_onbellek"

    sahneler = bolum["sahneler"]
    wavlar: list[Path] = []
    zam: list[dict] = []
    araliklar: list[tuple[float, float]] = []
    motorlar: set[str] = set()

    # 1) Sinematik seslendirme (dramatik modlar, nefes durakları, dinamik perde/hız)
    t_ses = time.time()
    cur = BASLA_BOSLUK_SN
    for si, s in enumerate(sahneler):
        sahne_bas = 0.0 if si == 0 else cur
        cur = sahne_bas + (1.4 if si == 0 else 1.5)
        bloklar = sahne_bloklari(s)
        son_arka_es = CUMLE_BOSLUK_SN
        for ci, blok in enumerate(bloklar):
            wv, m = seslendir_blok(
                blok,
                motor=tercih_motor,
                ses_cfg=ses_cfg,
                klasor=ses_k,
                izin_sessiz=kuru,
                dil=dil,
            )
            motorlar.add(m)
            d = sure(wv)
            bas = cur + float(blok["on_es"])
            bit = bas + d
            zam.append({
                "sahne": si,
                "cumle": ci,
                "metin": blok["metin"],
                "mod": blok["mod"],
                "bas": round(bas, 3),
                "bit": round(bit, 3),
            })
            wavlar.append(wv)
            son_arka_es = float(blok["arka_es"])
            cur = bit + son_arka_es
        ek_bosluk = SON_BOSLUK_SN if si == len(sahneler) - 1 else max(0.9, SAHNE_BOSLUK_SN - son_arka_es)
        sahne_bit = cur + ek_bosluk
        araliklar.append((round(sahne_bas, 3), round(sahne_bit, 3)))
        cur = sahne_bit

    toplam = round(araliklar[-1][1], 3)
    log(f"Hikâye TTS: {len(wavlar)} blok, motor {sorted(motorlar)}, {toplam:.1f} sn ({time.time() - t_ses:.1f} sn)")
    if not kuru and "sessiz" in motorlar:
        raise RuntimeError("Tam kipte sessiz ses kullanılamaz")
    _ses_izi(wavlar, zam, toplam, is_k / "anlatim.wav")

    # 2) Sinematik görsel sahneler (Ken Burns veya yatay havuz yedeği — paralel render)
    t_vis = time.time()
    ara_crf = 18 if not kuru else 26
    yedek_havuz = sorted((KOK / "klipler" / "uzun_bg").glob("*.mp4"))
    sahne_parcalar: list[Path] = []
    sahne_sureler: list[float] = []
    ilk_gorsel: Path | None = None
    isler = []

    for si, s in enumerate(sahneler):
        b_bas, b_bit = araliklar[si]
        ek = CAPRAZ_SN if si < len(sahneler) - 1 else 0.0
        s_sure = max(1.0, (b_bit - b_bas) + ek)
        parca_yol = is_k / f"sahne_{si:02d}.mp4"
        g_rel = s.get("gorsel")
        g_yol = (KOK / g_rel) if g_rel else None
        if g_yol and g_yol.exists():
            if ilk_gorsel is None:
                ilk_gorsel = g_yol
            isler.append(("kb", g_yol, s_sure, str(s.get("ken_burns") or "zoom_in"), parca_yol))
        elif yedek_havuz:
            klip = yedek_havuz[si % len(yedek_havuz)]
            isler.append(("vid", klip, s_sure, "", parca_yol))
        else:
            raise RuntimeError(f"Sahne {si + 1} için görsel veya yedek klip bulunamadı")
        sahne_parcalar.append(parca_yol)
        sahne_sureler.append(s_sure)

    def _sahne_isle(is_o):
        tur, kaynak, s_sure, hareket, parca_yol = is_o
        if tur == "kb":
            _ken_burns_klip(kaynak, s_sure, hareket, w, h, fps, prof["ara_preset"], ara_crf, parca_yol)
        else:
            _yedek_video_klip(kaynak, s_sure, w, h, fps, prof["ara_preset"], ara_crf, parca_yol)

    paralel = max(1, min(len(isler), (os.cpu_count() or 2)))
    with ThreadPoolExecutor(max_workers=paralel) as ex:
        list(ex.map(_sahne_isle, isler))

    taban = is_k / "taban.mp4"
    _sahneleri_birlestir(sahne_parcalar, sahne_sureler, taban, fps, prof["ara_preset"], ara_crf)
    log(f"Hikâye görüntü: {len(sahne_parcalar)} sahne, {time.time() - t_vis:.1f} sn")

    # 3) Altyazı + sahne kartları + logo + müzik (ducking) + loudnorm → video.mp4
    t_son = time.time()
    fonts = is_k / "fonts"
    shutil.copytree(VARLIK / "fonts", fonts)
    _ass_yaz(is_k / "alt.ass", sahneler, zam, araliklar, toplam, w, h)
    muz = VARLIK / "music" / "ambient_drone.mp3"
    seviye = float(a.get("muzik_seviye", 0.55))
    lufs = float(a.get("loudness_lufs", -14))
    wm_w = max(40, round(w * 0.11))

    f = (
        f"[1:v]scale={wm_w}:-1,format=rgba,colorchannelmixer=aa=0.75[wm];"
        f"[0:v][wm]overlay=W-w-{round(w * 0.025)}:{round(h * 0.035)},"
        f"ass=alt.ass:fontsdir=fonts,format=yuv420p[v];"
        f"[2:a]asplit=2[sv][sk];"
        f"[3:a]atrim=0:{toplam:.3f},asetpts=PTS-STARTPTS,volume={seviye},afade=t=in:d=1.8,"
        f"afade=t=out:st={max(0.0, toplam - 2.8):.3f}:d=2.8[m];"
        f"[m][sk]sidechaincompress=threshold=0.03:ratio=4:attack=25:release=400:knee=4[md];"
        f"[sv][md]amix=inputs=2:duration=first:normalize=0,loudnorm=I={lufs}:TP=-1.5:LRA=11,"
        f"aformat=sample_rates=48000:channel_layouts=stereo[a]"
    )
    son = cikti / "video.mp4"
    calistir([
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", "taban.mp4",
        "-i", str(VARLIK / "wordmark" / "muhur_lockup.png"),
        "-i", "anlatim.wav",
        "-stream_loop", "-1", "-i", str(muz),
        "-filter_complex", f, "-map", "[v]", "-map", "[a]", "-t", f"{toplam:.3f}",
        "-c:v", "libx264", "-preset", prof["preset"], "-crf", str(prof["crf"]), "-r", str(fps),
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(son.resolve()),
    ], cwd=is_k, timeout=3000)
    log(f"Hikâye son kodlama: {time.time() - t_son:.1f} sn")

    kapak = _kapak_uret(bolum, ilk_gorsel, son, is_k, cikti / "kapak.jpg")
    aciklama = aciklama_olustur(bolum, araliklar)
    meta = {
        "bolum_id": bolum["bolum_id"],
        "baslik": bolum["baslik"],
        "dil": dil,
        "playlist_id": bolum.get("playlist_id") or VARSAYILAN_PLAYLIST,
        "publish_at": bolum.get("publish_at") or "",
        "sure": round(sure(son), 2),
        "planlanan_sure": toplam,
        "genislik": w,
        "yukseklik": h,
        "tts": sorted(motorlar),
        "kapak": kapak.name,
        "aciklama": aciklama,
        "etiketler": bolum.get("etiketler") or [],
        "araliklar": araliklar,
        "toplam_render_sn": round(time.time() - t0, 1),
    }
    yaz_json(cikti / "meta.json", meta)
    if os.environ.get("UZUN_ARA_SIL", "1") == "1":
        shutil.rmtree(is_k, ignore_errors=True)
    log(f"Hikâye render tamam: {bolum['bolum_id']} · {meta['sure']} sn · {w}x{h}")
    return meta


def eski_video_sil(yt: YouTube, video_id: str) -> bool:
    """Eski taslak videoyu YouTube'dan siler (çift video kalmaması için; fail-soft)."""
    vid = str(video_id or "").strip()
    if not vid or not video_id_gecerli(vid):
        return False
    try:
        http("DELETE", f"{YT_API}/videos", params={"id": vid}, headers=yt._h(), timeout=60)
        log(f"YouTube: eski taslak silindi ({vid})")
        return True
    except Exception as e:  # noqa: BLE001
        log(f"Uyarı: eski taslak silinemedi ({vid}: {type(e).__name__}: {str(e)[:120]})")
        return False


def telegram_bildir(meta: dict, sonuc: dict) -> bool:
    """Video zamanlandığında/yüklendiğinde Telegram'a bilgi mesajı yollar (kimlik yoksa sessizce atlar)."""
    if not (os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID")):
        log("Telegram kimliği ortamda yok; bildirim atlandı.")
        return False
    sure_sn = int(round(float(meta.get("sure") or 0)))
    pub_ham = str(sonuc.get("publish_at") or "").strip()
    if pub_ham:
        try:
            pub_tsi = datetime.fromisoformat(pub_ham.replace("Z", "+00:00")).astimezone(TZ_TR).strftime("%d.%m.%Y %H:%M TSİ")
        except ValueError:
            pub_tsi = pub_ham
    else:
        pub_tsi = "Belirtilmedi (private)"
    mesaj = "\n".join([
        "🎬 HİKÂYE SERİSİ YAYINA HAZIR",
        f"Bölüm: {meta.get('bolum_id')} · {meta.get('baslik')}",
        f"Süre: {sure_sn // 60}:{sure_sn % 60:02d} · TTS: {', '.join(meta.get('tts') or [])}",
        f"Oynatma listesi: {sonuc.get('playlist_id')} ({'eklendi' if sonuc.get('playlist_eklendi') else 'eklenemedi'})",
        f"Kapak: {'yüklendi' if sonuc.get('kapak_yuklendi') else 'atlandı'}",
        f"Durum: {sonuc.get('durum')} · Yayın: {pub_tsi}",
        sonuc.get("url") or "",
    ]).strip()
    try:
        Telegram().mesaj(mesaj)
        log("Telegram hikâye bildirimi gönderildi.")
        return True
    except Exception as e:  # noqa: BLE001
        log(f"Uyarı: Telegram bildirimi gönderilemedi ({type(e).__name__})")
        return False


def yukle_ve_zamanla(
    meta: dict,
    cikti: Path,
    *,
    client_json: str | None = None,
    token_json: str | None = None,
    sil_video_id: str = "",
) -> dict:
    yt = YouTube(client_json=client_json, token_json=token_json)
    silindi = eski_video_sil(yt, sil_video_id) if sil_video_id else False
    vid = yt.yukle_private(
        cikti / "video.mp4",
        meta["baslik"],
        meta["aciklama"],
        meta.get("etiketler") or [],
        dil=meta.get("dil", "tr"),
    )
    kapak = cikti / "kapak.jpg"
    kapak_ok = yt.kucuk_resim(vid, kapak) if kapak.exists() else False

    pl_id = str(meta.get("playlist_id") or VARSAYILAN_PLAYLIST).strip()
    pl_ok = False
    if pl_id:
        try:
            yt.playlist_ekle(vid, pl_id)
            pl_ok = True
        except Exception as e:  # noqa: BLE001
            log(f"Uyarı: oynatma listesine eklenemedi ({type(e).__name__}: {str(e)[:120]})")

    pub_ham = str(meta.get("publish_at") or "").strip() or sonraki_yayin_zamani()
    pub_utc = publish_at_coz(pub_ham)
    try:
        durum = yt.zamanla(vid, pub_utc)
    except Exception as e:  # noqa: BLE001
        log(f"Uyarı: zamanlama yapılamadı, video private kaldı ({type(e).__name__}: {str(e)[:120]})")
        durum = "private_yuklendi"

    sonuc = {
        "bolum_id": meta["bolum_id"],
        "video_id": vid,
        "url": f"https://youtu.be/{vid}",
        "playlist_id": pl_id,
        "playlist_eklendi": pl_ok,
        "kapak_yuklendi": kapak_ok,
        "eski_silindi": silindi,
        "publish_at": pub_utc or "",
        "durum": durum,
        "guncellendi": datetime.now(TZ_TR).isoformat(timespec="seconds"),
    }
    yaz_json(cikti / "sonuc.json", sonuc)
    st = durum_oku()
    st["bolumler"][meta["bolum_id"]] = sonuc
    durum_yaz(st)
    log(f"Hikâye YouTube tamam: {vid} · playlist={pl_id} · durum={durum} · publish_at={pub_utc}")
    telegram_bildir(meta, sonuc)
    return sonuc


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python hikaye_uret.py")
    p.add_argument("--bolum", help="Bölüm JSON yolu (ör. hikaye_bolumler/bolum_01.json)")
    p.add_argument("--siradaki", action="store_true", help="İşlenmemiş sıradaki bolum_XX.json dosyasını seç")
    p.add_argument("--cikti", help="Çıktı klasörü (varsayılan: cikti/hikaye/<bolum_id>)")
    p.add_argument("--kuru", action="store_true", help="640x360 hızlı kuru render")
    p.add_argument("--yukle", action="store_true", help="YouTube'a yükle, playlist'e ekle ve zamanla")
    p.add_argument("--sil-video-id", default="", help="Yükleme öncesi silinecek eski taslak YouTube video ID")
    p.add_argument("--motor", choices=["sinematik", "yazgi", "edge", "sessiz"], default=None)
    p.add_argument("--secret", help="YouTube client_secret JSON dosya yolu")
    p.add_argument("--token", help="YouTube token JSON dosya yolu")
    a = p.parse_args(argv)

    if a.bolum:
        bolum_yolu = Path(a.bolum)
    elif a.siradaki:
        bolum_yolu = siradaki_bolum()
        if not bolum_yolu:
            log("İşlenecek yeni hikâye bölümü yok.")
            return 0
    else:
        p.error("--bolum veya --siradaki belirtilmeli")

    bid = bolum_yolu.stem
    cikti = Path(a.cikti) if a.cikti else (KOK / "cikti" / "hikaye" / bid)
    meta = render_bolum(bolum_yolu, cikti, kuru=a.kuru, motor=a.motor)

    if a.yukle:
        c_json = Path(a.secret).read_text(encoding="utf-8") if a.secret else None
        t_json = Path(a.token).read_text(encoding="utf-8") if a.token else None
        yukle_ve_zamanla(meta, cikti, client_json=c_json, token_json=t_json, sil_video_id=a.sil_video_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())