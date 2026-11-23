# BA Agent

用 LangGraph + Claude + BigQuery 做的 GA4 資料分析 Agent。目的是實作《深入理解 AI Agent》的設計原則，README 有對照表。

## 指令
- 安裝：`uv sync`
- 測試（不需要網路）：`uv run pytest`
- 執行：`uv run ba-agent "問題"`
- 評估（會呼叫 Claude 和 BigQuery，要花錢）：`uv run python evals/run_evals.py`

## 約定
- 所有 Claude 呼叫都走 `src/ba_agent/llm.py` 的 `complete()`。
- system prompt 放在 `prompts.py`，內容固定；會變的內容放進 user 訊息（KV Cache 友好）。
- 新的安全規則寫在 `guardrails.py` 並補測試，不要只寫在 prompt 裡。
- 指標定義、欄位說明放 `knowledge/`；分析流程放 `skills/<name>/SKILL.md`。
- 改了 prompt、Skill 或知識庫之後，要跑評估確認沒有退步。
- 文件與註解使用繁體中文。
