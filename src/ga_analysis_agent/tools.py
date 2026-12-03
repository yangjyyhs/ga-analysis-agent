"""工具：給 LLM 用的「手腳」。

@tool 會自動從函式名稱、參數型別、docstring 產生工具說明書（schema），
不用像 langgraph_example 那樣手寫 TOOL_SCHEMAS。
LLM 就是靠 docstring 判斷什麼時候該用這個工具。
"""

import logging
import time

from google.cloud import bigquery
from langchain_core.tools import tool

from ga_analysis_agent import config, skill_loader

log = logging.getLogger(__name__)


@tool
def run_sql(sql: str) -> str:
    """在 BigQuery 執行一條 SQL 查詢，回傳前 20 筆結果和總筆數。"""
    one_line_sql = " ".join(sql.split())  # 把換行和多餘空白壓成一行，終端機比較好讀
    log.info("BigQuery 執行 SQL：%s", one_line_sql[:200] + ("…" if len(one_line_sql) > 200 else ""))
    log.debug("完整 SQL：\n%s", sql)
    start = time.monotonic()
    try:
        client = bigquery.Client(project=config.GCP_PROJECT_ID)
        job = client.query(sql)
        rows = job.result()
    except Exception as e:
        # 錯誤不要讓程式當掉，而是回傳給 LLM 看，讓它自己修正 SQL
        log.warning("BigQuery 查詢失敗（%.1f 秒），交給 LLM 修正：%s", time.monotonic() - start, str(e)[:200])
        return f"SQL 執行失敗：{e}"

    mb = (job.total_bytes_processed or 0) / 1024**2
    log.info("BigQuery 完成：共 %d 筆，掃描 %.1f MB（%.1f 秒）", rows.total_rows, mb, time.monotonic() - start)

    lines = [str(dict(row)) for _, row in zip(range(config.ROW_LIMIT), rows)]
    return f"共 {rows.total_rows} 筆，前 {len(lines)} 筆：\n" + "\n".join(lines)


def dry_run(sql: str) -> tuple[int, str]:
    """用 dry run 檢查這條 SQL，回傳（預估掃描 bytes, SQL 類型）。

    dry run 只檢查 SQL、算出掃描量，不會真的執行，也不收費。
    SQL 類型（statement_type）例如 SELECT、SCRIPT（多條語句）、DELETE、INSERT。
    SQL 有錯、沒有權限時會丟出例外（交給呼叫的人決定怎麼處理）。
    """
    client = bigquery.Client(project=config.GCP_PROJECT_ID)
    job_config = bigquery.QueryJobConfig(dry_run=True, use_query_cache=False)
    job = client.query(sql, job_config=job_config)
    return job.total_bytes_processed or 0, job.statement_type


@tool
def load_skill(name: str) -> str:
    """載入一個分析 Skill 的完整做法（步驟、規則、SQL 範本）。name 是 system prompt 的 Skill 目錄裡的名稱。

    問題符合某個 Skill 的描述時，先載入再開始分析；同一段對話已經載入過就不用再載入。
    """
    try:
        body = skill_loader.skill_body(name)
    except KeyError:
        log.warning("找不到 Skill：%s", name)
        return f"找不到 Skill「{name}」。可以載入的有：{', '.join(skill_loader.SKILLS) or '（沒有）'}"
    log.info("選用 Skill：%s", name)
    return body


@tool
def read_reference(name: str) -> str:
    """讀取一份參考文件，例如指標定義（metrics.md）或指標的 SQL（metrics-sql.md）。name 是檔名。

    要算指標、或 Skill 叫你讀的時候使用；同一段對話已經讀過就不用再讀。
    """
    try:
        text = skill_loader.reference_text(name)
    except KeyError:
        log.warning("找不到 Reference：%s", name)
        return f"找不到「{name}」。可以讀的有：{', '.join(skill_loader.REFERENCES) or '（沒有）'}"
    log.info("讀取 Reference：%s", name)
    return text


TOOLS = [run_sql, load_skill, read_reference]
