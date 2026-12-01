# 筆記：BA / 資料分析 Agent 的 System Prompt 怎麼設計

整理日期：2026-12-01。來源：《深入理解 AI Agent》第 2 章「提示工程：最佳化系統提示詞」，以及 Anthropic、Google BigQuery、Databricks、Snowflake 的官方文件。

## 1. 書中的概念（第 2 章）

| 概念 | 書上怎麼說 | 套到我們的 Agent |
|---|---|---|
| **聰明的新員工** | 檢驗標準：聰明的新員工讀完還不知道怎麼做，Agent 也不會知道 | 每一段都問：新進的分析師讀了會不會做？ |
| **流程驅動，不要規則堆砌** | 給 SOP：現在在哪一步、這一步的目標、做完去哪一步。實驗 2-4：把同樣的規則打亂順序，**任務成功率下降超過 30%** | 用「理解問題 → 確認定義 → 寫 SQL → 檢查 → 回答」組織，不要列一堆零散規則 |
| **業務規則細化** | 模糊的規則讓行為不穩定，要寫到「可執行」的程度；規則由懂業務的人定，工程師負責寫進去 | 「顧客」是誰、「最後一週」從哪天算，都要寫死，不讓 LLM 自己決定 |
| **語氣與風格** | 要簡潔就明說；大寫的 NEVER 留給真正關鍵的限制，用太多會被稀釋 | 只有「只能 SELECT」、「不能編數字」這種才用強烈語氣 |
| **結構化格式** | Markdown 給人看層次，XML 標籤給模型精確的語意 | 用 `<dataset>`、`<definitions>`、`<workflow>` 這類標籤分區 |
| **Few-shot 示例** | 規則說不清楚時，給 2–3 個涵蓋邊界情況的好例子；例子要固定，不要每次換（會破壞 KV Cache） | 放 2–3 條「問題 → 正確 SQL」，例如購買率、相對時間 |
| **KV Cache** | 固定的內容放前面，會變的放後面 | 不放今天日期、thread_id 這類會變的東西 |
| **Skills 漸進式揭露** | 系統提示詞會膨脹；只有目錄常駐，正文需要時才載入 | 每題都用到的放 prompt；某類分析才用到的放 Skill |
| **提示注入** | 分清「指令」和「資料」 | 查詢結果裡的文字只是資料，不是指令 |

## 2. 業界的做法

### Anthropic：Effective context engineering
- **「對的高度」（right altitude）**：介於兩種失敗之間——太死板的 if-else 規則，和太籠統的空話
- 用**最少但完整**的資訊描述期望的行為；不要塞一長串邊界情況
- **先用最小的 prompt 測試，看到失敗再補規則和例子**
- 資訊**需要時再取用**（just-in-time），不要全部預先塞進去

### Google BigQuery Conversational Analytics（資料 Agent）
system instructions 建議分成這幾塊：
- `system_instruction`：角色和語氣（例：電商的銷售分析師）
- `tables` / `fields`：表和欄位的說明
- `measures`：指標怎麼算
- `golden_queries`：問題 → 標準 SQL 的範例
- 另外放業務邏輯、回答格式、資料呈現規則（例：回答控制在 20 字內）
- 特別提到：**BigQuery 沒有語意層（semantic layer），所以 system instructions 特別重要**

### Databricks Genie
- **範例 SQL 比文字說明有效**；文字說明只放範例無法涵蓋的全域規則
- 指令要**少而聚焦**；寫清楚「什麼時候適用」和「什麼時候要反問」
- 文字規則和範例 SQL **不能互相矛盾**（例：文字說四捨五入到 2 位，範例 SQL 也要）
- 至少 5 條測試過的範例 SQL

### Snowflake Cortex Analyst
- 先把表、欄位、說明寫好，再加 **verified queries**（驗證過的查詢）處理特殊情況
- 自訂指令要具體，例：「沒有指定日期時，預設查最近一年」
- 釐清有歧義的詞，例：「活躍使用者」是什麼意思

### 其他實務文章的共識
- **schema 說明是基礎**：沒有 schema，LLM 會自己編表名和欄位
- **只讀**：只允許 SELECT
- 角色要具體（「資深 GA4 分析師」比「好用的助理」好）
- prompt 太長（約 2,000 字以上）就要拆，把參考資料移到工具或檔案

## 3. 共通的結構

把書和業界的做法合起來，一份資料分析 Agent 的 system prompt 通常有這幾塊：

1. **角色與讀者**：你是誰、回答給誰看
2. **資料說明**：資料集、期間、重要欄位、GA4 的特殊寫法
3. **業務定義**：指標和名詞的定義（顧客、購買率、相對時間怎麼算）
4. **做事流程（SOP）**：理解 → 有歧義就反問 → 寫 SQL → 執行 → 檢查結果 → 回答
5. **限制**：只能 SELECT、不能編數字、計算交給 SQL
6. **回答格式**：先講結論、數字、假設、SQL 放哪裡
7. **範例**：2–3 條問題 → 正確 SQL（golden queries）

## 4. 我們測試時遇到的問題，對應到哪一塊

| 問題 | 對應 |
|---|---|
| 編造「每天數百萬筆事件」 | 5. 限制：沒查過的數字不能說 |
| 自己判斷查詢太大而不查 | 4. 流程：大小交給系統判斷 |
| 以為 LIMIT 可以減少掃描量 | 2. 資料說明：BigQuery 的特性 |
| timestamp 心算錯 1 小時 20 分 | 5. 限制：計算和換算交給 SQL |
| 「第 20 筆」沒有排序 | 4. 流程：有歧義就反問 |
| 「最後一週」怎麼算 | 3. 業務定義：相對時間以資料集最後一天為準 |

## 來源

- 《深入理解 AI Agent：設計原理與工程實踐》第 2 章（本機：`~/Jayson_WorkSpace/ai-agent-book/book-zhtw/chapter2.zhtw.md`）
- [Anthropic — Effective context engineering for AI agents](https://anthropic.com/engineering/effective-context-engineering-for-ai-agents)
- [Google Cloud — Data agent system instructions](https://cloud.google.com/gemini/docs/conversational-analytics-api/data-agent-system-instructions)
- [Google Cloud — Authored context for BigQuery data sources](https://cloud.google.com/gemini/docs/conversational-analytics-api/data-agent-authored-context-bq)
- [Databricks — Genie best practices](https://docs.databricks.com/aws/en/genie/best-practices)
- [Snowflake — Best practices for semantic views and Cortex Analyst](https://www.snowflake.com/en/developers/guides/best-practices-semantic-views-cortex-analyst/)
- [Snowflake — Verified Query Repository](https://docs.snowflake.com/en/user-guide/views-semantic/verified-query-repository)
- [AWS — Best practices for text-to-SQL use cases with LLMs](https://builder.aws.com/content/2oRFLQEJj1RWA8OumcGD9lNv7JY/best-practices-for-text-to-sql-use-cases-with-llms)
