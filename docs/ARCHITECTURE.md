# 架构与扩展点

## 设计目标

1. **通用**：城市、长辈、阈值、数据源、推送渠道都参数化；不写死杭州或某一位长辈。
2. **可扩展**：新增规则/数据源/渠道是「加一个文件 + 注册一行」，不改主循环。
3. **结构化**：感知（provider）→ 判断（rules）→ 建议（advice）→ 行动（render/cron）→ 记忆（store）分层，纯逻辑与副作用分离。
4. **可观测**：每条异常带 `detail` 证据与 `advice`；数据源失败带稳定 `reason` 与非零退出码；无新风险才允许静默。

## 数据流

```text
config/elders.json
      │
      ▼
OpenMeteoProvider.fetch(elder, settings)
      │  DayForecast[]（daily + 3 个时段 + 湿度/PM2.5）
      ▼
rules.analyze(days, settings, elder)
      │  Anomaly[]（rule_id/title/severity/date/detail/advice/evidence）
      ▼
filter_horizon + filter_severity
      │
      ├──► advice.build_plan ──► AdvicePlan ──► render_text / render_html
      │                                      └─► cron 06:30 推送
      └──► store.filter_new ──► render_watch ──► cron 每 3 小时（无新则空输出）
```

## 气候背景（seasonal_context）

月/季尺度的 ENSO 或气候中心展望，和 7 天预报是两条线：

```text
settings.seasonal_context / elder.seasonal_context
        │  resolve_seasonal_context(elder, settings, today)
        │  校验 enabled / lines / updated / valid_until / max_age_days
        ▼
SeasonalContext ─► AdvicePlan.seasonal ─► 文本/Markdown/HTML 的「气候背景」区块
```

约束：

- 只做背景提示，不参与规则判断，也不改变穿衣算法；
- `updated` 超过 `max_age_days` 或今天晚于 `valid_until` → 自动隐藏，并在 `check` 输出原因；
- 每位长辈可覆盖全局配置（例如异地气候），`false` 表示关闭；
- 更新是人工月度动作：从国家气候中心/省级气候中心月报摘 2–4 条，写清 `source` 与有效期；
- 不把「暖冬」写成「没有寒潮」：背景是概率，具体降温仍由 `rules.py` 的逐日预报抓。

## 扩展：新增一种异常

以「花粉过敏」为例：

1. `src/tianyi/rules.py` 注册规则：

```python
@rule("pollen")
def pollen(days, settings, elder):
    if "花粉过敏" not in " ".join(elder.get("conditions") or []):
        return []
    # 读取 settings["rules"]["pollen"] 阈值，返回 Anomaly(...)
```

2. `config.py` 的 `DEFAULT_SETTINGS["rules"]` 加默认阈值。
3. `config/elders.json` 可覆盖阈值。
4. `tests/test_rules.py` 加正反用例。

核心 `analyze()` 自动包含新规则，无需修改。

## 扩展：新增数据源

实现 `providers/base.py` 的 `ForecastProvider`：

```python
class MyProvider:
    name = "my-weather"
    def fetch(self, elder, settings) -> list[DayForecast]:
        ...
```

在 `cli.py` 的 provider 工厂处按配置选择。规则层只依赖 `DayForecast` 契约，不关心数据来自 Open-Meteo、和风还是彩云。

## 扩展：新增推送渠道

渲染层产出纯字符串/HTML，渠道只负责投递：

- 微信/Hermes：cron `no_agent` 脚本，stdout 即消息；
- 邮件：新增 `render_email()` 或用现有 Markdown；
- 手表/网页：`render_html()` 已适配窄屏；
- 语音：把 `AdvicePlan` 的 `outfit` + `timeline` 交给 TTS。

## 状态与去重

`store.py` 的 key：`elder_id|rule_id|date|severity`。

- 同一场降温只提醒一次；
- 级别从 `warn` 升到 `danger` 会再提醒（key 变化）；
- 按 `event_date` 保留 14 天，避免无限增长；
- 原子写入，cron 中断不会留半截 JSON；
- 数据源失败不写入，下一轮会重试。

## 失败语义

| 场景 | 行为 |
|---|---|
| 配置文件缺失/JSON 错 | stderr 说明 + exit 2 |
| 预报接口网络失败 | stderr 说明 + exit 3；watch 会把失败写进消息（不静默） |
| 空气质量接口失败 | 降级：跳过 PM2.5 规则，主流程继续 |
| 部分长辈失败 | 其他长辈照常输出，失败项带 `reason` |
| 状态文件损坏 | stderr 说明 + exit 4，不覆盖原文件 |

## 测试策略

- 规则：合成 `DayForecast`，覆盖每类异常的触发/不触发/级别边界；
- 建议：高温/严寒/温差/降雨/空气/慢病关键词；
- 渲染：文本分块、HTML 转义、窄屏媒体查询、预警静默；
- 状态：去重、升级、剪枝、损坏恢复；
- 气候背景：有效/过期/超龄/关闭/按长辈覆盖；
- CLI：fixture 回放 `brief/watch/card/check`，含退出码与二次静默；
- 真实数据：抓取一份 Open-Meteo 快照放 `tests/fixtures/`，防止解析回归。

## 后续演进

- 同一城市多长辈共享一次请求（缓存层）；
- 晚间「明日穿衣预告」与早晨回执；
- 接入穿戴设备温度/活动数据，做个体化校正；
- 把「出门/回家」事件纳入提醒时机，而不是固定时间。
