# FileForge — Mimari Sözleşme ve Geliştirme Kuralları (v0.4.0)

## Amaç
Yerel, güvenli, eklenti tabanlı (plugin-based) ve genişletilebilir evrensel dosya dönüştürücü.
Ayrıştırıcıları sıfırdan yazmak yerine kanıtlanmış sistem araçlarını standart bir çekirdek arkasında orkestre eder.

## Zorunlu Mimari (Hexagonal / Clean Architecture)
    src/fileforge/
      core/
        models.py        # ConversionRequest/Result, FormatSpec, Fidelity, Route/RouteStep, ConversionOutcome
        detection.py     # Magic bytes + MIME algılama (asla sadece uzantıya güvenme)
        registry.py      # Eklenti kaydı, sistem bağımlılığı kontrolü (is_available)
        router.py        # BFS zincirleme rota grafiği (döngü koruması, en kısa + en yüksek fidelity)
        converter.py     # ConversionService: algıla -> BFS rota -> sandbox zinciri -> teslim (tek/çok/zip)
        exceptions.py    # Tipli hata hiyerarşisi (UnsupportedFormatError, MissingEngineError, ConversionTimeoutError)
      runtime/
        sandbox.py       # İş başına izole geçici dizin + otomatik temizlik
        runner.py        # Güvenli subprocess sarmalayıcı (shell=False, timeout, stderr yakalama)
      adapters/
        base.py          # ConverterAdapter Protocol / ABC
        libreoffice.py   # Ofis/HTML -> PDF (her iş için benzersiz -env:UserInstallation zorunlu)
        pillow_img.py    # PNG, JPG, WEBP, BMP, TIFF, PDF dönüşümleri
        poppler_pdf.py   # PDF -> PNG (tek/çok sayfa) / TXT (pdftoppm, pdftotext)
        ffmpeg_media.py  # Video/ses arası dönüşüm, videodan ses/GIF çıkarma
        pandoc_doc.py    # md/html/rst/epub/docx/odt arası dönüşüm (TeX Live gerektirmez)
        tesseract_ocr.py # Görsel + taranmış PDF -> TXT/MD (pdftoppm sayfa görselleri + OCR)
      interfaces/
        cli.py           # Typer tabanlı CLI (convert, doctor, formats, web)
        web.py           # FastAPI + uvicorn yerel Web UI (127.0.0.1)
        static/          # Gömülü hafif HTML/CSS/Vanilla JS (build aracı yok)
    tests/
      unit/
      integration/

## Değiştirilemez Teknik Kurallar
1. **Güvenlik:** Hiçbir dış komut `shell=True` ile çağrılamaz. Tüm yollar `pathlib.Path` ile doğrulanır; path traversal ve dosya adı enjeksiyonu engellenir (`Path(name).name`). `sudo` veya etkileşimli komut çalıştırılmaz.
2. **LibreOffice İzolasyonu:** `libreoffice --headless` çağrılarında eşzamanlı kilitlenmeyi önlemek için her zaman iş bazlı `-env:UserInstallation=file://<temp_dir>` kullan.
3. **Şeffaf Kalite Etiketi:** Her dönüşüm rotası `fidelity` (`lossless`, `high`, `lossy`, `best-effort`) bilgisini açıkça taşır. Zincirde toplam fidelity en zayıf halkaya eşittir.
4. **Bağımlılık Dayanıklılığı:** Kurulu olmayan bir dış motor (LibreOffice/Poppler/FFmpeg/Pandoc/Tesseract) uygulamayı çökertmez; `fileforge doctor` eksik araçları ve `sudo apt install ...` ipucunu listeler. Entegrasyon testleri motor yoksa atlanır.
5. **Kod Kalitesi:** Python 3.12+ tip etiketleri, `Pydantic v2` modelleri, `ruff` ile sıfır lint/format hatası, `pytest` ile gerçek test kapsamı.
6. **Zincirleme ve Sandbox:** Çok adımlı ara dosyalar yalnızca işin izole `JobSandbox` dizininde tutulur; başarıda da hatada da otomatik silinir.
7. **Web UI Kapsamı:** Saf FastAPI + uvicorn + gömülü HTML/CSS/Vanilla JS. Node.js/npm/React veya frontend derleme aracı yasak. Varsayılan host `127.0.0.1`; CORS açılmaz; yükleme boyutu `FILEFORGE_MAX_UPLOAD_MB` (varsayılan 100 MB) ile sınırlıdır.
8. **Kapsam Disiplini:** Docker veya ekstra ağır motor ekleme. Küçük, test edilmiş adımlarla ilerle.
9. **Çoklu Dosya ve ZIP:** `/api/convert` tek dosyayı `file` (geriye dönük uyumlu), çoklu dosyayı `files` alanıyla alır; her dosya kendi izole alt dizininde saklanır (`FILEFORGE_MAX_UPLOAD_FILES`, varsayılan 25). Toplam çıktı `1`'den fazlaysa arşiv geçici dosyaya yazılıp `os.replace` ile atomik taşınır; arşiv üyeleri yalnızca temizlenmiş adlarla eklenir (Zip Slip engeli).
10. **OCR Adaptörü:** Tesseract komutu argüman listesiyle çalışır; dil etiketleri `tesseract --list-langs` ile doğrulanır (`TESSERACT_LANG`, varsayılan `eng+tur`, kurulu değilse güvenli düşüş). OCR metni `stdout` yerine sandbox içindeki geçici dosyadan okunur; hiç metin okunamazsa tipli hata yükselir. PDF OCR'ı `pdftoppm` gerektirir; yoksa `MissingEngineError` verilir.
