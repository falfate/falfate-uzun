"""Bağımsız "Sen Olsan Ne Yapardın?" hikâye serisi modülü testleri."""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import hikaye_ses_yonetmeni as hsy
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
        pzt = datetime(2026, 12, 7, 21, 30, tzinfo=tz)
        self.assertEqual(hu.sonraki_yayin_zamani(pzt), "2026-12-08T13:00:00Z")

    def test_sinematik_ses_yonetmeni_modlar_ve_duraklar(self):
        yol = Path(__file__).resolve().parent.parent / "hikaye_bolumler" / "bolum_01.json"
        b = json.loads(yol.read_text(encoding="utf-8"))
        tum_bloklar = [blk for s in b["sahneler"] for blk in hsy.sahne_bloklari(s)]
        modlar = {blk["mod"] for blk in tum_bloklar}
        self.assertTrue({"anlati", "gerilim", "ic_ses", "muhur", "soru"}.issubset(modlar))

        self.assertEqual(
            hsy.tts_metni_hazirla("Yorumlara ARAS, KAAN ya da MİRA yaz."),
            "Yorumlara Aras, Kaan ya da Mira yaz.",
        )

        saat_blk = next(blk for blk in tum_bloklar if "üçü on dört" in blk["metin"])
        self.assertEqual(saat_blk["mod"], "gerilim")
        self.assertEqual(saat_blk["pitch"], "-7Hz")

        yazit_blk = next(blk for blk in tum_bloklar if "İçindeki eski yükü" in blk["metin"])
        self.assertEqual(yazit_blk["mod"], "muhur")

        dondu_blk = next(blk for blk in tum_bloklar if "parmakları yine dondu" in blk["metin"])
        self.assertEqual(dondu_blk["mod"], "gerilim")

        with tempfile.TemporaryDirectory() as tmp:
            wv, m = hsy.seslendir_blok(saat_blk, motor="sessiz", klasor=Path(tmp), izin_sessiz=True)
            self.assertTrue(wv.exists())
            self.assertEqual(m, "sessiz")

    def test_workflow_edge_tts_kurulumu(self):
        wf_yol = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "hikaye_serisi.yml"
        self.assertIn("edge-tts", wf_yol.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()