# 16:9 zemin klipleri

Bu klasör başlangıçta boştur. Klipler gelene kadar render, dikey kısa klipler + bulanık zemin yedeğini kullanır.

## Nasıl teslim edilir

1. Google Flow’da **7–8 adet yatay 1920×1080, yaklaşık 8 saniyelik** MP4 üretin (H.264).
2. Dosyaları bu klasöre koyun (`klipler/uzun_bg/`) ve `main`’e işleyin.
   Alternatif: bir zip’i istediğiniz dizine açıp `UZUN_BG_DIR` (veya `uzun.ayar.json` → `uzun_bg.klasor`) ile o yolu verin.

## Dosya adı

Önek + numara. Önek, bölüm konusuna göre seçilir:

- `saju_01.mp4`, `saju_02.mp4` — Saju bölümleri
- `saman_01.mp4`, `saman_02.mp4` — Türk şamanizmi bölümleri
- `ortak_01.mp4`, `ortak_02.mp4` — giriş, kapanış, ortak anlatım; bir önekte tek klip varken peş peşe tekrarı bozar

Örnek bir set: 2 Saju + 2 Şaman + 3–4 ortak = 7–8 klip. Öneksiz dosyalar `ortak` sayılır (`saju_`, `saman_`, `ortak_` veya `saju-` / `saman-` / `ortak-` kabul edilir).

Anlatı kliplerin toplamından uzunsa döngüye alınır; aynı klip peş peşe gelmez; geçiş 0,6 sn çapraz soluklanmadır; kare 16:9’a sığacak şekilde cover-crop edilir.

Şu an havuzda `saman_*` klip yoktur; Türk şamanizmi bölümleri `ortak_*` kliplere düşer.
`klipler/hikaye_mektup/` ayrı bir sahne setidir ve bu dönüş tarafından okunmaz.
