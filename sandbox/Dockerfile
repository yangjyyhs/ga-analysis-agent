# 執行 LLM 產生的 Python（畫圖、統計）用的沙盒映像檔（書第 4、5 章）
# 套件事先裝好，執行時不需要網路。
FROM python:3.12-slim

RUN pip install --no-cache-dir pandas==2.2.3 matplotlib==3.9.2 \
    && useradd --create-home --uid 1000 sandbox

USER sandbox
WORKDIR /workspace
