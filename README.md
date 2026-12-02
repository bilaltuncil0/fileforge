# FileForge

[![CI](https://github.com/bilaltuncil0/fileforge/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/bilaltuncil0/fileforge/actions/workflows/ci.yml)

Yerel, güvenli, eklenti tabanlı evrensel dosya dönüştürücü (**v0.3.0**).

FileForge, kırılgan dosya ayrıştırıcılarını sıfırdan yazmak yerine kanıtlanmış sistem araçlarını (**Pillow**, **Poppler**, **LibreOffice**, **FFmpeg**, **Pandoc**) tip güvenli bir çekirdek ve izole bir çalıştırma katmanı arkasında orkestre eder.

## Öne Çıkan Özellikler

- **BFS Zincirleme ve Çok Sayfalı Fan-Out:** Doğrudan rota yoksa en kısa adımlı grafik yolu otomatik bulunur (örn. `docx -> pdf -> png`, `pdf -> png -> jpg`, `md -> html -> pdf`). Ara adımdan çıkan çok sayfalı sonuçlar sonraki adımdan tek tek geçirilerek tüm sayfalar (veya ZIP) üretilir; `--first-page-only` ile yalnızca ilk sayfa alınabilir. Eşit uzunlukta en yüksek fidelity'li rota seçilir; döngüler engellenir. Zincirin fidelity'si **en zayıf halkaya** eşittir.
- **Çok Sayfalı PDF → PNG:** Tüm sayfalar `page-001.png`, `page-002.png` … olarak üretilir. Tek sayfalı PDF'lerde tek dosya döner (geriye uyumlu). Çıktı dizini, otomatik ZIP (`-o çıktı.zip`) veya `--first-page-only` desteklenir.
- **Yeni Motorlar:** **FFmpeg** (video/ses dönüşümü, videodan ses/GIF çıkarma) ve **Pandoc** (`md`, `html`, `rst`, `epub`, `docx`, `odt` arası; TeX Live gerektiren doğrudan PDF yok — `md -> pdf` BFS ile `md -> html -> pdf` olur).
- **Yerel Web Arayüzü:** `fileforge web` ile `127.0.0.1:8765` üzerinde sürükle-bırak arayüz. Saf FastAPI + gömülü HTML/CSS/Vanilla JS; Node.js veya derleme adımı yok.
- **İçerik Tabanlı Format Algılama:** Magic bytes (`filetype`), ZIP tabanlı OOXML/ODF/EPUB konteyner incelemesi ve UTF-8 metin koklaması.
- **Güvenli Çalıştırma ve İzolasyon:** Tüm dış komutlar `shell=False` + zaman aşımı ile çalışır; her dönüşüm işi (ara dosyalar dahil) `JobSandbox` içinde yürür ve hata olsa bile temizlenir.
- **LibreOffice Profil İzolasyonu:** `soffice --headless` çağrılarında her iş için benzersiz `-env:UserInstallation` dizini kullanılır.
- **Dayanıklı Eklenti Kaydı:** Kurulu olmayan bir motor uygulamayı çökertmez; `fileforge doctor` eksik motorları ve kurulum komutlarını listeler.

## Mimari

Proje **Hexagonal / Clean Architecture** yaklaşımını izler:

```text
src/fileforge/
├── core/         # Modeller, algılama, kayıt, BFS router, ConversionService, hatalar
├── runtime/      # JobSandbox ve güvenli subprocess runner (shell=False)
├── adapters/     # Pillow, Poppler, LibreOffice, FFmpeg, Pandoc eklentileri
└── interfaces/   # Typer CLI (doctor, formats, convert, web) + FastAPI Web UI
```

## Gereksinimler ve Kurulum

- **Python:** 3.12 veya üzeri
- **İsteğe bağlı sistem motorları (Linux / Debian-Ubuntu):**
  - `poppler-utils` (`pdftoppm`, `pdftotext`): PDF → PNG/TXT
  - `libreoffice` (`soffice`): Ofis/HTML → PDF
  - `ffmpeg`: video/ses dönüşümleri
  - `pandoc`: hafif belge formatları arası dönüşüm (`--sandbox` ile)

> **Not:** Pillow tabanlı raster dönüşümleri (`png`, `jpg`, `webp`, `bmp`, `tiff`, `pdf`) ek sistem motoru gerektirmez. Magic bytes algılama saf Python `filetype` ile yapılır (`libmagic1` gerekmez).

```bash
sudo apt-get update
sudo apt-get install -y poppler-utils libreoffice ffmpeg pandoc

python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Sistemde `uv` varsa `uv venv` ve `uv pip install -e ".[dev]"` de kullanılabilir.

## CLI Kullanımı

### `doctor` — Motor durumu

```bash
fileforge doctor
```

Kurulu/eksik motorları ve eksikler için `sudo apt install ...` ipuçlarını gösterir.

### `formats` — Doğrudan ve zincirleme rotalar

```bash
fileforge formats
```

Doğrudan dönüşüm çiftlerini (`KAYNAK`, `HEDEF`, `FIDELITY`, `MOTOR`, `DURUM`) ve BFS ile bulunan çok adımlı rotaları (`ZINCIR`, örn. `docx -> pdf -> png`) listeler.

### `convert` — Dosya veya klasör

```bash
# Doğrudan
fileforge convert gorsel.png --to jpg

# Zincirleme: docx -> pdf -> png
fileforge convert rapor.docx --to png -o cikti/rapor.png

# Çok sayfalı PDF: tüm sayfalar ayrı PNG
fileforge convert sunum.pdf --to png -o sayfalar/

# Çok sayfalı PDF: tek ZIP arşivi
fileforge convert sunum.pdf --to png -o sunum.zip
fileforge convert sunum.pdf --to png --zip

# Yalnızca ilk sayfa
fileforge convert sunum.pdf --to png --first-page-only -o ilk.png

# Klasördeki tüm dosyalar
fileforge convert belgeler/ --to pdf -o cikti/
```

### `web` — Yerel arayüz

```bash
fileforge web                 # http://127.0.0.1:8765
fileforge web --port 9000
```

Arayüz dosyayı sürükle-bırak ile alır, gerçek formatı inceler, ulaşılabilir hedefleri
rota zinciri ve fidelity etiketiyle gösterir; çok sayfalı çıktıları otomatik ZIP olarak indirir.

#### Web API

| Uç | Açıklama |
| --- | --- |
| `GET /` | Tek sayfa Türkçe arayüz |
| `GET /api/doctor` | Motor durumları |
| `POST /api/inspect` (`file`) | Gerçek format, hedefler, BFS zinciri ve fidelity |
| `POST /api/convert` (`file`, `to`, `first_page_only`) | Dönüştürür; tek dosya veya ZIP döndürür |

Güvenlik: varsayılan host `127.0.0.1`, CORS kapalı, dosya adı temizleme (`Path(name).name`),
yükleme sınırı `FILEFORGE_MAX_UPLOAD_MB` (varsayılan **100 MB**), geçici dizinler
`BackgroundTasks` ile silinir.

## Fidelity Etiketleri ve Zincir Kuralı

- `lossless`: Bu adım ek kayıp eklemez.
- `high`: Yapısal/görsel bütünlük büyük ölçüde korunur.
- `lossy`: Hedef format veya işlem yeniden kayıplı sıkıştırma/biçim düşürme uygular.
- `best-effort`: Mizanpaj/sayfa yapısı tahmini aktarılır.

Zincirleme rotada toplam etiket, zincirdeki **en zayıf halkadır**
(`lossless > high > lossy > best-effort`). Örn. `docx -> pdf -> png` = `high`;
`pdf -> png -> jpg` = `lossy`.

## Bilinen Sınırlamalar (v0.3.0)

- Çok kareli TIFF veya animasyonlu raster görüntülerde Pillow adaptörü ilk kareyi dönüştürür.
- Görüntü → PDF tek sayfalıktır; OCR ile metin katmanı eklenmez.
- Pandoc adaptörü TeX Live gerektiren doğrudan PDF hedefi sunmaz (BFS + LibreOffice kullanılır).
- FFmpeg dönüşümleri yeniden kodlama yapar (akış kopyalama yok); büyük videolarda süre uzayabilir.
- Klasör dönüşümünde aynı kök adlı dosyalar (örn. `rapor.docx` ve `rapor.odt`) kaynak uzantısıyla (`rapor_docx.pdf`, `rapor_odt.pdf`) ayrılır; kaynak dosya üzerine yazma engellenir.

## Geliştirme ve Testler

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -v -rs
```

Kurulu olmayan dış motorlara (`poppler`, `libreoffice`, `ffmpeg`, `pandoc`) bağlı testler
ilgili araç `PATH` üzerinde yoksa otomatik olarak atlanır (`skip`). CI ortamında
poppler, FFmpeg ve Pandoc kurulur.

## Lisans

[MIT](LICENSE)
