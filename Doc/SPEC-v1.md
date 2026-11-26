# BA Agent V1 規格文件

## 1. 專案目標

做一個能自己查詢 BigQuery、自己驗證結果的分析 Agent，並透過這個專案學會 LangGraph + LangChain + Langfuse 的串接。

V1 的成功標準：**流程正確、結果可驗證、答案能解釋。**

## 2. 技術架構

| 元件 | 用途 |
|---|---|
| LangGraph | 流程控制：節點、分支、重試迴圈、Human-in-the-Loop、checkpointer |
| LangChain | `ChatAnthropic`（模型為 `claude-sonnet-5-5`）、`@tool`、訊息型別 |
| Langfuse | Tracing、成本追蹤、評分、測試集 |
| BigQuery | 資料來源。開發時先用 Python client，M5 改成 MCP |
| 測試資料 | `bigquery-public-data.ga4_obfuscated_sample_ecommerce` |

## 3. 流程設計

```
[規劃] → [需要反問?] ─是→ ⏸ 等使用者補充
            ↓ 否
[查 schema] → [寫 SQL] → [安全檢查] → [dry run 估算] ─┬─ ≤20GB → [執行] → [驗證] ─┬─ 通過 → [總結]
                ↑                                    └─ >20GB → ⏸ 等使用者同意 ─┘          │
                └──────────────── 失敗（最多重試 3 次）──────────────────────────────────────┘
```

State 欄位：`question`、`plan`、`sql`、`bytes_estimate`、`approved`、`result`、`validation_report`、`retries`、`answer`

## 4. 重點功能

### 必要功能

**F1. LangGraph + LangChain + Langfuse 串接**

- 用 `StateGraph` 定義上面的流程
- 模型透過 `ChatAnthropic` 呼叫
- 第一天就接上 Langfuse 的 `CallbackHandler`，每次執行都會留下 trace

**F2. History 管理**

- 清空：開新的 `thread_id` 就是全新對話，也要能從 checkpointer 刪除舊的 thread
- 修剪：對話太長時用 `trim_messages` 或 `RemoveMessage` 移掉舊訊息，保留最近的內容

**F3. 20GB Human-in-the-Loop**

- dry run 是一般的程式節點，不是 LLM 的 tool，所以每次都會經過、不能被跳過
- 估算超過 20GB 時用 `interrupt()` 暫停，列出「這個 query 預估掃描 X GB，已超過 20GB」，使用者同意才執行
- 執行時再設定 `maximum_bytes_billed`，作為 BigQuery 端的最後防線
- 測試時可以把門檻暫時調成 100MB，因為 GA4 範例資料集太小，觸發不到 20GB

**F4. 測試集**

- 用 GA4 公開資料集準備 20～30 題，標準答案的 SQL 要手寫並確認過
- 比對 Agent 算出的數字，容許小誤差
- 放進 Langfuse Datasets，每次修改 prompt 或流程後都重跑一次

**F5. SQL 安全防護**

- 程式層：只允許 SELECT，擋掉 DELETE、DROP、UPDATE、INSERT 這類寫入指令
- 權限層：service account 只給 BigQuery Data Viewer 和 Job User

**F6. 指標定義檔**

- 寫清楚每個指標怎麼算，例如新訪客、session、轉換率
- 放在 Skill 的 reference 檔裡，規劃節點和寫 SQL 節點都會讀取

**F7. 問題不清楚時先反問**

- 規劃節點判斷問題缺少哪些資訊（時間範圍、國家、轉換的定義）
- 重用 F3 的 `interrupt()` 機制暫停，等使用者補充後再繼續

**F8. 回答附上依據**

每個答案都包含：

- 使用的 SQL
- 掃描量（GB）
- 做了哪些假設
- 驗證結果

### 加分功能（等測試集跑起來之後再做）

- **F9. 每題成本**：在 Langfuse 同時記錄 LLM token 費用和 BQ 掃描量，算出回答一題的總成本
- **F10. README**：放上架構圖、測試集正確率，以及失敗案例的分析

## 5. 驗證節點的檢查項目

- NULL 比例是否異常
- 日期範圍是否完整，有沒有漏掉的天數
- 漏斗每一層的數字是否遞減
- 換一種寫法再算一次總數，結果是否一致
- 結果是否為空，或是數量級不合理

## 6. 分析 Skill（playbook）

每種分析類型各寫一份 markdown，由規劃節點選擇要用哪一份：

- 漏斗分析（可以從現有的 ga-funnel 改寫）
- 留存分析
- 趨勢分析

## 7. 開發里程碑

| 階段 | 內容 | 對應功能 |
|---|---|---|
| M1 | `ChatAnthropic` 搭配執行 SQL 的 tool，接上 Langfuse | F1 |
| M2 | 改寫成 LangGraph，加入安全檢查、dry run 和 20GB 門檻 | F1、F3、F5 |
| M3 | 加入驗證節點和重試迴圈，建立測試集 | F4 |
| M4 | 加入規劃節點、Skill、指標定義和反問機制 | F6、F7 |
| M5 | 管理 history、回答附上依據、BQ 連線改成 MCP | F2、F8 |
| M6 | 成本追蹤與 README | F9、F10 |

## 8. V1 不做的項目

- RAG（留給第二個 Agent，例如 VOC 分析）
- 多個 Agent 協作
- 前端介面（先用 LangGraph Studio 和 Langfuse 看執行過程）
- 跨對話的長期記憶

## 9. 注意事項

- `claude-sonnet-5-5` 不支援強制 `tool_choice`，而 LangChain 的 `with_structured_output` 預設會用這種方式，會直接回 400。需要結構化輸出時改用 `method="json_schema"`，實作時再確認一下裝的 `langchain-anthropic` 版本有沒有支援
- 舊教學裡的 `AgentExecutor` 和 Chain 可以跳過，流程控制都交給 LangGraph
- dry run 不收費，所以拿大表來測試 20GB 門檻也很安全

---

## 10. 待決定的問題（邊做邊回答）

| # | 問題 | 預計在哪個階段決定 | 決定 |
|---|---|---|---|
| 1 | `interrupt()` 需要 checkpointer，M2 就要先接 `InMemorySaver` | M2 | |
| 2 | State 是否加上 `messages`、`error`、`skill`、`clarification` | M2 / M4 | |
| 3 | 安全檢查沒過、使用者拒絕 >20GB、SQL 執行報錯、重試用完，各走哪條路 | M2 / M3 | |
| 4 | 使用者同意 >20GB 後，`maximum_bytes_billed` 要設多少 | M2 | |
| 5 | SELECT 檢查用 `sqlglot` 解析，還是用 dry run 的 `statement_type` | M2 | |
| 6 | 「查 schema」用程式還是 LLM；schema 說明檔放哪 | M4 | |
| 7 | 驗證檢查依分析類型（playbook）決定 | M3 / M4 | |
| 8 | 測試集答案是表格時怎麼比對 | M3 | |
| 9 | BigQuery 本機登入：`gcloud` 個人帳號，還是 service account | M1 | |
| 10 | Langfuse 用雲端還是自架 | M1 | |
