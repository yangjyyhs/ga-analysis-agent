"""組裝圖。

    START → llm ──(不用工具)──→ END
             │
             ├──(其他工具)──────────────────────────────────────→ tools ──→ llm
             │
             └──(要用 SQL)──→ check_sql ──(沒超過 / 使用者同意)──→ tools ──→ llm
                                  │
                                  └──(不是 SELECT、SQL 有錯，或使用者不同意)──→ llm

這就是 Agent 的基本迴圈（while + tool calls），只是畫成圖：
- while True          → tools 做完接回 llm 的那條邊
- if not tool_calls   → route() 走向 END
- check_sql           → 執行 SQL 前的關卡：dry run 檢查只能是 SELECT、估算掃描量，超過門檻就 interrupt() 問使用者（F3）
"""

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from ga_analysis_agent.nodes import (
    after_check,
    check_sql_node,
    llm_node,
    route,
    tools_node,
)
from ga_analysis_agent.state import State


def build_graph(checkpointer: BaseCheckpointSaver | None = None):
    """組裝並編譯圖。

    checkpointer：負責「記憶」。有它的話，每次 invoke 結束時 State 會依 thread_id 存起來，
    下次用同一個 thread_id 呼叫時，會先把舊的 State 拿出來，再把新問題接在後面。
    interrupt() 也需要它：暫停時的狀態要先存起來，使用者回答後才接得回去。
    """
    builder = StateGraph(State)
    builder.add_node("llm", llm_node)
    builder.add_node("check_sql", check_sql_node)
    builder.add_node("tools", tools_node)

    builder.add_edge(START, "llm")
    builder.add_conditional_edges("llm", route, ["check_sql", "tools", END])
    builder.add_conditional_edges("check_sql", after_check, ["tools", "llm"])
    builder.add_edge("tools", "llm")  # 工具做完 → 回到 LLM，讓它看結果再決定下一步

    return builder.compile(checkpointer=checkpointer)


# 給 LangGraph Studio（langgraph.json）用的版本。
# 不帶 checkpointer，因為 Studio 會自己提供記憶，帶了反而會衝突。
graph = build_graph()
