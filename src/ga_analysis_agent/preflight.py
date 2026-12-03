"""啟動前檢查：缺少設定時，告訴使用者要怎麼補上。

別人 clone 這個專案後，最常卡在「.env 沒填」或「沒登入 Google」。
與其等 Claude 呼叫 run_sql 時才噴出一大串錯誤，不如一啟動就說清楚缺什麼。

Google 登入（ADC）沒辦法幫使用者自動完成：一定要本人在瀏覽器同意授權。
這裡只負責「檢查」和「告訴他指令」，一步一步的互動設定在 setup_wizard.py（make setup）。
"""

import os

import google.auth
from google.auth.exceptions import DefaultCredentialsError

from ga_analysis_agent import config  # noqa: F401 —— import 時會讀取 .env

# 一定要有的設定。Langfuse 是選填，沒填只是不追蹤，所以不在這裡。
REQUIRED_ENV = {
    "GA_AGENT_MODEL": "要用的模型名稱，要跟 GA_AGENT_PROVIDER 同一家",
    "GCP_PROJECT_ID": "你的 GCP 專案 ID（查詢費用算在這個專案）",
}

# 每一家 LLM 需要的金鑰，以及模型名稱的開頭（用來抓「供應商和模型對不上」）
PROVIDERS = {
    "anthropic": ("ANTHROPIC_API_KEY", "claude", "到 https://console.anthropic.com 建立 API key"),
    "gemini": ("GOOGLE_API_KEY", "gemini", "到 https://aistudio.google.com 點 Get API key 建立"),
}


def check() -> list[str]:
    """回傳所有問題；空 list = 一切正常。"""
    problems = []

    if config.PROVIDER not in PROVIDERS:
        problems.append(f"GA_AGENT_PROVIDER 只能是 {' 或 '.join(PROVIDERS)}，目前是「{config.PROVIDER}」")
    else:
        key, model_prefix, hint = PROVIDERS[config.PROVIDER]
        if not os.environ.get(key):
            problems.append(f".env 缺少 {key}：{hint}")
        if config.MODEL and not config.MODEL.startswith(model_prefix):
            problems.append(
                f"GA_AGENT_MODEL 是「{config.MODEL}」，但供應商是 {config.PROVIDER}，"
                f"模型名稱應該是 {model_prefix} 開頭"
            )

    for key, hint in REQUIRED_ENV.items():
        if not os.environ.get(key):
            problems.append(f".env 缺少 {key}：{hint}")

    try:
        # 和 bigquery.Client() 用同一套方式找憑證（ADC），找得到這裡就不會報錯
        google.auth.default()
    except DefaultCredentialsError:
        problems.append("找不到 Google 憑證，請執行：gcloud auth application-default login")

    return problems
