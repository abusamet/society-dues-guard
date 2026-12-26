# SPDX-License-Identifier: MIT
from datetime import date
from decimal import Decimal

from society_dues_guard.cli import main
from society_dues_guard.core import allocate, audit, mask_phone, parse_payments, parse_units

UNITS = """flat_id,owner_name,owner_phone,tenant_name,payer,area_sqft,occupied,opening_arrears,opening_arrears_months,service_charge_monthly,sinking_monthly
A1,Demo One,01700000001,,owner,1000,yes,0,0,,
A2,Demo Two,01700000002,Tenant,tenant,2000,yes,3000,2,,
A3,Demo Three,,,owner,1000,no,0,0,0,0
"""


def run(payments="", **kw):
    units, issues = parse_units(UNITS)
    kw.setdefault("month", "2026-12")
    kw.setdefault("as_of", date(2026, 12, 26))
    kw.setdefault("monthly_budget", Decimal("9000"))
    kw.setdefault("sinking_total", Decimal("900"))
    return audit(units, parse_payments(payments), parse_issues=issues, **kw)


def by_flat(result):
    return {u.flat_id: u for u in result.units}


def test_equal_allocation_carves_out_override():
    r = run()
    u = by_flat(r)
    assert u["A1"].service_due == Decimal("4500.00")
    assert u["A3"].service_due == Decimal("0.00")
    assert r.billed_service == Decimal("9000.00")
    assert r.billed_sinking == Decimal("900.00")


def test_area_allocation():
    units, _ = parse_units(UNITS.replace(",0,0\n", ",,\n"))
    r = audit(units, [], month="2026-12", as_of=date(2026, 12, 26),
              allocation="area", monthly_budget=Decimal("8000"))
    u = by_flat(r)
    assert u["A1"].service_due == Decimal("2000.00")
    assert u["A2"].service_due == Decimal("4000.00")


def test_allocate_sums_exactly():
    parts = allocate(Decimal("100"), [Decimal(1), Decimal(1), Decimal(1)])
    assert sum(parts) == Decimal("100.00")


def test_paid_partial_unpaid_statuses():
    r = run("flat_id,month,amount,paid_date,method,receipt_no,fund\n"
            "A1,2026-12,4950,2026-12-08,bkash,R1,any\n"
            "A2,2026-12,1000,2026-12-08,bkash,R2,any\n")
    u = by_flat(r)
    assert u["A1"].status == "PAID"
    assert u["A2"].status == "PARTIAL_OVERDUE"
    assert u["A2"].balance == Decimal("6950.00")  # 3000 arrears + 4950 - 1000


def test_fund_separation():
    r = run("flat_id,month,amount,paid_date,method,receipt_no,fund\n"
            "A1,2026-12,450,2026-12-08,bkash,R1,sinking\n")
    u = by_flat(r)["A1"]
    assert u.paid_sinking == Decimal("450.00")
    assert u.paid_service == Decimal("0.00")
    assert r.collected_sinking == Decimal("450.00")


def test_any_payment_fills_service_then_sinking():
    r = run("flat_id,month,amount,paid_date,method,receipt_no,fund\n"
            "A1,2026-12,4700,2026-12-08,bkash,R1,any\n")
    u = by_flat(r)["A1"]
    assert u.paid_service == Decimal("4500.00")
    assert u.paid_sinking == Decimal("200.00")


def test_overpaid_credit_and_collection_cap():
    r = run("flat_id,month,amount,paid_date,method,receipt_no,fund\n"
            "A1,2026-12,6000,2026-12-08,bkash,R1,any\n"
            "A2,2026-12,9000,2026-12-08,bkash,R2,any\n")
    assert by_flat(r)["A1"].status == "OVERPAID_CREDIT"
    assert r.credit_total > 0
    assert r.collection_rate <= Decimal("100")


def test_vacant_waived_and_tenant_flags():
    u = by_flat(run())
    assert "VACANT_WAIVED_CHECK_RULES" in u["A3"].flags
    assert "NO_OWNER_PHONE" in u["A3"].flags
    assert "TENANT_PAYS_OWNER_LIABLE" in u["A2"].flags


def test_late_fee_only_when_rules_allow():
    pay = ("flat_id,month,amount,paid_date,method,receipt_no,fund\n"
           "A1,2026-12,4950,2026-12-20,bkash,R1,any\n")
    denied = by_flat(run(pay, late_fee_flat=Decimal("300")))["A1"]
    assert denied.late_fee == Decimal("0")
    assert "LATE_FEE_NOT_IN_RULES_NOT_CHARGED" in denied.flags
    allowed = by_flat(run(pay, late_fee_flat=Decimal("300"),
                          late_fee_allowed=True))["A1"]
    assert allowed.late_fee == Decimal("300.00")
    assert allowed.balance == Decimal("300.00")


def test_late_paid_status():
    pay = ("flat_id,month,amount,paid_date,method,receipt_no,fund\n"
           "A1,2026-12,4950,2026-12-20,bkash,R1,any\n")
    assert by_flat(run(pay))["A1"].status == "LATE_PAID"


def test_not_due_yet_and_in_grace():
    assert by_flat(run(as_of=date(2026, 12, 5)))["A1"].status == "UNPAID_NOT_DUE_YET"
    assert by_flat(run(as_of=date(2026, 12, 12)))["A1"].status == "UNPAID_IN_GRACE"


def test_issues_unknown_duplicate_receipt_other_month():
    r = run("flat_id,month,amount,paid_date,method,receipt_no,fund\n"
            "ZZ,2026-12,100,2026-12-08,cash,R1,any\n"
            "A1,2026-12,100,2026-12-08,cash,R9,any\n"
            "A2,2026-12,100,2026-12-08,cash,R9,any\n"
            "A1,2026-11,100,2026-11-08,cash,R8,any\n")
    text = " ".join(r.issues)
    assert "UNKNOWN_FLAT" in text
    assert "DUPLICATE_RECEIPT" in text
    assert "OTHER_MONTH" in text


def test_aging_buckets():
    r = run()
    assert r.aging["31-60d"] == Decimal("3000.00")


def test_bangla_digits_and_masking():
    units, _ = parse_units(
        "flat_id,owner_name,owner_phone,payer,area_sqft,occupied,"
        "opening_arrears,opening_arrears_months\n"
        "A9,Demo,০১৭০০০০০০০৯,owner,১০০০,yes,৫০০,১\n")
    assert units[0].opening_arrears == Decimal("500.00")
    assert mask_phone("01700000009") == "0170***009"


def test_duplicate_flat_ignored():
    units, issues = parse_units(UNITS + "A1,Copy,01700000009,,owner,1000,yes,0,0,,\n")
    assert len(units) == 3
    assert any("DUPLICATE_FLAT" in i for i in issues)


def test_cli_json_and_strict(tmp_path, capsys):
    units = tmp_path / "units.csv"
    units.write_text(UNITS, encoding="utf-8")
    code = main([str(units), "--month", "2026-12", "--as-of", "2026-12-26",
                 "--monthly-budget", "9000", "--format", "json"])
    assert code == 0
    assert '"billed_service": "9000.00"' in capsys.readouterr().out
    code = main([str(units), "--month", "2026-12", "--as-of", "2026-12-26",
                 "--monthly-budget", "9000", "--strict"])
    assert code == 2
