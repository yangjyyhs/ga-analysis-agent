"""節點和 router。

節點 = 普通的 Python 函式：讀 state，回傳「要更新的欄位」。
"""

import logging
import time
from typing import Literal

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import SystemMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END
from langgraph.types import Command, interrupt

from ga_analysis_agent import config, errors
from ga_analysis_agent.prompts import SYSTEM_PROMPT
from ga_analysis_agent.state import State
from ga_analysis_agent.tools import TOOLS, estimate_bytes

log = logging.getLogger(__name__)


def _make_llm():
    """依 .env 的 GA_AGENT_PROVIDER 選擇 LLM。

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


# 會執行 SQL 的工具：要先過 check_cost 關卡（dry run 估算掃描量）才能執行。
# 之後新增的工具預設不在這裡，直接去 tools 執行。
SQL_TOOLS = {"run_sql"}


def check_cost_node(state: State) -> Command[Literal["tools", "llm"]]:
    """執行 SQL 之前的關卡：先用 dry run 估算掃描量，超過門檻就暫停問使用者。

    這是「節點」不是「工具」：LLM 要執行 SQL 一定得經過這裡，沒辦法跳過（SPEC F3）。

    回傳 Command：同時決定「要不要更新 State」和「下一步去哪」，所以不需要另外的 route 函式。
    回傳型別的 Literal["tools", "llm"] 一定要寫：LangGraph 和 Studio 靠它知道可能去哪些 node、畫出虛線。

    - 沒超過門檻（或 SQL 有錯、dry run 失敗）→ 去 tools 照常執行
      （SQL 有錯的話，run_sql 會把錯誤交給 LLM 修正）
    - 超過門檻 → interrupt() 暫停整張圖，等使用者回答
        * 同意 → 去 tools 執行
        * 不同意 → 幫每個工具呼叫加一則 ToolMessage 說明原因，回到 llm 讓它改寫或說明

    注意：使用者回答後，LangGraph 會「從頭重跑這個節點」，這次 interrupt() 直接回傳答案。
    所以 dry run 會跑兩次；dry run 不收費，沒關係。
    """
    last = state["messages"][-1]
    sql_calls = [c for c in last.tool_calls if c["name"] in SQL_TOOLS]

    estimates = []
    for call in sql_calls:
        try:
            estimates.append((call, estimate_bytes(call["args"]["sql"])))
        except Exception as e:
            log.info("dry run 失敗，交給 run_sql 回報錯誤給 LLM：%s", str(e)[:200])

    total = sum(b for _, b in estimates)
    threshold = config.APPROVAL_THRESHOLD_BYTES
    log.info("dry run 預估掃描 %s（門檻 %s）", config.format_bytes(total), config.format_bytes(threshold))
    if total <= threshold:
        return Command(goto="tools")  # 不更新 State，直接去執行

    cost = total / config.TIB * config.BQ_PRICE_PER_TIB_USD
    # 暫停：把要問的內容交出去；使用者回答後，interrupt() 會回傳那個答案
    approved = interrupt({
        "type": "approve_query",
        "total_bytes": total,
        "threshold_bytes": threshold,
        "cost_usd": cost,
        "free_tib_per_month": config.BQ_FREE_TIB_PER_MONTH,
        "sql": [c["args"]["sql"] for c, _ in estimates],
    })

    if approved:
        log.info("使用者同意執行（預估 %s，US$%.4f）", config.format_bytes(total), cost)
        return Command(goto="tools")

    log.info("使用者不同意執行（預估 %s）", config.format_bytes(total))
    reason = (
        f"使用者不同意執行：這次查詢預估掃描 {config.format_bytes(total)}，超過 {config.format_bytes(threshold)} 的門檻。"
        "請改寫成掃描量更小的查詢（例如縮短日期範圍、只選需要的欄位），或向使用者說明為什麼需要這麼大的掃描量。"
    )
    # 每個工具呼叫都要有對應的 ToolMessage，LLM API 才不會報錯
    return Command(
        update={"messages": [ToolMessage(content=reason, tool_call_id=c["id"]) for c in last.tool_calls]},
        goto="llm",  # 更新 State 的同時，決定回到 llm
    )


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
    """LLM 回覆後要走哪裡（掛在 llm 的條件邊上，所以圖上是 3 條虛線，不是方格）：

    - 沒有要用工具      → END，直接回答使用者
    - 有用到 SQL 工具   → check_cost，先估算掃描量
    - 其他工具          → tools，直接執行
    """
    last = state["messages"][-1]
    if not last.tool_calls:
        return END
    if any(c["name"] in SQL_TOOLS for c in last.tool_calls):
        return "check_cost"
    return "tools" 