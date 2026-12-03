# falfate-uzun

Açık kaynak, **kaynak gösterimli bilgilendirici video** üretim aracı.
Bir iş emri (JSON) alır; anlatımı yerel Türkçe TTS ile seslendirir, kısa sahne kliplerinden 16:9 bir video kurar,
altyazı, bölüm başlıkları ve kaynak notu ekler, sesi yayın seviyesine (−14 LUFS) getirir.

*An open-source renderer for informational, source-cited explainer videos (Turkish, 16:9, ~2–3 min).*

## Ne yapar

- **Bilgilendirme odaklı:** Videolar Saju ve Kore şamanizmi geleneklerinin gündelik sorulara nasıl baktığını anlatır.
  İçerik, Falfate uygulamasının **kaynakçalı kaynak kütüphanesinden** derlenir. Her videonun açıklamasında
  `Kaynak: Falfate kaynak kütüphanesi (kaynakçalı)` satırı ve isteğe bağlı ek okuma bağlantıları bulunur;
  videonun sonunda «Kaynaklar açıklamada» notu çıkar.
  Kehanet, kesinlik, sağlık, korku veya para iddiası içeren iş emirleri bu aracın amacı dışındadır.
- **Satış yapmaz:** Araç ve videolar bir ürün satmaz; açıklamada satış çağrısı yoktur. Anlatımda ilgili bir
  uygulamanın varlığından en fazla geçerken söz edilebilir.
- **16:9 uzun biçim:** 1920×1080, 30 fps, 2:20–2:55. Dikey kaynak klipler ortada tam yükseklik panel, arkada aynı
  klibin bulanık kopyası olarak yerleşir.
- **YouTube bölümleri:** Bölüm başları açıklamaya otomatik yazılır (ilk 0:00, her biri ≥ 10 sn).

## Hızlı deneme (secret gerekmez)

```bash
python -m pip install -r requirements.txt                 # + isteğe bağlı: -r requirements-ses.txt (yerel TTS)
python -m uzun kuru                                       # ÖRNEK iş emri → cikti/kuru/video.mp4 (640×360)
python -m uzun kuru --tam                                 # 1920×1080
UZUN_TTS=edge python -m uzun kuru                         # yazgı-tts yoksa edge-tts
UZUN_TTS=sessiz python -m uzun kuru                       # ağ/TTS olmadan yer tutucu sesle
python -m unittest discover -s tests -q
```

Gerekenler: Python 3.11+, FFmpeg (libass ile). `araclar/ffmpeg_kur.sh` statik FFmpeg indirir.

## İş emri biçimi (özet)

`ornek/ornek_spec.json` tam bir örnektir (ÖRNEK veri).

| Alan | Açıklama |
|---|---|
| `surum` | `1` |
| `id` | `[0-9A-Za-z_-]{1,40}` |
| `dil` | `tr` |
| `baslik`, `aciklama`, `etiketler`, `not` | YouTube başlığı/açıklaması (URL yok), ≤ 15 etiket |
| `kaynak_notu` | Açıklamadaki kaynak satırı, ör. `Kaynak: Falfate kaynak kütüphanesi (kaynakçalı)` (URL yok) |
| `kaynaklar` | Ek okuma: `[{ad, url}]` — yalnızca `https://` |
| `playlistler` | YouTube oynatma listesi kimlikleri (≤ 4) |
| `bolumler` | 3–10 bölüm: `{ad, rol: kanca|govde|kapanis, grup | klipler, cumleler: [{ses, ekran?}]}` |

Klip grupları ve kimlikleri: `klip/manifest.json`. İlk bölüm `kanca` olmalıdır (büyük ekran sorusu).

Doğrulama (`uzun/spec.py`) metinlerde URL, kontrol karakteri ve altyazı biçim karakterlerini (`{ } \`) reddeder;
hata mesajları içerik metnini içermez.

## GitHub Actions

| İş akışı | Tetik | Secret |
|---|---|---|
| `kuru-test.yml` | elle | yok — testler + ÖRNEK kuru render |
| `uzun-uret.yml` | `workflow_dispatch` (şifreli iş emri) | `uzun-yayin` ortamı |
| `uzun-yayin.yml` | `workflow_dispatch` (video kimliği) | `uzun-yayin` ortamı |

Güvenlik ilkeleri:

- Yalnızca `workflow_dispatch`; `pull_request(_target)`, `push`, `schedule` yok. Forklardan gelen PR'lar secret görmez.
- İş emri **Fernet** ile şifreli gelir (`UZUN_SPEC_KEY`); düz metin günlüğe yazılmaz.
- Her secret yalnızca ihtiyaç duyan adıma verilir; artifact yüklenmez.
- Video YouTube'a önce **private** yüklenir; yayın yalnızca insan onayından sonra `publishAt` ile açılır.
- Üçüncü taraf Action'lar commit SHA'sına sabitlidir.

## Lisans

- Kod: MIT (`LICENSE`).
- Klipler, logo ve müzik bu deponun içeriğidir ve MIT kapsamında **değildir**; ayrıntılar `NOTICE.md`.
- Yazı tipleri: SIL Open Font License 1.1.
