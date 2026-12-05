"""穿衣与护理建议引擎。

原则：
- 先按温度带给出基础方案，再由「昼夜温差 / 风寒 / 降雨 / 湿度 / 空气」修正；
- 长辈默认比年轻人多一层，以「颈背温热、不出汗」为准；
- 慢病提示来自关键词表，只做生活提醒，不替代医嘱；
- 所有文案确定、可测试，不依赖 LLM 现场发挥。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Sequence

from .config import resolve_seasonal_context
from .model import AdvicePlan, Anomaly, DayForecast, Outfit, weather_text, wind_level

CONDITION_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("高血压", "血压", "心脏", "冠心病"), "晨起慢一点：醒来先在床边坐 1 分钟；避免骤冷骤热；按时测血压。"),
    (("关节", "风湿", "腰椎", "颈椎"), "护好膝盖、腰和脖子，阴雨天少爬楼；护膝放在门口顺手处。"),
    (("糖尿病", "血糖"), "鞋袜宽松、每天检查脚部；别用热水袋直接暖脚，防烫伤。"),
    (("呼吸", "哮喘", "慢阻肺", "肺气肿"), "空气差或冷空气时戴口罩；避免迎风走；室内定时通风。"),
    (("骨质疏松", "骨折"), "防滑鞋必穿；雨雪天少出门；夜里留一盏小灯。"),
    (("认知", "阿尔茨海默", "记忆"), "外套放在门口显眼处；出门前把穿衣顺序慢慢说一遍。"),
)


def _style_for(high: float) -> str:
    if high >= 35:
        return "酷热"
    if high >= 30:
        return "炎热"
    if high >= 26:
        return "热"
    if high >= 22:
        return "暖和"
    if high >= 18:
        return "舒适"
    if high >= 14:
        return "微凉"
    if high >= 10:
        return "凉"
    if high >= 5:
        return "冷"
    if high >= 0:
        return "寒冷"
    return "严寒"


def _inner_layer(high: float) -> str:
    if high >= 33:
        return "速干短袖（棉麻）"
    if high >= 28:
        return "薄短袖"
    if high >= 24:
        return "短袖或薄长袖"
    if high >= 20:
        return "薄长袖 T 恤"
    if high >= 16:
        return "长袖 T 恤 / 薄衬衫"
    if high >= 12:
        return "棉质长袖 + 薄秋衣"
    if high >= 8:
        return "保暖内衣 + 毛衣"
    if high >= 4:
        return "保暖内衣 + 厚毛衣"
    if high >= 0:
        return "保暖内衣 + 羊毛衫"
    return "加厚保暖内衣 + 羊毛衫"


def _mid_layer(high: float) -> str:
    if high >= 24:
        return "薄开衫 / 马甲"
    if high >= 18:
        return "针织开衫"
    if high >= 12:
        return "毛衣 / 抓绒"
    if high >= 5:
        return "厚毛衣 / 羽绒内胆"
    return "加厚羊毛衫"


def _outer_layer(low: float, high: float) -> str | None:
    if low >= 22:
        return None
    if high >= 26 and low >= 15:
        return "薄风衣"
    if high >= 18 and low >= 7:
        return "夹克 / 薄外套"
    if low >= 12:
        return "夹克 / 薄外套"
    if low >= 7:
        return "厚外套 / 薄羽绒"
    if low >= 0:
        return "羽绒服 / 棉服"
    return "加厚羽绒服"


def _bottoms(low: float, high: float) -> str:
    if high >= 28:
        return "薄长裤 / 过膝裙（棉麻）"
    if high >= 22:
        return "薄长裤" if low > 12 else "长裤 + 薄秋裤（清晨）"
    if high >= 16:
        return "长裤" if low > 12 else "长裤 + 薄秋裤（清晨）"
    if high >= 10:
        return "长裤 + 薄秋裤（清晨）"
    if high >= 4:
        return "秋裤 + 厚长裤"
    if high >= 0:
        return "加绒裤 / 保暖裤"
    return "加厚保暖裤"


def _shoes(day: DayForecast) -> str:
    rainy = day.precip_prob >= 60 or day.precip_sum >= 5 or day.weather_code in (51, 53, 55, 61, 63, 65, 80, 81, 82, 95, 96, 99)
    snowy = day.weather_code in (71, 73, 75, 77, 85, 86)
    if snowy:
        return "防滑保暖鞋，鞋底纹路深"
    if rainy:
        return "防水防滑鞋"
    if day.tmax >= 28:
        return "透气防滑软底鞋"
    return "防滑软底鞋"


def _accessories(day: DayForecast, feels_low: float) -> tuple[str, ...]:
    items: list[str] = []
    if (day.uv_max or 0) >= 7 or day.tmax >= 30:
        items.append("宽檐帽 / 遮阳伞")
    if feels_low <= 10:
        items.append("薄围巾护颈")
    if feels_low <= 5:
        items.append("帽子")
        if "薄围巾护颈" not in items:
            items.append("围巾")
    if feels_low <= 0:
        items.append("手套")
    if day.precip_prob >= 60 or day.precip_sum >= 5:
        items.append("折叠伞")
    if day.pm25_max is not None and day.pm25_max >= 75:
        items.append("口罩")
    if day.wind_max >= 10.8:
        items.append("防风帽")
    # 去重但保序
    seen: set[str] = set()
    unique: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return tuple(unique)


def _headline(style: str, day: DayForecast, anomalies: Sequence[Anomaly]) -> str:
    todays = [a for a in anomalies if a.date == day.date]
    if any(a.rule_id == "cold_wave" for a in todays):
        return "降温明显，按最冷时段准备"
    if any(a.rule_id in ("heat_wave", "heat_index") for a in todays):
        return "高温闷热，轻薄透气 + 防晒补水"
    if style == "温差大":
        return "洋葱式穿脱，早晚加外套"
    if style in ("酷热", "炎热"):
        return "轻薄透气，防晒补水"
    if style == "热":
        return "薄衣为主，早晚备一件"
    if style in ("暖和", "舒适"):
        return "单层长袖，随身薄外套"
    if style in ("微凉", "凉"):
        return "洋葱式两层，早晚加外套"
    if style in ("冷", "寒冷"):
        return "保暖三层，护住头颈"
    return "加厚保暖，尽量减少外出"


def outfit_for(day: DayForecast, elder: dict[str, Any], anomalies: Sequence[Anomaly] = ()) -> Outfit:
    high = max(day.tmax, day.apparent_max)
    low = min(day.tmin, day.apparent_min)
    style = _style_for(high)
    if day.diurnal_range >= 10 and high < 30:
        style = "温差大"

    layers: list[str] = [f"内层：{_inner_layer(high)}"]
    if day.diurnal_range >= 8 or low <= 16:
        layers.append(f"中层：{_mid_layer(high)}")
    outer = _outer_layer(low, high)
    if outer:
        layers.append(f"外层：{outer}")

    accessories = list(_accessories(day, low))
    notes: list[str] = []
    age = elder.get("age")
    runs_cold = bool(elder.get("runs_cold", True))
    if runs_cold or (isinstance(age, (int, float)) and age >= 70):
        notes.append("长辈怕冷，可按建议再加一层薄衣；以颈背温热、不出汗为准。")
    if day.diurnal_range >= 8:
        notes.append(f"昼夜温差 {day.diurnal_range:.0f}℃，外套随身带，午间减衣要慢。")
    if high >= 30:
        notes.append("出汗多时少量多次喝水，别等口渴。")
    if day.precip_prob >= 60 or day.precip_sum >= 5:
        notes.append("鞋底要防滑，雨伞放门口显眼处。")
    if day.humidity_min is not None and day.humidity_min <= 30:
        notes.append("空气干，室内放盆水或开加湿器，润肤霜放手边。")
    if day.pm25_max is not None and day.pm25_max >= 75:
        notes.append("空气差，出门戴口罩，避开马路边。")
    notes.append("出门前摸一下后颈：温热刚好，出汗就是穿多了。")

    return Outfit(
        style=style,
        headline=_headline(style, day, anomalies),
        layers=tuple(layers),
        bottoms=f"下装：{_bottoms(low, high)}",
        shoes=f"鞋袜：{_shoes(day)}，袜子宽松",
        accessories=tuple(accessories),
        notes=tuple(notes),
    )


def _timeline(day: DayForecast) -> tuple[str, ...]:
    rows: list[str] = []
    morning = day.period("清晨")
    noon = day.period("午后")
    evening = day.period("傍晚")
    if morning:
        rows.append(f"{morning.range_text} {morning.temp:.0f}℃（体感 {morning.apparent:.0f}℃）：一天最凉，先穿外层再出门")
    if noon:
        rows.append(f"{noon.range_text} {noon.temp:.0f}℃：最暖，可脱到单层，别对着风口")
    if evening:
        rows.append(f"{evening.range_text} {evening.temp:.0f}℃：转凉，回家前加回外套")
    if not rows:
        rows.append(f"全天 {day.tmin:.0f}~{day.tmax:.0f}℃：按最凉时段准备外层")
    return tuple(rows)


def _condition_notes(elder: dict[str, Any]) -> tuple[str, ...]:
    conditions = " ".join(str(c) for c in elder.get("conditions") or [])
    notes: list[str] = []
    for keywords, tip in CONDITION_RULES:
        if any(keyword in conditions for keyword in keywords):
            notes.append(tip)
    if elder.get("mobility") == "slow":
        notes.append("走路慢就提前 10 分钟出门，雨雪天尽量有人陪。")
    return tuple(notes)


def _cautions(day: DayForecast, anomalies: Sequence[Anomaly]) -> tuple[str, ...]:
    todays = [a for a in anomalies if a.date == day.date]
    todays.sort(key=lambda a: -a.severity_rank)
    return tuple(f"{a.title}：{a.advice}" for a in todays[:3])


def build_plan(
    elder: dict[str, Any],
    days: Sequence[DayForecast],
    anomalies: Sequence[Anomaly],
    settings: dict[str, Any],
    now: datetime | None = None,
) -> AdvicePlan:
    if not days:
        raise ValueError("没有可用的预报日")
    day = days[0]
    tomorrow = days[1] if len(days) > 1 else None
    now = now or datetime.now()
    seasonal, _reason = resolve_seasonal_context(elder, settings, now.date())
    return AdvicePlan(
        elder=dict(elder),
        day=day,
        tomorrow=tomorrow,
        outfit=outfit_for(day, elder, anomalies),
        timeline=_timeline(day),
        cautions=_cautions(day, anomalies),
        condition_notes=_condition_notes(elder),
        anomalies=tuple(anomalies),
        generated_at=now.strftime("%Y-%m-%d %H:%M"),
        seasonal=seasonal,
    )


def tomorrow_summary(plan: AdvicePlan, settings: dict[str, Any]) -> str:
    if plan.tomorrow is None:
        return ""
    outfit = outfit_for(plan.tomorrow, plan.elder)
    main = outfit.layers[0].split("：", 1)[-1]
    outer = next((layer.split("：", 1)[-1] for layer in outfit.layers if layer.startswith("外层")), "")
    text = f"{main}" + (f" + {outer}" if outer else "")
    return text


def upcoming(plan: AdvicePlan, limit: int = 2) -> tuple[Anomaly, ...]:
    later = [a for a in plan.anomalies if a.date > plan.day.date]
    later.sort(key=lambda a: (-a.severity_rank, a.date))
    picked: list[Anomaly] = []
    seen_rules: set[str] = set()
    for anomaly in later:
        if anomaly.rule_id in seen_rules:
            continue
        seen_rules.add(anomaly.rule_id)
        picked.append(anomaly)
        if len(picked) >= limit:
            break
    return tuple(picked)


def weather_line(day: DayForecast) -> str:
    return (
        f"{weather_text(day.weather_code)} {day.tmin:.0f}~{day.tmax:.0f}℃ "
        f"体感 {day.apparent_min:.0f}~{day.apparent_max:.0f}℃ · "
        f"风 {wind_level(day.wind_max)} 级 · 降水 {day.precip_prob}%"
    )
