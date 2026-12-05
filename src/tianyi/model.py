"""领域模型：预报、时段、异常、穿衣方案。

纯数据 + 少量派生属性，不依赖网络或渲染层。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

SEVERITY_ORDER = {"info": 1, "warn": 2, "danger": 3}

WEEKDAY_NAMES = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


@dataclass(frozen=True)
class Period:
    """一天中的一个时段（清晨/午后/傍晚）。"""

    label: str
    start_hour: int
    end_hour: int
    temp: float
    apparent: float

    @property
    def range_text(self) -> str:
        return f"{self.start_hour:02d}-{self.end_hour:02d}点"


@dataclass(frozen=True)
class DayForecast:
    date: str  # YYYY-MM-DD（地点本地时区）
    weekday: int  # 0=周一
    tmax: float
    tmin: float
    apparent_max: float
    apparent_min: float
    precip_prob: int
    precip_sum: float
    wind_max: float  # m/s
    uv_max: float | None = None
    humidity_min: float | None = None
    humidity_max: float | None = None
    pm25_max: float | None = None
    weather_code: int = 0
    periods: tuple[Period, ...] = ()

    @property
    def mean_temp(self) -> float:
        return (self.tmax + self.tmin) / 2

    @property
    def diurnal_range(self) -> float:
        return self.tmax - self.tmin

    @property
    def weekday_name(self) -> str:
        return WEEKDAY_NAMES[self.weekday % 7]

    def period(self, label: str) -> Period | None:
        for p in self.periods:
            if p.label == label:
                return p
        return None

    def period_temp(self, label: str, fallback: float) -> float:
        p = self.period(label)
        return p.temp if p else fallback


@dataclass(frozen=True)
class Anomaly:
    """一条可解释的异常天气判断。"""

    rule_id: str
    title: str
    severity: str  # info / warn / danger
    date: str
    detail: str
    advice: str
    evidence: dict[str, Any] = field(default_factory=dict)

    def dedupe_key(self, elder_id: str) -> str:
        return f"{elder_id}|{self.rule_id}|{self.date}|{self.severity}"

    @property
    def severity_rank(self) -> int:
        return SEVERITY_ORDER.get(self.severity, 0)


@dataclass(frozen=True)
class Outfit:
    """一套可直接照着穿的方案。"""

    style: str  # 酷热 / 炎热 / 舒适 / 微凉 / 寒冷 ...
    headline: str
    layers: tuple[str, ...]
    bottoms: str
    shoes: str
    accessories: tuple[str, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class SeasonalContext:
    """月度/季节尺度的气候背景，只做提示，不替代逐日预报。"""

    label: str
    lines: tuple[str, ...]
    source: str
    updated: str
    valid_until: str


@dataclass(frozen=True)
class AdvicePlan:
    """一位长辈某一天完整的护理计划。"""

    elder: dict[str, Any]
    day: DayForecast
    tomorrow: DayForecast | None
    outfit: Outfit
    timeline: tuple[str, ...]
    cautions: tuple[str, ...]
    condition_notes: tuple[str, ...]
    anomalies: tuple[Anomaly, ...]
    generated_at: str
    seasonal: SeasonalContext | None = None

    @property
    def place_line(self) -> str:
        return str(self.elder.get("city") or "")

    @property
    def name(self) -> str:
        return str(self.elder.get("name") or "长辈")


WEATHER_CODES: dict[int, str] = {
    0: "晴",
    1: "晴间少云",
    2: "多云",
    3: "阴",
    45: "雾",
    48: "雾凇",
    51: "毛毛雨",
    53: "毛毛雨",
    55: "毛毛雨",
    56: "冻毛毛雨",
    57: "冻毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "冻雨",
    67: "冻雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "米雪",
    80: "阵雨",
    81: "阵雨",
    82: "强阵雨",
    85: "阵雪",
    86: "强阵雪",
    95: "雷阵雨",
    96: "雷阵雨伴冰雹",
    99: "强雷暴伴冰雹",
}


def weather_text(code: int) -> str:
    return WEATHER_CODES.get(code, f"天气代码{code}")


def wind_level(speed_ms: float) -> int:
    """把 m/s 近似换算为蒲福风级，用于中文播报。"""
    breakpoints = (0.3, 1.6, 3.4, 5.5, 8.0, 10.8, 13.9, 17.2, 20.8, 24.5, 28.5, 32.7)
    level = 0
    for bp in breakpoints:
        if speed_ms >= bp:
            level += 1
        else:
            break
    return level
