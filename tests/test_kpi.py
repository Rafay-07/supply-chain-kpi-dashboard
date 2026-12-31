"""Check each KPI against numbers worked out by hand on a tiny dataset."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import kpi  # noqa: E402


@pytest.fixture
def conn(tmp_path):
    (tmp_path / "orders.csv").write_text(
        "order_id,order_date,region,channel,sku,cases_ordered,requested_date,delivered_date,cases_delivered,price_per_case\n"
        "1,2026-07-01,Ontario,Retail,A,100,2026-07-03,2026-07-03,100,10\n"   # on time, in full
        "2,2026-07-01,Ontario,Retail,A,100,2026-07-03,2026-07-04,100,10\n"   # late
        "3,2026-07-02,Quebec,On-Premise,A,100,2026-07-04,2026-07-04,80,10\n"  # short
        "4,2026-07-02,Quebec,Retail,A,100,2026-07-04,2026-07-03,100,10\n")   # early, in full
    (tmp_path / "inventory.csv").write_text(
        "snapshot_date,dc,sku,cases_on_hand\n2026-07-02,Mississauga DC,A,500\n2026-07-02,Montreal DC,A,20\n")
    (tmp_path / "line_runs.csv").write_text(
        "run_date,line,planned_minutes,run_minutes,cases_produced,cases_rejected,ideal_cases_per_hour\n"
        "2026-07-01,L1,100,80,100,10,100\n")
    return kpi.load(str(tmp_path))


def test_otif(conn):
    assert kpi.otif(conn) == pytest.approx(0.5)          # orders 1 and 4


def test_fill_rate(conn):
    assert kpi.fill_rate(conn) == pytest.approx(380 / 400)


def test_avg_cycle_days(conn):
    assert kpi.avg_cycle_days(conn) == pytest.approx((2 + 3 + 2 + 1) / 4)


def test_revenue_by_region(conn):
    assert kpi.revenue_by(conn, "region") == [("Ontario", 2000.0), ("Quebec", 1800.0)]


def test_revenue_by_channel_and_sku(conn):
    # Retail: orders 1, 2, 4 = 100 + 100 + 100 cases x 10 = 3000. On-Premise: order 3 = 80 x 10 = 800.
    assert kpi.revenue_by(conn, "channel") == [("Retail", 3000.0), ("On-Premise", 800.0)]
    assert kpi.revenue_by(conn, "sku") == [("A", 3800.0)]


def test_revenue_rejects_bad_column(conn):
    with pytest.raises(ValueError):
        kpi.revenue_by(conn, "price; DROP TABLE orders")


def test_oee(conn):
    line, a, p, q, score = kpi.oee(conn)[0]
    assert a == pytest.approx(0.8)                       # 80 of 100 minutes
    assert p == pytest.approx(100 / (80 / 60 * 100))     # 100 cases vs 133.3 ideal
    assert q == pytest.approx(0.9)                       # 10 of 100 rejected
    assert score == pytest.approx(a * p * q)


def test_days_of_supply_flags_low_stock(conn):
    # Quebec demand: 200 cases over a 28-day window = 7.14/day, so 20 cases is 2.8 days
    flags = kpi.exceptions(conn)
    assert any("Montreal DC" in f for f in flags)
    assert not any("Mississauga DC" in f for f in flags)


def test_days_of_supply_values(conn):
    # Montreal DC serves Quebec: 200 cases ordered / 28 days = 7.1 per day, 20 on hand = 2.8 days.
    rows = {r[0]: r for r in kpi.days_of_supply(conn)}
    assert rows["Montreal DC"][3] == pytest.approx(7.1)
    assert rows["Montreal DC"][4] == pytest.approx(2.8)
    # Mississauga DC serves Ontario: 200 / 28 = 7.1 per day, 500 on hand = 70.0 days.
    assert rows["Mississauga DC"][4] == pytest.approx(70.0)


def test_exceptions_flag_low_oee_and_name_weakest_factor(conn):
    # Line L1: 0.8 x 0.75 x 0.9 = 54% OEE, below the 65% threshold; performance is the lowest factor.
    flags = kpi.exceptions(conn)
    assert any("L1: OEE is 54%" in f and "performance" in f for f in flags)


def test_weekly_otif(conn):
    # All four orders were placed in the same week, and two of the four were on time and in full.
    assert kpi.weekly_otif(conn) == [("2026-W26", 0.5)]


def test_days_of_supply_ignores_orders_outside_window(tmp_path):
    # Latest order is 2026-07-29. An order on 2026-07-02 is 27 days earlier (inside a 28-day window);
    # an order on 2026-07-01 is 28 days earlier (outside it), so only 100 + 100 cases count as demand.
    (tmp_path / "orders.csv").write_text(
        "order_id,order_date,region,channel,sku,cases_ordered,requested_date,delivered_date,cases_delivered,price_per_case\n"
        "1,2026-07-01,Ontario,Retail,A,500,2026-07-03,2026-07-03,500,10\n"
        "2,2026-07-02,Ontario,Retail,A,100,2026-07-04,2026-07-04,100,10\n"
        "3,2026-07-29,Ontario,Retail,A,100,2026-07-31,2026-07-31,100,10\n")
    (tmp_path / "inventory.csv").write_text(
        "snapshot_date,dc,sku,cases_on_hand\n2026-07-29,Mississauga DC,A,70\n")
    (tmp_path / "line_runs.csv").write_text(
        "run_date,line,planned_minutes,run_minutes,cases_produced,cases_rejected,ideal_cases_per_hour\n"
        "2026-07-01,L1,100,80,100,10,100\n")
    rows = kpi.days_of_supply(kpi.load(str(tmp_path)))
    assert rows[0][3] == pytest.approx(7.1)              # 200 cases / 28 days
    assert rows[0][4] == pytest.approx(9.8)              # 70 on hand / 7.14 per day


def test_weekly_otif_splits_weeks_on_monday_and_sorts_them(tmp_path):
    # 2026-07-05 is a Sunday (last day of week 26); 2026-07-06 is a Monday (first day of week 27).
    # Orders are listed newest first to check that the result is sorted by week.
    (tmp_path / "orders.csv").write_text(
        "order_id,order_date,region,channel,sku,cases_ordered,requested_date,delivered_date,cases_delivered,price_per_case\n"
        "1,2026-07-06,Ontario,Retail,A,100,2026-07-08,2026-07-08,100,10\n"   # week 27, on time
        "2,2026-07-06,Ontario,Retail,A,100,2026-07-08,2026-07-09,100,10\n"   # week 27, late
        "3,2026-07-05,Ontario,Retail,A,100,2026-07-07,2026-07-07,100,10\n")  # week 26, on time
    (tmp_path / "inventory.csv").write_text("snapshot_date,dc,sku,cases_on_hand\n2026-07-06,Mississauga DC,A,100\n")
    (tmp_path / "line_runs.csv").write_text(
        "run_date,line,planned_minutes,run_minutes,cases_produced,cases_rejected,ideal_cases_per_hour\n"
        "2026-07-01,L1,100,80,100,10,100\n")
    assert kpi.weekly_otif(kpi.load(str(tmp_path))) == [("2026-W26", 1.0), ("2026-W27", 0.5)]
