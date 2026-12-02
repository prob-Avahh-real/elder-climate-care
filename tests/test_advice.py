from __future__ import annotations

import unittest
from datetime import datetime

from tianyi.advice import build_plan, outfit_for, tomorrow_summary, upcoming
from tianyi.config import DEFAULT_SETTINGS
from tianyi.rules import analyze
from tests.helpers import make_day

ELDER = {
    "id": "e1",
    "name": "外婆",
    "city": "杭州",
    "age": 78,
    "runs_cold": True,
    "conditions": ["高血压", "关节炎"],
    "mobility": "slow",
}


class OutfitTest(unittest.TestCase):
    def test_hot_day_is_light_and_sun_proof(self):
        day = make_day(tmax=36, tmin=27, apparent_max=38, uv_max=8, humidity_min=50)
        outfit = outfit_for(day, ELDER, analyze([day], DEFAULT_SETTINGS, ELDER))
        self.assertIn("短袖", outfit.layers[0])
        self.assertFalse(any("羽绒" in layer for layer in outfit.layers))
        self.assertIn("宽檐帽 / 遮阳伞", outfit.accessories)
        self.assertTrue(any("喝水" in note for note in outfit.notes))

    def test_cold_day_has_three_layers_and_warm_accessories(self):
        day = make_day(tmax=4, tmin=-3, apparent_max=1, apparent_min=-8)
        outfit = outfit_for(day, ELDER, [])
        self.assertIn("保暖内衣", outfit.layers[0])
        self.assertTrue(any(layer.startswith("外层：加厚羽绒服") for layer in outfit.layers))
        self.assertIn("帽子", outfit.accessories)
        self.assertIn("手套", outfit.accessories)

    def test_big_diurnal_range_gets_onion_style(self):
        day = make_day(tmax=23, tmin=10, apparent_max=23, apparent_min=9, uv_max=2)
        outfit = outfit_for(day, ELDER, [])
        self.assertEqual(outfit.style, "温差大")
        self.assertIn("洋葱式", outfit.headline)
        self.assertTrue(any("夹克" in layer for layer in outfit.layers))
        self.assertIn("薄秋裤", outfit.bottoms)

    def test_rain_changes_shoes_and_brings_umbrella(self):
        day = make_day(tmax=20, tmin=15, precip_prob=80, precip_sum=12, weather_code=63)
        outfit = outfit_for(day, ELDER, [])
        self.assertIn("防水防滑鞋", outfit.shoes)
        self.assertIn("折叠伞", outfit.accessories)

    def test_air_quality_brings_mask(self):
        day = make_day(tmax=22, tmin=16, pm25_max=120)
        outfit = outfit_for(day, ELDER, [])
        self.assertIn("口罩", outfit.accessories)


class ConditionTest(unittest.TestCase):
    def test_condition_keywords_produce_tips(self):
        day = make_day(tmax=23, tmin=10)
        plan = build_plan(ELDER, [day], [], DEFAULT_SETTINGS, now=datetime(2026, 12, 2, 6, 30))
        text = "\n".join(plan.condition_notes)
        self.assertIn("慢一点", text)
        self.assertIn("膝盖", text)
        self.assertIn("提前 10 分钟", text)

    def test_no_runs_cold_note_when_not_sensitive(self):
        elder = dict(ELDER, age=50, runs_cold=False, conditions=[], mobility="normal")
        outfit = outfit_for(make_day(tmax=23, tmin=18), elder, [])
        self.assertFalse(any("长辈怕冷" in note for note in outfit.notes))


class PlanTest(unittest.TestCase):
    def test_plan_has_timeline_tomorrow_and_disclaimer_data(self):
        today = make_day("2026-12-02", tmax=23, tmin=10)
        tomorrow = make_day("2026-12-03", tmax=18, tmin=9)
        anomalies = analyze([today, tomorrow], DEFAULT_SETTINGS, ELDER)
        plan = build_plan(ELDER, [today, tomorrow], anomalies, DEFAULT_SETTINGS, now=datetime(2026, 12, 2, 6, 30))
        self.assertEqual(plan.name, "外婆")
        self.assertEqual(len(plan.timeline), 3)
        self.assertIn("06-09", plan.timeline[0])
        self.assertIn("长袖", tomorrow_summary(plan, DEFAULT_SETTINGS))
        self.assertTrue(plan.anomalies)

    def test_upcoming_dedupes_rule_and_limits(self):
        days = [make_day(f"2026-12-{d:02d}", tmax=38, tmin=28) for d in (2, 3, 4)]
        anomalies = analyze(days, DEFAULT_SETTINGS, ELDER)
        plan = build_plan(ELDER, days, anomalies, DEFAULT_SETTINGS)
        later = upcoming(plan, 2)
        self.assertLessEqual(len(later), 2)
        self.assertEqual(len({a.rule_id for a in later}), len(later))

    def test_empty_days_raises(self):
        with self.assertRaises(ValueError):
            build_plan(ELDER, [], [], DEFAULT_SETTINGS)


if __name__ == "__main__":
    unittest.main()
