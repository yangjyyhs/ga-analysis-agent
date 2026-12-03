# GA Analysis Agent V1 規格文件

## 1. 專案目標

做一個能自己查詢 BigQuery、自己驗證結果的分析 Agent，並透過這個專案學會 LangGraph + LangChain + Langfuse 的串接。

V1 的成功標準：**流程正確、結果可驗證、答案能解釋。**

## 2. 技術架構

| 元件 | 用途 |
|---|---|
| LangGraph | 流程控制：節點、分支、重試迴圈、Human-in-the-Loop、checkpointer |
| LangChain | 聊天模型（`ChatAnthropic` 或 `ChatGoogleGenerativeAI`，用 `.env` 的 `GA_AGENT_PROVIDER` 切換）、`@tool`、訊息型別 |
| Langfuse | Tracing、成本追蹤、評分、測試集 |
| BigQuery | 資料來源。開發時先用 Python client，M5 改成 MCP |
| 測試資料 | `bigquery-public-data.ga4_obfuscated_sample_ecommerce` |
| 前端 | 單一 HTML 檔的聊天視窗，透過 HTTP 和 Agent 溝通，可以產生 Dashboard（M7） |

## 3. 流程設計

```
[規劃] → [需要反問?] ─是→ ⏸ 等使用者補充
            ↓ 否
[查 schema] → [寫 SQL] → [安全檢查] → [dry run 估算] ─┬─ ≤2GB  → [執行] → [驗證] ─┬─ 通過 → [總結]
                ↑                                    └─ >2GB  → ⏸ 等使用者同意 ─┘          │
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

**F3. 2GB Human-in-the-Loop**

- dry run 是一般的程式節點，不是 LLM 的 tool，所以每次都會經過、不能被跳過
- 估算超過 2GB 時用 `interrupt()` 暫停，列出「這個 query 預估掃描 X GB，已超過 2GB」，使用者同意才執行
- 門檻定為 2GB：GA4 範例資料集全部只有 3.34 GB，2GB 永遠觸發不到

**F4. 測試集**

- 用 GA4 公開資料集準備 20～30 題，標準答案的 SQL 要手寫並確認過
- 比對 Agent 算出的數字，容許小誤差
- 放進 Langfuse Datasets，每次修改 prompt 或流程後都重跑一次

**F5. SQL 安全防護**

- 程式層：只允許 SELECT，擋掉 DELETE、DROP、UPDATE、INSERT 這類寫入指令
- 權限層：service account 只給 BigQuery Data Viewer 和 Job User

**F6. 指標定義檔**

- 寫清楚每個指標怎麼算，例如新訪客、session、轉換率
- 放在 `src/ga_analysis_agent/skills/references/metrics.md`，規劃節點和寫 SQL 節點需要時才讀取（見第 6 節的漸進式揭露）

**F7. 問題不清楚時先反問**

- 規劃節點判斷問題缺少哪些資訊（時間範圍、國家、轉換的定義）
- 重用 F3 的 `interrupt()` 機制暫停，等使用者補充後再繼續

**F8. 回答附上依據**

每個答案都包含：

- 使用的 SQL
- 掃描量（GB）
- 做了哪些假設
- 驗證結果

### 前端功能（M7）

**F11. 聊天視窗**

- 一個 HTML 檔就能打開，不需要另外安裝或編譯前端專案
- 透過 HTTP API 和 Agent 溝通，畫面上顯示「思考中」和經過的時間
- F3 的 2GB 確認改成畫面上的按鈕：Agent 暫停時跳出「預估掃描 X GB，要執行嗎？」，按下同意才繼續

**F12. LLM 產生 Dashboard**

- LLM **不直接寫 HTML 或 CSS**，只輸出「圖表規格」（JSON）：圖表類型、要用哪些欄位、標題、說明
- 前端用固定的圖表元件，把圖表規格和查詢結果畫成 Dashboard
- 圖上的數字一定來自 SQL 的查詢結果，不是 LLM 自己寫的，這樣才能驗證
- 這樣做的好處：不會執行 LLM 產生的程式碼（比較安全）、每張圖風格一致、換圖表函式庫時 prompt 不用改

**F13. 使用者自訂風格**

- 風格寫在一個主題檔裡（顏色、字體、圓角、圖表色盤、間距），由使用者自己定義
- LLM 看不到也改不了主題檔；改了主題檔，所有 Dashboard 一起換風格
- 聊天視窗和 Dashboard 共用同一份主題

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

每種分析方法各寫一份 `SKILL.md`。Skill 只放**分析方法**；單一指標的算法放在 `references/`（2026-12-03 決定）。

- ✅ 購買漏斗分析（`purchase-funnel`，2026-12-03）
- 之後可能加：期間比較、留存、趨勢、RFM 分群

### 放在哪裡

```
src/ga_analysis_agent/skills/
├── purchase-funnel/SKILL.md
└── references/
    ├── metrics.md       ← F6 指標定義，所有 skill 共用
    └── metrics-sql.md   ← 每個指標的 SQL
```

放在套件裡面，因為 skill 是 Agent 執行時要讀的內容，跟 `prompts.py` 一樣屬於程式的一部分，部署時會一起帶走。
每個 `SKILL.md` 開頭用 `name` 和 `description`（YAML frontmatter），格式沿用 Anthropic Agent Skills。

### 漸進式揭露（progressive disclosure）

用「**目錄 + 工具**」的做法（2026-12-03 決定，取代原本的「規劃節點」）：跟 Claude Code、OpenAI Codex 一樣，圖不用加節點，LLM 自己決定什麼時候載入。

| 層 | 內容 | 什麼時候放進對話 |
|---|---|---|
| 1 | 每個 skill 的 `name` + `description`，以及 references 的檔名 | **啟動時自動掃描** `skills/`，放進 system prompt 的 `<skills>`；新增 skill 不用改程式 |
| 2 | 被選中的那份 `SKILL.md` 全文 | LLM 呼叫 `load_skill(name)` 工具時，以 ToolMessage 加進 messages |
| 3 | `references/` 裡的檔案 | LLM 呼叫 `read_reference(name)` 工具時；只能讀 `references/` 裡的檔名，不能用路徑 |

程式在 `skill_loader.py`（掃描、目錄）和 `tools.py`（兩個工具）。每次載入都會寫進 log（「選用 Skill：…」、「讀取 Reference：…」），Langfuse 也看得到工具呼叫。

原因：skill 越多，全部放進 prompt 就越貴、越慢，LLM 也越容易搞混。
第 1 層要寫好 `description`，要寫成路由條件（什麼時候用、什麼時候不用），因為 LLM 只靠它決定要不要載入（跟 tool 的 docstring 是同一個道理）。

## 7. 開發里程碑

| 階段 | 內容 | 對應功能 |
|---|---|---|
| M1 | `ChatAnthropic` 搭配執行 SQL 的 tool，接上 Langfuse | F1 |
| M2 | 改寫成 LangGraph，加入安全檢查、dry run 和 2GB 門檻 | F1、F3、F5 |
| M3 | 加入驗證節點和重試迴圈，建立測試集 | F4 |
| M4 | 加入規劃節點、Skill（含漸進式揭露的載入方式）、指標定義和反問機制 | F6、F7 |
| M5 | 管理 history、回答附上依據、BQ 連線改成 MCP | F2、F8 |
| M6 | 成本追蹤與 README | F9、F10 |
| M7 | 前端聊天視窗、LLM 產生 Dashboard、自訂風格 | F11、F12、F13 |

## 8. V1 不做的項目

- RAG（留給第二個 Agent，例如 VOC 分析）
- 多個 Agent 協作
- 正式部署和多人登入（M7 的前端先在自己電腦上用）
- 跨對話的長期記憶

## 9. 注意事項

- `claude-sonnet-5-5` 不支援強制 `tool_choice`，而 LangChain 的 `with_structured_output` 預設會用這種方式，會直接回 400。需要結構化輸出時改用 `method="json_schema"`，實作時再確認一下裝的 `langchain-anthropic` 版本有沒有支援
- 舊教學裡的 `AgentExecutor` 和 Chain 可以跳過，流程控制都交給 LangGraph
- dry run 不收費，所以拿大表來測試 2GB 門檻也很安全

---

## 10. 待決定的問題（邊做邊回答）

| # | 問題 | 預計在哪個階段決定 | 決定 |
|---|---|---|---|
| 1 | `interrupt()` 需要 checkpointer，M2 就要先接 `InMemorySaver` | M2 | |
| 2 | State 是否加上 `messages`、`error`、`skill`、`clarification` | M2 / M4 | |
| 3 | 安全檢查沒過、使用者拒絕 >2GB、SQL 執行報錯、重試用完，各走哪條路 | M2 / M3 | |
| 4 | 使用者同意 >2GB 後，`maximum_bytes_billed` 要設多少 | M2 | 不做（2026-12-01）：沙盒模式每月 1 TiB 用完就停止、不會收費，check_sql 已足夠 |
| 5 | SELECT 檢查用 `sqlglot` 解析，還是用 dry run 的 `statement_type` | M2 | 兩個都用（2026-12-02）：先用 sqlglot 在本機擋下，不送到 BigQuery；dry run 的 statement_type 當備援 |
| 6 | 「查 schema」用程式還是 LLM；schema 說明檔放哪 | M4 | |
| 7 | 驗證檢查依分析類型（playbook）決定 | M3 / M4 | |
| 8 | 前端的後端 API：用 `langgraph dev` 內建的 API，還是自己用 FastAPI 包一層 | M7 | |
| 9 | 圖表函式庫：ECharts、Vega-Lite 還是 Chart.js（影響「圖表規格」的格式） | M7 | |
| 10 | 主題檔的格式：CSS 變數，還是 JSON 的 design tokens；使用者要先提供風格 | M7 | |
| 11 | Dashboard 要不要能存檔或分享，還是只在聊天視窗裡看 | M7 | |
| 8 | 測試集答案是表格時怎麼比對 | M3 | |
| 9 | BigQuery 本機登入：`gcloud` 個人帳號，還是 service account | M1 | |
| 10 | Langfuse 用雲端還是自架 | M1 | |
