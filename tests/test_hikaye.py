"""Bağımsız "Sen Olsan Ne Yapardın?" hikâye serisi modülü testleri."""
import json
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import hikaye_uret as hu


class HikayeSerisiTest(unittest.TestCase):
    def test_bolum_01_verisi_ve_sahneler(self):
        yol = Path(__file__).resolve().parent.parent / "hikaye_bolumler" / "bolum_01.json"
        b = json.loads(yol.read_text(encoding="utf-8"))
        self.assertEqual(b["playlist_id"], "PLPsEB-KfACI4")
        self.assertEqual(b["publish_at"], "2026-12-08T13:00:00Z")
        self.assertEqual(len(b["sahneler"]), 5)
        for s in b["sahneler"]:
            self.assertTrue(hu.cumlelere_ayir(s["metin"]))
            self.assertTrue((Path(__file__).resolve().parent.parent / s["gorsel"]).exists())

    def test_aciklama_bolum_zamanlari(self):
        yol = Path(__file__).resolve().parent.parent / "hikaye_bolumler" / "bolum_01.json"
        b = json.loads(yol.read_text(encoding="utf-8"))
        acik = hu.aciklama_olustur(b, [(0.0, 45.0), (45.0, 115.0), (115.0, 185.0), (185.0, 255.0), (255.0, 310.0)])
        self.assertIn("00:00 Tek Düğüm: Saat 03:14", acik)
        self.assertIn("00:45 1. Tanım: Aras (İçerideki Yük)", acik)
        self.assertIn("01:55 2. Tanım: Kaan (Yanlış Saat)", acik)
        self.assertIn("03:05 3. Tanım: Mira (Kapanmamış Eşik)", acik)
        self.assertIn("04:15 Kesişim: Sen Olsan Ne Yapardın?", acik)
        self.assertIn("Yorumlara ARAS, KAAN ya da MİRA yaz.", acik)

    def test_sonraki_yayin_zamani_sali_persembe_cumartesi(self):
        tz = ZoneInfo("Europe/Istanbul")
        # 7 Aralık 2026 Pazartesi 21:30 TSİ → 8 Aralık 2026 Salı 16:00 TSİ = 13:00Z
        pzt = datetime(2026, 12, 7, 21, 30, tzinfo=tz)
        self.assertEqual(hu.sonraki_yayin_zamani(pzt), "2026-12-08T13:00:00Z")


if __name__ == "__main__":
    unittest.main()
