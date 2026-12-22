"""讀 metrics-sql.md 的 SQL、換好日期、送 BigQuery。A 層（dry_run.py）和 B 層（numbers_unchanged.py）共用。"""

import re
from functools import cache

from ga_analysis_agent import config, skill_loader, tools

COMMON = "共通 SQL"
DATA_START, DATA_END = "2020-11-01", "2021-01-31"  # 整份資料的期間

PERIODS = {  # 測試用的期間：名稱 →（開始, 結束）
    "2020-11": ("2020-11-01", "2020-11-30"),
    "2020-12": ("2020-12-01", "2020-12-31"),
    "2021-01": ("2021-01-01", "2021-01-31"),
    "all": (DATA_START, DATA_END),
}


def sql_blocks() -> dict[str, str]:
    """{標題: SQL}：metrics-sql.md 每個「## 標題」底下的 ```sql 區塊。"""
    text = skill_loader.reference_text("metrics-sql.md")
    blocks = {}
    for section in re.split(r"^## ", text, flags=re.M)[1:]:
        title, body = section.split("\n", 1)
        found = re.findall(r"```sql\n(.*?)```", body, flags=re.S)
        if found:
            assert len(found) == 1, f"「{title}」有 {len(found)} 段 SQL，預期 1 段"
            blocks[title.strip()] = found[0]
    return blocks


METRICS = [title for title in sql_blocks() if title != COMMON]


def build_sql(title: str, start: str, end: str) -> str:
    """共通 SQL + 這個指標的那一段，日期照 metrics-sql.md 的規則換好。

    有觀察窗的指標（首購率、回購率）：{開始}、{結束} 一律是整份資料，{期間開始}、{期間結束} 才是問的期間。
    """
    blocks = sql_blocks()
    body = blocks[title]
    window = "{期間開始}" in body
    data_start, data_end = (DATA_START, DATA_END) if window else (start, end)
    sql = blocks[COMMON] + body
    for placeholder, value in {
        "{開始}": data_start.replace("-", ""),
        "{結束}": data_end.replace("-", ""),
        "{期間開始}": start,
        "{期間結束}": end,
        "{基準日}": end,
    }.items():
        sql = sql.replace(placeholder, value)
    return sql


@cache
def run(sql: str) -> list[dict]:
    """真的執行（會用到一點 BigQuery 免費額度；同一條 SQL 24 小時內再跑會用快取，不再計費）。

    同一次測試裡，同一條 SQL 只送一次（B、C 層都用得到同樣的結果）。拿到的結果不要修改。
    """
    client = tools.bigquery.Client(project=config.GCP_PROJECT_ID)
    return [dict(row) for row in client.query(sql).result()]
