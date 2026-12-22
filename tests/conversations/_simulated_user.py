"""模擬使用者：用 Claude Code（claude -p，走你的訂閱方案）扮演使用者跟 Agent 對話。

它只拿到情境裡的人設（known / reveal_if_asked / satisfied_when）和 Agent 說過的話。
拿不到：答案、Agent 的 system prompt、工具、查詢結果、這個專案的任何檔案。就像真的使用者只看得到聊天視窗。
為了做到這點，每次呼叫都：
- 在系統暫存資料夾的一個空資料夾裡執行：讀不到專案的 CLAUDE.md、記憶，路徑也不會透露專案名稱
- --tools ""：沒有任何工具（不能讀檔、不能上網）；--strict-mcp-config：不載入 MCP
- --system-prompt：用人設取代 Claude Code 預設的 system prompt

暫時的記憶：第一句用 --session-id 開一個新的 session，之後用 --resume 接回同一個，
所以它記得這段對話前面說過什麼；每次只要傳 Agent 最新的回覆。對話結束就刪掉暫存資料夾。
"""

import json
import os
import shutil
import subprocess
import tempfile
import uuid

STOP = "###STOP###"
MODEL = os.environ.get("GA_EVAL_USER_MODEL", "sonnet")  # claude --model 的值：sonnet、haiku、opus
TIMEOUT_SECONDS = 180

PROMPT = """你在扮演一位「使用者」，正在用一個 GA4 電商資料分析助理。你不是助理，不要幫助理回答。

你是誰、你想知道什麼：
{known}

{reveal}

規則：
- 像真人打字：一次一兩句，口語、簡短，只輸出你要對助理說的話。
- 只能用上面給你的資訊。助理問到你不知道的事，就說不知道或請它決定。
- 不要自己編數字、不要自己計算、不要提供答案；你不會 SQL，也不知道資料表長怎樣。
- 助理問你要不要繼續、要不要照它的建議做，就同意。
- 當{satisfied_when}，只回覆 {stop}，不要加任何其他字。
- 助理一直沒有給你要的東西，問了 3 次還是沒有，也只回覆 {stop}。"""


class SimulatedUser:
    def __init__(self, user: dict, opening: str):
        reveal = user.get("reveal_if_asked")
        self.system = PROMPT.format(
            known=user["known"],
            reveal=f"助理問到才說：{reveal}" if reveal else "",
            satisfied_when=user["satisfied_when"],
            stop=STOP,
        )
        self.opening = opening
        self.session = str(uuid.uuid4())
        self.workdir = tempfile.mkdtemp(prefix="sim-user-")
        self.started = False

    def reply(self, agent_text: str) -> str:
        """看了 Agent 的回覆，說下一句（或 ###STOP###）。"""
        if not self.started:
            message = f"你剛剛對助理說：「{self.opening}」\n\n助理回覆：\n{agent_text}"
            session = ["--session-id", self.session, "--system-prompt", self.system]
            self.started = True
        else:
            message = f"助理回覆：\n{agent_text}"
            session = ["--resume", self.session]
        result = subprocess.run(
            ["claude", "-p", message, *session, "--model", MODEL, "--output-format", "json",
             "--tools", "", "--strict-mcp-config", "--disable-slash-commands"],
            cwd=self.workdir, capture_output=True, text=True, timeout=TIMEOUT_SECONDS,
        )
        if result.returncode != 0:
            raise RuntimeError(f"claude -p 失敗：{(result.stderr or result.stdout)[-500:]}")
        out = json.loads(result.stdout)
        if out.get("is_error"):
            raise RuntimeError(f"claude -p 回報錯誤：{out.get('result')}")
        return out["result"].strip()

    def close(self):
        shutil.rmtree(self.workdir, ignore_errors=True)
