# 添衣 · 长辈异常气候探测与穿衣护理 agent

提前 3 天扫描长辈所在城市的异常天气，按「温度带 + 昼夜温差 + 风寒/闷热 + 降雨 + 湿度 + 空气质量」生成**可照着穿的每日护理卡**，并在风险出现时主动推送提醒。

- 主渠道：Hermes cron → 微信（`local,weixin`），长辈不用装 App
- 智能硬件：同内容生成手表/窄屏 HTML 卡（大字号、深色模式、≤340px 适配）
- 数据源：Open-Meteo（无需 API key），预报 7 天，预警窗口 3 天
- 规则与文案全部确定性、可测试，不依赖 LLM 现场发挥

## 它解决什么

| 痛点 | 做法 |
|---|---|
| 降温/升温来得突然，长辈来不及找衣服 | 每天 06:30 护理卡 + 每 3 小时扫描未来 72 小时异常，新风险才提醒 |
| 只看最高温，忽略早晚温差和体感 | 用清晨/午后/傍晚三个时段 + 体感温度，给「洋葱式」穿脱方案 |
| 长辈怕冷/有慢病，通用天气 App 不够 | 按年龄、怕冷程度、高血压/关节/糖尿病/呼吸病给出生活提醒 |
| 反复提醒同一场降温，变成骚扰 | 状态文件按「长辈 + 规则 + 日期 + 级别」去重，升级才再提醒 |
| 失败静默，以为在守护其实没跑 | 数据源失败输出原因并返回非零退出码；无新风险才真正静默 |

## 快速开始

```bash
cd ~/Projects/active/health/elder-climate-care
python3 -m venv .venv
.venv/bin/python -m pip install -e .
cp config/elders.example.json config/elders.json   # 已在本地建好则跳过
# 编辑 config/elders.json：称呼、城市、经纬度、慢病、是否怕冷

PYTHONPATH=src .venv/bin/python -m tianyi check --online
PYTHONPATH=src .venv/bin/python -m tianyi brief
PYTHONPATH=src .venv/bin/python -m tianyi watch --dry-run
```

寒潮路径演示（合成数据，不依赖真实天气）：

```bash
PYTHONPATH=src .venv/bin/python -m tianyi --fixture examples/cold_wave_demo.json watch --reset --dry-run
# ⚠ 12月4日 寒潮降温：24 小时最高温从 21℃ 降到 8℃（降 13℃；48 小时累计降 14℃），最低 2℃
```

生成的微信文本卡示例：

```text
🧥 添衣 · 今日护理卡
12月2日 周三 · 杭州
长辈：外婆

━━ 今日天气 ━━
阴 10~23℃ 体感 9~23℃ · 风 2 级 · 降水 47%

━━ 今日穿衣 ━━
洋葱式穿脱，早晚加外套
· 内层：薄长袖 T 恤
· 中层：针织开衫
· 外层：夹克 / 薄外套
· 下装：长裤 + 薄秋裤（清晨）
· 鞋袜：防滑软底鞋，袜子宽松
· 配件：薄围巾护颈、口罩

━━ 今日留意 ━━
⚠ 昼夜温差大：白天最高 23℃，清晨最低 10℃，温差 13℃
   → 洋葱式穿衣：内层 + 可脱外层；早晚加衣，午间减衣要慢
```

## 架构

```text
cron 06:30 ──► tianyi brief ──┐
cron 每 3h ──► tianyi watch ──┤
                              ├─ OpenMeteoProvider ─► DayForecast[]
                              ├─ rules.analyze     ─► Anomaly[]（含证据 + 建议）
                              ├─ advice.build_plan ─► AdvicePlan（穿衣/时段/提醒）
                              └─ render.*          ─► 微信文本 / Markdown / 手表 HTML
```

| 层 | 文件 | 职责 |
|---|---|---|
| 契约 | `model.py` | 预报、时段、异常、穿衣方案、气候背景的数据结构 |
| 数据源 | `providers/open_meteo.py` | 预报 + PM2.5；失败带 `reason`，空气质量失败只降级 |
| 规则 | `rules.py` | 12 类规则，注册表模式；阈值全部可配置 |
| 建议 | `advice.py` | 温度带穿衣表 + 慢病关键词 + 时段提醒 |
| 气候背景 | `config.resolve_seasonal_context` | 月度/季节展望；过期自动隐藏，可按长辈覆盖 |
| 状态 | `store.py` | 已提醒去重、按日期剪枝、原子写入 |
| 渲染 | `render.py` | 微信文本、Markdown、手表 HTML、预警消息 |
| 入口 | `cli.py` | `brief` / `watch` / `card` / `check` |

详见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 配置

```json
{
  "settings": {
    "forecast_days": 7,
    "horizon_days": 3,
    "min_severity": "warn",
    "seasonal_context": {
      "enabled": true,
      "label": "2026年12月 · 超强厄尔尼诺峰值期",
      "updated": "2026-12-02",
      "valid_until": "2027-02-28",
      "max_age_days": 60,
      "source": "国家气候中心 / 浙江省气候中心",
      "lines": [
        "今冬总体偏暖，但寒潮偏多、冷暖起伏大；前冬冷、后冬暖。",
        "浙江12月降水偏多2～5成，防连阴雨雪和冰冻。",
        "暖冬是季节平均；长辈重点防冷暖急转和路滑。"
      ]
    },
    "rules": {
      "heat_wave": {"warn": 35, "danger": 37, "extreme": 40},
      "cold_wave": {"drop24": 8, "drop48": 10, "tmin": 4},
      "diurnal_range": {"warn": 10, "danger": 14}
    }
  },
  "elders": [
    {
      "id": "elder-hz",
      "name": "外婆",
      "city": "杭州",
      "latitude": 30.2741,
      "longitude": 120.1551,
      "age": 78,
      "runs_cold": true,
      "conditions": ["高血压", "关节炎"],
      "mobility": "slow"
    }
  ]
}
```

- 多位长辈：`elders` 数组复制一条，改 `id/name/city/经纬度`；同一城市只请求一次（后续可加缓存）。
- `conditions` 支持关键词：高血压/心脏、关节/风湿、糖尿病、呼吸/哮喘/慢阻肺、骨质疏松、认知。
- `runs_cold` 默认 `true`（长辈通用偏冷），会多给一层建议。
- `config/elders.json` 含个人信息，已加入 `.gitignore`。

### 气候背景（ENSO/季节展望）

`seasonal_context` 是**月度/季节尺度**的背景提示，不替代 7 天预报。它只做三件事：说明当前气候背景、提示季节风险、给出长辈注意点。

- `updated` / `valid_until` / `max_age_days`：过期或太久未更新会自动隐藏，避免把旧展望当现状；`check` 会显示不可用原因。
- `lines`：建议 2–4 条，每条一句话，微信卡不会过长。
- 优先级：`elders[].seasonal_context` 可覆盖全局；设为 `false` 可对某位长辈关闭。
- 更新节奏：每月一次，来源用国家气候中心/省级气候中心月报；不要拿它预测某天是否寒潮。


## 规则清单

| kind | 触发 | 默认阈值 |
|---|---|---|
| `heat_wave` | 高温 | 35℃ 预警 / 37℃ 危险 / 40℃ 极端 |
| `cold_wave` | 寒潮 | 24h 降 8℃ 或 48h 降 10℃，且最低 ≤4℃ |
| `sharp_rise` | 气温骤升 | 日均温升 6℃ |
| `diurnal_range` | 昼夜温差 | 10℃ / 14℃ |
| `wind_chill` | 风寒/大风 | 体感低 3℃ 或风速 ≥10.8 m/s |
| `heat_index` | 闷热体感 | 体感高 3℃ 且最高 ≥28℃ |
| `heavy_rain` | 强降雨 | 概率 ≥70% 且 ≥10mm，或 ≥25mm |
| `uv_high` | 紫外线 | UV ≥7 |
| `dry_air` | 干燥 | 最低湿度 ≤30% |
| `humid_heat` | 闷热潮湿 | 湿度 ≥85% 且最高 ≥28℃ |
| `air_quality` | 空气差 | PM2.5 ≥75 μg/m³ |
| `severe_cold` | 严寒 | 最低 ≤0℃ |

> 寒潮判据参考中国气象标准（48h 降温 ≥8℃ 且最低 ≤4℃ 的常见口径），本实现同时接受 24h ≥8℃ 或 48h ≥10℃；阈值可按当地气候覆盖。

## 定时任务

| 任务 | 时间 | 行为 |
|---|---|---|
| `添衣 · 每日护理卡` | 每天 06:30 | 输出完整护理卡，`local,weixin` 推送 |
| `添衣 · 异常天气预警` | 08/11/14/17/20 点 | 只输出新异常；无新风险时 stdout 为空，完全静默 |

脚本在 `~/.hermes/scripts/tianyi_brief.sh` / `tianyi_watch.sh`，逻辑仍在本工程（薄包装）。

> 投递前提：微信通道已连接且会话就绪。若 cron 的 `last_delivery_error` 出现
> `iLink sendmessage session not ready ... user must send the bot a message first (or re-pair)`，
> 说明任务已执行、但消息未送达；在微信里给 bot 发一条消息（或重新配对）后，用
> `tianyi watch --reset` 补发当前风险。`local` 副本始终保存在 `~/.hermes/cron/output/`。

手动验证：

```bash
bash ~/.hermes/scripts/tianyi_brief.sh
bash ~/.hermes/scripts/tianyi_watch.sh
PYTHONPATH=src .venv/bin/python -m tianyi watch --reset   # 重放当前全部风险
```

状态文件：`.state/watch_seen.json`；`--reset` 清空后下一轮会重报当前基线。

## 目标平台

| 平台 | 方式 | 状态 |
|---|---|---|
| 手机 | 微信消息（主）+ 响应式 HTML 卡 | ✅ |
| 手表/窄屏 | `card` 生成 ≤340px 适配、大字号、深色模式 HTML | ✅ |
| 智能戒指/手杖 | 本产品为被动推送，无手势交互场景 | `na` |
| Android APK | 长辈无需装 App；需要时可用 Capacitor 包壳 | `optional` |

## 验证

```bash
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v   # 70 个测试
PYTHONPATH=src .venv/bin/python -m tianyi check --online           # 真实数据源冒烟
PYTHONPATH=src .venv/bin/python -m tianyi card --out-dir out        # 生成 HTML 卡
```

## 已知限制

- 天气预报本身有不确定性，尤其 3 天后的降水和气温；本工具做「提前准备」，不做精准预报。
- 空气质量使用 Open-Meteo 的 PM2.5 预报，不等同于官方 AQI；接口不可用时自动跳过该规则。
- 目前是单向提醒，没有「长辈是否穿了/是否出门」的回执；后续可加晚间确认或穿戴设备数据。
- 穿衣建议是通用生活建议，不替代医生对慢病的个体化指导。

## 与相似工程的区别

- `active/living/city-temp`：查某城市当前气温的手动查询 App；本工程是**多长辈、多天、主动预警 + 穿衣护理**的后台 agent。
- 天气 App：给所有人同一套温度；本工程按长辈怕冷程度、慢病和时段给出可执行穿法，并做提醒去重。
