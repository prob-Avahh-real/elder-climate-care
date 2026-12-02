"""异常天气规则引擎。

扩展方式（核心循环不动）：
1. 写一个 `@rule("new_kind")` 函数，返回 list[Anomaly]；
2. 在 DEFAULT_SETTINGS["rules"] 里给默认阈值；
3. 在 config/elders.json 可覆盖阈值；
4. 补一条 tests/test_rules.py。

每条异常都带 detail（证据）和 advice（可执行建议），失败不静默。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from .model import Anomaly, DayForecast, SEVERITY_ORDER, weather_text, wind_level

RuleFn = Callable[[Sequence[DayForecast], dict[str, Any], dict[str, Any]], list[Anomaly]]
_RULES: dict[str, RuleFn] = {}


def rule(rule_id: str) -> Callable[[RuleFn], RuleFn]:
    def decorator(fn: RuleFn) -> RuleFn:
        if rule_id in _RULES:
            raise RuntimeError(f"规则重复注册: {rule_id}")
        _RULES[rule_id] = fn
        return fn

    return decorator


def registered_rules() -> dict[str, RuleFn]:
    return dict(_RULES)


def threshold(settings: dict[str, Any], rule_id: str, key: str, fallback: float) -> float:
    rule_cfg = (settings.get("rules") or {}).get(rule_id) or {}
    value = rule_cfg.get(key, fallback)
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _t(value: float) -> str:
    return f"{value:.0f}℃"


@rule("heat_wave")
def heat_wave(days: Sequence[DayForecast], settings: dict[str, Any], elder: dict[str, Any]) -> list[Anomaly]:
    warn = threshold(settings, "heat_wave", "warn", 35)
    danger = threshold(settings, "heat_wave", "danger", 37)
    extreme = threshold(settings, "heat_wave", "extreme", 40)
    out: list[Anomaly] = []
    for day in days:
        if day.tmax < warn:
            continue
        if day.tmax >= extreme:
            severity, title = "danger", "极端高温"
        elif day.tmax >= danger:
            severity, title = "danger", "强高温"
        else:
            severity, title = "warn", "高温"
        out.append(
            Anomaly(
                rule_id="heat_wave",
                title=title,
                severity=severity,
                date=day.date,
                detail=f"最高 {_t(day.tmax)}（体感 {_t(day.apparent_max)}），最低 {_t(day.tmin)}",
                advice="10-16 点尽量不出门；室内空调 26-28℃、不要直吹；少量多次喝水，别等口渴；头晕心慌立即到阴凉处休息。",
                evidence={"tmax": day.tmax, "apparent_max": day.apparent_max},
            )
        )
    return out


@rule("cold_wave")
def cold_wave(days: Sequence[DayForecast], settings: dict[str, Any], elder: dict[str, Any]) -> list[Anomaly]:
    drop24 = threshold(settings, "cold_wave", "drop24", 8)
    drop48 = threshold(settings, "cold_wave", "drop48", 10)
    tmin_limit = threshold(settings, "cold_wave", "tmin", 4)
    danger_drop = threshold(settings, "cold_wave", "danger_drop", 12)
    out: list[Anomaly] = []
    for index in range(1, len(days)):
        today = days[index]
        if today.tmin > tmin_limit:
            continue
        drop_24 = days[index - 1].tmax - today.tmax
        drop_48 = days[index - 2].tmax - today.tmax if index >= 2 else 0.0
        hit24 = drop_24 >= drop24
        hit48 = drop_48 >= drop48
        if not (hit24 or hit48):
            continue
        if hit24 and hit48:
            drop = max(drop_24, drop_48)
            detail = (
                f"24 小时最高温从 {_t(days[index - 1].tmax)} 降到 {_t(today.tmax)}"
                f"（降 {_t(drop_24)}；48 小时累计降 {_t(drop_48)}），最低 {_t(today.tmin)}"
            )
        elif hit24:
            drop = drop_24
            detail = f"24 小时最高温从 {_t(days[index - 1].tmax)} 降到 {_t(today.tmax)}（降 {_t(drop_24)}），最低 {_t(today.tmin)}"
        else:
            drop = drop_48
            detail = f"48 小时最高温从 {_t(days[index - 2].tmax)} 降到 {_t(today.tmax)}（降 {_t(drop_48)}），最低 {_t(today.tmin)}"
        severity = "danger" if drop >= danger_drop else "warn"
        out.append(
            Anomaly(
                rule_id="cold_wave",
                title="寒潮降温",
                severity=severity,
                date=today.date,
                detail=detail,
                advice="提前备好羽绒服、帽子围巾；清晨不要外出锻炼；起夜先披衣，避免骤冷骤热；有高血压/心脏病的按时测血压。",
                evidence={"drop": drop, "tmin": today.tmin, "window_hours": 24 if hit24 else 48},
            )
        )
    return out


@rule("sharp_rise")
def sharp_rise(days: Sequence[DayForecast], settings: dict[str, Any], elder: dict[str, Any]) -> list[Anomaly]:
    delta_limit = threshold(settings, "sharp_rise", "delta", 6)
    danger_delta = threshold(settings, "sharp_rise", "danger_delta", 9)
    out: list[Anomaly] = []
    for index in range(1, len(days)):
        delta = days[index].mean_temp - days[index - 1].mean_temp
        if delta < delta_limit:
            continue
        out.append(
            Anomaly(
                rule_id="sharp_rise",
                title="气温骤升",
                severity="danger" if delta >= danger_delta else "warn",
                date=days[index].date,
                detail=f"日均温比前一天升 {_t(delta)}（{_t(days[index - 1].mean_temp)} → {_t(days[index].mean_temp)}）",
                advice="减衣要慢，先减外层；午后别对着空调或风口；出汗后及时擦干，注意补水。",
                evidence={"delta": delta},
            )
        )
    return out


@rule("diurnal_range")
def diurnal_range(days: Sequence[DayForecast], settings: dict[str, Any], elder: dict[str, Any]) -> list[Anomaly]:
    warn = threshold(settings, "diurnal_range", "warn", 10)
    danger = threshold(settings, "diurnal_range", "danger", 14)
    out: list[Anomaly] = []
    for day in days:
        gap = day.diurnal_range
        if gap < warn:
            continue
        out.append(
            Anomaly(
                rule_id="diurnal_range",
                title="昼夜温差大",
                severity="danger" if gap >= danger else "warn",
                date=day.date,
                detail=f"白天最高 {_t(day.tmax)}，清晨最低 {_t(day.tmin)}，温差 {_t(gap)}",
                advice="洋葱式穿衣：内层 + 可脱外层；早晚加衣，午间减衣要慢；重点护住颈、背、脚，别一次脱太多。",
                evidence={"range": gap, "tmax": day.tmax, "tmin": day.tmin},
            )
        )
    return out


@rule("wind_chill")
def wind_chill(days: Sequence[DayForecast], settings: dict[str, Any], elder: dict[str, Any]) -> list[Anomaly]:
    gap_limit = threshold(settings, "wind_chill", "apparent_gap", 3)
    wind_warn = threshold(settings, "wind_chill", "wind_warn", 10.8)
    wind_danger = threshold(settings, "wind_chill", "wind_danger", 17.2)
    out: list[Anomaly] = []
    for day in days:
        gap = day.tmin - day.apparent_min
        windy = day.wind_max >= wind_warn
        if gap < gap_limit and not windy:
            continue
        severity = "danger" if day.wind_max >= wind_danger or gap >= 6 else "warn"
        if gap >= gap_limit and windy:
            title = "风寒 + 大风"
        elif gap >= gap_limit:
            title = "风寒效应"
        else:
            title = "大风"
        out.append(
            Anomaly(
                rule_id="wind_chill",
                title=title,
                severity=severity,
                date=day.date,
                detail=f"清晨 {_t(day.tmin)}，体感 {_t(day.apparent_min)}；最大风速 {day.wind_max:.1f} m/s（{wind_level(day.wind_max)} 级）",
                advice="戴帽子围巾，护住头颈；风大时避开高楼风口；晨练改到室内或等风小再出门。",
                evidence={"gap": gap, "wind_max": day.wind_max},
            )
        )
    return out


@rule("heat_index")
def heat_index(days: Sequence[DayForecast], settings: dict[str, Any], elder: dict[str, Any]) -> list[Anomaly]:
    gap_limit = threshold(settings, "heat_index", "apparent_gap", 3)
    tmax_limit = threshold(settings, "heat_index", "tmax", 28)
    out: list[Anomaly] = []
    for day in days:
        gap = day.apparent_max - day.tmax
        if day.tmax < tmax_limit or gap < gap_limit:
            continue
        out.append(
            Anomaly(
                rule_id="heat_index",
                title="闷热体感",
                severity="danger" if gap >= 6 and day.tmax >= 32 else "warn",
                date=day.date,
                detail=f"最高 {_t(day.tmax)}，体感 {_t(day.apparent_max)}（湿度大、散热差）",
                advice="穿透气棉麻，及时补水；开窗通风或空调除湿；闷热时段别出门，出汗后尽快擦干换衣。",
                evidence={"gap": gap, "tmax": day.tmax, "apparent_max": day.apparent_max},
            )
        )
    return out


@rule("heavy_rain")
def heavy_rain(days: Sequence[DayForecast], settings: dict[str, Any], elder: dict[str, Any]) -> list[Anomaly]:
    prob_limit = threshold(settings, "heavy_rain", "prob", 70)
    sum_warn = threshold(settings, "heavy_rain", "sum_warn", 10)
    sum_danger = threshold(settings, "heavy_rain", "sum_danger", 25)
    sum_extreme = threshold(settings, "heavy_rain", "sum_extreme", 50)
    out: list[Anomaly] = []
    storm_codes = {65, 82, 95, 96, 99}
    for day in days:
        hit = (day.precip_prob >= prob_limit and day.precip_sum >= sum_warn) or day.precip_sum >= sum_danger or day.weather_code in storm_codes
        if not hit:
            continue
        severity = "danger" if day.precip_sum >= sum_danger or day.weather_code in {82, 95, 96, 99} else "warn"
        out.append(
            Anomaly(
                rule_id="heavy_rain",
                title="强降雨" if day.precip_sum >= sum_danger or day.weather_code in storm_codes else "降雨",
                severity=severity,
                date=day.date,
                detail=f"{weather_text(day.weather_code)}，降水概率 {day.precip_prob}%，预计 {day.precip_sum:.1f} mm",
                advice="带伞，穿防滑鞋；少走积水路、台阶和斜坡；雨天关节不适就减少外出；出门前看路况。",
                evidence={"prob": day.precip_prob, "sum": day.precip_sum, "code": day.weather_code},
            )
        )
    return out


@rule("uv_high")
def uv_high(days: Sequence[DayForecast], settings: dict[str, Any], elder: dict[str, Any]) -> list[Anomaly]:
    warn = threshold(settings, "uv_high", "warn", 7)
    danger = threshold(settings, "uv_high", "danger", 10)
    out: list[Anomaly] = []
    for day in days:
        if day.uv_max is None or day.uv_max < warn:
            continue
        out.append(
            Anomaly(
                rule_id="uv_high",
                title="紫外线强",
                severity="danger" if day.uv_max >= danger else "warn",
                date=day.date,
                detail=f"紫外线指数峰值 {day.uv_max:.1f}",
                advice="10-16 点出门戴宽檐帽/打伞；暴露皮肤涂防晒；眼睛怕光也戴帽子，别长时间暴晒。",
                evidence={"uv": day.uv_max},
            )
        )
    return out


@rule("dry_air")
def dry_air(days: Sequence[DayForecast], settings: dict[str, Any], elder: dict[str, Any]) -> list[Anomaly]:
    warn = threshold(settings, "dry_air", "warn", 30)
    danger = threshold(settings, "dry_air", "danger", 20)
    out: list[Anomaly] = []
    for day in days:
        if day.humidity_min is None or day.humidity_min > warn:
            continue
        out.append(
            Anomaly(
                rule_id="dry_air",
                title="空气干燥",
                severity="danger" if day.humidity_min <= danger else "warn",
                date=day.date,
                detail=f"最低相对湿度 {day.humidity_min:.0f}%",
                advice="少量多次喝水；室内放一盆水或开加湿器；皮肤痒别抓，洗完手涂润肤霜。",
                evidence={"humidity_min": day.humidity_min},
            )
        )
    return out


@rule("humid_heat")
def humid_heat(days: Sequence[DayForecast], settings: dict[str, Any], elder: dict[str, Any]) -> list[Anomaly]:
    humidity_limit = threshold(settings, "humid_heat", "humidity", 85)
    tmax_limit = threshold(settings, "humid_heat", "tmax", 28)
    danger_tmax = threshold(settings, "humid_heat", "danger_tmax", 32)
    out: list[Anomaly] = []
    for day in days:
        if day.humidity_max is None or day.humidity_max < humidity_limit or day.tmax < tmax_limit:
            continue
        out.append(
            Anomaly(
                rule_id="humid_heat",
                title="闷热潮湿",
                severity="danger" if day.tmax >= danger_tmax else "warn",
                date=day.date,
                detail=f"最高 {_t(day.tmax)}，最大湿度 {day.humidity_max:.0f}%",
                advice="空调除湿 26-28℃；穿透气衣物；出汗后及时擦干换衣；别长时间待在密闭潮湿房间。",
                evidence={"humidity_max": day.humidity_max, "tmax": day.tmax},
            )
        )
    return out


@rule("air_quality")
def air_quality(days: Sequence[DayForecast], settings: dict[str, Any], elder: dict[str, Any]) -> list[Anomaly]:
    warn = threshold(settings, "air_quality", "pm25_warn", 75)
    danger = threshold(settings, "air_quality", "pm25_danger", 115)
    out: list[Anomaly] = []
    for day in days:
        if day.pm25_max is None or day.pm25_max < warn:
            continue
        out.append(
            Anomaly(
                rule_id="air_quality",
                title="空气质量差",
                severity="danger" if day.pm25_max >= danger else "warn",
                date=day.date,
                detail=f"PM2.5 峰值 {day.pm25_max:.0f} μg/m³",
                advice="出门戴口罩；避开马路边和早晚高峰；有呼吸道疾病就改室内活动，关好门窗。",
                evidence={"pm25": day.pm25_max},
            )
        )
    return out


@rule("severe_cold")
def severe_cold(days: Sequence[DayForecast], settings: dict[str, Any], elder: dict[str, Any]) -> list[Anomaly]:
    warn = threshold(settings, "severe_cold", "warn", 0)
    danger = threshold(settings, "severe_cold", "danger", -5)
    out: list[Anomaly] = []
    for day in days:
        if day.tmin > warn:
            continue
        out.append(
            Anomaly(
                rule_id="severe_cold",
                title="严寒",
                severity="danger" if day.tmin <= danger else "warn",
                date=day.date,
                detail=f"最低 {_t(day.tmin)}",
                advice="尽量减少外出；必须出门戴帽子手套、穿防滑保暖鞋；室内取暖注意通风，别用炭火。",
                evidence={"tmin": day.tmin},
            )
        )
    return out


def analyze(
    days: Sequence[DayForecast],
    settings: dict[str, Any],
    elder: dict[str, Any],
) -> list[Anomaly]:
    """跑全部规则，按 (规则, 日期) 去重，严重者优先。"""
    merged: dict[tuple[str, str], Anomaly] = {}
    for rule_id, fn in _RULES.items():
        for anomaly in fn(days, settings, elder):
            key = (anomaly.rule_id, anomaly.date)
            current = merged.get(key)
            if current is None or anomaly.severity_rank > current.severity_rank:
                merged[key] = anomaly
    return sorted(merged.values(), key=lambda a: (a.date, -a.severity_rank, a.rule_id))


def filter_horizon(
    anomalies: Sequence[Anomaly],
    days: Sequence[DayForecast],
    horizon_days: int,
) -> list[Anomaly]:
    horizon = {day.date for day in days[:horizon_days]}
    return [a for a in anomalies if a.date in horizon]


def filter_severity(anomalies: Sequence[Anomaly], minimum: str) -> list[Anomaly]:
    floor = SEVERITY_ORDER.get(minimum, 2)
    return [a for a in anomalies if a.severity_rank >= floor]
