"""專案設定。

兩種設定分開放：
- 會因人、因環境不同的值（金鑰、模型、GCP 專案）→ 放在 .env
- 屬於 Agent 行為規則的值（例如掃描量門檻）→ 寫在這個檔案，跟著程式碼一起 commit
"""

import os

from dotenv import load_dotenv

# 讀取專案根目錄的 .env，把裡面的值放進環境變數
load_dotenv()

# --- 來自 .env ---
# 用 .get 而不是 os.environ[...]：缺少時先給空字串，不要在 import 時就丟出看不懂的 KeyError，
# 交給 preflight.py 在啟動時統一檢查，並告訴使用者要怎麼補。
# 用哪一家的 LLM：anthropic（Claude）或 gemini（Google）
PROVIDER = os.environ.get("GA_AGENT_PROVIDER", "anthropic").strip().lower()
MODEL = os.environ.get("GA_AGENT_MODEL", "")
GCP_PROJECT_ID = os.environ.get("GCP_PROJECT_ID", "")

# --- Agent 行為規則 ---
GB = 1024**3  # BigQuery 的 GB 是 2 的 30 次方 bytes

# dry run 估算的掃描量超過這個值，就用 interrupt() 暫停，等使用者同意才執行（F3）
# GA4 範例資料集全部只有 3.34 GB，設 2GB 才觸發得到（例如 SELECT * 三個月）
APPROVAL_THRESHOLD_BYTES = 2 * GB

# run_sql 最多回傳幾筆查詢結果給 LLM 看（另外會附上總筆數）
# 結果會整段放進對話紀錄，筆數太多會塞爆上下文、又貴又慢（第 2 章）
# 只是「給 LLM 看的筆數」，不會改變 SQL 本身查出多少筆
ROW_LIMIT = 20

# 呼叫 LLM 失敗時（例如 503 太多人用、504 逾時）最多再重試幾次
# 沒設的話套件預設會重試很多次、每次等更久，看起來就像程式卡住
LLM_MAX_RETRIES = 2

# 單次呼叫 LLM 最多等幾秒，超過就算失敗（會觸發上面的重試）
LLM_TIMEOUT_SECONDS = 120

# BigQuery 依「掃描量」收費（on-demand），用來在詢問使用者時估算費用
# 價格會變動，以官方定價頁為準：https://cloud.google.com/bigquery/pricing
TIB = 1024**4
BQ_PRICE_PER_TIB_USD = 6.25
BQ_FREE_TIB_PER_MONTH = 1  # 每月前 1 TiB 查詢免費


def format_bytes(n: float) -> str:
    """掃描量顯示成好讀的單位：不到 1 GB 用 MB，其他用 GB。"""
    return f"{n / 1024**2:.1f} MB" if n < GB else f"{n / GB:.2f} GB"


def format_usd(amount: float) -> str:
    """費用顯示：太小的金額不要顯示成 US$0.00，免得以為完全不用錢。"""
    return "不到 US$0.01" if amount < 0.01 else f"約 US${amount:.2f}"
