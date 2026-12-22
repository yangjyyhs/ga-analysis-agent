"""tests/conversations 要用真的 LLM、BigQuery 和 Claude Code（模擬使用者）：先確認設定齊全，缺什麼直接說。"""

import shutil

import pytest

from ga_analysis_agent import config, preflight


@pytest.fixture(scope="session", autouse=True)
def real_setup_ready():
    if config.GCP_PROJECT_ID == "fake-project":  # tests/code 的 conftest 換成了假設定
        pytest.fail("這個資料夾要用真的 LLM 和 BigQuery，請跟 tests/code 分開跑：uv run pytest tests/conversations")
    if not shutil.which("claude"):
        pytest.fail("模擬使用者要用 Claude Code：找不到 claude 指令")
    problems = preflight.check()
    if problems:
        pytest.fail("設定不完整：" + "；".join(problems))
