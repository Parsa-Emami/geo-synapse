# GeoSynapse Atlas

[اطلس تئاتر شهر](https://parsa-emami.github.io/geo-synapse/) · [مقایسهٔ مدل‌ها](https://parsa-emami.github.io/geo-synapse/#comparison) · [ایستگاه‌ها و داده‌ها](https://parsa-emami.github.io/geo-synapse/#research)

این سایت ایستا برای مشاهدهٔ نقشه و تحلیل گزارش‌های عددی است. ثبت عکس، اجرای مدل و ارزیابی افراد در [برنامهٔ محلی](../README.md) انجام می‌شود. هیچ توکن، سرویس پولی، نقشهٔ راه دور یا تصویر میدانی برای اجرا لازم نیست.

## استفاده از نقشه

- یکی از فاصله‌های ۱۰۰، ۲۰۰ و ۳۰۰ متر را انتخاب کنید. مسیر فیروزه‌ای بر اساس فاصله روی شبکه از ورودی‌ها محاسبه می‌شود. دایره‌ها فاصلهٔ مستقیم از مرکز را نشان می‌دهند. اعداد طول تجمعی شبکه‌اند. بررسی میدانی دسترسی هنوز لازم است.
- برای جابه‌جایی از کشیدن یا کلیدهای جهت، برای بزرگ‌نمایی از دو انگشت، چرخ ماوس یا کلیدهای مثبت و منفی و برای چرخش از دکمهٔ چرخش یا کشیدن همراه Shift استفاده کنید. قطب‌نما رو به شمال می‌چرخد. Home نمای آغازین را برمی‌گرداند. Escape جزئیات و حالت تمام‌صفحه را می‌بندد.
- روی یک نقطه کلیک کنید یا نام ایستگاه را بزنید تا فهرست ورودی‌ها و کدهای برداشت را ببینید. پس از تمرکز روی نقشه، کلید Enter همین فهرست را باز می‌کند. شناسهٔ نقطه را در CSV یا GeoJSON پیدا کنید. ورودی قرمز از محاسبه کنار گذاشته شده است.
- ساختمان‌ها برای زمینهٔ بصری ترسیم شده‌اند. [منبع و محدودیت ارتفاع‌ها](../docs/CITY_CONTEXT.md) و [جزئیات شبکه](../docs/TEATR_GIS_PILOT.md) را پیش از تفسیر بخوانید.

## مقایسه

دو حالت را با مدل یا سطح پرامپت متفاوت انتخاب کنید. هر ردیف تعداد عکس‌های مشترک خود را دارد. با انتخاب یک شاخص، پوشش هر حالت و اختلاف‌ها را می‌بینید. در «نتیجهٔ هر عکس» می‌توانید امتیاز هر حالت، هشدارهای کنترل پاسخ و منبع عکس را ببینید. [نمونهٔ عمومی](../docs/COMMONS_PROBE.md) شامل ۱۲ پاسخ فنی از دو تصویر در یک نقطه است.

برای مقایسه با مرجع انسانی، [خلاصهٔ محلی](../docs/MODEL_COMPARISON.md) را بسازید و در بخش مقایسه «باز کردن گزارش محلی» را انتخاب کنید. فقط JSON نسخهٔ ۱ با حداکثر حجم ۸ مگابایت پذیرفته می‌شود. گزارش به شبکه ارسال و در مرورگر ذخیرهٔ دائمی نمی‌شود. برای پاک کردن آن از حافظه، به نمونه برگردید یا صفحه را بارگذاری مجدد کنید. گزینهٔ دریافت داده‌ها همیشه فایل‌های عمومی را می‌دهد.

## Build and verify

From the repository root with Python 3.12 and Node.js 24, run the following commands in a clean checkout.

```sh
python -m pip install -r requirements-dev.txt
python -m scripts.build_atlas
npm ci --prefix web
npm --prefix web test
npm --prefix web run build
python -m playwright install --with-deps --only-shell chromium
python tests/atlas_browser.py
npm --prefix web run preview
```

The builder reads the reviewed OSM snapshots, historical Commons measurements and indicator definitions. It does not connect to a study database. Vite uses relative asset URLs. Serve the built directory over HTTP. The tests mount it at the Pages subpath, block external requests, exercise WebGL2 and Canvas, check downloads, and generate temporary synthetic human panels in memory. Never stage private files in `web/public` or `web/dist`. Only the tested production directory is deployed from this fork's main branch.

The React and TypeScript interface starts with a Canvas projection. Three.js loads on demand for WebGL2, using one shared coordinate transform for buildings and the survey overlay. The map renders on interaction or resize. The navigation animation takes inspiration from [21st.dev pill tabs](https://docs.21st.dev/%40ruixen.ui/components/pill-morph-tabs) and is implemented here in CSS with reduced motion support.

Source files marked MIT are covered by the [research tools license](../LICENSES/research-tools-MIT.txt). OSM data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL 1.0. See the [photo credits](../docs/COMMONS_PROBE.md) and [runtime notices](https://parsa-emami.github.io/geo-synapse/notices.txt). No original photo, model weight or human response is distributed with this site.
