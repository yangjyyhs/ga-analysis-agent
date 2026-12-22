"""tests/metrics_sql 要連真的 BigQuery：先確認連得上，連不上就直接說原因。"""

import pytest

from ga_analysis_agent import config, tools


@pytest.fixture(scope="session", autouse=True)
def bigquery_ready():
    """只檢查一次；連不上時每個測試都報同一個清楚的原因，不會各自噴一大段錯誤。"""
    if config.GCP_PROJECT_ID == "fake-project":  # tests/code 的 conftest 換成了假設定
        pytest.fail("這個資料夾要連真的 BigQuery，請跟 tests/code 分開跑：uv run pytest tests/metrics_sql")
    if not config.GCP_PROJECT_ID:
        pytest.fail("沒有設定 GCP_PROJECT_ID：先執行 uv run ga-agent setup")
    try:
        tools.dry_run("SELECT 1")
    except Exception as e:  # noqa: BLE001
        pytest.fail(f"連不上 BigQuery（先確認 gcloud auth application-default login）：{e}")
