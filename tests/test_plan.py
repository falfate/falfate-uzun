import unittest

from uzun import plan


class PlanTest(unittest.TestCase):
    def test_zaman_cizelgesi(self):
        b = [{"cumleler": [1, 2]}, {"cumleler": [1]}]
        z, top = plan.zaman_cizelgesi(b, [[2.0, 3.0], [1.0]], {"basla": 0.5, "cumle": 0.5, "bolum": 1.0, "son": 2.0})
        self.assertEqual(z[0]["bas"], 0.5)
        self.assertEqual(z[1]["bas"], 3.0)
        self.assertEqual(z[2]["bas"], 7.0)
        self.assertEqual(top, 10.0)

    def test_klip_parcalari_toplam(self):
        ks = {"a": 4.0, "b": 4.0}
        for hedef in (5.0, 8.0, 11.0, 30.0):
            p = plan.klip_parcalari(["a", "b"], ks, hedef, 1.5)
            self.assertAlmostEqual(sum(x["sure"] for x in p), hedef, places=2)
            self.assertTrue(all(x["yavas"] <= 1.5 for x in p))

    def test_bumerang(self):
        p = plan.klip_parcalari(["a", "b"], {"a": 4.0, "b": 4.0}, 20.0, 1.5)
        self.assertTrue(any(x["ters"] for x in p))

    def test_parcala_ekran(self):
        p = plan.parcala_ekran("Bu geleneğe göre bazı insanlar ortamdaki değişimi daha erken fark eden bir ritim taşır.")
        self.assertTrue(all(len(x) <= 54 for x in p))
        self.assertEqual(" ".join(p).split(), "Bu geleneğe göre bazı insanlar ortamdaki değişimi daha erken fark eden bir ritim taşır.".split())

    def test_bolum_listesi_youtube_kurali(self):
        b = [{"ad": "A"}, {"ad": "B"}, {"ad": "C"}, {"ad": "D"}, {"ad": "E"}]
        out = plan.bolum_listesi(b, [(0, 4), (4, 30), (30, 60), (60, 90), (90, 95)])
        self.assertEqual(out[0]["bas"], 0.0)
        self.assertTrue(all(x["bit"] - x["bas"] >= 10 for x in out))
        self.assertEqual([x["ad"] for x in out], ["A", "C", "D"])
        self.assertEqual(plan.bolum_listesi(b[:2], [(0, 20), (20, 40)]), [])

    def test_aciklama_bolum_ve_kaynak(self):
        s = {"aciklama": "Giriş", "kaynak_notu": "Kaynak: Falfate kaynak kütüphanesi (kaynakçalı)"}
        a = plan.aciklama_metni(s, [{"ad": "A", "bas": 0}, {"ad": "B", "bas": 65}, {"ad": "C", "bas": 125}])
        self.assertIn("0:00 A", a)
        self.assertIn("1:05 B", a)
        self.assertIn("Kaynaklar\nKaynak: Falfate kaynak kütüphanesi (kaynakçalı)", a)
        self.assertNotIn("Ek okuma", a)
        b = plan.aciklama_metni({**s, "kaynaklar": [{"ad": "K", "url": "https://ornek.org/x"}]}, [])
        self.assertIn("Ek okuma:", b)
        self.assertIn("https://ornek.org/x", b)


if __name__ == "__main__":
    unittest.main()
