"""節點和 router。

節點 = 普通的 Python 函式：讀 state，回傳「要更新的欄位」。
"""

import logging
import time

import sqlglot
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import SystemMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END
from langgraph.types import interrupt
from sqlglot import exp

from ga_analysis_agent import config, errors
from ga_analysis_agent.prompts import SYSTEM_PROMPT
from ga_analysis_agent.state import State
from ga_analysis_agent.tools import TOOLS, dry_run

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


# 會執行 SQL 的工具：要先過 check_sql 關卡（dry run 檢查只能是 SELECT、估算掃描量）才能執行。
# 之後新增的工具預設不在這裡，直接去 tools 執行。
SQL_TOOLS = {"run_sql"}


def _bq_error_reason(e: Exception) -> str:
    """BigQuery 錯誤只留「原因」那一句，例如 "Unrecognized name: usr at [1:8]"。

    str(e) 會帶著 API 網址、專案 ID、Job ID，LLM 不好讀，也沒必要把專案 ID 送給 LLM。
    """
    errors = getattr(e, "errors", None) or []
    if errors and isinstance(errors[0], dict) and errors[0].get("message"):
        return errors[0]["message"]
    return str(e)


def _not_select_reason(sql: str) -> str | None:
    """在本機解析 SQL，確認是「單一條查詢」；是就回 None，不是就回原因。

    不用送到 BigQuery，所以不管 BigQuery 那邊的權限怎麼設，這一關都由我們自己的程式把關。
    用解析而不是比對關鍵字：SELECT 'delete' 這種字串裡的字不會誤判。
    exp.Query 包含 SELECT、WITH … SELECT、UNION。
    """
    try:
        statements = [s for s in sqlglot.parse(sql, read="bigquery") if s is not None]
    except sqlglot.errors.ParseError:
        return "看不懂這條 SQL"
    if len(statements) != 1:
        return f"一次送了 {len(statements)} 條語句"
    if not isinstance(statements[0], exp.Query):
        return f"這條 SQL 的類型是 {statements[0].key.upper()}"
    return None


def _reply_to_all(last, replies: dict[str, str], default: str) -> list[ToolMessage]:
    """幫 LLM 的每一個工具呼叫都回一則 ToolMessage（LLM API 規定一個都不能少）。

    replies：{tool_call_id: 要回的內容}；沒有在裡面的呼叫，回 default。
    """
    return [
        ToolMessage(content=replies.get(c["id"], default), tool_call_id=c["id"])
        for c in last.tool_calls
    ]


def check_sql_node(state: State) -> dict:
    """執行 SQL 之前的關卡：先用 dry run 檢查每一條 SQL，再看掃描量要不要問使用者。

    這是「節點」不是「工具」：LLM 要執行 SQL 一定得經過這裡，沒辦法跳過（SPEC F3）。

    每個出口都會寫入 State 的 sql_check，記錄這次的檢查結果（在 Langfuse / Studio 看得到）。
    下一步去哪由 after_check 決定：
    - 只寫 sql_check（沒加訊息）→ 最後一則還是 LLM 的工具呼叫 → after_check 送去 tools 執行
    - 回傳 ToolMessage（擋下或使用者拒絕）→ after_check 送回 llm

    只有「是單一條 SELECT」而且「dry run 成功」的 SQL 才會被執行：
    1. 本機解析不是單一條 SELECT（DELETE、多條語句…）→ 回 ToolMessage：只能 SELECT，不送到 BigQuery
    2. dry run 失敗（SQL 寫錯、沒有權限…）→ 回 ToolMessage：錯誤原因，讓 llm 修正
       dry run 回報的類型不是 SELECT → 也擋下（備援）
    3. 都通過 → 看掃描量
       - 沒超過門檻 → 照常執行
       - 超過門檻 → interrupt() 暫停問使用者：同意 → 執行；不同意 → 回 ToolMessage 讓 llm 改寫或說明

    注意：使用者回答後，LangGraph 會「從頭重跑這個節點」，這次 interrupt() 直接回傳答案。
    所以 dry run 會跑兩次；dry run 不收費，沒關係。
    """
    last = state["messages"][-1]
    sql_calls = [c for c in last.tool_calls if c["name"] in SQL_TOOLS]

    # --- 第 1、2 關：每條 SQL 都要是單一條 SELECT，而且 dry run 成功 ---
    problems = {}  # {tool_call_id: 回給 LLM 的說明}
    estimates = []  # [(工具呼叫, 預估 bytes)]
    for call in sql_calls:
        # 第 1 關：本機解析，不是單一條 SELECT 就擋下，根本不送到 BigQuery
        reason = _not_select_reason(call["args"]["sql"])
        if reason:
            log.warning("擋下非 SELECT 的 SQL（%s）：%s", reason, call["args"]["sql"][:200])
            problems[call["id"]] = (
                f"已擋下，沒有執行：只能執行單一條 SELECT 查詢，{reason}。"
                "不能修改或刪除資料，也不能一次送多條語句。請改寫成一條 SELECT，或向使用者說明無法執行。"
            )
            continue
        # 第 2 關：dry run（SQL 寫錯、欄位不存在…會在這裡發現）
        try:
            nbytes, statement_type = dry_run(call["args"]["sql"])
        except Exception as e:
            reason = _bq_error_reason(e)
            log.info("dry run 失敗，不執行，錯誤交給 LLM 修正：%s", reason[:200])
            problems[call["id"]] = f"SQL 檢查失敗，沒有執行：{reason[:500]}\n請修正後再試（只能執行 SELECT 查詢）。"
            continue
        # 備援：BigQuery 回報的類型也要是 SELECT（萬一第 1 關的解析漏掉）
        if statement_type != "SELECT":
            log.warning("dry run 發現非 SELECT 的 SQL（%s）：%s", statement_type, call["args"]["sql"][:200])
            problems[call["id"]] = (
                f"已擋下：只能執行單一條 SELECT 查詢，這條 SQL 的類型是 {statement_type}。"
                "不能修改或刪除資料，也不能一次送多條語句。請改寫成一條 SELECT，或向使用者說明無法執行。"
            )
            continue
        estimates.append((call, nbytes))

    if problems:
        default = "沒有執行：同一批的其他 SQL 沒通過檢查，請一起修正後再送出。"
        return {
            "messages": _reply_to_all(last, problems, default),
            "sql_check": {"result": "blocked", "reasons": list(problems.values())},
        }

    # --- 第 3 關：掃描量 ---
    total = sum(b for _, b in estimates)
    threshold = config.APPROVAL_THRESHOLD_BYTES
    log.info("dry run 預估掃描 %s（門檻 %s）", config.format_bytes(total), config.format_bytes(threshold))
    summary = {"estimated": config.format_bytes(total), "threshold": config.format_bytes(threshold)}
    if total <= threshold:
        # 沒加訊息，after_check 會送去 tools 執行
        return {"sql_check": {"result": "under_threshold", **summary}}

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
        return {"sql_check": {"result": "approved_by_user", **summary}}

    log.info("使用者不同意執行（預估 %s）", config.format_bytes(total))
    reason = (
        f"使用者不同意執行：這次查詢預估掃描 {config.format_bytes(total)}，超過 {config.format_bytes(threshold)} 的門檻。"
        "請改寫成掃描量更小的查詢（例如縮短日期範圍、只選需要的欄位），或向使用者說明為什麼需要這麼大的掃描量。"
    )
    return {
        "messages": _reply_to_all(last, {}, reason),
        "sql_check": {"result": "rejected_by_user", **summary},
    }


def after_check(state: State) -> str:
    """check_sql 之後走哪裡：它回了 ToolMessage（被擋下或使用者拒絕）就回 llm，否則去 tools 執行。"""
    return "llm" if isinstance(state["messages"][-1], ToolMessage) else "tools"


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
    - 有用到 SQL 工具   → check_sql，先檢查 SQL 類型和掃描量
    - 其他工具          → tools，直接執行
    """
    last = state["messages"][-1]
    if not last.tool_calls:
        return END
    if any(c["name"] in SQL_TOOLS for c in last.tool_calls):
        return "check_sql"
    return "tools" 