"""B 層：metrics-sql.md 的 SQL 真的執行，數字要跟確認過的一樣（Doc/notes/metrics-decisions.md 第 4 段）。

抓的是「之後改壞了」：例如改了有效訂單的規則，11 月營收就會變。
抓不到「一開始就算錯」：這些數字是當初用同一份 SQL 跑出來的，那要靠 C 層用不同的算法核對。

標準答案只放在這裡，不放進 metrics.md / metrics-sql.md：LLM 讀到會直接抄答案。
文件裡的數字有四捨五入：人數、訂單數是整數，營收到整數，客單價到小數 2 位，比率到 0.01%。
"""

import pytest
from _metrics_sql import PERIODS, build_sql, run

INTEGER = 0.5  # 四捨五入到整數
MONEY = 0.005  # 到小數 2 位
RATE = 0.00005  # 到 0.01%

BASICS = {  # 基礎指標、購買率
    "2020-11": dict(users=79_421, new_users=71_734, buyers=1_481, orders=1_714, revenue=124_781, aov=72.80, purchase_rate=0.0186),
    "2020-12": dict(users=104_315, new_users=96_772, buyers=1_902, orders=2_310, revenue=158_904, aov=68.79, purchase_rate=0.0182),
    "all": dict(users=270_154, new_users=257_314, buyers=4_056, orders=4_907, revenue=340_017, aov=69.29, purchase_rate=0.0150),
}
FIRST_PURCHASE_RATE = {"2020-11": 0.0159, "2020-12": 0.0142, "all": 0.0147}  # 首購率（30 天）
REPEAT_RATE = {"2020-11": 0.1316, "2020-12": 0.1185, "all": 0.1241}  # 回購率（30 天）
MISSING_ORDER_ID_RATE = {"2020-11": 0.2493, "2020-12": 0.0386, "all": 0.1592}  # 訂單號遺失率
FUNNEL = {  # 漏斗 6 步的人數（11 月的 add_to_cart 有追蹤缺口，數字偏低，但 SQL 沒變就該是這個數）
    "2020-11": [21_440, 2_060, 4_219, 4_217, 2_121, 1_481],
    "2020-12": [22_906, 7_113, 3_859, 3_860, 2_492, 1_902],
}

TOLERANCE = {"aov": MONEY, "purchase_rate": RATE}


def query(title, period):
    return run(build_sql(title, *PERIODS[period]))


@pytest.mark.parametrize("period", BASICS)
def test_basic_metrics_unchanged(period):
    """基礎指標、購買率：數字沒變。"""
    row = query("基礎指標、購買率", period)[0]

    for name, expected in BASICS[period].items():
        assert row[name] == pytest.approx(expected, abs=TOLERANCE.get(name, INTEGER)), name


@pytest.mark.parametrize("period", FIRST_PURCHASE_RATE)
def test_first_purchase_rate_unchanged(period):
    """首購率（30 天）：數字沒變。"""
    row = query("首購率（30 天觀察窗）", period)[0]
    assert row["first_purchase_rate_30d"] == pytest.approx(FIRST_PURCHASE_RATE[period], abs=RATE)


@pytest.mark.parametrize("period", REPEAT_RATE)
def test_repeat_rate_unchanged(period):
    """回購率（30 天）：數字沒變。"""
    row = query("回購率（30 天觀察窗）", period)[0]
    assert row["repeat_rate_30d"] == pytest.approx(REPEAT_RATE[period], abs=RATE)


@pytest.mark.parametrize("period", MISSING_ORDER_ID_RATE)
def test_missing_order_id_rate_unchanged(period):
    """訂單號遺失率：數字沒變。"""
    row = query("訂單號遺失率", period)[0]
    assert row["missing_order_id_rate"] == pytest.approx(MISSING_ORDER_ID_RATE[period], abs=RATE)


@pytest.mark.parametrize("period", FUNNEL)
def test_funnel_unchanged(period):
    """漏斗各步的人數：數字沒變。"""
    rows = query("漏斗各步轉換率", period)
    assert [r["users"] for r in rows] == FUNNEL[period]
