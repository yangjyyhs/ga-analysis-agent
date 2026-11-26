"""節點和 router。

節點 = 普通的 Python 函式：讀 state，回傳「要更新的欄位」。
"""

import logging
import time

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import SystemMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END

from ba_agent import config, errors
from ba_agent.prompts import SYSTEM_PROMPT
from ba_agent.state import State
from ba_agent.tools import TOOLS

log = logging.getLogger(__name__)


def _make_llm():
    """依 .env 的 BA_AGENT_PROVIDER 選擇 LLM。

    換供應商只需要換這裡：兩者都是 LangChain 的聊天模型，
    回傳的都是 AIMessage、都支援 bind_tools，所以其他檔案完全不用改。
    """
    # max_retries=0：關掉套件內建的「安靜重試」，改由下面的 _invoke_with_retry 自己重試，
    # 每次重試都會寫 log，使用者才看得到發生什麼事
    opts = {"max_retries": 0, "timeout": config.LLM_TIMEOUT_SECONDS}

    if config.PROVIDER == "gemini":
        # 金鑰從環境變數 GOOGLE_API_KEY 讀取
        return ChatGoogleGenerativeAI(model=config.MODEL, **opts)
    return ChatAnthropic(model=config.MODEL, max_tokens=16000, **opts)


# bind_tools：把工具說明書附在每一次請求上，LLM 才知道有哪些工具可以用
llm = _make_llm().bind_tools(TOOLS)
TOOLS_BY_NAME = {t.name: t for t in TOOLS}


def _invoke_with_retry(messages):
    """呼叫 LLM；失敗就等一下再試，最多重試 config.LLM_MAX_RETRIES 次。

    每次失敗都會把「原因 + 建議」寫進 log（errors.explain），
    完整的原始錯誤也會留在 log，聊天畫面不顯示這些細節。
    """
    attempts = config.LLM_MAX_RETRIES + 1
    for attempt in range(1, attempts + 1):
        log.info("呼叫 %s（第 %d/%d 次）…", config.MODEL, attempt, attempts)
        start = time.monotonic()
        try:
            return llm.invoke(messages)
        except Exception as e:
            elapsed = time.monotonic() - start
            info = errors.explain(e)
            log.debug("呼叫 %s 的完整錯誤：%r", config.MODEL, e)

            if attempt == attempts or not info.retryable:
                log.error(
                    "呼叫 %s 失敗，放棄（第 %d/%d 次，%.0f 秒）\n"
                    "    錯誤類型：%s\n"
                    "    原因：%s\n"
                    "    建議：%s\n"
                    "    原始訊息：%s",
                    config.MODEL, attempt, attempts, elapsed,
                    info.category, info.reason, info.advice, errors.summary(e),
                )
                raise

            wait = 2**attempt  # 2 秒、4 秒…越等越久，給服務端恢復的時間
            log.warning(
                "呼叫失敗（第 %d/%d 次，%.0f 秒）：%s，%d 秒後重試 —— %s",
                attempt, attempts, elapsed, info.category, wait, errors.summary(e),
            )
            time.sleep(wait)


def llm_node(state: State) -> dict:
    """把 system prompt + 目前的對話紀錄丟給 LLM，看它要回答還是要用工具。"""
    messages = [SystemMessage(SYSTEM_PROMPT)] + state["messages"]
    start = time.monotonic()
    response = _invoke_with_retry(messages)

    usage = response.usage_metadata or {}
    tokens = f"，tokens 輸入 {usage.get('input_tokens', '?')} / 輸出 {usage.get('output_tokens', '?')}"
    if response.tool_calls:
        names = ", ".join(c["name"] for c in response.tool_calls)
        log.info("LLM 決定使用工具：%s（%.1f 秒%s）", names, time.monotonic() - start, tokens)
    else:
        log.info("LLM 寫好回答了（%.1f 秒%s）", time.monotonic() - start, tokens)
    return {"messages": [response]}  # add_messages 會把它接在對話紀錄後面


def tools_node(state: State) -> dict:
    """執行 LLM 指定的工具，把結果包成 ToolMessage 回報給 LLM。"""
    last = state["messages"][-1]
    results = []
    for call in last.tool_calls:  # LangChain 已經幫你把 arguments 解析成 dict
        log.debug("執行工具 %s，完整參數：%s", call["name"], call["args"])
        output = TOOLS_BY_NAME[call["name"]].invoke(call["args"])
        # tool_call_id 讓 LLM 知道這個結果對應哪一次呼叫（第 2 章 2.2）
        results.append(ToolMessage(content=output, tool_call_id=call["id"]))
    return {"messages": results}


def route(state: State) -> str:
    """唯一的判斷：LLM 剛剛有沒有要求用工具？"""
    last = state["messages"][-1]
    return "tools" if last.tool_calls else END
