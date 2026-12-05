from __future__ import annotations

import unittest
from datetime import date

from tianyi.config import resolve_seasonal_context


def context(**overrides):
    data = {
        "enabled": True,
        "label": "2026年12月 · 超强厄尔尼诺峰值期",
        "updated": "2026-12-02",
        "valid_until": "2027-02-28",
        "max_age_days": 60,
        "source": "国家气候中心 / 浙江省气候中心",
        "lines": ["今冬总体偏暖但寒潮偏多", "浙江12月降水偏多"],
    }
    data.update(overrides)
    return data


class SeasonalContextTest(unittest.TestCase):
    def test_valid_context(self):
        ctx, reason = resolve_seasonal_context({}, {"seasonal_context": context()}, date(2026, 12, 5))
        self.assertIsNone(reason)
        self.assertIsNotNone(ctx)
        self.assertEqual(ctx.label, "2026年12月 · 超强厄尔尼诺峰值期")
        self.assertEqual(len(ctx.lines), 2)

    def test_expired_by_valid_until(self):
        ctx, reason = resolve_seasonal_context({}, {"seasonal_context": context()}, date(2027, 3, 1))
        self.assertIsNone(ctx)
        self.assertIn("过期", reason)

    def test_expired_by_max_age(self):
        ctx, reason = resolve_seasonal_context({}, {"seasonal_context": context()}, date(2027, 2, 20))
        self.assertIsNone(ctx)
        self.assertIn("未更新", reason)

    def test_disabled_globally(self):
        ctx, reason = resolve_seasonal_context({}, {"seasonal_context": context(enabled=False)}, date(2026, 12, 5))
        self.assertIsNone(ctx)
        self.assertIsNone(reason)

    def test_elder_override_can_disable_or_replace(self):
        global_ctx = context()
        elder_off = {"seasonal_context": False}
        ctx, reason = resolve_seasonal_context(elder_off, {"seasonal_context": global_ctx}, date(2026, 12, 5))
        self.assertIsNone(ctx)
        self.assertIsNone(reason)

        elder_custom = {"seasonal_context": context(label="广东气候背景")}
        ctx, _ = resolve_seasonal_context(elder_custom, {"seasonal_context": global_ctx}, date(2026, 12, 5))
        self.assertEqual(ctx.label, "广东气候背景")

    def test_bad_lines_reported(self):
        ctx, reason = resolve_seasonal_context({}, {"seasonal_context": context(lines=[])}, date(2026, 12, 5))
        self.assertIsNone(ctx)
        self.assertIn("lines", reason)

    def test_future_updated_date_is_not_negative(self):
        ctx, reason = resolve_seasonal_context({}, {"seasonal_context": context(updated="2026-12-06")}, date(2026, 12, 5))
        self.assertIsNone(reason)
        self.assertIsNotNone(ctx)


if __name__ == "__main__":
    unittest.main()
