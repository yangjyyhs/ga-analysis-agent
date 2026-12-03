"""命令列入口：make start，或 uv run ga-agent（uv run ga-agent setup 重新設定）

進入對話模式，可以一直追問。
  /new    開一段新對話（舊的記憶會刪掉）
  /exit   離開
  Ctrl+C  等待回答時按：取消這一題；輸入問題時按：離開

這個檔案只負責「跟使用者溝通」：讀問題、印答案。
真正的分析邏輯都在 agent.py。
"""

import logging
import time

from ga_analysis_agent import config, preflight
from ga_analysis_agent.terminal import LOG_FILE, Spinner, read_line, setup_logging

log = logging.getLogger("ga_analysis_agent.cli")

HELP = "輸入問題開始分析。/new 開新對話，/exit 離開。"


def main() -> None:
    problems = preflight.check()
    if problems:
        print("⚠️  啟動前請先處理：")
        for p in problems:
            print(f"  - {p}")
        print("\n執行 make setup，會一步一步帶你完成設定")
        raise SystemExit(1)

    # 檢查通過才載入 agent：載入時會建立 LLM 和圖，設定不完整的話會在這裡出錯
    from ga_analysis_agent import agent

    spinner = Spinner()
    setup_logging()  # 每一步的執行紀錄只寫進 LOG_FILE，終端機只顯示轉圈圈

    thread_id = agent.new_thread_id()
    print(HELP)
    log.info("開始對話 %s（執行紀錄寫在 %s）", thread_id, LOG_FILE)

    while True:
        try:
            question = read_line("\n你：")
        except (EOFError, KeyboardInterrupt):  # Ctrl+D / Ctrl+C
            break

        if not question:
            continue
        if question == "/exit":
            break
        if question == "/new":
            agent.clear(thread_id)
            thread_id = agent.new_thread_id()
            log.info("清空記憶，開始新對話 %s", thread_id)
            print("[已開始新對話]")
            continue

        start = time.monotonic()
        try:
            with spinner:
                answer = agent.run(question, thread_id, approve=lambda req: _ask_approval(req, spinner))
        except KeyboardInterrupt:
            # 跑到一半按 Ctrl+C：只取消這一題，不離開程式
            log.info("使用者取消了這一題")
            print(f"[已取消這一題，跑了 {_duration(start)}]")
            continue
        except Exception:
            # 例如 LLM 重試後還是失敗：完整錯誤寫進 log，聊天畫面只說一句話，對話繼續
            log.exception("這一題失敗（原因和建議見上方的 ERROR；以下是完整錯誤追蹤）")
            print(f"\nAgent（{_duration(start)}）：抱歉，這次沒有成功（詳細原因在 {LOG_FILE}），可以再問一次或稍後再試。")
            continue

        print(f"\nAgent（思考了 {_duration(start)}）：{answer}")


def _ask_approval(request: dict, spinner: Spinner) -> bool:
    """Agent 暫停時（查詢超過門檻）問使用者要不要執行。完整 SQL 寫在 log，畫面只放決定需要的資訊。"""
    with spinner.paused():  # 問問題時先停下轉圈，不然會蓋掉輸入的那一行
        print(
            f"\n⚠️  這次查詢預估掃描 {config.format_bytes(request['total_bytes'])}，"
            f"超過 {config.format_bytes(request['threshold_bytes'])} 的門檻"
            f"\n   預估費用：{config.format_usd(request['cost_usd'])}"
            f"（BigQuery 每月前 {request['free_tib_per_month']} TB 免費，額度內不會收費）"
        )
        log.info("詢問是否執行，SQL：%s", request["sql"])
        try:
            reply = read_line("   要執行嗎？(y/n)：").lower()
        except EOFError:
            reply = ""
    return reply in ("y", "yes", "是", "好")


def _duration(start: float) -> str:
    """把經過的時間寫成「8 秒」或「2 分 15 秒」。"""
    seconds = round(time.monotonic() - start)
    return f"{seconds // 60} 分 {seconds % 60} 秒" if seconds >= 60 else f"{seconds} 秒"


def cli() -> None:
    """ga-agent 指令：設定不完整時先帶使用者完成設定，再開始對話。"""
    import sys

    from ga_analysis_agent import setup_wizard

    if sys.argv[1:2] == ["setup"]:
        setup_wizard.main()
        return
    setup_wizard.ensure_configured()
    main()


if __name__ == "__main__":
    main()
