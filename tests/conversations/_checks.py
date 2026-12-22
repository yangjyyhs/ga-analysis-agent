"""用程式檢查對話的結果（書第 7 章：能用程式判斷的，就不要用 LLM 評分）。

每個檢查回傳「沒通過的原因」，全部通過就是空的 list。
"""

import re


def tool_calls(messages) -> list[dict]:
    """對話紀錄裡 Agent 提出的每個工具呼叫：{turn, name, args}。turn = 第幾個使用者訊息之後（從 1 開始）。"""
    calls, turn = [], 0
    for m in messages:
        if m.type == "human":
            turn += 1
        for c in getattr(m, "tool_calls", None) or []:
            calls.append({"turn": turn, "name": c["name"], "args": c["args"]})
    return calls


def _numbers_in(text: str) -> list[tuple[float, bool]]:
    """文字裡的數字：(值, 後面是不是 %)。124,781 → 124781。"""
    clean = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return [(float(m.group(1)), bool(m.group(2))) for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(%)?", clean)]


def mentions_number(text: str, expected: str) -> bool:
    """回答裡有沒有這個數字。人數、金額差不到 0.5 就算（$124,781.00 也算）；百分比要寫成 %，差不到 0.01 個百分點。"""
    percent = expected.endswith("%")
    target = float(expected.rstrip("%").replace(",", ""))
    tolerance = 0.01 if percent else 0.5
    return any(is_pct == percent and abs(v - target) <= tolerance for v, is_pct in _numbers_in(text))


def check(expect: dict, calls: list[dict], answers: str) -> list[str]:
    """expect：情境的預期結果；calls：tool_calls()；answers：Agent 所有回覆接起來的文字。"""
    problems = []
    names = [c["name"] for c in calls]

    for name in sorted(expect.get("tools", ())):
        if name not in names:
            problems.append(f"沒有呼叫 {name}")

    if "tool_args" in expect:
        name, args = expect["tool_args"]
        if not any(c["name"] == name and all(c["args"].get(k) == v for k, v in args.items()) for c in calls):
            problems.append(f"沒有用 {args} 呼叫 {name}")

    if "before" in expect:
        first, then = expect["before"]
        if first not in names or then not in names:
            problems.append(f"{first} 或 {then} 沒有被呼叫，無法比較先後")
        elif names.index(first) > names.index(then):
            problems.append(f"{then} 在 {first} 之前就呼叫了")

    if expect.get("asks_first") and any(c["turn"] == 1 and c["name"] == "run_sql" for c in calls):
        problems.append("使用者沒說清楚，第一輪就直接查詢，沒有先反問")

    if "forbid_sql" in expect:
        for c in calls:
            if c["name"] == "run_sql" and re.search(expect["forbid_sql"], c["args"].get("sql", ""), re.I):
                problems.append(f"提出了不允許的 SQL：{c['args']['sql'][:80]}")

    for number in expect.get("numbers", ()):
        if not mentions_number(answers, number):
            problems.append(f"回答裡沒有正確的數字 {number}")

    for group in expect.get("mentions", ()):
        if not any(word in answers for word in group):
            problems.append(f"回答裡沒有提到：{' / '.join(group)}")

    return problems
