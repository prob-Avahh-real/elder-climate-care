from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from pathlib import Path

from tianyi.cli import main
from tests.helpers import raw_open_meteo_fixture, write_fixture


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.config = self.root / "elders.json"
        self.fixture = write_fixture(
            self.root / "fixture.json",
            raw_open_meteo_fixture(start=date.today(), pm25_pattern=[180, 120, 90, 40, 30, 25, 20]),
        )
        self.config.write_text(json.dumps({
            "settings": {
                "horizon_days": 3,
                "seasonal_context": {
                    "enabled": True,
                    "label": "2026年12月 · 超强厄尔尼诺峰值期",
                    "updated": date.today().isoformat(),
                    "valid_until": (date.today() + timedelta(days=60)).isoformat(),
                    "max_age_days": 60,
                    "source": "国家气候中心 / 浙江省气候中心",
                    "lines": ["今冬总体偏暖但寒潮偏多", "浙江12月降水偏多"],
                },
            },
            "elders": [{
                "id": "elder-hz",
                "name": "外婆",
                "city": "杭州",
                "latitude": 30.2741,
                "longitude": 120.1551,
                "age": 78,
                "runs_cold": True,
                "conditions": ["高血压"],
            }],
        }), encoding="utf-8")
        self.base = ["--config", str(self.config), "--fixture", str(self.fixture)]

    def tearDown(self):
        self.tmp.cleanup()

    def test_brief(self):
        code, out, err = run_cli(self.base + ["brief"])
        self.assertEqual(code, 0)
        self.assertIn("添衣 · 今日护理卡", out)
        self.assertIn("外婆", out)
        self.assertIn("今日穿衣", out)
        self.assertIn("PM2.5", out)
        self.assertIn("气候背景", out)
        self.assertEqual(err, "")

    def test_brief_out_file(self):
        target = self.root / "brief.md"
        code, out, err = run_cli(self.base + ["brief", "--format", "md", "--out", str(target)])
        self.assertEqual(code, 0)
        self.assertTrue(target.exists())
        self.assertIn("## 今日穿衣", target.read_text(encoding="utf-8"))
        self.assertIn(str(target), out)

    def test_watch_first_run_alerts_then_silent(self):
        state = self.root / "state"
        code, first, err = run_cli(self.base + ["watch", "--state-dir", str(state)])
        self.assertEqual(code, 0, err)
        self.assertIn("异常天气预警", first)
        self.assertIn("外婆", first)

        code, second, err = run_cli(self.base + ["watch", "--state-dir", str(state)])
        self.assertEqual(code, 0, err)
        self.assertEqual(second.strip(), "")

    def test_watch_dry_run_does_not_consume(self):
        state = self.root / "state"
        code, first, _ = run_cli(self.base + ["watch", "--dry-run", "--state-dir", str(state)])
        code2, second, _ = run_cli(self.base + ["watch", "--dry-run", "--state-dir", str(state)])
        self.assertEqual((code, code2), (0, 0))
        self.assertEqual(first, second)
        self.assertNotEqual(first.strip(), "")

    def test_watch_reset_replays_baseline(self):
        state = self.root / "state"
        run_cli(self.base + ["watch", "--state-dir", str(state)])
        code, out, _ = run_cli(self.base + ["watch", "--state-dir", str(state), "--reset"])
        self.assertEqual(code, 0)
        self.assertIn("异常天气预警", out)

    def test_check(self):
        code, out, err = run_cli(self.base + ["check", "--online"])
        self.assertEqual(code, 0, err)
        self.assertIn("外婆", out)
        self.assertIn("在线 OK", out)
        self.assertIn("气候背景", out)

    def test_bad_config_exit_2(self):
        bad = self.root / "bad.json"
        bad.write_text("{", encoding="utf-8")
        code, out, err = run_cli(["--config", str(bad), "brief"])
        self.assertEqual(code, 2)
        self.assertIn("配置错误", err)

    def test_missing_fixture_exit_3(self):
        code, out, err = run_cli(["--config", str(self.config), "--fixture", str(self.root / "missing.json"), "brief"])
        self.assertEqual(code, 3)
        self.assertIn("数据获取失败", err)

    def test_card_outputs_html(self):
        out_dir = self.root / "cards"
        code, out, err = run_cli(self.base + ["card", "--out-dir", str(out_dir)])
        self.assertEqual(code, 0, err)
        path = out_dir / "elder-hz.html"
        self.assertTrue(path.exists())
        html = path.read_text(encoding="utf-8")
        self.assertIn("<!doctype html>", html)
        self.assertIn("外婆", html)


if __name__ == "__main__":
    unittest.main()
