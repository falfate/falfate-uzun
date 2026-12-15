import json
import os
import unittest
from datetime import datetime, timezone
from unittest import mock

from uzun import ortak, tg, yt


class YtTest(unittest.TestCase):
    def test_publish_at(self):
        simdi = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
        self.assertEqual(yt.publish_at_coz("2026-12-04T19:30:00+03:00", simdi), "2026-12-04T16:30:00Z")
        self.assertIsNone(yt.publish_at_coz("2026-12-04T12:00:00+03:00", simdi))
        self.assertIsNone(yt.publish_at_coz("", simdi))
        with self.assertRaises(ValueError):
            yt.publish_at_coz("2026-12-04T19:30:00", simdi)

    def test_video_id(self):
        self.assertTrue(yt.video_id_gecerli("dQw4w9WgXcQ"))
        self.assertFalse(yt.video_id_gecerli("x; rm -rf /"))

    def test_zamanla_cagrisi(self):
        cagri = []

        def sahte(method, url, **kw):
            cagri.append((method, url, kw))
            if "token" in url:
                return {"access_token": "erisim-jetonu-123456", "scope": "https://www.googleapis.com/auth/youtube.force-ssl"}
            return {}
        env = {"YOUTUBE_CLIENT_SECRET_JSON": json.dumps({"installed": {"client_id": "c", "client_secret": "s"}}),
               "YOUTUBE_TOKEN_TR": json.dumps({"refresh_token": "r"})}
        with mock.patch.dict(os.environ, env), mock.patch.object(yt, "http", sahte):
            y = yt.YouTube()
            self.assertEqual(y.zamanla("dQw4w9WgXcQ", "2026-12-04T16:30:00Z"), "zamanlandi")
            self.assertEqual(y.zamanla("dQw4w9WgXcQ", None), "yayinda")
        st = cagri[1][2]["json_body"]["status"]
        self.assertEqual(st["privacyStatus"], "private")
        self.assertEqual(st["publishAt"], "2026-12-04T16:30:00Z")
        self.assertEqual(cagri[2][2]["json_body"]["status"]["privacyStatus"], "public")

    def test_kanal_dili_token(self):
        env = {
            "YOUTUBE_CLIENT_SECRET_JSON": json.dumps({"installed": {"client_id": "c", "client_secret": "s"}}),
            "YOUTUBE_TOKEN_TR": json.dumps({"refresh_token": "r_tr"}),
            "YOUTUBE_TOKEN_EN": json.dumps({"refresh_token": "r_en"}),
            "YOUTUBE_TOKEN_KO": json.dumps({"refresh_token": "r_ko"}),
        }
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(yt.YouTube(dil="tr").rt, "r_tr")
            self.assertEqual(yt.YouTube(dil="en").rt, "r_en")
            self.assertEqual(yt.YouTube(dil="ko").rt, "r_ko")
            with self.assertRaises(ValueError):
                yt.YouTube(dil="de")


class TgTest(unittest.TestCase):
    def test_klavye_64_bayt(self):
        k = tg.klavye("dQw4w9WgXcQ", "2026-12-04_uzun_tr")
        for satir in k["inline_keyboard"]:
            for d in satir:
                self.assertLessEqual(len(d["callback_data"].encode()), 64)
        self.assertEqual(k["inline_keyboard"][0][0]["callback_data"], "lonay:dQw4w9WgXcQ:2026-12-04_uzun_tr")


class GizleTest(unittest.TestCase):
    def test_gizle(self):
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123456:ABCDEFGH"}):
            self.assertNotIn("ABCDEFGH", ortak.gizle("url bot123456:ABCDEFGH/send"))
        ortak.gizli_ekle("turetilmis-jeton-xyz")
        self.assertEqual(ortak.gizle("a turetilmis-jeton-xyz b"), "a *** b")


if __name__ == "__main__":
    unittest.main()
