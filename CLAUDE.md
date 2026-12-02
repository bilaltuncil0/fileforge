# FileForge — Mimari Sözleşme ve Geliştirme Kuralları

## Amaç
Yerel, güvenli, eklenti tabanlı (plugin-based) ve genişletilebilir evrensel dosya dönüştürücü.
Ayrıştırıcıları sıfırdan yazmak yerine kanıtlanmış sistem araçlarını standart bir çekirdek arkasında orkestre eder.

## Zorunlu Mimari (Hexagonal / Clean Architecture)
    src/fileforge/
      core/
        models.py        # ConversionRequest, ConversionResult, FormatSpec, Fidelity (lossless/lossy/best-effort)
        detection.py     # Magic bytes + MIME algılama (asla sadece uzantıya güvenme)
        registry.py      # Eklenti kaydı, sistem bağımlılığı kontrolü (is_available)
        router.py        # Dönüşüm yolu bulma (Faz 1: doğrudan, Faz 2: BFS zincirleme grafik)
        exceptions.py    # Tipli hata hiyerarşisi (UnsupportedFormatError, MissingEngineError, ConversionTimeoutError)
      runtime/
        sandbox.py       # İş başına izole geçici dizin + otomatik temizlik
        runner.py        # Güvenli subprocess sarmalayıcı (shell=False, timeout, stderr yakalama)
      adapters/
        base.py          # ConverterAdapter Protocol / ABC
        libreoffice.py   # Ofis -> PDF (her iş için benzersiz -env:UserInstallation zorunlu)
        pillow_img.py    # PNG, JPG, WEBP, BMP, TIFF, PDF dönüşümleri
        poppler_pdf.py   # PDF -> PNG / TXT (pdftoppm, pdftotext)
      interfaces/
        cli.py           # Typer tabanlı CLI (convert, doctor, formats)
    tests/
      unit/
      integration/

## Değiştirilemez Teknik Kurallar
1. **Güvenlik:** Hiçbir dış komut `shell=True` ile çağrılamaz. Tüm yollar `pathlib.Path` ile doğrulanır, path traversal engellenir.
2. **LibreOffice İzolasyonu:** `libreoffice --headless` çağrılarında eşzamanlı kilitlenmeyi önlemek için her zaman iş bazlı `-env:UserInstallation=file://<temp_dir>` kullan.
3. **Şeffaf Kalite Etiketi:** Her dönüşüm rotası `fidelity` (`lossless`, `high`, `lossy`, `best-effort`) bilgisini açıkça taşır.
4. **Bağımlılık Dayanıklılığı:** Kurulu olmayan bir dış motor uygulamayı çökertmez; `fileforge doctor` komutu eksik araçları ve nasıl kurulacağını listeler.
5. **Kod Kalitesi:** Python 3.12+ tip etiketleri (type hints), `Pydantic v2` modelleri, `ruff` ile sıfır lint/format hatası, `pytest` ile gerçek test kapsamı.
6. **Kapsam Disiplini:** Web arayüzü, Docker veya ekstra motorları Faz 1'e karıştırma. Küçük, test edilmiş adımlarla ilerle.
