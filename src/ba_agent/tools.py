"""工具：給 LLM 用的「手腳」。

@tool 會自動從函式名稱、參數型別、docstring 產生工具說明書（schema），
不用像 langgraph_example 那樣手寫 TOOL_SCHEMAS。
LLM 就是靠 docstring 判斷什麼時候該用這個工具。
"""

from google.cloud import bigquery
from langchain_core.tools import tool

from ba_agent import config


@tool
def run_sql(sql: str) -> str:
    """在 BigQuery 執行一條 SQL 查詢，回傳前 20 筆結果和總筆數。"""
    try:
        client = bigquery.Client(project=config.GCP_PROJECT_ID)
        rows = client.query(sql).result()
    except Exception as e:
        # 錯誤不要讓程式當掉，而是回傳給 LLM 看，讓它自己修正 SQL
        return f"SQL 執行失敗：{e}"

    lines = [str(dict(row)) for _, row in zip(range(config.ROW_LIMIT), rows)]
    return f"共 {rows.total_rows} 筆，前 {len(lines)} 筆：\n" + "\n".join(lines)


TOOLS = [run_sql]
