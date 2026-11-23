"""執行層護欄：SQL 送到 BigQuery 之前的檢查（書第 1 章、第 4 章）。

這一層只是第二道防線。真正可靠的是資料層護欄：
給 Agent 用的 GCP 服務帳號只授予唯讀權限（BigQuery Data Viewer + Job User）。
"""

import re

_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|merge|drop|create|alter|truncate|grant|revoke|call|execute|declare|export|load)\b",
    re.IGNORECASE,
)
_LINE_COMMENT = re.compile(r"--[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_STRING_LITERAL = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")


def _normalize(sql: str) -> str:
    sql = _BLOCK_COMMENT.sub(" ", sql)
    sql = _LINE_COMMENT.sub(" ", sql)
    return sql.strip().rstrip(";").strip()


def check_sql(sql: str) -> str | None:
    """通過回傳 None；不通過回傳給 LLM 看得懂的錯誤訊息，讓它自己修正。"""
    body = _normalize(sql)
    if not body:
        return "SQL 是空的。"

    code_only = _STRING_LITERAL.sub("''", body)
    if ";" in code_only:
        return "一次只能執行一條查詢，請移除多餘的分號。"
    if not re.match(r"^(select|with)\b", code_only, re.IGNORECASE):
        return "只允許 SELECT 查詢（可以用 WITH 開頭的 CTE）。"
    match = _FORBIDDEN.search(code_only)
    if match:
        return f"偵測到不允許的關鍵字 `{match.group(1)}`，只能執行唯讀查詢。"

    # 業務規則護欄：GA4 匯出表按日期分表，不限制日期會掃描整個資料集
    if "events_*" in code_only and "_table_suffix" not in code_only.lower():
        return (
            "查詢 events_* 時必須用 _TABLE_SUFFIX 限制日期範圍，"
            "例如 WHERE _TABLE_SUFFIX BETWEEN '20210101' AND '20210131'。"
        )
    return None


def sanity_check(columns: list[str], rows: list[dict]) -> str | None:
    """查詢結果的合理性檢查（驗證，書第 1 章 Harness 的「驗證」）。

    只做業務無關、一定成立的檢查；業務相關的判斷交給審核者節點。
    """
    if not rows:
        return "查詢沒有回傳任何資料，請確認日期範圍和篩選條件（資料期間是 20201101 到 20210131）。"
    rate_columns = [c for c in columns if "rate" in c.lower() or "ratio" in c.lower()]
    for row in rows:
        for col in rate_columns:
            value = row.get(col)
            if isinstance(value, (int, float)) and not 0 <= value <= 1:
                return f"欄位 {col} 的值 {value} 不在 0 到 1 之間，比率的分子分母可能算錯了。"
    return None
