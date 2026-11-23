"""LangGraph 的狀態：一次分析任務從頭到尾要記住的東西。

這就是書第 2 章講的「上下文」，只是改用結構化欄位保存，
每個節點只取自己需要的部分組成 prompt，而不是把全部歷史都塞給模型。
"""

from typing import TypedDict


class AgentState(TypedDict, total=False):
    question: str
    skill_names: list[str]
    skills_text: str
    knowledge_text: str
    sql: str
    feedback: str  # 上一次失敗的原因（SQL 錯誤、合理性檢查或審核意見），會回饋給撰寫者
    attempts: int
    result: dict  # QueryResult.to_dict()
    result_text: str
    review: dict
    answer: str
    status: str  # running / done / failed
    trace: list[str]  # 每一步做了什麼，方便除錯與評估（可觀測性，第 7 章）
