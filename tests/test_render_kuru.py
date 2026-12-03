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
        from uzun.qa import olc
        from uzun.render import render
        s = copy.deepcopy(ORNEK)
        s["bolumler"] = [s["bolumler"][0], s["bolumler"][1], s["bolumler"][-1]]
        d = Path(tempfile.mkdtemp())
        try:
            with mock.patch.dict(os.environ, {"UZUN_TTS": "sessiz"}):
                meta = render(s, d, kuru=True, onizleme=False)
            o = olc(d / "video.mp4")
            self.assertEqual((o["genislik"], o["yukseklik"]), (640, 360))
            self.assertTrue(o["ses"])
            self.assertAlmostEqual(o["sure"], meta["planlanan_sure"], delta=0.6)
            self.assertFalse((d / "_is").exists())
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
