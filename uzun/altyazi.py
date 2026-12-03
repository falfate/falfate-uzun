"""ASS altyazı (16:9): kanca kartı, bölüm başlığı, cümle parçaları, kaynak notu."""
from __future__ import annotations

from pathlib import Path

from .plan import altyazi_zamanlari, parcala_ekran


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
    fb = round(h * 0.042)
    fn = round(h * 0.03)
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
Style: Bolum,Cinzel,{fb},&H0041A4D9,&H0041A4D9,&H00101010,&H64000000,-1,0,0,0,100,100,2,0,1,{ol * 2},{ol},8,{round(w*0.08)},{round(w*0.08)},{round(h*0.06)},1
Style: Not,Noto Sans,{fn},&H00E6E6E6,&H00E6E6E6,&H00101010,&H64000000,0,0,0,0,100,100,0,0,1,{ol * 2},0,3,{round(w*0.03)},{round(w*0.03)},{round(h*0.03)},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    olay = []
    bolumler = spec["bolumler"]
    for i, b in enumerate(bolumler):
        if b.get("rol") == "kanca" or i == 0:
            continue
        bas = araliklar[i][0] + 0.2
        olay.append(f"Dialogue: 1,{_t(bas)},{_t(bas + 3.0)},Bolum,,0,0,0,,{{\\fad(300,400)}}{_kac(b['ad'])}")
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
    if spec.get("kaynaklar") or spec.get("kaynak_notu"):
        olay.append(f"Dialogue: 0,{_t(max(0.0, toplam - 6.0))},{_t(toplam)},Not,,0,0,0,,{{\\fad(400,300)}}Kaynaklar açıklamada")
    return baslik + "\n".join(olay) + "\n"


def ass_yaz(yol: Path, *a, **kw) -> Path:
    yol.write_text(ass_metni(*a, **kw), encoding="utf-8")
    return yol
