# 添衣

提前 3 天看长辈所在城市的异常天气，生成能照着穿的每日护理卡。规则是确定性的。

## 用途与 Target 判定

| 平台 | 需要? | 方式 |
|------|-------|------|
| 移动端 | 不适用 | 提醒走微信/cron，不要求长辈装 App |
| 智能硬件 | 可选 | 同一张卡可渲染成手表窄屏 HTML |

## 命令

```bash
python3 -m pytest
```

## Harness / Loop（助手）

- 遵循根 `/Users/skat/AGENTS.md` Harness + Loop
- Guide = 本文件；Sensor = `python3 -m pytest`
- 同类失误第二次 → 规则或测试（棘轮）

## 验证环 / Done

```bash
python3 -m pytest
```

**Done 示例**：上面的验证命令通过。目标表里标成可选或未实现的壳可以搁置。
