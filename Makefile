# 常用指令。第一次使用直接 make start，缺什麼設定會一步一步問你。

.DEFAULT_GOAL := help
.PHONY: help start setup check lint studio code code-units code-flows metrics-sql

help: ## 列出所有指令
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  make %-12s %s\n", $$1, $$2}'

start: .venv ## 開始對話（設定不完整時會先帶你完成設定）
	@uv run ga-agent

setup: .venv ## 重新設定 LLM、API key、Google 登入、GCP 專案、Langfuse
	@uv run ga-agent setup

check: .venv ## 檢查設定是否完整
	@uv run python -c "from ga_analysis_agent import preflight; p = preflight.check(); print('\n'.join('  - ' + x for x in p) or '✅ 設定完整'); raise SystemExit(bool(p))"

lint: .venv ## 編譯檢查 + ruff + 載入 graph
	@uv run python -m compileall -q src
	@uvx ruff check src/ga_analysis_agent --select F,I,E9
	@uv run python -c "from ga_analysis_agent.graph import graph; print('graph OK')"

code: .venv ## 測程式本身（單元 + 流程），不連網路、不花額度
	@uv run pytest tests/code

code-units: .venv ## 只測單一函式：SQL 關卡、路由、重試、Skill 載入
	@uv run pytest tests/code/units

code-flows: .venv ## 只測整張圖的流程：ReAct 迴圈、擋下、暫停同意、多輪記憶
	@uv run pytest tests/code/flows

metrics-sql: .venv ## 檢查 metrics-sql.md：A dry run 都通過、B 數字跟確認過的一樣（連 BigQuery，用一點免費額度）
	@uv run pytest tests/metrics_sql

studio: .venv ## 用 LangGraph Studio 看圖和每一步的 State
	@uv run langgraph dev

.venv: pyproject.toml uv.lock
	@command -v uv >/dev/null 2>&1 || { echo "❌ 請先安裝 uv：https://docs.astral.sh/uv/getting-started/installation/"; exit 1; }
	@echo "📦 安裝套件…"
	@uv sync --quiet
	@touch .venv
