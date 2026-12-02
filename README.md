# FileForge

[![CI](https://github.com/bilaltuncil0/fileforge/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/bilaltuncil0/fileforge/actions/workflows/ci.yml)

Yerel, güvenli, eklenti tabanlı evrensel dosya dönüştürücü (**v0.1.0 / Faz 1**).

FileForge, kırılgan dosya ayrıştırıcılarını sıfırdan yazmak yerine kanıtlanmış sistem araçlarını (**Pillow**, **Poppler**, **LibreOffice**) tip güvenli bir çekirdek ve izole bir çalıştırma katmanı arkasında orkestre eder.

## Öne Çıkan Özellikler

- **İçerik Tabanlı Format Algılama:** Yalnızca dosya uzantısına güvenmez; magic bytes (`filetype`), ZIP tabanlı OOXML/ODF konteyner incelemesi ve UTF-8 metin analizi uygular.
- **Güvenli Çalıştırma ve İzolasyon:** Tüm dış komutlar `shell=False` ve zaman aşımı (`timeout`) korumasıyla çalışır; her dönüşüm işi izole bir geçici dizinde (`JobSandbox`) yürütülür ve işlem sonunda temizlenir.
- **LibreOffice Profil İzolasyonu:** `soffice --headless` çağrıları eşzamanlı kilitlenmeleri önlemek için her iş için benzersiz `-env:UserInstallation` dizini kullanır.
- **Dayanıklı Eklenti Kaydı:** Kurulu olmayan bir sistem motoru uygulamayı çökertmez; yalnızca ilgili dönüşüm rotaları devre dışı kalır ve `fileforge doctor` kurulum önerisi sunar.
- **Şeffaf Kalite (Fidelity) Raporlaması:** Her rota dönüşüm adımının beklenen kayıp düzeyini (`lossless`, `high`, `lossy`, `best-effort`) açıkça belirtir.

## Mimari

Proje **Hexagonal / Clean Architecture** yaklaşımını izler:

```text
src/fileforge/
├── core/         # Bağımsız alan çekirdeği: Pydantic v2 modelleri, algılama, kayıt, yönlendirme, hatalar
├── runtime/      # İzole geçici çalışma alanı (JobSandbox) ve güvenli subprocess runner (shell=False)
├── adapters/     # ConverterAdapter eklentileri: Pillow (görüntü), Poppler (PDF->PNG/TXT), LibreOffice (Ofis->PDF)
└── interfaces/   # Typer tabanlı CLI (doctor, formats, convert)
```

## Gereksinimler ve Kurulum

- **Python:** 3.12 veya üzeri
- **İsteğe bağlı sistem motorları (Linux / Debian-Ubuntu):**
  - `poppler-utils` (`pdftoppm`, `pdftotext`): PDF → PNG ve PDF → TXT dönüşümleri için
  - `libreoffice` (`soffice`): Ofis belgeleri (`doc`, `docx`, `odt`, `rtf`, `xls`, `xlsx`, `ods`, `ppt`, `pptx`, `odp`, `txt`) → PDF dönüşümleri için
  - `libmagic1`: Sistem MIME kütüphanesi (CI ve sistem uyumluluğu için önerilir)

> **Not:** Pillow tabanlı raster görüntü dönüşümleri (`png`, `jpg`, `webp`, `bmp`, `tiff` ↔ görüntü / `pdf`) ek sistem motoru gerektirmez.

```bash
# Sistem motorlarını kurun (ihtiyaca göre)
sudo apt-get update
sudo apt-get install -y libmagic1 poppler-utils libreoffice

# Sanal ortam oluşturun ve projeyi geliştirme bağımlılıklarıyla kurun
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## CLI Kullanımı

### 1. Sistem Motorlarını Denetleme (`doctor`)

```bash
fileforge doctor
```

Kurulu ve eksik eklenti motorlarını, durumlarını ve eksik olanlar için kurulum komutlarını listeler.

### 2. Desteklenen Formatları ve Fidelity Etiketlerini Listeleme (`formats`)

```bash
fileforge formats
```

Tüm doğrudan dönüşüm çiftlerini (`KAYNAK`, `HEDEF`, `FIDELITY`, `MOTOR`, `DURUM`) tablo halinde gösterir.

### 3. Dosya veya Klasör Dönüştürme (`convert`)

```bash
# Tek dosya dönüştürme (varsayılan çıktı: aynı dizinde yeni uzantıyla)
fileforge convert gorsel.png --to jpg

# Belirli bir çıktı yolu veya klasörü verme
fileforge convert rapor.docx --to pdf -o cikti/rapor.pdf
fileforge convert sunum.pdf --to png -o cikti/

# Klasördeki tüm desteklenen dosyaları toplu dönüştürme
fileforge convert belgeler/ --to pdf -o cikti/
```

Sürüm bilgisi için `fileforge --version` (veya `-V`) kullanılabilir.

## Fidelity Etiketleri Ne Anlama Gelir?

`fidelity` etiketi (`lossless`, `high`, `lossy`, `best-effort`), kaynak dosyanın mevcut kalitesini değil, **bu dönüşüm adımının uyguladığı ek kalite/bütünlük kaybını** ifade eder:

- `lossless`: Dönüşüm adımı ek sıkıştırma veya görsel veri kaybı eklemez (örn. `jpg` → `png`, `png` → `tiff`). Kaynak zaten kayıplıysa önceki kayıp geri gelmez, ancak bu adım yeni kayıp eklemez.
- `high`: Yapısal veya görsel bütünlük yüksek düzeyde korunur (örn. `docx` → `pdf`, `pdf` → `png`, raster → `pdf`).
- `lossy`: Hedef format veya işlem adımı veriyi yeniden kayıplı sıkıştırır ya da biçimlendirmeyi düşürür (örn. `png` → `jpg`, `png` → `webp`, `pdf` → `txt`).
- `best-effort`: Kaynak formatın mizanpaj/sayfa yapısı hedefe tahmini olarak aktarılır (örn. `txt` → `pdf`).

## Bilinen Sınırlamalar (v0.1.0)

- **Çok sayfalı PDF → PNG:** `PopplerPdfAdapter`, `pdftoppm -singlefile` kullandığından çok sayfalı PDF belgelerinde yalnızca **ilk sayfa** PNG olarak üretilir (150 DPI).
- **Çok kareli raster görüntüler:** Çok sayfalı TIFF veya animasyonlu görüntülerde `PillowImageAdapter` yalnızca ilk kareyi dönüştürür.
- **Görüntü → PDF:** Raster görüntüler tek sayfalık PDF içine gömülür; OCR ile metin katmanı eklenmez.
- **Doğrudan rotalar (Faz 1):** Yalnızca tek adımlı doğrudan dönüşümler desteklenir; çok adımlı zincirleme yönlendirme (örn. `docx` → `pdf` → `png`) Faz 2 kapsamındadır.

## Geliştirme ve Testler

```bash
.venv/bin/ruff check .
.venv/bin/pytest -v -rs
```

Kurulu olmayan dış motorlara (`poppler`, `libreoffice`) bağlı entegrasyon testleri ilgili araç `PATH` üzerinde yoksa otomatik olarak atlanır (`skip`).

## Lisans

[MIT](LICENSE)
