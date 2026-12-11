# Kapfinance

## Company API

`Company` discovers public KAP financial reports and stores the original
English Excel exports in a local SQLite cache. Automatic queries cover the
latest quarter listed by KAP. Use an existing local catalog for historical
coverage and publication-date cutoffs.

```python
import kapfinance as kf

company = kf.Company("THYAO")
balance = company.balance_sheet()
income = company.income_statement()
cash = company.cash_flow()
equity = company.equity_statement()
```

The [Company usage guide](docs/COMPANY_API.md) covers the four statement
methods, cache location, refresh, offline access and account standardization.

## FinancialDataManager

Kamuyu Aydınlatma Platformu’ndan (KAP) indirilen finansal tablo dosyalarını otomatik olarak tarayan, işleyen, ölçeklendiren ve pandas DataFrame formatında zaman serilerine dönüştüren bir Python paketidir.

Desteklenen rapor türleri:

Bilanço (Finansal Durum Tablosu)

Kar veya Zarar Tablosu

Kapsamlı Gelir Tablosu

Nakit Akış Tablosu

🚀 Kurulum

PyPI üzerinden yükleyebilirsiniz:

pip install kapfinance

🔧 Hızlı Başlangıç

import kapfinance as kf

data_path = r"C:\Data\FinancialTables"

kap = kf.FinancialDataManager(data_path)

📂 Klasör Yapısı

kapfinance, verdiğiniz dizin altında yer alan tüm alt klasörleri otomatik olarak tarar.
Alt dizinlerin sayısı, isimlendirme şekli veya klasör derinliği önemli değildir.

Örnek klasör yapısı:

FinancialTables/
    FinancialTables_2025/
        FinancialTable_2025_1/
            THYAO_1430405_2025_1.xls


🧠 Kullanım Örnekleri

📌 1) Mevcut Ticker’ları Listeleme

kap.list_available_tickers()

📌 2) Bilanço Çekme

df = kap.get_balance_sheet("ASELS")


📌 3) Gelir Tablosu Çekme

df = kap.get_income_statement("THYAO")

df = kap.get_comprehensive_income_statement("THYAO")

📌 4) Belirli Dönem Aralığı

df = kap.get_comprehensive_income_statement("THYAO", start="2020_01", end="2025_04")

📌 5) Nakit Akış Tablosu

df = kap.get_cash_flow("ASELS")
