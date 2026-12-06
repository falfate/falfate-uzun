import copy
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from uzun.tts import ffmpeg_var

ORNEK = json.loads((Path(__file__).resolve().parent.parent / "ornek" / "ornek_spec.json").read_text(encoding="utf-8"))


@unittest.skipUnless(ffmpeg_var(), "ffmpeg yok")
class KuruRenderTest(unittest.TestCase):
    def test_kisa_kuru_render(self):
        from PIL import Image
        from uzun.qa import olc
        from uzun.render import render
        s = copy.deepcopy(ORNEK)
        s["kapak_metni"] = "ZAMANLAMA TERS"
        s["bolumler"] = [s["bolumler"][0], s["bolumler"][1], s["bolumler"][-1]]
        s["bolumler"][1]["diyagram"] = {
            "tip": "dongu",
            "baslik": "GECE 02:00 DÖNGÜSÜ",
            "ogeler": ["Gündüz erteleme", "Gece netlik", "Sabah sıfırlanma"],
        }
        d = Path(tempfile.mkdtemp())
        try:
            with mock.patch.dict(os.environ, {"UZUN_TTS": "sessiz"}):
                meta = render(s, d, kuru=True, onizleme=False)
            o = olc(d / "video.mp4")
            self.assertEqual((o["genislik"], o["yukseklik"]), (640, 360))
            self.assertTrue(o["ses"])
            self.assertAlmostEqual(o["sure"], meta["planlanan_sure"], delta=0.6)
            self.assertEqual(meta["diyagram_sayisi"], 1)
            kapak = d / "kapak.jpg"
            self.assertTrue(kapak.exists())
            with Image.open(kapak) as im:
                self.assertEqual(im.size, (1280, 720))
            self.assertFalse((d / "_is").exists())
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_kisa_kuru_yatay_zemin(self):
        from uzun.qa import olc
        from uzun.render import render
        d = Path(tempfile.mkdtemp())
        bg = d / "bg"
        bg.mkdir()
        for i, renk in enumerate(("#334455", "#553333", "#335544")):
            calistir = __import__("subprocess").run
            calistir(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                      "-i", f"color=c={renk}:s=1920x1080:d=2:r=24",
                      "-pix_fmt", "yuv420p", str(bg / f"ortak_0{i+1}.mp4")], check=True, timeout=30)
        s = copy.deepcopy(ORNEK)
        s["bolumler"] = [s["bolumler"][0], s["bolumler"][1], s["bolumler"][-1]]
        try:
            with mock.patch.dict(os.environ, {"UZUN_TTS": "sessiz", "UZUN_BG_DIR": str(bg)}):
                meta = render(s, d / "out", kuru=True, onizleme=False)
            self.assertEqual(meta["zemin"], "yatay")
            self.assertGreaterEqual(meta["parca_sayisi"], 2)
            o = olc(d / "out" / "video.mp4")
            self.assertEqual((o["genislik"], o["yukseklik"]), (640, 360))
            self.assertAlmostEqual(o["sure"], meta["planlanan_sure"], delta=0.8)
        finally:
            shutil.rmtree(d, ignore_errors=True)



if __name__ == "__main__":
    unittest.main()
