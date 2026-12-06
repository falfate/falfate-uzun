"""Yatay zemin havuzu: önek, dönüş, peş peşe tekrar yok, döngü, çapraz, yedek (boş havuz)."""
import os
from datetime import date
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from uzun import zemin


def _k(ad, sure, on_ek=None):
    return {"id": Path(ad).stem, "yol": Path(ad), "on_ek": on_ek or zemin.on_ek(ad), "sure": sure}


def _parca(havuz, hedef, bolumler=None, capraz=0.6):
    bolumler = bolumler or [{"grup": "saat"}]
    araliklar = [(0.0, hedef)] if len(bolumler) == 1 else None
    if araliklar is None:
        raise ValueError("çok bölüm için aralık verin")
    return zemin.zemin_parcalari(bolumler, araliklar, havuz, capraz)


class ZeminTest(unittest.TestCase):
    def test_on_ek_ve_bolum_etiket(self):
        self.assertEqual(zemin.on_ek("saju_01.mp4"), "saju")
        self.assertEqual(zemin.on_ek("saman-2.MOV"), "saman")
        self.assertEqual(zemin.on_ek("ortak.mp4"), "ortak")
        self.assertEqual(zemin.on_ek("ortak_03.mp4"), "ortak")
        self.assertEqual(zemin.on_ek("yagmur_1.mp4"), "ortak")
        self.assertEqual(zemin.bolum_etiket({"grup": "saju"}), "saju")
        self.assertEqual(zemin.bolum_etiket({"grup": "saman"}), "saman")
        self.assertEqual(zemin.bolum_etiket({"grup": "saat"}), "ortak")
        self.assertEqual(zemin.bolum_etiket({"grup": "saju", "zemin": "ortak"}), "ortak")
        self.assertEqual(zemin.bolum_etiket({"zemin": "saman", "grup": "saat"}), "saman")

    def test_bos_havuz(self):
        self.assertEqual(zemin.zemin_parcalari([{"grup": "saju"}], [(0, 20)], [], 0.6), [])
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(zemin.havuz_tara(Path(d)), [])
            (Path(d) / "not_video.txt").write_text("x")
            self.assertEqual(zemin.havuz_tara(Path(d), sure_al=lambda p: 8.0), [])

    def test_havuz_tara_sirali_ve_sure(self):
        with tempfile.TemporaryDirectory() as d:
            k = Path(d)
            for ad in ("saman_02.mp4", "saju_01.mp4", "ortak_01.mp4", ".gizli.mp4"):
                (k / ad).write_bytes(b"x")
            sureler = {"saju_01.mp4": 8.0, "saman_02.mp4": 7.5, "ortak_01.mp4": 8.2}
            h = zemin.havuz_tara(k, sure_al=lambda p: sureler[p.name])
            self.assertEqual([x["id"] for x in h], ["ortak_01", "saju_01", "saman_02"])
            self.assertEqual(h[1]["on_ek"], "saju")
            self.assertEqual(h[2]["sure"], 7.5)

    def test_donus_peş_pese_yok_ve_sure_esit(self):
        havuz = [_k("ortak_1.mp4", 8), _k("ortak_2.mp4", 8), _k("ortak_3.mp4", 8)]
        p = _parca(havuz, 24.0, capraz=0.6)
        self.assertAlmostEqual(zemin.benzersiz_sure(p), 24.0, places=2)
        ids = [x["id"] for x in p]
        self.assertGreaterEqual(len(ids), 3)
        self.assertTrue(all(a != b for a, b in zip(ids, ids[1:])))
        self.assertTrue(all(x["capraz"] == 0.6 or i == len(p) - 1 for i, x in enumerate(p) if x["capraz"]))
        self.assertEqual(p[-1]["capraz"], 0.0)
        # 3×8 sn, üç klip birer kez
        self.assertEqual(ids, ["ortak_1", "ortak_2", "ortak_3"])

    def test_bolum_onek_secimi(self):
        havuz = [_k("saju_1.mp4", 8), _k("saju_2.mp4", 8),
                 _k("saman_1.mp4", 8), _k("ortak_1.mp4", 8)]
        bolumler = [{"grup": "saju"}, {"grup": "saman"}, {"grup": "saat"}]
        araliklar = [(0, 16), (16, 24), (24, 32)]
        p = zemin.zemin_parcalari(bolumler, araliklar, havuz, 0.6)
        self.assertAlmostEqual(zemin.benzersiz_sure(p), 32.0, places=2)
        # ilk 16 sn saju, sonra saman, sonra ortak
        def etiket_t(t):
            for x in p:
                bit = x["bas"] + x["sure"] - x["capraz"]
                if t < bit - 1e-6:
                    return x["on_ek"]
            return p[-1]["on_ek"]
        self.assertEqual(etiket_t(1), "saju")
        self.assertEqual(etiket_t(10), "saju")
        self.assertEqual(etiket_t(17), "saman")
        self.assertEqual(etiket_t(25), "ortak")
        ids = [x["id"] for x in p]
        self.assertTrue(all(a != b for a, b in zip(ids, ids[1:])))

    def test_tek_onek_yedekle_karisir(self):
        # Tek saju klibi uzun bölümde ortak ile nöbetleşir (aynı klip peş peşe gelmez)
        havuz = [_k("saju_1.mp4", 8), _k("ortak_1.mp4", 8), _k("ortak_2.mp4", 8)]
        p = zemin.zemin_parcalari([{"grup": "saju"}], [(0, 32)], havuz, 0.6)
        ids = [x["id"] for x in p]
        self.assertEqual(ids[0], "saju_1")
        self.assertNotEqual(ids[1], "saju_1")
        self.assertTrue(all(a != b for a, b in zip(ids, ids[1:])))
        self.assertIn("saju_1", ids[2:])  # sonra tekrar saju'ya döner
        self.assertAlmostEqual(zemin.benzersiz_sure(p), 32.0, places=2)

    def test_tek_klip_dongu_yeni_parca_acmaz(self):
        havuz = [_k("ortak_1.mp4", 8)]
        p = _parca(havuz, 20.0, capraz=0.6)
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0]["id"], "ortak_1")
        self.assertEqual(p[0]["capraz"], 0.0)
        self.assertAlmostEqual(p[0]["sure"], 20.0, places=2)

    def test_kisa_kuyruk_birlesir(self):
        havuz = [_k("ortak_1.mp4", 8), _k("ortak_2.mp4", 8)]
        p = _parca(havuz, 16.4, capraz=0.6)  # 0.4 sn kuyruk yeni parça olmamalı
        self.assertAlmostEqual(zemin.benzersiz_sure(p), 16.4, places=2)
        self.assertTrue(all(a != b for a, b in zip([x["id"] for x in p], [x["id"] for x in p][1:])))
        self.assertTrue(all(x["sure"] - x["capraz"] >= 0.5 for x in p))

    def test_klasor_env_ve_ayar(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.dict(os.environ, {"UZUN_BG_DIR": d}):
                self.assertEqual(zemin.zemin_klasor({}), Path(d))
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("UZUN_BG_DIR", None)
                os.environ.pop("UZUN_ZEMIN", None)
                p = zemin.zemin_klasor({"uzun_bg": {"klasor": d}})
                self.assertEqual(p, Path(d))
                rel = zemin.zemin_klasor({"uzun_bg": {"klasor": "klipler/uzun_bg"}})
                self.assertTrue(rel.as_posix().endswith("klipler/uzun_bg"))
            self.assertEqual(zemin.capraz_sn({"uzun_bg": {"capraz_sn": 0.8}}), 0.8)

    def test_kisa_klip_392_ve_saman_yoksa_ortak(self):
        """3,92 sn klipler (0,6 < süre) döner; saman_* yoksa saman bölümü hatasız ortak'a düşer."""
        havuz = [_k("saju_01_agac.mp4", 3.92), _k("saju_02_ates.mp4", 3.92),
                 _k("ortak_01_tohum.mp4", 3.92), _k("ortak_02_fener.mp4", 3.92)]
        bolumler = [{"grup": "saju"}, {"grup": "saman"}, {"grup": "saat"}]
        araliklar = [(0, 12.0), (12.0, 24.0), (24.0, 36.0)]
        p = zemin.zemin_parcalari(bolumler, araliklar, havuz, 0.6)
        self.assertAlmostEqual(zemin.benzersiz_sure(p), 36.0, places=2)
        self.assertTrue(all(a != b for a, b in zip([x["id"] for x in p], [x["id"] for x in p][1:])))
        self.assertTrue(all(x["capraz"] == 0.6 for x in p[:-1]))
        self.assertEqual(p[-1]["capraz"], 0.0)
        # saman bölümü (12–24) ortak önekli, saju_* değil
        def parca_t(t):
            for x in p:
                if t < x["bas"] + x["sure"] - x["capraz"] - 1e-6:
                    return x
            return p[-1]
        self.assertEqual(parca_t(1)["on_ek"], "saju")
        self.assertEqual(parca_t(13)["on_ek"], "ortak")
        self.assertEqual(parca_t(25)["on_ek"], "ortak")
        self.assertTrue(all(x["sure"] >= 3.92 for x in p[:-1]))  # capraz için uzatma

    def test_hikaye_klasoru_okunmaz(self):
        """havuz_tara yalnızca verilen klasörü tarar; kardeş hikaye_mektup karışmaz."""
        with tempfile.TemporaryDirectory() as d:
            bg, hk = Path(d) / "uzun_bg", Path(d) / "hikaye_mektup"
            bg.mkdir(); hk.mkdir()
            (bg / "ortak_01.mp4").write_bytes(b"x")
            (hk / "sahne01.mp4").write_bytes(b"x")
            h = zemin.havuz_tara(bg, sure_al=lambda p: 3.92)
            self.assertEqual([x["id"] for x in h], ["ortak_01"])
            self.assertFalse(any("sahne" in x["id"] for x in h))

    def test_zemin_seti_yeniyil(self):
        """yeniyil seti: klasör + üç ortak ek; varsayılan havuz yeniyil okumaz."""
        with tempfile.TemporaryDirectory() as d:
            kok = Path(d)
            yil, bg, hk = kok / "klipler" / "yeniyil", kok / "klipler" / "uzun_bg", kok / "klipler" / "hikaye_mektup"
            yil.mkdir(parents=True); bg.mkdir(parents=True); hk.mkdir(parents=True)
            for ad in ("yeniyil_01_anahtar.mp4", "yeniyil_02_buz_eriyen_cam.mp4"):
                (yil / ad).write_bytes(b"x")
            for ad in ("ortak_01_tohum.mp4", "ortak_02_fener.mp4", "ortak_03_karli_orman.mp4",
                       "ortak_04_parlayan_agac.mp4", "saju_01_agac.mp4"):
                (bg / ad).write_bytes(b"x")
            (hk / "sahne01.mp4").write_bytes(b"x")
            olc = lambda p: 3.92
            varsayilan = zemin.havuz_tara(bg, sure_al=olc)
            self.assertEqual(sorted(x["id"] for x in varsayilan),
                             ["ortak_01_tohum", "ortak_02_fener", "ortak_03_karli_orman",
                              "ortak_04_parlayan_agac", "saju_01_agac"])
            self.assertFalse(any("yeniyil" in x["id"] or "sahne" in x["id"] for x in varsayilan))
            h = zemin.zemin_havuzu({}, a={"uzun_bg": {"klasor": str(bg)}}, sure_al=olc, kok=kok)
            self.assertEqual({x["id"] for x in h}, {x["id"] for x in varsayilan})
            h = zemin.zemin_havuzu({"zemin_seti": "yeniyil"}, sure_al=olc, kok=kok)
            ids = [x["id"] for x in h]
            self.assertEqual(ids, ["ortak_02_fener", "ortak_03_karli_orman", "ortak_04_parlayan_agac",
                                   "yeniyil_01_anahtar", "yeniyil_02_buz_eriyen_cam"])
            self.assertNotIn("ortak_01_tohum", ids)
            self.assertNotIn("saju_01_agac", ids)
            self.assertNotIn("sahne01", ids)
            self.assertEqual(zemin.zemin_havuzu({"zemin_seti": "yok"}, sure_al=olc, kok=kok), [])

    def test_karisik_sure_392_ve_793(self):
        """3,92 ve 7,93 sn klipler aynı dönüşte; çapraz 0,6 her iki süreden kısa, toplam süre tutar."""
        havuz = [_k("ortak_01_tohum.mp4", 3.92), _k("ortak_05_topac.mp4", 7.93),
                 _k("ortak_06_acan_cicek.mp4", 7.93), _k("saju_01_agac.mp4", 3.92)]
        bolumler = [{"grup": "saat"}, {"grup": "saju"}]
        p = zemin.zemin_parcalari(bolumler, [(0, 20.0), (20.0, 40.0)], havuz, 0.6)
        self.assertAlmostEqual(zemin.benzersiz_sure(p), 40.0, places=2)
        ids = [x["id"] for x in p]
        self.assertTrue(all(a != b for a, b in zip(ids, ids[1:])))
        self.assertTrue(all(x["capraz"] == 0.6 for x in p[:-1]))
        self.assertEqual(p[-1]["capraz"], 0.0)
        # her iki süre de kullanılmış olmalı (uzatma/çapraz ile 7,93 kaynak ≥ 7,93 veya 3,92 kaynak)
        sureler = {x["id"]: x["sure"] - x["capraz"] for x in p}
        self.assertTrue(any(abs(v - 7.93) < 0.05 or v > 7.0 for k, v in sureler.items() if "topac" in k or "cicek" in k))
        self.assertTrue(any("saju" in i for i in ids))

    def test_gercek_havuz_karisik_sure(self):
        """Depodaki uzun_bg: karışık süreler, saman/saju/ortak önekleri, plan hatasız."""
        h = zemin.havuz_tara(zemin.zemin_klasor({"uzun_bg": {"klasor": "klipler/uzun_bg"}}))
        if len(h) < 10:
            self.skipTest("uzun_bg klipleri yok")
        sureler = {round(x["sure"], 2) for x in h}
        self.assertTrue(any(s < 5 for s in sureler) and any(s > 7 for s in sureler))
        bolumler = [{"grup": "saju"}, {"grup": "saman"}, {"grup": "saat"}]
        p = zemin.zemin_parcalari(bolumler, [(0, 50), (50, 100), (100, 160)], h, 0.6)
        self.assertAlmostEqual(zemin.benzersiz_sure(p), 160.0, delta=0.05)
        ids = [x["id"] for x in p]
        self.assertTrue(all(a != b for a, b in zip(ids, ids[1:])))
        def etiket_t(t):
            for x in p:
                if t < x["bas"] + x["sure"] - x["capraz"] - 1e-6:
                    return x["on_ek"]
            return p[-1]["on_ek"]
        self.assertEqual(etiket_t(1), "saju")
        self.assertEqual(etiket_t(60), "saman")
        # 21 klibin tamamı bitmeden hiçbir klip ikinci kez seçilmez
        ilk_tur = ids[:len(h)]
        self.assertEqual(len(ilk_tur), len(set(ilk_tur)), f"ilk turda tekrar var: {ilk_tur}")

    def test_zemin_gun_spec(self):
        self.assertEqual(zemin.zemin_gun({"id": "2026-12-04_uzun_tr"}), date(2026, 12, 4))
        self.assertEqual(zemin.zemin_gun({"tarih": "2026-12-25"}), date(2026, 12, 25))
        self.assertEqual(zemin.zemin_gun({"publish_at": "2026-12-05T19:30:00+03:00"}), date(2026, 12, 5))
        # UTC 22:00 = İstanbul'da ertesi gün
        self.assertEqual(zemin.zemin_gun({"publish_at": "2026-12-04T22:00:00Z"}), date(2026, 12, 5))
        self.assertEqual(zemin.zemin_gun({}, bugun=date(2026, 1, 2)), date(2026, 1, 2))
        self.assertEqual(zemin.zemin_gun(bugun=date(2026, 1, 2)), date(2026, 1, 2))

    def test_gunluk_kaydirma(self):
        """Farklı günler farklı ilk klip; aynı gün birebir aynı dizi; peş peşe tekrar yok."""
        havuz = [_k("ortak_01.mp4", 4), _k("ortak_02.mp4", 4), _k("ortak_03.mp4", 4),
                 _k("ortak_04.mp4", 4), _k("saju_01.mp4", 4)]
        bolumler, araliklar = [{"grup": "saat"}], [(0, 16)]
        a = zemin.zemin_parcalari(bolumler, araliklar, havuz, 0.6, gun=date(2026, 12, 4))
        b = zemin.zemin_parcalari(bolumler, araliklar, havuz, 0.6, gun=date(2026, 12, 5))
        a2 = zemin.zemin_parcalari(bolumler, araliklar, havuz, 0.6, gun=date(2026, 12, 4))
        self.assertEqual([x["id"] for x in a], [x["id"] for x in a2])
        self.assertNotEqual(a[0]["id"], b[0]["id"])
        self.assertNotEqual([x["id"] for x in a], [x["id"] for x in b])
        self.assertTrue(all(x != y for x, y in zip([i["id"] for i in a], [i["id"] for i in a][1:])))
        self.assertTrue(all(x != y for x, y in zip([i["id"] for i in b], [i["id"] for i in b][1:])))
        # yeniyil benzeri tek önek havuzu
        yil = [_k("yeniyil_0%d.mp4" % i, 4) for i in range(1, 6)] + [_k("ortak_02_fener.mp4", 4)]
        ya = zemin.zemin_parcalari(bolumler, araliklar, yil, 0.6, gun=date(2026, 12, 4))
        yb = zemin.zemin_parcalari(bolumler, araliklar, yil, 0.6, gun=date(2026, 12, 5))
        self.assertEqual([x["id"] for x in ya],
                         [x["id"] for x in zemin.zemin_parcalari(bolumler, araliklar, yil, 0.6, gun=date(2026, 12, 4))])
        self.assertNotEqual(ya[0]["id"], yb[0]["id"])
        # bölüm sınırı + saman yedek, tarihli
        hav2 = [_k("saju_01.mp4", 3.92), _k("saju_02.mp4", 3.92),
                _k("ortak_01.mp4", 3.92), _k("ortak_02.mp4", 3.92)]
        p = zemin.zemin_parcalari(
            [{"grup": "saju"}, {"grup": "saman"}], [(0, 12.0), (12.0, 24.0)], hav2, 0.6,
            gun=date(2026, 12, 8))
        self.assertAlmostEqual(zemin.benzersiz_sure(p), 24.0, places=2)

        def etiket_t(t):
            for x in p:
                if t < x["bas"] + x["sure"] - x["capraz"] - 1e-6:
                    return x["on_ek"]
            return p[-1]["on_ek"]
        self.assertEqual(etiket_t(1), "saju")
        self.assertEqual(etiket_t(13), "ortak")


if __name__ == "__main__":
    unittest.main()
