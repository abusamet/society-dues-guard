<p align="center"><img src="assets/banner.svg" alt="Society Dues Guard" width="100%"></p>

# Society Dues Guard

**Offline service-charge and sinking-fund dues audit for Bangladesh flat owners' associations — who owes what, how old the arrears are, and a polite EN/বাংলা reminder for only the flats that owe.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![CI](https://github.com/abusamet/society-dues-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/abusamet/society-dues-guard/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-0.1.0-blue.svg)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

## Why This Exists

Ask a Dhaka or Chattogram building-committee treasurer what keeps them up at night: a few flats fall two or three months behind on the service charge, the generator fuel bill still has to be paid, and the committee ends up chasing neighbours in the stairwell. Two confusions make it worse:

- **Service charge vs sinking fund.** The monthly charge pays for guards, cleaner, lift, generator, and common electricity. The sinking (reserve) fund is for future major repairs — lift motor, repainting, generator overhaul. Mix them and the reserve quietly disappears into diesel.
- **Owner vs tenant.** The committee bills the flat owner. Whether the tenant hands over the money depends on the rent agreement, but the owner stays liable — and a vacant flat usually still owes, because the guard and lift keep serving the building.

Full society-management apps exist, mostly built for gated communities elsewhere. Society Dues Guard is the small offline auditor for the committee that still runs on a register or a spreadsheet: two CSVs in, an exact answer out. No account, no server, no payment handling, nothing sent for you.

## Key Features

- **Fair allocation** — split the approved monthly budget and sinking-fund target equally or per sq ft; per-flat overrides are carved out first so billed totals still equal the budget, and rounding sums exactly to the paisa.
- **Funds kept apart** — service and sinking billed/collected reported separately; a payment marked `sinking` never quietly covers operating costs, and `any` fills service first, then sinking.
- **Arrears aging** — opening arrears bucketed current / 0–30 / 31–60 / 61–90 / 90+ days, so the committee acts on the oldest money first, not just the biggest total.
- **Honest statuses** — `PAID`, `LATE_PAID`, `PARTIAL`, `PARTIAL_OVERDUE`, `UNPAID_NOT_DUE_YET`, `UNPAID_IN_GRACE`, `UNPAID_OVERDUE`, `OVERPAID_CREDIT` (advance credit, collection rate capped at 100%).
- **Late fee only if the rules allow** — a configured late fee is charged only with `--late-fee-allowed`; otherwise it is flagged `LATE_FEE_NOT_IN_RULES_NOT_CHARGED`, never silently added.
- **Register mistakes caught** — duplicate receipt numbers, payments for unknown flats, other-month payments, duplicate flat rows, missing owner phone, vacant-flat-waived check, future-dated payments.
- **Owner-liability flags** — `TENANT_PAYS_OWNER_LIABLE` and `VACANT_STILL_BILLED` so reminders go to the right person with the right wording.
- **EN/BN reminder drafts** — only for flats that owe, itemised (service / sinking / arrears / paid), with an "already paid? share the receipt number" line. Drafts never threaten to cut water, electricity, or lift access.
- **Bangla digits accepted**, owner phones masked in every output, text/JSON/CSV formats, `--strict` exit code for cron/CI. Python standard library only.

## Architecture

<p align="center"><img src="assets/architecture.svg" alt="Architecture" width="100%"></p>

`units.csv` + `payments.csv` → allocation (equal/area, overrides carved out) → per-flat audit (fund split, status, aging, flags) → report with collection rate and reminder drafts.

## Quick Start

Requires Python 3.9+. No dependencies to install.

```bash
git clone https://github.com/abusamet/society-dues-guard.git
cd society-dues-guard
python -m society_dues_guard examples/units.csv examples/payments.csv \
  --month 2026-12 --as-of 2026-12-26 \
  --monthly-budget 18000 --sinking-total 1900 --drafts
```

Verified output (demo data, obviously fictional):

```text
Society dues audit - 2026-12 (as of 2026-12-26, due 2026-12-10, grace to 2026-12-15)
Billed: service Tk 18,000.00 + sinking Tk 1,900.00 = Tk 19,900.00
Collected: service Tk 14,500.00 + sinking Tk 1,200.00 = Tk 15,700.00 (78.9% of billed)
Opening arrears Tk 28,000.00; balance owed Tk 32,700.00; advance credit Tk 500.00; late fees Tk 0.00
Aging: current Tk 4,700.00, 0-30d Tk 0.00, 31-60d Tk 7,000.00, 61-90d Tk 0.00, 90d+ Tk 21,000.00

Flat    Status                 Service   Sinking   Arrears      Paid    Balance  Flags
A4      PARTIAL_OVERDUE          3,500       350    21,000     3,850     21,000  OPENING_ARREARS
A2      PARTIAL_OVERDUE          3,500       350     7,000     3,000      7,850  TENANT_PAYS_OWNER_LIABLE,OPENING_ARREARS
A3      UNPAID_OVERDUE           3,500       350         0         0      3,850  VACANT_STILL_BILLED
A1      PAID                     3,500       350         0     3,850          0
B1      OVERPAID_CREDIT          4,000       500         0     5,000       -500

Issues:
- UNKNOWN_FLAT payment for ZZ (1000.00) ignored
```

More options:

```bash
# Per-sq-ft allocation, late fee the written rules actually allow, JSON for an agent
python -m society_dues_guard units.csv payments.csv --month 2026-12 \
  --allocation area --monthly-budget 65000 --sinking-total 6500 \
  --due-day 10 --grace-days 5 --late-fee-flat 300 --late-fee-allowed \
  --format json

# Fail loudly in cron when any flat is overdue or the register has issues
python -m society_dues_guard units.csv payments.csv --month 2026-12 \
  --monthly-budget 65000 --strict
```

### Input formats

`units.csv` columns: `flat_id, owner_name, owner_phone, tenant_name, payer`
(`owner`|`tenant`), `area_sqft, occupied` (`yes`|`no`), `opening_arrears`,
`opening_arrears_months`, optional `service_charge_monthly`, `sinking_monthly`
overrides.

`payments.csv` columns: `flat_id, month` (`YYYY-MM`), `amount, paid_date,
method, receipt_no, fund` (`service`|`sinking`|`any`). Only payments for the
audited month count; others are reported, not silently applied.

Run the tests:

```bash
pip install pytest
python -m pytest -q
```

## Agentic Prompts & Automation

- [`prompts/system_agent.md`](prompts/system_agent.md) — system prompt for a committee-treasurer assistant that never invents a charge or late fee, keeps the two funds apart, and never suggests cutting utilities.
- [`prompts/automation_workflow.md`](prompts/automation_workflow.md) — the monthly cycle: bill on a fixed day, record receipts by fund, remind only flats that owe, review aging at the meeting.

## Honest Limitations

- This is an auditor, not a billing/payment system: it does not send SMS, take bKash/Nagad/bank payments, or keep a database. Your CSVs are the register.
- Opening arrears aging uses the `opening_arrears_months` you supply; it cannot reconstruct history it was not given.
- It does not decide what your building rules should be. Allocation basis, due day, grace, and any late fee are committee decisions passed in as flags.
- Not legal advice. For large unpaid amounts, take written-reminder records to a lawyer.

## Roadmap

- Multi-month ledger mode (carry balances forward automatically)
- Expense-side check: budget vs actual spending per head (guard, lift, generator)
- Meeting-pack Markdown export with aging and sinking-fund balance

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Please use only fictional data in issues, tests, and examples — never real resident names or phone numbers.

## License

MIT © 2026 Abu Samet Ibna Haque. See [LICENSE](LICENSE).
