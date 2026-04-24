# Codex Usage Monitor — Alfred Workflow

<p align="center">
  <img src="icon.png" width="160" alt="Codex Usage Monitor" />
</p>

An Alfred workflow to quickly check your **Codex / ChatGPT plan usage** —
5-hour / 7-day rolling windows, plan tier, credit balance, and live OpenAI
service status. Sibling project to
[`Claude-Usage-Monitor`](https://github.com/billyldc/Claude-Usage-Monitor).

一款查看 **Codex / ChatGPT 套餐用量** 的 Alfred workflow——
5 小时 / 7 天滚动窗口、套餐类型、剩余余额，以及 OpenAI 实时服务状态。是
[`Claude-Usage-Monitor`](https://github.com/billyldc/Claude-Usage-Monitor)
的姊妹项目。

## Features / 功能

- 🟢🟡🟠🔴 **5-Hour rolling usage** with progress bar & reset timer / 5 小时滚动用量，含进度条与重置倒计时
- 📊 **7-Day weekly usage** with progress bar & reset timer / 7 天周用量，含进度条与重置倒计时
- 📦 **Plan tier & credit balance** (`plus / pro / team / enterprise / …`) / 套餐类型与余额信息
- 🌐 **Live OpenAI service status** from [status.openai.com](https://status.openai.com) / 实时 OpenAI 服务状态
- 🔐 **Zero-config auth** — reuses `codex login` (no API key, cookie, or browser extension) / 零配置认证，复用 `codex login`
- 🌏 **Bilingual UI**: Chinese / English switchable in workflow settings / 中英文双语 UI，可在 Workflow 配置中切换
- ⚡ **Smart caching**: 60s usage cache, 2min status cache, ~40ms warm-cache reply / 60 秒用量缓存，2 分钟状态缓存，热缓存响应 ~40ms

## Installation / 安装

### 1. Install Codex CLI / 安装 Codex CLI

```bash
npm i -g @openai/codex
codex login                 # browser flow with your ChatGPT account / 浏览器登录 ChatGPT 账号
codex login status          # should print: Logged in using ChatGPT
```

> The workflow piggybacks on the Codex CLI's own ChatGPT OAuth tokens stored in
> `~/.codex/auth.json`. They auto-refresh, so you never have to touch them again.
>
> Workflow 直接复用 Codex CLI 自己的 ChatGPT OAuth token（存于
> `~/.codex/auth.json`，自动续期），登录一次即可长期使用。

### 2. Import the workflow / 导入 Workflow

Download [`Codex-Usage-Monitor.alfredworkflow`](Codex-Usage-Monitor.alfredworkflow)
and double-click to install in Alfred.

下载 [`Codex-Usage-Monitor.alfredworkflow`](Codex-Usage-Monitor.alfredworkflow)
并在 Alfred 中双击导入即可。

## Usage / 使用

Type `codex` in Alfred / 在 Alfred 中输入 `codex`：

| Row | Description / 描述 |
|---|---|
| 5-Hour Usage | Rolling 5-hour utilization / 5 小时滚动用量 |
| 7-Day Usage | Weekly utilization / 7 天周用量 |
| Plan / Credits | `plan_type` + credit balance / 套餐与余额 |
| OpenAI Status | Live status from status.openai.com / OpenAI 实时服务状态 |

- **Enter** on a usage row → opens [chatgpt.com/#settings](https://chatgpt.com/#settings) / 回车打开 ChatGPT 设置
- **Enter** on the status row → opens [status.openai.com](https://status.openai.com) / 回车打开 OpenAI 状态页

## Settings / 设置

| Setting | Description / 描述 |
|---|---|
| **Language / 语言** | `中文` or `English` |

## How it works / 实现原理

OpenAI's official `codex` CLI ships an **app-server** mode that exposes a
documented JSON-RPC method `account/rateLimits/read` returning the same
`primary` (5h) + `secondary` (weekly) rate-limit shape used by the ChatGPT
web app.

OpenAI 官方的 `codex` CLI 提供了 **app-server** 模式，暴露了文档化的 JSON-RPC
方法 `account/rateLimits/read`，返回字段与 ChatGPT 网页内部使用的完全一致。

Each invocation:

1. Spawns `codex app-server --listen stdio://` as a subprocess / 启动 `codex app-server` 子进程
2. Sends an MCP-style `initialize` handshake / 发送 MCP 风格的 `initialize` 握手
3. Calls `account/rateLimits/read` and parses `result.rateLimits` / 调用 `account/rateLimits/read` 并解析结果
4. Caches the result for 60s / 缓存结果 60 秒（避免每次启动 ~500ms）

The schema is reproducible without this workflow / 你也可以独立复现 schema：

```bash
codex app-server generate-json-schema --out /tmp/codex-schema --experimental
cat /tmp/codex-schema/v2/GetAccountRateLimitsResponse.json
```

Key fields / 关键字段：

- `rateLimits.primary.{usedPercent, windowDurationMins, resetsAt}` — 5h window (`windowDurationMins == 300`)
- `rateLimits.secondary.{usedPercent, windowDurationMins, resetsAt}` — 7d window (`windowDurationMins == 10080`)
- `rateLimits.planType` — `free | go | plus | pro | prolite | team | business | enterprise | edu | …`
- `rateLimits.credits.{hasCredits, unlimited, balance}`
- `rateLimits.rateLimitReachedType` — non-null when actually rate-limited / 真正触发限流时非空
- `rateLimitsByLimitId` — multi-bucket map keyed by `limit_id` (currently only `codex`) / 按 `limit_id` 分桶（目前仅 `codex`）

## Standalone CLI / 独立 CLI

`usage.py` works on its own without Alfred / 不依赖 Alfred 也能使用：

```bash
git clone https://github.com/billyldc/Codex-Usage-Monitor
cd Codex-Usage-Monitor
CODEX_USAGE_LANG=en python3 usage.py | jq
```

Sample output / 示例输出：

```text
🟢  5-Hour Usage: 19.0%   ████░░░░░░░░░░░░░░░░    | 3h 55m until reset
🟢  7-Day Usage:  19.0%   ████░░░░░░░░░░░░░░░░    | 5d 17h 13m until reset
📦 Plan: PLUS · Credits: none                     | limitId=codex
🟡 OpenAI Status: Partially Degraded · 1 active   | Elevated errors on model gpt-5.5 in codex
```

## Requirements / 依赖

- macOS
- [Alfred 5](https://www.alfredapp.com/) with Powerpack
- [`@openai/codex`](https://github.com/openai/codex) CLI on `PATH`
- Python 3 (built-in on macOS)

## Troubleshooting / 排查

- **`codex` not found / 找不到 `codex`**: Install with `npm i -g @openai/codex` and verify `which codex`. The script also falls back to `~/.nvm/versions/node/v22.15.0/bin/codex` for the typical NVM layout. / 用 `npm i -g @openai/codex` 安装并确认 `which codex`，脚本也会尝试 NVM 默认路径。
- **`codex login status` says not logged in / 未登录**: Re-run `codex login`. The workflow can't fetch usage without a logged-in ChatGPT session. / 重新运行 `codex login`，否则无法拉取用量。
- **Empty / stale data / 数据为空或过期**: Cache lives 60s. Force a refresh with `rm -rf $TMPDIR/codex-usage-alfred`. / 缓存 60 秒，强制刷新可执行 `rm -rf $TMPDIR/codex-usage-alfred`。
- **JSON-RPC timeout / RPC 超时**: Spawn time is normally 300–700ms. If your machine is slower, bump `timeout=15` in `fetch_rate_limits()`. / 子进程冷启动通常 300–700ms，机器较慢时可在 `fetch_rate_limits()` 里增大 `timeout=15`。

## License / 许可

MIT — see [LICENSE](LICENSE).
