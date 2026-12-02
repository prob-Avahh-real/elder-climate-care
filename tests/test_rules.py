from __future__ import annotations

import unittest

from tianyi.config import DEFAULT_SETTINGS
from tianyi.model import SEVERITY_ORDER
from tianyi.rules import analyze, filter_horizon, filter_severity, registered_rules
from tests.helpers import make_day


def run(days, elder=None):
    return analyze(days, DEFAULT_SETTINGS, elder or {"id": "e", "name": "长辈"})


def by_rule(anomalies, rule_id):
    return [a for a in anomalies if a.rule_id == rule_id]


class RuleRegistryTest(unittest.TestCase):
    def test_expected_rules_registered(self):
        expected = {
            "heat_wave", "cold_wave", "sharp_rise", "diurnal_range", "wind_chill",
            "heat_index", "heavy_rain", "uv_high", "dry_air", "humid_heat",
            "air_quality", "severe_cold",
        }
        self.assertEqual(expected, set(registered_rules()))


class TemperatureRulesTest(unittest.TestCase):
    def test_pleasant_day_has_no_anomalies(self):
        day = make_day(tmin=18, tmax=24, uv_max=3, wind_max=2, humidity_min=45, pm25_max=20)
        self.assertEqual(run([day]), [])

    def test_heat_wave_levels(self):
        warm = run([make_day(tmin=26, tmax=36, pm25_max=10)])
        self.assertEqual([a.severity for a in by_rule(warm, "heat_wave")], ["warn"])
        hot = run([make_day(tmin=28, tmax=38, pm25_max=10)])
        self.assertEqual([a.severity for a in by_rule(hot, "heat_wave")], ["danger"])
        extreme = run([make_day(tmin=30, tmax=41, pm25_max=10)])
        self.assertEqual(by_rule(extreme, "heat_wave")[0].title, "极端高温")

    def test_cold_wave_needs_big_drop_and_low_temp(self):
        days = [make_day("2026-12-02", tmax=22, tmin=10), make_day("2026-12-03", tmax=21, tmin=9), make_day("2026-12-04", tmax=9, tmin=2)]
        anomalies = run(days)
        cold = by_rule(anomalies, "cold_wave")
        self.assertEqual(len(cold), 1)
        self.assertEqual(cold[0].date, "2026-12-04")
        self.assertEqual(cold[0].severity, "danger")
        self.assertIn("降 12℃", cold[0].detail)

    def test_cold_wave_not_triggered_when_min_temp_is_mild(self):
        days = [make_day("2026-12-02", tmax=22, tmin=12), make_day("2026-12-03", tmax=10, tmin=8)]
        self.assertEqual(by_rule(run(days), "cold_wave"), [])

    def test_sharp_rise(self):
        days = [make_day("2026-12-02", tmax=10, tmin=5), make_day("2026-12-03", tmax=18, tmin=12)]
        rise = by_rule(run(days), "sharp_rise")
        self.assertEqual(len(rise), 1)
        self.assertEqual(rise[0].severity, "warn")

    def test_diurnal_range_levels(self):
        warn = run([make_day(tmin=11, tmax=23, pm25_max=10)])
        self.assertEqual(by_rule(warn, "diurnal_range")[0].severity, "warn")
        danger = run([make_day(tmin=8, tmax=24, pm25_max=10)])
        self.assertEqual(by_rule(danger, "diurnal_range")[0].severity, "danger")

    def test_severe_cold(self):
        day = run([make_day(tmin=-6, tmax=2, pm25_max=10)])
        self.assertEqual(by_rule(day, "severe_cold")[0].severity, "danger")


class WindMoistureRulesTest(unittest.TestCase):
    def test_wind_chill(self):
        day = run([make_day(tmin=5, tmax=12, apparent_min=1, wind_max=12, pm25_max=10)])
        chill = by_rule(day, "wind_chill")[0]
        self.assertEqual(chill.title, "风寒 + 大风")
        self.assertIn("12.0 m/s", chill.detail)

    def test_heavy_rain(self):
        day = run([make_day(tmax=22, tmin=18, precip_prob=85, precip_sum=30, weather_code=65, pm25_max=10)])
        rain = by_rule(day, "heavy_rain")[0]
        self.assertEqual(rain.severity, "danger")
        self.assertIn("30.0 mm", rain.detail)

    def test_dry_air(self):
        day = run([make_day(tmax=25, tmin=18, humidity_min=25, pm25_max=10)])
        self.assertEqual(by_rule(day, "dry_air")[0].severity, "warn")

    def test_humid_heat(self):
        day = run([make_day(tmax=31, tmin=26, humidity_max=90, apparent_max=36, pm25_max=10)])
        self.assertEqual(by_rule(day, "humid_heat")[0].severity, "warn")

    def test_air_quality(self):
        day = run([make_day(tmax=22, tmin=16, pm25_max=120)])
        self.assertEqual(by_rule(day, "air_quality")[0].severity, "danger")

    def test_uv(self):
        day = run([make_day(tmax=30, tmin=22, uv_max=8, pm25_max=10)])
        self.assertEqual(by_rule(day, "uv_high")[0].severity, "warn")


class FiltersTest(unittest.TestCase):
    def test_horizon_and_severity(self):
        days = [make_day(f"2026-12-{day:02d}", tmax=38, tmin=28) for day in range(2, 6)]
        anomalies = run(days)
        self.assertTrue(all(a.date <= "2026-12-04" for a in filter_horizon(anomalies, days, 3)))
        self.assertTrue(all(SEVERITY_ORDER[a.severity] >= 2 for a in filter_severity(anomalies, "warn")))

    def test_null_rule_config_falls_back_to_defaults(self):
        anomalies = analyze([make_day(tmax=36, tmin=26, pm25_max=10)], {"rules": {"heat_wave": None}}, {})
        self.assertEqual([a.severity for a in by_rule(anomalies, "heat_wave")], ["warn"])

    def test_dedupes_same_rule_and_date(self):
        day = run([make_day(tmax=38, tmin=28)])
        keys = [(a.rule_id, a.date) for a in day]
        self.assertEqual(len(keys), len(set(keys)))


if __name__ == "__main__":
    unittest.main()
