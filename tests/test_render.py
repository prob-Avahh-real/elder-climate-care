from __future__ import annotations

import copy
import unittest
from datetime import datetime

from tianyi.advice import build_plan
from tianyi.config import DEFAULT_SETTINGS
from tianyi.model import Anomaly
from tianyi.render import render_html, render_markdown, render_text, render_watch
from tianyi.rules import analyze
from tests.helpers import make_day

ELDER = {
    "id": "e1",
    "name": "外婆",
    "city": "杭州",
    "age": 78,
    "runs_cold": True,
    "conditions": ["高血压"],
}


def make_plan(seasonal: bool = True):
    settings = copy.deepcopy(DEFAULT_SETTINGS)
    if seasonal:
        settings["seasonal_context"] = {
            "enabled": True,
            "label": "2026年12月 · 超强厄尔尼诺峰值期",
            "updated": "2026-12-02",
            "valid_until": "2027-02-28",
            "max_age_days": 60,
            "source": "国家气候中心 / 浙江省气候中心",
            "lines": ["今冬总体偏暖但寒潮偏多", "浙江12月降水偏多"],
        }
    today = make_day("2026-12-02", tmax=23, tmin=10, uv_max=2, pm25_max=120)
    tomorrow = make_day("2026-12-03", tmax=18, tmin=9, precip_prob=80, precip_sum=12, weather_code=63)
    days = [today, tomorrow] + [make_day(f"2026-12-{d:02d}", tmax=12, tmin=4) for d in (4, 5)]
    anomalies = analyze(days, settings, ELDER)
    return build_plan(ELDER, days, anomalies, settings, now=datetime(2026, 12, 2, 6, 30))


class TextRenderTest(unittest.TestCase):
    def test_text_has_all_sections_and_no_python_none(self):
        text = render_text(make_plan(), DEFAULT_SETTINGS)
        for section in ("今日天气", "今日穿衣", "时段提醒", "今日留意", "明日预告", "气候背景", "数据：Open-Meteo"):
            self.assertIn(section, text)
        self.assertNotIn("None", text)
        self.assertIn("外婆", text)
        self.assertIn("PM2.5", text)
        self.assertIn("超强厄尔尼诺", text)

    def test_text_marks_upcoming_risk(self):
        text = render_text(make_plan(), DEFAULT_SETTINGS)
        self.assertIn("提前预警", text)
        self.assertIn("12月3日", text)
        self.assertIn("降雨", text)

    def test_seasonal_context_can_be_absent(self):
        text = render_text(make_plan(seasonal=False), DEFAULT_SETTINGS)
        self.assertNotIn("气候背景", text)


class HtmlRenderTest(unittest.TestCase):
    def test_html_is_mobile_and_watch_ready(self):
        html = render_html(make_plan(), DEFAULT_SETTINGS)
        self.assertTrue(html.startswith("<!doctype html>"))
        self.assertIn('name="viewport"', html)
        self.assertIn("@media (max-width: 340px)", html)
        self.assertIn("今日穿衣", html)
        self.assertIn("prefers-color-scheme: dark", html)
        self.assertIn("@media print", html)
        self.assertIn("气候背景", html)
        self.assertIn("seasonal-label", html)

    def test_html_escapes_elder_name(self):
        plan = make_plan()
        plan.elder["name"] = "<script>alert(1)</script>"
        html = render_html(plan, DEFAULT_SETTINGS)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_markdown_has_headers(self):
        md = render_markdown(make_plan(), DEFAULT_SETTINGS)
        self.assertTrue(md.startswith("# "))
        self.assertIn("## 今日穿衣", md)
        self.assertIn("---", md)


class WatchRenderTest(unittest.TestCase):
    def test_silent_when_nothing_new(self):
        self.assertEqual(render_watch([], 3), "")

    def test_alert_contains_action(self):
        plan = make_plan()
        anomaly = Anomaly(
            rule_id="cold_wave",
            title="寒潮降温",
            severity="danger",
            date="2026-12-05",
            detail="24 小时最高温从 22℃ 降到 8℃（降 14℃），最低 2℃",
            advice="提前备好羽绒服、帽子围巾；清晨不要外出锻炼。",
        )
        text = render_watch([(plan.elder, [anomaly])], 3)
        self.assertIn("异常天气预警", text)
        self.assertIn("寒潮降温", text)
        self.assertIn("提前备好羽绒服", text)
        self.assertIn("外婆", text)

    def test_info_only_is_filtered_out(self):
        plan = make_plan()
        anomaly = Anomaly("x", "小提示", "info", "2026-12-03", "无", "无")
        self.assertEqual(render_watch([(plan.elder, [anomaly])], 3), "")

    def test_same_rule_across_days_is_grouped(self):
        plan = make_plan()
        rows = [
            Anomaly("air_quality", "空气质量差", "danger", "2026-12-02", "PM2.5 180", "戴口罩"),
            Anomaly("air_quality", "空气质量差", "warn", "2026-12-03", "PM2.5 100", "戴口罩"),
            Anomaly("air_quality", "空气质量差", "warn", "2026-12-04", "PM2.5 90", "戴口罩"),
            Anomaly("diurnal_range", "昼夜温差大", "warn", "2026-12-02", "温差 13℃", "洋葱式穿衣"),
        ]
        text = render_watch([(plan.elder, rows)], 3)
        self.assertEqual(text.count("空气质量差"), 1)
        self.assertIn("持续至 12月4日", text)
        self.assertIn("2 项风险", text)


if __name__ == "__main__":
    unittest.main()
