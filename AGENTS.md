# Kapfinance development instructions

- Require financial accuracy and source traceability. Preserve exact original bytes, provenance, and historical versions.
- Keep missing values missing. Never substitute zero or guess currency, scale, or reporting periods.
- Preserve the existing public API and MIT license. Introduce no new runtime dependencies.
- Reuse domain models and serialization contracts. Write simple, modular Python with type hints and docstrings.
- Keep private financial data and catalogs outside Git. Use synthetic fixtures for routine tests.
- Run tests relevant to the change. Do not repeat historical research or benchmarks or generate research checkpoint archives.
- The eventual public API should support `Company`, `Report`, and `Catalog` with intuitive statement access. Keep catalog work internal until that API is authorized.
