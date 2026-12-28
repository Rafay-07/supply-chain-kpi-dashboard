"""Check that the Excel workbook and HTML dashboard are built from the KPI numbers."""
import os
import sys

import pytest
from openpyxl import load_workbook

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dashboard  # noqa: E402
import kpi  # noqa: E402

ORDERS_HEADER = ("order_id,order_date,region,channel,sku,cases_ordered,requested_date,delivered_date,"
                 "cases_delivered,price_per_case\n")
RUNS_HEADER = "run_date,line,planned_minutes,run_minutes,cases_produced,cases_rejected,ideal_cases_per_hour\n"


def make_conn(tmp_path, on_hand, line_name="L1", run_minutes=80):
    """Build a one-order dataset. Ontario demand is 100 cases over 28 days, 3.6 per day."""
    (tmp_path / "orders.csv").write_text(
        ORDERS_HEADER + "1,2026-07-01,Ontario,Retail,A,100,2026-07-03,2026-07-03,100,10\n")
    (tmp_path / "inventory.csv").write_text(
        f"snapshot_date,dc,sku,cases_on_hand\n2026-07-01,Mississauga DC,A,{on_hand}\n")
    (tmp_path / "line_runs.csv").write_text(
        RUNS_HEADER + f"2026-07-01,{line_name},100,{run_minutes},100,0,75\n")
    return kpi.load(str(tmp_path))


def test_excel_has_four_sheets_with_live_formulas(tmp_path):
    conn = make_conn(tmp_path, on_hand=500)
    out = tmp_path / "report.xlsx"
    dashboard.build_excel(conn, str(out))
    wb = load_workbook(out)
    assert wb.sheetnames == ["Summary", "Line OEE", "Days of Supply", "Revenue"]
    assert wb["Line OEE"]["E2"].value == "=B2*C2*D2"
    assert wb["Days of Supply"]["E2"].value == "=ROUND(C2/D2,1)"
    assert wb["Revenue"]["B3"].value == "=SUM(B2:B2)"
    assert wb["Summary"]["B2"].value == pytest.approx(1.0)       # the one order is on time and in full


def test_html_lists_flags_and_escapes_text(tmp_path):
    # 20 cases on hand is 5.6 days of supply, below the 7 day threshold. The line name contains HTML.
    conn = make_conn(tmp_path, on_hand=20, line_name="<b>L1</b>", run_minutes=50)
    out = tmp_path / "dashboard.html"
    dashboard.build_html(conn, str(out))
    page = out.read_text()
    assert "Mississauga DC: A has 5.6 days of supply" in page
    assert "&lt;b&gt;L1&lt;/b&gt;" in page
    assert "<b>L1</b>" not in page


def test_html_says_no_exceptions_when_nothing_is_flagged(tmp_path):
    # 500 cases on hand is 140 days of supply. OEE is 80% (availability 0.8, performance 1.0, quality 1.0), above 65%.
    conn = make_conn(tmp_path, on_hand=500, run_minutes=80)
    assert kpi.exceptions(conn) == []
    out = tmp_path / "dashboard.html"
    dashboard.build_html(conn, str(out))
    assert "<li>No exceptions</li>" in out.read_text()


def test_bar_chart_scales_bars_to_the_maximum_and_escapes_labels():
    # With max_value=1, a value of 0.5 fills half of the 300 pixel bar and 1.0 fills all of it.
    chart = dashboard.bar_chart("Test chart", [("<b>A</b>", 0.5), ("B", 1.0)], lambda v: f"{v:.0%}", 1)
    assert 'width="150.0"' in chart
    assert 'width="300.0"' in chart
    # Labels from the data are escaped, and the same numbers appear in the text table fallback.
    assert "&lt;b&gt;A&lt;/b&gt;" in chart
    assert "<td>50%</td>" in chart and "<td>100%</td>" in chart


def test_bar_chart_defaults_to_the_largest_value_as_full_width():
    chart = dashboard.bar_chart("Revenue", [("East", 200), ("West", 100)], str)
    assert 'width="300.0"' in chart
    assert 'width="150.0"' in chart
