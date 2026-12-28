# راه‌اندازی اتصال به راهکاران

سامانه فقط یک view را می‌خواند. هیچ چیزی در راهکاران نمی‌نویسد و جدول‌های آن را نمی‌شناسد. رمز، نام سرور و نام جدول‌های واقعی را در این مخزن یا در چت ننویسید؛ فقط در فایل `.env` روی سرور.

## ۱. کار IT در SQL Server

**view:** ستون‌های [قرارداد داده](data-contract.md) را با همان نام‌ها بدهد، هر قلم فاکتور یک ردیف. ستون اضافه اشکالی ندارد. نمونه (نام‌های داخل `<>` را IT پر می‌کند):

```sql
CREATE SCHEMA brain AUTHORIZATION dbo;
GO
CREATE VIEW brain.SalesLines AS
SELECT s.[UniqueID], s.[نوع سند], …       -- بقیه ستون‌های قرارداد، یکی‌یکی (نه s.*)
       c.<cost>      AS [فی بهای تمام شده],
       p.<status>    AS [ConType],
       u.<since>     AS [سال معرفی مشتری],
       n.<installer> AS [نام نصاب]
FROM <sales lines> AS s
LEFT JOIN <cost>       AS c ON c.<UniqueID>    = s.[UniqueID]
LEFT JOIN <products>   AS p ON p.<product id>  = s.<product id>
LEFT JOIN <customers>  AS u ON u.<customer id> = s.<customer id>
LEFT JOIN <installers> AS n ON n.<UniqueID>    = s.[UniqueID];
GO
```

- سمت راست هر join باید برای هر کلید فقط یک ردیف داشته باشد، وگرنه فروش دو بار شمرده می‌شود. دستور بررسی این را پیدا می‌کند.
- «تاریخ» یا متن شمسی ده‌نویسه‌ای (`1405/08/25`) باشد یا ستون نوع `date` میلادی.
- برگشتی‌ها با مقدار و مبلغ منفی.
- `UniqueID` برای هر قلم همیشه ثابت بماند.

**کاربر:** فقط اجازه خواندن همین schema.

```sql
CREATE LOGIN brain_reader WITH PASSWORD = '<strong password>';
CREATE USER brain_reader FOR LOGIN brain_reader;
GRANT SELECT ON SCHEMA::brain TO brain_reader;
```

اگر جدول‌ها در پایگاه داده دیگری باشند، این کاربر به آن‌جا هم دسترسی خواندن می‌خواهد. ساده‌تر این است که view در همان پایگاه داده ساخته شود.

**شبکه:** سرور سامانه باید به پورت SQL Server (معمولاً 1433) برسد.

## ۲. تنظیم روی سرور سامانه

این مقدارها را در `.env` پر کنید و بعد `docker compose up -d` بزنید:

| متغیر | توضیح |
|---|---|
| `BRAIN_RAHKARAN_SERVER` | `host`، `host:port` یا `host\instance` |
| `BRAIN_RAHKARAN_DATABASE`، `_USER`، `_PASSWORD` | |
| `BRAIN_RAHKARAN_VIEW` | مثلاً `brain.SalesLines`. خالی یعنی اتصال خاموش |
| `BRAIN_RAHKARAN_ENCRYPTION` | `request` فقط ورود را رمز می‌کند (پیش‌فرض)، `require` همه چیز را، `off` هیچ |
| `BRAIN_RAHKARAN_ISOLATION` | `read committed` (پیش‌فرض)، `snapshot` اگر در پایگاه داده فعال باشد، یا `read uncommitted` |
| `BRAIN_RAHKARAN_TIMEOUT` | بیشترین زمان هر خواندن، به ثانیه |
| `BRAIN_RAHKARAN_TDS_VERSION` | فقط برای SQL Server خیلی قدیمی، مثلاً `7.3` برای 2008 |

درباره `ISOLATION`: اگر Read Committed Snapshot روشن باشد (دستور بررسی نشان می‌دهد)، خواندن مزاحم کاربران راهکاران نمی‌شود. اگر خاموش باشد، خواندن‌های طولانی و ثبت فاکتور ممکن است کمی منتظر هم بمانند. با `read uncommitted` این انتظار از بین می‌رود، ولی ممکن است ردیف نیمه‌کاره‌ای خوانده شود که در نوبت بعد اصلاح می‌شود.

## ۳. بررسی، بدون بارگذاری

```bash
docker compose exec scheduler python manage.py check_rahkaran
```

نسخه SQL Server، ستون‌ها، بازه تاریخ، شناسه‌های تکراری، نوع‌های سند و سرعت را نشان می‌دهد. در خروجی نام مشتری، مبلغ، نشانی سرور یا نام کاربری نیست.

## ۴. بارگذاری اول

```bash
docker compose exec scheduler python manage.py sync_rahkaran --job full
```

یا در پنل مدیریت: ورود داده ← به‌روزرسانی از راهکاران ← بازخوانی کامل. بعد از موفق شدن آن، به‌روزرسانی خودکار شروع می‌شود. ساعت‌ها و بازه‌ها در «تنظیمات» پنل مدیریت است.

اگر قبلاً اکسل بارگذاری شده باشد و `UniqueID`ها یکی نباشند، برنامه به‌جای حذف اقلام قبلی متوقف می‌شود. بعد از اطمینان، با `--confirm-delete` (یا «حذف را تأیید می‌کنم» در پنل) دوباره اجرا کنید.

بعد از بارگذاری اول، چند ماه را با گزارش‌های فعلی مقایسه کنید. تطبیق شبانه فقط نشان می‌دهد سامانه با **view** برابر است، نه اینکه خود view درست است.

## امتحان بدون راهکاران (توسعه)

```bash
cd backend
python manage.py generate_synthetic --out ../data/demo-erp.sqlite3
export BRAIN_RAHKARAN_ENGINE=sqlite BRAIN_RAHKARAN_DATABASE=../data/demo-erp.sqlite3 BRAIN_RAHKARAN_VIEW=sales
python manage.py sync_rahkaran --job full
python manage.py run_scheduler      # در یک ترمینال دیگر، کنار runserver
```
