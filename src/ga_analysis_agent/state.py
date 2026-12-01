"""State：整張圖共用的資料，每個節點都讀它、改它。

- messages：對話紀錄
- cost_check：check_cost 最近一次的檢查結果（給人看的，Langfuse / Studio 裡看得到）
"""

from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class State(TypedDict):
    # add_messages = 節點回傳的新訊息會「接在後面」，不會覆蓋舊的
    # （跟你 langgraph_example 裡的 operator.add 作用一樣，但更聰明：
    #   同一個 id 的訊息會被取代，之後做 RemoveMessage 修剪歷史時會用到）
    messages: Annotated[list[AnyMessage], add_messages]

    # check_cost 最近一次的結果，例如
    #   {"result": "under_threshold", "estimated": "0.0 MB", "threshold": "2.00 GB"}
    # 沒有 reducer → 每次直接覆蓋成最新的一次。只用來記錄，不影響走哪條路
    cost_check: dict
