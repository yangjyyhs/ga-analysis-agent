"""命令列入口：uv run ba-agent "2021 年 1 月各裝置類型的 session 數？" """

import sys

from .graph import analyze


def main() -> None:
    if len(sys.argv) < 2:
        print('用法：ba-agent "你的分析問題"')
        sys.exit(1)
    state = analyze(" ".join(sys.argv[1:]))
    print(state.get("answer", ""))
    print("\n--- SQL ---")
    print(state.get("sql", ""))
    print("\n--- 執行紀錄 ---")
    for step in state.get("trace", []):
        print(f"- {step}")


if __name__ == "__main__":
    main()
