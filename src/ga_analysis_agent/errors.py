"""把 LLM API 的錯誤翻成「人看得懂的原因 + 該怎麼辦」，寫進 log 用。

各家 SDK 的錯誤長得都不一樣（Gemini 是 GoogleAPIError、Claude 是 anthropic 的錯誤類別），
但幾乎都帶有 HTTP 狀態碼，所以這裡統一用「狀態碼」來分類。
"""

import re
from dataclasses import dataclass


@dataclass
class ErrorInfo:
    category: str  # 錯誤類型（短）
    reason: str  # 發生什麼事
    advice: str  # 該怎麼辦
    retryable: bool  # 重試有沒有機會好


def _status_code(e: Exception) -> int | None:
    """從錯誤物件或錯誤訊息裡找出 HTTP 狀態碼。"""
    for attr in ("status_code", "code"):
        value = getattr(e, attr, None)
        if isinstance(value, int):
            return value
    # 例如 Gemini 的訊息開頭是「503 UNAVAILABLE. {...}」
    match = re.search(r"\b([45]\d\d)\b", str(e)[:80])
    return int(match.group(1)) if match else None


def explain(e: Exception) -> ErrorInfo:
    text = str(e)
    code = _status_code(e)
    name = type(e).__name__

    if "credit balance" in text.lower():
        return ErrorInfo("帳戶餘額不足", "API 帳戶沒有額度了", "到供應商的 Billing 頁面儲值", False)
    if code in (401, 403):
        return ErrorInfo(f"金鑰錯誤（{code}）", "API key 無效、過期，或沒有使用這個模型的權限", "檢查 .env 裡的 API key", False)
    if code == 404:
        return ErrorInfo("模型不存在（404）", "模型名稱打錯，或這個模型不開放給你的帳號", "檢查 .env 的 GA_AGENT_MODEL", False)
    if code == 400:
        return ErrorInfo("請求格式錯誤（400）", "送出去的內容有問題，通常是程式或參數不相容", "看下方完整錯誤訊息", False)
    if code == 429 and ("per day" in text.lower() or "perday" in text.lower()):
        # 每日額度：要等到隔天才會重置，等幾秒重試沒有用
        return ErrorInfo(
            "今天的免費額度用完了（429）",
            "這個模型今天的呼叫次數已達上限（額度是每個模型分開算的）",
            "明天再用，或在 .env 換成另一個模型（GA_AGENT_MODEL）",
            False,
        )
    if code == 429:
        return ErrorInfo("超過使用額度（429）", "超過每分鐘的呼叫上限（免費方案上限比較低）", "等一下再試，或換一個模型", True)
    if code in (500, 502, 503):
        return ErrorInfo(
            f"服務暫時無法使用（{code}）",
            "LLM 供應商那邊忙碌或故障，不是我們程式的問題",
            "稍後再試，或換一個比較少人用的模型",
            True,
        )
    if code == 504 or "timeout" in name.lower() or "deadline" in text.lower() or "timed out" in text.lower():
        return ErrorInfo("等太久沒有回應（逾時）", "LLM 在時間內沒有回覆，可能是服務太忙", "稍後再試；常發生的話可以調高 config.LLM_TIMEOUT_SECONDS", True)
    if "connect" in name.lower() or "connection" in text.lower():
        return ErrorInfo("連不上網路", "連不到 LLM 供應商的伺服器", "檢查網路連線", True)
    return ErrorInfo(f"未知錯誤（{name}）", "沒有歸類到的錯誤", "看下方完整錯誤訊息", True)


def summary(e: Exception) -> str:
    """錯誤訊息的第一行、最多 150 字（原始訊息常常是一整包 JSON）。"""
    first_line = (str(e).splitlines() or [""])[0]  # 有些錯誤沒有訊息，例如 TimeoutError()
    return f"{type(e).__name__}: {first_line[:150]}"
