"""天气数据源契约。

换成和风/彩云/OpenWeather 时，只需实现 fetch() 并返回 DayForecast 列表，
规则层、建议层、渲染层都不改。
"""

from __future__ import annotations

from typing import Any, Protocol

from ..model import DayForecast


class ProviderError(RuntimeError):
    """数据源失败。reason 是稳定的机器可读原因，detail 给人看。"""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


class ForecastProvider(Protocol):
    name: str

    def fetch(self, elder: dict[str, Any], settings: dict[str, Any]) -> list[DayForecast]:
        ...
