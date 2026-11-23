"""HTTP API（書第 6 章：非同步）。

一次分析可能要跑幾十秒，所以採用「送出 → 拿 job_id → 查結果」的模式：

    POST /analyze        {"question": "..."}  → {"job_id": "..."}
    GET  /jobs/{job_id}                       → 狀態與結果

啟動：uvicorn ba_agent.api:app --reload

TODO（第 5 階段）：
- job 改存到資料庫或 Redis（目前存在記憶體，重啟就消失）
- 加上 session_id，支援追問（把上一輪的 SQL 和結論帶進下一輪）
- 加上身分驗證
"""

import uuid

from fastapi import BackgroundTasks, FastAPI, HTTPException
from pydantic import BaseModel

from .graph import analyze

app = FastAPI(title="BA Agent")
_jobs: dict[str, dict] = {}


class AnalyzeRequest(BaseModel):
    question: str


def _run(job_id: str, question: str) -> None:
    try:
        _jobs[job_id] = {"status": "done", **analyze(question)}
    except Exception as exc:
        _jobs[job_id] = {"status": "error", "error": str(exc)}


@app.post("/analyze")
def submit(req: AnalyzeRequest, background: BackgroundTasks) -> dict:
    job_id = uuid.uuid4().hex
    _jobs[job_id] = {"status": "running", "question": req.question}
    background.add_task(_run, job_id, req.question)
    return {"job_id": job_id}


@app.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    if job_id not in _jobs:
        raise HTTPException(status_code=404, detail="job 不存在")
    return _jobs[job_id]
