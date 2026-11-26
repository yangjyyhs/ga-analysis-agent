"""命令列入口：uv run python -m ba_agent

進入對話模式，可以一直追問。
  /new    開一段新對話（舊的記憶會刪掉）
  /exit   離開

這個檔案只負責「跟使用者溝通」：讀問題、印答案。
真正的分析邏輯都在 agent.py。
"""

from ba_agent import preflight

HELP = "輸入問題開始分析。/new 開新對話，/exit 離開。"


def main() -> None:
    problems = preflight.check()
    if problems:
        print("⚠️  啟動前請先處理：")
        for p in problems:
            print(f"  - {p}")
        print("\n第一次使用可以先執行：./scripts/setup.sh")
        raise SystemExit(1)

    # 檢查通過才載入 agent：載入時會建立 LLM 和圖，設定不完整的話會在這裡出錯
    from ba_agent import agent

    thread_id = agent.new_thread_id()
    print(HELP)
    print(f"[對話 {thread_id}]")

    while True:
        try:
            question = input("\n你：").strip()
        except (EOFError, KeyboardInterrupt):  # Ctrl+D / Ctrl+C
            break

        if not question:
            continue
        if question == "/exit":
            break
        if question == "/new":
            agent.clear(thread_id)
            thread_id = agent.new_thread_id()
            print(f"[已清空，開始新對話 {thread_id}]")
            continue

        answer = agent.run(question, thread_id)
        print(f"\nAgent：{answer}")


if __name__ == "__main__":
    main()
