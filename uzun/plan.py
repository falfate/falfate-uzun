"""Saf (yan etkisiz) planlama: cümle zamanları, bölüm başları, klip parçaları, altyazı parçaları, açıklama."""
from __future__ import annotations

import math


def zaman_cizelgesi(bolumler: list[dict], sureler: list[list[float]], bosluk: dict) -> tuple[list[dict], float]:
    """Cümle süreleri → [{bolum, cumle, bas, bit}] ve toplam süre.

    sureler[i][j] = i. bölümün j. cümlesinin ses süresi (sn).
    """
    t = float(bosluk.get("basla", 0.35))
    out = []
    for i, b in enumerate(bolumler):
        if i > 0:
            t += float(bosluk.get("bolum", 0.9)) - float(bosluk.get("cumle", 0.45))
        for j, _ in enumerate(b["cumleler"]):
            d = float(sureler[i][j])
            out.append({"bolum": i, "cumle": j, "bas": round(t, 3), "bit": round(t + d, 3)})
            t += d + float(bosluk.get("cumle", 0.45))
    t -= float(bosluk.get("cumle", 0.45))
    toplam = round(t + float(bosluk.get("son", 2.2)), 3)
    return out, toplam


def bolum_araliklari(zam: list[dict], n_bolum: int, toplam: float) -> list[tuple[float, float]]:
    """Her bölümün görüntü aralığı: ilk bölüm 0'dan başlar; bölüm i, bölüm arası başlık kartı başında açılır."""
    baslar = []
    for i in range(n_bolum):
        ilk = next(z for z in zam if z["bolum"] == i)
        if i == 0:
            baslar.append(0.0)
        else:
            onceki_bit = max(z["bit"] for z in zam if z["bolum"] == i - 1)
            baslar.append(max(0.0, min(ilk["bas"] - 0.45, onceki_bit + 0.05)))
    out = []
    for i, b in enumerate(baslar):
        s = baslar[i + 1] if i + 1 < n_bolum else toplam
        out.append((round(b, 3), round(s, 3)))
    return out


def klip_parcalari(klipler: list[str], klip_sure: dict[str, float], hedef: float, en_fazla_yavas: float = 1.5) -> list[dict]:
    """Bölüm süresini klip parçalarıyla doldurur. Önce yavaşlatma (≤ en_fazla_yavas), yetmezse ileri-geri (bumerang).

    Dönüş: [{klip, yavas, ters, sure}] — toplam süre = hedef.
    """
    if hedef <= 0 or not klipler:
        return []
    ham = sum(klip_sure[k] for k in klipler)
    f = min(max(hedef / ham, 1.0), en_fazla_yavas)
    sira: list[tuple[str, bool]] = [(k, False) for k in klipler]
    tur = 0
    while sum(klip_sure[k] * f for k, _ in sira) < hedef - 1e-6:
        tur += 1
        geri = tur % 2 == 1
        sira += [(k, True) for k in reversed(klipler)] if geri else [(k, False) for k in klipler]
        if tur > 20:
            break
    out, kalan = [], hedef
    for k, ters in sira:
        if kalan <= 0.05:
            break
        d = min(klip_sure[k] * f, kalan)
        out.append({"klip": k, "yavas": round(f, 4), "ters": ters, "sure": round(d, 3)})
        kalan -= d
    # Çok kısa son parça (< 0,6 sn) bir öncekine katılmaz; görsel sıçramayı önlemek için öncekine eklenir
    if len(out) >= 2 and out[-1]["sure"] < 0.6:
        son = out.pop()
        out[-1]["sure"] = round(out[-1]["sure"] + son["sure"], 3)
        out[-1]["uzat"] = True
    return out


def parcala_ekran(metin: str, en_fazla_kelime: int = 7, en_fazla_karakter: int = 44) -> list[str]:
    """Ekran metnini kısa satırlara böler (cümle içinde noktalamada kesmeyi tercih eder)."""
    kel = metin.replace("\n", " \n ").split(" ")
    parcalar, cur = [], []
    for w in kel:
        if not w:
            continue
        if w == "\n":
            if cur:
                parcalar.append(" ".join(cur))
                cur = []
            continue
        aday = " ".join(cur + [w])
        if cur and (len(cur) >= en_fazla_kelime or len(aday) > en_fazla_karakter):
            parcalar.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
        if cur and len(cur) >= 3 and w[-1:] in ",;:" and len(cur) >= en_fazla_kelime - 2:
            parcalar.append(" ".join(cur))
            cur = []
    if cur:
        # Tek kelimelik kuyruk öncekine eklenir
        if parcalar and len(cur) == 1 and len(parcalar[-1]) + len(cur[0]) < en_fazla_karakter + 10:
            parcalar[-1] += " " + cur[0]
        else:
            parcalar.append(" ".join(cur))
    return parcalar


def altyazi_zamanlari(parcalar: list[str], bas: float, bit: float) -> list[tuple[float, float, str]]:
    """Cümle süresini parçalara karakter oranıyla paylaştırır (her parça ≥ 0,9 sn hedeflenir)."""
    if not parcalar:
        return []
    agir = [max(len(p), 8) for p in parcalar]
    top = sum(agir)
    out, t = [], bas
    for p, a in zip(parcalar, agir):
        d = (bit - bas) * a / top
        out.append((round(t, 3), round(t + d, 3), p))
        t += d
    return out


def zaman_damgasi(sn: float) -> str:
    sn = int(math.floor(sn))
    return f"{sn // 60}:{sn % 60:02d}"


def bolum_listesi(bolumler: list[dict], araliklar: list[tuple[float, float]]) -> list[dict]:
    """YouTube bölümleri: ilk 0:00, her biri ≥ 10 sn, en az 3. Kısa bölüm bir öncekine katılır."""
    ham = [{"ad": b["ad"], "bas": a[0], "bit": a[1]} for b, a in zip(bolumler, araliklar)]
    out: list[dict] = []
    for c in ham:
        if out and (out[-1]["bit"] - out[-1]["bas"]) < 10:
            out[-1]["bit"] = c["bit"]
        else:
            out.append(dict(c))
    if len(out) >= 2 and (out[-1]["bit"] - out[-1]["bas"]) < 10:
        son = out.pop()
        out[-1]["bit"] = son["bit"]
    if out:
        out[0]["bas"] = 0.0
    return out if len(out) >= 3 else []


ACIKLAMA_ETIKETLER: dict[str, tuple[str, str, str]] = {
    "tr": ("Bölümler", "Kaynaklar", "Ek okuma:"),
    "en": ("Chapters", "Sources", "Further reading:"),
    "ko": ("챕터", "참고", "더 읽기:"),
}


def aciklama_metni(spec: dict, bolumler_yt: list[dict], dil: str | None = None) -> str:
    """Açıklama: giriş + yerelleştirilmiş bölümler + kaynaklar. ≤ 4900 karakter."""
    d = str(dil or spec.get("dil") or "tr").strip().lower()
    bolum_baslik, kaynak_baslik, ek_okuma = ACIKLAMA_ETIKETLER.get(d, ACIKLAMA_ETIKETLER["tr"])
    parca = []
    if spec.get("aciklama"):
        parca.append(spec["aciklama"].strip())
    if bolumler_yt:
        parca.append(f"{bolum_baslik}\n" + "\n".join(f"{zaman_damgasi(b['bas'])} {b['ad']}" for b in bolumler_yt))
    kaynak = []
    if spec.get("kaynak_notu"):
        kaynak.append(str(spec["kaynak_notu"]).strip())
    if spec.get("kaynaklar"):
        if kaynak:
            kaynak.append(ek_okuma)
        kaynak += [f"• {k['ad']}: {k['url']}" for k in spec["kaynaklar"]]
    if kaynak:
        parca.append(f"{kaynak_baslik}\n" + "\n".join(kaynak))
    if spec.get("not"):
        parca.append(str(spec["not"]).strip())
    return "\n\n".join(parca)[:4900]
