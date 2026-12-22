"""整張圖跑起來：每個情境都檢查「經過哪些節點」和「最後的結果」。

LLM 照劇本回答（ScriptedLLM），BigQuery 是假的（FakeBigQuery），所以只測我們的程式怎麼把各部分接起來。
"""

import uuid

import pytest
from _fakes import answer, calls, sql
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from ga_analysis_agent import agent, tools
from ga_analysis_agent.graph import build_graph


class Run:
    """跑一次圖，記下經過的節點。"""

    def __init__(self):
        self.graph = build_graph(InMemorySaver())
        self.config = {"configurable": {"thread_id": uuid.uuid4().hex}}
        self.path = []
        self.interrupts = []

    def ask(self, question):
        return self._stream({"messages": [HumanMessage(question)]})

    def resume(self, answer_):
        return self._stream(Command(resume=answer_))

    def _stream(self, graph_input):
        for update in self.graph.stream(graph_input, self.config, stream_mode="updates"):
            for node, value in update.items():
                if node == "__interrupt__":
                    self.interrupts.append(value[0].value)
                else:
                    self.path.append(node)
        return self

    @property
    def state(self):
        return self.graph.get_state(self.config).values

    @property
    def paused(self):
        return bool(self.graph.get_state(self.config).next)


def tool_results(messages):
    return [m for m in messages if isinstance(m, ToolMessage)]


# ---------- 1. 直接回答 ----------

def test_answers_directly_without_tools(llm):
    """不用工具，直接回答。"""
    fake = llm([answer("11 月有 79,421 位使用者")])

    run = Run().ask("你好")

    assert run.path == ["llm"]
    assert fake.calls == 1
    assert run.state["messages"][-1].content == "11 月有 79,421 位使用者"


# ---------- 2. ReAct 迴圈 ----------

def test_react_loop_skill_reference_query_answer(llm, bq):
    """ReAct迴圈，載入Skill，讀Reference，查詢，回答。"""
    fake = llm([
        calls(("load_skill", {"name": "purchase-funnel"})),
        calls(("read_reference", {"name": "metrics.md"})),
        sql("SELECT users FROM t"),
        answer("流失最多的是加入購物車"),
    ])

    run = Run().ask("12 月購買流程哪一步流失最多？")

    assert run.path == ["llm", "tools", "llm", "tools", "llm", "check_sql", "tools", "llm"]
    assert bq.executed == ["SELECT users FROM t"]
    # 每次呼叫 LLM，都看得到前一步的工具結果
    last_seen = [received[-1] for received in fake.received[1:]]
    assert "漏斗" in last_seen[0].content  # 第 2 次：看到 SKILL.md
    assert "指標" in last_seen[1].content  # 第 3 次：看到 metrics.md
    assert "共 1 筆" in last_seen[2].content  # 第 4 次：看到查詢結果


# ---------- 3. 擋下 DELETE ----------

def test_delete_request_blocked_and_explained(llm, bq):
    """要求刪資料，在本機擋下，回LLM說明。"""
    fake = llm([sql("DELETE FROM t WHERE true"), answer("抱歉，我只能查詢資料")])

    run = Run().ask("幫我刪掉 11 月的資料")

    assert run.path == ["llm", "check_sql", "llm"]
    assert bq.dry_runs == [] and bq.executed == []  # 完全沒有送到 BigQuery
    assert run.state["sql_check"]["result"] == "blocked"
    assert "只能執行單一條 SELECT" in fake.received[1][-1].content


# ---------- 4. SQL 寫錯，自己修正 ----------

def test_bad_sql_fixed_by_llm_only_fix_runs(llm, bq):
    """SQL寫錯，LLM看到錯誤後修正，只執行修正後的。"""
    bq.plan("usr", error="Unrecognized name: usr")
    fake = llm([sql("SELECT usr FROM t"), sql("SELECT user_pseudo_id FROM t"), answer("好了")])

    run = Run().ask("有多少使用者？")

    assert run.path == ["llm", "check_sql", "llm", "check_sql", "tools", "llm"]
    assert "Unrecognized name: usr" in fake.received[1][-1].content
    assert bq.executed == ["SELECT user_pseudo_id FROM t"]


# ---------- 5、6. 超過 2 GB ----------

def test_over_threshold_pauses_and_runs_when_approved(llm, bq):
    """超過門檻，暫停問使用者，同意就執行。"""
    bq.plan("big", gb=3)
    llm([sql("SELECT big FROM t"), answer("好了")])

    run = Run().ask("三個月全部的事件")

    assert run.paused  # 停在 check_sql，還沒執行
    assert run.interrupts[0]["type"] == "approve_query"
    assert run.interrupts[0]["total_bytes"] == 3 * 1024**3
    assert bq.executed == []

    run.resume(True)

    assert not run.paused
    assert bq.executed == ["SELECT big FROM t"]
    assert run.state["sql_check"]["result"] == "approved_by_user"
    assert run.path == ["llm", "check_sql", "tools", "llm"]


def test_over_threshold_rejected_not_run_llm_told(llm, bq):
    """超過門檻，使用者不同意，不執行，LLM收到原因。"""
    bq.plan("big", gb=3)
    fake = llm([sql("SELECT big FROM t"), answer("那我縮小範圍")])

    run = Run().ask("三個月全部的事件").resume(False)

    assert bq.executed == []
    assert run.state["sql_check"]["result"] == "rejected_by_user"
    assert "使用者不同意執行" in fake.received[1][-1].content
    assert run.path == ["llm", "check_sql", "llm"]


# ---------- 7. 同一批有好有壞 ----------

def test_mixed_select_delete_batch_runs_neither(llm, bq):
    """同一批有SELECT也有DELETE，兩條都不執行，都有回覆。"""
    llm([
        calls(("run_sql", {"sql": "SELECT 1"}), ("run_sql", {"sql": "DELETE FROM t WHERE true"})),
        answer("只能查詢"),
    ])

    run = Run().ask("查一下再刪掉")

    assert bq.executed == []
    assert [m.tool_call_id for m in tool_results(run.state["messages"])] == ["call_1", "call_2"]


# ---------- 8. 多輪記憶 ----------

def test_same_thread_remembers_previous_turn(llm, monkeypatch):
    """同一段對話，第二題看得到第一題。"""
    fake = llm([answer("11 月有 79,421 位"), answer("比 12 月少")])
    thread = agent.new_thread_id()

    agent.run("11 月有多少使用者？", thread)
    agent.run("跟 12 月比呢？", thread)

    second_call = [m.content for m in fake.received[1]]
    assert "11 月有多少使用者？" in second_call
    assert "11 月有 79,421 位" in second_call


def test_cleared_thread_forgets_history(llm):
    """清除對話之後，就看不到之前的內容。"""
    fake = llm([answer("第一題的答案"), answer("新對話的答案")])
    thread = agent.new_thread_id()

    agent.run("第一題", thread)
    agent.clear(thread)
    agent.run("新問題", thread)

    assert "第一題" not in [m.content for m in fake.received[1]]


def test_separate_threads_are_isolated(llm):
    """不同對話，互相看不到。"""
    fake = llm([answer("A 的答案"), answer("B 的答案")])

    agent.run("A 的問題", agent.new_thread_id())
    agent.run("B 的問題", agent.new_thread_id())

    assert "A 的問題" not in [m.content for m in fake.received[1]]


# ---------- 9. agent.run() 的同意流程 ----------

@pytest.mark.parametrize("approve, executed", [
    (lambda request: True, True),
    (lambda request: False, False),
    (None, False),  # 沒有給 approve（例如測試、Studio）→ 一律當作不同意，比較安全
])
def test_run_uses_approve_for_big_queries(llm, bq, approve, executed):
    """run，用approve決定要不要執行大查詢。"""
    bq.plan("big", gb=3)
    llm([sql("SELECT big FROM t"), answer("好了")])

    reply = agent.run("三個月全部的事件", agent.new_thread_id(), approve=approve)

    assert reply == "好了"
    assert (bq.executed == ["SELECT big FROM t"]) is executed


def test_approve_receives_the_request(llm, bq):
    """approve收到要問使用者的內容。"""
    bq.plan("big", gb=3)
    llm([sql("SELECT big FROM t"), answer("好了")])
    asked = []

    agent.run("三個月全部的事件", agent.new_thread_id(), approve=lambda request: asked.append(request) or True)

    assert asked[0]["type"] == "approve_query"
    assert asked[0]["sql"] == ["SELECT big FROM t"]
    assert asked[0]["cost_usd"] > 0


# ---------- 10. LLM 暫時故障 ----------

class ApiError(Exception):
    def __init__(self, status_code):
        super().__init__(f"{status_code} error")
        self.status_code = status_code


def test_temporary_llm_failure_still_answers(llm):
    """LLM暫時故障，重試後使用者還是拿到答案。"""
    fake = llm([ApiError(503), answer("好了")])

    assert agent.run("11 月有多少使用者？", agent.new_thread_id()) == "好了"
    assert fake.calls == 2


# ---------- 11. 這一題沒完成：撤回這一題，對話回到問之前 ----------

def messages_of(thread):
    return agent.graph.get_state({"configurable": {"thread_id": thread}}).values.get("messages", [])


def test_llm_keeps_failing_leaves_no_unanswered_question(llm):
    """LLM一直失敗，對話紀錄不留下沒有回答的問題。"""
    llm([ApiError(503)] * 3)
    thread = agent.new_thread_id()

    with pytest.raises(ApiError):
        agent.run("11 月有多少使用者？", thread)

    assert messages_of(thread) == []


def test_failure_midway_undoes_turn_keeps_previous(llm, bq):
    """做到一半失敗，撤回整題，保留前一題，下一題正常。"""
    fake = llm([
        answer("第一題的答案"),
        calls(("load_skill", {"name": "purchase-funnel"})),  # 第二題：載入 Skill 之後 LLM 掛了
        *[ApiError(503)] * 3,
        answer("第三題的答案"),
    ])
    thread = agent.new_thread_id()
    agent.run("第一題", thread)

    with pytest.raises(ApiError):
        agent.run("第二題", thread)
    assert [m.content for m in messages_of(thread)] == ["第一題", "第一題的答案"]

    assert agent.run("第三題", thread) == "第三題的答案"
    assert [m.content for m in fake.received[-1][1:]] == ["第一題", "第一題的答案", "第三題"]


def test_ctrl_c_at_approval_leaves_no_orphan_tool_call(llm, bq):
    """問要不要執行時按CtrlC，撤回，不會留下沒有結果的工具呼叫。"""
    bq.plan("big", gb=3)
    fake = llm([sql("SELECT big FROM t"), answer("新問題的答案")])
    thread = agent.new_thread_id()

    def press_ctrl_c(request):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        agent.run("三個月全部的事件", thread, approve=press_ctrl_c)

    assert messages_of(thread) == []
    assert agent.run("新問題", thread) == "新問題的答案"
    assert [m.content for m in fake.received[-1][1:]] == ["新問題"]
    assert bq.executed == []


def test_ctrl_c_during_query_undoes_turn(llm, bq, monkeypatch):
    """查詢執行到一半按CtrlC，撤回，下一題正常。"""
    fake = llm([sql("SELECT 1"), answer("新問題的答案")])
    thread = agent.new_thread_id()

    def slow_query_interrupted(project=None):
        raise KeyboardInterrupt

    monkeypatch.setattr(tools.bigquery, "Client", slow_query_interrupted)

    with pytest.raises(KeyboardInterrupt):
        agent.run("有多少使用者？", thread)

    assert messages_of(thread) == []
    assert agent.run("新問題", thread) == "新問題的答案"
    assert len(fake.received[-1]) == 2  # system prompt + 新問題，沒有殘留的工具呼叫
