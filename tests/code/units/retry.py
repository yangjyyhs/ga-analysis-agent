"""LLM 呼叫失敗時：哪些錯誤要重試、重試幾次。"""

import pytest
from _fakes import answer
from langchain_core.messages import HumanMessage

from ga_analysis_agent import config, errors, nodes


class ApiError(Exception):
    """模仿各家 SDK 的錯誤：帶有 HTTP 狀態碼。"""

    def __init__(self, status_code, text=""):
        super().__init__(text or f"{status_code} error")
        self.status_code = status_code


# ---------- errors.explain：錯誤分類 ----------

@pytest.mark.parametrize("error", [
    ApiError(503, "503 UNAVAILABLE"),
    ApiError(500),
    ApiError(429, "Quota exceeded: requests per minute"),
    TimeoutError("timed out"),
])
def test_暫時性的錯誤_要重試(error):
    assert errors.explain(error).retryable


@pytest.mark.parametrize("error", [
    ApiError(401),
    ApiError(403),
    ApiError(404),
    ApiError(400),
    ApiError(429, "Quota exceeded: requests per day"),  # 每日額度，等幾秒也不會好
    Exception("Your credit balance is too low"),
])
def test_重試也不會好的錯誤_不要重試(error):
    assert not errors.explain(error).retryable


@pytest.mark.parametrize("error", [TimeoutError(), Exception(""), ApiError(503, "第一行\n第二行")])
def test_錯誤摘要_沒有訊息或多行也不會當掉(error):
    assert errors.summary(error).startswith(type(error).__name__)


def test_從錯誤訊息開頭也認得出狀態碼():
    assert errors.explain(Exception("503 UNAVAILABLE. {...}")).category.startswith("服務暫時無法使用")


# ---------- _invoke_with_retry ----------

MESSAGES = [HumanMessage("問題")]
ATTEMPTS = config.LLM_MAX_RETRIES + 1


def test_暫時失敗後成功(llm):
    fake = llm([ApiError(503), ApiError(503), answer("好了")])

    assert nodes._invoke_with_retry(MESSAGES).content == "好了"
    assert fake.calls == 3


def test_金鑰錯誤_只試一次就放棄(llm):
    fake = llm([ApiError(401)])

    with pytest.raises(ApiError):
        nodes._invoke_with_retry(MESSAGES)
    assert fake.calls == 1


def test_一直失敗_試到上限就放棄(llm):
    fake = llm([ApiError(503)] * ATTEMPTS)

    with pytest.raises(ApiError):
        nodes._invoke_with_retry(MESSAGES)
    assert fake.calls == ATTEMPTS
