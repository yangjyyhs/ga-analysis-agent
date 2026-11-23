# 沙盒（第 4 階段）

LLM 寫的 Python 只在這個容器裡執行。資料流向：

```
run_sql（沙盒外，唯讀帳號）→ 結果存成 sandbox/workspace/data.csv
                                   ↓
              Docker 沙盒：沒有網路、只看得到 /workspace、30 秒逾時
                                   ↓
                 圖表與結果寫回 sandbox/workspace/
```

建置：

```bash
docker build -t ba-agent-sandbox sandbox/
```

執行（每個限制都有用途，見書第 4.6 節）：

```bash
docker run --rm --network none --memory 512m --cpus 1 --pids-limit 100 --read-only --tmpfs /tmp:size=100m -v "$PWD/sandbox/workspace:/workspace" ba-agent-sandbox timeout 30 python /workspace/script.py
```

注意：
- 不要掛載專案根目錄或家目錄，只掛 `sandbox/workspace`
- 不要把 `.env` 或 GCP 金鑰放進 workspace
- TODO：在 `src/ba_agent/tools/` 加一個 `run_python` 工具，包裝上面的指令
