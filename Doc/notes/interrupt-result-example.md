# 筆記：interrupt 時 result 長什麼樣子

接續 [state-messages-example.md](state-messages-example.md)，這份看的是**查詢超過門檻、圖暫停問使用者**時，`agent.py` 的 `run()` 每一步拿到的 `result`。

> 數字和 ID 都是編的，只用來展示結構。門檻用測試時的 1GB（正式是 20GB）。

## 情境

```
run("給我三個月所有事件的完整原始資料，每個欄位都要", "a1b2c3d4", approve=...)

第 1 次 invoke：
  [0] Human  →  llm  →  [1] AI(tool_calls: run_sql SELECT *)
             →  route 看到 run_sql → check_cost
             →  dry run 估 3.34 GB > 1 GB → interrupt()  ⏸ 暫停

approve(request) → 使用者回答 y 或 n

第 2 次 invoke（Command(resume=...)）：
  y → check_cost 重跑、放行 → tools → [2] Tool(結果) → llm → [3] AI(回答) → END
  n → check_cost 重跑、回 [2] Tool(拒絕原因) → llm → [3] AI(改寫或說明) → …
```

## ① 第 1 次 invoke：被暫停的 result

```python
result = graph.invoke({"messages": [HumanMessage(question)]}, config=config)
```

```python
result = {
    # State 的內容：停在 check_cost 之前，所以只有問題和 LLM 想執行的 SQL
    "messages": [
        # [0] agent.py 傳進去的問題
        HumanMessage(
            content="給我三個月所有事件的完整原始資料，每個欄位都要",
            id="msg-001",
        ),
        # [1] LLM 決定用 run_sql，但還沒執行（卡在 check_cost）
        AIMessage(
            content="",
            tool_calls=[{
                "name": "run_sql",
                "args": {"sql": "SELECT * FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`"},
                "id": "call-001",
                "type": "tool_call",
            }],
            id="msg-002",
        ),
    ],

    # 不是 State 的欄位：LangGraph 額外放進來，告訴你「圖暫停了」
    "__interrupt__": [
        Interrupt(
            value={                       # ← 就是 check_cost_node 傳給 interrupt() 的 dict
                "type": "approve_query",
                "total_bytes": 3_586_297_692,      # 3.34 GB
                "threshold_bytes": 1_073_741_824,  # 1 GB（正式是 20 GB = 21_474_836_480）
                "cost_usd": 0.0204,                # 3.34 GB ÷ 1024 × US$6.25/TiB
                "free_tib_per_month": 1,
                "sql": ["SELECT * FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`"],
            },
            id="int-9f3c…",               # 分辨是哪個暫停點用的
        ),
    ],
}
```

## ② 取出要問的內容，交給 approve

```python
while result.get("__interrupt__"):              # 有這個 key → 進迴圈
    request = result["__interrupt__"][0].value  # ① 裡的那個 dict
    answer = approve(request)                    # → __main__.py 的 _ask_approval
```

`_ask_approval` 從 `request` 取出數字，終端機顯示：

```
⚠️  這次查詢預估掃描 3.34 GB，超過 1.00 GB 的門檻
   預估費用：約 US$0.02（BigQuery 每月前 1 TB 免費，額度內不會收費）
   要執行嗎？(y/n)：y
```

輸入 `y` → `answer = True`；其他 → `False`。完整 SQL 只寫進 log，不印在畫面上。

## ③-A 回答 y：第 2 次 invoke 的 result

```python
result = graph.invoke(Command(resume=True), config=config)
```

`check_cost_node` 從頭重跑，這次 `interrupt()` 直接回傳 `True`，放行到 `tools`。

```python
result = {
    "messages": [
        HumanMessage(...),   # [0] 同上
        AIMessage(...),      # [1] 同上（tool_calls: run_sql）

        # [2] tools_node 真的執行了 SQL
        ToolMessage(
            content="共 4295584 筆，前 20 筆：\n{'event_date': '20201101', 'event_name': 'page_view', …}\n…",
            tool_call_id="call-001",
            id="msg-003",
        ),

        # [3] LLM 看完結果寫的回答
        AIMessage(
            content="資料集三個月共有 4,295,584 筆事件。原始資料太多無法全部列出，以下是前 20 筆的欄位說明……",
            id="msg-004",
        ),
    ],
    # 沒有 "__interrupt__"：這次跑到 END，沒有暫停
}
```

`result.get("__interrupt__")` 是 `None` → 離開 while → `run()` 回傳 `result["messages"][-1].text`。

## ③-B 回答 n：第 2 次 invoke 的 result

```python
result = graph.invoke(Command(resume=False), config=config)
```

`check_cost_node` 重跑，`interrupt()` 回傳 `False`，**不執行 SQL**，自己回一則 ToolMessage 給 LLM。

```python
result = {
    "messages": [
        HumanMessage(...),   # [0]
        AIMessage(...),      # [1]（tool_calls: run_sql SELECT *）

        # [2] 不是 tools_node 產生的，是 check_cost_node 產生的
        ToolMessage(
            content="使用者不同意執行：這次查詢預估掃描 3.34 GB，超過 1.00 GB 的門檻。"
                    "請改寫成掃描量更小的查詢（例如縮短日期範圍、只選需要的欄位），"
                    "或向使用者說明為什麼需要這麼大的掃描量。",
            tool_call_id="call-001",   # 對應 [1] 的工具呼叫，LLM API 要求一定要有
            id="msg-003",
        ),

        # [3] LLM 看到被拒絕，改成說明（也可能改寫成小查詢 → 再走一次 check_cost）
        AIMessage(
            content="完整原始資料掃描量約 3.34 GB。建議改成只看特定日期或特定欄位，例如……",
            id="msg-004",
        ),
    ],
}
```

如果 LLM 改寫的 SQL **還是**超過門檻，這次的 result 會**再帶著** `__interrupt__`，while 迴圈會再問一次。

## 重點整理

| 問題 | 答案 |
|---|---|
| result 是什麼？ | 圖跑完（或暫停）時的 State（dict），暫停時多一個 `__interrupt__` |
| `__interrupt__` 存在 State 裡嗎？ | 不在。只是 invoke 回傳時附上的通知 |
| `.value` 從哪來？ | `check_cost_node` 裡 `interrupt(...)` 傳進去的 dict |
| 答案怎麼送回 node？ | `Command(resume=答案)` → 變成 `interrupt()` 的回傳值 |
| `__interrupt__` 會被刪掉嗎？ | 不會刪，是下一次 invoke 回傳新的 dict，`result =` 整個換掉 |
| 為什麼用 while 不用 if？ | 拒絕後 LLM 改寫的 SQL 可能又超過門檻，要能再問 |
