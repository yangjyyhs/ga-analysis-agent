"""State：整張圖共用的資料，每個節點都讀它、改它。

M1 只需要對話紀錄 messages。
之後 M2 會加上規格裡的 sql、bytes_estimate、approved、result… 等欄位。
"""

from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class State(TypedDict):
    # add_messages = 節點回傳的新訊息會「接在後面」，不會覆蓋舊的
    # （跟你 langgraph_example 裡的 operator.add 作用一樣，但更聰明：
    #   同一個 id 的訊息會被取代，之後做 RemoveMessage 修剪歷史時會用到）
    messages: Annotated[list[AnyMessage], add_messages]
