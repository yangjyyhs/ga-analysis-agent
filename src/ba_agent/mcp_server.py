"""把 BA Agent 包成 MCP server（書第 4 章）。

接上之後，Claude Code、Cursor 等任何有 MCP client 的工具都能直接使用這些工具。
啟動（stdio）：python -m ba_agent.mcp_server

在 Claude Code 加入：
    claude mcp add ba-agent -- uv run --directory /path/to/ba-agent python -m ba_agent.mcp_server
"""

import json

from mcp.server.mcpserver import MCPServer  # mcp 2.x；1.x 時叫 FastMCP

from . import knowledge
from .graph import analyze
from .tools.bigquery import QueryRejected, run_query

mcp = MCPServer("ba-agent")


@mcp.tool()
def ask_analyst(question: str) -> str:
    """用自然語言提出 GA4 分析問題，回傳結論、關鍵數字和使用的 SQL。"""
    state = analyze(question)
    return f"{state.get('answer', '')}\n\n---\nSQL：\n{state.get('sql', '')}"


@mcp.tool()
def run_sql(sql: str) -> str:
    """直接執行一條唯讀的 BigQuery SELECT 查詢（會經過護欄檢查與掃描量上限）。"""
    try:
        return run_query(sql).to_prompt()
    except QueryRejected as exc:
        return f"錯誤：{exc}"


@mcp.tool()
def search_knowledge(query: str, doc_type: str = "") -> str:
    """搜尋指標定義、schema 說明、範例 SQL 和踩坑紀錄。
    doc_type 可填 schema / metrics / examples / lessons，空字串代表全部。"""
    hits = knowledge.search(query, k=5, doc_type=doc_type or None)
    return json.dumps([{"source": h.source, "text": h.text} for h in hits], ensure_ascii=False)


if __name__ == "__main__":
    mcp.run()
