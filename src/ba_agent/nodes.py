"""節點和 router。

節點 = 普通的 Python 函式：讀 state，回傳「要更新的欄位」。
"""

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import SystemMessage, ToolMessage
from langgraph.graph import END

from ba_agent import config
from ba_agent.prompts import SYSTEM_PROMPT
from ba_agent.state import State
from ba_agent.tools import TOOLS

# bind_tools：把工具說明書附在每一次請求上，LLM 才知道有哪些工具可以用
llm = ChatAnthropic(model=config.MODEL, max_tokens=16000).bind_tools(TOOLS)
TOOLS_BY_NAME = {t.name: t for t in TOOLS}


def llm_node(state: State) -> dict:
    """把 system prompt + 目前的對話紀錄丟給 LLM，看它要回答還是要用工具。"""
    messages = [SystemMessage(SYSTEM_PROMPT)] + state["messages"]
    response = llm.invoke(messages)
    return {"messages": [response]}  # add_messages 會把它接在對話紀錄後面


def tools_node(state: State) -> dict:
    """執行 LLM 指定的工具，把結果包成 ToolMessage 回報給 LLM。"""
    last = state["messages"][-1]
    results = []
    for call in last.tool_calls:  # LangChain 已經幫你把 arguments 解析成 dict
        output = TOOLS_BY_NAME[call["name"]].invoke(call["args"])
        # tool_call_id 讓 LLM 知道這個結果對應哪一次呼叫（第 2 章 2.2）
        results.append(ToolMessage(content=output, tool_call_id=call["id"]))
    return {"messages": results}


def route(state: State) -> str:
    """唯一的判斷：LLM 剛剛有沒有要求用工具？"""
    last = state["messages"][-1]
    return "tools" if last.tool_calls else END
