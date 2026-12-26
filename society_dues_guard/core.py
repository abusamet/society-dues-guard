# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
"""Offline service-charge and sinking-fund dues audit for Bangladesh flat
owners' associations / building committees.

Two money flows are kept apart on purpose: the monthly service charge
(operating costs: guard, cleaner, lift, generator, common electricity) and
the sinking / reserve fund (future major repairs). Mixing them is how a
committee discovers, at lift-repair time, that the reserve was spent on
diesel. This module never invents a charge, a late fee, or a rule: every
amount and policy comes from the committee's own CSVs and flags.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def _dec(value: str) -> Decimal:
    text = (value or "").strip().translate(BN_DIGITS).replace(",", "").replace("৳", "")
    if text in ("", "-"):
        return Decimal("0")
    try:
        return Decimal(text)
    except InvalidOperation:
        return Decimal("0")


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", (phone or "").translate(BN_DIGITS))
    if len(digits) < 7:
        return "***" if digits else ""
    return digits[:4] + "***" + digits[-3:]


def allocate(total: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Split ``total`` by weights, rounded so the parts sum exactly."""
    if not weights:
        return []
    weight_sum = sum(weights)
    if weight_sum <= 0:
        weights = [Decimal("1")] * len(weights)
        weight_sum = Decimal(len(weights))
    raw = [total * w / weight_sum for w in weights]
    parts = [_money(r) for r in raw]
    diff = _money(total) - sum(parts)
    # Hand the rounding remainder to the largest shares first.
    order = sorted(range(len(weights)), key=lambda i: weights[i], reverse=True)
    step = Decimal("0.01") if diff > 0 else Decimal("-0.01")
    i = 0
    while diff != 0 and order:
        idx = order[i % len(order)]
        if parts[idx] + step >= 0:
            parts[idx] += step
            diff -= step
        i += 1
        if i > 10000:  # pragma: no cover - safety
            break
    return parts


@dataclass
class Unit:
    flat_id: str
    owner_name: str = ""
    owner_phone: str = ""
    tenant_name: str = ""
    payer: str = "owner"  # owner | tenant (who hands over the money)
    area_sqft: Decimal = Decimal("0")
    occupied: bool = True
    opening_arrears: Decimal = Decimal("0")
    opening_arrears_months: int = 0
    service_override: Decimal | None = None
    sinking_override: Decimal | None = None


@dataclass
class Payment:
    flat_id: str
    month: str
    amount: Decimal
    paid_date: date | None = None
    method: str = ""
    receipt_no: str = ""
    fund: str = "any"  # service | sinking | any


@dataclass
class UnitResult:
    flat_id: str
    owner_name: str
    payer: str
    occupied: bool
    area_sqft: Decimal
    service_due: Decimal
    sinking_due: Decimal
    opening_arrears: Decimal
    late_fee: Decimal
    paid_service: Decimal
    paid_sinking: Decimal
    paid_total: Decimal
    balance: Decimal  # >0 owed, <0 advance credit
    status: str
    flags: list[str] = field(default_factory=list)
    phone_masked: str = ""

    @property
    def current_due(self) -> Decimal:
        return self.service_due + self.sinking_due


@dataclass
class AuditResult:
    month: str
    as_of: date
    due_date: date
    grace_end: date
    units: list[UnitResult]
    issues: list[str]
    billed_service: Decimal
    billed_sinking: Decimal
    collected_service: Decimal
    collected_sinking: Decimal
    opening_arrears_total: Decimal
    balance_total: Decimal
    credit_total: Decimal
    late_fee_total: Decimal
    aging: dict[str, Decimal]

    @property
    def billed_total(self) -> Decimal:
        return self.billed_service + self.billed_sinking

    @property
    def collected_total(self) -> Decimal:
        return self.collected_service + self.collected_sinking

    @property
    def collection_rate(self) -> Decimal:
        if self.billed_total <= 0:
            return Decimal("0")
        # Cap at 100%: overpayment is credit, not extra collection.
        rate = min(self.collected_total, self.billed_total) / self.billed_total * 100
        return rate.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

    def due_units(self) -> list[UnitResult]:
        return [u for u in self.units if u.balance > 0]


def _truthy(text: str) -> bool:
    return (text or "").strip().lower() in ("yes", "y", "true", "1", "occupied", "হ্যাঁ")


def parse_units(text: str) -> tuple[list[Unit], list[str]]:
    units: list[Unit] = []
    issues: list[str] = []
    seen: set[str] = set()
    for row in csv.DictReader(io.StringIO(text)):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        flat = row.get("flat_id", "")
        if not flat:
            continue
        if flat in seen:
            issues.append(f"DUPLICATE_FLAT {flat}: later row ignored")
            continue
        seen.add(flat)
        payer = row.get("payer", "owner").lower() or "owner"
        if payer not in ("owner", "tenant"):
            issues.append(f"UNKNOWN_PAYER {flat}: '{payer}' treated as owner")
            payer = "owner"
        months_raw = row.get("opening_arrears_months", "")
        try:
            months = int(float(months_raw.translate(BN_DIGITS))) if months_raw else 0
        except ValueError:
            months = 0
        units.append(Unit(
            flat_id=flat,
            owner_name=row.get("owner_name", ""),
            owner_phone=row.get("owner_phone", ""),
            tenant_name=row.get("tenant_name", ""),
            payer=payer,
            area_sqft=_dec(row.get("area_sqft", "")),
            occupied=_truthy(row.get("occupied", "yes")) if row.get("occupied") else True,
            opening_arrears=_money(_dec(row.get("opening_arrears", ""))),
            opening_arrears_months=max(months, 0),
            service_override=(_money(_dec(row["service_charge_monthly"]))
                              if row.get("service_charge_monthly") else None),
            sinking_override=(_money(_dec(row["sinking_monthly"]))
                              if row.get("sinking_monthly") else None),
        ))
    return units, issues


def parse_payments(text: str) -> list[Payment]:
    payments: list[Payment] = []
    for row in csv.DictReader(io.StringIO(text)):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        if not row.get("flat_id"):
            continue
        paid = None
        if row.get("paid_date"):
            try:
                paid = date.fromisoformat(row["paid_date"])
            except ValueError:
                paid = None
        fund = (row.get("fund") or "any").lower()
        if fund not in ("service", "sinking", "any"):
            fund = "any"
        payments.append(Payment(
            flat_id=row["flat_id"], month=row.get("month", ""),
            amount=_money(_dec(row.get("amount", ""))), paid_date=paid,
            method=row.get("method", ""), receipt_no=row.get("receipt_no", ""),
            fund=fund))
    return payments


def _aging_bucket(months: int) -> str:
    if months <= 1:
        return "0-30d"
    if months == 2:
        return "31-60d"
    if months == 3:
        return "61-90d"
    return "90d+"


def audit(units: list[Unit], payments: list[Payment], *, month: str,
          as_of: date, due_day: int = 10, grace_days: int = 5,
          allocation: str = "equal",
          monthly_budget: Decimal = Decimal("0"),
          sinking_total: Decimal = Decimal("0"),
          late_fee_flat: Decimal = Decimal("0"),
          late_fee_pct: Decimal = Decimal("0"),
          late_fee_allowed: bool = False,
          parse_issues: list[str] | None = None) -> AuditResult:
    year, mon = (int(p) for p in month.split("-"))
    due_date = date(year, mon, min(max(due_day, 1), 28))
    from datetime import timedelta
    grace_end = due_date + timedelta(days=max(grace_days, 0))
    issues: list[str] = list(parse_issues or [])

    if allocation == "area":
        for u in units:
            if u.area_sqft <= 0 and u.service_override is None:
                issues.append(f"MISSING_AREA {u.flat_id}: area allocation needs area_sqft")

    def shares(total: Decimal, override_attr: str) -> list[Decimal]:
        # Per-flat overrides are carved out of the total first; the rest of
        # the budget is split among the flats without an override, so the
        # billed total still equals the committee budget.
        fixed = sum((getattr(u, override_attr) or Decimal("0")) for u in units)
        pool = max(total - fixed, Decimal("0")) if total > 0 else Decimal("0")
        idx = [i for i, u in enumerate(units) if getattr(u, override_attr) is None]
        weights = [units[i].area_sqft if allocation == "area" else Decimal("1")
                   for i in idx]
        out = [Decimal("0")] * len(units)
        for i, share in zip(idx, allocate(pool, weights)):
            out[i] = share
        return out

    service_shares = shares(monthly_budget, "service_override")
    sinking_shares = shares(sinking_total, "sinking_override")

    by_flat: dict[str, list[Payment]] = {}
    receipts: dict[str, str] = {}
    known = {u.flat_id for u in units}
    for p in payments:
        if p.flat_id not in known:
            issues.append(f"UNKNOWN_FLAT payment for {p.flat_id} ({p.amount}) ignored")
            continue
        if p.month != month:
            issues.append(f"OTHER_MONTH payment {p.flat_id} month={p.month or '?'} "
                          f"not counted in {month}")
            continue
        if p.amount <= 0:
            issues.append(f"NON_POSITIVE payment {p.flat_id} amount={p.amount} ignored")
            continue
        if p.receipt_no:
            if p.receipt_no in receipts:
                issues.append(f"DUPLICATE_RECEIPT {p.receipt_no} "
                              f"({receipts[p.receipt_no]} and {p.flat_id})")
            else:
                receipts[p.receipt_no] = p.flat_id
        by_flat.setdefault(p.flat_id, []).append(p)

    results: list[UnitResult] = []
    aging = {"current": Decimal("0"), "0-30d": Decimal("0"), "31-60d": Decimal("0"),
              "61-90d": Decimal("0"), "90d+": Decimal("0")}

    for i, u in enumerate(units):
        service_due = u.service_override if u.service_override is not None else service_shares[i]
        sinking_due = u.sinking_override if u.sinking_override is not None else sinking_shares[i]
        flags: list[str] = []
        if not u.owner_phone:
            flags.append("NO_OWNER_PHONE")
        if not u.occupied:
            # Guards, lift and cleaners still serve a vacant flat.
            if service_due > 0:
                flags.append("VACANT_STILL_BILLED")
            else:
                flags.append("VACANT_WAIVED_CHECK_RULES")
        if u.payer == "tenant":
            flags.append("TENANT_PAYS_OWNER_LIABLE")
        if u.opening_arrears > 0 and u.opening_arrears_months == 0:
            flags.append("ARREARS_AGE_UNKNOWN")

        paid_service = Decimal("0")
        paid_sinking = Decimal("0")
        last_paid: date | None = None
        for p in by_flat.get(u.flat_id, []):
            if p.paid_date and p.paid_date > as_of:
                flags.append("FUTURE_DATED_PAYMENT")
            if p.paid_date and (last_paid is None or p.paid_date > last_paid):
                last_paid = p.paid_date
            if p.fund == "service":
                paid_service += p.amount
            elif p.fund == "sinking":
                paid_sinking += p.amount
            else:  # any: service first, then sinking, rest is credit on service
                room = max(service_due - paid_service, Decimal("0"))
                to_service = min(room, p.amount)
                paid_service += to_service
                rest = p.amount - to_service
                room_sink = max(sinking_due - paid_sinking, Decimal("0"))
                to_sink = min(room_sink, rest)
                paid_sinking += to_sink
                paid_service += rest - to_sink
        paid_total = paid_service + paid_sinking

        # A late fee exists only if the building rules allow one.
        late_fee = Decimal("0")
        current_due = service_due + sinking_due
        paid_late = bool(last_paid and last_paid > grace_end)
        still_due_after_grace = as_of > grace_end and paid_total < current_due
        if (late_fee_flat > 0 or late_fee_pct > 0) and (paid_late or still_due_after_grace):
            if late_fee_allowed:
                late_fee = _money(late_fee_flat + current_due * late_fee_pct / 100)
                flags.append("LATE_FEE_APPLIED")
            else:
                flags.append("LATE_FEE_NOT_IN_RULES_NOT_CHARGED")

        balance = _money(u.opening_arrears + current_due + late_fee - paid_total)
        if balance < 0:
            status = "OVERPAID_CREDIT"
        elif balance == 0:
            status = "LATE_PAID" if paid_late else "PAID"
        elif paid_total > 0:
            status = "PARTIAL_OVERDUE" if as_of > grace_end else "PARTIAL"
        elif as_of > grace_end:
            status = "UNPAID_OVERDUE"
        elif as_of > due_date:
            status = "UNPAID_IN_GRACE"
        else:
            status = "UNPAID_NOT_DUE_YET"
        if u.opening_arrears > 0:
            flags.append("OPENING_ARREARS")
            aging[_aging_bucket(u.opening_arrears_months)] += min(
                u.opening_arrears, max(balance, Decimal("0")))
        if balance > 0:
            aging["current"] += max(balance - u.opening_arrears, Decimal("0"))

        results.append(UnitResult(
            flat_id=u.flat_id, owner_name=u.owner_name, payer=u.payer,
            occupied=u.occupied, area_sqft=u.area_sqft,
            service_due=_money(service_due), sinking_due=_money(sinking_due),
            opening_arrears=u.opening_arrears, late_fee=late_fee,
            paid_service=_money(paid_service), paid_sinking=_money(paid_sinking),
            paid_total=_money(paid_total), balance=balance, status=status,
            flags=flags, phone_masked=mask_phone(u.owner_phone)))

    results.sort(key=lambda r: (-r.balance, r.flat_id))
    return AuditResult(
        month=month, as_of=as_of, due_date=due_date, grace_end=grace_end,
        units=results, issues=issues,
        billed_service=sum((r.service_due for r in results), Decimal("0")),
        billed_sinking=sum((r.sinking_due for r in results), Decimal("0")),
        collected_service=sum((r.paid_service for r in results), Decimal("0")),
        collected_sinking=sum((r.paid_sinking for r in results), Decimal("0")),
        opening_arrears_total=sum((r.opening_arrears for r in results), Decimal("0")),
        balance_total=sum((r.balance for r in results if r.balance > 0), Decimal("0")),
        credit_total=sum((-r.balance for r in results if r.balance < 0), Decimal("0")),
        late_fee_total=sum((r.late_fee for r in results), Decimal("0")),
        aging={k: _money(v) for k, v in aging.items()})


def draft_en(r: UnitResult, month: str, grace_end: date) -> str:
    who = r.owner_name or "Flat owner"
    extra = (" (your tenant usually pays this; as owner you remain liable to "
             "the committee)" if r.payer == "tenant" else "")
    return (f"Assalamu alaikum {who}, flat {r.flat_id}: Tk {r.balance:,.2f} is "
            f"outstanding for {month} (service charge Tk {r.service_due:,.2f}, "
            f"sinking fund Tk {r.sinking_due:,.2f}, previous arrears "
            f"Tk {r.opening_arrears:,.2f}, paid Tk {r.paid_total:,.2f}){extra}. "
            f"Please pay by {grace_end.isoformat()} and keep your receipt. "
            f"If you have already paid, please share the receipt number so we "
            f"can correct the register. Thank you. - Building committee")


def draft_bn(r: UnitResult, month: str, grace_end: date) -> str:
    who = r.owner_name or "ফ্ল্যাট মালিক"
    extra = (" (সাধারণত আপনার ভাড়াটিয়া দেন; কমিটির কাছে দায় মালিকেরই থাকে)"
             if r.payer == "tenant" else "")
    return (f"আসসালামু আলাইকুম {who}, ফ্ল্যাট {r.flat_id}: {month} মাসে আপনার "
            f"{r.balance:,.2f} টাকা বকেয়া আছে (সার্ভিস চার্জ {r.service_due:,.2f} টাকা, "
            f"সিংকিং ফান্ড {r.sinking_due:,.2f} টাকা, আগের বকেয়া "
            f"{r.opening_arrears:,.2f} টাকা, জমা {r.paid_total:,.2f} টাকা){extra}। "
            f"অনুগ্রহ করে {grace_end.isoformat()} তারিখের মধ্যে পরিশোধ করে রসিদটি "
            f"রেখে দিন। ইতিমধ্যে দিয়ে থাকলে রসিদ নম্বরটি জানান, আমরা রেজিস্টার "
            f"ঠিক করে নেব। ধন্যবাদ। - বিল্ডিং কমিটি")
