"""提醒状态：已发过的异常去重，避免同一场降温每天重复轰炸。

key = elder_id|rule_id|date|severity
- 同一异常升级（warn→danger）会作为新 key 再提醒一次；
- 按 event_date 剪枝，保留 N 天（默认 14 天）；
- 写入用临时文件 + os.replace，cron 中断不会留下半截 JSON。
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import date as date_cls, timedelta
from pathlib import Path
from typing import Any, Iterable, Sequence

from .model import Anomaly


class StateError(RuntimeError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def state_path(state_dir: Path) -> Path:
    return state_dir / "watch_seen.json"


def load_state(state_dir: Path) -> dict[str, Any]:
    path = state_path(state_dir)
    if not path.exists():
        return {"version": 1, "seen": {}, "updated_at": None}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StateError(f"状态文件损坏 {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("seen"), dict):
        raise StateError(f"状态文件结构不对 {path}")
    return data


def save_state(state_dir: Path, data: dict[str, Any]) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    path = state_path(state_dir)
    fd, tmp_name = tempfile.mkstemp(prefix=".watch_seen.", dir=state_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def prune(data: dict[str, Any], retention_days: int, today: date_cls | None = None) -> dict[str, Any]:
    today = today or date_cls.today()
    cutoff = today - timedelta(days=max(1, retention_days))
    kept: dict[str, Any] = {}
    for key, value in (data.get("seen") or {}).items():
        event_date = None
        if isinstance(value, dict):
            event_date = value.get("event_date")
        if not event_date:
            # 从 key 里回退解析：elder|rule|YYYY-MM-DD|severity
            parts = key.split("|")
            event_date = parts[2] if len(parts) >= 3 else None
        try:
            parsed = date_cls.fromisoformat(str(event_date))
        except (TypeError, ValueError):
            continue
        if parsed >= cutoff:
            kept[key] = value
    data = dict(data)
    data["seen"] = kept
    return data


def filter_new(data: dict[str, Any], elder_id: str, anomalies: Iterable[Anomaly]) -> list[Anomaly]:
    seen = data.get("seen") or {}
    return [a for a in anomalies if a.dedupe_key(elder_id) not in seen]


def mark_seen(
    data: dict[str, Any],
    elder_id: str,
    anomalies: Sequence[Anomaly],
    now_iso: str,
) -> dict[str, Any]:
    seen = dict(data.get("seen") or {})
    for anomaly in anomalies:
        seen[anomaly.dedupe_key(elder_id)] = {
            "seen_at": now_iso,
            "event_date": anomaly.date,
            "title": anomaly.title,
            "severity": anomaly.severity,
        }
    data = dict(data)
    data["seen"] = seen
    data["updated_at"] = now_iso
    return data


def clear(state_dir: Path) -> None:
    path = state_path(state_dir)
    if path.exists():
        path.unlink()
