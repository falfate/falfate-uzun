"""ASS altyazı (16:9): kanca kartı, 1.6 sn koyu/minimal bölüm başlık kartı ve cümle parçaları."""
from __future__ import annotations

from pathlib import Path

from .plan import altyazi_zamanlari, parcala_ekran

BOLUM_KART_SN = 1.6


def _t(x: float) -> str:
    x = max(0.0, x)
    h = int(x // 3600)
    m = int((x % 3600) // 60)
    s = x % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _kac(s: str) -> str:
    return s.replace("{", "(").replace("}", ")").replace("\\", "/").replace("\n", "\\N")


def ass_metni(spec: dict, zam: list[dict], araliklar: list[tuple[float, float]], toplam: float, w: int, h: int) -> str:
    fs = round(h * 0.052)
    fk = round(h * 0.082)
    fb = round(h * 0.056)
    mv = round(h * 0.075)
    ol = max(1, round(h / 360))
    baslik = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Alt,Noto Sans,{fs},&H00FFFFFF,&H00FFFFFF,&H00101010,&H64000000,-1,0,0,0,100,100,0,0,1,{ol * 3},{ol},2,{round(w*0.08)},{round(w*0.08)},{mv},1
Style: Kanca,Noto Sans,{fk},&H00FFFFFF,&H00FFFFFF,&H00101010,&H64000000,-1,0,0,0,100,100,1,0,1,{ol * 4},{ol * 2},5,{round(w*0.08)},{round(w*0.08)},0,1
Style: BolumPerde,Noto Sans,10,&H000D0B0A,&H000D0B0A,&H000D0B0A,&H000D0B0A,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
Style: Bolum,Cinzel,{fb},&H0077C6E8,&H0077C6E8,&H00101010,&H64000000,0,0,0,0,100,100,3,0,1,{ol * 2},{ol},5,{round(w*0.10)},{round(w*0.10)},0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    olay = []
    bolumler = spec["bolumler"]
    perde_sekil = f"m 0 0 l {w} 0 l {w} {h} l 0 {h}"
    for i, b in enumerate(bolumler):
        if b.get("rol") == "kanca" or i == 0:
            continue
        bas = araliklar[i][0]
        bit = min(toplam, bas + BOLUM_KART_SN)
        # 1.6 sn'lik koyu/minimal bölüm başlık kartı geçişi
        olay.append(
            f"Dialogue: 1,{_t(bas)},{_t(bit)},BolumPerde,,0,0,0,,"
            f"{{\\an7\\pos(0,0)\\p1\\bord0\\shad0\\1c&H0D0B0A&\\1a&H34&\\fad(220,280)}}{perde_sekil}{{\\p0}}"
        )
        olay.append(
            f"Dialogue: 2,{_t(bas)},{_t(bit)},Bolum,,0,0,0,,{{\\fad(240,280)}}{_kac(b['ad'])}"
        )
    for z in zam:
        b = bolumler[z["bolum"]]
        c = b["cumleler"][z["cumle"]]
        ekran = c.get("ekran") or c["ses"]
        if b.get("rol") == "kanca":
            bit = z["bit"] + 0.3
            olay.append(f"Dialogue: 0,{_t(z['bas'])},{_t(bit)},Kanca,,0,0,0,,{{\\fad(200,250)}}{_kac(ekran)}")
            continue
        for s, e, p in altyazi_zamanlari(parcala_ekran(ekran.replace("\n", " ")), z["bas"], z["bit"] + 0.15):
            olay.append(f"Dialogue: 0,{_t(s)},{_t(e)},Alt,,0,0,0,,{{\\fad(120,120)}}{_kac(p)}")
    return baslik + "\n".join(olay) + "\n"


def ass_yaz(yol: Path, *a, **kw) -> Path:
    yol.write_text(ass_metni(*a, **kw), encoding="utf-8")
    return yol
