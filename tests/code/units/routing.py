"""路由和工具執行：LLM 回覆後走哪裡、check_sql 之後走哪裡、工具結果有沒有對上呼叫。"""

from _fakes import answer, calls, sql
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.graph import END

from ga_analysis_agent import nodes


def state_with(*messages):
    return {"messages": [HumanMessage("問題"), *messages]}


# ---------- route：LLM 回覆後 ----------

def test_no_tool_call_ends():
    """沒有要用工具，結束。"""
    assert nodes.route(state_with(answer("答案"))) == END


def test_run_sql_goes_to_check():
    """要執行SQL，先去檢查。"""
    assert nodes.route(state_with(sql("SELECT 1"))) == "check_sql"


def test_other_tools_run_directly():
    """其他工具，直接執行。"""
    assert nodes.route(state_with(calls(("load_skill", {"name": "purchase-funnel"})))) == "tools"


def test_sql_with_other_tools_still_checked():
    """SQL和其他工具一起出現，還是要先檢查。"""
    message = calls(("load_skill", {"name": "purchase-funnel"}), ("run_sql", {"sql": "SELECT 1"}))
    assert nodes.route(state_with(message)) == "check_sql"


# ---------- after_check：check_sql 之後 ----------

def test_blocked_check_goes_back_to_llm():
    """檢查回了訊息，代表被擋下，回LLM。"""
    blocked = ToolMessage("已擋下", tool_call_id="call_1")
    assert nodes.after_check(state_with(sql("DELETE FROM t"), blocked)) == "llm"


def test_passed_check_goes_to_tools():
    """檢查沒回訊息，代表通過，去執行。"""
    assert nodes.after_check(state_with(sql("SELECT 1"))) == "tools"


# ---------- _reply_to_all：每個呼叫都要回覆 ----------

def test_every_tool_call_gets_a_reply():
    """每個工具呼叫都有一則回覆。"""
    message = calls(("run_sql", {"sql": "a"}), ("run_sql", {"sql": "b"}), ("load_skill", {"name": "c"}))

    replies = nodes._reply_to_all(message, {"call_2": "特別的回覆"}, "預設回覆")

    assert [r.tool_call_id for r in replies] == ["call_1", "call_2", "call_3"]
    assert [r.content for r in replies] == ["預設回覆", "特別的回覆", "預設回覆"]


# ---------- tools_node ----------

def test_tool_results_match_call_ids():
    """執行每個工具，結果對上呼叫的id。"""
    message = calls(
        ("load_skill", {"name": "purchase-funnel"}),
        ("read_reference", {"name": "metrics.md"}),
    )

    result = nodes.tools_node(state_with(message))

    replies = result["messages"]
    assert [r.tool_call_id for r in replies] == ["call_1", "call_2"]
    assert "漏斗" in replies[0].content
    assert "指標" in replies[1].content


def test_run_sql_returns_first_rows_and_total(bq):
    """run_sql 回傳前幾筆和總筆數。"""
    bq.rows = [{"users": n} for n in range(30)]

    result = nodes.tools_node(state_with(sql("SELECT users FROM t")))

    content = result["messages"][0].content
    assert content.startswith("共 30 筆，前 20 筆")  # 只給 LLM 看 20 筆，避免塞爆上下文
    assert bq.executed == ["SELECT users FROM t"]
