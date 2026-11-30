# 筆記：State 裡的 messages 實際長什麼樣子

用這個專案的設定模擬一段對話：工具是 `run_sql`，資料是 GA4 範例電商資料。

> 數字和 ID 都是編的，只用來展示結構。想看真的輸出，見最後一節。

## 情境

兩輪對話。第 1 輪第一次寫的 SQL 拼錯字，Claude 看到錯誤後修正重查，所以一次會出現所有訊息類型。

```
第 1 輪：run("2021 年 1 月有幾筆購買？", "a1b2c3d4")
  [0] Human  →  [1] AI(tool_calls)  →  [2] Tool(錯誤)
             →  [3] AI(tool_calls)  →  [4] Tool(成功)
             →  [5] AI(最終回答)  →  END

第 2 輪：run("那 12 月呢？", "a1b2c3d4")   ← 同一個 thread_id，會接著 [5] 之後
  [6] Human  →  [7] AI(tool_calls)  →  [8] Tool  →  [9] AI(最終回答)  →  END
```

## 四種訊息

| Class | 角色 | 誰產生 | 在哪裡 |
|---|---|---|---|
| `SystemMessage` | 系統指示 | 開發者 | `nodes.py` 的 `llm_node`，呼叫前臨時加上，**不存在 State 裡** |
| `HumanMessage` | 使用者 | 使用者 | `agent.py` 的 `run()` |
| `AIMessage` | 模型 | Claude | `llm_node` 的回傳值。可能是最終回答，也可能帶有 `tool_calls` |
| `ToolMessage` | 工具結果 | 工具函式 | `tools_node`，把 `run_sql` 的結果包起來 |

## 完整的 `state["messages"]`

```python
[
    # ━━━━━━━━━━ 第 1 輪：run("2021 年 1 月有幾筆購買？", "a1b2c3d4") ━━━━━━━━━━

    # [0] agent.py 傳進去的問題
    HumanMessage(
        content="2021 年 1 月有幾筆購買？",
        id="msg-001",
    ),

    # [1] llm_node：Claude 決定要查資料 → 帶有 tool_calls
    AIMessage(
        content=[
            {"type": "text", "text": "我來查一下 1 月的 purchase 事件數。"},
            {"type": "tool_use", "id": "toolu_01A", "name": "run_sql",
             "input": {"sql": "SELECT COUNT(*) AS purchases FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*` WHERE event_name = 'purchase' AND _TABLE_SUFIX BETWEEN '20210101' AND '20210131'"}},
        ],
        tool_calls=[
            {"name": "run_sql",
             "args": {"sql": "SELECT COUNT(*) AS purchases FROM ... _TABLE_SUFIX BETWEEN ..."},
             "id": "toolu_01A",
             "type": "tool_call"},
        ],
        usage_metadata={"input_tokens": 512, "output_tokens": 98, "total_tokens": 610},
        id="msg-002",
    ),
    # → route()：last.tool_calls 不是空的 → 走向 "tools"

    # [2] tools_node：執行 run_sql，SQL 拼錯字（SUFIX）→ 回傳錯誤訊息
    ToolMessage(
        content="SQL 執行失敗：400 Unrecognized name: _TABLE_SUFIX; Did you mean _TABLE_SUFFIX?",
        tool_call_id="toolu_01A",          # ← 對應 [1] 的 id
        id="msg-003",
    ),
    # → tools 固定接回 llm

    # [3] llm_node：Claude 看到錯誤，修正後再查一次（system prompt 第 2 點）
    AIMessage(
        content=[
            {"type": "text", "text": "欄位名稱拼錯了，修正後重查。"},
            {"type": "tool_use", "id": "toolu_01B", "name": "run_sql",
             "input": {"sql": "SELECT COUNT(*) AS purchases FROM ... _TABLE_SUFFIX BETWEEN '20210101' AND '20210131'"}},
        ],
        tool_calls=[
            {"name": "run_sql", "args": {"sql": "SELECT COUNT(*) ... _TABLE_SUFFIX ..."},
             "id": "toolu_01B", "type": "tool_call"},
        ],
        id="msg-004",
    ),

    # [4] tools_node：這次成功了
    ToolMessage(
        content="共 1 筆，前 1 筆：\n{'purchases': 1532}",
        tool_call_id="toolu_01B",
        id="msg-005",
    ),

    # [5] llm_node：Claude 直接回答，沒有 tool_calls
    AIMessage(
        content="2021 年 1 月共有 **1,532** 筆購買事件。\n\n使用的 SQL：\n```sql\nSELECT COUNT(*) AS purchases ...\n```",
        tool_calls=[],                    # ← 空的
        id="msg-006",
    ),
    # → route()：tool_calls 是空的 → END
    # → run() 回傳 messages[-1].text，也就是這一則


    # ━━━━━━━━━━ 第 2 輪：run("那 12 月呢？", "a1b2c3d4") ━━━━━━━━━━
    # checkpointer 先取出 [0]~[5]，add_messages 把新問題接在後面

    # [6]
    HumanMessage(content="那 12 月呢？", id="msg-007"),

    # [7] Claude 看得到前文，知道「12 月」是指 2020-12 的購買數
    AIMessage(
        content=[...],
        tool_calls=[{"name": "run_sql",
                     "args": {"sql": "... _TABLE_SUFFIX BETWEEN '20201201' AND '20201231'"},
                     "id": "toolu_02A", "type": "tool_call"}],
        id="msg-008",
    ),

    # [8]
    ToolMessage(content="共 1 筆，前 1 筆：\n{'purchases': 2087}",
                tool_call_id="toolu_02A", id="msg-009"),

    # [9]
    AIMessage(content="2020 年 12 月共有 **2,087** 筆，比 1 月多約 36%，可能和年底節慶有關。",
              tool_calls=[], id="msg-010"),
]
```

## 對照程式碼

| 觀察 | 對應程式碼 |
|---|---|
| `AIMessage.tool_calls` 是不是空的，決定接下來走 tools 還是 END | `nodes.py` 的 `route()` |
| `ToolMessage.tool_call_id` 一定要和 `tool_calls` 裡的 `id` 對上，Claude 才知道哪個結果對應哪一次呼叫 | `nodes.py` 的 `tools_node` |
| SQL 出錯時不讓程式當掉，而是把錯誤包成 `ToolMessage` 交給 Claude 自己修正 | `tools.py` 的 `run_sql` |
| 一次 `run()` 可能在 llm ⇄ tools 之間繞好幾圈（第 1 輪繞了 2 圈） | `graph.py` 的 `add_edge("tools", "llm")` |
| 新訊息「接在後面」而不是覆蓋 | `state.py` 的 `add_messages` |
| 第 2 輪看得到第 1 輪的內容 | `agent.py` 的 `thread_id` + `InMemorySaver` |
| `run()` 只取最後一則 | `agent.py` 的 `final_state["messages"][-1].text` |

## 容易誤會的地方

**1. `SystemMessage` 不在 State 裡**

`llm_node` 是在每次呼叫 Claude 前才臨時加在最前面：

```python
messages = [SystemMessage(SYSTEM_PROMPT)] + state["messages"]
```

所以 Claude 實際收到的是 `[System, [0], [1], ...]`，但 checkpointer 存的只有 `[0]` 之後的訊息。好處是改了 prompt 之後，舊對話也會直接套用新的 prompt。

**2. 同樣的工具資訊出現兩次**

| | `content` 裡的 `tool_use` | `tool_calls` |
|---|---|---|
| 是什麼 | Claude API 原始的格式 | LangChain 整理過的標準格式 |
| 參數欄位名稱 | `input` | `args` |
| 誰在用 | 下一次送回給 Claude 時，保持原樣 | 你的程式（`route`、`tools_node`） |

程式只要讀 `tool_calls` 就好。換成別家模型，這部分也不用改。

**3. `AIMessage.content` 可能是 list**

Claude 同時「說話」和「用工具」時，content 會是好幾個區塊（`text` 和 `tool_use`）。所以要取回答時用 `.text`，它會自動把所有文字區塊接起來。

**4. `tool_calls` 可能有好幾個**

Claude 可以一次要求呼叫多個工具（平行呼叫），所以 `tools_node` 用 for 迴圈處理，每個呼叫各產生一則 `ToolMessage`：

```python
[..., AIMessage(tool_calls=[A, B]), ToolMessage(tool_call_id=A), ToolMessage(tool_call_id=B)]
```

## 看真的輸出

在 Python 裡執行（會呼叫真的 Claude 和 BigQuery，需要 `.env` 裡有可用的 key）：

```python
from ga_analysis_agent import agent

tid = agent.new_thread_id()
agent.run("2021 年 1 月有幾筆購買？", tid)
agent.run("那 12 月呢？", tid)

state = agent.graph.get_state({"configurable": {"thread_id": tid}})
for i, m in enumerate(state.values["messages"]):
    print(f"[{i}] {type(m).__name__}")
    m.pretty_print()   # LangChain 內建的漂亮印出
```

或者用 LangGraph Studio（`langgraph dev`），點開每個節點看 State 的變化。
