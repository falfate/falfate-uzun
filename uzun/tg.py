"""Telegram bildirimi (yalnızca gönderme). Kimlikler ortamdan: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID.

Düğme verisi (≤ 64 bayt): l<eylem>:<youtubeVideoId>:<işEmriId>  — eylem: onay | red | yeni.
Düğmeye basışı bu depo işlemez; onaylayıcı tarafı (ayrı, özel sistem) işler.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .ortak import gizli_ekle, http, multipart_govde


def klavye(video_id: str, is_id: str) -> dict:
    def d(e: str) -> str:
        v = f"l{e}:{video_id}:{is_id}"
        if len(v.encode()) > 64:
            raise ValueError("düğme verisi 64 baytı aşıyor")
        return v
    return {"inline_keyboard": [[{"text": "✅ Onayla (19:30)", "callback_data": d("onay")},
                                 {"text": "❌ Reddet", "callback_data": d("red")}],
                                [{"text": "🔁 Yenisini üret", "callback_data": d("yeni")}]]}


class Telegram:
    def __init__(self, token: str | None = None, chat_id: str | None = None):
        self.token = token or os.environ.get("TELEGRAM_BOT_TOKEN") or ""
        self.chat_id = chat_id or os.environ.get("TELEGRAM_CHAT_ID") or ""
        if not (self.token and self.chat_id):
            raise RuntimeError("Telegram kimliği eksik")
        gizli_ekle(self.token)
        gizli_ekle(self.chat_id)

    def _url(self, m: str) -> str:
        return f"https://api.telegram.org/bot{self.token}/{m}"

    def mesaj(self, text: str, reply_markup: dict | None = None) -> dict:
        body = {"chat_id": self.chat_id, "text": text[:4000], "disable_web_page_preview": True}
        if reply_markup:
            body["reply_markup"] = reply_markup
        return http("POST", self._url("sendMessage"), json_body=body)

    def video(self, mp4: Path, caption: str, reply_markup: dict | None = None) -> dict:
        alan = {"chat_id": self.chat_id, "caption": caption[:1000], "supports_streaming": "true"}
        if reply_markup:
            alan["reply_markup"] = json.dumps(reply_markup)
        govde, ctype = multipart_govde(alan, {"video": (mp4.name, mp4.read_bytes(), "video/mp4")})
        return http("POST", self._url("sendVideo"), data=govde, headers={"Content-Type": ctype}, timeout=600)
