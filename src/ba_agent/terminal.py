"""命令列的顯示：轉圈圈 + 執行紀錄（log）。

- Spinner：等待回答時，在同一行轉圈圈並顯示經過秒數，讓使用者知道還在跑
- setup_logging：每一步在做什麼（呼叫 LLM、重試、執行 SQL…）只寫進 logs/ba-agent.log，
  不印在終端機，畫面保持乾淨；想知道細節時再打開檔案看

其他檔案（agent.py、nodes.py、tools.py）只管用 logging 寫 log，不用知道 log 最後寫到哪裡。
"""

import itertools
import logging
import sys
import threading
import time
from pathlib import Path

LOG_FILE = Path("logs/ba-agent.log")


class Spinner:
    """用法：with spinner: ...  在 with 區塊執行期間轉圈圈。"""

    FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

    def __init__(self, text: str = "Agent 執行中") -> None:
        self.text = text
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._start = 0.0

    def __enter__(self) -> "Spinner":
        self._stop.clear()
        self._start = time.monotonic()
        # 轉圈圈在另一個執行緒跑，主程式照常等 agent 的結果
        self._thread = threading.Thread(target=self._spin, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        # 不管成功、出錯或 Ctrl+C 都會執行：停止轉圈並清掉那一行
        self._stop.set()
        if self._thread:
            self._thread.join()
        with self._lock:
            self._clear_line()

    def _spin(self) -> None:
        for frame in itertools.cycle(self.FRAMES):
            if self._stop.is_set():
                return
            elapsed = time.monotonic() - self._start
            with self._lock:
                # \r 回到行首覆蓋同一行，看起來就是原地轉動
                sys.stdout.write(f"\r{frame} {self.text}…（{elapsed:.0f} 秒）")
                sys.stdout.flush()
            time.sleep(0.1)

    @staticmethod
    def _clear_line() -> None:
        sys.stdout.write("\r\033[K")
        sys.stdout.flush()


def setup_logging() -> None:
    """ba_agent 的 log 全部寫進 LOG_FILE；其他套件的 log 不寫，避免檔案被洗版。"""
    logger = logging.getLogger("ba_agent")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False  # 不往上傳給 Python 預設的 handler，所以不會出現在終端機

    LOG_FILE.parent.mkdir(exist_ok=True)
    file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    logger.addHandler(file_handler)
