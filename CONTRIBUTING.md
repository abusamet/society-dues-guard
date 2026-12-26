# Contributing

Thanks for helping. Keep changes small, add a test for every rule change, and never commit real owner names, phone numbers, or payment records - use obviously fictional demo data.

```bash
python -m pytest -q
python -m society_dues_guard examples/units.csv examples/payments.csv --month 2026-12 --as-of 2026-12-26 --monthly-budget 18000 --sinking-total 1900
```
