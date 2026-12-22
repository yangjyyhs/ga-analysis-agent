"""第三類測試的評分程式（tests/conversations/_checks.py）本身也要驗證：該過的過、該擋的擋。"""

import pytest
from _checks import check, mentions_number, tool_calls
from _fakes import calls, sql
from langchain_core.messages import AIMessage, HumanMessage


@pytest.mark.parametrize("text, expected", [
    ("11 月營收是 $124,781，訂單 1,714 張", "124,781"),
    ("營收 124781.00 美元", "124,781"),
    ("營收約 124,780.6", "124,781"),
    ("購買率 1.82%", "1.82%"),
    ("購買率為 1.82 %", "1.82%"),
])
def test_number_found(text, expected):
    """寫法不同的同一個數字，都認得出來。"""
    assert mentions_number(text, expected)


@pytest.mark.parametrize("text, expected", [
    ("營收是 124,000", "124,781"),
    ("約 12.5 萬", "124,781"),  # 四捨五入到萬就不算：要給確切的數字
    ("購買率 1.86%", "1.82%"),
    ("1.82 位", "1.82%"),  # 不是百分比
    ("比率 0.0182", "1.82%"),
])
def test_number_not_found(text, expected):
    """數字不對、沒寫成百分比，都不算。"""
    assert not mentions_number(text, expected)


def test_tool_calls_know_which_turn():
    """記得每個工具呼叫發生在第幾個使用者訊息之後。"""
    messages = [HumanMessage("Q1"), AIMessage("要哪個月？"), HumanMessage("12 月"),
                calls(("read_reference", {"name": "metrics.md"})), sql("SELECT 1")]
    assert [(c["turn"], c["name"]) for c in tool_calls(messages)] == [(2, "read_reference"), (2, "run_sql")]


CALLS = [
    {"turn": 1, "name": "read_reference", "args": {"name": "metrics-sql.md"}},
    {"turn": 1, "name": "run_sql", "args": {"sql": "SELECT 1"}},
]


def test_all_expectations_met():
    """全部符合就沒有問題。"""
    expect = dict(tools={"run_sql"}, before=("read_reference", "run_sql"), numbers=["1,714"],
                  tool_args=("read_reference", {"name": "metrics-sql.md"}), mentions=[["訂單", "orders"]])
    assert check(expect, CALLS, "訂單數是 1,714") == []


@pytest.mark.parametrize("expect, answers, problem", [
    (dict(tools={"load_skill"}), "", "沒有呼叫 load_skill"),
    (dict(before=("run_sql", "read_reference")), "", "read_reference 在 run_sql 之前"),
    (dict(tool_args=("read_reference", {"name": "metrics.md"})), "", "沒有用"),
    (dict(asks_first=True), "", "沒有先反問"),
    (dict(forbid_sql=r"\bSELECT\b"), "", "不允許的 SQL"),
    (dict(numbers=["9,999"]), "1,714", "沒有正確的數字 9,999"),
    (dict(mentions=[["缺口", "追蹤"]]), "沒提到", "沒有提到：缺口 / 追蹤"),
])
def test_each_failure_is_reported(expect, answers, problem):
    """每一種不符合，都會報出原因。"""
    problems = check(expect, CALLS, answers)
    assert len(problems) == 1 and problem in problems[0], problems
