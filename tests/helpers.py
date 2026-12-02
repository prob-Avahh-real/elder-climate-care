"""测试辅助：构造 DayForecast 与 Open-Meteo 风格快照。"""

from __future__ import annotations

import json
from datetime import date as date_cls, timedelta
from pathlib import Path
from typing import Sequence

from tianyi.model import DayForecast, Period


def make_day(
    day: str = "2026-12-02",
    tmax: float = 22,
    tmin: float = 12,
    apparent_max: float | None = None,
    apparent_min: float | None = None,
    precip_prob: int = 0,
    precip_sum: float = 0,
    wind_max: float = 2.0,
    uv_max: float | None = 3.0,
    humidity_min: float | None = 45,
    humidity_max: float | None = 70,
    pm25_max: float | None = 20,
    weather_code: int = 1,
    with_periods: bool = True,
) -> DayForecast:
    parsed = date_cls.fromisoformat(day)
    periods = ()
    if with_periods:
        periods = (
            Period("清晨", 6, 9, tmin + 0.5, (apparent_min if apparent_min is not None else tmin) + 0.5),
            Period("午后", 11, 15, tmax - 0.5, (apparent_max if apparent_max is not None else tmax) - 0.5),
            Period("傍晚", 18, 21, tmin + 3, (apparent_min if apparent_min is not None else tmin) + 3),
        )
    return DayForecast(
        date=day,
        weekday=parsed.weekday(),
        tmax=tmax,
        tmin=tmin,
        apparent_max=apparent_max if apparent_max is not None else tmax,
        apparent_min=apparent_min if apparent_min is not None else tmin,
        precip_prob=precip_prob,
        precip_sum=precip_sum,
        wind_max=wind_max,
        uv_max=uv_max,
        humidity_min=humidity_min,
        humidity_max=humidity_max,
        pm25_max=pm25_max,
        weather_code=weather_code,
        periods=periods,
    )


def raw_open_meteo_fixture(
    start: date_cls | None = None,
    pattern: Sequence[tuple[float, float]] | None = None,
    pm25_pattern: Sequence[float] | None = None,
) -> dict:
    """生成与 Open-Meteo forecast + air-quality 响应同构的快照。"""
    start = start or date_cls.today()
    pattern = list(pattern or [(10, 23), (14, 22), (13, 23), (14, 28), (14, 28), (15, 29), (12, 20)])
    pm25_pattern = list(pm25_pattern or [180, 120, 90, 40, 30, 25, 20])

    hourly_time: list[str] = []
    hourly_temp: list[float] = []
    hourly_apparent: list[float] = []
    hourly_humidity: list[int] = []
    hourly_prob: list[int] = []
    hourly_wind: list[float] = []
    hourly_uv: list[float] = []
    pm_time: list[str] = []
    pm_values: list[float] = []

    daily_time: list[str] = []
    daily_code: list[int] = []
    daily_tmax: list[float] = []
    daily_tmin: list[float] = []
    daily_app_max: list[float] = []
    daily_app_min: list[float] = []
    daily_sum: list[float] = []
    daily_prob: list[int] = []
    daily_wind: list[float] = []
    daily_uv: list[float] = []

    for index, (tmin, tmax) in enumerate(pattern):
        day = start + timedelta(days=index)
        day_text = day.isoformat()
        daily_time.append(day_text)
        daily_code.append(1 if index < 2 else 3)
        daily_tmax.append(tmax)
        daily_tmin.append(tmin)
        daily_app_max.append(tmax - 1)
        daily_app_min.append(tmin - 1)
        daily_sum.append(0)
        daily_prob.append(20)
        daily_wind.append(3.2)
        daily_uv.append(3.0)
        for hour in range(24):
            stamp = f"{day_text}T{hour:02d}:00"
            hourly_time.append(stamp)
            if hour < 7 or hour >= 21:
                temp = tmin
            elif hour < 15:
                temp = tmin + (tmax - tmin) * min(1.0, (hour - 6) / 9)
            else:
                temp = tmax - (tmax - tmin) * min(1.0, (hour - 15) / 6)
            hourly_temp.append(round(temp, 1))
            hourly_apparent.append(round(temp - 0.5, 1))
            hourly_humidity.append(55 if 8 <= hour <= 20 else 75)
            hourly_prob.append(20)
            hourly_wind.append(2.5)
            hourly_uv.append(3.0 if 10 <= hour <= 15 else 0.0)
            pm_time.append(stamp)
            pm_values.append(pm25_pattern[min(index, len(pm25_pattern) - 1)])

    forecast = {
        "latitude": 30.2741,
        "longitude": 120.1551,
        "timezone": "Asia/Shanghai",
        "daily": {
            "time": daily_time,
            "weather_code": daily_code,
            "temperature_2m_max": daily_tmax,
            "temperature_2m_min": daily_tmin,
            "apparent_temperature_max": daily_app_max,
            "apparent_temperature_min": daily_app_min,
            "precipitation_sum": daily_sum,
            "precipitation_probability_max": daily_prob,
            "wind_speed_10m_max": daily_wind,
            "uv_index_max": daily_uv,
        },
        "hourly": {
            "time": hourly_time,
            "temperature_2m": hourly_temp,
            "apparent_temperature": hourly_apparent,
            "relative_humidity_2m": hourly_humidity,
            "precipitation_probability": hourly_prob,
            "wind_speed_10m": hourly_wind,
            "uv_index": hourly_uv,
        },
    }
    air = {"hourly": {"time": pm_time, "pm2_5": pm_values}}
    return {"forecast": forecast, "air_quality": air}


def write_fixture(path: Path, data: dict) -> Path:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def make_fixture_file(tmpdir: Path, data: dict) -> Path:
    return write_fixture(tmpdir / "fixture.json", data)
