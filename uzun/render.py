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
              "-t", f"{p['sure']:.3f}", "-r", str(fps), "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
              "-g", str(fps * 2), str(yol)], timeout=600)



def _parca_zemin(klip: Path, sure_sn: float, w: int, h: int, fps: int, preset: str, crf: int, yol: Path) -> None:
    """Yatay klip → 16:9 cover-crop; anlatı daha uzunsa döngü."""
    f = (f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
         f"crop={w}:{h},fps={fps},format=yuv420p,setsar=1,setpts=PTS-STARTPTS[v]")
    calistir(["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", str(klip),
              "-filter_complex", f, "-map", "[v]", "-an", "-t", f"{sure_sn:.3f}",
              "-r", str(fps), "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
              "-g", str(fps * 2), str(yol)], timeout=600)


def _zemin_xfade(parcalar: list[Path], plan_z: list[dict], yol: Path, fps: int, preset: str, crf: int) -> None:
    """Parçaları çapraz geçişle birleştirir. capraz=0 olan sınırlarda kesme (concat) kullanılır."""
    if len(parcalar) == 1:
        calistir(["ffmpeg", "-y", "-loglevel", "error", "-i", str(parcalar[0]), "-c", "copy", str(yol)], timeout=300)
        return
    # Çapraz yoksa hızlı concat
    if all(p["capraz"] <= 0 for p in plan_z[:-1]):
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
                     "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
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
            wv, m = seslendir(c["ses"], motor=motor, ses_cfg=ses_cfg, kanca=False, klasor=ses_k,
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
    paralel = is_parcacigi or max(1, min(4, (os.cpu_count() or 2)))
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

    # 3) Altyazı + logo + müzik + loudnorm → son video
    t = time.time()
    fonts = is_k / "fonts"
    shutil.copytree(VARLIK / "fonts", fonts)
    ass_yaz(is_k / "alt.ass", spec, zam, araliklar, toplam, w, h)
    muz = VARLIK / "music" / "ambient_drone.mp3"
    seviye = float(a.get("muzik_seviye", 0.55))
    lufs = float(a.get("loudness_lufs", -14))
    wm_w = max(40, round(w * 0.11))
    f = (f"[1:v]scale={wm_w}:-1,format=rgba,colorchannelmixer=aa=0.8[wm];"
         f"[0:v][wm]overlay=W-w-{round(w * 0.025)}:{round(h * 0.035)},ass=alt.ass:fontsdir=fonts,format=yuv420p[v];"
         f"[2:a]asplit=2[sv][sk];"
         f"[3:a]atrim=0:{toplam:.3f},asetpts=PTS-STARTPTS,volume={seviye},afade=t=in:d=1.5,"
         f"afade=t=out:st={max(0.0, toplam - 2.5):.3f}:d=2.5[m];"
         f"[m][sk]sidechaincompress=threshold=0.03:ratio=4:attack=25:release=400:knee=4[md];"
         f"[sv][md]amix=inputs=2:duration=first:normalize=0,loudnorm=I={lufs}:TP=-1.5:LRA=11,"
         f"aformat=sample_rates=48000:channel_layouts=stereo[a]")
    son = cikti / "video.mp4"
    calistir(["ffmpeg", "-y", "-loglevel", "error", "-i", "taban.mp4",
              "-i", str(VARLIK / "wordmark" / "muhur_lockup.png"), "-i", "anlatim.wav",
              "-stream_loop", "-1", "-i", str(muz),
              "-filter_complex", f, "-map", "[v]", "-map", "[a]", "-t", f"{toplam:.3f}",
              "-c:v", "libx264", "-preset", prof["preset"], "-crf", str(prof["crf"]), "-r", str(fps),
              "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(son.resolve())], cwd=is_k, timeout=3000)
    sn_son = time.time() - t
    log(f"Son kodlama: {sn_son:.1f} sn")

    oniz = None
    if onizleme and not kuru:
        o = a.get("onizleme", {})
        oniz = cikti / "onizleme.mp4"
        calistir(["ffmpeg", "-y", "-loglevel", "error", "-i", str(son), "-vf", f"scale=-2:{o.get('yukseklik', 480)}",
                  "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{o.get('video_kbps', 900)}k",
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
    }
    yaz_json(cikti / "meta.json", meta)
    if os.environ.get("UZUN_ARA_SIL", "1") == "1":
        shutil.rmtree(is_k, ignore_errors=True)
    log(f"Render tamam: {meta['sure']} sn, {w}x{h}, toplam {meta['zaman']['toplam']} sn")
    return meta
