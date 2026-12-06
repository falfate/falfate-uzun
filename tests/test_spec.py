import copy
import json
import unittest
from pathlib import Path

from uzun import spec as sp

ORNEK = json.loads((Path(__file__).resolve().parent.parent / "ornek" / "ornek_spec.json").read_text(encoding="utf-8"))


class SpecTest(unittest.TestCase):
    def test_ornek_gecerli(self):
        self.assertEqual(sp.dogrula(ORNEK), [])

    def test_sifrele_coz(self):
        try:
            from cryptography.fernet import Fernet
        except ImportError:
            self.skipTest("cryptography yok")
        k = Fernet.generate_key()
        t = sp.sifrele(ORNEK, k)
        self.assertNotIn("Saju", t)
        self.assertEqual(sp.coz(t, k), ORNEK)
        with self.assertRaises(ValueError):
            sp.coz(t, Fernet.generate_key())
        self.assertLess(len(t), 60000)

    def test_hata_metni_icerik_sizdirmaz(self):
        s = copy.deepcopy(ORNEK)
        s["bolumler"][1]["cumleler"][0]["ses"] = "gizli cümle www.ornek.com adresinde"
        h = sp.dogrula(s)
        self.assertTrue(h)
        self.assertFalse(any("gizli cümle" in x for x in h))

    def test_klip_ve_rol(self):
        s = copy.deepcopy(ORNEK)
        s["bolumler"][2]["klipler"] = ["../../etc/passwd"]
        s["bolumler"][3]["rol"] = "baska"
        h = " ".join(sp.dogrula(s))
        self.assertIn("klip", h)
        self.assertIn("rol", h)

    def test_kaynak_url_https(self):
        s = copy.deepcopy(ORNEK)
        s["kaynaklar"] = [{"ad": "K", "url": "http://ornek.org"}]
        self.assertTrue(any("https" in x for x in sp.dogrula(s)))

    def test_ass_ozel_karakter(self):
        s = copy.deepcopy(ORNEK)
        s["bolumler"][1]["cumleler"][0]["ses"] = "bir {\\pos(1,1)} deneme"
        self.assertTrue(sp.dogrula(s))

    def test_id_ve_playlist(self):
        s = copy.deepcopy(ORNEK)
        s["id"] = "a b"
        s["playlistler"] = ["kısa"]
        h = " ".join(sp.dogrula(s))
        self.assertIn("id", h)
        self.assertIn("playlist", h)

    def test_grup_klipleri(self):
        self.assertEqual(sp.bolum_klipleri({"grup": "saju"}), ["saju_1", "saju_2", "saju_3", "saju_4"])

    def test_zemin_seti(self):
        s = copy.deepcopy(ORNEK)
        self.assertEqual(sp.dogrula(s), [])
        s["zemin_seti"] = "yeniyil"
        self.assertEqual(sp.dogrula(s), [])
        s["zemin_seti"] = "gizli"
        self.assertTrue(any("zemin_seti" in x for x in sp.dogrula(s)))

    def test_cok_dilli_spec(self):
        for dil in ("tr", "en", "ko"):
            s = copy.deepcopy(ORNEK)
            s["dil"] = dil
            self.assertEqual(sp.dogrula(s), [], dil)
        s_bad = copy.deepcopy(ORNEK)
        s_bad["dil"] = "de"
        self.assertTrue(any("dil" in x for x in sp.dogrula(s_bad)))

    def test_kapak_metni_ve_diyagram(self):
        s = copy.deepcopy(ORNEK)
        s["kapak_metni"] = "ZAMANLAMA TERS"
        s["bolumler"][1]["diyagram"] = {
            "tip": "kontrast",
            "baslik": "ATEŞ — TOPRAK",
            "ogeler": ["Geç ısınan başlangıç", "Durmayan ivme"],
        }
        s["bolumler"][2]["diyagram"] = {
            "tip": "dongu",
            "baslik": "GECE 02:00 DÖNGÜSÜ",
            "ogeler": ["Gündüz erteleme", "Gece netlik", "Sabah sıfırlanma"],
        }
        self.assertEqual(sp.dogrula(s), [])

        s_bad = copy.deepcopy(s)
        s_bad["bolumler"][1]["diyagram"]["ogeler"] = ["Tek öğe"]
        self.assertTrue(any("diyagram" in x for x in sp.dogrula(s_bad)))


if __name__ == "__main__":
    unittest.main()
