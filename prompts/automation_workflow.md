# Automation workflow - monthly committee cycle

1. **1st of month:** export/update `units.csv` (new owners, tenants, vacant
   flats, opening arrears with how many months old they are).
2. **Bill:** run the audit with the approved budget and sinking target;
   check billed totals equal the approved budget before sending anything.
3. **Collect:** record every payment in `payments.csv` with receipt number
   and fund (`service`, `sinking`, or `any`). Duplicate receipt numbers and
   unknown flats are flagged automatically.
4. **Due day + grace:** re-run with `--drafts`; send the EN or BN draft only
   to flats listed as owing. Keep the receipt-number correction line.
5. **Committee meeting:** report collection rate, arrears aging buckets
   (act on 90d+ first), and sinking-fund balance separately from operating
   money. Use `--format json` to feed a dashboard or agent, and `--strict`
   in CI/cron so overdue months fail loudly.
6. **Never** edit past payment rows to hide a mistake; add a correcting row
   and note it in the meeting minutes.
