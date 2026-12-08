"""程式測試共用的東西：假的 LLM、假的 BigQuery、安全網。

這一類測試完全不連網路：
- LLM 換成「照劇本回答」的 ScriptedLLM
- BigQuery 換成「可以設定回應」的 FakeBigQuery
- 真的 LLM / BigQuery 被設成「一碰就報錯」，萬一哪個測試忘了換成假的，會馬上失敗，不會偷偷花到額度
"""

import os

# 一定要在 import ga_analysis_agent 之前設定：config.py 在 import 時就會讀環境變數。
# load_dotenv() 不會覆蓋已經存在的值，所以你 .env 裡的真金鑰不會被讀進來。
os.environ.update({
    "GA_AGENT_PROVIDER": "gemini",
    "GA_AGENT_MODEL": "fake-model",
    "GOOGLE_API_KEY": "fake-key",
    "GCP_PROJECT_ID": "fake-project",
    "LANGFUSE_PUBLIC_KEY": "",  # 空字串 = 關掉 Langfuse
    "LANGFUSE_SECRET_KEY": "",
})

import pytest  # noqa: E402
from _fakes import FakeBigQuery, NoRealCalls, ScriptedLLM  # noqa: E402

from ga_analysis_agent import nodes, tools  # noqa: E402


@pytest.fixture
def llm(monkeypatch):
    """用法：fake = llm([sql("SELECT 1"), answer("好了")])"""

    def make(script):
        fake = ScriptedLLM(script)
        monkeypatch.setattr(nodes, "llm", fake)
        return fake

    return make


@pytest.fixture
def bq(monkeypatch):
    fake = FakeBigQuery()
    monkeypatch.setattr(nodes, "dry_run", fake.dry_run)
    monkeypatch.setattr(tools.bigquery, "Client", fake.client)
    return fake


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """每個測試開始前：真的 LLM、BigQuery 一碰就報錯；重試不用真的等。"""
    monkeypatch.setattr(nodes, "llm", NoRealCalls("LLM"))
    monkeypatch.setattr(nodes, "dry_run", NoRealCalls("BigQuery dry run"))
    monkeypatch.setattr(tools.bigquery, "Client", NoRealCalls("BigQuery"))
    monkeypatch.setattr(nodes.time, "sleep", lambda seconds: None)

