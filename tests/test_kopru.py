import tempfile
import unittest
from pathlib import Path

from uzun import kopru


class KopruTest(unittest.TestCase):
    def test_kanal_bazli_tek_dil_eslesmesi(self):
        with tempfile.TemporaryDirectory() as d:
            yol = Path(d) / "haftalik_uzunlar.json"
            kopru.kaydet(yol, dil="tr", video_id="trVid123456", pilot_id="yt_tr_w1_metal_toprak", baslik="TR Baslik", hafta="2026-W51")
            kopru.kaydet(yol, dil="en", video_id="enVid123456", pilot_id="yt_en_w1_love_timing", baslik="EN Title", hafta="2026-W51")
            veri = kopru.kaydet(yol, dil="ko", video_id="koVid123456", pilot_id="yt_ko_w1_timing_gunghap", baslik="KO 제목", hafta="2026-W51")
            self.assertEqual(kopru.hedef_video_id(veri, "tr", "2026-W51"), "trVid123456")
            self.assertEqual(kopru.hedef_video_id(veri, "en", "2026-W51"), "enVid123456")
            self.assertEqual(kopru.hedef_video_id(veri, "ko", "2026-W51"), "koVid123456")


if __name__ == "__main__":
    unittest.main()
