# Kapfinance

Kapfinance reads public financial statements from Türkiye's Public Disclosure
Platform (KAP) into pandas DataFrames. It keeps the original reports and source
provenance in a local SQLite cache.

## Install

Use Python 3.9 or newer.

```sh
python -m pip install kapfinance==2.0.0
```

## Read financial statements

```python
import kapfinance as kf

company = kf.Company("THYAO")
balance = company.balance_sheet()
income = company.income_statement(standardized=True)
cash = company.cash_flow()
equity = company.equity_statement()
```

Automatic acquisition reads the latest quarter in KAP's rolling public
results and accepts up to four disclosures for that quarter. The cache
rechecks discovery after 15 minutes. Use `company.refresh()` to recheck
immediately and `offline=True` to read a saved snapshot. Set
`KAPFINANCE_CACHE` or pass `cache_path=` to choose where reports are stored.
Historical queries and publication cutoffs require an existing local
catalog covering the requested history.

Amounts stay in the reported units. Missing and unresolved amounts stay
missing. Optional account standardization keeps original labels and reports
unmapped, ambiguous and conflicting matches.

Use `FinancialDataManager` for previously downloaded KAP Excel files.

```python
from kapfinance import FinancialDataManager

manager = FinancialDataManager("FinancialTables")  # Your local report folder
tickers = manager.list_available_tickers()
balance = manager.get_balance_sheet("THYAO")
```

KAP's public pages are used for low-volume individual lookups. MKK directs
high-volume users to its authorized data service. Keep reports and caches
local unless you have the applicable distribution rights. The MIT license
covers the software.

[Company API and access conditions](https://github.com/mertkurtcu/kapfinance/blob/main/docs/COMPANY_API.md) ·
[Changelog](https://github.com/mertkurtcu/kapfinance/blob/main/CHANGELOG.md) ·
[MIT license](https://github.com/mertkurtcu/kapfinance/blob/main/LICENSE)
