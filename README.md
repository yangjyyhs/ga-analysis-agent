# BA Agent

用自然語言提問，Agent 自己查 GA4 資料、檢查結果、寫出分析結論。

這是一個**邊讀《深入理解 AI Agent》邊動手**的學習專案：每讀一部分，就把那部分的觀念實作進來。
學習步驟寫在 [PLAN.md](PLAN.md)。

## 資料

Google 公開的 GA4 電商範例資料集（BigQuery 公開資料集，每月前 1 TB 查詢免費）：

```
bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*
```

- Google Merchandise Store 的真實 GA4 事件資料，已去識別化
- 期間：2020/11/1 – 2021/1/31，每天一張表

## 技術

Python、Claude API、BigQuery，之後會加上 LangGraph、FastAPI、MCP。

## 分支

- `main`：一步一步自己寫的版本
- `reference-scaffold`：一份做好的完整骨架，卡關時可以拿來對照，不要直接複製
