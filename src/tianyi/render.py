"""渲染层：微信文本卡、Markdown、手表/手机 HTML 卡、预警消息。

渲染只读 AdvicePlan，不再计算业务；换渠道（邮件/网页/手表）时
只需要新增一个 render_* 函数，规则与建议引擎不动。
"""

from __future__ import annotations

import html
from typing import Sequence

from .advice import tomorrow_summary, upcoming, weather_line
from .model import AdvicePlan, Anomaly, SEVERITY_ORDER, weather_text, wind_level


def _date_label(date_text: str, weekday: str = "") -> str:
    try:
        month, day = date_text[5:7].lstrip("0"), date_text[8:10].lstrip("0")
        label = f"{month}月{day}日"
    except (IndexError, ValueError):
        label = date_text
    return f"{label} {weekday}".strip()


def _uv_text(value: float | None) -> str:
    if value is None:
        return "紫外线 暂无"
    if value < 3:
        level = "弱"
    elif value < 5:
        level = "中等"
    elif value < 7:
        level = "较强"
    elif value < 10:
        level = "强"
    else:
        level = "很强"
    return f"紫外线 {value:.0f}（{level}）"


def _short_advice(text: str) -> str:
    for sep in ("；", "。"):
        if sep in text:
            return text.split(sep, 1)[0]
    return text


def _today_anomalies(plan: AdvicePlan) -> list[Anomaly]:
    rows = [a for a in plan.anomalies if a.date == plan.day.date]
    rows.sort(key=lambda a: -a.severity_rank)
    return rows


def render_text(plan: AdvicePlan, settings: dict | None = None) -> str:
    settings = settings or {}
    day = plan.day
    lines: list[str] = [
        "🧥 添衣 · 今日护理卡",
        f"{_date_label(day.date, day.weekday_name)} · {plan.place_line}",
        f"长辈：{plan.name}",
        "",
        "━━ 今日天气 ━━",
        weather_line(day),
        f"{_uv_text(day.uv_max)}",
        "",
        "━━ 今日穿衣 ━━",
        plan.outfit.headline,
        *[f"· {layer}" for layer in plan.outfit.layers],
        f"· {plan.outfit.bottoms}",
        f"· {plan.outfit.shoes}",
    ]
    if plan.outfit.accessories:
        lines.append(f"· 配件：{'、'.join(plan.outfit.accessories)}")

    lines += ["", "━━ 时段提醒 ━━", *[f"· {row}" for row in plan.timeline]]

    today = _today_anomalies(plan)
    if today:
        lines += ["", "━━ 今日留意 ━━"]
        for anomaly in today[:3]:
            lines.append(f"⚠ {anomaly.title}：{anomaly.detail}")
            lines.append(f"   → {anomaly.advice}")

    later = upcoming(plan, limit=2)
    if later:
        lines += ["", "━━ 提前预警 ━━"]
        for anomaly in later:
            lines.append(f"· {_date_label(anomaly.date)} {anomaly.title}：{anomaly.detail}")
            lines.append(f"  应对：{_short_advice(anomaly.advice)}")

    if plan.tomorrow:
        tm = plan.tomorrow
        lines += [
            "",
            "━━ 明日预告 ━━",
            f"{_date_label(tm.date, tm.weekday_name)} · {weather_text(tm.weather_code)} {tm.tmin:.0f}~{tm.tmax:.0f}℃",
            f"穿衣：{tomorrow_summary(plan, settings)}",
        ]

    if plan.seasonal:
        lines += [
            "",
            "━━ 气候背景 ━━",
            plan.seasonal.label,
            *[f"· {line}" for line in plan.seasonal.lines],
            f"来源：{plan.seasonal.source} · 更新 {plan.seasonal.updated}",
        ]

    if plan.condition_notes:
        lines += ["", "━━ 身体提醒 ━━", *[f"· {note}" for note in plan.condition_notes]]

    if plan.outfit.notes:
        lines += ["", "穿衣小提示：", *[f"· {note}" for note in plan.outfit.notes[:3]]]

    disclaimer = (settings.get("advice") or {}).get("disclaimer", "以上为生活护理建议，请遵医嘱。")
    lines += ["", f"— {disclaimer}", f"数据：Open-Meteo · 更新 {plan.generated_at}"]
    return "\n".join(lines)


def render_markdown(plan: AdvicePlan, settings: dict | None = None) -> str:
    settings = settings or {}
    day = plan.day
    lines: list[str] = [
        f"# 🧥 添衣 · {plan.name}今日护理卡",
        f"**{_date_label(day.date, day.weekday_name)} · {plan.place_line}**",
        "",
        "## 今日天气",
        f"- {weather_line(day)}",
        f"- {_uv_text(day.uv_max)}",
        "",
        "## 今日穿衣",
        f"**{plan.outfit.headline}**",
        "",
        *[f"- {layer}" for layer in plan.outfit.layers],
        f"- {plan.outfit.bottoms}",
        f"- {plan.outfit.shoes}",
    ]
    if plan.outfit.accessories:
        lines.append(f"- 配件：{'、'.join(plan.outfit.accessories)}")

    lines += ["", "## 时段提醒", *[f"- {row}" for row in plan.timeline]]

    today = _today_anomalies(plan)
    if today:
        lines += ["", "## 今日留意"]
        for anomaly in today[:3]:
            lines += [f"### ⚠ {anomaly.title}", f"{anomaly.detail}", f"> {anomaly.advice}"]

    later = upcoming(plan, limit=2)
    if later:
        lines += ["", "## 提前预警"]
        for anomaly in later:
            lines.append(f"- **{_date_label(anomaly.date)} {anomaly.title}**：{anomaly.detail}")
            lines.append(f"  - 应对：{_short_advice(anomaly.advice)}")

    if plan.tomorrow:
        tm = plan.tomorrow
        lines += [
            "",
            "## 明日预告",
            f"**{_date_label(tm.date, tm.weekday_name)} · {weather_text(tm.weather_code)} {tm.tmin:.0f}~{tm.tmax:.0f}℃**",
            f"穿衣：{tomorrow_summary(plan, settings)}",
        ]

    if plan.seasonal:
        lines += [
            "",
            "## 气候背景",
            f"**{plan.seasonal.label}**",
            *[f"- {line}" for line in plan.seasonal.lines],
            f"*来源：{plan.seasonal.source}，更新 {plan.seasonal.updated}*",
        ]

    if plan.condition_notes:
        lines += ["", "## 身体提醒", *[f"- {note}" for note in plan.condition_notes]]

    disclaimer = (settings.get("advice") or {}).get("disclaimer", "以上为生活护理建议，请遵医嘱。")
    lines += ["", "---", f"*{disclaimer}*", f"*数据：Open-Meteo · 更新 {plan.generated_at}*"]
    return "\n".join(lines)


HTML_CSS = """
:root {
  --paper: #f2ebdf;
  --card: #fffdf8;
  --ink: #24312b;
  --muted: #6f7a72;
  --line: #e4dacb;
  --accent: #a9502c;
  --accent-soft: #f3ded2;
  --green: #2f6b57;
  --green-soft: #e2efe8;
  --blue: #2f5f86;
  --blue-soft: #e3edf5;
  --amber: #a9701f;
  --amber-soft: #f7e9cf;
  --red: #a83a2c;
  --red-soft: #f7ddd8;
  --radius: 18px;
}
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body {
  background: var(--paper);
  color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif;
  font-size: 16px;
  line-height: 1.6;
  padding: 18px 14px 28px;
}
.card {
  max-width: 460px;
  margin: 0 auto;
  background: var(--card);
  border-radius: 26px;
  box-shadow: 0 18px 50px rgba(74, 58, 38, .16);
  overflow: hidden;
  border: 1px solid rgba(120, 95, 60, .10);
}
.hero {
  position: relative;
  padding: 22px 22px 20px;
  background:
    radial-gradient(120% 90% at 100% 0%, var(--accent-soft) 0%, transparent 58%),
    linear-gradient(160deg, #fffdf8 0%, #fbf4e8 100%);
  border-bottom: 1px solid var(--line);
}
.brand {
  display: flex;
  align-items: baseline;
  gap: 8px;
  font-weight: 700;
  letter-spacing: .08em;
  color: var(--accent);
  font-size: 15px;
}
.brand small {
  font-weight: 500;
  letter-spacing: .02em;
  color: var(--muted);
  font-size: 12px;
}
.hero h1 {
  margin: 14px 0 2px;
  font-size: 24px;
  line-height: 1.25;
  letter-spacing: .01em;
}
.place {
  margin: 0;
  color: var(--muted);
  font-size: 14px;
}
.temp-row {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin: 16px 0 4px;
}
.temp-row strong {
  font-size: 46px;
  line-height: 1;
  font-weight: 650;
  letter-spacing: -0.03em;
}
.temp-row .dash { color: var(--muted); font-size: 24px; }
.temp-row em {
  font-style: normal;
  color: var(--muted);
  font-size: 13px;
  margin-left: 8px;
}
.weather-line {
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 13px;
}
.badge {
  display: inline-block;
  margin-top: 12px;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--green-soft);
  color: var(--green);
  font-size: 12px;
  font-weight: 600;
}
.theme-hot .badge { background: var(--red-soft); color: var(--red); }
.theme-cold .badge { background: var(--blue-soft); color: var(--blue); }
section { padding: 18px 22px; border-bottom: 1px solid var(--line); }
section:last-of-type { border-bottom: 0; }
h2 {
  margin: 0 0 10px;
  font-size: 13px;
  letter-spacing: .14em;
  color: var(--accent);
  font-weight: 700;
}
.outfit-headline {
  margin: 0 0 12px;
  font-size: 19px;
  font-weight: 650;
  line-height: 1.4;
}
ul { list-style: none; margin: 0; padding: 0; }
.layers li {
  display: grid;
  grid-template-columns: 48px 1fr;
  gap: 10px;
  padding: 7px 0;
  border-bottom: 1px dashed var(--line);
  font-size: 15px;
}
.layers li:last-child { border-bottom: 0; }
.pill {
  align-self: start;
  text-align: center;
  font-size: 11px;
  font-weight: 700;
  color: var(--green);
  background: var(--green-soft);
  border-radius: 999px;
  padding: 2px 0;
  margin-top: 3px;
}
.chips { display: flex; flex-wrap: wrap; gap: 7px; margin-top: 10px; }
.chip {
  font-size: 12px;
  color: var(--ink);
  background: #f4eee3;
  border: 1px solid var(--line);
  border-radius: 999px;
  padding: 3px 9px;
}
.timeline { position: relative; padding-left: 4px; }
.timeline li {
  display: grid;
  grid-template-columns: 86px 1fr;
  gap: 10px;
  padding: 7px 0;
  font-size: 14px;
}
.timeline .time { color: var(--accent); font-weight: 650; font-size: 13px; }
.timeline p { margin: 0; }
.alert {
  border-left: 4px solid var(--amber);
  background: var(--amber-soft);
  border-radius: 10px;
  padding: 10px 12px;
  margin: 0 0 9px;
}
.alert:last-child { margin-bottom: 0; }
.alert.danger { border-left-color: var(--red); background: var(--red-soft); }
.alert-title { font-weight: 700; font-size: 14px; }
.alert-detail { margin: 2px 0 0; color: var(--muted); font-size: 13px; }
.alert-advice { margin: 5px 0 0; font-size: 13px; }
.upcoming li {
  display: grid;
  grid-template-columns: 66px 1fr;
  gap: 8px;
  padding: 5px 0;
  font-size: 13px;
}
.upcoming .when { color: var(--accent); font-weight: 650; }
.tomorrow-box {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  background: #f7f1e6;
  border-radius: 14px;
  padding: 12px 14px;
}
.tomorrow-box strong { font-size: 15px; }
.tomorrow-box span { color: var(--muted); font-size: 13px; text-align: right; }
.seasonal {
  background: linear-gradient(180deg, #f2f7f1 0%, #fbfdf9 100%);
}
.seasonal-label {
  margin: 0 0 6px;
  font-size: 15px;
  font-weight: 650;
  line-height: 1.45;
}
.seasonal-source {
  margin: 9px 0 0;
  color: var(--muted);
  font-size: 11px;
}
.notes li {
  position: relative;
  padding: 5px 0 5px 16px;
  font-size: 13px;
  color: #3c4a43;
}
.notes li::before {
  content: "";
  position: absolute;
  left: 2px;
  top: 13px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--accent);
}
footer {
  padding: 16px 22px 20px;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.7;
  background: #fbf7ee;
}
footer .meta { margin-top: 4px; opacity: .8; }
@media (max-width: 340px) {
  body { padding: 8px 6px 16px; font-size: 15px; }
  .card { border-radius: 18px; }
  .hero, section { padding: 14px 14px; }
  .hero h1 { font-size: 20px; margin-top: 10px; }
  .temp-row strong { font-size: 34px; }
  .temp-row em { display: block; margin-left: 0; }
  .layers li { grid-template-columns: 42px 1fr; font-size: 14px; }
  .timeline li { grid-template-columns: 70px 1fr; font-size: 13px; }
  h2 { margin-bottom: 8px; }
  footer { padding: 12px 14px 16px; }
}
@media (prefers-color-scheme: dark) {
  :root {
    --paper: #171b18;
    --card: #202621;
    --ink: #edf1ea;
    --muted: #a6b0a7;
    --line: #344038;
    --accent: #e59a72;
    --accent-soft: #3a2a22;
    --green: #86c3aa;
    --green-soft: #243b31;
    --blue: #9dc4e0;
    --blue-soft: #24323d;
    --amber: #e0b46f;
    --amber-soft: #3a3020;
    --red: #e79a8f;
    --red-soft: #3c2824;
  }
  .hero { background: radial-gradient(120% 90% at 100% 0%, var(--accent-soft) 0%, transparent 58%), linear-gradient(160deg, #202621 0%, #1c211d 100%); }
  .chip, .tomorrow-box, footer { background: #262d27; }
  .seasonal { background: #222b24; }
  .notes li { color: #d7ded6; }
}
@media print {
  :root {
    --paper: #ffffff;
    --card: #ffffff;
    --ink: #1d2621;
    --muted: #5f6a62;
    --line: #ddd6c9;
  }
  body { background: #fff; padding: 0; }
  .card { max-width: none; box-shadow: none; border: 1px solid var(--line); border-radius: 0; }
  .hero { background: #fff; }
}
"""


def _esc(value: object) -> str:
    return html.escape(str(value))


def _split_layer(layer: str) -> tuple[str, str]:
    if "：" in layer:
        label, value = layer.split("：", 1)
        return label, value
    return "穿衣", layer


def _alert_html(anomaly: Anomaly) -> str:
    cls = "alert danger" if anomaly.severity == "danger" else "alert"
    return (
        f'<article class="{cls}">'
        f'<div class="alert-title">⚠ {_esc(anomaly.title)}</div>'
        f'<p class="alert-detail">{_esc(anomaly.detail)}</p>'
        f'<p class="alert-advice">{_esc(anomaly.advice)}</p>'
        "</article>"
    )


def render_html(plan: AdvicePlan, settings: dict | None = None) -> str:
    settings = settings or {}
    day = plan.day
    theme = "theme-mild"
    if plan.outfit.style in ("酷热", "炎热", "热"):
        theme = "theme-hot"
    elif plan.outfit.style in ("冷", "寒冷", "严寒"):
        theme = "theme-cold"

    layers = "".join(
        f'<li><span class="pill">{_esc(_split_layer(layer)[0])}</span><span>{_esc(_split_layer(layer)[1])}</span></li>'
        for layer in (*plan.outfit.layers, plan.outfit.bottoms, plan.outfit.shoes)
    )
    accessories = "".join(f'<span class="chip">{_esc(item)}</span>' for item in plan.outfit.accessories)
    timeline = "".join(
        f'<li><span class="time">{_esc(row.split(" ", 1)[0])}</span><p>{_esc(row.split(" ", 1)[1] if " " in row else row)}</p></li>'
        for row in plan.timeline
    )
    today = _today_anomalies(plan)
    alerts = "".join(_alert_html(a) for a in today[:3]) or '<p class="weather-line">今天没有需要特别防范的天气。</p>'
    later = upcoming(plan, limit=2)
    upcoming_html = ""
    if later:
        items = "".join(
            f'<li><span class="when">{_esc(_date_label(a.date))}</span><span><strong>{_esc(a.title)}</strong> · {_esc(a.detail)}<br>应对：{_esc(_short_advice(a.advice))}</span></li>'
            for a in later
        )
        upcoming_html = f'<section><h2>提前预警</h2><ul class="upcoming">{items}</ul></section>'

    tomorrow_html = ""
    if plan.tomorrow:
        tm = plan.tomorrow
        tomorrow_html = (
            "<section><h2>明日预告</h2>"
            '<div class="tomorrow-box">'
            f"<strong>{_esc(_date_label(tm.date, tm.weekday_name))}<br>{_esc(weather_text(tm.weather_code))} {tm.tmin:.0f}~{tm.tmax:.0f}℃</strong>"
            f"<span>穿衣<br>{_esc(tomorrow_summary(plan, settings))}</span>"
            "</div></section>"
        )

    condition_html = ""
    if plan.condition_notes:
        items = "".join(f"<li>{_esc(note)}</li>" for note in plan.condition_notes)
        condition_html = f'<section><h2>身体提醒</h2><ul class="notes">{items}</ul></section>'

    seasonal_html = ""
    if plan.seasonal:
        items = "".join(f"<li>{_esc(line)}</li>" for line in plan.seasonal.lines)
        seasonal_html = (
            '<section class="seasonal">'
            "<h2>气候背景</h2>"
            f'<p class="seasonal-label">{_esc(plan.seasonal.label)}</p>'
            f'<ul class="notes">{items}</ul>'
            f'<p class="seasonal-source">来源：{_esc(plan.seasonal.source)} · 更新 {_esc(plan.seasonal.updated)}</p>'
            "</section>"
        )

    outfit_notes = "".join(f"<li>{_esc(note)}</li>" for note in plan.outfit.notes[:3])
    disclaimer = (settings.get("advice") or {}).get("disclaimer", "以上为生活护理建议，请遵医嘱。")
    title = f"添衣 · {plan.name}的护理卡"

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#f2ebdf">
<title>{_esc(title)}</title>
<style>{HTML_CSS}</style>
</head>
<body class="{theme}">
<main class="card">
  <header class="hero">
    <div class="brand">添衣 <small>长辈气候护理</small></div>
    <h1>{_esc(_date_label(day.date, day.weekday_name))}</h1>
    <p class="place">{_esc(plan.place_line)} · {_esc(plan.name)}</p>
    <div class="temp-row"><strong>{day.tmin:.0f}°</strong><span class="dash">—</span><strong>{day.tmax:.0f}°</strong><em>体感 {day.apparent_min:.0f}~{day.apparent_max:.0f}°</em></div>
    <p class="weather-line">{_esc(weather_text(day.weather_code))} · 风 {wind_level(day.wind_max)} 级 · 降水 {day.precip_prob}% · {_esc(_uv_text(day.uv_max))}</p>
    <span class="badge">{_esc(plan.outfit.style)}</span>
  </header>
  <section>
    <h2>今日穿衣</h2>
    <p class="outfit-headline">{_esc(plan.outfit.headline)}</p>
    <ul class="layers">{layers}</ul>
    <div class="chips">{accessories}</div>
  </section>
  <section>
    <h2>时段提醒</h2>
    <ul class="timeline">{timeline}</ul>
  </section>
  <section>
    <h2>今日留意</h2>
    {alerts}
  </section>
  {upcoming_html}
  {tomorrow_html}
  {seasonal_html}
  {condition_html}
  <section>
    <h2>穿衣小提示</h2>
    <ul class="notes">{outfit_notes}</ul>
  </section>
  <footer>
    {_esc(disclaimer)}
    <div class="meta">数据：Open-Meteo · 更新 {_esc(plan.generated_at)}</div>
  </footer>
</main>
</body>
</html>
"""


def render_watch(elder_results: Sequence[tuple[dict, Sequence[Anomaly]]], horizon_days: int = 3) -> str:
    """只输出新异常的预警消息；没有新异常时返回空字符串（cron 静默）。

    同一类异常在窗口内只报最严重的一天（同级别取最早），
    避免「空气质量差」连续三天刷屏。
    """
    blocks: list[str] = []
    for elder, anomalies in elder_results:
        fresh = [a for a in anomalies if a.severity_rank >= SEVERITY_ORDER["warn"]]
        if not fresh:
            continue
        grouped: dict[str, Anomaly] = {}
        dates: dict[str, list[str]] = {}
        for anomaly in fresh:
            dates.setdefault(anomaly.rule_id, []).append(anomaly.date)
            current = grouped.get(anomaly.rule_id)
            if current is None or anomaly.severity_rank > current.severity_rank or (
                anomaly.severity_rank == current.severity_rank and anomaly.date < current.date
            ):
                grouped[anomaly.rule_id] = anomaly
        picked = sorted(grouped.values(), key=lambda a: (a.date, -a.severity_rank))
        lines = [f"{elder.get('name')}（{elder.get('city')}）未来 {horizon_days} 天有 {len(picked)} 项风险："]
        for anomaly in picked:
            span = ""
            rule_dates = sorted(set(dates.get(anomaly.rule_id, [])))
            if len(rule_dates) > 1:
                span = f"（持续至 {_date_label(rule_dates[-1])}）"
            lines.append(f"· {_date_label(anomaly.date)} {anomaly.title}{span}：{anomaly.detail}")
            lines.append(f"  应对：{_short_advice(anomaly.advice)}")
        blocks.append("\n".join(lines))
    if not blocks:
        return ""
    return "⚠️ 添衣 · 异常天气预警\n\n" + "\n\n".join(blocks) + "\n\n—— 提前准备，别等降温才找衣服。"
