from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from tianyi.config import DEFAULT_SETTINGS
from tianyi.providers import OpenMeteoProvider, ProviderError
from tests.helpers import raw_open_meteo_fixture, write_fixture

ROOT = Path(__file__).resolve().parents[1]
ELDER = {"id": "e", "name": "长辈", "city": "杭州", "latitude": 30.2741, "longitude": 120.1551, "timezone": "Asia/Shanghai"}


class ProviderTest(unittest.TestCase):
    def test_parses_captured_real_fixture(self):
        provider = OpenMeteoProvider(ROOT / "tests" / "fixtures" / "open_meteo_hangzhou.json")
        days = provider.fetch(ELDER, DEFAULT_SETTINGS)
        self.assertEqual(len(days), 7)
        self.assertEqual(days[0].date, "2026-12-02")
        self.assertAlmostEqual(days[0].tmax, 22.7)
        self.assertEqual(len(days[0].periods), 3)
        self.assertIsNotNone(days[0].pm25_max)
        self.assertIsNotNone(days[0].humidity_min)
        self.assertLess(days[0].humidity_min, days[0].humidity_max)

    def test_synthetic_fixture_periods_and_pm25(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_fixture(Path(tmp) / "f.json", raw_open_meteo_fixture(start=date(2026, 12, 2), pm25_pattern=[90]))
            days = OpenMeteoProvider(path).fetch(ELDER, DEFAULT_SETTINGS)
        self.assertEqual(len(days), 7)
        self.assertEqual(days[0].periods[0].label, "清晨")
        self.assertEqual(days[0].periods[1].label, "午后")
        self.assertGreaterEqual(days[0].periods[1].temp, days[0].periods[0].temp)
        self.assertEqual(days[0].pm25_max, 90)

    def test_bad_payload_has_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps({"forecast": {"daily": {}}, "air_quality": {}}), encoding="utf-8")
            with self.assertRaises(ProviderError) as ctx:
                OpenMeteoProvider(path).fetch(ELDER, DEFAULT_SETTINGS)
            self.assertEqual(ctx.exception.reason, "bad_payload")

    def test_missing_fixture_has_reason(self):
        with self.assertRaises(ProviderError) as ctx:
            OpenMeteoProvider(Path("/nonexistent.json")).fetch(ELDER, DEFAULT_SETTINGS)
        self.assertEqual(ctx.exception.reason, "fixture")


if __name__ == "__main__":
    unittest.main()
