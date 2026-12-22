"""SQL 關卡（check_sql）：只有單一條 SELECT、dry run 成功、沒超過門檻的 SQL 才能執行。"""

import pytest
from _fakes import GB, calls, sql
from langchain_core.messages import HumanMessage, ToolMessage

from ga_analysis_agent import nodes

# ---------- 第 1 關：本機解析，是不是單一條 SELECT ----------

@pytest.mark.parametrize("query", [
    "SELECT 1",
    "WITH a AS (SELECT 1 AS x) SELECT x FROM a",
    "SELECT 1 UNION ALL SELECT 2",
    "SELECT 'delete' AS word",  # 字串裡有 delete 這個字，不能誤擋
])
def test_select_queries_pass(query):
    """查詢語句可以通過。"""
    assert nodes._not_select_reason(query) is None


@pytest.mark.parametrize("query, reason", [
    ("DELETE FROM t WHERE true", "DELETE"),
    ("UPDATE t SET a = 1 WHERE true", "UPDATE"),
    ("DROP TABLE t", "DROP"),
    ("INSERT INTO t VALUES (1)", "INSERT"),
    ("SELECT 1; DROP TABLE t", "2 條"),  # SELECT 開頭，後面偷接一條
    ("SELECT * FROM (", "看不懂"),
])
def test_non_single_select_is_blocked(query, reason):
    """不是單一條查詢就擋下。"""
    assert reason in nodes._not_select_reason(query)


# ---------- check_sql 節點（不需要暫停的情況） ----------

def state_with(message):
    return {"messages": [HumanMessage("問題"), message]}


def test_delete_blocked_locally_without_bigquery(bq):
    """DELETE，在本機就擋下，不會送到BigQuery。"""
    result = nodes.check_sql_node(state_with(sql("DELETE FROM t WHERE true")))

    assert bq.dry_runs == []  # 根本沒有送出去
    assert result["sql_check"]["result"] == "blocked"
    assert "只能執行單一條 SELECT" in result["messages"][0].content


def test_dry_run_error_is_passed_to_llm(bq):
    """dry run 失敗，把錯誤原因交給 LLM。"""
    bq.plan("usr", error="Unrecognized name: usr at [1:8]")

    result = nodes.check_sql_node(state_with(sql("SELECT usr FROM t")))

    assert result["sql_check"]["result"] == "blocked"
    message = result["messages"][0].content
    assert "Unrecognized name: usr" in message
    assert "googleapis.com" not in message  # 網址、專案 ID 這些雜訊不送給 LLM


def test_dry_run_non_select_is_blocked(bq):
    """dry run 回報不是 SELECT，也擋下。"""
    bq.plan("sneaky", kind="DELETE")  # 萬一第 1 關漏掉，BigQuery 的判斷是最後一道防線

    result = nodes.check_sql_node(state_with(sql("SELECT sneaky FROM t")))

    assert result["sql_check"]["result"] == "blocked"
    assert "DELETE" in result["messages"][0].content


def test_under_threshold_passes_without_messages(bq):
    """沒超過門檻，不加訊息，直接放行。"""
    result = nodes.check_sql_node(state_with(sql("SELECT 1")))

    assert "messages" not in result  # 沒有新訊息 → after_check 會送去 tools 執行
    assert result["sql_check"]["result"] == "under_threshold"


def test_one_blocked_in_batch_replies_to_all(bq):
    """同一批有一條被擋，每個呼叫都要回覆。"""
    message = calls(("run_sql", {"sql": "SELECT 1"}), ("run_sql", {"sql": "DELETE FROM t WHERE true"}))

    result = nodes.check_sql_node(state_with(message))

    replies = {m.tool_call_id: m.content for m in result["messages"]}
    assert set(replies) == {"call_1", "call_2"}  # 少回一個，LLM API 會回 400
    assert "同一批的其他 SQL 沒通過" in replies["call_1"]
    assert "只能執行單一條 SELECT" in replies["call_2"]


def test_batch_bytes_are_summed_for_threshold(bq, monkeypatch):
    """掃描量是整批加總後跟門檻比。"""
    bq.plan("big", gb=1.5)  # 每條 1.5 GB，單獨看都沒超過 2 GB
    asked = []
    monkeypatch.setattr(nodes, "interrupt", lambda request: asked.append(request) or True)
    message = calls(("run_sql", {"sql": "SELECT big_a"}), ("run_sql", {"sql": "SELECT big_b"}))

    result = nodes.check_sql_node(state_with(message))

    assert len(asked) == 1  # 加起來 3 GB，要問使用者
    assert asked[0]["total_bytes"] == 2 * int(1.5 * GB)
    assert result["sql_check"]["result"] == "approved_by_user"


def test_user_rejects_llm_is_asked_to_rewrite(bq, monkeypatch):
    """使用者不同意，回覆LLM請它改寫。"""
    bq.plan("big", gb=3)
    monkeypatch.setattr(nodes, "interrupt", lambda request: False)

    result = nodes.check_sql_node(state_with(sql("SELECT big")))

    assert result["sql_check"]["result"] == "rejected_by_user"
    assert isinstance(result["messages"][0], ToolMessage)
    assert "使用者不同意執行" in result["messages"][0].content
