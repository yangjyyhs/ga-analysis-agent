"""A 層：metrics-sql.md 的每段 SQL，接上共通 SQL、換好日期之後，送 BigQuery dry run 都要通過。

dry run 只檢查 SQL、算出掃描量，不會真的執行，也不收費。
日期用整段資料：掃描量最大的情況也要在門檻以下。
"""

import pytest
from _metrics_sql import COMMON, DATA_END, DATA_START, METRICS, build_sql, sql_blocks

from ga_analysis_agent import config, tools


def test_reads_common_sql_and_every_metric():
    """讀得到共通 SQL 和每個指標。"""
    assert COMMON in sql_blocks()
    assert len(METRICS) == 6, METRICS  # 新增或刪掉指標時，記得一起檢查這裡


@pytest.mark.parametrize("title", METRICS)
def test_dry_run_passes_under_threshold(title):
    """dry run 通過，而且掃描量在門檻以下。"""
    sql = build_sql(title, DATA_START, DATA_END)
    assert "{" not in sql, "還有沒換掉的日期"

    total_bytes, kind = tools.dry_run(sql)

    assert kind == "SELECT"
    assert total_bytes < config.APPROVAL_THRESHOLD_BYTES, f"{config.format_bytes(total_bytes)}，超過門檻"
