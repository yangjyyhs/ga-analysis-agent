"""呼叫 Claude 的唯一入口。

所有節點都透過 complete() 呼叫模型，方便統一處理：
- 模型、effort 設定
- 拒答（refusal）與伺服器端 fallback
- 只取文字區塊（略過 thinking 等其他區塊）
"""

from functools import lru_cache

import anthropic

from .config import settings


class RefusalError(RuntimeError):
    """模型（含 fallback 模型）拒絕回答。"""


@lru_cache(maxsize=1)
def _client() -> anthropic.Anthropic:
    # 從環境讀取憑證：ANTHROPIC_API_KEY 或 `ant auth login` 的 profile
    return anthropic.Anthropic()


def complete(system: str, user: str, max_tokens: int = 16000) -> str:
    """送出單次請求並回傳文字。

    system 放固定不變的指示（KV Cache 友好，書第 2 章）；
    每次請求不同的內容一律放在 user。
    """
    response = _client().beta.messages.create(
        model=settings.model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": settings.effort},
        # 安全分類器拒答時，由伺服器依類別自動改用其他模型重跑
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        raise RefusalError(f"模型拒絕回答：{response.stop_details}")
    return "".join(b.text for b in response.content if b.type == "text").strip()
