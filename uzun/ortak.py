"""Ortak yardımcılar: günlük (içerik metni YAZDIRMAZ), HTTP, ffmpeg/ffprobe.

Kural: Bu depo herkese açıktır ve Actions günlükleri herkese açıktır. Günlüğe yalnızca sayı, süre,
durum ve kimlik özeti yazılır; video metni, başlık, açıklama veya API yanıt gövdesi yazılmaz.
"""
from __future__ import annotations

import json
import os
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
KLIP = KOK / "klip"
VARLIK = KOK / "assets"
UA = "falfate-uzun/0.1 (+https://github.com/falfate/falfate-uzun)"

_GIZLI_ENV = ("UZUN_SPEC_KEY", "YOUTUBE_CLIENT_SECRET_JSON", "YOUTUBE_TOKEN_TR", "TELEGRAM_BOT_TOKEN",
              "TELEGRAM_CHAT_ID")
_EK_GIZLI: list[str] = []


def gizli_ekle(deger: str | None) -> None:
    """Çalışma sırasında türetilen gizli değer (ör. erişim jetonu) — günlükte maskelenir."""
    if deger and len(deger) >= 6:
        _EK_GIZLI.append(deger)
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::add-mask::{deger}", flush=True)


def gizle(text: str) -> str:
    """Hata metinlerinden bilinen gizli değerleri siler."""
    s = str(text)
    for ad in _GIZLI_ENV:
        v = os.environ.get(ad) or ""
        if len(v) >= 6:
            s = s.replace(v, "***")
    for v in _EK_GIZLI:
        s = s.replace(v, "***")
    return s


def log(mesaj: str) -> None:
    print(time.strftime("%H:%M:%S") + " " + gizle(mesaj), file=sys.stderr, flush=True)


class HttpHata(Exception):
    def __init__(self, status: int, body: str):
        # Gövde günlüğe gitmesin diye mesajda yalnızca durum kodu ve kısa hata nedeni var.
        neden = ""
        try:
            j = json.loads(body)
            e = j.get("error")
            neden = (e.get("status") or e.get("message", "")[:80]) if isinstance(e, dict) else str(e)[:80]
        except Exception:  # noqa: BLE001
            pass
        super().__init__(f"HTTP {status} {neden}".strip())
        self.status = status
        self.body = body


def http(method: str, url: str, *, params: dict | None = None, data: bytes | dict | None = None,
         headers: dict | None = None, timeout: int = 60, json_body=None, basliklar_don: bool = False):
    """Küçük HTTP istemcisi. JSON dönerse sözlük, değilse metin döndürür."""
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    hdrs = {"User-Agent": UA}
    hdrs.update(headers or {})
    body = None
    if json_body is not None:
        body = json.dumps(json_body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json; charset=UTF-8")
    elif isinstance(data, dict):
        body = urllib.parse.urlencode(data).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif data is not None:
        body = data
    req = urllib.request.Request(url, data=body, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
            raw = r.read()
            ctype = r.headers.get("Content-Type", "")
            resp_headers = dict(r.headers)
    except urllib.error.HTTPError as e:
        raise HttpHata(e.code, e.read().decode("utf-8", "replace")) from None
    text = raw.decode("utf-8", "replace")
    if basliklar_don:
        return text, resp_headers
    if "json" in ctype or (text[:1] in "{[" and text):
        try:
            return json.loads(text)
        except ValueError:
            pass
    return text


def calistir(cmd: list[str], *, cwd: Path | None = None, timeout: int = 1800) -> None:
    """Alt süreç (shell YOK, argüman listesi). Hata olursa yalnızca son satırları gösterir."""
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        kuyruk = "\n".join((r.stderr or "").strip().splitlines()[-6:])
        raise RuntimeError(f"{Path(cmd[0]).name} başarısız (kod {r.returncode}): {kuyruk}")


def sure(p: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True, check=True, timeout=60).stdout
    return float(out.strip())


def oku_json(p: Path, varsayilan=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return varsayilan


def yaz_json(p: Path, veri) -> None:
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")


def ayar() -> dict:
    return oku_json(KOK / "uzun.ayar.json", {}) or {}


def multipart_govde(fields: dict, files: dict) -> tuple[bytes, str]:
    """multipart/form-data gövdesi. files: ad -> (dosya_adı, bayt, mime)."""
    import uuid
    sep = uuid.uuid4().hex
    parts: list[bytes] = []
    for k, v in fields.items():
        parts.append(f"--{sep}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8"))
    for k, (fname, blob, mime) in files.items():
        parts.append(f"--{sep}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{fname}\"\r\n"
                     f"Content-Type: {mime}\r\n\r\n".encode("utf-8") + blob + b"\r\n")
    parts.append(f"--{sep}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={sep}"
