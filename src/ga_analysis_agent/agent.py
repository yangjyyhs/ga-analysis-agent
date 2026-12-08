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
from collections.abc import Callable

from langchain_core.messages import HumanMessage
from langfuse import get_client
from langfuse.langchain import CallbackHandler
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from ga_analysis_agent.graph import build_graph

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


def run(question: str, thread_id: str, approve: Callable[[dict], bool] | None = None) -> str:
    """在 thread_id 這段對話裡問一個問題。同一個 thread_id 會記得之前的問答。

    approve：圖在中途暫停（interrupt）、需要使用者決定時呼叫，例如查詢超過 2GB。
             會收到要問的內容（dict），回傳 True = 同意、False = 不同意。
             沒給的話一律當作不同意，比較安全。
    """
    callbacks = [CallbackHandler()] if _langfuse_enabled() else []
    config = {
        "configurable": {"thread_id": thread_id},  # checkpointer 靠這個找到是哪段對話
        "callbacks": callbacks,
        "metadata": {"langfuse_session_id": thread_id},  # Langfuse 會把同一段對話的 trace 歸在一起
    }
    log.debug("新問題（對話 %s）：%s", thread_id, question)
    start = time.monotonic()
    before = graph.get_state(config).config  # 問這一題之前的存檔點

    try:
        # 只放「新的」問題，舊的由 checkpointer 補上
        result = graph.invoke({"messages": [HumanMessage(question)]}, config=config)

        # 圖暫停了（某個節點呼叫了 interrupt()）：問使用者，再用 Command(resume=答案) 從暫停的地方接著跑
        while result.get("__interrupt__"):
            request = result["__interrupt__"][0].value
            answer = approve(request) if approve else False
            log.debug("暫停詢問：%s → 使用者回答：%s", request.get("type"), answer)
            result = graph.invoke(Command(resume=answer), config=config)
    except BaseException:
        # BaseException：LLM 一直失敗（Exception）和使用者按 Ctrl+C（KeyboardInterrupt）都要撤回
        _undo_turn(config, before)
        raise
    finally:
        if callbacks:
            get_client().flush()  # 把 trace 送出去（失敗的也要，才查得到原因）

    log.info("完成，總共 %.1f 秒", time.monotonic() - start)
    return result["messages"][-1].text


def _undo_turn(config: dict, before: dict) -> None:
    """這一題沒有完成：回到問這一題之前的存檔點（checkpoint），這一題就像沒有問過。

    不撤回的話會留下：
    - 沒有回答的問題：下一題 LLM 會看到它，以為還要回答
    - 呼叫了工具、卻沒有結果的 AIMessage（暫停詢問或執行工具時按 Ctrl+C）：下一題送出時 LLM API 會回 400
    - 停在 check_sql 等使用者回答的暫停狀態

    as_node="__copy__"：把那個存檔點複製一份，成為這段對話最新的狀態。
    這是對話的第一題（之前沒有存檔點）的話，整段對話刪掉就好。
    """
    if before["configurable"].get("checkpoint_id"):
        graph.update_state(before, None, as_node="__copy__")
    else:
        checkpointer.delete_thread(config["configurable"]["thread_id"])
    log.info("這一題沒有完成，對話回到問這一題之前")


def clear(thread_id: str) -> None:
    """從 checkpointer 刪掉這段對話的記憶（規格 F2：清空）。"""
    checkpointer.delete_thread(thread_id)
