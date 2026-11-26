"""組裝圖。

    START → llm ──(要用工具)──→ tools ──┐
             ↑                         │
             └─────────────────────────┘
            llm ──(直接回答)──→ END

這就是第 2 章那個 while 迴圈，只是畫成圖：
- while True          → tools 做完接回 llm 的那條邊
- if not tool_calls   → route() 走向 END
"""

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import START, END, StateGraph

from ba_agent.nodes import llm_node, route, tools_node
from ba_agent.state import State


def build_graph(checkpointer: BaseCheckpointSaver | None = None):
    """組裝並編譯圖。

    checkpointer：負責「記憶」。有它的話，每次 invoke 結束時 State 會依 thread_id 存起來，
    下次用同一個 thread_id 呼叫時，會先把舊的 State 拿出來，再把新問題接在後面。
    """
    builder = StateGraph(State)
    builder.add_node("llm", llm_node)
    builder.add_node("tools", tools_node)

    builder.add_edge(START, "llm")
    builder.add_conditional_edges("llm", route, ["tools", END])
    builder.add_edge("tools", "llm")  # 工具做完 → 回到 LLM，讓它看結果再決定下一步

    return builder.compile(checkpointer=checkpointer)


# 給 LangGraph Studio（langgraph.json）用的版本。
# 不帶 checkpointer，因為 Studio 會自己提供記憶，帶了反而會衝突。
graph = build_graph()
