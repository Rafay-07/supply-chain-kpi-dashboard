"""Check that the generated synthetic data loads into the KPI database and matches the lookups in kpi.py."""
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import generate_data  # noqa: E402
import kpi  # noqa: E402


@pytest.fixture
def conn(tmp_path):
    random.seed(42)
    generate_data.main(str(tmp_path))
    return kpi.load(str(tmp_path))


def test_row_counts_match_the_plan(conn):
    # One run per line per day, and one inventory row per DC and SKU.
    assert conn.execute("SELECT COUNT(*) FROM line_runs").fetchone()[0] == 91 * len(generate_data.LINES)
    assert conn.execute("SELECT COUNT(*) FROM inventory").fetchone()[0] == len(generate_data.DCS) * len(generate_data.SKUS)
    # 25 to 40 orders a day.
    assert 91 * 25 <= conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] <= 91 * 40


def test_every_dc_is_known_to_kpi_module(conn):
    dcs = {row[0] for row in conn.execute("SELECT DISTINCT dc FROM inventory")}
    assert dcs == set(kpi.DC_REGION)
    assert set(generate_data.DCS.values()) == set(kpi.DC_REGION)


def test_no_order_is_delivered_more_than_ordered(conn):
    bad = conn.execute("SELECT COUNT(*) FROM orders WHERE CAST(cases_delivered AS INTEGER) > CAST(cases_ordered AS INTEGER)").fetchone()[0]
    assert bad == 0


def test_generated_data_produces_a_value_for_every_kpi(conn):
    assert 0 < kpi.otif(conn) < 1
    assert 0 < kpi.fill_rate(conn) <= 1
    assert len(kpi.oee(conn)) == len(generate_data.LINES)
    assert len(kpi.days_of_supply(conn)) == len(generate_data.DCS) * len(generate_data.SKUS)
