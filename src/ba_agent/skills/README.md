# Skills（分析 playbook）

Agent 執行時讀取的分析做法。規格見 Doc/SPEC-v1.md 第 6 節，M4 才會接進流程。

```
skills/
├── funnel/SKILL.md       漏斗分析
├── retention/SKILL.md    留存分析
├── trend/SKILL.md        趨勢分析
└── references/metrics.md 指標定義，所有 skill 共用
```

## 漸進式揭露：用到才讀

1. 規劃節點只看每個 SKILL.md 開頭的 `name` + `description`，決定用哪一個
2. 選中之後，才把那份 SKILL.md 全文放進寫 SQL 節點的 prompt
3. `references/` 裡的檔案，SKILL.md 寫了要讀、LLM 真的需要時才讀

## 新增一個 skill

1. 開一個資料夾，例如 `cohort/`
2. 放一個 `SKILL.md`，開頭寫 `name` 和 `description`（格式照其他 skill）
3. `description` 要寫清楚「什麼樣的問題該用」，規劃節點只靠它挑 skill
