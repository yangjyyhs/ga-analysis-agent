"""執行評估：uv run python evals/run_evals.py [--only id1,id2]

比對方式（第一版，刻意保持簡單）：
reference_sql 結果裡的每一個數字，都要能在 Agent 的查詢結果裡找到（誤差 1% 內）。
報告存到 evals/reports/<時間>.json，每次修改 prompt / Skill / 知識庫後都跑一次，比較分數。

TODO（第 2 階段）：
- 每題跑多次，回報 Pass@k 與 Pass^k（第 7 章）
- 失敗歸因：從 trace 找出第一個出錯的步驟
- 結論文字的品質改用 Rubric + LLM 評審
"""

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "src"))

from ba_agent.graph import analyze  # noqa: E402
from ba_agent.tools.bigquery import run_query  # noqa: E402


def numbers_in(rows: list[dict]) -> list[float]:
    return [float(v) for row in rows for v in row.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]


def numbers_match(expected: list[float], actual: list[float], tolerance: float = 0.01) -> bool:
    return all(any(abs(a - e) <= tolerance * max(abs(e), 1) for a in actual) for e in expected)


def evaluate(case: dict) -> dict:
    started = time.time()
    state = analyze(case["question"])
    record = {
        "id": case["id"],
        "tags": case.get("tags", []),
        "status": state.get("status"),
        "attempts": state.get("attempts"),
        "sql": state.get("sql"),
        "trace": state.get("trace", []),
        "seconds": round(time.time() - started, 1),
    }
    if case.get("expect_failure"):
        record["passed"] = state.get("status") != "done"
        return record

    agent_rows = (state.get("result") or {}).get("rows", [])
    expected_rows = run_query(case["reference_sql"]).rows
    record["expected"] = expected_rows
    record["passed"] = state.get("status") == "done" and numbers_match(numbers_in(expected_rows), numbers_in(agent_rows))
    return record


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="只跑指定 id，用逗號分隔")
    args = parser.parse_args()

    cases = yaml.safe_load((ROOT / "questions.yaml").read_text(encoding="utf-8"))
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in wanted]

    results = []
    for case in cases:
        try:
            result = evaluate(case)
        except Exception as exc:
            result = {"id": case["id"], "passed": False, "error": str(exc)}
        results.append(result)
        print(f"{'✅' if result['passed'] else '❌'} {case['id']}")

    passed = sum(r["passed"] for r in results)
    print(f"\n通過 {passed}/{len(results)}")

    report_dir = ROOT / "reports"
    report_dir.mkdir(exist_ok=True)
    path = report_dir / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"報告：{path}")


if __name__ == "__main__":
    main()
