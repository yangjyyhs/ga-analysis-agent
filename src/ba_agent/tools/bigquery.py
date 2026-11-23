"""BigQuery 查詢工具。

護欄（書第 4 章）：
- 先過 guardrails.check_sql（只允許唯讀查詢）
- maximum_bytes_billed：掃描量超過上限就讓 BigQuery 直接拒絕，避免燒錢
- 只取前 max_rows 筆：避免大量結果塞爆 LLM 的上下文（分頁與截斷）
"""

import json
from dataclasses import asdict, dataclass
from functools import lru_cache

from google.cloud import bigquery

from ..config import settings
from ..guardrails import check_sql


class QueryRejected(ValueError):
    """SQL 沒通過護欄檢查。"""


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[dict]
    total_rows: int
    bytes_processed: int
    truncated: bool

    def to_prompt(self, max_rows: int = 50) -> str:
        """轉成給 LLM 看的精簡文字，只放前幾筆加上筆數說明。"""
        shown = self.rows[:max_rows]
        lines = [
            f"欄位：{', '.join(self.columns)}",
            f"總筆數：{self.total_rows}（顯示前 {len(shown)} 筆）",
        ]
        lines += [json.dumps(r, ensure_ascii=False, default=str) for r in shown]
        return "\n".join(lines)

    def to_dict(self) -> dict:
        return json.loads(json.dumps(asdict(self), default=str))


@lru_cache(maxsize=1)
def _client() -> bigquery.Client:
    return bigquery.Client(project=settings.gcp_project)


def run_query(sql: str) -> QueryResult:
    error = check_sql(sql)
    if error:
        raise QueryRejected(error)

    job_config = bigquery.QueryJobConfig(maximum_bytes_billed=settings.max_bytes_billed)
    job = _client().query(sql, job_config=job_config)
    rows_iter = job.result(max_results=settings.max_rows)
    rows = [dict(row.items()) for row in rows_iter]
    total = rows_iter.total_rows or len(rows)
    return QueryResult(
        columns=[field.name for field in rows_iter.schema],
        rows=rows,
        total_rows=total,
        bytes_processed=job.total_bytes_processed or 0,
        truncated=total > len(rows),
    )
