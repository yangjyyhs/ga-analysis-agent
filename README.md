# GA Analysis Agent

用自然語言提問，Agent 自己查 GA4 資料、檢查結果、寫出分析結論。

這是一個**邊讀《深入理解 AI Agent》邊動手**的學習專案：每讀一部分，就把那部分的觀念實作進來。
文件都放在 [Doc/](Doc/)：

- [SPEC-v1.md](Doc/SPEC-v1.md)：V1 規格（目前照這份做）
- [PLAN.md](Doc/PLAN.md)：最早的學習計畫，留作參考
- [notes/](Doc/notes/)：讀書筆記

## 開始使用

1. 安裝 [uv](https://docs.astral.sh/uv/getting-started/installation/) 和 [gcloud](https://cloud.google.com/sdk/docs/install)（macOS：`brew install --cask google-cloud-sdk`）
2. 準備一個 GCP 專案，並啟用 BigQuery API
3. 執行設定腳本：安裝套件、建立 `.env`、登入 Google（會開啟瀏覽器）

   ```bash
   ./scripts/setup.sh
   ```

4. 打開 `.env`，填入你自己的值（欄位說明見 [.env.example](.env.example)）
5. 開始對話：

   ```bash
   uv run python -m ga_analysis_agent
   ```

缺少設定時，程式一啟動就會列出還差什麼、要怎麼補。

## 資料

Google 公開的 GA4 電商範例資料集（BigQuery 公開資料集，每月前 1 TB 查詢免費）：

```
bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*
```

- Google Merchandise Store 的真實 GA4 事件資料，已去識別化
- 期間：2020/11/1 – 2021/1/31，每天一張表

## 技術

Python、LangGraph、LangChain（Claude Sonnet 5.5）、Langfuse、BigQuery，之後會加上 MCP。

## 分支

- `main`：一步一步自己寫的版本
- `reference-scaffold`：一份做好的完整骨架，卡關時可以拿來對照，不要直接複製
