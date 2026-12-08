"""假的 LLM、假的 BigQuery，以及建立訊息的小工具。conftest.py 和各個測試檔都會用到。

檔名開頭是底線：pytest 不會把它當成測試檔收集。
"""

from langchain_core.messages import AIMessage

from ga_analysis_agent import config

GB = config.GB

# ---------- 建立訊息的小工具 ----------

def answer(text: str) -> AIMessage:
    """LLM 直接回答（沒有要用工具）。"""
    return AIMessage(content=text)


def calls(*items: tuple[str, dict]) -> AIMessage:
    """LLM 要用工具。例：calls(("run_sql", {"sql": "SELECT 1"}), ("load_skill", {"name": "x"}))"""
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": f"call_{i}"} for i, (name, args) in enumerate(items, 1)],
    )


def sql(query: str) -> AIMessage:
    """LLM 要執行一條 SQL。"""
    return calls(("run_sql", {"sql": query}))


# ---------- 假的 LLM ----------

class ScriptedLLM:
    """照劇本回答的假 LLM。

    script：每次被呼叫時依序回傳的東西；放 Exception 就會丟出那個錯誤（用來測重試）。
    received：記下每次被呼叫時收到的訊息，測試可以檢查「LLM 有沒有看到前一步的結果」。
    """

    def __init__(self, script):
        self.script = list(script)
        self.received = []

    def invoke(self, messages):
        self.received.append(list(messages))
        if not self.script:
            raise AssertionError("LLM 被呼叫的次數比劇本多")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    @property
    def calls(self) -> int:
        return len(self.received)


# ---------- 假的 BigQuery ----------

class FakeBigQuery:
    """可以設定回應的假 BigQuery。

    dry_run 的預設：預估 100 MB、類型 SELECT。
    - plan(sql 片段, gb=3)              → 含這段文字的 SQL 預估 3 GB
    - plan(sql 片段, error="欄位不存在")  → 含這段文字的 SQL dry run 失敗
    - plan(sql 片段, kind="DELETE")      → 含這段文字的 SQL 類型是 DELETE
    dry_runs / executed：記下被 dry run、被真的執行的 SQL。
    """

    def __init__(self):
        self.rules = []
        self.dry_runs = []
        self.executed = []
        self.rows = [{"users": 123}]

    def plan(self, fragment: str, gb: float | None = None, error: str | None = None, kind: str = "SELECT"):
        self.rules.append((fragment, gb, error, kind))

    def dry_run(self, query: str) -> tuple[int, str]:
        self.dry_runs.append(query)
        for fragment, gb, error, kind in self.rules:
            if fragment in query:
                if error:
                    raise BigQueryError(error)
                return int((gb if gb is not None else 0.1) * GB), kind
        return int(0.1 * GB), "SELECT"

    # 給 tools.run_sql 用的 bigquery.Client 替身
    def client(self, project=None):
        fake = self

        class Rows(list):
            total_rows = len(fake.rows)

        class Job:
            total_bytes_processed = int(0.1 * GB)

            def result(self):
                return Rows(fake.rows)

        class Client:
            def query(self, query, job_config=None):
                fake.executed.append(query)
                return Job()

        return Client()


class BigQueryError(Exception):
    """模仿 google 套件的錯誤：.errors 裡有一句原因。"""

    def __init__(self, message):
        super().__init__(f"400 POST https://bigquery.googleapis.com/...: {message}")
        self.errors = [{"message": message}]


# ---------- 安全網 ----------

class RealCallAttempted(BaseException):
    """測試碰到了真的 LLM / BigQuery。

    繼承 BaseException 而不是 Exception：程式裡的 except Exception（例如 run_sql 會把錯誤轉成文字回給 LLM）
    接不到它，測試一定會失敗，不會被吞掉。
    """


class NoRealCalls:
    def __init__(self, what):
        self.what = what

    def __call__(self, *args, **kwargs):
        raise RealCallAttempted(f"測試不應該呼叫真的 {self.what}：請使用 llm / bq fixture")

    invoke = __call__
