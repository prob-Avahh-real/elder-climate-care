"""Open-Meteo 数据源（无需 API key）。

- 预报：https://api.open-meteo.com/v1/forecast
- 空气质量：https://air-quality-api.open-meteo.com/v1/air-quality
  空气质量失败只降级 pm2_5 规则，不影响主预报。
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date as date_cls
from pathlib import Path
from typing import Any

from ..model import DayForecast, Period
from .base import ProviderError

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AIR_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
USER_AGENT = "tianyi/0.1 (+elder climate care; contact: local)"


def _http_json(url: str, params: dict[str, Any], timeout: float = 20.0) -> dict[str, Any]:
    query = urllib.parse.urlencode(params, doseq=True)
    request = urllib.request.Request(f"{url}?{query}", headers={"User-Agent": USER_AGENT})
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read()
            payload = json.loads(body.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ProviderError("bad_payload", "响应顶层不是对象")
            if payload.get("error"):
                raise ProviderError("api_error", str(payload.get("reason") or payload["error"]))
            return payload
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code in (400, 401, 403, 404):
                break
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            last_error = exc
        if attempt == 0:
            time.sleep(0.8)
    reason = "network" if isinstance(last_error, (urllib.error.URLError, TimeoutError, OSError)) else "http"
    raise ProviderError(reason, f"{type(last_error).__name__}: {last_error}")


def _num(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _require_num(value: Any, field_name: str) -> float:
    number = _num(value)
    if number is None:
        raise ProviderError("bad_payload", f"缺少字段 {field_name}")
    return number


def _periods_from_hourly(
    times: list[str],
    temps: list[Any],
    apparent: list[Any],
    day: str,
) -> tuple[Period, ...]:
    rows: list[tuple[int, float, float]] = []
    for index, stamp in enumerate(times):
        if not isinstance(stamp, str) or not stamp.startswith(day):
            continue
        try:
            hour = int(stamp[11:13])
        except (ValueError, IndexError):
            continue
        temp = _num(temps[index]) if index < len(temps) else None
        feel = _num(apparent[index]) if index < len(apparent) else None
        if temp is None:
            continue
        rows.append((hour, temp, feel if feel is not None else temp))

    def window(label: str, start: int, end: int, pick: str) -> Period | None:
        selected = [row for row in rows if start <= row[0] < end]
        if not selected:
            return None
        if pick == "max":
            hour, temp, feel = max(selected, key=lambda row: row[1])
        else:
            hour, temp, feel = min(selected, key=lambda row: row[1])
        return Period(label=label, start_hour=start, end_hour=end, temp=temp, apparent=feel)

    out = [
        window("清晨", 6, 9, "min"),
        window("午后", 11, 15, "max"),
        window("傍晚", 18, 21, "min"),
    ]
    return tuple(p for p in out if p is not None)


class OpenMeteoProvider:
    name = "open-meteo"

    def __init__(self, fixture: Path | str | None = None):
        self.fixture = Path(fixture).expanduser() if fixture else None
        self.warnings: list[str] = []

    def fetch(self, elder: dict[str, Any], settings: dict[str, Any]) -> list[DayForecast]:
        if self.fixture:
            return self._from_fixture(elder, settings)
        forecast = self._fetch_forecast(elder, settings)
        air = self._fetch_air(elder, settings)
        return self._parse(forecast, air, settings)

    # ---- 网络 ----

    def _fetch_forecast(self, elder: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any]:
        params = {
            "latitude": elder["latitude"],
            "longitude": elder["longitude"],
            "timezone": elder.get("timezone") or settings["timezone"],
            "forecast_days": settings["forecast_days"],
            "wind_speed_unit": "ms",
            "temperature_unit": "celsius",
            "precipitation_unit": "mm",
            "hourly": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation_probability,wind_speed_10m,uv_index",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,apparent_temperature_max,apparent_temperature_min,precipitation_sum,precipitation_probability_max,wind_speed_10m_max,uv_index_max",
        }
        return _http_json(FORECAST_URL, params)

    def _fetch_air(self, elder: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any]:
        params = {
            "latitude": elder["latitude"],
            "longitude": elder["longitude"],
            "timezone": elder.get("timezone") or settings["timezone"],
            "forecast_days": settings["forecast_days"],
            "hourly": "pm2_5",
        }
        try:
            return _http_json(AIR_URL, params)
        except ProviderError as exc:
            self.warnings.append(f"空气质量数据不可用（{exc.reason}），已跳过 PM2.5 提醒")
            return {}

    def _from_fixture(self, elder: dict[str, Any], settings: dict[str, Any]) -> list[DayForecast]:
        try:
            raw = json.loads(self.fixture.read_text(encoding="utf-8"))  # type: ignore[union-attr]
        except (OSError, json.JSONDecodeError) as exc:
            raise ProviderError("fixture", str(exc)) from exc
        if "forecast" in raw and "air_quality" in raw:
            forecast = raw["forecast"]
            air = raw["air_quality"] or {}
        else:
            forecast, air = raw, {}
        return self._parse(forecast, air, settings)

    # ---- 解析 ----

    def _parse(
        self,
        forecast: dict[str, Any],
        air: dict[str, Any],
        settings: dict[str, Any],
    ) -> list[DayForecast]:
        daily = forecast.get("daily") or {}
        hourly = forecast.get("hourly") or {}
        dates = daily.get("time") or []
        if not dates:
            raise ProviderError("bad_payload", "daily.time 为空")

        times = list(hourly.get("time") or [])
        temps = list(hourly.get("temperature_2m") or [])
        apparent = list(hourly.get("apparent_temperature") or [])
        humidity = list(hourly.get("relative_humidity_2m") or [])
        pm25 = self._pm25_by_day(air)

        days: list[DayForecast] = []
        for index, day_text in enumerate(dates[: settings["forecast_days"]]):
            try:
                day_date = date_cls.fromisoformat(str(day_text))
            except ValueError as exc:
                raise ProviderError("bad_payload", f"非法日期 {day_text}") from exc

            def at(name: str) -> Any:
                values = daily.get(name) or []
                return values[index] if index < len(values) else None

            day_humidity: list[float] = []
            for h_index, stamp in enumerate(times):
                if isinstance(stamp, str) and stamp.startswith(str(day_text)):
                    value = _num(humidity[h_index]) if h_index < len(humidity) else None
                    if value is not None:
                        day_humidity.append(value)

            tmax_value = _require_num(at("temperature_2m_max"), "temperature_2m_max")
            tmin_value = _require_num(at("temperature_2m_min"), "temperature_2m_min")
            app_max = _num(at("apparent_temperature_max"))
            app_min = _num(at("apparent_temperature_min"))
            days.append(
                DayForecast(
                    date=str(day_text),
                    weekday=day_date.weekday(),
                    tmax=tmax_value,
                    tmin=tmin_value,
                    apparent_max=app_max if app_max is not None else tmax_value,
                    apparent_min=app_min if app_min is not None else tmin_value,
                    precip_prob=int(_num(at("precipitation_probability_max")) or 0),
                    precip_sum=_num(at("precipitation_sum")) or 0.0,
                    wind_max=_num(at("wind_speed_10m_max")) or 0.0,
                    uv_max=_num(at("uv_index_max")),
                    humidity_min=min(day_humidity) if day_humidity else None,
                    humidity_max=max(day_humidity) if day_humidity else None,
                    pm25_max=pm25.get(str(day_text)),
                    weather_code=int(_num(at("weather_code")) or 0),
                    periods=_periods_from_hourly(times, temps, apparent, str(day_text)),
                )
            )
        if not days:
            raise ProviderError("bad_payload", "没有解析出任何预报日")
        return days

    @staticmethod
    def _pm25_by_day(air: dict[str, Any]) -> dict[str, float | None]:
        hourly = air.get("hourly") or {}
        times = list(hourly.get("time") or [])
        values = list(hourly.get("pm2_5") or [])
        buckets: dict[str, list[float]] = {}
        for index, stamp in enumerate(times):
            if not isinstance(stamp, str) or "T" not in stamp:
                continue
            value = _num(values[index]) if index < len(values) else None
            if value is None:
                continue
            buckets.setdefault(stamp[:10], []).append(value)
        return {day: max(items) for day, items in buckets.items()}
