# GeoSynapse

[نقشهٔ تعاملی تهران](https://parsa-emami.github.io/geo-synapse/) · [نتایج پژوهش](https://parsa-emami.github.io/geo-synapse/#study) · [مقایسهٔ مدل‌های بینایی](https://parsa-emami.github.io/geo-synapse/#comparison) · [داده‌های باز](https://parsa-emami.github.io/geo-synapse/#research) · [ساخت سایت](web/README.md)

[نقشهٔ شهر](https://parsa-emami.github.io/geo-synapse/#tehran) هر ۲۲ منطقهٔ تهران را برای یافتن گسست احتمالی مسیر پیاده، نبود پیاده‌رو و ناهمواری ثبت‌شده پوشش می‌دهد. بررسی آنلاین ۳۰۰ متر اطراف نقطه و بررسی خصوصی خطوط مشکوک در عکس اختیاری است. [روش، محدودیت‌ها و نتایج اولیه](docs/TEHRAN_MAP.md) را پیش از استفاده بخوانید.

در [مترو و عکس‌ها](https://parsa-emami.github.io/geo-synapse/#metro) هفت خط، سه شاخه و عکس‌های تاریخ‌دار را ببینید. [بازبینی میدانی](https://parsa-emami.github.io/geo-synapse/#field) برگه‌های خصوصی را روی دستگاه مقایسه می‌کند. [نتایج، روش ساخت مدل ترک و اتصال و محدودیت‌ها](docs/TEHRAN_P0_P2.md) را بخوانید. امتیاز اتصال و نشانه‌های نارنجی به بازدید نیاز دارند.

در [مقایسهٔ مدل‌ها](https://parsa-emami.github.io/geo-synapse/#comparison)، نتیجهٔ خام و نتیجهٔ [آموزش طبقه‌بند روی پنج مدل بینایی](docs/TEHRAN_BENCH.md) جدا نمایش داده می‌شوند. [مدل محلی پیاده‌رو](docs/TEHRAN_FIT.md) روی ۹۲۴ نقطهٔ ۶۳ عکس بررسی شد. برای دیدن عکس‌های دارای تاریخ ثبت، از [جست‌وجوی مترو و خروجی GeoJSON](docs/METRO_COVERAGE.md) استفاده کنید. [گزارش آمادگی](docs/TEHRAN_READINESS.md) وضعیت مدرک و اقدام لازم برای پنج ایستگاه مترو و پنج ایستگاه BRT را نشان می‌دهد.

در [نمای تئاتر شهر](https://parsa-emami.github.io/geo-synapse/#atlas) مسیرهای پیاده و ۱۱۲ هدف پیشنهادی برداشت را در اطلس دوبعدی یا سه‌بعدی ببینید. می‌توانید گزارش عددی را در مرورگر مقایسه کنید. برای داده‌های خصوصی، ثبت عکس و اجرای مدل در برنامهٔ محلی انجام می‌شود. [آزمون‌های عمومی](docs/OPEN_RESULTS.md) با ورودی‌های دارای مجوز، بدون ارسال رأی انسان به مدل اجرا شده‌اند. کد پایه از [Mahyar-Zakeri/geo-synapse](https://github.com/Mahyar-Zakeri/geo-synapse) است.

GeoSynapse is a Persian-language research dashboard for evaluating pedestrian conditions around Tehran transit stations using reviewed field photographs or Google Street View. It records sampling geometry, imagery provenance, image review, paired vision-model outputs, and independent human ratings.

The default study is **Valiasr Metro (Teatr-e Shahr)** at Valiasr and Enghelab. Its map center is `35.7012551, 51.4052694` and its displayed radius is 100 m. Meydan-e Valiasr Metro appears as a separate station in the transit layer. [Valiasr Metro station](https://www.openstreetmap.org/node/5162910432)

## مسیر پژوهش و اجرای محلی

برای شروع، [برنامهٔ پژوهش و معیار پایان هر مرحله](docs/RESEARCH_PLAN_FA.md) را ببینید. می‌توانید عکس‌های مجاز برداشت میدانی را در داشبورد ثبت و با مدل‌های محلی کار کنید. گزینهٔ «ثبت و جابه‌جایی نقطه بدون پیش‌نمایش گوگل» در بالای نقشه است.

| هدف | راهنما |
|---|---|
| ثابت نگه‌داشتن عکس‌ها و سنجش تکرارپذیری دو مدل | [اجرای محلی و مقایسهٔ تکرارها](docs/RETEST.md) |
| مقایسهٔ دو یا چند مدل روی نماهای یکسان و سنجش توافق با هر گروه انسانی | [گزارش جفتی و افزودن مدل](docs/MODEL_COMPARISON.md) |
| استخراج نشانه‌های فارسی، ساخت ماسک محلی و سنجش سبزینگی | [شواهد متن و تصویر](docs/VISUAL_EVIDENCE.md) |
| آماده‌سازی شبکه از OSM و اندازه‌گیری طول مسیر مشاهده‌شده | [تحلیل مسیر و خروجی QGIS](docs/NETWORK.md) |
| آزمون با دادهٔ ساختگی و مشارکت عمومی | [راهنمای مشارکت](CONTRIBUTING.md) |

برای بررسی خروجی بدون تصویر یا GPU، بعد از نصب وابستگی‌ها دستور زیر را از ریشهٔ پروژه اجرا کنید. در نمونه یک مسیر جداافتاده است. هیچ امتیازی برای بخش‌های فاقد داده تولید نمی‌شود.

```sh
python -m app.services.network_service docs/examples/network.json --output artifacts/walk-demo
```

## وضعیت پژوهش با دادهٔ باز

این مسیر با عکس مجاز، مدل‌های محلی و دادهٔ باز کار می‌کند و برای اجرای آن به حساب سرویس نقشه یا هوش مصنوعی ابری نیازی نیست. ابزارها و داده‌های جدید [شرایط استفادهٔ جداگانه](CONTRIBUTING.md#licensing) دارند.

| مرحله | خروجی قابل بررسی | پیش‌نیاز نتیجهٔ پژوهشی |
|---|---|---|
| P0 | [۸ نمای تاریخی تهران و بررسی ۱۳ مورد کنارگذاشته‌شده](docs/TEHRAN_VIEWS.md)، [۸ ورودی و ۱۱۲ هدف بازدید](docs/open-data/README.md) | تأیید میدانی شبکه و دامنهٔ هر قاب، بازیابی ۴۴ نمای قبلی یا تثبیت نمونهٔ تازه و تصمیم دربارهٔ [روشنایی](docs/LIGHTING.md) |
| P1 | [دو اندازهٔ Qwen3-VL با سه پرسش فارسی و بازآزمایی](docs/TEHRAN_PROTOCOL.md)، [مقایسهٔ خطا با مرجع انسانی بمبئی](docs/OPEN_RESULTS.md) | بازبینی استدلال‌ها و تکرار روی نمونهٔ مستقل و نمایندهٔ تهران |
| P2 | [آزمون شهری پوشش گیاهی روی ۳۷ عکس COCO](docs/COCO_GREEN.md)، [نظر انسان دربارهٔ ۲۰۰ عکس بمبئی](docs/MUMBAI_SOURCES.md) و [پیمایش جداگانهٔ لندن](docs/LONDON_CONTEXT.md) | ماسک دستی و [سه نظر کارشناسی و سه نظر شهروندی](docs/HUMAN_PANELS.md) برای هر عکس اعتبارسنجی مستقل تهران |
| P3 | [فهرست بازدید ۱۷ مبدأ](docs/open-data/tehran-visits.csv)، [پنج مترو و پنج BRT](docs/STATION_PLAN.md)، [برش‌های شبکه و دو مبدأ متصل](docs/STATION_PROFILES.md) | بررسی محل‌ها، کفایت نمونه و برداشت جداگانه برای [مطالعهٔ اصلی](docs/MAIN_PHASE.md) |
| P4 | [کنترل آمادگی و کفایت](docs/TEHRAN_READINESS.md)، [پوشش مسیر و شکاف داده](docs/WALK_REPORT.md)، [تحلیل حساسیت](docs/SPATIAL_SENSITIVITY.md) و [انتشار عمومی نتایج](https://parsa-emami.github.io/geo-synapse/#study) | پیوند امتیاز معتبر با قطعهٔ تأییدشده پیش از تفسیر کیفیت، اولویت و خوشه‌های مکانی |
| P5 | [عکس‌های ۷ توقف دیگر](docs/P5_SOURCES.md) و [برنامهٔ برداشت CSV](docs/METRO_COVERAGE.md) برای ۱۶۵ توقف | برای ۱۳ توقف هنوز عکس و برای هر ۲۰ توقف مورد بررسی هنوز نمای تازهٔ قابل تأیید لازم است |
| P6 | [آموزش روی ماسک‌های COCO و نقاط تهران، بازآزمایی و ابزار ترسیم ماسک](docs/TEHRAN_P6.md) | اعتبارسنجی با ماسک انسانی محلی، به‌ویژه برای تفکیک سواره‌رو و فضای داخلی |
| P7 | [آزمون ترک در دو شهر و اجرای خصوصی ONNX در مرورگر](docs/TEHRAN_FRACTURE.md) | ارزیابی در محل با عکس‌های نزدیک از پیاده‌روهای تهران |
| P8 | [تفاوت نقشه‌های تاریخ‌دار، تطبیق دو نوبت بازدید و ارجاع](docs/TEHRAN_P8.md) | برداشت مستقل در دو تاریخ و تأیید پژوهشگر |

### دو محاسبهٔ آفلاین با دادهٔ واقعی

پس از نصب وابستگی‌ها در ریشهٔ پروژه، برای هر اجرا پوشه و نام خروجی جدید انتخاب کنید.

```sh
python -m app.services.teatr_audit --output artifacts/teatr
python -m app.services.stop_audit docs/open-data/stops/selected.csv docs/open-data/stops --output artifacts/stop-audit.json
```

برای مشاهدهٔ محدوده‌های ۱۰۰، ۲۰۰ و ۳۰۰ متری، فایل `artifacts/teatr/report.html` را باز کنید. برگهٔ `fieldwork.csv` و لایه‌های QGIS همراه آن هستند. در مدل ۳۰۰ متری، مجموع ۲٬۰۹۶٫۴ متر از مسیرهای ثبت‌شده به هفت ورودی وصل‌اند. طول دارای نمرهٔ تأییدشده صفر است و نمرهٔ ایستگاه هنوز معلوم نیست. منبع هندسه © [مشارکت‌کنندگان OpenStreetMap](https://www.openstreetmap.org/copyright) با مجوز ODbL 1.0 است.

## برداشت پیاده‌رو با انتخاب عکس

۱. در **گردآوری تصاویر**، یک نقطه را انتخاب کنید و زیر مختصات روی **انتخاب جهت پیاده‌رو** بزنید. هنگام افزودن یا جابه‌جایی نقطه، همین پنجره خودکار باز می‌شود. اگر فقط مکان را می‌خواهید، دکمهٔ ثبت موقعیت را بزنید.

۲. از میان چهار پیش‌نمایش موقت گوگل، عکسی را انتخاب کنید که کف و لبهٔ مسیر عابر در آن واضح‌تر است. اگر هیچ عکسی مناسب نیست، پنجره را ببندید یا فقط موقعیت را ثبت کنید. عکس‌های پیش‌نمایش در پایگاه داده یا پوشهٔ تصاویر ثبت نمی‌شوند.

۳. زاویه‌ها را ببینید و دریافت سه نما را بزنید. برای نمونه با انتخاب غرب، نماهای چپ، مستقیم و راست به ترتیب در زاویه‌های ۲۲۵، ۲۷۰ و ۳۱۵ درجه از همان پانوراما با میدان دید درخواستی ۸۰ درجه ذخیره می‌شوند. در صورت قطع دریافت، از **تکمیل نماهای پیاده‌رو** استفاده کنید. تغییر جهت پس از ثبت مستلزم رد یا حذف نماهای فعال قبلی است.

۴. هر عکس را بازبینی کنید. اگر محل کاملاً دیده می‌شود و پیاده‌رو وجود ندارد، همین مشاهده را ثبت کنید. نمای پنهان یا خارج از قاب را کنار بگذارید. در «ارزیابی و نتایج» برای عکس‌های تازه بستهٔ جدید بسازید. بسته‌ها و خروجی‌های پیشین را جدا نگه دارید. در صورت وجود هر دو روش، انتخاب روش برداشت در بخش توصیف متنی نمایش داده می‌شود.

جهت دوربین نشان‌دهندهٔ ضلع جغرافیایی پیاده‌رو نیست. روش انتخاب در `directed_capture.plan.method` با مقدار `preview_heading` ثبت می‌شود. اگر مکان دوربین معلوم نباشد، مختصات نقطه با برچسب `sample_point` ثبت می‌شود و خط دید جغرافیایی تولید نمی‌شود.

### مدیریت ایستگاه

کنار نام ایستگاه، «افزودن ایستگاه» را بزنید و مرکز و شعاع را بررسی کنید. شعاع پیش‌فرض ایستگاه جدید ۱۰۰ متر است. هر ایستگاه نقاط و عکس‌های خودش را دارد. برای ادامهٔ کار در ایستگاهی دیگر، کافی است ایستگاه را عوض کنید.

حذف ایستگاه، نقاط، عکس‌ها و ارزیابی‌های وابسته را از سامانه پاک می‌کند. پیش از تأیید، نام و تعداد نقاط و عکس‌ها را بررسی کنید. برای تهیهٔ نسخهٔ پشتیبان، سرویس را متوقف و هر دو پوشهٔ `stations` و `data/runtime` را کپی کنید.

## Run locally

On Windows with Python 3.12 or later, run the following from the project directory.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m playwright install --only-shell chromium
Copy-Item .env.example .env   # only for a new checkout without .env
.\.venv\Scripts\python run.py
```

On Linux and macOS, use `.venv/bin/python` and copy the environment file with `cp`. Open [the dashboard](http://127.0.0.1:8010/) or the [human rating form](http://127.0.0.1:8010/survey).

`DATA_DIR` contains the SQLite database, custom points, and uploaded images. Back up the entire runtime directory with the app stopped. `STATIONS_FILE` points to a directory of station definitions or a single legacy JSON file.

## Docker

```sh
docker compose up --build -d
docker compose ps
```

Compose binds to `127.0.0.1:8010` by default and reads `.env` when present. The image installs Chromium for Street View capture. The container has a health check on `/api/health`. The `data/runtime` and `stations` directories are mounted so the container and local app see the same data. Run one application instance against these directories at a time. Use `docker compose logs -f geoai-platform` for logs and `docker compose down` to stop it.

## Optional local inference

The [local scoring workflow](docs/RETEST.md) supports both models without Colab. The optional Colab workflow below runs both models without local inference. For local API experiments only, install Ollama, run `ollama pull qwen3-vl:2b-instruct`, set `AI_BACKEND=ollama` and `OLLAMA_MODEL=qwen3-vl:2b-instruct` in `.env` and restart the app. When using Docker, point `OLLAMA_DOCKER_HOST` to an address reachable from the container.

The optional metadata check uses `GOOGLE_MAPS_API_KEY` when configured. The direction picker reports missing views at the selected point. If the viewer returns the same image for neighboring points, the dashboard identifies the point with the existing image. At Teatr-e Shahr, Google returned the four views already registered at `TEATR-02` when asked for `TEATR-06`. Repeated attempts with the same panorama produce the same result. Select a distinct panorama or record the coverage limitation when planning the sample.

Adding a point from the map or dragging an unobserved point opens a Google Street View preview before saving the coordinates. The app compares the panorama ID with images and preview-confirmed points in the same station. Choose the preview that faces the sidewalk and confirm the three headings. Capture requests identify the previewed panorama so that a later lookup can detect a change. For a fixed sampling plan, the preview also offers saving the point location alone when an independent panorama cannot be verified. The preview never writes an image to the research dataset. [Google Maps panorama parameters](https://developers.google.com/maps/documentation/urls/get-started#displaying-a-street-view-panorama)

## مقایسهٔ مکانی ایستگاه

برای هر نقطه عکس‌ها را تأیید، رد یا برای بعد نگه دارید. پایلوت گروه پیش‌فرض است. برای ارزیابی انسانی، نقاط مستقل را هنگام بازبینی در گروه اعتبارسنجی قرار دهید. عکس‌های ردشده در گردآوری می‌مانند. بستهٔ امتیازدهی از عکس‌های تأییدشدهٔ برداشت جدید ساخته می‌شود. عکس‌های قدیمیِ ویژهٔ اعتبارسنجی انسانی جدا می‌مانند.

در **ارزیابی و نتایج ← مقایسهٔ مکانی** بستهٔ امتیازدهی، دفترچه و `run_validation_scores.py` را بگیرید. گام ۳ دفترچه نوع بسته را خودکار تشخیص می‌دهد. فایل `pilot-scores.json` را در همین بخش باز کنید. نام فایل برای سازگاری با نسخه‌های قبل حفظ شده است. اختلاف دو مدل به‌تنهایی دقت آن‌ها را نشان نمی‌دهد. [راهنمای اجرا، پیشینه و روش تحلیل](docs/TEATR_GIS_PILOT.md)

## توصیف نقطه در Colab

در نسخهٔ ۷ هر سه سطح شامل پنج شاخص کالبدی و پنج شاخص بصری پروپوزال‌اند. سطح ساده نام معیارها، سطح متوسط پرسش‌های مشاهده و سطح پیشرفته راهنمای تطبیق نماها و تشخیص ابهام را دارد. مقایسهٔ اصلی ساده و پیشرفته است و سطح متوسط اکتشافی است. فیلدهای `physical_fa` و `visual_fa` در `description_fa` نیز کنار هم قرار می‌گیرند. خروجی متنی امتیاز نیست. برای اجرای جدید، هر سه فایل را تازه دریافت کنید. خروجی نسخهٔ قبلی همچنان قابل مشاهده است.

1. در **گردآوری تصاویر** نماهای مرتبط با پیاده‌روی هدف را بازبینی کنید. بقیهٔ نماها را مطابق وضعیت بازبینی ثبت کنید.
2. در **ارزیابی و نتایج ← توصیف متنی نقاط ← ساخت بسته برای تولید متن در کولب** پرامپت‌ها را باز کنید و نقاط دارای نمای تأییدشده را انتخاب کنید. بستهٔ **ZIP**، **دفترچهٔ Colab** و **اسکریپت اجرا** را دانلود کنید. پرامپت‌ها در خود ZIP قرار دارند. پس از تغییر پرامپت، ZIP تازه بگیرید.
3. در [Google Colab](https://colab.research.google.com/) دفترچهٔ `point-text-colab.ipynb` را از **File → Upload notebook** باز کنید. از **Runtime → Change runtime type** گزینهٔ GPU را انتخاب کنید. ابتدا **۱** را اجرا و اتصال به Drive را تأیید کنید. سپس **۲A** برای نصب `zstd` و Ollama، و **۲B** برای دانلود Qwen3-VL Instruct در هر دو اندازهٔ ۲B و ۸B را اجرا کنید. [راهنمای Colab](https://research.google.com/colaboratory/faq.html)
4. در سلول **۳**، یک‌بار ZIP و `run_point_text.py` را با هم انتخاب کنید. سلول **۴** همان نقاط را با هر دو مدل پشت سر هم اجرا می‌کند. پیش‌فرض `POINT_LIMIT = None` همهٔ نقاط ZIP را پردازش می‌کند. سلول **۵** دو فایل `point-text-results-v7-2b.json` و `point-text-results-v7-8b.json` را دانلود می‌کند.
5. هر پاسخ بلافاصله در پوشهٔ اختصاصی بسته زیر `My Drive/GeoSynapse/point_text` ذخیره می‌شود. برای ادامه در نشست جدید، همان ZIP و اسکریپت را دوباره در سلول **۳** بارگذاری کنید. دفترچه خروجی هر مدل را از Drive پیدا می‌کند و سطح‌های ذخیره‌شده دوباره اجرا نمی‌شوند. اگر خروجی قبلی در پوشهٔ دیگری است، می‌توانید فایل JSON قبلی را هم در سلول **۳** انتخاب کنید.
6. در **ارزیابی و نتایج ← توصیف متنی نقاط**، فایل هر مدل را در بخش مربوط باز کنید. انتخاب نقطه بین دو مدل مشترک است. زیر هر پرامپت توضیح کالبدی، توصیف بصری، محدودیت مشاهده و عکس‌های مرتبط را می‌بینید. اگر یک سطح خطا بدهد، اسکریپت سطح‌های دیگر را ادامه می‌دهد و خطای هر سطح را جدا ثبت می‌کند. فایل‌های قبلی در سایت باز می‌شوند.

## واحد مقایسه

در توصیف متنی، نماهای هر نقطه با هم به مدل داده می‌شوند. هر مدل در هر سطح یک پاسخ برای آن نقطه تولید می‌کند. در امتیازدهی مکانی، هر نمای پذیرفته‌شده جداگانه امتیاز می‌گیرد و سپس نتیجه در سطح نقطه تجمیع می‌شود. برای مقایسهٔ دو مدل همان عکس‌ها و همان سه سطح پرامپت را به کار ببرید.

## Verification

```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m playwright install chromium
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python tests/browser_smoke.py
```

Playwright runs the browser test in an isolated temporary runtime. It records desktop, review, and mobile screenshots under `artifacts/streetview-smoke`.
