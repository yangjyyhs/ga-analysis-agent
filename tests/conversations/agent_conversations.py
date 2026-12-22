"""第三類：模擬使用者跟 Agent 來回對話，再用程式檢查結果（書第 7 章 τ²-bench 的做法）。

一個情境的流程：
  1. 模擬使用者說出情境的第一句（固定的 opening，每次起點一樣）
  2. Agent 回答（真的 LLM、真的 BigQuery，跟使用者用的一樣）
  3. 模擬使用者（claude -p，走訂閱方案，見 _simulated_user.py）看了回答，決定追問、回答 Agent 的問題，或說 ###STOP###（滿意了 / 放棄了）
  4. 最多 MAX_TURNS 輪。結束後檢查：工具有沒有呼叫、先後對不對、數字對不對、該提的有沒有提

每次對話的完整紀錄寫到 logs/conversations/，失敗時看紀錄找出第一個出錯的地方；
有設定 Langfuse 的話，trace 的 session 是 eval-情境名稱-亂數。

會花 LLM 額度：一個情境大約 5–15 次呼叫。只跑一個情境：-k nov_revenue
Pass^k（每次都要過）：CONVERSATION_TRIES=3 uv run pytest tests/conversations
"""

import json
import os
import time
import uuid
from pathlib import Path

import pytest
from _checks import check, tool_calls
from _scenarios import SCENARIOS
from _simulated_user import STOP, SimulatedUser

from ga_analysis_agent import agent

MAX_TURNS = 4  # 使用者最多說幾句
TRIES = int(os.environ.get("CONVERSATION_TRIES", "1"))
LOG_DIR = Path(__file__).resolve().parents[2] / "logs" / "conversations"


def converse(name: str, scenario: dict) -> dict:
    """跑完一段對話，回傳紀錄：對話內容、Agent 的工具呼叫、使用者有沒有說 STOP。"""
    user = SimulatedUser(scenario["user"], scenario["opening"])
    thread = f"eval-{name}-{uuid.uuid4().hex[:6]}"
    asked_to_approve = []
    transcript = [("user", scenario["opening"])]
    stopped = False

    try:
        for _ in range(MAX_TURNS):
            reply = agent.run(transcript[-1][1], thread, approve=lambda request: asked_to_approve.append(request) or True)
            transcript.append(("agent", reply))
            message = user.reply(reply)  # 模擬使用者自己記得前面的對話，只要給最新的回覆
            if STOP in message:
                stopped = True
                break
            transcript.append(("user", message))
    finally:
        user.close()

    messages = agent.graph.get_state({"configurable": {"thread_id": thread}}).values["messages"]
    return {
        "thread": thread,
        "transcript": transcript,
        "tool_calls": tool_calls(messages),
        "asked_to_approve": len(asked_to_approve),
        "user_stopped": stopped,
    }


@pytest.mark.parametrize("attempt", range(1, TRIES + 1), ids=lambda n: f"try{n}")
@pytest.mark.parametrize("name", SCENARIOS)
def test_conversation(name, attempt):
    """模擬使用者跟 Agent 對話，結果符合情境的預期。"""
    scenario = SCENARIOS[name]
    record = converse(name, scenario)
    answers = "\n".join(text for who, text in record["transcript"] if who == "agent")
    problems = check(scenario["expect"], record["tool_calls"], answers)
    if not record["user_stopped"]:
        problems.append(f"{MAX_TURNS} 輪之後使用者還沒有滿意")

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = LOG_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}-try{attempt}.json"
    path.write_text(json.dumps({"scenario": name, "problems": problems, **record}, ensure_ascii=False, indent=2, default=str))

    assert not problems, "\n".join(problems) + f"\n完整紀錄：{path}"
