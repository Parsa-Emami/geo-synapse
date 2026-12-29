# GeoSynapse Atlas

[اطلس تهران](../docs/TEHRAN_MAP.md) · [اطلس تئاتر شهر](https://parsa-emami.github.io/geo-synapse/#atlas) · [نتایج پژوهش](https://parsa-emami.github.io/geo-synapse/#study) · [مقایسهٔ مدل‌ها](https://parsa-emami.github.io/geo-synapse/#comparison) · [ایستگاه‌ها و داده‌ها](https://parsa-emami.github.io/geo-synapse/#research)

این سایت ایستا برای مشاهدهٔ نقشه و تحلیل گزارش‌های عددی است. ثبت عکس، اجرای مدل و ارزیابی افراد در [برنامهٔ محلی](../README.md) انجام می‌شود. هیچ توکن، سرویس پولی، نقشهٔ راه دور یا تصویر میدانی برای اجرا لازم نیست.

نقشهٔ شهر پیش‌فرض است. جست‌وجو، لایه‌ها و تحلیل موقت عکس با فایل‌های محلی کار می‌کنند. فقط با زدن دکمهٔ بررسی آنلاین، مختصات به [سرویس Overpass](../docs/FRESH_OSM.md) فرستاده می‌شود.

## استفاده از نقشهٔ تئاتر شهر

- یکی از فاصله‌های ۱۰۰، ۲۰۰ و ۳۰۰ متر را انتخاب کنید. مسیر فیروزه‌ای بر اساس فاصله روی شبکه از ورودی‌ها محاسبه می‌شود. دایره‌ها فاصلهٔ مستقیم از مرکز را نشان می‌دهند. اعداد طول تجمعی شبکه‌اند. بررسی میدانی دسترسی هنوز لازم است.
- برای جابه‌جایی از کشیدن یا کلیدهای جهت، برای بزرگ‌نمایی از دو انگشت، چرخ ماوس یا کلیدهای مثبت و منفی و برای چرخش از دکمهٔ چرخش یا کشیدن همراه Shift استفاده کنید. قطب‌نما رو به شمال می‌چرخد. Home نمای آغازین را برمی‌گرداند. Escape جزئیات و حالت تمام‌صفحه را می‌بندد.
- روی یک نقطه کلیک کنید یا نام ایستگاه را بزنید تا فهرست ورودی‌ها و کدهای برداشت را ببینید. پس از تمرکز روی نقشه، کلید Enter همین فهرست را باز می‌کند. شناسهٔ نقطه را در CSV یا GeoJSON پیدا کنید. ورودی قرمز از محاسبه کنار گذاشته شده است.
- ساختمان‌ها برای زمینهٔ بصری ترسیم شده‌اند. [منبع و محدودیت ارتفاع‌ها](../docs/CITY_CONTEXT.md) و [جزئیات شبکه](../docs/TEATR_GIS_PILOT.md) را پیش از تفسیر بخوانید.

## نتایج پژوهش

در [نتایج](https://parsa-emami.github.io/geo-synapse/#study)، انتخاب ویژگی در نمودار بمبئی، خطا و بازهٔ اختلاف را نشان می‌دهد. شناسهٔ عکس، پیوند ناشر و جدول میانهٔ انسان‌ها و نمرهٔ مدل‌ها را عوض می‌کند. در تهران دو حالت از شش ترکیب مدل و پرامپت را انتخاب کنید. اگر هر دو انتخاب یکسان شوند جای دو طرف عوض می‌شود. انتخاب عکس فقط جزئیات همان قاب را عوض می‌کند. جدول مجموعه برای همهٔ عکس‌های مشترک محاسبه می‌شود.

خلاصهٔ قابل دریافت `data/study.json` شامل [مشخصات انتساب و منشأ](../docs/open-data/study-release.json)، نمرهٔ مدل‌ها، خلاصهٔ رأی‌ها، نتایج آزمون بیرونی ماسک و اندازه‌های شبکه است. برای بررسی دادهٔ یک ردیف تهران یا بمبئی، پیوند منبع را جداگانه باز کنید. هیچ عکس خارجی به‌صورت خودکار دریافت نمی‌شود. [گزارش اجراها](../docs/OPEN_RESULTS.md) دامنه و محدودیت‌های استفاده از نتایج را شرح می‌دهد.

## مقایسه

دو حالت را با مدل یا سطح پرامپت متفاوت انتخاب کنید. هر ردیف تعداد عکس‌های مشترک خود را دارد. با انتخاب یک شاخص، پوشش هر حالت و اختلاف‌ها را می‌بینید. در «نتیجهٔ هر عکس» می‌توانید امتیاز هر حالت، هشدارهای کنترل پاسخ و منبع عکس را ببینید. [نمونهٔ عمومی](../docs/COMMONS_PROBE.md) شامل ۱۲ پاسخ فنی از دو تصویر در یک نقطه است.

برای مقایسه با مرجع انسانی، [خلاصهٔ محلی](../docs/MODEL_COMPARISON.md) را بسازید و در بخش مقایسه «باز کردن گزارش محلی» را انتخاب کنید. فقط JSON نسخهٔ ۱ با حداکثر حجم ۸ مگابایت پذیرفته می‌شود. گزارش به شبکه ارسال و در مرورگر ذخیرهٔ دائمی نمی‌شود. برای پاک کردن آن از حافظه، به نمونه برگردید یا صفحه را بارگذاری مجدد کنید. گزینهٔ دریافت داده‌ها همیشه فایل‌های عمومی را می‌دهد.

## Build and verify

From the repository root with Python 3.12 and Node.js 24, run the following commands in a clean checkout.

```sh
python -m pip install -r requirements-dev.txt -r requirements-map.txt
python -m scripts.build_atlas
mkdir -p artifacts
curl -fL https://download.geofabrik.de/asia/iran/iran-latest.osm.pbf -o artifacts/iran.osm.pbf
python -m scripts.tehran_map artifacts/iran.osm.pbf
npm ci --prefix web
npm --prefix web test
npm --prefix web run build
python -m playwright install --with-deps --only-shell chromium
python tests/atlas_browser.py
npm --prefix web run preview
```

The builder reads the reviewed OSM snapshots, historical Commons measurements, reviewed study evidence and indicator definitions. It does not connect to a study database. Vite uses relative asset URLs. Serve the built directory over HTTP. The tests mount it at the Pages subpath, block external requests, exercise WebGL2 and Canvas, check downloads, and generate temporary synthetic human panels in memory. Never stage private files in `web/public` or `web/dist`. Only the tested production directory is deployed from this fork's main branch.

The React and TypeScript interface starts with a Canvas projection. Three.js loads on demand for WebGL2, using one shared coordinate transform for buildings and the survey overlay. The map renders on interaction or resize. The navigation animation takes inspiration from [21st.dev pill tabs](https://docs.21st.dev/%40ruixen.ui/components/pill-morph-tabs) and is implemented here in CSS with reduced motion support.

Source files marked MIT are covered by the [research tools license](../LICENSES/research-tools-MIT.txt). OSM data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL 1.0. See the [photo credits](../docs/COMMONS_PROBE.md) and [runtime notices](https://parsa-emami.github.io/geo-synapse/notices.txt). The [metro and street collection](../docs/TEHRAN_P0_P2.md) includes attributed WebP previews under their individual licenses. The local screening tools include learned parameters and optional prediction overlays. Raw field photos, responses, training archives and the external segmentation model stay out of the build.
