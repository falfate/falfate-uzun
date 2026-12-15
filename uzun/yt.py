"""YouTube Data API v3: PRIVATE yükleme, oynatma listesine ekleme/çıkarma, publishAt ile zamanlama.

Kimlik: ortam değişkenleri YOUTUBE_CLIENT_SECRET_JSON (OAuth istemci JSON) ve YOUTUBE_TOKEN_TR
(en az {"refresh_token": ...}). Kapsam: youtube.upload + youtube.force-ssl (videos.update, playlistItems).
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from .ortak import HttpHata, gizli_ekle, http, log

API = "https://www.googleapis.com/youtube/v3"
_VID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_PL = re.compile(r"^[A-Za-z0-9_-]{10,64}$")


def video_id_gecerli(v: str) -> bool:
    return bool(_VID.match(v or ""))


def publish_at_coz(s: str | None, simdi: datetime | None = None) -> str | None:
    """RFC3339 (UTC 'Z' ya da ofsetli) → gelecekteyse UTC 'YYYY-MM-DDTHH:MM:SSZ', değilse None."""
    if not s:
        return None
    try:
        t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("publish_at biçimi geçersiz") from None
    if t.tzinfo is None:
        raise ValueError("publish_at saat dilimi içermeli")
    t = t.astimezone(timezone.utc)
    simdi = simdi or datetime.now(timezone.utc)
    if (t - simdi).total_seconds() < 120:
        return None
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


DILLER_YT = ("tr", "en", "ko")

KANAL_LISTELERI = {
    "tr": {
        "haftalik": (
            "Haftalık Okuma | Tek Soru, 3 Farklı Gelenek (Astroloji · Saju · Şaman)",
            "Her Pazar yeni haftalık okuma: Astroloji, Kore doğum haritası (Saju) ve Şaman 12 hayvanlı döngü bir arada.",
        ),
        "aylik": (
            "Aylık Okuma | Ayın İklimi ve 3 On Günlük Pencere",
            "Her ayın sonunda önümüzdeki ayın element geçişi, ilişki, kariyer ve aile sınırları okuması.",
        ),
        "yillik": (
            "2027 Yıllık Büyük Okuma | Kariyer, İlişki ve 4 Çeyrek",
            "2027 yılının ortak element döngüsü ve çeyrek çeyrek kırılma eşikleri.",
        ),
    },
    "en": {
        "haftalik": (
            "Weekly Reading | One Question, 3 Traditions (Astrology · Saju · Shaman)",
            "New weekly timing reading every Sunday combining Western Astrology, Korean Saju, and the 12-Animal Cycle.",
        ),
        "aylik": (
            "Monthly Reading | Monthly Climate & Three 10-Day Windows",
            "End-of-month deep dive covering the upcoming month's elemental shift across love, career, and boundaries.",
        ),
        "yillik": (
            "2027 Annual Reading | Career, Love & Quarter-by-Quarter Roadmap",
            "Full 2027 timing reading across career direction, relationships, and Q1-Q4 thresholds.",
        ),
    },
    "ko": {
        "haftalik": (
            "주간 풀이 | 질문 하나, 3가지 전통 (사주·점성술·샤먼)",
            "매주 일요일 공개되는 사주 오행·서양 점성술·샤먼 12간지 주간 타이밍 풀이입니다.",
        ),
        "aylik": (
            "월간 풀이 | 한 달의 흐름과 10일 주기 3구간",
            "매월 말 다음 달의 오행 흐름과 연애·커리어·관계 경계를 짚어주는 월간 풀이입니다.",
        ),
        "yillik": (
            "2027년 신년운세 총정리 | 커리어·연애·분기별 흐름",
            "2027년 한 해의 공통 오행 흐름과 분기별(Q1~Q4) 커리어·관계 전환점을 다룹니다.",
        ),
    },
}



def token_env_adi(dil: str = "tr") -> str:
    d = str(dil or "tr").strip().lower()
    if d not in DILLER_YT:
        raise ValueError(f"desteklenmeyen kanal dili: {d}")
    return f"YOUTUBE_TOKEN_{d.upper()}"


class YouTube:
    def __init__(self, client_json: str | None = None, token_json: str | None = None, dil: str = "tr"):
        self.dil = str(dil or "tr").strip().lower()
        env_ad = token_env_adi(self.dil)
        c = json.loads(client_json or os.environ.get("YOUTUBE_CLIENT_SECRET_JSON") or "{}")
        self.c = c.get("installed") or c.get("web") or c
        self.rt = (json.loads(token_json or os.environ.get(env_ad) or "{}") or {}).get("refresh_token")
        self._at = None
        if not (self.c.get("client_id") and self.rt):
            raise RuntimeError(f"YouTube kimliği eksik (YOUTUBE_CLIENT_SECRET_JSON / {env_ad})")

    def _token(self) -> str:
        if self._at:
            return self._at
        r = http("POST", self.c.get("token_uri", "https://oauth2.googleapis.com/token"), data={
            "client_id": self.c["client_id"], "client_secret": self.c.get("client_secret", ""),
            "refresh_token": self.rt, "grant_type": "refresh_token"})
        self._at = r["access_token"]
        gizli_ekle(self._at)
        kapsam = r.get("scope") or ""
        if kapsam and "youtube.force-ssl" not in kapsam and "auth/youtube " not in kapsam + " ":
            log("Uyarı: jetonda youtube.force-ssl kapsamı yok; oynatma listesi ve zamanlama başarısız olabilir")
        return self._at

    def _h(self) -> dict:
        return {"Authorization": f"Bearer {self._token()}"}

    def yukle_private(self, mp4: Path, baslik: str, aciklama: str, etiketler: list[str], dil: str = "tr") -> str:
        d = str(dil or "tr").strip().lower()
        meta = {
            "snippet": {"title": baslik[:100], "description": aciklama[:4900], "tags": etiketler[:15],
                        "categoryId": "22", "defaultLanguage": d, "defaultAudioLanguage": d},
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False},
        }
        blob = mp4.read_bytes()
        _, hdr = http("POST", "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                      json_body=meta, headers={**self._h(), "X-Upload-Content-Type": "video/mp4",
                                               "X-Upload-Content-Length": str(len(blob))}, timeout=60, basliklar_don=True)
        loc = {k.lower(): v for k, v in hdr.items()}.get("location")
        if not loc:
            raise RuntimeError("YouTube yükleme oturumu açılamadı")
        up = http("PUT", loc, data=blob, headers={**self._h(), "Content-Type": "video/mp4"}, timeout=1800)
        vid = up["id"]
        log(f"YouTube: private yüklendi ({len(blob) // 1_000_000} MB)")
        return vid

    def playlist_ekle(self, video_id: str, playlist_id: str) -> None:
        if not (_PL.match(playlist_id) and video_id_gecerli(video_id)):
            raise ValueError("kimlik biçimi geçersiz")
        http("POST", f"{API}/playlistItems", params={"part": "snippet"}, headers=self._h(), json_body={
            "snippet": {"playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}})

    def playlistten_cikar(self, video_id: str, playlist_id: str) -> int:
        r = http("GET", f"{API}/playlistItems", params={"part": "id", "playlistId": playlist_id, "videoId": video_id,
                                                        "maxResults": 50}, headers=self._h())
        n = 0
        for it in r.get("items") or []:
            http("DELETE", f"{API}/playlistItems", params={"id": it["id"]}, headers=self._h())
            n += 1
        return n

    def _status_guncelle(self, video_id: str, status: dict) -> None:
        if not video_id_gecerli(video_id):
            raise ValueError("video kimliği geçersiz")
        http("PUT", f"{API}/videos", params={"part": "status"}, headers=self._h(),
             json_body={"id": video_id, "status": {"selfDeclaredMadeForKids": False, **status}})

    def zamanla(self, video_id: str, publish_at_utc: str | None) -> str:
        """publishAt gelecekteyse private + publishAt (YouTube o saatte açar); değilse hemen public."""
        if publish_at_utc:
            self._status_guncelle(video_id, {"privacyStatus": "private", "publishAt": publish_at_utc})
            return "zamanlandi"
        self._status_guncelle(video_id, {"privacyStatus": "public"})
        return "yayinda"

    def gizli_tut(self, video_id: str) -> None:
        self._status_guncelle(video_id, {"privacyStatus": "private"})

    def kucuk_resim(self, video_id: str, jpg: Path) -> bool:
        try:
            http("POST", "https://www.googleapis.com/upload/youtube/v3/thumbnails/set", params={"videoId": video_id},
                 data=jpg.read_bytes(), headers={**self._h(), "Content-Type": "image/jpeg"}, timeout=120)
            log("YouTube: kapak görseli yüklendi")
            return True
        except Exception as e:  # noqa: BLE001 — fail-soft: yetki/hesap hatası yüklemeyi kırmaz
            log(f"Uyarı: kapak görseli yüklenemedi ({type(e).__name__}: {str(e)[:120]})")
            return False

    def kanal_ozeti(self) -> dict:
        r = http("GET", f"{API}/channels", params={"part": "snippet,statistics", "mine": "true"}, headers=self._h())
        items = r.get("items") or []
        if not items:
            raise RuntimeError(f"YouTube kanali bulunamadi ({self.dil})")
        it = items[0]
        sn = it.get("snippet") or {}
        st = it.get("statistics") or {}
        return {
            "dil": self.dil,
            "channel_id": it.get("id", ""),
            "title": sn.get("title", ""),
            "custom_url": sn.get("customUrl", ""),
            "subscribers": st.get("subscriberCount", "0"),
            "videos": st.get("videoCount", "0"),
        }

    def playlist_listele(self) -> list[dict]:
        r = http("GET", f"{API}/playlists", params={"part": "snippet,status", "mine": "true", "maxResults": 50}, headers=self._h())
        out = []
        for it in r.get("items") or []:
            sn = it.get("snippet") or {}
            st = it.get("status") or {}
            out.append({
                "id": it.get("id", ""),
                "title": sn.get("title", ""),
                "privacy": st.get("privacyStatus", ""),
            })
        return out

    def playlist_bul_veya_olustur(self, baslik: str, aciklama: str = "", privacy: str = "public") -> str:
        hedef = baslik.strip()
        for pl in self.playlist_listele():
            if pl["title"].strip().lower() == hedef.lower() and _PL.match(pl["id"]):
                return pl["id"]
        r = http("POST", f"{API}/playlists", params={"part": "snippet,status"}, headers=self._h(), json_body={
            "snippet": {"title": hedef[:150], "description": aciklama[:4900], "defaultLanguage": self.dil},
            "status": {"privacyStatus": privacy},
        })
        pid = r["id"]
        log(f"YouTube [{self.dil}]: oynatma listesi olusturuldu -> {hedef} ({pid})")
        return pid

    def kanal_duzenle(self, kategori: str = "haftalik") -> str | None:
        kat = str(kategori or "haftalik").strip().lower()
        sablon = KANAL_LISTELERI.get(self.dil) or {}
        hedef_id = None
        for anahtar, (baslik, aciklama) in sablon.items():
            pid = self.playlist_bul_veya_olustur(baslik, aciklama, privacy="public")
            if anahtar == kat:
                hedef_id = pid
        return hedef_id
