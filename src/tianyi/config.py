"""配置加载、默认阈值与校验。

配置分两层：
- settings：全局阈值/策略，代码内 DEFAULT_SETTINGS 提供可运行默认值；
- elders：每位长辈的档案（位置、慢病、怕冷程度）。

新增一类异常 = 在 rules.py 注册规则 + 在 settings.rules 里给默认阈值，
不懂核心管线；新增一位长辈 = 在 elders 数组加一项。
"""

from __future__ import annotations

import copy
import json
import os
from datetime import date as date_cls, timedelta
from pathlib import Path
from typing import Any

from .model import SeasonalContext

DEFAULT_SETTINGS: dict[str, Any] = {
    "timezone": "Asia/Shanghai",
    "forecast_days": 7,
    "horizon_days": 3,
    "min_severity": "warn",
    "state_retention_days": 14,
    "rules": {
        "heat_wave": {"warn": 35.0, "danger": 37.0, "extreme": 40.0},
        "cold_wave": {"drop24": 8.0, "drop48": 10.0, "tmin": 4.0, "danger_drop": 12.0},
        "sharp_rise": {"delta": 6.0, "danger_delta": 9.0},
        "diurnal_range": {"warn": 10.0, "danger": 14.0},
        "wind_chill": {"apparent_gap": 3.0, "wind_warn": 10.8, "wind_danger": 17.2},
        "heat_index": {"apparent_gap": 3.0, "tmax": 28.0},
        "heavy_rain": {"prob": 70, "sum_warn": 10.0, "sum_danger": 25.0, "sum_extreme": 50.0},
        "uv_high": {"warn": 7.0, "danger": 10.0},
        "dry_air": {"warn": 30.0, "danger": 20.0},
        "humid_heat": {"humidity": 85.0, "tmax": 28.0, "danger_tmax": 32.0},
        "air_quality": {"pm25_warn": 75.0, "pm25_danger": 115.0},
        "severe_cold": {"warn": 0.0, "danger": -5.0},
    },
    "advice": {
        "add_layer_age": 70,
        "diurnal_layer_gap": 8.0,
        "disclaimer": "以上为生活护理建议，慢性病用药与治疗请遵医嘱。",
    },
    # 月度/季节气候背景（如厄尔尼诺展望）。默认关闭；开启后只做提示，
    # 过期或超过 max_age_days 未更新会自动隐藏，避免把旧展望当现状。
    "seasonal_context": {"enabled": False},
}


class ConfigError(RuntimeError):
    """配置不可用，reason 供上层原样展示。"""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def project_home() -> Path:
    env = os.environ.get("TIANYI_HOME")
    if env:
        return Path(env).expanduser().resolve()
    # 源码运行时：src/tianyi/config.py -> 工程根
    return Path(__file__).resolve().parents[2]


def default_config_path() -> Path:
    return project_home() / "config" / "elders.json"


def default_state_dir() -> Path:
    return Path(os.environ.get("TIANYI_STATE_DIR", project_home() / ".state")).expanduser()


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    cfg_path = Path(path) if path else default_config_path()
    if not cfg_path.exists():
        raise ConfigError(f"找不到配置文件 {cfg_path}（可从 config/elders.example.json 复制）")
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"配置文件不是合法 JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError("配置文件顶层必须是对象")

    settings = _deep_merge(DEFAULT_SETTINGS, raw.get("settings") or {})
    elders = raw.get("elders")
    if not isinstance(elders, list) or not elders:
        raise ConfigError("elders 必须是非空数组")

    seen: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for index, elder in enumerate(elders):
        if not isinstance(elder, dict):
            raise ConfigError(f"elders[{index}] 必须是对象")
        eid = str(elder.get("id") or "").strip()
        if not eid:
            raise ConfigError(f"elders[{index}] 缺少 id")
        if eid in seen:
            raise ConfigError(f"长辈 id 重复: {eid}")
        seen.add(eid)
        for field_name in ("name", "city"):
            if not str(elder.get(field_name) or "").strip():
                raise ConfigError(f"长辈 {eid} 缺少 {field_name}")
        try:
            lat = float(elder["latitude"])
            lon = float(elder["longitude"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ConfigError(f"长辈 {eid} 的 latitude/longitude 必须是数字") from exc
        if not -90 <= lat <= 90 or not -180 <= lon <= 180:
            raise ConfigError(f"长辈 {eid} 的经纬度超出范围")
        item = dict(elder)
        item["id"] = eid
        item["latitude"] = lat
        item["longitude"] = lon
        item["timezone"] = elder.get("timezone") or settings["timezone"]
        item["conditions"] = list(elder.get("conditions") or [])
        item["runs_cold"] = bool(elder.get("runs_cold", True))
        item["age"] = elder.get("age")
        normalized.append(item)

    settings["forecast_days"] = max(3, min(16, int(settings["forecast_days"])))
    settings["horizon_days"] = max(1, min(settings["forecast_days"], int(settings["horizon_days"])))
    return {"settings": settings, "elders": normalized, "_path": str(cfg_path)}


def fixture_path() -> Path | None:
    """测试/回放：用真实 API 响应快照替代网络。"""
    env = os.environ.get("TIANYI_FIXTURE")
    return Path(env).expanduser() if env else None


def resolve_seasonal_context(
    elder: dict[str, Any],
    settings: dict[str, Any],
    today: date_cls,
) -> tuple[SeasonalContext | None, str | None]:
    """解析某位长辈的气候背景。

    返回 (context, reason)：
    - 未配置 / 显式关闭： (None, None)
    - 配置有误 / 已过期：  (None, "原因")
    - 可用：              (SeasonalContext, None)

    优先级：elder.seasonal_context（可设 false 关闭） > settings.seasonal_context。
    """
    raw = elder.get("seasonal_context", settings.get("seasonal_context"))
    if raw is None or raw is False:
        return None, None
    if not isinstance(raw, dict):
        return None, "seasonal_context 必须是对象或 false"
    if raw.get("enabled") is False:
        return None, None

    label = str(raw.get("label") or "").strip()
    source = str(raw.get("source") or "").strip()
    updated_text = str(raw.get("updated") or "").strip()
    valid_text = str(raw.get("valid_until") or "").strip()
    lines_raw = raw.get("lines")
    if not label or not source or not updated_text:
        return None, "seasonal_context 缺少 label/source/updated"
    if not isinstance(lines_raw, list) or not lines_raw:
        return None, "seasonal_context.lines 必须是非空数组"
    lines: list[str] = []
    for line in lines_raw:
        if not isinstance(line, str) or not line.strip():
            return None, "seasonal_context.lines 只能包含非空字符串"
        lines.append(line.strip())

    try:
        updated = date_cls.fromisoformat(updated_text)
        max_age = int(raw.get("max_age_days", 45))
        valid_until = date_cls.fromisoformat(valid_text) if valid_text else updated + timedelta(days=max_age)
    except (TypeError, ValueError):
        return None, "seasonal_context 日期或 max_age_days 不是合法值"

    age = (today - updated).days
    if age < 0:
        age = 0  # 来源日期可能因时区/发布日比本地晚一天
    if today > valid_until:
        return None, f"气候背景已过期（有效至 {valid_until.isoformat()}）"
    if age > max_age:
        return None, f"气候背景已 {age} 天未更新（上限 {max_age} 天）"

    return (
        SeasonalContext(
            label=label,
            lines=tuple(lines),
            source=source,
            updated=updated.isoformat(),
            valid_until=valid_until.isoformat(),
        ),
        None,
    )
