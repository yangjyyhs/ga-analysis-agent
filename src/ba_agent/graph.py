"""Agent 主流程（LangGraph）。

照書第 1 章的建議，第一版是「固定的工作流」，不是完全自主的 Agent：

    route_skills → retrieve → write_sql → run_sql ─┬→ review ─┬→ answer
                                ▲                   │          │
                                └── 失敗且未超過重試上限 ───────┘
                                    超過上限 → fail

- route_skills：漸進式披露，只看 Skill 簡介，決定要載入哪幾份全文（第 2 章）
- retrieve：從知識庫找指標定義、schema、範例 SQL（第 3 章 RAG）
- run_sql：執行層護欄 + 合理性檢查（第 1、4 章）
- review：提議者–審核者，審核者看不到撰寫者的推理（第 1 章）
- 重試上限：每種失敗都要有終止路徑（第 5 章）
"""

import json
import re

from langgraph.graph import END, START, StateGraph

from . import knowledge, prompts, skills
from .config import settings
from .guardrails import sanity_check
from .llm import complete
from .state import AgentState
from .tools.bigquery import QueryRejected, run_query

_SQL_BLOCK = re.compile(r"```sql\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def _trace(state: AgentState, message: str) -> list[str]:
    return state.get("trace", []) + [message]


def route_skills(state: AgentState) -> AgentState:
    reply = complete(
        prompts.ROUTER,
        f"可用的 Skill：\n{skills.index_text()}\n\n問題：{state['question']}",
        max_tokens=2000,
    )
    available = skills.load_skills()
    names = [n.strip() for n in reply.split(",") if n.strip() in available]
    return {
        "skill_names": names,
        "skills_text": skills.load_bodies(names),
        "attempts": 0,
        "status": "running",
        "trace": _trace(state, f"載入 Skill：{names or '無'}"),
    }


def retrieve(state: AgentState) -> AgentState:
    hits = knowledge.search(state["question"], k=6)
    return {
        "knowledge_text": knowledge.format_results(hits),
        "trace": _trace(state, f"知識庫命中：{[h.source for h in hits]}"),
    }


def write_sql(state: AgentState) -> AgentState:
    parts = [
        f"資料集：`{settings.dataset}`",
        f"# 相關知識\n{state.get('knowledge_text', '')}",
    ]
    if state.get("skills_text"):
        parts.append(f"# 做事手冊\n{state['skills_text']}")
    if state.get("feedback"):
        parts.append(f"# 上一次的 SQL\n```sql\n{state.get('sql', '')}\n```\n# 需要修正的問題\n{state['feedback']}")
    parts.append(f"# 問題\n{state['question']}")

    reply = complete(prompts.SQL_WRITER, "\n\n".join(parts))
    match = _SQL_BLOCK.search(reply)
    sql = (match.group(1) if match else reply).strip()
    return {"sql": sql, "trace": _trace(state, "產生 SQL")}


def execute(state: AgentState) -> AgentState:
    attempts = state.get("attempts", 0) + 1
    try:
        result = run_query(state["sql"])
    except QueryRejected as exc:
        return {"attempts": attempts, "feedback": f"護欄拒絕：{exc}", "trace": _trace(state, f"護欄拒絕：{exc}")}
    except Exception as exc:  # BigQuery 的語法錯誤、欄位不存在、超過掃描上限等
        return {"attempts": attempts, "feedback": f"BigQuery 錯誤：{exc}", "trace": _trace(state, "BigQuery 錯誤")}

    problem = sanity_check(result.columns, result.rows)
    if problem:
        return {"attempts": attempts, "feedback": problem, "trace": _trace(state, f"合理性檢查失敗：{problem}")}
    return {
        "attempts": attempts,
        "feedback": "",
        "result": result.to_dict(),
        "result_text": result.to_prompt(),
        "trace": _trace(state, f"查詢成功：{result.total_rows} 筆，掃描 {result.bytes_processed} bytes"),
    }


def review(state: AgentState) -> AgentState:
    reply = complete(
        prompts.REVIEWER,
        f"# 問題\n{state['question']}\n\n# 指標定義\n{state.get('knowledge_text', '')}\n\n"
        f"# SQL\n```sql\n{state['sql']}\n```\n\n# 查詢結果樣本\n{state['result_text']}",
        max_tokens=4000,
    )
    match = _JSON_OBJECT.search(reply)
    try:
        verdict = json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        verdict = {}
    approved = verdict.get("approved") is True
    issue = verdict.get("issue") or ("審核者沒有回傳可解析的結果" if not verdict else "")
    return {
        "review": {"approved": approved, "issue": issue},
        "feedback": "" if approved else f"審核意見：{issue}",
        "trace": _trace(state, "審核通過" if approved else f"審核不通過：{issue}"),
    }


def answer(state: AgentState) -> AgentState:
    text = complete(
        prompts.ANSWER,
        f"# 問題\n{state['question']}\n\n# 使用的 SQL\n```sql\n{state['sql']}\n```\n\n# 查詢結果\n{state['result_text']}",
    )
    return {"answer": text, "status": "done", "trace": _trace(state, "完成")}


def fail(state: AgentState) -> AgentState:
    return {
        "answer": f"嘗試 {state.get('attempts', 0)} 次仍無法得到可信的結果。最後的問題：{state.get('feedback', '未知')}",
        "status": "failed",
        "trace": _trace(state, "超過重試上限，終止"),
    }


def _after_execute(state: AgentState) -> str:
    if not state.get("feedback"):
        return "review"
    return "write_sql" if state["attempts"] < settings.max_sql_retries else "fail"


def _after_review(state: AgentState) -> str:
    if state["review"]["approved"]:
        return "answer"
    return "write_sql" if state["attempts"] < settings.max_sql_retries else "fail"


def build_graph():
    builder = StateGraph(AgentState)
    builder.add_node("route_skills", route_skills)
    builder.add_node("retrieve", retrieve)
    builder.add_node("write_sql", write_sql)
    builder.add_node("execute", execute)
    builder.add_node("review", review)
    builder.add_node("answer", answer)
    builder.add_node("fail", fail)

    builder.add_edge(START, "route_skills")
    builder.add_edge("route_skills", "retrieve")
    builder.add_edge("retrieve", "write_sql")
    builder.add_edge("write_sql", "execute")
    builder.add_conditional_edges("execute", _after_execute, ["review", "write_sql", "fail"])
    builder.add_conditional_edges("review", _after_review, ["answer", "write_sql", "fail"])
    builder.add_edge("answer", END)
    builder.add_edge("fail", END)
    return builder.compile()


def analyze(question: str) -> AgentState:
    return build_graph().invoke({"question": question})
