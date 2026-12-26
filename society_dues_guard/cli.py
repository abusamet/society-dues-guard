# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
"""Command-line interface for society-dues-guard."""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

from .core import audit, draft_bn, draft_en, parse_payments, parse_units


def _result_dict(r) -> dict:
    return {
        "month": r.month, "as_of": r.as_of.isoformat(),
        "due_date": r.due_date.isoformat(), "grace_end": r.grace_end.isoformat(),
        "billed_service": str(r.billed_service),
        "billed_sinking": str(r.billed_sinking),
        "billed_total": str(r.billed_total),
        "collected_service": str(r.collected_service),
        "collected_sinking": str(r.collected_sinking),
        "collected_total": str(r.collected_total),
        "collection_rate_pct": str(r.collection_rate),
        "opening_arrears_total": str(r.opening_arrears_total),
        "balance_total": str(r.balance_total),
        "credit_total": str(r.credit_total),
        "late_fee_total": str(r.late_fee_total),
        "aging": {k: str(v) for k, v in r.aging.items()},
        "issues": r.issues,
        "units": [{
            "flat_id": u.flat_id, "owner_name": u.owner_name, "payer": u.payer,
            "occupied": u.occupied, "area_sqft": str(u.area_sqft),
            "service_due": str(u.service_due), "sinking_due": str(u.sinking_due),
            "opening_arrears": str(u.opening_arrears),
            "late_fee": str(u.late_fee), "paid_service": str(u.paid_service),
            "paid_sinking": str(u.paid_sinking), "paid_total": str(u.paid_total),
            "balance": str(u.balance), "status": u.status, "flags": u.flags,
            "owner_phone_masked": u.phone_masked,
        } for u in r.units],
    }


def _text(r, drafts: bool) -> str:
    lines = [
        f"Society dues audit - {r.month} (as of {r.as_of.isoformat()}, "
        f"due {r.due_date.isoformat()}, grace to {r.grace_end.isoformat()})",
        f"Billed: service Tk {r.billed_service:,.2f} + sinking Tk "
        f"{r.billed_sinking:,.2f} = Tk {r.billed_total:,.2f}",
        f"Collected: service Tk {r.collected_service:,.2f} + sinking Tk "
        f"{r.collected_sinking:,.2f} = Tk {r.collected_total:,.2f} "
        f"({r.collection_rate}% of billed)",
        f"Opening arrears Tk {r.opening_arrears_total:,.2f}; balance owed "
        f"Tk {r.balance_total:,.2f}; advance credit Tk {r.credit_total:,.2f}; "
        f"late fees Tk {r.late_fee_total:,.2f}",
        "Aging: " + ", ".join(f"{k} Tk {v:,.2f}" for k, v in r.aging.items()),
        "",
        f"{'Flat':<8}{'Status':<20}{'Service':>10}{'Sinking':>10}"
        f"{'Arrears':>10}{'Paid':>10}{'Balance':>11}  Flags",
    ]
    for u in r.units:
        lines.append(
            f"{u.flat_id:<8}{u.status:<20}{u.service_due:>10,.0f}"
            f"{u.sinking_due:>10,.0f}{u.opening_arrears:>10,.0f}"
            f"{u.paid_total:>10,.0f}{u.balance:>11,.0f}  {','.join(u.flags)}")
    if r.issues:
        lines += ["", "Issues:"] + [f"- {i}" for i in r.issues]
    if drafts and r.due_units():
        lines += ["", "Reminder drafts (only flats that owe):"]
        for u in r.due_units():
            lines += [f"[{u.flat_id} EN] {draft_en(u, r.month, r.grace_end)}",
                      f"[{u.flat_id} BN] {draft_bn(u, r.month, r.grace_end)}"]
    return "\n".join(lines)


def _csv(r) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["flat_id", "owner_name", "payer", "occupied", "service_due",
                "sinking_due", "opening_arrears", "late_fee", "paid_service",
                "paid_sinking", "paid_total", "balance", "status", "flags",
                "owner_phone_masked"])
    for u in r.units:
        w.writerow([u.flat_id, u.owner_name, u.payer, u.occupied, u.service_due,
                    u.sinking_due, u.opening_arrears, u.late_fee, u.paid_service,
                    u.paid_sinking, u.paid_total, u.balance, u.status,
                    ";".join(u.flags), u.phone_masked])
    return buf.getvalue()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="society-dues-guard",
        description="Offline service-charge + sinking-fund dues audit for "
                    "Bangladesh flat owners' associations.")
    p.add_argument("units", help="units CSV")
    p.add_argument("payments", nargs="?", help="payments CSV (optional)")
    p.add_argument("--month", required=True, help="billing month YYYY-MM")
    p.add_argument("--as-of", default=date.today().isoformat())
    p.add_argument("--due-day", type=int, default=10)
    p.add_argument("--grace-days", type=int, default=5)
    p.add_argument("--allocation", choices=["equal", "area"], default="equal")
    p.add_argument("--monthly-budget", default="0",
                   help="total monthly service budget to split (unless per-flat override)")
    p.add_argument("--sinking-total", default="0",
                   help="total monthly sinking-fund target to split")
    p.add_argument("--late-fee-flat", default="0")
    p.add_argument("--late-fee-pct", default="0")
    p.add_argument("--late-fee-allowed", action="store_true",
                   help="only set when building rules/agreement allow a late fee")
    p.add_argument("--format", choices=["text", "json", "csv"], default="text")
    p.add_argument("--drafts", action="store_true", help="EN/BN reminder drafts")
    p.add_argument("--strict", action="store_true",
                   help="exit 2 if any flat is overdue or any issue was found")
    args = p.parse_args(argv)

    units, issues = parse_units(Path(args.units).read_text(encoding="utf-8-sig"))
    payments = (parse_payments(Path(args.payments).read_text(encoding="utf-8-sig"))
                if args.payments else [])
    result = audit(
        units, payments, month=args.month, as_of=date.fromisoformat(args.as_of),
        due_day=args.due_day, grace_days=args.grace_days,
        allocation=args.allocation,
        monthly_budget=Decimal(args.monthly_budget),
        sinking_total=Decimal(args.sinking_total),
        late_fee_flat=Decimal(args.late_fee_flat),
        late_fee_pct=Decimal(args.late_fee_pct),
        late_fee_allowed=args.late_fee_allowed, parse_issues=issues)

    if args.format == "json":
        print(json.dumps(_result_dict(result), ensure_ascii=False, indent=2))
    elif args.format == "csv":
        print(_csv(result), end="")
    else:
        print(_text(result, args.drafts))

    if args.strict and (result.issues or any(
            u.status.endswith("OVERDUE") for u in result.units)):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
