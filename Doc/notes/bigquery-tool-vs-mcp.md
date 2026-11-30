# 筆記：BigQuery 工具的兩種做法：自己寫 vs MCP

這個專案目前是用 `google-cloud-bigquery` 套件，自己寫 `run_sql` 工具。
這份筆記把 MCP 的做法也寫出來，方便比較差別。

> MCP 的程式碼**還沒有在這個專案實際跑過**，只是示意。
> 套件的參數名稱和工具名稱可能會隨版本改變，實際使用時以官方文件和 `get_tools()` 印出的結果為準。

## 一張圖看差別

```
做法 A：自己寫工具（目前的做法）
  Claude → tools_node → run_sql（tools.py）→ google-cloud-bigquery → BigQuery

做法 B：MCP
  Claude → tools_node → MCP client ──MCP 協定──→ BigQuery MCP server → BigQuery
                        （langchain-mcp-adapters）  （Google 寫好的）
```

兩種做法的共同點：**到了 LangGraph 這一層，拿到的都是 LangChain 工具物件**。
所以 `bind_tools`、`TOOLS_BY_NAME`、`ToolMessage` 這些流程都一樣，差別只在「工具從哪裡來」。

## BigQuery 有兩種 MCP server

| | MCP Toolbox for Databases | Google 代管的遠端 MCP server |
|---|---|---|
| 是什麼 | Google 開源的程式，**自己在本機或伺服器上執行** | **Google 幫你架好**，直接連到網址就能用 |
| 連線方式 | stdio（agent 把它當成子程式啟動），或 HTTP | HTTP：`https://bigquery.googleapis.com/mcp` |
| 要不要安裝 | 要安裝 toolbox 程式，或透過 npx 執行 | 不用。啟用 BigQuery API 後就會一起啟用 |
| 認證 | 讀取本機的 gcloud 認證，專案用 `BIGQUERY_PROJECT` 環境變數指定 | Google Cloud 認證或 OAuth，**不接受 API key** |
| 狀態 | 已正式提供 | 2026 年 1 月時還是 Preview，要確認目前的狀態 |
| 適合 | 本機開發、想自己控制 server 設定 | 不想多維護一個程式 |

兩種都會提供類似這些工具：執行 SQL、列出 dataset、列出表格、查詢 dataset 和表格的資訊。

## 程式碼比較

### 做法 A：自己寫（目前 `tools.py`）

```python
from google.cloud import bigquery
from langchain_core.tools import tool

from ga_analysis_agent import config


@tool
def run_sql(sql: str) -> str:
    """在 BigQuery 執行一條 SQL 查詢，回傳前 20 筆結果和總筆數。"""
    try:
        client = bigquery.Client(project=config.GCP_PROJECT_ID)
        rows = client.query(sql).result()
    except Exception as e:
        return f"SQL 執行失敗：{e}"

    lines = [str(dict(row)) for _, row in zip(range(config.ROW_LIMIT), rows)]
    return f"共 {rows.total_rows} 筆，前 {len(lines)} 筆：\n" + "\n".join(lines)


TOOLS = [run_sql]
```

### 做法 B-1：MCP Toolbox（本機、stdio）

先安裝 adapter：`uv add langchain-mcp-adapters`

```python
# tools_mcp.py
from langchain_mcp_adapters.client import MultiServerMCPClient

from ga_analysis_agent import config

client = MultiServerMCPClient({
    "bigquery": {
        "transport": "stdio",
        # 用 npx 啟動 Toolbox，載入內建的 BigQuery 工具組
        "command": "npx",
        "args": ["-y", "@toolbox-sdk/server", "--prebuilt", "bigquery", "--stdio"],
        "env": {"BIGQUERY_PROJECT": config.GCP_PROJECT_ID},
    }
})


async def load_tools():
    return await client.get_tools()   # 回傳一組 LangChain 工具
```

### 做法 B-2：Google 代管的遠端 MCP server（HTTP）

```python
# tools_mcp.py
import google.auth
import google.auth.transport.requests
from langchain_mcp_adapters.client import MultiServerMCPClient


def _google_token() -> str:
    """用本機的 Google Cloud 認證換一個 access token（遠端 server 不接受 API key）。"""
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(google.auth.transport.requests.Request())
    return creds.token


client = MultiServerMCPClient({
    "bigquery": {
        "transport": "streamable_http",
        "url": "https://bigquery.googleapis.com/mcp",
        "headers": {"Authorization": f"Bearer {_google_token()}"},
    }
})


async def load_tools():
    return await client.get_tools()
```

這裡的 token 大約一小時後會過期，長時間執行的程式需要定期更新。

### 先看看拿到哪些工具

不管用 B-1 還是 B-2，先把工具印出來，確認名稱和說明：

```python
import asyncio
from ga_analysis_agent.tools_mcp import load_tools

tools = asyncio.run(load_tools())
for t in tools:
    print(t.name, "→", t.description[:60])
```

這和之前用 `run_sql.name`、`run_sql.description` 看說明書是一樣的道理。Claude 看到的就是這些內容。

## 換成 MCP 時，其他檔案要改哪些地方

**MCP 工具是 async 的**，所以整條呼叫鏈都要改成 async。這是最大的改動。

| 檔案 | 做法 A（目前） | 做法 B（MCP） |
|---|---|---|
| `tools.py` | `TOOLS = [run_sql]` | `TOOLS = await load_tools()`，要在 async 的環境裡載入 |
| `nodes.py` 的 `llm_node` | `llm.invoke(...)` | `await llm.ainvoke(...)`，函式改成 `async def` |
| `nodes.py` 的 `tools_node` | `tool.invoke(call["args"])` | `await tool.ainvoke(call["args"])`，函式改成 `async def` |
| `agent.py` 的 `run()` | `graph.invoke(...)` | `await graph.ainvoke(...)` |
| `__main__.py` | 直接呼叫 `agent.run()` | 用 `asyncio.run(...)` 包起來 |
| `graph.py` | 不用改 | 不用改（LangGraph 同時支援 sync 和 async 的 node） |

`tools_node` 改完大概是這樣：

```python
async def tools_node(state: State) -> dict:
    last = state["messages"][-1]
    results = []
    for call in last.tool_calls:
        output = await TOOLS_BY_NAME[call["name"]].ainvoke(call["args"])
        results.append(ToolMessage(content=output, tool_call_id=call["id"]))
    return {"messages": results}
```

另外也可以改用 LangGraph 內建的 `ToolNode`，它同時支援 sync 和 async 的工具。

## 優缺點比較

| | 做法 A：自己寫 | 做法 B：MCP |
|---|---|---|
| 開發速度 | 每個工具都要自己寫 | **一次就有好幾個現成的工具** |
| 程式碼 | 同步（sync），比較簡單 | 整條呼叫鏈都要改成 async |
| 輸出格式 | **自己決定**（`ROW_LIMIT`、文字格式） | server 決定。查出很多筆時，可能整段都會塞進 context |
| 錯誤處理 | 自己決定（錯誤回傳給 Claude 修正） | 看 server 怎麼實作 |
| 安全檢查 | **可以在工具裡加檢查**（只允許 SELECT、dry run） | 工具本身不一定有限制，要靠 GCP 權限來防護 |
| 架構 | 一個 Python 程式 | 多一個 MCP server（B-1 是本機子程式，B-2 是 Google 的服務） |
| 重複使用 | 只有這個專案能用 | Claude Code、Claude Desktop 等其他 MCP client 也能接同一個 server |
| 稽核 | 要自己記錄 | 遠端 server 執行的 query job 會帶上 `goog-mcp-server:true` 標籤，方便在 BigQuery 裡篩選 |

## 對這個專案的建議

SPEC 的核心是「**執行 SQL 之前一定要經過安全檢查和 dry run**」（F3、F5）。
如果讓 Claude 直接使用 MCP 的執行 SQL 工具，它就可以**繞過這些檢查**。

| 動作 | 建議 | 原因 |
|---|---|---|
| **探索類**：列出表格、查 schema | 可以用 MCP | 只讀 metadata，風險低，省去自己寫的時間 |
| **執行 SQL** | **繼續用自己的 node 或工具** | 必須經過安全檢查、dry run 和 2GB 門檻 |

混合使用的寫法：

```python
mcp_tools = await load_tools()
schema_tools = [t for t in mcp_tools if t.name in {"list_table_ids", "get_table_info"}]  # 只挑探索類

TOOLS = [run_sql, *schema_tools]   # 執行 SQL 用自己的，查 schema 用 MCP
```

如果真的要讓 MCP 執行 SQL，至少要讓它使用的 GCP 帳號**只有唯讀權限**
（例如 BigQuery Data Viewer + BigQuery Job User），從權限層面防止寫入或刪除。

## 參考資料

- [Connect LLMs to BigQuery with MCP（MCP Toolbox）](https://docs.cloud.google.com/bigquery/docs/pre-built-tools-with-mcp-toolbox)
- [Use the BigQuery MCP server（Google 代管的遠端 server）](https://docs.cloud.google.com/bigquery/docs/use-bigquery-mcp?hl=en)
- [Google Cloud Blog：使用代管的遠端 BigQuery MCP server 建立 agent](https://cloud.google.com/blog/products/data-analytics/using-the-fully-managed-remote-bigquery-mcp-server-to-build-data-ai-agents)
- [Codelab：MCP Toolbox for Databases 與 BigQuery（繁體中文）](https://codelabs.developers.google.com/mcp-toolbox-bigquery-dataset?hl=zh-tw)
