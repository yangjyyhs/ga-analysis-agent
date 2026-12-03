"""命令列的顯示：讀取輸入 + 轉圈圈 + 執行紀錄（log）。

- read_line：讀使用者輸入的一行，中文可以正常刪除
- Spinner：等待回答時，在同一行轉圈圈並顯示經過秒數，讓使用者知道還在跑
- setup_logging：每一步在做什麼（呼叫 LLM、重試、執行 SQL…）只寫進 logs/ga-analysis-agent.log，
  不印在終端機，畫面保持乾淨；想知道細節時再打開檔案看

其他檔案（agent.py、nodes.py、tools.py）只管用 logging 寫 log，不用知道 log 最後寫到哪裡。
"""

import itertools
import logging
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

try:
    # 載入 readline 後，input() 改由 readline 處理按鍵，而不是交給終端機：
    # - 倒退鍵一次刪掉整個中文字（終端機自己處理時一次只刪 1 個 byte，中文字占 3 個，會留下壞掉的字元）
    # - 提示文字（「你：」）刪不掉
    # - 可以用上下鍵叫出之前輸入過的問題
    import readline  # noqa: F401
except ImportError:  # Windows 沒有 readline，退回終端機預設的行為
    pass

LOG_FILE = Path("logs/ga-analysis-agent.log")


def read_line(prompt: str) -> str:
    """讀使用者輸入的一行並去掉前後空白。Ctrl+D / Ctrl+C 照常丟出 EOFError / KeyboardInterrupt。

    萬一還是讀到壞掉的字元（例如沒有 readline 的環境），請使用者重新輸入，不讓程式當掉。
    """
    while True:
        try:
            return input(prompt).strip()
        except UnicodeDecodeError:
            print("（輸入的文字有無法辨識的字元，請重新輸入）")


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
        self._start = time.monotonic()
        self._start_thread()
        return self

    def __exit__(self, *exc) -> None:
        # 不管成功、出錯或 Ctrl+C 都會執行：停止轉圈並清掉那一行
        self._stop_thread()

    @contextmanager
    def paused(self) -> Iterator[None]:
        """暫時停止轉圈（例如要問使用者問題），with 區塊結束後接著轉，秒數繼續累計。"""
        self._stop_thread()
        try:
            yield
        finally:
            self._start_thread()

    def _start_thread(self) -> None:
        self._stop.clear()  # 放下旗子：上一次停止時舉起來了
        # 轉圈圈在另一個執行緒跑，主程式照常等 agent 的結果
        self._thread = threading.Thread(target=self._spin, daemon=True)
        self._thread.start()

    def _stop_thread(self) -> None:
        self._stop.set()  # 舉起旗子：叫轉圈圈的執行緒停下來
        if self._thread:
            self._thread.join()  # 等它真的停了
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
    """ga_analysis_agent 的 log 全部寫進 LOG_FILE；其他套件的 log 不寫，避免檔案被洗版。"""
    logger = logging.getLogger("ga_analysis_agent")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False  # 不往上傳給 Python 預設的 handler，所以不會出現在終端機

    LOG_FILE.parent.mkdir(exist_ok=True)
    file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    logger.addHandler(file_handler)
