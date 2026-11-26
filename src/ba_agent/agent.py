"""Agent 對外的入口。

- new_thread_id()：開一段新對話
- run(question, thread_id)：在某段對話裡問一個問題
- clear(thread_id)：刪掉某段對話的記憶

__main__.py（命令列）、之後的 API、MCP 都只呼叫這幾個函式，
不用知道裡面是一張什麼樣的圖。
"""

import logging
import os
import time
import uuid

from langchain_core.messages import HumanMessage
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from langgraph.checkpoint.memory import InMemorySaver

from ba_agent.graph import build_graph

log = logging.getLogger(__name__)

# 記憶存在「這個程式的記憶體」裡：程式一結束就全部消失
# （之後想重開程式還記得，可以換成存到檔案的 SqliteSaver）
checkpointer = InMemorySaver()
graph = build_graph(checkpointer)


def _langfuse_enabled() -> bool:
    return bool(os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"))


def new_thread_id() -> str:
    """產生一個新的 thread_id = 一段全新的對話。"""
    return uuid.uuid4().hex[:8]


def run(question: str, thread_id: str) -> str:
    """在 thread_id 這段對話裡問一個問題。同一個 thread_id 會記得之前的問答。"""
    callbacks = [CallbackHandler()] if _langfuse_enabled() else []
    log.debug("新問題（對話 %s）：%s", thread_id, question)
    start = time.monotonic()

    final_state = graph.invoke(
        {"messages": [HumanMessage(question)]},  # 只放「新的」問題，舊的由 checkpointer 補上
        config={
            "configurable": {"thread_id": thread_id},  # checkpointer 靠這個找到是哪段對話
            "callbacks": callbacks,
            "metadata": {"langfuse_session_id": thread_id},  # Langfuse 會把同一段對話的 trace 歸在一起
        },
    )

    if callbacks:
        get_client().flush()  # 把 trace 送出去

    log.info("完成，總共 %.1f 秒", time.monotonic() - start)
    return final_state["messages"][-1].text


def clear(thread_id: str) -> None:
    """從 checkpointer 刪掉這段對話的記憶（規格 F2：清空）。"""
    checkpointer.delete_thread(thread_id)
