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

    def test_aciklama_yerellestirme_ve_bolum_karti(self):
        from uzun import altyazi, ortak, tts

        bolumler = [{"ad": "Intro", "bas": 0}, {"ad": "Part 1", "bas": 40}, {"ad": "Outro", "bas": 90}]
        en_txt = plan.aciklama_metni({"dil": "en", "aciklama": "Hi", "kaynak_notu": "Ref"}, bolumler)
        self.assertIn("Chapters\n0:00 Intro", en_txt)
        self.assertIn("Sources\nRef", en_txt)
        ko_txt = plan.aciklama_metni({"dil": "ko", "aciklama": "안녕", "kaynak_notu": "참고문헌"}, bolumler)
        self.assertIn("챕터\n0:00 Intro", ko_txt)
        self.assertIn("참고\n참고문헌", ko_txt)

        # 1.6 sn bölüm kartı + "Kaynaklar açıklamada" yok
        spec = {
            "dil": "tr",
            "kaynak_notu": "Kaynak",
            "bolumler": [
                {"ad": "Giriş", "rol": "kanca", "cumleler": [{"ses": "Kanca?"}]},
                {"ad": "Soru 1", "rol": "govde", "cumleler": [{"ses": "Birinci cümle."}]},
                {"ad": "Kapanış", "rol": "kapanis", "cumleler": [{"ses": "Son cümle."}]},
            ],
        }
        zam, top = plan.zaman_cizelgesi(spec["bolumler"], [[2.0], [3.0], [2.5]], ortak.ayar()["bosluk"])
        ar = plan.bolum_araliklari(zam, 3, top)
        ass = altyazi.ass_metni(spec, zam, ar, top, 1920, 1080)
        self.assertIn("BolumPerde", ass)
        self.assertIn(",Bolum,,0,0,0,,{\\fad(240,280)}Soru 1", ass)
        self.assertNotIn("Kaynaklar açıklamada", ass)

        # Tek erkek ses haritası + diri tempo (kadın kanca sesi yok)
        a = ortak.ayar()
        self.assertEqual(a["bosluk"]["bolum"], 1.6)
        self.assertNotIn("kanca_ses", a["ses"])
        self.assertNotIn("edge_kanca", a["ses"])
        self.assertEqual(tts.dil_ses_cfg(a["ses"], "tr")["anlatici"], "male-01")
        self.assertEqual(tts.dil_ses_cfg(a["ses"], "tr")["yavas"], 0.90)
        self.assertEqual(tts.dil_ses_cfg(a["ses"], "tr")["edge_hiz"], "-12%")
        self.assertEqual(tts.dil_ses_cfg(a["ses"], "en")["edge_anlatici"], "en-US-AndrewNeural")
        self.assertEqual(tts.dil_ses_cfg(a["ses"], "en")["edge_hiz"], "-6%")
        self.assertEqual(tts.dil_ses_cfg(a["ses"], "ko")["edge_anlatici"], "ko-KR-InJoonNeural")
        self.assertEqual(tts.dil_ses_cfg(a["ses"], "ko")["edge_hiz"], "-8%")


if __name__ == "__main__":
    unittest.main()
