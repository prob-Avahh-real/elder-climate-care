"""命令行入口。

子命令：
  brief   生成今日护理卡（cron 06:30 推送）
  watch   扫描未来 N 天异常，只输出新风险（cron 每 3 小时；无新风险则静默）
  card    生成手表/手机 HTML 卡
  check   校验配置（--online 实测数据源）

退出码：0 正常；2 配置错误；3 数据源失败；4 状态文件错误。
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Sequence

from .advice import build_plan
from .config import ConfigError, fixture_path, load_config, default_state_dir, resolve_seasonal_context
from .model import Anomaly, AdvicePlan
from .providers import OpenMeteoProvider, ProviderError
from .render import render_html, render_markdown, render_text, render_watch
from .rules import analyze, filter_horizon, filter_severity
from .store import StateError, clear, filter_new, load_state, mark_seen, prune, save_state


def _select_elders(elders: Sequence[dict[str, Any]], wanted: str | None) -> list[dict[str, Any]]:
    if not wanted:
        return list(elders)
    selected = [e for e in elders if wanted in (e["id"], e["name"])]
    if not selected:
        raise ConfigError(f"找不到长辈 {wanted}（可用 id 或称呼）")
    return selected


def _error_line(elder: dict[str, Any], exc: Exception) -> str:
    reason = getattr(exc, "reason", type(exc).__name__)
    return f"⚠ 数据获取失败：{elder.get('name')}（{elder.get('city')}）— {reason}"


def _collect(
    config: dict[str, Any],
    provider: OpenMeteoProvider,
    wanted: str | None,
) -> tuple[list[AdvicePlan], list[str]]:
    settings = config["settings"]
    plans: list[AdvicePlan] = []
    errors: list[str] = []
    for elder in _select_elders(config["elders"], wanted):
        try:
            days = provider.fetch(elder, settings)
            anomalies = analyze(days, settings, elder)
            anomalies = filter_horizon(anomalies, days, settings["horizon_days"])
            plans.append(build_plan(elder, days, anomalies, settings))
        except ProviderError as exc:
            errors.append(_error_line(elder, exc))
    return plans, errors


def cmd_brief(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    provider = OpenMeteoProvider(args.fixture)
    plans, errors = _collect(config, provider, args.elder)
    if not plans:
        for line in errors:
            print(line, file=sys.stderr)
        return 3

    renderer = {"text": render_text, "md": render_markdown, "html": render_html}[args.format]
    rendered = [renderer(plan, config["settings"]) for plan in plans]

    if args.out_dir:
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        ext = {"text": "txt", "md": "md", "html": "html"}[args.format]
        for plan, body in zip(plans, rendered):
            path = out_dir / f"{plan.elder['id']}-{plan.day.date}.{ext}"
            path.write_text(body if body.endswith("\n") else body + "\n", encoding="utf-8")
        if args.format != "text":
            for plan in plans:
                print(out_dir / f"{plan.elder['id']}-{plan.day.date}.{args.format}")

    if args.format == "text":
        if errors:
            print("\n".join(errors), file=sys.stderr)
        print("\n\n\n".join(rendered))
    elif not args.out_dir:
        print(rendered[0] if len(rendered) == 1 else "\n\n".join(rendered))

    return 0


def cmd_card(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    provider = OpenMeteoProvider(args.fixture)
    plans, errors = _collect(config, provider, args.elder)
    if not plans:
        for line in errors:
            print(line, file=sys.stderr)
        return 3
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for plan in plans:
        path = out_dir / f"{plan.elder['id']}.html"
        path.write_text(render_html(plan, config["settings"]), encoding="utf-8")
        print(path)
    if errors:
        print("\n".join(errors), file=sys.stderr)
    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    settings = config["settings"]
    state_dir = Path(args.state_dir).expanduser() if args.state_dir else default_state_dir()
    if args.reset:
        clear(state_dir)
    try:
        state = load_state(state_dir)
    except StateError as exc:
        print(f"状态文件不可用：{exc.reason}", file=sys.stderr)
        return 4
    state = prune(state, settings["state_retention_days"])

    provider = OpenMeteoProvider(args.fixture)
    plans, errors = _collect(config, provider, args.elder)
    now = datetime.now().astimezone()
    now_iso = now.isoformat(timespec="seconds")

    fresh_by_elder: list[tuple[dict[str, Any], Sequence[Anomaly]]] = []
    for plan in plans:
        candidates = filter_severity(plan.anomalies, settings["min_severity"])
        fresh = filter_new(state, plan.elder["id"], candidates)
        if fresh:
            fresh_by_elder.append((plan.elder, fresh))

    message = render_watch(fresh_by_elder, settings["horizon_days"])
    if errors:
        prefix = "⚠ 添衣 · 数据源异常\n\n" if not message else ""
        message = (message + "\n\n" + "\n".join(errors)).strip() if message else prefix + "\n".join(errors)

    if message:
        print(message)

    if not args.dry_run:
        for plan in plans:
            state = mark_seen(state, plan.elder["id"], plan.anomalies, now_iso)
        save_state(state_dir, state)

    if provider.warnings and args.verbose:
        for warning in provider.warnings:
            print(f"提示：{warning}", file=sys.stderr)
    return 0 if plans else 3


def cmd_check(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    settings = config["settings"]
    print(f"配置：{config['_path']}")
    print(f"阈值：预报 {settings['forecast_days']} 天 / 预警窗口 {settings['horizon_days']} 天 / 最低级别 {settings['min_severity']}")
    print(f"长辈：{len(config['elders'])} 位")
    for elder in config["elders"]:
        line = f"· {elder['name']}（{elder['id']}）{elder['city']} {elder['latitude']:.4f},{elder['longitude']:.4f}"
        print(line)
        seasonal, reason = resolve_seasonal_context(elder, settings, date.today())
        if seasonal:
            print(f"  气候背景：{seasonal.label}（更新 {seasonal.updated}，有效至 {seasonal.valid_until}）")
        elif reason:
            print(f"  气候背景：不可用 — {reason}")
    if args.online:
        provider = OpenMeteoProvider(args.fixture)
        failed = 0
        for elder in config["elders"]:
            try:
                days = provider.fetch(elder, settings)
                print(f"  在线 OK：{elder['name']} 拿到 {len(days)} 天预报（{days[0].date} ~ {days[-1].date}）")
            except ProviderError as exc:
                failed += 1
                print(f"  在线失败：{elder['name']} — {exc.reason} ({exc.detail})")
        return 0 if failed == 0 else 3
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tianyi", description="添衣 · 长辈异常气候探测与穿衣护理")
    parser.add_argument("--config", help="配置文件路径（默认 config/elders.json）")
    parser.add_argument("--fixture", help="用 JSON 快照替代网络（测试/回放）")
    sub = parser.add_subparsers(dest="command", required=True)

    brief = sub.add_parser("brief", help="生成今日护理卡")
    brief.add_argument("--elder", help="只处理某位长辈（id 或称呼）")
    brief.add_argument("--format", choices=("text", "md", "html"), default="text")
    brief.add_argument("--out", help="写入单个文件（配合 --format）")
    brief.add_argument("--out-dir", help="按长辈写入输出目录")
    brief.set_defaults(func=cmd_brief)

    card = sub.add_parser("card", help="生成 HTML 护理卡（手表/手机）")
    card.add_argument("--elder", help="只处理某位长辈")
    card.add_argument("--out-dir", default="out")
    card.set_defaults(func=cmd_card)

    watch = sub.add_parser("watch", help="只输出新的异常天气预警")
    watch.add_argument("--elder", help="只处理某位长辈")
    watch.add_argument("--state-dir", help="状态目录（默认 .state）")
    watch.add_argument("--dry-run", action="store_true", help="不写入已读状态")
    watch.add_argument("--reset", action="store_true", help="先清空已读状态（首次基线）")
    watch.add_argument("--verbose", action="store_true")
    watch.set_defaults(func=cmd_watch)

    check = sub.add_parser("check", help="校验配置")
    check.add_argument("--online", action="store_true", help="实测数据源")
    check.set_defaults(func=cmd_check)
    return parser


def _brief_single_file(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    plans, errors = _collect(config, OpenMeteoProvider(args.fixture), args.elder)
    if not plans:
        for line in errors:
            print(line, file=sys.stderr)
        return 3
    renderer = {"text": render_text, "md": render_markdown, "html": render_html}[args.format]
    body = renderer(plans[0], config["settings"])
    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(body if body.endswith("\n") else body + "\n", encoding="utf-8")
    print(output)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if getattr(args, "out", None) and args.command == "brief":
            return _brief_single_file(args)
        return int(args.func(args))
    except ConfigError as exc:
        print(f"配置错误：{exc.reason}", file=sys.stderr)
        return 2
    except StateError as exc:
        print(f"状态错误：{exc.reason}", file=sys.stderr)
        return 4
    except ProviderError as exc:
        print(f"天气数据失败：{exc.reason} {exc.detail}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
