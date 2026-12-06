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


class YouTube:
    def __init__(self, client_json: str | None = None, token_json: str | None = None):
        c = json.loads(client_json or os.environ.get("YOUTUBE_CLIENT_SECRET_JSON") or "{}")
        self.c = c.get("installed") or c.get("web") or c
        self.rt = (json.loads(token_json or os.environ.get("YOUTUBE_TOKEN_TR") or "{}") or {}).get("refresh_token")
        self._at = None
        if not (self.c.get("client_id") and self.rt):
            raise RuntimeError("YouTube kimliği eksik (YOUTUBE_CLIENT_SECRET_JSON / YOUTUBE_TOKEN_TR)")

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
                        "categoryId": "27", "defaultLanguage": d, "defaultAudioLanguage": d},
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True},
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
