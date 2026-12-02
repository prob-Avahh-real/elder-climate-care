from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from tianyi.model import Anomaly
from tianyi.store import (
    StateError,
    clear,
    filter_new,
    load_state,
    mark_seen,
    prune,
    save_state,
    state_path,
)


def anomaly(date_text="2026-12-05", rule_id="cold_wave", severity="warn"):
    return Anomaly(rule_id, "寒潮降温", severity, date_text, "降 10℃", "加衣")


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_mark_save_reload_dedupes(self):
        state = load_state(self.state_dir)
        fresh = filter_new(state, "e1", [anomaly()])
        self.assertEqual(len(fresh), 1)
        state = mark_seen(state, "e1", fresh, "2026-12-02T07:00:00+08:00")
        save_state(self.state_dir, state)
        reloaded = load_state(self.state_dir)
        self.assertEqual(filter_new(reloaded, "e1", [anomaly()]), [])
        self.assertTrue(state_path(self.state_dir).exists())

    def test_severity_upgrade_is_new(self):
        state = mark_seen(load_state(self.state_dir), "e1", [anomaly(severity="warn")], "t")
        self.assertEqual(len(filter_new(state, "e1", [anomaly(severity="danger")])), 1)

    def test_other_elder_is_independent(self):
        state = mark_seen(load_state(self.state_dir), "e1", [anomaly()], "t")
        self.assertEqual(len(filter_new(state, "e2", [anomaly()])), 1)

    def test_prune_drops_old_events(self):
        state = mark_seen(load_state(self.state_dir), "e1", [anomaly(date_text="2026-01-01")], "t")
        state = prune(state, retention_days=14, today=date(2026, 12, 2))
        self.assertNotIn("e1|cold_wave|2026-01-01|warn", state["seen"])
        self.assertEqual(len(filter_new(state, "e1", [anomaly(date_text="2026-01-01")])), 1)

    def test_corrupt_state_raises(self):
        state_path(self.state_dir).write_text("{oops", encoding="utf-8")
        with self.assertRaises(StateError):
            load_state(self.state_dir)

    def test_clear(self):
        save_state(self.state_dir, mark_seen(load_state(self.state_dir), "e1", [anomaly()], "t"))
        clear(self.state_dir)
        self.assertFalse(state_path(self.state_dir).exists())

    def test_state_is_valid_json_with_metadata(self):
        state = mark_seen(load_state(self.state_dir), "e1", [anomaly()], "2026-12-02T07:00:00+08:00")
        save_state(self.state_dir, state)
        data = json.loads(state_path(self.state_dir).read_text(encoding="utf-8"))
        self.assertIn("seen", data)
        self.assertEqual(data["seen"]["e1|cold_wave|2026-12-05|warn"]["severity"], "warn")


if __name__ == "__main__":
    unittest.main()
