# FileForge

[![CI](https://github.com/bilaltuncil0/fileforge/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/bilaltuncil0/fileforge/actions/workflows/ci.yml)

Yerel, güvenli, eklenti tabanlı evrensel dosya dönüştürücü (**v0.4.0**).

FileForge, kırılgan dosya ayrıştırıcılarını sıfırdan yazmak yerine kanıtlanmış sistem araçlarını (**Pillow**, **Poppler**, **LibreOffice**, **FFmpeg**, **Pandoc**, **Tesseract**) tip güvenli bir çekirdek ve izole bir çalıştırma katmanı arkasında orkestre eder.

## Öne Çıkan Özellikler

- **Tesseract OCR (v0.4.0):** Görseller (`png`, `jpg`, `webp`, `tiff`, `bmp`) ve taranmış PDF'ler `txt` / `md` olarak okunur. PDF sayfaları Poppler ile 300 DPI PNG'ye çevrilip sırayla OCR'lanır ve tek çıktıda birleştirilir. Diller `TESSERACT_LANG` ile seçilir (varsayılan `eng+tur`); kurulu olmayan dil kırılmaya yol açmadan güvenli varsayılana düşer.
- **Web UI Çoklu Dosya & ZIP Teslimi (v0.4.0):** Sürükle-bırak ile birden çok dosya yüklenir, her dosya izole iş dizininde dönüştürülür. Toplam çıktı birden çok dosyaysa (çoklu yükleme veya çok sayfalı çıktı) atomik yazılan tek bir `.zip` indirilir; tek çıktıysa dosya doğrudan iner.
- **BFS Zincirleme ve Çok Sayfalı Fan-Out:** Doğrudan rota yoksa en kısa adımlı grafik yolu otomatik bulunur (örn. `docx -> pdf -> png`, `pdf -> png -> jpg`, `md -> html -> pdf`). Ara adımdan çıkan çok sayfalı sonuçlar sonraki adımdan tek tek geçirilerek tüm sayfalar (veya ZIP) üretilir; `--first-page-only` ile yalnızca ilk sayfa alınabilir. Eşit uzunlukta en yüksek fidelity'li rota seçilir; döngüler engellenir. Zincirin fidelity'si **en zayıf halkaya** eşittir.
- **Çok Sayfalı PDF → PNG:** Tüm sayfalar `page-001.png`, `page-002.png` … olarak üretilir. Tek sayfalı PDF'lerde tek dosya döner (geriye uyumlu). Çıktı dizini, otomatik ZIP (`-o çıktı.zip`) veya `--first-page-only` desteklenir.
- **Yeni Motorlar:** **FFmpeg** (video/ses dönüşümü, videodan ses/GIF çıkarma) ve **Pandoc** (`md`, `html`, `rst`, `epub`, `docx`, `odt` arası; TeX Live gerektiren doğrudan PDF yok — `md -> pdf` BFS ile `md -> html -> pdf` olur).
- **Motor Seçimi:** `--engine` (CLI) ve `engines` (Web API) rotayı bilinçli olarak tek motora sabitler; böylece metin katmanı olmayan PDF'lerde Poppler yerine OCR hattı kullanılır.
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
├── adapters/     # Pillow, Poppler, LibreOffice, FFmpeg, Pandoc, Tesseract eklentileri
└── interfaces/   # Typer CLI (doctor, formats, convert, web) + FastAPI Web UI
```

## Gereksinimler ve Kurulum

- **Python:** 3.12 veya üzeri
- **İsteğe bağlı sistem motorları (Linux / Debian-Ubuntu):**
  - `poppler-utils` (`pdftoppm`, `pdftotext`): PDF → PNG/TXT
  - `libreoffice` (`soffice`): Ofis/HTML → PDF
  - `ffmpeg`: video/ses dönüşümleri
  - `pandoc`: hafif belge formatları arası dönüşüm (`--sandbox` ile)
  - `tesseract-ocr` (+ `tesseract-ocr-eng`, `tesseract-ocr-tur`): görsel/taranmış PDF → TXT/MD OCR

> **Not:** Pillow tabanlı raster dönüşümleri (`png`, `jpg`, `webp`, `bmp`, `tiff`, `pdf`) ek sistem motoru gerektirmez. Magic bytes algılama saf Python `filetype` ile yapılır (`libmagic1` gerekmez).

```bash
sudo apt-get update
sudo apt-get install -y poppler-utils libreoffice ffmpeg pandoc tesseract-ocr tesseract-ocr-eng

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

# Görselden/taranmış PDF'ten OCR ile metin
fileforge convert taranmis.png --to txt -o metin.txt
fileforge convert taranmis.jpg --to md -o metin.md
fileforge convert taranmis.pdf --to txt -o metin.txt --engine tesseract

# Klasördeki tüm dosyalar
fileforge convert belgeler/ --to pdf -o cikti/
```

`--engine`/`-e` rotayı yalnızca seçilen motorla arar (tekrar edilebilir). PDF'te metin
katmanı varsa `pdf -> txt` rotasını Poppler kazanır; taranmış PDF için `--engine
tesseract` OCR hattını zorlar. Poppler boş metin çıktısında hata mesajı zaten OCR'a
yönlendirir.

### `web` — Yerel arayüz

```bash
fileforge web                 # http://127.0.0.1:8765
fileforge web --port 9000
```

Arayüz dosyayı sürükle-bırak ile alır, gerçek formatı inceler, ulaşılabilir hedefleri
rota zinciri ve fidelity etiketiyle gösterir; çok sayfalı çıktıları otomatik ZIP olarak indirir.

Arayüz ayrıca **çoklu dosyayı** destekler: dosya listesi algılanan formatlarla birlikte
gösterilir ve tek tek kaldırılabilir, hedef listesi tüm dosyalar için **ortak**
hedefleri içerir, toplam çıktı birden çok dosyaysa tek ZIP indirilir.

#### Web API

| Uç | Açıklama |
| --- | --- |
| `GET /` | Tek sayfa Türkçe arayüz |
| `GET /api/doctor` | Motor durumları |
| `POST /api/inspect` (`file`) | Gerçek format, hedefler, BFS zinciri ve fidelity |
| `POST /api/convert` (`file` **veya** `files`, `to`, `first_page_only`, `engines`) | Dönüştürür; tek dosya veya ZIP döndürür |

`/api/convert` çoklu yüklemede `files` alanını (aynı adla tekrar tekrar), tekli
yüklemede geriye dönük uyumlu `file` alanını kabul eder. `engines` virgülle ayrılmış
motor filtresidir (örn. `engines=tesseract`).

```bash
curl -s -X POST http://127.0.0.1:8765/api/convert \
  -F "files=@bir.png" -F "files=@iki.png" -F "to=jpg" -o toplu.zip
```

Güvenlik: varsayılan host `127.0.0.1`, CORS kapalı, dosya adı temizleme (`Path(name).name`),
yükleme sınırı `FILEFORGE_MAX_UPLOAD_MB` (varsayılan **100 MB**), geçici dizinler
`BackgroundTasks` ile silinir.
Dosya sayısı sınırı `FILEFORGE_MAX_UPLOAD_FILES` (varsayılan **25**) ile sınırlıdır;
her dosya kendi izole alt dizininde saklanır (aynı adlı dosyalar çakışmaz). ZIP
aynı dizinde geçici dosyaya yazılıp `os.replace` ile atomik olarak yerleştirilir ve
arşiv üyeleri yalnızca temizlenmiş adlarla eklenir (Zip Slip koruması).

## Fidelity Etiketleri ve Zincir Kuralı

- `lossless`: Bu adım ek kayıp eklemez.
- `high`: Yapısal/görsel bütünlük büyük ölçüde korunur.
- `lossy`: Hedef format veya işlem yeniden kayıplı sıkıştırma/biçim düşürme uygular.
- `best-effort`: Mizanpaj/sayfa yapısı tahmini aktarılır.

Zincirleme rotada toplam etiket, zincirdeki **en zayıf halkadır**
(`lossless > high > lossy > best-effort`). Örn. `docx -> pdf -> png` = `high`;
`pdf -> png -> jpg` = `lossy`.

OCR adımının etiketi her zaman `best-effort`tur: tanıma kalitesi çözünürlüğe,
fonta ve kurulu dil paketlerine bağlıdır.

## OCR (Tesseract) Detayları

- **Girdiler:** `png`, `jpg`, `webp`, `tiff`, `bmp` ve `pdf`; **hedefler:** `txt`, `md`.
- **PDF hattı:** `pdftoppm -png -r 300` ile sayfa görselleri üretilir, her sayfa
  sırayla OCR'lanır, metinler tek dosyada birleştirilir. `--first-page-only`
  yalnızca ilk sayfayı okur.
- **Markdown çıktı:** Tek sayfada ham metin; çok sayfada her sayfa `## Sayfa 001`
  başlığı altında verilir. Düz metin sayfaları boş satırla ayrılır.
- **Diller:** `TESSERACT_LANG` (virgül veya `+` ile ayrılır; varsayılan `eng+tur`).
  İstenen diller `tesseract --list-langs` ile doğrulanır; hiçbiri kurulu değilse
  `eng`, o da yoksa kurulu ilk metin dili kullanılır. Geçersiz/güvensiz dil
  etiketleri ayıklanır, komut argüman listesiyle (`shell=False`) çalıştırılır.
- **Boş çıktı:** Hiçbir sayfadan metin okunamazsa anlamlı hata yükselir
  ("Tesseract ... içinden metin çıkaramadı"), sessiz boş dosya üretilmez.
- **Ortam:** `TESSDATA_PREFIX` güvenli ortam aktarımına dahildir; OCR metni
  `stdout` yerine iş dizinindeki geçici `.txt` dosyasından okunur.

## Bilinen Sınırlamalar (v0.4.0)

- Çok kareli TIFF veya animasyonlu raster görüntülerde Pillow adaptörü ilk kareyi dönüştürür.
- Görüntü → PDF tek sayfalıktır; OCR ayrı bir adımdır ve PDF'e gömülü metin katmanı eklemez (`txt`/`md` üretir).
- Pandoc adaptörü TeX Live gerektiren doğrudan PDF hedefi sunmaz (BFS + LibreOffice kullanılır).
- FFmpeg dönüşümleri yeniden kodlama yapar (akış kopyalama yok); büyük videolarda süre uzayabilir.
- Klasör dönüşümünde aynı kök adlı dosyalar (örn. `rapor.docx` ve `rapor.odt`) kaynak uzantısıyla (`rapor_docx.pdf`, `rapor_odt.pdf`) ayrılır; kaynak dosya üzerine yazma engellenir.

## Geliştirme ve Testler

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -v -rs
```

Kurulu olmayan dış motorlara (`poppler`, `libreoffice`, `ffmpeg`, `pandoc`, `tesseract`) bağlı testler
ilgili araç `PATH` üzerinde yoksa otomatik olarak atlanır (`skip`). CI ortamında
poppler, FFmpeg, Pandoc ve Tesseract kurulur.

## Lisans

[MIT](LICENSE)
