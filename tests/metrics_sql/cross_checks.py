"""C + D 層：用邏輯關係驗算 metrics-sql.md 的結果，抓「一開始就算錯」。

B 層的標準答案是同一份 SQL 跑出來的，SQL 本來就錯的話 B 層也會跟著錯。這裡不看標準答案，改成：
  C 換一種算法核對：每月加總 vs 全期、比較簡單的 SQL 直接數、觀察窗變長數字不能變小
  D 一定要成立的規則：購買者 ≤ 使用者、比率在 0 到 1 之間、漏斗後面的步驟不比第一步多
"""

import pytest
from _metrics_sql import COMMON, PERIODS, build_sql, run, sql_blocks

MONTHS = ["2020-11", "2020-12", "2021-01"]
BASICS = "基礎指標、購買率"
RATE = 1e-9  # 同一個結果算出來的比率，只差浮點誤差


def basics(period):
    return run(build_sql(BASICS, *PERIODS[period]))[0]


def common_plus(period, tail):
    """共通 SQL 後面接一段自己寫的 SQL（日期跟基礎指標一樣）。"""
    start, end = PERIODS[period]
    sql = sql_blocks()[COMMON] + tail
    return run(sql.replace("{開始}", start.replace("-", "")).replace("{結束}", end.replace("-", "")))[0]


# ==================== C：換一種算法核對 ====================

def test_monthly_revenue_and_orders_add_up_to_full_period():
    """三個月的營收、訂單數加起來 = 全期 + 跨月重複的訂單。

    已知的資料問題：有些訂單編號在兩個月都有 purchase 事件。單月查詢各算一張，全期只算一張，
    所以每月加總會多出這些。多出多少用另一段 SQL 獨立數（2026-12-09：11 張、$474）。
    """
    total = basics("all")
    months = [basics(m) for m in MONTHS]
    extra = common_plus("all", """
        , by_month AS (
          SELECT transaction_id, FORMAT_DATE('%Y-%m', event_date) AS month, MAX(revenue) AS revenue
          FROM events
          WHERE event_name = 'purchase' AND transaction_id IS NOT NULL AND transaction_id != '(not set)'
          GROUP BY transaction_id, month
        )
        SELECT IFNULL(SUM(n - 1), 0) AS orders, IFNULL(SUM(extra_revenue), 0) AS revenue FROM (
          SELECT COUNT(*) AS n, SUM(revenue) - MAX(revenue) AS extra_revenue
          FROM by_month GROUP BY transaction_id HAVING COUNT(*) > 1)
    """)

    assert sum(m["orders"] for m in months) == total["orders"] + extra["orders"]
    assert sum(m["revenue"] for m in months) == pytest.approx(total["revenue"] + extra["revenue"], abs=0.01)
    assert extra["orders"] <= 0.01 * total["orders"]  # 影響很小（不到 1%），變多就要查


def test_monthly_users_add_up_to_at_least_full_period():
    """每月的使用者加起來 ≥ 全期（同一個人跨月會被每個月各算一次），而且每個月都 ≤ 全期。"""
    total = basics("all")
    months = [basics(m) for m in MONTHS]

    for name in ("users", "buyers"):
        assert sum(m[name] for m in months) >= total[name], name
        assert all(m[name] <= total[name] for m in months), name


@pytest.mark.parametrize("period", ["2020-11", "2020-12", "all"])
def test_orders_match_a_simple_count(period):
    """有效訂單數 = 不重複的訂單編號 + 沒編號但有金額的 purchase 事件（不用 GROUP BY 的另一種數法）。"""
    simple = common_plus(period, """
        SELECT
          COUNT(DISTINCT IF(transaction_id IS NOT NULL AND transaction_id != '(not set)', transaction_id, NULL))
          + COUNTIF((transaction_id IS NULL OR transaction_id = '(not set)') AND revenue IS NOT NULL) AS orders
        FROM events WHERE event_name = 'purchase'
    """)
    assert basics(period)["orders"] == simple["orders"]


@pytest.mark.parametrize("period", ["2020-11", "2020-12", "all"])
def test_deduplication_only_removes(period):
    """直接數 purchase 事件（不去重複）的購買者、營收，一定 ≥ 有效訂單的：去重複只會變少。"""
    raw = common_plus(period, """
        SELECT COUNT(DISTINCT user_pseudo_id) AS buyers, SUM(revenue) AS revenue
        FROM events WHERE event_name = 'purchase'
    """)
    row = basics(period)

    assert raw["buyers"] >= row["buyers"]
    assert raw["revenue"] >= row["revenue"]


@pytest.mark.parametrize("title, column", [
    ("首購率（30 天觀察窗）", "first_purchase_rate_30d"),
    ("回購率（30 天觀察窗）", "repeat_rate_30d"),
])
def test_longer_window_never_lower(title, column):
    """觀察窗 7 天 ≤ 14 天 ≤ 30 天：等越久，買的人只會越多（用 11 月，三種窗口的對象都一樣）。"""
    sql = build_sql(title, *PERIODS["2020-11"])
    rates = [run(sql.replace("INTERVAL 29 DAY", f"INTERVAL {days - 1} DAY"))[0][column] for days in (7, 14, 30)]

    assert rates == sorted(rates), rates
    assert rates[0] > 0


@pytest.mark.parametrize("period", ["2020-11", "2020-12"])
def test_rfm_adds_up_to_basic_metrics(period):
    """RFM 一人一列：列數 = 購買者、頻率加總 = 訂單數、金額加總 = 營收；而且 R ≥ 0、F ≥ 1。"""
    rows = run(build_sql("RFM", *PERIODS[period]))
    row = basics(period)

    assert len(rows) == row["buyers"]
    assert sum(r["frequency"] for r in rows) == row["orders"]
    assert sum(r["monetary"] or 0 for r in rows) == pytest.approx(row["revenue"], abs=0.01)
    assert all(r["recency_days"] >= 0 and r["frequency"] >= 1 for r in rows)


@pytest.mark.parametrize("period", ["2020-11", "2020-12"])
def test_funnel_last_step_is_buyers(period):
    """漏斗最後一步（購買）的人數 = 基礎指標的購買者：兩邊用同一個有效訂單。"""
    rows = run(build_sql("漏斗各步轉換率", *PERIODS[period]))
    assert rows[-1]["users"] == basics(period)["buyers"]


# ==================== D：一定要成立的規則 ====================

@pytest.mark.parametrize("period", ["2020-11", "2020-12", "2021-01", "all"])
def test_basic_metrics_are_consistent(period):
    """新使用者、購買者 ≤ 使用者；購買者 ≤ 訂單數；客單價 = 營收 ÷ 訂單數；購買率 = 購買者 ÷ 使用者。"""
    row = basics(period)

    assert 0 < row["new_users"] <= row["users"]
    assert 0 < row["buyers"] <= row["users"]
    assert row["buyers"] <= row["orders"]
    assert row["aov"] == pytest.approx(row["revenue"] / row["orders"], abs=RATE)
    assert row["purchase_rate"] == pytest.approx(row["buyers"] / row["users"], abs=RATE)
    assert 0 < row["purchase_rate"] < 1


@pytest.mark.parametrize("title, column", [
    ("首購率（30 天觀察窗）", "first_purchase_rate_30d"),
    ("回購率（30 天觀察窗）", "repeat_rate_30d"),
    ("訂單號遺失率", "missing_order_id_rate"),
])
@pytest.mark.parametrize("period", ["2020-11", "2020-12"])
def test_rates_between_zero_and_one(title, column, period):
    """比率都在 0 到 1 之間（分子分母放反、JOIN 讓分子變多，都會超過 1）。"""
    rate = run(build_sql(title, *PERIODS[period]))[0][column]
    assert 0 <= rate <= 1


@pytest.mark.parametrize("period", ["2020-11", "2020-12"])
def test_funnel_steps_not_above_first(period):
    """漏斗：每一步都不比第一步（看商品）多；轉換率 = 這一步 ÷ 上一步、整體 = 這一步 ÷ 第一步。

    不檢查「每一步都比上一步少」：漏斗不檢查順序，有人跳過某一步（例如 12 月填運送資訊的人比開始結帳多 1 人）。
    """
    rows = run(build_sql("漏斗各步轉換率", *PERIODS[period]))
    users = [r["users"] for r in rows]

    assert [r["step"] for r in rows] == [1, 2, 3, 4, 5, 6]
    assert all(0 < u <= users[0] for u in users)
    for prev, r in zip(rows, rows[1:]):
        assert r["step_rate"] == pytest.approx(r["users"] / prev["users"], abs=RATE)
        assert r["overall_rate"] == pytest.approx(r["users"] / users[0], abs=RATE)
