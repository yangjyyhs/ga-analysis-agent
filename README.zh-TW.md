# GA Analysis Agent

[English](README.md) · **繁體中文**

電商數據分析的 AI Agent。用自然語言提出商業問題，Agent 會自己寫 BigQuery SQL 查詢 GA4 事件資料、檢查結果，回答時附上數字、推理過程和實際執行的 SQL。

```
你：12 月的購買流程，哪一步流失最多？是哪一群人流失？

Agent：流失最多的是「看商品 → 加入購物車」（31.1%）。各國家和流量媒介跟整體的差距
       都不到 2 個百分點，流失是全面性的，不是集中在某一群人……
       [整體漏斗表・分群比較表・假設與驗證查詢・行動建議・SQL]
```

## 為什麼需要這個 Agent

通用的 LLM 會寫 SQL，但拿來分析數據時，常常犯同樣的錯：同一個指標每次定義都不一樣、忽略資料的追蹤缺口、把雜訊當成發現。這個 Agent 在模型外面加上電商分析的領域知識，讓答案一致、可以驗證。

| | 做什麼 |
|---|---|
| **分析 Skill** | 每種分析一份逐步的做法，問題需要時才載入。「購買漏斗」Skill 會找出流失最多的那一步，用國家和流量媒介切開；排除不明的值、人數太少的分群和不到 2 個百分點的差距；用另一條查詢驗證一個假設；每一條建議都對應到一個查到的數字 |
| **指標定義** | 使用者、購買者、訂單、營收、客單價、購買率、30 天首購率與回購率、漏斗各步、RFM、訂單號遺失率，全部共用同一份定義，而且每個指標都有標準 SQL，同一個問題每次都得到同一個數字 |
| **資料品質意識** | Agent 知道這份資料的追蹤缺口（缺訂單編號、缺 `add_to_cart`、訂單沒有金額），問題的期間碰到時，會在回答裡說明 |
| **SQL 防護** | 每條查詢先在本機解析（只允許單一條 `SELECT`），再到 BigQuery dry run，通過才執行。掃描量超過 2 GB 會暫停，先問你；SQL 有錯會交還給模型自己修正 |
| **先反問再分析** | 對象、期間、排序或指標不明確時，Agent 會先問你，不會自己猜 |
| **可觀測性** | 每一步都寫進本機的 log；也可以選擇用 [Langfuse](https://langfuse.com) 追蹤每一次 LLM 呼叫、工具呼叫和 token 用量 |

## 運作方式

```mermaid
flowchart LR
    Q([問題]) --> LLM
    LLM -- 回答 --> A([答案])
    LLM -- load_skill / read_reference --> T[tools]
    LLM -- run_sql --> C{check_sql}
    C -- "只有 SELECT、SQL 正確、≤ 2 GB<br/>（或你同意）" --> T
    C -- "擋下 / SQL 錯誤 / 你不同意" --> LLM
    T --> LLM
```

Agent 用 [LangGraph](https://langchain-ai.github.io/langgraph/) 建構。`check_sql` 是圖裡的一般節點，不是工具，所以模型沒辦法跳過它。要你同意時用 LangGraph 的 `interrupt()` 暫停，對話記憶用 checkpointer 保存。

Skill 採用**漸進式揭露**：

1. 啟動時自動掃描每個 `skills/*/SKILL.md`，把名稱和描述放進 system prompt，所以新增 Skill 不用改程式
2. 問題符合某個 Skill 時，模型呼叫 `load_skill` 讀取完整做法
3. 做法裡會指示模型用 `read_reference` 讀哪些參考文件（指標定義、SQL）

模型只讀這個問題需要的內容。每次載入都會寫進 log，所以看得到每個答案用了哪個 Skill、讀了哪些參考文件。

## 快速開始

**需要：**[uv](https://docs.astral.sh/uv/getting-started/installation/)、[gcloud CLI](https://cloud.google.com/sdk/docs/install)、一個 Google Cloud 專案（BigQuery 沙盒模式就可以，不用信用卡），以及 Claude 或 Gemini 的 API key。

```bash
git clone https://github.com/yangjyyhs/ga-analysis-agent.git
cd ga-analysis-agent
make start
```

第一次執行時，設定精靈會一步一步問你需要的值，每一步都當場驗證：

```
━━━ 步驟 1/5　選擇 LLM ━━━              Claude 或 Gemini
━━━ 步驟 2/5　API key ━━━               向供應商的 API 驗證（不會產生費用）
━━━ 步驟 3/5　登入 Google ━━━           開啟瀏覽器登入（gcloud ADC）
━━━ 步驟 4/5　GCP 專案 ━━━              對資料集做 BigQuery dry run（不會產生費用）
━━━ 步驟 5/5　Langfuse（選填）━━━       追蹤
```

輸入金鑰時不會顯示在畫面上。金鑰只存在 `.env`，這個檔案已經加進 `.gitignore`，而且只有你自己能讀。

| 指令 | 沒有 `make` 時 | 做什麼 |
|---|---|---|
| `make start` | `uv run ga-agent` | 開始對話；設定不完整時會先執行設定精靈 |
| `make setup` | `uv run ga-agent setup` | 重新執行設定精靈 |
| `make check` | | 檢查設定 |
| `make studio` | `uv run langgraph dev` | 用 LangGraph Studio 看圖 |

> macOS 的 `make` 包含在 Xcode Command Line Tools 裡（`xcode-select --install`）。沒有安裝的話，用 `uv run` 的指令就可以。

對話中輸入 `/new` 開新對話、`/exit` 離開。Agent 分析到一半時按 Ctrl+C，可以取消這一題。

## 資料

[GA4 混淆範例電商資料集](https://developers.google.com/analytics/bigquery/web-ecommerce-demo-dataset)：Google Merchandise Store 的真實 GA4 事件資料，期間 2020-11-01 到 2021-01-31。

```
bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*
```

查詢在你自己的 GCP 專案執行。一般問題掃描 70–100 MB，遠低於 BigQuery 每月 1 TiB 的免費額度。

## 專案結構

```
src/ga_analysis_agent/
├── graph.py, nodes.py, state.py   LangGraph 流程：llm → check_sql → tools
├── tools.py                       run_sql、load_skill、read_reference
├── prompts.py, ga4_rules.md       System prompt 和這份資料的查詢規則
├── skill_loader.py                掃描 Skill、產生目錄
├── skills/
│   ├── purchase-funnel/SKILL.md   購買漏斗流失分析
│   └── references/                指標定義和標準 SQL
├── setup_wizard.py, preflight.py  互動式設定、啟動前檢查
└── __main__.py                    終端機對話
Doc/
├── SPEC-v1.md                     規格和設計決策
└── notes/                         設計筆記（指標決策、prompt 設計等）
```

## 新增 Skill

建立 `src/ga_analysis_agent/skills/<名稱>/SKILL.md`，開頭寫 `name` 和 `description`，重新啟動 Agent 就可以了。`description` 要寫成路由規則：哪些問題該用、哪些不該用，因為模型只靠它決定要不要載入。詳見 [skills/README.md](src/ga_analysis_agent/skills/README.md)。

## 規劃中

- 更多 Skill：期間比較、留存、RFM 分群
- 人工驗證過答案的測試集，用 Langfuse Datasets 追蹤
- 改用 MCP 連接 BigQuery
- 網頁聊天介面，可以產生圖表和 Dashboard

## 參考資料

這個 Agent 的設計參考了以下這本書：「Agent = LLM + Context + Tools」的架構、在模型外面加上約束、驗證、糾正的 Harness、Skill 的漸進式揭露，以及讓 prompt 開頭固定以重用 KV Cache。

- 李博杰，《深入理解 AI Agent：設計原理與工程實踐》，[github.com/bojieli/ai-agent-book](https://github.com/bojieli/ai-agent-book)

## 授權

[MIT](LICENSE)

## 技術

Python 3.12 · LangGraph · LangChain · Claude / Gemini · BigQuery · Langfuse · sqlglot · uv
