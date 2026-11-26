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
PROVIDER = os.environ.get("BA_AGENT_PROVIDER", "anthropic").strip().lower()
MODEL = os.environ.get("BA_AGENT_MODEL", "")
GCP_PROJECT_ID = os.environ.get("GCP_PROJECT_ID", "")

# --- Agent 行為規則 ---
GB = 1024**3  # BigQuery 的 GB 是 2 的 30 次方 bytes

# dry run 估算的掃描量超過這個值，就用 interrupt() 暫停，等使用者同意才執行（F3）
# 測試時可以暫時改成 100 * 1024**2（100MB），因為 GA4 範例資料集太小，觸發不到 20GB
APPROVAL_THRESHOLD_BYTES = 20 * GB

# run_sql 最多回傳幾筆查詢結果給 LLM 看（另外會附上總筆數）
# 結果會整段放進對話紀錄，筆數太多會塞爆上下文、又貴又慢（第 2 章）
# 只是「給 LLM 看的筆數」，不會改變 SQL 本身查出多少筆
ROW_LIMIT = 20

# 呼叫 LLM 失敗時（例如 503 太多人用、504 逾時）最多再重試幾次
# 沒設的話套件預設會重試很多次、每次等更久，看起來就像程式卡住
LLM_MAX_RETRIES = 2

# 單次呼叫 LLM 最多等幾秒，超過就算失敗（會觸發上面的重試）
LLM_TIMEOUT_SECONDS = 120
