"""Kalite denetimi: çözünürlük, süre bandı, ses akışı, loudness."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path


def olc(yol: Path) -> dict:
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                   "stream=codec_type,width,height:format=duration", "-of", "json", str(yol)],
                                  capture_output=True, text=True, check=True, timeout=60).stdout)
    v = next((s for s in j.get("streams", []) if s.get("codec_type") == "video"), {})
    a = any(s.get("codec_type") == "audio" for s in j.get("streams", []))
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(yol), "-map", "0:a:0", "-af", "ebur128",
                        "-f", "null", "-"], capture_output=True, text=True, timeout=600)
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return {"genislik": v.get("width"), "yukseklik": v.get("height"), "sure": float(j["format"]["duration"]),
            "ses": a, "lufs": float(m[-1]) if m else None}


def denetle(
    yol: Path,
    *,
    genislik: int,
    yukseklik: int,
    bant: tuple[float, float] | None,
    lufs: float = -14,
    tavan: float = 540.0,
) -> list[str]:
    o = olc(yol)
    h = []
    if (o["genislik"], o["yukseklik"]) != (genislik, yukseklik):
        h.append(f"çözünürlük {o['genislik']}x{o['yukseklik']}")
    if o["genislik"] and o["yukseklik"] and o["genislik"] <= o["yukseklik"]:
        h.append("yatay değil (Shorts sayılabilir)")
    if bant:
        alt, ust = float(bant[0]), float(bant[1])
        if not (alt <= o["sure"] <= ust):
            h.append(f"süre {o['sure']:.1f} sn bant dışı {(alt, ust)}")
    if o["sure"] > tavan:
        h.append(f"süre {tavan:.0f} sn tavanını aşıyor")
    if not o["ses"]:
        h.append("ses akışı yok")
    if o["lufs"] is None or abs(o["lufs"] - lufs) > 2.5:
        h.append(f"loudness {o['lufs']} LUFS (hedef {lufs})")
    return h
