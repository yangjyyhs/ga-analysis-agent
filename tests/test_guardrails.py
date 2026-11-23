import pytest

from ba_agent.guardrails import check_sql, sanity_check

TABLE = "`bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`"


@pytest.mark.parametrize(
    "sql",
    [
        f"SELECT COUNT(*) FROM {TABLE} WHERE _TABLE_SUFFIX BETWEEN '20210101' AND '20210131'",
        f"WITH t AS (SELECT * FROM {TABLE} WHERE _TABLE_SUFFIX = '20210101') SELECT COUNT(*) FROM t;",
        f"-- 註解\nSELECT event_name FROM {TABLE} WHERE _TABLE_SUFFIX = '20210101' AND event_name = 'update'",
    ],
)
def test_allows_read_only_queries(sql):
    assert check_sql(sql) is None


@pytest.mark.parametrize(
    "sql, keyword",
    [
        (f"DELETE FROM {TABLE} WHERE TRUE", "SELECT"),
        ("DROP TABLE x", "SELECT"),
        (f"SELECT 1; DELETE FROM {TABLE}", "分號"),
        ("WITH t AS (SELECT 1) INSERT INTO x SELECT * FROM t", "insert"),
        (f"SELECT COUNT(*) FROM {TABLE}", "_TABLE_SUFFIX"),
        ("", "空"),
    ],
)
def test_rejects_unsafe_queries(sql, keyword):
    error = check_sql(sql)
    assert error is not None
    assert keyword.lower() in error.lower()


def test_sanity_check_flags_empty_and_bad_rates():
    assert "沒有回傳" in sanity_check(["n"], [])
    assert "0 到 1" in sanity_check(["conversion_rate"], [{"conversion_rate": 1.7}])
    assert sanity_check(["conversion_rate"], [{"conversion_rate": 0.03}]) is None
