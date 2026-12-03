# Skills（分析 playbook）

Agent 執行時讀取的分析做法。規格見 Doc/SPEC-v1.md 第 6 節。

```
skills/
├── <skill 名稱>/SKILL.md   一個分析方法一個資料夾
└── references/            指標定義和 SQL，所有 skill 共用
```

## 漸進式揭露：用到才讀

1. 啟動時 `skill_loader.py` 自動掃描每個 SKILL.md 開頭的 `name` + `description`，放進 system prompt
2. LLM 判斷需要時，呼叫 `load_skill` 工具讀 SKILL.md 全文
3. SKILL.md 叫它讀、或要算指標時，呼叫 `read_reference` 工具讀 `references/` 裡的檔案

## 新增一個 skill

1. 開一個資料夾，例如 `retention/`
2. 放一個 `SKILL.md`，開頭寫 `name` 和 `description`（格式照 `purchase-funnel/SKILL.md`）
3. `description` 要寫清楚「什麼樣的問題該用、什麼時候不用」，LLM 只靠它決定要不要載入
4. 重新啟動 Agent，就會自動出現在目錄裡，不用改程式
5. SKILL.md 裡不要放真實的資料數字，例子用虛構的數字（LLM 讀到會直接抄答案）
