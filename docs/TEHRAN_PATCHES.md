# بازبینی برش‌های آزمون ترک

در [آزمون تصویری](TEHRAN_BENCH.md) از هر یک از ۷۰ عکس واقعی بخش `project/validation` یک برش ۱۶۰ در ۱۶۰ انتخاب شده است. نام فایل با شناسهٔ [نمونه](open-data/tehran-cases.json) یکسان است. مثلاً [c2.png](../web/public/trials/c2.png) همان فایل ورودی مدل است. رنگ‌های لایهٔ مرجع از [ماسک‌های ناشر](open-data/tehran-patches.json) می‌آیند و مدل آن‌ها را در عکس ندیده است.

۳۵ برش دست‌کم ۹۶ پیکسل برچسب ترک دارند. ۳۵ برش دیگر در محدودهٔ انتخابی برچسب ندارند. هر دو گروه از عکس‌هایی آمده‌اند که در بخشی از قاب اصلی ترک برچسب‌خورده دارند. این نمونه‌های گزینش‌شده وضعیت پیاده‌روهای تهران یا نرخ خرابی شهر را نشان نمی‌دهند. تقسیم داخلی شامل ۴۰ برش آموزش، ۱۰ تنظیم و ۲۰ آزمون است.

## منبع و تغییرات

[Supervisely، Cracks Synthetic Dataset، اوت ۲۰۲۳](https://ecosystem.supervisely.com/projects/cracks-synthetic-dataset) در [نسخهٔ مبنا](https://github.com/supervisely-ecosystem/cracks-synthetic-dataset/tree/e9779cb3ef89fa6d271e7f1abe9383855422a836#license) با مجوز [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) منتشر شده است. برش‌ها و ماسک‌ها همین مجوز را دارند. انتساب و نام فایل اصلی هر نمونه در `notices.txt` خروجی وب نیز درج می‌شود.

ضلع بلند عکس حداکثر ۷۶۸ پیکسل است. برای کاهش اندازه از Lanczos روی عکس و نزدیک‌ترین همسایه روی ماسک استفاده شد. مبدأ برش در `xy` به ترتیب ستون و ردیف در این قاب است. برش به PNG رنگی RGB بدون فراداده تبدیل شد. در فایل ماسک هر سه عدد متوالی، ردیف، ستون شروع و طول بخش افقی هستند. مختصات از صفر در گوشهٔ بالای چپ خود برش شروع می‌شود. مجموع طول‌ها برای هر شناسه با `annotated` برابر است.

## بازتولید

با Python 3.12، وابستگی‌های `requirements.txt` و Pillow 13.0.0، [آرشیو مبنا](CRACK_MODEL.md#بازتولید) را در مسیر زیر قرار دهید. بررسی کامل، هش آرشیو، پیکسل‌های RGB، بایت‌های PNG در [اجرای ثبت‌شده](open-data/tehran-vlm/2b-crack.json) و تمام مختصات ماسک را تطبیق می‌دهد.

```sh
python -m scripts.tehran_patches artifacts/p2/real.zip --check
python -m scripts.tehran_patches artifacts/p2/real.zip --out artifacts/patches
python -m unittest discover -s tests -p 'test_tehran_patches.py' -v
```

اجرای بدون گزینه فایل‌های مفقود را در `web/public/trials/` و `docs/open-data/tehran-patches.json` می‌سازد. فایل متفاوت را بازنویسی نمی‌کند. آزمون واحد فقط به فایل‌های منتشرشده نیاز دارد.
