from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tianyi.config import ConfigError, DEFAULT_SETTINGS, load_config

ROOT = Path(__file__).resolve().parents[1]


class ConfigTest(unittest.TestCase):
    def test_example_config_loads_and_normalizes(self):
        config = load_config(ROOT / "config" / "elders.example.json")
        elder = config["elders"][0]
        self.assertEqual(elder["id"], "elder-hz")
        self.assertAlmostEqual(elder["latitude"], 30.2741)
        self.assertTrue(elder["runs_cold"])
        self.assertEqual(elder["timezone"], "Asia/Shanghai")

    def test_settings_deep_merge(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            path.write_text(json.dumps({
                "settings": {"horizon_days": 5, "rules": {"heat_wave": {"warn": 33}}},
                "elders": [{"id": "e", "name": "奶奶", "city": "北京", "latitude": 39.9, "longitude": 116.4}],
            }), encoding="utf-8")
            config = load_config(path)
            self.assertEqual(config["settings"]["horizon_days"], 5)
            self.assertEqual(config["settings"]["rules"]["heat_wave"]["warn"], 33)
            self.assertEqual(config["settings"]["rules"]["heat_wave"]["danger"], DEFAULT_SETTINGS["rules"]["heat_wave"]["danger"])
            self.assertTrue(config["settings"]["rules"]["cold_wave"])

    def test_duplicate_id_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            elder = {"id": "same", "name": "奶奶", "city": "北京", "latitude": 39.9, "longitude": 116.4}
            path.write_text(json.dumps({"elders": [elder, elder]}), encoding="utf-8")
            with self.assertRaises(ConfigError) as ctx:
                load_config(path)
            self.assertIn("重复", ctx.exception.reason)

    def test_missing_coordinates_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            path.write_text(json.dumps({"elders": [{"id": "e", "name": "奶奶", "city": "北京"}]}), encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(path)

    def test_missing_file_rejected(self):
        with self.assertRaises(ConfigError):
            load_config("/nonexistent/elders.json")

    def test_horizon_is_clamped_to_forecast(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            path.write_text(json.dumps({
                "settings": {"forecast_days": 3, "horizon_days": 99},
                "elders": [{"id": "e", "name": "奶奶", "city": "北京", "latitude": 39.9, "longitude": 116.4}],
            }), encoding="utf-8")
            config = load_config(path)
            self.assertEqual(config["settings"]["horizon_days"], 3)


if __name__ == "__main__":
    unittest.main()
