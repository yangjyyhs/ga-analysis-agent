"""啟動前檢查：缺少設定時，告訴使用者要怎麼補上。

別人 clone 這個專案後，最常卡在「.env 沒填」或「沒登入 Google」。
與其等 Claude 呼叫 run_sql 時才噴出一大串錯誤，不如一啟動就說清楚缺什麼。

Google 登入（ADC）沒辦法幫使用者自動完成：一定要本人在瀏覽器同意授權。
這裡只負責「檢查」和「告訴他指令」，自動化的部分在 scripts/setup.sh。
"""

import os

import google.auth
from google.auth.exceptions import DefaultCredentialsError

from ba_agent import config  # noqa: F401 —— import 時會讀取 .env

# 一定要有的設定。Langfuse 是選填，沒填只是不追蹤，所以不在這裡。
REQUIRED_ENV = {
    "ANTHROPIC_API_KEY": "到 https://console.anthropic.com 建立 API key",
    "BA_AGENT_MODEL": "要用的 Claude 模型，例如 claude-sonnet-5-5",
    "GCP_PROJECT_ID": "你的 GCP 專案 ID（查詢費用算在這個專案）",
}


def check() -> list[str]:
    """回傳所有問題；空 list = 一切正常。"""
    problems = []

    for key, hint in REQUIRED_ENV.items():
        if not os.environ.get(key):
            problems.append(f".env 缺少 {key}：{hint}")

    try:
        # 和 bigquery.Client() 用同一套方式找憑證（ADC），找得到這裡就不會報錯
        google.auth.default()
    except DefaultCredentialsError:
        problems.append("找不到 Google 憑證，請執行：gcloud auth application-default login")

    return problems
