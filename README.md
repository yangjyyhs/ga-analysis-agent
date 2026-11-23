# BA Agent

用自然語言提問，Agent 自己查 GA4 資料、檢查結果、寫出分析結論。

> 「2021 年 1 月購買漏斗哪一步流失最多？」
> → 載入漏斗分析 Skill → 從知識庫找指標定義 → 寫 SQL → 在 BigQuery 執行 → 合理性檢查 → 獨立審核 → 產出結論

這個專案的目的，是把《深入理解 AI Agent》的設計原則實際做一遍。
資料使用 Google 公開的 GA4 電商範例資料集 `bigquery-public-data.ga4_obfuscated_sample_ecommerce`（2020/11/1 – 2021/1/31）。

## 架構

```
        CLI / FastAPI / MCP server
                    │
                    ▼
┌──────────────── LangGraph 工作流 ────────────────┐
│ route_skills → retrieve → write_sql → execute    │
│                              ▲          │        │
│                              │   ┌──────┴─────┐  │
│                              └───┤ 失敗就重試  │  │
│                                  └──────┬─────┘  │
│                                     review       │
│                                       │          │
│                                    answer        │
└──────────────────────────────────────────────────┘
      │              │                │
  skills/       knowledge/       BigQuery
 （做事手冊）   （RAG：怎麼查）   （唯讀帳號：數據）
```

## 書中觀念對照

| 書的觀念 | 章節 | 在這個專案的位置 |
|---|---|---|
| Agent = LLM + 上下文 + 工具 | 1 | `llm.py`、`state.py`、`tools/` |
| 先工作流、後自主 | 1 | `graph.py` 第一版是固定流程 |
| 三層護欄 | 1 | 上下文層：`prompts.py`；執行層：`guardrails.py`；資料層：唯讀服務帳號 |
| 提議者–審核者 | 1 | `graph.py` 的 `review` 節點，看不到撰寫者的推理 |
| KV Cache 友好 | 2 | `prompts.py` 的 system prompt 固定不變 |
| Skills 漸進式披露 | 2 | `skills.py`：平常只放簡介，用到才載入 |
| RAG | 3 | `knowledge.py` + `knowledge/` |
| 工具結果截斷 | 4 | `tools/bigquery.py` 只取前 N 筆、限制掃描量 |
| MCP | 4 | `mcp_server.py` |
| 沙盒 | 4、5 | `sandbox/`（第 4 階段接上） |
| 非同步 API | 6 | `api.py`：送出 → job_id → 查結果 |
| 評估 | 7 | `evals/` |
| 持續進化 | 9 | `knowledge/lessons/`：每次做錯就寫回來 |

## 開始使用

需要：[uv](https://docs.astral.sh/uv/)、Claude API 金鑰、可以查 BigQuery 的 GCP 專案（公開資料集每月前 1 TB 查詢免費）。

```bash
cp .env.example .env
```

```bash
uv sync
```

```bash
uv run pytest
```

```bash
uv run ba-agent "2021 年 1 月各裝置類型的 session 數？"
```

啟動 API：

```bash
uv run uvicorn ba_agent.api:app --reload
```

接到 Claude Code（MCP）：

```bash
claude mcp add ba-agent -- uv run --directory "$PWD" python -m ba_agent.mcp_server
```

執行評估：

```bash
uv run python evals/run_evals.py
```

### GCP 權限（資料層護欄）

建立一個服務帳號，只給這兩個角色：
- `BigQuery Data Viewer`（讀資料）
- `BigQuery Job User`（執行查詢）

把金鑰路徑填進 `.env` 的 `GOOGLE_APPLICATION_CREDENTIALS`。不要用有寫入權限的帳號。

## 開發路線

- [x] **第 1 階段：最小迴圈**：LangGraph 工作流 + BigQuery 查詢 + 護欄
- [ ] **第 2 階段：評估集**：補到 20–30 題，建立基準分數；加上 Pass@k、失敗歸因
- [ ] **第 3 階段：知識層**：擴充知識庫與 Skill；檢索改成混合檢索 + reranker；檢索也要評估（recall@k）
- [ ] **第 4 階段：Harness**：沙盒畫圖（`run_python` 工具）、更多合理性檢查
- [ ] **第 5 階段：API**：job 持久化、session 追問、身分驗證
- [ ] **第 6 階段：MCP**：改用 MCP 接 BigQuery，或擴充本專案的 MCP 工具
- [ ] **第 7 階段：進化閉環**：失敗案例 → 更新 Skill / 知識 → 重跑評估 → 確認進步

每個階段都要先跑評估，確認分數真的變好，再進下一階段。

## 專案結構

```
src/ba_agent/
  config.py        設定（都可用環境變數覆寫）
  llm.py           呼叫 Claude 的唯一入口
  graph.py         LangGraph 工作流
  state.py         工作流狀態
  prompts.py       各節點的 system prompt
  guardrails.py    SQL 護欄與結果合理性檢查
  knowledge.py     知識庫檢索（RAG）
  skills.py        Skill 載入
  tools/bigquery.py
  api.py           FastAPI
  mcp_server.py    MCP server
knowledge/         指標定義、schema、範例 SQL、踩坑紀錄
skills/            做事手冊（SKILL.md）
evals/             評估題目與執行腳本
sandbox/           執行 LLM 產生程式碼的 Docker 沙盒
tests/             不需要網路的單元測試
```
