"""知識庫檢索（RAG，書第 3 章）。

knowledge/ 底下放的是「怎麼查」的知識，不是數據本身：
- schema/   欄位說明
- metrics/  指標定義
- examples/ 問題 → 正確 SQL 的範例（動態 few-shot）
- lessons/  踩坑紀錄（第 9 章的持續進化會一直往這裡加）

第一版用純 Python 的關鍵字打分（BM25 簡化版），不需要向量資料庫。
TODO（第 3 階段）：改成「稀疏 + 稠密」混合檢索，再加 reranker。
"""

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .config import settings

_WORD = re.compile(r"[a-z0-9_]+")
_CJK_RUN = re.compile(r"[一-鿿]+")


@dataclass(frozen=True)
class Chunk:
    source: str  # 例如 metrics/conversion_rate.md#轉換率
    doc_type: str  # schema / metrics / examples / lessons
    text: str


def tokenize(text: str) -> list[str]:
    """英文取單字，中文取兩字一組（bigram），讓中英混合的查詢都能比對。"""
    lowered = text.lower()
    tokens = _WORD.findall(lowered)
    for run in _CJK_RUN.findall(lowered):
        tokens += [run[i : i + 2] for i in range(len(run) - 1)] or [run]
    return tokens


def split_markdown(path: Path, root: Path) -> list[Chunk]:
    """依 `## ` 標題切塊：一個指標、一個範例就是一塊，SQL 不會被切斷。"""
    rel = path.relative_to(root).as_posix()
    doc_type = rel.split("/", 1)[0]
    chunks: list[Chunk] = []
    current_title, current_lines = path.stem, []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            if "".join(current_lines).strip():
                chunks.append(Chunk(f"{rel}#{current_title}", doc_type, "\n".join(current_lines).strip()))
            current_title, current_lines = line[3:].strip(), [line]
        else:
            current_lines.append(line)
    if "".join(current_lines).strip():
        chunks.append(Chunk(f"{rel}#{current_title}", doc_type, "\n".join(current_lines).strip()))
    return chunks


@lru_cache(maxsize=1)
def load_chunks(root: Path = settings.knowledge_dir) -> tuple[Chunk, ...]:
    chunks: list[Chunk] = []
    for path in sorted(root.rglob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        chunks += split_markdown(path, root)
    return tuple(chunks)


def search(query: str, k: int = 5, doc_type: str | None = None, chunks=None) -> list[Chunk]:
    chunks = list(chunks if chunks is not None else load_chunks())
    if doc_type:
        chunks = [c for c in chunks if c.doc_type == doc_type]
    if not chunks:
        return []

    docs = [Counter(tokenize(c.text + " " + c.source)) for c in chunks]
    avg_len = sum(sum(d.values()) for d in docs) / len(docs)
    df = Counter(t for d in docs for t in d)
    n = len(docs)

    def bm25(doc: Counter, k1: float = 1.5, b: float = 0.75) -> float:
        length = sum(doc.values())
        score = 0.0
        for term in set(tokenize(query)):
            if term not in doc:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            tf = doc[term]
            score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * length / avg_len))
        return score

    scored = sorted(((bm25(d), c) for d, c in zip(docs, chunks)), key=lambda x: x[0], reverse=True)
    return [c for s, c in scored[:k] if s > 0]


def format_results(chunks: list[Chunk]) -> str:
    if not chunks:
        return "（知識庫沒有找到相關內容）"
    return "\n\n".join(f"[來源：{c.source}]\n{c.text}" for c in chunks)
